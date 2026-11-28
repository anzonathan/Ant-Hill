"""Native MuJoCo 3D window that mirrors a web session running on the MuJoCo backend.

The session's `MuJoCoBackend` runs headless so mission keyframes (deep copies of the
simulation) stay cheap and never hold a window handle. This window keeps its own copy
of the model and copies the robots' state into it about 30 times a second, so seeking
through a mission does not close or reopen it. A new session (different scene) does.

On macOS the MuJoCo viewer only opens when Python runs under `mjpython`; otherwise
`MuJoCoWindow.error` explains how to start Anthill so the window can open, and the
session carries on with the web canvas alone.
"""

from __future__ import annotations

import copy
import time
from collections.abc import Callable
from typing import Any

MJPYTHON_HINT = (
    "The MuJoCo 3D window needs mjpython on macOS. Start Anthill with: "
    "uv run mjpython -m anthill.cli run --web --llm"
)


class MuJoCoWindow:
    """One 3D window per session; `show` is called every frame by the session runner."""

    SYNC_PERIOD = 1.0 / 30.0

    def __init__(self, on_key: Callable[[int], None] | None = None) -> None:
        self.on_key = on_key
        self.error: str | None = None
        self.closed_by_user = False
        self._viewer: Any = None
        self._model: Any = None
        self._data: Any = None
        self._key: object = None
        self._last_sync = 0.0

    @property
    def is_open(self) -> bool:
        return self._viewer is not None

    def show(self, backend: Any, key: object) -> None:
        """Mirror `backend` (a MuJoCoBackend); `key` changes when the scene changes."""
        if self.error is not None:
            return
        import mujoco

        backend._ensure_model()
        model, data = backend.model, backend.data
        if model is None or data is None:
            return
        if key != self._key:
            self.close()
            self._key = key
            self.closed_by_user = False
            self._model = copy.deepcopy(model)
            self._data = mujoco.MjData(self._model)
            try:
                import mujoco.viewer

                self._viewer = mujoco.viewer.launch_passive(
                    self._model, self._data, key_callback=self.on_key
                )
            except Exception as exc:  # noqa: BLE001 - e.g. not under mjpython on macOS
                text = str(exc)
                self.error = MJPYTHON_HINT if "mjpython" in text else f"MuJoCo window: {text}"
                self._viewer = None
                return
        if self._viewer is None:
            return
        if not self._viewer.is_running():  # the user closed it: stay closed this session
            self._viewer = None
            self.closed_by_user = True
            return
        now = time.monotonic()
        if now - self._last_sync < self.SYNC_PERIOD:
            return
        self._last_sync = now
        with self._viewer.lock():
            self._data.qpos[:] = data.qpos
            self._data.qvel[:] = data.qvel
            mujoco.mj_forward(self._model, self._data)
        self._viewer.sync()

    def close(self) -> None:
        if self._viewer is not None:
            try:
                self._viewer.close()
            except Exception:  # noqa: BLE001 - closing a dead window must not crash the run
                pass
        self._viewer = None


__all__ = ["MJPYTHON_HINT", "MuJoCoWindow"]
