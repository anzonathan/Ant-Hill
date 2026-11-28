#!/usr/bin/env python3
"""Calibrate one MasterPi for Anthill's dead-reckoning: turn direction, distance, and spin.

    uv run python deploy/calibrate.py 192.168.149.1

Stop `anthill run` first (two programs driving one robot fight each other). Put the robot
on the floor with 60 cm clear ahead and room to spin. The script drives it open-loop
through the bridge, asks what you measured, and saves the result to calibration.json,
which `anthill run --backend real` loads automatically.

Ctrl+C at any time stops the robot.
"""

from __future__ import annotations

import argparse
import json
import math
import socket
import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from anthill.backends.real import (  # noqa: E402
    BRIDGE_MAX_V,
    DEFAULT_CALIBRATION_FILE,
    address_key,
    parse_address,
    save_calibration_entry,
)

RATE_HZ = 20
STRAIGHT_V = 0.15  # m/s
STRAIGHT_S = 3.0  # -> 45 cm commanded
TURN_TEST_W = 0.6  # rad/s for 1 s: a ~35 degree nudge
SPIN_W = 0.8  # rad/s
SPIN_S = 2 * math.pi / SPIN_W  # one full turn commanded
LOW_SUPPLY_V = 6.0  # under this (5 V USB, flat pack) cap the speed: weak motors overshoot


class Bridge:
    def __init__(self, host: str, port: int) -> None:
        self.addr = (socket.gethostbyname(host), port)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.settimeout(0.3)
        self.seq = 0
        self.last: dict = {}

    def send(self, v: float, w: float) -> None:
        self.seq += 1
        self.sock.sendto(json.dumps({"v": v, "w": w, "seq": self.seq}).encode(), self.addr)
        try:
            self.last = json.loads(self.sock.recv(4096))
        except (TimeoutError, OSError, ValueError):
            pass

    def drive(self, v: float, w: float, seconds: float) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.send(v, w)
            time.sleep(1 / RATE_HZ)
        self.stop()

    def stop(self) -> None:
        for _ in range(5):
            self.send(0.0, 0.0)
            time.sleep(0.05)


def ask_float(prompt: str) -> float:
    while True:
        raw = input(prompt).strip().replace(",", ".")
        try:
            return float(raw)
        except ValueError:
            print("  please type a number")


def ready(prompt: str) -> None:
    input(f"\n{prompt}\nPress Enter to go (Ctrl+C to quit)... ")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("robot", help="bridge address, host or host:port")
    parser.add_argument("--file", default=DEFAULT_CALIBRATION_FILE)
    args = parser.parse_args()

    host, port = parse_address(args.robot)
    bridge = Bridge(host, port)
    bridge.stop()
    if not bridge.last:
        print(f"No reply from the bridge at {host}:{port}. Is masterpi_server.py running?")
        return 1
    supply = float(bridge.last.get("battery", 0) or 0)
    print(f"Bridge OK at {host}:{port}: supply {supply:.2f} V, sonar {bridge.last.get('range')} m")
    if supply < LOW_SUPPLY_V:
        print(f"Supply is under {LOW_SUPPLY_V} V (5 V USB or a flat pack): the result is only")
        print("valid on this supply. Recalibrate once the robot runs on its battery.")

    try:
        # 1. Turn direction
        ready("STEP 1/3 - turn direction: the robot will turn briefly LEFT (counter-clockwise).")
        bridge.drive(0.0, TURN_TEST_W, 1.0)
        answer = ""
        while answer not in ("l", "r", "n"):
            answer = input("Seen from above, which way did it turn? [l]eft / [r]ight / [n]one: ")
            answer = answer.strip().lower()[:1]
        if answer == "n":
            print("It did not turn: the motors may lack power. Check the supply and try again.")
            return 1
        turn_sign = 1 if answer == "l" else -1
        if turn_sign < 0:
            print("Turns are reversed on this robot; Anthill will flip them (turn_sign -1).")

        # 2. Straight line
        commanded_cm = STRAIGHT_V * STRAIGHT_S * 100
        ready(
            f"STEP 2/3 - straight line: mark the spot under the robot's centre. It will drive\n"
            f"forward {commanded_cm:.0f} cm at {STRAIGHT_V} m/s."
        )
        bridge.drive(STRAIGHT_V, 0.0, STRAIGHT_S)
        moved_cm = ask_float("How far did its centre move forward, in cm? ")
        side_cm = ask_float(
            "How far did it end up to the side (cm, + left / - right, 0 if straight)? "
        )
        linear_scale = max(0.05, moved_cm / commanded_cm)

        # 3. Spin
        ready(
            "STEP 3/3 - spin: note which way the robot faces (line it up with a wall or tape).\n"
            "It will spin one full turn LEFT in place."
        )
        bridge.drive(0.0, SPIN_W * turn_sign, SPIN_S)
        turned_deg = ask_float(
            "How many degrees did it actually turn? (360 = exactly once round, 270 = three quarters,\n"
            "400 = a bit more than once) "
        )
        angular_scale = max(0.05, turned_deg / 360.0)
    except KeyboardInterrupt:
        print("\nStopped.")
        return 130
    finally:
        bridge.stop()

    max_speed = 0.2 if supply < LOW_SUPPLY_V else BRIDGE_MAX_V
    entry = {
        "linear_scale": round(linear_scale, 3),
        "angular_scale": round(angular_scale, 3),
        "max_speed": max_speed,
        "turn_sign": turn_sign,
        "note": (
            f"{date.today().isoformat()}: supply {supply:.1f} V; drove {moved_cm:g} of "
            f"{commanded_cm:.0f} cm, {side_cm:+g} cm sideways; spun {turned_deg:g} of 360 deg"
        ),
    }
    try:
        save_calibration_entry(args.file, args.robot, entry)
    except ValueError as exc:
        print(
            f"\nNot saved: {exc}\nA scale that far from 1 usually means a typo (cm vs m?). Run it again."
        )
        return 1
    print(f"\nSaved {address_key(args.robot)} to {args.file}:")
    print(json.dumps(entry, indent=2))
    if abs(side_cm) > 0.1 * max(moved_cm, 1):
        print(
            f"\nIt drifted {side_cm:+g} cm sideways over {moved_cm:g} cm: one side's motors are "
            "weaker. Expect the planner to correct with small turns."
        )
    print("\n`anthill run --backend real ...` picks this up automatically.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
