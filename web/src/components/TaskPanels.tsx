// Task list (in the run panel) and the single-task replay panel.

import {ArrowLeft, ChevronsLeft, ChevronsRight, CircleAlert, Pause, Play, StepBack, StepForward} from 'lucide-react';

import {IconButton} from '@/components/kit/icon-button';
import {ListRow} from '@/components/kit/list-row';
import {Section} from '@/components/kit/section';
import {StatGrid} from '@/components/kit/stat-grid';
import {StatusDot} from '@/components/kit/status-dot';
import {Button} from '@/components/ui/button';
import {Slider} from '@/components/ui/slider';
import {ToggleGroup, ToggleGroupItem} from '@/components/ui/toggle-group';

import type {TaskReplay} from '../taskReplay';
import {statusLabel, statusVariant} from '../taskStatus';
import type {TaskSummary} from '../types';

function seconds(t: number): string {
  return `${t.toFixed(1)} s`;
}

/** Newest first; the run panel's "Tasks" section. */
export function TaskList({tasks, onSelect}: {tasks: TaskSummary[]; onSelect: (id: string) => void}) {
  if (!tasks.length) return <p className="text-sm text-muted-foreground">No tasks yet.</p>;
  const ordered = [...tasks].sort((a, b) => b.start_t - a.start_t);
  return (
    <ul className="-mx-2">
      {ordered.map(task => (
        <ListRow
          key={task.id}
          start={
            <StatusDot
              variant={statusVariant(task.status)}
              label={statusLabel(task.status)}
              isPulsing={task.status === 'in_progress'}
            />
          }
          title={`${task.id} · ${task.robot}`}
          description={`${statusLabel(task.status)} · ${
            task.end_t !== null ? seconds(task.end_t - task.start_t) : `started ${seconds(task.start_t)}`
          }`}
          end={
            <Play className="size-3.5 text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100" />
          }
          onClick={() => onSelect(task.id)}
        />
      ))}
    </ul>
  );
}

const SPEEDS = ['0.5', '1', '2', '4'];

export function TaskReplayPanel({
  replay,
  taskId,
  onClose,
}: {
  replay: TaskReplay;
  taskId: string;
  onClose: () => void;
}) {
  const task = replay.task;
  const sample = task?.samples[replay.index];
  const hasSamples = replay.sampleCount > 0;
  const lastIndex = Math.max(0, replay.sampleCount - 1);

  return (
    <div className="flex h-full min-h-0 flex-col animate-in fade-in-0 slide-in-from-left-2 duration-200">
      <div className="shrink-0 border-b px-3 py-2">
        <Button size="sm" variant="ghost" onClick={onClose}>
          <ArrowLeft />
          Back to live
        </Button>
      </div>
      <div className="scrollbar-thin flex min-h-0 flex-1 flex-col gap-6 overflow-y-auto p-4">
        <div className="flex flex-col gap-1">
          <p className="font-mono text-[11px] tracking-wider text-primary uppercase">Task replay</p>
          <h2 className="text-lg font-bold tracking-tight">{`Task ${taskId}`}</h2>
          {task && (
            <p className="text-sm text-muted-foreground">
              {`${task.robot} · ${task.kind === 'command' ? 'chat command' : 'initial goal'} · goal (${task.goal[0].toFixed(2)}, ${task.goal[1].toFixed(2)})`}
            </p>
          )}
          {replay.error && (
            <p className="flex items-center gap-1.5 text-sm text-destructive">
              <CircleAlert className="size-4" />
              {replay.error}
            </p>
          )}
        </div>

        <StatGrid
          items={[
            [
              'State',
              <span key="s" className="flex items-center gap-1.5">
                <StatusDot variant={statusVariant(replay.status)} label={statusLabel(replay.status)} />
                {statusLabel(replay.status)}
              </span>,
            ],
            ['Time', task ? `${seconds(replay.t)} (+${seconds(replay.t - task.start_t)})` : '–'],
            ['Position', sample ? `(${sample[1].toFixed(2)}, ${sample[2].toFixed(2)})` : '–'],
            ['Sample', hasSamples ? `${Math.min(replay.index, lastIndex) + 1} / ${replay.sampleCount}` : '–'],
          ]}
        />

        <Section title="Timeline">
          <Slider
            aria-label="Task timeline"
            value={[Math.min(replay.index, lastIndex)]}
            min={0}
            max={Math.max(1, lastIndex)}
            step={1}
            disabled={!hasSamples}
            onValueChange={([v]) => replay.seek(v)}
          />
          <div className="flex items-center gap-0.5">
            <IconButton label="Previous state change" disabled={!hasSamples} onClick={replay.prevEvent}>
              <ChevronsLeft />
            </IconButton>
            <IconButton label="Step back" disabled={!hasSamples} onClick={() => replay.step(-1)}>
              <StepBack />
            </IconButton>
            <IconButton
              label={replay.isPlaying ? 'Pause' : 'Play'}
              variant="default"
              size="icon"
              className="mx-1"
              disabled={!hasSamples}
              onClick={replay.togglePlay}
            >
              {replay.isPlaying ? <Pause /> : <Play />}
            </IconButton>
            <IconButton label="Step forward" disabled={!hasSamples} onClick={() => replay.step(1)}>
              <StepForward />
            </IconButton>
            <IconButton label="Next state change" disabled={!hasSamples} onClick={replay.nextEvent}>
              <ChevronsRight />
            </IconButton>
          </div>
          <ToggleGroup
            type="single"
            variant="outline"
            size="sm"
            aria-label="Task replay speed"
            className="w-full"
            value={String(replay.speed)}
            onValueChange={v => v && replay.setSpeed(Number(v))}
          >
            {SPEEDS.map(s => (
              <ToggleGroupItem key={s} value={s} className="flex-1 font-mono text-xs">
                {s}×
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
          {replay.isFollowing && task?.status === 'in_progress' && (
            <p className="text-xs text-muted-foreground">Following the live task as it runs.</p>
          )}
        </Section>

        <Section title="State changes">
          {task ? (
            <ul className="-mx-2">
              {task.events.map((event, i) => (
                <ListRow
                  key={`${event.status}-${event.step}-${i}`}
                  start={<StatusDot variant={statusVariant(event.status)} label={statusLabel(event.status)} />}
                  title={statusLabel(event.status)}
                  description={`${seconds(event.t)} · step ${event.step}${event.detail ? ` · ${event.detail}` : ''}`}
                  isSelected={i === replay.currentEvent}
                  onClick={() => replay.jumpToEvent(i)}
                />
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">Loading…</p>
          )}
        </Section>
      </div>
    </div>
  );
}
