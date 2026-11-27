// Anthill web app: live sim2d view, browser map editor, replay, and LLM chat.
// Frame scaffolded from the Astryx `ide` template (resizable start/end panels).

import {useEffect, useState} from 'react';

import {Button} from '@astryxdesign/core/Button';
import {EmptyState} from '@astryxdesign/core/EmptyState';
import {useMediaQuery} from '@astryxdesign/core/hooks';
import {Icon} from '@astryxdesign/core/Icon';
import {
  Layout,
  LayoutContent,
  LayoutHeader,
  LayoutPanel,
  Stack,
  StackItem,
} from '@astryxdesign/core/Layout';
import {ResizeHandle, useResizable} from '@astryxdesign/core/Resizable';
import {StatusDot} from '@astryxdesign/core/StatusDot';
import {Tab, TabList} from '@astryxdesign/core/TabList';
import {Heading, Text} from '@astryxdesign/core/Text';
import {
  ChatBubbleLeftRightIcon,
  MapIcon,
  AdjustmentsHorizontalIcon,
} from '@heroicons/react/24/outline';

import {useLlmStatus, useSimState, useTasks} from './api';
import {ChatPanel} from './components/ChatPanel';
import {EditorPanel} from './components/EditorPanel';
import {MissionPanel} from './components/MissionPanel';
import {RunPanel} from './components/RunPanel';
import {TaskReplayPanel} from './components/TaskPanels';
import {SimCanvas} from './components/SimCanvas';
import {useEditor, worldAsState} from './editor';
import {useReplay} from './replay';
import {useTaskReplay} from './taskReplay';
import {statusLabel} from './taskStatus';

