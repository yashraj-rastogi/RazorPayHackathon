"""Staging-only merchant API. Client input never selects a Firestore tenant."""
import os
import re
import time

from fastapi import Request as WebRequest, APIRouter, Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from google.auth.exceptions import InvalidValue
from google.auth.transport.requests import Request
from google.cloud import firestore
from google.api_core.exceptions import AlreadyExists, FailedPrecondition
from google.cloud.firestore_v1.base_query import FieldFilter
from google.oauth2.id_token import verify_firebase_token
from pydantic import BaseModel, ConfigDict, Field

from backend.db.firestore import get_db
from backend.services import intake

router = APIRouter(prefix="/api/v2", tags=["Merchant staging"])
bearer = HTTPBearer(auto_error=False)
ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
CASE_ID = re.compile(r"[A-Za-z0-9_-]{1,160}")
ROLES = {"owner", "operator", "viewer"}


def identity(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    if not credentials:
        raise HTTPException(401)
    project = os.getenv("FIRESTORE_PROJECT_ID")
    if (not project or os.getenv("APP_ENV") != "staging"
            or os.getenv("VERCEL_ENV") == "production" or os.getenv("FIRESTORE_EMULATOR_HOST")):
        raise HTTPException(503)
    try:
        claims = verify_firebase_token(credentials.credentials, Request(), audience=project)
        uid = claims.get("sub")
        if (claims.get("iss") != f"https://securetoken.google.com/{project}"
                or claims.get("aud") != project or not isinstance(uid, str)
                or not ID.fullmatch(uid) or not 0 < claims["auth_time"] <= time.time()
                or claims.get("firebase", {}).get("sign_in_provider") != "password"):
            raise HTTPException(401)
    except (ValueError, InvalidValue, KeyError, TypeError, AttributeError):
        raise HTTPException(401) from None
    if claims.get("email_verified") is not True:
        raise HTTPException(403)
    return uid


def scope(db, uid, tx=None):
    member = db.collection("rgMembers").document(uid).get(transaction=tx).to_dict() or {}
    tenant = member.get("workspaceId")
    if (member.get("active") is not True or member.get("role") not in ROLES
            or not isinstance(tenant, str) or not ID.fullmatch(tenant)):
        raise HTTPException(403)
    return db.collection("rgWorkspaces").document(tenant), member["role"]


@router.get("/me")
def me(uid=Depends(identity)):
    workspace, role = scope(get_db(), uid)
    return {"workspaceId": workspace.id, "role": role, "environment": "staging"}


def masked(doc):
    data = doc.to_dict()
    return {"id": doc.id, **{key: data.get(key) for key in ("amountPaise", "status", "version", "source")}}


@router.get("/cases")
def cases(uid=Depends(identity), cursor: str | None = None):
    workspace, _ = scope(get_db(), uid)
    return page_cases(workspace, cursor)


def page_cases(workspace, cursor):
    collection = workspace.collection("cases")
    query = collection.order_by("__name__")
    if cursor is not None:
        if not CASE_ID.fullmatch(cursor):
            raise HTTPException(422)
        query = query.start_after({"__name__": collection.document(cursor)})
    rows = list(query.limit(51).stream())
    return {"items": [masked(doc) for doc in rows[:50]],
            "nextCursor": rows[49].id if len(rows) > 50 else None}


@router.get("/report")
def report(uid=Depends(identity)):
    workspace, _ = scope(get_db(), uid)
    return totals(workspace)


def totals(workspace):
    try:
        return indexed_totals(workspace)
    except FailedPrecondition:
        # Staging projects may lack composite indexes. Never return partial sums.
        return projected_totals(workspace)


def projected_totals(workspace):
    def rows(name, fields):
        query = workspace.collection(name).select(fields).limit(501)
        for index, doc in enumerate(query.stream()):
            if index >= 500:
                raise HTTPException(503, detail="report_index_required")
            yield doc.to_dict()

    result = dict(cases=0, synthetic=0, providerPaise=0, reminderPaise=0,
                  review=dict(quantity=0, paise=0), pending=dict(quantity=0, paise=0))
    for case in rows("cases", ["source", "status", "amountPaise"]):
        result["cases"] += 1
        if case.get("source") == "synthetic":
            result["synthetic"] += 1
        group = {"REVIEW": "review", "RETRY_PENDING": "pending"}.get(case.get("status"))
        if group and case.get("source") == "razorpay_test":
            result[group]["quantity"] += 1
            result[group]["paise"] += case["amountPaise"]
    for receipt in rows("settlements", ["source", "amountPaise"]):
        if receipt.get("source") in ("provider", "reminder"):
            result[receipt["source"] + "Paise"] += receipt["amountPaise"]
    result["unmatched"] = firestore.Query(workspace.collection("reconciliation")).count().get()[0][0].value
    return result


def indexed_totals(workspace):
    """All-time figures use the settlement journal, never the visible page."""
    cases = firestore.Query(workspace.collection("cases"))
    receipts = firestore.Query(workspace.collection("settlements"))

    def count(query):
        return query.count().get()[0][0].value

    def amount(source):
        query = receipts.where(filter=FieldFilter("source", "==", source))
        return query.sum("amountPaise").get()[0][0].value or 0

    def exposure(status):
        query = cases.where(filter=FieldFilter("source", "==", "razorpay_test")).where(
            filter=FieldFilter("status", "==", status))
        row = query.count(alias="quantity").sum("amountPaise", alias="paise").get()[0]
        return {item.alias: item.value or 0 for item in row}

    return {"review": exposure("REVIEW"), "pending": exposure("RETRY_PENDING"),
            "cases": count(cases),
            "synthetic": count(cases.where(filter=FieldFilter("source", "==", "synthetic"))),
            "providerPaise": amount("provider"), "reminderPaise": amount("reminder"),
            "unmatched": count(firestore.Query(workspace.collection("reconciliation")))}


def case_ref(workspace, case_id, tx=None):
    if not CASE_ID.fullmatch(case_id):
        raise HTTPException(404)
    doc = workspace.collection("cases").document(case_id).get(transaction=tx)
    if not doc.exists:
        raise HTTPException(404)
    return doc


@router.get("/cases/{case_id}")
def detail(case_id: str, uid=Depends(identity)):
    workspace, _ = scope(get_db(), uid)
    return masked(case_ref(workspace, case_id))


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    expectedVersion: int = Field(ge=0)
    reason: str = Field(min_length=3, max_length=300)


def record_review(tx, db, uid, case_id, key, body, request_id):
    workspace, role = scope(db, uid, tx)
    if role == "viewer":
        raise HTTPException(403)
    doc = case_ref(workspace, case_id, tx)
    log = doc.reference.collection("reviews").document(key)
    prior = log.get(transaction=tx).to_dict()
    payload = {"actor": uid, **body.model_dump()}
    if prior:
        if any(prior.get(k) != v for k, v in payload.items()):
            raise HTTPException(409)
    else:
        if doc.get("version") != body.expectedVersion:
            raise HTTPException(409)
        tx.create(log, {**payload, "at": firestore.SERVER_TIMESTAMP})
        tx.update(doc.reference, {"version": body.expectedVersion + 1})
        intake.audit(tx, doc.reference, "review-" + key, "REVIEW_SAVED", uid, request_id)
    return {"id": case_id, "version": body.expectedVersion + 1}


@router.post("/cases/{case_id}/reviews")
def review(request: WebRequest, case_id: str, body: Review, uid=Depends(identity),
           idempotency_key: str = Header(pattern=r"^[a-zA-Z0-9-]{16,64}$")):
    db = get_db()
    return firestore.transactional(record_review)(db.transaction(), db, uid, case_id, idempotency_key, body, request.state.request_id)


def ingest(tx, db, uid, event, request_id, optimistic):
    workspace, role = scope(db, uid, tx)
    if role != "owner":
        raise HTTPException(403)
    return intake.reserve(tx, workspace, event, uid, request_id, optimistic)


@router.post("/sandbox/events")
def synthetic_event(event: intake.InvoiceEvent, request: WebRequest, uid=Depends(identity)):
    return accept_event(get_db(), uid, event, request.state.request_id)


def accept_event(db, uid, event, request_id):
    # Avoid simultaneous lock upgrades on a missing invoice. The losing
    # creates roll back atomically, then read the winning receipt or case.
    try:
        return firestore.transactional(ingest)(db.transaction(), db, uid, event, request_id, True)
    except AlreadyExists:
        return firestore.transactional(ingest)(db.transaction(), db, uid, event, request_id, False)


@router.get("/cases/{case_id}/audit")
def history(case_id: str, uid=Depends(identity)):
    workspace, _ = scope(get_db(), uid)
    case = case_ref(workspace, case_id).reference
    rows = case.collection("audit").order_by("at", direction="DESCENDING").limit(50).stream()
    return {"items": [{"transition": row.get("transition"), "at": row.get("at"),
                       "actor": "system" if row.get("actor") == "worker" else "merchant"}
                      for row in rows]}


@router.get("/integrations/razorpay-test")
def check_razorpay(uid=Depends(identity)):
    """Owner-triggered read-only check. Never return provider records."""
    from backend.routers import razorpay_test

    workspace, role = scope(get_db(), uid)
    if role != "owner":
        raise HTTPException(403)
    assigned, auth = razorpay_test.probe_settings()
    if assigned != workspace.id:
        raise HTTPException(403)
    try:
        result = razorpay_test.fetch(auth, "subscriptions", count=1)
    except razorpay_test.ProbeError as exc:
        if exc.detail != "credentials_rejected":
            raise
        key, secret = auth
        source = "RG_TEST_KEY_ID" if "RG_TEST_KEY_ID" in os.environ else "RAZORPAY_KEY_ID"
        if (not secret.isascii() or any(c.isspace() for c in secret)
                or secret.startswith(("'", '"')) or secret.endswith(("'", '"'))
                or secret == key or secret.startswith("rzp_")):
            code = "secret_format"
        else:
            # Same test pair, one read-only comparison. Never retry with another pair.
            try:
                comparison = razorpay_test.fetch(auth, "payments", count=1)
            except razorpay_test.ProbeError as other:
                code = ("both_rejected" if other.detail == "credentials_rejected"
                        else "comparison_unavailable")
            else:
                code = ("subscriptions_only" if isinstance(comparison, dict)
                        and isinstance(comparison.get("items"), list) else "comparison_unavailable")
        diagnostic = razorpay_test.ProbeError(code)
        diagnostic.probe = {"source": source, "suffix": key[-4:]}
        raise diagnostic from None
    if not isinstance(result, dict) or not isinstance(result.get("items"), list):
        raise razorpay_test.ProbeError("provider_response")
    return {"mode": "test", "subscriptions": "reachable"}


class SubscriptionLookup(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    subscriptionId: str = Field(pattern=r"^sub_[A-Za-z0-9]{1,64}$")


@router.post("/integrations/razorpay-test/lookup")
def lookup_subscription(body: SubscriptionLookup, uid=Depends(identity)):
    """Keep IDs out of request URLs. Read status and signed event evidence only."""
    from backend.routers import razorpay_test as rp

    workspace, role = scope(get_db(), uid)
    if role != "owner":
        raise HTTPException(403)
    assigned, auth = rp.probe_settings()
    if workspace.id != assigned:
        raise HTTPException(403)
    sub = body.subscriptionId
    info = rp.fetch(auth, "subscriptions/" + sub)
    if not isinstance(info, dict) or info.get("id") != sub or info.get("status") not in (
        "created", "authenticated", "active", "pending", "halted", "cancelled",
        "completed", "expired", "paused",
    ):
        raise rp.ProbeError("provider_response")

    result = {"status": info["status"], "webhookConfigured": False, "received": []}
    try:
        account, mapped, _, _ = rp.settings()
    except HTTPException:
        return result
    if mapped != workspace.id:
        return result
    result["webhookConfigured"] = True
    rows = workspace.collection("events").where(filter=FieldFilter("subscriptionId", "==", sub))
    kinds = set()
    for row in rows.select(["account", "kind"]).stream():
        data = row.to_dict()
        if data.get("account") == account and data.get("kind") in rp.KINDS:
            kinds.add(data["kind"])
    result["received"] = sorted(kinds)
    return result


def save_sync(tx, db, uid, assigned, account, data, request_id):
    workspace, role = scope(db, uid, tx)
    if role != "owner" or workspace.id != assigned:
        raise HTTPException(403)
    case = workspace.collection("cases").document(f"rzp-{account}-{data['invoiceId']}")
    old = case.get(transaction=tx).to_dict()
    if old is not None:
        if any(old.get(k) != v for k, v in data.items() if k != "status"):
            raise HTTPException(409)
        if old.get("status") != "RETRY_PENDING" or data["status"] != "REVIEW":
            return {"result": "UNCHANGED", "status": old.get("status")}
    version = old["version"] + 1 if old else 1
    tx.set(case, {**data, "version": version}, merge=True)
    tx.create(case.collection("audit").document(f"sync-{version}"), {
        "transition": "MANUAL_SYNC_" + data["status"], "actor": uid,
        "requestId": request_id, "at": firestore.SERVER_TIMESTAMP, "policy": "test-invoice-v1",
    })
    return {"result": "UPDATED" if old else "IMPORTED", "status": data["status"]}


@router.post("/integrations/razorpay-test/sync")
def sync_subscription(body: SubscriptionLookup, request: WebRequest, uid=Depends(identity)):
    from backend.routers import razorpay_test as rp

    db = get_db()
    workspace, role = scope(db, uid)
    if role != "owner":
        raise HTTPException(403)
    assigned = os.getenv("RG_TEST_WORKSPACE", "")
    account = os.getenv("RG_TEST_ACCOUNT_ID", "")
    if not assigned or not re.fullmatch(r"acc_[A-Za-z0-9]{1,64}", account):
        raise rp.ProbeError("sync_config")
    if workspace.id != assigned:
        raise HTTPException(403)
    data = rp.resolve(rp.test_credentials(), "manual", body.subscriptionId, {})
    if not data:
        return {"result": "INELIGIBLE"}
    return firestore.transactional(save_sync)(
        db.transaction(), db, uid, assigned, account, data, request.state.request_id)
