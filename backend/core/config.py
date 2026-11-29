"""Configuração central do DARK MEDIA ENGINE (lida do arquivo .env)."""
from __future__ import annotations

import os
import secrets
import shutil
from pathlib import Path

from dotenv import load_dotenv

VERSION = "2.4.11"
ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT / ".env"


def _ensure_env() -> None:
    """Cria o .env na primeira execução com chaves aleatórias."""
    if ENV_FILE.exists():
        return
    example = ROOT / ".env.example"
    text = example.read_text(encoding="utf-8") if example.exists() else ""
    from cryptography.fernet import Fernet

    text = text.replace("DME_SECRET_KEY=", "DME_SECRET_KEY=" + Fernet.generate_key().decode(), 1)
    text = text.replace("DME_ACCESS_TOKEN=", "DME_ACCESS_TOKEN=" + secrets.token_urlsafe(24), 1)
    ENV_FILE.write_text(text, encoding="utf-8")


_ensure_env()
load_dotenv(ENV_FILE, override=False)


def env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


HOST = env("DME_HOST", "127.0.0.1")
PORT = int(env("DME_PORT", "8765"))
PUBLIC_BASE_URL = env("DME_PUBLIC_BASE_URL")  # opcional (ngrok/servidor) p/ APIs que exigem URL pública
SECRET_KEY = env("DME_SECRET_KEY")
ACCESS_TOKEN = env("DME_ACCESS_TOKEN")
DATABASE_URL = env("DATABASE_URL") or f"sqlite:///{(ROOT / 'storage' / 'dark_media_engine.db').as_posix()}"
TIMEZONE = env("DME_TIMEZONE", "America/Sao_Paulo")
WORKERS = max(1, int(env("DME_RENDER_WORKERS", "2")))
WHISPER_MODEL = env("DME_WHISPER_MODEL", "small")
WHISPER_DEVICE = env("DME_WHISPER_DEVICE", "auto")

STORAGE = ROOT / "storage"
IMPORTS = STORAGE / "imports"
PROCESSED = STORAGE / "processed"
THUMBS = STORAGE / "thumbnails"
EXPORTS = STORAGE / "exports"
TEMPLATES = STORAGE / "templates"
LOGOS = STORAGE / "logos"
MUSIC = STORAGE / "music"
TEMP = STORAGE / "temp"
COVERS = STORAGE / "covers"
LOGS = ROOT / "logs"
BACKUPS = ROOT / "backups"
FRONTEND_DIST = ROOT / "frontend" / "dist"

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}

for _d in (IMPORTS, PROCESSED, THUMBS, EXPORTS, TEMPLATES, LOGOS, MUSIC, TEMP, COVERS, LOGS, BACKUPS):
    _d.mkdir(parents=True, exist_ok=True)


def _find_bin(name: str) -> str | None:
    local = ROOT / "tools" / "ffmpeg" / "bin" / (name + (".exe" if os.name == "nt" else ""))
    if local.exists():
        return str(local)
    return shutil.which(name)


FFMPEG = env("FFMPEG_PATH") or _find_bin("ffmpeg")
FFPROBE = env("FFPROBE_PATH") or _find_bin("ffprobe")

VIDEO_EXTS = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".wmv", ".flv", ".mpg", ".mpeg", ".3gp", ".ts"}
