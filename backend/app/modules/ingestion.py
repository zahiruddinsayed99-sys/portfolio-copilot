"""Post-EOD OHLCV and ETF iNAV ingestion with mockable primary/secondary adapters.

Strictly post-EOD / on-demand HTTP fetching with zero live broker websockets.
"""

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Protocol
import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.app.db.models import INavSnapshot, Instrument, MarketOHLCV
from backend.app.modules.data_quality import (
    DataQualityStatus,
    evaluate_inav_freshness,
    validate_ohlcv_bar,
)


@dataclass(frozen=True)
class OHLCVBar:
    """Normalized daily EOD OHLCV bar."""

    symbol: str
    trade_date: date
    open: float
    high: float
    low: float
    close: float
    volume: float
    source: str = "yfinance"


@dataclass(frozen=True)
class INavQuote:
    """Normalized ETF iNAV snapshot."""

    symbol: str
    as_of_ts: datetime
    inav_value: float | None
    market_price: float | None
    source: str


class OHLCVProvider(Protocol):
    """Protocol for EOD OHLCV data providers."""

    def fetch_eod_ohlcv(self, symbol: str, trade_date: date) -> OHLCVBar | None:
        ...


class INavProvider(Protocol):
    """Protocol for ETF iNAV data providers."""

    def fetch_inav(self, symbol: str) -> INavQuote | None:
        ...


class YFinanceOHLCVProvider:
    """Post-EOD OHLCV fetcher backed by yfinance."""

    def fetch_eod_ohlcv(self, symbol: str, trade_date: date) -> OHLCVBar | None:
        import yfinance as yf

        start = (trade_date - timedelta(days=5)).isoformat()
        end = (trade_date + timedelta(days=1)).isoformat()
        df = yf.Ticker(symbol).history(start=start, end=end, interval="1d", auto_adjust=False)
        if df is None or df.empty:
            return None

        # Match exact trade_date if present, otherwise take the latest bar <= trade_date
        matched_row = None
        matched_date: date | None = None
        for idx, row in df.iterrows():
            bar_date = idx.date() if hasattr(idx, "date") else date.fromisoformat(str(idx)[:10])
            if bar_date <= trade_date:
                matched_row = row
                matched_date = bar_date

        if matched_row is None or matched_date is None:
            return None

        return OHLCVBar(
            symbol=symbol,
            trade_date=matched_date,
            open=float(matched_row["Open"]),
            high=float(matched_row["High"]),
            low=float(matched_row["Low"]),
            close=float(matched_row["Close"]),
            volume=float(matched_row.get("Volume", 0.0) or 0.0),
            source="yfinance",
        )


class NSEPrimaryINavProvider:
    """Primary iNAV adapter using NSE India quote-equity JSON endpoint."""

    _BASE_URL = "https://www.nseindia.com"
    _QUOTE_URL = "https://www.nseindia.com/api/quote-equity"

    def __init__(self, timeout_seconds: float = 8.0) -> None:
        self._timeout = timeout_seconds

    def fetch_inav(self, symbol: str) -> INavQuote | None:
        nse_symbol = symbol.removesuffix(".NS").upper()
        headers = {
            "User-Agent": "Mozilla/5.0",
            "Accept": "application/json",
            "Referer": f"{self._BASE_URL}/get-quotes/equity?symbol={nse_symbol}",
        }
        try:
            with httpx.Client(timeout=self._timeout, headers=headers, follow_redirects=True) as client:
                client.get(self._BASE_URL)
                resp = client.get(self._QUOTE_URL, params={"symbol": nse_symbol})
                if resp.status_code != 200:
                    return None
                payload = resp.json()
        except (httpx.HTTPError, ValueError):
            return None

        price_info = payload.get("priceInfo") or {}
        inav_raw = price_info.get("iNavValue") or payload.get("iNavValue")
        ltp_raw = price_info.get("lastPrice")
        ts_raw = (payload.get("metadata") or {}).get("lastUpdateTime")

        inav_val = float(inav_raw) if inav_raw not in (None, "", 0, "0") else None
        ltp_val = float(ltp_raw) if ltp_raw not in (None, "", 0, "0") else None
        if inav_val is None:
            return None

        as_of_ts = datetime.now(timezone.utc)
        if isinstance(ts_raw, str) and ts_raw.strip():
            try:
                as_of_ts = datetime.strptime(ts_raw.strip(), "%d-%b-%Y %H:%M:%S").replace(
                    tzinfo=timezone(timedelta(hours=5, minutes=30))
                ).astimezone(timezone.utc)
            except ValueError:
                pass

        return INavQuote(
            symbol=symbol,
            as_of_ts=as_of_ts,
            inav_value=inav_val,
            market_price=ltp_val,
            source="nse_primary",
        )


