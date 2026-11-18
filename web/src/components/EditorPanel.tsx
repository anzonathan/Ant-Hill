import {useState} from 'react';

import {Button} from '@astryxdesign/core/Button';
import {FileInput} from '@astryxdesign/core/FileInput';
import {Icon} from '@astryxdesign/core/Icon';
import {Stack, StackItem} from '@astryxdesign/core/Layout';
import {MetadataList, MetadataListItem} from '@astryxdesign/core/MetadataList';
import {NumberInput} from '@astryxdesign/core/NumberInput';
import {SegmentedControl, SegmentedControlItem} from '@astryxdesign/core/SegmentedControl';
import {Switch} from '@astryxdesign/core/Switch';
import {Heading, Text} from '@astryxdesign/core/Text';
import {
  ArrowDownTrayIcon,
  ArrowUturnLeftIcon,
  SparklesIcon,
  TrashIcon,
} from '@heroicons/react/24/outline';

import {sessionAction} from '../api';
import type {Editor, EditTool} from '../editor';
import {parseMapFile} from '../editor';

type Props = {
  editor: Editor;
  /** Opened from the mission panel's New session: offer Cancel. */
  isCancellable?: boolean;
};

export function EditorPanel({editor, isCancellable = false}: Props) {
  const [hint, setHint] = useState<{text: string; isError: boolean} | null>(null);
  const world = editor.world;
  if (!world) return null;

  const save = () => {
    const blob = new Blob([JSON.stringify(world, null, 2)], {type: 'application/json'});
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'anthill_map.json';
    a.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  const load = async (files: File | File[] | null) => {
    const file = Array.isArray(files) ? files[0] : files;
    if (!file) return;
    try {
      editor.load(parseMapFile(await file.text()));
      setHint({text: `Loaded ${file.name}`, isError: false});
    } catch (err) {
      setHint({text: `Load failed: ${(err as Error).message}`, isError: true});
    }
  };

  const start = async () => {
    try {
      await editor.start();
    } catch (err) {
      setHint({text: `Start failed: ${(err as Error).message}`, isError: true});
    }
  };

  return (
    <Stack direction="vertical" height="100%">
      <StackItem size="fill" isScrollable>
        <Stack direction="vertical" gap={5} padding={4}>
          <Stack direction="vertical" gap={3}>
            <Heading level={3}>Map editor</Heading>
            <SegmentedControl
              label="Drawing tool"
              value={editor.tool}
              onChange={v => editor.setTool(v as EditTool)}
              size="sm"
              layout="fill">
              <SegmentedControlItem label="Wall" value="wall" />
              <SegmentedControlItem label="Obstacle" value="circle" />
              <SegmentedControlItem label="Erase" value="erase" />
            </SegmentedControl>
            <Text type="supporting">
              {editor.tool === 'wall'
                ? 'Drag on the map to draw a wall.'
                : editor.tool === 'circle'
                  ? 'Click to place a round obstacle.'
                  : 'Click an obstacle to remove it.'}{' '}
              Shortcuts: W, O, E, Ctrl/Cmd+Z.
            </Text>
            <NumberInput
              label="Obstacle radius (m)"
              value={editor.radius}
              min={0.05}
              max={Math.min(world.width, world.height) / 2}
              step={0.05}
              size="sm"
              onChange={v => editor.setRadius(v)}
            />
            <Switch
              label="Snap to grid"
              value={editor.isSnapping}
              onChange={v => editor.setIsSnapping(v)}
              size="sm"
              labelSpacing="spread"
              width="100%"
            />
          </Stack>

          <Stack direction="vertical" gap={2}>
            <Stack direction="horizontal" gap={1} wrap="wrap">
              <Button
                label="Random +5"
                size="sm"
                icon={<Icon icon={SparklesIcon} />}
                onClick={editor.addRandom}
              />
              <Button
                label="Undo"
                size="sm"
                icon={<Icon icon={ArrowUturnLeftIcon} />}
                isDisabled={!editor.canUndo}
                onClick={editor.undo}
              />
              <Button
                label="Clear"
                size="sm"
                variant="destructive"
                icon={<Icon icon={TrashIcon} />}
                onClick={editor.clear}
              />
            </Stack>
            <Stack direction="horizontal" gap={1} wrap="wrap">
              <Button
                label="Save map"
                size="sm"
                icon={<Icon icon={ArrowDownTrayIcon} />}
                tooltip="Download as JSON (use with --obstacle-file)"
                onClick={save}
              />
            </Stack>
            <FileInput
              label="Load map"
              isLabelHidden
              placeholder="Load map (JSON)…"
              accept="application/json,.json"
              value={null}
              onChange={() => {}}
              changeAction={load}
            />
          </Stack>

          <MetadataList>
            <MetadataListItem label="Size">
              <Text hasTabularNumbers>{`${world.width} × ${world.height} m`}</Text>
            </MetadataListItem>
            <MetadataListItem label="Obstacles">
              <Text hasTabularNumbers>{world.circles.length + world.rects.length}</Text>
            </MetadataListItem>
          </MetadataList>
        </Stack>
      </StackItem>

      <Stack direction="vertical" gap={2} padding={4}>
        {hint && (
          <Stack direction="horizontal" gap={1} align="center">
            <Icon
              icon={hint.isError ? 'error' : 'success'}
              color={hint.isError ? 'error' : 'success'}
              size="sm"
            />
            <Text type="supporting">{hint.text}</Text>
          </Stack>
        )}
        <Button label="Start run" variant="primary" width="100%" clickAction={start} />
        {isCancellable && (
          <Button
            label="Cancel new session"
            variant="ghost"
            width="100%"
            clickAction={async () => {
              try {
                await sessionAction('cancel_edit');
              } catch (err) {
                setHint({text: `Cancel failed: ${(err as Error).message}`, isError: true});
              }
            }}
          />
        )}
      </Stack>
    </Stack>
  );
}
