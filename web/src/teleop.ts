// Keyboard teleop: reports the drive keys held in the browser to `POST /api/teleop`.
// The server maps keys to speeds (anthill/control/teleop.py), so the layout lives in one
// place. Keys are sent on every change and as a heartbeat while held; the server stops
// the robot if heartbeats stop for 0.5 s (tab hidden, connection lost).

import {useEffect, useRef, useState} from 'react';

import type {SimState} from './types';

export const DRIVE_KEYS = new Set([
  'w', 'a', 's', 'd', 'q', 'e', 'shift',
  'arrowup', 'arrowdown', 'arrowleft', 'arrowright',
]);

const HEARTBEAT_MS = 150;

export type TeleopDrive = {forward: number; left: number; turn: number};

type TeleopReply = Partial<TeleopDrive> & {response?: string};

async function sendKeys(robot: string, keys: string[]): Promise<TeleopReply> {
  const res = await fetch('/api/teleop', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({robot, keys}),
  });
  const data = (await res.json().catch(() => ({}))) as TeleopReply;
  if (!res.ok) throw new Error(data.response ?? `${res.status} ${res.statusText}`);
  return data;
}

function isTyping(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  const tag = target.tagName;
  return tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target.isContentEditable;
}

/** Robot to drive: the chosen one if it still exists, else the first robot. */
export function driveTarget(state: SimState | null, robot: string | null): string | null {
  const robots = state?.robots.map(r => r.name) ?? [];
  return robot !== null && robots.includes(robot) ? robot : (robots[0] ?? null);
}

/** Drive `robot` with the keyboard while `isEnabled`. Ignores keys typed into fields. */
export function useKeyboardTeleop(robot: string | null, isEnabled: boolean) {
  const held = useRef(new Set<string>());
  const [keys, setKeys] = useState<string[]>([]);
  const [drive, setDrive] = useState<TeleopDrive | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isEnabled || !robot) return;
    const pressed = held.current;
    const publish = () => {
      const now = [...pressed];
      setKeys(now);
      sendKeys(robot, now)
        .then(reply => {
          setError(null);
          setDrive({forward: reply.forward ?? 0, left: reply.left ?? 0, turn: reply.turn ?? 0});
        })
        .catch((err: unknown) => setError(err instanceof Error ? err.message : String(err)));
    };
    const release = () => {
      if (pressed.size === 0) return;
      pressed.clear();
      publish();
    };
    const onDown = (event: KeyboardEvent) => {
      if (isTyping(event.target) || event.metaKey || event.ctrlKey || event.altKey) return;
      const key = event.key.toLowerCase();
      if (key === ' ') {
        event.preventDefault();
        release();
        return;
      }
      if (!DRIVE_KEYS.has(key)) return;
      event.preventDefault(); // arrows would scroll the page
      if (event.repeat || pressed.has(key)) return;
      pressed.add(key);
      publish();
    };
    const onUp = (event: KeyboardEvent) => {
      const key = event.key.toLowerCase();
      if (pressed.delete(key)) publish();
    };
    const onHidden = () => {
      if (document.hidden) release();
    };
    const heartbeat = window.setInterval(() => {
      if (pressed.size > 0) publish();
    }, HEARTBEAT_MS);

    window.addEventListener('keydown', onDown);
    window.addEventListener('keyup', onUp);
    window.addEventListener('blur', release);
    document.addEventListener('visibilitychange', onHidden);
    return () => {
      window.clearInterval(heartbeat);
      window.removeEventListener('keydown', onDown);
      window.removeEventListener('keyup', onUp);
      window.removeEventListener('blur', release);
      document.removeEventListener('visibilitychange', onHidden);
      // Hand the robot back when control is switched off or another robot is picked.
      pressed.clear();
      void sendKeys(robot, []).catch(() => undefined);
    };
  }, [robot, isEnabled]);

  const isActive = isEnabled && robot !== null;
  return {
    keys: isActive ? keys : [],
    drive: isActive ? drive : null,
    error: isActive ? error : null,
  };
}
