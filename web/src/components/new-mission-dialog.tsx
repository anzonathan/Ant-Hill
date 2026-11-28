// Near-full-screen "New mission" dialog: opens when the web app starts, and from the
// sidebar's New session button. Set up the colony (simulated or real robots) and the
// arena on the left, check the summary on the right (or reopen a saved mission), then start.

import {useEffect, useState, type ReactNode} from 'react';
import {FolderOpen, Loader2, Play, Plus, Radio, Save, X} from 'lucide-react';
import {toast} from 'sonner';

import {AnthillMark} from '@/components/kit/anthill-mark';
import {FileButton, Field, NumberField} from '@/components/kit/fields';
import {IconButton} from '@/components/kit/icon-button';
import {ListRow} from '@/components/kit/list-row';
import {SectionTitle} from '@/components/kit/section';
import {StatusDot} from '@/components/kit/status-dot';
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
  probeRobots,
  setLlmModel,
  uploadRobotModel,
  useEnvironments,
  useKnownRobots,
  useRobotModels,
  type Environment,
  type RobotModel,
  type RobotProbe,
} from '../api';
import type {SessionView} from '../types';

const MAX_AGENTS = 32;
const MAX_MUJOCO_AGENTS = 8; // anthill/session.py MAX_MUJOCO_AGENTS
// Arena limits: anthill/session.py MIN_ARENA_M, MAX_ARENA_M, *_RESOLUTION_M, MAX_ARENA_CELLS.
const MIN_ARENA_M = 0.5;
const MAX_ARENA_M = 100;
const MIN_GRID_CM = 2;
const MAX_GRID_CM = 100;
const MAX_ARENA_CELLS = 250_000;
const DEFAULT_PORT = 9100;

const SIMULATORS: Record<string, {label: string; summary: string}> = {
  sim2d: {label: '2D', summary: '2D kinematics'},
  mujoco: {label: 'MuJoCo', summary: 'MuJoCo (3D physics)'},
  real: {label: 'Real robots', summary: 'Real robots (MasterPi bridge)'},
};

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
const cm = (v: number) => `${Number((v * 100).toFixed(1))} cm`;

/** "192.168.1.41" and "192.168.1.41:9100" name the same bridge. */
const addressKey = (spec: string) => {
  const s = spec.trim();
  return /:\d+$/.test(s) ? s : `${s}:${DEFAULT_PORT}`;
};

function probeLabel(p: RobotProbe | undefined) {
  if (!p) return {variant: 'neutral' as const, text: 'Not checked'};
  if (!p.ok) return {variant: 'error' as const, text: p.error ?? 'No reply'};
  const bits = [p.live ? 'Live in this session' : 'Answering'];
  if (p.battery_v !== null) bits.push(`${p.battery_v.toFixed(1)} V`);
  if (p.sonar_m !== null) bits.push(`sonar ${p.sonar_m.toFixed(2)} m`);
  return {variant: 'success' as const, text: bits.join(' · ')};
}

