"""Tests for setup_validator lifecycle gates and /api/v1/simulator endpoints."""

from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.modules.setup_validator import (
    ValidationRequest,
    build_trade_recap,
    compute_r_levels,
    evaluate_active_trade,
    validate_manual_setup,
)


def _valid_request(**overrides) -> ValidationRequest:
    base = {
        "strategy": "OPTIONS_INTRADAY",
        "direction": "CE",
        "htf_ema_aligned": True,
        "vwap_ok": True,
        "confirmation_candle_closed": True,
        "is_extended": False,
        "entry_price": 100.0,
        "stop_loss": 90.0,
        "swing_level": 92.0,
        "target_price": 120.0,
        "capital": 15000.0,
        "risk_per_trade_pct": 0.5,
        "max_sl_pct_of_entry": 20.0,
        "min_rr": 1.5,
        "daily_loss_hit": False,
        "trades_taken_today": 0,
        "max_trades_per_day": 2,
    }
    base.update(overrides)
    return ValidationRequest(**base)


def test_compute_r_levels() -> None:
    assert compute_r_levels(100.0, 90.0, max_r=4) == {
        "1R": 110.0,
        "2R": 120.0,
        "3R": 130.0,
        "4R": 140.0,
    }
    assert compute_r_levels(100.0, 100.0) == {}
    assert compute_r_levels(100.0, 105.0) == {}


def test_stage_1_and_8_daily_loss_and_overtrading_guards() -> None:
    loss_blocked = validate_manual_setup(_valid_request(daily_loss_hit=True))
    assert loss_blocked.verdict == "RISK BLOCKED"
    assert loss_blocked.suggested_qty == 0

    intraday_blocked = validate_manual_setup(
        _valid_request(strategy="OPTIONS_INTRADAY", trades_taken_today=2, max_trades_per_day=2)
    )
    assert intraday_blocked.verdict == "RISK BLOCKED"

    scalp_blocked = validate_manual_setup(
        _valid_request(strategy="OPTIONS_SCALPING", trades_taken_today=3, max_trades_per_day=2)
    )
    assert scalp_blocked.verdict == "RISK BLOCKED"

    equity_allowed = validate_manual_setup(
        _valid_request(strategy="EQUITY_POSITIONAL", trades_taken_today=5, max_trades_per_day=2)
    )
    assert equity_allowed.verdict == "TRADE VALIDATED"


def test_pre_trade_missing_fields_and_gates() -> None:
    missing = validate_manual_setup(
        _valid_request(entry_price=None, stop_loss=0.0, swing_level=None, target_price=120.0)
    )
    assert missing.verdict == "DATA UNAVAILABLE"
    assert missing.missing_fields == ["entry_price", "stop_loss", "swing_level"]

    htf_fail = validate_manual_setup(_valid_request(htf_ema_aligned=False))
    assert htf_fail.verdict == "AVOID"

    vwap_fail = validate_manual_setup(_valid_request(strategy="OPTIONS_INTRADAY", vwap_ok=False))
    assert vwap_fail.verdict == "AVOID"

    scalp_vwap_ok = validate_manual_setup(_valid_request(strategy="OPTIONS_SCALPING", vwap_ok=False))
    assert scalp_vwap_ok.verdict == "TRADE VALIDATED"

    wait_candle = validate_manual_setup(_valid_request(confirmation_candle_closed=False))
    assert wait_candle.verdict == "WAIT"

    extended = validate_manual_setup(_valid_request(is_extended=True))
    assert extended.verdict == "REVISE ENTRY"

    sl_above_swing = validate_manual_setup(_valid_request(stop_loss=95.0, swing_level=92.0))
    assert sl_above_swing.verdict == "REVISE STOP-LOSS"

    sl_above_entry = validate_manual_setup(_valid_request(stop_loss=100.0, swing_level=105.0))
    assert sl_above_entry.verdict == "REVISE STOP-LOSS"

    sl_too_wide = validate_manual_setup(_valid_request(entry_price=100.0, stop_loss=75.0, swing_level=76.0))
    assert sl_too_wide.verdict == "RISK BLOCKED"

    low_rr = validate_manual_setup(_valid_request(entry_price=100.0, stop_loss=90.0, swing_level=92.0, target_price=112.0))
    assert low_rr.verdict == "REVISE ENTRY"


def test_pre_trade_validated_sizing_and_r_levels() -> None:
    res = validate_manual_setup(_valid_request())
    assert res.verdict == "TRADE VALIDATED"
    assert res.risk_per_unit == 10.0
    assert res.sl_pct_of_entry == 10.0
    assert res.rr_ratio == 2.0
    assert res.max_risk_inr == 75.0
    assert res.suggested_qty == 7
    assert res.r_levels["1R"] == 110.0
    assert res.r_levels["4R"] == 140.0


