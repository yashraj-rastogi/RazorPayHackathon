"""
RevGuard — Unit Tests: Webhook Handler.

Tests:
- Valid payment_link.paid → case moves to RECOVERED
- Duplicate webhook delivery → idempotent, no double-RECOVERED
- Unknown plink ID → 200 returned, no crash
- Invalid HMAC → 400 returned

Run: pytest backend/tests/test_webhook.py -v
"""

import json
import hmac
import hashlib
import pytest
from unittest.mock import patch


from fastapi.testclient import TestClient


def make_payload(plink_id: str) -> dict:
    return {
        "event": "payment_link.paid",
        "payload": {
            "payment_link": {
                "entity": {
                    "id": plink_id,
                    "status": "paid",
                }
            }
        }
    }


def make_signature(payload_bytes: bytes, secret: str) -> str:
    return hmac.new(secret.encode(), payload_bytes, hashlib.sha256).hexdigest()


@pytest.fixture
def client(monkeypatch):
    from backend.main import app
    from backend.routers import webhooks

    monkeypatch.setenv("ENABLE_LOCAL_SANDBOX", "1")
    monkeypatch.setattr(webhooks, "WEBHOOK_SECRET", "unit-test-secret")
    with TestClient(app) as test_client:
        yield test_client


def test_twilio_unsigned_form_rejected(client):
    response = client.post("/api/v1/webhooks/twilio-reply", data={"Body": ""})
    assert response.status_code == 403


def test_health_does_not_touch_database(client, firestore_client):
    assert client.get("/health").json()["status"] == "ok"
    firestore_client.collection.assert_not_called()


class TestWebhookSignature:
    def test_invalid_signature_returns_400(self, client):
        payload = json.dumps(make_payload("plink_test_001")).encode()
        response = client.post(
            "/api/v1/webhooks/razorpay",
            content=payload,
            headers={
                "Content-Type": "application/json",
                "X-Razorpay-Signature": "invalid_signature_here",
            },
        )
        assert response.status_code == 400

    def test_valid_signature_accepted(self, client):
        """With correct signature, webhook is accepted."""
        secret = "test_secret_123"
        payload = json.dumps(make_payload("plink_test_002")).encode()
        sig = make_signature(payload, secret)

        with patch("backend.routers.webhooks.WEBHOOK_SECRET", secret):
            with patch("backend.routers.webhooks._handle_payment_link_paid"):
                response = client.post(
                    "/api/v1/webhooks/razorpay",
                    content=payload,
                    headers={
                        "Content-Type": "application/json",
                        "X-Razorpay-Signature": sig,
                    },
                )
        assert response.status_code == 200


