"""Robot embodiment definitions for Anthill."""

from anthill.embodiments.diff_drive import make_diff_drive_robot
from anthill.embodiments.kiwi import make_kiwi_robot
from anthill.embodiments.lekiwi import make_lekiwi
from anthill.embodiments.masterpi import make_masterpi
from anthill.embodiments.mecanum import make_mecanum_robot
from anthill.embodiments.point_robot import make_point_robot

__all__ = [
    "make_diff_drive_robot",
    "make_kiwi_robot",
    "make_lekiwi",
    "make_masterpi",
    "make_mecanum_robot",
    "make_point_robot",
]
