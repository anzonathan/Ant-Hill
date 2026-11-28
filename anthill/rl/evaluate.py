"""Evaluate navigation policies on fixed held-out scenarios and report comparable metrics.

Every policy runs the *same* episodes: each (level, scenario seed) pair is one fixed
scenario (`anthill.rl.scenarios`), and the default seeds are the held-out test seeds.

Per-episode metrics (`EpisodeResult`):

| Metric          | Definition                                                         |
|-----------------|--------------------------------------------------------------------|
| `success`       | reached the goal (within `goal_tol`) before the time limit          |
| `spl`           | success weighted by path length: `success * L / max(P, L)`, with L  |
|                 | the static-map shortest path and P the path actually driven         |
| `collisions`    | new contacts with any obstacle (static or dynamic)                  |
| `time_s`        | episode duration (time to goal when successful)                     |
| `decision_ms`   | wall-clock time per `policy.act` call (mean and 95th percentile)    |
| `replans`       | planner calls (planner baselines only)                              |
| `episode_return`| sum of rewards (as an RL agent would see it)                        |

`L` ignores dynamic obstacles and assumes doors open, so it is a lower bound on any
route: SPL is comparable across policies within a level, not across levels.

Aggregates per (policy, level) (`summarize`): success rate with a Wilson 95 % interval;
SPL, collisions and decision time as mean with a normal-approximation 95 % interval;
time to goal over successful episodes only.
"""

from __future__ import annotations

import csv
import json
import math
import time
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import numpy as np

from anthill.rl.nav_env import AnthillNavEnv
from anthill.rl.policies import NavPolicy, make_policy
from anthill.rl.scenarios import TRAIN_LEVELS, held_out_seeds


@dataclass(frozen=True, slots=True)
class EpisodeResult:
    policy: str
    level: str
    seed: int
    success: bool
    spl: float
    collisions: int
    time_s: float
    path_length: float
    shortest: float
    decision_ms_mean: float
    decision_ms_p95: float
    replans: int
    episode_return: float


def run_episode(env: AnthillNavEnv, policy: NavPolicy, level: str, seed: int) -> EpisodeResult:
    """Run one fixed episode to the end and measure it."""
    obs, info = env.reset(options={"level": level, "scenario_seed": seed})
    policy.reset(info)
    decisions: list[float] = []
    total = 0.0
    while True:
        t0 = time.perf_counter()
        action = policy.act(obs, info)
        decisions.append((time.perf_counter() - t0) * 1000.0)
        obs, reward, terminated, truncated, info = env.step(action)
        total += reward
        if terminated or truncated:
            break
    success = bool(info["success"])
    shortest, driven = float(info["shortest"]), float(info["path_length"])
    spl = shortest / max(driven, shortest) if success and shortest > 0 else 0.0
    ms = np.asarray(decisions)
    return EpisodeResult(
        policy=policy.name,
        level=level,
        seed=seed,
        success=success,
        spl=float(spl),
        collisions=int(info["collisions"]),
        time_s=float(info["t"]),
        path_length=driven,
        shortest=shortest,
        decision_ms_mean=float(ms.mean()),
        decision_ms_p95=float(np.percentile(ms, 95)),
        replans=int(getattr(policy, "replans", 0)),
        episode_return=float(total),
    )


def evaluate(
    policies: Sequence[str | NavPolicy],
    levels: Sequence[str] = TRAIN_LEVELS,
    seeds: Sequence[int] | None = None,
    env: AnthillNavEnv | None = None,
    progress: bool = False,
) -> list[EpisodeResult]:
    """Run every policy on every (level, seed). Names go through `make_policy`."""
    env = env or AnthillNavEnv()
    seeds = list(seeds) if seeds is not None else held_out_seeds(10)
    results: list[EpisodeResult] = []
    for spec in policies:
        for level in levels:
            for seed in seeds:
                policy = make_policy(spec, seed=seed) if isinstance(spec, str) else spec
                result = run_episode(env, policy, level, seed)
                results.append(result)
                if progress:
                    mark = "ok" if result.success else "--"
                    print(f"  {result.policy:12} {level:7} seed {seed}: {mark} "
                          f"{result.time_s:5.1f}s {result.collisions} collisions")
    return results


