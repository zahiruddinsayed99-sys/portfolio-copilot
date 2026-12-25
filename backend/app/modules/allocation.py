"""Dynamic Stock / ETF / Cash allocation targets with drift-band anti-churn guard."""

from pydantic import BaseModel

from backend.app.config import get_settings
from backend.app.modules.regime import RegimeMode


REGIME_ALLOCATION_TARGETS: dict[str, tuple[float, float, float]] = {
    "BULLISH": (60.0, 30.0, 10.0),
    "NEUTRAL": (40.0, 50.0, 10.0),
    "BEARISH": (10.0, 70.0, 20.0),
    "DEFENSIVE_MODE": (10.0, 70.0, 20.0),
}


class AllocationPlan(BaseModel):
    """Target vs actual portfolio split with drift-band evaluation."""

    effective_mode: str
    target_stock_pct: float
    target_etf_pct: float
    target_cash_pct: float
    current_stock_pct: float
    current_etf_pct: float
    current_cash_pct: float
    stock_drift_pct: float
    etf_drift_pct: float
    cash_drift_pct: float
    drift_band_pct: float
    rebalance_needed: bool
    forced_deployment: bool = False
    note: str


def evaluate_allocation(
    *,
    confirmed_regime: RegimeMode,
    defensive_mode: bool,
    stock_value: float,
    etf_value: float,
    cash_value: float,
    drift_band_pct: float | None = None,
) -> AllocationPlan:
    """Compute target Stock:ETF:Cash split and check whether drift exceeds drift_band_pct.

    Never forces capital deployment to hit target percentages.
    """
    band = drift_band_pct if drift_band_pct is not None else get_settings().drift_band_pct
    effective_mode = "DEFENSIVE_MODE" if defensive_mode else confirmed_regime
    target_stock, target_etf, target_cash = REGIME_ALLOCATION_TARGETS[effective_mode]

    total = stock_value + etf_value + cash_value
    if total <= 0:
        return AllocationPlan(
            effective_mode=effective_mode,
            target_stock_pct=target_stock,
            target_etf_pct=target_etf,
            target_cash_pct=target_cash,
            current_stock_pct=0.0,
            current_etf_pct=0.0,
            current_cash_pct=100.0,
            stock_drift_pct=round(0.0 - target_stock, 2),
            etf_drift_pct=round(0.0 - target_etf, 2),
            cash_drift_pct=round(100.0 - target_cash, 2),
            drift_band_pct=band,
            rebalance_needed=False,
            forced_deployment=False,
            note="No deployed capital; holding cash without forced deployment.",
        )

    curr_stock = (stock_value / total) * 100.0
    curr_etf = (etf_value / total) * 100.0
    curr_cash = (cash_value / total) * 100.0

    stock_drift = curr_stock - target_stock
    etf_drift = curr_etf - target_etf
    cash_drift = curr_cash - target_cash

    # Only flag rebalance when equity/ETF drift exceeds band (never force deploying idle cash)
    rebalance_needed = (abs(stock_drift) > band) or (abs(etf_drift) > band)

    note = (
        f"Allocation drift exceeds ±{band:.1f}% band; review rebalancing."
        if rebalance_needed
        else f"Allocation within ±{band:.1f}% drift band; no rebalance churn needed."
    )

    return AllocationPlan(
        effective_mode=effective_mode,
        target_stock_pct=target_stock,
        target_etf_pct=target_etf,
        target_cash_pct=target_cash,
        current_stock_pct=round(curr_stock, 2),
        current_etf_pct=round(curr_etf, 2),
        current_cash_pct=round(curr_cash, 2),
        stock_drift_pct=round(stock_drift, 2),
        etf_drift_pct=round(etf_drift, 2),
        cash_drift_pct=round(cash_drift, 2),
        drift_band_pct=band,
        rebalance_needed=rebalance_needed,
        forced_deployment=False,
        note=note,
    )
