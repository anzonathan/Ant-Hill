import {useEffect, useState} from 'react';

import type {
  LlmStatus,
  MissionSummary,
  SimState,
  TaskDetail,
  TaskSummary,
  WorldMap,
} from './types';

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

/** One event from `POST /api/chat/stream` (see anthill/chat.py). */
export type ChatEvent =
  | {type: 'reasoning'; delta: string}
  | {type: 'content'; delta: string}
  | {
      type: 'tool';
      id: string;
      name: string;
      args: Record<string, unknown>;
      status: 'running' | 'complete' | 'error';
      detail: string;
    }
  | {type: 'notice'; message: string}
  | {type: 'error'; message: string}
  | {type: 'done'};

export type ChatTurn = {role: 'user' | 'assistant'; content: string};

/**
 * Streams a chat reply. Calls `onEvent` for every reasoning/content/tool event as it
 * arrives. Resolves when the stream ends; rejects on network errors or abort.
 */
export async function streamChat(
  message: string,
  history: ChatTurn[],
  onEvent: (event: ChatEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch('/api/chat/stream', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({message, history}),
    signal,
  });
  if (!res.ok || !res.body) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      detail = ((await res.json()) as ApiReply).response ?? detail;
    } catch {
      // non-JSON error page
    }
    onEvent({type: 'error', message: detail});
    onEvent({type: 'done'});
    return;
  }
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = '';
  for (;;) {
    const {value, done} = await reader.read();
    if (done) break;
    buffer += value;
    let sep = buffer.indexOf('\n\n');
    while (sep >= 0) {
      const block = buffer.slice(0, sep);
      buffer = buffer.slice(sep + 2);
      for (const line of block.split('\n')) {
        if (line.startsWith('data: ')) onEvent(JSON.parse(line.slice(6)) as ChatEvent);
      }
      sep = buffer.indexOf('\n\n');
    }
  }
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

export type LlmModels = {models: string[]; current: string | null; error?: string};

/** Models the configured provider (e.g. Ollama) offers, and the one in use. */
export async function fetchLlmModels(): Promise<LlmModels> {
  const res = await fetch('/api/llm-models', {cache: 'no-store'});
  const data = (await res.json()) as LlmModels;
  if (!res.ok) throw new Error(data.error ?? `${res.status} ${res.statusText}`);
  return data;
}

export const LLM_MODEL_EVENT = 'anthill:llm-model';

/** Switches the chat to `model` for the next message, and tells every picker. */
export async function setLlmModel(model: string): Promise<void> {
  await postJson('/api/llm-model', {model});
  window.dispatchEvent(new CustomEvent<string>(LLM_MODEL_EVENT, {detail: model}));
}

/** A robot model a session can spawn (see anthill/robots.py). */
export type RobotModel = {
  id: string;
  label: string;
  kind: 'builtin' | 'profile' | 'discovered' | 'uploaded';
  path: string | null;
  description: string;
};

/** A robot bridge address known from calibration.json (see anthill/backends/real.py). */
export type KnownRobot = {address: string; note: string};

/** One bridge's answer to `POST /api/robots/probe` (a zero-velocity command only). */
export type RobotProbe = {
  address: string;
  ok: boolean;
  battery_v: number | null;
  sonar_m: number | null;
  /** Already driven by the current session: reported from its link, not pinged. */
  live: boolean;
  error: string | null;
};

/** Robots listed in calibration.json, to add with one click in the New mission dialog. */
export function useKnownRobots(): KnownRobot[] {
  const [robots, setRobots] = useState<KnownRobot[]>([]);
  useEffect(() => {
    let isClosed = false;
    fetch('/api/robots', {cache: 'no-store'})
      .then(res => (res.ok ? (res.json() as Promise<{robots: KnownRobot[]}>) : null))
      .then(data => {
        if (!isClosed && data) setRobots(data.robots);
      })
      .catch(() => {});
    return () => {
      isClosed = true;
    };
  }, []);
  return robots;
}

/** Checks each robot's bridge answers; results come back in the order sent. */
export async function probeRobots(robots: string[]): Promise<RobotProbe[]> {
  const data = await postJson('/api/robots/probe', {robots});
  return data.robots as RobotProbe[];
}

