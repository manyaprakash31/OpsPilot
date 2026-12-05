import os
import logging
import tempfile
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.pool import NullPool
from app.config import settings

logger = logging.getLogger("opspilot.database")

def _normalize_db_url(raw_url: str) -> str:
    """Strips accidental quotes/whitespace and normalizes PostgreSQL driver schemes."""
    db_url = (raw_url or "").strip().strip('"').strip("'")
    if not db_url:
        db_url = "sqlite:///./opspilot.db"

    if db_url.startswith("postgres://"):
        db_url = db_url.replace("postgres://", "postgresql+psycopg://", 1)
    elif db_url.startswith("postgresql+psycopg2://"):
        db_url = db_url.replace("postgresql+psycopg2://", "postgresql+psycopg://", 1)
    elif db_url.startswith("postgresql://"):
        db_url = db_url.replace("postgresql://", "postgresql+psycopg://", 1)

    return db_url

def get_engine():
    db_url = _normalize_db_url(settings.DATABASE_URL)

    try:
        if db_url.startswith("sqlite"):
            # On read-only serverless filesystems (e.g., Vercel without DATABASE_URL), write SQLite to temp dir
            if db_url == "sqlite:///./opspilot.db" and (os.environ.get("VERCEL") or not os.access(".", os.W_OK)):
                tmp_db = os.path.join(tempfile.gettempdir(), "opspilot.db").replace("\\", "/")
                logger.warning(f"Read-only or Vercel filesystem detected; falling back to SQLite at {tmp_db}")
                db_url = f"sqlite:///{tmp_db}"
            logger.info("Configuring SQLite database engine.")
            return create_engine(
                db_url,
                connect_args={"check_same_thread": False},
                pool_pre_ping=True
            )

        logger.info("Configuring PostgreSQL database engine.")
        if os.environ.get("VERCEL"):
            # Serverless functions should not keep idle session-pool connections open across invocations
            return create_engine(
                db_url,
                connect_args={"connect_timeout": 5},
                poolclass=NullPool
            )
        return create_engine(
            db_url,
            connect_args={"connect_timeout": 5},
            pool_pre_ping=True,
            pool_size=10,
            max_overflow=20,
            pool_recycle=300
        )
    except Exception as e:
        logger.error(f"Invalid DATABASE_URL configuration; falling back to unreachable local placeholder: {e}")
        fallback_db = os.path.join(tempfile.gettempdir(), "opspilot_fallback.db").replace("\\", "/")
        return create_engine(
            f"sqlite:///{fallback_db}",
            connect_args={"check_same_thread": False},
            pool_pre_ping=True
        )

engine = get_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    """FastAPI dependency for yielding database session with automatic cleanup."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
