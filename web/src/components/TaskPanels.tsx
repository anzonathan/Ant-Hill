// Task list (in the run panel) and the single-task replay panel.

import {Button} from '@astryxdesign/core/Button';
import {Icon} from '@astryxdesign/core/Icon';
import {Stack, StackItem} from '@astryxdesign/core/Layout';
import {List, ListItem} from '@astryxdesign/core/List';
import {MetadataList, MetadataListItem} from '@astryxdesign/core/MetadataList';
import {SegmentedControl, SegmentedControlItem} from '@astryxdesign/core/SegmentedControl';
import {Slider} from '@astryxdesign/core/Slider';
import {StatusDot} from '@astryxdesign/core/StatusDot';
import {Heading, Text} from '@astryxdesign/core/Text';
import {
  ArrowLeftIcon,
  BackwardIcon,
  ChevronDoubleLeftIcon,
  ChevronDoubleRightIcon,
  ForwardIcon,
  PauseIcon,
  PlayIcon,
} from '@heroicons/react/24/solid';

import type {TaskReplay} from '../taskReplay';
import {statusLabel, statusVariant} from '../taskStatus';
import type {TaskSummary} from '../types';

function seconds(t: number): string {
  return `${t.toFixed(1)} s`;
}

/** Newest first; the run panel's "Tasks" section. */
export function TaskList({
  tasks,
  onSelect,
}: {
  tasks: TaskSummary[];
  onSelect: (id: string) => void;
}) {
  if (!tasks.length) return <Text type="supporting">No tasks yet.</Text>;
  const ordered = [...tasks].sort((a, b) => b.start_t - a.start_t);
  return (
    <List>
      {ordered.map(task => (
        <ListItem
          key={task.id}
          label={`${task.id} · ${task.robot}`}
          description={`${statusLabel(task.status)} · ${
            task.end_t !== null
              ? seconds(task.end_t - task.start_t)
              : `started ${seconds(task.start_t)}`
          }`}
          startContent={
            <StatusDot
              variant={statusVariant(task.status)}
              label={statusLabel(task.status)}
              isPulsing={task.status === 'in_progress'}
            />
          }
          endContent={<Text type="supporting">Replay</Text>}
          onClick={() => onSelect(task.id)}
        />
      ))}
    </List>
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
    <Stack direction="vertical" height="100%">
      <StackItem size="fill" isScrollable>
        <Stack direction="vertical" gap={5} padding={4}>
          <Stack direction="vertical" gap={2}>
            <Button
              label="Back to live"
              size="sm"
              variant="ghost"
              icon={<Icon icon={ArrowLeftIcon} />}
              onClick={onClose}
            />
            <Heading level={3}>{`Task ${taskId}`}</Heading>
            {task && (
              <Text type="supporting">
                {`${task.robot} · ${task.kind === 'command' ? 'chat command' : 'initial goal'} · goal (${task.goal[0].toFixed(2)}, ${task.goal[1].toFixed(2)})`}
              </Text>
            )}
            {replay.error && (
              <Stack direction="horizontal" gap={1.5} align="center">
                <Icon icon="error" color="error" size="sm" />
                <Text type="supporting">{replay.error}</Text>
              </Stack>
            )}
          </Stack>

          <MetadataList>
            <MetadataListItem label="State">
              <Stack direction="horizontal" gap={1.5} align="center">
                <StatusDot
                  variant={statusVariant(replay.status)}
                  label={statusLabel(replay.status)}
                />
                <Text>{statusLabel(replay.status)}</Text>
              </Stack>
            </MetadataListItem>
            <MetadataListItem label="Time">
              <Text hasTabularNumbers>
                {task ? `${seconds(replay.t)} (+${seconds(replay.t - task.start_t)})` : '–'}
              </Text>
            </MetadataListItem>
            <MetadataListItem label="Position">
              <Text hasTabularNumbers>
                {sample ? `(${sample[1].toFixed(2)}, ${sample[2].toFixed(2)})` : '–'}
              </Text>
            </MetadataListItem>
          </MetadataList>

          <Stack direction="vertical" gap={3}>
            <Slider
              label="Task timeline"
              value={replay.index}
              min={0}
              max={Math.max(1, lastIndex)}
              isDisabled={!hasSamples}
              valueDisplay="text"
              formatValue={v => `${Math.min(v, lastIndex) + 1} / ${replay.sampleCount}`}
              onChange={(v: number) => replay.seek(v)}
            />
            <Stack direction="horizontal" gap={1} wrap="wrap">
              <Button
                label="Previous state change"
                icon={<Icon icon={ChevronDoubleLeftIcon} />}
                isIconOnly
                size="sm"
                tooltip="Previous state change"
                isDisabled={!hasSamples}
                onClick={replay.prevEvent}
              />
              <Button
                label="Previous sample"
                icon={<Icon icon={BackwardIcon} />}
                isIconOnly
                size="sm"
                tooltip="Step back"
                isDisabled={!hasSamples}
                onClick={() => replay.step(-1)}
              />
              <Button
                label={replay.isPlaying ? 'Pause' : 'Play'}
                icon={<Icon icon={replay.isPlaying ? PauseIcon : PlayIcon} />}
                isIconOnly
                size="sm"
                tooltip={replay.isPlaying ? 'Pause' : 'Play'}
                isDisabled={!hasSamples}
                onClick={replay.togglePlay}
              />
              <Button
                label="Next sample"
                icon={<Icon icon={ForwardIcon} />}
                isIconOnly
                size="sm"
                tooltip="Step forward"
                isDisabled={!hasSamples}
                onClick={() => replay.step(1)}
              />
              <Button
                label="Next state change"
                icon={<Icon icon={ChevronDoubleRightIcon} />}
                isIconOnly
                size="sm"
                tooltip="Next state change"
                isDisabled={!hasSamples}
                onClick={replay.nextEvent}
              />
            </Stack>
            <SegmentedControl
              label="Task replay speed"
              value={String(replay.speed)}
              onChange={v => replay.setSpeed(Number(v))}
              size="sm"
              layout="fill">
              {SPEEDS.map(s => (
                <SegmentedControlItem key={s} label={`${s}×`} value={s} />
              ))}
            </SegmentedControl>
            {replay.isFollowing && task?.status === 'in_progress' && (
              <Text type="supporting">Following the live task as it runs.</Text>
            )}
          </Stack>

          <Stack direction="vertical" gap={2}>
            <Heading level={3}>State changes</Heading>
            {task ? (
              <List>
                {task.events.map((event, i) => (
                  <ListItem
                    key={`${event.status}-${event.step}-${i}`}
                    label={statusLabel(event.status)}
                    description={`${seconds(event.t)} · step ${event.step}${event.detail ? ` · ${event.detail}` : ''}`}
                    isSelected={i === replay.currentEvent}
                    startContent={
                      <StatusDot
                        variant={statusVariant(event.status)}
                        label={statusLabel(event.status)}
                      />
                    }
                    onClick={() => replay.jumpToEvent(i)}
                  />
                ))}
              </List>
            ) : (
              <Text type="supporting">Loading…</Text>
            )}
          </Stack>
        </Stack>
      </StackItem>
    </Stack>
  );
}
