"""Backup do banco SQLite + .env (necessário para descriptografar tokens) em backups/."""
from __future__ import annotations

import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path

from backend.core import config
from backend.core.logs import jarvis

KEEP = 14


def run_backup() -> Path | None:
    if not config.DATABASE_URL.startswith("sqlite"):
        jarvis("Backup automático só cobre SQLite; para PostgreSQL use pg_dump.", "warn", "BACKUP")
        return None
    db_path = Path(config.DATABASE_URL.replace("sqlite:///", ""))
    if not db_path.exists():
        return None
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    tmp = config.BACKUPS / f"db_{stamp}.sqlite"
    src = sqlite3.connect(db_path)
    dst = sqlite3.connect(tmp)
    with dst:
        src.backup(dst)
    src.close()
    dst.close()
    out = config.BACKUPS / f"backup_{stamp}.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(tmp, "dark_media_engine.db")
        if config.ENV_FILE.exists():
            z.write(config.ENV_FILE, ".env")
    tmp.unlink(missing_ok=True)
    for old in sorted(config.BACKUPS.glob("backup_*.zip"))[:-KEEP]:
        old.unlink(missing_ok=True)
    jarvis(f"Backup criado: {out.name} (contém o .env — guarde em local seguro)", source="BACKUP")
    return out
