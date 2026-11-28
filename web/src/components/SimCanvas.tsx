// Draws the world, robots, goals and planned paths; doubles as the map-editor surface.
// In live view, robots glide between server updates (interpolated over the measured update
// interval) instead of jumping; replay, scrubbing and editing draw states exactly.

import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  type PointerEvent,
} from 'react';

import type {Editor} from '../editor';
import {normRect} from '../editor';
import {robotHue, usePalette, type Palette} from '../palette';
import type {Point, SimState} from '../types';

const PAD = 24;
/** Interpolate only small forward steps; bigger jumps (seek, new session) snap. */
const MAX_BLEND_STEPS = 50;

function lerpAngle(a: number, b: number, t: number): number {
  let d = b - a;
  while (d > Math.PI) d -= Math.PI * 2;
  while (d < -Math.PI) d += Math.PI * 2;
  return a + d * t;
}

/** `to` with robot poses moved `t` of the way from `from`. */
function blend(from: SimState, to: SimState, t: number): SimState {
  if (t >= 1 || from === to) return to;
  const prev = new Map(from.robots.map(r => [r.name, r]));
  return {
    ...to,
    robots: to.robots.map(r => {
      const p = prev.get(r.name);
      if (!p) return r;
      return {
        ...r,
        x: p.x + (r.x - p.x) * t,
        y: p.y + (r.y - p.y) * t,
        theta: lerpAngle(p.theta, r.theta, t),
      };
    }),
  };
}

function canBlend(from: SimState | null, to: SimState): from is SimState {
  if (!from) return false;
  const delta = to.step - from.step;
  if (delta <= 0 || delta > MAX_BLEND_STEPS) return false;
  if (from.robots.length !== to.robots.length) return false;
  return from.robots.every((r, i) => r.name === to.robots[i]?.name);
}

type View = {ox: number; oy: number; scale: number; width: number; height: number};

const styles: Record<string, CSSProperties> = {
  canvas: {
    display: 'block',
    width: '100%',
    height: '100%',
    touchAction: 'none',
  },
};

function computeView(state: SimState, w: number, h: number): View {
  const scale = Math.max(
    0.0001,
    Math.min((w - PAD * 2) / state.width, (h - PAD * 2) / state.height),
  );
  return {
    ox: (w - state.width * scale) / 2,
    oy: (h - state.height * scale) / 2,
    scale,
    width: state.width,
    height: state.height,
  };
}

