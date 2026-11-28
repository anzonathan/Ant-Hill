"""MJCF scene generation for the optional MuJoCo backend (Milestone 6).

Supports loading URDF/MJCF robot models or falling back to placeholder geometry.
"""

from __future__ import annotations

import math
import os
import re
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from anthill.core.embodiment import Embodiment
from anthill.core.types import Pose
from anthill.worlds.grid import GridWorld


def xml_name(value: str) -> str:
    """Sanitize an arbitrary entity name into a valid MuJoCo XML identifier."""
    cleaned = re.sub(r"[^A-Za-z0-9_.-]", "_", value)
    if not cleaned or not (cleaned[0].isalpha() or cleaned[0] == "_"):
        cleaned = f"_{cleaned}"
    return cleaned


def _find_model_file(embodiment: Embodiment) -> tuple[Path | None, str]:
    """Find MJCF or URDF file for embodiment. Returns (path, format)."""
    # Check MJCF first (native MuJoCo format, preferred)
    if embodiment.mjcf_path:
        mjcf = Path(embodiment.mjcf_path)
        if mjcf.exists():
            return mjcf, "mjcf"

    # Check URDF
    if embodiment.urdf_path:
        urdf = Path(embodiment.urdf_path)
        if urdf.exists():
            return urdf, "urdf"

    return None, "none"


_URDF_CACHE: dict[tuple[str, float], str] = {}


def _compile_urdf_to_mjcf(urdf_path: Path) -> str:
    """Compile URDF to MJCF XML, once per file version (compiling a mesh-heavy URDF is slow)."""
    key = (str(urdf_path.resolve()), urdf_path.stat().st_mtime)
    if key not in _URDF_CACHE:
        _URDF_CACHE[key] = _compile_urdf_uncached(urdf_path)
    return _URDF_CACHE[key]


def _compile_urdf_uncached(urdf_path: Path) -> str:
    """Compile URDF to MJCF XML string using MuJoCo."""
    try:
        import mujoco
    except ImportError:
        raise ImportError("MuJoCo required to compile URDF. Install with: uv sync --extra mujoco")

    # Change to URDF directory so relative mesh paths resolve correctly
    original_cwd = os.getcwd()
    urdf_dir = urdf_path.parent.resolve()
    urdf_name = urdf_path.name

    # MuJoCo URDF loader strips directory prefixes from mesh paths.
    # Link (or copy) mesh files into the URDF directory if they live in a subdirectory.
    # Windows only allows symlinks with Developer Mode or admin rights, so fall back to
    # a temporary copy there.
    mesh_symlinks: list[Path] = []
    meshes_dir = urdf_dir / "meshes"
    if meshes_dir.is_dir():
        for mesh_file in meshes_dir.glob("*.stl"):
            link_path = urdf_dir / mesh_file.name
            if not link_path.exists():
                try:
                    link_path.symlink_to(mesh_file)
                except OSError:
                    shutil.copy2(mesh_file, link_path)
                mesh_symlinks.append(link_path)

    try:
        os.chdir(urdf_dir)
        # MuJoCo can load URDF directly
        model = mujoco.MjModel.from_xml_path(urdf_name)

        # Save to temporary XML string
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".xml", delete=False, dir=str(urdf_dir)) as f:
            tmp_path = f.name

        try:
            mujoco.mj_saveLastXML(tmp_path, model)
            with open(tmp_path, "r") as f:
                xml_content = f.read()
        finally:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
    finally:
        os.chdir(original_cwd)
        # Clean up symlinks we created
        for link in mesh_symlinks:
            try:
                link.unlink()
            except OSError:
                pass

    return xml_content


