"""Explicitly local WhatsApp sandbox. Only the configured test recipient is eligible."""
import os
import re
from dataclasses import dataclass

import requests
from google.cloud import firestore

from backend.db.firestore import get_db

SID = re.compile(r"SM[a-fA-F0-9]{32}")


@dataclass
class DeliveryResult:
    status: str
    provider_reference: str
    provider: str = "twilio"


def delivery_state(status):
    if status in {"read", "delivered"}:
        return "delivered"
    if status in {"failed", "undelivered", "canceled"}:
        return "failed"
    if status in {"accepted", "queued", "sending", "sent", "scheduled"}:
        return "accepted"
    return "unknown"


def record_status(tx, ref, status):
    # An early callback may precede the create response. Never regress terminal states.
    prior = ref.get(transaction=tx).to_dict() or {}
    state = delivery_state(status)
    if prior.get("status") in ("delivered", "failed", state) or state == "unknown":
        return
    tx.set(ref, {"status": state, "updated_at": firestore.SERVER_TIMESTAMP}, merge=True)


def track(sid, status):
    db = get_db()
    ref = db.collection("dispatched_messages").document(sid)
    firestore.transactional(record_status)(db.transaction(), ref, status)


class TwilioMessagingProvider:
    def send(self, phone: str, message: str, case_id: str = "") -> DeliveryResult:
        from backend import config
        to = phone.removeprefix("whatsapp:")
        sender = (config.TWILIO_WHATSAPP_NUMBER or "").removeprefix("whatsapp:")
        callback = os.getenv("TWILIO_CALLBACK_BASE", "").rstrip("/")
        if (config.APP_ENV != "development" or os.getenv("ENABLE_LOCAL_SANDBOX") != "1"
                or os.getenv("VERCEL_ENV") or os.getenv("VERCEL")
                or not config.TWILIO_ACCOUNT_SID or not config.TWILIO_AUTH_TOKEN
                or not callback.startswith("https://") or not sender
                or not re.fullmatch(r"\+[1-9][0-9]{7,14}", to)
                or to != config.TWILIO_TEST_PHONE_OVERRIDE):
            return DeliveryResult("failed", "")
        url = f"https://api.twilio.com/2010-04-01/Accounts/{config.TWILIO_ACCOUNT_SID}/Messages.json"
        payload = {"From": "whatsapp:" + sender, "To": "whatsapp:" + to, "Body": message,
                   "StatusCallback": callback + "/api/v1/webhooks/twilio-status"}
        try:
            res = requests.post(url, data=payload, auth=(config.TWILIO_ACCOUNT_SID,
                                config.TWILIO_AUTH_TOKEN), allow_redirects=False, timeout=8)
            if 400 <= res.status_code < 500:
                return DeliveryResult("failed", "")
            if res.status_code not in (200, 201):
                return DeliveryResult("unknown", "")
            data = res.json()
            sid = data.get("sid")
            if not SID.fullmatch(sid or ""):
                return DeliveryResult("unknown", "")
            track(sid, data.get("status"))
            get_db().collection("dispatched_messages").document(sid).set({"case_id": case_id}, merge=True)
            return DeliveryResult(delivery_state(data.get("status")), sid)
        except (requests.RequestException, ValueError, AttributeError, TypeError):
            return DeliveryResult("unknown", "")
