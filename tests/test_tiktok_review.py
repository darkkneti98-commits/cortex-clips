"""TikTok Direct Post: cada post precisa da confirmação do usuário (regras de UX do TikTok)."""
import hashlib
from datetime import datetime

from backend.core.security import encrypt
from backend.database.db import session_scope
from backend.integrations import tiktok
from backend.models.models import Account, Clip, Post, Profile, Video
from backend.services import publisher

INFO = {"creator_nickname": "Criador", "creator_username": "criador", "creator_avatar_url": "https://a",
        "privacy_level_options": ["PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "SELF_ONLY"],
        "comment_disabled": False, "duet_disabled": True, "stitch_disabled": False,
        "max_video_post_duration_sec": 600, "can_post": True, "error_code": None}


def _setup(tmp_path, mode=None):
    out = tmp_path / "c.mp4"
    out.write_bytes(b"0" * 100)
    with session_scope() as db:
        prof = Profile(name="TT", networks=["tiktok"], mode="auto", pipeline={"publish": True})
        db.add(prof); db.flush()
        v = Video(profile_id=prof.id, filename="a.mp4", path="a.mp4", sha256=hashlib.sha256(str(tmp_path).encode()).hexdigest())
        db.add(v); db.flush()
        acc = Account(profile_id=prof.id, platform="tiktok", status="connected", publish_mode="api",
                      credentials=encrypt({"access_token": "a", "expires_at": 9e12}),
                      extra={"mode": mode} if mode else {})
        db.add(acc); db.flush()
        c = Clip(video_id=v.id, profile_id=prof.id, start=0, end=20, status="rendered", output_path=str(out))
        db.add(c); db.flush()
        r = publisher.create_posts(db, [c.id], [{"platform": "tiktok", "account_id": acc.id}])
        return r["created"][0], acc.id


def test_post_tiktok_nasce_aguardando_confirmacao(tmp_path, client):
    pid, _ = _setup(tmp_path)
    with session_scope() as db:
        p = db.get(Post, pid)
        assert p.status == "awaiting_approval" and p.state["needs_tiktok"]
    r = client.post(f"/api/posts/{pid}", json={"action": "approve"})
    assert r.status_code == 400
    assert client.post("/api/posts/approve-many", json={"ids": [pid]}).json() == {"approved": 0, "needs_tiktok_review": 1}


def test_rascunho_nao_precisa_confirmar(tmp_path):
    pid, _ = _setup(tmp_path, mode="inbox")
    with session_scope() as db:
        assert not (db.get(Post, pid).state or {}).get("needs_tiktok")


def test_tela_e_confirmacao(tmp_path, client, monkeypatch):
    monkeypatch.setattr(tiktok.TikTok, "creator_info", lambda self, creds: dict(INFO))
    pid, _ = _setup(tmp_path)
    d = client.get(f"/api/posts/{pid}/tiktok").json()
    assert d["creator"]["nickname"] == "Criador" and d["privacy_options"][0] == "PUBLIC_TO_EVERYONE"
    assert d["duet_disabled"] is True and d["saved"] == {}

    base = {"title": "Meu vídeo #corte", "privacy_level": "PUBLIC_TO_EVERYONE", "consent": True}
    assert client.post(f"/api/posts/{pid}/tiktok", json={**base, "consent": False}).status_code == 400
    assert client.post(f"/api/posts/{pid}/tiktok", json={**base, "privacy_level": "X"}).status_code == 400
    assert client.post(f"/api/posts/{pid}/tiktok", json={**base, "commercial": True}).status_code == 400
    bad = {**base, "privacy_level": "SELF_ONLY", "commercial": True, "branded_content": True}
    assert client.post(f"/api/posts/{pid}/tiktok", json=bad).status_code == 400

    ok = client.post(f"/api/posts/{pid}/tiktok", json={**base, "allow_comment": True, "allow_duet": True,
                                                       "commercial": True, "your_brand": True, "when": "now"})
    assert ok.status_code == 200 and ok.json()["status"] == "scheduled"
    with session_scope() as db:
        tt = db.get(Post, pid).state["tiktok"]
    assert tt["allow_comment"] and not tt["allow_duet"]  # dueto desligado pelo criador não pode ser ligado
    assert tt["your_brand"] and not tt["branded_content"] and tt["consent_at"]


def test_publicador_segura_post_sem_confirmacao(tmp_path):
    pid, _ = _setup(tmp_path)
    with session_scope() as db:
        p = db.get(Post, pid)
        p.status, p.scheduled_at = "scheduled", datetime.utcnow()
    publisher.publish_one(pid)
    with session_scope() as db:
        p = db.get(Post, pid)
        assert p.status == "awaiting_approval" and "Confirme" in p.error


def test_publicacao_usa_as_escolhas(tmp_path, monkeypatch):
    sent = {}

    def fake_publish(self, creds, extra, video, caption, title, state):
        sent.update(extra.get("tiktok_post") or {})
        return tiktok.PublishResult("processing", "", "", {"publish_id": "x"})

    monkeypatch.setattr(tiktok.TikTok, "publish", fake_publish)
    pid, _ = _setup(tmp_path)
    with session_scope() as db:
        p = db.get(Post, pid)
        p.status, p.scheduled_at = "scheduled", datetime.utcnow()
        p.state = {**p.state, "tiktok": {"title": "T", "privacy_level": "SELF_ONLY", "allow_comment": True,
                                         "consent_at": "2026-11-29T00:00:00+00:00"}}
    publisher.publish_one(pid)
    assert sent["privacy_level"] == "SELF_ONLY" and sent["allow_comment"] is True
