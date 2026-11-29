"""Biblioteca (importação de vídeos), cortes, templates e renderização."""
from __future__ import annotations

import shutil
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.api import serializers as S
from backend.core import config
from backend.database.db import get_db
from backend.models.models import Clip, Job, Profile, Template, Video
from backend.services import importer, jobs
from backend.video_engine import ffmpeg, templates

router = APIRouter(prefix="/api", tags=["biblioteca"])


# ------------------------------------------------------------------ vídeos
@router.get("/videos")
def list_videos(profile_id: int | None = None, db: Session = Depends(get_db)):
    q = db.query(Video)
    if profile_id:
        q = q.filter(Video.profile_id == profile_id)
    return [S.video(v) for v in q.order_by(Video.id.desc()).limit(1000).all()]


@router.post("/videos/upload")
def upload_videos(profile_id: int = Form(...), analyze: bool = Form(False), batch: str = Form(""),
                  files: list[UploadFile] = File(...),
                  db: Session = Depends(get_db)):
    if not db.get(Profile, profile_id):
        raise HTTPException(404, "Perfil não encontrado")
    results = []
    # capas enviadas junto: imagem com o mesmo nome do vídeo (video1.mp4 + video1.jpg / video1_capa.png)
    covers: dict[str, Path] = {}
    for f in files:
        if Path(f.filename or "").suffix.lower() in config.IMAGE_EXTS:
            tmp = config.TEMP / f"cv_{uuid.uuid4().hex}{Path(f.filename).suffix}"
            with open(tmp, "wb") as out:
                shutil.copyfileobj(f.file, out, 1 << 20)
            covers[importer.stem_key(f.filename)] = tmp
    videos = [f for f in files if Path(f.filename or "").suffix.lower() in config.VIDEO_EXTS]
    if len(videos) == 1 and len(covers) == 1 and importer.stem_key(videos[0].filename) not in covers:
        covers = {importer.stem_key(videos[0].filename): next(iter(covers.values()))}
    for f in files:
        ext = Path(f.filename or "").suffix.lower()
        if ext in config.IMAGE_EXTS:
            continue
        if ext not in config.VIDEO_EXTS:
            results.append({"status": "error", "filename": f.filename, "error": "Formato não suportado"})
            continue
        tmp = config.TEMP / f"up_{uuid.uuid4().hex}{Path(f.filename).suffix}"
        with open(tmp, "wb") as out:
            shutil.copyfileobj(f.file, out, 1 << 20)
        r = importer.register(profile_id, tmp, f.filename or tmp.name,
                              cover=covers.pop(importer.stem_key(f.filename or ""), None), move_cover=True,
                              batch=batch or None)
        if analyze and r["status"] == "imported":
            jobs.enqueue_analyze(r["video_id"])
        results.append(r)
    for leftover in covers.values():  # capas sem vídeo correspondente
        leftover.unlink(missing_ok=True)
        results.append({"status": "error", "filename": leftover.name, "error": "Capa sem vídeo com o mesmo nome"})
    return results


@router.post("/videos/{vid}/cover")
def upload_cover(vid: int, file: UploadFile = File(...)):
    """Troca/adiciona a capa de um vídeo já importado."""
    if Path(file.filename or "").suffix.lower() not in config.IMAGE_EXTS:
        raise HTTPException(400, "Use JPG, PNG ou WEBP")
    tmp = config.TEMP / f"cv_{uuid.uuid4().hex}{Path(file.filename).suffix}"
    with open(tmp, "wb") as out:
        shutil.copyfileobj(file.file, out)
    if not importer.attach_cover(vid, tmp, move=True):
        raise HTTPException(400, "Imagem inválida")
    return {"ok": True}


class FolderIn(BaseModel):
    profile_id: int
    folder: str
    recursive: bool = True
    analyze: bool = False


@router.post("/videos/import-folder")
def import_folder(data: FolderIn):
    try:
        res = importer.import_folder(data.profile_id, data.folder, data.recursive)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if data.analyze:
        for r in res:
            if r["status"] == "imported":
                jobs.enqueue_analyze(r["video_id"])
    return res


class UrlIn(BaseModel):
    profile_id: int
    url: str
    analyze: bool = False


@router.post("/videos/import-url")
def import_url(data: UrlIn):
    try:
        r = importer.download_url(data.profile_id, data.url)
    except Exception as e:
        raise HTTPException(400, f"Não foi possível importar: {e}")
    if data.analyze and r["status"] == "imported":
        jobs.enqueue_analyze(r["video_id"])
    return r


class IdsIn(BaseModel):
    ids: list[int]
    auto_clips: bool = True


class ProfIn(BaseModel):
    profile_id: int


@router.post("/videos/check-repeats")
def check_repeats(data: ProfIn):
    return importer.check_repeats(data.profile_id)


@router.post("/videos/analyze")
def analyze_videos(data: IdsIn):
    return {"jobs": [jobs.enqueue_analyze(i, data.auto_clips) for i in data.ids]}


class WholeIn(BaseModel):
    ids: list[int]
    render: bool = True


