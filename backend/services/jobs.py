"""Fila de processamento (análise e renderização) com workers em threads."""
from __future__ import annotations

import threading
import time
import traceback
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.exc import OperationalError

from backend.core import config
from backend.core.logs import get_logger, jarvis
from backend.database.db import session_scope
from backend.models.models import Clip, Job, Profile, Template, Video
from backend.services import settings

log = get_logger("jobs")
_render_pool = ThreadPoolExecutor(max_workers=config.WORKERS, thread_name_prefix="render")
_analyze_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="analyze")
_cancel: set[int] = set()
_paused = threading.Event()
_done_times: deque[float] = deque(maxlen=500)


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def speed_per_min(window: float = 300) -> float:
    t = time.time()
    recent = [x for x in _done_times if t - x <= window]
    if not recent:
        return 0.0
    span = max(60.0, t - min(recent))
    return round(len(recent) / (span / 60), 2)


def pause(flag: bool) -> None:
    (_paused.set if flag else _paused.clear)()


def is_paused() -> bool:
    return _paused.is_set()


def _wait_if_paused(job_id: int) -> bool:
    while _paused.is_set():
        if job_id in _cancel:
            return False
        time.sleep(1)
    return job_id not in _cancel


def _update(job_id: int, **kw) -> None:
    for attempt in range(5):
        try:
            with session_scope() as db:
                j = db.get(Job, job_id)
                if j:
                    for k, v in kw.items():
                        setattr(j, k, v)
            return
        except OperationalError as e:
            if "locked" not in str(e) or attempt == 4:
                raise
            time.sleep(0.5 * (attempt + 1))


def cancel(job_id: int) -> None:
    _cancel.add(job_id)
    with session_scope() as db:
        j = db.get(Job, job_id)
        if not j:
            return
        was_waiting = j.status == "queued"
        j.status, j.finished_at = "cancelled", now()
        if was_waiting:  # ainda não começou: o worker vai pular; devolve o item ao estado anterior
            if j.kind == "render":
                c = db.get(Clip, j.ref_id)
                if c and c.status in ("queued", "rendering"):
                    c.status, c.progress = "approved", 0
            elif j.kind == "analyze":
                v = db.get(Video, j.ref_id)
                if v and v.status in ("queued", "analyzing"):
                    v.status = "imported"


# ----------------------------------------------------------------- análise
def enqueue_analyze(video_id: int, auto_clips: bool = True) -> int:
    with session_scope() as db:
        v = db.get(Video, video_id)
        v.status = "queued"
        j = Job(kind="analyze", ref_id=video_id, profile_id=v.profile_id, message="Na fila")
        db.add(j)
        db.flush()
        jid = j.id
    _analyze_pool.submit(_run_analyze, jid, video_id, auto_clips)
    return jid


