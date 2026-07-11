import math
from types import SimpleNamespace

from dalseogu_gazebo_demo.danger_zone_detector import DangerZoneDetector


def test_yaw_from_identity_quaternion():
    quaternion = SimpleNamespace(x=0.0, y=0.0, z=0.0, w=1.0)
    assert DangerZoneDetector._yaw_from_quaternion(quaternion) == 0.0


def test_yaw_from_quarter_turn_quaternion():
    quaternion = SimpleNamespace(
        x=0.0,
        y=0.0,
        z=math.sin(math.pi / 4.0),
        w=math.cos(math.pi / 4.0),
    )
    assert math.isclose(
        DangerZoneDetector._yaw_from_quaternion(quaternion), math.pi / 2.0
    )
