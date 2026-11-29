"""Configurações, painel, inteligência, console J.A.R.V.I.S., backup e diagnóstico."""
from __future__ import annotations

import platform as _pl
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.ai_engine import intelligence, llm
from backend.core import config
from backend.core.logs import console_since, jarvis
from backend.core.security import mask
from backend.database.db import get_db
from backend.models.models import Clip, Job, MetricSnapshot, Post, Profile, Video
from backend.services import backup, jobs, pipeline, settings

router = APIRouter(prefix="/api/system", tags=["sistema"])
TZ = ZoneInfo(config.TIMEZONE)


@router.get("/status")
def status():
    import importlib.util as iu

    return {
        "version": config.VERSION, "ffmpeg": bool(config.FFMPEG), "ffmpeg_path": config.FFMPEG,
        "whisper": iu.find_spec("faster_whisper") is not None, "scenedetect": iu.find_spec("scenedetect") is not None,
        "opencv": iu.find_spec("cv2") is not None, "ai": llm.configured(), "ai_provider": settings.get("ai_provider"),
        "kill_switch": bool(settings.get("kill_switch")), "paused": jobs.is_paused(),
        "speed_per_min": jobs.speed_per_min(), "timezone": config.TIMEZONE, "os": _pl.platform(),
        "public_base_url": config.PUBLIC_BASE_URL or None, "workers": config.WORKERS,
    }


@router.get("/settings")
def get_settings():
    s = settings.all_public()
    key = settings.get_secret("secret:ai_key")
    s["ai_key_preview"] = mask(key) if key else ""
    return s


class SettingsIn(BaseModel):
    values: dict


ALLOWED = {"ai_provider", "ai_model", "ai_base_url", "whisper_enabled", "autopilot_interval_min",
           "metrics_interval_min", "backup_daily", "default_quality", "graph_version"}


@router.put("/settings")
def put_settings(data: SettingsIn):
    for k, v in data.values.items():
        if k == "ai_key":
            if v:
                settings.set_secret("secret:ai_key", v.strip())
        elif k in ALLOWED:
            settings.set_(k, v)
    if {"autopilot_interval_min", "metrics_interval_min"} & set(data.values):
        from backend.scheduler import scheduler

        scheduler.reschedule()
    return get_settings()


class KillIn(BaseModel):
    active: bool


@router.post("/kill-switch")
def kill_switch(data: KillIn):
    settings.set_("kill_switch", data.active)
    jobs.pause(data.active)
    jarvis("⛔ TODAS AS AUTOMAÇÕES INTERROMPIDAS" if data.active else "Automações reativadas",
           "warn" if data.active else "info", "SISTEMA")
    return {"kill_switch": data.active}


@router.post("/ai/test")
def ai_test():
    try:
        res = llm.chat('Responda exatamente o JSON {"ok": true, "msg": "IA online"}', temperature=0)
        return {"ok": True, "response": res}
    except Exception as e:
        raise HTTPException(400, str(e)[:500])


@router.get("/ai/models")
def ai_models():
    try:
        return llm.list_models()
    except Exception as e:
        raise HTTPException(400, str(e)[:300])


@router.get("/console")
def console(after: int = 0):
    return console_since(after)


@router.post("/backup")
def backup_now():
    p = backup.run_backup()
    return {"file": p.name if p else None}


@router.post("/autopilot/run")
def autopilot_now():
    pipeline.run_autopilot()
    return {"ok": True}


def _latest_metrics(db: Session, profile_id: int | None):
    sub = db.query(MetricSnapshot.post_id, func.max(MetricSnapshot.id).label("mid")).group_by(MetricSnapshot.post_id).subquery()
    q = db.query(Post, MetricSnapshot).join(sub, sub.c.post_id == Post.id).join(MetricSnapshot, MetricSnapshot.id == sub.c.mid)
    if profile_id:
        q = q.filter(Post.profile_id == profile_id)
    return q.all()


