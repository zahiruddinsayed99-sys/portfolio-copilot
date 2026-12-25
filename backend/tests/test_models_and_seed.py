"""Tests for SQLite WAL mode, unique constraints, atomic backup/restore, and seeding."""

from datetime import date
from pathlib import Path
import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from backend.app.db.models import Instrument, MarketOHLCV, SyncRun
from backend.app.db.seed_instruments import SEED_INSTRUMENTS, seed_instruments
from backend.app.db.session import (
    backup_sqlite_db,
    create_sqlite_engine,
    get_session_factory,
    init_db,
    restore_sqlite_db,
)


def test_sqlite_wal_and_foreign_keys_enabled(tmp_path: Path) -> None:
    db_file = tmp_path / "wal_test.db"
    engine = create_sqlite_engine(f"sqlite:///{db_file.as_posix()}")
    with engine.connect() as conn:
        journal_mode = conn.execute(text("PRAGMA journal_mode")).scalar_one()
        fk_enabled = conn.execute(text("PRAGMA foreign_keys")).scalar_one()
    engine.dispose()

    assert str(journal_mode).lower() == "wal"
    assert fk_enabled == 1


def test_seed_instruments_idempotent(tmp_path: Path) -> None:
    db_file = tmp_path / "seed_test.db"
    engine = init_db(f"sqlite:///{db_file.as_posix()}")
    SessionLocal = get_session_factory(engine)

    with SessionLocal() as session:
        first = seed_instruments(session)
        second = seed_instruments(session)
        count = len(session.scalars(select(Instrument)).all())

    engine.dispose()
    assert len(SEED_INSTRUMENTS) == 17
    assert first == {"inserted": 17, "updated": 0, "total": 17}
    assert second == {"inserted": 0, "updated": 0, "total": 17}
    assert count == 17


def test_unique_constraints_prevent_duplicates(tmp_path: Path) -> None:
    db_file = tmp_path / "unique_test.db"
    engine = init_db(f"sqlite:///{db_file.as_posix()}")
    SessionLocal = get_session_factory(engine)

    with SessionLocal() as session:
        seed_instruments(session)
        inst = session.scalar(select(Instrument).where(Instrument.symbol == "SENSEXIETF.NS"))
        assert inst is not None

        session.add(
            MarketOHLCV(
                instrument_id=inst.id,
                trade_date=date(2026, 12, 24),
                open=800.0,
                high=810.0,
                low=795.0,
                close=805.0,
                volume=10000.0,
            )
        )
        session.commit()

        session.add(
            MarketOHLCV(
                instrument_id=inst.id,
                trade_date=date(2026, 12, 24),
                open=800.0,
                high=810.0,
                low=795.0,
                close=805.0,
                volume=10000.0,
            )
        )
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

        session.add(SyncRun(run_date=date(2026, 12, 24), job_name="eod_sync", status="SUCCESS"))
        session.commit()
        session.add(SyncRun(run_date=date(2026, 12, 24), job_name="eod_sync", status="SUCCESS"))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()

    engine.dispose()


def test_atomic_backup_and_restore(tmp_path: Path) -> None:
    db_file = tmp_path / "live.db"
    backup_file = tmp_path / "backups" / "live_backup.db"

    engine = init_db(f"sqlite:///{db_file.as_posix()}")
    SessionLocal = get_session_factory(engine)
    with SessionLocal() as session:
        seed_instruments(session)
    engine.dispose()

    backup_sqlite_db(db_file, backup_file)
    assert backup_file.exists()

    # Simulate corruption / wipe of live DB
    db_file.write_bytes(b"corrupted-bytes")
    restore_sqlite_db(backup_file, db_file)

    restored_engine = create_sqlite_engine(f"sqlite:///{db_file.as_posix()}")
    RestoredSession = get_session_factory(restored_engine)
    with RestoredSession() as session:
        count = len(session.scalars(select(Instrument)).all())
    restored_engine.dispose()

    assert count == 17
