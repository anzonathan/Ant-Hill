"""Backend-independent shared world state: occupancy grid, pheromones, and task claims."""

from __future__ import annotations

import math

import numpy as np


class Trails:
    """Shared stigmergic state for a Colony.

    Provides:
    1. A discrete 2D occupancy grid.
    2. A continuous-valued decaying pheromone layer (`deposit`, `evaporate`, `sample`).
    3. Atomic task claim registry preventing two ants from claiming the same task.
    """

    def __init__(
        self,
        width: float,
        height: float,
        resolution: float = 0.25,
        occupancy: np.ndarray | None = None,
    ) -> None:
        if width <= 0.0 or height <= 0.0 or resolution <= 0.0:
            raise ValueError("width, height, and resolution must be positive.")
        self.width = float(width)
        self.height = float(height)
        self.resolution = float(resolution)
        self.cols = max(1, int(math.ceil(self.width / self.resolution)))
        self.rows = max(1, int(math.ceil(self.height / self.resolution)))

        if occupancy is not None:
            if occupancy.shape != (self.rows, self.cols):
                raise ValueError(
                    f"occupancy shape {occupancy.shape} does not match {(self.rows, self.cols)}"
                )
            self.occupancy = occupancy.astype(bool, copy=True)
        else:
            self.occupancy = np.zeros((self.rows, self.cols), dtype=bool)

        self.pheromones = np.zeros((self.rows, self.cols), dtype=np.float64)
        self._claims: dict[str, str] = {}
        self._completed: set[str] = set()

    def world_to_cell(self, x: float, y: float) -> tuple[int, int]:
        """Convert world coordinates (x, y) in meters to clamped grid (row, col)."""
        col = int(np.clip(math.floor(x / self.resolution), 0, self.cols - 1))
        row = int(np.clip(math.floor(y / self.resolution), 0, self.rows - 1))
        return (row, col)

    def cell_to_world(self, row: int, col: int) -> tuple[float, float]:
        """Convert grid (row, col) to cell-center world coordinates (x, y) in meters."""
        x = (col + 0.5) * self.resolution
        y = (row + 0.5) * self.resolution
        return (x, y)

    def in_bounds(self, x: float, y: float) -> bool:
        """Return True if world coordinate (x, y) lies inside [0, width) x [0, height)."""
        return 0.0 <= x < self.width and 0.0 <= y < self.height

    def is_occupied(self, x: float, y: float) -> bool:
        """Return True if the cell at (x, y) is occupied or out of bounds."""
        if not self.in_bounds(x, y):
            return True
        row, col = self.world_to_cell(x, y)
        return bool(self.occupancy[row, col])

    def set_occupied(self, x: float, y: float, occupied: bool = True) -> None:
        """Mark the cell containing (x, y) as occupied or free."""
        if self.in_bounds(x, y):
            row, col = self.world_to_cell(x, y)
            self.occupancy[row, col] = occupied

    def deposit(self, x: float, y: float, amount: float) -> None:
        """Deposit non-negative pheromone intensity at world coordinate (x, y)."""
        if amount < 0.0:
            raise ValueError(f"Pheromone deposit amount must be >= 0, got {amount}")
        if self.in_bounds(x, y):
            row, col = self.world_to_cell(x, y)
            self.pheromones[row, col] += float(amount)

    def evaporate(self, rate: float) -> None:
        """Multiplicatively decay all pheromones by `(1 - rate)`, where `rate` in [0, 1]."""
        if not 0.0 <= rate <= 1.0:
            raise ValueError(f"Evaporation rate must be in [0, 1], got {rate}")
        self.pheromones *= 1.0 - float(rate)

    def sample(self, x: float, y: float) -> float:
        """Return pheromone intensity at world coordinate (x, y)."""
        if not self.in_bounds(x, y):
            return 0.0
        row, col = self.world_to_cell(x, y)
        return float(self.pheromones[row, col])

    def claim_task(self, task_id: str, ant_name: str) -> bool:
        """Claim `task_id` for `ant_name` if unclaimed or already claimed by `ant_name`."""
        if task_id in self._completed:
            return False
        existing = self._claims.get(task_id)
        if existing is not None and existing != ant_name:
            return False
        self._claims[task_id] = ant_name
        return True

    def release_task(self, task_id: str, ant_name: str | None = None) -> bool:
        """Release a task claim. If `ant_name` is given, only release if owned by `ant_name`."""
        existing = self._claims.get(task_id)
        if existing is None:
            return False
        if ant_name is not None and existing != ant_name:
            return False
        del self._claims[task_id]
        return True

    def complete_task(self, task_id: str) -> None:
        """Mark `task_id` as completed and remove active claim."""
        self._claims.pop(task_id, None)
        self._completed.add(task_id)

    def get_claimant(self, task_id: str) -> str | None:
        """Return the name of the ant currently claiming `task_id`, or None."""
        return self._claims.get(task_id)

    @property
    def claims(self) -> dict[str, str]:
        """Return a shallow copy of active task_id -> ant_name claims."""
        return dict(self._claims)
