// Missions: name and save the current mission, open saved ones, and start a new session
// (robots, seed, simulator, robot model, LLM, map).

import {useEffect, useState} from 'react';
import {Download, FolderOpen, Loader2, Play, Save} from 'lucide-react';
import {toast} from 'sonner';

import {FileButton, Field, NumberField} from '@/components/kit/fields';
import {ListRow} from '@/components/kit/list-row';
import {FoldSection} from '@/components/kit/section';
import {StatusDot} from '@/components/kit/status-dot';
import {Badge} from '@/components/ui/badge';
import {Button} from '@/components/ui/button';
import {Input} from '@/components/ui/input';
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import {ToggleGroup, ToggleGroupItem} from '@/components/ui/toggle-group';
import {missionsChanged, useMissionList} from '@/hooks/use-mission-list';
import {useSessionActions} from '@/hooks/use-session-actions';
import {seconds, sessionStatus} from '@/lib/session';
import {cn} from '@/lib/utils';

import {
  fetchLlmModels,
  LLM_MODEL_EVENT,
  setLlmModel,
  uploadRobotModel,
  useRobotModels,
  type RobotModel,
} from '../../api';
import type {SessionView} from '../../types';
import {PanelEmpty} from './PanelEmpty';

const MAX_AGENTS = 32;
const MAX_MUJOCO_AGENTS = 8; // anthill/session.py MAX_MUJOCO_AGENTS

const MODEL_GROUPS: [RobotModel['kind'][], string][] = [
  [['profile'], 'Robots'],
  [['uploaded', 'discovered'], 'URDF models'],
  [['builtin'], 'Simple shapes'],
];

