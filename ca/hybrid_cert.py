"""
ca/hybrid_cert.py — Hybrid Certificate: RSA-2048 + Dilithium3 dual-signed.

A hybrid certificate is signed by BOTH a classical (RSA-2048) and a post-quantum
(Dilithium3) CA key. This ensures backward compatibility with legacy systems that
only understand RSA while simultaneously providing quantum resistance via Dilithium3.

Security rationale:
  - If RSA is broken (Shor's algorithm on a quantum computer), Dilithium3 still holds.
  - If an implementation flaw is found in Dilithium3, RSA-2048 still holds.
  - Both signatures must be valid for the certificate to be considered VALID.
"""

import base64
import json
import logging
import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

# RSA from the battle-tested 'cryptography' library (classical PKI)
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa, padding

# Dilithium3 from liboqs (NIST post-quantum standard)
import oqs  # type: ignore

logger = logging.getLogger(__name__)

KEYS_DIR = Path(os.getenv("CA_KEYS_DIR", "/app/keys"))
ISSUER_NAME = "PQ-PKI Hybrid CA / O=National Digital Identity Portal"


def _load_or_generate_rsa_ca_key() -> rsa.RSAPrivateKey:
    """
    Load RSA-2048 CA key from disk or generate a new one.
    RSA-2048 is not quantum-safe but is included for hybrid backward compatibility.
    """
    key_path = KEYS_DIR / "ca_rsa_private.pem"
    if key_path.exists():
        with open(key_path, "rb") as f:
            return serialization.load_pem_private_key(f.read(), password=None)

    # Generate RSA-2048 private key (2048-bit modulus → 112-bit classical security)
    private_key = rsa.generate_private_key(
        public_exponent=65537,   # Standard Fermat prime exponent
        key_size=2048,
    )
    pem_bytes = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    key_path.write_bytes(pem_bytes)
    try:
        os.chmod(key_path, 0o600)
    except Exception:
        pass
    logger.info("RSA-2048 CA key generated and saved.")
    return private_key


def _load_or_generate_dilithium_ca_keypair() -> tuple[bytes, bytes]:
    """Load or generate Dilithium3 CA keypair for the hybrid CA role."""
    pub_path = KEYS_DIR / "hybrid_ca_dilithium_public.key"
    priv_path = KEYS_DIR / "hybrid_ca_dilithium_private.key"

    if pub_path.exists() and priv_path.exists():
        return (
            base64.b64decode(pub_path.read_bytes()),
            base64.b64decode(priv_path.read_bytes()),
        )

    with oqs.Signature("Dilithium3") as signer:
        public_key = signer.generate_keypair()
        private_key = signer.export_secret_key()

    pub_path.write_bytes(base64.b64encode(public_key))
    priv_path.write_bytes(base64.b64encode(private_key))
    try:
        os.chmod(priv_path, 0o600)
    except Exception:
        pass
    logger.info("Dilithium3 hybrid CA keypair generated and saved.")
    return public_key, private_key


