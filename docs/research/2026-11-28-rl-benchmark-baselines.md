# Dynamic-obstacle RL benchmark and first baselines

**Date:** 2026-11-28
**Components:** `anthill/rl/` (`dynamics.py`, `scenarios.py`, `geodesic.py`, `nav_env.py`, `policies.py`, `evaluate.py`), `anthill/backends/sim2d.py` (`update_obstacles`), `anthill/cli.py` (`rl-eval`), `tests/test_rl.py`
**Question:** How can motion-planning policies, RL policies and a VLA be tested on path finding in a grid world where obstacles change?
**Reference documentation:** `docs/RL_BENCHMARK.md`

## 1. What was built

- A Gymnasium environment (`Anthill/DynamicNav-v0`) over the 2D simulator, with obstacles
  that patrol, random-walk, open and close (doors), pop up on the route, or vanish.
- Five seeded levels: `static`, `movers`, `doors`, `hard`, and the held-out `ood`. There is a
  train/test split by seed (test seeds start at 10000).
- One policy interface for every method, and planner baselines with three replanning modes.
- An evaluation harness: success with Wilson intervals, SPL, collisions, time to goal,
  decision time, replans. Outputs CSV, JSON and Markdown; CLI `anthill rl-eval`.
- Gymnasium added as the optional `rl` extra (1.4.0). Stable-Baselines3 is not added yet.

## 2. Design choices and why

| Choice | Alternative | Reason |
|---|---|---|
| Obstacles as pure functions of time | stepped state | identical obstacles for every method; any time can be inspected; no hidden state |
| Geodesic progress reward | straight-line progress | straight-line rewards pressing into a wall that separates robot and goal |
| Field from the route map (no movers) | full map | movers would rebuild the field every step (146 → 390–510 steps/s) and make the reward chase passing obstacles |
| Progress measured on one field | old field vs new | a door closing would otherwise punish the robot for something it did not do |
| `info["world"]` given to planners | planners from lidar | lets the classical baselines be strong; learned policies must not read it |
| Same `(forward, left, turn)` action as the keyboard | discrete moves | recorded teleop and planner rollouts become demos in the policy's own action space |

## 3. Bugs found while building it

Each of these made a planner look worse than it was:

1. **Robot frozen inside a closing door.** An obstacle appearing on the robot left them
   overlapping; under the "stop" collision mode every move still overlapped, so the robot
   froze for the rest of the episode. The A\* *with* replanning failed `doors` seed 10000
   this way, while A\* *without* replanning happened to pass. That looked like "replanning
   hurts", which was not true. Fix: `_push_out` moves the robot to the nearest free cell
   and counts a collision.
2. **Robot pinned on a door jamb.** Pure pursuit grazed a doorway corner; "stop" zeroed all
   motion on contact, for good (`hard` seed 10000: 387 of 735 steps with no path, then stuck
   at (6.30, 6.17) pushing). Fix: "slide" collision mode, with contacts still counted.
3. **Speed.** The geodesic field was rebuilt every step (751 times in one episode) because
   moving obstacles change the occupancy grid. Fix: field on the route map; 26 rebuilds per
   episode, about 3.5 × faster.

Smoke test (8 episodes, 2 per training level) before and after fixes 1 and 2: A\* 5/8 → 8/8.

**Lesson:** check the environment before blaming a method. Run the episodes where methods
disagree and look at what the robot is actually doing.

## 4. Baseline results

`anthill rl-eval --policies astar,astar-never,rrt_star,aco,straight,random --levels static,movers,doors,hard,ood --episodes 10`;
300 episodes, 11 min on an Intel i7-7700HQ. Full table: `results/rl/2026-11-28-baselines/summary.md`.