def _extract_robot_body_and_assets(
    xml_content: str, robot_name: str
) -> tuple[str | None, list[ET.Element]]:
    """Extract robot body and mesh assets from MJCF XML.

    Wraps all worldbody contents in a single body with a freejoint for mobility.

    Returns:
        Tuple of (body_xml, list of mesh/material asset elements)
    """
    try:
        root = ET.fromstring(xml_content)
    except ET.ParseError:
        return None, []

    # Extract mesh assets
    assets: list[ET.Element] = []
    asset_section = root.find("asset")
    if asset_section is not None:
        for elem in asset_section:
            if elem.tag in ("mesh", "material", "texture"):
                # Prefix asset names with robot name
                name = elem.get("name")
                if name:
                    elem.set("name", f"{robot_name}_{xml_name(name)}")
                assets.append(elem)

    worldbody = root.find("worldbody")
    if worldbody is None:
        return None, assets

    # Create a wrapper body for the entire robot
    robot_body = ET.Element("body")
    robot_body.set("name", robot_name)

    # Add freejoint for mobility
    freejoint = ET.SubElement(robot_body, "freejoint")
    freejoint.set("name", f"{robot_name}_free")

    # Move all worldbody contents into the wrapper body
    for child in list(worldbody):
        # Prefix names and update mesh references
        _prefix_element_names(child, robot_name)
        robot_body.append(child)

    return ET.tostring(robot_body, encoding="unicode"), assets


def _prefix_element_names(elem: ET.Element, prefix: str) -> None:
    """Recursively prefix element names and update mesh references."""
    # Prefix name if present
    if elem.tag in ("joint", "geom", "body", "site"):
        name = elem.get("name")
        # Match "<prefix>_", not just "<prefix>": robot "a" must still prefix "arm_...".
        if name and not name.startswith(f"{prefix}_"):
            elem.set("name", f"{prefix}_{xml_name(name)}")

    # Update mesh/material references in geoms
    if elem.tag == "geom":
        mesh = elem.get("mesh")
        if mesh:
            elem.set("mesh", f"{prefix}_{xml_name(mesh)}")
        material = elem.get("material")
        if material:
            elem.set("material", f"{prefix}_{xml_name(material)}")

    # Recurse into children
    for child in elem:
        _prefix_element_names(child, prefix)


def _load_robot_body(
    embodiment: Embodiment,
    name: str,
    pose: Pose,
) -> tuple[str, list[ET.Element]]:
    """Load robot body from URDF/MJCF or generate placeholder.

    Returns:
        Tuple of (body_xml, list of asset elements)
    """
    model_path, model_format = _find_model_file(embodiment)

    if model_path is None:
        # Fall back to placeholder
        return placeholder_robot_body(embodiment, name, pose), []

    try:
        if model_format == "urdf":
            xml_content = _compile_urdf_to_mjcf(model_path)
        else:
            xml_content = model_path.read_text()

        body_xml, assets = _extract_robot_body_and_assets(xml_content, xml_name(name))
        if body_xml is None:
            print(f"Warning: Could not extract robot body from {model_path}, using placeholder")
            return placeholder_robot_body(embodiment, name, pose), []

        # Inject position into the body tag
        body_xml = _set_body_pose(body_xml, pose, embodiment.footprint_radius)
        return body_xml, assets

    except Exception as e:
        print(f"Warning: Failed to load {model_path}: {e}, using placeholder")
        return placeholder_robot_body(embodiment, name, pose), []


def _set_body_pose(body_xml: str, pose: Pose, footprint_radius: float) -> str:
    """Set the position and orientation of a robot body XML element."""
    try:
        root = ET.fromstring(body_xml)
    except ET.ParseError:
        return body_xml

    z = footprint_radius + 0.02
    half = pose.theta / 2.0
    qw = math.cos(half)
    qz = math.sin(half)

    root.set("pos", f"{pose.x:.6f} {pose.y:.6f} {z:.6f}")
    root.set("quat", f"{qw:.9f} 0 0 {qz:.9f}")

    return ET.tostring(root, encoding="unicode")


