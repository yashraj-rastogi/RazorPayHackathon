import hmac
import json
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from backend.main import app
from backend.routers import razorpay_test as rp

URL = "/api/v2/webhooks/razorpay-test"
ENV = {"APP_ENV": "staging", "VERCEL_ENV": "preview", "FIRESTORE_PROJECT_ID": "demo",
       "RG_TEST_ACCOUNT_ID": "acc_Example", "RG_TEST_WORKSPACE": "demoA",
       "RG_TEST_KEY_ID": "rzp_test_Example", "RG_TEST_KEY_SECRET": "fixture",
       "RG_TEST_WEBHOOK_SECRET": "fixture-hook"}
invoice = dict(id="inv_A", subscription_id="sub_A", status="paid", currency="INR",
               amount=79900, amount_paid=79900, amount_due=0, payment_id="pay_A")
payment = dict(id="pay_A", invoice_id="inv_A", currency="INR", amount=79900, status="captured")


def delivery(kind, key, **extra):
    payload = {"subscription": {"entity": {"id": "sub_A"}}}
    if kind == "charged":
        payload["payment"] = {"entity": payment}
    raw = json.dumps({"event": "subscription." + kind, "account_id": "acc_Example",
                      "payload": payload, **extra}).encode()
    sig = hmac.digest(b"fixture-hook", raw, "sha256").hex()
    return raw, {"X-Razorpay-Signature": sig, "X-Razorpay-Event-Id": key}


@pytest.mark.parametrize("change", [{"APP_ENV": "production"}, {"VERCEL_ENV": "production"},
                                    {"RG_TEST_WEBHOOK_SECRET": ""}, {"RG_TEST_KEY_ID": "rzp_live_invalid"}])
def test_disabled(change):
    with patch.dict("os.environ", {**ENV, **change}):
        assert TestClient(app).post(URL).status_code == 503


def test_reject():
    with patch.dict("os.environ", ENV):
        client = TestClient(app)
        raw, headers = delivery("pending", "abc")
        assert client.post(URL, content=raw+b" ", headers=headers).status_code == 403
        for extra in ({"mode": "live"}, {"account_id": "acc_Other"}):
            raw, headers = delivery("pending", "abc", **extra)
            assert client.post(URL, content=raw, headers=headers).status_code == 403
        raw, headers = delivery("pending", "")
        assert client.post(URL, content=raw, headers=headers).status_code == 400


@pytest.mark.parametrize("change", [{"amount": 12}, {"currency": "USD"}, {"payment_id": "pay_B"},
                                    {"amount_due": 1}, {"subscription_id": "sub_B"}])
def test_mismatch(change):
    with patch.object(rp, "fetch", return_value={**invoice, **change}):
        assert rp.resolve(None, "subscription.charged", "sub_A", payment) is None


def test_ambiguous():
    with patch.object(rp, "fetch", side_effect=[{"id": "sub_A", "status": "halted"},
                                               {"items": [{"status": "issued"}]*2}]):
        assert rp.resolve(None, "subscription.halted", "sub_A", {}) is None


def exercise_provider(db, workspace):
    client = TestClient(app)
    outstanding = dict(invoice, status="issued", amount_due=79900, amount_paid=0, payment_id=None)
    with (patch.dict("os.environ", {**ENV, "RG_TEST_WORKSPACE": workspace.id}),
          patch.object(rp, "get_db", return_value=db),
          patch.object(rp, "fetch") as fetch):
        def send(kind, key, expected):
            raw, headers = delivery(kind, key)
            response = client.post(URL, content=raw, headers=headers)
            assert response.json() == {"result": expected}, response.text

        from backend.routers import merchant
        from types import SimpleNamespace

        def sync(status):
            fetch.side_effect = [{"id": "sub_A", "status": status}, {"items": [outstanding]}]
            with patch.object(merchant, "get_db", return_value=db), patch.dict("os.environ", {"RG_TEST_WEBHOOK_SECRET": ""}):
                return merchant.sync_subscription(merchant.SubscriptionLookup(subscriptionId="sub_A"),
                    SimpleNamespace(state=SimpleNamespace(request_id="fixture")), workspace.id)

        assert sync("pending") == {"result": "IMPORTED", "status": "RETRY_PENDING"}
        assert sync("pending")["result"] == "UNCHANGED"
        assert sync("halted") == {"result": "UPDATED", "status": "REVIEW"}
        assert not list(workspace.collection("settlements").stream())
        assert not list(workspace.collection("events").where("subscriptionId", "==", "sub_A").stream())
        for status, expected in [("pending", "RETRY_PENDING"), ("halted", "REVIEW")]:
            fetch.side_effect = [{"id": "sub_A", "status": status}, {"items": [outstanding]}]
            send(status, status, expected)
        fetch.side_effect = [invoice, invoice]
        send("charged", "paid", "PROVIDER_PAID")
        send("charged", "paid", "PROVIDER_PAID")
        send("charged", "paid2", "ALREADY_PAID")
        fetch.side_effect = [{"id": "sub_A", "status": "pending"}, {"items": [outstanding]}]
        send("pending", "late", "ALREADY_PAID")
        fetch.side_effect = [dict(invoice, amount=1)]
        send("charged", "wrong", "UNMATCHED")
        assert len(list(workspace.collection("settlements").stream())) == 1
        assert len(list(workspace.collection("reconciliation").stream())) == 1
        case = workspace.collection("cases").document("rzp-acc_Example-inv_A")
        assert case.get().get("status") == "PROVIDER_PAID"
        assert sync("pending") == {"result": "UNCHANGED", "status": "PROVIDER_PAID"}
        assert len(list(case.collection("audit").stream())) == 7


