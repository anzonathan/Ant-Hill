// Anthill web app: live sim2d view, browser map editor, replay, and LLM chat.
// Three resizable panes (controls · stage · chat) built on shadcn/ui + react-resizable-panels.

import {useEffect, useState} from 'react';
import {
  MessageSquare,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightClose,
  PanelRightOpen,
} from 'lucide-react';
import {useDefaultLayout, usePanelRef} from 'react-resizable-panels';

import {AnthillMark} from '@/components/kit/anthill-mark';
import {IconButton} from '@/components/kit/icon-button';
import {StatusDot} from '@/components/kit/status-dot';
import {ThemeToggle} from '@/components/kit/theme-toggle';
import {ResizableHandle, ResizablePanel, ResizablePanelGroup} from '@/components/ui/resizable';
import {Sheet, SheetContent, SheetHeader, SheetTitle, SheetTrigger} from '@/components/ui/sheet';
import {Tabs, TabsContent, TabsList, TabsTrigger} from '@/components/ui/tabs';
import {useMediaQuery} from '@/hooks/use-media-query';

import {useLlmStatus, useSimState, useTasks} from './api';
import {ChatPanel} from './components/ChatPanel';
import {DrivePanel} from './components/DrivePanel';
import {EditorPanel} from './components/EditorPanel';
import {MissionsPanel} from './components/panels/MissionsPanel';
import {ReplayPanel} from './components/panels/ReplayPanel';
import {TimelinePanel} from './components/panels/TimelinePanel';
import {SimCanvas} from './components/SimCanvas';
import {TaskReplayPanel} from './components/TaskPanels';
import {useEditor, worldAsState} from './editor';
import {useReplay} from './replay';
import {driveTarget, useKeyboardTeleop} from './teleop';
import {useTaskReplay} from './taskReplay';
import {statusLabel} from './taskStatus';

type SideTab = 'run' | 'timeline' | 'mission' | 'drive';

const TAB_CONTENT =
  'scrollbar-thin min-h-0 flex-1 overflow-y-auto animate-in fade-in-0 duration-200';
const HANDLE = 'transition-colors hover:bg-primary data-[separator=active]:bg-primary';

function isTyping(target: EventTarget | null) {
  return (
    (target as HTMLElement | null)?.closest('input, textarea, select, [contenteditable="true"]') !=
    null
  );
}

function panesStorage(): Storage | undefined {
  try {
    return window.localStorage;
  } catch {
    return undefined;
  }
}

