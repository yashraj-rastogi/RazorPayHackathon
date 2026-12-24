from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from backend.main import app
from backend.routers import merchant as m

client = TestClient(app)
headers = {"Authorization": "Bearer fixture", "Idempotency-Key": "a" * 16}
body = {"expectedVersion": 1, "reason": "Checked balance"}
url = "/api/v2/cases/"


@pytest.fixture
def store(monkeypatch):
    monkeypatch.setenv("APP_ENV", "staging")
    monkeypatch.setenv("FIRESTORE_PROJECT_ID", "fixture")
    monkeypatch.delenv("FIRESTORE_EMULATOR_HOST", raising=False)
    claims = dict(sub="user", iss="https://securetoken.google.com/fixture", aud="fixture",
                  auth_time=1, email_verified=True, firebase={"sign_in_provider": "password"})
    monkeypatch.setattr(m, "verify_firebase_token", lambda *a, **kw: claims)
    data = {"rgMembers/user": dict(active=True, role="operator", workspaceId="a"),
            "rgWorkspaces/a/cases/first": dict(version=1, amountPaise=79900, phone="hidden"),
            "rgWorkspaces/b/cases/second": dict(version=1)}

    class Ref:
        def __init__(self, path):
            self.path = path
            self.id = path.split("/")[-1]
            self.reference = self
            self.exists = path in data

        def collection(self, name):
            return Ref(self.path + "/" + name)

        document = collection

        def get(self, name=None, transaction=None):
            return data[self.path][name] if name else self

        def to_dict(self):
            return data.get(self.path)

        def order_by(self, field):
            return self

        def limit(self, size):
            return self

        def stream(self):
            return [Ref(p) for p in data if p.rpartition("/")[0] == self.path]

    db = MagicMock()
    db.collection.side_effect = Ref
    tx = db.transaction.return_value
    tx.create.side_effect = lambda ref, value: data.update({ref.path: value})
    tx.update.side_effect = lambda ref, value: data[ref.path].update(value)
    monkeypatch.setattr(m, "get_db", lambda: db)
    monkeypatch.setattr(m.firestore, "transactional", lambda fn: fn)
    return claims, data["rgMembers/user"], data


@pytest.mark.parametrize("field,value,status", [
    ("iss", "wrong", 401), ("aud", "other", 401), ("sub", "a/b", 401),
    ("email_verified", False, 403), ("auth_time", 10**12, 401)])
def test_claims(store, field, value, status):
    store[0][field] = value
    response = client.get("/api/v2/me", headers=headers)
    assert response.status_code == status
    assert response.headers["cache-control"] == "no-store"
    assert response.json()["requestId"] == response.headers["x-request-id"]


def test_access(store, monkeypatch):
    assert client.get("/api/v2/me").status_code == 401
    assert client.get("/api/v2/me", headers=headers).json()["role"] == "operator"
    store[1]["active"] = False
    assert client.get(url+"first", headers=headers).status_code == 403
    monkeypatch.setenv("VERCEL_ENV", "production")
    assert client.get("/api/v2/me", headers=headers).status_code == 503


def test_isolation(store):
    for workspace, own, other in [("a", "first", "second"), ("b", "second", "first")]:
        store[1]["workspaceId"] = workspace
        items = client.get(url[:-1], headers=headers).json()["items"]
        assert [x["id"] for x in items] == [own]
        assert "phone" not in client.get(url+own, headers=headers).json()
        assert client.get(url+other, headers=headers).status_code == 404
        assert client.post(url+other+"/reviews", headers=headers, json=body).status_code == 404
    assert len(store[2]) == 3


def test_review(store):
    path = url+"first/reviews"
    store[1]["role"] = "viewer"
    assert client.post(path, headers=headers, json=body).status_code == 403
    store[1]["role"] = "owner"
    assert client.post(path, headers=headers, json={**body, "workspaceId": "b"}).status_code == 422
    for _ in range(2):
        assert client.post(path, headers=headers, json=body).json()["version"] == 2
    assert len(store[2]) == 5
    assert client.post(path, headers=headers, json={**body, "reason": "different"}).status_code == 409
    assert client.post(path, headers={**headers, "Idempotency-Key": "b"*16}, json=body).status_code == 409


def test_report_index_fallback(monkeypatch):
    workspace = MagicMock()
    collections = {name: MagicMock() for name in ("cases", "settlements", "reconciliation")}
    workspace.collection.side_effect = collections.get
    monkeypatch.setattr(m.firestore, "Query", lambda collection: collection)
    collections["reconciliation"].count.return_value.get.return_value = [[MagicMock(value=2)]]

    def docs(name, values):
        query = collections[name].select.return_value.limit.return_value
        query.stream.return_value = [MagicMock(to_dict=lambda row=row: row) for row in values]

    docs("cases", [dict(source="synthetic", status="REVIEW", amountPaise=999),
                   dict(source="razorpay_test", status="REVIEW", amountPaise=200),
                   dict(source="razorpay_test", status="RETRY_PENDING", amountPaise=300)])
    docs("settlements", [dict(source="provider", amountPaise=400)])
    monkeypatch.setattr(m, "indexed_totals", MagicMock(side_effect=m.FailedPrecondition("private")))
    assert m.totals(workspace) == dict(cases=3, synthetic=1, providerPaise=400, reminderPaise=0,
        review=dict(quantity=1, paise=200), pending=dict(quantity=1, paise=300), unmatched=2)
    docs("cases", [dict(source="synthetic")] * 501)
    with pytest.raises(m.HTTPException) as error:
        m.totals(workspace)
    assert error.value.detail == "report_index_required"
