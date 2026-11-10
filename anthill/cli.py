"""Command-line interface for Anthill (`anthill run`, `anthill bench`)."""

from __future__ import annotations

import argparse
from collections.abc import Sequence


def build_parser() -> argparse.ArgumentParser:
    """Create the top-level argument parser for the `anthill` CLI."""
    parser = argparse.ArgumentParser(
        prog="anthill",
        description="Anthill: hardware-agnostic robot swarm framework.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Run a swarm scenario.")
    run_parser.add_argument("--backend", choices=["sim2d", "mujoco"], default="sim2d")
    run_parser.add_argument("--scenario", default="empty_room")
    run_parser.add_argument("--ants", type=int, default=4)
    run_parser.add_argument("--steps", type=int, default=500)
    run_parser.add_argument("--seed", type=int, default=42)
    run_parser.add_argument("--render", action="store_true")

    bench_parser = subparsers.add_parser("bench", help="Run planner x Queen benchmarks.")
    bench_parser.add_argument("--csv", default=None, help="Optional path to write CSV results.")
    bench_parser.add_argument("--seed", type=int, default=42)

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for `anthill`."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "run":
        raise NotImplementedError("TODO(Milestone 5): Implement `anthill run` CLI command")
    if args.command == "bench":
        raise NotImplementedError("TODO(Milestone 5): Implement `anthill bench` CLI command")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
