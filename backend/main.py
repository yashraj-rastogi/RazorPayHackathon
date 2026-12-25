"""Public diagnostics and explicitly local-only v1 operations."""
import os
import json
import logging
from time import perf_counter
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend import config
from backend.routers import razorpay_test
from backend.db import firestore
from backend.routers import cases, dashboard, events, metrics, simulate, webhooks, merchant

request_log = logging.getLogger("revguard.requests")
request_log.setLevel(logging.INFO)
if not request_log.hasHandlers():
    request_log.addHandler(logging.StreamHandler())

app = FastAPI(
    title="RevGuard API",
    description="Recovery operations require an explicitly enabled local sandbox.",
    version="1.0.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    swagger_ui_oauth2_redirect_url="/api/docs/oauth2-redirect",
    redoc_url=None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in config.CORS_ORIGINS],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization", "Idempotency-Key"],
)


def require_sandbox():
    # Until tenant auth lands, neither previews nor production may use legacy data.
    if (config.APP_ENV != "development" or os.getenv("ENABLE_LOCAL_SANDBOX") != "1"
            or os.getenv("VERCEL") or os.getenv("VERCEL_ENV")):
        raise HTTPException(403, "Local sandbox only.")


for router in (events, cases, dashboard, webhooks, metrics, simulate):
    app.include_router(router.router, dependencies=[Depends(require_sandbox)])


@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    if (isinstance(exc, razorpay_test.ProbeError)
            and request.url.path in ("/api/v2/integrations/razorpay-test", "/api/v2/integrations/razorpay-test/lookup",
                                     "/api/v2/integrations/razorpay-test/sync")):
        request.state.probe_code = exc.detail
        if hasattr(exc, "probe"):
            request.state.probe = exc.probe
    if request.url.path == "/api/v2/report" and exc.detail == "report_index_required":
        request.state.probe_code = "report_index_required"
    # Older handlers can include provider responses in exception details.
    messages = {
        400: "Request could not be processed.",
        403: "Local sandbox only.",
        404: "Requested resource not found.",
        405: "Method not allowed.",
        409: "State changed. Refresh and retry.",
    }
    return JSONResponse({"detail": messages.get(exc.status_code, "Request failed.")},
                        status_code=exc.status_code, headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def invalid_input(request: Request, exc: RequestValidationError):
    return JSONResponse({"detail": "Invalid request data."}, status_code=422)


@app.exception_handler(Exception)
async def unavailable(request: Request, exc: Exception):
    return JSONResponse({"detail": "Service unavailable."}, status_code=503)


@app.get("/health", include_in_schema=False)
@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "revguard-api"}


@app.get("/api/ready")
def readiness():
    """Check Firestore access only. An absent probe document is a valid read."""
    headers = {"Cache-Control": "no-store"}
    try:
        configured = any(os.getenv(key) for key in (
            "FIREBASE_CREDENTIALS_JSON", "FIREBASE_SERVICE_ACCOUNT_KEY",
            "GOOGLE_APPLICATION_CREDENTIALS", "FIRESTORE_EMULATOR_HOST",
        ))
        if not configured:
            return JSONResponse({"status": "not_ready"}, status_code=503, headers=headers)
        firestore.get_db().collection("_health").document("probe").get(timeout=2, retry=None)
    except Exception:
        return JSONResponse({"status": "not_ready"}, status_code=503, headers=headers)
    return JSONResponse({"status": "ready"}, headers=headers)


app.include_router(merchant.router)
app.include_router(razorpay_test.router)


@app.middleware("http")
async def merchant_response(request: Request, call_next):
    started = perf_counter()
    merchant_route = request.url.path.startswith("/api/v2/")
    if not merchant_route and request.url.path not in ("/api/ready", "/api/health", "/health"):
        return await call_next(request)
    request_id = uuid4().hex
    request.state.request_id = request_id
    try:
        response = await call_next(request)
    except Exception:
        response = JSONResponse({}, status_code=503)
    if merchant_route and response.status_code >= 400:
        codes = {400: "invalid_request", 401: "unauthenticated", 403: "access_denied", 404: "not_found",
                 405: "method_not_allowed", 409: "conflict", 422: "invalid_request"}
        response = JSONResponse(
            {"code": getattr(request.state, "probe_code", codes.get(response.status_code, "unavailable")),
             "requestId": request_id,
             **({"probe": request.state.probe} if hasattr(request.state, "probe") else {})},
            status_code=response.status_code,
            headers={k: v for k, v in response.headers.items() if k.startswith("access-control-")},
        )
        if response.status_code == 401:
            response.headers["WWW-Authenticate"] = "Bearer"
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Request-ID"] = request_id
    elapsed = round((perf_counter() - started) * 1000, 2)
    # Use a registered route template only. Never log user paths, headers or payloads.
    record = {"event": "revguard.request", "request_id": request_id,
              "route": getattr(request.scope.get("route"), "path", "unmatched"),
              "status": response.status_code, "duration_ms": elapsed}
    if getattr(request.state, "probe_code", None):
        record["probe_code"] = request.state.probe_code
    level = logging.WARNING if response.status_code >= 500 or elapsed >= 2000 else logging.INFO
    request_log.log(level, json.dumps(record, separators=(",", ":")))
    return response
