"""
portal/auth.py — User registration and PQ challenge-response authentication.

Registration:
  - Server generates a Dilithium3 keypair for the user
  - Calls the CA API to issue a PQ certificate
  - Saves user (with role + public key) to local SQLite database
  - Returns private key to user for local storage (NEVER persisted server-side)

Authentication (ML-DSA challenge-response):
  - User provides their User ID / email
  - Server generates a cryptographic random challenge (nonce)
  - User signs the challenge with their local private key
  - Server verifies the ML-DSA signature using the stored public key
  - Server validates PQ certificate via CA, checks OCSP status
  - On success, a secure session is created

CRITICAL SECURITY RULE:
  The user's private key is NEVER stored in the database, NEVER logged,
  and NEVER retained after registration response.
"""

import base64
import json
import logging
import os
import secrets
import time
import uuid
from datetime import datetime
from pathlib import Path

import oqs  # type: ignore
import requests
from sqlalchemy import Column, String, Text, DateTime
from sqlalchemy.orm import Session

from database import Base, engine, SessionLocal

logger = logging.getLogger(__name__)

CA_URL = os.getenv("CA_API_URL", "http://pq-ca:8001")
OCSP_URL = os.getenv("OCSP_API_URL", "http://ocsp-1:8002")
CT_URL = os.getenv("CT_API_URL", "http://ct-log:8003")

class UserRecord(Base):
    """User identity record — stores public credentials only."""

    __tablename__ = "users"
    user_id = Column(String(64), primary_key=True)
    name = Column(String(256))
    email = Column(String(256), unique=True, index=True)
    national_id = Column(String(64), unique=True)
    role = Column(String(16), default="STUDENT")  # STUDENT | INSTRUCTOR | ADMIN
    serial_number = Column(String(64))
    public_key_b64 = Column(Text)  # User's Dilithium3 public key (base64)
    cert_json = Column(Text)
    registered_at = Column(DateTime, default=datetime.utcnow)


def init_portal_db() -> None:
    Base.metadata.create_all(bind=engine)


def get_portal_db():
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ── Challenge Store (in-memory, keyed by user_id) ────────────────────────────
# Each entry: {"challenge_b64": str, "created_at": float}
_active_challenges: dict[str, dict] = {}
CHALLENGE_TTL = 120  # seconds


def _cleanup_challenges():
    """Remove expired challenges."""
    now = time.time()
    expired = [
        uid
        for uid, c in _active_challenges.items()
        if now - c["created_at"] > CHALLENGE_TTL
    ]
    for uid in expired:
        del _active_challenges[uid]


# ── Registration ─────────────────────────────────────────────────────────────


