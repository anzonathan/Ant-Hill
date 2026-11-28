// Replay: scrub and play back the frames recorded in this browser, or pick a task to
// replay its movement and state changes.

import {Pause, Play, Radio, RotateCcw, StepBack, StepForward} from 'lucide-react';

import {IconButton} from '@/components/kit/icon-button';
import {Section} from '@/components/kit/section';
import {Badge} from '@/components/ui/badge';
import {Button} from '@/components/ui/button';
import {Slider} from '@/components/ui/slider';
import {ToggleGroup, ToggleGroupItem} from '@/components/ui/toggle-group';
import {cn} from '@/lib/utils';

import type {Replay} from '../../replay';
import type {SimState, TaskSummary} from '../../types';
import {TaskList} from '../TaskPanels';

const SPEEDS = ['0.5', '1', '2', '4'];

type Props = {
  state?: SimState | null;
  replay: Replay;
  tasks: TaskSummary[];
  onSelectTask: (id: string) => void;
};

export function ReplayPanel({replay, tasks: taskHistory, onSelectTask}: Props) {
  const lastFrame = Math.max(0, replay.frameCount - 1);
  const hasFrames = replay.frameCount > 0;
  const frame = replay.isActive ? replay.index : lastFrame;

  return (
    <div className="flex flex-col gap-6 p-4">
      <Section
        title="Replay"
        action={
          <Badge
            variant="outline"
            className={cn(
              'gap-1.5 font-mono text-[10px] uppercase',
              !replay.isActive && 'border-[var(--status-completed)]',
            )}
          >
            <span
              className={cn(
                'size-1.5',
                replay.isActive ? 'bg-primary' : 'bg-[var(--status-completed)] motion-safe:animate-pulse',
              )}
            />
            {replay.isActive ? 'Replaying' : 'Live'}
          </Badge>
        }
      >
        <div className="flex items-center gap-3">
          <Slider
            aria-label="Frame"
            value={[frame]}
            min={0}
            max={Math.max(1, lastFrame)}
            step={1}
            disabled={!hasFrames}
            onValueChange={([v]) => replay.seek(v)}
          />
          <span className="w-20 shrink-0 text-right font-mono text-[11px] text-muted-foreground tabular-nums">
            {hasFrames ? `${frame + 1} / ${replay.frameCount}` : '0 / 0'}
          </span>
        </div>
        <div className="flex items-center gap-0.5">
          <IconButton
            label="Back to live"
            variant={replay.isActive ? 'outline' : 'ghost'}
            disabled={!replay.isActive}
            onClick={replay.goLive}
          >
            <Radio />
          </IconButton>
          <IconButton label="Previous frame" disabled={!hasFrames} onClick={() => replay.step(-1)}>
            <StepBack />
          </IconButton>
          <IconButton
            label={replay.isPlaying ? 'Pause replay' : 'Play replay'}
            tooltip={replay.isPlaying ? 'Pause' : 'Play'}
            variant="default"
            size="icon"
            className="mx-1"
            disabled={!hasFrames}
            onClick={replay.togglePlay}
          >
            {replay.isPlaying ? <Pause /> : <Play />}
          </IconButton>
          <IconButton label="Next frame" disabled={!hasFrames} onClick={() => replay.step(1)}>
            <StepForward />
          </IconButton>
          <Button
            size="sm"
            variant="ghost"
            className="ml-auto"
            disabled={!hasFrames}
            onClick={replay.restart}
          >
            <RotateCcw />
            From start
          </Button>
        </div>
        <ToggleGroup
          type="single"
          variant="outline"
          size="sm"
          aria-label="Replay speed"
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
        <p className="text-xs text-muted-foreground">
          {replay.isActive
            ? `Replaying frame ${replay.index + 1}${replay.isPlaying ? ' (playing)' : ''}`
            : `Recording live frames (${replay.frameCount} captured)`}
        </p>
      </Section>

      <Section title="Task replay" action={<span className="text-xs text-muted-foreground">Pick a task</span>}>
        <TaskList tasks={taskHistory} onSelect={onSelectTask} />
      </Section>

    </div>
  );
}