type RobotRow = {id: number; address: string};
let nextRowId = 0;
const row = (address = ''): RobotRow => ({id: nextRowId++, address});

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
  const knownRobots = useKnownRobots();
  const [robotRows, setRobotRows] = useState<RobotRow[]>(() => {
    const given = session?.config.robots ?? [];
    return given.length ? given.map(a => row(a)) : [row()];
  });
  // Probe results by address key; cleared for an address when it is edited.
  const [probes, setProbes] = useState<Record<string, RobotProbe>>({});
  const [isProbing, setIsProbing] = useState(false);
  const currentWorld = session?.config.world ?? {width: 12, height: 8, resolution: 0.25};
  const [width, setWidth] = useState(currentWorld.width);
  const [height, setHeight] = useState(currentWorld.height);
  const [gridCm, setGridCm] = useState(Number((currentWorld.resolution * 100).toFixed(1)));
  const [mapSource, setMapSource] = useState('current');
  const [obstacles, setObstacles] = useState(0);
  const [environmentId, setEnvironmentId] = useState('');
  const [saveName, setSaveName] = useState('');
  const [isUploading, setIsUploading] = useState(false);
  const [llmModels, setLlmModels] = useState<string[]>([]);
  const [llmModel, setLlmModelState] = useState<string | null>(null);
  const maxAgents = backend === 'mujoco' ? MAX_MUJOCO_AGENTS : MAX_AGENTS;
  const isReal = backend === 'real';
  const addresses = robotRows.map(r => r.address.trim()).filter(Boolean);
  const duplicate = addresses.find((a, i) => addresses.findIndex(b => addressKey(b) === addressKey(a)) !== i);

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

  const setRowAddress = (id: number, address: string) =>
    setRobotRows(rows => rows.map(r => (r.id === id ? {...r, address} : r)));
  const removeRow = (id: number) =>
    setRobotRows(rows => (rows.length > 1 ? rows.filter(r => r.id !== id) : [row()]));
  const addRobot = (address = '') =>
    setRobotRows(rows => {
      const empty = rows.find(r => !r.address.trim());
      if (address && empty) return rows.map(r => (r.id === empty.id ? {...r, address} : r));
      return rows.length >= MAX_AGENTS ? rows : [...rows, row(address)];
    });
  const unlisted = knownRobots.filter(k => !addresses.some(a => addressKey(a) === k.address));

  const testConnection = async () => {
    if (!addresses.length) return;
    setIsProbing(true);
    try {
      const results = await probeRobots(addresses);
      setProbes(prev => {
        const next = {...prev};
        results.forEach((r, i) => (next[addressKey(addresses[i])] = r));
        return next;
      });
      const answering = results.filter(r => r.ok).length;
      if (answering === results.length) toast.success(`All ${answering} robot${answering === 1 ? '' : 's'} answering`);
      else toast.error(`${results.length - answering} of ${results.length} robots not answering`);
    } catch (err) {
      toast.error((err as Error).message);
    } finally {
      setIsProbing(false);
    }
  };
  const probed = addresses.map(a => probes[addressKey(a)]);
  const answering = probed.filter(p => p?.ok).length;
  const isProbed = addresses.length > 0 && probed.every(Boolean);

  const modelGroups = MODEL_GROUPS.map(([kinds, title]) => ({
    title,
    models: robotModels.models.filter(m => kinds.includes(m.kind)),
  })).filter(g => g.models.length);
  const model = robotModels.models.find(m => m.id === embodiment);
  const environment = environments.find(e => e.id === environmentId) ?? environments[0];
  const needsEnvironment = mapSource === 'environment' && !environment;
  // Driving real robots: saved missions can't be replayed (they would move the robots).
  const isHardware = session?.config.backend === 'real';
  // Keep and Saved bring their own size; Blank and Draw take the arena fields.
  const isArenaEditable = mapSource === 'blank' || mapSource === 'draw';
  const arena =
    mapSource === 'environment' && environment
      ? {width: environment.width, height: environment.height, resolution: environment.resolution}
      : isArenaEditable
        ? {width, height, resolution: gridCm / 100}
        : currentWorld;
  const cells = Math.ceil(arena.width / arena.resolution) * Math.ceil(arena.height / arena.resolution);
  const isArenaTooFine = isArenaEditable && cells > MAX_ARENA_CELLS;
  const robotProblem = !isReal
    ? null
    : !addresses.length
      ? 'Add at least one robot address.'
      : duplicate
        ? `${duplicate} is listed twice.`
        : null;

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
        ...(isArenaEditable ? {width, height, resolution: gridCm / 100} : {}),
        ...(isReal ? {robots: addresses} : {}),
      });
      if (ok) onDone();
    });

  const open = (file: string) =>
    guarded('Open mission?', 'Open', async () => {
      if (await act('load', {file})) onDone();
    });

  const summary: [string, ReactNode][] = [
    ['Name', name.trim() || 'Auto-named'],
    ['Robots', `${isReal ? addresses.length : agents} × ${model?.label ?? embodiment}`],
    ['Simulator', SIMULATORS[backend]?.summary ?? backend],
    ...(isReal
      ? ([['Connection', isProbed ? `${answering} of ${addresses.length} answering` : 'Not tested']] as [
          string,
          ReactNode,
        ][])
      : []),
    ['Seed', seed],
    ['Map', mapSource === 'environment' ? (environment?.name ?? 'None saved yet') : MAP_LABEL[mapSource]],
    ['Arena', `${metres(arena.width)} × ${metres(arena.height)} · ${cm(arena.resolution)} grid`],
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
              {isReal ? (
                <Field label="Robots" description="One per address below.">
                  <p className="flex h-8 items-center text-sm font-medium tabular-nums">{addresses.length}</p>
                </Field>
              ) : (
                <NumberField label="Robots" value={agents} min={1} max={maxAgents} isInteger onChange={setAgents} />
              )}
              <NumberField label="Seed" value={seed} isInteger onChange={setSeed} />
            </div>
            <Field
              label="Simulator"
              description={
                backend === 'mujoco'
                  ? `3D physics, up to ${MAX_MUJOCO_AGENTS} robots. Also opens a MuJoCo window (on macOS, start Anthill with mjpython).`
                  : isReal
                    ? 'Drives MasterPi robots over Wi-Fi through their Anthill bridge. Poses are dead-reckoned from where you place them.'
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
                  if (next === 'real' && robotModels.models.some(m => m.id === 'masterpi')) setEmbodiment('masterpi');
                }}
              >
                {Object.entries(SIMULATORS).map(([value, {label}]) => (
                  <ToggleGroupItem key={value} value={value} className="flex-1">
                    {label}
                  </ToggleGroupItem>
                ))}
              </ToggleGroup>
            </Field>
          </Group>

          {isReal && (
            <Group title="Connect robots">
              <p className="text-xs text-muted-foreground">
                Each robot&apos;s bridge address, in ant order (default port {DEFAULT_PORT}). Set robots up once
                with <code className="font-mono">deploy/deploy_swarm.sh</code>. Testing sends only a stop
                command, so wheels never move.
              </p>
              <ul className="flex flex-col gap-2">
                {robotRows.map((r, i) => {
                  const status = probeLabel(r.address.trim() ? probes[addressKey(r.address)] : undefined);
                  return (
                    <li key={r.id} className="grid grid-cols-[3.5rem_minmax(0,1fr)_auto] items-center gap-x-2 gap-y-1">
                      <label htmlFor={`robot-${r.id}`} className="font-mono text-xs text-muted-foreground">
                        ant_{i}
                      </label>
                      <Input
                        id={`robot-${r.id}`}
                        className="h-8 font-mono"
                        placeholder="192.168.1.41"
                        spellCheck={false}
                        autoComplete="off"
                        value={r.address}
                        onChange={e => setRowAddress(r.id, e.target.value)}
                        onKeyDown={e => {
                          if (e.key === 'Enter') void testConnection();
                        }}
                      />
                      <IconButton label={`Remove ant_${i}`} onClick={() => removeRow(r.id)}>
                        <X />
                      </IconButton>
                      {r.address.trim() && (
                        <p className="col-start-2 flex min-w-0 items-center gap-2 text-xs text-muted-foreground">
                          <StatusDot variant={status.variant} label={status.text} />
                          <span className="truncate">{status.text}</span>
                        </p>
                      )}
                    </li>
                  );
                })}
              </ul>
              <div className="flex flex-wrap gap-2">
                <Button variant="outline" size="sm" onClick={() => addRobot()} disabled={robotRows.length >= MAX_AGENTS}>
                  <Plus />
                  Add robot
                </Button>
                <Button size="sm" onClick={() => void testConnection()} disabled={!addresses.length || isProbing}>
                  {isProbing ? <Loader2 className="animate-spin" /> : <Radio />}
                  {isProbing ? 'Testing…' : 'Test connection'}
                </Button>
              </div>
              {unlisted.length > 0 && (
                <Field label="Calibrated robots" description="From calibration.json. Click to add.">
                  <div className="flex flex-wrap gap-2">
                    {unlisted.map(k => (
                      <Button
                        key={k.address}
                        variant="secondary"
                        size="sm"
                        className="font-mono"
                        title={k.note}
                        onClick={() => addRobot(k.address)}
                      >
                        <Plus />
                        {k.address}
                      </Button>
                    ))}
                  </div>
                </Field>
              )}
              {robotProblem && <p className="text-xs text-destructive">{robotProblem}</p>}
            </Group>
          )}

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
            <div className="grid grid-cols-3 gap-3">
              <NumberField
                label="Width (m)"
                value={isArenaEditable ? width : arena.width}
                min={MIN_ARENA_M}
                max={MAX_ARENA_M}
                step={0.1}
                onChange={setWidth}
                isDisabled={!isArenaEditable}
              />
              <NumberField
                label="Height (m)"
                value={isArenaEditable ? height : arena.height}
                min={MIN_ARENA_M}
                max={MAX_ARENA_M}
                step={0.1}
                onChange={setHeight}
                isDisabled={!isArenaEditable}
              />
              <NumberField
                label="Grid (cm)"
                value={isArenaEditable ? gridCm : Number((arena.resolution * 100).toFixed(1))}
                min={MIN_GRID_CM}
                max={MAX_GRID_CM}
                step={1}
                onChange={setGridCm}
                isDisabled={!isArenaEditable}
              />
            </div>
            <p className={isArenaTooFine ? 'text-xs text-destructive' : 'text-xs text-muted-foreground'}>
              {isArenaTooFine
                ? `${cells.toLocaleString()} grid cells is too many (max ${MAX_ARENA_CELLS.toLocaleString()}): use a coarser grid.`
                : isArenaEditable
                  ? `Arena size, origin bottom-left. ${cells.toLocaleString()} cells.${isReal ? ' Measure the real floor; robots start in a column along the left edge.' : ''}`
                  : mapSource === 'environment'
                    ? 'Set by the saved environment. Choose Blank or Draw to set a new size.'
                    : 'Keeps the current map’s size. Choose Blank or Draw to set a new size.'}
            </p>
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
          {isReal && (
            <p className="border-t pt-4 text-sm text-muted-foreground">
              After you start, place each robot at the start shown in the toast and the Missions panel,
              facing right (+x). Positions are dead-reckoned from there.
            </p>
          )}
          {isHardware && (
            <p className="border-t pt-4 text-sm text-muted-foreground">
              Driving real robots: starting a new mission stops them first. Saved missions can&apos;t be
              replayed while robots are connected.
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
          disabled={busy === 'new_session' || !session || needsEnvironment || isArenaTooFine || !!robotProblem}
        >
          {busy === 'new_session' ? <Loader2 className="animate-spin" /> : <Play />}
          {mapSource === 'draw' ? 'Draw map and start' : isReal ? 'Connect and start' : 'Start mission'}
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
            Choose simulated or real robots and size the arena, then start. The current session keeps running if you close this.
          </DialogDescription>
        </DialogHeader>
        <NewMissionForm session={session} onDone={() => onOpenChange(false)} />
      </DialogContent>
    </Dialog>
  );
}
