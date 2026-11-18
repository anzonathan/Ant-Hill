"""Hiwonder MasterPi (4-wheel mecanum base + 5-DOF arm) embodiment definition."""

from __future__ import annotations

from pathlib import Path

from anthill.core.embodiment import ArmSpec, DriveType, Embodiment, JointMap
from anthill.worlds.loaders import resolve_asset_path

MASTERPI_ARM_JOINTS: tuple[str, ...] = (
    "arm_joint_1",
    "arm_joint_2",
    "arm_joint_3",
    "arm_joint_4",
)


def make_masterpi(
    asset_dir: str | Path = "assets/masterpi",
    name: str = "masterpi",
    require_assets: bool = False,
) -> Embodiment:
    """Create a MasterPi embodiment (4-wheel mecanum base + 5-DOF servo arm).

    Do not fabricate 3D geometry: `urdf_path` points to user-supplied assets in
    `asset_dir`. When `require_assets=True` (or when loaded into MuJoCo), missing
    URDF/MJCF files raise a descriptive `FileNotFoundError`.
    """
    base_dir = Path(asset_dir)
    urdf_candidate = base_dir / "masterpi.urdf"
    mjcf_candidate = base_dir / "masterpi.xml"

    if require_assets:
        if not urdf_candidate.exists() and not mjcf_candidate.exists():
            resolve_asset_path(urdf_candidate)

    return Embodiment(
        name=name,
        drive=DriveType.MECANUM,
        wheel_radius=0.0325,
        wheel_base=0.16,
        wheel_base_x=0.095,
        max_linear_speed=0.75,
        max_angular_speed=2.0,
        max_linear_accel=3.0,
        max_angular_accel=6.5,
        footprint_radius=0.17,
        urdf_path=str(urdf_candidate),
        mjcf_path=str(mjcf_candidate) if mjcf_candidate.exists() else None,
        joint_map=JointMap(
            wheel_joints=("wheel_fl", "wheel_fr", "wheel_rl", "wheel_rr"),
            arm_joints=MASTERPI_ARM_JOINTS,
            gripper_joints=("gripper_joint",),
        ),
        arm=ArmSpec(
            name="masterpi_arm",
            dof=4,
            joint_names=MASTERPI_ARM_JOINTS,
            gripper_joint="gripper_joint",
            reach_radius=0.26,
        ),
    )
