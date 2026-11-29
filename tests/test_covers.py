"""Capas enviadas junto com os vídeos."""
import shutil
from pathlib import Path

from PIL import Image

from backend.database.db import session_scope
from backend.models.models import Profile, Video
from backend.services import importer
from backend.video_engine import ffmpeg, render


def test_stem_matching():
    assert importer.stem_key("Video 1.mp4") == importer.stem_key("video 1_capa.JPG")
    assert importer.stem_key("ep2.mov") == importer.stem_key("capa_ep2.png")
    assert importer.stem_key("ep2.mov") != importer.stem_key("ep3.jpg")


def test_folder_import_pairs_cover_and_render_uses_it(sample_video, tmp_path):
    folder = tmp_path / "lote"
    folder.mkdir()
    shutil.copy(sample_video, folder / "cena_peter.mp4")
    Image.new("RGB", (1080, 1920), (255, 0, 0)).save(folder / "cena_peter_capa.jpg")
    with session_scope() as db:
        p = Profile(name="Capas")
        db.add(p)
        db.flush()
        pid = p.id
    res = importer.import_folder(pid, str(folder))
    assert res[0]["status"] == "imported" and res[0]["cover"] is True
    with session_scope() as db:
        v = db.get(Video, res[0]["video_id"])
        cover, meta = v.cover_path, {"width": v.width, "height": v.height, "has_audio": v.has_audio, "cover": v.cover_path}
    assert Path(cover).exists()
    out = tmp_path / "out.mp4"
    render.render_clip(str(sample_video), 0, 3, meta, {"layout": "post", "quality": "480"}, "Teste", None, [], out)
    frame = tmp_path / "f0.png"
    ffmpeg.run([ffmpeg.config.FFMPEG, "-y", "-v", "error", "-i", str(out), "-frames:v", "1", str(frame)])
    r, g, b = Image.open(frame).convert("RGB").resize((1, 1)).getpixel((0, 0))
    assert r > 200 and g < 60 and b < 60  # 1º quadro = capa vermelha
    later = tmp_path / "f1.png"
    ffmpeg.run([ffmpeg.config.FFMPEG, "-y", "-v", "error", "-ss", "1", "-i", str(out), "-frames:v", "1", str(later)])
    r2, g2, b2 = Image.open(later).convert("RGB").resize((1, 1)).getpixel((0, 0))
    assert not (r2 > 200 and g2 < 60)  # depois volta ao vídeo normal


def test_batches_and_visual_duplicates(sample_video, tmp_path):
    import subprocess

    from backend.core import config

    with session_scope() as db:
        p = Profile(name="Lotes")
        db.add(p)
        db.flush()
        pid = p.id
    a = importer.register(pid, Path(sample_video), "original.mp4", move=False, batch="Lote A")
    assert a["status"] == "imported"
    # mesmo vídeo recomprimido com outro nome (hash diferente)
    re = tmp_path / "baixado_de_novo.mp4"
    subprocess.run([config.FFMPEG, "-y", "-v", "error", "-i", str(sample_video), "-c:v", "libx264", "-crf", "32",
                    "-preset", "ultrafast", "-c:a", "copy", str(re)], check=True)
    b = importer.register(pid, re, "baixado_de_novo.mp4", move=False, batch="Lote B")
    assert b["status"] == "duplicate" and b.get("reason") == "parecido" and b["video_id"] == a["video_id"]
    # vídeo diferente entra normalmente, no lote novo
    other = tmp_path / "outro.mp4"
    subprocess.run([config.FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", "mandelbrot=size=640x360:rate=30",
                    "-t", "40", "-c:v", "libx264", "-preset", "ultrafast", str(other)], check=True)
    c = importer.register(pid, other, "outro.mp4", move=False, batch="Lote B")
    assert c["status"] == "imported"
    with session_scope() as db:
        assert db.get(Video, a["video_id"]).batch == "Lote A"
        assert db.get(Video, c["video_id"]).batch == "Lote B"


