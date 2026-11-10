"""URDF and MJCF scene/model loading helpers for MuJoCo (Milestone 6).

Note on URDF assets:
    All `<mesh filename="..."/>` paths inside URDF files loaded by MuJoCo must use
    relative paths resolved from the URDF file's directory (or specify `meshdir`
    in `<compiler>`).
"""

from __future__ import annotations

from pathlib import Path


def resolve_asset_path(path: str | Path) -> Path:
    """Verify that a URDF/MJCF file exists on disk or raise a descriptive FileNotFoundError."""
    resolved = Path(path)
    if not resolved.exists():
        raise FileNotFoundError(
            f"Robot asset '{resolved}' not found. Place the required URDF/MJCF and mesh "
            "files under 'assets/' before loading this embodiment."
        )
    return resolved
