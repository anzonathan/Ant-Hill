"""LeKiwi (3-wheel kiwi base + SO-100 6-DOF arm) embodiment definition (Milestone 2 & 6)."""

from __future__ import annotations

from anthill.core.embodiment import Embodiment


def make_lekiwi(asset_dir: str = "assets/lekiwi") -> Embodiment:
    """Create a LeKiwi embodiment referencing user-supplied URDF/MJCF assets."""
    raise NotImplementedError("TODO(Milestone 2): Implement make_lekiwi")