def test_owner_probe():
    from backend.routers import merchant
    from types import SimpleNamespace
    with (patch.dict("os.environ", ENV), patch.object(merchant, "get_db"),
          patch.object(merchant, "scope") as scope, patch.object(rp, "fetch") as fetch):
        for tenant, role in [("demoA", "viewer"), ("demoB", "owner")]:
            scope.return_value = SimpleNamespace(id=tenant), role
            with pytest.raises(rp.HTTPException) as denied:
                merchant.check_razorpay("fixture")
            with pytest.raises(rp.HTTPException) as denied:
                merchant.sync_subscription(merchant.SubscriptionLookup(subscriptionId="sub_A"), None, "fixture")
            assert denied.value.status_code == 403
        fetch.assert_not_called()
        scope.return_value = SimpleNamespace(id="demoA"), "owner"
        fetch.return_value = {"items": [{"private": "not returned"}]}
        assert merchant.check_razorpay("fixture") == {"mode": "test", "subscriptions": "reachable"}


def test_existing_preview_pair_without_webhook_configuration():
    legacy = {"APP_ENV": "staging", "VERCEL_ENV": "preview", "FIRESTORE_PROJECT_ID": "demo",
              "RAZORPAY_KEY_ID": "rzp_test_Example", "RAZORPAY_KEY_SECRET": "fixture",
              "RAZORPAY_WEBHOOK_SECRET": "old-hook"}
    with patch.dict("os.environ", legacy, clear=True):
        assert rp.probe_settings() == ("demoA", ("rzp_test_Example", "fixture"))
        with pytest.raises(rp.HTTPException):
            rp.settings()
        with patch.dict("os.environ", ENV):
            assert rp.settings()[2] == ("rzp_test_Example", "fixture")
        with patch.dict("os.environ", {"RG_TEST_KEY_ID": "rzp_test_Other",
                                       "RG_TEST_KEY_SECRET": "dedicated"}):
            assert rp.probe_settings()[1] == ("rzp_test_Other", "dedicated")


@pytest.mark.parametrize("change", [
    {"VERCEL_ENV": "production"}, {"APP_ENV": "production"},
    {"RAZORPAY_KEY_ID": "rzp_live_Example"}, {"RAZORPAY_KEY_SECRET": ""},
    {"RG_TEST_KEY_ID": "rzp_test_Other"}, {"RG_TEST_KEY_SECRET": "partial"},
    {"RG_TEST_KEY_ID": "rzp_live_Example", "RG_TEST_KEY_SECRET": "invalid"},
])
def test_unsafe_or_partial_pair_is_rejected(change):
    with patch.dict("os.environ", {"APP_ENV": "staging", "VERCEL_ENV": "preview",
                                  "FIRESTORE_PROJECT_ID": "demo",
                                  "RAZORPAY_KEY_ID": "rzp_test_Example",
                                  "RAZORPAY_KEY_SECRET": "fixture", **change}, clear=True):
        with pytest.raises(rp.HTTPException) as exc:
            rp.probe_settings()
        assert exc.value.status_code == 503


@pytest.mark.parametrize("status,code", [(401, "both_rejected"), (403, "subscriptions_denied"),
                                         (429, "rate_limited"), (500, "provider_error")])
