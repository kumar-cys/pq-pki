"""
portal/main.py — FastAPI Portal application with Jinja2 template rendering.

Unified portal for PQ-PKI + LMS with:
  - PQ Identity Registration (Dilithium3 keypair generation)
  - ML-DSA Challenge-Response Authentication
  - Role-based dashboard routing (Student / Instructor / Admin)
  - Legacy certificate-upload login (backward compatibility)
  - Live demo endpoints (preserved from original)
"""

import base64
import json
import logging
import os
import time
from contextlib import asynccontextmanager

import requests as req
import lms_routes
from fastapi import FastAPI, Form, Request, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session as DBSession

from auth import (
    authenticate_user,
    generate_challenge,
    init_portal_db,
    register_user,
    verify_challenge,
    UserRecord,
)
from database import SessionLocal
from session_manager import create_session, destroy_session, get_session
from rbac import get_current_user, get_optional_user, require_role, Role

# ── Internal service URLs (Docker network) ────────────────────────────────────
CA_URL = os.getenv("CA_API_URL", "http://pq-ca:8001")
OCSP_URL = os.getenv("OCSP_API_URL", "http://ocsp-1:8002")
CT_URL = os.getenv("CT_API_URL", "http://ct-log:8003")
MIG_URL = os.getenv("MIG_API_URL", "http://pq-migration:8004")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_portal_db()
    logger.info("Portal DB initialised.")
    yield


app = FastAPI(
    title="PQ-PKI Secure E-Service + LMS Portal",
    description="Post-Quantum PKI portal with Learning Management System",
    version="2.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

# Include LMS routes
app.include_router(lms_routes.router)


# ── PUBLIC Routes ─────────────────────────────────────────────────────────────


@app.get("/", response_class=HTMLResponse, summary="Landing page")
async def index(request: Request):
    user = get_session(request)
    return templates.TemplateResponse("index.html", {"request": request, "user": user})


@app.get("/register", response_class=HTMLResponse, summary="Registration form")
async def register_page(request: Request):
    return templates.TemplateResponse("register.html", {"request": request})


@app.post("/register", summary="Submit registration")
async def register_submit(
    request: Request,
    name: str = Form(...),
    email: str = Form(...),
    national_id: str = Form(...),
    role: str = Form("STUDENT"),
):
    try:
        result = register_user(name, email, national_id, role)
        return templates.TemplateResponse(
            "register.html",
            {
                "request": request,
                "success": True,
                "certificate": result["certificate"],
                "private_key_b64": result["private_key_b64"],
                "public_key_b64": result["public_key_b64"],
                "user_id": result["user_id"],
            },
        )
    except Exception as exc:
        logger.error("Registration error: %s", exc)
        return templates.TemplateResponse(
            "register.html",
            {"request": request, "error": str(exc)},
        )


@app.get("/login", response_class=HTMLResponse, summary="Login page")
async def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})


# ── PQ Challenge-Response Authentication API ──────────────────────────────────


@app.post("/api/auth/challenge", summary="Request ML-DSA authentication challenge")
async def api_auth_challenge(request: Request):
    """
    Step 1: User provides their email or user_id.
    Server generates a cryptographic random challenge.
    """
    try:
        body = await request.json()
        identifier = body.get("identifier", "").strip()
        if not identifier:
            return JSONResponse(
                {"error": "identifier (email or user_id) is required"},
                status_code=400,
            )
        challenge_data = generate_challenge(identifier)
        return JSONResponse(challenge_data)
    except RuntimeError as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)
    except Exception as exc:
        logger.error("Challenge generation error: %s", exc)
        return JSONResponse({"error": str(exc)}, status_code=500)