class HybridCertificate:
    """
    Issues and verifies hybrid certificates containing both RSA-2048 and Dilithium3 keys.
    The certificate body is signed by BOTH the RSA CA key (classical) AND the
    Dilithium3 CA key (post-quantum), providing layered cryptographic assurance.
    """

    def __init__(self) -> None:
        KEYS_DIR.mkdir(parents=True, exist_ok=True)
        # RSA CA signing key — classical security
        self._rsa_ca_key: rsa.RSAPrivateKey = _load_or_generate_rsa_ca_key()
        # Dilithium3 CA signing keys — post-quantum security
        self._dil_pub, self._dil_priv = _load_or_generate_dilithium_ca_keypair()

    # ── Public accessors ──────────────────────────────────────────────────────

    def get_rsa_ca_public_key_pem(self) -> str:
        """Return the RSA CA public key in PEM format (for legacy verifiers)."""
        pub = self._rsa_ca_key.public_key()
        return pub.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode()

    def get_dilithium_ca_public_key_b64(self) -> str:
        """Return the Dilithium3 CA public key as base64."""
        return base64.b64encode(self._dil_pub).decode()

    # ── Issuance ──────────────────────────────────────────────────────────────

    def issue_hybrid_cert(
        self,
        subject: str,
        rsa_pubkey_pem: str,
        dilithium_pubkey_b64: str,
        days_valid: int = 365,
    ) -> dict:
        """
        Issue a hybrid certificate.

        The certificate body contains BOTH the subject's RSA public key and its
        Dilithium3 public key. The CA signs the body with BOTH its RSA private key
        and its Dilithium3 private key.

        Args:
            subject:              Distinguished Name for the subject entity
            rsa_pubkey_pem:       Subject's RSA-2048 public key in PEM format
            dilithium_pubkey_b64: Subject's Dilithium3 public key (base64)
            days_valid:           Validity period in days

        Returns:
            dict  — the full hybrid certificate structure
        """
        now = datetime.now(timezone.utc)
        expires = now + timedelta(days=days_valid)
        serial = uuid.uuid4().hex

        cert_body = {
            "serial_number": serial,
            "version": 1,
            "subject": subject,
            "issuer": ISSUER_NAME,
            # Both keys are embedded so either classical or PQ verifier can use it
            "rsa_public_key": rsa_pubkey_pem,
            "dilithium_public_key": dilithium_pubkey_b64,
            "algorithm": "Hybrid-RSA2048-Dilithium3",
            "issued_at": now.isoformat(),
            "expires_at": expires.isoformat(),
            "status": "VALID",
            "cert_type": "hybrid",
        }

        # ── RSA-PKCS1v15 signature over the canonical JSON body ───────────────
        # PKCS#1 v1.5 with SHA-256 hashing is the classical standard for CA sigs.
        payload = json.dumps(cert_body, sort_keys=True).encode()
        rsa_signature = self._rsa_ca_key.sign(
            payload,
            padding.PKCS1v15(),      # Classical deterministic padding
            hashes.SHA256(),         # 256-bit collision-resistant hash
        )
        cert_body["rsa_signature"] = base64.b64encode(rsa_signature).decode()

        # ── Dilithium3 signature over the SAME canonical JSON body ────────────
        # We sign the payload BEFORE the RSA signature was appended, so both
        # signatures cover exactly the same set of fields (cert_body without sigs).
        with oqs.Signature("Dilithium3", self._dil_priv) as signer:
            dil_signature = signer.sign(payload)   # ~3293-byte PQ signature
        cert_body["dilithium_signature"] = base64.b64encode(dil_signature).decode()

        logger.info("Hybrid cert issued: serial=%s subject=%s", serial, subject)
        return cert_body

    # ── Verification ──────────────────────────────────────────────────────────

    def verify_hybrid_cert(self, cert: dict) -> dict:
        """
        Verify BOTH signatures on a hybrid certificate independently.

        Returns:
            {
              "rsa_valid":       bool,
              "dilithium_valid": bool,
              "fully_valid":     bool,   # True only if BOTH pass
              "reason":          str,
            }
        """
        # Reconstruct the original signed payload (cert body without signature fields)
        payload_dict = {
            k: v for k, v in cert.items()
            if k not in ("rsa_signature", "dilithium_signature")
        }
        payload = json.dumps(payload_dict, sort_keys=True).encode()

        rsa_valid = False
        dil_valid = False
        reasons = []

        # ── Verify RSA signature ──────────────────────────────────────────────
        try:
            rsa_sig = base64.b64decode(cert["rsa_signature"])
            rsa_ca_pub = self._rsa_ca_key.public_key()
            # verify() raises InvalidSignature if sig doesn't match
            rsa_ca_pub.verify(rsa_sig, payload, padding.PKCS1v15(), hashes.SHA256())
            rsa_valid = True
        except Exception as exc:
            reasons.append(f"RSA sig invalid: {exc}")

        # ── Verify Dilithium3 signature ───────────────────────────────────────
        try:
            dil_sig = base64.b64decode(cert["dilithium_signature"])
            with oqs.Signature("Dilithium3") as verifier:
                dil_valid = verifier.verify(payload, dil_sig, self._dil_pub)
            if not dil_valid:
                reasons.append("Dilithium3 sig invalid")
        except Exception as exc:
            reasons.append(f"Dilithium3 verify error: {exc}")

        fully_valid = rsa_valid and dil_valid
        reason = "Both signatures valid" if fully_valid else "; ".join(reasons)
        return {
            "rsa_valid": rsa_valid,
            "dilithium_valid": dil_valid,
            "fully_valid": fully_valid,
            "reason": reason,
        }
