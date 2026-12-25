"""Idempotent seed script for the 17 core instruments in SPEC_V1_5.md."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models import Instrument

SEED_INSTRUMENTS: tuple[dict[str, str | None], ...] = (
    # 9 Domestic Benchmarks & Sector Indices
    {"symbol": "^NSEI", "name": "NIFTY 50", "asset_class": "BENCHMARK", "isin": None, "amc": None, "benchmark_symbol": None, "sector": "BROAD_MARKET"},
    {"symbol": "^BSESN", "name": "BSE Sensex", "asset_class": "BENCHMARK", "isin": None, "amc": None, "benchmark_symbol": None, "sector": "BROAD_MARKET"},
    {"symbol": "^NSEBANK", "name": "NIFTY Bank", "asset_class": "SECTOR_INDEX", "isin": None, "amc": None, "benchmark_symbol": "^NSEI", "sector": "BANKING"},
    {"symbol": "^CNXIT", "name": "NIFTY IT", "asset_class": "SECTOR_INDEX", "isin": None, "amc": None, "benchmark_symbol": "^NSEI", "sector": "IT"},
    {"symbol": "^CNXPHARMA", "name": "NIFTY Pharma", "asset_class": "SECTOR_INDEX", "isin": None, "amc": None, "benchmark_symbol": "^NSEI", "sector": "PHARMA"},
    {"symbol": "^CNXAUTO", "name": "NIFTY Auto", "asset_class": "SECTOR_INDEX", "isin": None, "amc": None, "benchmark_symbol": "^NSEI", "sector": "AUTO"},
    {"symbol": "^CNXFMCG", "name": "NIFTY FMCG", "asset_class": "SECTOR_INDEX", "isin": None, "amc": None, "benchmark_symbol": "^NSEI", "sector": "FMCG"},
    {"symbol": "^CNXMETAL", "name": "NIFTY Metal", "asset_class": "SECTOR_INDEX", "isin": None, "amc": None, "benchmark_symbol": "^NSEI", "sector": "METAL"},
    {"symbol": "^CNXREALTY", "name": "NIFTY Realty", "asset_class": "SECTOR_INDEX", "isin": None, "amc": None, "benchmark_symbol": "^NSEI", "sector": "REALTY"},
    # 4 Global Macro Tickers
    {"symbol": "GC=F", "name": "Gold Futures", "asset_class": "MACRO", "isin": None, "amc": None, "benchmark_symbol": None, "sector": "COMMODITY"},
    {"symbol": "SI=F", "name": "Silver Futures", "asset_class": "MACRO", "isin": None, "amc": None, "benchmark_symbol": None, "sector": "COMMODITY"},
    {"symbol": "DX-Y.NYB", "name": "US Dollar Index (DXY)", "asset_class": "MACRO", "isin": None, "amc": None, "benchmark_symbol": None, "sector": "FX_MACRO"},
    {"symbol": "INR=X", "name": "USD/INR Exchange Rate", "asset_class": "MACRO", "isin": None, "amc": None, "benchmark_symbol": None, "sector": "FX_MACRO"},
    # 4 Core ETFs (isin kept nullable until verified from AMC/NSE master)
    {"symbol": "SENSEXIETF.NS", "name": "ICICI Prudential BSE Sensex ETF", "asset_class": "ETF", "isin": None, "amc": "ICICI Prudential", "benchmark_symbol": "^BSESN", "sector": "BROAD_MARKET"},
    {"symbol": "GOLDIETF.NS", "name": "ICICI Prudential Gold ETF", "asset_class": "ETF", "isin": None, "amc": "ICICI Prudential", "benchmark_symbol": "GC=F", "sector": "GOLD"},
    {"symbol": "MAFANG.NS", "name": "Mirae Asset NYSE FANG+ ETF", "asset_class": "ETF", "isin": None, "amc": "Mirae Asset", "benchmark_symbol": "^NDX", "sector": "GLOBAL_TECH"},
    {"symbol": "HNGSNGBEES.NS", "name": "Nippon India ETF Hang Seng BeES", "asset_class": "ETF", "isin": None, "amc": "Nippon India", "benchmark_symbol": "^HSI", "sector": "GLOBAL_HK"},
)


def seed_instruments(session: Session) -> dict[str, int]:
    """Idempotently upsert all 17 core instruments into the database."""
    inserted = 0
    updated = 0

    for item in SEED_INSTRUMENTS:
        existing = session.scalar(
            select(Instrument).where(Instrument.symbol == item["symbol"])
        )
        if existing is None:
            session.add(Instrument(**item, is_active=True))
            inserted += 1
        else:
            changed = False
            for field in ("name", "asset_class", "amc", "benchmark_symbol", "sector"):
                new_val = item[field]
                if getattr(existing, field) != new_val:
                    setattr(existing, field, new_val)
                    changed = True
            if not existing.is_active:
                existing.is_active = True
                changed = True
            if changed:
                updated += 1

    session.commit()
    return {"inserted": inserted, "updated": updated, "total": len(SEED_INSTRUMENTS)}
