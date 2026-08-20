"""
ocsp/main.py — FastAPI OCSP Responder with ML-based DoS mitigation.

Middleware pipeline per request:
  1. Extract real client IP (honouring X-Forwarded-For from Nginx)
  2. Check Redis rate limit (block at 100 req/min per IP)
  3. Extract traffic features → run ML classifier → block if DDoS detected
  4. Process OCSP request
  5. Background task: log request metadata
"""

import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import List

from fastapi import BackgroundTasks, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from ml_model import log_attack, predict_traffic
from rate_limiter import check_rate_limit
from responder import OCSPResponder

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ── State shared across requests ───────────────────────────────────────────────
request_stats: dict = {"total": 0, "blocked": 0, "ddos_detected": 0}
responder = OCSPResponder()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Pre-warm the ML model at startup to avoid cold-start latency."""
    from ml_model import _load_models
    try:
        _load_models()
        logger.info("ML model pre-loaded.")
    except Exception as exc:
        logger.warning("ML model pre-load failed: %s — will train on first request", exc)
    yield


app = FastAPI(
    title="PQ-PKI OCSP Responder",
    description="Post-Quantum OCSP service with ML-based DoS mitigation",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Pydantic schemas ───────────────────────────────────────────────────────────

class BatchRequest(BaseModel):
    serials: List[str]


# ── Helpers ───────────────────────────────────────────────────────────────────

def _get_client_ip(request: Request) -> str:
    """Extract real client IP, honoring X-Forwarded-For from Nginx."""
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _build_traffic_features(request: Request, count: int) -> dict:
    """Approximate traffic features from request metadata."""
    return {
        "requests_per_second": float(count) / 60.0,  # rough estimate from rate counter
        "unique_ips": 1,
        "avg_latency_ms": 5.0,
        "payload_size_bytes": int(request.headers.get("content-length", 256) or 256),
        "burst_flag": 1 if count > 80 else 0,
        "time_of_day": datetime.now(timezone.utc).hour,
    }


def _log_request(ip: str, serial: str, latency_ms: float, classification: str) -> None:
    """Background task: append request info to the log."""
    ts = datetime.now(timezone.utc).isoformat()
    logger.info("OCSP | ts=%s ip=%s serial=%s latency=%.2fms class=%s",
                ts, ip, serial, latency_ms, classification)


# ── Middleware: rate limiting + ML DoS detection ──────────────────────────────

@app.middleware("http")
async def security_middleware(request: Request, call_next):
    """Apply rate limiting and ML-based DoS detection to every request."""
    ip = _get_client_ip(request)
    request_stats["total"] += 1

    # ── 1. Redis rate limit check ─────────────────────────────────────────────
    allowed, remaining = check_rate_limit(ip)
    if not allowed:
        request_stats["blocked"] += 1
        return Response(
            content='{"detail":"Rate limit exceeded"}',
            status_code=429,
            headers={
                "Content-Type": "application/json",
                "Retry-After": "60",
                "X-RateLimit-Remaining": "0",
            },
        )

    # ── 2. ML DoS detection ───────────────────────────────────────────────────
    MAX_REQUESTS = 100
    features = _build_traffic_features(request, MAX_REQUESTS - remaining)
    classification, confidence = predict_traffic(features)
    if classification == "DDoS" and confidence > 0.75:
        request_stats["ddos_detected"] += 1
        log_attack(ip, classification, datetime.now(timezone.utc).isoformat())
        return Response(
            content='{"detail":"Traffic blocked: DDoS detected"}',
            status_code=429,
            headers={"Content-Type": "application/json"},
        )

    response = await call_next(request)
    response.headers["X-Traffic-Class"] = classification
    response.headers["X-RateLimit-Remaining"] = str(remaining)
    return response


# ── Endpoints ─────────────────────────────────────────────────────────────────

@app.get("/ocsp/{serial}", summary="Check certificate status")
async def ocsp_check(
    serial: str, request: Request, background_tasks: BackgroundTasks
):
    """Return a Dilithium3-signed OCSP response for the given serial number."""
    ip = _get_client_ip(request)
    t0 = time.perf_counter()

    try:
        ocsp_response = responder.check_status(serial)
    except Exception as exc:
        logger.error("OCSP check error: %s", exc)
        raise HTTPException(status_code=500, detail=str(exc))

    latency_ms = (time.perf_counter() - t0) * 1000
    background_tasks.add_task(_log_request, ip, serial, latency_ms, "Normal")
    return ocsp_response


@app.get("/ocsp/status", summary="OCSP responder health and statistics")
async def ocsp_status():
    """Return service health metrics and request statistics."""
    return {
        "service": "pq-ocsp",
        "status": "healthy",
        "responder_id": "PQ-PKI OCSP Responder v1",
        "signing_algorithm": "Dilithium3",
        "stats": request_stats,
    }


@app.post("/ocsp/batch", summary="Batch OCSP status check")
async def ocsp_batch(body: BatchRequest, request: Request):
    """Check the status of multiple certificate serials in one request."""
    ip = _get_client_ip(request)
    if len(body.serials) > 100:
        raise HTTPException(status_code=400, detail="Maximum 100 serials per batch request")

    results = []
    for serial in body.serials:
        try:
            resp = responder.check_status(serial)
            results.append(resp)
        except Exception as exc:
            results.append({"serial": serial, "status": "ERROR", "error": str(exc)})

    logger.info("Batch OCSP: ip=%s, count=%d", ip, len(body.serials))
    return {"results": results, "count": len(results)}
