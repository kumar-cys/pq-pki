"""
tests/integration_test.py — End-to-end integration test for the PQ-PKI system.

Assumes all services are running via Docker Compose (make up).
Tests the complete flow: CA → CT Log → OCSP → Migration → Portal → Revocation.
"""

import asyncio
import base64
import json
import statistics
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

import oqs  # type: ignore
import requests

# ── Service URLs ─────────────────────────────────────────────────────────────
CA_URL      = "http://localhost:8001"
CT_URL      = "http://localhost:8003"
OCSP_URL    = "http://localhost:8002"
MIG_URL     = "http://localhost:8004"
PORTAL_URL  = "http://localhost:8005"

ALICE = {"name": "Alice Quantum", "email": "alice@pqpki.test", "national_id": "TEST1234567"}
RESULTS: list[dict] = []


# ── Helpers ───────────────────────────────────────────────────────────────────

def timed(func):
    """Decorator that measures wall-clock latency and catches exceptions."""
    def wrapper(*args, **kwargs):
        t0 = time.perf_counter()
        try:
            result = func(*args, **kwargs)
            latency = (time.perf_counter() - t0) * 1000
            return result, latency, None
        except Exception as exc:
            latency = (time.perf_counter() - t0) * 1000
            return None, latency, exc
    return wrapper


def record(name: str, result, latency_ms: float, error=None):
    passed = error is None and result is not None
    RESULTS.append({
        "test": name,
        "result": "PASS ✓" if passed else "FAIL ✗",
        "latency_ms": latency_ms,
        "error": str(error) if error else None,
    })
    status = "✓" if passed else "✗"
    print(f"  {status} {name}: {latency_ms:.2f}ms" + (f" ERROR: {error}" if error else ""))
    return result


# ── Test functions ─────────────────────────────────────────────────────────────

def generate_alice_key() -> str:
    """Generate a Dilithium3 keypair for Alice and return the public key as base64."""
    with oqs.Signature("Dilithium3") as sig:
        pub = sig.generate_keypair()
    return base64.b64encode(pub).decode()


@timed
def test_issue_cert(pub_key: str) -> dict:
    resp = requests.post(f"{CA_URL}/issue-cert", json={
        "subject": f"CN={ALICE['name']},Email={ALICE['email']}",
        "public_key": pub_key,
        "cert_type": "pq",
    }, timeout=15)
    resp.raise_for_status()
    return resp.json()


@timed
def test_ct_submit(cert: dict) -> dict:
    resp = requests.post(f"{CT_URL}/ct/submit", json={"certificate_json": cert}, timeout=10)
    resp.raise_for_status()
    return resp.json()


@timed
def test_ocsp_good(serial: str) -> dict:
    resp = requests.get(f"{OCSP_URL}/ocsp/{serial}", timeout=10)
    resp.raise_for_status()
    data = resp.json()
    assert data["status"] == "VALID" or data["status"] == "GOOD", f"Expected GOOD, got {data['status']}"
    return data


@timed
def test_tls_simulation() -> dict:
    resp = requests.post(f"{MIG_URL}/tls/simulate", timeout=20)
    resp.raise_for_status()
    data = resp.json()
    assert data["success"], "TLS handshake simulation failed"
    return data


@timed
def test_portal_register() -> dict:
    resp = requests.post(f"{PORTAL_URL}/register",
        data={"name": ALICE["name"], "email": ALICE["email"], "national_id": ALICE["national_id"]},
        allow_redirects=False, timeout=15)
    # Accept 200 (success page rendered) or 303 redirect
    assert resp.status_code in (200, 303), f"Unexpected status: {resp.status_code}"
    return {"status": resp.status_code}


@timed
def test_revoke(serial: str) -> dict:
    resp = requests.post(f"{CA_URL}/revoke-cert", json={"serial_number": serial}, timeout=10)
    resp.raise_for_status()
    return resp.json()


@timed
def test_ocsp_revoked(serial: str) -> dict:
    resp = requests.get(f"{OCSP_URL}/ocsp/{serial}", timeout=10)
    resp.raise_for_status()
    data = resp.json()
    assert data["status"] == "REVOKED", f"Expected REVOKED, got {data['status']}"
    return data


