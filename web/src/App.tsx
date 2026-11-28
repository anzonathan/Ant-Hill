// Anthill web app: live sim2d view, browser map editor, replay, and LLM chat.
// Laid out like the shadcn dashboard-01 block: an ink sidebar with every Simulation view on
// the left, a full-height operator chat on the right, and between them a stats strip, the map
// card beside the active view, and the fleet table. A New mission dialog opens on startup.

import {useEffect, useState, type CSSProperties, type ReactNode} from 'react';

import {AnthillMark} from '@/components/kit/anthill-mark';
import {Badge} from '@/components/ui/badge';
import {
  Card,
  CardAction,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card';
import {Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle} from '@/components/ui/sheet';
import {SidebarInset, SidebarProvider} from '@/components/ui/sidebar';
import {useIsMobile} from '@/hooks/use-mobile';
import {VIEWS, type View} from '@/lib/views';
import {cn} from '@/lib/utils';

import {useLlmStatus, useSimState, useTasks} from './api';
import {AppSidebar} from './components/app-sidebar';
import {ChatPanel} from './components/ChatPanel';
import {SiteHeader} from './components/dashboard-header';
import {DrivePanel} from './components/DrivePanel';
import {EditorPanel} from './components/EditorPanel';
import {FleetTable} from './components/fleet-table';
import {NewMissionDialog} from './components/new-mission-dialog';
import {MissionsPanel} from './components/panels/MissionsPanel';
import {ReplayPanel} from './components/panels/ReplayPanel';
import {TimelinePanel} from './components/panels/TimelinePanel';
import {SimCanvas} from './components/SimCanvas';
import {StatStrip} from './components/stat-strip';
import {TaskReplayPanel} from './components/TaskPanels';
import {useEditor, worldAsState} from './editor';
import {useReplay} from './replay';
import {driveTarget, useKeyboardTeleop} from './teleop';
import {useTaskReplay} from './taskReplay';
import {statusLabel} from './taskStatus';

function isTyping(target: EventTarget | null) {
  return (
    (target as HTMLElement | null)?.closest('input, textarea, select, [contenteditable="true"]') !=
    null
  );
}

const CHAT_KEY = 'anthill.chat-open';
function readChatOpen() {
  try {
    return localStorage.getItem(CHAT_KEY) !== '0';
  } catch {
    return true;
  }
}

/** Height shared by the map card body and the view panel beside it. */
const STAGE_HEIGHT = 'h-[clamp(340px,64vh,760px)]';

export default function App() {
  const {state: live, isConnected} = useSimState();
  const llmStatus = useLlmStatus();
  const editor = useEditor(live);
  const replay = useReplay(live);
  const isEditing = editor.world !== null;
  const taskHistory = useTasks(!isEditing && live !== null);
  const [selectedTask, setSelectedTask] = useState<string | null>(null);
  const [view, setView] = useState<View>('overview');
  const isMobile = useIsMobile();
  const [isChatOpen, setIsChatOpenState] = useState(readChatOpen);
  const [isChatSheetOpen, setIsChatSheetOpen] = useState(false);
  const [isNewMissionOpen, setIsNewMissionOpen] = useState(false);
  const [hasAutoOpened, setHasAutoOpened] = useState(false);
  const [driveRobot, setDriveRobot] = useState<string | null>(null);
  const [isDriveOn, setIsDriveOn] = useState(false);
  // Lives here, not in the Drive view, so driving keeps working on other views.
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
  const session = live?.session ?? null;

  // Open the New mission dialog once, as soon as the simulator answers (not while drawing).
  // Real robots: the session is set by `anthill run --backend real` and cannot be replaced.
  if (!hasAutoOpened && session && session.status !== 'editing') {
    setHasAutoOpened(true);
    if (session.config.backend !== 'real') setIsNewMissionOpen(true);
  }

  // Editing a map takes over; leaving it returns to the overview.
  const [wasEditing, setWasEditing] = useState(isEditing);
  if (isEditing !== wasEditing) {
    setWasEditing(isEditing);
    setView(isEditing ? 'editor' : 'overview');
    if (isEditing) setIsNewMissionOpen(false);
  }
  const activeView: View = isEditing ? 'editor' : view;

  const setIsChatOpen = (next: boolean) => {
    setIsChatOpenState(next);
    try {
      localStorage.setItem(CHAT_KEY, next ? '1' : '0');
    } catch {
      /* storage unavailable */
    }
  };
  const toggleChat = () => (isMobile ? setIsChatSheetOpen(o => !o) : setIsChatOpen(!isChatOpen));

  const go = (next: View) => {
    if (next !== 'replay') setSelectedTask(null);
    setView(next);
  };

  // Keyboard: editor shortcuts, and ] for the operator chat (Cmd/Ctrl+B folds the sidebar).
  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      if (isTyping(ev.target)) return;
      if (ev.key === ']' && !ev.metaKey && !ev.ctrlKey && !ev.altKey) {
        if (isMobile) setIsChatSheetOpen(o => !o);
        else
          setIsChatOpenState(o => {
            try {
              localStorage.setItem(CHAT_KEY, o ? '0' : '1');
            } catch {
              /* storage unavailable */
            }
            return !o;
          });
        return;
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
  }, [isEditing, editor, isMobile]);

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
        ? `${session ? `${session.name} · ` : ''}Step ${shown.step} · ${done}/${tasks.length} tasks complete${replay.isActive ? ' · replay' : ''}${session?.status === 'paused' ? ' · paused' : ''}`
        : 'Waiting for simulation…';

  const viewMeta = VIEWS.find(v => v.id === activeView) ?? VIEWS[0];

  const panels: Record<Exclude<View, 'overview'>, ReactNode> = {
    timeline: <TimelinePanel session={session} />,
    missions: <MissionsPanel session={session} onNewMission={() => setIsNewMissionOpen(true)} />,
    replay: isTaskReplay ? (
      <TaskReplayPanel replay={taskReplay} taskId={selectedTask} onClose={() => setSelectedTask(null)} />
    ) : (
      <ReplayPanel replay={replay} tasks={taskHistory} onSelectTask={id => setSelectedTask(id)} />
    ),
    drive: (
      <DrivePanel
        state={live}
        robot={driveRobot}
        onRobotChange={setDriveRobot}
        isEnabled={isDriveOn}
        onEnabledChange={setIsDriveOn}
        teleop={teleop}
      />
    ),
    editor: <EditorPanel editor={editor} isCancellable={live?.cancellable === true} />,
  };
  const panel = activeView === 'overview' ? null : panels[activeView];
  // These panels bring their own header / footer bars and scroll internally.
  const isSelfFramed = activeView === 'editor' || (activeView === 'replay' && isTaskReplay);

  const mapTitle = isEditing
    ? 'Map editor'
    : isTaskReplay
      ? `Task ${selectedTask}`
      : replay.isActive
        ? 'Replay'
        : 'Live simulation';
  const mapBadge = isEditing ? 'Drawing' : isTaskReplay || replay.isActive ? 'Replay' : 'Live';

  const stage = (
    <Card className="@container/card min-w-0 gap-4 pb-4">
      <CardHeader>
        <CardTitle>{mapTitle}</CardTitle>
        <CardDescription className="truncate font-mono text-xs tabular-nums">{statusText}</CardDescription>
        <CardAction>
          <Badge
            variant="outline"
            className={cn(
              'gap-1.5 font-mono text-[10px] tracking-wider uppercase',
              mapBadge === 'Live' && 'border-[var(--status-completed)]',
            )}
          >
            <span
              className={cn(
                'size-1.5',
                mapBadge === 'Live' ? 'bg-[var(--status-completed)] motion-safe:animate-pulse' : 'bg-primary',
              )}
            />
            {mapBadge}
          </Badge>
        </CardAction>
      </CardHeader>
      <CardContent className="px-2 sm:px-6">
        <div className={cn('relative overflow-hidden border bg-background', STAGE_HEIGHT)}>
          {shown ? (
            <SimCanvas
              state={shown}
              editor={isEditing ? editor : null}
              isLive={!isEditing && !isTaskReplay && !replay.isActive}
              label={
                isEditing ? 'Map editor canvas' : isTaskReplay ? `Replay of task ${selectedTask}` : 'Live simulation view'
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
          )}
        </div>
      </CardContent>
    </Card>
  );

  return (
    <SidebarProvider
      className="h-svh"
      style={
        {
          '--sidebar-width': 'calc(var(--spacing) * 64)',
          '--header-height': 'calc(var(--spacing) * 12)',
        } as CSSProperties
      }
    >
      <AppSidebar
        variant="inset"
        view={activeView}
        onViewChange={go}
        isEditing={isEditing}
        session={session}
        isConnected={isConnected}
        llmStatus={llmStatus}
        onNewSession={() => setIsNewMissionOpen(true)}
        onToggleChat={toggleChat}
        isChatOpen={isMobile ? isChatSheetOpen : isChatOpen}
      />
      <SidebarInset className="min-h-0 min-w-0 overflow-hidden">
        <SiteHeader
          title={viewMeta.title}
          statusText={statusText}
          session={session}
          isChatOpen={isMobile ? isChatSheetOpen : isChatOpen}
          onToggleChat={toggleChat}
        />
        <div className="scrollbar-thin min-h-0 flex-1 overflow-y-auto">
          <div className="@container/main flex flex-col gap-4 py-4 md:gap-5 md:py-5">
            <StatStrip state={shown} className="mx-4 lg:mx-6" />
            <div
              className={cn(
                'grid gap-4 px-4 lg:px-6',
                panel && '@3xl/main:grid-cols-[minmax(0,1fr)_minmax(280px,340px)] @6xl/main:grid-cols-[minmax(0,1fr)_minmax(320px,380px)]',
              )}
            >
              {stage}
              {panel && (
                <Card key={activeView} className="min-h-0 gap-0 overflow-hidden py-0 animate-in fade-in-0 duration-200">
                  {!isSelfFramed && (
                    <CardHeader className="border-b px-4 py-3 [.border-b]:pb-3">
                      <CardTitle className="text-sm">{viewMeta.title}</CardTitle>
                      <CardDescription className="text-xs">{viewMeta.description}</CardDescription>
                    </CardHeader>
                  )}
                  {/* Fills the row the map card sets; scrolls inside. Fixed height when stacked. */}
                  <div className="relative h-[560px] min-h-0 flex-1 @3xl/main:h-auto">
                    <div
                      className={cn(
                        'absolute inset-0',
                        isSelfFramed ? 'flex flex-col' : 'scrollbar-thin overflow-y-auto',
                      )}
                    >
                      {panel}
                    </div>
                  </div>
                </Card>
              )}
            </div>
            <FleetTable
              state={shown}
              tasks={taskHistory}
              onSelectTask={id => {
                setSelectedTask(id);
                setView('replay');
              }}
              onDrive={robot => {
                setDriveRobot(robot);
                go('drive');
              }}
            />
          </div>
        </div>
      </SidebarInset>

      {/* Operator chat: full height on the right, mirroring the sidebar. */}
      {!isMobile && (
        <aside
          aria-label="Operator chat"
          aria-hidden={!isChatOpen}
          inert={!isChatOpen}
          className={cn(
            'dark h-svh shrink-0 overflow-hidden bg-brand-ink text-foreground transition-[width] duration-200 ease-out motion-reduce:transition-none dark:bg-sidebar',
            isChatOpen ? 'w-[360px] xl:w-[400px]' : 'w-0',
          )}
        >
          <div className="flex h-full w-[360px] flex-col xl:w-[400px]">
            <ChatPanel llmStatus={llmStatus} />
          </div>
        </aside>
      )}

      {isMobile && (
        <Sheet open={isChatSheetOpen} onOpenChange={setIsChatSheetOpen}>
          <SheetContent side="right" className="dark w-full gap-0 bg-brand-ink p-0 text-foreground sm:max-w-md">
            <SheetHeader className="sr-only">
              <SheetTitle>Operator</SheetTitle>
              <SheetDescription>Command the swarm in plain words.</SheetDescription>
            </SheetHeader>
            <ChatPanel llmStatus={llmStatus} isInSheet />
          </SheetContent>
        </Sheet>
      )}

      <NewMissionDialog open={isNewMissionOpen} onOpenChange={setIsNewMissionOpen} session={session} />
    </SidebarProvider>
  );
}
