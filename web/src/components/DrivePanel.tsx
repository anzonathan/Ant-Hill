// Keyboard teleop panel: pick a robot, switch keyboard control on, and drive it.

import {useId} from 'react';
import {CircleAlert} from 'lucide-react';

import {Field} from '@/components/kit/fields';
import {Section} from '@/components/kit/section';
import {StatusDot} from '@/components/kit/status-dot';
import {Kbd} from '@/components/ui/kbd';
import {Label} from '@/components/ui/label';
import {Select, SelectContent, SelectItem, SelectTrigger, SelectValue} from '@/components/ui/select';
import {Switch} from '@/components/ui/switch';
import {cn} from '@/lib/utils';

import {driveTarget, type useKeyboardTeleop} from '../teleop';
import type {SimState} from '../types';

const LEGEND: [string[], string][] = [
  [['W', '↑'], 'Forward'],
  [['S', '↓'], 'Backward'],
  [['A', 'D'], 'Sideways (turns robots that cannot strafe)'],
  [['Q', '←', 'E', '→'], 'Turn left · right'],
  [['Shift'], 'Full speed (default half)'],
  [['Space'], 'Stop'],
];

/** A centred bar for a -1…1 drive value. */
function Meter({label, value = 0}: {label: string; value?: number}) {
  const pct = Math.max(-1, Math.min(1, value)) * 50;
  return (
    <div className="flex items-center gap-3">
      <span className="w-16 shrink-0 text-xs text-muted-foreground">{label}</span>
      <div className="relative h-2 flex-1 bg-muted" role="meter" aria-label={label} aria-valuemin={-100} aria-valuemax={100} aria-valuenow={Math.round(value * 100)}>
        <span className="absolute inset-y-0 left-1/2 w-px bg-border" />
        <span
          className="absolute inset-y-0 bg-primary transition-all duration-150 ease-out"
          style={pct >= 0 ? {left: '50%', width: `${pct}%`} : {right: '50%', width: `${-pct}%`}}
        />
      </div>
      <span className="w-10 shrink-0 text-right font-mono text-[11px] tabular-nums">{Math.round(value * 100)}%</span>
    </div>
  );
}

type Props = {
  state: SimState | null;
  robot: string | null;
  onRobotChange: (robot: string) => void;
  isEnabled: boolean;
  onEnabledChange: (isEnabled: boolean) => void;
  teleop: ReturnType<typeof useKeyboardTeleop>;
};

export function DrivePanel({state, robot, onRobotChange, isEnabled, onEnabledChange, teleop}: Props) {
  const switchId = useId();
  const robots = state?.robots.map(r => r.name) ?? [];
  const current = driveTarget(state, robot);
  const isDriving = state?.teleop?.includes(current ?? '') ?? false;
  const canDrive = current !== null && state?.session !== undefined;

  return (
    <div className="flex flex-col gap-6 p-4">
      <p className="text-sm text-muted-foreground">
        Drive one robot with the keyboard. It takes the robot off its task; a chat command takes it
        back. Driving is recorded in the mission and replays exactly.
      </p>

      <div className="flex flex-col gap-3">
        <Field label="Robot">
          <Select value={current ?? undefined} onValueChange={onRobotChange} disabled={robots.length === 0}>
            <SelectTrigger size="sm" className="w-full">
              <SelectValue placeholder="No robots yet" />
            </SelectTrigger>
            <SelectContent>
              {robots.map(r => (
                <SelectItem key={r} value={r}>
                  {r}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </Field>
        <div
          className={cn(
            'flex items-center justify-between gap-3 border p-3 transition-colors',
            isEnabled && 'border-primary bg-primary/5',
          )}
        >
          <div className="min-w-0">
            <Label htmlFor={switchId} className="text-sm">
              Keyboard control
            </Label>
            <p className="mt-0.5 text-xs text-muted-foreground">
              {!canDrive
                ? 'Start a session first.'
                : isEnabled
                  ? 'Keys drive the robot. Typing in a text field is ignored.'
                  : 'Off'}
            </p>
          </div>
          <Switch id={switchId} checked={isEnabled} onCheckedChange={onEnabledChange} disabled={!canDrive} />
        </div>
        {teleop.error && (
          <p role="alert" className="flex items-start gap-2 border border-destructive/40 bg-destructive/10 p-3 text-sm">
            <CircleAlert className="mt-0.5 size-4 shrink-0 text-destructive" />
            <span>
              <span className="font-medium">Keyboard control failed.</span> {teleop.error}
            </span>
          </p>
        )}
      </div>

      {isEnabled && (
        <Section
          title="Live input"
          action={
            <span className="flex items-center gap-1.5 text-xs">
              <StatusDot variant={isDriving ? 'success' : 'neutral'} label={isDriving ? 'Driving' : 'Waiting'} isPulsing={isDriving} />
              {isDriving ? `${current} under control` : 'Waiting for keys'}
            </span>
          }
        >
          <div className="flex flex-col gap-2 animate-in fade-in-0 slide-in-from-top-1 duration-200">
            <Meter label="Forward" value={teleop.drive?.forward} />
            <Meter label="Sideways" value={teleop.drive?.left} />
            <Meter label="Turn" value={teleop.drive?.turn} />
          </div>
        </Section>
      )}

      <Section title="Keys">
        <ul className="flex flex-col gap-2">
          {LEGEND.map(([keys, action]) => (
            <li key={action} className="flex items-center justify-between gap-3 text-sm">
              <span className="flex flex-wrap gap-1">
                {keys.map(k => (
                  <Kbd key={k}>{k}</Kbd>
                ))}
              </span>
              <span className="text-right text-xs text-muted-foreground">{action}</span>
            </li>
          ))}
        </ul>
      </Section>
    </div>
  );
}
