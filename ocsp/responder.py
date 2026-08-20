"""
ocsp/responder.py — OCSP responder that signs status responses with Dilithium3.

The responder queries the CA database to determine certificate status and
wraps the result in a Dilithium3-signed OCSP response object.
"""

import base64
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

import oqs  # type: ignore
import requests

logger = logging.getLogger(__name__)

CA_API_URL = os.getenv("CA_API_URL", "http://pq-ca:8001")
KEYS_DIR = Path(os.getenv("OCSP_KEYS_DIR", "/app/data"))

RESPONDER_ID = "PQ-PKI OCSP Responder v1"

# ── OCSP signing key (Dilithium3) ─────────────────────────────────────────────
_ocsp_pub: bytes | None = None
_ocsp_priv: bytes | None = None


def _ensure_signing_key() -> None:
    """Load or generate the OCSP Dilithium3 signing keypair."""
    global _ocsp_pub, _ocsp_priv
    if _ocsp_pub is not None:
        return

    KEYS_DIR.mkdir(parents=True, exist_ok=True)
    pub_path = KEYS_DIR / "ocsp_public.key"
    priv_path = KEYS_DIR / "ocsp_private.key"

    if pub_path.exists() and priv_path.exists():
        _ocsp_pub = base64.b64decode(pub_path.read_bytes())
        _ocsp_priv = base64.b64decode(priv_path.read_bytes())
        logger.info("OCSP signing key loaded from disk.")
    else:
        # Generate a new Dilithium3 keypair for OCSP responses
        with oqs.Signature("Dilithium3") as signer:
            _ocsp_pub = signer.generate_keypair()
            _ocsp_priv = signer.export_secret_key()
        pub_path.write_bytes(base64.b64encode(_ocsp_pub))
        priv_path.write_bytes(base64.b64encode(_ocsp_priv))
        try:
            os.chmod(priv_path, 0o600)
        except Exception:
            pass
        logger.info("OCSP signing keypair generated.")


class OCSPResponder:
    """
    Signs OCSP responses with Dilithium3.

    Response fields mirror IETF RFC 6960 structure adapted for PQ crypto:
      serial, status, produced_at, next_update, signature, responder_id
    """

    def __init__(self) -> None:
        _ensure_signing_key()

    def check_status(self, serial_number: str) -> dict:
        """
        Query the CA service for certificate status and return a signed OCSP response.

        Returns:
            dict with keys: serial, status, produced_at, next_update,
                            signature (base64), responder_id
        """
        status = self._fetch_status_from_ca(serial_number)
        return self._build_signed_response(serial_number, status)

    def _fetch_status_from_ca(self, serial_number: str) -> str:
        """Call the CA REST API to determine certificate status."""
        try:
            url = f"{CA_API_URL}/get-cert/{serial_number}"
            resp = requests.get(url, timeout=5)
            if resp.status_code == 404:
                return "UNKNOWN"
            resp.raise_for_status()
            data = resp.json()
            return data.get("status", "UNKNOWN")
        except requests.RequestException as exc:
            logger.error("CA lookup failed: %s", exc)
            return "UNKNOWN"

    def _build_signed_response(self, serial: str, status: str) -> dict:
        """
        Build the OCSP response body and sign it with Dilithium3.

        The response body is JSON-serialised with sorted keys before signing
        to ensure deterministic byte representation across platforms.
        """
        now = datetime.now(timezone.utc)
        response_body = {
            "serial": serial,
            "status": status,          # GOOD | REVOKED | UNKNOWN
            "produced_at": now.isoformat(),
            "next_update": None,       # OCSP stapling can cache until this time
            "responder_id": RESPONDER_ID,
        }

        payload = json.dumps(response_body, sort_keys=True).encode()

        # Sign with the OCSP Dilithium3 private key
        with oqs.Signature("Dilithium3", _ocsp_priv) as signer:
            signature = signer.sign(payload)

        response_body["signature"] = base64.b64encode(signature).decode()
        return response_body

    def get_public_key_b64(self) -> str:
        """Return the OCSP signing public key as base64 (for validator use)."""
        _ensure_signing_key()
        return base64.b64encode(_ocsp_pub).decode() if _ocsp_pub else ""
