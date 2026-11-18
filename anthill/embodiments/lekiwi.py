"""LeKiwi (3-wheel kiwi base + SO-100 6-DOF arm) embodiment definition."""

from __future__ import annotations

from pathlib import Path

from anthill.core.embodiment import (
    DEFAULT_KIWI_ANGLES,
    ArmSpec,
    DriveType,
    Embodiment,
    JointMap,
)
from anthill.worlds.loaders import resolve_asset_path

LEKIWI_ARM_JOINTS: tuple[str, ...] = (
    "arm_shoulder_pan",
    "arm_shoulder_lift",
    "arm_elbow_flex",
    "arm_wrist_flex",
    "arm_wrist_roll",
)


def make_lekiwi(
    asset_dir: str | Path = "assets/lekiwi",
    name: str = "lekiwi",
    require_assets: bool = False,
) -> Embodiment:
    """Create a LeKiwi embodiment (3-wheel omni base + SO-100 6-DOF manipulator).

    Do not fabricate 3D geometry: `urdf_path` points to user-supplied assets in
    `asset_dir`. When `require_assets=True` (or when loaded into MuJoCo), missing
    URDF/MJCF files raise a descriptive `FileNotFoundError`.
    """
    base_dir = Path(asset_dir)
    # Support both naming conventions
    urdf_candidate = base_dir / "LeKiwi.urdf"
    if not urdf_candidate.exists():
        urdf_candidate = base_dir / "lekiwi.urdf"
    mjcf_candidate = base_dir / "lekiwi.xml"

    if require_assets:
        if not urdf_candidate.exists() and not mjcf_candidate.exists():
            resolve_asset_path(urdf_candidate)

    return Embodiment(
        name=name,
        drive=DriveType.KIWI,
        wheel_radius=0.05,
        wheel_base=0.145,
        wheel_angles=DEFAULT_KIWI_ANGLES,
        max_linear_speed=0.8,
        max_angular_speed=2.2,
        max_linear_accel=3.5,
        max_angular_accel=7.0,
        footprint_radius=0.18,
        urdf_path=str(urdf_candidate),
        mjcf_path=str(mjcf_candidate) if mjcf_candidate.exists() else None,
        joint_map=JointMap(
            wheel_joints=("base_back_wheel", "base_right_wheel", "base_left_wheel"),
            arm_joints=LEKIWI_ARM_JOINTS,
            gripper_joints=("arm_gripper",),
        ),
        arm=ArmSpec(
            name="so100_arm",
            dof=5,
            joint_names=LEKIWI_ARM_JOINTS,
            gripper_joint="arm_gripper",
            reach_radius=0.32,
        ),
    )