@router.post("/videos/use-whole")
def use_whole(data: WholeIn, db: Session = Depends(get_db)):
    """Modo 'em massa' (como no editor de referência): cada vídeo vira um corte inteiro, sem análise."""
    created = []
    for vid in data.ids:
        v = db.get(Video, vid)
        if not v:
            continue
        prof = db.get(Profile, v.profile_id)
        v.status = "analyzed"  # não volta para a fila do piloto automático
        c = Clip(video_id=v.id, profile_id=v.profile_id, start=0, end=v.duration, score=1, reason="Vídeo inteiro",
                 status="approved", template_id=prof.default_template_id)
        db.add(c)
        db.flush()
        created.append(c.id)
    db.commit()
    if data.render:
        for cid in created:
            jobs.enqueue_render(cid)
    return {"clips": created}


@router.delete("/videos/{vid}")
def delete_video(vid: int, db: Session = Depends(get_db)):
    v = db.get(Video, vid)
    if not v:
        raise HTTPException(404)
    paths = [v.path, v.thumb] + [c.output_path for c in v.clips] + [c.thumb for c in v.clips]
    db.delete(v)
    db.commit()
    for p in paths:
        if p:
            Path(p).unlink(missing_ok=True)
    return {"ok": True}


@router.get("/videos/{vid}/analysis")
def video_analysis(vid: int, db: Session = Depends(get_db)):
    v = db.get(Video, vid)
    if not v:
        raise HTTPException(404)
    return {"video": S.video(v), "analysis": v.analysis}


# ------------------------------------------------------------------ cortes
@router.get("/clips")
def list_clips(profile_id: int | None = None, status: str | None = None, video_id: int | None = None,
               db: Session = Depends(get_db)):
    q = db.query(Clip)
    if profile_id:
        q = q.filter(Clip.profile_id == profile_id)
    if video_id:
        q = q.filter(Clip.video_id == video_id)
    if status:
        q = q.filter(Clip.status.in_(status.split(",")))
    return [S.clip(c, with_content=True) for c in q.order_by(Clip.id.desc()).limit(1000).all()]


class ClipIn(BaseModel):
    video_id: int
    start: float
    end: float
    headline: str = ""
    template_id: int | None = None


@router.post("/clips")
def create_clip(data: ClipIn, db: Session = Depends(get_db)):
    v = db.get(Video, data.video_id)
    if not v:
        raise HTTPException(404)
    if not 0 <= data.start < data.end <= v.duration + 0.5:
        raise HTTPException(400, "Intervalo inválido")
    c = Clip(video_id=v.id, profile_id=v.profile_id, start=data.start, end=min(data.end, v.duration),
             headline=data.headline, template_id=data.template_id or db.get(Profile, v.profile_id).default_template_id,
             reason="Manual", status="approved")
    db.add(c)
    db.commit()
    return S.clip(c)


class ClipPatch(BaseModel):
    start: float | None = None
    end: float | None = None
    headline: str | None = None
    template_id: int | None = None
    overrides: dict | None = None
    status: str | None = None


@router.patch("/clips/{cid}")
def patch_clip(cid: int, data: ClipPatch, db: Session = Depends(get_db)):
    c = db.get(Clip, cid)
    if not c:
        raise HTTPException(404)
    for k, v in data.model_dump(exclude_none=True).items():
        setattr(c, k, v)
    if c.end <= c.start:
        raise HTTPException(400, "Fim deve ser maior que início")
    db.commit()
    return S.clip(c, with_content=True)


class RenderIn(BaseModel):
    ids: list[int]
    template_id: int | None = None
    overrides: dict | None = None


@router.post("/clips/render")
def render_clips(data: RenderIn, db: Session = Depends(get_db)):
    for cid in data.ids:
        c = db.get(Clip, cid)
        if c and data.template_id:
            c.template_id = data.template_id
        if c and data.overrides is not None:
            c.overrides = {**(c.overrides or {}), **data.overrides}
    db.commit()
    return {"jobs": [jobs.enqueue_render(i) for i in data.ids]}


@router.delete("/clips/{cid}")
def delete_clip(cid: int, db: Session = Depends(get_db)):
    c = db.get(Clip, cid)
    if not c:
        raise HTTPException(404)
    for p in (c.output_path, c.thumb):
        if p:
            Path(p).unlink(missing_ok=True)
    db.delete(c)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------ templates
class TemplateIn(BaseModel):
    profile_id: int | None = None
    name: str
    layout: str = "post"
    params: dict = {}


@router.get("/templates")
def list_templates(profile_id: int | None = None, db: Session = Depends(get_db)):
    q = db.query(Template)
    if profile_id:
        q = q.filter((Template.profile_id == profile_id) | (Template.profile_id.is_(None)))
    return [S.template(t) for t in q.order_by(Template.id).all()]


@router.get("/templates/defaults")
def template_defaults():
    return templates.DEFAULT_PARAMS


@router.post("/templates")
def create_template(data: TemplateIn, db: Session = Depends(get_db)):
    t = Template(profile_id=data.profile_id, name=data.name, layout=data.layout,
                 params=templates.merge({**data.params, "layout": data.layout}))
    db.add(t)
    db.commit()
    return S.template(t)


