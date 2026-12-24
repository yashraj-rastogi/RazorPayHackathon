"""Read-only Razorpay test account. No payment creation or customer outreach."""
import hashlib
import hmac
import json
import os
import re

import requests
from fastapi import APIRouter, HTTPException, Request
from google.cloud import firestore
from starlette.concurrency import run_in_threadpool

from backend.db.firestore import get_db
from backend.services.intake import audit

router = APIRouter(prefix="/api/v2")
KINDS = {"subscription.pending", "subscription.halted", "subscription.charged"}


class ProbeError(HTTPException):
    """Only constant diagnostic codes may cross the owner API boundary."""
    def __init__(self, code):
        super().__init__(503, detail=code)


def test_credentials():
    """Resolve one complete pair. Never mix dedicated and legacy secrets."""
    preview = os.getenv("VERCEL_ENV") == "preview"
    key = os.getenv("RG_TEST_KEY_ID")
    secret = os.getenv("RG_TEST_KEY_SECRET")
    if preview and key is None and secret is None:
        key = os.getenv("RAZORPAY_KEY_ID")
        secret = os.getenv("RAZORPAY_KEY_SECRET")
    if (os.getenv("APP_ENV") != "staging" or os.getenv("VERCEL_ENV") == "production"
            or not os.getenv("FIRESTORE_PROJECT_ID")):
        raise ProbeError("staging_disabled")
    key, secret = (key or "").strip(), (secret or "").strip()
    if not key or not secret:
        dedicated = any(name in os.environ for name in ("RG_TEST_KEY_ID", "RG_TEST_KEY_SECRET"))
        raise ProbeError("dedicated_pair_incomplete" if dedicated else "preview_pair_missing")
    if key.startswith("rzp_live_"):
        raise ProbeError("live_key_blocked")
    if not re.fullmatch(r"rzp_test_[A-Za-z0-9]+", key):
        raise ProbeError("invalid_test_id")
    return key, secret


def probe_settings():
    # The preview's demo owner can check reachability, never read account data.
    default = "demoA" if os.getenv("VERCEL_ENV") == "preview" else ""
    workspace = os.getenv("RG_TEST_WORKSPACE", default).strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", workspace):
        raise ProbeError("workspace_config")
    return workspace, test_credentials()


def settings():
    auth = test_credentials()
    account = os.getenv("RG_TEST_ACCOUNT_ID", "")
    workspace = os.getenv("RG_TEST_WORKSPACE", "")
    hook = os.getenv("RG_TEST_WEBHOOK_SECRET", "")
    if (not re.fullmatch(r"acc_[A-Za-z0-9]{1,64}", account)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", workspace)
            or not hook.strip() or auth[1] == hook):
        raise HTTPException(503)
    return account, workspace, auth, hook


def fetch(auth, path, **params):
    try:
        res = requests.get("https://api.razorpay.com/v1/" + path, auth=auth, params=params,
                           timeout=(2, 3), allow_redirects=False)
        if res.status_code != 200:
            codes = {404: "provider_not_found", 400: "request_rejected", 401: "credentials_rejected",
                     403: "subscriptions_denied", 429: "rate_limited"}
            raise ProbeError(codes.get(res.status_code, "provider_error"))
        return res.json()
    except requests.Timeout:
        raise ProbeError("provider_timeout") from None
    except ValueError:
        raise ProbeError("provider_response") from None
    except requests.RequestException:
        raise ProbeError("provider_network") from None


def resolve(auth, kind, sub, payment):
    # Never guess the obligation from a subscription or amount alone.
    if kind == "subscription.charged":
        invoice_id = payment.get("invoice_id")
        if not re.fullmatch(r"inv_[A-Za-z0-9]{1,64}", invoice_id or ""):
            return None
        inv = fetch(auth, "invoices/" + invoice_id)
        if (inv.get("id") != invoice_id or inv.get("status") != "paid"
                or inv.get("amount_due") != 0 or inv.get("amount_paid") != inv.get("amount")
                or not re.fullmatch(r"pay_[A-Za-z0-9]{1,64}", payment.get("id") or "")
                or inv.get("payment_id") != payment["id"] or payment.get("status") != "captured"
                or payment.get("currency") != "INR" or payment.get("amount") != inv.get("amount")
                or payment.get("amount_refunded", 0) != 0):
            return None
        state = "PROVIDER_PAID"
    else:
        subscription = fetch(auth, "subscriptions/" + sub)
        status = subscription.get("status")
        if subscription.get("id") != sub or status not in ("pending", "halted"):
            return None
        items = fetch(auth, "invoices", subscription_id=sub, count=100)["items"]
        outstanding = [row for row in items if row.get("status") in ("issued", "partially_paid")]
        if len(items) >= 100 or len(outstanding) != 1:
            return None
        inv = outstanding[0]
        if inv["status"] != "issued" or inv.get("amount_due") != inv.get("amount"):
            return None
        state = "RETRY_PENDING" if status == "pending" else "REVIEW"
    if (inv.get("subscription_id") != sub or inv.get("currency") != "INR"
            or type(inv.get("amount")) is not int or inv["amount"] <= 0
            or not re.fullmatch(r"inv_[A-Za-z0-9]{1,64}", inv.get("id") or "")):
        return None
    return {"invoiceId": inv["id"], "amountPaise": inv["amount"], "currency": "INR",
            "subscriptionId": sub, "status": state, "source": "razorpay_test"}


