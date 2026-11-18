import {useEffect, useState} from 'react';

import type {LlmStatus, SimState, WorldMap} from './types';

type ApiReply = {response?: string; [key: string]: unknown};

async function postJson(path: string, body: unknown): Promise<ApiReply> {
  const res = await fetch(path, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(body),
  });
  let data: ApiReply = {};
  try {
    data = (await res.json()) as ApiReply;
  } catch {
    // non-JSON error page
  }
  if (!res.ok) {
    throw new Error(data.response ?? `${res.status} ${res.statusText}`);
  }
  return data;
}

export async function sendChat(message: string): Promise<string> {
  const data = await postJson('/api/chat', {message});
  return data.response ?? JSON.stringify(data);
}

export async function submitWorld(world: WorldMap): Promise<void> {
  await postJson('/api/world', {world});
}

function isState(value: unknown): value is SimState {
  return (
    typeof value === 'object' &&
    value !== null &&
    typeof (value as SimState).width === 'number' &&
    (value as SimState).width > 0
  );
}

/** Live simulation state pushed over `/api/ws`, reconnecting when the server restarts. */
export function useSimState(): {state: SimState | null; isConnected: boolean} {
  const [state, setState] = useState<SimState | null>(null);
  const [isConnected, setIsConnected] = useState(false);

  useEffect(() => {
    let socket: WebSocket | null = null;
    let retry: number | undefined;
    let isClosed = false;

    fetch('/api/state', {cache: 'no-store'})
      .then(res => (res.ok ? res.json() : null))
      .then(data => {
        if (!isClosed && isState(data)) setState(data);
      })
      .catch(() => {});

    const connect = () => {
      const scheme = window.location.protocol === 'https:' ? 'wss' : 'ws';
      socket = new WebSocket(`${scheme}://${window.location.host}/api/ws`);
      socket.onopen = () => setIsConnected(true);
      socket.onmessage = event => {
        const data: unknown = JSON.parse(event.data as string);
        if (isState(data)) setState(data);
      };
      socket.onclose = () => {
        setIsConnected(false);
        if (!isClosed) retry = window.setTimeout(connect, 1000);
      };
    };
    connect();

    return () => {
      isClosed = true;
      window.clearTimeout(retry);
      socket?.close();
    };
  }, []);

  return {state, isConnected};
}

/** Polls `/api/llm-status` every 10 s. */
export function useLlmStatus(): LlmStatus | null {
  const [status, setStatus] = useState<LlmStatus | null>(null);
  useEffect(() => {
    let isClosed = false;
    const check = () =>
      fetch('/api/llm-status', {cache: 'no-store'})
        .then(res => res.json() as Promise<LlmStatus>)
        .then(data => {
          if (!isClosed) setStatus(data);
        })
        .catch(() => {
          if (!isClosed) setStatus(null);
        });
    void check();
    const timer = window.setInterval(check, 10000);
    return () => {
      isClosed = true;
      window.clearInterval(timer);
    };
  }, []);
  return status;
}