export default function App() {
  const {state: live, isConnected} = useSimState();
  const llmStatus = useLlmStatus();
  const editor = useEditor(live);
  const replay = useReplay(live);
  const isEditing = editor.world !== null;
  const taskHistory = useTasks(!isEditing && live !== null);
  const [selectedTask, setSelectedTask] = useState<string | null>(null);
  const [sideTab, setSideTab] = useState('run');
  // A new session (or a jump back in time) replaces the tasks: close any task replay.
  const sessionKey = live?.session ? `${live.session.id}` : null;
  const [seenSession, setSeenSession] = useState(sessionKey);
  if (sessionKey !== seenSession) {
    setSeenSession(sessionKey);
    setSelectedTask(null);
  }
  const taskReplay = useTaskReplay(isEditing ? null : selectedTask);
  const isTaskReplay = !isEditing && selectedTask !== null;
  const isMobile = useMediaQuery('(max-width: 768px)');

  const startPanel = useResizable({
    defaultSize: 280,
    minSize: 220,
    maxSize: 420,
    collapsible: true,
    collapsedSize: 0,
  });
  const endPanel = useResizable({
    defaultSize: 340,
    minSize: 260,
    maxSize: 560,
    collapsible: true,
    collapsedSize: 0,
  });

  // Editor keyboard shortcuts.
  useEffect(() => {
    if (!isEditing) return;
    const onKey = (ev: KeyboardEvent) => {
      const target = ev.target as HTMLElement | null;
      if (target?.closest('input, textarea, [contenteditable="true"]')) return;
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 'z') {
        ev.preventDefault();
        editor.undo();
      } else if (ev.key === 'w') editor.setTool('wall');
      else if (ev.key === 'o') editor.setTool('circle');
      else if (ev.key === 'e') editor.setTool('erase');
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [isEditing, editor]);

  const taskFrame = isTaskReplay && live ? taskReplay.frame(live) : null;
  const shown = editor.world
    ? worldAsState(editor.world)
    : isTaskReplay
      ? (taskFrame ?? live)
      : replay.current;
  const tasks = shown?.tasks ?? [];
  const done = tasks.filter(t => t.status === 'completed').length;
  const statusText = isEditing
    ? 'Map editor: draw obstacles, then press Start run'
    : isTaskReplay
      ? `Task replay: ${selectedTask} · ${statusLabel(taskReplay.status)} · t = ${taskReplay.t.toFixed(1)} s`
      : shown
      ? `${live?.session ? `${live.session.name} · ` : ''}Step ${shown.step} · ${done}/${tasks.length} tasks complete${replay.isActive ? ' · replay' : ''}${live?.session?.status === 'paused' ? ' · paused' : ''}`
      : 'Waiting for simulation…';

  const header = (
    <LayoutHeader hasDivider padding={3} label="Anthill toolbar">
      <Stack direction="horizontal" gap={4} align="center" justify="between">
        <Stack direction="horizontal" gap={3} align="center">
          <Heading level={3}>
            Anthill
          </Heading>
          <Text type="supporting" maxLines={1} hasTabularNumbers>
            {statusText}
          </Text>
        </Stack>
        <Stack direction="horizontal" gap={2} align="center">
          <StatusDot
            variant={isConnected ? 'success' : 'error'}
            label={isConnected ? 'Connected to simulator' : 'Disconnected from simulator'}
            tooltip={isConnected ? 'Live connection to the simulator' : 'Reconnecting…'}
            isPulsing={!isConnected}
          />
          {!isMobile && (
            <>
              <Button
                label={startPanel.isCollapsed ? 'Show controls' : 'Hide controls'}
                icon={<Icon icon={isEditing ? MapIcon : AdjustmentsHorizontalIcon} />}
                isIconOnly
                size="sm"
                variant="ghost"
                tooltip={startPanel.isCollapsed ? 'Show controls' : 'Hide controls'}
                onClick={startPanel.isCollapsed ? startPanel.expand : startPanel.collapse}
              />
              <Button
                label={endPanel.isCollapsed ? 'Show chat' : 'Hide chat'}
                icon={<Icon icon={ChatBubbleLeftRightIcon} />}
                isIconOnly
                size="sm"
                variant="ghost"
                tooltip={endPanel.isCollapsed ? 'Show chat' : 'Hide chat'}
                onClick={endPanel.isCollapsed ? endPanel.expand : endPanel.collapse}
              />
            </>
          )}
        </Stack>
      </Stack>
    </LayoutHeader>
  );

  const controls = isEditing ? (
    <EditorPanel editor={editor} isCancellable={live?.cancellable === true} />
  ) : isTaskReplay ? (
    <TaskReplayPanel
      replay={taskReplay}
      taskId={selectedTask}
      onClose={() => setSelectedTask(null)}
    />
  ) : (
    <Stack direction="vertical" height="100%">
      <Stack direction="vertical" paddingInline={4} paddingBlockStart={2}>
        <TabList value={sideTab} onChange={setSideTab} layout="fill" hasDivider>
          <Tab value="run" label="Run" />
          <Tab value="mission" label="Mission" />
        </TabList>
      </Stack>
      <StackItem size="fill" isScrollable>
        {sideTab === 'mission' ? (
          <MissionPanel session={live?.session ?? null} />
        ) : (
          <RunPanel
            state={replay.current}
            replay={replay}
            tasks={taskHistory}
            onSelectTask={id => setSelectedTask(id)}
          />
        )}
      </StackItem>
    </Stack>
  );

  const stage = (
    <StackItem size="fill">
      {shown ? (
        <SimCanvas
          state={shown}
          editor={isEditing ? editor : null}
          label={
            isEditing
              ? 'Map editor canvas'
              : isTaskReplay
                ? `Replay of task ${selectedTask}`
                : 'Live simulation view'
          }
        />
      ) : (
        <Stack height="100%" align="center" justify="center">
          <EmptyState
            title="Waiting for the simulator"
            description="Start a run with `anthill run --web` (or `--draw` to edit the map first)."
          />
        </Stack>
      )}
    </StackItem>
  );

  if (isMobile) {
    return (
      <Layout
        height="fill"
        header={header}
        content={
          <LayoutContent padding={0}>
            <Stack direction="vertical" height="100%">
              {stage}
              <Stack direction="vertical" height="45%">
                {controls}
              </Stack>
            </Stack>
          </LayoutContent>
        }
      />
    );
  }

  return (
    <Layout
      height="fill"
      header={header}
      start={
        <>
          {!startPanel.isCollapsed && (
            <LayoutPanel width={startPanel.size} hasDivider={false} padding={0} isScrollable={false}>
              {controls}
            </LayoutPanel>
          )}
          <ResizeHandle
            direction="horizontal"
            hasDivider
            isAlwaysVisible={false}
            resizable={startPanel.props}
            label="Resize controls panel"
          />
        </>
      }
      content={
        <LayoutContent padding={0}>
          <Stack direction="vertical" height="100%">
            {stage}
          </Stack>
        </LayoutContent>
      }
      end={
        <>
          <ResizeHandle
            direction="horizontal"
            hasDivider
            isReversed
            isAlwaysVisible={false}
            resizable={endPanel.props}
            label="Resize chat panel"
          />
          {!endPanel.isCollapsed && (
            <LayoutPanel width={endPanel.size} hasDivider={false} padding={0} isScrollable={false}>
              <ChatPanel llmStatus={llmStatus} />
            </LayoutPanel>
          )}
        </>
      }
    />
  );
}
