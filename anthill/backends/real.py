"""Hardware backend: drive physical robots through the MasterPi UDP bridge.

Each robot runs `deploy/masterpi/masterpi_server.py`, which listens on UDP port 9100 for
JSON `{"v": m/s, "w": rad/s, "seq": n}`, drives the chassis, and replies with
`{"range": m, "battery": V, "seq": n, ...}` (ultrasonic range and battery voltage). The
bridge stops the wheels by itself when no command arrives for 0.5 s.

Localization is dead-reckoning: the pose is integrated from the velocity this backend
last *sent* over wall-clock time, starting from the pose given to `spawn` (so place each
robot where Anthill says it starts). It drifts; `linear_scale` / `angular_scale` correct
for a robot that drives faster or slower than commanded. A camera tracker can later
replace `_integrate` without touching anything else.

The bridge drives forward speed and turn rate only (no sideways motion), so robots are
treated as differential drive; `vy` in a `BodyCommand` is ignored.

`get_observation` ray-casts against the known map (like sim2d) and folds the real
ultrasonic range into the forward-facing rays, so obstacles not on the map still show up
ahead of the robot. When the sonar reads closer than `stop_distance`, forward motion is
cut (turning and reversing stay allowed).
"""

from __future__ import annotations

import json
import math
import socket
import time
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np

from anthill.backends.sim2d import Sim2DBackend
from anthill.core.embodiment import DriveType, Embodiment
from anthill.core.types import AntState, BodyCommand, Collision, Observation, Pose

DEFAULT_PORT = 9100
# The bridge clamps to 0.35 m/s and 1.2 rad/s; stay a little under that.
BRIDGE_MAX_V = 0.30
BRIDGE_MAX_W = 1.0
# A reply older than this means the robot is not answering.
LINK_TIMEOUT_S = 1.0


def parse_address(spec: str, default_port: int = DEFAULT_PORT) -> tuple[str, int]:
    """'192.168.149.1' or '192.168.149.1:9100' -> (host, port)."""
    host, sep, port = spec.strip().rpartition(":")
    if not sep:
        return spec.strip(), default_port
    if not host:
        raise ValueError(f"bad robot address '{spec}'")
    try:
        return host, int(port)
    except ValueError as exc:
        raise ValueError(f"bad port in robot address '{spec}'") from exc


@dataclass(frozen=True)
class Calibration:
    """How one robot really moves, measured with `deploy/calibrate.py`.

    linear_scale / angular_scale: real speed / commanded speed (odometry correction).
    max_speed: forward speed cap (m/s), e.g. lower on a weak power supply.
    turn_sign: -1 when a positive (left) turn command makes the robot turn right.
    """

    linear_scale: float = 1.0
    angular_scale: float = 1.0
    max_speed: float = BRIDGE_MAX_V
    turn_sign: int = 1

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Calibration:
        cal = cls(
            linear_scale=float(data.get("linear_scale", 1.0)),
            angular_scale=float(data.get("angular_scale", 1.0)),
            max_speed=float(data.get("max_speed", BRIDGE_MAX_V)),
            turn_sign=-1 if float(data.get("turn_sign", 1)) < 0 else 1,
        )
        if not (0.05 <= cal.linear_scale <= 5 and 0.05 <= cal.angular_scale <= 5):
            raise ValueError(f"calibration scales out of range: {data}")
        if not 0.02 <= cal.max_speed <= BRIDGE_MAX_V:
            raise ValueError(f"max_speed must be in [0.02, {BRIDGE_MAX_V}] m/s: {data}")
        return cal


def address_key(spec: str) -> str:
    """Canonical calibration key for a robot address: 'host:port'."""
    host, port = parse_address(spec)
    return f"{host}:{port}"


DEFAULT_CALIBRATION_FILE = "calibration.json"


