"""Central de importação: arquivos, pastas e URLs diretas autorizadas."""
from __future__ import annotations

import re
import shutil
import uuid
from pathlib import Path
from urllib.parse import urlparse

import httpx

from backend.core import config
from backend.core.logs import get_logger, jarvis
from backend.database.db import session_scope
from backend.models.models import Video
from backend.video_engine import ffmpeg

log = get_logger("import")
MAX_DOWNLOAD = 2 * 1024 ** 3


class DuplicateVideo(Exception):
    def __init__(self, video_id: int):
        super().__init__("duplicado")
        self.video_id = video_id


def _safe_name(name: str) -> str:
    name = re.sub(r"[^\w\-. ()À-ÿ]", "_", name).strip() or "video"
    return name[:120]


COVER_SUFFIXES = ("", "_capa", "-capa", " capa", "_cover", "-cover", " cover", "_thumb", "-thumb")


def stem_key(name: str) -> str:
    """Nome-base para casar vídeo e capa: 'Video 1.mp4' == 'video 1 capa.jpg'."""
    s = Path(name).stem.lower().strip()
    for suf in COVER_SUFFIXES[1:]:
        if s.endswith(suf):
            return s[: -len(suf)].strip()
    for pre in ("capa_", "capa-", "capa ", "cover_", "thumb_"):
        if s.startswith(pre):
            return s[len(pre):].strip()
    return s


def find_cover(video: Path, images: list[Path]) -> Path | None:
    key = stem_key(video.name)
    same_dir = [i for i in images if i.parent == video.parent]
    for img in same_dir + images:
        if stem_key(img.name) == key:
            return img
    vids_here = [p for p in video.parent.iterdir() if p.suffix.lower() in config.VIDEO_EXTS] if video.parent.exists() else []
    if len(vids_here) == 1 and len(same_dir) == 1:  # pasta com 1 vídeo e 1 imagem
        return same_dir[0]
    return None


def save_cover(src: Path, digest: str, move: bool = False) -> str | None:
    """Normaliza a capa para 1080x1920 (JPG) e guarda em storage/covers."""
    try:
        from PIL import Image, ImageOps

        dest = config.COVERS / f"cover_{digest[:16]}.jpg"
        img = Image.open(src).convert("RGB")
        if abs(img.width / img.height - 9 / 16) > 0.02:
            img = ImageOps.fit(img, (1080, 1920))
        else:
            img = img.resize((1080, 1920))
        img.save(dest, quality=92)
        if move:
            src.unlink(missing_ok=True)
        return str(dest)
    except Exception as e:
        log.warning("Capa inválida %s: %s", src, e)
        return None


def attach_cover(video_id: int, cover: Path, move: bool = False) -> bool:
    with session_scope() as db:
        v = db.get(Video, video_id)
        if not v:
            return False
        path = save_cover(cover, v.sha256, move)
        if not path:
            return False
        v.cover_path = path
        thumb = config.THUMBS / f"video_{v.sha256[:16]}.jpg"
        try:
            from PIL import Image

            im = Image.open(path)
            im.thumbnail((360, 640))
            im.save(thumb, quality=85)
            v.thumb = str(thumb)
        except Exception:
            pass
    return True


def new_batch_name(label: str = "") -> str:
    from datetime import datetime
    from zoneinfo import ZoneInfo

    now = datetime.now(ZoneInfo(config.TIMEZONE)).strftime("%d/%m %H:%M")
    return f"Lote {now}" + (f" · {label}" if label else "")


def find_similar(profile_id: int, duration: float, fp: str | None, exclude_id: int | None = None) -> int | None:
    """Procura um vídeo já importado com a mesma duração (±1 s) e imagem parecida."""
    if not fp:
        return None
    with session_scope() as db:
        cands = db.query(Video).filter(Video.profile_id == profile_id, Video.duration.between(duration - 1, duration + 1)).all()
        for c in cands:
            if c.id == exclude_id:
                continue
            if not c.fingerprint and Path(c.path).exists():  # vídeos antigos: calcula na hora e guarda
                try:
                    c.fingerprint = ffmpeg.fingerprint(c.path, c.duration)
                except Exception:
                    continue
            if ffmpeg.similar(fp, c.fingerprint):
                return c.id
    return None


def repeat_of_used(video_id: int) -> int | None:
    """Se o vídeo é o mesmo conteúdo de outro que já virou Reel, devolve o id desse outro."""
    from backend.models.models import Clip

    with session_scope() as db:
        v = db.get(Video, video_id)
        if not v:
            return None
        if not v.fingerprint and Path(v.path).exists():
            try:
                v.fingerprint = ffmpeg.fingerprint(v.path, v.duration)
            except Exception:
                return None
        fp, dur, pid = v.fingerprint, v.duration, v.profile_id
        used = {vid for (vid,) in db.query(Clip.video_id).filter(Clip.profile_id == pid, Clip.status == "rendered")}
    other = find_similar(pid, dur, fp, exclude_id=video_id)
    return other if other in used else None


