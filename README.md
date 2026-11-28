# Anthill: Hardware-Agnostic LLM Robot Swarms

**Anthill** is an open-source Python framework for hardware-agnostic robot swarms coordinated by an LLM orchestrator (`Queen`), executing classical or VLA/WAM `Skill` policies across unified `sim2d` (pure NumPy), `mujoco` (3D physics), and `isaac` (`anthill.adapters.isaac_sim`) backends.

## Anthill Installation (`uv`)

```bash
# Core + dev tooling (sim2d only, no GPU or MuJoCo required)
uv sync --dev

# Optional 3D MuJoCo backend
uv sync --dev --extra mujoco
# Open the LeKiwi demo in the MuJoCo viewer (on macOS the viewer needs mjpython, not python)
uv run mjpython examples/mujoco_lekiwi_demo.py
# If mjpython fails with "Library not loaded: @rpath/libpython3.12.dylib" (uv-managed
# Python keeps libpython outside the venv), link it into the venv once:
ln -sf "$(uv run python -c 'import sysconfig; print(sysconfig.get_config_var("LIBDIR"))')/libpython3.12.dylib" .venv/
# `anthill run` and the web app run sim2d or MuJoCo (`--backend mujoco`, or pick it in the
# Mission tab). On macOS, start with mjpython to also get the MuJoCo 3D window:
#   uv run mjpython -m anthill.cli run --web --llm
# After moving or renaming the project folder, the venv's scripts (mjpython, pytest) keep
# the old path: run `deactivate`, then `uv sync --dev --extra mujoco --reinstall`.

# LLM chat (`--web --llm`) and LLMQueen need no extra: `openai` is a core dependency.
# Default: Ollama at http://localhost:11434 with ibm/granite4:3b (ollama pull ibm/granite4:3b).
# Override with LLM_PROVIDER / LLM_MODEL / LLM_BASE_URL / LLM_API_KEY.
# LLM_REASONING_EFFORT=none (default) turns off thinking on Qwen3-style models;
# set low / medium / high to turn it back on, or default to leave it to the model.

# Run lint, typecheck, and tests
uv run ruff check .
uv run mypy anthill
uv run pytest
```

## Web App (FastAPI + React)

