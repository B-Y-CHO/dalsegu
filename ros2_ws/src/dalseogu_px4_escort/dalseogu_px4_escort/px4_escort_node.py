from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass
from typing import Any
from urllib import error, request

import rclpy
from pymavlink import mavutil
from rclpy.node import Node
from std_msgs.msg import String


@dataclass(frozen=True)
class EscortGoal:
    request_id: str
    user_id: str | None
    latitude: float
    longitude: float
    altitude_m: float


def parse_escort_goal(raw: str, default_altitude_m: float) -> EscortGoal:
    try:
        payload: dict[str, Any] = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ValueError(f"invalid JSON: {error}") from error

    try:
        latitude = float(payload["latitude"])
        longitude = float(payload["longitude"])
    except KeyError as error:
        raise ValueError(f"missing required field: {error.args[0]}") from error
    except (TypeError, ValueError) as error:
        raise ValueError("latitude and longitude must be numbers") from error

    if not -90.0 <= latitude <= 90.0:
        raise ValueError("latitude must be between -90 and 90")
    if not -180.0 <= longitude <= 180.0:
        raise ValueError("longitude must be between -180 and 180")

    altitude_m = float(payload.get("altitudeMeters", default_altitude_m))
    if altitude_m <= 0:
        raise ValueError("altitudeMeters must be greater than zero")

    return EscortGoal(
        request_id=str(payload.get("requestId", "escort_unknown")),
        user_id=payload.get("userId"),
        latitude=latitude,
        longitude=longitude,
        altitude_m=altitude_m,
    )


