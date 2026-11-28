// Headline numbers for the simulation (shadcn dashboard-01 "section cards").

import {Activity, Bookmark, Bot, Gauge} from 'lucide-react';

import {Badge} from '@/components/ui/badge';
import {Card, CardAction, CardDescription, CardFooter, CardHeader, CardTitle} from '@/components/ui/card';
import {seconds, sessionStatus} from '@/lib/session';

import type {SimState} from '../types';

export function SectionCards({state}: {state: SimState | null}) {
  const robots = state?.robots ?? [];
  const busy = robots.filter(r => r.task_id).length;
  const tasks = state?.tasks ?? [];
  const done = tasks.filter(t => t.status === 'completed').length;
  const failed = tasks.filter(t => t.status === 'failed' || t.status === 'cancelled').length;
  const pct = tasks.length ? Math.round((done / tasks.length) * 100) : 0;
  const session = state?.session;
  const status = session ? sessionStatus(session) : null;
  const end = session ? Math.max(session.end_step, session.step) : 0;

  return (
    <div className="grid grid-cols-1 gap-4 px-4 *:data-[slot=card]:bg-gradient-to-t *:data-[slot=card]:from-primary/5 *:data-[slot=card]:to-card *:data-[slot=card]:shadow-xs lg:px-6 @xl/main:grid-cols-2 @5xl/main:grid-cols-4 dark:*:data-[slot=card]:bg-card">
      <Card className="@container/card">
        <CardHeader>
          <CardDescription className="font-mono text-[11px] tracking-wider uppercase">Robots</CardDescription>
          <CardTitle className="text-2xl font-semibold tabular-nums @[250px]/card:text-3xl">
            {state ? robots.length : '–'}
          </CardTitle>
          <CardAction>
            <Badge variant="outline">
              <Bot />
              {busy} busy
            </Badge>
          </CardAction>
        </CardHeader>
        <CardFooter className="flex-col items-start gap-1.5 text-sm">
          <div className="line-clamp-1 font-medium">{robots.length - busy} idle</div>
          <div className="text-muted-foreground">
            {session ? `${session.config.agents} × ${session.config.embodiment} · ${session.config.backend}` : 'No session'}
          </div>
        </CardFooter>
      </Card>

      <Card className="@container/card">
        <CardHeader>
          <CardDescription className="font-mono text-[11px] tracking-wider uppercase">Tasks complete</CardDescription>
          <CardTitle className="text-2xl font-semibold tabular-nums @[250px]/card:text-3xl">
            {state ? `${done} / ${tasks.length}` : '–'}
          </CardTitle>
          <CardAction>
            <Badge variant="outline">
              <Activity />
              {pct}%
            </Badge>
          </CardAction>
        </CardHeader>
        <CardFooter className="flex-col items-start gap-1.5 text-sm">
          <div className="line-clamp-1 font-medium">{tasks.length - done - failed} in progress</div>
          <div className="text-muted-foreground">{failed ? `${failed} failed or cancelled` : 'No failures'}</div>
        </CardFooter>
      </Card>

      <Card className="@container/card">
        <CardHeader>
          <CardDescription className="font-mono text-[11px] tracking-wider uppercase">Sim time</CardDescription>
          <CardTitle className="text-2xl font-semibold tabular-nums @[250px]/card:text-3xl">
            {state ? seconds(state.sim_time) : '–'}
          </CardTitle>
          <CardAction>
            <Badge variant="outline">
              <Gauge />
              {session ? `${session.speed}×` : '–'}
            </Badge>
          </CardAction>
        </CardHeader>
        <CardFooter className="flex-col items-start gap-1.5 text-sm">
          <div className="line-clamp-1 font-medium tabular-nums">Step {state?.step ?? '–'}</div>
          <div className="text-muted-foreground tabular-nums">
            {session ? `Recorded to ${seconds(end * session.dt)}` : 'Not recording'}
          </div>
        </CardFooter>
      </Card>

      <Card className="@container/card">
        <CardHeader>
          <CardDescription className="font-mono text-[11px] tracking-wider uppercase">Mission</CardDescription>
          <CardTitle className="truncate text-2xl font-semibold @[250px]/card:text-3xl">
            {status?.short ?? '–'}
          </CardTitle>
          <CardAction>
            <Badge variant="outline">
              <Bookmark />
              {session?.checkpoints.length ?? 0}
            </Badge>
          </CardAction>
        </CardHeader>
        <CardFooter className="flex-col items-start gap-1.5 text-sm">
          <div className="line-clamp-1 font-medium">{session?.name ?? 'No mission'}</div>
          <div className="text-muted-foreground">
            {session ? (session.is_dirty ? 'Unsaved changes' : session.saved_file ? 'Saved' : 'Not saved yet') : '—'}
          </div>
        </CardFooter>
      </Card>
    </div>
  );
}
