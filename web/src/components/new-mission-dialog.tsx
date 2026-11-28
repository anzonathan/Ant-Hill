// Near-full-screen "New mission" dialog: opens when the web app starts, and from the
// sidebar's New session button. Set up the colony on the left, check the summary on the
// right (or reopen a saved mission), then start.

import {useEffect, useState, type ReactNode} from 'react';
import {FolderOpen, Loader2, Play, Save} from 'lucide-react';
import {toast} from 'sonner';

import {AnthillMark} from '@/components/kit/anthill-mark';
import {FileButton, Field, NumberField} from '@/components/kit/fields';
import {ListRow} from '@/components/kit/list-row';
import {SectionTitle} from '@/components/kit/section';
import {Button} from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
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
import {useMissionList} from '@/hooks/use-mission-list';
import {useSessionActions} from '@/hooks/use-session-actions';
import {seconds} from '@/lib/session';

import {
  fetchLlmModels,
  LLM_MODEL_EVENT,
  setLlmModel,
  uploadRobotModel,
  useEnvironments,
  useRobotModels,
  type Environment,
  type RobotModel,
} from '../api';
import type {SessionView} from '../types';

const MAX_AGENTS = 32;
const MAX_MUJOCO_AGENTS = 8; // anthill/session.py MAX_MUJOCO_AGENTS

const MODEL_GROUPS: [RobotModel['kind'][], string][] = [
  [['profile'], 'Robots'],
  [['uploaded', 'discovered'], 'URDF models'],
  [['builtin'], 'Simple shapes'],
];

const MAP_LABEL: Record<string, string> = {
  current: 'Keep current map',
  blank: 'Blank map',
  draw: 'Draw a map first',
  environment: 'Saved environment',
};

const metres = (v: number) => `${Number(v.toFixed(2))} m`;

function describeEnvironment(env: Environment) {
  const obstacles = env.obstacles === 1 ? '1 obstacle' : `${env.obstacles} obstacles`;
  return `${metres(env.width)} × ${metres(env.height)} · ${obstacles} · ${env.resolution * 100} cm grid`;
}

function Group({title, children}: {title: string; children: ReactNode}) {
  return (
    <section className="flex flex-col gap-3 border-t pt-4 first:border-t-0 first:pt-0">
      <SectionTitle>{title}</SectionTitle>
      {children}
    </section>
  );
}

