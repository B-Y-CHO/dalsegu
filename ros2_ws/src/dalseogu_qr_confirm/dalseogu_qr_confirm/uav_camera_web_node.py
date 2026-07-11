from __future__ import annotations

import html
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import cv2
import rclpy
from cv_bridge import CvBridge
from rclpy.node import Node
from sensor_msgs.msg import Image


class FrameStore:
    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._jpeg: bytes | None = None
        self._updated_at = 0.0
        self._frame_count = 0
        self._last_error = ""

    def update(self, jpeg: bytes) -> None:
        with self._condition:
            self._jpeg = jpeg
            self._updated_at = time.time()
            self._frame_count += 1
            self._condition.notify_all()

    def set_error(self, message: str) -> None:
        with self._condition:
            self._last_error = message

    def wait_for_frame(self, last_count: int, timeout_sec: float) -> tuple[bytes | None, int]:
        deadline = time.time() + timeout_sec
        with self._condition:
            while self._frame_count == last_count and time.time() < deadline:
                self._condition.wait(timeout=max(0.0, deadline - time.time()))
            return self._jpeg, self._frame_count

    def snapshot(self) -> tuple[bytes | None, float, int, str]:
        with self._condition:
            return self._jpeg, self._updated_at, self._frame_count, self._last_error


def make_handler(frame_store: FrameStore, camera_topic: str) -> type[BaseHTTPRequestHandler]:
    class UavCameraHandler(BaseHTTPRequestHandler):
        server_version = "DalseoguUavCameraWeb/0.1"

        def log_message(self, format: str, *args: Any) -> None:
            return

        def do_GET(self) -> None:
            if self.path in {"/", "/index.html"}:
                self._write_index()
                return
            if self.path == "/uav/camera.mjpg":
                self._write_mjpeg()
                return
            if self.path == "/uav/snapshot.jpg":
                self._write_snapshot()
                return
            if self.path == "/status":
                self._write_status()
                return
            self.send_error(HTTPStatus.NOT_FOUND, "not found")

        def _write_index(self) -> None:
            escaped_topic = html.escape(camera_topic)
            body = f"""<!doctype html>
<html lang="ko">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Dalseogu UAV Camera</title>
  <style>
    body {{ margin: 0; font-family: system-ui, sans-serif; background: #111; color: #eee; }}
    header {{ padding: 12px 16px; background: #1f2937; }}
    main {{ padding: 16px; }}
    img {{ max-width: 100%; height: auto; border: 2px solid #374151; background: #000; }}
    code {{ color: #a7f3d0; }}
    .muted {{ color: #9ca3af; }}
  </style>
</head>
<body>
  <header>
    <div><strong>UAV Camera Stream</strong></div>
    <div class="muted">ROS2 topic: <code>{escaped_topic}</code></div>
  </header>
  <main>
    <img src="/uav/camera.mjpg" alt="UAV camera stream">
    <p class="muted">If the image is blank, check Gazebo/PX4 and the ROS2 camera topic.</p>
  </main>
</body>
</html>
"""
            encoded = body.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def _write_mjpeg(self) -> None:
            self.send_response(HTTPStatus.OK)
            self.send_header("Age", "0")
            self.send_header("Cache-Control", "no-cache, private")
            self.send_header("Pragma", "no-cache")
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.end_headers()
            last_count = -1
            try:
                while True:
                    jpeg, frame_count = frame_store.wait_for_frame(last_count, 2.0)
                    if jpeg is None:
                        continue
                    last_count = frame_count
                    self.wfile.write(b"--frame\r\n")
                    self.wfile.write(b"Content-Type: image/jpeg\r\n")
                    self.wfile.write(f"Content-Length: {len(jpeg)}\r\n\r\n".encode("ascii"))
                    self.wfile.write(jpeg)
                    self.wfile.write(b"\r\n")
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                return

        def _write_snapshot(self) -> None:
            jpeg, _, _, _ = frame_store.snapshot()
            if jpeg is None:
                self.send_error(HTTPStatus.SERVICE_UNAVAILABLE, "no camera frame yet")
                return
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(jpeg)))
            self.end_headers()
            self.wfile.write(jpeg)

        def _write_status(self) -> None:
            _, updated_at, frame_count, last_error = frame_store.snapshot()
            age = None if updated_at == 0 else round(time.time() - updated_at, 3)
            body = (
                "{"
                f'"cameraTopic":"{camera_topic}",'
                f'"frameCount":{frame_count},'
                f'"frameAgeSec":{age if age is not None else "null"},'
                f'"lastError":"{last_error}"'
                "}"
            ).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return UavCameraHandler


class UavCameraWebNode(Node):
    def __init__(self) -> None:
        super().__init__("dalseogu_uav_camera_web")
        self.declare_parameter("camera_topic", "/uav/front_camera/front_camera/image_raw")
        self.declare_parameter("host", "0.0.0.0")
        self.declare_parameter("port", 8090)
        self.declare_parameter("jpeg_quality", 80)
        self.declare_parameter("draw_qr_box", True)

        self._camera_topic = str(self.get_parameter("camera_topic").value)
        self._jpeg_quality = int(self.get_parameter("jpeg_quality").value)
        self._draw_qr_box = bool(self.get_parameter("draw_qr_box").value)
        self._bridge = CvBridge()
        self._qr_detector = cv2.QRCodeDetector()
        self._frame_store = FrameStore()
        self._server: ThreadingHTTPServer | None = None

        self.create_subscription(Image, self._camera_topic, self._on_image, 10)
        self._start_http_server()

    def _start_http_server(self) -> None:
        host = str(self.get_parameter("host").value)
        port = int(self.get_parameter("port").value)
        handler = make_handler(self._frame_store, self._camera_topic)
        self._server = ThreadingHTTPServer((host, port), handler)
        thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        thread.start()
        self.get_logger().info(
            f"UAV camera web stream listening on http://{host}:{port}/ "
            f"(stream: /uav/camera.mjpg)"
        )
        self.get_logger().info(f"Subscribing to camera topic {self._camera_topic}")

    def _on_image(self, message: Image) -> None:
        try:
            image = self._bridge.imgmsg_to_cv2(message, desired_encoding="bgr8")
            if self._draw_qr_box:
                image = self._draw_qr_detection(image)
            ok, encoded = cv2.imencode(
                ".jpg",
                image,
                [int(cv2.IMWRITE_JPEG_QUALITY), self._jpeg_quality],
            )
            if not ok:
                self._frame_store.set_error("cv2.imencode returned false")
                return
            self._frame_store.update(encoded.tobytes())
        except Exception as exc:
            self._frame_store.set_error(str(exc))
            self.get_logger().warning(f"Failed to process camera frame: {exc}")

    def _draw_qr_detection(self, image: Any) -> Any:
        raw, points, _ = self._qr_detector.detectAndDecode(image)
        if points is None:
            return image
        output = image.copy()
        pts = points.reshape(-1, 2).astype(int)
        color = (0, 255, 0) if raw else (0, 180, 255)
        for index in range(len(pts)):
            cv2.line(output, tuple(pts[index]), tuple(pts[(index + 1) % len(pts)]), color, 3)
        if raw:
            cv2.putText(
                output,
                "QR detected",
                (max(0, pts[:, 0].min()), max(25, pts[:, 1].min() - 10)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                color,
                2,
                cv2.LINE_AA,
            )
        return output

    def destroy_node(self) -> bool:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        return super().destroy_node()


def main(args: list[str] | None = None) -> None:
    rclpy.init(args=args)
    node = UavCameraWebNode()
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
