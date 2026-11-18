# Contributing to Anthill

We welcome contributions to Anthill: planners, embodiments, skills, worlds, benchmarks, and bug fixes.

## Development Setup (`uv`)

```bash
uv sync --dev
```

For MuJoCo 3D physics backend tests:

```bash
uv sync --dev --extra mujoco
```

## Guidelines

1. **Backend Parity**: Keep orchestrator (`Queen`), `Skill`, `Trails`, and `Planner` implementations independent of the simulation backend (`sim2d` vs `mujoco`).
2. **Reproducibility**: Never use global random state (`random.*` or `np.random.rand`). Accept a `seed: int | None` or `np.random.Generator` instance.
3. **Type Hints & Docstrings**: Annotate all function signatures and document public classes/methods.
4. **Offline Testing**: Every core feature must be testable offline in `sim2d` without API keys or GPUs.
5. **Checks**: Run `uv run ruff check .`, `uv run mypy anthill`, and `uv run pytest` before opening a pull request.
