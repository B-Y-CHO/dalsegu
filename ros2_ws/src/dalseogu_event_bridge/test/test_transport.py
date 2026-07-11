from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import threading
from urllib.error import HTTPError

from dalseogu_event_bridge.transport import (
    build_events_url,
    describe_http_error,
    EventPayloadError,
    parse_event_payload,
    post_event,
)
import pytest


def test_parse_event_payload_accepts_object():
    assert parse_event_payload('{"id":"danger_1"}') == {'id': 'danger_1'}


@pytest.mark.parametrize('message', ['not-json', '[]', 'null', '"text"'])
def test_parse_event_payload_rejects_invalid_or_non_object_json(message):
    with pytest.raises(EventPayloadError):
        parse_event_payload(message)


def test_build_events_url_normalizes_slashes():
    assert build_events_url('http://127.0.0.1:8000/', '/events') == (
        'http://127.0.0.1:8000/events'
    )


class _Handler(BaseHTTPRequestHandler):
    response_status = 201
    received = None

    def do_POST(self):
        length = int(self.headers['Content-Length'])
        type(self).received = json.loads(self.rfile.read(length))
        body = b'{"status":"stored"}'
        self.send_response(type(self).response_status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format_string, *args):
        pass


@pytest.fixture
def http_server():
    server = HTTPServer(('127.0.0.1', 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def test_post_event_sends_json_and_accepts_created(http_server):
    url = f'http://127.0.0.1:{http_server.server_port}/events'
    result = post_event(url, {'id': 'lamp_1'}, 1.0)
    assert result.status == 201
    assert _Handler.received == {'id': 'lamp_1'}


def test_http_error_description_includes_response_body(http_server):
    _Handler.response_status = 422
    url = f'http://127.0.0.1:{http_server.server_port}/events'
    try:
        with pytest.raises(HTTPError) as caught:
            post_event(url, {'id': 'bad'}, 1.0)
        description = describe_http_error(caught.value)
        assert 'HTTP 422' in description
        assert 'stored' in description
    finally:
        _Handler.response_status = 201
