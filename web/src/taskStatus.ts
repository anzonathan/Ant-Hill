// Display helpers for task states.

import type {TaskEventView} from './types';

type DotVariant = 'success' | 'warning' | 'error' | 'accent' | 'neutral';

export function statusVariant(status: TaskEventView['status']): DotVariant {
  switch (status) {
    case 'completed':
      return 'success';
    case 'failed':
      return 'error';
    case 'cancelled':
      return 'neutral';
    case 'in_progress':
      return 'accent';
    default:
      return 'warning';
  }
}

export function statusLabel(status: TaskEventView['status']): string {
  return status === 'in_progress' ? 'in progress' : String(status);
}
