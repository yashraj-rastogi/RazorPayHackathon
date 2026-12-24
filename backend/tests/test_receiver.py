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


def exercise_receiver(db, workspace_id):
    """Exercise the isolated HTTP app against an already bound emulator client."""
    from backend.routers import razorpay_test as rp
    from backend.routers.merchant import totals
    from backend.tests.test_razorpay_test import invoice

    assert os.environ.get("FIRESTORE_EMULATOR_HOST") == "127.0.0.1:8777"
    root = db.collection("rgWorkspaces").document(workspace_id)
    env = dict(ENV, RG_TEST_WORKSPACE=workspace_id, FIREBASE_CREDENTIALS_JSON="fixture")
    del env["VERCEL_ENV"]
    issued = dict(invoice, status="issued", amount_paid=0, amount_due=79900, payment_id=None)
    with (patch.dict(os.environ, env, clear=True), patch.object(rp, "get_db", return_value=db),
          patch.object(rp, "fetch", side_effect=[{"id": "sub_A", "status": "pending"},
                                                 {"items": [issued]}, invoice]) as provider,
          TestClient(app) as client):
        for kind in ("pending", "charged"):
            raw, headers = delivery(kind, "fixture-" + kind)
            assert client.post(URL, content=raw+b" ", headers=headers).status_code == 403
            for _ in range(2):
                response = client.post(URL, content=raw, headers=headers)
                assert response.status_code == 200 and not response.content
            report = totals(root)
            assert report["cases"] == 1
            assert report["pending"]["paise"] == (79900 if kind == "pending" else 0)
            assert report["providerPaise"] == (79900 if kind == "charged" else 0)
            assert report["reminderPaise"] == 0
        assert provider.call_count == 3
        assert len(list(root.collection("events").stream())) == 2
        assert len(list(root.collection("settlements").stream())) == 1