export default function App() {
  const {state: live, isConnected} = useSimState();
  const llmStatus = useLlmStatus();
  const editor = useEditor(live);
  const replay = useReplay(live);
  const isEditing = editor.world !== null;
  const taskHistory = useTasks(!isEditing && live !== null);
  const [selectedTask, setSelectedTask] = useState<string | null>(null);
  const [sideTab, setSideTab] = useState<SideTab>('run');
  const [driveRobot, setDriveRobot] = useState<string | null>(null);
  const [isDriveOn, setIsDriveOn] = useState(false);
  // Lives here, not in the Drive tab, so driving keeps working on other tabs.
  const teleop = useKeyboardTeleop(
    driveTarget(live, driveRobot),
    isDriveOn && live?.session !== undefined && !isEditing,
  );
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

  // Pane sizes persist between visits; the header buttons fold panes with an ease.
  const controlsRef = usePanelRef();
  const chatRef = usePanelRef();
  const [isControlsOpen, setIsControlsOpen] = useState(true);
  const [isChatOpen, setIsChatOpen] = useState(true);
  const layout = useDefaultLayout({id: 'anthill-panes', storage: panesStorage()});

  // Keyboard: editor shortcuts, and [ / ] to fold the side panes.
  useEffect(() => {
    const toggle = (ref: typeof controlsRef) => {
      const panel = ref.current;
      if (!panel) return;
      if (panel.isCollapsed()) panel.expand();
      else panel.collapse();
    };
    const onKey = (ev: KeyboardEvent) => {
      if (isTyping(ev.target)) return;
      if (!isMobile && !ev.metaKey && !ev.ctrlKey && !ev.altKey) {
        if (ev.key === '[') return toggle(controlsRef);
        if (ev.key === ']') return toggle(chatRef);
      }
      if (!isEditing) return;
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 'z') {
        ev.preventDefault();
        editor.undo();
      } else if (ev.key === 'w') editor.setTool('wall');
      else if (ev.key === 'o') editor.setTool('circle');
      else if (ev.key === 'e') editor.setTool('erase');
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [isEditing, editor, isMobile, controlsRef, chatRef]);

  const togglePane = (ref: typeof controlsRef) => {
    const panel = ref.current;
    if (!panel) return;
    if (panel.isCollapsed()) panel.expand();
    else panel.collapse();
  };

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
    <header className="flex h-12 shrink-0 items-center gap-3 border-b bg-card px-3">
      <div className="flex min-w-0 flex-1 items-center gap-2.5">
        <AnthillMark className="size-6 [--logo-eyes:var(--card)]" />
        <span className="text-lg leading-none font-bold tracking-[-0.06em]">ANTHILL</span>
        <span className="mx-1 hidden h-4 w-px bg-border sm:block" />
        <span className="hidden min-w-0 truncate font-mono text-xs text-muted-foreground tabular-nums sm:block">
          {statusText}
        </span>
      </div>
      <div className="flex items-center gap-1">
        <span className="mr-2 flex items-center gap-2 font-mono text-[10px] tracking-wider text-muted-foreground uppercase">
          <StatusDot
            variant={isConnected ? 'success' : 'error'}
            label={isConnected ? 'Connected to simulator' : 'Disconnected from simulator'}
            isPulsing={!isConnected}
          />
          <span className="hidden md:inline">{isConnected ? 'Colony connected' : 'Reconnecting…'}</span>
        </span>
        <ThemeToggle />
        {isMobile ? (
          <Sheet>
            <SheetTrigger asChild>
              <IconButton label="Open chat">
                <MessageSquare />
              </IconButton>
            </SheetTrigger>
            <SheetContent side="right" className="w-full gap-0 p-0 sm:max-w-md">
              <SheetHeader className="sr-only">
                <SheetTitle>LLM operator</SheetTitle>
              </SheetHeader>
              <ChatPanel llmStatus={llmStatus} />
            </SheetContent>
          </Sheet>
        ) : (
          <>
            <IconButton
              label={isControlsOpen ? 'Hide controls' : 'Show controls'}
              tooltip={`${isControlsOpen ? 'Hide' : 'Show'} controls ( [ )`}
              onClick={() => togglePane(controlsRef)}
            >
              {isControlsOpen ? <PanelLeftClose /> : <PanelLeftOpen />}
            </IconButton>
            <IconButton
              label={isChatOpen ? 'Hide chat' : 'Show chat'}
              tooltip={`${isChatOpen ? 'Hide' : 'Show'} chat ( ] )`}
              onClick={() => togglePane(chatRef)}
            >
              {isChatOpen ? <PanelRightClose /> : <PanelRightOpen />}
            </IconButton>
          </>
        )}
      </div>
    </header>
  );

  const controls = isEditing ? (
    <EditorPanel editor={editor} isCancellable={live?.cancellable === true} />
  ) : isTaskReplay ? (
    <TaskReplayPanel replay={taskReplay} taskId={selectedTask} onClose={() => setSelectedTask(null)} />
  ) : (
    <Tabs
      value={sideTab}
      onValueChange={v => setSideTab(v as SideTab)}
      className="flex h-full min-h-0 flex-col gap-0"
    >
      <div className="shrink-0 border-b px-3 py-2">
        <TabsList className="grid w-full grid-cols-4">
          <TabsTrigger value="run">Replay</TabsTrigger>
          <TabsTrigger value="timeline">Timeline</TabsTrigger>
          <TabsTrigger value="mission">Missions</TabsTrigger>
          <TabsTrigger value="drive">Drive</TabsTrigger>
        </TabsList>
      </div>
      <TabsContent value="run" className={TAB_CONTENT}>
        <ReplayPanel
          state={replay.current}
          replay={replay}
          tasks={taskHistory}
          onSelectTask={id => setSelectedTask(id)}
        />
      </TabsContent>
      <TabsContent value="timeline" className={TAB_CONTENT}>
        <TimelinePanel session={live?.session ?? null} />
      </TabsContent>
      <TabsContent value="mission" className={TAB_CONTENT}>
        <MissionsPanel session={live?.session ?? null} />
      </TabsContent>
      <TabsContent value="drive" className={TAB_CONTENT}>
        <DrivePanel
          state={live}
          robot={driveRobot}
          onRobotChange={setDriveRobot}
          isEnabled={isDriveOn}
          onEnabledChange={setIsDriveOn}
          teleop={teleop}
        />
      </TabsContent>
    </Tabs>
  );

  const stage = shown ? (
    <SimCanvas
      state={shown}
      editor={isEditing ? editor : null}
      isLive={!isEditing && !isTaskReplay && !replay.isActive}
      label={
        isEditing
          ? 'Map editor canvas'
          : isTaskReplay
            ? `Replay of task ${selectedTask}`
            : 'Live simulation view'
      }
    />
  ) : (
    <div className="grid h-full place-items-center p-6">
      <div className="max-w-sm text-center">
        <AnthillMark className="mx-auto size-12 opacity-80 motion-safe:animate-pulse" />
        <p className="mt-4 font-semibold">Waiting for the simulator</p>
        <p className="mt-1 text-sm text-muted-foreground">
          Start a run with <code className="bg-muted px-1 font-mono text-xs">anthill run --web</code>{' '}
          (or <code className="bg-muted px-1 font-mono text-xs">--draw</code> to edit the map first).
        </p>
      </div>
    </div>
  );

  if (isMobile) {
    return (
      <div className="flex h-dvh flex-col bg-background text-foreground">
        {header}
        <main className="relative min-h-0 flex-1 bg-background">{stage}</main>
        <aside className="flex h-[48%] min-h-0 flex-col border-t bg-card">{controls}</aside>
      </div>
    );
  }

  return (
    <div className="flex h-dvh flex-col bg-background text-foreground">
      {header}
      <ResizablePanelGroup
        orientation="horizontal"
        className="min-h-0 flex-1"
        defaultLayout={layout.defaultLayout}
        onLayoutChanged={layout.onLayoutChanged}
      >
        <ResizablePanel
          id="controls"
          panelRef={controlsRef}
          defaultSize={300}
          minSize={240}
          maxSize={460}
          collapsible
          collapsedSize={0}
          onResize={size => setIsControlsOpen(size.inPixels > 0)}
          className="h-full bg-card"
        >
          <aside aria-label="Controls" className="flex h-full min-w-0 flex-col">
            {controls}
          </aside>
        </ResizablePanel>
        <ResizableHandle className={HANDLE} />
        <ResizablePanel id="stage" minSize={320} className="h-full">
          <main className="relative h-full bg-background">{stage}</main>
        </ResizablePanel>
        <ResizableHandle className={HANDLE} />
        <ResizablePanel
          id="chat"
          panelRef={chatRef}
          defaultSize={360}
          minSize={280}
          maxSize={600}
          collapsible
          collapsedSize={0}
          onResize={size => setIsChatOpen(size.inPixels > 0)}
          className="h-full bg-card"
        >
          <aside aria-label="LLM operator" className="flex h-full min-w-0 flex-col">
            <ChatPanel llmStatus={llmStatus} />
          </aside>
        </ResizablePanel>
      </ResizablePanelGroup>
    </div>
  );
}
