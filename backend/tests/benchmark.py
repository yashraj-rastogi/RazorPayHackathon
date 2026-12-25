"""Measure the transaction layer on a local Firestore emulator only."""
import json
import os
import platform
from concurrent.futures import ThreadPoolExecutor
from math import ceil
from time import perf_counter
from uuid import uuid4

from google.cloud import firestore

from backend.routers.merchant import accept_event
from backend.services.intake import InvoiceEvent


def measure():
    if os.getenv("FIRESTORE_EMULATOR_HOST") != "127.0.0.1:8777":
        raise RuntimeError("Requires local emulator on 127.0.0.1:8777")
    db = firestore.Client(project="demo-revguard")
    uid = uuid4().hex
    workspace = db.collection("rgWorkspaces").document(uid)
    db.collection("rgMembers").document(uid).create(
        {"workspaceId": uid, "active": True, "role": "owner"})

    def submit(n):
        event = InvoiceEvent(invoiceId=f"inv{n}", eventId=f"event{n}", amountPaise=79900)
        start = perf_counter()
        try:
            accept_event(db, uid, event, uuid4().hex)
        except Exception as exc:
            return type(exc).__name__
        return (perf_counter() - start) * 1000

    result = {"python": platform.python_version(), "concurrency": 8}
    with ThreadPoolExecutor(max_workers=8) as pool:
        for phase in ("new", "replay"):
            times = list(pool.map(submit, range(100)))
            success = sorted(t for t in times if isinstance(t, float))
            result[phase] = {"requests": len(times), "errors": len(times) - len(success),
                             "ms": {f"p{p}": round(success[ceil(len(success)*p/100)-1], 2)
                                    for p in (50, 95) if success}}
    counts = {name: len(list(workspace.collection(name).stream()))
              for name in ("cases", "events", "actions", "jobs")}
    result["records"] = counts
    result["distinct_actions"] = len({doc.get("caseId") for doc in workspace.collection("actions").stream()})
    print(json.dumps(result, indent=2))
    if (any(result[p]["errors"] for p in ("new", "replay"))
            or set(counts.values()) != {100} or result["distinct_actions"] != 100):
        raise RuntimeError("Transaction or uniqueness check failed")


if __name__ == "__main__":
    measure()
