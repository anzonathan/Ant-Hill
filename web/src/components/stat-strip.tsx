// Headline numbers for the simulation as one slim strip (replaces the large dashboard cards).

import type {ReactNode} from 'react';
import {Activity, Bookmark, Bot, Gauge, type LucideIcon} from 'lucide-react';

import {seconds, sessionStatus} from '@/lib/session';
import {cn} from '@/lib/utils';

import type {SimState} from '../types';

function Stat({
  icon: Icon,
  label,
  value,
  sub,
  truncate = false,
}: {
  icon: LucideIcon;
  label: string;
  value: ReactNode;
  sub?: ReactNode;
  truncate?: boolean;
}) {
  return (
    <div className="flex min-w-0 items-center gap-3 px-3 py-2.5 @5xl/main:px-4">
      <span className="grid size-8 shrink-0 place-items-center bg-muted text-muted-foreground">
        <Icon className="size-4" />
      </span>
      <div className="min-w-0">
        <p className="font-mono text-[10px] tracking-wider text-muted-foreground uppercase">{label}</p>
        <p className="flex min-w-0 items-baseline gap-2">
          <span className={cn('text-base leading-tight font-semibold tabular-nums', truncate ? 'truncate' : 'whitespace-nowrap')}>{value}</span>
          {sub && <span className="hidden truncate text-xs text-muted-foreground tabular-nums @6xl/main:inline">{sub}</span>}
        </p>
      </div>
    </div>
  );
}

export function StatStrip({state, className}: {state: SimState | null; className?: string}) {
  const robots = state?.robots ?? [];
  const busy = robots.filter(r => r.task_id).length;
  const tasks = state?.tasks ?? [];
  const done = tasks.filter(t => t.status === 'completed').length;
  const pct = tasks.length ? Math.round((done / tasks.length) * 100) : 0;
  const session = state?.session;
  const status = session ? sessionStatus(session) : null;

  return (
    <div
      className={cn(
        'grid grid-cols-2 border bg-card shadow-xs @2xl/main:grid-cols-4',
        '[&>*]:border-b [&>*:nth-child(odd)]:border-r @2xl/main:[&>*]:border-b-0 @2xl/main:[&>*:not(:last-child)]:border-r',
        className,
      )}
    >
      <Stat
        icon={Bot}
        label="Robots"
        value={state ? robots.length : '–'}
        sub={state ? `${busy} busy · ${robots.length - busy} idle` : undefined}
      />
      <Stat
        icon={Activity}
        label="Tasks complete"
        value={state ? `${done} / ${tasks.length}` : '–'}
        sub={state ? `${pct}%` : undefined}
      />
      <Stat
        icon={Gauge}
        label="Sim time"
        value={state ? seconds(state.sim_time) : '–'}
        sub={state ? `step ${state.step}${session ? ` · ${session.speed}×` : ''}` : undefined}
      />
      <Stat
        icon={Bookmark}
        label="Mission"
        truncate
        value={session?.name ?? '–'}
        sub={status ? `${status.short}${session?.is_dirty ? ' · unsaved' : ''}` : undefined}
      />
    </div>
  );
}
