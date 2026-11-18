// Map-editor state: the world being drawn before a run starts (`anthill run --draw`).

import {useCallback, useEffect, useRef, useState} from 'react';

import {submitWorld} from './api';
import type {Point, Rect, SimState, WorldMap} from './types';

export type EditTool = 'wall' | 'circle' | 'erase';

const MAX_UNDO = 200;

function toWorldMap(source: Partial<WorldMap> & {width: number; height: number}): WorldMap {
  return {
    width: source.width,
    height: source.height,
    resolution: source.resolution && source.resolution > 0 ? source.resolution : 0.25,
    circles: (source.circles ?? []).map(c => ({...c})),
    rects: (source.rects ?? []).map(r => ({...r})),
  };
}

function nextName(prefix: string, list: {name: string}[]): string {
  const used = new Set(list.map(o => o.name));
  let i = list.length;
  while (used.has(`${prefix}_${i}`)) i++;
  return `${prefix}_${i}`;
}

export function normRect(a: Point, b: Point): Omit<Rect, 'name'> {
  return {
    x_min: Math.min(a.x, b.x),
    y_min: Math.min(a.y, b.y),
    x_max: Math.max(a.x, b.x),
    y_max: Math.max(a.y, b.y),
  };
}

function addRandom(world: WorldMap, n: number): WorldMap {
  const next = toWorldMap(world);
  const {width: W, height: H} = next;
  const margin = 0.3;
  let placed = 0;
  for (let attempts = 0; placed < n && attempts < n * 200; attempts++) {
    if (Math.random() < 0.5) {
      const radius = 0.15 + Math.random() * 0.35;
      const x = margin + radius + Math.random() * (W - 2 * (margin + radius));
      const y = margin + radius + Math.random() * (H - 2 * (margin + radius));
      if (next.circles.some(c => Math.hypot(x - c.x, y - c.y) < radius + c.radius + margin)) {
        continue;
      }
      next.circles.push({x, y, radius, name: nextName('circle', next.circles)});
    } else {
      const w = 0.3 + Math.random() * 0.7;
      const h = 0.3 + Math.random() * 0.7;
      const x = margin + Math.random() * (W - 2 * margin - w);
      const y = margin + Math.random() * (H - 2 * margin - h);
      const overlaps = next.rects.some(
        r =>
          !(
            x > r.x_max + margin ||
            x + w < r.x_min - margin ||
            y > r.y_max + margin ||
            y + h < r.y_min - margin
          ),
      );
      if (overlaps) continue;
      next.rects.push({
        x_min: x,
        y_min: y,
        x_max: x + w,
        y_max: y + h,
        name: nextName('rect', next.rects),
      });
    }
    placed++;
  }
  return next;
}

export function parseMapFile(text: string): WorldMap {
  const data = JSON.parse(text) as Partial<WorldMap>;
  if (!(typeof data.width === 'number' && data.width > 0) ||
      !(typeof data.height === 'number' && data.height > 0)) {
    throw new Error('missing width/height');
  }
  return toWorldMap(data as WorldMap);
}

export type Editor = {
  world: WorldMap | null;
  tool: EditTool;
  setTool: (tool: EditTool) => void;
  radius: number;
  setRadius: (radius: number) => void;
  isSnapping: boolean;
  setIsSnapping: (value: boolean) => void;
  canUndo: boolean;
  snap: (p: Point) => Point;
  addCircle: (p: Point) => void;
  addWall: (a: Point, b: Point) => void;
  eraseAt: (p: Point) => void;
  addRandom: () => void;
  clear: () => void;
  undo: () => void;
  load: (map: WorldMap) => void;
  start: () => Promise<void>;
};