def _wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (max(0.0, centre - half), min(1.0, centre + half))


def _mean_ci(values: Iterable[float]) -> tuple[float, float]:
    """Mean and 95 % half-width (normal approximation)."""
    arr = np.asarray(list(values), dtype=np.float64)
    if arr.size == 0:
        return (math.nan, math.nan)
    half = 1.96 * arr.std(ddof=1) / math.sqrt(arr.size) if arr.size > 1 else 0.0
    return (float(arr.mean()), float(half))


def summarize(results: Sequence[EpisodeResult]) -> list[dict[str, Any]]:
    """One row per (policy, level), in first-seen order."""
    groups: dict[tuple[str, str], list[EpisodeResult]] = {}
    for r in results:
        groups.setdefault((r.policy, r.level), []).append(r)
    rows = []
    for (policy, level), eps in groups.items():
        n, k = len(eps), sum(e.success for e in eps)
        lo, hi = _wilson(k, n)
        spl, spl_ci = _mean_ci(e.spl for e in eps)
        col, col_ci = _mean_ci(e.collisions for e in eps)
        ttg, _ = _mean_ci(e.time_s for e in eps if e.success)
        dms, _ = _mean_ci(e.decision_ms_mean for e in eps)
        rows.append(
            {
                "policy": policy,
                "level": level,
                "episodes": n,
                "success": k / n,
                "success_lo": lo,
                "success_hi": hi,
                "spl": spl,
                "spl_ci": spl_ci,
                "collisions": col,
                "collisions_ci": col_ci,
                "time_to_goal_s": ttg,
                "decision_ms": dms,
                "decision_ms_p95": float(max(e.decision_ms_p95 for e in eps)),
                "replans": float(np.mean([e.replans for e in eps])),
            }
        )
    return rows


def to_markdown(rows: Sequence[dict[str, Any]]) -> str:
    """Results table, one row per (policy, level)."""
    head = (
        "| Policy | Level | n | Success (95 % CI) | SPL | Collisions / ep | "
        "Time to goal (s) | Decision ms (p95) | Replans |\n"
        "|---|---|---|---|---|---|---|---|---|\n"
    )

    def num(v: float, fmt: str) -> str:
        return "–" if v is None or (isinstance(v, float) and math.isnan(v)) else format(v, fmt)

    lines = [
        f"| {r['policy']} | {r['level']} | {r['episodes']} | "
        f"{r['success']:.0%} ({r['success_lo']:.0%}–{r['success_hi']:.0%}) | "
        f"{num(r['spl'], '.2f')} ± {num(r['spl_ci'], '.2f')} | "
        f"{num(r['collisions'], '.2f')} ± {num(r['collisions_ci'], '.2f')} | "
        f"{num(r['time_to_goal_s'], '.1f')} | "
        f"{num(r['decision_ms'], '.2f')} ({num(r['decision_ms_p95'], '.1f')}) | "
        f"{num(r['replans'], '.1f')} |"
        for r in rows
    ]
    return head + "\n".join(lines) + "\n"


def write_results(results: Sequence[EpisodeResult], out_dir: str | Path) -> dict[str, Path]:
    """Write episodes.csv, summary.json and summary.md to `out_dir`."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    episodes = out / "episodes.csv"
    with episodes.open("w", newline="") as f:
        fields = list(EpisodeResult.__dataclass_fields__)
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(asdict(r) for r in results)
    rows = summarize(results)
    summary_json = out / "summary.json"
    summary_json.write_text(json.dumps(rows, indent=2))
    summary_md = out / "summary.md"
    summary_md.write_text(to_markdown(rows))
    return {"episodes": episodes, "summary_json": summary_json, "summary_md": summary_md}


__all__ = [
    "EpisodeResult",
    "evaluate",
    "run_episode",
    "summarize",
    "to_markdown",
    "write_results",
]
