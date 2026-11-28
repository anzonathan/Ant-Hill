// Map editor controls: tools, obstacle size, snapping, file save / load, then start.

import {useId, useState} from 'react';
import {CircleAlert, CircleCheck, Circle, Download, Eraser, Loader2, Play, RectangleHorizontal, Sparkles, Trash2, Undo2} from 'lucide-react';

import {FileButton, NumberField} from '@/components/kit/fields';
import {Section} from '@/components/kit/section';
import {StatGrid} from '@/components/kit/stat-grid';
import {Button} from '@/components/ui/button';
import {Kbd} from '@/components/ui/kbd';
import {Label} from '@/components/ui/label';
import {Switch} from '@/components/ui/switch';
import {ToggleGroup, ToggleGroupItem} from '@/components/ui/toggle-group';

import {sessionAction} from '../api';
import type {Editor, EditTool} from '../editor';
import {parseMapFile} from '../editor';

type Props = {
  editor: Editor;
  /** Opened from the mission panel's New session: offer Cancel. */
  isCancellable?: boolean;
};

const TOOL_HINT: Record<EditTool, string> = {
  wall: 'Drag on the map to draw a wall.',
  circle: 'Click to place a round obstacle.',
  erase: 'Click an obstacle to remove it.',
};

export function EditorPanel({editor, isCancellable = false}: Props) {
  const [hint, setHint] = useState<{text: string; isError: boolean} | null>(null);
  const [busy, setBusy] = useState<'start' | 'cancel' | null>(null);
  const snapId = useId();
  const world = editor.world;
  if (!world) return null;

  const save = () => {
    const blob = new Blob([JSON.stringify(world, null, 2)], {type: 'application/json'});
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'anthill_map.json';
    a.click();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  };

  const load = async (files: File[]) => {
    const file = files[0];
    if (!file) return;
    try {
      editor.load(parseMapFile(await file.text()));
      setHint({text: `Loaded ${file.name}`, isError: false});
    } catch (err) {
      setHint({text: `Load failed: ${(err as Error).message}`, isError: true});
    }
  };

  const start = async () => {
    setBusy('start');
    try {
      await editor.start();
    } catch (err) {
      setHint({text: `Start failed: ${(err as Error).message}`, isError: true});
    } finally {
      setBusy(null);
    }
  };

  const cancel = async () => {
    setBusy('cancel');
    try {
      await sessionAction('cancel_edit');
    } catch (err) {
      setHint({text: `Cancel failed: ${(err as Error).message}`, isError: true});
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col animate-in fade-in-0 duration-200">
      <div className="shrink-0 border-b px-4 py-3">
        <p className="font-mono text-[11px] tracking-wider text-primary uppercase">Map editor</p>
        <p className="mt-0.5 text-sm text-muted-foreground">Draw obstacles, then start the run.</p>
      </div>
      <div className="scrollbar-thin flex min-h-0 flex-1 flex-col gap-6 overflow-y-auto p-4">
        <Section title="Tool">
          <ToggleGroup
            type="single"
            variant="outline"
            aria-label="Drawing tool"
            className="w-full"
            value={editor.tool}
            onValueChange={v => v && editor.setTool(v as EditTool)}
          >
            <ToggleGroupItem value="wall" className="flex-1 gap-1.5">
              <RectangleHorizontal /> Wall <Kbd className="ml-1 hidden lg:inline-flex">W</Kbd>
            </ToggleGroupItem>
            <ToggleGroupItem value="circle" className="flex-1 gap-1.5">
              <Circle /> Obstacle <Kbd className="ml-1 hidden lg:inline-flex">O</Kbd>
            </ToggleGroupItem>
            <ToggleGroupItem value="erase" className="flex-1 gap-1.5">
              <Eraser /> Erase <Kbd className="ml-1 hidden lg:inline-flex">E</Kbd>
            </ToggleGroupItem>
          </ToggleGroup>
          <p className="text-xs text-muted-foreground">{TOOL_HINT[editor.tool]}</p>
          <NumberField
            label="Obstacle radius (m)"
            value={editor.radius}
            min={0.05}
            max={Math.min(world.width, world.height) / 2}
            step={0.05}
            onChange={v => editor.setRadius(v)}
          />
          <div className="flex items-center justify-between gap-2">
            <Label htmlFor={snapId} className="text-sm font-normal">
              Snap to grid
            </Label>
            <Switch id={snapId} checked={editor.isSnapping} onCheckedChange={v => editor.setIsSnapping(v)} />
          </div>
        </Section>

        <Section title="Edit">
          <div className="grid grid-cols-3 gap-1.5">
            <Button size="sm" variant="outline" onClick={editor.addRandom}>
              <Sparkles /> +5
            </Button>
            <Button size="sm" variant="outline" disabled={!editor.canUndo} onClick={editor.undo}>
              <Undo2 /> Undo
            </Button>
            <Button size="sm" variant="outline" className="text-destructive hover:text-destructive" onClick={editor.clear}>
              <Trash2 /> Clear
            </Button>
          </div>
        </Section>

        <Section title="File">
          <div className="grid grid-cols-2 gap-1.5">
            <Button size="sm" variant="outline" onClick={save} title="Download as JSON (use with --obstacle-file)">
              <Download /> Save map
            </Button>
            <FileButton label="Load map…" accept="application/json,.json" onFiles={f => void load(f)} />
          </div>
        </Section>

        <StatGrid
          items={[
            ['Size', `${world.width} × ${world.height} m`],
            ['Obstacles', world.circles.length + world.rects.length],
          ]}
        />
      </div>

      <div className="flex shrink-0 flex-col gap-2 border-t bg-card p-4">
        {hint && (
          <p
            role="status"
            className={`flex items-center gap-1.5 text-xs animate-in fade-in-0 ${hint.isError ? 'text-destructive' : 'text-muted-foreground'}`}
          >
            {hint.isError ? <CircleAlert className="size-3.5" /> : <CircleCheck className="size-3.5" />}
            {hint.text}
          </p>
        )}
        <Button className="w-full" onClick={() => void start()} disabled={busy !== null}>
          {busy === 'start' ? <Loader2 className="animate-spin" /> : <Play />}
          Start run
        </Button>
        {isCancellable && (
          <Button variant="ghost" className="w-full" onClick={() => void cancel()} disabled={busy !== null}>
            {busy === 'cancel' && <Loader2 className="animate-spin" />}
            Cancel new session
          </Button>
        )}
      </div>
    </div>
  );
}
