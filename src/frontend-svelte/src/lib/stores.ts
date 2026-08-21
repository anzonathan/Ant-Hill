import type { Writable } from 'svelte/store';
import { writable, get } from 'svelte/store';

/* ═══════════════════════════════════════════════════════════════════════════
   TYPES
   ═══════════════════════════════════════════════════════════════════════════ */

export interface Agent {
  id: string;
  x: number;
  y: number;
  goal_x: number | null;
  goal_y: number | null;
  goal_name: string | null;
  path: [number, number][];
  status: 'idle' | 'moving' | 'arrived';
  battery: number;
  speed: number;
  color: string;
  type: 'rover' | 'drone';
}

export interface Zone {
  x: number;
  y: number;
  color: string;
  label?: string;
  no_go?: boolean;
}

export interface Obstacle { x: number; y: number; }

export interface WorldState {
  agents: Record<string, Agent>;
  zones: Record<string, Zone>;
  obstacles: Obstacle[];
}

export interface TaskResult {
  agent: string;
  goal: string;
  status: 'dispatched' | 'rejected_no_go' | 'no_path';
}

export interface ChatMsg {
  id: string;
  type: 'user' | 'system' | 'thinking' | 'tasks' | 'error';
  content: string;
  timestamp: number;
}

/* ═══════════════════════════════════════════════════════════════════════════
   STORES
   ═══════════════════════════════════════════════════════════════════════════ */

export const theme: Writable<'dark' | 'light'> = writable('dark');
export const worldState: Writable<WorldState> = writable({ agents: {}, zones: {}, obstacles: [] });
export const chatMessages: Writable<ChatMsg[]> = writable([]);
export const isLoading: Writable<boolean> = writable(false);
export const llmStatus: Writable<{ status: string; model: string }> = writable({ status: 'connecting', model: '' });
export const showAgents: Writable<boolean> = writable(true);
export const showChat: Writable<boolean> = writable(true);

let ws: WebSocket | null = null;
let reconnectTimer: number;
let msgCounter = 0;

function genId(): string {
  return `msg_${Date.now()}_${++msgCounter}`;
}

/* ═══════════════════════════════════════════════════════════════════════════
   THEME
   ═══════════════════════════════════════════════════════════════════════════ */

export function toggleTheme() {
  theme.update(t => {
    const next = t === 'dark' ? 'light' : 'dark';
    document.documentElement.setAttribute('data-theme', next);
    localStorage.setItem('hive-theme', next);
    return next;
  });
}

export function initTheme() {
  const saved = localStorage.getItem('hive-theme') as 'dark' | 'light' | null;
  const mode = saved || 'dark';
  document.documentElement.setAttribute('data-theme', mode);
  theme.set(mode);
}

/* ═══════════════════════════════════════════════════════════════════════════
   WEBSOCKET
   ═══════════════════════════════════════════════════════════════════════════ */

export function connectWS() {
  if (ws?.readyState === WebSocket.OPEN) return;

  ws = new WebSocket(`ws://${window.location.host}/ws`);

  ws.onopen = () => {
    llmStatus.set({ status: 'connecting', model: '' });
    fetch('/llm/status')
      .then(r => r.json())
      .then(d => llmStatus.set(d))
      .catch(() => llmStatus.set({ status: 'error', model: '' }));
  };

  ws.onmessage = (e) => {
    const msg = JSON.parse(e.data);

    if (msg.type === 'state_update') {
      worldState.set({ agents: msg.agents, zones: msg.zones, obstacles: msg.obstacles });
    } else if (msg.type === 'llm_response') {
      isLoading.set(false);

      // System response
      chatMessages.update(m => [...m, {
        id: genId(),
        type: 'system',
        content: msg.content,
        timestamp: Date.now()
      }]);

      // Chain of thought
      if (msg.thinking) {
        chatMessages.update(m => [...m, {
          id: genId(),
          type: 'thinking',
          content: msg.thinking,
          timestamp: Date.now()
        }]);
      }

      // Task decomposition
      if (msg.tasks?.length > 0) {
        const lines = msg.tasks.map((t: TaskResult) => {
          const icon = t.status === 'dispatched' ? '✓' : t.status === 'rejected_no_go' ? '✕' : '⚠';
          return `${icon} ${t.agent} → ${t.goal}`;
        });
        chatMessages.update(m => [...m, {
          id: genId(),
          type: 'tasks',
          content: lines.join('\n'),
          timestamp: Date.now()
        }]);
      }
    }
  };

  ws.onclose = () => {
    clearTimeout(reconnectTimer);
    reconnectTimer = window.setTimeout(connectWS, 2000);
  };
}

export function sendCommand(text: string) {
  if (!ws || ws.readyState !== WebSocket.OPEN) return;

  chatMessages.update(m => [...m, {
    id: genId(),
    type: 'user',
    content: text,
    timestamp: Date.now()
  }]);

  isLoading.set(true);
  ws.send(JSON.stringify({ type: 'user_message', content: text }));
}
