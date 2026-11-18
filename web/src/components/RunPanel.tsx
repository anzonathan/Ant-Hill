import type {SVGProps} from 'react';

import {Button} from '@astryxdesign/core/Button';
import {Icon} from '@astryxdesign/core/Icon';
import {Stack} from '@astryxdesign/core/Layout';
import {List, ListItem} from '@astryxdesign/core/List';
import {MetadataList, MetadataListItem} from '@astryxdesign/core/MetadataList';
import {SegmentedControl, SegmentedControlItem} from '@astryxdesign/core/SegmentedControl';
import {Slider} from '@astryxdesign/core/Slider';
import {Heading, Text} from '@astryxdesign/core/Text';
import {
  BackwardIcon,
  ForwardIcon,
  PauseIcon,
  PlayIcon,
  SignalIcon,
} from '@heroicons/react/24/solid';

import {robotHue} from '../palette';
import type {Replay} from '../replay';
import type {SimState, TaskSummary} from '../types';
import {TaskList} from './TaskPanels';

function DotGlyph(props: SVGProps<SVGSVGElement>) {
  return (
    <svg viewBox="0 0 20 20" aria-hidden="true" {...props}>
      <circle cx="10" cy="10" r="6" fill="currentColor" />
    </svg>
  );
}

const SPEEDS = ['0.5', '1', '2', '4'];

type Props = {
  state: SimState | null;
  replay: Replay;
  tasks: TaskSummary[];
  onSelectTask: (id: string) => void;
};

export function RunPanel({state, replay, tasks: taskHistory, onSelectTask}: Props) {
  const tasks = state?.tasks ?? [];
  const done = tasks.filter(t => t.status === 'completed').length;
  const lastFrame = Math.max(0, replay.frameCount - 1);
  const hasFrames = replay.frameCount > 0;

  return (
    <Stack direction="vertical" gap={5} padding={4} isScrollable height="100%">
      <Stack direction="vertical" gap={2}>
        <Heading level={3}>Run</Heading>
        <MetadataList>
          <MetadataListItem label="Step">
            <Text hasTabularNumbers>{state ? state.step : '–'}</Text>
          </MetadataListItem>
          <MetadataListItem label="Sim time">
            <Text hasTabularNumbers>{state ? `${state.sim_time.toFixed(2)} s` : '–'}</Text>
          </MetadataListItem>
          <MetadataListItem label="Robots">
            <Text hasTabularNumbers>{state?.robots.length ?? '–'}</Text>
          </MetadataListItem>
          <MetadataListItem label="Tasks done">
            <Text hasTabularNumbers>{state ? `${done} / ${tasks.length}` : '–'}</Text>
          </MetadataListItem>
        </MetadataList>
      </Stack>

      <Stack direction="vertical" gap={3}>
        <Heading level={3}>Replay</Heading>
        <Slider
          label="Frame"
          value={replay.isActive ? replay.index : lastFrame}
          min={0}
          max={Math.max(1, lastFrame)}
          isDisabled={!hasFrames}
          valueDisplay="text"
          formatValue={v => `${v + 1} / ${replay.frameCount}`}
          onChange={(v: number) => replay.seek(v)}
        />
        <Stack direction="horizontal" gap={1}>
          <Button
            label="Back to live"
            icon={<Icon icon={SignalIcon} />}
            isIconOnly
            size="sm"
            variant={replay.isActive ? 'secondary' : 'ghost'}
            isDisabled={!replay.isActive}
            tooltip="Back to live"
            onClick={replay.goLive}
          />
          <Button
            label="Previous frame"
            icon={<Icon icon={BackwardIcon} />}
            isIconOnly
            size="sm"
            isDisabled={!hasFrames}
            tooltip="Previous frame"
            onClick={() => replay.step(-1)}
          />
          <Button
            label={replay.isPlaying ? 'Pause replay' : 'Play replay'}
            icon={<Icon icon={replay.isPlaying ? PauseIcon : PlayIcon} />}
            isIconOnly
            size="sm"
            isDisabled={!hasFrames}
            tooltip={replay.isPlaying ? 'Pause' : 'Play'}
            onClick={replay.togglePlay}
          />
          <Button
            label="Next frame"
            icon={<Icon icon={ForwardIcon} />}
            isIconOnly
            size="sm"
            isDisabled={!hasFrames}
            tooltip="Next frame"
            onClick={() => replay.step(1)}
          />
        </Stack>
        <SegmentedControl
          label="Replay speed"
          value={String(replay.speed)}
          onChange={v => replay.setSpeed(Number(v))}
          size="sm"
          layout="fill">
          {SPEEDS.map(s => (
            <SegmentedControlItem key={s} label={`${s}×`} value={s} />
          ))}
        </SegmentedControl>
        <Button
          label="Replay run from start"
          size="sm"
          width="100%"
          isDisabled={!hasFrames}
          onClick={replay.restart}
        />
        <Text type="supporting">
          {replay.isActive
            ? `Replaying frame ${replay.index + 1}${replay.isPlaying ? ' (playing)' : ''}`
            : `Recording live frames (${replay.frameCount} captured)`}
        </Text>
      </Stack>

      <Stack direction="vertical" gap={2}>
        <Heading level={3}>Tasks</Heading>
        <Text type="supporting">Pick a task to replay its movement and state changes.</Text>
        <TaskList tasks={taskHistory} onSelect={onSelectTask} />
      </Stack>

      <Stack direction="vertical" gap={2}>
        <Heading level={3}>Agents</Heading>
        {state && state.robots.length > 0 ? (
          <List>
            {state.robots.map(bot => (
              <ListItem
                key={bot.name}
                label={bot.name}
                startContent={<Icon icon={DotGlyph} color={robotHue(bot.index)} size="sm" />}
                endContent={
                  <Text type="supporting" maxLines={1}>
                    {bot.task_id ? bot.task_id : 'idle'}
                  </Text>
                }
              />
            ))}
          </List>
        ) : (
          <Text type="supporting">No agents yet.</Text>
        )}
      </Stack>
    </Stack>
  );
}