def test_probe_error_is_sanitized(status, code):
    from backend.routers import merchant
    from types import SimpleNamespace

    app.dependency_overrides[merchant.identity] = lambda: "fixture"
    try:
        with (patch.dict("os.environ", ENV), patch.object(merchant, "get_db"),
              patch.object(merchant, "scope", return_value=(SimpleNamespace(id="demoA"), "owner")),
              patch.object(rp.requests, "get") as get):
            get.return_value.status_code = status
            get.return_value.text = "private provider data"
            result = TestClient(app).get("/api/v2/integrations/razorpay-test")
            assert result.status_code == 503
            expected = {"code": code, "requestId": result.headers["x-request-id"]}
            if status == 401:
                expected["probe"] = {"source": "RG_TEST_KEY_ID", "suffix": "mple"}
                assert get.call_args.args[0].endswith("/payments")
            assert get.call_count == (2 if status == 401 else 1)
            assert result.json() == expected
            assert result.headers["cache-control"] == "no-store"
    finally:
        del app.dependency_overrides[merchant.identity]


def test_preview_whitespace():
    with patch.dict("os.environ", {**ENV, "RG_TEST_KEY_ID": " rzp_test_Example\n",
                                  "RG_TEST_KEY_SECRET": "fixture\r\n"}):
        assert rp.probe_settings()[1] == ("rzp_test_Example", "fixture")


@pytest.mark.parametrize("secret,expected", [
    ("fixture", "subscriptions_only"), ('"fixture"', "secret_format")])
def test_compare_same_pair_only(secret, expected):
    from backend.routers import merchant
    from types import SimpleNamespace
    env = {"VERCEL_ENV": "preview", "APP_ENV": "staging", "FIRESTORE_PROJECT_ID": "demo",
           "RAZORPAY_KEY_ID": "rzp_test_Example", "RAZORPAY_KEY_SECRET": secret}
    with (patch.dict("os.environ", env, clear=True), patch.object(merchant, "get_db"),
          patch.object(merchant, "scope", return_value=(SimpleNamespace(id="demoA"), "owner")),
          patch.object(rp, "fetch", side_effect=[rp.ProbeError("credentials_rejected"),
                                                {"items": [{"private": "hidden"}]}]) as fetch):
        with pytest.raises(rp.ProbeError) as failure:
            merchant.check_razorpay("fixture")
        assert failure.value.detail == expected
        assert failure.value.probe == {"source": "RAZORPAY_KEY_ID", "suffix": "mple"}
        assert fetch.call_count == (1 if expected == "secret_format" else 2)
        assert all(call.args[0] == ("rzp_test_Example", secret) for call in fetch.call_args_list)


@pytest.mark.parametrize("role,workspace", [("viewer", "demoA"), ("operator", "demoA"), ("owner", "other")])
def test_lookup_denies_unassigned_roles(role, workspace):
    from backend.routers import merchant
    from types import SimpleNamespace
    with (patch.dict("os.environ", ENV), patch.object(merchant, "get_db"),
          patch.object(merchant, "scope", return_value=(SimpleNamespace(id=workspace), role)),
          patch.object(rp, "fetch") as fetch):
        with pytest.raises(rp.HTTPException) as error:
            merchant.lookup_subscription(merchant.SubscriptionLookup(subscriptionId="sub_A"), "u")
        assert error.value.status_code == 403
        fetch.assert_not_called()


@pytest.mark.parametrize("configured", [True, False])
def test_lookup_filters_events_and_private_fields(configured):
    from backend.routers import merchant
    from unittest.mock import MagicMock
    workspace = MagicMock(id="demoA")
    items = [MagicMock() for _ in range(3)]
    for row, account, kind in zip(items, ["acc_Example", "acc_Example", "acc_Other"],
                                  ["subscription.pending", "subscription.pending", "subscription.charged"]):
        row.to_dict.return_value = dict(account=account, kind=kind)
    workspace.collection.return_value.where.return_value.select.return_value.stream.return_value = items
    env = ENV if configured else {**ENV, "RG_TEST_WEBHOOK_SECRET": ""}
    with (patch.dict("os.environ", env), patch.object(merchant, "get_db"),
          patch.object(merchant, "scope", return_value=(workspace, "owner")),
          patch.object(rp, "fetch", return_value=dict(id="sub_A", status="pending", email="private")) as fetch):
        result = merchant.lookup_subscription(merchant.SubscriptionLookup(subscriptionId="sub_A"), "u")
        assert result == {"status": "pending", "webhookConfigured": configured,
                          "received": ["subscription.pending"] if configured else []}
        fetch.assert_called_once_with(("rzp_test_Example", "fixture"), "subscriptions/sub_A")
        if not configured:
            workspace.collection.assert_not_called()
