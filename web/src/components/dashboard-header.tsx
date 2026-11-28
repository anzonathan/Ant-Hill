// Header inside the inset (shadcn dashboard-01 "site header"): sidebar toggle, the view's
// place under Simulation, session status, and the main play / chat actions.

import {Loader2, Pause, PanelRightClose, PanelRightOpen, Play} from 'lucide-react';

import {Badge} from '@/components/ui/badge';
import {Button} from '@/components/ui/button';
import {Separator} from '@/components/ui/separator';
import {SidebarTrigger} from '@/components/ui/sidebar';
import {useSessionActions} from '@/hooks/use-session-actions';
import {sessionStatus} from '@/lib/session';
import {cn} from '@/lib/utils';

import type {SessionView} from '../types';

const BADGE: Record<string, string> = {
  Live: 'bg-success text-success-foreground',
  Paused: 'bg-warning text-warning-foreground',
  Replaying: 'bg-primary text-primary-foreground',
  Editing: 'bg-secondary text-secondary-foreground',
};

export function SiteHeader({
  title,
  statusText,
  session,
  isChatOpen,
  onToggleChat,
}: {
  title: string;
  statusText: string;
  session: SessionView | null;
  isChatOpen: boolean;
  onToggleChat: () => void;
}) {
  const {act, busy} = useSessionActions(session);
  const status = session ? sessionStatus(session) : null;
  const isPaused = session?.status !== 'running';

  return (
    <header className="flex h-(--header-height) shrink-0 items-center gap-2 border-b transition-[width,height] ease-linear group-has-data-[collapsible=icon]/sidebar-wrapper:h-(--header-height)">
      <div className="flex w-full min-w-0 items-center gap-1 px-4 lg:gap-2 lg:px-6">
        <SidebarTrigger className="-ml-1" />
        <Separator orientation="vertical" className="mx-2 data-[orientation=vertical]:h-4" />
        <span className="hidden text-sm text-muted-foreground sm:inline">Simulation</span>
        <span className="hidden text-muted-foreground sm:inline">/</span>
        <h1 className="text-base font-medium">{title}</h1>
        {status && (
          <Badge className={cn('ml-2 font-mono text-[10px] tracking-wider uppercase', BADGE[status.short])}>
            {status.short}
          </Badge>
        )}
        <span className="ml-3 hidden min-w-0 truncate font-mono text-xs text-muted-foreground tabular-nums xl:inline">
          {statusText}
        </span>
        <div className="ml-auto flex items-center gap-2">
          <Button
            size="sm"
            variant={isChatOpen ? 'secondary' : 'outline'}
            aria-pressed={isChatOpen}
            title="Operator chat ( ] )"
            onClick={onToggleChat}
          >
            {isChatOpen ? <PanelRightClose /> : <PanelRightOpen />}
            <span className="hidden sm:inline">Operator</span>
          </Button>
          <Button
            size="sm"
            className="font-mono text-xs tracking-wider uppercase"
            disabled={!session || session.status === 'editing' || busy === 'playpause'}
            onClick={() => void act(isPaused ? 'resume' : 'pause', {}, {key: 'playpause', quiet: true})}
          >
            {busy === 'playpause' ? <Loader2 className="animate-spin" /> : isPaused ? <Play /> : <Pause />}
            {isPaused ? 'Run' : 'Pause'}
          </Button>
        </div>
      </div>
    </header>
  );
}
