"""Exercise the actual serverless entry point without cloud or provider traffic."""
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from api.index import app
from backend import config


@pytest.fixture
def client(monkeypatch):
    for key in ("VERCEL", "VERCEL_ENV", "ENABLE_LOCAL_SANDBOX",
                "FIREBASE_CREDENTIALS_JSON", "FIREBASE_SERVICE_ACCOUNT_KEY",
                "GOOGLE_APPLICATION_CREDENTIALS", "FIRESTORE_EMULATOR_HOST"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(config, "APP_ENV", "development")
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def test_routes(client, firestore_client):
    assert client.get("/api/health").json()["status"] == "ok"
    assert client.get("/health").status_code == 200
    assert client.get("/docs").status_code == 404  # React route
    assert "/api/openapi.json" in client.get("/api/docs").text
    assert "/api/ready" in client.get("/api/openapi.json").json()["paths"]
    assert client.post("/").status_code == 404
    firestore_client.collection.assert_not_called()


def test_readiness(client, monkeypatch, firestore_client):
    assert client.get("/api/ready").status_code == 503
    firestore_client.collection.assert_not_called()
    monkeypatch.setenv("FIRESTORE_EMULATOR_HOST", "localhost:8080")
    read = firestore_client.collection.return_value.document.return_value.get
    assert client.get("/api/ready").status_code == 200
    read.assert_called_once_with(timeout=2, retry=None)
    read.side_effect = RuntimeError("sensitive")
    result = client.get("/api/ready")
    assert result.status_code == 503
    assert result.json() == {"status": "not_ready"}
    assert result.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("environment", ["preview", "production"])
def test_hosted_operations_disabled(client, environment, monkeypatch, firestore_client):
    monkeypatch.setenv("ENABLE_LOCAL_SANDBOX", "1")
    monkeypatch.setenv("VERCEL_ENV", environment)
    for route in ("events", "events/seed", "simulate/pitch-scenario",
                  "simulate/customer-reply", "simulate/failure", "cases/abc/approve",
                  "cases/abc/recover", "cases/abc/reject", "webhooks/twilio-reply",
                  "webhooks/razorpay"):
        assert client.post("/api/v1/" + route, json={}).status_code == 403, route
    for route in ("cases", "cases/abc", "dashboard/summary", "metrics"):
        assert client.get("/api/v1/" + route).status_code == 403
    firestore_client.collection.assert_not_called()


def test_local_seeding_requires_opt_in_and_bounds(client, monkeypatch):
    url = "/api/v1/events/seed"
    assert client.post(url, json={}).status_code == 403
    monkeypatch.setenv("ENABLE_LOCAL_SANDBOX", "1")
    for count in (0, 251):
        assert client.post(url, json={"count": count}).status_code == 422
    with patch("backend.routers.events.ingest_event", return_value={"is_duplicate": False}) as ingest:
        result = client.post(url, json={"count": 50, "seed": 42})
        assert result.status_code == 201
        assert result.json()["records_created"] == ingest.call_count == 50


def test_provider_error_redacted(client, monkeypatch):
    monkeypatch.setenv("ENABLE_LOCAL_SANDBOX", "1")
    with patch("backend.routers.dashboard.query_collection", side_effect=RuntimeError("sensitive")):
        result = client.get("/api/v1/dashboard/summary")
        assert result.status_code == 503
        assert "sensitive" not in result.text


def test_request_logging_uses_route_template(client, caplog):
    import json
    import logging
    with caplog.at_level(logging.INFO, logger="revguard.requests"):
        response = client.get("/api/v2/cases/private-id?note=private-query",
                              headers={"X-Request-ID": "untrusted-request", "Cookie": "private-cookie"})
    records = [r for r in caplog.records if r.name == "revguard.requests"]
    assert len(records) == 1
    raw = records[0].getMessage()
    report = json.loads(raw)
    assert "private" not in raw and "untrusted" not in raw
    assert report["request_id"] == response.headers["x-request-id"]
    assert report["route"] == "/api/v2/cases/{case_id}"
    assert report["status"] == 401 and report["duration_ms"] >= 0


def test_readiness_alert_is_safe(client, monkeypatch, firestore_client, caplog):
    import logging
    monkeypatch.setenv("FIRESTORE_EMULATOR_HOST", "localhost:8080")
    firestore_client.collection.return_value.document.return_value.get.side_effect = RuntimeError("secret")
    response = client.get("/api/ready")
    assert response.status_code == 503 and response.json() == {"status": "not_ready"}
    record = next(r for r in caplog.records if r.name == "revguard.requests")
    assert record.levelno == logging.WARNING
    assert "secret" not in record.getMessage()
    assert response.headers["x-request-id"] in record.getMessage()
