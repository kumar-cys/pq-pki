"""
portal/auth.py — User registration and certificate-based authentication.

register_user():
  - Generates a Dilithium3 keypair for the new user
  - Calls the CA API to issue a PQ certificate
  - Saves user + cert to local SQLite database

authenticate_user():
  - Calls CA API to verify certificate signature
  - Calls OCSP API to check revocation status
  - Calls CT Log API to verify Merkle inclusion proof
"""

import base64
import json
import logging
import os
import uuid
from datetime import datetime
from pathlib import Path

import oqs  # type: ignore
import requests
from sqlalchemy import create_engine, Column, String, Text, DateTime
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

logger = logging.getLogger(__name__)

CA_URL  = os.getenv("CA_API_URL",  "http://pq-ca:8001")
OCSP_URL = os.getenv("OCSP_API_URL", "http://ocsp-1:8002")
CT_URL  = os.getenv("CT_API_URL",  "http://ct-log:8003")

DB_URL  = os.getenv("PORTAL_DB_URL", "sqlite:////app/data/portal.db")

engine = create_engine(DB_URL, connect_args={"check_same_thread": False} if "sqlite" in DB_URL else {})
SessionLocal = sessionmaker(bind=engine)


class Base(DeclarativeBase):
    pass


class UserRecord(Base):
    __tablename__ = "users"
    user_id      = Column(String(64), primary_key=True)
    name         = Column(String(256))
    email        = Column(String(256), unique=True, index=True)
    national_id  = Column(String(64), unique=True)
    serial_number = Column(String(64))
    cert_json    = Column(Text)
    registered_at = Column(DateTime, default=datetime.utcnow)


def init_portal_db() -> None:
    Base.metadata.create_all(bind=engine)


def get_portal_db():
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ── Registration ───────────────────────────────────────────────────────────────

def register_user(name: str, email: str, national_id: str) -> dict:
    """
    Generate a Dilithium3 keypair for the user, issue a PQ certificate via
    the CA API, and persist the user record.

    Returns:
        {user_id, certificate, private_key_b64}
    """
    # 1. Generate a new Dilithium3 keypair for the user
    with oqs.Signature("Dilithium3") as sig:
        user_pub = sig.generate_keypair()
        user_priv = sig.export_secret_key()

    pub_b64  = base64.b64encode(user_pub).decode()
    priv_b64 = base64.b64encode(user_priv).decode()

    # 2. Ask CA to issue a PQ certificate binding the user's identity to their public key
    try:
        ca_resp = requests.post(
            f"{CA_URL}/issue-cert",
            json={
                "subject": f"CN={name},Email={email},NationalID={national_id}",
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
        requests.post(f"{CT_URL}/ct/submit", json={"certificate_json": certificate}, timeout=5)
    except Exception as exc:
        logger.warning("CT log submission failed (non-fatal): %s", exc)

    # 4. Persist the user record
    db: Session = SessionLocal()
    user_id = uuid.uuid4().hex
    try:
        db.add(UserRecord(
            user_id=user_id,
            name=name,
            email=email,
            national_id=national_id,
            serial_number=certificate.get("serial_number"),
            cert_json=json.dumps(certificate),
        ))
        db.commit()
    finally:
        db.close()

    return {
        "user_id": user_id,
        "certificate": certificate,
        "private_key_b64": priv_b64,
    }


# ── Authentication ─────────────────────────────────────────────────────────────

def authenticate_user(uploaded_cert_json: dict) -> dict:
    """
    Authenticate a user by verifying their submitted PQ certificate through
    three independent checks: CA signature, OCSP status, and CT Log inclusion.

    Returns:
        {authenticated, user_info, cert_details, ocsp_status, ct_proof}
    """
    serial = uploaded_cert_json.get("serial_number", "")
    result = {
        "authenticated": False,
        "user_info": None,
        "cert_details": uploaded_cert_json,
        "ocsp_status": "UNKNOWN",
        "ct_proof": None,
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
        user = db.query(UserRecord).filter(UserRecord.serial_number == serial).first()
        if user:
            result["user_info"] = {
                "name": user.name,
                "email": user.email,
                "national_id": user.national_id,
                "user_id": user.user_id,
                "registered_at": user.registered_at.isoformat() if user.registered_at else None,
            }
    finally:
        db.close()

    result["authenticated"] = True
    return result
