from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class EscortQrPayload:
    request_id: str | None
    user_id: str | None
    payload_type: str
    code: str | None = None


def parse_escort_qr(raw: str) -> EscortQrPayload:
    try:
        payload: dict[str, Any] = json.loads(raw)
    except json.JSONDecodeError as error:
        raise ValueError(f"QR payload is not JSON: {error}") from error

    payload_type = str(payload.get("type", ""))
    if payload_type != "UAV_ESCORT_CONFIRM":
        raise ValueError(f"unsupported QR payload type: {payload_type!r}")

    request_id = payload.get("requestId")
    code = payload.get("code")
    if request_id is not None and not isinstance(request_id, str):
        raise ValueError("QR payload requestId must be a string when present")
    if code is not None and not isinstance(code, str):
        raise ValueError("QR payload code must be a string when present")
    if not request_id and not code:
        raise ValueError("QR payload requires requestId or code")

    user_id = payload.get("userId")
    if user_id is not None and not isinstance(user_id, str):
        raise ValueError("QR payload userId must be a string when present")

    return EscortQrPayload(
        request_id=request_id,
        user_id=user_id,
        payload_type=payload_type,
        code=code,
    )


def make_escort_qr_payload(
    request_id: str | None,
    user_id: str | None,
    code: str | None = None,
) -> str:
    payload: dict[str, str] = {
        "type": "UAV_ESCORT_CONFIRM",
    }
    if request_id:
        payload["requestId"] = request_id
    if user_id:
        payload["userId"] = user_id
    if code:
        payload["code"] = code
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
