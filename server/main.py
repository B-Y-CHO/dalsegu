from __future__ import annotations

import json
import os
import subprocess
from datetime import datetime, timezone
from enum import Enum
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field


class DangerZoneType(str, Enum):
    LAMP_FAULT = "LAMP_FAULT"
    DANGER_EVENT = "DANGER_EVENT"
    CCTV_BLIND_SPOT = "CCTV_BLIND_SPOT"
    PATROL_WARNING = "PATROL_WARNING"


class Severity(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class DangerZone(BaseModel):
    id: str
    type: DangerZoneType = DangerZoneType.DANGER_EVENT
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    radiusMeters: float = Field(gt=0)
    message: str
    source: str = "SIMULATION"
    severity: Severity = Severity.MEDIUM
    timestamp: str | None = None


class EscortRequest(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    requestId: str | None = None
    userId: str | None = None


class RobotStateUpdate(BaseModel):
    status: str | None = None
    battery: int | None = Field(default=None, ge=0, le=100)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    altitudeMeters: float | None = None
    headingDegrees: float | None = None
    source: str = "PX4_SITL"
    requestId: str | None = None
    userId: str | None = None
    updatedAt: str | None = None


class EscortConfirmRequest(BaseModel):
    requestId: str | None = None
    userId: str | None = None
    robotId: str = "UAV_01"
    source: str = "QR_DETECTOR"
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    message: str | None = None


app = FastAPI(title="Dalseo AI Robot Event Mock", version="1.0.0")
danger_zones: dict[str, DangerZone] = {}
connections: set[WebSocket] = set()
escort_requests: dict[str, dict[str, Any]] = {}
robot_states: dict[str, dict[str, Any]] = {
    "UGV_01": {"id": "UGV_01", "type": "UGV", "status": "PATROLLING", "battery": 82},
    "UAV_01": {"id": "UAV_01", "type": "UAV", "status": "READY", "battery": 91},
}

ESCORT_TOPIC = os.getenv("DALSEOGU_ESCORT_TOPIC", "/uav/escort/request")
ROS2_SETUP = os.getenv("DALSEOGU_ROS2_SETUP", "/opt/ros/humble/setup.bash")
ROS2_WS_SETUP = os.getenv(
    "DALSEOGU_ROS2_WS_SETUP",
    "/home/cho/Desktop/dalseogu/ros2_ws/install/setup.bash",
)
ESCORT_DISPATCH_ENABLED = (
    os.getenv("DALSEOGU_ESCORT_DISPATCH_ENABLED", "1").lower()
    not in {"0", "false", "no"}
)
ESCORT_DISPATCH_TIMEOUT_SEC = float(
    os.getenv("DALSEOGU_ESCORT_DISPATCH_TIMEOUT_SEC", "15.0")
)
ESCORT_TARGET_ALTITUDE_M = float(
    os.getenv("DALSEOGU_ESCORT_TARGET_ALTITUDE_M", "15.0")
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def publish_escort_request(request_id: str, request: EscortRequest) -> dict[str, Any]:
    payload = {
        "requestId": request_id,
        "userId": request.userId,
        "robotId": "UAV_01",
        "latitude": request.latitude,
        "longitude": request.longitude,
        "altitudeMeters": ESCORT_TARGET_ALTITUDE_M,
        "requestedAt": utc_now(),
    }
    ros_message = json.dumps(
        {"data": json.dumps(payload, ensure_ascii=False)},
        ensure_ascii=False,
    )
    script = "\n".join(
        [
            "set -e",
            'source "$DALSEOGU_ROS2_SETUP"',
            'if [ -f "$DALSEOGU_ROS2_WS_SETUP" ]; then',
            '  source "$DALSEOGU_ROS2_WS_SETUP"',
            "fi",
            (
                'ros2 topic pub --once "$DALSEOGU_ESCORT_TOPIC" '
                'std_msgs/msg/String "$DALSEOGU_ROS_MESSAGE"'
            ),
        ]
    )
    env = os.environ.copy()
    env.update(
        {
            "DALSEOGU_ROS2_SETUP": ROS2_SETUP,
            "DALSEOGU_ROS2_WS_SETUP": ROS2_WS_SETUP,
            "DALSEOGU_ESCORT_TOPIC": ESCORT_TOPIC,
            "DALSEOGU_ROS_MESSAGE": ros_message,
        }
    )
    try:
        result = subprocess.run(
            ["bash", "-lc", script],
            env=env,
            text=True,
            capture_output=True,
            timeout=ESCORT_DISPATCH_TIMEOUT_SEC,
            check=False,
        )
    except Exception as error:
        return {
            "ok": False,
            "error": str(error),
            "payload": payload,
        }
    return {
        "ok": result.returncode == 0,
        "returnCode": result.returncode,
        "stdout": result.stdout[-1000:],
        "stderr": result.stderr[-1000:],
        "payload": payload,
    }


async def broadcast(message: dict[str, Any]) -> None:
    disconnected: list[WebSocket] = []
    for socket in connections:
        try:
            await socket.send_json(message)
        except Exception:
            disconnected.append(socket)
    for socket in disconnected:
        connections.discard(socket)


@app.get("/")
async def root() -> dict[str, Any]:
    return {"status": "ok", "service": "dalseo-ai-robot-event-mock"}


@app.get("/danger-zones", response_model=list[DangerZone])
async def get_danger_zones() -> list[DangerZone]:
    return list(danger_zones.values())


@app.post("/events", response_model=DangerZone, status_code=201)
async def create_event(event: DangerZone) -> DangerZone:
    stored = event.model_copy(update={"timestamp": event.timestamp or utc_now()})
    danger_zones[stored.id] = stored
    await broadcast({"type": "danger_zone_created", "payload": stored.model_dump()})
    return stored


@app.post("/escort/request")
async def request_escort(request: EscortRequest) -> dict[str, Any]:
    request_id = request.requestId or f"escort_{uuid4().hex[:8]}"
    requested_at = utc_now()
    escort_requests[request_id] = {
        "requestId": request_id,
        "userId": request.userId,
        "robotId": "UAV_01",
        "status": "RECEIVED",
        "target": request.model_dump(),
        "requestedAt": requested_at,
    }
    dispatch: dict[str, Any] = {"ok": False, "disabled": True}
    if ESCORT_DISPATCH_ENABLED:
        dispatch = publish_escort_request(request_id, request)

    status = "DISPATCHING" if dispatch.get("ok") else "DISPATCH_PENDING"
    message = (
        "UAV 동행 요청 완료"
        if dispatch.get("ok")
        else "UAV 동행 요청 접수 완료 · PX4 bridge 대기 중"
    )
    escort_requests[request_id]["status"] = status
    robot_states["UAV_01"].update(
        {
            "status": status,
            "requestId": request_id,
            "userId": request.userId,
            "targetLatitude": request.latitude,
            "targetLongitude": request.longitude,
            "updatedAt": utc_now(),
        }
    )
    return {
        "requestId": request_id,
        "userId": request.userId,
        "status": status,
        "robotId": "UAV_01",
        "message": message,
        "target": request.model_dump(),
        "requestedAt": requested_at,
        "dispatch": dispatch,
    }


@app.post("/robots/{robot_id}/state")
async def update_robot_state(
    robot_id: str,
    state: RobotStateUpdate,
) -> dict[str, Any]:
    robot_type = "UAV" if robot_id.upper().startswith("UAV") else "UGV"
    current = robot_states.get(
        robot_id,
        {"id": robot_id, "type": robot_type, "status": "UNKNOWN"},
    )
    state_payload = state.model_dump(exclude_none=True)
    if (
        current.get("escortStatus") == "CONFIRMED"
        and state_payload.get("requestId")
        and state_payload.get("requestId") != current.get("requestId")
    ):
        state_payload.pop("requestId", None)
        state_payload.pop("userId", None)
    updated = {
        **current,
        **state_payload,
        "id": robot_id,
        "type": current.get("type", robot_type),
        "updatedAt": state.updatedAt or utc_now(),
    }
    if updated.get("status") == "READY" and "requestId" not in state_payload:
        if current.get("escortStatus") == "CONFIRMED":
            updated["requestId"] = current.get("requestId")
            updated["userId"] = current.get("userId")
            updated["escortStatus"] = current.get("escortStatus")
        else:
            for field_name in (
                "requestId",
                "userId",
                "targetLatitude",
                "targetLongitude",
                "escortStatus",
            ):
                updated.pop(field_name, None)
    request_id = updated.get("requestId")
    if request_id and request_id in escort_requests:
        request_status = escort_requests[request_id].get("status")
        if request_status in {"CONFIRMED", "ESCORTING"}:
            updated["escortStatus"] = request_status
    robot_states[robot_id] = updated

    if request_id and request_id in escort_requests:
        request_state = escort_requests[request_id]
        if request_state.get("status") in {"CONFIRMED", "ESCORTING"}:
            request_state["robotStatus"] = updated.get("status")
        else:
            request_state["status"] = updated.get("status")
        request_state["robotState"] = updated
        request_state["updatedAt"] = updated["updatedAt"]

    await broadcast({"type": "robot_state_updated", "payload": updated})
    return updated


async def confirm_escort_by_request_id(
    request_id: str,
    confirmation: EscortConfirmRequest,
) -> dict[str, Any]:
    confirmed_at = utc_now()
    existing_request = escort_requests.get(request_id)
    expected_user_id = (
        existing_request.get("userId") if existing_request is not None else None
    )
    user_matches = (
        expected_user_id is None
        or confirmation.userId is None
        or confirmation.userId == expected_user_id
    )
    status = "CONFIRMED" if user_matches else "CONFIRM_REJECTED"
    message = (
        confirmation.message
        or (
            "UAV가 사용자를 확인했습니다."
            if user_matches
            else "UAV 사용자 확인 정보가 현재 요청과 일치하지 않습니다."
        )
    )
    payload = {
        "requestId": request_id,
        "userId": confirmation.userId,
        "expectedUserId": expected_user_id,
        "robotId": confirmation.robotId,
        "status": status,
        "source": confirmation.source,
        "confidence": confirmation.confidence,
        "message": message,
        "confirmedAt": confirmed_at,
        "matched": user_matches,
    }

    if existing_request is None:
        escort_requests[request_id] = {
            "requestId": request_id,
            "userId": confirmation.userId,
            "robotId": confirmation.robotId,
            "status": status,
            "confirmedAt": confirmed_at,
        }
    else:
        existing_request.update(
            {
                "status": status,
                "confirmedAt": confirmed_at,
                "confirmation": payload,
            }
        )

    robot_states.setdefault(
        confirmation.robotId,
        {"id": confirmation.robotId, "type": "UAV", "status": "UNKNOWN"},
    ).update(
        {
            "status": "ESCORTING" if user_matches else "CONFIRM_REJECTED",
            "escortStatus": "CONFIRMED" if user_matches else "CONFIRM_REJECTED",
            "requestId": request_id,
            "userId": confirmation.userId,
            "updatedAt": confirmed_at,
        }
    )

    event_type = "escort_confirmed" if user_matches else "escort_confirm_rejected"
    await broadcast({"type": event_type, "payload": payload})
    return payload


@app.post("/escort/{request_id}/confirm")
async def confirm_escort(
    request_id: str,
    confirmation: EscortConfirmRequest,
) -> dict[str, Any]:
    return await confirm_escort_by_request_id(request_id, confirmation)


@app.post("/escort/confirm")
async def confirm_escort_compat(confirmation: EscortConfirmRequest) -> dict[str, Any]:
    if not confirmation.requestId:
        return {
            "status": "CONFIRM_REJECTED",
            "matched": False,
            "message": "requestId is required",
        }
    return await confirm_escort_by_request_id(confirmation.requestId, confirmation)


@app.get("/robots")
async def get_robots() -> list[dict[str, Any]]:
    return list(robot_states.values())


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    await websocket.accept()
    connections.add(websocket)
    await websocket.send_json({"type": "connected", "message": "event stream connected"})
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        connections.discard(websocket)
    except Exception:
        connections.discard(websocket)
