"""Aba de métricas do Instagram: perfil, totais da conta e desempenho de cada Reel."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.api import serializers as S
from backend.core.security import decrypt, encrypt
from backend.database.db import get_db
from backend.integrations import registry
from backend.models.models import Account, Clip, MetricSnapshot, Post

router = APIRouter(prefix="/api/instagram", tags=["instagram"])


@router.get("/accounts")
def ig_accounts(db: Session = Depends(get_db)):
    return [{"id": a.id, "profile_id": a.profile_id, "name": a.display_name, "status": a.status}
            for a in db.query(Account).filter(Account.platform == "instagram").order_by(Account.id)]


@router.get("/{aid}/overview")
def overview(aid: int, days: int = 7, db: Session = Depends(get_db)):
    acc = db.get(Account, aid)
    if not acc or acc.platform != "instagram":
        raise HTTPException(404, "Conta do Instagram não encontrada")
    integ = registry.get("instagram")
    creds, extra = decrypt(acc.credentials) or {}, dict(acc.extra or {})
    profile, insights, errors = None, None, []
    if acc.status == "connected" and creds and extra.get("ig_user_id"):
        try:
            creds = integ.refresh(creds)
            acc.credentials = encrypt(creds)
            profile = integ.profile(creds, extra)
        except Exception as e:
            errors.append(f"Perfil: {str(e)[:300]}")
        try:
            insights = integ.account_insights(creds, extra, days)
        except Exception as e:
            errors.append(f"Insights da conta: {str(e)[:300]}")
        db.commit()
    else:
        errors.append("Conta do Instagram não conectada")

    sub = (db.query(MetricSnapshot.post_id, func.max(MetricSnapshot.id).label("mid"))
           .group_by(MetricSnapshot.post_id).subquery())
    rows = (db.query(Post, Clip, MetricSnapshot).join(Clip, Clip.id == Post.clip_id)
            .outerjoin(sub, sub.c.post_id == Post.id).outerjoin(MetricSnapshot, MetricSnapshot.id == sub.c.mid)
            .filter(Post.account_id == aid).order_by(Post.scheduled_at.desc()).all())
    posts = []
    tot = {"views": 0, "reach": 0, "likes": 0, "comments": 0, "shares": 0, "saves": 0}
    for p, c, m in rows:
        met = None
        if m:
            met = {k: getattr(m, k) for k in tot}
            met["fetched_at"] = S.iso(m.fetched_at)
            met["engagement"] = round((m.likes + m.comments + m.shares + m.saves) / m.views * 100, 2) if m.views else None
            for k in tot:
                tot[k] += getattr(m, k)
        posts.append({**S.post(p, c), "metrics": met})
    published = [x for x in posts if x["status"] == "published"]
    measured = [x for x in published if x["metrics"]]
    inter = tot["likes"] + tot["comments"] + tot["shares"] + tot["saves"]
    return {
        "account": {"id": acc.id, "name": acc.display_name, "status": acc.status},
        "profile": profile, "insights": insights, "days": days, "errors": errors,
        "totals": {**tot, "published": len(published), "measured": len(measured),
                   "scheduled": len([x for x in posts if x["status"] in ("scheduled", "awaiting_approval")]),
                   "engagement": round(inter / tot["views"] * 100, 2) if tot["views"] else None},
        "posts": posts,
    }
