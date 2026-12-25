"""Unit tests for locked Month-1 deterministic configuration."""

from pydantic import ValidationError
import pytest

from backend.app.config import Settings


def test_locked_month1_defaults() -> None:
    settings = Settings(_env_file=None)

    assert settings.total_capital == 15000.0
    assert settings.max_risk_per_trade_pct == 1.25
    assert settings.max_active_stocks == 2
    assert settings.min_order_value == 2500.0
    assert settings.min_etf_order_value == 1000.0
    assert settings.drift_band_pct == 5.0
    assert settings.inav_max_premium_pct == 2.0
    assert settings.max_drawdown_hwm_pct == 8.0
    assert settings.max_stock_allocation_pct == 30.0
    assert settings.max_sector_allocation_pct == 40.0
    assert settings.decision_lock_expiry_sessions == 2
    assert settings.api_port == 8010


@pytest.mark.parametrize(
    "kwargs",
    [
        {"total_capital": 0.0},
        {"total_capital": -1000.0},
        {"max_risk_per_trade_pct": 0.1},
        {"max_risk_per_trade_pct": 6.0},
        {"max_active_stocks": 0},
        {"min_order_value": 100.0},
        {"min_etf_order_value": 50.0},
        {"drift_band_pct": 0.5},
        {"inav_max_premium_pct": 0.0},
        {"max_drawdown_hwm_pct": 0.5},
        {"max_stock_allocation_pct": 2.0},
        {"max_sector_allocation_pct": 5.0},
        {"decision_lock_expiry_sessions": 0},
        {"api_port": 80},
        {"database_url": "postgresql://localhost/other"},
    ],
)
def test_config_validation_bounds(kwargs: dict) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **kwargs)