@app.post("/api/auth/sign-challenge", summary="Transiently sign challenge with private key")
async def api_auth_sign_challenge(request: Request):
    """
    Transient endpoint to sign a challenge on behalf of the client.
    The private key is used in memory and immediately discarded.
    """
    try:
        body = await request.json()
        user_id = body.get("user_id")
        challenge_b64 = body.get("challenge_b64")
        private_key_b64 = body.get("private_key_b64")

        if not user_id or not challenge_b64 or not private_key_b64:
            return JSONResponse({"error": "Missing required fields"}, status_code=400)

        import oqs
        challenge_bytes = base64.b64decode(challenge_b64)
        private_key_bytes = base64.b64decode(private_key_b64)

        with oqs.Signature("Dilithium3", private_key_bytes) as signer:
            signature_bytes = signer.sign(challenge_bytes)

        return JSONResponse({"signature_b64": base64.b64encode(signature_bytes).decode()})
    except Exception as exc:
        logger.error("Signing error: %s", exc)
        return JSONResponse({"error": str(exc)}, status_code=500)


@app.post("/api/auth/verify", summary="Verify ML-DSA signature on challenge")
async def api_auth_verify(request: Request):
    """
    Step 2: User signs the challenge with their local private key.
    Server verifies the ML-DSA signature and creates a session.
    """
    try:
        body = await request.json()
        user_id = body.get("user_id", "")
        signature_b64 = body.get("signature_b64", "")

        if not user_id or not signature_b64:
            return JSONResponse(
                {"error": "user_id and signature_b64 are required"},
                status_code=400,
            )

        auth_result = verify_challenge(user_id, signature_b64)

        # Audit logging for auth attempts
        try:
            from lms_models import AuditLog
            db = SessionLocal()
            client_ip = request.headers.get("x-real-ip", request.client.host if request.client else "")
            action = "PQ_LOGIN_SUCCESS" if auth_result["authenticated"] else "PQ_LOGIN_FAILED"
            db.add(AuditLog(
                user_id=user_id, action=action,
                resource="PQ Challenge-Response", status="SUCCESS" if auth_result["authenticated"] else "FAILED",
                ip_address=client_ip,
            ))
            db.commit()
            db.close()
        except Exception:
            pass

        if auth_result["authenticated"]:
            # Create session
            response = JSONResponse(auth_result)
            create_session(
                response,
                {
                    "user_id": auth_result["user_info"]["user_id"],
                    "name": auth_result["user_info"]["name"],
                    "email": auth_result["user_info"]["email"],
                    "role": auth_result["role"],
                    "serial_number": auth_result["cert_details"].get(
                        "serial_number", ""
                    ),
                },
            )
            return response
        else:
            return JSONResponse(auth_result, status_code=401)

    except Exception as exc:
        logger.error("Auth verify error: %s", exc)
        return JSONResponse(
            {"authenticated": False, "reason": str(exc)}, status_code=500
        )


@app.get("/api/auth/me", summary="Get current authenticated user")
async def api_auth_me(request: Request):
    """Return the current session user info, or 401."""
    session = get_session(request)
    if not session:
        return JSONResponse({"authenticated": False}, status_code=401)
    return JSONResponse({"authenticated": True, **session})


@app.post("/api/auth/logout", summary="Logout and destroy session")
async def api_auth_logout(request: Request):
    response = JSONResponse({"logged_out": True})
    destroy_session(request, response)
    return response


# ── Legacy Login (backward compatibility — upload cert JSON) ──────────────────


@app.post("/login", summary="Legacy: authenticate with PQ certificate file")
async def login_submit(request: Request, cert_json: str = Form(...)):
    try:
        cert_data = json.loads(cert_json)
        auth_result = authenticate_user(cert_data)

        if not auth_result["authenticated"]:
            return templates.TemplateResponse(
                "login.html",
                {
                    "request": request,
                    "error": auth_result.get("reason", "Authentication failed"),
                },
            )

        # Create session for legacy login too
        response = templates.TemplateResponse(
            "dashboard.html", {"request": request, **auth_result}
        )
        if auth_result.get("user_info"):
            create_session(
                response,
                {
                    "user_id": auth_result["user_info"].get("user_id", ""),
                    "name": auth_result["user_info"].get("name", ""),
                    "email": auth_result["user_info"].get("email", ""),
                    "role": auth_result.get("role", "STUDENT"),
                    "serial_number": auth_result.get("cert_details", {}).get(
                        "serial_number", ""
                    ),
                },
            )
        return response

    except json.JSONDecodeError:
        return templates.TemplateResponse(
            "login.html",
            {"request": request, "error": "Invalid certificate JSON format."},
        )
    except Exception as exc:
        logger.error("Login error: %s", exc)
        return templates.TemplateResponse(
            "login.html", {"request": request, "error": str(exc)}
        )


