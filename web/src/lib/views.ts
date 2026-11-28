// The Simulation views shown in the sidebar.

import {
  Clock,
  FolderOpen,
  Gamepad2,
  History,
  LayoutDashboard,
  PencilRuler,
  type LucideIcon,
} from 'lucide-react';

export type View = 'overview' | 'timeline' | 'missions' | 'replay' | 'drive' | 'editor';

export const VIEWS: {id: View; title: string; icon: LucideIcon; description: string}[] = [
  {id: 'overview', title: 'Overview', icon: LayoutDashboard, description: 'The colony at a glance'},
  {id: 'timeline', title: 'Timeline', icon: Clock, description: 'Playback, checkpoints and recorded commands'},
  {id: 'missions', title: 'Missions', icon: FolderOpen, description: 'Save, open and start sessions'},
  {id: 'replay', title: 'Replay', icon: History, description: 'Recorded frames and task replays'},
  {id: 'drive', title: 'Drive', icon: Gamepad2, description: 'Keyboard control of one robot'},
  {id: 'editor', title: 'Map editor', icon: PencilRuler, description: 'Draw obstacles, then start the run'},
];
