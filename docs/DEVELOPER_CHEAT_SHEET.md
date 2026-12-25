# portfolio-copilot — Developer Cheat Sheet

**Repo:** `~/trading-projects/portfolio-copilot` (Branch: `dev`)  
**Backend Port:** `8010` (`http://127.0.0.1:8010`)  
**Database:** `data/portfolio_copilot.db` (SQLite, WAL mode, `foreign_keys=ON`)  
**Isolation:** Zero dependencies on `option-trailing-algo`, OpenAlgo, or Fyers.

---

## 1. Daily / Ad-Hoc Server Startup

```bash
cd ~/trading-projects/portfolio-copilot
PYTHONPATH=. ./backend/.venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 8010
```

- **Dashboard UI:** http://127.0.0.1:8010/
- **Health Check:** http://127.0.0.1:8010/health
- **API Docs (Swagger):** http://127.0.0.1:8010/docs
- **Stop Server:** `Ctrl + C`

---

## 2. Running Tests (Always Before Merging / Deploying)

```bash
cd ~/trading-projects/portfolio-copilot
PYTHONPATH=. ./backend/.venv/bin/pytest -v backend/tests
```

Expected baseline: **51 passed** (covers config, isolation, WAL/backup, 17-instrument seed, stateless 3rd-party CSV audit, and all 14 acceptance scenarios).

---

## 3. Manual EOD Sync & Backup Commands

```bash
# Run EOD sync manually (idempotent; guarded by fcntl.flock + SyncRun)
/home/zahsay/trading-projects/portfolio-copilot/scripts/run_eod_sync.sh

# Inspect latest sync log
tail -n 30 ~/trading-projects/portfolio-copilot/logs/eod_sync.log

# Create an atomic SQLite backup
/home/zahsay/trading-projects/portfolio-copilot/scripts/backup_db.sh
ls -lh ~/trading-projects/portfolio-copilot/data/backups/
```

---

## 4. Database Inspection & Re-Seed One-Liners

```bash
# Check row counts
PYTHONPATH=. ./backend/.venv/bin/python -c "
from backend.app.db.session import init_db, get_session_factory
from backend.app.db.models import Instrument, MarketOHLCV, INavSnapshot, SyncRun, Position, DecisionLock
engine = init_db()
with get_session_factory(engine)() as db:
    print('Instruments:', db.query(Instrument).count())
    print('OHLCV:', db.query(MarketOHLCV).count())
    print('iNAV:', db.query(INavSnapshot).count())
    print('SyncRuns:', db.query(SyncRun).count())
    print('Open Positions:', db.query(Position).filter(Position.status == 'OPEN').count())
    print('Active Locks:', db.query(DecisionLock).filter(DecisionLock.status == 'ACTIVE').count())
"

# Check which instruments are missing OHLCV
PYTHONPATH=. ./backend/.venv/bin/python -c "
from backend.app.db.session import init_db, get_session_factory
from backend.app.db.models import Instrument, MarketOHLCV
engine = init_db()
with get_session_factory(engine)() as db:
    all_syms = {i.symbol for i in db.query(Instrument).all()}
    saved_syms = {i.symbol for m, i in db.query(MarketOHLCV, Instrument).join(Instrument).all()}
    print('Missing/Invalid:', sorted(all_syms - saved_syms))
"

# Idempotent re-seed (safe to run anytime)
PYTHONPATH=. ./backend/.venv/bin/python -c "
from backend.app.db.session import init_db, get_session_factory
from backend.app.db.seed_instruments import seed_instruments
engine = init_db()
with get_session_factory(engine)() as db:
    seed_instruments(db)
print('Seed complete.')
"
```

---

## 5. Cron Schedule Verification

```bash
crontab -l
# Expected:
# 45 15 * * 1-5 /home/zahsay/trading-projects/portfolio-copilot/scripts/run_eod_sync.sh
# 50 15 * * 1-5 /home/zahsay/trading-projects/portfolio-copilot/scripts/backup_db.sh

# Confirm WSL system clock is IST
date
```

---

## 6. Key Files & Pending P2 Enhancements

| Area | File Path |
|---|---|
| Config / Month-1 Defaults | `backend/app/config.py` |
| DB Session / Backup / Restore | `backend/app/db/session.py` |
| ORM Models | `backend/app/db/models.py` |
| 17-Instrument Seed | `backend/app/db/seed_instruments.py` |
| EOD Sync & Lockfile | `backend/app/jobs/eod_sync.py` |
| Data Quality / iNAV Freshness | `backend/app/modules/data_quality.py`, `backend/app/modules/etf_intel.py` |
| Macro / Regime / Risk / Alloc | `backend/app/modules/macro.py`, `regime.py`, `risk.py`, `allocation.py` |
| Smart Accumulation & Locks | `backend/app/modules/stock_intel.py`, `backend/app/modules/decision_intel.py` |
| Execution & Reconciliation | `backend/app/modules/execution_journal.py`, `backend/app/modules/discipline.py` |
| Stateless 3rd-Party Audit | `backend/app/modules/portfolio_audit.py`, `backend/app/api/audit.py` |
| Dashboard & Reporting | `backend/app/api/dashboard.py`, `backend/app/modules/reporting.py` |
| 5-Tab UI | `frontend/index.html` |

### Deferred P2 Items (Optional After Week 1–2 of Live EOD Data)
1. Wire `GET /api/v1/dashboard/home` (`backend/app/api/dashboard.py`) to compute live `^NSEI` regime from `regime.py` instead of the default `"NEUTRAL"` placeholder.
2. Verify `NSEPrimaryINavProvider` / `AMCSecondaryINavProvider` live responses after a regular NSE trading day.
