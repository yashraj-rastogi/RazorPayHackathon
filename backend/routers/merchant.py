"""Staging-only merchant API. Client input never selects a Firestore tenant."""
import os
import re
import time

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from google.auth.exceptions import InvalidValue
from google.auth.transport.requests import Request
from google.cloud import firestore
from google.oauth2.id_token import verify_firebase_token
from pydantic import BaseModel, ConfigDict, Field

from backend.db.firestore import get_db

router = APIRouter(prefix="/api/v2", tags=["Merchant staging"])
bearer = HTTPBearer(auto_error=False)
ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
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
    return {"id": doc.id, **{key: data.get(key) for key in ("amountPaise", "status", "version")}}


@router.get("/cases")
def cases(uid=Depends(identity)):
    workspace, _ = scope(get_db(), uid)
    docs = workspace.collection("cases").limit(50).stream()
    return {"items": [masked(doc) for doc in docs]}


def case_ref(workspace, case_id, tx=None):
    if not ID.fullmatch(case_id):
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


@firestore.transactional
def record_review(tx, db, uid, case_id, key, body):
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
    return {"id": case_id, "version": body.expectedVersion + 1}


@router.post("/cases/{case_id}/reviews")
def review(case_id: str, body: Review, uid=Depends(identity),
           idempotency_key: str = Header(pattern=r"^[a-zA-Z0-9-]{16,64}$")):
    db = get_db()
    return record_review(db.transaction(), db, uid, case_id, idempotency_key, body)