class AMCSecondaryINavProvider:
    """Secondary AMC iNAV feed hook for ICICI Pru / Mirae Asset / Nippon India."""

    AMC_FEED_URLS: dict[str, str] = {
        "SENSEXIETF.NS": "https://www.icicipruamc.com/etf/inav/SENSEXIETF",
        "GOLDIETF.NS": "https://www.icicipruamc.com/etf/inav/GOLDIETF",
        "MAFANG.NS": "https://www.miraeassetmf.co.in/etf/inav/MAFANG",
        "HNGSNGBEES.NS": "https://etf.nipponindiaim.com/inav/HNGSNGBEES",
    }

    def __init__(self, timeout_seconds: float = 8.0) -> None:
        self._timeout = timeout_seconds

    def fetch_inav(self, symbol: str) -> INavQuote | None:
        url = self.AMC_FEED_URLS.get(symbol.upper())
        if not url:
            return None
        try:
            with httpx.Client(timeout=self._timeout, follow_redirects=True) as client:
                resp = client.get(url)
                if resp.status_code != 200:
                    return None
                data = resp.json()
        except (httpx.HTTPError, ValueError):
            return None

        inav_raw = data.get("inav") or data.get("iNAV")
        if inav_raw in (None, "", 0):
            return None
        ltp_raw = data.get("market_price") or data.get("ltp")
        return INavQuote(
            symbol=symbol,
            as_of_ts=datetime.now(timezone.utc),
            inav_value=float(inav_raw),
            market_price=float(ltp_raw) if ltp_raw not in (None, "", 0) else None,
            source="amc_secondary",
        )


class CompositeINavProvider:
    """Primary -> Secondary iNAV fetcher."""

    def __init__(
        self,
        primary: INavProvider | None = None,
        secondary: INavProvider | None = None,
    ) -> None:
        self.primary = primary or NSEPrimaryINavProvider()
        self.secondary = secondary or AMCSecondaryINavProvider()

    def fetch_inav(self, symbol: str) -> INavQuote | None:
        quote = self.primary.fetch_inav(symbol)
        if quote is not None and quote.inav_value is not None and quote.inav_value > 0:
            return quote
        return self.secondary.fetch_inav(symbol)


def ingest_eod_ohlcv(
    session: Session,
    trade_date: date,
    provider: OHLCVProvider | None = None,
) -> dict[str, int]:
    """Fetch and idempotently upsert EOD OHLCV for all active seeded instruments."""
    active_provider = provider or YFinanceOHLCVProvider()
    instruments = session.scalars(
        select(Instrument).where(Instrument.is_active.is_(True))
    ).all()

    stats = {"fetched": 0, "inserted": 0, "updated": 0, "invalid": 0, "missing": 0}

    for inst in instruments:
        bar = active_provider.fetch_eod_ohlcv(inst.symbol, trade_date)
        if bar is None:
            stats["missing"] += 1
            continue

        stats["fetched"] += 1
        dq = validate_ohlcv_bar(
            open_price=bar.open,
            high_price=bar.high,
            low_price=bar.low,
            close_price=bar.close,
            volume=bar.volume,
            bar_date=bar.trade_date,
            expected_date=trade_date,
        )
        if dq.status in (DataQualityStatus.INVALID, DataQualityStatus.MISSING):
            stats["invalid"] += 1
            continue

        existing = session.scalar(
            select(MarketOHLCV).where(
                MarketOHLCV.instrument_id == inst.id,
                MarketOHLCV.trade_date == bar.trade_date,
            )
        )
        if existing is None:
            session.add(
                MarketOHLCV(
                    instrument_id=inst.id,
                    trade_date=bar.trade_date,
                    open=bar.open,
                    high=bar.high,
                    low=bar.low,
                    close=bar.close,
                    volume=bar.volume,
                    source=bar.source,
                )
            )
            stats["inserted"] += 1
        else:
            existing.open = bar.open
            existing.high = bar.high
            existing.low = bar.low
            existing.close = bar.close
            existing.volume = bar.volume
            existing.source = bar.source
            existing.fetched_at = datetime.now(timezone.utc)
            stats["updated"] += 1

    session.commit()
    return stats


def ingest_etf_inav(
    session: Session,
    provider: INavProvider | None = None,
    reference_now: datetime | None = None,
) -> dict[str, int]:
    """Fetch and idempotently store ETF iNAV snapshots for all active ETFs."""
    active_provider = provider or CompositeINavProvider()
    now_utc = reference_now or datetime.now(timezone.utc)
    etfs = session.scalars(
        select(Instrument).where(
            Instrument.is_active.is_(True),
            Instrument.asset_class == "ETF",
        )
    ).all()

    stats = {"fetched": 0, "inserted": 0, "stale": 0, "missing": 0}

    for etf in etfs:
        quote = active_provider.fetch_inav(etf.symbol)
        if quote is None or quote.inav_value is None or quote.inav_value <= 0:
            stats["missing"] += 1
            continue

        stats["fetched"] += 1
        freshness = evaluate_inav_freshness(
            symbol=etf.symbol,
            as_of_ts=quote.as_of_ts,
            now_utc=now_utc,
        )
        if freshness.status == DataQualityStatus.STALE:
            stats["stale"] += 1

        premium_pct: float | None = None
        if quote.market_price is not None and quote.market_price > 0:
            premium_pct = ((quote.market_price - quote.inav_value) / quote.inav_value) * 100.0

        existing = session.scalar(
            select(INavSnapshot).where(
                INavSnapshot.instrument_id == etf.id,
                INavSnapshot.as_of_ts == quote.as_of_ts,
                INavSnapshot.source == quote.source,
            )
        )
        if existing is None:
            session.add(
                INavSnapshot(
                    instrument_id=etf.id,
                    as_of_ts=quote.as_of_ts,
                    inav_value=quote.inav_value,
                    market_price=quote.market_price,
                    premium_pct=premium_pct,
                    source=quote.source,
                    status=freshness.status.value,
                )
            )
            stats["inserted"] += 1

    session.commit()
    return stats
