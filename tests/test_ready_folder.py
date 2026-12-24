"""Pasta de vídeos prontos e remoção das chaves próprias."""
import os
import subprocess

from backend.api import integrations as api
from backend.core import config
from backend.database.db import session_scope
from backend.integrations import base
from backend.models.models import Account, Clip, ClipContent, Post, Profile
from backend.services import ready, settings


def _video(path):
    subprocess.run([config.FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=360x640:d=4:r=30",
                    "-pix_fmt", "yuv420p", str(path)], check=True)
    os.utime(path, (1, 1))  # terminou de copiar faz tempo


def test_video_pronto_vira_post_aguardando_confirmacao(tmp_path):
    with session_scope() as db:
        p = Profile(name="Prontos", networks=["tiktok"], mode="auto", pipeline={"publish": True})
        db.add(p); db.flush()
        a = Account(profile_id=p.id, platform="tiktok", status="connected", publish_mode="api", extra={})
        db.add(a); db.flush()
        pid, aid = p.id, a.id
    settings.set_("ready_folder", str(tmp_path))
    settings.set_("ready_account_id", aid)
    try:
        _video(tmp_path / "meu.mp4")
        (tmp_path / "meu.txt").write_text("Meu vídeo #teste #corte", encoding="utf-8")
        assert ready.tick() == 1
        assert ready.tick() == 0
        assert (tmp_path / "importados" / "meu.mp4").exists() and not (tmp_path / "meu.mp4").exists()
        with session_scope() as db:
            c = db.query(Clip).filter(Clip.profile_id == pid).one()
            post = db.query(Post).filter(Post.clip_id == c.id).one()
            txt = db.query(ClipContent).filter(ClipContent.clip_id == c.id).one()
            assert c.status == "rendered" and os.path.exists(c.output_path)
            assert post.platform == "tiktok" and post.status == "awaiting_approval" and post.state["needs_tiktok"]
            assert txt.description == "Meu vídeo" and txt.hashtags == ["teste", "corte"]
    finally:
        settings.set_("ready_folder", None)
        settings.set_("ready_account_id", None)


def test_remover_chaves_proprias_volta_ao_servidor(monkeypatch):
    monkeypatch.setattr(base, "relay_config", lambda force=False: {"tiktok": {"client_key": "PROD"}})
    api.save_app("tiktok", api.AppIn(values={"client_key": "MEU", "client_secret": "s"}))
    assert not base.uses_relay("tiktok")
    assert api.delete_app("tiktok") == {"ok": True, "relay": True}
    assert base.app_credentials("tiktok") == {"client_key": "PROD"}
