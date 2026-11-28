"""Robot model registry: what a session can spawn, and uploading new URDF/MJCF models.

Three kinds of model, all usable on both backends (`sim2d` draws them as circles):

- **Built-in shapes** (`point`, `kiwi`, `diff`, `mecanum`): no mesh; MuJoCo uses a
  placeholder body.
- **Profiles** (`lekiwi`, `masterpi`): a hand-written `Embodiment` (drive type, speeds,
  footprint, joint names) plus the robot's URDF under `assets/<name>/`. Listed only when
  the URDF/MJCF is present.
- **Discovered models** (`urdf:<path under assets>`): any other `.urdf`, or MJCF `.xml`
  whose root is `<mujoco>`, under `assets/` (including `assets/uploads/`). A URDF carries
  shape but not drive type or speed limits, so these get a generic omni-drive profile;
  the footprint is estimated from the compiled model's bounds.
"""

from __future__ import annotations

import base64
import binascii
import math
import re
import shutil
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from anthill.core.embodiment import DriveType, Embodiment
from anthill.embodiments import (
    make_diff_drive_robot,
    make_kiwi_robot,
    make_lekiwi,
    make_masterpi,
    make_mecanum_robot,
    make_point_robot,
)

ASSET_ROOT = Path("assets")
UPLOAD_DIRNAME = "uploads"
DISCOVERED_PREFIX = "urdf:"

BUILTIN: dict[str, tuple[str, Callable[[], Embodiment]]] = {
    "point": ("Point robot", make_point_robot),
    "kiwi": ("Kiwi drive (3 omni wheels)", make_kiwi_robot),
    "diff": ("Differential drive", make_diff_drive_robot),
    "mecanum": ("Mecanum drive", make_mecanum_robot),
}

# Profile id -> (label, folder under assets/, file names to look for, factory(asset_dir)).
PROFILES: dict[str, tuple[str, str, tuple[str, ...], Callable[[Path], Embodiment]]] = {
    "lekiwi": (
        "LeKiwi (kiwi base + SO-100 arm)",
        "lekiwi",
        ("LeKiwi.urdf", "lekiwi.urdf", "lekiwi.xml"),
        lambda d: make_lekiwi(asset_dir=d),
    ),
    "masterpi": (
        "Hiwonder MasterPi (6 × 8 in, mecanum base + arm)",
        "masterpi",
        ("masterpi.urdf", "masterpi.xml"),
        lambda d: make_masterpi(asset_dir=d),
    ),
}

# Profiles whose measured footprint is enough without a mesh: listed even when their URDF is
# missing (sim2d draws a circle; MuJoCo uses a placeholder body).
NO_MESH_OK = {"masterpi"}

GENERIC_LINEAR_SPEED = 0.5  # m/s; conservative, a URDF does not say how fast a robot is
GENERIC_ANGULAR_SPEED = 1.5  # rad/s
MODEL_EXTS = {".urdf", ".xml"}
UPLOAD_EXTS = MODEL_EXTS | {".stl", ".obj", ".msh", ".png"}
MAX_UPLOAD_BYTES = 60 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class RobotModel:
    id: str
    label: str
    kind: str  # "builtin" | "profile" | "discovered" | "uploaded"
    path: str | None = None
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _is_mjcf(path: Path) -> bool:
    try:
        head = path.read_text(errors="ignore")[:2000]
    except OSError:
        return False
    return re.search(r"<\s*mujoco\b", head) is not None


def _profile_file(asset_root: Path, folder: str, names: tuple[str, ...]) -> Path | None:
    for name in names:
        candidate = asset_root / folder / name
        if candidate.exists():
            return candidate
    return None