@router.get("/dashboard")
def dashboard(profile_id: int | None = None, days: int = 30, db: Session = Depends(get_db)):
    def cnt(model, *f):
        q = db.query(func.count(model.id)).filter(*f)
        if profile_id:
            q = q.filter(model.profile_id == profile_id)
        return q.scalar() or 0

    rows = _latest_metrics(db, profile_id)
    views = sum(m.views for _, m in rows)
    inter = sum(m.likes + m.comments + m.shares + m.saves for _, m in rows)
    since = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=days)
    series: dict[str, dict] = {}
    for i in range(days + 1):
        d = (datetime.now(TZ) - timedelta(days=days - i)).strftime("%Y-%m-%d")
        series[d] = {"date": d, "published": 0, "views": 0, "rendered": 0}
    pq = db.query(Post).filter(Post.status.in_(["published", "assisted"]), Post.published_at >= since)
    if profile_id:
        pq = pq.filter(Post.profile_id == profile_id)
    for p in pq.all():
        d = p.published_at.replace(tzinfo=timezone.utc).astimezone(TZ).strftime("%Y-%m-%d")
        if d in series:
            series[d]["published"] += 1
    for p, m in rows:
        if p.published_at and p.published_at >= since:
            d = p.published_at.replace(tzinfo=timezone.utc).astimezone(TZ).strftime("%Y-%m-%d")
            if d in series:
                series[d]["views"] += m.views
    cq = db.query(Clip).filter(Clip.rendered_at >= since)
    if profile_id:
        cq = cq.filter(Clip.profile_id == profile_id)
    for c in cq.all():
        d = c.rendered_at.replace(tzinfo=timezone.utc).astimezone(TZ).strftime("%Y-%m-%d")
        if d in series:
            series[d]["rendered"] += 1
    by_platform: dict[str, dict] = {}
    by_profile: dict[int, dict] = {}
    for p, m in rows:
        bp = by_platform.setdefault(p.platform, {"platform": p.platform, "posts": 0, "views": 0, "interactions": 0})
        bp["posts"] += 1
        bp["views"] += m.views
        bp["interactions"] += m.likes + m.comments + m.shares + m.saves
        pr = by_profile.setdefault(p.profile_id, {"profile_id": p.profile_id, "posts": 0, "views": 0, "followers": 0})
        pr["posts"] += 1
        pr["views"] += m.views
        pr["followers"] += m.followers_gained
    names = {p.id: p.name for p in db.query(Profile).all()}
    for v in by_profile.values():
        v["name"] = names.get(v["profile_id"], "?")
    best = sorted(rows, key=lambda r: -r[1].views)[:8]
    best_clips = []
    for p, m in best:
        c = db.get(Clip, p.clip_id)
        best_clips.append({"post_id": p.id, "platform": p.platform, "views": m.views, "likes": m.likes, "url": p.url,
                           "headline": c.headline if c else "", "thumb": f"/media/thumbs/clip_{p.clip_id}.jpg"})
    return {
        "totals": {
            "videos": cnt(Video), "clips_rendered": cnt(Clip, Clip.status == "rendered"),
            "published": cnt(Post, Post.status.in_(["published"])), "assisted": cnt(Post, Post.status == "assisted"),
            "scheduled": cnt(Post, Post.status == "scheduled"),
            "awaiting_approval": cnt(Post, Post.status == "awaiting_approval"),
            "failed": cnt(Post, Post.status == "failed"), "views": views,
            "followers": sum(m.followers_gained for _, m in rows), "measured_posts": len(rows),
            "engagement_rate": round(inter / views * 100, 2) if views else None,
            "profiles": db.query(func.count(Profile.id)).scalar(),
            "queue": db.query(func.count(Job.id)).filter(Job.status.in_(["queued", "running"])).scalar(),
        },
        "series": list(series.values()), "by_platform": list(by_platform.values()),
        "by_profile": sorted(by_profile.values(), key=lambda x: -x["views"]), "best": best_clips,
        "speed_per_min": jobs.speed_per_min(),
    }


@router.get("/intelligence")
def intel(profile_id: int | None = None, platform: str | None = None, db: Session = Depends(get_db)):
    data = intelligence.analyze(db, profile_id, platform)
    if profile_id:
        prof = db.get(Profile, profile_id)
        if prof:
            data["next_slots"] = [{"at": s["at"].isoformat() + "Z", "basis": s["basis"]}
                                  for s in intelligence.next_slots(db, prof, 7, platform=platform)]
    return data


