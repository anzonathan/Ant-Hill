# Dynamic-obstacle navigation benchmark (`anthill.rl`)

A reinforcement-learning environment and evaluation harness for **point-to-goal navigation
while obstacles change**: obstacles patrol, wander, open and close, pop up on your route,
or vanish and open shortcuts. Classical planners, learned (RL) policies and VLA policies
all run through **one interface** and are scored on the **same held-out episodes**, so their
numbers can be compared directly.

Setup is the [README installation guide](https://github.com/anzonathan/Ant-Hill#anthill-installation-uv)
with the `rl` extra:

```bash
git clone https://github.com/anzonathan/Ant-Hill.git && cd Ant-Hill
uv sync --dev --extra mujoco --extra rl        # gymnasium is an optional extra
uv run anthill rl-eval                          # default baselines, 4 levels, 10 seeds each
uv run anthill rl-eval --policies astar,rrt_star,straight --levels hard,ood \
    --episodes 50 --out results/rl/my-run       # writes episodes.csv, summary.json/.md
```

Contents

1. [Architecture](#1-architecture)
2. [Changing obstacles](#2-changing-obstacles)
3. [Scenarios and levels](#3-scenarios-and-levels)
4. [The environment](#4-the-environment)
5. [Reward](#5-reward)
6. [Policies](#6-policies)
7. [Evaluation and metrics](#7-evaluation-and-metrics)
8. [Baseline results](#8-baseline-results)
9. [Training an RL policy](#9-training-an-rl-policy)
10. [Evaluating a VLA](#10-evaluating-a-vla)
11. [Design decisions and pitfalls found](#11-design-decisions-and-pitfalls-found)
12. [Extending the benchmark](#12-extending-the-benchmark)
13. [Limitations](#13-limitations)

---

## 1. Architecture

```
anthill/rl/
  dynamics.py    Patrol, RandomWalk, Door, Timed; ObstacleSchedule (static map + dynamic obstacles)
  scenarios.py   make_scenario(level, seed) -> NavScenario; LEVELS; held_out_seeds(n)
  geodesic.py    distance_field / GeodesicField: path distance to the goal on a grid
  nav_env.py     AnthillNavEnv (Gymnasium, id "Anthill/DynamicNav-v0"); RewardConfig; render_topdown
  policies.py    NavPolicy protocol; PlannerPolicy (A*, RRT*, ACO); straight / random; CallablePolicy
  evaluate.py    run_episode, evaluate, summarize, to_markdown, write_results
anthill/cli.py   `anthill rl-eval`
anthill/backends/sim2d.py   Sim2DBackend.update_obstacles(): obstacles can change mid-episode
```

Data flow for one control step (0.1 s):

```
policy.act(obs, info) --action--> env.step
   env.step:  5 x { t += 0.02; obstacles at t (schedule.world_at); if changed: backend.update_obstacles
                    + push the robot out if an obstacle landed on it; backend.step }
              route map changed? -> rebuild geodesic field
              reward = progress + time + collision + success
   -> obs (lidar, local_map, goal, heading, velocity), reward, terminated, truncated, info
```

The simulator is the existing `Sim2DBackend` (vectorised kinematics, lidar, collision
handling). The robot is the holonomic point robot (`make_point_robot`: 0.15 m radius,
1.2 m/s, 3 rad/s).

## 2. Changing obstacles

`anthill/rl/dynamics.py`. Every dynamic obstacle is a **pure function of time**:
`obstacle.at(t)` returns the obstacle present at `t`, or `None`. Nothing is stepped or
stored. Consequences:

- an episode is fully determined by its scenario, and so by its seed;
- every policy faces exactly the same obstacle motion (fair comparison);
- any moment can be inspected or rendered directly, which helps debugging.

| Class | Behaviour | Parameters |
|---|---|---|
| `Patrol` | circle moving back and forth along a polyline at constant speed | `points`, `radius`, `speed`, `phase` (m along the route) |
| `RandomWalk` | circle looping through seeded random waypoints inside a box | `box`, `radius`, `speed`, `seed`, `n_waypoints` |
| `Door` | rectangle closed for `closed_s`, open for `open_s`, repeating | `rect`, `closed_s`, `open_s`, `phase_s` |
| `Timed` | circle or rectangle present from `appear_s` to `vanish_s` | pop-up: `appear_s > 0`; vanishing: `appear_s = 0, vanish_s` |

`ObstacleSchedule(static, dynamic)` combines them:

- `world_at(t)` returns a plain `GridWorld` with the static obstacles plus those active at `t`.
  The simulator, the planners and the occupancy grid all understand it.
- `world_at(t, moving=False)` returns the **route map**: everything except patrols and
  random walkers (see §5).
- `signature(t)` is a cheap hashable summary used to detect when anything changed.

## 3. Scenarios and levels

`make_scenario(level, seed)` always returns the same `NavScenario` for the same arguments.
The map is 12 × 8 m at 0.25 m cells.

| Level | Static map | Changing obstacles | What it tests |
|---|---|---|---|
| `static` | 9 random obstacles | none | sanity: planners should be near-perfect |
| `movers` | 9 random obstacles | 3 slow patrols (0.2–0.4 m/s) | avoiding moving obstacles |
| `doors` | 6 obstacles + a wall with two 1 m gaps | 2 doors (closed 5–9 s, open 5–9 s, random phase) + 2 slow patrols | waiting vs. rerouting |
| `hard` | as `doors` | doors + 4 fast patrols (0.5–0.8 m/s) + a pop-up on the initial shortest path (appears at 2–5 s) + an obstacle that vanishes at 6–14 s | replanning under surprise |
| `ood` | as `doors` | doors + 3 **random-walk** movers (0.3–0.6 m/s) | generalisation to a behaviour never used in training |

Guarantees built into the generator:

- start and goal are at least **6 m apart along the static map**, and reachable on it;
- with a wall, start and goal are on **opposite sides**, so every route uses a door;
- every moving obstacle's route stays at least `radius + 0.15 + 0.6` m from start and goal,
  so no episode is lost before the robot moves;
- door openings are kept free of static clutter, so an open door is really passable;
- the time limit is `clamp(4 × shortest / 0.8 m/s + 20 s, 40 s, 150 s)`.

**Seeds and splits.** Training draws scenario seeds from `[0, 10000)`. Reported results use
`held_out_seeds(n)` = `10000 … 10000 + n − 1`. The `ood` level is held out entirely: do not
train on it.

`NavScenario.shortest` is the path length on the static map with doors open and no
dynamic obstacles. It is a lower bound on any route, and is the reference for SPL.

## 4. The environment

`AnthillNavEnv` (`anthill/rl/nav_env.py`), registered as `Anthill/DynamicNav-v0`; passes
Gymnasium's `check_env`.

```python
import gymnasium as gym
import anthill.rl.nav_env  # registers the id

env = gym.make("Anthill/DynamicNav-v0")                    # trains on the 4 training levels
obs, info = env.reset(seed=0)                               # random training scenario
obs, info = env.reset(options={"level": "hard", "scenario_seed": 10003})  # a fixed episode
```

Constructor options: `levels` (default: the four training levels), `seed_range`
(default `(0, 10000)`), `control_dt=0.1`, `sim_dt=0.02`, `num_rays=32`, `lidar_range=4.0`,
`local_map_cells=24`, `goal_tol=0.25`, `reward=RewardConfig(...)`,
`terminate_on_collision=False`, `render_mode=None | "rgb_array"`.

### Observation (`Dict`, float32)

| Key | Shape | Meaning |
|---|---|---|
| `lidar` | (32,) | range / 4 m; ray 0 straight ahead, counter-clockwise; sees static, dynamic obstacles and walls |
| `local_map` | (1, 24, 24) | occupancy in a 6 × 6 m window centred on the robot, **world-aligned** (row 0 = south); 1 = obstacle or outside the map; dynamic obstacles included |
| `goal` | (3,) | goal in the **robot frame**: dx/10, dy/10, distance/10 (m) |
| `heading` | (2,) | cos θ, sin θ, to relate the world-aligned `local_map` to the robot frame |
| `velocity` | (3,) | vx, vy (robot frame), wz as fractions of top speed |

### Action

`Box(-1, 1, (3,))` = **forward, left, turn** as fractions of top speed. This is the same
`Drive` the keyboard sends (`anthill.control.teleop`), so recorded keyboard driving is in
the same action space as the policies, which is useful for imitation learning.

### Episode end

- `terminated`: within `goal_tol` (0.25 m) of the goal, or (opt-in) on any new collision;
- `truncated`: the scenario's time limit was reached.

### `info`

| Key | Meaning |
|---|---|
| `t`, `pose`, `goal` | time (s), (x, y, θ), goal (x, y) |
| `world` | the full current map (`GridWorld`). **Privileged**: planners use it, learned policies should not |
| `changed` | the route map changed this step (door, pop-up, vanishing obstacle) |
| `moved` | anything changed this step, moving obstacles included |
| `collided`, `collisions` | in contact this step; number of new contacts so far |
| `geodesic` | path distance to the goal on the current route map |
| `path_length`, `shortest` | distance driven so far; static shortest path |
| `level`, `scenario_seed`, `time_limit`, `success` | episode identity and outcome |

### Rendering

`render_mode="rgb_array"` gives a 128 × 192 top-down RGB image (16 px/m, north up): static
obstacles grey, changing obstacles red, goal green, robot blue with a heading tick. This is
the image input for VLA evaluation (§10).

### Speed

Intel i7-7700HQ, one process: about **510 control steps/s** on `movers` and **390** on `hard`
(2,500 and 1,950 simulator steps/s). That is roughly 35–45 minutes per million control steps
per process; vectorised environments scale with cores.

## 5. Reward

Per control step, with `RewardConfig` defaults:

| Term | Default | When |
|---|---|---|
| `progress` | +1.0 per metre | `d(previous position) − d(current position)` |
| `time` | −0.01 | every step |
| `collision` | −1.0 | each **new** contact (not every step in contact) |
| `success` | +10.0 | once, on reaching the goal |

`d` is the **geodesic** (path) distance to the goal: Dijkstra from the goal over the
footprint-inflated occupancy grid, 8-connected, no diagonal corner cutting (`geodesic.py`).
Straight-line progress would reward a robot for pressing against a wall between it and the
goal, a classic local minimum. Unreachable cells (a closed door on the only route) are
`inf` and give zero progress, so waiting is not punished beyond the time cost.

Two deliberate choices:

1. **Both distances use the current field.** Progress therefore measures only the robot's
   own motion. A door closing raises `d` everywhere, but it does not produce a negative
   reward the robot did nothing to cause.
2. **The field is computed on the route map, without moving obstacles.** Walls, doors,
   pop-ups and vanishing obstacles decide which route is shortest. Patrols and walkers
   only pass through; they affect the robot through collisions and the lidar, not through
   the progress term. This keeps the reward from chasing every passing obstacle, and it made
   the environment about 3.5 × faster, because the field used to be rebuilt on every step
   (751 rebuilds in one `hard` episode; now 26).

A full successful episode with no time cost returns about `shortest-route distance + 10`
(tested in `test_reward_rewards_geodesic_progress_and_success`).

## 6. Policies

`anthill/rl/policies.py`. Every method implements:

```python
class NavPolicy(Protocol):
    name: str
    def reset(self, info: dict) -> None: ...
    def act(self, obs: dict, info: dict) -> np.ndarray: ...   # (3,) in [-1, 1]
```

| Name (`make_policy`) | What it does | Uses |
|---|---|---|
| `astar`, `rrt_star`, `aco` | plan on the current map, follow with pure pursuit (0.35 m lookahead, 0.7 of top speed), **replan when the map changes in a way that blocks the remaining path** | `info` (privileged map) |
| `<planner>-change` | replan on every change, including every mover step | `info` |
| `<planner>-never` | plan once, never replan (what is replanning worth?) | `info` |
| `straight` | drive straight at the goal | `obs["goal"]` only |
| `random` | uniform random actions | nothing |
| `CallablePolicy(fn, name)` | wrap any `fn(obs) -> action`: an RL model, a VLA adapter | `obs` |

Planner details: paths are planned with a 0.05 m extra margin over the footprint. With no
path (a door closed on the only route), the policy waits and retries every second. The
blocked check samples the remaining path every half cell against the current inflated
occupancy grid. `replans` and `plan_time` are counted for the report.

## 7. Evaluation and metrics

`anthill/rl/evaluate.py`; CLI `anthill rl-eval`.

```python
from anthill.rl.evaluate import evaluate, summarize, to_markdown, write_results
from anthill.rl.scenarios import held_out_seeds

results = evaluate(["astar", "straight", my_policy], ["movers", "hard"], held_out_seeds(50))
print(to_markdown(summarize(results)))
write_results(results, "results/rl/run-01")
```

Per episode:

| Metric | Definition |
|---|---|
| `success` | reached the goal before the time limit |
| `spl` | **S**uccess weighted by **P**ath **L**ength: `success × L / max(P, L)`, L = static shortest path, P = path driven. 1 = optimal route, 0 = failure |
| `collisions` | new contacts with any obstacle |
| `time_s` | episode duration (time to goal when successful) |
| `decision_ms_mean`, `decision_ms_p95` | wall-clock time per `act` call |
| `replans` | planner calls (planners only) |
| `episode_return` | sum of rewards |

Per (policy, level), from `summarize`:

- success rate with a **Wilson 95 % interval** (correct for small n and for rates near 0 or 1);
- SPL and collisions as mean ± 95 % half-width (normal approximation);
- time to goal over successful episodes only;
- mean decision time and the worst episode's p95.

Outputs from `write_results` / `--out`: `episodes.csv` (one row per episode),
`summary.json`, `summary.md` (the table below).

Rules for reported numbers:

1. use held-out seeds (`held_out_seeds`), never training seeds;
2. use the same seeds for every policy (the harness does this);
3. use at least 50 episodes per level for claims. With 10, a 100 % success rate has an
   interval of 72–100 %;
4. compare SPL within a level, not across levels (L is a per-level lower bound);
5. report decision time: a policy that cannot act inside the 100 ms control step would
   not work on a robot.

## 8. Baseline results

`uv run anthill rl-eval --policies astar,astar-never,rrt_star,aco,straight,random --levels static,movers,doors,hard,ood --episodes 10`
(2026-11-28, Intel i7-7700HQ, 300 episodes, 11 minutes; files in `results/rl/2026-11-28-baselines/`).

| Policy | Level | Success (95 % CI) | SPL | Collisions / ep | Time to goal (s) | Decision ms (p95) | Replans |
|---|---|---|---|---|---|---|---|
| astar | static | 100% (72–100%) | 1.00 ± 0.00 | 0.00 | 8.9 | 0.02 (0.0) | 1.0 |
| astar | movers | 100% (72–100%) | 0.99 ± 0.01 | 0.30 ± 0.42 | 8.9 | 2.7 (20.1) | 1.8 |
| astar | doors | 100% (72–100%) | 0.87 ± 0.09 | 0.70 ± 0.42 | 13.6 | 4.2 (19.4) | 4.2 |
| astar | hard | 100% (72–100%) | 0.85 ± 0.09 | 2.40 ± 2.36 | 19.6 | 2.6 (11.7) | 11.5 |
| astar | ood | 100% (72–100%) | 0.86 ± 0.10 | 0.80 ± 0.64 | 16.9 | 2.1 (6.3) | 6.5 |
| astar-never | hard | **50% (24–76%)** | 0.48 ± 0.31 | 3.30 ± 2.11 | 14.8 | 0.05 (0.1) | 1.3 |
| astar-never | other levels | 100% | 0.91–1.00 | 0.0–1.2 | | ≤ 0.13 | |
| rrt_star | hard | 100% (72–100%) | 0.71 ± 0.07 | 1.20 ± 0.76 | 22.5 | 7.2 (26.4) | 14.1 |
| rrt_star | ood | 100% (72–100%) | 0.71 ± 0.12 | 2.40 ± 1.99 | 23.1 | 4.2 (8.3) | 11.6 |
| aco | hard | 100% (72–100%) | 0.61 ± 0.12 | 1.30 ± 1.78 | 33.4 | 31.8 (**593.8**) | 21.1 |
| straight | static / movers / doors / hard / ood | 90 / 70 / 30 / 10 / 40 % | 0.09–0.90 | 0.4–3.1 | | 0.01 | 0 |
| random | all | 0% | 0.00 | 7.3–11.7 | – | 0.01 | 0 |

The full 30-row table is in `results/rl/2026-11-28-baselines/summary.md`.

What the baselines show:

- **Replanning matters only when the route is invalidated.** A\* without replanning is as good
  as with it everywhere except `hard`, where pop-ups block the planned route (50 % vs 100 %).
- **No planner avoids moving obstacles.** Every planner collides 0.3–2.4 times per episode on
  the moving levels. They react to where obstacles *are*, not where they are *going*. This
  is the clearest gap for a learned local policy: predict motion and dodge.
- **Success saturates for privileged planners.** The levels separate methods through SPL,
  collisions and decision time, not success. A fairer comparison for learned policies is
  against planners that also see only the lidar (future work, §12).
- **ACO is not real-time.** Its p95 decision time reaches 0.6 s against a 0.1 s control step.
  RRT\* and A\* stay below 30 ms.
- **The `ood` level costs the planners little**, because they read the true map every step.
  It is meant to stress *learned* policies, which can overfit to patrol motion.

## 9. Training an RL policy

Not part of this commit, to keep the `rl` extra light. The environment is ready for
Stable-Baselines3:

```bash
uv add --optional rl "stable-baselines3>=2.3"   # pulls in PyTorch
```

```python
import gymnasium as gym
from stable_baselines3 import PPO
from stable_baselines3.common.env_util import make_vec_env
import anthill.rl.nav_env  # registers Anthill/DynamicNav-v0

vec = make_vec_env("Anthill/DynamicNav-v0", n_envs=4,
                   env_kwargs={"levels": ("static", "movers")})      # curriculum stage 1
model = PPO("MultiInputPolicy", vec, n_steps=1024, batch_size=256, verbose=1)
model.learn(total_timesteps=1_000_000)
model.save("models/ppo_nav_stage1")

# Evaluate with the same harness as the baselines:
from anthill.rl.evaluate import evaluate, summarize, to_markdown
from anthill.rl.policies import CallablePolicy
ppo = CallablePolicy(lambda o: model.predict(o, deterministic=True)[0], name="ppo")
print(to_markdown(summarize(evaluate([ppo, "astar"], ["movers", "hard", "ood"]))))
```

Recommendations:

- **Curriculum:** `static` → `+movers` → `+doors` → `+hard`, by changing `levels` between
  `learn` calls (or with a callback once success passes about 80 %).
- **Observation:** `MultiInputPolicy` handles the `Dict` observation. SB3 only treats
  `uint8` boxes with 0–255 bounds as images, so the `float32` `local_map` is flattened with
  the other keys (576 values for 24 × 24). That is fine for a first MLP policy. To use a CNN
  on the map, write a custom `features_extractor`.
- **Collisions:** keep `terminate_on_collision=False` early on (more learning signal per
  episode), then try `True` or a larger `collision` penalty to trade speed for safety.
- **Hardware:** PyTorch's last Intel-macOS build is 2.2.x (it works with Python 3.12). For
  long runs use a GPU (Colab or a cluster); the environment itself is CPU-only and runs anywhere.
- **Hybrid worth testing:** A\* for the global route plus an RL policy for local avoidance.
  Feed the next waypoint instead of the goal into `obs["goal"]` with a wrapper.

## 10. Evaluating a VLA

A VLA takes an image and an instruction and returns an action. Adapt it with `CallablePolicy`
and the env's renderer:

```python
env = AnthillNavEnv(render_mode="rgb_array")
instruction = "drive to the green marker, avoid red obstacles"
vla = CallablePolicy(lambda obs: my_vla(env.render(), instruction), name="vla")
results = evaluate([vla, "astar"], ["movers", "doors"], env=env)
```

The VLA must output the same `(forward, left, turn)` in [−1, 1]. Train it from
demonstrations in this action space: planner rollouts (`PlannerPolicy` with `info`) and
recorded keyboard driving (`drive_robot` commands in missions). RL fine-tuning of a VLA is
not realistic on this hardware; evaluate it here and train it elsewhere (see
`docs/research/2026-11-28-vla-plan.md`).

## 11. Design decisions and pitfalls found

| Issue | What happened | Resolution |
|---|---|---|
| Obstacles were fixed at `reset` | `Sim2DBackend` packed obstacles once | `update_obstacles()` repacks without touching robots; `reset` calls it |
| Field rebuilt every step | moving obstacles changed the occupancy grid every step: 146 steps/s | route map excludes movers: 390–510 steps/s |
| Robot trapped in a closing door | an obstacle appearing on the robot left it overlapping; every move still overlapped, so it froze for the rest of the episode | `_push_out` moves the robot to the nearest free cell and counts a collision |
| Robot pinned on a door jamb | pure pursuit grazed a corner; collision mode "stop" zeroed all motion on contact, for good | collision mode "slide" (keeps motion along the surface); contacts still counted |
| Unfair progress penalties | a door closing increased the distance to the goal | progress uses the current field for both positions |
| pytest collected a helper | a function named `test_seeds` imported into a test module ran as a test | renamed `held_out_seeds` |

The two trapping bugs changed the A\* smoke test from 5/8 to 8/8 successes. Without them,
planner failures would have been blamed on the planners.

## 12. Extending the benchmark

- **New obstacle behaviour:** a frozen dataclass with `kind` and `at(t)`; add its `kind` to
  `MOVING_KINDS` if it only passes through.
- **New level:** a branch in `make_scenario`; add it to `LEVELS` (and `TRAIN_LEVELS` if it is
  for training).
- **New method:** any object with `name`, `reset(info)` and `act(obs, info)`; or a
  `CallablePolicy`.
- **Fairer planner baselines:** a planner that builds its map from the lidar only (no `info["world"]`).
- **Other robots:** pass a different embodiment (diff drive: sideways input turns, as in teleop).
- **MuJoCo:** the env is written against the `Backend` protocol except for `update_obstacles`
  and `_push_out`. Adding both to `MuJoCoBackend` makes a physics version for sim-to-real.

## 13. Limitations

- 2D kinematics: no inertia beyond acceleration limits, no wheel slip.
- Dynamic obstacles ignore the robot (they never yield). Collisions are counted, but the
  obstacle keeps going and the robot is pushed aside.
- One robot per episode; multi-robot navigation is not modelled yet.
- SPL's reference path ignores doors and movers, so absolute SPL understates what is achievable on the dynamic levels.
- Baselines use 10 seeds per level; use 50 or more for published claims.
