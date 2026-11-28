# Changelog

## Unreleased

### Added

- **`anthill up`: one command to start everything** (`anthill/cli.py`). It builds the web
  app when `web/src` is newer than `anthill/web_dist`, then runs `anthill run --web --llm`.
  Options: `--lan`, `--port`, `--no-llm`, `--no-browser`, `--rebuild`, `--calibration`.
- **Arena size in the New mission dialog.** Width, height (m) and grid (cm) for Blank and
  Draw maps; `new_session` takes `width`, `height` and `resolution`, limited to
  0.5–100 m, 2–100 cm cells and 250,000 cells (`parse_arena`, `anthill/session.py`).
- **Real robots from the New mission dialog.** Simulator → **Real robots** takes one bridge
  address per robot, offers robots from `calibration.json`, and **Test connection** checks
  each bridge with a zero-velocity command (`probe_robots`, `anthill/backends/real.py`;
  `GET /api/robots`, `POST /api/robots/probe`). Robots already in the session are reported
  from their live link instead of being sent a stop. Real sessions push per-robot link
  status as `links` in the state.

### Changed

- A new mission can now replace a real-robot session: the old robots are stopped and their
  socket closed once the new session is built. Saved real-robot missions are refused on
  load, so a replay never drives hardware.

### Fixed

- **LeKiwi arm falling and swinging in MuJoCo** (`anthill/backends/mujoco_backend.py`). The
  arm and gripper joints are passive hinges with no actuators. Commands set them only on
  steps that included `arm_positions`, so gravity and base motion swung them freely: up
  to 16 rad of drift over 10 s of driving. The backend now holds each arm and gripper
  joint at a target angle with zero velocity on every physics substep (`_hold_joints`).
  Targets start at the spawn pose, and `arm_positions` / `gripper` commands move them.
  Drift is now 0.0 rad, and commanded angles are still reached.
- **MuJoCo name prefixing** (`anthill/backends/mjcf.py`). `_prefix_element_names` skipped
  names that start with the robot name, so a robot named `a` left `arm_shoulder_pan`
  unprefixed and failed to spawn (`KeyError: Invalid name 'a_arm_shoulder_pan'`). It now
  checks for `"<prefix>_"`.
- **MuJoCo range scans** (`MuJoCoBackend.get_observation`, `anthill/backends/mujoco_backend.py`).
  It had three bugs:
  - It crashed with `mj_ray(): incompatible function arguments`, because the call left
    out the `geomid` output array that mujoco 3.1.x requires and unpacked a tuple that
    mj_ray no longer returns.
  - Ranges were in multiples of a 6 m ray vector instead of metres. The ray now uses a
    unit direction.
  - Every ray hit the robot's own base and read 0.15 m. The ray now excludes the root
    body and steps past the robot's child bodies.

  Point-robot and LeKiwi ranges now match `sim2d` on all 16 rays, and
  `test_milestone6_mujoco` passes.
- **Robots stuck against each other.** Two ants on crossing paths (for example `ant_4` and
  `ant_5` swapping sides) pushed against each other until their navigation timed out,
  because A* ignores other robots. A chat `move_robot` re-plan then routed the ant
  straight through the parked robot again, so it never moved.
  - `LiveSim._unstick` (`anthill/session.py`): an ant that moves less than 0.05 m in 1 s
    replans around the other robots' current positions. It keeps its task and step budget.
  - `move_robot` plans around other robots first (`LiveSim._plan_around_robots`), and
    falls back to the obstacle-only A* path.
  - `NavigateSkill.replan(path)` (`anthill/skills/navigate.py`) swaps in a new path
    without resetting the skill.
  - In the logged world (6 ants, seed 42), all ants now finish by step 350. Before, two
    of them never finished.

### Changed

- **Smaller LLM prompt** (`anthill/chat.py`). The sim snapshot sent with each chat
  message:
  - leaves out finished and failed goals, which used to pile up over a session;
  - rounds obstacle and goal coordinates to 2 decimals, and `sim_time` to 1 decimal;
  - is serialized as compact JSON.

  The snapshot is about 40% smaller at the start of a session, and the saving grows as
  tasks finish.
- **One reply for several robots.** The system prompt now asks the model to make all its
  tool calls together in one reply. Before, `granite4:3b` made one call per round, and each
  round re-read the whole prompt.
- Measured on an Intel i7-7700HQ (CPU-only Ollama, `ibm/granite4:3b`), for "move ant_4
  and ant_5":
  - time to first tool call fell from 279–307 s to 78 s;
  - the whole reply fell from 335–552 s to 116 s.

### Documented

- README: CPU-only latency and model options. MuJoCo demo launch (`mjpython`).
- Architecture doc: robot-aware replanning and prompt compaction. How MuJoCo range scans
  work, and that `anthill run` supports only `sim2d`.
- README: the `mjpython` libpython workaround, and repairing the venv after renaming the
  project folder.