def list_models(asset_root: Path = ASSET_ROOT) -> list[RobotModel]:
    """Every model a new session can use, built-ins first."""
    models = [
        RobotModel(id=key, label=label, kind="builtin", description="Simple shape, no mesh")
        for key, (label, _) in BUILTIN.items()
    ]
    profile_dirs: set[Path] = set()
    for key, (label, folder, names, _) in PROFILES.items():
        profile_dirs.add((asset_root / folder).resolve())
        found = _profile_file(asset_root, folder, names)
        if found is not None:
            models.append(
                RobotModel(
                    id=key,
                    label=label,
                    kind="profile",
                    path=str(found),
                    description="Tuned profile: drive, speeds and footprint set by hand",
                )
            )
        elif key in NO_MESH_OK:
            models.append(
                RobotModel(
                    id=key,
                    label=label,
                    kind="profile",
                    description=(
                        "Measured footprint and speeds, no mesh: 2D draws its footprint "
                        f"circle; add the URDF to {asset_root / folder}/ for MuJoCo"
                    ),
                )
            )
    if asset_root.is_dir():
        for path in sorted(asset_root.rglob("*")):
            if path.suffix.lower() not in MODEL_EXTS or not path.is_file():
                continue
            if any(parent.resolve() in profile_dirs for parent in path.parents):
                continue
            if path.suffix.lower() == ".xml" and not _is_mjcf(path):
                continue
            rel = path.relative_to(asset_root).as_posix()
            uploaded = rel.startswith(f"{UPLOAD_DIRNAME}/")
            models.append(
                RobotModel(
                    id=DISCOVERED_PREFIX + rel,
                    label=f"{path.stem} ({'uploaded' if uploaded else rel})",
                    kind="uploaded" if uploaded else "discovered",
                    path=str(path),
                    description="Generic omni-drive profile; footprint from the model's size",
                )
            )
    return models


def is_known(model_id: str, asset_root: Path = ASSET_ROOT) -> bool:
    return any(m.id == model_id for m in list_models(asset_root))


def check_loads(path: Path) -> None:
    """Raise ValueError unless MuJoCo can compile the model file on its own.

    Needed because the scene builder falls back to a placeholder sphere (with only a
    printed warning) when a robot's model fails to load.
    """
    import mujoco

    from anthill.backends.mjcf import _compile_urdf_to_mjcf

    try:
        if path.suffix.lower() == ".urdf":
            _compile_urdf_to_mjcf(path)
        else:
            mujoco.MjModel.from_xml_path(str(path))
    except Exception as exc:  # noqa: BLE001 - MuJoCo raises ValueError/RuntimeError
        raise ValueError(f"MuJoCo could not load the model: {exc}") from exc


def estimate_footprint(path: Path) -> float:
    """Planar radius that covers every geom of a URDF/MJCF model, in metres.

    Loads the model the way a session does (spawned into a MuJoCo scene), so a model
    that passes this check also loads at run time.
    """
    from anthill.backends.mujoco_backend import MuJoCoBackend
    from anthill.core.types import Pose
    from anthill.worlds.grid import GridWorld

    is_urdf = path.suffix.lower() == ".urdf"
    probe = Embodiment(
        name="probe",
        drive=DriveType.HOLONOMIC,
        urdf_path=str(path) if is_urdf else None,
        mjcf_path=None if is_urdf else str(path),
    )
    backend = MuJoCoBackend(headless=True)
    backend.reset(GridWorld(width=4.0, height=4.0))
    backend.spawn(probe, "probe", Pose(2.0, 2.0, 0.0))
    backend.get_state("probe")  # builds the scene
    model, data = backend.model, backend.data
    root = int(model.body_rootid[model.joint("probe_free").bodyid[0]])
    cx, cy = data.xpos[root][:2]
    radii = [
        math.hypot(data.geom_xpos[i][0] - cx, data.geom_xpos[i][1] - cy)
        + float(model.geom_rbound[i])
        for i in range(model.ngeom)
        if int(model.body_rootid[model.geom_bodyid[i]]) == root
    ]
    return float(min(1.0, max(0.05, max(radii, default=0.15))))