def load_calibration_file(path: str | Path) -> dict[str, dict[str, Any]]:
    """`{"host:port": {...Calibration fields, "note": ...}}`; {} when the file is missing."""
    p = Path(path)
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text())
    except ValueError as exc:
        raise ValueError(f"cannot read calibration file {p}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"calibration file {p} must hold an object keyed by robot address")
    out: dict[str, dict[str, Any]] = {}
    for key, entry in data.items():
        Calibration.from_dict(entry)  # validate now, not mid-run
        out[address_key(key)] = dict(entry)
    return out


def save_calibration_entry(path: str | Path, robot: str, entry: dict[str, Any]) -> None:
    """Write (or replace) one robot's calibration, keeping the others."""
    Calibration.from_dict(entry)
    p = Path(path)
    data = json.loads(p.read_text()) if p.is_file() else {}
    data = {address_key(k): v for k, v in data.items()}
    data[address_key(robot)] = entry
    p.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


@dataclass
class RobotLink:
    """One physical robot: where it is, what it was last told, what it last said."""

    name: str
    address: tuple[str, int]
    embodiment: Embodiment
    x: float
    y: float
    theta: float
    v: float = 0.0  # last sent forward speed (m/s)
    w: float = 0.0  # last sent turn rate (rad/s, CCW positive)
    seq: int = 0
    last_reply_t: float = float("-inf")
    sonar_range: float | None = None
    battery_v: float | None = None
    reply: dict[str, Any] = field(default_factory=dict)
    cal: Calibration = field(default_factory=Calibration)

    @property
    def connected(self) -> bool:
        return time.monotonic() - self.last_reply_t < LINK_TIMEOUT_S


class RealBackend:
    """Physical robots over UDP, with dead-reckoned poses and map-based range scans.

    Args:
        robots: bridge addresses ('host' or 'host:port'), assigned to robots in spawn order.
        calibration: per-robot `Calibration` (or its dict), keyed by address; robots
            without an entry get `Calibration(linear_scale, angular_scale)`.
        linear_scale, angular_scale: default odometry calibration (real / commanded speed).
        stop_distance: sonar range (m) under which forward motion is cut; 0 disables it.
    """

    def __init__(
        self,
        robots: list[str] | None = None,
        calibration: Mapping[str, Calibration | Mapping[str, Any]] | None = None,
        linear_scale: float = 1.0,
        angular_scale: float = 1.0,
        stop_distance: float = 0.12,
        num_rays: int = 16,
        max_range: float = 6.0,
    ) -> None:
        self.addresses = [parse_address(r) for r in (robots or [])]
        self.default_cal = Calibration(float(linear_scale), float(angular_scale))
        self.calibration = {
            address_key(k): v if isinstance(v, Calibration) else Calibration.from_dict(dict(v))
            for k, v in (calibration or {}).items()
        }
        self.stop_distance = float(stop_distance)
        self.links: dict[str, RobotLink] = {}
        self._by_addr: dict[tuple[str, int], str] = {}
        self._sock: socket.socket | None = None
        self._last_t: float | None = None
        # Ray casting only: robots are mirrored into a sim2d world, never stepped there.
        self._rays = Sim2DBackend(num_rays=num_rays, max_range=max_range, collision_mode="none")

    # A live robot cannot be copied or rewound; session keyframes share the one link.
    def __deepcopy__(self, memo: dict[int, Any]) -> RealBackend:
        return self

    # -- Backend protocol -----------------------------------------------------
    def reset(self, world: Any, seed: int | None = None) -> None:
        self._stop_all()
        self.links.clear()
        self._by_addr.clear()
        self._rays.reset(world, seed=seed)
        if self._sock is None:
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._sock.setblocking(False)
        self._last_t = None

    def spawn(self, embodiment: Embodiment, name: str, pose: Pose) -> None:
        if name in self.links:
            raise ValueError(f"robot '{name}' is already spawned")
        idx = len(self.links)
        if idx >= len(self.addresses):
            raise ValueError(
                f"no address for robot #{idx + 1}: pass one --robot HOST per physical robot"
            )
        given = self.addresses[idx]
        addr = self._resolve(given)
        if addr in self._by_addr:
            raise ValueError(f"two robots share the address {addr[0]}:{addr[1]}")
        cal = self.calibration.get(f"{given[0]}:{given[1]}") or self.calibration.get(
            f"{addr[0]}:{addr[1]}", self.default_cal
        )
        self.links[name] = RobotLink(name, addr, embodiment, pose.x, pose.y, pose.theta, cal=cal)
        self._by_addr[addr] = name
        self._rays.spawn(embodiment, name, pose)

    def step(self, commands: dict[str, BodyCommand], dt: float) -> None:
        """Integrate the previous command over the real elapsed time, then send the new one.

        `dt` is ignored: the robots move in wall-clock time whatever the loop's pacing.
        """
        now = time.monotonic()
        elapsed = 0.0 if self._last_t is None else min(now - self._last_t, 0.5)
        self._last_t = now
        self._drain_replies()
        for link in self.links.values():
            self._integrate(link, elapsed)
            cmd = commands.get(link.name, BodyCommand())
            emb = link.embodiment
            v = _clip(cmd.vx, min(emb.max_linear_speed, link.cal.max_speed))
            w = _clip(cmd.wz, min(emb.max_angular_speed, BRIDGE_MAX_W))
            near = link.sonar_range
            if self.stop_distance > 0 and near is not None and 0 < near < self.stop_distance:
                v = min(v, 0.0)  # obstacle right ahead: no forward motion
            self._send(link, v, w)
        self._mirror_poses()

    def get_state(self, name: str) -> AntState:
        link = self._link(name)
        c, s = math.cos(link.theta), math.sin(link.theta)
        return AntState(
            name=name,
            pose=Pose(link.x, link.y, link.theta),
            # world-frame velocity, as sim2d reports it
            vx=link.v * link.cal.linear_scale * c,
            vy=link.v * link.cal.linear_scale * s,
            wz=link.w * link.cal.angular_scale,
        )

    def get_observation(self, name: str) -> Observation:
        link = self._link(name)
        obs = self._rays.get_observation(name)
        near = link.sonar_range
        if near is not None and 0 < near < obs.max_range:
            # The HC-SR04-style sonar sees roughly +-15 degrees ahead.
            ahead = np.abs((obs.ray_angles + math.pi) % (2 * math.pi) - math.pi) <= math.radians(15)
            ranges = obs.ranges.copy()
            ranges[ahead] = np.minimum(ranges[ahead], near)
            obs = Observation(ranges, obs.ray_angles, obs.max_range, obs.image)
        return obs

    def check_collisions(self) -> list[Collision]:
        # No contact sensing on the MasterPi; the sonar cut-off in `step` guards the front.
        return []

    def render(self) -> None:
        """No-op: the web app shows the dead-reckoned poses."""

    def close(self) -> None:
        self._stop_all()
        if self._sock is not None:
            self._sock.close()
            self._sock = None

    # -- status -----------------------------------------------------------------
    def status(self) -> dict[str, dict[str, Any]]:
        """Per-robot link health for the UI or logs."""
        return {
            n: {
                "address": f"{lk.address[0]}:{lk.address[1]}",
                "connected": lk.connected,
                "battery_v": lk.battery_v,
                "sonar_m": lk.sonar_range,
                "calibration": asdict(lk.cal),
            }
            for n, lk in self.links.items()
        }

    def set_pose(self, name: str, pose: Pose) -> None:
        """Re-anchor dead-reckoning, e.g. after placing a robot by hand."""
        link = self._link(name)
        link.x, link.y, link.theta = pose.x, pose.y, pose.theta
        self._mirror_poses()

    # -- internals ----------------------------------------------------------------
    def _link(self, name: str) -> RobotLink:
        try:
            return self.links[name]
        except KeyError as exc:
            raise KeyError(f"unknown robot '{name}' in RealBackend") from exc

    @staticmethod
    def _resolve(addr: tuple[str, int]) -> tuple[str, int]:
        # Replies come from the numeric IP; resolve hostnames once so they match.
        try:
            return socket.gethostbyname(addr[0]), addr[1]
        except OSError as exc:
            raise ValueError(f"cannot resolve robot host '{addr[0]}': {exc}") from exc

    def _integrate(self, link: RobotLink, elapsed: float) -> None:
        if elapsed <= 0.0:
            return
        v = link.v * link.cal.linear_scale
        w = link.w * link.cal.angular_scale
        # Exact arc integration (midpoint heading) for constant v, w over `elapsed`.
        mid = link.theta + 0.5 * w * elapsed
        link.x += v * math.cos(mid) * elapsed
        link.y += v * math.sin(mid) * elapsed
        link.theta = math.atan2(
            math.sin(link.theta + w * elapsed), math.cos(link.theta + w * elapsed)
        )

    def _send(self, link: RobotLink, v: float, w: float) -> None:
        link.v, link.w = v, w
        link.seq += 1
        if self._sock is None:
            return
        # `w` stays the intended turn (CCW +); turn_sign fixes a robot wired the other way.
        sent_w = w * link.cal.turn_sign
        msg = json.dumps({"v": round(v, 4), "w": round(sent_w, 4), "seq": link.seq}).encode()
        try:
            self._sock.sendto(msg, link.address)
        except OSError:
            pass  # network hiccup: the bridge watchdog stops the robot

    def _drain_replies(self) -> None:
        if self._sock is None:
            return
        while True:
            try:
                data, addr = self._sock.recvfrom(4096)
            except (BlockingIOError, InterruptedError):
                return
            except OSError:
                return  # e.g. ICMP port unreachable surfaced as ConnectionRefusedError
            name = self._by_addr.get(addr)
            if name is None:
                continue
            try:
                reply = json.loads(data.decode())
            except (ValueError, UnicodeDecodeError):
                continue
            link = self.links[name]
            link.reply = reply
            link.last_reply_t = time.monotonic()
            rng = reply.get("range")
            link.sonar_range = float(rng) if isinstance(rng, (int, float)) and rng > 0 else None
            bat = reply.get("battery")
            link.battery_v = float(bat) if isinstance(bat, (int, float)) and bat > 0 else None

    def _mirror_poses(self) -> None:
        for name, link in self.links.items():
            idx = self._rays._name_to_idx[name]
            self._rays._poses[idx] = (link.x, link.y, link.theta)

    def _stop_all(self) -> None:
        if self._sock is None:
            return
        for _ in range(3):  # UDP may drop one; the watchdog is the backstop
            for link in self.links.values():
                self._send(link, 0.0, 0.0)


def probe_robots(
    robots: list[str], skip: Mapping[str, Mapping[str, Any]] | None = None, timeout: float = 1.2
) -> list[dict[str, Any]]:
    """Check each bridge answers, sending only a zero-velocity command (the wheels never move).

    `skip` maps "host:port" to the live link status of robots the current session already
    drives; they are reported from that status rather than sent a stop that would halt them.
    Returns one `{address, ok, battery_v, sonar_m, live, error}` per robot, in order.
    """
    skip = skip or {}
    results: dict[str, dict[str, Any]] = {}
    targets: dict[tuple[str, int], str] = {}
    for spec in robots:
        key = address_key(spec)
        result: dict[str, Any] = {
            "address": key,
            "ok": False,
            "battery_v": None,
            "sonar_m": None,
            "live": False,
            "error": None,
        }
        results[key] = result
        if key in skip:
            link = skip[key]
            result.update(
                ok=bool(link.get("connected")),
                live=True,
                battery_v=link.get("battery_v"),
                sonar_m=link.get("sonar_m"),
                error=None if link.get("connected") else "in this session, but not answering",
            )
            continue
        try:
            host, port = parse_address(spec)
            targets[(socket.gethostbyname(host), port)] = key
        except (ValueError, OSError) as exc:
            result["error"] = f"cannot resolve: {exc}"
    if targets:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.1)
        msg = json.dumps({"v": 0, "w": 0, "seq": 1}).encode()
        pending = set(targets)
        deadline = time.monotonic() + timeout
        next_send = 0.0
        try:
            while pending and time.monotonic() < deadline:
                if time.monotonic() >= next_send:  # UDP may drop: resend every 0.3 s
                    for addr in pending:
                        try:
                            sock.sendto(msg, addr)
                        except OSError as exc:
                            results[targets[addr]]["error"] = str(exc)
                    next_send = time.monotonic() + 0.3
                try:
                    data, addr = sock.recvfrom(4096)
                    reply = json.loads(data.decode())
                except (TimeoutError, BlockingIOError):
                    continue
                except (OSError, ValueError, UnicodeDecodeError):
                    continue  # ICMP unreachable or garbage: keep waiting for the others
                if addr not in pending:
                    continue
                pending.discard(addr)
                bat, rng = reply.get("battery"), reply.get("range")
                results[targets[addr]].update(
                    ok=True,
                    error=None,
                    battery_v=float(bat) if isinstance(bat, (int, float)) and bat > 0 else None,
                    sonar_m=float(rng) if isinstance(rng, (int, float)) and rng > 0 else None,
                )
        finally:
            sock.close()
        for addr in pending:
            results[targets[addr]]["error"] = results[targets[addr]]["error"] or (
                f"no reply on UDP {addr[1]}: is the robot on and the bridge running?"
            )
    return [results[address_key(spec)] for spec in robots]


