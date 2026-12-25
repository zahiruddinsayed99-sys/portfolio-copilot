"""Isolation tests ensuring zero impact on option-trailing-algo / OpenAlgo / Fyers."""

import sys

from backend.app.config import DATA_DIR, FORBIDDEN_BROKER_PACKAGES, REPO_ROOT, Settings


def test_isolated_port_and_db_path() -> None:
    settings = Settings(_env_file=None)

    assert settings.api_port == 8010
    db_path = settings.sqlite_db_path
    assert db_path is not None
    assert db_path.parent == DATA_DIR.resolve()
    assert db_path.name == "portfolio_copilot.db"


def test_no_forbidden_broker_or_openalgo_dependencies() -> None:
    req_path = REPO_ROOT / "backend" / "requirements.txt"
    req_text = req_path.read_text(encoding="utf-8").lower()

    for pkg in FORBIDDEN_BROKER_PACKAGES:
        assert pkg not in req_text, f"Forbidden dependency {pkg} found in requirements.txt"
        assert pkg not in sys.modules, f"Forbidden module {pkg} loaded in sys.modules"