class TestPaymentLinkPaid:
    def test_unknown_plink_returns_200_no_crash(self, client):
        """Unknown plink ID → warning logged, 200 returned, no crash."""
        with patch("backend.routers.webhooks._verify_signature", return_value=True), \
             patch("backend.routers.webhooks.query_collection", return_value=[]):
            payload = json.dumps(make_payload("plink_unknown_999")).encode()
            response = client.post(
                "/api/v1/webhooks/razorpay",
                content=payload,
                headers={"Content-Type": "application/json", "X-Razorpay-Signature": "x"},
            )
        assert response.status_code == 200

    def test_known_plink_marks_case_recovered(self, client):
        """Valid plink -> action marked SUCCESS, case marked RECOVERED."""
        mock_action = {
            "action_id": "act_001",
            "case_id": "case_001",
            "provider_reference": "plink_001",
            "status": "EXECUTING",
            "completed_at": None,
        }
        mock_case = {"status": "ACTION_SENT", "case_id": "case_001"}

        # Patch at the router module level (where the names are resolved)
        with patch("backend.routers.webhooks._verify_signature", return_value=True), \
             patch("backend.routers.webhooks.query_collection", return_value=[mock_action]), \
             patch("backend.routers.webhooks.update_document") as mock_update, \
             patch("backend.db.firestore.get_document", return_value=mock_case), \
             patch("backend.routers.webhooks.write_audit"):
            payload = json.dumps(make_payload("plink_001")).encode()
            response = client.post(
                "/api/v1/webhooks/razorpay",
                content=payload,
                headers={"Content-Type": "application/json", "X-Razorpay-Signature": "x"},
            )
        assert response.status_code == 200
        # update_document should have been called to mark case RECOVERED
        assert mock_update.called

    def test_already_recovered_case_is_idempotent(self, client):
        """Duplicate webhook → idempotent, no double-RECOVERED."""
        mock_action = {
            "action_id": "act_001",
            "case_id": "case_001",
            "provider_reference": "plink_001",
            "status": "SUCCESS",
            "completed_at": "2026-09-01T10:00:00Z",
        }
        mock_case = {"status": "RECOVERED", "case_id": "case_001"}

        with patch("backend.routers.webhooks._verify_signature", return_value=True), \
             patch("backend.routers.webhooks.query_collection", return_value=[mock_action]), \
             patch("backend.db.firestore.get_document", return_value=mock_case), \
             patch("backend.routers.webhooks.update_document") as mock_update:
            payload = json.dumps(make_payload("plink_001")).encode()
            response = client.post(
                "/api/v1/webhooks/razorpay",
                content=payload,
                headers={"Content-Type": "application/json", "X-Razorpay-Signature": "x"},
            )
        assert response.status_code == 200
        # Should NOT update again — idempotent
        mock_update.assert_not_called()

    def test_unrelated_event_type_returns_200(self, client):
        """Unknown event type → 200 returned, no crash."""
        with patch("backend.routers.webhooks._verify_signature", return_value=True):
            payload = json.dumps({"event": "subscription.charged", "payload": {}}).encode()
            response = client.post(
                "/api/v1/webhooks/razorpay",
                content=payload,
                headers={"Content-Type": "application/json", "X-Razorpay-Signature": "x"},
            )
        assert response.status_code == 200


@pytest.fixture
def signed_reply(monkeypatch, client):
    from backend import config
    from twilio.request_validator import RequestValidator
    monkeypatch.setenv("TWILIO_CALLBACK_BASE", "https://example.org")
    monkeypatch.setattr(config, "TWILIO_ACCOUNT_SID", "ACexample")
    monkeypatch.setattr(config, "TWILIO_AUTH_TOKEN", "fixture")
    monkeypatch.setattr(config, "TWILIO_TEST_PHONE_OVERRIDE", "+919876543210")
    monkeypatch.setattr(config, "TWILIO_WHATSAPP_NUMBER", "+15550000000")

    def send(body, valid=True):
        path = "/api/v1/webhooks/twilio-reply"
        data = {"AccountSid": "ACexample", "MessageSid": "SM" + "1" * 32,
                "From": "whatsapp:+919876543210", "To": "whatsapp:+15550000000", "Body": body}
        signature = RequestValidator("fixture").compute_signature("https://example.org" + path, data)
        return client.post(path, data=data, headers={"X-Twilio-Signature": signature if valid else "bad"})
    return send


class TestTwilioReplyWebhook:
    def test_inbound_language_switch_hindi(self, signed_reply):
        mock_customer = {"customer_id": "cust_001", "phone": "+919876543210", "name": "Aarav", "language_pref": "english", "whatsapp_opt_in": True}
        mock_case = {"case_id": "case_001", "customer_id": "cust_001", "amount": 100000}
        mock_action = {"action_id": "act_001", "case_id": "case_001", "recovery_url": "https://rzp.io/i/test"}

        with patch("backend.routers.webhooks.query_collection", side_effect=[[mock_customer], [mock_case]]), \
             patch("backend.services.recovery.query_collection", return_value=[mock_action]), \
             patch("backend.services.recovery.get_document", side_effect=[mock_customer, mock_case]), \
             patch("backend.services.recovery.update_document") as mock_update, \
             patch("backend.services.recovery.set_document"), \
             patch("backend.services.recovery.write_audit"):
            response = signed_reply("1")
        assert response.status_code == 200
        assert any(call.args[2].get("language_pref") == "hindi" for call in mock_update.call_args_list if len(call.args) > 2)

    def test_inbound_language_switch_hinglish(self, signed_reply):
        mock_customer = {"customer_id": "cust_001", "phone": "+919876543210", "name": "Aarav", "language_pref": "english", "whatsapp_opt_in": True}
        mock_case = {"case_id": "case_001", "customer_id": "cust_001", "amount": 100000}
        mock_action = {"action_id": "act_001", "case_id": "case_001", "recovery_url": "https://rzp.io/i/test"}

        with patch("backend.routers.webhooks.query_collection", side_effect=[[mock_customer], [mock_case]]), \
             patch("backend.services.recovery.query_collection", return_value=[mock_action]), \
             patch("backend.services.recovery.get_document", side_effect=[mock_customer, mock_case]), \
             patch("backend.services.recovery.update_document") as mock_update, \
             patch("backend.services.recovery.set_document"), \
             patch("backend.services.recovery.write_audit"):
            response = signed_reply("2")
        assert response.status_code == 200
        assert any(call.args[2].get("language_pref") == "hinglish" for call in mock_update.call_args_list if len(call.args) > 2)


