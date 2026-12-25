"""Tests for idempotent EOD sync job and primary -> secondary iNAV fallback."""

from datetime import date, datetime, timezone
from pathlib import Path
from sqlalchemy import func, select

from backend.app.db.models import INavSnapshot, MarketOHLCV, SyncRun
from backend.app.db.session import get_session_factory, init_db
from backend.app.jobs.eod_sync import run_eod_sync
from backend.app.modules.ingestion import (
    CompositeINavProvider,
    INavQuote,
    OHLCVBar,
)


class _MockOHLCVProvider:
    def fetch_eod_ohlcv(self, symbol: str, trade_date: date) -> OHLCVBar | None:
        return OHLCVBar(
            symbol=symbol,
            trade_date=trade_date,
            open=100.0,
            high=105.0,
            low=99.0,
            close=103.0,
            volume=12000.0,
            source="mock_eod",
        )


class _FailingPrimaryINav:
    def fetch_inav(self, symbol: str) -> INavQuote | None:
        return None


class _MockSecondaryINav:
    def __init__(self, ts: datetime) -> None:
        self.ts = ts

    def fetch_inav(self, symbol: str) -> INavQuote | None:
        return INavQuote(
            symbol=symbol,
            as_of_ts=self.ts,
            inav_value=100.0,
            market_price=101.0,
            source="amc_secondary",
        )


def test_eod_sync_is_strictly_idempotent_scenario_10(tmp_path: Path) -> None:
    db_file = tmp_path / "eod_sync_test.db"
    lock_file = tmp_path / "eod_sync.lock"
    engine = init_db(f"sqlite:///{db_file.as_posix()}")
    SessionLocal = get_session_factory(engine)

    target_date = date(2026, 12, 24)
    inav_ts = datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)
    composite_inav = CompositeINavProvider(
        primary=_FailingPrimaryINav(),
        secondary=_MockSecondaryINav(ts=inav_ts),
    )

    with SessionLocal() as session:
        first = run_eod_sync(
            trade_date=target_date,
            session=session,
            ohlcv_provider=_MockOHLCVProvider(),
            inav_provider=composite_inav,
            lock_path=lock_file,
        )
        second = run_eod_sync(
            trade_date=target_date,
            session=session,
            ohlcv_provider=_MockOHLCVProvider(),
            inav_provider=composite_inav,
            lock_path=lock_file,
        )

        ohlcv_count = session.scalar(select(func.count(MarketOHLCV.id)))
        inav_count = session.scalar(select(func.count(INavSnapshot.id)))
        sync_run_count = session.scalar(select(func.count(SyncRun.id)))

    engine.dispose()

    assert first["status"] == "SUCCESS"
    assert first["records_processed"] == 21  # 17 OHLCV + 4 ETF iNAV
    assert second["status"] == "SKIPPED_ALREADY_COMPLETED"
    assert ohlcv_count == 17
    assert inav_count == 4
    assert sync_run_count == 1
