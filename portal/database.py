import os
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DB_URL = os.getenv("PORTAL_DB_URL", "sqlite:////app/data/portal.db")

engine = create_engine(
    DB_URL,
    connect_args={"check_same_thread": False} if "sqlite" in DB_URL else {},
)
SessionLocal = sessionmaker(bind=engine)

class Base(DeclarativeBase):
    pass
