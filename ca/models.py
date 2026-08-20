"""
ca/models.py — Pydantic request/response models for the CA REST API.
"""

from pydantic import BaseModel, Field
from typing import Literal, Optional


class IssueCertRequest(BaseModel):
    subject: str = Field(..., description="Distinguished Name (e.g. 'CN=Alice,O=GovPortal')")
    public_key: str = Field(..., description="Base64-encoded subject public key")
    cert_type: Literal["pq", "hybrid"] = Field("pq", description="'pq' or 'hybrid'")


class RevokeCertRequest(BaseModel):
    serial_number: str = Field(..., description="Serial number of certificate to revoke")


class CertificateResponse(BaseModel):
    serial_number: str
    version: int
    subject: str
    issuer: str
    public_key: str
    algorithm: str
    signature: str
    issued_at: str
    expires_at: str
    status: str
    cert_type: str


class VerifyResponse(BaseModel):
    valid: bool
    latency_ms: float
    reason: str


class HealthResponse(BaseModel):
    service: str
    status: str
    total_certs: int
