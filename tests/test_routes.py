import json
import logging

import pytest
from fastapi.testclient import TestClient

from app.main import app, get_session


def test_health() -> None:
    with TestClient(app) as client:
        response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_security_headers_and_custom_not_found() -> None:
    with TestClient(app) as client:
        response = client.get("/does-not-exist")

    assert response.status_code == 404
    assert "Video unavailable" in response.text
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert "media-src 'self'" in response.headers["content-security-policy"]


def test_production_error_is_generic_and_logs_structured_event(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def failed_session() -> None:
        raise RuntimeError("internal database detail")

    monkeypatch.setitem(app.dependency_overrides, get_session, failed_session)
    monkeypatch.setattr(app.state.settings, "env", "production")
    with caplog.at_level(logging.INFO, logger="uvicorn.error"), TestClient(app) as client:
        response = client.get("/v/private-code")

    assert response.status_code == 500
    assert "Something went wrong" in response.text
    assert "internal database detail" not in response.text
    assert response.headers["cache-control"] == "no-store"
    assert "content-security-policy" in response.headers
    [event] = [json.loads(record.message) for record in caplog.records if record.name == "uvicorn.error"]
    assert event["status"] == 500
    assert event["error_type"] == "RuntimeError"
    assert "private-code" not in caplog.text
    assert "internal database detail" not in caplog.text