def placeholder_robot_body(
    embodiment: Embodiment,
    name: str,
    pose: Pose,
) -> str:
    """Return a placeholder MJCF body for one embodiment at `pose`."""
    body = xml_name(name)
    radius = max(0.01, embodiment.footprint_radius)
    z = radius + 0.02
    theta = pose.theta
    half = theta / 2.0

    qw = math.cos(half)
    qz = math.sin(half)
    lines = [
        f'<body name="{body}" pos="{pose.x:.6f} {pose.y:.6f} {z:.6f}" '
        f'quat="{qw:.9f} 0 0 {qz:.9f}">',
        f'  <freejoint name="{body}_free"/>',
        (
            f'  <geom name="{body}_base" type="sphere" size="{radius:.6f}" '
            f'mass="1.0" contype="2" conaffinity="3" rgba="0.1 0.7 0.9 0.9"/>'
        ),
    ]

    joints = (
        *embodiment.joint_map.wheel_joints,
        *embodiment.joint_map.arm_joints,
        *embodiment.joint_map.gripper_joints,
    )
    for idx, joint in enumerate(joints):
        joint_name = xml_name(joint)
        offset = 0.05 + 0.03 * idx
        lines.extend(
            [
                f'  <body name="{body}_{joint_name}" pos="0 0 {offset:.6f}">',
                (
                    f'    <joint name="{body}_{joint_name}" type="hinge" axis="0 0 1" '
                    f'range="-3.14159 3.14159" damping="0.1"/>'
                ),
                (
                    f'    <geom name="{body}_{joint_name}_geom" type="sphere" '
                    f'size="0.02" mass="0.05" contype="0" conaffinity="0"/>'
                ),
                "  </body>",
            ]
        )

    lines.append("</body>")
    return "\n".join(lines)


