// Colors for the canvas, resolved from the Anthill theme tokens (src/styles/anthill-theme.css)
// so they follow light and dark mode.

import {useEffect, useState} from 'react';

/** Robot hues, shared with the agent list (`--robot-<hue>`) so both match. */
export const ROBOT_HUES = [
  'blue',
  'orange',
  'green',
  'purple',
  'red',
  'teal',
  'pink',
  'cyan',
  'yellow',
] as const;
export type RobotHue = (typeof ROBOT_HUES)[number];

export function robotHue(index: number): RobotHue {
  return ROBOT_HUES[((index % ROBOT_HUES.length) + ROBOT_HUES.length) % ROBOT_HUES.length];
}

const TOKENS = {
  background: '--background',
  grid: '--border',
  boundary: '--input',
  obstacle: '--muted',
  obstacleEdge: '--muted-foreground',
  text: '--foreground',
  textMuted: '--muted-foreground',
  accent: '--primary',
  pending: '--status-pending',
  completed: '--status-completed',
  failed: '--status-failed',
  error: '--destructive',
} as const;

export type Palette = Record<keyof typeof TOKENS, string> & {
  robots: Record<RobotHue, string>;
  font: string;
};

function resolve(probe: HTMLElement, token: string): string {
  probe.style.color = `var(${token})`;
  return getComputedStyle(probe).color;
}

function readPalette(probe: HTMLElement): Palette {
  const saved = probe.style.color;
  const base = Object.fromEntries(
    Object.entries(TOKENS).map(([key, token]) => [key, resolve(probe, token)]),
  ) as Record<keyof typeof TOKENS, string>;
  const robots = Object.fromEntries(
    ROBOT_HUES.map(hue => [hue, resolve(probe, `--robot-${hue}`)]),
  ) as Record<RobotHue, string>;
  probe.style.color = saved;
  return {...base, robots, font: getComputedStyle(probe).fontFamily};
}

/** Resolves token colors against `probe`, refreshing when the theme (class or OS scheme) flips. */
export function usePalette(probe: HTMLElement | null): Palette | null {
  const [palette, setPalette] = useState<Palette | null>(null);
  useEffect(() => {
    if (!probe) return;
    const update = () => setPalette(readPalette(probe));
    update();
    const media = window.matchMedia('(prefers-color-scheme: dark)');
    media.addEventListener('change', update);
    // next-themes toggles the `dark` class on <html>.
    const observer = new MutationObserver(update);
    observer.observe(document.documentElement, {attributes: true, attributeFilter: ['class', 'style']});
    return () => {
      media.removeEventListener('change', update);
      observer.disconnect();
    };
  }, [probe]);
  return palette;
}