/** A saved environment: a named map to start sessions from (see anthill/environments.py). */
export type Environment = {
  id: string;
  name: string;
  description: string;
  width: number;
  height: number;
  resolution: number;
  obstacles: number;
};

/** Saved environments from `GET /api/environments`; `refresh()` re-reads after a save. */
export function useEnvironments() {
  const [environments, setEnvironments] = useState<Environment[]>([]);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let isClosed = false;
    fetch('/api/environments', {cache: 'no-store'})
      .then(res => (res.ok ? (res.json() as Promise<{environments: Environment[]}>) : null))
      .then(data => {
        if (!isClosed && data) setEnvironments(data.environments);
      })
      .catch(() => {});
    return () => {
      isClosed = true;
    };
  }, [version]);
  return {environments, refresh: () => setVersion(v => v + 1)};
}

/** Robot models from `GET /api/robot-models`; `refresh()` re-reads after an upload. */
export function useRobotModels() {
  const [models, setModels] = useState<RobotModel[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    let isClosed = false;
    fetch('/api/robot-models', {cache: 'no-store'})
      .then(res => res.json() as Promise<{models: RobotModel[]}>)
      .then(data => {
        if (isClosed) return;
        setModels(data.models);
        setError(null);
      })
      .catch((err: unknown) => {
        if (!isClosed) setError(err instanceof Error ? err.message : String(err));
      });
    return () => {
      isClosed = true;
    };
  }, [version]);
  return {models, error, refresh: () => setVersion(v => v + 1)};
}

async function toBase64(file: File): Promise<string> {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = '';
  for (let i = 0; i < bytes.length; i += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  }
  return btoa(binary);
}

/** Uploads a URDF/MJCF and its meshes; the server compiles it before keeping it. */
export async function uploadRobotModel(name: string, files: File[]): Promise<RobotModel> {
  const payload = await Promise.all(
    files.map(async file => ({name: file.name, data: await toBase64(file)})),
  );
  const reply = await postJson('/api/robot-models', {name, files: payload});
  return reply.model as RobotModel;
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

/** Every task with its state-change timeline; refreshed every second. */
export function useTasks(isEnabled: boolean): TaskSummary[] {
  const [tasks, setTasks] = useState<TaskSummary[]>([]);
  useEffect(() => {
    if (!isEnabled) return;
    let isClosed = false;
    const load = () =>
      fetch('/api/tasks', {cache: 'no-store'})
        .then(res => (res.ok ? (res.json() as Promise<{tasks: TaskSummary[]}>) : null))
        .then(data => {
          if (!isClosed && data) setTasks(data.tasks);
        })
        .catch(() => {});
    void load();
    const timer = window.setInterval(load, 1000);
    return () => {
      isClosed = true;
      window.clearInterval(timer);
    };
  }, [isEnabled]);
  return tasks;
}

export async function fetchTask(id: string): Promise<TaskDetail> {
  const res = await fetch(`/api/tasks/${encodeURIComponent(id)}`, {cache: 'no-store'});
  if (!res.ok) throw new Error(`task ${id}: ${res.status}`);
  return (await res.json()) as TaskDetail;
}

export type SessionAction =
  | 'pause'
  | 'resume'
  | 'speed'
  | 'goto'
  | 'checkpoint'
  | 'delete_checkpoint'
  | 'rename'
  | 'save'
  | 'load'
  | 'new_session'
  | 'save_environment'
  | 'cancel_edit';

/** Runs a mission control (see anthill/session.py); rejects with the server's reason. */
export async function sessionAction(
  action: SessionAction,
  body: Record<string, unknown> = {},
): Promise<ApiReply> {
  return postJson(`/api/session/${action}`, body);
}

/** Saved missions; reloads when `refreshKey` changes. */
export function useMissions(refreshKey: unknown): {missions: MissionSummary[]; folder: string} {
  const [data, setData] = useState<{missions: MissionSummary[]; folder: string}>({
    missions: [],
    folder: '',
  });
  useEffect(() => {
    let isClosed = false;
    fetch('/api/missions', {cache: 'no-store'})
      .then(res => (res.ok ? (res.json() as Promise<{missions: MissionSummary[]; folder: string}>) : null))
      .then(next => {
        if (!isClosed && next) setData(next);
      })
      .catch(() => {});
    return () => {
      isClosed = true;
    };
  }, [refreshKey]);
  return data;
}
