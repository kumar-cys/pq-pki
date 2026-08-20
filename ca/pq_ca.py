"""
ca/pq_ca.py — Post-Quantum Certificate Authority using Dilithium3.

Dilithium3 is a lattice-based digital signature algorithm (CRYSTALS-Dilithium)
standardised by NIST as ML-DSA. It provides security against quantum computer
attacks while remaining practical on classical hardware.
"""

import base64
import json
import logging
import os
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

# liboqs provides the NIST-standardised post-quantum algorithms
import oqs  # type: ignore

logger = logging.getLogger(__name__)

KEYS_DIR = Path(os.getenv("CA_KEYS_DIR", "/app/keys"))
ISSUER_NAME = "PQ-PKI Root CA / O=National Digital Identity Portal"


class PQCertificateAuthority:
    """
    Certificate Authority that uses Dilithium3 for all signing operations.
    Dilithium3 offers NIST security level 3 (~AES-192 equivalent).
    """

    def __init__(self) -> None:
        # In-memory cache of the CA's raw key material
        self._public_key: bytes | None = None
        self._private_key: bytes | None = None

        # Ensure key directory exists before trying to load
        KEYS_DIR.mkdir(parents=True, exist_ok=True)
        self._load_or_generate_keypair()

    # ── Key Management ────────────────────────────────────────────────────────

    def _load_or_generate_keypair(self) -> None:
        """Load existing CA keys from disk or generate a new keypair on first run."""
        pub_path = KEYS_DIR / "ca_public.key"
        priv_path = KEYS_DIR / "ca_private.key"

        if pub_path.exists() and priv_path.exists():
            # Load persisted keys (base64 stored for OS portability)
            self._public_key = base64.b64decode(pub_path.read_bytes())
            self._private_key = base64.b64decode(priv_path.read_bytes())
            logger.info("CA keypair loaded from disk.")
        else:
            self.generate_root_keypair()

    def generate_root_keypair(self) -> dict:
        """
        Generate a new Dilithium3 root keypair and persist it to disk.

        Dilithium3 key sizes:
        - Public key  : 1452 bytes
        - Private key : 3000 bytes
        - Signature   : 3293 bytes
        """
        # Use oqs context manager to ensure the signer is freed after use
        with oqs.Signature("Dilithium3") as signer:
            # generate_keypair() creates a fresh keypair and returns the public key;
            # the private key is retained internally and accessible via export_secret_key()
            public_key = signer.generate_keypair()
            private_key = signer.export_secret_key()

        self._public_key = public_key
        self._private_key = private_key

        # Persist keys as base64 so they survive encoding issues on Windows
        pub_path = KEYS_DIR / "ca_public.key"
        priv_path = KEYS_DIR / "ca_private.key"
        pub_path.write_bytes(base64.b64encode(public_key))
        # Restrict permissions on the private key (best-effort on Windows)
        priv_path.write_bytes(base64.b64encode(private_key))
        try:
            os.chmod(priv_path, 0o600)
        except Exception:
            pass

        logger.info("New CA root keypair generated and saved.")
        return {
            "public_key_b64": base64.b64encode(public_key).decode(),
            "algorithm": "Dilithium3",
        }

    # ── Certificate Issuance ─────────────────────────────────────────────────

    def issue_certificate(
        self,
        subject_name: str,
        subject_public_key: str,
        days_valid: int = 365,
        cert_type: str = "pq",
    ) -> dict:
        """
        Issue a Dilithium3-signed certificate for the given subject.

        The certificate body is JSON-encoded before signing so it can be
        deterministically reconstructed for verification.
        """
        if self._private_key is None:
            raise RuntimeError("CA private key is not loaded.")

        now = datetime.now(timezone.utc)
        expires = now + timedelta(days=days_valid)

        # Unique serial derived from UUIDv4 for collision resistance
        serial = uuid.uuid4().hex

        cert_body = {
            "serial_number": serial,
            "version": 1,
            "subject": subject_name,
            "issuer": ISSUER_NAME,
            "public_key": subject_public_key,   # Subject's own public key (base64)
            "algorithm": "Dilithium3",
            "issued_at": now.isoformat(),
            "expires_at": expires.isoformat(),
            "status": "VALID",
            "cert_type": cert_type,
        }

        # Sign the canonical JSON representation of the cert body.
        # Sorting keys guarantees the same byte sequence on every platform.
        payload = json.dumps(cert_body, sort_keys=True).encode()
        logger.info("SIGN PAYLOAD: %r", payload)

        with oqs.Signature("Dilithium3", self._private_key) as signer:
            # sign() produces a Dilithium3 signature (~3293 bytes)
            signature_bytes = signer.sign(payload)

        cert_body["signature"] = base64.b64encode(signature_bytes).decode()
        logger.info("Certificate issued: serial=%s subject=%s", serial, subject_name)
        return cert_body

    # ── Revocation ───────────────────────────────────────────────────────────

    def revoke_certificate(self, serial_number: str, db_session) -> bool:
        """
        Mark the certificate as REVOKED in the database.
        The actual enforcement happens at OCSP query time.
        """
        from database import revoke_cert  # local import to avoid circular deps
        result = revoke_cert(db_session, serial_number)
        if result:
            logger.warning("Certificate REVOKED: serial=%s", serial_number)
        return result

    # ── Verification ─────────────────────────────────────────────────────────

    def verify_certificate(self, cert_dict: dict) -> tuple[bool, float, str]:
        """
        Verify the Dilithium3 signature on a certificate.

        Returns:
            (valid: bool, latency_ms: float, reason: str)

        The certificate body is reconstructed without the 'signature' field,
        JSON-encoded with sorted keys, and verified against the raw signature
        using the CA's public key.
        """
        if self._public_key is None:
            return False, 0.0, "CA public key not loaded"

        t_start = time.perf_counter()
        try:
            sig_b64 = cert_dict.get("signature")
            if not sig_b64:
                return False, 0.0, "Missing signature field"

            # Reconstruct the signed payload (all fields except 'signature')
            payload_dict = {k: v for k, v in cert_dict.items() if k != "signature"}
            payload = json.dumps(payload_dict, sort_keys=True).encode()
            logger.info("VERIFY PAYLOAD: %r", payload)

            signature = base64.b64decode(sig_b64)

            with oqs.Signature("Dilithium3") as verifier:
                # verify() returns True if signature is authentic
                valid = verifier.verify(payload, signature, self._public_key)

            latency_ms = (time.perf_counter() - t_start) * 1000
            reason = "Signature valid" if valid else "Signature invalid"
            logger.info("Cert verified: serial=%s valid=%s latency=%.2fms",
                        cert_dict.get("serial_number"), valid, latency_ms)
            return valid, latency_ms, reason

        except Exception as exc:
            latency_ms = (time.perf_counter() - t_start) * 1000
            logger.error("Verification error: %s", exc)
            return False, latency_ms, f"Verification error: {exc}"

    # ── Public key accessors ─────────────────────────────────────────────────

    def get_public_key_b64(self) -> str:
        """Return the CA public key as a base64 string."""
        if self._public_key is None:
            return ""
        return base64.b64encode(self._public_key).decode()
