from __future__ import annotations

from datetime import datetime
from pathlib import Path

from backend.core.security import decrypt
from backend.models.models import Account, Clip, ClipContent, Post, Profile, Template, Video


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat() + "Z" if dt else None


def media_url(path: str | None) -> str | None:
    if not path:
        return None
    p = Path(path)
    return f"/media/thumbs/{p.name}" if p.parent.name == "thumbnails" else None


def profile(p: Profile, stats: dict | None = None) -> dict:
    return {"id": p.id, "name": p.name, "username": p.username, "niche": p.niche, "category": p.category,
            "color_primary": p.color_primary, "color_bg": p.color_bg,
            "logo_url": f"/media/logo/{p.id}?v={int(Path(p.logo_path).stat().st_mtime)}" if p.logo_path and Path(p.logo_path).exists() else None,
            "posts_per_day": p.posts_per_day, "preferred_hours": p.preferred_hours, "networks": p.networks,
            "strategy": p.strategy, "language": p.language, "mode": p.mode, "pipeline": p.pipeline,
            "clip_durations": p.clip_durations, "default_template_id": p.default_template_id, "active": p.active,
            "created_at": iso(p.created_at), "stats": stats or {}}


def template(t: Template) -> dict:
    return {"id": t.id, "profile_id": t.profile_id, "name": t.name, "layout": t.layout, "params": t.params,
            "created_at": iso(t.created_at)}


def video(v: Video) -> dict:
    a = v.analysis or {}
    return {"id": v.id, "profile_id": v.profile_id, "filename": v.filename, "size": v.size, "duration": v.duration,
            "width": v.width, "height": v.height, "fps": v.fps, "has_audio": v.has_audio,
            "aspect": round(v.width / v.height, 3) if v.height else 0,
            "thumb": media_url(v.thumb), "status": v.status, "error": v.error, "source_url": v.source_url,
            "has_cover": bool(v.cover_path), "batch": v.batch or "Importações antigas",
            "used": v.status == "duplicate" or any(c.status == "rendered" or c.output_path for c in v.clips),
            "scenes": len(a.get("scenes") or []), "has_transcript": bool(a.get("transcript")),
            "transcript_error": a.get("transcript_error"), "clips": len(v.clips), "created_at": iso(v.created_at)}


def content(c: ClipContent) -> dict:
    return {"id": c.id, "platform": c.platform, "title": c.title, "description": c.description,
            "hashtags": c.hashtags, "keywords": c.keywords, "cta": c.cta, "cover_text": c.cover_text,
            "pinned_comment": c.pinned_comment, "source": c.source, "approved": c.approved}


def clip(c: Clip, with_content: bool = False) -> dict:
    d = {"id": c.id, "video_id": c.video_id, "profile_id": c.profile_id, "start": c.start, "end": c.end,
         "duration": round(c.end - c.start, 2), "score": c.score, "reason": c.reason, "headline": c.headline,
         "template_id": c.template_id, "overrides": c.overrides, "status": c.status, "progress": c.progress,
         "error": c.error, "thumb": media_url(c.thumb),
         "video_thumb": media_url(c.video.thumb) if c.video else None,
         "video_name": c.video.filename if c.video else "",
         "batch": (c.video.batch if c.video else None) or "Importações antigas",
         "output_url": f"/media/clip/{c.id}?v={int(c.rendered_at.timestamp())}" if c.output_path and c.rendered_at else None,
         "created_at": iso(c.created_at), "rendered_at": iso(c.rendered_at)}
    if with_content:
        d["contents"] = [content(x) for x in c.contents]
    return d


def account(a: Account) -> dict:
    creds = decrypt(a.credentials) or {}
    extra = {k: v for k, v in (a.extra or {}).items() if "token" not in k}
    return {"id": a.id, "profile_id": a.profile_id, "platform": a.platform, "display_name": a.display_name,
            "external_id": a.external_id, "publish_mode": a.publish_mode, "status": a.status,
            "last_error": a.last_error, "has_credentials": bool(creds), "extra": extra,
            "choices": [{"id": c["id"], "name": c["name"]} for c in (a.extra or {}).get("choices", [])],
            "created_at": iso(a.created_at)}


def post(p: Post, clip_obj: Clip | None = None) -> dict:
    return {"id": p.id, "clip_id": p.clip_id, "profile_id": p.profile_id, "account_id": p.account_id,
            "platform": p.platform, "scheduled_at": iso(p.scheduled_at), "status": p.status, "attempts": p.attempts,
            "next_attempt_at": iso(p.next_attempt_at), "external_id": p.external_id, "url": p.url, "error": p.error,
            "export_path": p.export_path, "slot_basis": (p.state or {}).get("slot_basis"),
            "published_at": iso(p.published_at), "created_at": iso(p.created_at),
            "clip_thumb": media_url(clip_obj.thumb) if clip_obj else None,
            "clip_headline": clip_obj.headline if clip_obj else "",
            "clip_duration": round(clip_obj.end - clip_obj.start, 1) if clip_obj else None,
            "needs_tiktok_review": bool((p.state or {}).get("needs_tiktok")) and not (p.state or {}).get("tiktok"),
            "tiktok": (p.state or {}).get("tiktok")}
