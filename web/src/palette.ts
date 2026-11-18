// Colors for the canvas, resolved from Astryx tokens so they follow the theme and dark mode.

import {useEffect, useState} from 'react';

/** Robot hues, shared with the agent list (`<Icon color=...>`) so both match. */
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
  background: '--color-background-surface',
  grid: '--color-border',
  boundary: '--color-border-emphasized',
  obstacle: '--color-background-muted',
  obstacleEdge: '--color-border-emphasized',
  text: '--color-text-primary',
  textMuted: '--color-text-secondary',
  accent: '--color-accent',
  pending: '--color-warning',
  completed: '--color-success',
  failed: '--color-error',
  error: '--color-error',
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
    ROBOT_HUES.map(hue => [hue, resolve(probe, `--color-icon-${hue}`)]),
  ) as Record<RobotHue, string>;
  probe.style.color = saved;
  return {...base, robots, font: getComputedStyle(probe).fontFamily};
}

/** Resolves token colors against `probe`, refreshing when the OS color scheme flips. */
export function usePalette(probe: HTMLElement | null): Palette | null {
  const [palette, setPalette] = useState<Palette | null>(null);
  useEffect(() => {
    if (!probe) return;
    const update = () => setPalette(readPalette(probe));
    update();
    const media = window.matchMedia('(prefers-color-scheme: dark)');
    media.addEventListener('change', update);
    return () => media.removeEventListener('change', update);
  }, [probe]);
  return palette;
}