@router.put("/templates/{tid}")
def update_template(tid: int, data: TemplateIn, db: Session = Depends(get_db)):
    t = db.get(Template, tid)
    if not t:
        raise HTTPException(404)
    t.name, t.layout, t.profile_id = data.name, data.layout, data.profile_id
    t.params = templates.merge({**data.params, "layout": data.layout})
    db.commit()
    return S.template(t)


@router.delete("/templates/{tid}")
def delete_template(tid: int, db: Session = Depends(get_db)):
    t = db.get(Template, tid)
    if t:
        db.delete(t)
        db.commit()
    return {"ok": True}


@router.post("/assets/upload")
def upload_asset(kind: str = Form(...), file: UploadFile = File(...)):
    """kind = template (PNG) | music (mp3/wav/m4a) | cover (capa padrão dos Reels)."""
    ext = Path(file.filename or "").suffix.lower()
    if kind == "cover":
        if ext not in config.IMAGE_EXTS:
            raise HTTPException(400, "Use JPG, PNG ou WEBP")
        from PIL import Image, ImageOps

        dest = config.COVERS / f"padrao_{uuid.uuid4().hex[:8]}.jpg"
        try:
            img = Image.open(file.file).convert("RGB")
        except Exception:
            raise HTTPException(400, "Imagem inválida")
        (ImageOps.fit(img, (1080, 1920)) if abs(img.width / img.height - 9 / 16) > 0.02 else img.resize((1080, 1920))).save(dest, quality=92)
        return {"path": str(dest), "name": Path(file.filename).name}
    if kind == "template" and ext not in (".png", ".jpg", ".jpeg", ".webp"):
        raise HTTPException(400, "Use PNG (com área transparente) ou JPG")
    if kind == "music" and ext not in (".mp3", ".wav", ".m4a", ".aac", ".ogg"):
        raise HTTPException(400, "Formato de áudio não suportado")
    folder = config.TEMPLATES if kind == "template" else config.MUSIC
    name = f"{uuid.uuid4().hex[:8]}_{Path(file.filename).name}"
    dest = folder / name
    with open(dest, "wb") as out:
        shutil.copyfileobj(file.file, out)
    return {"path": str(dest), "name": Path(file.filename).name}


@router.get("/assets")
def list_assets(kind: str):
    folder = {"template": config.TEMPLATES, "cover": config.COVERS}.get(kind, config.MUSIC)
    if kind == "cover":
        return [{"path": str(p), "name": p.name} for p in sorted(folder.glob("padrao_*")) if p.is_file()]
    return [{"path": str(p), "name": p.name.split("_", 1)[-1]} for p in sorted(folder.glob("*")) if p.is_file()]


class PreviewIn(BaseModel):
    params: dict
    clip_id: int | None = None
    video_id: int | None = None
    profile_id: int | None = None
    headline: str | None = None


@router.post("/templates/preview")
def template_preview(data: PreviewIn, db: Session = Depends(get_db)):
    clip = db.get(Clip, data.clip_id) if data.clip_id else None
    video = db.get(Video, clip.video_id if clip else data.video_id) if (clip or data.video_id) else None
    prof = db.get(Profile, data.profile_id or (video.profile_id if video else 0) or 0) if (data.profile_id or video) else None
    params = {**data.params}
    if prof:
        params.setdefault("display_name", prof.name)
        params.setdefault("handle", prof.username)
        if not params.get("display_name"):
            params["display_name"] = prof.name
        if not params.get("handle"):
            params["handle"] = prof.username
    frame = None
    aspect = 16 / 9
    if video:
        aspect = video.width / max(1, video.height)
        frame = config.TEMP / f"pv_{video.id}_{int((clip.start if clip else 1) * 10)}.jpg"
        if not frame.exists():
            try:
                ffmpeg.thumbnail(video.path, frame, at=(clip.start + 1) if clip else min(2, video.duration / 2), width=1080)
            except Exception:
                frame = None
    headline = data.headline if data.headline is not None else (clip.headline if clip else "")
    out = config.TEMP / f"preview_{uuid.uuid4().hex[:8]}.jpg"
    templates.preview(params, aspect, headline or params.get("headline", ""), prof.logo_path if prof else None, frame, out)
    return FileResponse(out, media_type="image/jpeg", background=None)


# ------------------------------------------------------------------ jobs
@router.get("/jobs")
def list_jobs(limit: int = 100, db: Session = Depends(get_db)):
    rows = db.query(Job).order_by(Job.id.desc()).limit(limit).all()
    return [{"id": j.id, "kind": j.kind, "ref_id": j.ref_id, "profile_id": j.profile_id, "status": j.status,
             "progress": j.progress, "message": j.message, "created_at": S.iso(j.created_at),
             "finished_at": S.iso(j.finished_at)} for j in rows]


@router.post("/jobs/{jid}/cancel")
def cancel_job(jid: int):
    jobs.cancel(jid)
    return {"ok": True}


class PauseIn(BaseModel):
    paused: bool


@router.post("/jobs/pause")
def pause_jobs(data: PauseIn):
    jobs.pause(data.paused)
    return {"paused": jobs.is_paused()}
