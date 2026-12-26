"""Standalone local integration suite. No production client or real tokens."""
import os
import subprocess
import sys
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from google.cloud import firestore

from backend.routers.merchant import accept_event, record_review, Review
from backend.services.intake import InvoiceEvent, advance, check_one


def main():
    if os.environ.get("FIRESTORE_EMULATOR_HOST") != "127.0.0.1:8777":
        raise RuntimeError("Requires local Firestore emulator")
    db = firestore.Client(project="demo-revguard")
    uid = uuid4().hex
    root = db.collection("rgWorkspaces").document(uid)
    member = db.collection("rgMembers").document(uid)
    member.create({"workspaceId": uid, "role": "owner", "active": True})

    def run(fn, *args):
        return firestore.transactional(fn)(db.transaction(max_attempts=10), *args)

    def deliver(key, amount=79900):
        event = InvoiceEvent(eventId=key, invoiceId="inv1", amountPaise=amount)
        return accept_event(db, uid, event, uuid4().hex)

    with ThreadPoolExecutor(max_workers=50) as pool:
        results = list(pool.map(deliver, ["same"] * 50))
    assert all(result == {"caseId": "test-inv1", "outcome": "RESERVED"} for result in results)
    assert deliver("second")["outcome"] == "ALREADY_TRACKED"
    for key in ("same", "changed"):
        try:
            deliver(key, 1)
        except HTTPException as exc:
            assert exc.status_code == 409
        else:
            raise AssertionError("conflicting amount accepted")
    for name, count in {"cases": 1, "events": 2, "actions": 1, "jobs": 1}.items():
        assert len(list(root.collection(name).stream())) == count
    case = root.collection("cases").document("test-inv1")
    audit = case.collection("audit")
    assert len(list(audit.stream())) == 2
    job = next(root.collection("jobs").stream()).reference

    def worker(*args):
        return advance(db, root, job.id, *args)

    with ThreadPoolExecutor(max_workers=5) as pool:
        leases = list(pool.map(lambda _: worker(), range(5)))
    assert leases.count(None) == 4
    first = next(filter(bool, leases))
    past = datetime(2000, 1, 1, tzinfo=timezone.utc)
    job.update({"until": past})
    second = worker()
    assert second and not worker(first)
    assert worker(second, False) == "READY"
    assert not worker()
    job.update({"due": past})
    third = worker()
    assert third and worker(third, False) == "REVIEW"
    assert not worker()
    for _ in range(2):
        run(record_review, db, uid, case.id, "r"*16,
            Review(expectedVersion=1, reason="checked"), uuid4().hex)
    assert case.get().get("version") == 2
    assert len(list(audit.stream())) == 8
    another = InvoiceEvent(eventId="third", invoiceId="inv2", amountPaise=100)
    accept_event(db, uid, another, uuid4().hex)
    def worker_pass():
        return json.loads(subprocess.check_output(
            [sys.executable, "-m", "backend.review_worker"],
            env={**os.environ, "RG_TEST_WORKSPACE": uid}))

    assert worker_pass() == {"DONE": 1}
    assert worker_pass() == {}
    assert root.collection("jobs").document("test-inv2-check-1").get().get("state") == "DONE"
    assert check_one(db, root, "test-inv2-check-1") is None
    member.update({"role": "operator"})
    try:
        deliver("denied")
    except HTTPException as exc:
        assert exc.status_code == 403
    else:
        raise AssertionError("operator created event")
    from backend.tests.test_razorpay_test import exercise_provider
    member.update({"role": "owner"})
    exercise_provider(db, root)
    from backend.tests.test_receiver import exercise_receiver
    exercise_receiver(db, uuid4().hex)
    from backend.routers.merchant import totals, page_cases, projected_totals
    assert projected_totals(root) == totals(root)
    empty = dict(quantity=0, paise=0)
    assert totals(root) == dict(review=empty, pending=empty, cases=3, synthetic=2, providerPaise=79900, reminderPaise=0, unmatched=1)
    large = db.collection("rgWorkspaces").document(uuid4().hex)
    assert not page_cases(large, None)["items"]
    for offset in range(0, 1001, 400):
        batch = db.batch()
        for n in range(offset, min(offset + 400, 1001)):
            batch.create(large.collection("cases").document(f"test-{n:04d}"),
                         {"source": "synthetic", "amountPaise": 79900, "version": 1})
        batch.commit()
    large.collection("settlements").document("sample").create(
        {"amountPaise": 12300, "source": "reminder"})
    cursor = None
    seen = []
    while True:
        page = page_cases(large, cursor)
        seen.extend(row["id"] for row in page["items"])
        cursor = page["nextCursor"]
        if not cursor:
            break
    assert seen == [f"test-{n:04d}" for n in range(1001)]
    assert totals(large) == dict(review=empty, pending=empty, cases=1001, synthetic=1001, providerPaise=0,
                                 reminderPaise=12300, unmatched=0)
    for name, status, value in [("a", "REVIEW", 99900), ("b", "RETRY_PENDING", 12300),
                                ("c", "REVIEW", 100), ("d", "PROVIDER_PAID", 30000)]:
        large.collection("cases").document("z-" + name).create(
            dict(status=status, amountPaise=value, source="razorpay_test"))
    snapshot = totals(large)
    assert snapshot["review"] == dict(quantity=2, paise=100000)
    assert snapshot["pending"] == dict(quantity=1, paise=12300)
    assert snapshot["providerPaise"] == 0
    print("PASS: 1001 cases across 21 pages, independent workspace totals")
    print("PASS: 50 deliveries, distinct event, conflicts, leases, retries, audit, roles")


if __name__ == "__main__":
    main()
