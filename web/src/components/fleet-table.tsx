// Tabbed tables under the map (shadcn dashboard-01 "data table" position):
// agents, tasks, checkpoints and recorded commands.

import type {ReactNode} from 'react';
import {Gamepad2, Play} from 'lucide-react';

import {StatusDot} from '@/components/kit/status-dot';
import {Badge} from '@/components/ui/badge';
import {Button} from '@/components/ui/button';
import {Table, TableBody, TableCell, TableHead, TableHeader, TableRow} from '@/components/ui/table';
import {Tabs, TabsContent, TabsList, TabsTrigger} from '@/components/ui/tabs';
import {useSessionActions} from '@/hooks/use-session-actions';
import {describeCommand, seconds} from '@/lib/session';

import {robotHue} from '../palette';
import {statusLabel, statusVariant} from '../taskStatus';
import type {SimState, TaskSummary} from '../types';

function Frame({children}: {children: ReactNode}) {
  return (
    <div className="scrollbar-thin max-h-[420px] overflow-auto border">
      <Table>{children}</Table>
    </div>
  );
}

function Head({cols}: {cols: (string | [string, string])[]}) {
  return (
    <TableHeader className="sticky top-0 z-10 bg-muted">
      <TableRow>
        {cols.map(c => {
          const [label, cls] = Array.isArray(c) ? c : [c, ''];
          return (
            <TableHead key={label} className={`font-mono text-[11px] tracking-wider uppercase ${cls}`}>
              {label}
            </TableHead>
          );
        })}
      </TableRow>
    </TableHeader>
  );
}

function Empty({cols, text}: {cols: number; text: string}) {
  return (
    <TableRow>
      <TableCell colSpan={cols} className="h-20 text-center text-muted-foreground">
        {text}
      </TableCell>
    </TableRow>
  );
}