| Policy | static | movers | doors | hard | ood |
|---|---|---|---|---|---|
| **Success** | | | | | |
| astar | 100 % | 100 % | 100 % | 100 % | 100 % |
| astar-never | 100 % | 100 % | 100 % | **50 %** | 100 % |
| rrt_star | 100 % | 100 % | 100 % | 100 % | 100 % |
| aco | 100 % | 100 % | 100 % | 100 % | 100 % |
| straight | 90 % | 70 % | 30 % | 10 % | 40 % |
| random | 0 % | 0 % | 0 % | 0 % | 0 % |
| **SPL** | | | | | |
| astar | 1.00 | 0.99 | 0.87 | 0.85 | 0.86 |
| astar-never | 1.00 | 0.99 | 0.91 | 0.48 | 0.95 |
| rrt_star | 0.99 | 0.93 | 0.81 | 0.71 | 0.71 |
| aco | 0.82 | 0.77 | 0.71 | 0.61 | 0.66 |
| straight | 0.90 | 0.67 | 0.30 | 0.09 | 0.40 |
| **Collisions per episode** | | | | | |
| astar | 0.0 | 0.3 | 0.7 | 2.4 | 0.8 |
| astar-never | 0.0 | 0.5 | 1.2 | 3.3 | 1.2 |
| rrt_star | 0.0 | 0.2 | 0.7 | 1.2 | 2.4 |
| aco | 0.0 | 0.8 | 0.2 | 1.3 | 0.8 |
| straight | 0.4 | 2.1 | 2.4 | 3.1 | 2.5 |
| **Mean decision ms (worst p95)** | | | | | |
| astar | 0.02 (0.0) | 2.7 (20.1) | 4.2 (19.4) | 2.6 (11.7) | 2.1 (6.3) |
| rrt_star | 0.08 (0.1) | 3.4 (14.9) | 6.1 (18.9) | 7.2 (26.4) | 4.2 (8.3) |
| aco | 0.02 (0.0) | 8.4 (6.7) | 18.0 (662) | 31.8 (594) | 23.9 (522) |

With n = 10 per cell, a 100 % success rate has a Wilson interval of 72–100 % and 50 % has
24–76 %. These are first results, not claims; rerun with `--episodes 50` for the report.

## 5. Findings

1. **Replanning is worth something only when the route is invalidated.** A\*-never equals
   A\* except on `hard` (pop-ups on the planned route): 50 % vs 100 % success, SPL 0.48 vs 0.85.
2. **Map-reactive planners do not avoid moving obstacles.** All planners collide 0.2–2.4 times
   per episode on moving levels, and more as movers get faster (`hard`). They replan around
   where obstacles are, not where they are going. This is the most promising gap for a
   learned local policy (motion prediction, yielding).
3. **Success saturates for planners with a perfect map.** Methods separate on SPL, collisions
   and decision time. An RL policy that sees only the lidar should also be compared with
   planners that build their map from the lidar; otherwise the comparison favours the planners.
4. **ACO is not real-time** here: p95 decision time up to 0.66 s against a 0.1 s control
   step. RRT\* gives longer routes than A\* (SPL 0.71 vs 0.85 on `hard`) at similar cost.
5. **`ood` barely affects planners**, as expected: they read the true map every step. Its
   purpose is to expose learned policies that overfit to patrol motion.

## 6. Tests

`tests/test_rl.py` (20 tests, about 1 minute). They cover:
- patrol, door, timed and random-walk behaviour, and determinism
- the route map leaving out movers
- `update_obstacles` mid-episode
- the geodesic field detouring around walls and returning `inf` when blocked, and its rebuild-on-change behaviour
- every level being deterministic and solvable (with the opposite-sides rule)
- held-out seeds never used in training
- Gymnasium `check_env` plus `gym.make`
- reproducible rollouts
- the reward summing to geodesic distance plus the bonus
- push-out when an obstacle lands on the robot
- rendering
- A\* solving `static` with SPL above 0.7, and straight-line using the observation only
- `CallablePolicy` clipping
- deterministic evaluation and report files

The full suite passes except `test_isaac_adapter`, which was failing before this work.

## 7. Next steps

1. Rerun the baselines with 50 seeds per level and put the table in the report.
2. Add Stable-Baselines3 (`uv add --optional rl stable-baselines3`) and train PPO with the
   curriculum `static → movers → doors → hard` (`docs/RL_BENCHMARK.md` §9). Use a GPU for long runs.
3. Add a lidar-only planner baseline, so learned policies are compared fairly.
4. Hybrid: A\* global route plus an RL local policy that receives the next waypoint as its goal.
5. VLA: evaluate through `CallablePolicy` with `env.render()` images; train it from planner
   rollouts and recorded keyboard driving.
6. MuJoCo version of the environment for sim-to-real: implement `update_obstacles` and
   push-out in `MuJoCoBackend`.
