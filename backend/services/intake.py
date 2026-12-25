"""Synthetic staging invoices only. The sole job is a read-only review check."""
from datetime import timedelta
from uuid import uuid4

from fastapi import HTTPException
from google.cloud import firestore
from google.api_core.exceptions import FailedPrecondition, AlreadyExists
from pydantic import BaseModel, ConfigDict, Field


class InvoiceEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    eventId: str = Field(pattern=r"^[A-Za-z0-9-]{1,80}$")
    invoiceId: str = Field(pattern=r"^[A-Za-z0-9-]{1,80}$")
    amountPaise: int = Field(gt=0, le=1_000_000_000)


def audit(tx, case, key, transition, actor, request_id):
    tx.create(case.collection("audit").document(key), {
        "transition": transition, "actor": actor, "requestId": request_id,
        "at": firestore.SERVER_TIMESTAMP, "policy": "synthetic-review-v1",
    })


def reserve(tx, workspace, event, uid, request_id, optimistic):
    receipt = workspace.collection("events").document("test-" + event.eventId)
    case = workspace.collection("cases").document("test-" + event.invoiceId)
    payload = event.model_dump()
    prior = None if optimistic else receipt.get(transaction=tx).to_dict()
    if prior:
        if prior["payload"] != payload:
            raise HTTPException(409)
        return prior["result"]

    current = None if optimistic else case.get(transaction=tx).to_dict()
    if current is None:
        tx.create(case, {"version": 1, "status": "REVIEW", "currency": "INR",
                         "amountPaise": event.amountPaise, "source": "synthetic",
                         "invoiceId": event.invoiceId})
        action_id = case.id + "-check-1"
        tx.create(workspace.collection("actions").document(action_id),
                  {"caseId": case.id, "operation": "CHECK", "state": "RESERVED"})
        tx.create(workspace.collection("jobs").document(action_id),
                  {"caseId": case.id, "state": "READY", "attempts": 0,
                   "due": firestore.SERVER_TIMESTAMP})
        outcome = "RESERVED"
    elif (current.get("source") != "synthetic" or current.get("invoiceId") != event.invoiceId
          or current.get("amountPaise") != event.amountPaise):
        raise HTTPException(409)
    else:
        outcome = "ALREADY_TRACKED"
    result = {"caseId": case.id, "outcome": outcome}
    tx.create(receipt, {"payload": payload, "result": result, "received": firestore.SERVER_TIMESTAMP})
    audit(tx, case, receipt.id, outcome, uid, request_id)
    return result


def advance(db, workspace, job_id, token=None, success=True):
    """Internal worker. Claim without a token, finish with the returned lease token."""
    job = workspace.collection("jobs").document(job_id)
    # An atomic conditional batch avoids competing read-lock upgrades.
    # The job, action and audit entry either all commit or all lose the race.
    snap = job.get()
    tx = db.batch()
    data = snap.to_dict()
    if not data or data["state"] not in ("READY", "LEASED"):
        return None
    now = snap.read_time
    leased = data["state"] == "LEASED"
    attempts = data["attempts"]
    action = workspace.collection("actions").document(job_id)
    case = workspace.collection("cases").document(data["caseId"])
    lease = None
    if token is not None:
        if not leased or data["until"] <= now or token != data["token"]:
            return None
        state = "DONE" if success else ("REVIEW" if attempts >= 3 else "READY")
    elif (leased and data["until"] > now) or data["due"] > now:
        return None
    elif attempts >= 3:
        state = "REVIEW"
    else:
        state = "LEASED"
        lease = uuid4().hex
        attempts += 1
    tx.update(job, {"state": state, "token": lease, "attempts": attempts,
                    "until": now + timedelta(seconds=60) if lease else None,
                    "due": now + timedelta(seconds=2 ** attempts) if state == "READY" else now},
              option=db.write_option(last_update_time=snap.update_time))
    tx.update(action, {"state": state})
    audit(tx, case, f"check-{attempts}-{state}", state, "worker", uuid4().hex)
    try:
        tx.commit()
    except (FailedPrecondition, AlreadyExists):
        return None
    return lease or state


def check_one(db, workspace, job_id):
    """One local worker pass. Never issues a payment or contacts a provider."""
    token = advance(db, workspace, job_id)
    if not token or token == "REVIEW":
        return token
    job = workspace.collection("jobs").document(job_id).get()
    case = workspace.collection("cases").document(job.get("caseId")).get().to_dict() or {}
    valid = (case.get("source") == "synthetic" and case.get("currency") == "INR"
             and case.get("amountPaise", 0) > 0 and case.get("status") == "REVIEW")
    return advance(db, workspace, job_id, token, valid)
