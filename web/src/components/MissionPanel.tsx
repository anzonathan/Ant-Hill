// Mission panel: start sessions, control the recording, jump to any step, keep
// checkpoints, and save / load missions. The server re-simulates deterministically,
// so every step of the recording can be revisited (anthill/session.py).

import {useState} from 'react';

import {AlertDialog} from '@astryxdesign/core/AlertDialog';
import {Button} from '@astryxdesign/core/Button';
import {Collapsible} from '@astryxdesign/core/Collapsible';
import {FileInput} from '@astryxdesign/core/FileInput';
import {Icon} from '@astryxdesign/core/Icon';
import {Stack} from '@astryxdesign/core/Layout';
import {List, ListItem} from '@astryxdesign/core/List';
import {MetadataList, MetadataListItem} from '@astryxdesign/core/MetadataList';
import {NumberInput} from '@astryxdesign/core/NumberInput';
import {SegmentedControl, SegmentedControlItem} from '@astryxdesign/core/SegmentedControl';
import {Slider} from '@astryxdesign/core/Slider';
import {StatusDot} from '@astryxdesign/core/StatusDot';
import {Heading, Text} from '@astryxdesign/core/Text';
import {TextInput} from '@astryxdesign/core/TextInput';
import {
  ArrowDownTrayIcon,
  BookmarkIcon,
  ChevronDoubleLeftIcon,
  ChevronDoubleRightIcon,
  ForwardIcon,
  BackwardIcon,
  PauseIcon,
  PlayIcon,
  TrashIcon,
} from '@heroicons/react/24/solid';

import {sessionAction, useMissions} from '../api';
import type {SessionAction} from '../api';
import type {RecordedCommand, SessionView} from '../types';

const SPEEDS = ['0.25', '0.5', '1', '2', '4', '8'];

type Confirm = {
  title: string;
  description: string;
  actionLabel: string;
  run: () => Promise<void>;
};

type Props = {session: SessionView | null};

function seconds(value: number): string {
  return `${value.toFixed(1)} s`;
}

function describeCommand(command: RecordedCommand): string {
  const {robot, x, y} = command.args as {robot?: string; x?: number; y?: number};
  if (command.name === 'move_robot') {
    return `${robot ?? '?'} → (${Number(x).toFixed(2)}, ${Number(y).toFixed(2)})`;
  }
  if (command.name === 'stop_robot') return `stop ${robot ?? '?'}`;
  return command.name;
}

function statusOf(session: SessionView): {
  label: string;
  variant: 'success' | 'warning' | 'accent' | 'neutral';
} {
  if (session.status === 'editing') return {label: 'Drawing a new map', variant: 'neutral'};
  if (session.status === 'paused') {
    return {label: session.is_replaying ? 'Paused (in recording)' : 'Paused', variant: 'warning'};
  }
  return session.is_replaying
    ? {label: 'Replaying recording', variant: 'accent'}
    : {label: 'Recording live', variant: 'success'};
}