def _run_analyze(job_id: int, video_id: int, auto_clips: bool) -> None:
    from backend.ai_engine import formats, highlights
    from backend.video_engine import analyze

    if not _wait_if_paused(job_id):
        return
    try:
        with session_scope() as db:
            v = db.get(Video, video_id)
            prof = db.get(Profile, v.profile_id)
            path, dur, name = v.path, v.duration, v.filename
            targets = list(prof.clip_durations or [30, 60])
            niche, lang = prof.niche, prof.language
            v.status = "analyzing"
        _update(job_id, status="running", started_at=now(), message="Analisando")
        jarvis(f"Analisando {name}", source="J.A.R.V.I.S.")

        def step(msg, frac):
            _update(job_id, progress=round(frac, 3), message=msg)

        result = analyze.analyze(path, dur, transcribe=bool(settings.get("whisper_enabled")), on_step=step)
        from backend.services.importer import repeat_of_used

        with session_scope() as db:
            already_used = db.query(Clip).filter(Clip.video_id == video_id, Clip.status == "rendered").first() is not None
        repeat = None if already_used else repeat_of_used(video_id)
        if already_used or repeat:
            auto_clips = False
        clips = highlights.suggest(result, dur, targets, niche, lang) if auto_clips else []
        if clips:  # v2.4.5: formatos "O que acontece depois?" e "cena x vida real"
            with session_scope() as db:
                v0 = db.get(Video, video_id)
                n_prev = db.query(Clip).filter(Clip.profile_id == v0.profile_id).count()
            clips = formats.apply(clips, result, niche, lang, start_index=n_prev)
        with session_scope() as db:
            v = db.get(Video, video_id)
            v.analysis = result
            v.status = "duplicate" if repeat else "analyzed"
            v.error = f"Mesmo conteúdo do vídeo #{repeat} (já usado)" if repeat else None
            if repeat:
                jarvis(f"{name}: igual ao vídeo #{repeat}, que já virou Reel — não será editado de novo", "warn", "J.A.R.V.I.S.")
            if auto_clips:
                for c in v.clips:
                    if c.status == "suggested":
                        db.delete(c)
                made: list[Clip] = []
                for c in clips:
                    reason = c.get("reason", "")
                    if c.get("answer_of") is not None:  # a resposta aponta para a Parte 1
                        reason = formats.tag("resposta", made[c["answer_of"]].id) + formats.strip(reason)
                    row = Clip(video_id=v.id, profile_id=v.profile_id, start=c["start"], end=c["end"],
                               score=c.get("score", 0), reason=reason, headline=c.get("headline", ""),
                               template_id=db.get(Profile, v.profile_id).default_template_id)
                    db.add(row)
                    db.flush()
                    made.append(row)
        _update(job_id, status="done", progress=1, finished_at=now(), message=f"{len(clips)} cortes sugeridos")
        tr = "com transcrição" if result.get("transcript") else "sem transcrição"
        jarvis(f"{name}: {len(result['scenes'])} cenas, {len(clips)} cortes sugeridos ({tr})", source="J.A.R.V.I.S.")
    except Exception as e:
        log.error("Análise falhou: %s", traceback.format_exc())
        with session_scope() as db:
            v = db.get(Video, video_id)
            if v:
                v.status, v.error = "error", str(e)[:800]
        _update(job_id, status="error", finished_at=now(), message=str(e)[:500])
        jarvis(f"Falha ao analisar vídeo {video_id}: {e}", "error")


# ----------------------------------------------------------------- render
def enqueue_render(clip_id: int) -> int:
    with session_scope() as db:
        c = db.get(Clip, clip_id)
        c.status, c.progress, c.error = "queued", 0, None
        j = Job(kind="render", ref_id=clip_id, profile_id=c.profile_id, message="Na fila")
        db.add(j)
        db.flush()
        jid = j.id
    _render_pool.submit(_run_render, jid, clip_id)
    return jid


def pick_cover(video, params: dict) -> str | None:
    """Capa do corte. Modo "padrao" (padrão desde a v2.4.10): a capa padrão do template vale para TODOS os
    cortes, mesmo que o vídeo original tenha capa própria. Modo "video": a capa do vídeo tem prioridade."""
    default = params.get("default_cover") or None
    own = getattr(video, "cover_path", None) if video is not None else None
    if params.get("cover_mode", "padrao") == "padrao" and default and Path(default).exists():
        return default
    return own or default


def clip_params(db, clip: Clip) -> dict:
    """Parâmetros finais = template (ou padrão do perfil) + identidade do perfil + ajustes do corte."""
    prof = db.get(Profile, clip.profile_id)
    tpl = db.get(Template, clip.template_id or prof.default_template_id or 0) if (clip.template_id or prof.default_template_id) else None
    params = dict(tpl.params) if tpl else {}
    params.setdefault("layout", tpl.layout if tpl else "post")
    if tpl:
        params["layout"] = tpl.layout
    params.setdefault("display_name", prof.name)
    params.setdefault("handle", prof.username)
    if not params.get("display_name"):
        params["display_name"] = prof.name
    if not params.get("handle"):
        params["handle"] = prof.username
    params.setdefault("quality", settings.get("default_quality") or "1080")
    for k, v in (clip.overrides or {}).items():
        if isinstance(v, dict) and isinstance(params.get(k), dict):
            params[k] = {**params[k], **v}
        else:
            params[k] = v
    return params


