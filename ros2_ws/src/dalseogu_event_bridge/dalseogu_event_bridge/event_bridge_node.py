"""ROS 2 node that forwards std_msgs/String JSON events to FastAPI."""

from __future__ import annotations

from urllib.error import HTTPError, URLError

import rclpy
from rclpy.node import Node
from std_msgs.msg import String

from .transport import (
    build_events_url,
    describe_http_error,
    describe_network_error,
    EventPayloadError,
    parse_event_payload,
    post_event,
)


class EventBridgeNode(Node):
    """Subscribe to robot JSON events and POST them to FastAPI."""

    def __init__(self) -> None:
        super().__init__('event_bridge')
        self.declare_parameter('event_topic', '/robot/events')
        self.declare_parameter('server_url', 'http://127.0.0.1:8000')
        self.declare_parameter('events_path', '/events')
        self.declare_parameter('request_timeout_sec', 5.0)

        event_topic = str(self.get_parameter('event_topic').value)
        server_url = str(self.get_parameter('server_url').value)
        events_path = str(self.get_parameter('events_path').value)
        self._timeout_sec = float(
            self.get_parameter('request_timeout_sec').value
        )
        if self._timeout_sec <= 0:
            raise ValueError('request_timeout_sec must be greater than zero')
        self._events_url = build_events_url(server_url, events_path)
        self._subscription = self.create_subscription(
            String, event_topic, self._on_event, 10
        )
        self.get_logger().info(
            f'bridging {event_topic} (std_msgs/String JSON) to {self._events_url}'
        )

    def _on_event(self, message: String) -> None:
        try:
            payload = parse_event_payload(message.data)
        except EventPayloadError as error:
            self.get_logger().error(f'dropping malformed event: {error}')
            return

        event_id = str(payload.get('id', '<missing id>'))
        try:
            result = post_event(self._events_url, payload, self._timeout_sec)
        except HTTPError as error:
            self.get_logger().error(
                f'event {event_id} rejected: {describe_http_error(error)}'
            )
        except URLError as error:
            self.get_logger().error(
                f'event {event_id} failed: {describe_network_error(error)}'
            )
        except (OSError, TimeoutError) as error:
            self.get_logger().error(
                f'event {event_id} failed due to network error: {error}'
            )
        else:
            self.get_logger().info(
                f'forwarded event {event_id}: HTTP {result.status}'
            )


def main(args: list[str] | None = None) -> None:
    """Run the bridge node until shutdown."""
    rclpy.init(args=args)
    node = None
    try:
        node = EventBridgeNode()
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        if node is not None:
            node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
