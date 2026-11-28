// Timeline: scrub the recording, play / pause, jump between checkpoints, set the speed,
// and review the recorded commands. The server re-simulates deterministically, so every
// step can be revisited (anthill/session.py).

import {useState} from 'react';
import {
  Bookmark,
  ChevronFirst,
  ChevronLast,
  Loader2,
  Pause,
  Play,
  SkipBack,
  SkipForward,
  Trash2,
} from 'lucide-react';

import {IconButton} from '@/components/kit/icon-button';
import {ListRow} from '@/components/kit/list-row';
import {FoldSection} from '@/components/kit/section';
import {StatusDot} from '@/components/kit/status-dot';
import {Button} from '@/components/ui/button';
import {Input} from '@/components/ui/input';
import {Slider} from '@/components/ui/slider';
import {ToggleGroup, ToggleGroupItem} from '@/components/ui/toggle-group';
import {Tooltip, TooltipContent, TooltipTrigger} from '@/components/ui/tooltip';
import {useSessionActions} from '@/hooks/use-session-actions';
import {describeCommand, seconds} from '@/lib/session';
import {cn} from '@/lib/utils';

import type {SessionView} from '../../types';
import {PanelEmpty} from './PanelEmpty';

const SPEEDS = ['0.25', '0.5', '1', '2', '4', '8'];