@router.get("/overview")
def overview(profile_id: int | None = None, db: Session = Depends(get_db)):
    """Estado do fluxo (importar → … → publicar), pendências, próximas publicações e integrações."""
    from backend.api import serializers as S
    from backend.models.models import Account, ClipContent

    def f(q, model):
        return q.filter(model.profile_id == profile_id) if profile_id else q

    vids = f(db.query(Video.id, Video.status), Video).all()
    used = {vid for (vid,) in f(db.query(Clip.video_id).filter(Clip.status == "rendered"), Clip)}
    with_clips = {vid for (vid,) in f(db.query(Clip.video_id), Clip)}
    clips = f(db.query(Clip.id, Clip.status), Clip).all()
    rendered_ids = [cid for cid, st in clips if st == "rendered"]
    nets = {}
    for p in db.query(Profile).all():
        nets[p.id] = [n for n in (p.networks or [])] or ["instagram"]
    approved = {}
    for cid, plat, ok in db.query(ClipContent.clip_id, ClipContent.platform, ClipContent.approved).filter(
            ClipContent.clip_id.in_(rendered_ids or [-1])):
        if ok:
            approved.setdefault(cid, set()).add(plat)
    clip_prof = dict(f(db.query(Clip.id, Clip.profile_id), Clip).all())
    text_pending = sum(1 for cid in rendered_ids if not set(nets.get(clip_prof.get(cid), [])) <= approved.get(cid, set()))
    posts = f(db.query(Post.status, func.count(Post.id)).group_by(Post.status), Post).all()
    pc = dict(posts)
    stages = {
        "new": sum(1 for vid, st in vids if st == "imported" and vid not in used and vid not in with_clips),
        "analyzing": sum(1 for _, st in vids if st in ("queued", "analyzing")),
        "suggested": sum(1 for _, st in clips if st in ("suggested", "approved")),
        "rendering": sum(1 for _, st in clips if st in ("queued", "rendering")),
        "ready": len(rendered_ids),
        "text_pending": text_pending,
        "awaiting_approval": pc.get("awaiting_approval", 0),
        "scheduled": pc.get("scheduled", 0) + pc.get("processing", 0) + pc.get("publishing", 0),
        "published": pc.get("published", 0) + pc.get("assisted", 0),
        "failed": pc.get("failed", 0),
        "videos": len(vids),
        "clip_errors": sum(1 for _, st in clips if st == "error"),
        "video_errors": sum(1 for _, st in vids if st == "error"),
    }
    accs = f(db.query(Account), Account).all()
    attention = []
    if stages["failed"]:
        attention.append({"level": "error", "text": f"{stages['failed']} publicação(ões) falharam", "page": "calendario"})
    for a in accs:
        if a.status in ("error", "choose") or (a.publish_mode == "api" and a.status == "disconnected"):
            attention.append({"level": "error", "text": f"Conta {a.platform} “{a.display_name or a.id}”: "
                              + ("escolha a página/conta" if a.status == "choose" else (a.last_error or "desconectada")[:120]),
                              "page": "redes"})
    if stages["clip_errors"] or stages["video_errors"]:
        attention.append({"level": "error", "text": f"{stages['clip_errors']} corte(s) e {stages['video_errors']} vídeo(s) com erro de processamento", "page": "editor"})
    if stages["awaiting_approval"]:
        attention.append({"level": "warn", "text": f"{stages['awaiting_approval']} publicação(ões) aguardando sua aprovação", "page": "ia"})
    if stages["text_pending"]:
        attention.append({"level": "warn", "text": f"{stages['text_pending']} vídeo(s) pronto(s) com texto ainda não aprovado", "page": "ia"})
    if stages["suggested"]:
        attention.append({"level": "info", "text": f"{stages['suggested']} corte(s) sugerido(s) esperando renderização", "page": "editor"})
    if stages["new"]:
        attention.append({"level": "info", "text": f"{stages['new']} vídeo(s) novo(s) ainda não analisado(s)", "page": "biblioteca"})
    if not llm.configured():
        attention.append({"level": "warn", "text": "IA de textos não configurada — legendas usam regras simples", "page": "config"})
    if settings.get("kill_switch"):
        attention.insert(0, {"level": "error", "text": "Todas as automações estão interrompidas (PARAR TUDO ativo)", "page": "automacoes"})
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    up = f(db.query(Post, Clip).join(Clip, Clip.id == Post.clip_id).filter(
        Post.status.in_(["scheduled", "awaiting_approval"]), Post.scheduled_at >= now - timedelta(hours=1)), Post)
    upcoming = [S.post(p, c) for p, c in up.order_by(Post.scheduled_at).limit(8).all()]
    return {"stages": stages, "attention": attention, "upcoming": upcoming,
            "accounts": [{"id": a.id, "profile_id": a.profile_id, "platform": a.platform, "name": a.display_name,
                          "mode": a.publish_mode, "status": a.status} for a in accs]}


# ------------------------------------------------------------------ manutenção diária
@router.get("/maintenance")
def maintenance_latest():
    from backend.services import maintenance
    return maintenance.latest() or {"status": None, "checks": [], "message": "Nenhuma checagem rodou ainda."}


@router.post("/maintenance/run")
def maintenance_run():
    from backend.services import maintenance
    return maintenance.run()
