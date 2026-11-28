// Missions: name and save the current mission, open saved ones, or set up a new one
// (the New mission dialog).

import {useState} from 'react';
import {Download, FolderOpen, Loader2, Plus, Save} from 'lucide-react';
import {toast} from 'sonner';

import {FileButton} from '@/components/kit/fields';
import {ListRow} from '@/components/kit/list-row';
import {FoldSection} from '@/components/kit/section';
import {StatusDot} from '@/components/kit/status-dot';
import {Badge} from '@/components/ui/badge';
import {Button} from '@/components/ui/button';
import {Input} from '@/components/ui/input';
import {missionsChanged, useMissionList} from '@/hooks/use-mission-list';
import {useSessionActions} from '@/hooks/use-session-actions';
import {seconds, sessionStatus} from '@/lib/session';
import {cn} from '@/lib/utils';

import type {SessionView} from '../../types';
import {PanelEmpty} from './PanelEmpty';

export function MissionsPanel({
  session,
  onNewMission,
}: {
  session: SessionView | null;
  onNewMission: () => void;
}) {
  const {missions, folder} = useMissionList();
  const {act, busy, guarded, confirmDialog} = useSessionActions(session);

  const [nameDraft, setNameDraft] = useState(session?.name ?? '');
  const [syncedName, setSyncedName] = useState(session?.name);
  if (session?.name !== syncedName) {
    setSyncedName(session?.name);
    setNameDraft(session?.name ?? '');
  }

  if (!session) return <PanelEmpty title="Missions" />;

  const status = sessionStatus(session);
  const dt = session.dt;

  const rename = () => {
    if (nameDraft.trim() && nameDraft !== session.name) void act('rename', {name: nameDraft});
  };

  const save = async () => {
    if (await act('save', {name: nameDraft.trim() || session.name})) missionsChanged();
  };

  const importMission = async (files: File[]) => {
    const file = files[0];
    if (!file) return;
    let mission: unknown;
    try {
      mission = JSON.parse(await file.text());
    } catch {
      toast.error(`${file.name} is not JSON`);
      return;
    }
    guarded('Open mission?', 'Open', async () => {
      await act('load', {mission});
    });
  };

  return (
    <div className="flex flex-col">
      <div className="flex flex-col gap-2 border-b px-4 pt-4 pb-3">
        <Input
          aria-label="Mission name"
          value={nameDraft}
          onChange={e => setNameDraft(e.target.value)}
          onKeyDown={e => {
            if (e.key === 'Enter') (e.target as HTMLInputElement).blur();
          }}
          onBlur={rename}
          className="h-9 border-transparent bg-transparent px-1 text-lg font-bold tracking-tight shadow-none hover:border-input focus-visible:border-input dark:bg-transparent"
        />
        <div className="flex flex-wrap items-center gap-2 px-1 text-sm">
          <StatusDot variant={status.variant} label={status.label} isPulsing={session.status === 'running'} />
          <span>{status.label}</span>
          <Badge
            variant="outline"
            className={cn(
              'ml-auto font-mono text-[10px] uppercase',
              session.is_dirty && 'border-[var(--status-pending)] text-foreground',
            )}
          >
            {session.is_dirty ? 'Unsaved' : session.saved_file ? 'Saved' : 'Not saved'}
          </Badge>
        </div>
        {session.notice && <p className="px-1 text-xs text-muted-foreground">{session.notice}</p>}
        <div className="flex flex-wrap gap-1.5 pt-1">
          <Button size="sm" onClick={() => void save()} disabled={busy === 'save'}>
            {busy === 'save' ? <Loader2 className="animate-spin" /> : <Save />}
            Save mission
          </Button>
          {session.saved_file && !session.is_dirty && (
            <Button size="sm" variant="outline" asChild>
              <a href={`/api/missions/${encodeURIComponent(session.saved_file)}`} download>
                <Download />
                Download
              </a>
            </Button>
          )}
          <FileButton label="Open file…" accept="application/json,.json" onFiles={f => void importMission(f)} />
          <Button size="sm" variant="outline" onClick={onNewMission}>
            <Plus />
            New mission…
          </Button>
        </div>
      </div>

      <div className="flex flex-col px-4">
        <FoldSection id="saved" title="Saved missions" meta={missions.length || undefined}>
          {missions.length ? (
            <ul className="-mx-2">
              {missions.map(m => (
                <ListRow
                  key={m.file}
                  start={<FolderOpen className="size-3.5 text-muted-foreground" />}
                  title={m.name}
                  description={`${m.agents} × ${m.embodiment} · seed ${m.seed} · ${seconds(m.end_step * dt)} · ${m.checkpoints} cp`}
                  isSelected={m.file === session.saved_file}
                  onClick={() =>
                    guarded('Open mission?', 'Open', async () => {
                      await act('load', {file: m.file});
                    })
                  }
                />
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">
              No saved missions yet.{' '}
              <span className="font-mono text-[11px] break-all" title={folder || 'missions/'}>
                {(folder || 'missions/').split('/').filter(Boolean).slice(-2).join('/')}/
              </span>
            </p>
          )}
        </FoldSection>

      </div>
      {confirmDialog}
    </div>
  );
}