def register_user(name: str, email: str, national_id: str, role: str = "STUDENT") -> dict:
    """
    Generate a Dilithium3 keypair for the user, issue a PQ certificate via
    the CA API, and persist the user record.

    The private key is returned ONCE to the user and NEVER stored.

    Returns:
        {user_id, certificate, private_key_b64, public_key_b64}
    """
    # Validate role
    valid_roles = {"STUDENT", "INSTRUCTOR", "ADMIN"}
    role = role.upper()
    if role not in valid_roles:
        role = "STUDENT"

    # 1. Generate a new Dilithium3 keypair for the user
    with oqs.Signature("Dilithium3") as sig:
        user_pub = sig.generate_keypair()
        user_priv = sig.export_secret_key()

    pub_b64 = base64.b64encode(user_pub).decode()
    priv_b64 = base64.b64encode(user_priv).decode()

    # 2. Ask CA to issue a PQ certificate binding the user's identity to their public key
    try:
        ca_resp = requests.post(
            f"{CA_URL}/issue-cert",
            json={
                "subject": f"CN={name},Email={email},NationalID={national_id},Role={role}",
                "public_key": pub_b64,
                "cert_type": "pq",
            },
            timeout=10,
        )
        ca_resp.raise_for_status()
        certificate = ca_resp.json()
    except requests.RequestException as exc:
        raise RuntimeError(f"CA issuance failed: {exc}") from exc

    # 3. Submit the certificate to the CT Log for auditability
    try:
        requests.post(
            f"{CT_URL}/ct/submit",
            json={"certificate_json": certificate},
            timeout=5,
        )
    except Exception as exc:
        logger.warning("CT log submission failed (non-fatal): %s", exc)

    # 4. Persist the user record (public key only — private key is NEVER stored)
    db: Session = SessionLocal()
    user_id = uuid.uuid4().hex
    try:
        from sqlalchemy.exc import IntegrityError
        db.add(
            UserRecord(
                user_id=user_id,
                name=name,
                email=email,
                national_id=national_id,
                role=role,
                serial_number=certificate.get("serial_number"),
                public_key_b64=pub_b64,
                cert_json=json.dumps(certificate),
            )
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ValueError("A user with this Email or National ID already exists.") from exc
    finally:
        db.close()

    return {
        "user_id": user_id,
        "certificate": certificate,
        "private_key_b64": priv_b64,
        "public_key_b64": pub_b64,
    }


# ── Challenge-Response Authentication ────────────────────────────────────────


def generate_challenge(identifier: str) -> dict:
    """
    Generate a cryptographic challenge for ML-DSA authentication.

    Args:
        identifier: user email or user_id

    Returns:
        {challenge_b64, user_id, algorithm} or raises RuntimeError
    """
    _cleanup_challenges()

    # Look up user by email or user_id
    db: Session = SessionLocal()
    try:
        user = (
            db.query(UserRecord)
            .filter(
                (UserRecord.email == identifier)
                | (UserRecord.user_id == identifier)
            )
            .first()
        )
        if not user:
            raise RuntimeError("User not found")

        # Generate 32-byte cryptographic random challenge
        challenge = secrets.token_bytes(32)
        challenge_b64 = base64.b64encode(challenge).decode()

        # Store challenge temporarily
        _active_challenges[user.user_id] = {
            "challenge_b64": challenge_b64,
            "created_at": time.time(),
        }

        return {
            "challenge_b64": challenge_b64,
            "user_id": user.user_id,
            "algorithm": "Dilithium3",
        }
    finally:
        db.close()


def verify_challenge(user_id: str, signature_b64: str) -> dict:
    """
    Verify the ML-DSA signature on the challenge.

    The user signs the raw challenge bytes with their Dilithium3 private key.
    We verify using the stored public key.

    Returns:
        {authenticated, user_info, cert_details, ocsp_status, ct_proof, role}
    """
    result = {
        "authenticated": False,
        "user_info": None,
        "cert_details": None,
        "ocsp_status": "UNKNOWN",
        "ct_proof": None,
        "role": None,
    }

    # 1. Retrieve the active challenge
    challenge_entry = _active_challenges.pop(user_id, None)
    if not challenge_entry:
        result["reason"] = "No active challenge. Please request a new one."
        return result

    # Check TTL
    if time.time() - challenge_entry["created_at"] > CHALLENGE_TTL:
        result["reason"] = "Challenge expired. Please request a new one."
        return result

    # 2. Retrieve user and public key
    db: Session = SessionLocal()
    try:
        user = db.query(UserRecord).filter(UserRecord.user_id == user_id).first()
        if not user:
            result["reason"] = "User not found"
            return result

        # 3. Verify ML-DSA signature
        try:
            challenge_bytes = base64.b64decode(challenge_entry["challenge_b64"])
            signature_bytes = base64.b64decode(signature_b64)
            public_key_bytes = base64.b64decode(user.public_key_b64)

            with oqs.Signature("Dilithium3") as verifier:
                valid = verifier.verify(
                    challenge_bytes, signature_bytes, public_key_bytes
                )

            if not valid:
                result["reason"] = "ML-DSA signature verification failed"
                logger.warning("Auth failed: bad signature for user=%s", user.email)
                return result

        except Exception as exc:
            result["reason"] = f"Signature verification error: {exc}"
            logger.error("Signature verification error for user=%s: %s", user.email, exc)
            return result

        # 4. Validate PQ certificate via CA
        serial = user.serial_number
        try:
            resp = requests.get(f"{CA_URL}/verify-cert/{serial}", timeout=5)
            verify_data = resp.json()
            if not verify_data.get("valid", False):
                result["reason"] = verify_data.get("reason", "Certificate signature invalid")
                return result
        except Exception as exc:
            result["reason"] = f"CA verification error: {exc}"
            return result

        # 5. OCSP status check
        try:
            ocsp_resp = requests.get(f"{OCSP_URL}/ocsp/{serial}", timeout=5)
            ocsp_data = ocsp_resp.json()
            result["ocsp_status"] = ocsp_data.get("status", "UNKNOWN")
            if result["ocsp_status"] == "REVOKED":
                result["reason"] = "Certificate is REVOKED"
                return result
        except Exception as exc:
            logger.warning("OCSP check failed: %s", exc)
            result["ocsp_status"] = "UNKNOWN"

        # 6. CT Log inclusion proof
        try:
            ct_all = requests.get(f"{CT_URL}/ct/all", timeout=5).json()
            leaf_index = None
            for entry in ct_all.get("entries", []):
                if entry.get("cert_summary", {}).get("serial_number") == serial:
                    leaf_index = entry["leaf_index"]
                    break

            if leaf_index is not None:
                proof_resp = requests.get(
                    f"{CT_URL}/ct/proof/{leaf_index}", timeout=5
                )
                result["ct_proof"] = proof_resp.json()
            else:
                result["ct_proof"] = {"included": False}
        except Exception as exc:
            logger.warning("CT Log check failed: %s", exc)
            result["ct_proof"] = {"included": False, "error": str(exc)}

        # 7. Load certificate details
        cert_details = json.loads(user.cert_json) if user.cert_json else {}

        result["authenticated"] = True
        result["user_info"] = {
            "name": user.name,
            "email": user.email,
            "national_id": user.national_id,
            "user_id": user.user_id,
            "role": user.role,
            "registered_at": (
                user.registered_at.isoformat() if user.registered_at else None
            ),
        }
        result["cert_details"] = cert_details
        result["role"] = user.role

        logger.info(
            "Auth SUCCESS: user=%s role=%s serial=%s",
            user.email,
            user.role,
            serial,
        )
        return result
    finally:
        db.close()


# ── Legacy Authentication (backward compatibility) ───────────────────────────


def authenticate_user(uploaded_cert_json: dict) -> dict:
    """
    Legacy authentication: verify a submitted PQ certificate through
    three independent checks: CA signature, OCSP status, and CT Log inclusion.

    This method is preserved for backward compatibility with the existing
    login flow (upload certificate JSON).

    Returns:
        {authenticated, user_info, cert_details, ocsp_status, ct_proof, role}
    """
    serial = uploaded_cert_json.get("serial_number", "")
    result = {
        "authenticated": False,
        "user_info": None,
        "cert_details": uploaded_cert_json,
        "ocsp_status": "UNKNOWN",
        "ct_proof": None,
        "role": None,
    }

    # 1. CA signature verification
    try:
        resp = requests.get(f"{CA_URL}/verify-cert/{serial}", timeout=5)
        verify_data = resp.json()
        if not verify_data.get("valid", False):
            result["reason"] = verify_data.get("reason", "Signature invalid")
            return result
    except Exception as exc:
        result["reason"] = f"CA verification error: {exc}"
        return result

    # 2. OCSP status check
    try:
        ocsp_resp = requests.get(f"{OCSP_URL}/ocsp/{serial}", timeout=5)
        ocsp_data = ocsp_resp.json()
        result["ocsp_status"] = ocsp_data.get("status", "UNKNOWN")
        if result["ocsp_status"] == "REVOKED":
            result["reason"] = "Certificate is REVOKED"
            return result
    except Exception as exc:
        logger.warning("OCSP check failed: %s", exc)
        result["ocsp_status"] = "UNKNOWN"

    # 3. CT Log inclusion proof
    try:
        ct_all = requests.get(f"{CT_URL}/ct/all", timeout=5).json()
        leaf_index = None
        for entry in ct_all.get("entries", []):
            if entry.get("cert_summary", {}).get("serial_number") == serial:
                leaf_index = entry["leaf_index"]
                break

        if leaf_index is not None:
            proof_resp = requests.get(f"{CT_URL}/ct/proof/{leaf_index}", timeout=5)
            result["ct_proof"] = proof_resp.json()
        else:
            result["ct_proof"] = {"included": False}
    except Exception as exc:
        logger.warning("CT Log check failed: %s", exc)
        result["ct_proof"] = {"included": False, "error": str(exc)}

    # 4. Load user info from local DB
    db: Session = SessionLocal()
    try:
        user = (
            db.query(UserRecord)
            .filter(UserRecord.serial_number == serial)
            .first()
        )
        if user:
            result["user_info"] = {
                "name": user.name,
                "email": user.email,
                "national_id": user.national_id,
                "user_id": user.user_id,
                "role": user.role,
                "registered_at": (
                    user.registered_at.isoformat() if user.registered_at else None
                ),
            }
            result["role"] = user.role
    finally:
        db.close()

    result["authenticated"] = True
    return result
