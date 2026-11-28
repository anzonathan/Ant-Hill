# AGENTS.md

Project-specific guidance for AI coding agents working on the Anthill web app.

## Stack

- React 19 + Vite, TypeScript, Tailwind CSS v4 (`@tailwindcss/vite`), shadcn/ui (Radix).
- Package manager: pnpm. `pnpm dev` proxies `/api` to `anthill run --web` (port 8000).
- `pnpm build` writes to `../anthill/web_dist`, which the FastAPI server serves.

## Layout

Modelled on the shadcn `dashboard-01` block (same as the Anthill website demo):

- `src/App.tsx`: `SidebarProvider` + inset + a full-height operator chat column on the right
  (header "Operator" button or `]` folds it; a sheet on phones). The inset holds the header,
  `StatStrip`, the map card beside the active view's panel card, and `FleetTable` below.
  Cmd/Ctrl+B folds the sidebar.
- `src/components/new-mission-dialog.tsx`: the near-full-screen New mission dialog. It opens
  once when the simulator first answers, and from the sidebar's New session button. It sets
  the simulator (2D, MuJoCo, or Real robots with per-robot addresses and **Test connection**)
  and the arena size (width, height, grid) for Blank and Draw maps.
- `src/lib/views.ts`: the **Simulation** views listed in the sidebar — Overview, Timeline, Missions,
  Replay, Drive, Map editor (only while drawing). New features get a view here.
- `src/components/app-sidebar.tsx`, `dashboard-header.tsx`, `stat-strip.tsx`, `fleet-table.tsx`:
  the dashboard frame.
- `src/components/panels/`: Timeline, Missions, Replay panels. `DrivePanel`, `EditorPanel`,
  `TaskPanels` (task replay) and `ChatPanel` live in `src/components/`.
- `src/hooks/use-session-actions.tsx`: session actions with busy state, toasts and the
  unsaved-changes confirm. `use-mission-list.ts`: shared saved-missions list.
- `src/components/ui/`: stock shadcn components. Add more with `pnpm dlx shadcn@latest add <name>`;
  afterwards, check `src/index.css` for injected default colours and remove them.
- `src/components/kit/`: Anthill building blocks (Section/FoldSection, StatGrid, ListRow,
  StatusDot, IconButton, NumberField, FileButton, ChatMarkdown, AnthillMark).
- `src/components/SimCanvas.tsx`: canvas renderer; interpolates robot poses in live view.

## Styling rules

- Brand tokens live in `src/styles/anthill-theme.css` (shared with the Anthill website).
  Use semantic classes (`bg-card`, `text-muted-foreground`, `bg-primary`) or the CSS variables;
  don't hard-code hex values in components.
- Corners are square (`--radius: 0`). Labels use the mono uppercase style (`SectionTitle`).
- Sensor Lime (`--status-completed` in dark mode) means live / verified only.
- Canvas colours come from CSS variables via `src/palette.ts` (`--robot-<hue>`, `--status-*`).
- Action feedback goes through `sonner` toasts (`toast.success` / `toast.error`).
- Respect `prefers-reduced-motion` for any new animation.
