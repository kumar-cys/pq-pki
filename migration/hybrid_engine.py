"""
migration/hybrid_engine.py — Dynamic cryptography engine with PQ/RSA fallback.

This module implements the transitional layer between classical RSA-2048 and
post-quantum Dilithium3 signing. It auto-detects whether the client supports
PQ algorithms via the X-PQ-Support HTTP header and selects the appropriate
signing algorithm accordingly.

Fallback rationale:
  During migration periods, some clients (legacy browsers, old TLS libs) will
  not yet support Dilithium3. The engine gracefully falls back to RSA-2048 for
  these clients while logging every fallback event for audit purposes.
"""

import base64
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

# RSA from the classical cryptography library
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

# Dilithium3 — NIST post-quantum signature standard
import oqs  # type: ignore

logger = logging.getLogger(__name__)

FALLBACK_LOG = Path(os.getenv("FALLBACK_LOG", "/app/logs/fallback_log.txt"))
KEYS_DIR = Path(os.getenv("MIGRATION_KEYS_DIR", "/app/keys"))


def _ensure_dirs() -> None:
    KEYS_DIR.mkdir(parents=True, exist_ok=True)
    FALLBACK_LOG.parent.mkdir(parents=True, exist_ok=True)


# ── Key material management ────────────────────────────────────────────────────

def _load_or_gen_rsa() -> rsa.RSAPrivateKey:
    key_path = KEYS_DIR / "migration_rsa.pem"
    if key_path.exists():
        with open(key_path, "rb") as f:
            return serialization.load_pem_private_key(f.read(), password=None)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return key


def _load_or_gen_dilithium() -> tuple[bytes, bytes]:
    pub_path = KEYS_DIR / "migration_dil_pub.key"
    priv_path = KEYS_DIR / "migration_dil_priv.key"
    if pub_path.exists() and priv_path.exists():
        return base64.b64decode(pub_path.read_bytes()), base64.b64decode(priv_path.read_bytes())
    with oqs.Signature("Dilithium3") as s:
        pub = s.generate_keypair()
        priv = s.export_secret_key()
    pub_path.write_bytes(base64.b64encode(pub))
    priv_path.write_bytes(base64.b64encode(priv))
    return pub, priv


class HybridCryptoEngine:
    """
    Adaptive signing engine that selects PQ or classical algorithms at runtime.

    Detection logic:
      - Reads the X-PQ-Support HTTP header from the request context.
      - If the header value is "1" (or "true"), Dilithium3 is used.
      - Otherwise, RSA-2048 PKCS#1 v1.5 is used as a classical fallback.
    """

    def __init__(self) -> None:
        _ensure_dirs()
        self._rsa_key = _load_or_gen_rsa()
        self._dil_pub, self._dil_priv = _load_or_gen_dilithium()

    # ── Capability detection ──────────────────────────────────────────────────

    def detect_pq_support(self, request_headers: dict) -> bool:
        """
        Check X-PQ-Support header to decide which algorithm to use.
        Clients that understand Dilithium3 should set this header to "1".
        """
        val = request_headers.get("x-pq-support", "0").strip().lower()
        return val in ("1", "true", "yes")

    # ── Signing ───────────────────────────────────────────────────────────────

    def sign(self, data: str | bytes, prefer_pq: bool = True) -> dict:
        """
        Sign data with either Dilithium3 (post-quantum) or RSA-2048 (classical).

        Args:
            data:      The payload to sign (str or bytes).
            prefer_pq: If True, attempt Dilithium3 first; fall back to RSA only
                       if the PQ library raises an error.

        Returns:
            {
              "signature":         base64-encoded raw signature bytes,
              "algorithm_used":    "Dilithium3" | "RSA-2048-PKCS1v15",
              "fallback_triggered": bool,
            }
        """
        payload = data.encode("utf-8") if isinstance(data, str) else data

        if prefer_pq:
            try:
                # Dilithium3: lattice-based, quantum-resistant digital signature
                with oqs.Signature("Dilithium3", self._dil_priv) as signer:
                    sig = signer.sign(payload)
                return {
                    "signature": base64.b64encode(sig).decode(),
                    "algorithm_used": "Dilithium3",
                    "fallback_triggered": False,
                }
            except Exception as exc:
                logger.warning("Dilithium3 signing failed (%s) — falling back to RSA", exc)
                self._log_fallback("Dilithium3 error", str(exc))

        # RSA-PKCS1v15: classical fallback — NOT quantum-safe
        sig = self._rsa_key.sign(payload, padding.PKCS1v15(), hashes.SHA256())
        triggered = prefer_pq  # fallback only triggered when PQ was preferred but failed
        return {
            "signature": base64.b64encode(sig).decode(),
            "algorithm_used": "RSA-2048-PKCS1v15",
            "fallback_triggered": triggered,
        }

    # ── Verification ──────────────────────────────────────────────────────────

    def verify(self, data: str | bytes, signature_b64: str, algorithm: str) -> dict:
        """
        Verify a signature, auto-routing to the correct algorithm.

        Args:
            data:           Original signed payload.
            signature_b64:  Base64-encoded signature.
            algorithm:      "Dilithium3" or "RSA-2048-PKCS1v15".

        Returns:
            {"valid": bool, "algorithm": str, "error": str | None}
        """
        payload = data.encode("utf-8") if isinstance(data, str) else data
        sig = base64.b64decode(signature_b64)

        try:
            if "Dilithium" in algorithm:
                # Verify against the Dilithium3 public key
                with oqs.Signature("Dilithium3") as verifier:
                    valid = verifier.verify(payload, sig, self._dil_pub)
                return {"valid": valid, "algorithm": algorithm, "error": None}
            else:
                # Verify against the RSA public key using PKCS#1 v1.5 + SHA-256
                self._rsa_key.public_key().verify(sig, payload, padding.PKCS1v15(), hashes.SHA256())
                return {"valid": True, "algorithm": algorithm, "error": None}
        except Exception as exc:
            return {"valid": False, "algorithm": algorithm, "error": str(exc)}

    # ── Audit logging ─────────────────────────────────────────────────────────

    def _log_fallback(self, reason: str, detail: str) -> None:
        """Append a fallback event to fallback_log.txt."""
        ts = datetime.now(timezone.utc).isoformat()
        line = f"{ts}  FALLBACK reason={reason!r}  detail={detail!r}\n"
        try:
            with open(FALLBACK_LOG, "a") as f:
                f.write(line)
        except OSError:
            pass
