"""
ca/database.py — SQLite database setup using SQLAlchemy for certificate storage.
"""

import os
from datetime import datetime
from sqlalchemy import create_engine, Column, String, DateTime, Text, Enum
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

# Use SQLite for development, PostgreSQL for production
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:////app/data/ca.db")

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if "sqlite" in DATABASE_URL else {},
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


class CertificateRecord(Base):
    """SQLAlchemy model for the certificates table."""
    __tablename__ = "certificates"

    serial_number = Column(String(64), primary_key=True, index=True)
    subject        = Column(String(256), nullable=False)
    public_key     = Column(Text, nullable=False)           # Base64 encoded
    algorithm      = Column(String(64), nullable=False)     # "Dilithium3" or "Hybrid"
    signature      = Column(Text, nullable=False)           # Base64 encoded CA signature
    issued_at      = Column(DateTime, default=datetime.utcnow)
    expires_at     = Column(DateTime, nullable=False)
    status         = Column(
        Enum("VALID", "REVOKED", "EXPIRED", name="cert_status"),
        default="VALID",
    )
    cert_type      = Column(String(16), default="pq")       # "pq" or "hybrid"


def init_db() -> None:
    """Create all tables if they do not exist."""
    Base.metadata.create_all(bind=engine)


def get_db():
    """FastAPI dependency: yields a database session."""
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# ── CRUD helpers ──────────────────────────────────────────────────────────────

def save_cert(db: Session, cert: dict) -> CertificateRecord:
    """Persist a new certificate record to the database."""
    record = CertificateRecord(
        serial_number=cert["serial_number"],
        subject=cert["subject"],
        public_key=cert["public_key"],
        algorithm=cert["algorithm"],
        signature=cert["signature"],
        issued_at=datetime.fromisoformat(cert["issued_at"]),
        expires_at=datetime.fromisoformat(cert["expires_at"]),
        status=cert.get("status", "VALID"),
        cert_type=cert.get("cert_type", "pq"),
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def get_cert(db: Session, serial_number: str) -> CertificateRecord | None:
    """Retrieve a certificate by serial number."""
    return (
        db.query(CertificateRecord)
        .filter(CertificateRecord.serial_number == serial_number)
        .first()
    )


def revoke_cert(db: Session, serial_number: str) -> bool:
    """Mark a certificate as REVOKED. Returns True on success, False if not found."""
    record = get_cert(db, serial_number)
    if not record:
        return False
    record.status = "REVOKED"
    db.commit()
    return True


def get_all_certs(db: Session) -> list[CertificateRecord]:
    """Return all certificate records."""
    return db.query(CertificateRecord).all()