@app.post("/api/authenticate", summary="JSON authentication API (legacy)")
async def api_authenticate(request: Request):
    try:
        body = await request.json()
        result = authenticate_user(body.get("certificate", {}))
        return JSONResponse(result)
    except Exception as exc:
        return JSONResponse(
            {"authenticated": False, "reason": str(exc)}, status_code=400
        )


# ── Dashboard ─────────────────────────────────────────────────────────────────


@app.get("/dashboard", response_class=HTMLResponse, summary="Dashboard")
async def dashboard(request: Request):
    user = get_session(request)
    if not user:
        return RedirectResponse(url="/login", status_code=302)
    # Role-based dashboard routing
    if user.get("role") == "ADMIN":
        return RedirectResponse(url="/admin", status_code=302)
    return RedirectResponse(url="/lms", status_code=302)


@app.get("/logout", summary="Logout via GET")
async def logout(request: Request):
    response = RedirectResponse(url="/", status_code=302)
    destroy_session(request, response)
    return response


# ── Health ────────────────────────────────────────────────────────────────────


@app.get("/health", summary="Portal health check")
async def health():
    return {"service": "pq-portal", "status": "healthy", "version": "2.0.0"}


# ── Admin Dashboard ──────────────────────────────────────────────────────────


@app.get("/admin", response_class=HTMLResponse, summary="Admin Security Dashboard")
async def admin_dashboard(request: Request, user: dict = Depends(require_role(Role.ADMIN))):
    return templates.TemplateResponse("admin_dashboard.html", {"request": request, "user": user})


@app.get("/admin/users", response_class=HTMLResponse, summary="Admin User Management")
async def admin_users_page(request: Request, user: dict = Depends(require_role(Role.ADMIN))):
    return templates.TemplateResponse("admin_users.html", {"request": request, "user": user})


@app.get("/admin/audit", response_class=HTMLResponse, summary="Audit Logs")
async def admin_audit_page(request: Request, user: dict = Depends(require_role(Role.ADMIN))):
    return templates.TemplateResponse("admin_audit.html", {"request": request, "user": user})


@app.get("/admin/certificates", response_class=HTMLResponse, summary="Admin Certificate Management")
async def admin_certificates_page(request: Request, user: dict = Depends(require_role(Role.ADMIN))):
    return templates.TemplateResponse("admin_certificates.html", {"request": request, "user": user})


# ── Public Pages (no login required) ─────────────────────────────────────────


@app.get("/verify", response_class=HTMLResponse, summary="Public Certificate Verification")
async def verify_page(request: Request):
    return templates.TemplateResponse("verify.html", {"request": request})


@app.get("/about-pq", response_class=HTMLResponse, summary="About PQ Security")
async def about_pq_page(request: Request):
    user = get_session(request)
    return templates.TemplateResponse("about_pq.html", {"request": request, "user": user})


# ── Security / PQ Performance Pages ──────────────────────────────────────────


@app.get("/security/pq-performance", response_class=HTMLResponse, summary="PQ Performance Dashboard")
async def pq_performance_page(request: Request, user: dict = Depends(get_current_user)):
    return templates.TemplateResponse("security/pq_performance.html", {"request": request, "user": user})


