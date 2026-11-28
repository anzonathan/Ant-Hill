// Dark sidebar (shadcn dashboard-01 layout): quick actions, the Simulation views,
// recent saved missions, and the connection / LLM status in the footer.

import type {ComponentProps} from 'react';
import {
  BookOpen,
  CirclePlus,
  FolderOpen,
  Monitor,
  Moon,
  Sun,
} from 'lucide-react';
import {useTheme} from 'next-themes';

import {AnthillMark} from '@/components/kit/anthill-mark';
import {StatusDot} from '@/components/kit/status-dot';
import {Avatar, AvatarFallback} from '@/components/ui/avatar';
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupContent,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuBadge,
  SidebarMenuButton,
  SidebarMenuItem,
} from '@/components/ui/sidebar';
import {useMissionList} from '@/hooks/use-mission-list';
import {useSessionActions} from '@/hooks/use-session-actions';

import {VIEWS, type View} from '@/lib/views';

import type {LlmStatus, SessionView} from '../types';

const THEME_NEXT = {system: 'light', light: 'dark', dark: 'system'} as const;

export function AppSidebar({
  view,
  onViewChange,
  isEditing,
  session,
  isConnected,
  llmStatus,
  onNewSession,
  onToggleChat,
  isChatOpen,
  ...props
}: ComponentProps<typeof Sidebar> & {
  view: View;
  onViewChange: (view: View) => void;
  isEditing: boolean;
  session: SessionView | null;
  isConnected: boolean;
  llmStatus: LlmStatus | null;
  onNewSession: () => void;
  onToggleChat: () => void;
  isChatOpen: boolean;
}) {
  const {missions} = useMissionList();
  const {act, guarded, confirmDialog} = useSessionActions(session);
  const {theme = 'system', setTheme} = useTheme();
  const themeKey = (theme in THEME_NEXT ? theme : 'system') as keyof typeof THEME_NEXT;
  const ThemeIcon = themeKey === 'light' ? Sun : themeKey === 'dark' ? Moon : Monitor;
  const llmName = llmStatus?.enabled ? (llmStatus.model ?? 'LLM') : 'LLM off';
  const llmLine = !llmStatus
    ? 'Server unreachable'
    : !llmStatus.enabled
      ? 'Start with --llm'
      : llmStatus.connected
        ? 'Connected'
        : (llmStatus.error ?? 'Not checked yet');

  return (
    <Sidebar collapsible="offcanvas" {...props}>
      <SidebarHeader>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton
              className="hover:bg-transparent data-[slot=sidebar-menu-button]:p-1.5!"
              onClick={() => onViewChange('overview')}
            >
              <AnthillMark className="size-6! [--logo-eyes:var(--sidebar)]" />
              <span className="text-lg font-bold tracking-[-0.06em]">ANTHILL</span>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>

      <SidebarContent>
        <SidebarGroup>
          <SidebarGroupContent className="flex flex-col gap-2">
            <SidebarMenu>
              <SidebarMenuItem>
                <SidebarMenuButton
                  tooltip="New session"
                  onClick={onNewSession}
                  className="min-w-8 bg-primary text-primary-foreground duration-200 ease-linear hover:bg-primary/90 hover:text-primary-foreground active:bg-primary/90 active:text-primary-foreground"
                >
                  <CirclePlus />
                  <span>New session</span>
                </SidebarMenuButton>
              </SidebarMenuItem>
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>

        <SidebarGroup>
          <SidebarGroupLabel>Simulation</SidebarGroupLabel>
          <SidebarGroupContent>
            <SidebarMenu>
              {VIEWS.filter(v => v.id !== 'editor' || isEditing).map(v => (
                <SidebarMenuItem key={v.id}>
                  <SidebarMenuButton
                    tooltip={v.title}
                    isActive={view === v.id}
                    disabled={isEditing && v.id !== 'editor'}
                    onClick={() => onViewChange(v.id)}
                  >
                    <v.icon />
                    <span>{v.title}</span>
                  </SidebarMenuButton>
                  {v.id === 'editor' && <SidebarMenuBadge className="text-primary">Drawing</SidebarMenuBadge>}
                  {v.id === 'timeline' && session && session.checkpoints.length > 0 && (
                    <SidebarMenuBadge>{session.checkpoints.length}</SidebarMenuBadge>
                  )}
                </SidebarMenuItem>
              ))}
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>

        <SidebarGroup className="group-data-[collapsible=icon]:hidden">
          <SidebarGroupLabel>Saved missions</SidebarGroupLabel>
          <SidebarMenu>
            {missions.slice(0, 5).map(m => (
              <SidebarMenuItem key={m.file}>
                <SidebarMenuButton
                  isActive={m.file === session?.saved_file}
                  disabled={!session || isEditing}
                  onClick={() =>
                    guarded('Open mission?', 'Open', async () => {
                      await act('load', {file: m.file});
                    })
                  }
                >
                  <FolderOpen />
                  <span>{m.name}</span>
                </SidebarMenuButton>
              </SidebarMenuItem>
            ))}
            <SidebarMenuItem>
              <SidebarMenuButton className="text-sidebar-foreground/70" onClick={() => onViewChange('missions')}>
                <span className="font-mono text-[11px] tracking-wider uppercase">
                  {missions.length ? `All missions (${missions.length})` : 'No saved missions'}
                </span>
              </SidebarMenuButton>
            </SidebarMenuItem>
          </SidebarMenu>
        </SidebarGroup>

        <SidebarGroup className="mt-auto">
          <SidebarGroupContent>
            <SidebarMenu>
              <SidebarMenuItem>
                <SidebarMenuButton onClick={() => setTheme(THEME_NEXT[themeKey])}>
                  <ThemeIcon />
                  <span>Theme: {themeKey}</span>
                </SidebarMenuButton>
              </SidebarMenuItem>
              <SidebarMenuItem>
                <SidebarMenuButton asChild>
                  <a href="https://anthillrobotics.vercel.app/docs" target="_blank" rel="noreferrer">
                    <BookOpen />
                    <span>Docs</span>
                  </a>
                </SidebarMenuButton>
              </SidebarMenuItem>
            </SidebarMenu>
          </SidebarGroupContent>
        </SidebarGroup>
      </SidebarContent>

      <SidebarFooter>
        <div className="flex items-center gap-2 px-2 py-1 font-mono text-[10px] tracking-wider text-sidebar-foreground/70 uppercase">
          <StatusDot
            variant={isConnected ? 'success' : 'error'}
            label={isConnected ? 'Connected' : 'Disconnected'}
            isPulsing={!isConnected}
          />
          {isConnected ? 'Colony connected' : 'Reconnecting…'}
        </div>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton size="lg" isActive={isChatOpen} tooltip="Operator chat" onClick={onToggleChat}>
              <Avatar className="size-8 rounded-none">
                <AvatarFallback className="rounded-none bg-primary font-mono text-xs text-primary-foreground">
                  AI
                </AvatarFallback>
              </Avatar>
              <div className="grid flex-1 text-left text-sm leading-tight">
                <span className="truncate font-medium">{llmName}</span>
                <span className="truncate text-xs text-sidebar-foreground/60">{llmLine}</span>
              </div>
              <StatusDot
                variant={!llmStatus ? 'error' : !llmStatus.enabled ? 'neutral' : llmStatus.connected ? 'success' : 'warning'}
                label="LLM status"
              />
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarFooter>
      {confirmDialog}
    </Sidebar>
  );
}
