from http.client import RemoteDisconnected
from urllib.error import HTTPError

import pytest

from ci import smoke_service


def test_readiness_retries_connection_reset_and_disconnect(monkeypatch):
    events = iter([
        ConnectionResetError(104, "connection reset"),
        RemoteDisconnected("server starting"),
        HTTPError("http://test/ready", 503, "not ready", None, None),
        (200, '{"status":"not_ready"}'),
        (200, '{"status":"ready"}'),
    ])
    calls = []

    def request(base, path, *, timeout):
        calls.append((base, path, timeout))
        event = next(events)
        if isinstance(event, Exception):
            raise event
        return event

    monkeypatch.setattr(smoke_service, "request", request)
    monkeypatch.setattr(smoke_service.time, "sleep", lambda _: None)
    smoke_service.wait_for_ready("http://test", 10)
    assert len(calls) == 5
    assert all(path == "/ready" and 0 < timeout <= 5 for _, path, timeout in calls)


def test_readiness_timeout_does_not_pass(monkeypatch):
    def request(*args, **kwargs):
        raise ConnectionResetError(104, "connection reset")

    monkeypatch.setattr(smoke_service, "request", request)
    with pytest.raises(RuntimeError, match="ConnectionResetError"):
        smoke_service.wait_for_ready("http://test", 0)
