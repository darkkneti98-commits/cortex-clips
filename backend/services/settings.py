"""Leitura/gravação de configurações (as secretas ficam criptografadas)."""
from __future__ import annotations

from typing import Any

from backend.core.security import decrypt, encrypt
from backend.database.db import session_scope
from backend.models.models import Setting

DEFAULTS: dict[str, Any] = {
    "kill_switch": False,  # interrompe todas as automações
    "ai_provider": "none",  # none | gemini | openai
    "ai_model": "gemini-flash-latest",
    "ai_base_url": "https://api.openai.com/v1",
    "whisper_enabled": True,
    "autopilot_interval_min": 10,
    "metrics_interval_min": 180,
    "backup_daily": True,
    "default_quality": "1080",
}


def get(key: str, default: Any = None) -> Any:
    with session_scope() as db:
        row = db.get(Setting, key)
        if row is None:
            return DEFAULTS.get(key, default)
        return row.value


def set_(key: str, value: Any) -> None:
    with session_scope() as db:
        row = db.get(Setting, key)
        if row is None:
            db.add(Setting(key=key, value=value))
        else:
            row.value = value


def get_secret(key: str) -> Any:
    with session_scope() as db:
        row = db.get(Setting, key)
        return decrypt(row.secret) if row and row.secret else None


def set_secret(key: str, value: Any) -> None:
    with session_scope() as db:
        row = db.get(Setting, key)
        enc = encrypt(value) if value not in (None, "") else None
        if row is None:
            db.add(Setting(key=key, secret=enc))
        else:
            row.secret = enc


def all_public() -> dict[str, Any]:
    out = dict(DEFAULTS)
    with session_scope() as db:
        for row in db.query(Setting).all():
            if row.secret is None and not row.key.startswith("secret:"):
                out[row.key] = row.value
    return out
