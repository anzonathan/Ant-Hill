// Shapes served by the FastAPI backend (anthill/server.py, anthill/viewer.py).

export type Circle = {x: number; y: number; radius: number; name: string};

export type Rect = {
  x_min: number;
  y_min: number;
  x_max: number;
  y_max: number;
  name: string;
};

export type Robot = {
  name: string;
  x: number;
  y: number;
  theta: number;
  radius: number;
  index: number;
  task_id: string | null;
  idle: boolean;
};

export type TaskStatus = 'pending' | 'in_progress' | 'completed' | 'failed' | string;

export type TaskView = {
  id: string;
  x: number;
  y: number;
  status: TaskStatus;
  assigned_to: string | null;
};

export type SimState = {
  mode: 'run' | 'edit';
  step: number;
  sim_time: number;
  width: number;
  height: number;
  resolution?: number;
  circles: Circle[];
  rects: Rect[];
  robots: Robot[];
  robot_index: Record<string, number>;
  tasks: TaskView[];
  paths: Record<string, [number, number][]>;
  /** Driven trajectories, drawn solid (task replay). */
  trails?: Record<string, [number, number][]>;
  /** Map editor opened from the mission panel (can be cancelled). */
  cancellable?: boolean;
  /** The current mission session (web app runs only). */
  session?: SessionView;
  /** Robots currently driven by the keyboard. */
  teleop?: string[];
};

export type Checkpoint = {id: number; step: number; sim_time: number; label: string};

export type RecordedCommand = {
  step: number;
  name: string;
  args: Record<string, unknown>;
  source: string;
  is_applied: boolean;
};

/** Mission state pushed with every frame (anthill/session.py MissionRunner.session_view). */
export type SessionView = {
  id: number;
  name: string;
  status: 'running' | 'paused' | 'editing';
  /** Behind the end of the recording: running replays recorded commands. */
  is_replaying: boolean;
  step: number;
  sim_time: number;
  end_step: number;
  dt: number;
  speed: number;
  checkpoints: Checkpoint[];
  commands: RecordedCommand[];
  saved_file: string | null;
  is_dirty: boolean;
  notice: string | null;
  config: {
    agents: number;
    embodiment: string;
    seed: number;
    backend?: 'sim2d' | 'mujoco' | 'real';
    /** backend "real": one bridge address ("host:port") per robot, in ant order. */
    robots?: string[];
    world?: {width: number; height: number; resolution: number};
  };
};

export type MissionSummary = {
  file: string;
  name: string;
  saved_at: string | null;
  agents: number;
  embodiment: string;
  seed: number;
  end_step: number;
  commands: number;
  checkpoints: number;
};

export type TaskEventView = {status: TaskStatus | 'cancelled'; step: number; t: number; detail: string};

export type TaskSummary = {
  id: string;
  robot: string;
  kind: 'task' | 'command';
  goal: [number, number];
  status: TaskStatus | 'cancelled';
  start_t: number;
  end_t: number | null;
  events: TaskEventView[];
  sample_count: number;
};

export type TaskDetail = TaskSummary & {
  path: [number, number][];
  /** [t, x, y, theta] */
  samples: [number, number, number, number][];
};

export type WorldMap = {
  width: number;
  height: number;
  resolution: number;
  circles: Circle[];
  rects: Rect[];
};

export type LlmStatus = {
  enabled: boolean;
  connected: boolean;
  model: string | null;
  error: string | null;
};

export type Point = {x: number; y: number};
