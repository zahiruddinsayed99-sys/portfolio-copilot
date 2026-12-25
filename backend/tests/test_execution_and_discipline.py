"""Tests for execution_journal.py and discipline.py (Scenarios 9 & 11)."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
from sqlalchemy import func, select

from backend.app.db.models import DecisionLock, ExecutionOrder, Instrument, Position
from backend.app.db.seed_instruments import seed_instruments
from backend.app.db.session import get_session_factory, init_db
from backend.app.modules.discipline import ComplianceEvent, build_weekly_discipline_report
from backend.app.modules.execution_journal import reconcile_broker_csv, record_manual_fill


def test_scenario_11_partial_fill_and_duplicate_prevention(tmp_path: Path) -> None:
    db_file = tmp_path / "exec_test.db"
    engine = init_db(f"sqlite:///{db_file.as_posix()}")
    SessionLocal = get_session_factory(engine)

    with SessionLocal() as session:
        seed_instruments(session)
        inst = session.scalar(select(Instrument).where(Instrument.symbol == "SENSEXIETF.NS"))
        assert inst is not None

        lock = DecisionLock(
            instrument_id=inst.id,
            action="BUY_DIP",
            entry_low=790.0,
            entry_high=810.0,
            max_qty=10,
            hard_sl=760.0,
            max_risk_inr=400.0,
            invalidation_condition="Close below 760",
            expires_at=datetime.now(timezone.utc) + timedelta(days=2),
            status="ACTIVE",
        )
        session.add(lock)
        session.commit()
        session.refresh(lock)

        # Partial fill: 4 of 10
        partial = record_manual_fill(
            session,
            decision_lock_id=lock.id,
            ordered_qty=10,
            filled_qty=4,
            avg_fill_price=800.0,
            broker="Zerodha",
        )
        assert partial.status == "PARTIAL"
        assert partial.open_qty == 6
        assert partial.duplicate_skipped is False

        # Duplicate identical fill is skipped
        dup = record_manual_fill(
            session,
            decision_lock_id=lock.id,
            ordered_qty=10,
            filled_qty=4,
            avg_fill_price=800.0,
            broker="Zerodha",
        )
        assert dup.duplicate_skipped is True
        assert dup.order_id == partial.order_id

        # Complete the remaining fill on existing order
        completed = record_manual_fill(
            session,
            decision_lock_id=lock.id,
            ordered_qty=10,
            filled_qty=10,
            avg_fill_price=802.0,
            broker="Zerodha",
            existing_order_id=partial.order_id,
        )
        assert completed.status == "FILLED"
        assert completed.open_qty == 0

        session.refresh(lock)
        assert lock.status == "EXECUTED"
        order_count = session.scalar(select(func.count(ExecutionOrder.id)))
        assert order_count == 1

    engine.dispose()


def test_scenario_9_broker_csv_unexpected_holding_reconciliation(tmp_path: Path) -> None:
    db_file = tmp_path / "recon_test.db"
    engine = init_db(f"sqlite:///{db_file.as_posix()}")
    SessionLocal = get_session_factory(engine)

    with SessionLocal() as session:
        seed_instruments(session)
        inst = session.scalar(select(Instrument).where(Instrument.symbol == "GOLDIETF.NS"))
        assert inst is not None
        session.add(Position(instrument_id=inst.id, qty=10, avg_price=60.0, status="OPEN"))
        session.commit()

        csv_text = "symbol,qty\nGOLDIETF.NS,10\nUNEXPECTED_SYM,15\n"
        flags = reconcile_broker_csv(session, csv_text, broker="Zerodha")

        assert len(flags) == 1
        assert flags[0].symbol == "UNEXPECTED_SYM"
        assert flags[0].flag_type == "UNEXPECTED_HOLDING"
        assert flags[0].expected_qty == 0
        assert flags[0].csv_qty == 15
        assert flags[0].resolved is False

    engine.dispose()


def test_weekly_discipline_report() -> None:
    empty = build_weekly_discipline_report([])
    assert empty.compliance_pct == 100.0
    assert empty.total_events == 0

    report = build_weekly_discipline_report(
        [
            ComplianceEvent("FOLLOWED", "GOLDIETF.NS"),
            ComplianceEvent("FOLLOWED", "SENSEXIETF.NS"),
            ComplianceEvent("FOLLOWED", "TCS"),
            ComplianceEvent("CHASED_EXPIRED", "INFY"),
        ]
    )
    assert report.total_events == 4
    assert report.followed_count == 3
    assert report.deviation_count == 1
    assert report.compliance_pct == 75.0
    assert report.breakdown == {"CHASED_EXPIRED": 1}
