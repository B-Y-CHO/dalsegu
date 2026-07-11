"""Detect Gazebo UGV entry into a local danger zone and publish an event."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import math
import time

from gazebo_msgs.msg import ModelStates
from geometry_msgs.msg import Twist
import rclpy
from rclpy.node import Node
from std_msgs.msg import String


VALID_EVENT_TYPES = {'LAMP_FAULT', 'DANGER_EVENT'}


class DangerZoneDetector(Node):
    """Convert a Gazebo-local zone entry into a geographic danger event."""

    def __init__(self) -> None:
        super().__init__('danger_zone_detector')
        self.declare_parameter('event_topic', '/robot/events')
        self.declare_parameter('model_states_topic', '/gazebo/model_states')
        self.declare_parameter('cmd_vel_topic', '/cmd_vel')
        self.declare_parameter('model_name', 'dalseogu_ugv')
        self.declare_parameter('hazard_x', 3.0)
        self.declare_parameter('hazard_y', 0.0)
        self.declare_parameter('hazard_radius', 0.75)
        self.declare_parameter('latitude', 36.136694)
        self.declare_parameter('longitude', 128.401667)
        self.declare_parameter('event_radius_meters', 40.0)
        self.declare_parameter('event_type', 'LAMP_FAULT')
        self.declare_parameter('cooldown_sec', 30.0)
        self.declare_parameter('publish_once', True)
        self.declare_parameter('auto_drive', True)
        self.declare_parameter('linear_speed', 0.65)
        self.declare_parameter('angular_gain', 1.8)

        self._event_topic = str(self.get_parameter('event_topic').value)
        model_states_topic = str(
            self.get_parameter('model_states_topic').value
        )
        cmd_vel_topic = str(self.get_parameter('cmd_vel_topic').value)
        self._model_name = str(self.get_parameter('model_name').value)
        self._hazard_x = float(self.get_parameter('hazard_x').value)
        self._hazard_y = float(self.get_parameter('hazard_y').value)
        self._hazard_radius = float(
            self.get_parameter('hazard_radius').value
        )
        self._latitude = float(self.get_parameter('latitude').value)
        self._longitude = float(self.get_parameter('longitude').value)
        self._event_radius = float(
            self.get_parameter('event_radius_meters').value
        )
        self._event_type = str(self.get_parameter('event_type').value).upper()
        self._cooldown_sec = float(
            self.get_parameter('cooldown_sec').value
        )
        self._publish_once = bool(self.get_parameter('publish_once').value)
        self._auto_drive = bool(self.get_parameter('auto_drive').value)
        self._linear_speed = float(
            self.get_parameter('linear_speed').value
        )
        self._angular_gain = float(self.get_parameter('angular_gain').value)

        self._validate_parameters()
        self._event_publisher = self.create_publisher(
            String, self._event_topic, 10
        )
        self._cmd_publisher = self.create_publisher(Twist, cmd_vel_topic, 10)
        self._states_subscription = self.create_subscription(
            ModelStates, model_states_topic, self._on_model_states, 10
        )
        self._inside_zone = False
        self._has_published = False
        self._last_publish_monotonic = -math.inf
        self._reported_model_wait = False

        self.get_logger().info(
            f'watching Gazebo zone ({self._hazard_x:.2f}, '
            f'{self._hazard_y:.2f}), radius={self._hazard_radius:.2f} m; '
            f'event={self._event_type}, geo=({self._latitude:.6f}, '
            f'{self._longitude:.6f}), topic={self._event_topic}'
        )

    def _validate_parameters(self) -> None:
        if self._event_type not in VALID_EVENT_TYPES:
            raise ValueError(
                f'event_type must be one of {sorted(VALID_EVENT_TYPES)}'
            )
        if self._hazard_radius <= 0.0:
            raise ValueError('hazard_radius must be greater than zero')
        if self._event_radius <= 0.0:
            raise ValueError('event_radius_meters must be greater than zero')
        if self._cooldown_sec < 0.0:
            raise ValueError('cooldown_sec must not be negative')
        if not -90.0 <= self._latitude <= 90.0:
            raise ValueError('latitude is outside [-90, 90]')
        if not -180.0 <= self._longitude <= 180.0:
            raise ValueError('longitude is outside [-180, 180]')

    def _on_model_states(self, message: ModelStates) -> None:
        try:
            index = message.name.index(self._model_name)
        except ValueError:
            if not self._reported_model_wait:
                self.get_logger().info(
                    f'waiting for Gazebo model {self._model_name}'
                )
                self._reported_model_wait = True
            return

        pose = message.pose[index]
        dx = self._hazard_x - pose.position.x
        dy = self._hazard_y - pose.position.y
        distance = math.hypot(dx, dy)
        inside = distance <= self._hazard_radius

        if self._auto_drive:
            self._publish_drive_command(pose, dx, dy, inside)

        entered = inside and not self._inside_zone
        self._inside_zone = inside
        if entered:
            self._publish_event_if_allowed(pose.position.x, pose.position.y)

    def _publish_drive_command(self, pose, dx: float, dy: float, stop: bool) -> None:
        command = Twist()
        if not stop:
            yaw = self._yaw_from_quaternion(pose.orientation)
            heading = math.atan2(dy, dx)
            error = math.atan2(math.sin(heading - yaw), math.cos(heading - yaw))
            command.linear.x = self._linear_speed * max(0.2, 1.0 - abs(error))
            command.angular.z = self._angular_gain * error
        self._cmd_publisher.publish(command)

    @staticmethod
    def _yaw_from_quaternion(quaternion) -> float:
        siny_cosp = 2.0 * (
            quaternion.w * quaternion.z + quaternion.x * quaternion.y
        )
        cosy_cosp = 1.0 - 2.0 * (
            quaternion.y * quaternion.y + quaternion.z * quaternion.z
        )
        return math.atan2(siny_cosp, cosy_cosp)

    def _publish_event_if_allowed(self, gazebo_x: float, gazebo_y: float) -> None:
        now = time.monotonic()
        if self._publish_once and self._has_published:
            return
        if now - self._last_publish_monotonic < self._cooldown_sec:
            self.get_logger().info('zone entry ignored during cooldown')
            return

        timestamp = datetime.now(timezone.utc)
        identifier = (
            f'{self._event_type.lower()}_gazebo_'
            f'{int(timestamp.timestamp() * 1000)}'
        )
        if self._event_type == 'LAMP_FAULT':
            message = 'Gazebo UGV entered a faulty streetlight zone.'
            severity = 'MEDIUM'
        else:
            message = 'Gazebo UGV detected a danger event zone.'
            severity = 'HIGH'
        payload = {
            'id': identifier,
            'type': self._event_type,
            'latitude': self._latitude,
            'longitude': self._longitude,
            'radiusMeters': self._event_radius,
            'message': message,
            'source': 'GAZEBO_UGV_01',
            'severity': severity,
            'timestamp': timestamp.isoformat(),
        }
        ros_message = String()
        ros_message.data = json.dumps(payload, ensure_ascii=False)
        self._event_publisher.publish(ros_message)
        self._has_published = True
        self._last_publish_monotonic = now
        self.get_logger().info(
            f'published {self._event_type} after zone entry at Gazebo '
            f'({gazebo_x:.2f}, {gazebo_y:.2f}); event geo coordinates '
            f'are ({self._latitude:.6f}, {self._longitude:.6f})'
        )


def main(args: list[str] | None = None) -> None:
    """Run the danger-zone detector until shutdown."""
    rclpy.init(args=args)
    node = None
    try:
        node = DangerZoneDetector()
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        if node is not None:
            try:
                node.destroy_node()
            except KeyboardInterrupt:
                pass
        if rclpy.ok():
            try:
                rclpy.shutdown()
            except KeyboardInterrupt:
                pass


if __name__ == '__main__':
    main()