export function MissionsPanel({session}: {session: SessionView | null}) {
  const {missions, folder} = useMissionList();
  const {act, busy, guarded, confirmDialog} = useSessionActions(session);

  const [nameDraft, setNameDraft] = useState(session?.name ?? '');
  const [syncedName, setSyncedName] = useState(session?.name);
  if (session?.name !== syncedName) {
    setSyncedName(session?.name);
    setNameDraft(session?.name ?? '');
  }

  const [agents, setAgents] = useState(session?.config.agents ?? 4);
  const [seed, setSeed] = useState(session?.config.seed ?? 42);
  const [embodiment, setEmbodiment] = useState(session?.config.embodiment ?? 'point');
  const [backend, setBackend] = useState<string>(session?.config.backend ?? 'sim2d');
  const robotModels = useRobotModels();
  const [isUploading, setIsUploading] = useState(false);
  const [llmModels, setLlmModels] = useState<string[]>([]);
  const [llmModel, setLlmModelState] = useState<string | null>(null);
  const maxAgents = backend === 'mujoco' ? MAX_MUJOCO_AGENTS : MAX_AGENTS;
  const [mapSource, setMapSource] = useState('current');
  const [obstacles, setObstacles] = useState(0);
  const [newName, setNewName] = useState('');

  useEffect(() => {
    let isClosed = false;
    fetchLlmModels()
      .then(data => {
        if (isClosed) return;
        setLlmModels(data.models);
        setLlmModelState(data.current);
      })
      .catch(() => undefined); // chat off or provider down: the picker stays empty
    const onChange = (event: Event) => setLlmModelState((event as CustomEvent<string>).detail);
    window.addEventListener(LLM_MODEL_EVENT, onChange);
    return () => {
      isClosed = true;
      window.removeEventListener(LLM_MODEL_EVENT, onChange);
    };
  }, []);

  if (!session) return <PanelEmpty title="Missions" />;

  const status = sessionStatus(session);
  const dt = session.dt;

  const uploadModel = async (list: File[]) => {
    const main = list.find(f => /\.(urdf|xml)$/i.test(f.name));
    if (!main) {
      toast.error('Pick the .urdf (or MJCF .xml) together with its mesh files.');
      return;
    }
    setIsUploading(true);
    try {
      const model = await uploadRobotModel(main.name.replace(/\.[^.]+$/, ''), list);
      robotModels.refresh();
      setEmbodiment(model.id);
      toast.success(`Added ${model.label}`);
    } catch (err) {
      toast.error((err as Error).message);
    } finally {
      setIsUploading(false);
    }
  };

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

  const modelGroups = MODEL_GROUPS.map(([kinds, title]) => ({
    title,
    models: robotModels.models.filter(m => kinds.includes(m.kind)),
  })).filter(g => g.models.length);
  const modelDescription = robotModels.models.find(m => m.id === embodiment)?.description;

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

        <div id="new-session" className="scroll-mt-4">
          <FoldSection id="new-session" title="New session">
            <Field label="Name" htmlFor="new-session-name">
              <Input
                id="new-session-name"
                placeholder="Mission name (optional)"
                value={newName}
                onChange={e => setNewName(e.target.value)}
                className="h-8"
              />
            </Field>
            <div className="grid grid-cols-2 gap-2">
              <NumberField label="Robots" value={agents} min={1} max={maxAgents} isInteger onChange={setAgents} />
              <NumberField label="Seed" value={seed} isInteger onChange={setSeed} />
            </div>
            <Field
              label="Simulator"
              description={
                backend === 'mujoco'
                  ? `3D physics, up to ${MAX_MUJOCO_AGENTS} robots. Also opens a MuJoCo window (on macOS, start Anthill with mjpython).`
                  : 'Fast 2D kinematics.'
              }
            >
              <ToggleGroup
                type="single"
                variant="outline"
                size="sm"
                className="w-full"
                value={backend}
                onValueChange={next => {
                  if (!next) return;
                  setBackend(next);
                  if (next === 'mujoco') setAgents(a => Math.min(a, MAX_MUJOCO_AGENTS));
                }}
              >
                <ToggleGroupItem value="sim2d" className="flex-1">
                  2D
                </ToggleGroupItem>
                <ToggleGroupItem value="mujoco" className="flex-1">
                  MuJoCo
                </ToggleGroupItem>
              </ToggleGroup>
            </Field>
            <Field label="Robot model" description={modelDescription}>
              <Select value={embodiment} onValueChange={setEmbodiment}>
                <SelectTrigger size="sm" className="w-full">
                  <SelectValue placeholder={robotModels.error ?? 'No robot models found'} />
                </SelectTrigger>
                <SelectContent>
                  {modelGroups.map(g => (
                    <SelectGroup key={g.title}>
                      <SelectLabel>{g.title}</SelectLabel>
                      {g.models.map(m => (
                        <SelectItem key={m.id} value={m.id}>
                          {m.label}
                        </SelectItem>
                      ))}
                    </SelectGroup>
                  ))}
                </SelectContent>
              </Select>
            </Field>
            <Field label="Add a robot model" description="Select the .urdf (or MJCF .xml) and all its mesh files (.stl, .obj) together.">
              <FileButton
                label={isUploading ? 'Checking the model…' : 'Upload URDF and meshes…'}
                accept=".urdf,.xml,.stl,.obj,.msh,.png"
                isMultiple
                isBusy={isUploading}
                onFiles={f => void uploadModel(f)}
              />
            </Field>
            {llmModels.length > 0 && (
              <Field label="LLM" description="Model the chat operator uses; same as the picker in the Operator view.">
                <Select
                  value={llmModel ?? undefined}
                  onValueChange={next => {
                    setLlmModelState(next);
                    setLlmModel(next).catch((err: unknown) => toast.error((err as Error).message));
                  }}
                >
                  <SelectTrigger size="sm" className="w-full">
                    <SelectValue placeholder="Choose a model" />
                  </SelectTrigger>
                  <SelectContent>
                    {llmModels.map(m => (
                      <SelectItem key={m} value={m}>
                        {m}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </Field>
            )}
            <Field label="Map">
              <ToggleGroup
                type="single"
                variant="outline"
                size="sm"
                className="w-full"
                value={mapSource}
                onValueChange={v => v && setMapSource(v)}
              >
                <ToggleGroupItem value="current" className="flex-1">
                  Keep
                </ToggleGroupItem>
                <ToggleGroupItem value="blank" className="flex-1">
                  Blank
                </ToggleGroupItem>
                <ToggleGroupItem value="draw" className="flex-1">
                  Draw
                </ToggleGroupItem>
              </ToggleGroup>
            </Field>
            <NumberField
              label="Random obstacles"
              description="Added to the map with the seed above."
              value={obstacles}
              min={0}
              max={60}
              isInteger
              onChange={setObstacles}
            />
            <Button
              className="w-full"
              disabled={busy === 'new_session'}
              onClick={() =>
                guarded('Start a new session?', 'Start', async () => {
                  const ok = await act('new_session', {
                    agents,
                    seed,
                    embodiment,
                    backend,
                    map: mapSource,
                    random_obstacles: obstacles,
                    name: newName,
                  });
                  if (ok) setNewName('');
                })
              }
            >
              {busy === 'new_session' ? <Loader2 className="animate-spin" /> : <Play />}
              {mapSource === 'draw' ? 'Draw map and start' : 'Start new session'}
            </Button>
          </FoldSection>
        </div>
      </div>
      {confirmDialog}
    </div>
  );
}