def test_concurrent_ocsp(serial: str, n: int = 100) -> dict:
    """Fire n concurrent OCSP requests and collect latency statistics."""
    latencies = []
    errors = 0

    def single_request(_):
        t0 = time.perf_counter()
        try:
            requests.get(f"{OCSP_URL}/ocsp/{serial}", timeout=10)
            return (time.perf_counter() - t0) * 1000
        except Exception:
            return None

    t_start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=50) as executor:
        futures = [executor.submit(single_request, i) for i in range(n)]
        for f in as_completed(futures):
            result = f.result()
            if result is None:
                errors += 1
            else:
                latencies.append(result)
    total_ms = (time.perf_counter() - t_start) * 1000

    if not latencies:
        return {"avg": 0, "min": 0, "max": 0, "errors": errors, "total_ms": total_ms}

    return {
        "avg": statistics.mean(latencies),
        "min": min(latencies),
        "max": max(latencies),
        "errors": errors,
        "total_ms": total_ms,
        "error_rate": errors / n,
    }


# ── Main ───────────────────────────────────────────────────────────────────────

def main():
    print("\n" + "=" * 60)
    print("    PQ-PKI INTEGRATION TEST — Starting...")
    print("=" * 60 + "\n")

    pub_key = generate_alice_key()

    # 1. Issue certificate
    cert, lat, err = test_issue_cert(pub_key)
    record("Certificate Issuance", cert, lat, err)
    if not cert:
        print("Cannot continue without a certificate. Aborting.")
        return
    serial = cert["serial_number"]

    # 2. CT Log submission
    ct_result, lat, err = test_ct_submit(cert)
    record("CT Log Submission", ct_result, lat, err)

    # 3. OCSP check — should be GOOD
    ocsp_good, lat, err = test_ocsp_good(serial)
    record("OCSP Status (GOOD)", ocsp_good, lat, err)

    # 4. TLS handshake simulation
    tls_result, lat, err = test_tls_simulation()
    record("TLS Handshake Simulation", tls_result, lat, err)
    if tls_result:
        print(f"    Steps: {len(tls_result.get('steps', []))} | Total: {tls_result['total_ms']:.1f}ms")

    # 5. Portal registration
    portal_result, lat, err = test_portal_register()
    record("Portal Authentication", portal_result, lat, err)

    # 6. Revoke certificate
    rev_result, lat, err = test_revoke(serial)
    record("Certificate Revocation", rev_result, lat, err)

    # 7. OCSP check — should now be REVOKED
    ocsp_rev, lat, err = test_ocsp_revoked(serial)
    record("OCSP Status (REVOKED)", ocsp_rev, lat, err)

    # 8. Load test — 100 concurrent OCSP requests
    print("\n  Running 100 concurrent OCSP requests...")
    load_stats = test_concurrent_ocsp(serial, n=100)
    load_ok = load_stats["errors"] == 0
    RESULTS.append({
        "test": "Load Test (100 req)",
        "result": "PASS ✓" if load_ok else "PARTIAL",
        "latency_ms": load_stats["avg"],
        "error": None if load_ok else f"{load_stats['errors']} errors",
    })
    print(f"    Avg={load_stats['avg']:.2f}ms  Min={load_stats['min']:.2f}ms  "
          f"Max={load_stats['max']:.2f}ms  Errors={load_stats['errors']}")

    # ── Summary table ─────────────────────────────────────────────────────────
    print("\n" + "┌" + "─" * 53 + "┐")
    print("│" + "      PQ-PKI INTEGRATION TEST RESULTS".center(53) + "│")
    print("├" + "─" * 26 + "┬" + "─" * 14 + "┬" + "─" * 11 + "┤")
    print("│" + " Test".ljust(26) + "│" + " Result".ljust(14) + "│" + " Latency".ljust(11) + "│")
    print("├" + "─" * 26 + "┼" + "─" * 14 + "┼" + "─" * 11 + "┤")
    for r in RESULTS:
        test   = r["test"][:25].ljust(25)
        result = r["result"][:13].ljust(13)
        lat    = f"{r['latency_ms']:.2f}ms"[:10].ljust(10)
        print(f"│ {test}│ {result}│ {lat}│")
    print("└" + "─" * 26 + "┴" + "─" * 14 + "┴" + "─" * 11 + "┘")

    passed = sum(1 for r in RESULTS if "PASS" in r["result"])
    print(f"\n  {passed}/{len(RESULTS)} tests passed.\n")


if __name__ == "__main__":
    main()
