from __future__ import annotations

import json
import time
from typing import Any
from urllib import error, request

import cv2
import rclpy
from cv_bridge import CvBridge
from rclpy.node import Node
from sensor_msgs.msg import Image

from dalseogu_qr_confirm.qr_payload import EscortQrPayload, parse_escort_qr


class FastApiEscortConfirmer:
    def __init__(
        self,
        fastapi_url: str,
        robot_id: str,
        timeout_sec: float,
        logger: Any,
    ) -> None:
        self._fastapi_url = fastapi_url.rstrip("/")
        self._robot_id = robot_id
        self._timeout_sec = timeout_sec
        self._logger = logger

    def confirm(self, payload: EscortQrPayload) -> dict[str, Any]:
        if not payload.request_id:
            return {"ok": False, "error": "missing request_id for FastAPI confirm"}
        body = json.dumps(
            {
                "userId": payload.user_id,
                "robotId": self._robot_id,
                "source": "QR_DETECTOR",
                "confidence": 1.0,
                "message": "UAV가 QR로 사용자를 확인했습니다.",
            },
            ensure_ascii=False,
        ).encode("utf-8")
        http_request = request.Request(
            f"{self._fastapi_url}/escort/{payload.request_id}/confirm",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with request.urlopen(http_request, timeout=self._timeout_sec) as response:
                response_body = response.read().decode("utf-8")
                return {
                    "ok": 200 <= response.status < 300,
                    "status": response.status,
                    "body": response_body,
                }
        except error.URLError as exc:
            self._logger.warning(f"FastAPI escort confirm failed: {exc}")
            return {"ok": False, "error": str(exc)}


class QrConfirmNode(Node):
    def __init__(self) -> None:
        super().__init__("dalseogu_qr_confirm")
        self.declare_parameter("image_path", "")
        self.declare_parameter("camera_topic", "/camera/image_raw")
        self.declare_parameter("fastapi_url", "http://127.0.0.1:8000")
        self.declare_parameter("robot_id", "UAV_01")
        self.declare_parameter("expected_request_id", "")
        self.declare_parameter("expected_user_id", "")
        self.declare_parameter("once", True)
        self.declare_parameter("confirm_cooldown_sec", 5.0)
        self.declare_parameter("http_timeout_sec", 2.0)
        self.declare_parameter("debug_image_path", "")

        self._detector = cv2.QRCodeDetector()
        self._bridge = CvBridge()
        self._confirmed_keys: set[tuple[str, str | None]] = set()
        self._last_confirm_monotonic = 0.0
        self._once = bool(self.get_parameter("once").value)
        self._expected_request_id = str(
            self.get_parameter("expected_request_id").value
        )
        self._expected_user_id = str(self.get_parameter("expected_user_id").value)
        self._confirm_cooldown_sec = float(
            self.get_parameter("confirm_cooldown_sec").value
        )
        self._debug_image_path = str(self.get_parameter("debug_image_path").value)
        self._image_processed = False
        self._image_timer = None
        self._confirmer = FastApiEscortConfirmer(
            fastapi_url=str(self.get_parameter("fastapi_url").value),
            robot_id=str(self.get_parameter("robot_id").value),
            timeout_sec=float(self.get_parameter("http_timeout_sec").value),
            logger=self.get_logger(),
        )

        image_path = str(self.get_parameter("image_path").value)
        if image_path:
            self.get_logger().info(f"Running QR confirm in image mode: {image_path}")
            self._image_timer = self.create_timer(
                0.5,
                lambda: self._process_image_file_once(image_path),
            )
        else:
            topic = str(self.get_parameter("camera_topic").value)
            self.create_subscription(Image, topic, self._on_image, 10)
            self.get_logger().info(f"Listening for QR image frames on {topic}")

    def _process_image_file_once(self, image_path: str) -> None:
        if self._image_processed:
            return
        self._image_processed = True
        if self._image_timer is not None:
            self._image_timer.cancel()
        image = cv2.imread(image_path, cv2.IMREAD_COLOR)
        if image is None:
            self.get_logger().error(f"Failed to read QR image: {image_path}")
            if self._once:
                rclpy.shutdown()
            return
        self._detect_and_confirm(image)
        if self._once:
            self.get_logger().info("Image mode QR confirm complete")
            rclpy.shutdown()

    def _on_image(self, message: Image) -> None:
        try:
            image = self._bridge.imgmsg_to_cv2(message, desired_encoding="bgr8")
        except Exception as exc:
            self.get_logger().warning(f"Failed to convert image: {exc}")
            return
        self._detect_and_confirm(image)

    def _detect_and_confirm(self, image: Any) -> None:
        raw, points, _ = self._detector.detectAndDecode(image)
        if not raw:
            self.get_logger().debug("No QR detected")
            return
        if self._debug_image_path and points is not None:
            debug = image.copy()
            pts = points.reshape(-1, 2).astype(int)
            for index in range(len(pts)):
                cv2.line(
                    debug,
                    tuple(pts[index]),
                    tuple(pts[(index + 1) % len(pts)]),
                    (0, 255, 0),
                    3,
                )
            cv2.imwrite(self._debug_image_path, debug)

        try:
            payload = parse_escort_qr(raw)
        except ValueError as exc:
            self.get_logger().warning(f"Ignoring QR: {exc}")
            return

        if payload.request_id is None and self._expected_request_id:
            payload = EscortQrPayload(
                request_id=self._expected_request_id,
                user_id=payload.user_id or self._expected_user_id or None,
                payload_type=payload.payload_type,
                code=payload.code,
            )

        if self._expected_request_id and payload.request_id != self._expected_request_id:
            self.get_logger().warning(
                "Ignoring QR with unexpected requestId: "
                f"{payload.request_id} != {self._expected_request_id}"
            )
            return
        if self._expected_user_id and payload.user_id != self._expected_user_id:
            self.get_logger().warning(
                "Ignoring QR with unexpected userId: "
                f"{payload.user_id} != {self._expected_user_id}"
            )
            return

        key = (payload.request_id, payload.user_id)
        now = time.monotonic()
        if key in self._confirmed_keys:
            return
        if now - self._last_confirm_monotonic < self._confirm_cooldown_sec:
            return

        self.get_logger().info(
            f"QR confirmed requestId={payload.request_id}, userId={payload.user_id}"
        )
        result = self._confirmer.confirm(payload)
        if result.get("ok"):
            self.get_logger().info(f"FastAPI confirm accepted: {result.get('body')}")
            self._confirmed_keys.add(key)
            self._last_confirm_monotonic = now
        else:
            self.get_logger().warning(f"FastAPI confirm rejected/failed: {result}")


def main(args: list[str] | None = None) -> None:
    rclpy.init(args=args)
    node = QrConfirmNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
