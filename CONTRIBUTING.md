# Contributing to Anthill

We welcome contributions to Anthill: planners, embodiments, skills, worlds, benchmarks, and bug fixes.

Source and issue tracker: [github.com/anzonathan/Ant-Hill](https://github.com/anzonathan/Ant-Hill). Report bugs and
propose features in [Issues](https://github.com/anzonathan/Ant-Hill/issues); send changes as a pull request against `main`.

## Development Setup (`uv`)

The steps are the same as the [installation guide in the README](README.md#anthill-installation-uv),
which also has the per-platform notes (macOS, Linux, Windows). Python 3.12 is pinned in
`.python-version`; `uv` downloads it if needed.

```bash
git clone https://github.com/anzonathan/Ant-Hill.git
cd Ant-Hill
uv sync --dev                                   # core: sim2d, web server, LLM chat
uv sync --dev --extra mujoco                    # + MuJoCo 3D physics
uv sync --dev --extra mujoco --extra rl         # + RL benchmark (gymnasium)
pnpm -C web install && pnpm -C web build        # web app frontend (Node 20+, pnpm 10)
```

Each `uv sync` installs exactly the extras you list, so repeat every extra you want.
To contribute from a fork, fork the repository on GitHub, clone your fork instead, and add
the original as `upstream`: `git remote add upstream https://github.com/anzonathan/Ant-Hill.git`.

## Guidelines

1. **Backend Parity**: Keep orchestrator (`Queen`), `Skill`, `Trails`, and `Planner` implementations independent of the simulation backend (`sim2d` vs `mujoco`).
2. **Reproducibility**: Never use global random state (`random.*` or `np.random.rand`). Accept a `seed: int | None` or `np.random.Generator` instance.
3. **Type Hints & Docstrings**: Annotate all function signatures and document public classes/methods.
4. **Offline Testing**: Every core feature must be testable offline in `sim2d` without API keys or GPUs.
5. **Checks**: Run `uv run ruff check .`, `uv run mypy anthill`, and `uv run pytest` before opening a pull request.
