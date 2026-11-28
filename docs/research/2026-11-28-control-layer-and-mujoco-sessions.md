# Keyboard control layer and MuJoCo sessions from the web app

**Date:** 2026-11-28
**Components:** `anthill/control/teleop.py`, `anthill/session.py`, `anthill/server.py`, `anthill/robots.py`, `anthill/backends/mujoco_backend.py`, `anthill/backends/mujoco_window.py`, `anthill/backends/mjcf.py`, `web/src/teleop.ts`, `web/src/components/DrivePanel.tsx`, `web/src/components/MissionPanel.tsx`, `examples/mujoco_teleop.py`
**Requests:** (1) drive robots with the keyboard in 2D and MuJoCo; (2) start MuJoCo from the web interface, choosing the URDF model, the number of robots, and the LLM.

## 1. Decisions

| Question | Decision | Reason |
|---|---|---|
| Where does the key layout live? | One Python module; the browser sends *held key names*, the server maps them | One layout for web and MuJoCo; no duplicated mapping in TypeScript |
| What is recorded? | `drive_robot` commands with fractions of top speed, only when the keys change | Missions stay small; replay exact; independent of embodiment speed limits |
| Can the LLM drive? | No: `drive_robot` is not in `OPERATOR_TOOLS` | Keyboard is a human override, not a model action |
| Lost connection | Server stops a robot after 0.5 s without a heartbeat (browser sends every 150 ms while keys are held) | A stuck key or closed tab must not leave a robot driving |
| MuJoCo view | 2D web canvas + native MuJoCo window (chosen by the user) | Cheapest on a CPU-only laptop; a browser 3D stream would cost CPU |
| Robot models | Profiles + any URDF under `assets/` + browser upload (chosen by the user) | A URDF has shape but no drive type or speed limits, so non-profile models get a generic omni profile |
| Upload transport | JSON with base64 files | Avoids adding `python-multipart` |

## 2. Measurements (Intel i7-7700HQ, macOS 13, MuJoCo 3.1.6)

| Measurement | Before | After |
|---|---|---|
| Scene build, 2 LeKiwi | 5.7 s | 2.6 s |
| Scene build, 4 LeKiwi | 17.4 s | **3.4 s** |
| Scene build, 6 LeKiwi | – | 5.2 s |
| 50 Hz tick incl. lidar rays, 2 / 4 LeKiwi | 3.2 / 6.9 ms (budget 20 ms) | unchanged |
| MuJoCo web session, 2 LeKiwi, per frame | – | ~2.9 ms |
| `copy.deepcopy` of the backend, 20 further steps | qpos identical | – |
| Saved MuJoCo mission (chat move + keyboard drive) replayed in a fresh runner | – | identical poses |

Build time was dominated by `spawn()` rebuilding the whole scene and recompiling the URDF for every robot (quadratic in robot count). Fix: build lazily on first use and cache URDF→MJCF compiles by path and mtime.

## 3. Issues found along the way

1. **Silent placeholder for broken models.** When a robot's URDF fails to load, `mjcf._load_robot_body` prints a warning and substitutes a placeholder sphere. A broken upload would therefore "succeed" and spawn as a ball. Found by the test `test_bad_uploads_are_rejected_and_leave_nothing`. Fix: `robots.check_loads` compiles the model strictly; uploads and discovered URDFs raise a clear error instead.
2. **Footprint for arbitrary URDFs.** Measured from the compiled model (geom bounding spheres around the root body). For LeKiwi this gives 0.26 m against the hand-set 0.18 m because the arm is included: conservative, so the planner keeps more clearance than needed. Profiles keep their hand-set value.
3. **mjpython on macOS.** `mujoco.viewer.launch_passive` only works under `mjpython` on macOS. Under plain `python` the session still runs; the Mission tab shows the command to start with the window.
4. **Press-only keys in the MuJoCo viewer.** MuJoCo 3.1's `key_callback` reports presses, not releases, so "hold to drive" is impossible there. The viewer uses step-per-press speed instead (25 % per press, Space stops).
5. **Design-system rule broken earlier.** The thinking box added on 2026-11-28 used a raw `<div>` with a pixel height, against `web/AGENTS.md`. Replaced with Astryx `ScrollableArea` (`height="10rem"`).
6. **Process cwd during URDF compile.** `_compile_urdf_uncached` still `chdir`s into the URDF folder (process-wide) while the web server threads run. The cache makes this rare (once per file), but it is not thread-safe. Open.

## 4. Tests

- `tests/test_teleop.py` (6): key mapping and Shift; sideways input turns non-holonomic robots; keyboard takeover cancels a task and chat takes it back; teleop missions replay exactly; endpoint records only changes and the deadman stops a robot; `PressTeleop` for MuJoCo.
- `tests/test_robot_models.py` (8): registry lists built-ins and profiles; path traversal rejected; upload compiles, lists and sizes a model; bad uploads rejected with nothing left behind; endpoints; MuJoCo session with chat + keyboard replays identically; `new_session` validates backend, robot count and model; window key presses drive robots and window errors become a notice.
- Full suite passes except `test_isaac_adapter` (fails before this work).
- Not tested automatically: the real MuJoCo window (needs `mjpython` and a display).

## 5. Open issues

| Issue | Detail |
|---|---|
| Real window untested here | Run `uv run mjpython -m anthill.cli run --web --llm`, start a MuJoCo session, check the window opens and mirrors the canvas |
| `chdir` in URDF compile | Process-wide; replace with loading by absolute path plus mesh asset dict |
| Uploads in git | `assets/uploads/` can hold large meshes; consider adding it to `.gitignore` |
| Generic profile speeds | 0.5 m/s and 1.5 rad/s for every uploaded robot; a form to edit drive type and limits would make uploads as accurate as profiles |
| MasterPi | No URDF in `assets/masterpi/` yet, so the profile is not listed |

## 6. Research relevance

- Keyboard driving produces recorded, replayable `drive_robot` sequences: the same data a navigation VLA needs as demonstrations (see `2026-11-28-vla-plan.md`, §5). A recorder that also saves camera frames would turn teleop sessions into training data.
- Running the same mission on `sim2d` and `mujoco` from one form gives a direct kinematic-vs-physics comparison for the planner and the LLM operator.