def test_autopilot_ignores_used_and_repeated(sample_video, tmp_path):
    import subprocess

    from backend.core import config
    from backend.models.models import Clip

    with session_scope() as db:
        p = Profile(name="Auto", mode="auto")
        db.add(p)
        db.flush()
        pid = p.id
    a = importer.register(pid, Path(sample_video), "usado.mp4", move=False)
    with session_scope() as db:
        db.add(Clip(video_id=a["video_id"], profile_id=pid, start=0, end=10, status="rendered", output_path="/x"))
    # o mesmo vídeo entra por outro caminho (import antigo sem impressão visual)
    re = tmp_path / "repetido.mp4"
    subprocess.run([config.FFMPEG, "-y", "-v", "error", "-i", str(sample_video), "-c:v", "libx264", "-crf", "33",
                    "-preset", "ultrafast", "-c:a", "copy", str(re)], check=True)
    with session_scope() as db:
        meta = ffmpeg.probe(re)
        v = Video(profile_id=pid, filename="repetido.mp4", path=str(re), sha256="zz", duration=meta["duration"],
                  width=640, height=360)
        db.add(v)
        db.flush()
        rid = v.id
        db.add(Clip(video_id=rid, profile_id=pid, start=0, end=10, status="suggested"))
    found = importer.check_repeats(pid)
    assert [f["video_id"] for f in found] == [rid] and found[0]["igual_a"] == a["video_id"]
    with session_scope() as db:
        v = db.get(Video, rid)
        assert v.status == "duplicate" and not v.clips


def test_bulk_approve_content():
    from fastapi.testclient import TestClient

    from backend.main import app
    from backend.models.models import Clip, ClipContent, Post
    from backend.core import config
    with session_scope() as db:
        p = Profile(name="Aprova", networks=["instagram", "facebook"])
        db.add(p); db.flush()
        v = Video(profile_id=p.id, filename="a.mp4", path="/a", sha256="ap1", duration=30, width=1, height=1)
        db.add(v); db.flush()
        c = Clip(video_id=v.id, profile_id=p.id, start=0, end=10, status="rendered", headline="Oi")
        db.add(c); db.flush()
        db.add(ClipContent(clip_id=c.id, platform="instagram", description="x"))
        from datetime import datetime
        db.add(Post(clip_id=c.id, profile_id=p.id, platform="instagram", scheduled_at=datetime.utcnow(), status="awaiting_approval", dedupe_key="t-ap1"))
        cid = c.id
    cl = TestClient(app, base_url="http://localhost")
    tok = config.ACCESS_TOKEN
    r = cl.post("/api/content/approve-many", json={"clip_ids": [cid]}, headers={"X-DME-Token": tok})
    assert r.status_code == 200, r.text
    with session_scope() as db:
        rows = db.query(ClipContent).filter_by(clip_id=cid).all()
        assert {x.platform for x in rows} == {"instagram", "facebook"} and all(x.approved for x in rows)
        assert db.query(Post).filter_by(clip_id=cid).first().status == "scheduled"


def test_meta_upload_failure_restarts_session(monkeypatch, tmp_path):
    import httpx

    from backend.integrations import meta
    from backend.integrations.base import IntegrationError

    vid = tmp_path / "v.mp4"
    vid.write_bytes(b"0" * 100)
    calls = []

    def fake_post(url, **kw):
        calls.append(url)
        if url.endswith("/video_reels") and kw.get("data", {}).get("upload_phase") == "start":
            return httpx.Response(200, json={"video_id": "V1"}, request=httpx.Request("POST", url))
        if "rupload" in url:
            return httpx.Response(200, json={"success": True}, request=httpx.Request("POST", url))
        return httpx.Response(400, json={"error": {"code": 6000, "error_subcode": 1363130}}, request=httpx.Request("POST", url))

    monkeypatch.setattr(meta.httpx, "post", fake_post)
    fb = [c for c in meta.__dict__.values() if isinstance(c, type) and c.__name__.lower().startswith("facebook")][0]()
    state = {}
    try:
        fb.publish({}, {"page_id": "P", "page_token": "T"}, vid, "oi", "", state)
        raise AssertionError("devia falhar")
    except IntegrationError as e:
        assert e.retryable and state == {}  # próxima tentativa recomeça o upload