def test_stages_5_and_6_active_trade_lifecycle() -> None:
    invalid_risk = evaluate_active_trade(entry_price=100.0, initial_sl=100.0, current_price=105.0)
    assert invalid_risk.status == "EXIT_SL"

    sl_hit = evaluate_active_trade(entry_price=100.0, initial_sl=90.0, current_price=90.0)
    assert sl_hit.status == "EXIT_SL"
    assert sl_hit.current_r == -1.0

    time_exit = evaluate_active_trade(
        entry_price=100.0, initial_sl=90.0, current_price=105.0, near_session_close=True
    )
    assert time_exit.status == "EXIT_TIME"
    assert time_exit.suggested_trailing_sl == 105.0

    structure_exit = evaluate_active_trade(
        entry_price=100.0, initial_sl=90.0, current_price=108.0, structure_broken=True
    )
    assert structure_exit.status == "EXIT_STRUCTURE"

    target_exit = evaluate_active_trade(
        entry_price=100.0, initial_sl=90.0, current_price=125.0, target_price=125.0
    )
    assert target_exit.status == "EXIT_TARGET"

    r3 = evaluate_active_trade(entry_price=100.0, initial_sl=90.0, current_price=131.0)
    assert r3.status == "PARTIAL_BOOK_AND_TRAIL"
    assert r3.suggested_trailing_sl == 120.0

    r2 = evaluate_active_trade(entry_price=100.0, initial_sl=90.0, current_price=121.0)
    assert r2.status == "PARTIAL_BOOK_AND_TRAIL"
    assert r2.suggested_trailing_sl == 110.0

    r1 = evaluate_active_trade(entry_price=100.0, initial_sl=90.0, current_price=111.0)
    assert r1.status == "TRAIL_SL"
    assert r1.suggested_trailing_sl == 100.0

    hold = evaluate_active_trade(entry_price=100.0, initial_sl=90.0, current_price=104.0)
    assert hold.status == "HOLD"
    assert hold.suggested_trailing_sl == 90.0


def test_stage_7_build_trade_recap() -> None:
    followed = build_trade_recap(
        entry_price=100.0,
        initial_sl=90.0,
        exit_price=120.0,
        qty=5,
        followed_plan=True,
        charges_inr=15.0,
    )
    assert followed.realized_pnl_per_unit == 20.0
    assert followed.realized_pnl_total == 85.0
    assert followed.actual_r == 2.0
    assert followed.rule_status == "FOLLOWED"

    deviation = build_trade_recap(
        entry_price=100.0,
        initial_sl=90.0,
        exit_price=85.0,
        qty=5,
        followed_plan=False,
    )
    assert deviation.realized_pnl_per_unit == -15.0
    assert deviation.realized_pnl_total == -75.0
    assert deviation.actual_r == -1.5
    assert deviation.rule_status == "DEVIATION"


def test_simulator_api_endpoints(tmp_path: Path, monkeypatch) -> None:
    db_file = tmp_path / "simulator_api_test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")

    client = TestClient(create_app())

    blocked = client.post(
        "/api/v1/simulator/validate",
        json={
            "strategy": "OPTIONS_INTRADAY",
            "direction": "CE",
            "daily_loss_hit": True,
        },
    )
    assert blocked.status_code == 200
    assert blocked.json()["verdict"] == "RISK BLOCKED"

    overtraded = client.post(
        "/api/v1/simulator/validate",
        json={
            "strategy": "OPTIONS_INTRADAY",
            "direction": "CE",
            "trades_taken_today": 2,
            "max_trades_per_day": 2,
        },
    )
    assert overtraded.status_code == 200
    assert overtraded.json()["verdict"] == "RISK BLOCKED"

    valid = client.post(
        "/api/v1/simulator/validate",
        json={
            "strategy": "OPTIONS_INTRADAY",
            "direction": "CE",
            "htf_ema_aligned": True,
            "vwap_ok": True,
            "confirmation_candle_closed": True,
            "is_extended": False,
            "entry_price": 100.0,
            "stop_loss": 90.0,
            "swing_level": 92.0,
            "target_price": 120.0,
        },
    )
    assert valid.status_code == 200
    assert valid.json()["verdict"] == "TRADE VALIDATED"
    assert valid.json()["suggested_qty"] == 7

    active_time = client.post(
        "/api/v1/simulator/active-trade",
        json={
            "entry_price": 100.0,
            "initial_sl": 90.0,
            "current_price": 112.0,
            "near_session_close": True,
        },
    )
    assert active_time.status_code == 200
    assert active_time.json()["status"] == "EXIT_TIME"

    active_struct = client.post(
        "/api/v1/simulator/active-trade",
        json={
            "entry_price": 100.0,
            "initial_sl": 90.0,
            "current_price": 112.0,
            "structure_broken": True,
        },
    )
    assert active_struct.status_code == 200
    assert active_struct.json()["status"] == "EXIT_STRUCTURE"

    recap = client.post(
        "/api/v1/simulator/recap",
        json={
            "entry_price": 100.0,
            "initial_sl": 90.0,
            "exit_price": 120.0,
            "qty": 7,
            "followed_plan": True,
            "charges_inr": 20.0,
        },
    )
    assert recap.status_code == 200
    data = recap.json()
    assert data["rule_status"] == "FOLLOWED"
    assert data["actual_r"] == 2.0
    assert data["realized_pnl_total"] == 120.0
