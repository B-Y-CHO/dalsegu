"""Detect camera-visible streetlight faults with YOLO and publish events."""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Mapping

from cv_bridge import CvBridge

import rclpy
from rclpy.node import Node

from sensor_msgs.msg import Image

from std_msgs.msg import String


VALID_EVENT_TYPES = {'LAMP_FAULT', 'DANGER_EVENT'}


def normalize_model_names(names) -> dict[int, str]:
    """Return a stable int-to-name mapping from Ultralytics model.names."""
    if isinstance(names, Mapping):
        return {int(key): str(value) for key, value in names.items()}
    return {index: str(value) for index, value in enumerate(names)}


def parse_target_class_ids(
    target_classes: str,
    names: Mapping[int, str],
) -> set[int]:
    """Resolve comma-separated class names or numeric IDs into class IDs."""
    resolved: set[int] = set()
    name_to_id = {name: class_id for class_id, name in names.items()}
    tokens = [token.strip() for token in target_classes.split(',')]
    for token in tokens:
        if not token:
            continue
        if token.isdigit():
            class_id = int(token)
            if class_id not in names:
                raise ValueError(f'unknown target class id: {class_id}')
            resolved.add(class_id)
            continue
        if token not in name_to_id:
            available = ', '.join(
                f'{idx}:{name}' for idx, name in names.items()
            )
            raise ValueError(
                f'unknown target class name: {token}; '
                f'available classes: {available}'
            )
        resolved.add(name_to_id[token])
    if not resolved:
        raise ValueError(
            'target_classes must contain at least one class name or id'
        )
    return resolved


