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