def check_repeats(profile_id: int) -> list[dict]:
    """Varre vídeos ainda não usados e marca os que repetem conteúdo já publicado (apaga só cortes não renderizados)."""
    from backend.models.models import Clip

    with session_scope() as db:
        used = {vid for (vid,) in db.query(Clip.video_id).filter(Clip.profile_id == profile_id, Clip.status == "rendered")}
        cands = [v.id for v in db.query(Video).filter(Video.profile_id == profile_id) if v.id not in used]
    found = []
    for vid in cands:
        other = repeat_of_used(vid)
        if other:
            with session_scope() as db:
                v = db.get(Video, vid)
                removed = 0
                for c in list(v.clips):
                    if c.status != "rendered":
                        db.delete(c)
                        removed += 1
                v.status, v.error = "duplicate", f"Mesmo conteúdo do vídeo #{other} (já usado)"
                found.append({"video_id": vid, "igual_a": other, "filename": v.filename, "cortes_removidos": removed})
    if found:
        jarvis(f"{len(found)} vídeo(s) repetidos de conteúdo já publicado foram separados", "warn", "IMPORT")
    return found


def register(profile_id: int, file_path: Path, original_name: str, source_url: str | None = None,
             move: bool = True, cover: Path | None = None, move_cover: bool = False, batch: str | None = None) -> dict:
    """Registra um arquivo já salvo localmente: hash, duplicidade, metadados, miniatura e capa."""
    digest = ffmpeg.sha256_file(file_path)
    with session_scope() as db:
        dup = db.query(Video).filter(Video.profile_id == profile_id, Video.sha256 == digest).first()
        if dup:
            if move:
                file_path.unlink(missing_ok=True)
            dup_id, had_cover = dup.id, bool(dup.cover_path)
        else:
            dup_id = None
    if dup_id:
        if cover and not had_cover:
            attach_cover(dup_id, cover, move_cover)
            return {"status": "duplicate", "video_id": dup_id, "filename": original_name, "cover": "adicionada"}
        return {"status": "duplicate", "video_id": dup_id, "filename": original_name}
    try:
        meta = ffmpeg.probe(file_path)
    except Exception as e:
        if move:
            file_path.unlink(missing_ok=True)
        return {"status": "error", "filename": original_name, "error": f"Arquivo inválido: {str(e)[:200]}"}
    try:
        fp = ffmpeg.fingerprint(file_path, meta["duration"])
    except Exception:
        fp = None
    sim = find_similar(profile_id, meta["duration"], fp)
    if sim:  # mesmo vídeo com outro nome / baixado de novo
        if move:
            file_path.unlink(missing_ok=True)
        jarvis(f"Ignorado (repetido do vídeo #{sim}): {original_name}", "warn", "IMPORT")
        return {"status": "duplicate", "video_id": sim, "filename": original_name, "reason": "parecido"}
    dest_dir = config.IMPORTS / f"perfil_{profile_id}"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{digest[:10]}_{_safe_name(original_name)}"
    if file_path.resolve() != dest.resolve():
        (shutil.move if move else shutil.copy2)(str(file_path), dest)
    thumb = config.THUMBS / f"video_{digest[:16]}.jpg"
    try:
        ffmpeg.thumbnail(dest, thumb, at=min(1.0, meta["duration"] / 3))
    except Exception:
        thumb = None
    with session_scope() as db:
        v = Video(profile_id=profile_id, filename=original_name, path=str(dest), sha256=digest, size=dest.stat().st_size,
                  duration=meta["duration"], width=meta["width"], height=meta["height"], fps=meta["fps"],
                  has_audio=meta["has_audio"], thumb=str(thumb) if thumb else None, source_url=source_url,
                  batch=batch or new_batch_name(), fingerprint=fp)
        db.add(v)
        db.flush()
        vid = v.id
    has_cover = bool(cover and attach_cover(vid, cover, move_cover))
    jarvis(f"Importado: {original_name} ({meta['width']}x{meta['height']}, {meta['duration']:.0f}s)"
           + (" + capa" if has_cover else ""), source="IMPORT")
    return {"status": "imported", "video_id": vid, "filename": original_name, "cover": has_cover}


def import_folder(profile_id: int, folder: str, recursive: bool = True) -> list[dict]:
    root = Path(folder).expanduser()
    if not root.is_dir():
        raise ValueError(f"Pasta não encontrada: {folder}")
    allf = list(root.rglob("*") if recursive else root.iterdir())
    files = [p for p in allf if p.suffix.lower() in config.VIDEO_EXTS]
    images = [p for p in allf if p.suffix.lower() in config.IMAGE_EXTS]
    batch = new_batch_name(root.name)
    return [register(profile_id, p, p.name, move=False, cover=find_cover(p, images), batch=batch) for p in sorted(files)]


def download_url(profile_id: int, url: str) -> dict:
    """Baixa um arquivo de vídeo de URL DIRETA (http/https) — p.ex. seu Drive/CDN ou bancos de vídeo livres.

    Não contorna login, DRM ou proteções: páginas HTML, streams protegidos e blob: são recusados.
    """
    u = urlparse(url)
    if u.scheme not in ("http", "https"):
        raise ValueError("Apenas URLs http(s) diretas são aceitas")
    tmp = config.TEMP / f"dl_{uuid.uuid4().hex}"
    name = _safe_name(Path(u.path).name or "video.mp4")
    with httpx.stream("GET", url, follow_redirects=True, timeout=60,
                      headers={"User-Agent": "DarkMediaEngine/1.0"}) as r:
        r.raise_for_status()
        ctype = r.headers.get("content-type", "")
        if "text/html" in ctype or "mpegurl" in ctype or "dash+xml" in ctype:
            raise ValueError("O link não é um arquivo de vídeo direto (página ou stream protegido).")
        total = 0
        with open(tmp, "wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                total += len(chunk)
                if total > MAX_DOWNLOAD:
                    raise ValueError("Arquivo maior que 2 GB")
                f.write(chunk)
    if not Path(name).suffix:
        name += ".mp4"
    return register(profile_id, tmp, name, source_url=url)