def test_wrong_signature_never_reads_customer(signed_reply):
    with patch("backend.routers.webhooks.query_collection") as lookup:
        assert signed_reply("STOP", False).status_code == 403
        lookup.assert_not_called()


@pytest.mark.parametrize("text", ["STOP", " Stop! ", "stop in Hindi", "unsubscribe", "बंद"])
def test_opt_out_without_model_or_language_send(text):
    from backend.services import recovery
    with (patch.object(recovery, "get_document", return_value={"whatsapp_opt_in": True}),
          patch.object(recovery, "update_document") as write,
          patch.object(recovery, "_block_open_cases_for_customer") as block,
          patch.object(recovery, "write_audit"),
          patch("backend.providers.gemini.GeminiClient") as model,
          patch("backend.providers.messaging_mock.get_messaging_provider") as messaging):
        assert recovery.handle_customer_reply(text, "case", "customer")["intent"] == "STOP"
        write.assert_called_once_with("customers", "customer", {"whatsapp_opt_in": False})
        block.assert_called_once_with("customer")
        model.assert_not_called()
        messaging.assert_not_called()


def test_opted_out_language_reply_cannot_send():
    from backend.services import recovery
    with (patch.object(recovery, "get_document", return_value={"whatsapp_opt_in": False}),
          patch("backend.providers.messaging_mock.get_messaging_provider") as messaging):
        assert recovery.handle_customer_reply("1", "case", "customer")["intent"] == "OTHER"
        messaging.assert_not_called()


def test_duplicate_reply_ignored(signed_reply, firestore_client):
    from google.api_core.exceptions import AlreadyExists
    firestore_client.collection.return_value.document.return_value.create.side_effect = AlreadyExists("seen")
    with (patch("backend.routers.webhooks.query_collection",
                side_effect=[[{"customer_id": "c"}], [{"case_id": "case"}]]),
          patch("backend.services.recovery.handle_customer_reply") as process):
        assert signed_reply("Hindi").status_code == 200
        process.assert_not_called()


def test_provider_delivery_transitions():
    from backend.providers.twilio_provider import record_status
    from unittest.mock import MagicMock
    tx, ref = MagicMock(), MagicMock()
    ref.get.return_value.to_dict.return_value = None
    record_status(tx, ref, "queued")
    assert tx.set.call_args.args[1]["status"] == "accepted"
    for terminal in ("failed", "delivered"):
        ref.get.return_value.to_dict.return_value = {"status": "accepted"}
        record_status(tx, ref, terminal)
        assert tx.set.call_args.args[1]["status"] == terminal
        tx.reset_mock()
        ref.get.return_value.to_dict.return_value = {"status": terminal}
        for repeat in (terminal, "sent", "queued"):
            record_status(tx, ref, repeat)
        tx.set.assert_not_called()


def test_gemini_outage_defaults_to_other():
    from backend.services import recovery
    with (patch.object(recovery, "get_document", return_value={"whatsapp_opt_in": True}),
          patch.object(recovery, "set_document"), patch.object(recovery, "write_audit"),
          patch("backend.providers.gemini.GeminiClient", side_effect=RuntimeError("offline"))):
        assert recovery.handle_customer_reply("Hello", "case", "customer")["intent"] == "OTHER"