def _run_render(job_id: int, clip_id: int) -> None:
    from backend.video_engine import ffmpeg, render, subtitles

    if not _wait_if_paused(job_id):
        return
    try:
        with session_scope() as db:
            c = db.get(Clip, clip_id)
            v = db.get(Video, c.video_id)
            prof = db.get(Profile, c.profile_id)
            params = clip_params(db, c)
            words = subtitles.words_from_transcript((v.analysis or {}).get("transcript"))
            meta = {"width": v.width, "height": v.height, "has_audio": v.has_audio,
                    "cover": pick_cover(v, params)}
            src, start, end, headline = v.path, c.start, c.end, c.headline
            logo = prof.logo_path
            slug = f"perfil_{prof.id}"
            c.status = "rendering"
        out = config.PROCESSED / slug / f"clip_{clip_id}_{int(time.time())}.mp4"
        _update(job_id, status="running", started_at=now(), message="Renderizando")
        last = [0.0]

        def prog(f):
            if f - last[0] >= 0.04 or f >= 1:
                last[0] = f
                try:  # progresso é só visual: banco ocupado não pode derrubar o render
                    _update(job_id, progress=round(f, 3))
                    with session_scope() as db2:
                        cc = db2.get(Clip, clip_id)
                        if cc:
                            cc.progress = round(f, 3)
                except OperationalError:
                    log.warning("Progresso do corte #%s não gravado (banco ocupado)", clip_id)

        render.render_clip(src, start, end, meta, params, headline, logo, words, out, prog,
                           cancel=lambda: job_id in _cancel)
        thumb = config.THUMBS / f"clip_{clip_id}.jpg"
        ffmpeg.thumbnail(out, thumb, at=0.03 if meta.get("cover") else min(1.0, (end - start) / 2), width=360)
        h = ffmpeg.sha256_file(out)
        with session_scope() as db:
            c = db.get(Clip, clip_id)
            if c.output_path and c.output_path != str(out):
                from backend.models.models import Post

                busy = db.query(Post).filter(Post.clip_id == clip_id, Post.status == "publishing").first()
                if not busy:
                    Path(c.output_path).unlink(missing_ok=True)
            c.output_path, c.output_hash, c.thumb = str(out), h, str(thumb)
            c.status, c.progress, c.rendered_at = "rendered", 1, now()
        _done_times.append(time.time())
        _update(job_id, status="done", progress=1, finished_at=now(), message="Concluído")
        jarvis(f"Corte #{clip_id} renderizado ({end - start:.0f}s)", source="RENDER")
    except Exception as e:
        cancelled = job_id in _cancel
        log.error("Render falhou: %s", traceback.format_exc())
        with session_scope() as db:
            c = db.get(Clip, clip_id)
            if c:
                c.status, c.error = ("approved" if cancelled else "error"), (None if cancelled else str(e)[-800:])
        _update(job_id, status="cancelled" if cancelled else "error", finished_at=now(), message=str(e)[-500:])
        if not cancelled:
            jarvis(f"Falha ao renderizar corte #{clip_id}: {str(e)[-200:]}", "error", "RENDER")


def resume_interrupted() -> None:
    """Na inicialização, devolve à fila o que ficou pela metade."""
    with session_scope() as db:
        for j in db.query(Job).filter(Job.status.in_(["queued", "running"])).all():
            j.status, j.message = "error", "Interrompido (aplicativo foi fechado)"
        for c in db.query(Clip).filter(Clip.status.in_(["queued", "rendering"])).all():
            c.status = "approved"
        for v in db.query(Video).filter(Video.status.in_(["queued", "analyzing"])).all():
            v.status = "imported"
        from backend.models.models import Post

        for p in db.query(Post).filter(Post.status == "publishing").all():
            p.status, p.next_attempt_at = "scheduled", None  # o envio foi interrompido: tenta de novo
