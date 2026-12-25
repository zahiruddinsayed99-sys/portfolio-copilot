"""SQLite session management, WAL configuration, and atomic backup/restore."""

from collections.abc import Generator
import os
from pathlib import Path
import sqlite3
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.app.config import REPO_ROOT, get_settings


class Base(DeclarativeBase):
    """Declarative base for all SQLite ORM models."""


def _ensure_sqlite_parent_dir(database_url: str) -> None:
    if database_url in ("sqlite:///:memory:", "sqlite://"):
        return
    if database_url.startswith("sqlite:///"):
        raw_path = database_url.removeprefix("sqlite:///")
        path = Path(raw_path)
        if not path.is_absolute():
            path = REPO_ROOT / path
        path.parent.mkdir(parents=True, exist_ok=True)


def create_sqlite_engine(database_url: str | None = None) -> Engine:
    """Create a SQLite engine with foreign_keys=ON and WAL mode enabled."""
    url = database_url or get_settings().database_url
    _ensure_sqlite_parent_dir(url)
    engine = create_engine(
        url,
        connect_args={"check_same_thread": False},
        future=True,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()

    return engine


def get_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Build a SQLAlchemy sessionmaker bound to the given engine."""
    return sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


_default_engine: Engine | None = None
_default_session_factory: sessionmaker[Session] | None = None


def init_db(database_url: str | None = None) -> Engine:
    """Initialize engine and create all tables if they do not exist."""
    from backend.app.db import models  # noqa: F401

    global _default_engine, _default_session_factory
    engine = create_sqlite_engine(database_url)
    Base.metadata.create_all(bind=engine)
    _default_engine = engine
    _default_session_factory = get_session_factory(engine)
    return engine


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLite session."""
    global _default_engine, _default_session_factory
    if _default_session_factory is None:
        init_db()
    assert _default_session_factory is not None
    session = _default_session_factory()
    try:
        yield session
    finally:
        session.close()


def backup_sqlite_db(source_path: Path, backup_path: Path) -> Path:
    """Atomically back up a live SQLite database (WAL-safe) to backup_path."""
    if not source_path.exists():
        raise FileNotFoundError(f"Source database does not exist: {source_path}")
    backup_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = backup_path.with_name(f"{backup_path.name}.tmp")
    if tmp_path.exists():
        tmp_path.unlink()

    src_conn = sqlite3.connect(str(source_path))
    dst_conn = sqlite3.connect(str(tmp_path))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    os.replace(tmp_path, backup_path)
    return backup_path


def restore_sqlite_db(backup_path: Path, target_path: Path) -> Path:
    """Validate and atomically restore a SQLite backup to target_path."""
    if not backup_path.exists():
        raise FileNotFoundError(f"Backup database does not exist: {backup_path}")

    check_conn = sqlite3.connect(str(backup_path))
    try:
        integrity = check_conn.execute("PRAGMA integrity_check").fetchone()
        if not integrity or integrity[0] != "ok":
            raise ValueError(f"Backup failed integrity_check: {integrity}")
    finally:
        check_conn.close()

    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.with_name(f"{target_path.name}.restore.tmp")
    if tmp_path.exists():
        tmp_path.unlink()

    src_conn = sqlite3.connect(str(backup_path))
    dst_conn = sqlite3.connect(str(tmp_path))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    for suffix in ("-wal", "-shm"):
        sidecar = Path(f"{target_path}{suffix}")
        if sidecar.exists():
            sidecar.unlink()

    os.replace(tmp_path, target_path)
    return target_path
