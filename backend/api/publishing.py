"""Conteúdo (textos por rede), agendamento, publicações e métricas manuais."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.ai_engine import content as content_ai
from backend.api import serializers as S
from backend.core import config
from backend.database.db import get_db
from backend.models.models import Clip, ClipContent, MetricSnapshot, Post
from backend.services import pipeline, publisher

router = APIRouter(prefix="/api", tags=["publicação"])
TZ = ZoneInfo(config.TIMEZONE)


# ------------------------------------------------------------------ conteúdo
class GenIn(BaseModel):
    clip_ids: list[int]
    platforms: list[str] | None = None
    overwrite: bool = True


@router.post("/content/generate")
def generate(data: GenIn):
    n = 0
    for cid in data.clip_ids:
        n += pipeline.generate_content(cid, data.platforms, overwrite=data.overwrite)
    return {"generated": n}


class ContentIn(BaseModel):
    title: str = ""
    description: str = ""
    hashtags: list[str] = []
    keywords: list[str] = []
    cta: str = ""
    cover_text: str = ""
    pinned_comment: str = ""
    approved: bool = True


@router.put("/content/{clip_id}/{platform}")
def save_content(clip_id: int, platform: str, data: ContentIn, db: Session = Depends(get_db)):
    if platform not in content_ai.LIMITS:
        raise HTTPException(400, "Plataforma inválida")
    lim = content_ai.LIMITS[platform]
    row = db.query(ClipContent).filter(ClipContent.clip_id == clip_id, ClipContent.platform == platform).first()
    if not row:
        row = ClipContent(clip_id=clip_id, platform=platform)
        db.add(row)
    d = data.model_dump()
    d["description"] = d["description"][: lim["desc"]]
    d["hashtags"] = [h.lstrip("#") for h in d["hashtags"]][: max(lim["tags"], 1) * 2]
    for k, v in d.items():
        setattr(row, k, v)
    row.source = "manual" if row.source != "ia" else row.source
    db.commit()
    return S.content(row)


class BulkApproveIn(BaseModel):
    clip_ids: list[int]
    approved: bool = True


@router.post("/content/approve-many")
def approve_content_many(data: BulkApproveIn):
    """Aprova (ou desaprova) os textos de todas as redes do perfil de uma vez.
    Gera o texto que estiver faltando e libera as publicações que aguardavam aprovação."""
    from backend.database.db import session_scope
    from backend.models.models import Profile
    done = 0
    for cid in data.clip_ids:
        with session_scope() as db:
            clip = db.get(Clip, cid)
            if not clip:
                continue
            prof = db.get(Profile, clip.profile_id)
            plats = [n for n in (prof.networks or []) if n in content_ai.LIMITS] or ["instagram"]
            have = {c.platform for c in clip.contents}
        missing = [p for p in plats if p not in have]
        if missing and data.approved:
            pipeline.generate_content(cid, missing, overwrite=False)
        with session_scope() as db:
            for row in db.query(ClipContent).filter(ClipContent.clip_id == cid, ClipContent.platform.in_(plats)):
                row.approved = data.approved
            if data.approved:
                for post in db.query(Post).filter(Post.clip_id == cid, Post.status == "awaiting_approval"):
                    post.status = "scheduled"
        done += 1
    return {"clips": done}


@router.get("/content/limits")
def limits():
    return content_ai.LIMITS


# ------------------------------------------------------------------ agenda
class ScheduleIn(BaseModel):
    clip_ids: list[int]
    targets: list[dict]  # [{"platform": "...", "account_id": int|None}]
    mode: str = "auto"   # auto (melhores horários) | at (data/hora) | now
    at: str | None = None  # ISO local (America/Sao_Paulo) quando mode=at
    interval_min: int = 0  # espaçamento entre cortes quando mode=at
    require_approval: bool = False


@router.post("/schedule")
def schedule(data: ScheduleIn, db: Session = Depends(get_db)):
    if not data.targets:
        raise HTTPException(400, "Escolha ao menos uma rede/conta")
    if data.mode == "auto":
        res = publisher.create_posts(db, data.clip_ids, data.targets, auto_slots=True,
                                     require_approval=data.require_approval)
    else:
        if data.mode == "now":
            base = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(seconds=5)
        else:
            if not data.at:
                raise HTTPException(400, "Informe data e hora")
            local = datetime.fromisoformat(data.at)
            local = local if local.tzinfo else local.replace(tzinfo=TZ)
            base = local.astimezone(timezone.utc).replace(tzinfo=None)
        res = {"created": [], "skipped": []}
        for i, cid in enumerate(data.clip_ids):
            r = publisher.create_posts(db, [cid], data.targets, when=base + timedelta(minutes=data.interval_min * i),
                                       auto_slots=False, require_approval=data.require_approval)
            res["created"] += r["created"]
            res["skipped"] += r["skipped"]
    db.commit()
    return res


@router.get("/posts")
def list_posts(profile_id: int | None = None, status: str | None = None, start: str | None = None,
               end: str | None = None, db: Session = Depends(get_db)):
    q = db.query(Post, Clip).join(Clip, Clip.id == Post.clip_id)
    if profile_id:
        q = q.filter(Post.profile_id == profile_id)
    if status:
        q = q.filter(Post.status.in_(status.split(",")))
    if start:
        q = q.filter(Post.scheduled_at >= datetime.fromisoformat(start.replace("Z", "")))
    if end:
        q = q.filter(Post.scheduled_at <= datetime.fromisoformat(end.replace("Z", "")))
    return [S.post(p, c) for p, c in q.order_by(Post.scheduled_at.desc()).limit(2000).all()]


class PostPatch(BaseModel):
    action: str  # approve | cancel | reschedule | retry | mark_published | now
    at: str | None = None
    url: str | None = None


@router.post("/posts/{pid}")
def post_action(pid: int, data: PostPatch, db: Session = Depends(get_db)):
    p = db.get(Post, pid)
    if not p:
        raise HTTPException(404)
    if data.action == "approve" and p.status == "awaiting_approval":
        p.status = "scheduled"
    elif data.action == "cancel" and p.status not in ("published",):
        p.status = "cancelled"
    elif data.action in ("reschedule", "now"):
        if p.status in ("published", "publishing", "processing"):
            raise HTTPException(400, "Publicação já enviada")
        if data.action == "now":
            p.scheduled_at = datetime.now(timezone.utc).replace(tzinfo=None)
        else:
            local = datetime.fromisoformat(data.at or "")
            local = local if local.tzinfo else local.replace(tzinfo=TZ)
            p.scheduled_at = local.astimezone(timezone.utc).replace(tzinfo=None)
        p.status = "scheduled" if p.status != "awaiting_approval" else p.status
        p.next_attempt_at = None
    elif data.action == "retry" and p.status in ("failed", "cancelled"):
        p.status, p.attempts, p.next_attempt_at, p.error = "scheduled", 0, None, None
        p.state = {k: v for k, v in (p.state or {}).items() if k == "slot_basis"}  # upload novo do zero
        p.scheduled_at = datetime.now(timezone.utc).replace(tzinfo=None)
    elif data.action == "mark_published" and p.status in ("assisted", "failed", "scheduled"):
        p.status, p.url = "published" if not data.url else "published", data.url or p.url
        p.published_at = datetime.now(timezone.utc).replace(tzinfo=None)
        p.state = {**(p.state or {}), "manual": True}
    else:
        raise HTTPException(400, f"Ação '{data.action}' inválida para status {p.status}")
    db.commit()
    return S.post(p, db.get(Clip, p.clip_id))


class ApproveAllIn(BaseModel):
    ids: list[int]


@router.post("/posts/approve-many")
def approve_many(data: ApproveAllIn, db: Session = Depends(get_db)):
    n = 0
    for p in db.query(Post).filter(Post.id.in_(data.ids), Post.status == "awaiting_approval"):
        p.status = "scheduled"
        n += 1
    db.commit()
    return {"approved": n}


class SyncIn(BaseModel):
    profile_id: int
    platform: str = "youtube"  # "facebook" aplica a capa nos Reels já publicados
    limit: int = 30
    only_missing: bool = False  # pula Reels que já receberam a capa (para terminar depois de um bloqueio)


@router.post("/sync/captions")
def sync_captions(data: SyncIn, db: Session = Depends(get_db)):
    """Reenvia a legenda atual para posts já publicados (onde a rede permite editar)."""
    from backend.core.security import decrypt
    from backend.integrations import registry
    from backend.models.models import Account

    updated, manual, errors = [], [], []
    for p in db.query(Post).filter(Post.profile_id == data.profile_id, Post.status == "published",
                                   Post.external_id.isnot(None)).all():
        acc = db.get(Account, p.account_id) if p.account_id else None
        integ = registry.get(p.platform)
        if not acc or not integ or acc.status != "connected":
            continue
        caption, _, _ = publisher._caption(db, p)
        try:
            creds = integ.refresh(decrypt(acc.credentials) or {})
            integ.update_caption(creds, dict(acc.extra or {}), p.external_id, caption)
            updated.append(p.id)
        except Exception as e:
            (manual if "não permite" in str(e) else errors).append({"post_id": p.id, "platform": p.platform,
                                                                   "url": p.url, "error": str(e)[:200]})
    return {"updated": updated, "manual": manual, "errors": errors}


@router.post("/sync/covers")
def sync_covers(data: SyncIn, db: Session = Depends(get_db)):
    """Aplica a capa (do vídeo ou a capa padrão do template) nos Shorts já publicados."""
    from pathlib import Path

    from backend.core.security import decrypt
    from backend.integrations import registry
    from backend.models.models import Account, Video
    from backend.services.jobs import clip_params, pick_cover

    done, errors = [], []
    if data.platform == "facebook":
        return _sync_fb_covers(data, db)
    for p in db.query(Post).filter(Post.profile_id == data.profile_id, Post.status == "published",
                                   Post.platform == "youtube", Post.external_id.isnot(None)).all():
        acc = db.get(Account, p.account_id) if p.account_id else None
        clip = db.get(Clip, p.clip_id)
        if not acc or acc.status != "connected" or not clip:
            continue
        src = db.get(Video, clip.video_id)
        cover = pick_cover(src, clip_params(db, clip))
        if not cover or not Path(cover).exists():
            errors.append({"post_id": p.id, "error": "sem capa definida"})
            continue
        integ = registry.get("youtube")
        try:
            creds = integ.refresh(decrypt(acc.credentials) or {})
            integ.set_thumbnail(creds, p.external_id, Path(cover))
            done.append(p.id)
        except Exception as e:
            errors.append({"post_id": p.id, "error": str(e)[:200]})
    return {"updated": done, "errors": errors}


def _sync_fb_covers(data: SyncIn, db: Session) -> dict:
    """Reels do Facebook já publicados: envia a capa (do vídeo ou a padrão do template), mais recentes primeiro."""
    from pathlib import Path

    from backend.integrations.base import IntegrationError
    from backend.integrations.meta import set_reel_thumbnail
    from backend.models.models import Account, Video
    from backend.services.jobs import clip_params, pick_cover

    done, errors = [], []
    q = db.query(Post).filter(Post.profile_id == data.profile_id, Post.status == "published",
                              Post.platform == "facebook", Post.external_id.isnot(None)) \
        .order_by(Post.published_at.desc()).limit(max(1, min(data.limit, 200)))
    for p in q.all():
        acc = db.get(Account, p.account_id) if p.account_id else None
        clip = db.get(Clip, p.clip_id)
        token = ((acc.extra or {}) if acc else {}).get("page_token")
        if not acc or acc.status != "connected" or not clip or not token:
            continue
        # (antes da v2.4.11 não se marcava a origem; todo Reel com capa já está com a capa padrão)
        if data.only_missing and (p.state or {}).get("thumb_done") and (p.state or {}).get("thumb_cover") != "video":
            continue
        src = db.get(Video, clip.video_id)
        prm = clip_params(db, clip)
        cover = pick_cover(src, prm)
        if not cover or not Path(cover).exists() or not prm.get("use_cover", True):
            errors.append({"post_id": p.id, "error": "sem capa definida"})
            continue
        try:
            set_reel_thumbnail(p.external_id, token, Path(cover))
            p.state = {**(p.state or {}), "thumb_done": True, "thumb_error": None,
                       "thumb_cover": "padrao" if cover == prm.get("default_cover") else "video"}
            done.append(p.id)
        except (IntegrationError, OSError) as e:
            p.state = {**(p.state or {}), "thumb_error": str(e)[:300]}
            errors.append({"post_id": p.id, "error": str(e)[:200]})
            if getattr(e, "retryable", False) and "limite de chamadas" in str(e):
                errors.append({"post_id": None, "error": "parado: limite de chamadas do Facebook — rode de novo "
                                                         "mais tarde com only_missing"})
                break  # insistir só prolonga o bloqueio
    db.commit()
    return {"updated": done, "errors": errors}


class MetricIn(BaseModel):
    views: int = 0
    reach: int = 0
    likes: int = 0
    comments: int = 0
    shares: int = 0
    saves: int = 0
    followers_gained: int = 0


@router.post("/posts/{pid}/metrics")
def add_manual_metrics(pid: int, data: MetricIn, db: Session = Depends(get_db)):
    """Para publicações assistidas: você informa os números reais que vê no app da rede."""
    p = db.get(Post, pid)
    if not p:
        raise HTTPException(404)
    db.add(MetricSnapshot(post_id=pid, source="manual", **data.model_dump()))
    db.commit()
    return {"ok": True}


@router.post("/metrics/refresh")
def refresh_metrics():
    return {"updated": publisher.collect_metrics()}
