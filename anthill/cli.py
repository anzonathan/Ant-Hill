"""Command-line interface for Anthill (`anthill run`, `anthill bench`)."""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from anthill.eval.benchmarks import run_benchmarks
from anthill.run import RunConfig, run_swarm
from anthill.worlds.builder import load_world, make_empty_world
from anthill.worlds.editor import draw_world


def build_parser() -> argparse.ArgumentParser:
    """Create the top-level argument parser for the `anthill` CLI."""
    parser = argparse.ArgumentParser(
        prog="anthill",
        description="Anthill: hardware-agnostic robot swarm framework.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Run a navigation swarm scenario.")
    run_parser.add_argument("--backend", choices=["sim2d"], default="sim2d")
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
        choices=["point", "kiwi", "diff", "mecanum"],
        default="point",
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
        help="Path to a saved world JSON file (from --draw or save_world).",
    )
    run_parser.add_argument(
        "--draw",
        action="store_true",
        help="Open the interactive obstacle editor before running.",
    )
    run_parser.add_argument("--steps", type=int, default=2000)
    run_parser.add_argument("--seed", type=int, default=42)
    run_parser.add_argument("--render", action="store_true", help="Render live window.")
    run_parser.add_argument(
        "--web",
        action="store_true",
        help="Open a live browser viewer on a local port.",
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
        "--hold",
        action="store_true",
        help="Keep the web viewer alive after the run until Ctrl+C.",
    )
    run_parser.add_argument(
        "--realtime",
        action="store_true",
        help="Throttle the simulation to 50 Hz so motion is watchable.",
    )
    run_parser.add_argument("--gif", default=None, help="Save an animated GIF to this path.")
    run_parser.add_argument(
        "--llm",
        action="store_true",
        help="Enable LLM chat in the web viewer (requires --web).",
    )

    bench_parser = subparsers.add_parser("bench", help="Run planner x Queen benchmarks.")
    bench_parser.add_argument("--csv", default=None, help="Optional path to write CSV results.")
    bench_parser.add_argument("--seed", type=int, default=42)

    return parser


def _cmd_run(args: argparse.Namespace) -> int:
    if args.obstacle_file is not None:
        world = load_world(args.obstacle_file)
    elif args.draw:
        world = draw_world(make_empty_world(args.grid[0], args.grid[1], args.resolution))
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
        render=args.render,
        gif=args.gif,
        web=args.web,
        web_host=args.host,
        web_port=args.port,
        open_browser=not args.no_browser,
        web_hold=args.hold,
        realtime=args.realtime or args.web,
        llm=args.llm,
    )
    summary = run_swarm(cfg, world=world)
    print(
        f"agents={summary['agents']} steps={summary['steps']} "
        f"successes={summary['successes']} rate={summary['success_rate']:.2%}"
    )
    if summary.get("viewer_url"):
        print(f"viewer={summary['viewer_url']}")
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
    if args.command == "bench":
        return _cmd_bench(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
