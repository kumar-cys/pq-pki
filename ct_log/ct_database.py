"""
ct_log/ct_database.py — SQLite database for Certificate Transparency log entries.
"""

import os
from datetime import datetime
from sqlalchemy import create_engine, Column, Integer, String, DateTime, Text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

DATABASE_URL = os.getenv("CT_DATABASE_URL", "sqlite:////app/data/ct.db")

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False} if "sqlite" in DATABASE_URL else {},
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


class CTEntry(Base):
    """A single CT log entry corresponding to a leaf in the Merkle tree."""
    __tablename__ = "ct_entries"

    id         = Column(Integer, primary_key=True, index=True, autoincrement=True)
    leaf_index = Column(Integer, unique=True, nullable=False, index=True)
    leaf_hash  = Column(String(64), nullable=False)   # SHA-256 hex digest of cert JSON
    cert_json  = Column(Text, nullable=False)          # Full cert JSON string
    logged_at  = Column(DateTime, default=datetime.utcnow)


def init_ct_db() -> None:
    """Create CT tables if not yet created."""
    Base.metadata.create_all(bind=engine)


def get_ct_db():
    """FastAPI dependency: yields a DB session."""
    db: Session = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def save_ct_entry(db: Session, leaf_index: int, leaf_hash: str, cert_json: str) -> CTEntry:
    entry = CTEntry(leaf_index=leaf_index, leaf_hash=leaf_hash, cert_json=cert_json)
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


def get_all_entries(db: Session) -> list[CTEntry]:
    return db.query(CTEntry).order_by(CTEntry.leaf_index).all()


def get_entry_by_index(db: Session, index: int) -> CTEntry | None:
    return db.query(CTEntry).filter(CTEntry.leaf_index == index).first()
