export function PanelEmpty({title}: {title: string}) {
  return (
    <div className="flex flex-col gap-1 p-4">
      <p className="font-semibold">{title}</p>
      <p className="text-sm text-muted-foreground">Waiting for the simulator…</p>
    </div>
  );
}
