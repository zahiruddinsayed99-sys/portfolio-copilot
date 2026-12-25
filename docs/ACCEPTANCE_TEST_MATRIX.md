# portfolio-copilot — Acceptance Test Matrix & Incident Recovery

Mapping of all 14 mandatory acceptance scenarios in `docs/SPEC_V1_5.md` §6 to implemented modules and automated tests (`51 passed` baseline).

---

## 1. 14 Mandatory Acceptance Scenarios Matrix

| # | Acceptance Scenario (`SPEC_V1_5.md` §6) | Implementing Module(s) | Test File & Verification |
| :---: | :--- | :--- | :--- |
| 1 | Bullish NIFTY + bearish stock sector (BUY blocked) | `regime.py`, `stock_intel.py` | `backend/tests/test_macro_and_regime.py::test_scenario_1_bullish_nifty_bearish_sector_blocks_buy` |
| 2 | Bearish NIFTY + bullish `GOLDIETF.NS` (eligible independently) | `regime.py`, `etf_intel.py` | `backend/tests/test_macro_and_regime.py`, `backend/tests/test_etf_intel.py` |
| 3 | `MAFANG.NS` above permitted iNAV premium (BUY blocked) | `etf_intel.py` | `backend/tests/test_etf_intel.py::test_mafang_blocked_above_inav_premium_limit_scenario_3` |
| 4 | Missing/stale data (`NO_ACTION` / `BLOCKED` safe mode) | `data_quality.py`, `etf_intel.py`, `macro.py`, `stock_intel.py` | `backend/tests/test_data_quality.py`, `test_etf_intel.py`, `test_macro_and_regime.py` |
| 5 | Portfolio drawdown > HWM threshold (`DEFENSIVE_MODE`) | `risk.py`, `allocation.py` | `backend/tests/test_risk_and_allocation.py::test_scenario_5_hwm_drawdown_triggers_defensive_mode` |
| 6 | Stock at allocation ceiling (ADD blocked) | `risk.py` | `backend/tests/test_risk_and_allocation.py::test_scenario_6_stock_at_allocation_ceiling_blocks_add` |
| 7 | Attempted add to a losing position (blocked) | `risk.py` | `backend/tests/test_risk_and_allocation.py::test_scenario_7_adding_to_losing_position_blocked` |
| 8 | Attempted execution of an expired Decision Lock (rejected) | `decision_intel.py` | `backend/tests/test_decision_intel.py::test_scenario_8_expired_decision_lock_rejected` |
| 9 | Broker CSV with unexpected holding (reconciliation flag) | `execution_journal.py` | `backend/tests/test_execution_and_discipline.py::test_scenario_9_broker_csv_unexpected_holding_reconciliation` |
| 10 | `eod_sync.py` executed twice (idempotent; zero duplicates) | `jobs/eod_sync.py`, `models.py` | `backend/tests/test_eod_sync.py::test_eod_sync_is_strictly_idempotent_scenario_10` |
| 11 | Partially filled order (accurate open qty tracking) | `execution_journal.py` | `backend/tests/test_execution_and_discipline.py::test_scenario_11_partial_fill_and_duplicate_prevention` |
| 12 | No eligible setup all day (`No action required today`) | `decision_intel.py` | `backend/tests/test_decision_intel.py::test_scenario_12_no_eligible_setup_returns_no_action` |
| 13 | Unexpected shutdown/restart + DB backup/restore | `db/session.py` | `backend/tests/test_models_and_seed.py::test_atomic_backup_and_restore` |
| 14 | `option-trailing-algo` runs concurrently with zero impact | `config.py`, `requirements.txt` | `backend/tests/test_isolation.py` |

---

## 2. SQLite Incident Recovery Procedure (Backup → Restore)

If `data/portfolio_copilot.db` is ever corrupted or accidentally modified:

```bash
cd ~/trading-projects/portfolio-copilot

# 1. Stop uvicorn if running (Ctrl + C)
# 2. Pick the latest verified backup from data/backups/
ls -lht data/backups/

# 3. Restore atomically (runs PRAGMA integrity_check before replacing live DB)
PYTHONPATH=. ./backend/.venv/bin/python -c "
from pathlib import Path
from backend.app.config import get_settings
from backend.app.db.session import restore_sqlite_db
dst = get_settings().sqlite_db_path
backup = sorted(Path('data/backups').glob('portfolio_copilot_*.db'))[-1]
restore_sqlite_db(backup, dst)
print('Restored from:', backup)
"
```