def replay(prior, digest):
    if prior["digest"] != digest:
        raise HTTPException(409)
    return {"result": prior["result"]}


def commit(tx, root, event, metadata, data, payment_id, request_id):
    prior = event.get(transaction=tx).to_dict()
    if prior:
        return replay(prior, metadata["digest"])
    result = "UNMATCHED"
    if data:
        prefix = "rzp-" + metadata["account"] + "-"
        case = root.collection("cases").document(prefix + data["invoiceId"])
        old = case.get(transaction=tx).to_dict() or {}
        result = data["status"]
        if old and any(old.get(k) != v for k, v in data.items() if k != "status"):
            result = "MISMATCH"
        elif old.get("status") == "PROVIDER_PAID":
            result = ("PAYMENT_CONFLICT" if data["status"] == "PROVIDER_PAID"
                      and old.get("paymentId") != payment_id else "ALREADY_PAID")
        elif result == "PROVIDER_PAID":
            receipt = root.collection("settlements").document(prefix + payment_id)
            if receipt.get(transaction=tx).exists:
                result = "PAYMENT_CONFLICT"
            else:
                tx.create(receipt, {"caseId": case.id, "amountPaise": data["amountPaise"],
                                    "source": "provider", "at": firestore.SERVER_TIMESTAMP})
        if result == data["status"] and old.get("status") != result:
            fields = {**data, "version": old.get("version", 0) + 1}
            if result == "PROVIDER_PAID":
                fields["paymentId"] = payment_id
            tx.set(case, fields, merge=True)
        audit(tx, case, event.id, result, "worker", request_id)
    if result in ("UNMATCHED", "MISMATCH", "PAYMENT_CONFLICT"):
        tx.create(root.collection("reconciliation").document(event.id),
                  {**metadata, "reason": result, "at": firestore.SERVER_TIMESTAMP})
    tx.create(event, {**metadata, "result": result, "received": firestore.SERVER_TIMESTAMP})
    return {"result": result}


def receive(raw, signature, event_id, request_id):
    account, workspace, auth, hook = settings()
    expected = hmac.new(hook.encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected.encode(), signature.encode()):
        raise HTTPException(403)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", event_id):
        raise HTTPException(400)
    try:
        obj = json.loads(raw)
        if obj.get("account_id") != account or obj.get("mode", "test") != "test":
            raise HTTPException(403)
        kind = obj["event"]
        if kind not in KINDS:
            raise HTTPException(400)
        sub = obj["payload"]["subscription"]["entity"]["id"]
        payment = obj["payload"].get("payment", {}).get("entity", {})
        if not re.fullmatch(r"sub_[A-Za-z0-9]{1,64}", sub) or not isinstance(payment, dict):
            raise HTTPException(400)
    except (KeyError, ValueError, TypeError, AttributeError):
        raise HTTPException(400) from None
    db = get_db()
    root = db.collection("rgWorkspaces").document(workspace)
    event = root.collection("events").document("rzp-" + account + "-" + event_id)
    digest = hashlib.sha256(raw).hexdigest()
    prior = event.get().to_dict()
    if prior:
        return replay(prior, digest)
    data = resolve(auth, kind, sub, payment)
    metadata = {"account": account, "kind": kind, "subscriptionId": sub, "digest": digest}
    return firestore.transactional(commit)(db.transaction(), root, event, metadata, data,
                                            payment.get("id"), request_id)


@router.post("/webhooks/razorpay-test")
async def webhook(request: Request):
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 262144:
            raise HTTPException(400)
        raw.extend(chunk)
    return await run_in_threadpool(receive, bytes(raw),
                                   request.headers.get("x-razorpay-signature", ""),
                                   request.headers.get("x-razorpay-event-id", ""),
                                   request.state.request_id)
