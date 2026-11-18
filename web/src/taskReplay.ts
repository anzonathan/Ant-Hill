// Replays one task: the assigned robot's recorded trajectory and the task's state changes.

import {useCallback, useEffect, useMemo, useState} from 'react';

import {fetchTask} from './api';
import type {SimState, TaskDetail, TaskEventView} from './types';

/** Recorded samples are 10 Hz, so one sample per 100 ms plays back in real time. */
const SAMPLE_MS = 100;

export type TaskReplay = {
  task: TaskDetail | null;
  error: string | null;
  sampleCount: number;
  /** Index of the sample on screen. */
  index: number;
  /** True while pinned to the newest sample of a task that is still running. */
  isFollowing: boolean;
  isPlaying: boolean;
  speed: number;
  t: number;
  status: TaskEventView['status'];
  /** Sample index where each state change happens (same order as task.events). */
  eventIndexes: number[];
  /** The event on screen (last state change at or before the current time). */
  currentEvent: number;
  seek: (index: number) => void;
  step: (delta: number) => void;
  togglePlay: () => void;
  setSpeed: (speed: number) => void;
  jumpToEvent: (eventIndex: number) => void;
  prevEvent: () => void;
  nextEvent: () => void;
  frame: (base: SimState) => SimState | null;
};

export function useTaskReplay(taskId: string | null): TaskReplay {
  const [task, setTask] = useState<TaskDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [index, setIndex] = useState<number | null>(0);
  const [wantsPlay, setWantsPlay] = useState(false);
  const [speed, setSpeed] = useState(1);
  const [loadedId, setLoadedId] = useState<string | null>(null);

  // Reset when a different task is selected (during render, not in an effect).
  if (taskId !== loadedId) {
    setLoadedId(taskId);
    setTask(null);
    setError(null);
    setIndex(0);
    setWantsPlay(true);
  }

  const isActive = task?.status === 'in_progress';
  useEffect(() => {
    if (!taskId) return;
    let isClosed = false;
    const load = () =>
      fetchTask(taskId)
        .then(detail => {
          if (!isClosed) setTask(detail);
        })
        .catch((err: Error) => {
          if (!isClosed) setError(err.message);
        });
    void load();
    // A running task keeps growing: refresh it.
    const timer = isActive ? window.setInterval(load, 1000) : undefined;
    return () => {
      isClosed = true;
      window.clearInterval(timer);
    };
  }, [taskId, isActive]);

  const samples = useMemo(() => task?.samples ?? [], [task]);
  const sampleCount = samples.length;
  const last = Math.max(0, sampleCount - 1);
  const shown = index === null ? last : Math.min(index, last);
  const isPlaying = wantsPlay && shown < last;

  useEffect(() => {
    if (!isPlaying) return;
    const timer = window.setInterval(
      () => setIndex(i => (i === null ? null : i + 1)),
      SAMPLE_MS / speed,
    );
    return () => window.clearInterval(timer);
  }, [isPlaying, speed]);

  const eventIndexes = useMemo(() => {
    const events = task?.events ?? [];
    return events.map(e => {
      const i = samples.findIndex(s => s[0] >= e.t - 1e-9);
      return i < 0 ? last : i;
    });
  }, [task, samples, last]);

  const t = samples[shown]?.[0] ?? task?.start_t ?? 0;
  const events = task?.events ?? [];
  let currentEvent = 0;
  events.forEach((e, i) => {
    if (e.t <= t + 1e-9) currentEvent = i;
  });
  const status = events[currentEvent]?.status ?? 'pending';

  const seek = useCallback(
    (i: number) => {
      setWantsPlay(false);
      setIndex(Math.max(0, Math.min(last, i)));
    },
    [last],
  );
  const step = useCallback(
    (delta: number) => {
      setWantsPlay(false);
      setIndex(i => Math.max(0, Math.min(last, (i ?? last) + delta)));
    },
    [last],
  );
  const togglePlay = useCallback(() => {
    if (!isPlaying && shown >= last) setIndex(0);
    setWantsPlay(!isPlaying);
  }, [isPlaying, shown, last]);
  const jumpToEvent = useCallback(
    (e: number) => {
      const target = eventIndexes[e];
      if (target === undefined) return;
      setWantsPlay(false);
      // The newest state of a running task follows new samples.
      setIndex(isActive && e === eventIndexes.length - 1 ? null : target);
    },
    [eventIndexes, isActive],
  );
  const prevEvent = useCallback(() => {
    // From exactly on an event, go to the one before it.
    const onEvent = eventIndexes[currentEvent] === shown;
    jumpToEvent(Math.max(0, onEvent ? currentEvent - 1 : currentEvent));
  }, [eventIndexes, currentEvent, shown, jumpToEvent]);
  const nextEvent = useCallback(() => {
    if (currentEvent < eventIndexes.length - 1) jumpToEvent(currentEvent + 1);
    else seek(last);
  }, [currentEvent, eventIndexes.length, jumpToEvent, seek, last]);

  const frame = useCallback(
    (base: SimState): SimState | null => {
      if (!task || !sampleCount) return null;
      const s = samples[shown];
      const robotIndex = base.robot_index[task.robot] ?? 0;
      const live = base.robots.find(r => r.name === task.robot);
      return {
        ...base,
        mode: 'run',
        sim_time: s[0],
        robots: [
          {
            name: task.robot,
            x: s[1],
            y: s[2],
            theta: s[3],
            radius: live?.radius ?? 0.15,
            index: robotIndex,
            task_id: task.id,
            idle: status !== 'in_progress',
          },
        ],
        robot_index: {[task.robot]: robotIndex},
        tasks: [
          {
            id: task.id,
            x: task.goal[0],
            y: task.goal[1],
            status,
            assigned_to: task.robot,
          },
        ],
        paths: {[task.robot]: task.path},
        trails: {[task.robot]: samples.slice(0, shown + 1).map(p => [p[1], p[2]])},
      };
    },
    [task, sampleCount, samples, shown, status],
  );

  return {
    task,
    error,
    sampleCount,
    index: shown,
    isFollowing: index === null,
    isPlaying,
    speed,
    t,
    status,
    eventIndexes,
    currentEvent,
    seek,
    step,
    togglePlay,
    setSpeed,
    jumpToEvent,
    prevEvent,
    nextEvent,
    frame,
  };
}