def build_scene_xml(
    world: GridWorld | None,
    robots: list[tuple[Embodiment, str, Pose]],
    load_models: bool = True,
) -> str:
    """Build a complete MJCF scene string for a world and set of robots.

    Args:
        world: The grid world with obstacles.
        robots: List of (embodiment, name, pose) tuples.
        load_models: If True, attempt to load URDF/MJCF models. If False, use placeholders.
    """
    world = world or GridWorld()
    w = float(world.width)
    h = float(world.height)

    # Collect asset paths for meshes
    asset_dirs: set[str] = set()
    for embodiment, _, _ in robots:
        if embodiment.urdf_path:
            asset_dirs.add(str(Path(embodiment.urdf_path).parent))
        if embodiment.mjcf_path:
            asset_dirs.add(str(Path(embodiment.mjcf_path).parent))

    # Build meshdir attribute if we have asset directories
    meshdir = ""
    if asset_dirs:
        # Use the first directory as meshdir (MuJoCo limitation: single meshdir)
        meshdir = f' meshdir="{list(asset_dirs)[0]}"'

    # Pre-load robot bodies and collect their assets
    robot_bodies: list[str] = []
    all_assets: list[ET.Element] = []
    for embodiment, name, pose in robots:
        if load_models:
            robot_body, assets = _load_robot_body(embodiment, name, pose)
            all_assets.extend(assets)
        else:
            robot_body = placeholder_robot_body(embodiment, name, pose)
        robot_bodies.append(robot_body)

    lines = [
        "<mujoco model=\"anthill_scene\">",
        f'  <compiler angle="radian" autolimits="true"{meshdir}/>',
        '  <option timestep="0.01" gravity="0 0 -9.81" integrator="Euler"/>',
        '  <visual><global azimuth="90" elevation="-45"/></visual>',
        "  <asset>",
        '    <texture name="grid" type="2d" builtin="checker" width="512" height="512" '
        'rgb1="0.9 0.9 0.9" rgb2="0.8 0.8 0.8"/>',
        '    <material name="grid_mat" texture="grid" texrepeat="8 8"/>',
    ]

    # Add robot mesh/material assets
    for asset_elem in all_assets:
        asset_str = ET.tostring(asset_elem, encoding="unicode")
        lines.append(f"    {asset_str}")

    lines.extend([
        "  </asset>",
        "  <worldbody>",
        '    <light pos="5 5 10" dir="0 0 -1" diffuse="1 1 1"/>',
        (
            f'    <geom name="floor" type="plane" size="{w / 2.0:.6f} {h / 2.0:.6f} 0.1" '
            f'pos="{w / 2.0:.6f} {h / 2.0:.6f} 0" contype="1" conaffinity="3" '
            f'material="grid_mat"/>'
        ),
    ])

    thickness = 0.1
    lines.extend(
        [
            (
                f'    <geom name="wall_west" type="box" size="{thickness / 2:.4f} {h / 2:.6f} 0.2" '
                f'pos="{-thickness / 2:.4f} {h / 2:.6f} 0.2" contype="1" conaffinity="3" '
                f'rgba="0.3 0.3 0.35 1"/>'
            ),
            (
                f'    <geom name="wall_east" type="box" size="{thickness / 2:.4f} {h / 2:.6f} 0.2" '
                f'pos="{w + thickness / 2:.4f} {h / 2:.6f} 0.2" contype="1" '
                f'conaffinity="3" rgba="0.3 0.3 0.35 1"/>'
            ),
            (
                f'    <geom name="wall_south" type="box" '
                f'size="{w / 2:.6f} {thickness / 2:.4f} 0.2" '
                f'pos="{w / 2:.6f} {-thickness / 2:.4f} 0.2" contype="1" conaffinity="3" '
                f'rgba="0.3 0.3 0.35 1"/>'
            ),
            (
                f'    <geom name="wall_north" type="box" '
                f'size="{w / 2:.6f} {thickness / 2:.4f} 0.2" '
                f'pos="{w / 2:.6f} {h + thickness / 2:.4f} 0.2" contype="1" '
                f'conaffinity="3" rgba="0.3 0.3 0.35 1"/>'
            ),
        ]
    )

    for circle in world.circles:
        name = xml_name(f"obstacle_{circle.name}")
        lines.append(
            f'    <geom name="{name}" type="cylinder" size="{circle.radius:.6f} 0.2" '
            f'pos="{circle.x:.6f} {circle.y:.6f} 0.2" contype="1" conaffinity="3" '
            f'rgba="0.25 0.28 0.32 1"/>'
        )

    for rect in world.rects:
        name = xml_name(f"obstacle_{rect.name}")
        half_x = max(1e-4, (rect.x_max - rect.x_min) / 2.0)
        half_y = max(1e-4, (rect.y_max - rect.y_min) / 2.0)
        cx = (rect.x_min + rect.x_max) / 2.0
        cy = (rect.y_min + rect.y_max) / 2.0
        lines.append(
            f'    <geom name="{name}" type="box" size="{half_x:.6f} {half_y:.6f} 0.2" '
            f'pos="{cx:.6f} {cy:.6f} 0.2" contype="1" conaffinity="3" '
            f'rgba="0.25 0.28 0.32 1"/>'
        )

    for robot_body in robot_bodies:
        # Indent the robot body
        indented = "\n".join("    " + line for line in robot_body.split("\n"))
        lines.append(indented)

    lines.extend(["  </worldbody>", "</mujoco>", ""])
    return "\n".join(lines)


def scene_summary(
    world: GridWorld | None,
    robots: list[tuple[Embodiment, str, Pose]],
) -> dict[str, Any]:
    """Return a small summary of a generated scene (useful for offline tests)."""
    xml = build_scene_xml(world, robots, load_models=False)
    return {
        "xml": xml,
        "robots": [escape(name) for _, name, _ in robots],
        "geom_count": xml.count("<geom "),
        "body_count": xml.count("<body "),
    }


__all__ = [
    "build_scene_xml",
    "placeholder_robot_body",
    "scene_summary",
    "xml_name",
]
