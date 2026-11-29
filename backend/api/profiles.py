from __future__ import annotations

import shutil

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.api import serializers as S
from backend.core import config
from backend.database.db import get_db
from backend.models.models import DEFAULT_PIPELINE, Clip, Post, Profile, Template, Video
from backend.video_engine.templates import DEFAULT_PARAMS

router = APIRouter(prefix="/api/profiles", tags=["perfis"])


class ProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    username: str = ""
    niche: str = ""
    category: str = ""
    color_primary: str = "#39FF14"
    color_bg: str = "#FFFFFF"
    posts_per_day: int = Field(3, ge=1, le=50)
    preferred_hours: list[int] = [12, 18, 21]
    networks: list[str] = []
    strategy: str = ""
    language: str = "pt-BR"
    mode: str = Field("semi", pattern="^(manual|semi|auto)$")
    pipeline: dict = dict(DEFAULT_PIPELINE)
    clip_durations: list[int] = [30, 60]
    default_template_id: int | None = None
    active: bool = True


def _stats(db: Session, pid: int) -> dict:
    return {
        "videos": db.query(func.count(Video.id)).filter(Video.profile_id == pid).scalar(),
        "clips": db.query(func.count(Clip.id)).filter(Clip.profile_id == pid, Clip.status == "rendered").scalar(),
        "scheduled": db.query(func.count(Post.id)).filter(Post.profile_id == pid,
                                                          Post.status.in_(["scheduled", "awaiting_approval"])).scalar(),
        "published": db.query(func.count(Post.id)).filter(Post.profile_id == pid,
                                                          Post.status.in_(["published", "assisted"])).scalar(),
    }


@router.get("")
def list_profiles(db: Session = Depends(get_db)):
    return [S.profile(p, _stats(db, p.id)) for p in db.query(Profile).order_by(Profile.id).all()]


@router.post("")
def create_profile(data: ProfileIn, db: Session = Depends(get_db)):
    p = Profile(**data.model_dump())
    db.add(p)
    db.flush()
    tpl = Template(profile_id=p.id, name=f"Post — {p.name}", layout="post",
                   params={**DEFAULT_PARAMS, "display_name": p.name, "handle": p.username, "bg_color": p.color_bg,
                           "text_color": "#0F1419" if p.color_bg.upper() in ("#FFFFFF", "#FFF") else "#FFFFFF"})
    db.add(tpl)
    db.flush()
    p.default_template_id = tpl.id
    db.commit()
    return S.profile(p, _stats(db, p.id))


@router.put("/{pid}")
def update_profile(pid: int, data: ProfileIn, db: Session = Depends(get_db)):
    p = db.get(Profile, pid)
    if not p:
        raise HTTPException(404, "Perfil não encontrado")
    for k, v in data.model_dump().items():
        setattr(p, k, v)
    db.commit()
    return S.profile(p, _stats(db, p.id))


@router.delete("/{pid}")
def delete_profile(pid: int, db: Session = Depends(get_db)):
    p = db.get(Profile, pid)
    if not p:
        raise HTTPException(404)
    db.delete(p)
    db.commit()
    for d in (config.IMPORTS / f"perfil_{pid}", config.PROCESSED / f"perfil_{pid}"):
        shutil.rmtree(d, ignore_errors=True)
    return {"ok": True}


@router.post("/{pid}/logo")
def upload_logo(pid: int, file: UploadFile = File(...), db: Session = Depends(get_db)):
    p = db.get(Profile, pid)
    if not p:
        raise HTTPException(404)
    from PIL import Image

    dest = config.LOGOS / f"logo_{pid}.png"
    try:
        Image.open(file.file).convert("RGBA").save(dest)
    except Exception:
        raise HTTPException(400, "Imagem inválida")
    p.logo_path = str(dest)
    db.commit()
    return S.profile(p)
