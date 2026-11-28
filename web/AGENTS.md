# AGENTS.md

Project-specific guidance for AI coding agents working on the Anthill web app.

## Stack

- React 19 + Vite, TypeScript, Tailwind CSS v4 (`@tailwindcss/vite`), shadcn/ui (Radix).
- Package manager: pnpm. `pnpm dev` proxies `/api` to `anthill run --web` (port 8000).
- `pnpm build` writes to `../anthill/web_dist`, which the FastAPI server serves.

## Layout

- `src/App.tsx`: header plus three resizable panes (controls · stage · chat) using
  `react-resizable-panels`. Pane sizes persist in localStorage. `[` and `]` fold the side panes.
- `src/components/ui/`: stock shadcn components. Add more with `pnpm dlx shadcn@latest add <name>`.
  Keep edits there minimal (badge corners are squared for the brand).
- `src/components/kit/`: Anthill building blocks (Section/FoldSection, StatGrid, ListRow,
  StatusDot, IconButton, NumberField, FileButton, ChatMarkdown, AnthillMark, ThemeToggle).
  Reuse these before adding new patterns.
- `src/components/*Panel.tsx`: Run, Mission, Drive, Editor, Task replay, Chat.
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
