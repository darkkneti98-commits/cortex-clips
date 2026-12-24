"""Pasta de vídeos prontos: o que cair nela entra pronto (sem editar de novo) e vira post do TikTok
aguardando a confirmação do usuário. Nada é publicado sem essa confirmação.

vídeo.mp4 + vídeo.txt (opcional, legenda). Depois de importado, o arquivo vai para a subpasta "importados".
"""
from __future__ import annotations

import re
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

from backend.core import config
from backend.core.logs import get_logger, jarvis
from backend.database.db import session_scope
from backend.models.models import Account, Clip, ClipContent, Profile, Video
from backend.services import importer, publisher, settings
from backend.video_engine import ffmpeg

log = get_logger("ready")


def folder() -> Path:
    return Path(settings.get("ready_folder") or Path.home() / "Videos" / "Cortex Clips - prontos")


def _target() -> tuple[int, int] | None:
    """(perfil, conta do TikTok) que recebe os vídeos prontos."""
    with session_scope() as db:
        q = db.query(Account).join(Profile, Profile.id == Account.profile_id).filter(
            Account.platform == "tiktok", Account.status == "connected", Account.publish_mode == "api",
            Profile.active.is_(True))
        want = settings.get("ready_account_id")
        a = q.filter(Account.id == want).first() if want else q.order_by(Account.id).first()
        return (a.profile_id, a.id) if a else None


def _split_caption(text: str) -> tuple[str, list[str]]:
    tags = re.findall(r"#(\w+)", text)
    return re.sub(r"\s*#\w+", "", text).strip(), list(dict.fromkeys(tags))


def add(path: Path, caption: str, pid: int, acc_id: int) -> int | None:
    res = importer.register(pid, path, path.name, move=False, batch="Vídeos prontos")
    if res["status"] != "imported":
        jarvis(f"Vídeo pronto ignorado ({res.get('error') or 'repetido'}): {path.name}", "warn", "PRONTOS")
        return None
    desc, tags = _split_caption(caption)
    with session_scope() as db:
        v = db.get(Video, res["video_id"])
        v.status = "analyzed"  # já está pronto: o piloto automático não edita de novo
        c = Clip(video_id=v.id, profile_id=pid, start=0, end=v.duration, score=1, reason="Vídeo pronto", status="approved")
        db.add(c)
        db.flush()
        out = config.PROCESSED / f"perfil_{pid}"
        out.mkdir(parents=True, exist_ok=True)
        dest = out / f"clip_{c.id}_{int(time.time())}.mp4"
        shutil.copy2(v.path, dest)
        thumb = config.THUMBS / f"clip_{c.id}.jpg"
        ffmpeg.thumbnail(dest, thumb, at=min(1.0, v.duration / 3))
        c.output_path, c.output_hash, c.thumb = str(dest), v.sha256, str(thumb)
        c.status, c.progress, c.rendered_at = "rendered", 1, datetime.now(timezone.utc).replace(tzinfo=None)
        if desc or tags:
            db.add(ClipContent(clip_id=c.id, platform="tiktok", description=desc, hashtags=tags, source="manual"))
        db.flush()
        publisher.create_posts(db, [c.id], [{"platform": "tiktok", "account_id": acc_id}])
        return c.id


def tick() -> int:
    root = folder()
    if settings.get("kill_switch") or not root.is_dir():
        return 0
    files = [p for p in sorted(root.iterdir()) if p.suffix.lower() in config.VIDEO_EXTS
             and time.time() - p.stat().st_mtime > 30]
    if not files:
        return 0
    target = _target()
    if not target:
        return 0  # espera ter uma conta do TikTok conectada
    done = root / "importados"
    done.mkdir(exist_ok=True)
    n = 0
    for p in files[:10]:
        txt = p.with_suffix(".txt")
        try:
            caption = txt.read_text(encoding="utf-8") if txt.exists() else ""
            n += bool(add(p, caption, *target))
            for f in (p, txt):
                if f.exists():
                    f.replace(done / f.name)
        except Exception as e:
            log.exception("Vídeo pronto %s", p.name)
            jarvis(f"Vídeo pronto {p.name} falhou: {e}", "error", "PRONTOS")
    if n:
        jarvis(f"{n} vídeo(s) pronto(s) aguardando sua confirmação para o TikTok", source="PRONTOS")
    return n
