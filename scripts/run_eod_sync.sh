#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

mkdir -p logs data
export PYTHONPATH="$REPO_ROOT"

"$REPO_ROOT/backend/.venv/bin/python" -c "
from datetime import date
from backend.app.jobs.eod_sync import run_eod_sync
result = run_eod_sync(trade_date=date.today())
print('EOD sync result:', result)
" >> "$REPO_ROOT/logs/eod_sync.log" 2>&1