/** Tracks the editable world while the server is in edit mode. */
export function useEditor(state: SimState | null): Editor {
  const [world, setWorld] = useState<WorldMap | null>(null);
  const [tool, setTool] = useState<EditTool>('wall');
  const [radius, setRadius] = useState(0.3);
  const [isSnapping, setIsSnapping] = useState(true);
  const [undoDepth, setUndoDepth] = useState(0);
  const undoStack = useRef<WorldMap[]>([]);
  // Set after "Start run" until the server leaves edit mode, so the editor
  // does not reopen from a stale edit snapshot while the run is set up.
  const [isAwaitingRun, setIsAwaitingRun] = useState(false);
  const [seenMode, setSeenMode] = useState<SimState['mode'] | undefined>(undefined);

  // React to server mode switches during render (no effect needed).
  const mode = state?.mode;
  if (state && mode !== seenMode) {
    setSeenMode(mode);
    if (mode === 'edit') {
      if (!isAwaitingRun) setWorld(toWorldMap(state));
    } else {
      setIsAwaitingRun(false);
      setWorld(null);
    }
  }

  // Mirror of `world` so rapid edits (several per frame) build on each other.
  const worldRef = useRef<WorldMap | null>(null);
  useEffect(() => {
    worldRef.current = world;
  }, [world]);

  const edit = useCallback((fn: (w: WorldMap) => WorldMap) => {
    const current = worldRef.current;
    if (!current) return;
    undoStack.current.push(current);
    if (undoStack.current.length > MAX_UNDO) undoStack.current.shift();
    setUndoDepth(undoStack.current.length);
    const next = fn(current);
    worldRef.current = next;
    setWorld(next);
  }, []);

  const snap = useCallback(
    (p: Point): Point => {
      if (!isSnapping || !world) return p;
      const res = world.resolution;
      return {x: Math.round(p.x / res) * res, y: Math.round(p.y / res) * res};
    },
    [isSnapping, world],
  );

  const addCircle = useCallback(
    (p: Point) =>
      edit(w => ({
        ...w,
        circles: [...w.circles, {...p, radius, name: nextName('circle', w.circles)}],
      })),
    [edit, radius],
  );

  const addWall = useCallback(
    (a: Point, b: Point) =>
      edit(w => {
        const r = normRect(a, b);
        // A bare click makes a one-cell wall instead of a zero-area one.
        if (r.x_max - r.x_min < w.resolution) r.x_max = Math.min(w.width, r.x_min + w.resolution);
        if (r.y_max - r.y_min < w.resolution) r.y_max = Math.min(w.height, r.y_min + w.resolution);
        return {...w, rects: [...w.rects, {...r, name: nextName('wall', w.rects)}]};
      }),
    [edit],
  );

  const eraseAt = useCallback(
    (p: Point) => {
      if (!world) return;
      const ci = world.circles.findLastIndex(c => Math.hypot(p.x - c.x, p.y - c.y) <= c.radius);
      if (ci >= 0) {
        edit(w => ({...w, circles: w.circles.filter((_, i) => i !== ci)}));
        return;
      }
      const ri = world.rects.findLastIndex(
        r => p.x >= r.x_min && p.x <= r.x_max && p.y >= r.y_min && p.y <= r.y_max,
      );
      if (ri >= 0) edit(w => ({...w, rects: w.rects.filter((_, i) => i !== ri)}));
    },
    [edit, world],
  );

  const undo = useCallback(() => {
    const previous = undoStack.current.pop();
    setUndoDepth(undoStack.current.length);
    if (previous) setWorld(previous);
  }, []);

  const start = useCallback(async () => {
    if (!world) return;
    setIsAwaitingRun(true);
    try {
      await submitWorld(world);
      setWorld(null);
      undoStack.current = [];
      setUndoDepth(0);
    } catch (err) {
      setIsAwaitingRun(false);
      throw err;
    }
  }, [world]);

  return {
    world,
    tool,
    setTool,
    radius,
    setRadius,
    isSnapping,
    setIsSnapping,
    canUndo: undoDepth > 0,
    snap,
    addCircle,
    addWall,
    eraseAt,
    addRandom: () => edit(w => addRandom(w, 5)),
    clear: () => edit(w => ({...w, circles: [], rects: []})),
    undo,
    load: map => edit(() => toWorldMap(map)),
    start,
  };
}

/** Wraps the edited world in a SimState so the canvas can draw it. */
export function worldAsState(world: WorldMap): SimState {
  return {
    mode: 'edit',
    step: 0,
    sim_time: 0,
    ...world,
    robots: [],
    robot_index: {},
    tasks: [],
    paths: {},
  };
}
