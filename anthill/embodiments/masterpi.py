"""Hiwonder MasterPi (4-wheel mecanum base + 5-DOF arm) embodiment definition (Milestone 2 & 6)."""

from __future__ import annotations

from anthill.core.embodiment import Embodiment


def make_masterpi(asset_dir: str = "assets/masterpi") -> Embodiment:
    """Create a MasterPi embodiment referencing user-supplied URDF/MJCF assets."""
    raise NotImplementedError("TODO(Milestone 2): Implement make_masterpi")
