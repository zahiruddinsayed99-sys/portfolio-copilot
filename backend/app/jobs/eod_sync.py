"""Idempotent 3:45 PM IST EOD sync job protected by SyncRun and fcntl.flock."""

from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
import fcntl
from pathlib import Path
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.config import LOGS_DIR
from backend.app.db.models import SyncRun
from backend.app.db.seed_instruments import seed_instruments
from backend.app.db.session import get_session_factory, init_db
from backend.app.modules.ingestion import (
    INavProvider,
    OHLCVProvider,
    ingest_eod_ohlcv,
    ingest_etf_inav,
)

JOB_NAME = "eod_sync"
IST_TZ = timezone(timedelta(hours=5, minutes=30))


@contextmanager
def _acquire_file_lock(lock_file: Path):
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    with open(lock_file, "a+", encoding="utf-8") as fh:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError(f"Another {JOB_NAME} instance holds lock {lock_file}") from exc
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def run_eod_sync(
    trade_date: date | None = None,
    *,
    session: Session | None = None,
    ohlcv_provider: OHLCVProvider | None = None,
    inav_provider: INavProvider | None = None,
    lock_path: Path | None = None,
) -> dict[str, object]:
    """Run idempotent EOD OHLCV + ETF iNAV sync for trade_date."""
    target_date = trade_date or datetime.now(IST_TZ).date()
    effective_lock = lock_path or (LOGS_DIR / "eod_sync.lock")

    owns_session = session is None
    if session is None:
        engine = init_db()
        SessionLocal = get_session_factory(engine)
        active_session = SessionLocal()
    else:
        active_session = session

    try:
        with _acquire_file_lock(effective_lock):
            existing_run = active_session.scalar(
                select(SyncRun).where(
                    SyncRun.run_date == target_date,
                    SyncRun.job_name == JOB_NAME,
                )
            )
            if existing_run is not None and existing_run.status == "SUCCESS":
                return {
                    "status": "SKIPPED_ALREADY_COMPLETED",
                    "run_date": target_date.isoformat(),
                    "records_processed": existing_run.records_processed,
                }

            if existing_run is None:
                sync_run = SyncRun(
                    run_date=target_date,
                    job_name=JOB_NAME,
                    status="STARTED",
                )
                active_session.add(sync_run)
                active_session.commit()
            else:
                sync_run = existing_run
                sync_run.status = "STARTED"
                sync_run.error_message = None
                sync_run.started_at = datetime.now(timezone.utc)
                sync_run.finished_at = None
                active_session.commit()

            try:
                seed_instruments(active_session)
                ohlcv_stats = ingest_eod_ohlcv(
                    active_session,
                    target_date,
                    provider=ohlcv_provider,
                )
                inav_stats = ingest_etf_inav(
                    active_session,
                    provider=inav_provider,
                )

                processed = (
                    ohlcv_stats["inserted"]
                    + ohlcv_stats["updated"]
                    + inav_stats["inserted"]
                )
                sync_run.status = "SUCCESS"
                sync_run.records_processed = processed
                sync_run.finished_at = datetime.now(timezone.utc)
                active_session.commit()

                return {
                    "status": "SUCCESS",
                    "run_date": target_date.isoformat(),
                    "records_processed": processed,
                    "ohlcv": ohlcv_stats,
                    "inav": inav_stats,
                }
            except Exception as exc:
                active_session.rollback()
                sync_run.status = "FAILED"
                sync_run.error_message = str(exc)
                sync_run.finished_at = datetime.now(timezone.utc)
                active_session.commit()
                raise
    finally:
        if owns_session:
            active_session.close()


if __name__ == "__main__":
    result = run_eod_sync()
    print(result)
