// Display helpers for sessions and recordings.

import type {DotVariant} from '@/components/kit/status-dot';

import type {RecordedCommand, SessionView} from '../types';

export function seconds(value: number): string {
  return `${value.toFixed(1)} s`;
}

export function describeCommand(command: RecordedCommand): string {
  const {robot, x, y} = command.args as {robot?: string; x?: number; y?: number};
  if (command.name === 'move_robot') {
    return `${robot ?? '?'} → (${Number(x).toFixed(2)}, ${Number(y).toFixed(2)})`;
  }
  if (command.name === 'stop_robot') return `stop ${robot ?? '?'}`;
  return command.name;
}

export function sessionStatus(session: SessionView): {label: string; short: string; variant: DotVariant} {
  if (session.status === 'editing') return {label: 'Drawing a new map', short: 'Editing', variant: 'neutral'};
  if (session.status === 'paused') {
    return {
      label: session.is_replaying ? 'Paused (in recording)' : 'Paused',
      short: 'Paused',
      variant: 'warning',
    };
  }
  return session.is_replaying
    ? {label: 'Replaying recording', short: 'Replaying', variant: 'accent'}
    : {label: 'Recording live', short: 'Live', variant: 'success'};
}
