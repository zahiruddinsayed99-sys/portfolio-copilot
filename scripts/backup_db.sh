#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

mkdir -p data/backups
TS="$(date +%Y%m%d_%H%M%S)"
export PYTHONPATH="$REPO_ROOT"

"$REPO_ROOT/backend/.venv/bin/python" -c "
from pathlib import Path
from backend.app.db.session import backup_sqlite_db
from backend.app.config import get_settings
s = get_settings()
src = s.sqlite_db_path
if src is None:
    raise RuntimeError('Cannot back up in-memory SQLite database')
dst = Path('data/backups') / f'portfolio_copilot_${TS}.db'
backup_sqlite_db(src, dst)
print('Backup created:', dst)
"