def make_embodiment(model_id: str, asset_root: Path = ASSET_ROOT) -> Embodiment:
    """Build the `Embodiment` for a model id from `list_models`."""
    if model_id in BUILTIN:
        return BUILTIN[model_id][1]()
    if model_id in PROFILES:
        _, folder, names, factory = PROFILES[model_id]
        if _profile_file(asset_root, folder, names) is None and model_id not in NO_MESH_OK:
            raise ValueError(
                f"robot model '{model_id}' needs its URDF in {asset_root / folder}/"
            )
        return factory(asset_root / folder)
    if model_id.startswith(DISCOVERED_PREFIX):
        rel = model_id[len(DISCOVERED_PREFIX) :]
        path = (asset_root / rel).resolve()
        if asset_root.resolve() not in path.parents or not path.is_file():
            raise ValueError(f"robot model file not found: {rel}")
        is_urdf = path.suffix.lower() == ".urdf"
        check_loads(path)
        return Embodiment(
            name=path.stem,
            drive=DriveType.HOLONOMIC,
            max_linear_speed=GENERIC_LINEAR_SPEED,
            max_angular_speed=GENERIC_ANGULAR_SPEED,
            footprint_radius=estimate_footprint(path),
            urdf_path=str(path) if is_urdf else None,
            mjcf_path=None if is_urdf else str(path),
        )
    raise ValueError(
        f"unknown robot model '{model_id}'. "
        f"Choose from: {', '.join(m.id for m in list_models(asset_root))}"
    )


def _slug(value: str) -> str:
    slug = re.sub(r"[^a-z0-9_-]+", "-", value.strip().lower()).strip("-")
    return slug[:48] or "robot"


def save_upload(
    name: str, files: list[dict[str, str]], asset_root: Path = ASSET_ROOT
) -> RobotModel:
    """Store an uploaded model under `assets/uploads/<name>/` and check it compiles.

    `files` is `[{"name": "robot.urdf", "data": "<base64>"}, ...]`: exactly one model file
    (`.urdf`, or MJCF `.xml`) plus its meshes (`.stl`, `.obj`, `.msh`) and textures
    (`.png`). Directories in file names are dropped: MuJoCo's URDF loader looks meshes up
    by file name in the model's folder. Raises ValueError (and stores nothing) if the
    files are invalid or the model does not compile.
    """
    decoded: dict[str, bytes] = {}
    total = 0
    for item in files:
        base = Path(str(item.get("name", ""))).name
        if not base or base.startswith("."):
            raise ValueError("every file needs a name")
        if Path(base).suffix.lower() not in UPLOAD_EXTS:
            raise ValueError(
                f"'{base}': only {', '.join(sorted(UPLOAD_EXTS))} files can be uploaded"
            )
        try:
            blob = base64.b64decode(str(item.get("data", "")), validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError(f"'{base}' is not valid base64") from exc
        total += len(blob)
        if total > MAX_UPLOAD_BYTES:
            raise ValueError(f"upload is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
        decoded[base] = blob
    model_files = [n for n in decoded if Path(n).suffix.lower() in MODEL_EXTS]
    if len(model_files) != 1:
        raise ValueError("upload exactly one model file (.urdf or MJCF .xml) with its meshes")

    target = asset_root / UPLOAD_DIRNAME / _slug(name or Path(model_files[0]).stem)
    if target.exists():
        raise ValueError(f"a model named '{target.name}' already exists; pick another name")
    target.mkdir(parents=True)
    try:
        for base, blob in decoded.items():
            (target / base).write_bytes(blob)
        model_path = target / model_files[0]
        if model_path.suffix.lower() == ".xml" and not _is_mjcf(model_path):
            raise ValueError(f"'{model_files[0]}' is not an MJCF file (root must be <mujoco>)")
        check_loads(model_path)
        estimate_footprint(model_path)
    except Exception:
        shutil.rmtree(target, ignore_errors=True)
        raise
    rel = model_path.relative_to(asset_root).as_posix()
    return next(m for m in list_models(asset_root) if m.id == DISCOVERED_PREFIX + rel)


__all__ = [
    "ASSET_ROOT",
    "RobotModel",
    "check_loads",
    "estimate_footprint",
    "is_known",
    "list_models",
    "make_embodiment",
    "save_upload",
]