function draw(
  ctx: CanvasRenderingContext2D,
  size: {w: number; h: number},
  state: SimState,
  pal: Palette,
  preview: {drag: [Point, Point] | null; hover: Point | null; tool: string; radius: number},
): View {
  const {w, h} = size;
  const view = computeView(state, w, h);
  const {scale} = view;
  const px = (x: number) => view.ox + x * scale;
  const py = (y: number) => view.oy + (state.height - y) * scale;

  ctx.fillStyle = pal.background;
  ctx.fillRect(0, 0, w, h);

  // Grid
  ctx.strokeStyle = pal.grid;
  ctx.lineWidth = 1;
  const gridStep = state.width > 20 ? 2 : 1;
  ctx.beginPath();
  for (let x = 0; x <= state.width + 1e-9; x += gridStep) {
    ctx.moveTo(px(x), py(0));
    ctx.lineTo(px(x), py(state.height));
  }
  for (let y = 0; y <= state.height + 1e-9; y += gridStep) {
    ctx.moveTo(px(0), py(y));
    ctx.lineTo(px(state.width), py(y));
  }
  ctx.stroke();

  ctx.strokeStyle = pal.boundary;
  ctx.lineWidth = 2;
  ctx.strokeRect(px(0), py(state.height), state.width * scale, state.height * scale);

  // Obstacles
  ctx.fillStyle = pal.obstacle;
  ctx.strokeStyle = pal.obstacleEdge;
  ctx.lineWidth = 1.5;
  for (const c of state.circles) {
    ctx.beginPath();
    ctx.arc(px(c.x), py(c.y), Math.max(1, c.radius * scale), 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  }
  for (const r of state.rects) {
    const x = px(r.x_min);
    const y = py(r.y_max);
    const rw = (r.x_max - r.x_min) * scale;
    const rh = (r.y_max - r.y_min) * scale;
    ctx.fillRect(x, y, rw, rh);
    ctx.strokeRect(x, y, rw, rh);
  }

  // Goals
  for (const t of state.tasks) {
    ctx.strokeStyle =
      t.status === 'completed'
        ? pal.completed
        : t.status === 'failed' || t.status === 'cancelled'
          ? pal.failed
          : pal.pending;
    ctx.lineWidth = 2;
    const s = 6;
    ctx.beginPath();
    ctx.moveTo(px(t.x) - s, py(t.y) - s);
    ctx.lineTo(px(t.x) + s, py(t.y) + s);
    ctx.moveTo(px(t.x) + s, py(t.y) - s);
    ctx.lineTo(px(t.x) - s, py(t.y) + s);
    ctx.stroke();
  }

  // Planned paths
  ctx.setLineDash([5, 5]);
  ctx.lineWidth = 1.5;
  ctx.globalAlpha = 0.55;
  for (const [name, path] of Object.entries(state.paths)) {
    if (!path || path.length < 2) continue;
    ctx.strokeStyle = pal.robots[robotHue(state.robot_index[name] ?? 0)];
    ctx.beginPath();
    ctx.moveTo(px(path[0][0]), py(path[0][1]));
    for (let i = 1; i < path.length; i++) ctx.lineTo(px(path[i][0]), py(path[i][1]));
    ctx.stroke();
  }
  ctx.setLineDash([]);
  ctx.globalAlpha = 1;

  // Driven trajectories (task replay)
  ctx.lineWidth = 2.5;
  ctx.lineJoin = 'round';
  for (const [name, trail] of Object.entries(state.trails ?? {})) {
    if (!trail || trail.length < 2) continue;
    ctx.strokeStyle = pal.robots[robotHue(state.robot_index[name] ?? 0)];
    ctx.beginPath();
    ctx.moveTo(px(trail[0][0]), py(trail[0][1]));
    for (let i = 1; i < trail.length; i++) ctx.lineTo(px(trail[i][0]), py(trail[i][1]));
    ctx.stroke();
  }

  // Robots
  ctx.font = `11px ${pal.font}`;
  for (const bot of state.robots) {
    const radius = Math.max(3, bot.radius * scale);
    ctx.beginPath();
    ctx.arc(px(bot.x), py(bot.y), radius, 0, Math.PI * 2);
    ctx.fillStyle = pal.robots[robotHue(bot.index)];
    ctx.fill();
    ctx.strokeStyle = pal.background;
    ctx.lineWidth = 2;
    ctx.stroke();

    ctx.beginPath();
    ctx.moveTo(px(bot.x), py(bot.y));
    ctx.lineTo(
      px(bot.x + Math.cos(bot.theta) * bot.radius * 1.5),
      py(bot.y + Math.sin(bot.theta) * bot.radius * 1.5),
    );
    ctx.strokeStyle = pal.text;
    ctx.lineWidth = 1.5;
    ctx.stroke();

    ctx.fillStyle = pal.text;
    ctx.fillText(bot.name, px(bot.x) + radius + 4, py(bot.y) - 4);
  }

  // Editor previews
  ctx.strokeStyle = pal.accent;
  ctx.lineWidth = 2;
  ctx.setLineDash([6, 4]);
  if (preview.drag && preview.tool === 'wall') {
    const r = normRect(preview.drag[0], preview.drag[1]);
    ctx.strokeRect(px(r.x_min), py(r.y_max), (r.x_max - r.x_min) * scale, (r.y_max - r.y_min) * scale);
  } else if (preview.hover && preview.tool === 'circle') {
    ctx.beginPath();
    ctx.arc(px(preview.hover.x), py(preview.hover.y), preview.radius * scale, 0, Math.PI * 2);
    ctx.stroke();
  }
  ctx.setLineDash([]);

  return view;
}

type Props = {
  state: SimState;
  editor: Editor | null;
  label: string;
  /** Following the live feed: smooth robot motion between updates. */
  isLive?: boolean;
};

export function SimCanvas({state, editor, label, isLive = false}: Props) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [canvasEl, setCanvasEl] = useState<HTMLCanvasElement | null>(null);
  const [size, setSize] = useState({w: 0, h: 0});
  const [drag, setDrag] = useState<[Point, Point] | null>(null);
  const [hover, setHover] = useState<Point | null>(null);
  const viewRef = useRef<View | null>(null);
  const palette = usePalette(canvasEl);
  const setRef = useCallback((el: HTMLCanvasElement | null) => {
    canvasRef.current = el;
    setCanvasEl(el);
  }, []);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const observer = new ResizeObserver(([entry]) => {
      const {width, height} = entry.contentRect;
      setSize({w: width, h: height});
    });
    observer.observe(canvas);
    return () => observer.disconnect();
  }, []);

  // Motion state lives in refs so animation frames do not re-render React.
  const motion = useRef<{
    from: SimState | null;
    to: SimState | null;
    start: number;
    duration: number;
    lastArrival: number;
  }>({from: null, to: null, start: 0, duration: 0, lastArrival: 0});
  const frameRef = useRef<number | null>(null);
  const reduceMotion = useRef(false);
  useEffect(() => {
    const m = window.matchMedia('(prefers-reduced-motion: reduce)');
    reduceMotion.current = m.matches;
    const on = () => (reduceMotion.current = m.matches);
    m.addEventListener('change', on);
    return () => m.removeEventListener('change', on);
  }, []);

  // A new state arrives: start a glide from wherever the robots are drawn now.
  useEffect(() => {
    const now = performance.now();
    const mo = motion.current;
    const shownNow = mo.to && mo.from ? blend(mo.from, mo.to, Math.min(1, (now - mo.start) / (mo.duration || 1))) : mo.to;
    const interval = mo.lastArrival ? now - mo.lastArrival : 0;
    mo.lastArrival = now;
    if (isLive && !editor && !reduceMotion.current && canBlend(shownNow, state)) {
      mo.from = shownNow;
      mo.duration = Math.min(250, Math.max(30, interval));
    } else {
      mo.from = state;
      mo.duration = 0;
    }
    mo.to = state;
    mo.start = now;
  }, [state, isLive, editor]);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !palette || size.w === 0 || size.h === 0) return;
    const dpr = window.devicePixelRatio || 1;
    canvas.width = Math.floor(size.w * dpr);
    canvas.height = Math.floor(size.h * dpr);
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    const preview = {
      drag: editor ? drag : null,
      hover: editor ? hover : null,
      tool: editor?.tool ?? '',
      radius: editor?.radius ?? 0,
    };
    const paint = () => {
      const mo = motion.current;
      const target = mo.to ?? state;
      const t = mo.duration ? Math.min(1, (performance.now() - mo.start) / mo.duration) : 1;
      const shownState = mo.from ? blend(mo.from, target, t) : target;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      viewRef.current = draw(ctx, size, shownState, palette, preview);
      frameRef.current = t < 1 ? requestAnimationFrame(paint) : null;
    };
    paint();
    return () => {
      if (frameRef.current !== null) cancelAnimationFrame(frameRef.current);
      frameRef.current = null;
    };
  }, [state, palette, size, drag, hover, editor]);

  const toWorld = (ev: PointerEvent<HTMLCanvasElement>): Point | null => {
    const view = viewRef.current;
    const canvas = canvasRef.current;
    if (!view || !canvas) return null;
    const rect = canvas.getBoundingClientRect();
    const x = (ev.clientX - rect.left - view.ox) / view.scale;
    const y = view.height - (ev.clientY - rect.top - view.oy) / view.scale;
    return {
      x: Math.min(view.width, Math.max(0, x)),
      y: Math.min(view.height, Math.max(0, y)),
    };
  };

  const onPointerDown = (ev: PointerEvent<HTMLCanvasElement>) => {
    if (!editor) return;
    const raw = toWorld(ev);
    if (!raw) return;
    if (editor.tool === 'erase') {
      editor.eraseAt(raw);
      return;
    }
    const p = editor.snap(raw);
    if (editor.tool === 'circle') {
      editor.addCircle(p);
      return;
    }
    ev.currentTarget.setPointerCapture(ev.pointerId);
    setDrag([p, p]);
  };

  const onPointerMove = (ev: PointerEvent<HTMLCanvasElement>) => {
    if (!editor) return;
    const raw = toWorld(ev);
    if (!raw) return;
    const p = editor.snap(raw);
    setHover(p);
    if (drag) setDrag([drag[0], p]);
  };

  const onPointerUp = (ev: PointerEvent<HTMLCanvasElement>) => {
    if (!editor || !drag) return;
    const raw = toWorld(ev);
    const end = raw ? editor.snap(raw) : drag[1];
    editor.addWall(drag[0], end);
    setDrag(null);
  };

  return (
    <canvas
      ref={setRef}
      role="img"
      aria-label={label}
      style={{...styles.canvas, cursor: editor ? 'crosshair' : 'default'}}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={() => setDrag(null)}
      onPointerLeave={() => setHover(null)}
    />
  );
}