function NewMissionForm({session, onDone}: {session: SessionView | null; onDone: () => void}) {
  const {act, busy, guarded, confirmDialog} = useSessionActions(session);
  const {missions} = useMissionList();
  const robotModels = useRobotModels();
  const {environments, refresh: refreshEnvironments} = useEnvironments();

  const [name, setName] = useState('');
  const [agents, setAgents] = useState(session?.config.agents ?? 4);
  const [seed, setSeed] = useState(session?.config.seed ?? 42);
  const [embodiment, setEmbodiment] = useState(session?.config.embodiment ?? 'point');
  const [backend, setBackend] = useState<string>(session?.config.backend ?? 'sim2d');
  const [mapSource, setMapSource] = useState('current');
  const [obstacles, setObstacles] = useState(0);
  const [environmentId, setEnvironmentId] = useState('');
  const [saveName, setSaveName] = useState('');
  const [isUploading, setIsUploading] = useState(false);
  const [llmModels, setLlmModels] = useState<string[]>([]);
  const [llmModel, setLlmModelState] = useState<string | null>(null);
  const maxAgents = backend === 'mujoco' ? MAX_MUJOCO_AGENTS : MAX_AGENTS;

  useEffect(() => {
    let isClosed = false;
    fetchLlmModels()
      .then(data => {
        if (isClosed) return;
        setLlmModels(data.models);
        setLlmModelState(data.current);
      })
      .catch(() => undefined); // chat off or provider down: the picker stays hidden
    const onChange = (event: Event) => setLlmModelState((event as CustomEvent<string>).detail);
    window.addEventListener(LLM_MODEL_EVENT, onChange);
    return () => {
      isClosed = true;
      window.removeEventListener(LLM_MODEL_EVENT, onChange);
    };
  }, []);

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

  const modelGroups = MODEL_GROUPS.map(([kinds, title]) => ({
    title,
    models: robotModels.models.filter(m => kinds.includes(m.kind)),
  })).filter(g => g.models.length);
  const model = robotModels.models.find(m => m.id === embodiment);
  const environment = environments.find(e => e.id === environmentId) ?? environments[0];
  const needsEnvironment = mapSource === 'environment' && !environment;
  // Real robots can't be swapped for a new or replayed session (anthill/session.py).
  const isHardware = session?.config.backend === 'real';

  const saveEnvironment = async () => {
    const ok = await act('save_environment', {name: saveName}, {key: 'save_environment'});
    if (ok) {
      setSaveName('');
      refreshEnvironments();
    }
  };

  const start = () =>
    guarded('Start a new mission?', 'Start', async () => {
      const ok = await act('new_session', {
        agents,
        seed,
        embodiment,
        backend,
        map: mapSource,
        environment: environment?.id,
        random_obstacles: obstacles,
        name,
      });
      if (ok) onDone();
    });

  const open = (file: string) =>
    guarded('Open mission?', 'Open', async () => {
      if (await act('load', {file})) onDone();
    });

  const summary: [string, ReactNode][] = [
    ['Name', name.trim() || 'Auto-named'],
    ['Robots', `${agents} × ${model?.label ?? embodiment}`],
    ['Simulator', backend === 'mujoco' ? 'MuJoCo (3D physics)' : '2D kinematics'],
    ['Seed', seed],
    ['Map', mapSource === 'environment' ? (environment?.name ?? 'None saved yet') : MAP_LABEL[mapSource]],
    ['Random obstacles', obstacles],
    ...(llmModel ? ([['Operator LLM', llmModel]] as [string, ReactNode][]) : []),
  ];

  return (
    <>
      <div className="grid min-h-0 flex-1 md:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        {/* Setup */}
        <div className="scrollbar-thin flex min-h-0 flex-col gap-5 overflow-y-auto p-6">
          <Group title="Mission">
            <Field label="Name" htmlFor="mission-name">
              <Input
                id="mission-name"
                autoFocus
                placeholder="e.g. Warehouse sweep"
                value={name}
                onChange={e => setName(e.target.value)}
                onKeyDown={e => {
                  if (e.key === 'Enter') start();
                }}
              />
            </Field>
          </Group>

          <Group title="Colony">
            <div className="grid grid-cols-2 gap-3">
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
          </Group>

          <Group title="Robot model">
            <Field label="Model" description={model?.description}>
              <Select value={embodiment} onValueChange={setEmbodiment}>
                <SelectTrigger className="w-full">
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
          </Group>

          <Group title="World">
            <Field label="Map">
              <ToggleGroup
                type="single"
                variant="outline"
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
                <ToggleGroupItem value="environment" className="flex-1">
                  Saved
                </ToggleGroupItem>
              </ToggleGroup>
            </Field>
            {mapSource === 'environment' && (
              <Field
                label="Environment"
                description={
                  environment
                    ? [environment.description, describeEnvironment(environment)].filter(Boolean).join(' · ')
                    : 'No saved environments yet: save the current map below.'
                }
              >
                <Select value={environment?.id} onValueChange={setEnvironmentId} disabled={!environments.length}>
                  <SelectTrigger className="w-full">
                    <SelectValue placeholder="No saved environments" />
                  </SelectTrigger>
                  <SelectContent>
                    {environments.map(e => (
                      <SelectItem key={e.id} value={e.id}>
                        {e.name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </Field>
            )}
            <NumberField
              label="Random obstacles"
              description="Added to the map with the seed above."
              value={obstacles}
              min={0}
              max={60}
              isInteger
              onChange={setObstacles}
            />
            <Field
              label="Save the current map"
              htmlFor="environment-name"
              description="Keeps its size, grid and obstacles as an environment you can pick under Saved."
            >
              <div className="flex gap-2">
                <Input
                  id="environment-name"
                  placeholder="e.g. Lab floor 4 ft"
                  value={saveName}
                  onChange={e => setSaveName(e.target.value)}
                  onKeyDown={e => {
                    if (e.key === 'Enter' && saveName.trim()) void saveEnvironment();
                  }}
                />
                <Button
                  variant="outline"
                  onClick={() => void saveEnvironment()}
                  disabled={!saveName.trim() || !session || busy === 'save_environment'}
                >
                  {busy === 'save_environment' ? <Loader2 className="animate-spin" /> : <Save />}
                  Save
                </Button>
              </div>
            </Field>
          </Group>

          {llmModels.length > 0 && (
            <Group title="Operator">
              <Field label="LLM" description="Model the chat operator uses.">
                <Select
                  value={llmModel ?? undefined}
                  onValueChange={next => {
                    setLlmModelState(next);
                    setLlmModel(next).catch((err: unknown) => toast.error((err as Error).message));
                  }}
                >
                  <SelectTrigger className="w-full">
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
            </Group>
          )}
        </div>

        {/* Summary + saved missions */}
        <div className="dark scrollbar-thin flex min-h-0 flex-col gap-6 overflow-y-auto bg-background p-6 text-foreground max-md:border-t md:border-l">
          <div className="flex items-center gap-3">
            <AnthillMark className="size-9" />
            <div>
              <p className="font-mono text-[11px] tracking-wider text-primary uppercase">Mission brief</p>
              <p className="text-lg leading-tight font-bold tracking-tight">{name.trim() || 'New mission'}</p>
            </div>
          </div>
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 border-t pt-4 text-sm">
            {summary.map(([k, v]) => (
              <div key={k} className="contents">
                <dt className="text-muted-foreground">{k}</dt>
                <dd className="truncate text-right font-medium tabular-nums">{v}</dd>
              </div>
            ))}
          </dl>
          {isHardware && (
            <p className="border-t pt-4 text-sm text-muted-foreground">
              Driving real robots: this session can&apos;t be replaced or replayed. To change robots or
              the map, stop Anthill (Ctrl+C) and start it again. Saving the current map as an
              environment still works.
            </p>
          )}
          {missions.length > 0 && !isHardware && (
            <div className="flex flex-col gap-2">
              <SectionTitle>Or open a saved mission</SectionTitle>
              <ul className="-mx-2">
                {missions.slice(0, 8).map(m => (
                  <ListRow
                    key={m.file}
                    start={<FolderOpen className="size-3.5 text-muted-foreground" />}
                    title={m.name}
                    description={`${m.agents} × ${m.embodiment} · seed ${m.seed} · ${seconds(m.end_step * (session?.dt ?? 0.02))}`}
                    onClick={() => open(m.file)}
                  />
                ))}
              </ul>
            </div>
          )}
        </div>
      </div>

      <DialogFooter className="shrink-0 border-t px-6 py-4 sm:justify-between">
        <Button variant="ghost" onClick={onDone}>
          {session ? 'Keep the current session' : 'Close'}
        </Button>
        <Button
          size="lg"
          onClick={start}
          disabled={busy === 'new_session' || !session || needsEnvironment || isHardware}
        >
          {busy === 'new_session' ? <Loader2 className="animate-spin" /> : <Play />}
          {mapSource === 'draw' ? 'Draw map and start' : 'Start mission'}
        </Button>
      </DialogFooter>
      {confirmDialog}
    </>
  );
}

export function NewMissionDialog({
  open,
  onOpenChange,
  session,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  session: SessionView | null;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="flex h-[min(92vh,880px)] w-[min(1120px,95vw)] max-w-none flex-col gap-0 overflow-hidden p-0 sm:max-w-none">
        <DialogHeader className="shrink-0 border-b px-6 py-5 text-left">
          <p className="font-mono text-[11px] tracking-wider text-primary uppercase">Simulation · New mission</p>
          <DialogTitle className="text-2xl font-bold tracking-tight">Set up your colony</DialogTitle>
          <DialogDescription>
            Choose the robots, simulator and world, then start. The current session keeps running if you close this.
          </DialogDescription>
        </DialogHeader>
        <NewMissionForm session={session} onDone={() => onOpenChange(false)} />
      </DialogContent>
    </Dialog>
  );
}
