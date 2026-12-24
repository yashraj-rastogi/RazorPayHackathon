"""
RevGuard — Razorpay Webhook Router.

POST /api/v1/webhooks/razorpay

CRITICAL: Always return HTTP 200, even for unknown events.
Non-2xx causes Razorpay to retry → potential duplicate processing.
"""

import hmac
import hashlib
import json
import logging
import os
from fastapi import APIRouter, Request, Response, HTTPException

from backend.db.firestore import query_collection, update_document, now_utc
from backend.models.case import CaseStatus
from backend.models.audit import AuditAction, AuditActor
from backend.services.audit import write_audit

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/webhooks", tags=["webhooks"])

WEBHOOK_SECRET = os.getenv("RAZORPAY_WEBHOOK_SECRET", "")


def _verify_signature(payload_bytes: bytes, signature: str, secret: str) -> bool:
    """Verify Razorpay HMAC-SHA256 webhook signature."""
    if not secret:
        return False
    expected = hmac.new(secret.encode(), payload_bytes, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


@router.post("/razorpay")
async def razorpay_webhook(request: Request):
    """
    Handle incoming Razorpay webhooks.
    Supports: payment_link.paid

    Rules:
    - Verify HMAC signature
    - Idempotent processing
    - ALWAYS return 200 (even for unknown events)
    """
    payload_bytes = await request.body()
    signature = request.headers.get("X-Razorpay-Signature", "")

    # 1. Verify signature
    if not _verify_signature(payload_bytes, signature, WEBHOOK_SECRET):
        logger.warning("Invalid webhook signature — rejecting.")
        raise HTTPException(status_code=400, detail="Invalid signature.")

    # Parse payload
    try:
        payload = json.loads(payload_bytes)
    except json.JSONDecodeError:
        logger.error("Webhook payload is not valid JSON.")
        return Response(status_code=200)

    event_type = payload.get("event", "")
    logger.info("Received Razorpay webhook: %s", event_type)

    # 2. Handle payment_link.paid
    if event_type == "payment_link.paid":
        await _handle_payment_link_paid(payload)

    # 3. Return 200 for ALL events — including unknown ones
    return Response(status_code=200)


async def _handle_payment_link_paid(payload: dict):
    """
    Mark case RECOVERED when payment link is paid.
    Lookup is by provider_reference (plink_xxx) — not by case_id.
    """
    try:
        # Extract payment link ID from Razorpay webhook payload
        payment_link = payload.get("payload", {}).get("payment_link", {}).get("entity", {})
        plink_id = payment_link.get("id", "")

        if not plink_id:
            logger.warning("payment_link.paid webhook missing payment link ID.")
            return

        # 3. Query recovery_actions by provider_reference
        # IMPORTANT: provider_reference is a top-level field — Firestore can index it
        matching_actions = query_collection(
            "recovery_actions",
            filters=[("provider_reference", "==", plink_id)],
            limit=1,
        )

        if not matching_actions:
            logger.warning("No recovery action found for plink_id: %s", plink_id)
            return

        action = matching_actions[0]
        case_id = action.get("case_id")
        action_id = action.get("action_id")

        # 4. Idempotency: check if already RECOVERED
        if action.get("status") == "SUCCESS" and (
            action.get("completed_at") is not None
        ):
            # Check if case is already RECOVERED
            from backend.db.firestore import get_document
            case_doc = get_document("recovery_cases", case_id)
            if case_doc and case_doc.get("status") == CaseStatus.RECOVERED:
                logger.info("Idempotent webhook: case %s already RECOVERED", case_id)
                return

        # 5. Mark action SUCCESS
        update_document("recovery_actions", action_id, {
            "status": "SUCCESS",
            "completed_at": now_utc().isoformat(),
        })

        # 6. Mark case RECOVERED
        update_document("recovery_cases", case_id, {
            "status": CaseStatus.RECOVERED,
        })

        # 7. Write audit
        write_audit(
            action=AuditAction.PAYMENT_LINK_PAID,
            actor=AuditActor.WEBHOOK,
            stage="outcome",
            case_id=case_id,
            details={"plink_id": plink_id, "action_id": action_id},
        )
        write_audit(
            action=AuditAction.CASE_RECOVERED,
            actor=AuditActor.WEBHOOK,
            stage="outcome",
            case_id=case_id,
            details={"plink_id": plink_id},
        )

        logger.info("Case %s marked RECOVERED via webhook (plink: %s)", case_id, plink_id)

    except Exception as exc:
        logger.error("Error handling payment_link.paid webhook: %s", exc)
        # Do NOT re-raise — we must return 200


async def signed_form(request, endpoint):
    from backend import config
    from backend.providers.twilio_provider import SID
    from twilio.request_validator import RequestValidator

    base = os.getenv("TWILIO_CALLBACK_BASE", "").rstrip("/")
    if not base.startswith("https://") or not config.TWILIO_AUTH_TOKEN or not config.TWILIO_ACCOUNT_SID:
        raise HTTPException(403)
    if request.url.query or request.headers.get("content-type", "").split(";")[0] != "application/x-www-form-urlencoded":
        raise HTTPException(400)
    form = await request.form()
    signature = request.headers.get("x-twilio-signature", "")
    url = base + "/api/v1/webhooks/" + endpoint
    if (not signature or len(form.multi_items()) != len(form)
            or not RequestValidator(config.TWILIO_AUTH_TOKEN).validate(url, dict(form), signature)
            or form.get("AccountSid") != config.TWILIO_ACCOUNT_SID
            or not SID.fullmatch(form.get("MessageSid", ""))):
        raise HTTPException(403)
    return form


@router.post("/twilio-status")
async def twilio_status(request: Request):
    from backend.providers.twilio_provider import track
    from starlette.concurrency import run_in_threadpool
    form = await signed_form(request, "twilio-status")
    await run_in_threadpool(track, form["MessageSid"], form.get("MessageStatus"))
    return Response(status_code=204)


@router.post("/twilio-reply")
async def twilio_reply_webhook(request: Request):
    from backend import config
    from backend.services.recovery import handle_customer_reply
    form = await signed_form(request, "twilio-reply")
    ack = Response(content="<Response></Response>", media_type="application/xml")
    body = form.get("Body", "")
    phone = config.TWILIO_TEST_PHONE_OVERRIDE
    sender = (config.TWILIO_WHATSAPP_NUMBER or "").removeprefix("whatsapp:")
    if (not body or not phone or not sender or form.get("From") != "whatsapp:" + phone
            or form.get("To") != "whatsapp:" + sender):
        return ack
    customers = query_collection("customers", filters=[("phone", "==", phone)], limit=2)
    if len(customers) != 1:
        return ack
    customer = customers[0]["customer_id"]
    cases = query_collection("recovery_cases", filters=[("customer_id", "==", customer)], limit=2)
    from backend.services.recovery import is_stop
    if len(cases) != 1 and not is_stop(body):
        return ack
    case_id = cases[0]["case_id"] if len(cases) == 1 else "UNASSIGNED"
    from backend.db.firestore import get_db
    from google.api_core.exceptions import AlreadyExists
    receipt = get_db().collection("inbound_replies").document(form["MessageSid"])
    try:
        receipt.create({"received": now_utc()})
    except AlreadyExists:
        if not is_stop(body):
            return ack
    handle_customer_reply(body, case_id, customer, sender_phone=phone)
    return ack