export function FleetTable({
  state,
  tasks,
  onSelectTask,
  onDrive,
}: {
  state: SimState | null;
  tasks: TaskSummary[];
  onSelectTask: (id: string) => void;
  onDrive: (robot: string) => void;
}) {
  const session = state?.session ?? null;
  const {act} = useSessionActions(session);
  const robots = state?.robots ?? [];
  const ordered = [...tasks].sort((a, b) => b.start_t - a.start_t);
  const goto = (step: number) => void act('goto', {step}, {key: 'goto', quiet: true});

  return (
    <Tabs defaultValue="agents" className="w-full flex-col justify-start gap-4 px-4 lg:px-6">
      <TabsList>
        <TabsTrigger value="agents">
          Agents <Badge variant="secondary">{robots.length}</Badge>
        </TabsTrigger>
        <TabsTrigger value="tasks">
          Tasks <Badge variant="secondary">{tasks.length}</Badge>
        </TabsTrigger>
        <TabsTrigger value="checkpoints">
          Checkpoints <Badge variant="secondary">{session?.checkpoints.length ?? 0}</Badge>
        </TabsTrigger>
        <TabsTrigger value="commands">
          Commands <Badge variant="secondary">{session?.commands.length ?? 0}</Badge>
        </TabsTrigger>
      </TabsList>

      <TabsContent value="agents">
        <Frame>
          <Head cols={['Agent', 'Status', 'Task', ['Position', 'text-right'], ['Heading', 'text-right'], ['', 'w-0']]} />
          <TableBody>
            {robots.length ? (
              robots.map(r => {
                const driven = state?.teleop?.includes(r.name);
                return (
                  <TableRow key={r.name}>
                    <TableCell className="font-medium">
                      <span className="flex items-center gap-2">
                        <span aria-hidden className="size-2.5 rounded-full" style={{background: `var(--robot-${robotHue(r.index)})`}} />
                        {r.name}
                      </span>
                    </TableCell>
                    <TableCell>
                      <Badge variant="outline" className="gap-1.5 px-1.5 font-mono text-[11px] text-muted-foreground uppercase">
                        <StatusDot
                          variant={driven ? 'accent' : r.task_id ? 'success' : 'neutral'}
                          label={driven ? 'driven' : r.task_id ? 'busy' : 'idle'}
                        />
                        {driven ? 'Driven' : r.task_id ? 'Busy' : 'Idle'}
                      </Badge>
                    </TableCell>
                    <TableCell className="font-mono text-xs">{r.task_id ?? '—'}</TableCell>
                    <TableCell className="text-right font-mono text-xs tabular-nums">
                      ({r.x.toFixed(2)}, {r.y.toFixed(2)})
                    </TableCell>
                    <TableCell className="text-right font-mono text-xs tabular-nums">
                      {Math.round((r.theta * 180) / Math.PI)}°
                    </TableCell>
                    <TableCell>
                      <Button size="xs" variant="ghost" onClick={() => onDrive(r.name)}>
                        <Gamepad2 /> Drive
                      </Button>
                    </TableCell>
                  </TableRow>
                );
              })
            ) : (
              <Empty cols={6} text="No agents yet." />
            )}
          </TableBody>
        </Frame>
      </TabsContent>

      <TabsContent value="tasks">
        <Frame>
          <Head cols={['Task', 'Robot', 'Status', ['Started', 'text-right'], ['Duration', 'text-right'], ['', 'w-0']]} />
          <TableBody>
            {ordered.length ? (
              ordered.map(t => (
                <TableRow key={t.id}>
                  <TableCell className="font-mono text-xs">{t.id}</TableCell>
                  <TableCell>{t.robot}</TableCell>
                  <TableCell>
                    <Badge variant="outline" className="gap-1.5 px-1.5 font-mono text-[11px] text-muted-foreground uppercase">
                      <StatusDot variant={statusVariant(t.status)} label={statusLabel(t.status)} isPulsing={t.status === 'in_progress'} />
                      {statusLabel(t.status)}
                    </Badge>
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs tabular-nums">{seconds(t.start_t)}</TableCell>
                  <TableCell className="text-right font-mono text-xs tabular-nums">
                    {t.end_t !== null ? seconds(t.end_t - t.start_t) : '—'}
                  </TableCell>
                  <TableCell>
                    <Button size="xs" variant="ghost" onClick={() => onSelectTask(t.id)}>
                      <Play /> Replay
                    </Button>
                  </TableCell>
                </TableRow>
              ))
            ) : (
              <Empty cols={6} text="No tasks yet." />
            )}
          </TableBody>
        </Frame>
      </TabsContent>

      <TabsContent value="checkpoints">
        <Frame>
          <Head cols={['Checkpoint', ['Time', 'text-right'], ['Step', 'text-right'], ['', 'w-0']]} />
          <TableBody>
            {session?.checkpoints.length ? (
              session.checkpoints.map(c => (
                <TableRow key={c.id} data-state={c.step === session.step ? 'selected' : undefined}>
                  <TableCell className="font-medium">{c.label}</TableCell>
                  <TableCell className="text-right font-mono text-xs tabular-nums">{seconds(c.sim_time)}</TableCell>
                  <TableCell className="text-right font-mono text-xs tabular-nums">{c.step}</TableCell>
                  <TableCell>
                    <Button size="xs" variant="ghost" onClick={() => goto(c.step)}>
                      <Play /> Go
                    </Button>
                  </TableCell>
                </TableRow>
              ))
            ) : (
              <Empty cols={4} text="No checkpoints yet. Mark one in Timeline." />
            )}
          </TableBody>
        </Frame>
      </TabsContent>

      <TabsContent value="commands">
        <Frame>
          <Head cols={['Command', 'Type', 'State', ['Time', 'text-right'], ['', 'w-0']]} />
          <TableBody>
            {session?.commands.length ? (
              session.commands.map((c, i) => (
                <TableRow key={`${c.step}-${i}`}>
                  <TableCell className="font-mono text-xs">{describeCommand(c)}</TableCell>
                  <TableCell className="font-mono text-xs text-muted-foreground">{c.name}</TableCell>
                  <TableCell>
                    <Badge variant="outline" className="gap-1.5 px-1.5 font-mono text-[11px] text-muted-foreground uppercase">
                      <StatusDot variant={c.is_applied ? 'success' : 'neutral'} label={c.is_applied ? 'applied' : 'upcoming'} />
                      {c.is_applied ? 'Applied' : 'Upcoming'}
                    </Badge>
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs tabular-nums">
                    {seconds(c.step * session.dt)}
                  </TableCell>
                  <TableCell>
                    <Button size="xs" variant="ghost" onClick={() => goto(c.step)}>
                      <Play /> Go
                    </Button>
                  </TableCell>
                </TableRow>
              ))
            ) : (
              <Empty cols={5} text="Chat commands that move robots are recorded here." />
            )}
          </TableBody>
        </Frame>
      </TabsContent>
    </Tabs>
  );
}