export function TimelinePanel({session}: {session: SessionView | null}) {
  const {act, busy} = useSessionActions(session);
  const [scrub, setScrub] = useState<number | null>(null);
  const [checkpointLabel, setCheckpointLabel] = useState('');

  if (!session) return <PanelEmpty title="Timeline" />;

  const dt = session.dt;
  const end = Math.max(session.end_step, session.step);
  const shownStep = Math.min(scrub ?? session.step, end);
  const isPaused = session.status !== 'running';
  const checkpoints = session.checkpoints;
  const prevCheckpoint = [...checkpoints].reverse().find(c => c.step < session.step);
  const nextCheckpoint = checkpoints.find(c => c.step > session.step);
  const applied = session.commands.filter(c => c.is_applied).length;
  const goto = (step: number) => void act('goto', {step}, {key: 'goto', quiet: true});
  const mark = () => {
    void act('checkpoint', {label: checkpointLabel});
    setCheckpointLabel('');
  };

  return (
    <div className="flex flex-col">
      <div className="flex flex-col gap-3 border-b px-4 py-4">
        <div className="flex items-baseline justify-between font-mono text-[11px] text-muted-foreground tabular-nums">
          <span className={cn('text-foreground transition-colors', scrub !== null && 'text-primary')}>
            {seconds(shownStep * dt)} · step {shownStep}
          </span>
          <span>/ {seconds(end * dt)}</span>
        </div>
        <div className="relative py-1">
          <Slider
            aria-label="Mission timeline"
            value={[shownStep]}
            min={0}
            max={Math.max(1, end)}
            step={1}
            onValueChange={([v]) => setScrub(v)}
            onValueCommit={([v]) => {
              setScrub(null);
              goto(v);
            }}
          />
          {/* Checkpoint ticks: click to jump. */}
          <div className="pointer-events-none absolute inset-x-0 -bottom-1.5 h-2">
            {checkpoints.map(c => (
              <Tooltip key={c.id}>
                <TooltipTrigger asChild>
                  <button
                    type="button"
                    aria-label={`Go to checkpoint ${c.label}`}
                    onClick={() => goto(c.step)}
                    className={cn(
                      'pointer-events-auto absolute top-0 h-2 w-1 -translate-x-1/2 bg-muted-foreground/60 transition-colors hover:bg-primary',
                      c.step === session.step && 'bg-primary',
                    )}
                    style={{left: `${(c.step / Math.max(1, end)) * 100}%`}}
                  />
                </TooltipTrigger>
                <TooltipContent>{`${c.label} · ${seconds(c.sim_time)}`}</TooltipContent>
              </Tooltip>
            ))}
          </div>
        </div>
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-0.5">
            <IconButton label="Go to start" onClick={() => goto(0)}>
              <ChevronFirst />
            </IconButton>
            <IconButton
              label="Previous checkpoint"
              tooltip={prevCheckpoint ? `Previous checkpoint: ${prevCheckpoint.label}` : 'No earlier checkpoint'}
              disabled={!prevCheckpoint}
              onClick={() => prevCheckpoint && goto(prevCheckpoint.step)}
            >
              <SkipBack />
            </IconButton>
            <IconButton
              label={isPaused ? 'Run' : 'Pause'}
              tooltip={isPaused ? (session.is_replaying ? 'Replay from here' : 'Run') : 'Pause'}
              variant="default"
              size="icon"
              className="mx-1"
              disabled={session.status === 'editing' || busy === 'playpause'}
              onClick={() => void act(isPaused ? 'resume' : 'pause', {}, {key: 'playpause', quiet: true})}
            >
              {busy === 'playpause' ? <Loader2 className="animate-spin" /> : isPaused ? <Play /> : <Pause />}
            </IconButton>
            <IconButton
              label="Next checkpoint"
              tooltip={nextCheckpoint ? `Next checkpoint: ${nextCheckpoint.label}` : 'No later checkpoint'}
              disabled={!nextCheckpoint}
              onClick={() => nextCheckpoint && goto(nextCheckpoint.step)}
            >
              <SkipForward />
            </IconButton>
            <IconButton label="Go to end of recording" disabled={session.step >= end} onClick={() => goto(end)}>
              <ChevronLast />
            </IconButton>
          </div>
          {busy === 'goto' && <Loader2 className="size-4 animate-spin text-muted-foreground" aria-label="Seeking" />}
        </div>
        <ToggleGroup
          type="single"
          variant="outline"
          size="sm"
          aria-label="Simulation speed"
          className="w-full"
          value={String(session.speed)}
          onValueChange={v => v && void act('speed', {speed: Number(v)}, {quiet: true})}
        >
          {SPEEDS.map(s => (
            <ToggleGroupItem key={s} value={s} className="flex-1 font-mono text-xs">
              {s}×
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
        <p className="text-xs text-muted-foreground">
          Jumping re-simulates to that step and pauses. Press Run to replay the recorded commands from
          there. A new chat command while replaying replaces everything recorded after it.
        </p>
      </div>

      <div className="flex flex-col px-4">
        <FoldSection id="checkpoints" title="Checkpoints" meta={checkpoints.length || undefined}>
          <form
            className="flex gap-1.5"
            onSubmit={e => {
              e.preventDefault();
              mark();
            }}
          >
            <Input
              aria-label="Checkpoint name"
              placeholder={`Step ${session.step}`}
              value={checkpointLabel}
              onChange={e => setCheckpointLabel(e.target.value)}
              className="h-8"
            />
            <Button type="submit" size="sm" variant="outline" disabled={busy === 'checkpoint'}>
              {busy === 'checkpoint' ? <Loader2 className="animate-spin" /> : <Bookmark />}
              Mark
            </Button>
          </form>
          {checkpoints.length ? (
            <ul className="-mx-2">
              {checkpoints.map(c => (
                <ListRow
                  key={c.id}
                  start={<Bookmark className="size-3.5 text-muted-foreground" />}
                  title={c.label}
                  description={`${seconds(c.sim_time)} · step ${c.step}`}
                  isSelected={c.step === session.step}
                  onClick={() => goto(c.step)}
                  end={
                    <IconButton
                      label={`Delete ${c.label}`}
                      tooltip="Delete checkpoint"
                      size="icon-xs"
                      className="opacity-0 transition-opacity group-hover:opacity-100 focus-visible:opacity-100"
                      onClick={() => void act('delete_checkpoint', {id: c.id}, {quiet: true})}
                    >
                      <Trash2 />
                    </IconButton>
                  }
                />
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">No checkpoints yet. Mark one to come back to this moment.</p>
          )}
        </FoldSection>

        <FoldSection id="commands" title="Recorded commands" meta={`${applied}/${session.commands.length}`}>
          {session.commands.length ? (
            <ul className="-mx-2">
              {session.commands.map((c, i) => (
                <ListRow
                  key={`${c.step}-${i}`}
                  start={
                    <StatusDot variant={c.is_applied ? 'success' : 'neutral'} label={c.is_applied ? 'applied' : 'upcoming'} />
                  }
                  title={describeCommand(c)}
                  description={`${seconds(c.step * dt)} · step ${c.step} · ${c.name}`}
                  onClick={() => goto(c.step)}
                />
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">Chat commands that move robots are recorded here.</p>
          )}
        </FoldSection>
      </div>
    </div>
  );
}
