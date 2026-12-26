"""Run a bounded pass over one workspace's synthetic review jobs."""
import json
import os
import re
from collections import Counter

from google.cloud import firestore
from google.cloud.firestore_v1.base_query import FieldFilter
from google.oauth2.service_account import Credentials

from backend.services.intake import check_one


def run(db, workspace):
    results = Counter()
    for state, field in (("LEASED", "until"), ("READY", "due")):
        # Query only active jobs. The claim rechecks eligibility against server time.
        now = workspace.get().read_time
        jobs = workspace.collection("jobs").where(
            filter=FieldFilter("state", "==", state))
        for job in jobs.stream():
            if job.get(field) > now or not re.fullmatch(
                    r"test-[A-Za-z0-9-]{1,80}-check-1", job.id):
                continue
            results[check_one(db, workspace, job.id) or "skipped"] += 1
            if results.total() >= 25:
                return results
    return results


def main():
    name = os.environ["RG_TEST_WORKSPACE"]
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", name):
        raise SystemExit("Invalid workspace")
    host = os.getenv("FIRESTORE_EMULATOR_HOST")
    if host == "127.0.0.1:8777":
        db = firestore.Client(project="demo-revguard")
    elif not host and os.getenv("APP_ENV") == "staging":
        info = json.loads(os.environ["FIREBASE_CREDENTIALS_JSON"])
        project = os.environ["FIRESTORE_PROJECT_ID"]
        if info.get("project_id") != project:
            raise SystemExit("Staging project mismatch")
        db = firestore.Client(project=project, credentials=Credentials.from_service_account_info(info))
    else:
        raise SystemExit("Requires local emulator or staging")
    print(json.dumps(run(db, db.collection("rgWorkspaces").document(name))))


if __name__ == "__main__":
    main()
