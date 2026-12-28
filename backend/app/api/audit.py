"""Stateless 3rd-party portfolio audit API route."""

from fastapi import APIRouter, File, HTTPException, Query, UploadFile

from backend.app.config import get_settings
from backend.app.modules.portfolio_audit import (
    PortfolioAuditReport,
    run_stateless_portfolio_audit,
)

router = APIRouter(prefix="/api/v1/audit", tags=["portfolio-audit"])


@router.post(
    "/upload-csv",
    response_model=PortfolioAuditReport,
    response_model_exclude_none=True,
)
async def upload_csv_for_audit(
    file: UploadFile = File(...),
    cash_balance: float = Query(default=0.0, ge=0.0),
    max_stock_allocation_pct: float | None = Query(default=None, ge=5.0, le=100.0),
    max_sector_allocation_pct: float | None = Query(default=None, ge=10.0, le=100.0),
    inav_max_premium_pct: float | None = Query(default=None, ge=0.1, le=10.0),
    include_hinglish: bool = Query(default=False),
    include_markdown: bool = Query(default=False),
) -> PortfolioAuditReport:
    """Audit any 3rd-party portfolio CSV strictly in memory with zero DB side effects."""
    settings = get_settings()
    raw_bytes = await file.read()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded CSV file is empty.")

    try:
        csv_text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise HTTPException(status_code=400, detail="CSV must be UTF-8 encoded.") from exc

    try:
        return run_stateless_portfolio_audit(
            csv_text,
            cash_balance=cash_balance,
            max_stock_allocation_pct=(
                max_stock_allocation_pct
                if max_stock_allocation_pct is not None
                else settings.max_stock_allocation_pct
            ),
            max_sector_allocation_pct=(
                max_sector_allocation_pct
                if max_sector_allocation_pct is not None
                else settings.max_sector_allocation_pct
            ),
            inav_max_premium_pct=(
                inav_max_premium_pct
                if inav_max_premium_pct is not None
                else settings.inav_max_premium_pct
            ),
            include_hinglish=include_hinglish,
            include_markdown=include_markdown,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