START_MARGIN = 0.10  # m of clearance between a robot's footprint and the map edge / its neighbour


def real_embodiment(model_id: str) -> Embodiment:
    """The embodiment a real robot is driven as: its profile, as diff drive at bridge speeds.

    `masterpi` (and the CLI default `point`) use the MasterPi geometry without needing its
    URDF; other ids go through the robot registry.
    """
    from anthill.embodiments import make_masterpi
    from anthill.robots import make_embodiment

    base = make_masterpi() if model_id in ("masterpi", "point") else make_embodiment(model_id)
    return replace(
        base,
        drive=DriveType.DIFF,
        max_linear_speed=min(base.max_linear_speed, BRIDGE_MAX_V),
        max_angular_speed=min(base.max_angular_speed, BRIDGE_MAX_W),
    )


def real_start_poses(n: int, footprint: float, resolution: float = 0.05) -> list[Pose]:
    """Where to place the robots by hand: a column in the bottom-left corner, facing +x.

    Robot 0 sits at least `footprint + START_MARGIN` from both edges; the others follow
    along +y, at least `2 * footprint + START_MARGIN` apart. Each coordinate is snapped up
    to a grid-cell centre so the planner sees the start cell as free (MasterPi on 5 cm
    cells: (0.275, 0.275), (0.275, 0.625), ...).
    """

    def cell_centre_at_least(d: float) -> float:
        k = math.ceil(d / resolution - 0.5 - 1e-9)
        return round((k + 0.5) * resolution, 6)

    edge = footprint + START_MARGIN
    gap = 2 * footprint + START_MARGIN
    x = cell_centre_at_least(edge)
    return [Pose(x, cell_centre_at_least(edge + i * gap), 0.0) for i in range(n)]


def _clip(value: float, limit: float) -> float:
    return max(-limit, min(limit, float(value)))
