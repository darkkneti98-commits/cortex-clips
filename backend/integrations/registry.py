"""Registro das integrações + publicação assistida (exportação) para redes sem API adequada."""
from __future__ import annotations

import json
import shutil
from datetime import datetime
from pathlib import Path

from backend.core import config

from .base import Integration
from .meta import FacebookReels, FacebookStories, InstagramReels
from .tiktok import TikTok
from .youtube import YouTube

API_INTEGRATIONS: dict[str, Integration] = {i.platform: i for i in (InstagramReels(), FacebookReels(), FacebookStories(),
                                                                     YouTube(), TikTok())}
# formatos extras que usam a conta de outra rede (o Story do Facebook sai pela mesma Página dos Reels)
ACCOUNT_PLATFORM = {"facebook_story": "facebook"}

ASSISTED_INFO = {
    "pinterest": "Pinterest API v5 permite Pins de vídeo, mas exige app aprovado. Nesta versão: publicação assistida.",
    "threads": "Threads API só aceita vídeo por URL pública (video_url). Use exportação assistida ou DME_PUBLIC_BASE_URL.",
    "x": "A API do X para publicação de mídia é paga (planos Basic/Pro). Nesta versão: publicação assistida.",
    "kwai": "Kwai não oferece API pública de publicação. Publicação assistida.",
}

ALL_PLATFORMS = ["instagram", "facebook", "youtube", "tiktok", "pinterest", "threads", "x", "kwai"]
LABELS = {"instagram": "Instagram Reels", "facebook": "Facebook Reels", "facebook_story": "Facebook Stories", "youtube": "YouTube Shorts",
          "tiktok": "TikTok", "pinterest": "Pinterest", "threads": "Threads", "x": "X (Twitter)", "kwai": "Kwai"}


def get(platform: str) -> Integration | None:
    return API_INTEGRATIONS.get(platform)


def export_assisted(post_id: int, profile_slug: str, platform: str, video: Path, caption: str, title: str,
                    thumb: str | None, scheduled_local: str) -> Path:
    """Gera pasta pronta para postar manualmente (vídeo + legenda + capa)."""
    folder = config.EXPORTS / profile_slug / f"{datetime.now():%Y-%m-%d}_{platform}_post{post_id}"
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(video, folder / "video.mp4")
    (folder / "legenda.txt").write_text((title + "\n\n" if title else "") + caption, encoding="utf-8")
    if thumb and Path(thumb).exists():
        shutil.copy(thumb, folder / "capa.jpg")
    (folder / "info.json").write_text(json.dumps({"post_id": post_id, "platform": platform,
                                                  "horario_sugerido": scheduled_local}, ensure_ascii=False, indent=2),
                                      encoding="utf-8")
    return folder