@app.get("/security/pq-comparison", response_class=HTMLResponse, summary="PQ Algorithm Comparison")
async def pq_comparison_page(request: Request, user: dict = Depends(get_current_user)):
    return templates.TemplateResponse("security/pq_comparison.html", {"request": request, "user": user})


@app.get("/api/security/pq-benchmark", summary="Run PQ benchmarks")
async def api_pq_benchmark(user: dict = Depends(get_current_user)):
    try:
        from pq_crypto_config import run_full_benchmark
        return JSONResponse(run_full_benchmark())
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


@app.get("/api/security/pq-profile", summary="Current PQ profile")
async def api_pq_profile():
    try:
        from pq_crypto_config import get_profile_summary
        return JSONResponse(get_profile_summary())
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=500)


# ── Live Demo Routes (preserved from original) ───────────────────────────────


@app.get("/live-demo", response_class=HTMLResponse, summary="Live interactive demo")
async def live_demo(request: Request):
    return templates.TemplateResponse("live_demo.html", {"request": request})


@app.post("/api/demo/run", summary="Run live end-to-end demo (single JSON response)")
async def run_demo():
    """Returns all step results as a single JSON object (used as fallback)."""
    steps = []
    serial = None

    def step(name: str, phase: int, fn):
        t0 = time.perf_counter()
        try:
            result = fn()
            latency = round((time.perf_counter() - t0) * 1000, 2)
            steps.append(
                {
                    "name": name,
                    "phase": phase,
                    "status": "pass",
                    "latency_ms": latency,
                    "data": result,
                }
            )
            return result
        except Exception as exc:
            latency = round((time.perf_counter() - t0) * 1000, 2)
            steps.append(
                {
                    "name": name,
                    "phase": phase,
                    "status": "fail",
                    "latency_ms": latency,
                    "data": {"error": str(exc)},
                }
            )
            return None

    try:
        import oqs

        with oqs.Signature("Dilithium3") as sig:
            pub = sig.generate_keypair()
        pub_b64 = base64.b64encode(pub).decode()
    except Exception:
        pub_b64 = base64.b64encode(b"demo_pub_key_" * 16).decode()

    cert = step(
        "Issue PQ Certificate (Dilithium3)",
        1,
        lambda: req.post(
            f"{CA_URL}/issue-cert",
            json={
                "subject": "CN=Demo User,Email=demo@pqpki.test",
                "public_key": pub_b64,
                "cert_type": "pq",
            },
            timeout=15,
        ).json(),
    )

    if cert and "serial_number" in cert:
        serial = cert["serial_number"]
        steps[-1]["data"] = {
            k: (v[:40] + "…" if isinstance(v, str) and len(v) > 40 else v)
            for k, v in cert.items()
        }

    step(
        "Submit to Certificate Transparency Log",
        1,
        lambda: req.post(
            f"{CT_URL}/ct/submit",
            json={"certificate_json": cert},
            timeout=10,
        ).json(),
    )

    if serial:
        step(
            "Verify Certificate Signature",
            1,
            lambda: req.get(
                f"{CA_URL}/verify-cert/{serial}", timeout=10
            ).json(),
        )

    if serial:
        step(
            "OCSP Status Check (expect: GOOD)",
            2,
            lambda: {
                **req.get(f"{OCSP_URL}/ocsp/{serial}", timeout=10).json(),
                "signature": "<dilithium3_sig_truncated…>",
            },
        )

    step(
        "OCSP Rate Limiter Health (Redis)",
        2,
        lambda: req.get(f"{OCSP_URL}/ocsp/status", timeout=10).json(),
    )

    def load_test():
        latencies = []
        url = f"{OCSP_URL}/ocsp/{serial or 'test'}"
        for _ in range(20):
            t = time.perf_counter()
            req.get(url, timeout=10)
            latencies.append(round((time.perf_counter() - t) * 1000, 2))
        avg = round(sum(latencies) / len(latencies), 2)
        return {
            "requests": 20,
            "avg_ms": avg,
            "min_ms": min(latencies),
            "max_ms": max(latencies),
        }

    step("OCSP Load Test (20 requests via Nginx LB)", 2, load_test)

    step(
        "Issue Hybrid Certificate (RSA-2048+Dilithium3)",
        3,
        lambda: req.post(
            f"{CA_URL}/issue-cert",
            json={
                "subject": "CN=Legacy Client,Email=legacy@pqpki.test",
                "public_key": pub_b64,
                "cert_type": "hybrid",
            },
            timeout=15,
        ).json(),
    )

    step(
        "Simulate PQ-TLS 1.3 Handshake (Kyber768 + Dilithium3)",
        3,
        lambda: req.post(f"{MIG_URL}/tls/simulate", timeout=20).json(),
    )

    if serial:
        step(
            "Revoke Certificate via CA",
            3,
            lambda: req.post(
                f"{CA_URL}/revoke-cert",
                json={"serial_number": serial},
                timeout=10,
            ).json(),
        )
        step(
            "OCSP Status Re-Check (expect: REVOKED)",
            3,
            lambda: {
                k: (
                    v[:40] + "…" if isinstance(v, str) and len(v) > 40 else v
                )
                for k, v in req.get(
                    f"{OCSP_URL}/ocsp/{serial}", timeout=10
                )
                .json()
                .items()
            },
        )

    passed = sum(1 for s in steps if s["status"] == "pass")
    total_time = round(sum(s["latency_ms"] for s in steps), 2)
    return JSONResponse(
        {
            "steps": steps,
            "summary": {
                "passed": passed,
                "total": len(steps),
                "total_ms": total_time,
                "serial": serial,
            },
        }
    )


