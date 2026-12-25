"""Isolated test webhook service. Do not mount backend.main here."""
import logging
import os
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request, Response

from backend.routers import razorpay_test as rp

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)
log = logging.getLogger("uvicorn.error")


def configured():
    if (os.getenv("FIRESTORE_EMULATOR_HOST") or not os.getenv("FIREBASE_CREDENTIALS_JSON")
            or not os.getenv("RG_TEST_KEY_ID") or not os.getenv("RG_TEST_KEY_SECRET")):
        raise HTTPException(503)
    rp.settings()


@app.get("/health")
def health():
    configured()
    return {"status": "configured"}


@app.post("/api/v2/webhooks/razorpay-test")
async def callback(request: Request):
    configured()
    request.state.request_id = uuid4().hex
    headers = {"X-Request-ID": request.state.request_id, "Cache-Control": "no-store"}
    try:
        result = await rp.webhook(request)
    except HTTPException as exc:
        return Response(status_code=exc.status_code, headers=headers)
    except Exception:
        log.error("Test callback storage or processing failure ref=%s", request.state.request_id)
        return Response(status_code=503, headers=headers)
    log.info("Test callback result=%s ref=%s", result["result"], request.state.request_id)
    return Response(status_code=200, headers=headers)
