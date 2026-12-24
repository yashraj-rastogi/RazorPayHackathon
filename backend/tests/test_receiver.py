import os
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from backend.receiver import app
from backend.tests.test_razorpay_test import ENV, URL, delivery


@pytest.fixture
def receiver():
    env = dict(ENV, FIREBASE_CREDENTIALS_JSON="fixture")
    del env["VERCEL_ENV"]
    with patch.dict(os.environ, env, clear=True), TestClient(app) as client:
        yield client


def test_isolated_routes(receiver):
    assert {r.path for r in app.routes} == {URL, "/health"}
    assert receiver.get("/health").json() == {"status": "configured"}
    for path in ("/", "/docs", "/openapi.json", "/api/v2/me", "/api/v1/cases", "/merchant"):
        assert receiver.get(path).status_code == 404
    assert receiver.get(URL).status_code == 405


@pytest.mark.parametrize("name", ["FIREBASE_CREDENTIALS_JSON", "RG_TEST_ACCOUNT_ID", "RG_TEST_KEY_ID",
                                  "RG_TEST_KEY_SECRET", "RG_TEST_WEBHOOK_SECRET", "RG_TEST_WORKSPACE"])
def test_receiver_requires_explicit_config(receiver, monkeypatch, name):
    monkeypatch.delenv(name)
    assert receiver.get("/health").status_code == 503
    assert receiver.post(URL).status_code == 503


def test_untrusted_input_cannot_reach_store(receiver, firestore_client):
    raw, headers = delivery("pending", "test1")
    assert receiver.post(URL, content=raw).status_code == 403
    assert receiver.post(URL, content=raw+b" ", headers=headers).status_code == 403
    assert receiver.post(URL, content=b"x"*262145).status_code == 400
    raw, headers = delivery("pending", "test2", account_id="acc_Unknown")
    assert receiver.post(URL, content=raw, headers=headers).status_code == 403
    firestore_client.collection.assert_not_called()


def test_callback_is_acknowledged_only_after_commit(receiver):
    raw, headers = delivery("pending", "test1")
    with patch("backend.routers.razorpay_test.receive", side_effect=[
            RuntimeError("private"), {"result": "RETRY_PENDING"}]):
        failed = receiver.post(URL, content=raw, headers=headers)
        success = receiver.post(URL, content=raw, headers=headers)
    assert failed.status_code == 503 and success.status_code == 200
    assert not failed.content and not success.content
    assert failed.headers["x-request-id"] != success.headers["x-request-id"]