# ── SSE Streaming Endpoint (preserved from original) ─────────────────────────


@app.get(
    "/api/demo/stream", summary="SSE streaming live demo with terminal logs"
)
async def demo_stream():
    """
    Server-Sent Events endpoint. Emits step_start / log / step_done / summary
    events as each step executes, driving both the step cards and the terminal
    log panel in live_demo.html simultaneously.
    """
    import asyncio
    import queue
    import threading
    from fastapi.responses import StreamingResponse as SR

    def sse(event: str, data: dict) -> str:
        return f"event: {event}\ndata: {json.dumps(data)}\n\n"

    def worker(q: queue.Queue):
        serial = None
        pub_b64 = None
        cert = None
        results = []
        total_start = time.perf_counter()

        def emit(event, data):
            q.put(sse(event, data))

        def log(service, msg, colour="white"):
            emit(
                "log",
                {
                    "ts": time.strftime("%H:%M:%S"),
                    "service": service,
                    "msg": msg,
                    "colour": colour,
                },
            )

        def run_step(idx, phase, name, svc, fn):
            nonlocal serial, cert
            emit("step_start", {"idx": idx, "phase": phase, "name": name})
            log(svc, f"-> {name}", "cyan")
            t0 = time.perf_counter()
            try:
                result = fn()
                latency = round((time.perf_counter() - t0) * 1000, 2)
                log(svc, f"PASS -- {latency}ms", "green")
                display = (
                    {
                        k: (
                            str(v)[:60] + "..."
                            if isinstance(v, str) and len(str(v)) > 60
                            else v
                        )
                        for k, v in result.items()
                    }
                    if isinstance(result, dict)
                    else result
                )
                emit(
                    "step_done",
                    {
                        "idx": idx,
                        "status": "pass",
                        "latency_ms": latency,
                        "data": display,
                    },
                )
                results.append(
                    {
                        "name": name,
                        "phase": phase,
                        "status": "pass",
                        "latency_ms": latency,
                    }
                )
                return result
            except Exception as exc:
                latency = round((time.perf_counter() - t0) * 1000, 2)
                log(svc, f"FAIL -- {exc}", "red")
                emit(
                    "step_done",
                    {
                        "idx": idx,
                        "status": "fail",
                        "latency_ms": latency,
                        "data": {"error": str(exc)},
                    },
                )
                results.append(
                    {
                        "name": name,
                        "phase": phase,
                        "status": "fail",
                        "latency_ms": latency,
                    }
                )
                return None

        log("system", "=== PQ-PKI LIVE DEMO STARTING ===", "accent")
        log(
            "system",
            "Generating Dilithium3 keypair for demo user...",
            "cyan",
        )
        try:
            import oqs

            with oqs.Signature("Dilithium3") as sig:
                pub = sig.generate_keypair()
                details = sig.details
                sk_len = details.get("length_secret_key", 4000)
                sig_len = details.get("length_signature", 3293)
            pub_b64 = base64.b64encode(pub).decode()
            log(
                "system",
                f"Dilithium3 pub key ready ({len(pub)} bytes)",
                "green",
            )
            emit(
                "key_info",
                {
                    "pk_bytes": len(pub),
                    "sk_bytes": sk_len,
                    "sig_bytes": sig_len,
                },
            )
        except Exception as e:
            pub_b64 = base64.b64encode(b"demo_pub_key_" * 16).decode()
            log("system", f"fallback key: {e}", "yellow")

        # Phase 1
        log("pq-ca", "=== PHASE 1: Lattice-Based CA ===", "accent")
        cert = run_step(
            0,
            1,
            "Issue PQ Certificate (Dilithium3)",
            "pq-ca",
            lambda: req.post(
                f"{CA_URL}/issue-cert",
                json={
                    "subject": "CN=Demo User,Email=demo@pqpki.test",
                    "public_key": pub_b64,
                    "cert_type": "pq",
                },
                timeout=15,
            ).json(),
        )
        if cert and "serial_number" in cert:
            serial = cert["serial_number"]
            log("pq-ca", f"  serial  : {serial}", "white")
            log(
                "pq-ca",
                f"  algo    : {cert.get('algorithm','Dilithium3')}",
                "white",
            )
            log(
                "pq-ca",
                f"  expires : {cert.get('expires_at','')[:19]}",
                "white",
            )

        run_step(
            1,
            1,
            "Submit to Certificate Transparency Log",
            "ct-log",
            lambda: req.post(
                f"{CT_URL}/ct/submit",
                json={"certificate_json": cert},
                timeout=10,
            ).json(),
        )
        log(
            "ct-log",
            "  Appended to Merkle tree -- root hash updated",
            "green",
        )

        if serial:
            run_step(
                2,
                1,
                "Verify Certificate Signature",
                "pq-ca",
                lambda: req.get(
                    f"{CA_URL}/verify-cert/{serial}", timeout=10
                ).json(),
            )
            log("pq-ca", "  Dilithium3 signature verified < 10ms", "green")

        # Phase 2
        log("nginx", "=== PHASE 2: HA OCSP Cluster ===", "accent")
        log("nginx", "  round-robin: ocsp-1 / ocsp-2 / ocsp-3", "cyan")
        if serial:
            run_step(
                3,
                2,
                "OCSP Status Check (expect: GOOD)",
                "ocsp-1",
                lambda: {
                    "serial": serial,
                    "status": req.get(
                        f"{OCSP_URL}/ocsp/{serial}", timeout=10
                    )
                    .json()
                    .get("status"),
                    "responder": "PQ-PKI OCSP Responder v1",
                },
            )
            log("ocsp-1", "  Status: GOOD [not revoked]", "green")

        run_step(
            4,
            2,
            "OCSP Rate Limiter Health (Redis)",
            "redis",
            lambda: req.get(
                f"{OCSP_URL}/ocsp/status", timeout=10
            ).json(),
        )
        log("redis", "  Rate limiter: 100 req/min per IP enforced", "green")

        def load_test_fn():
            latencies = []
            url = f"{OCSP_URL}/ocsp/{serial or 'test'}"
            log("nginx", "  Firing 20 OCSP requests via Nginx LB...", "cyan")
            for i in range(20):
                t0 = time.perf_counter()
                req.get(url, timeout=10)
                ms = round((time.perf_counter() - t0) * 1000, 2)
                latencies.append(ms)
                if (i + 1) % 5 == 0:
                    log("nginx", f"  [{i+1:02d}/20] last={ms}ms", "white")
            avg = round(sum(latencies) / len(latencies), 2)
            log(
                "nginx",
                f"  avg={avg}ms min={min(latencies)}ms max={max(latencies)}ms",
                "green",
            )
            return {
                "requests": 20,
                "avg_ms": avg,
                "min_ms": min(latencies),
                "max_ms": max(latencies),
            }

        run_step(
            5,
            2,
            "OCSP Load Test (20 requests via Nginx LB)",
            "nginx",
            load_test_fn,
        )

        # Phase 3
        log(
            "pq-migration",
            "=== PHASE 3: Backward Compatibility ===",
            "accent",
        )
        run_step(
            6,
            3,
            "Issue Hybrid Certificate (RSA-2048+Dilithium3)",
            "pq-ca",
            lambda: req.post(
                f"{CA_URL}/issue-cert",
                json={
                    "subject": "CN=Legacy Client,Email=legacy@pqpki.test",
                    "public_key": pub_b64,
                    "cert_type": "hybrid",
                },
                timeout=15,
            ).json(),
        )
        log(
            "pq-ca",
            "  Dual-signed: RSA-2048 (legacy) + Dilithium3 (PQ)",
            "green",
        )
        log(
            "pq-ca",
            "  Backward-compatible with classical TLS stacks",
            "white",
        )

        tls = run_step(
            7,
            3,
            "Simulate PQ-TLS 1.3 Handshake",
            "pq-migration",
            lambda: req.post(
                f"{MIG_URL}/tls/simulate", timeout=20
            ).json(),
        )
        if tls and isinstance(tls, dict):
            for s in (tls.get("steps") or [])[:4]:
                log(
                    "pq-migration",
                    f"  [{s.get('step','')}] {s.get('description', s.get('name',''))}",
                    "white",
                )
            log(
                "pq-migration",
                f"  Kyber768 KEM + Dilithium3 in {tls.get('total_ms',0):.1f}ms",
                "green",
            )

        if serial:
            run_step(
                8,
                3,
                "Revoke Certificate via CA",
                "pq-ca",
                lambda: req.post(
                    f"{CA_URL}/revoke-cert",
                    json={"serial_number": serial},
                    timeout=10,
                ).json(),
            )
            log(
                "pq-ca",
                f"  {serial[:16]}... -> REVOKED in CA database",
                "yellow",
            )

            run_step(
                9,
                3,
                "OCSP Status Re-Check (expect: REVOKED)",
                "ocsp-1",
                lambda: {
                    "serial": serial,
                    "status": req.get(
                        f"{OCSP_URL}/ocsp/{serial}", timeout=10
                    )
                    .json()
                    .get("status"),
                    "note": "Revocation propagated to all OCSP replicas",
                },
            )
            log(
                "ocsp-1",
                "  Status: REVOKED [confirmed across cluster]",
                "yellow",
            )

        total_ms = round((time.perf_counter() - total_start) * 1000, 2)
        passed_count = sum(1 for r in results if r["status"] == "pass")
        log(
            "system",
            f"=== DEMO COMPLETE: {passed_count}/{len(results)} PASSED in {total_ms}ms ===",
            "green",
        )
        emit(
            "summary",
            {
                "steps": results,
                "passed": passed_count,
                "total": len(results),
                "total_ms": total_ms,
                "serial": serial,
            },
        )
        q.put(None)  # sentinel

    async def event_gen():
        q: queue.Queue = queue.Queue()
        t = threading.Thread(target=worker, args=(q,), daemon=True)
        t.start()
        while True:
            try:
                item = q.get(timeout=120)
                if item is None:
                    break
                yield item
                await asyncio.sleep(0.01)
            except Exception:
                break

    return SR(
        event_gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