export function MissionPanel({session}: Props) {
  const [message, setMessage] = useState<{text: string; isError: boolean} | null>(null);
  const [savedCount, setSavedCount] = useState(0);
  const {missions, folder} = useMissions(savedCount);
  const [confirm, setConfirm] = useState<Confirm | null>(null);

  const [nameDraft, setNameDraft] = useState(session?.name ?? '');
  const [syncedName, setSyncedName] = useState(session?.name);
  if (session?.name !== syncedName) {
    setSyncedName(session?.name);
    setNameDraft(session?.name ?? '');
  }
  const [scrub, setScrub] = useState<number | null>(null);
  const [checkpointLabel, setCheckpointLabel] = useState('');
  const [isCommandsOpen, setIsCommandsOpen] = useState(false);

  const [agents, setAgents] = useState(session?.config.agents ?? 4);
  const [seed, setSeed] = useState(session?.config.seed ?? 42);
  const [embodiment, setEmbodiment] = useState(session?.config.embodiment ?? 'point');
  const [mapSource, setMapSource] = useState('current');
  const [obstacles, setObstacles] = useState(0);
  const [newName, setNewName] = useState('');

  const act = async (action: SessionAction, body: Record<string, unknown> = {}) => {
    try {
      const reply = await sessionAction(action, body);
      setMessage({text: String(reply.response ?? 'done'), isError: false});
      return true;
    } catch (err) {
      setMessage({text: (err as Error).message, isError: true});
      return false;
    }
  };

  /** Runs `run` now, or after a confirmation when unsaved changes would be lost. */
  const guarded = (title: string, actionLabel: string, run: () => Promise<void>) => {
    if (session?.is_dirty) {
      setConfirm({
        title,
        description: `"${session.name}" has unsaved changes. They will be lost.`,
        actionLabel,
        run,
      });
    } else {
      void run();
    }
  };

  if (!session) {
    return (
      <Stack direction="vertical" gap={2} padding={4}>
        <Heading level={3}>Mission</Heading>
        <Text type="supporting">Waiting for the simulator…</Text>
      </Stack>
    );
  }

  const status = statusOf(session);
  const dt = session.dt;
  const end = Math.max(session.end_step, session.step);
  const shownStep = scrub ?? session.step;
  const isPaused = session.status !== 'running';
  const checkpoints = session.checkpoints;
  const prevCheckpoint = [...checkpoints].reverse().find(c => c.step < session.step);
  const nextCheckpoint = checkpoints.find(c => c.step > session.step);
  const applied = session.commands.filter(c => c.is_applied).length;

  const save = async () => {
    if (await act('save', {name: nameDraft.trim() || session.name})) {
      setSavedCount(n => n + 1);
    }
  };

  const importMission = async (files: File | File[] | null) => {
    const file = Array.isArray(files) ? files[0] : files;
    if (!file) return;
    let mission: unknown;
    try {
      mission = JSON.parse(await file.text());
    } catch {
      setMessage({text: `${file.name} is not JSON`, isError: true});
      return;
    }
    guarded('Open mission?', 'Open', async () => {
      await act('load', {mission});
    });
  };

  return (
    <Stack direction="vertical" gap={5} padding={4} isScrollable height="100%">
      <Stack direction="vertical" gap={2}>
        <Heading level={3}>Mission</Heading>
        <TextInput
          label="Mission name"
          value={nameDraft}
          onChange={setNameDraft}
          onEnter={() => void act('rename', {name: nameDraft})}
          onBlur={() => {
            if (nameDraft.trim() && nameDraft !== session.name) void act('rename', {name: nameDraft});
          }}
          size="sm"
        />
        <Stack direction="horizontal" gap={1.5} align="center">
          <StatusDot
            variant={status.variant}
            label={status.label}
            isPulsing={session.status === 'running'}
          />
          <Text>{status.label}</Text>
        </Stack>
        <Text type="supporting">
          {session.is_dirty
            ? 'Unsaved changes'
            : session.saved_file
              ? `Saved as ${session.saved_file}`
              : 'Not saved yet'}
        </Text>
        {session.notice && <Text type="supporting">{session.notice}</Text>}
        {message && (
          <Stack direction="horizontal" gap={1.5} align="center">
            <Icon
              icon={message.isError ? 'error' : 'success'}
              color={message.isError ? 'error' : 'success'}
              size="sm"
            />
            <Text type="supporting">{message.text}</Text>
          </Stack>
        )}
      </Stack>

      <Stack direction="vertical" gap={3}>
        <Heading level={3}>Timeline</Heading>
        <Slider
          label="Mission timeline"
          value={Math.min(shownStep, end)}
          min={0}
          max={Math.max(1, end)}
          marks={checkpoints.map(c => ({value: c.step}))}
          valueDisplay="text"
          formatValue={v => `${seconds(v * dt)} · step ${v}`}
          onChange={(v: number) => setScrub(v)}
          onChangeEnd={(v: number) => {
            setScrub(null);
            void act('goto', {step: v});
          }}
        />
        <Stack direction="horizontal" gap={1} wrap="wrap">
          <Button
            label="Go to start"
            icon={<Icon icon={ChevronDoubleLeftIcon} />}
            isIconOnly
            size="sm"
            tooltip="Go to start"
            onClick={() => void act('goto', {step: 0})}
          />
          <Button
            label="Previous checkpoint"
            icon={<Icon icon={BackwardIcon} />}
            isIconOnly
            size="sm"
            tooltip={prevCheckpoint ? `Previous checkpoint: ${prevCheckpoint.label}` : 'No earlier checkpoint'}
            isDisabled={!prevCheckpoint}
            onClick={() => prevCheckpoint && void act('goto', {step: prevCheckpoint.step})}
          />
          <Button
            label={isPaused ? 'Run' : 'Pause'}
            icon={<Icon icon={isPaused ? PlayIcon : PauseIcon} />}
            isIconOnly
            size="sm"
            variant="primary"
            tooltip={isPaused ? (session.is_replaying ? 'Replay from here' : 'Run') : 'Pause'}
            isDisabled={session.status === 'editing'}
            onClick={() => void act(isPaused ? 'resume' : 'pause')}
          />
          <Button
            label="Next checkpoint"
            icon={<Icon icon={ForwardIcon} />}
            isIconOnly
            size="sm"
            tooltip={nextCheckpoint ? `Next checkpoint: ${nextCheckpoint.label}` : 'No later checkpoint'}
            isDisabled={!nextCheckpoint}
            onClick={() => nextCheckpoint && void act('goto', {step: nextCheckpoint.step})}
          />
          <Button
            label="Go to end of recording"
            icon={<Icon icon={ChevronDoubleRightIcon} />}
            isIconOnly
            size="sm"
            tooltip="Go to end of recording"
            isDisabled={session.step >= end}
            onClick={() => void act('goto', {step: end})}
          />
        </Stack>
        <SegmentedControl
          label="Simulation speed"
          value={String(session.speed)}
          onChange={v => void act('speed', {speed: Number(v)})}
          size="sm"
          layout="fill">
          {SPEEDS.map(s => (
            <SegmentedControlItem key={s} label={`${s}×`} value={s} />
          ))}
        </SegmentedControl>
        <MetadataList>
          <MetadataListItem label="Now">
            <Text hasTabularNumbers>{`${seconds(session.sim_time)} · step ${session.step}`}</Text>
          </MetadataListItem>
          <MetadataListItem label="Recorded to">
            <Text hasTabularNumbers>{`${seconds(end * dt)} · step ${end}`}</Text>
          </MetadataListItem>
          <MetadataListItem label="Setup">
            <Text>{`${session.config.agents} × ${session.config.embodiment} · seed ${session.config.seed}`}</Text>
          </MetadataListItem>
        </MetadataList>
        <Text type="supporting">
          Jumping re-simulates to that step and pauses. Press Run to replay the recorded
          commands from there. A new chat command while replaying replaces everything recorded
          after it.
        </Text>
      </Stack>

      <Stack direction="vertical" gap={2}>
        <Heading level={3}>Checkpoints</Heading>
        <Stack direction="horizontal" gap={1} align="end">
          <TextInput
            label="Checkpoint name"
            isLabelHidden
            placeholder={`Step ${session.step}`}
            value={checkpointLabel}
            onChange={setCheckpointLabel}
            onEnter={() => {
              void act('checkpoint', {label: checkpointLabel});
              setCheckpointLabel('');
            }}
            size="sm"
            width="100%"
          />
          <Button
            label="Mark"
            size="sm"
            icon={<Icon icon={BookmarkIcon} />}
            tooltip="Mark a checkpoint at the current step"
            onClick={() => {
              void act('checkpoint', {label: checkpointLabel});
              setCheckpointLabel('');
            }}
          />
        </Stack>
        {checkpoints.length ? (
          <List>
            {checkpoints.map(c => (
              <ListItem
                key={c.id}
                label={c.label}
                description={`${seconds(c.sim_time)} · step ${c.step}`}
                isSelected={c.step === session.step}
                startContent={<Icon icon={BookmarkIcon} size="sm" color="secondary" />}
                endContent={
                  <Stack direction="horizontal" gap={0.5}>
                    <Button
                      label={`Go to ${c.label}`}
                      icon={<Icon icon={PlayIcon} />}
                      isIconOnly
                      size="sm"
                      variant="ghost"
                      tooltip="Go to this checkpoint"
                      onClick={() => void act('goto', {step: c.step})}
                    />
                    <Button
                      label={`Delete ${c.label}`}
                      icon={<Icon icon={TrashIcon} />}
                      isIconOnly
                      size="sm"
                      variant="ghost"
                      tooltip="Delete checkpoint"
                      onClick={() => void act('delete_checkpoint', {id: c.id})}
                    />
                  </Stack>
                }
              />
            ))}
          </List>
        ) : (
          <Text type="supporting">No checkpoints yet. Mark one to come back to this moment.</Text>
        )}
      </Stack>

      <Collapsible
        isOpen={isCommandsOpen}
        onOpenChange={setIsCommandsOpen}
        chevronPosition="end"
        trigger={
          <Text>{`Recorded commands (${applied} / ${session.commands.length} applied)`}</Text>
        }>
        {session.commands.length ? (
          <List>
            {session.commands.map((c, i) => (
              <ListItem
                key={`${c.step}-${i}`}
                label={describeCommand(c)}
                description={`${seconds(c.step * dt)} · step ${c.step} · ${c.name}`}
                startContent={
                  <StatusDot
                    variant={c.is_applied ? 'success' : 'neutral'}
                    label={c.is_applied ? 'applied' : 'upcoming'}
                  />
                }
                onClick={() => void act('goto', {step: c.step})}
              />
            ))}
          </List>
        ) : (
          <Text type="supporting">Chat commands that move robots are recorded here.</Text>
        )}
      </Collapsible>

      <Stack direction="vertical" gap={2}>
        <Heading level={3}>Saved missions</Heading>
        <Stack direction="horizontal" gap={1} wrap="wrap">
          <Button label="Save mission" variant="primary" size="sm" clickAction={save} />
          {session.saved_file && !session.is_dirty && (
            <Button
              label="Download"
              size="sm"
              icon={<Icon icon={ArrowDownTrayIcon} />}
              href={`/api/missions/${encodeURIComponent(session.saved_file)}`}
              tooltip="Download the mission file"
            />
          )}
        </Stack>
        {missions.length ? (
          <List>
            {missions.map(m => (
              <ListItem
                key={m.file}
                label={m.name}
                description={`${m.agents} × ${m.embodiment} · seed ${m.seed} · ${seconds(
                  m.end_step * dt,
                )} · ${m.checkpoints} checkpoints`}
                isSelected={m.file === session.saved_file}
                onClick={() =>
                  guarded('Open mission?', 'Open', async () => {
                    await act('load', {file: m.file});
                  })
                }
              />
            ))}
          </List>
        ) : (
          <Text type="supporting">{`No saved missions in ${folder || 'missions/'} yet.`}</Text>
        )}
        <FileInput
          label="Open mission file"
          isLabelHidden
          placeholder="Open mission file (JSON)…"
          accept="application/json,.json"
          value={null}
          onChange={() => {}}
          changeAction={importMission}
        />
      </Stack>

      <Stack direction="vertical" gap={3}>
        <Heading level={3}>New session</Heading>
        <TextInput
          label="Name"
          isOptional
          placeholder="Mission name"
          value={newName}
          onChange={setNewName}
          size="sm"
        />
        <Stack direction="horizontal" gap={2}>
          <NumberInput
            label="Robots"
            value={agents}
            min={1}
            max={32}
            isIntegerOnly
            size="sm"
            onChange={setAgents}
          />
          <NumberInput label="Seed" value={seed} isIntegerOnly size="sm" onChange={setSeed} />
        </Stack>
        <SegmentedControl
          label="Robot type"
          value={embodiment}
          onChange={setEmbodiment}
          size="sm"
          layout="fill">
          <SegmentedControlItem label="Point" value="point" />
          <SegmentedControlItem label="Kiwi" value="kiwi" />
          <SegmentedControlItem label="Diff" value="diff" />
          <SegmentedControlItem label="Mecanum" value="mecanum" />
        </SegmentedControl>
        <SegmentedControl
          label="Map"
          value={mapSource}
          onChange={setMapSource}
          size="sm"
          layout="fill">
          <SegmentedControlItem label="Keep map" value="current" />
          <SegmentedControlItem label="Blank" value="blank" />
          <SegmentedControlItem label="Draw" value="draw" />
        </SegmentedControl>
        <NumberInput
          label="Random obstacles"
          description="Added to the map with the seed above."
          value={obstacles}
          min={0}
          max={60}
          isIntegerOnly
          size="sm"
          onChange={setObstacles}
        />
        <Button
          label={mapSource === 'draw' ? 'Draw map and start' : 'Start new session'}
          width="100%"
          onClick={() =>
            guarded('Start a new session?', 'Start', async () => {
              const ok = await act('new_session', {
                agents,
                seed,
                embodiment,
                map: mapSource,
                random_obstacles: obstacles,
                name: newName,
              });
              if (ok) setNewName('');
            })
          }
        />
      </Stack>

      {confirm && (
        <AlertDialog
          isOpen
          onOpenChange={isOpen => {
            if (!isOpen) setConfirm(null);
          }}
          title={confirm.title}
          description={confirm.description}
          actionLabel={confirm.actionLabel}
          actionVariant="destructive"
          onAction={async () => {
            const run = confirm.run;
            setConfirm(null);
            await run();
          }}
        />
      )}
    </Stack>
  );
}
