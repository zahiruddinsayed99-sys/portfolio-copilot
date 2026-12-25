"""Application configuration with deterministic Month-1 defaults."""

from functools import lru_cache
from pathlib import Path
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT: Path = Path(__file__).resolve().parents[2]
DATA_DIR: Path = REPO_ROOT / "data"
LOGS_DIR: Path = REPO_ROOT / "logs"
DEFAULT_DB_PATH: Path = DATA_DIR / "portfolio_copilot.db"
DEFAULT_DATABASE_URL: str = f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"

FORBIDDEN_BROKER_PACKAGES: tuple[str, ...] = (
    "openalgo",
    "fyers_apiv3",
    "kiteconnect",
)


class Settings(BaseSettings):
    """Locked Month-1 configuration for portfolio-copilot."""

    app_env: str = Field(default="development")
    api_port: int = Field(default=8010, ge=1024, le=65535)
    database_url: str = Field(default=DEFAULT_DATABASE_URL)

    # Month-1 capital & risk guardrails (₹15,000 live forward test)
    total_capital: float = Field(default=15000.0, gt=0.0)
    max_risk_per_trade_pct: float = Field(default=1.25, ge=0.25, le=5.0)
    max_active_stocks: int = Field(default=2, ge=1, le=10)
    min_order_value: float = Field(default=2500.0, ge=500.0)
    min_etf_order_value: float = Field(default=1000.0, ge=100.0)
    drift_band_pct: float = Field(default=5.0, ge=1.0, le=25.0)

    # iNAV, drawdown, concentration & lock guardrails
    inav_max_premium_pct: float = Field(default=2.0, ge=0.1, le=10.0)
    max_drawdown_hwm_pct: float = Field(default=8.0, ge=1.0, le=50.0)
    max_stock_allocation_pct: float = Field(default=30.0, ge=5.0, le=100.0)
    max_sector_allocation_pct: float = Field(default=40.0, ge=10.0, le=100.0)
    decision_lock_expiry_sessions: int = Field(default=2, ge=1, le=10)

    model_config = SettingsConfigDict(
        env_file=str(REPO_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("database_url")
    @classmethod
    def _validate_database_url(cls, value: str) -> str:
        if not value.startswith("sqlite:///"):
            raise ValueError("Only isolated SQLite database_url is supported in Phase 1.")
        return value

    @property
    def sqlite_db_path(self) -> Path | None:
        """Return the filesystem Path for file-backed SQLite URLs, or None for :memory:."""
        if self.database_url in ("sqlite:///:memory:", "sqlite://"):
            return None
        raw_path = self.database_url.removeprefix("sqlite:///")
        path = Path(raw_path)
        if not path.is_absolute():
            path = REPO_ROOT / path
        return path.resolve()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings."""
    return Settings()