`anthill run --web` starts a FastAPI server (`anthill/server.py`, run by Uvicorn) that
serves the React frontend in `web/`. The UI is built with
[shadcn/ui](https://ui.shadcn.com) on Tailwind CSS v4, styled with the Anthill brand theme
(`web/src/styles/anthill-theme.css`). Build the frontend once, and again after you change it (Node 20+ and pnpm 10):

```bash
pnpm -C web install
pnpm -C web build   # outputs to anthill/web_dist/, which the server serves
```

For frontend development, run the simulator and the Vite dev server side by side.
Vite proxies `/api` (HTTP and WebSocket) to the server on port 8000:

```bash
uv run anthill run --web --no-browser          # terminal 1
pnpm -C web dev                                # terminal 2, open the printed URL
```

API: `GET /api/state`, `WS /api/ws` (live state push), `POST /api/world` (map editor),
`POST /api/chat/stream` (streamed operator chat), `GET /api/tasks[/{id}]` (task replay),
`POST /api/chat`, `GET /api/llm-status`, `GET /api/llm-models` (models the provider offers),
`POST /api/llm-model` (switch the chat's model), `GET`/`POST /api/robot-models` (list and
upload robot models), `POST /api/teleop` (keyboard driving), `GET /api/health`. Interactive
docs are at `/api/docs`.
Frontend conventions (template-first, no raw `<div>`, tokens over hex) are in
`web/AGENTS.md`. Check them with `pnpm -C web doctor`.

## Anthill Quickstart (Milestones 1–8 Complete)

```python
from anthill.run import RunConfig, run_swarm
from anthill.worlds.builder import make_empty_world, add_random_obstacles

world = make_empty_world(width=12.0, height=8.0)
add_random_obstacles(world, n=6, seed=42)  # or draw a map with `anthill run --draw`

summary = run_swarm(RunConfig(agents=4, seed=42), world=world)
print(summary)  # {'agents': 4, 'steps': ..., 'successes': 4, 'success_rate': 1.0}
```

## Command Line

```bash
# N agents on a WxH grid with random obstacles
uv run anthill run --agents 4 --grid 12 8 --random-obstacles 6 --seed 42

# Choose embodiment (point | kiwi | diff | mecanum) and watch it in the browser
uv run anthill run --agents 2 --embodiment kiwi --grid 8 6 --web

# Draw walls/obstacles in the browser map editor, then press "Start run"
uv run anthill run --draw --agents 3 --grid 12 8

# Load a saved world layout (JSON)
uv run anthill run --agents 4 --obstacle-file world.json

# Live browser viewer on http://127.0.0.1:8000
uv run anthill run --agents 6 --random-obstacles 8 --web

# Expose the web app on your LAN without opening a browser
uv run anthill run --web --host 0.0.0.0 --port 8000 --no-browser

# Replay a saved mission in the web app (see "Missions" below)
uv run anthill run --mission missions/my-mission.json

# Benchmark every planner x Queen combination
uv run anthill bench --csv results.csv
```

`--web` opens a live canvas view of robots, obstacles, goals, and planned paths, with
replay controls and LLM chat. It throttles the simulation to 50 Hz so motion is
watchable. The app keeps running after the run finishes, so you can replay it; press
Ctrl+C to stop. Use `--no-browser` on headless machines and open the printed URL.
There are no desktop GUI windows: all visualization and map editing happen in the browser.

More runnable examples: `examples/navigation_demo.py`, `examples/colony_demo.py`,
`examples/planning_demo.py`, and `examples/llm_queen_demo.py`.

Map editor (`--draw`, implies `--web`): pick **Wall** (drag a rectangle), **Obstacle**
(click to place a circle of the chosen radius), or **Erase** (click an obstacle).
`Random +5`, `Undo` (Ctrl/Cmd+Z), and `Clear` edit in bulk. Shortcuts: `W`, `O`, `E`.
**Save map** downloads JSON you can reuse with `--obstacle-file`, and the **Load map**
file picker opens one. **Start run** sends the map to the simulator and begins the run.
`--random-obstacles` and `--obstacle-file` seed the editor with a starting map.

## Task Replay

The **Tasks** list in the left panel shows every task: the initial goals (`task_N`) and the
chat commands (`cmd_N`), each with its current state. Pick one to replay only that robot's
movement for that task. The map shows the path it drove (solid), its planned A* path
(dashed), and the goal, colored by the task's state at that moment.

- Play, pause, and step through the recorded samples (10 Hz); change speed (0.5×–4×).
- **Previous / next state change** jumps between the moments the task changed state:
  `in progress` → `completed`, `failed` (timed out or blocked), or `cancelled`
  (re-tasked by a newer command, or stopped by `stop_robot`). Each state change in the
  **State changes** list is clickable and gives its time, step, and reason.
- A task that is still running keeps updating while you watch it.

The history lives on the server (`anthill/task_history.py`), so you can replay any task
from the whole session, not just what the browser recorded. It is served at
`GET /api/tasks` and `GET /api/tasks/{id}`.

## Missions

The **Mission** tab in the web app's left panel records the session as a mission that
you can rewind, replay, branch, and save.

- **Timeline.** Drag the timeline or use the buttons to go to the start, the end of the
  recording, or the previous / next checkpoint. Jumping pauses the simulation at that
  step. Press **Run** to replay from there: the recorded chat commands are applied again
  at the steps they were first given. **Pause** and the speed buttons (0.25×–8×) work
  at any time.
- **Checkpoints.** **Mark** saves the current step under a name. Checkpoints show as
  marks on the timeline, and each one has buttons to go to it or delete it.
- **Recorded commands.** Every chat tool call that changed the simulation is listed with
  its step. Click one to go to that moment.
- **Branching.** If you give a new chat command while you are behind the end of the
  recording, the recording continues from there with your new command. Any commands and
  checkpoints that came after that point are dropped, and the panel says how many.
- **Save and open.** **Save mission** writes `missions/<name>.json`; change the folder
  with `--mission-dir`. Saved missions are listed below the button: click one to open it,
  paused at step 0. **Download** gives you the file, and the file picker opens a mission
  file from anywhere. `anthill run --mission FILE` starts the web app by replaying a
  mission.
- **New session.** Choose the robot count, seed, robot type, map (keep the current map,
  start blank, or draw a new one in the map editor), and how many random obstacles to
  add. Then start it. The current session is replaced; if it has unsaved changes, you
  are asked to confirm first.

A mission file holds no frames. It stores the setup (map, robot count, robot type, seed),
the recorded commands with their steps, and the checkpoints. The simulation is
deterministic, so replaying the commands reproduces the run exactly. To jump to a step,
the server re-simulates from the nearest keyframe, a copy of the session it keeps every
250 steps, so a jump takes well under a second. The format is described in
`anthill/mission.py`; the runner is `anthill/session.py`.

## MuJoCo Sessions From the Web App

The Mission tab's **New session** form picks everything a run needs:

| Field | Choices |
|---|---|
| Simulator | **2D** (fast kinematics) or **MuJoCo** (3D physics, up to 8 robots) |
| Robots | how many to spawn |
| Robot model | robots with a tuned profile (LeKiwi; MasterPi once `assets/masterpi/masterpi.urdf` exists), any URDF or MJCF found under `assets/`, uploaded models, and the simple 2D shapes |
| Add a robot model | upload a `.urdf` (or MJCF `.xml`) together with its `.stl`/`.obj` meshes |
| LLM | the model the chat operator uses (same as the chat header picker) |

A MuJoCo session runs the physics headless inside the server, so mission keyframes and
replay work as in 2D (a MuJoCo mission replays to identical poses). The web canvas shows
the robots top-down, and a native **MuJoCo 3D window** opens on the machine running
Anthill. On macOS that window needs `mjpython`:

```bash
uv run mjpython -m anthill.cli run --web --llm                 # 2D first; switch in the UI
uv run mjpython -m anthill.cli run --web --llm --backend mujoco --embodiment lekiwi --agents 2
```

Started with plain `python`, everything works except the window, and the Mission tab
says how to get it. `--no-mujoco-window` turns it off. Closing the window keeps it closed
until the next session.

**Robot models** (`anthill/robots.py`). A URDF describes a robot's shape, not its drive
type or speed limits, so models come in three kinds:

- **Profiles** (`lekiwi`, `masterpi`): hand-written drive type, speeds, footprint and joint
  names, plus the URDF in `assets/<name>/`.
- **URDF models** (`urdf:<path under assets>`): any other `.urdf` or MJCF `.xml` under
  `assets/`, including uploads in `assets/uploads/<name>/`. They get a generic omni-drive
  profile (0.5 m/s, 1.5 rad/s). The footprint is measured from the compiled model, arms
  included, so it errs on the large side (LeKiwi: 0.26 m measured vs 0.18 m hand-set).
- **Simple shapes** (`point`, `kiwi`, `diff`, `mecanum`): no mesh; MuJoCo shows a sphere.

Uploads are checked before they are kept: one model file, allowed extensions only,
60 MB at most, and MuJoCo must compile it. A failed upload stores nothing. File names
lose their folders, because MuJoCo's URDF loader finds meshes by file name.

Building a scene compiles each URDF once (cached), so 4 LeKiwi robots start in about
3.5 s; a 50 Hz tick then takes about 3–7 ms on an Intel i7-7700HQ.

## Keyboard Control

Drive any robot yourself, in 2D or MuJoCo. One key layout (`anthill/control/teleop.py`):

| Keys | Action |
|---|---|
| W / ↑, S / ↓ | forward, backward |
| A / D | sideways (turns robots that cannot strafe) |
| Q / ←, E / → | turn left, right |
| Shift | full speed (default half) |
| Space | stop |

- **Web app:** open the **Drive** tab, pick a robot, switch **Keyboard control** on. Keys act
  while held, and are ignored while you type in a text field (such as the chat). If the
  browser stops reporting keys for 0.5 s (tab hidden, connection lost), the robot stops.
- **MuJoCo window:** click the window and press keys. MuJoCo reports presses only, so each
  press changes speed by 25 % and the robot keeps it until the next press; Space stops,
  Tab or 1–9 picks the robot.
- **Standalone MuJoCo:** `uv run mjpython examples/mujoco_teleop.py --robots 2`.

Driving a robot cancels its task; a chat `move_robot` or `stop_robot` takes it back. Only
changes in what you press are recorded (`drive_robot` commands), so missions stay small and
a keyboard-driven run replays exactly. `drive_robot` is not an LLM tool: the chat cannot
call it. Recorded driving is also the raw material for imitation-learning demos (see
`docs/research/2026-11-28-vla-plan.md`).

## LLM Operator Chat

`uv run anthill run --web --llm` adds a chat panel that controls the robots. A message
becomes robot actions in four steps:

1. The browser posts it to `POST /api/chat/stream` along with recent chat history.
   If the message names a robot that is not in the world ("ant 7"), the server answers
   `No such robot: ant_7. Robots in this world: …` straight away, without calling the LLM.
2. The server sends it to the LLM together with a compact JSON snapshot of the live sim
   (world size, `center`, the four named `corners`, obstacles, robot poses, active goals)
   and two tools: `move_robot(robot, x, y)` and `stop_robot(robot | "all")`. Coordinates
   are rounded to centimetres and finished goals are left out, so the prompt stays small
   over a long session. The system prompt asks for brief reasoning, all tool calls in one
   reply, and no reply text after the tool calls.
3. Each tool call is checked against the tool schema and against the robots in the
   snapshot. Valid calls are queued for the simulation loop, which checks them against
   the real world and re-plans that robot's navigation skill. The path routes around the
   other robots' current positions when it can, and falls back to an obstacle-only path
   when it cannot.
4. When every call succeeds, the turn ends there: the progress lines are written from the
   simulator's results, not by the model, which saves a whole LLM round. When a call
   fails, the result goes back to the model for one more try.

What the chat shows for a command:

```
Target: ant_0 → (2, 3)
Working out path…
✓ ant_0 heading to (2.00, 3.00) as cmd_1: 4.2 m path, 14 waypoints
Done: 1 command sent.
```

Set `OperatorAgent(..., confirm_with_llm=True)` to get the old behaviour back, where the
model writes the confirmation itself (one extra LLM round per command).

### Guards against model mistakes

Small local models (1–3B) often name robots or points wrongly. These checks are in code,
so they hold whatever the model does:

| Situation | What happens |
|---|---|
| Message names a robot that does not exist | Answered at once with `No such robot`; no LLM call. |
| Tool call names a robot that does not exist | Not run and **not retried** (a retry invites the model to pick some other robot): `✗ no such robot 'ant_7'`, `Done: 0 commands sent, 1 skipped (no such robot)`. `stop_robot("all")` is allowed. |
| Target is in a wall or obstacle, or just outside the world, within 1 m of a reachable spot (e.g. a corner `(0, 0)`) | Moved to the nearest reachable spot; the result says so. |
| Target is farther off (typo, wrong units) | Rejected with `nearest free point is (x, y)`, and the model retries once. |
| Target is another robot's goal or parking spot | Moved to the nearest free spot at least `2 × footprint + 0.1 m` away, so robots do not jam. |
| Model writes a move as text instead of calling a tool | Warning: "The model described a robot action but did not call a tool, so nothing moved." |
| Progress lines in chat history | Removed before history is sent to the model, so it cannot copy them as fake results. |

`docs/research/2026-11-28-llm-operator-latency.md` records the failures that led to each
check, with the call logs.

### Chat panel

- **Model selector.** The header lists the models the configured provider offers
  (`GET /v1/models`; for Ollama, every pulled model). Picking one switches the chat from
  the next message, with no restart. The choice lasts until the server restarts, then
  `LLM_MODEL` applies again. The list does not show which models support tool calling.
- **Thinking.** Reasoning streams into a fixed-height box that scrolls by itself and
  follows new text; scroll up inside it to read, and it stops following until you return
  to the bottom. With the default `LLM_REASONING_EFFORT=none`, Qwen3-style models skip
  thinking, so the box usually stays empty.

The panel streams each robot action and the progress lines as they happen. The model must support tool calling: `gemma3:1b`
does not, and the chat says so. `ibm/granite4:3b`, `granite4:micro`, and `gemma4`
work (gemma4 also streams its reasoning). After the initial run finishes, the sim keeps
running so chat commands still move robots until you press Ctrl+C.

### Latency on CPU-only machines

On a CPU-only laptop, reading the prompt dominates response time. On an Intel
i7-7700HQ with 16 GB RAM, Ollama reads `ibm/granite4:3b` prompts at about 10–15 tokens/s
and generates at about 10 tokens/s. Measured on that machine:

| Prompt | Time to first tool call | Whole reply |
|--------|-------------------------|-------------|
| Before (full-precision snapshot, all goals, one tool call per round) | 279–307 s | 335–552 s |
| After (compact snapshot, all tool calls in one reply) | 78 s | 116 s |

Later on the same machine, after ending the confirmation round and turning thinking off
(details in `docs/research/2026-11-28-llm-operator-latency.md`):

| Model and settings | "All ants should go to the center" |
|--------------------|-----------------------------------|
| `qwen3:1.7b`, thinking on (default) | 86–120 s per call, 330–780 output tokens |
| `qwen3:1.7b`, `reasoning_effort: "none"` | **20 s**, correct point |

To go faster, use a smaller tool-capable model (pick it in the chat header or set
`LLM_MODEL`), a hosted provider (`LLM_PROVIDER`, `LLM_BASE_URL`, `LLM_API_KEY`), or free
RAM so Ollama does not swap. Avoid sending a second message while one is running: two
turns at once share the CPU and each takes about twice as long. Smaller models are more
likely to misread robot names and coordinates; the guards above catch the common cases.
Run `anthill logs summary` to compare latency and tool-call validity across models.

### LLM call log

Every LLM call is logged as JSONL at the client boundary, by `anthill/llm_log.py`.
The default path is `logs/llm/<timestamp>_<run_id>.jsonl`; override it with
`--llm-log PATH`, and set the run ID with `--run-id`. Each `llm_call` record has:

- run, turn, and call IDs, plus the robots (agent IDs) its tool calls name
- model, temperature, seed, and `reasoning_effort` (null when the provider rejected it)
- the full prompt (messages) and the full response, including reasoning
- the parsed tool calls
- input/output tokens, from the provider (Ollama and OpenAI report them) or estimated
  when the provider gives none
- latency and time to first token
- whether the call was a re-prompt

Each tool call gets a `tool_result` record: JSON parse result, schema validation result,
whether it ran, whether it named a robot that does not exist (`unknown_robot`), its
outcome, and the task ID it created. An `unknown_robot` record marks a message answered
without an LLM call, and a `fake_action` record marks a reply that described a move
without calling a tool. `LLMQueen` logs its calls too,
plus a `queen_plan` record with validation errors and whether it fell back to `MockQueen`.

```bash
uv run anthill logs summary logs/llm/*.jsonl          # tokens, latency, tool validity, re-prompts
uv run anthill logs summary --json logs/llm/*.jsonl   # same, as JSON
uv run anthill logs sample logs/llm/*.jsonl -n 50 --out review.md   # manual review sheet
```

`sample` picks calls that include reasoning, using a fixed seed (`--seed`) so the sample
is reproducible. It writes each prompt, its reasoning, the response, and the tool-call
outcomes to Markdown, with blank review fields.

## Colony API

```python
from anthill import Colony, MockQueen, Task
from anthill.backends.sim2d import Sim2DBackend
from anthill.core.types import Pose
from anthill.embodiments import make_kiwi_robot
from anthill.planning.astar import plan
from anthill.worlds import make_warehouse_world

world = make_warehouse_world()
emb = make_kiwi_robot()
backend = Sim2DBackend()  # or make_backend("mujoco")
backend.reset(world, seed=42)

colony = Colony(
    backend=backend,
    trails=world.to_trails(inflation_radius=emb.footprint_radius),
    world=world,
    planner=plan,
)
colony.add_ant(emb, "ant_0", Pose(1.0, 1.0, 0.0))
metrics = colony.run(MockQueen("nearest_free"), tasks=[Task(id="t1", goal=(8.0, 6.0))])
print(metrics.success_rate, metrics.makespan)
```

## Anthill Roadmap

- [x] **Milestone 1 — Scaffold**: Repo layout, `pyproject.toml`, CI, core dataclasses (`Embodiment`, `Pose`, `BodyCommand`, `AntState`, `Observation`, `Collision`, `Task`, `Assignment`, `Trails`, `Ant`, `Colony`), Protocols (`Backend`, `Skill`, `Queen`).
- [x] **Milestone 2 — sim2d + kinematics**: `Sim2DBackend`, embodiments, IK tests, plus `IsaacSimAdapter` (`anthill/adapters/isaac_sim.py`).
- [x] **Milestone 3 — Planning + navigate skill**: 8-connected A* with footprint inflation, pure-pursuit `NavigateSkill`, N-agent demo, browser map editor, `anthill run` CLI.
- [x] **Milestone 4 — Colony + MockQueen**: Slow/fast loops, task claims, 8-robot demo, metrics.
- [x] **Milestone 5 — Multi-agent planning**: RRT*, prioritized space-time, CBS, ACO, benchmarks, and CLI.
- [x] **Milestone 6 — MuJoCo backend**: Placeholder MJCF robot, parity test, passive viewer.
- [x] **Milestone 7 — LLMQueen**: Tool schema, validation, `MockQueen` fallback, OpenAI/Ollama client adapter, fake-client tests.
- [x] **Milestone 8 — Docs and examples**: Architecture docs, examples, final polish.

## Docs

- [Anthill Architecture](docs/ANTHILL_ARCHITECTURE.md)
