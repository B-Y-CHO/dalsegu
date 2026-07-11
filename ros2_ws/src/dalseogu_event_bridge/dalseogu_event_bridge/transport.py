"""JSON validation and HTTP transport for the event bridge."""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


class EventPayloadError(ValueError):
    """Raised when a ROS message is not a JSON object."""


@dataclass(frozen=True)
class HttpResult:
    """Successful FastAPI response details."""

    status: int
    body: str


def parse_event_payload(raw_message: str) -> dict[str, Any]:
    """Parse a std_msgs/String payload and require a JSON object."""
    try:
        payload = json.loads(raw_message)
    except json.JSONDecodeError as error:
        raise EventPayloadError(
            f'invalid JSON at line {error.lineno}, column {error.colno}: {error.msg}'
        ) from error

    if not isinstance(payload, dict):
        raise EventPayloadError('event JSON must be an object')
    return payload


def build_events_url(server_url: str, events_path: str) -> str:
    """Join a base server URL and events path without duplicate slashes."""
    base = server_url.strip().rstrip('/')
    if not base:
        raise ValueError('server_url must not be empty')
    path = events_path.strip()
    if not path:
        raise ValueError('events_path must not be empty')
    return f"{base}/{path.lstrip('/')}"


def post_event(url: str, payload: dict[str, Any], timeout_sec: float) -> HttpResult:
    """POST an event as JSON; HTTPError and URLError remain distinguishable."""
    body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    request = Request(
        url,
        data=body,
        headers={'Content-Type': 'application/json'},
        method='POST',
    )
    with urlopen(request, timeout=timeout_sec) as response:
        response_body = response.read().decode('utf-8', errors='replace')
        return HttpResult(status=response.status, body=response_body)


def describe_http_error(error: HTTPError) -> str:
    """Return an HTTP error including FastAPI's response body when available."""
    body = error.read().decode('utf-8', errors='replace')
    suffix = f': {body}' if body else ''
    return f'FastAPI returned HTTP {error.code} {error.reason}{suffix}'


def describe_network_error(error: URLError) -> str:
    """Return a concise network failure description."""
    return f'could not reach FastAPI: {error.reason}'