class FastApiRobotStateReporter:
    def __init__(
        self,
        server_url: str,
        robot_id: str,
        timeout_sec: float,
        logger: Any,
    ) -> None:
        self._server_url = server_url.rstrip("/")
        self._robot_id = robot_id
        self._timeout_sec = timeout_sec
        self._logger = logger

    def post(self, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        http_request = request.Request(
            f"{self._server_url}/robots/{self._robot_id}/state",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with request.urlopen(http_request, timeout=self._timeout_sec) as response:
                if response.status >= 300:
                    self._logger.warning(
                        "FastAPI robot state update returned "
                        f"HTTP {response.status}"
                    )
        except error.URLError as exc:
            self._logger.warning(f"FastAPI robot state update failed: {exc}")


class Px4MavlinkEscort:
    def __init__(
        self,
        mavlink_url: str,
        connection_timeout_sec: float,
        command_timeout_sec: float,
        offboard_duration_sec: float,
        offboard_rate_hz: float,
        state_reporter: FastApiRobotStateReporter,
        robot_id: str,
        state_update_interval_sec: float,
        logger: Any,
    ) -> None:
        self._mavlink_url = mavlink_url
        self._connection_timeout_sec = connection_timeout_sec
        self._command_timeout_sec = command_timeout_sec
        self._offboard_duration_sec = offboard_duration_sec
        self._offboard_rate_hz = offboard_rate_hz
        self._state_reporter = state_reporter
        self._robot_id = robot_id
        self._state_update_interval_sec = state_update_interval_sec
        self._logger = logger
        self._master: Any | None = None
        self._latest_latitude: float | None = None
        self._latest_longitude: float | None = None
        self._latest_altitude_m: float | None = None
        self._latest_heading_deg: float | None = None
        self._latest_battery: int | None = None
        self._last_state_update_monotonic = 0.0
        self._active_goal: EscortGoal | None = None
        self._last_goal: EscortGoal | None = None
        self._current_status = "READY"

    def dispatch(self, goal: EscortGoal, takeoff_first: bool) -> None:
        master = self._connect()
        target_system = master.target_system
        target_component = master.target_component
        self._active_goal = goal
        self._last_goal = goal
        self._current_status = "DISPATCHING"
        self._report_state("DISPATCHING", force=True)
        self._logger.info(
            "Dispatching UAV to "
            f"lat={goal.latitude:.7f}, lon={goal.longitude:.7f}, "
            f"alt={goal.altitude_m:.1f}m"
        )

        try:
            self._arm(master, target_system, target_component)
            if takeoff_first:
                try:
                    self._takeoff(
                        master,
                        target_system,
                        target_component,
                        goal.altitude_m,
                    )
                except RuntimeError as error:
                    self._logger.warning(f"Takeoff command did not complete: {error}")
                time.sleep(5.0)
            try:
                self._reposition(master, target_system, target_component, goal)
            except RuntimeError as error:
                self._logger.warning(
                    "MAV_CMD_DO_REPOSITION failed; "
                    f"falling back to OFFBOARD setpoints: {error}"
                )
                self._offboard_goto(master, target_system, target_component, goal)
            self._current_status = "ARRIVED"
            self._report_state("ARRIVED", force=True)
        except Exception:
            self._current_status = "ERROR"
            self._report_state("ERROR", force=True)
            raise
        finally:
            self._active_goal = None

    def poll_state(self) -> None:
        master = self._connect()
        self._drain_telemetry(master)
        self._report_state(self._current_status, force=False)

    def _connect(self) -> Any:
        if self._master is not None:
            return self._master

        self._logger.info(f"Connecting MAVLink: {self._mavlink_url}")
        master = mavutil.mavlink_connection(
            self._mavlink_url,
            source_system=245,
            source_component=190,
            autoreconnect=True,
        )
        deadline = time.monotonic() + self._connection_timeout_sec
        heartbeat = None
        while time.monotonic() < deadline:
            candidate = master.wait_heartbeat(timeout=1.0)
            if candidate is None:
                continue
            source_system = int(candidate.get_srcSystem())
            autopilot = int(getattr(candidate, "autopilot", -1))
            if (
                source_system > 0
                and autopilot == mavutil.mavlink.MAV_AUTOPILOT_PX4
            ):
                heartbeat = candidate
                master.target_system = source_system
                master.target_component = int(candidate.get_srcComponent())
                break
            self._logger.debug(
                "Ignoring non-PX4 heartbeat "
                f"system={source_system}, autopilot={autopilot}"
            )
        if heartbeat is None:
            raise RuntimeError(
                f"no PX4 MAVLink heartbeat within {self._connection_timeout_sec}s"
            )
        self._logger.info(
            "MAVLink heartbeat received "
            f"system={master.target_system}, component={master.target_component}"
        )
        self._master = master
        return master

    def _drain_telemetry(self, master: Any) -> None:
        for _ in range(50):
            message = master.recv_match(blocking=False)
            if message is None:
                return
            message_type = message.get_type()
            if message_type == "GLOBAL_POSITION_INT":
                lat = int(getattr(message, "lat", 0))
                lon = int(getattr(message, "lon", 0))
                if lat != 0 or lon != 0:
                    self._latest_latitude = lat / 1e7
                    self._latest_longitude = lon / 1e7
                self._latest_altitude_m = (
                    float(getattr(message, "relative_alt", 0)) / 1000.0
                )
                heading = int(getattr(message, "hdg", 65535))
                self._latest_heading_deg = (
                    None if heading == 65535 else heading / 100.0
                )
            elif message_type == "SYS_STATUS":
                battery = int(getattr(message, "battery_remaining", -1))
                if 0 <= battery <= 100:
                    self._latest_battery = battery

    def _report_state(self, status: str, force: bool) -> None:
        now = time.monotonic()
        if (
            not force
            and now - self._last_state_update_monotonic
            < self._state_update_interval_sec
        ):
            return
        goal = self._active_goal
        if goal is None and status != "READY":
            goal = self._last_goal
        payload: dict[str, Any] = {
            "status": status,
            "source": "PX4_SITL",
        }
        if self._latest_battery is not None:
            payload["battery"] = self._latest_battery
        if self._latest_latitude is not None:
            payload["latitude"] = self._latest_latitude
        if self._latest_longitude is not None:
            payload["longitude"] = self._latest_longitude
        if self._latest_altitude_m is not None:
            payload["altitudeMeters"] = self._latest_altitude_m
        if self._latest_heading_deg is not None:
            payload["headingDegrees"] = self._latest_heading_deg
        if goal is not None:
            payload["requestId"] = goal.request_id
            payload["userId"] = goal.user_id
        self._state_reporter.post(payload)
        self._last_state_update_monotonic = now

    def _arm(self, master: Any, target_system: int, target_component: int) -> None:
        self._logger.info("Sending MAV_CMD_COMPONENT_ARM_DISARM")
        master.mav.command_long_send(
            target_system,
            target_component,
            mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM,
            0,
            1,
            0,
            0,
            0,
            0,
            0,
            0,
        )
        self._wait_ack(master, mavutil.mavlink.MAV_CMD_COMPONENT_ARM_DISARM)

    def _takeoff(
        self,
        master: Any,
        target_system: int,
        target_component: int,
        altitude_m: float,
    ) -> None:
        self._logger.info(f"Sending MAV_CMD_NAV_TAKEOFF altitude={altitude_m:.1f}m")
        master.mav.command_long_send(
            target_system,
            target_component,
            mavutil.mavlink.MAV_CMD_NAV_TAKEOFF,
            0,
            0,
            0,
            0,
            math.nan,
            0,
            0,
            altitude_m,
        )
        self._wait_ack(master, mavutil.mavlink.MAV_CMD_NAV_TAKEOFF)

    def _reposition(
        self,
        master: Any,
        target_system: int,
        target_component: int,
        goal: EscortGoal,
    ) -> None:
        self._logger.info("Sending MAV_CMD_DO_REPOSITION")
        master.mav.command_long_send(
            target_system,
            target_component,
            mavutil.mavlink.MAV_CMD_DO_REPOSITION,
            0,
            -1,
            0,
            0,
            math.nan,
            goal.latitude,
            goal.longitude,
            goal.altitude_m,
        )
        self._wait_ack(master, mavutil.mavlink.MAV_CMD_DO_REPOSITION)

    def _offboard_goto(
        self,
        master: Any,
        target_system: int,
        target_component: int,
        goal: EscortGoal,
    ) -> None:
        self._logger.info(
            "Starting OFFBOARD global position setpoints for "
            f"{self._offboard_duration_sec:.1f}s"
        )
        warmup_end = time.monotonic() + 2.0
        while time.monotonic() < warmup_end:
            self._send_global_position_setpoint(
                master,
                target_system,
                target_component,
                goal,
            )
            self._drain_telemetry(master)
            self._report_state("DISPATCHING", force=False)
            time.sleep(1.0 / self._offboard_rate_hz)

        self._set_mode(master, "OFFBOARD")
        self._arm(master, target_system, target_component)

        end_time = time.monotonic() + self._offboard_duration_sec
        while time.monotonic() < end_time:
            self._send_global_position_setpoint(
                master,
                target_system,
                target_component,
                goal,
            )
            self._drain_telemetry(master)
            self._report_state("DISPATCHING", force=False)
            time.sleep(1.0 / self._offboard_rate_hz)
        self._logger.info("OFFBOARD escort setpoint stream finished")

    def _send_global_position_setpoint(
        self,
        master: Any,
        target_system: int,
        target_component: int,
        goal: EscortGoal,
    ) -> None:
        position_only_type_mask = 0b110111111000
        master.mav.set_position_target_global_int_send(
            int(time.time() * 1000) & 0xFFFFFFFF,
            target_system,
            target_component,
            mavutil.mavlink.MAV_FRAME_GLOBAL_RELATIVE_ALT_INT,
            position_only_type_mask,
            int(goal.latitude * 1e7),
            int(goal.longitude * 1e7),
            goal.altitude_m,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
        )

    def _set_mode(self, master: Any, mode_name: str) -> None:
        mode_mapping = mavutil.px4_map
        if mode_name not in mode_mapping:
            raise RuntimeError(f"PX4 mode {mode_name} is not available")
        base_mode, main_mode, sub_mode = mode_mapping[mode_name]
        self._logger.info(f"Setting PX4 mode: {mode_name}")
        master.mav.command_long_send(
            master.target_system,
            master.target_component,
            mavutil.mavlink.MAV_CMD_DO_SET_MODE,
            0,
            base_mode,
            main_mode,
            sub_mode,
            0,
            0,
            0,
            0,
        )
        self._wait_ack(master, mavutil.mavlink.MAV_CMD_DO_SET_MODE)

    def _wait_ack(self, master: Any, command: int) -> None:
        deadline = time.monotonic() + self._command_timeout_sec
        while time.monotonic() < deadline:
            ack = master.recv_match(type="COMMAND_ACK", blocking=True, timeout=1.0)
            if ack is None or int(ack.command) != int(command):
                continue
            result = int(ack.result)
            if result in {
                mavutil.mavlink.MAV_RESULT_ACCEPTED,
                mavutil.mavlink.MAV_RESULT_IN_PROGRESS,
            }:
                self._logger.info(f"Command {command} accepted result={result}")
                return
            raise RuntimeError(f"command {command} rejected result={result}")
        raise RuntimeError(f"command {command} ack timeout")


class Px4EscortNode(Node):
    def __init__(self) -> None:
        super().__init__("dalseogu_px4_escort")
        self.declare_parameter("escort_topic", "/uav/escort/request")
        self.declare_parameter("mavlink_url", "udpin:127.0.0.1:14540")
        self.declare_parameter("default_altitude_m", 15.0)
        self.declare_parameter("connection_timeout_sec", 15.0)
        self.declare_parameter("command_timeout_sec", 10.0)
        self.declare_parameter("offboard_duration_sec", 180.0)
        self.declare_parameter("offboard_rate_hz", 5.0)
        self.declare_parameter("takeoff_first", True)
        self.declare_parameter("fastapi_url", "http://127.0.0.1:8000")
        self.declare_parameter("robot_id", "UAV_01")
        self.declare_parameter("state_update_interval_sec", 1.0)
        self.declare_parameter("state_update_timeout_sec", 1.0)

        self._default_altitude_m = float(
            self.get_parameter("default_altitude_m").value
        )
        self._takeoff_first = bool(self.get_parameter("takeoff_first").value)
        robot_id = str(self.get_parameter("robot_id").value)
        state_reporter = FastApiRobotStateReporter(
            server_url=str(self.get_parameter("fastapi_url").value),
            robot_id=robot_id,
            timeout_sec=float(self.get_parameter("state_update_timeout_sec").value),
            logger=self.get_logger(),
        )
        self._controller = Px4MavlinkEscort(
            mavlink_url=str(self.get_parameter("mavlink_url").value),
            connection_timeout_sec=float(
                self.get_parameter("connection_timeout_sec").value
            ),
            command_timeout_sec=float(
                self.get_parameter("command_timeout_sec").value
            ),
            offboard_duration_sec=float(
                self.get_parameter("offboard_duration_sec").value
            ),
            offboard_rate_hz=float(self.get_parameter("offboard_rate_hz").value),
            state_reporter=state_reporter,
            robot_id=robot_id,
            state_update_interval_sec=float(
                self.get_parameter("state_update_interval_sec").value
            ),
            logger=self.get_logger(),
        )
        topic = str(self.get_parameter("escort_topic").value)
        self.create_subscription(String, topic, self._on_message, 10)
        self.create_timer(1.0, self._poll_state)
        self.get_logger().info(f"Listening for UAV escort requests on {topic}")

    def _poll_state(self) -> None:
        try:
            self._controller.poll_state()
        except Exception as error:
            self.get_logger().debug(f"PX4 state polling skipped: {error}")

    def _on_message(self, message: String) -> None:
        try:
            goal = parse_escort_goal(message.data, self._default_altitude_m)
        except ValueError as error:
            self.get_logger().error(f"Dropping escort request: {error}")
            return

        self.get_logger().info(
            f"Received escort request {goal.request_id}: "
            f"{goal.latitude:.7f}, {goal.longitude:.7f}"
        )
        try:
            self._controller.dispatch(goal, self._takeoff_first)
        except Exception as error:
            self.get_logger().error(f"PX4 escort dispatch failed: {error}")


def main(args: list[str] | None = None) -> None:
    rclpy.init(args=args)
    node = Px4EscortNode()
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
