// Records live run frames in the browser and plays them back.

import {useCallback, useEffect, useState} from 'react';

import type {SimState} from './types';

const MAX_FRAMES = 5000;

export type Replay = {
  frameCount: number;
  isActive: boolean;
  isPlaying: boolean;
  index: number;
  speed: number;
  /** The frame to draw: a recorded one while replaying, else the live state. */
  current: SimState | null;
  seek: (index: number) => void;
  goLive: () => void;
  step: (delta: number) => void;
  togglePlay: () => void;
  restart: () => void;
  setSpeed: (speed: number) => void;
};

export function useReplay(live: SimState | null): Replay {
  const [frames, setFrames] = useState<SimState[]>([]);
  const [isActive, setIsActive] = useState(false);
  const [wantsPlay, setWantsPlay] = useState(false);
  const [index, setIndex] = useState(0);
  const [speed, setSpeed] = useState(1);
  const [lastLive, setLastLive] = useState<SimState | null>(null);

  // Record each new live frame (adjusting state during render, not in an effect).
  if (live !== lastLive) {
    setLastLive(live);
    if (live && live.mode === 'run') {
      setFrames(prev => {
        const last = prev.at(-1);
        if (last && last.step === live.step) return prev;
        // A new session, or a jump back in time: start a fresh recording.
        const isNewTimeline =
          last && (live.step < last.step || last.session?.id !== live.session?.id);
        const base = isNewTimeline ? [] : prev;
        const next = [...base, live];
        return next.length > MAX_FRAMES ? next.slice(next.length - MAX_FRAMES) : next;
      });
    }
  }

  const frameCount = frames.length;
  const lastIndex = Math.max(0, frameCount - 1);
  // Playback stops by itself on the last recorded frame.
  const isPlaying = isActive && wantsPlay && index < lastIndex;

  useEffect(() => {
    if (!isPlaying) return;
    const timer = window.setInterval(() => setIndex(i => i + 1), 100 / speed);
    return () => window.clearInterval(timer);
  }, [isPlaying, speed]);

  const clamp = useCallback((i: number) => Math.max(0, Math.min(lastIndex, i)), [lastIndex]);

  const seek = useCallback(
    (i: number) => {
      setIsActive(true);
      setWantsPlay(false);
      setIndex(clamp(i));
    },
    [clamp],
  );

  const step = useCallback(
    (delta: number) => {
      setIsActive(true);
      setWantsPlay(false);
      setIndex(i => clamp(i + delta));
    },
    [clamp],
  );

  const togglePlay = useCallback(() => {
    if (!frameCount) return;
    if (!isActive || (!isPlaying && index >= lastIndex)) setIndex(0);
    setIsActive(true);
    setWantsPlay(!isPlaying);
  }, [frameCount, isActive, isPlaying, index, lastIndex]);

  const restart = useCallback(() => {
    if (!frameCount) return;
    setIsActive(true);
    setIndex(0);
    setWantsPlay(true);
  }, [frameCount]);

  const goLive = useCallback(() => {
    setIsActive(false);
    setWantsPlay(false);
  }, []);

  const current = isActive ? (frames[Math.min(index, lastIndex)] ?? live) : live;

  return {
    frameCount,
    isActive,
    isPlaying,
    index: Math.min(index, lastIndex),
    speed,
    current,
    seek,
    goLive,
    step,
    togglePlay,
    restart,
    setSpeed,
  };
}