class YoloEventDetector(Node):
    """Run YOLO on ROS camera images and publish Dalseogu event JSON."""

    def __init__(self) -> None:
        """Initialize parameters, model, subscriptions, and publishers."""
        super().__init__('yolo_event_detector')
        self.declare_parameter(
            'model_path',
            '/home/cho/Desktop/dalseogu/models/streetlight_best.pt',
        )
        self.declare_parameter('image_topic', '/camera/front/image_raw')
        self.declare_parameter('event_topic', '/robot/events')
        self.declare_parameter('target_classes', 'broken_streetlight')
        self.declare_parameter('confidence_threshold', 0.35)
        self.declare_parameter('confirm_frames', 2)
        self.declare_parameter('max_inference_hz', 2.0)
        self.declare_parameter('event_type', 'LAMP_FAULT')
        self.declare_parameter('latitude', 36.136694)
        self.declare_parameter('longitude', 128.401667)
        self.declare_parameter('event_radius_meters', 40.0)
        self.declare_parameter('source', 'GAZEBO_UGV_YOLO')
        self.declare_parameter('severity', 'MEDIUM')
        self.declare_parameter('cooldown_sec', 30.0)
        self.declare_parameter('publish_once', True)

        model_path = Path(
            str(self.get_parameter('model_path').value)
        ).expanduser()
        image_topic = str(self.get_parameter('image_topic').value)
        self._event_topic = str(self.get_parameter('event_topic').value)
        target_classes = str(self.get_parameter('target_classes').value)
        self._confidence_threshold = float(
            self.get_parameter('confidence_threshold').value
        )
        self._confirm_frames = int(self.get_parameter('confirm_frames').value)
        self._max_inference_hz = float(
            self.get_parameter('max_inference_hz').value
        )
        self._event_type = str(self.get_parameter('event_type').value).upper()
        self._latitude = float(self.get_parameter('latitude').value)
        self._longitude = float(self.get_parameter('longitude').value)
        self._event_radius_meters = float(
            self.get_parameter('event_radius_meters').value
        )
        self._source = str(self.get_parameter('source').value)
        self._severity = str(self.get_parameter('severity').value).upper()
        self._cooldown_sec = float(self.get_parameter('cooldown_sec').value)
        self._publish_once = bool(self.get_parameter('publish_once').value)

        self._validate_parameters(model_path)

        try:
            from ultralytics import YOLO
        except ImportError as exc:
            raise RuntimeError(
                'ultralytics is required to run dalseogu_yolo_detector'
            ) from exc

        self.get_logger().info(f'loading YOLO model: {model_path}')
        self._model = YOLO(str(model_path))
        self._names = normalize_model_names(self._model.names)
        self._target_class_ids = parse_target_class_ids(
            target_classes, self._names
        )
        target_label = ', '.join(
            self._names[class_id]
            for class_id in sorted(self._target_class_ids)
        )

        self._bridge = CvBridge()
        self._publisher = self.create_publisher(String, self._event_topic, 10)
        self._subscription = self.create_subscription(
            Image, image_topic, self._on_image, 10
        )
        self._positive_frames = 0
        self._has_published = False
        self._last_publish_ns = -math.inf
        self._last_inference_ns = -math.inf
        self._last_status_ns = -math.inf

        self.get_logger().info(
            f'watching {image_topic}; target={target_label}; '
            f'conf>={self._confidence_threshold:.2f}; '
            f'confirm_frames={self._confirm_frames}; '
            f'publishing {self._event_type} to {self._event_topic}'
        )

    def _validate_parameters(self, model_path: Path) -> None:
        if not model_path.is_file():
            raise ValueError(f'model_path does not exist: {model_path}')
        if self._event_type not in VALID_EVENT_TYPES:
            raise ValueError(
                f'event_type must be one of {sorted(VALID_EVENT_TYPES)}'
            )
        if (
            self._confidence_threshold < 0.0
            or self._confidence_threshold > 1.0
        ):
            raise ValueError('confidence_threshold must be within [0.0, 1.0]')
        if self._confirm_frames < 1:
            raise ValueError('confirm_frames must be at least 1')
        if self._max_inference_hz < 0.0:
            raise ValueError('max_inference_hz must not be negative')
        if self._event_radius_meters <= 0.0:
            raise ValueError('event_radius_meters must be greater than zero')
        if self._cooldown_sec < 0.0:
            raise ValueError('cooldown_sec must not be negative')
        if not -90.0 <= self._latitude <= 90.0:
            raise ValueError('latitude is outside [-90, 90]')
        if not -180.0 <= self._longitude <= 180.0:
            raise ValueError('longitude is outside [-180, 180]')

    def _on_image(self, message: Image) -> None:
        now_ns = self.get_clock().now().nanoseconds
        if self._should_skip_inference(now_ns):
            return
        self._last_inference_ns = now_ns

        try:
            frame = self._bridge.imgmsg_to_cv2(
                message,
                desired_encoding='bgr8',
            )
        except Exception as exc:  # noqa: BLE001 - log and keep node alive
            self.get_logger().error(f'failed to convert image: {exc}')
            return

        detection = self._detect_target(frame)
        if detection is None:
            self._positive_frames = 0
            self._log_idle_status(now_ns)
            return

        self._positive_frames += 1
        class_id, confidence = detection
        class_name = self._names[class_id]
        self.get_logger().info(
            f'detected {class_name} conf={confidence:.2f} '
            f'({self._positive_frames}/{self._confirm_frames})'
        )
        if self._positive_frames >= self._confirm_frames:
            self._publish_event_if_allowed(class_name, confidence, now_ns)

    def _should_skip_inference(self, now_ns: int) -> bool:
        if self._max_inference_hz == 0.0:
            return False
        interval_ns = int(1_000_000_000 / self._max_inference_hz)
        return now_ns - self._last_inference_ns < interval_ns

    def _detect_target(self, frame) -> tuple[int, float] | None:
        results = self._model.predict(
            source=frame,
            conf=self._confidence_threshold,
            verbose=False,
        )
        best: tuple[int, float] | None = None
        best_confidence = -1.0
        for result in results:
            for box in result.boxes:
                class_id = int(box.cls[0])
                confidence = float(box.conf[0])
                if class_id not in self._target_class_ids:
                    continue
                if confidence > best_confidence:
                    best = (class_id, confidence)
                    best_confidence = confidence
        return best

    def _publish_event_if_allowed(
        self, class_name: str, confidence: float, now_ns: int
    ) -> None:
        if self._publish_once and self._has_published:
            return
        elapsed_sec = (now_ns - self._last_publish_ns) / 1_000_000_000
        if elapsed_sec < self._cooldown_sec:
            return

        timestamp = datetime.now(timezone.utc)
        identifier = (
            f'{self._event_type.lower()}_yolo_'
            f'{int(timestamp.timestamp() * 1000)}'
        )
        message = (
            f'YOLO detected {class_name} from Gazebo UGV camera '
            f'(confidence {confidence:.2f}).'
        )
        payload = {
            'id': identifier,
            'type': self._event_type,
            'latitude': self._latitude,
            'longitude': self._longitude,
            'radiusMeters': self._event_radius_meters,
            'message': message,
            'source': self._source,
            'severity': self._severity,
            'timestamp': timestamp.isoformat(),
        }
        ros_message = String()
        ros_message.data = json.dumps(payload, ensure_ascii=False)
        self._publisher.publish(ros_message)
        self._has_published = True
        self._last_publish_ns = now_ns
        self.get_logger().info(
            f'published {self._event_type} for {class_name}; '
            f'geo=({self._latitude:.6f}, {self._longitude:.6f})'
        )

    def _log_idle_status(self, now_ns: int) -> None:
        if now_ns - self._last_status_ns < 5_000_000_000:
            return
        self._last_status_ns = now_ns
        self.get_logger().info('no target detection in current camera frame')


def main(args: list[str] | None = None) -> None:
    """Run the YOLO event detector until shutdown."""
    rclpy.init(args=args)
    node = None
    try:
        node = YoloEventDetector()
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
