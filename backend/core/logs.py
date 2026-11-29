"""Logs em arquivo + console J.A.R.V.I.S. (buffer em memória exibido na interface)."""
from __future__ import annotations

import logging
import threading
import time
from collections import deque
from logging.handlers import RotatingFileHandler

from . import config

_fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
_file = RotatingFileHandler(config.LOGS / "cortex_clips.log", maxBytes=5_000_000, backupCount=5, encoding="utf-8")
_file.setFormatter(_fmt)
_stream = logging.StreamHandler()
_stream.setFormatter(_fmt)

root = logging.getLogger("dme")
root.setLevel(logging.INFO)
if not root.handlers:
    root.addHandler(_file)
    root.addHandler(_stream)

_console: deque[dict] = deque(maxlen=500)
_seq = 0
_lock = threading.Lock()


def get_logger(name: str) -> logging.Logger:
    return root.getChild(name)


def jarvis(msg: str, level: str = "info", source: str = "SISTEMA") -> None:
    """Mensagem para o console de operações da interface (e para o log em arquivo)."""
    global _seq
    with _lock:
        _seq += 1
        _console.append({"id": _seq, "ts": time.time(), "level": level, "source": source, "msg": msg})
    getattr(root, "warning" if level == "warn" else level if level in ("info", "error") else "info")(f"[{source}] {msg}")


def console_since(after: int = 0) -> list[dict]:
    with _lock:
        return [m for m in _console if m["id"] > after]
