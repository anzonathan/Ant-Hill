"""Command-line interface for Anthill (`anthill run`, `anthill bench`)."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path

from anthill.backends.real import DEFAULT_CALIBRATION_FILE, load_calibration_file
from anthill.environments import DEFAULT_ENVIRONMENT_DIR, load_environment
from anthill.eval.benchmarks import run_benchmarks
from anthill.llm_log import read_log, render_review_markdown, sample_reasoning, summarize
from anthill.run import RunConfig, run_swarm
from anthill.worlds.builder import load_world, make_empty_world


def build_parser() -> argparse.ArgumentParser:
    """Create the top-level argument parser for the `anthill` CLI."""
    parser = argparse.ArgumentParser(
        prog="anthill",
        description="Anthill: hardware-agnostic robot swarm framework.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Run a navigation swarm scenario.")
    run_parser.add_argument(
        "--backend",
        choices=["sim2d", "mujoco", "real"],
        default="sim2d",
        help=(
            "sim2d (fast, kinematic), mujoco (3D physics; web app opens a 3D window), or "
            "real (physical robots through the MasterPi bridge; needs --web and --robot)."
        ),
    )
    run_parser.add_argument(
        "--robot",
        action="append",
        default=[],
        metavar="HOST[:PORT]",
        help=(
            "With --backend real: a robot's bridge address (default port 9100). Repeat once "
            "per robot. Robots start in the bottom-left corner facing +x (MasterPi: "
            "(0.275, 0.275), (0.275, 0.625), ... m on 5 cm cells); the terminal prints each start."
        ),
    )
    run_parser.add_argument("--agents", type=int, default=4, help="Number of agents.")
    run_parser.add_argument(
        "--grid",
        type=float,
        nargs=2,
        metavar=("WIDTH", "HEIGHT"),
        default=[12.0, 8.0],
        help="Grid width and height in meters.",
    )
    run_parser.add_argument("--resolution", type=float, default=0.25)
    run_parser.add_argument(
        "--embodiment",
        default="point",
        help=(
            "Robot model: point, kiwi, diff, mecanum, lekiwi, masterpi, or a URDF found "
            "under assets/ as urdf:<path> (the web app lists them all)."
        ),
    )
    run_parser.add_argument(
        "--random-obstacles",
        type=int,
        default=0,
        help="Number of randomly generated obstacles.",
    )
    run_parser.add_argument(
        "--obstacle-file",
        default=None,
        help="Path to a saved world JSON file (downloaded from the web editor or save_world).",
    )
    run_parser.add_argument(
        "--calibration",
        default=DEFAULT_CALIBRATION_FILE,
        metavar="PATH",
        help=(
            "With --backend real: per-robot calibration written by deploy/calibrate.py "
            "(default: calibration.json, used when it exists)."
        ),
    )
    run_parser.add_argument(
        "--environment",
        default=None,
        metavar="ID",
        help=(
            "Start from a saved environment in environments/ (e.g. arena-4ft); sets the map "
            "size, grid resolution and obstacles, overriding --grid and --resolution."
        ),
    )
    run_parser.add_argument(
        "--draw",
        action="store_true",
        help="Draw the map in the web viewer before running (implies --web).",
    )
    run_parser.add_argument("--steps", type=int, default=2000)
    run_parser.add_argument("--seed", type=int, default=42)
    run_parser.add_argument(
        "--web",
        action="store_true",
        help="Open the live web app on a local port (keeps serving after the run until Ctrl+C).",
    )
    run_parser.add_argument("--port", type=int, default=8000, help="Web viewer port.")
    run_parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Web viewer bind host (use 0.0.0.0 to expose on LAN).",
    )
    run_parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not open the browser automatically with --web.",
    )
    run_parser.add_argument(
        "--no-mujoco-window",
        action="store_true",
        help="With --backend mujoco and --web, do not open the native 3D window.",
    )
    run_parser.add_argument(
        "--realtime",
        action="store_true",
        help="Throttle the simulation to 50 Hz so motion is watchable.",
    )
    run_parser.add_argument(
        "--llm",
        action="store_true",
        help="Enable LLM chat in the web viewer (requires --web).",
    )

    run_parser.add_argument(
        "--llm-log",
        default=None,
        metavar="PATH",
        help=(
            "JSONL file for the LLM call log (default with --llm: "
            "logs/llm/<timestamp>_<run_id>.jsonl)."
        ),
    )
    run_parser.add_argument(
        "--run-id",
        default=None,
        help="Run ID written to every log record (default: random).",
    )
    run_parser.add_argument(
        "--mission",
        default=None,
        metavar="PATH",
        help="Replay a saved mission (JSON) in the web app; implies --web.",
    )
    run_parser.add_argument(
        "--mission-dir",
        default="missions",
        metavar="DIR",
        help="Folder the mission panel saves to and loads from (default: missions).",
    )

    up_parser = subparsers.add_parser(
        "up",
        help=(
            "One command: build the web app if needed, then open it with chat on. Pick the "
            "arena size, simulator or real robots in the New mission dialog."
        ),
    )
    up_parser.add_argument(
        "--lan",
        action="store_true",
        help="Serve on 0.0.0.0 so phones and other laptops on the network can open it.",
    )
    up_parser.add_argument("--port", type=int, default=8000, help="Web app port.")
    up_parser.add_argument("--no-llm", action="store_true", help="Run without the chat operator.")
    up_parser.add_argument("--no-browser", action="store_true", help="Do not open a browser.")
    up_parser.add_argument(
        "--rebuild", action="store_true", help="Rebuild the web app even if it looks current."
    )
    up_parser.add_argument(
        "--calibration",
        default=DEFAULT_CALIBRATION_FILE,
        metavar="PATH",
        help="Robot calibration file (deploy/calibrate.py writes it; default calibration.json).",
    )

    logs_parser = subparsers.add_parser("logs", help="Inspect LLM call logs (JSONL).")
    logs_sub = logs_parser.add_subparsers(dest="logs_command", required=True)
    summary_parser = logs_sub.add_parser(
        "summary", help="Token use, latency, tool-call validity, and re-prompts."
    )
    summary_parser.add_argument("paths", nargs="+", help="One or more .jsonl log files.")
    summary_parser.add_argument("--json", action="store_true", help="Print JSON.")
    sample_parser = logs_sub.add_parser(
        "sample", help="Sample calls with reasoning into a Markdown sheet for manual review."
    )
    sample_parser.add_argument("paths", nargs="+", help="One or more .jsonl log files.")
    sample_parser.add_argument("-n", type=int, default=50, help="Number of calls (default 50).")
    sample_parser.add_argument("--seed", type=int, default=0, help="Sampling seed.")
    sample_parser.add_argument("--out", default=None, help="Write Markdown here (default: stdout).")

    bench_parser = subparsers.add_parser("bench", help="Run planner x Queen benchmarks.")
    bench_parser.add_argument("--csv", default=None, help="Optional path to write CSV results.")
    bench_parser.add_argument("--seed", type=int, default=42)

    rl_parser = subparsers.add_parser(
        "rl-eval",
        help="Evaluate navigation policies among changing obstacles (needs --extra rl).",
    )
    rl_parser.add_argument(
        "--policies",
        default="astar,astar-never,rrt_star,straight",
        help="Comma-separated: astar, rrt_star, aco (add -change or -never), straight, random.",
    )
    rl_parser.add_argument(
        "--levels",
        default="static,movers,doors,hard",
        help="Comma-separated levels: static, movers, doors, hard, ood.",
    )
    rl_parser.add_argument(
        "--episodes", type=int, default=10, help="Held-out test seeds per level (from 10000)."
    )
    rl_parser.add_argument(
        "--out", default=None, help="Folder for episodes.csv, summary.json, summary.md."
    )
    rl_parser.add_argument("--quiet", action="store_true", help="Do not print each episode.")

    return parser


def _cmd_rl_eval(args: argparse.Namespace) -> int:
    try:
        from anthill.rl.evaluate import evaluate, summarize, to_markdown, write_results
        from anthill.rl.scenarios import held_out_seeds
    except ImportError as exc:  # gymnasium is optional
        print(f"rl-eval needs the rl extra ({exc}). Install with: uv sync --extra rl")
        return 1
    policies = [p.strip() for p in args.policies.split(",") if p.strip()]
    levels = [lv.strip() for lv in args.levels.split(",") if lv.strip()]
    results = evaluate(policies, levels, held_out_seeds(args.episodes), progress=not args.quiet)
    print()
    print(to_markdown(summarize(results)))
    if args.out:
        for label, path in write_results(results, args.out).items():
            print(f"{label}: {path}")
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    if args.environment is not None:
        world = load_environment(DEFAULT_ENVIRONMENT_DIR, args.environment)
    elif args.obstacle_file is not None:
        world = load_world(args.obstacle_file)
    else:
        world = make_empty_world(args.grid[0], args.grid[1], args.resolution)

    cfg = RunConfig(
        backend=args.backend,
        agents=args.agents,
        width=world.width,
        height=world.height,
        resolution=world.resolution,
        embodiment=args.embodiment,
        random_obstacles=args.random_obstacles,
        steps=args.steps,
        seed=args.seed,
        web=args.web or args.draw or args.mission is not None,
        web_host=args.host,
        web_port=args.port,
        open_browser=not args.no_browser,
        mujoco_window=not args.no_mujoco_window,
        realtime=args.realtime or args.web or args.draw or args.mission is not None,
        llm=args.llm,
        draw=args.draw,
        llm_log=args.llm_log,
        run_id=args.run_id,
        mission=args.mission,
        mission_dir=args.mission_dir,
        robots=args.robot,
        calibration=load_calibration_file(args.calibration) if args.backend == "real" else {},
        calibration_file=args.calibration,
    )
    summary = run_swarm(cfg, world=world)
    print(
        f"agents={summary['agents']} steps={summary['steps']} "
        f"successes={summary['successes']} rate={summary['success_rate']:.2%}"
    )
    if summary.get("viewer_url"):
        print(f"viewer={summary['viewer_url']}")
    return 0


WEB_SRC = Path(__file__).resolve().parents[1] / "web"
WEB_DIST = Path(__file__).resolve().with_name("web_dist")


def _web_build_is_stale(src: Path = WEB_SRC, dist: Path = WEB_DIST) -> bool:
    """True when the built app is missing or older than any file under web/src."""
    index = dist / "index.html"
    if not index.is_file():
        return True
    built = index.stat().st_mtime
    inputs = [p for p in (src / "src").rglob("*") if p.is_file()]
    config = ("index.html", "package.json", "vite.config.ts")
    inputs += [src / n for n in config if (src / n).is_file()]
    return any(p.stat().st_mtime > built for p in inputs)


def _ensure_web_build(force: bool = False) -> bool:
    """Build `web/` into anthill/web_dist when it is stale; False if it cannot be served."""
    if not (WEB_SRC / "package.json").is_file():
        return (WEB_DIST / "index.html").is_file()  # installed wheel: ships the build
    if not force and not _web_build_is_stale():
        return True
    pnpm = shutil.which("pnpm")
    if pnpm is None:
        if (WEB_DIST / "index.html").is_file():
            print("pnpm not found: serving the existing (older) web build.")
            return True
        print("The web app is not built and pnpm is missing. Install it: npm i -g pnpm")
        return False
    print("Building the web app (pnpm -C web build)...")
    try:
        if not (WEB_SRC / "node_modules").is_dir():
            subprocess.run([pnpm, "-C", str(WEB_SRC), "install", "--frozen-lockfile"], check=True)
        subprocess.run([pnpm, "-C", str(WEB_SRC), "build"], check=True)
    except subprocess.CalledProcessError as exc:
        print(f"Web build failed ({exc}).")
        return (WEB_DIST / "index.html").is_file()
    return True


def _cmd_up(args: argparse.Namespace) -> int:
    if not _ensure_web_build(force=args.rebuild):
        return 1
    argv = ["run", "--web", "--port", str(args.port), "--calibration", args.calibration]
    if args.lan:
        argv += ["--host", "0.0.0.0"]
    if not args.no_llm:
        argv.append("--llm")
    if args.no_browser:
        argv.append("--no-browser")
    print("Configure the arena, simulator or real robots in the New mission dialog.")
    return main(argv)


def _load_records(paths: Sequence[str]) -> list[dict]:
    records: list[dict] = []
    for path in paths:
        records.extend(read_log(path))
    return records


def _cmd_logs(args: argparse.Namespace) -> int:
    records = _load_records(args.paths)
    if args.logs_command == "summary":
        stats = summarize(records)
        if args.json:
            print(json.dumps(stats, indent=2))
            return 0
        lat = stats["latency_s"]
        print(f"runs:            {', '.join(stats['runs']) or '-'}")
        print(f"models:          {', '.join(stats['models']) or '-'}")
        print(f"llm calls:       {stats['llm_calls']} in {stats['chat_turns']} chat turns")
        print(f"with reasoning:  {stats['calls_with_reasoning']}")
        print(
            f"tokens:          {stats['tokens_total']} "
            f"(in {stats['tokens_in']}, out {stats['tokens_out']}; "
            f"{stats['calls_with_estimated_tokens']} calls estimated)"
        )
        print(
            f"latency (s):     mean {lat['mean']:.2f}  p50 {lat['p50']:.2f}  "
            f"p95 {lat['p95']:.2f}  max {lat['max']:.2f}"
        )
        print(
            f"tool calls:      {stats['tool_calls']} "
            f"(ok {stats['tool_successes']}, bad JSON {stats['tool_parse_failures']}, "
            f"schema {stats['tool_schema_failures']}, "
            f"rejected by sim {stats['tool_execution_failures']})"
        )
        print(f"re-prompts:      {stats['reprompts']}")
        print(f"errors:          {stats['errors']}")
        if stats["queen_plans"]:
            print(f"queen plans:     {stats['queen_plans']} ({stats['queen_fallbacks']} fallbacks)")
        return 0
    sample = sample_reasoning(records, n=args.n, seed=args.seed)
    text = render_review_markdown(sample, records)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {len(sample)} calls to {args.out}")
    else:
        print(text)
    return 0


def _cmd_bench(args: argparse.Namespace) -> int:
    results = run_benchmarks(output_csv=args.csv, seed=args.seed)
    successes = sum(1 for row in results if row["success_rate"] >= 1.0)
    print(
        f"runs={len(results)} full_success={successes} "
        f"mean_rate={sum(r['success_rate'] for r in results) / max(1, len(results)):.2%}"
    )
    if args.csv:
        print(f"csv={args.csv}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for `anthill`."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "run":
        return _cmd_run(args)
    if args.command == "up":
        return _cmd_up(args)
    if args.command == "bench":
        return _cmd_bench(args)
    if args.command == "logs":
        return _cmd_logs(args)
    if args.command == "rl-eval":
        return _cmd_rl_eval(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
