"""API (segurança, perfis, importação) e integrações com respostas simuladas das redes (sem rede real)."""
from pathlib import Path

import httpx

from backend.core.security import encrypt
from backend.database.db import session_scope
from backend.integrations import meta, tiktok
from backend.integrations.base import IntegrationError
from backend.models.models import Account, Post
from backend.services import publisher


def test_requires_token_for_mutations(client):
    r = client.post("/api/profiles", json={"name": "x"}, headers={"X-DME-Token": "errado"})
    assert r.status_code == 401
    assert client.get("/api/system/status").status_code == 200


def test_rejects_foreign_host(client):
    assert client.get("/api/system/status", headers={"Host": "evil.com"}).status_code == 400


def test_profile_import_and_whole_clip(client, sample_video):
    p = client.post("/api/profiles", json={"name": "API", "username": "api"}).json()
    assert p["default_template_id"]
    with open(sample_video, "rb") as f:
        r = client.post("/api/videos/upload", data={"profile_id": p["id"]}, files=[("files", ("a.mp4", f, "video/mp4"))]).json()
    assert r[0]["status"] == "imported"
    with open(sample_video, "rb") as f:
        r2 = client.post("/api/videos/upload", data={"profile_id": p["id"]}, files=[("files", ("b.mp4", f, "video/mp4"))]).json()
    assert r2[0]["status"] == "duplicate"
    prev = client.post("/api/templates/preview", json={"params": {"layout": "post"}, "video_id": r[0]["video_id"]})
    assert prev.status_code == 200 and prev.headers["content-type"] == "image/jpeg"


def test_url_import_refuses_non_http(client):
    p = client.post("/api/profiles", json={"name": "URL"}).json()
    r = client.post("/api/videos/import-url", json={"profile_id": p["id"], "url": "blob:https://x/123"})
    assert r.status_code == 400


class _R:
    def __init__(self, data, status=200, headers=None):
        self._d, self.status_code, self.headers, self.text = data, status, headers or {}, str(data)

    def json(self):
        return self._d


def test_instagram_resumable_flow(monkeypatch, tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"0" * 1000)
    calls = []

    def fake_post(url, **kw):
        calls.append(("POST", url, kw.get("data") or {}, kw.get("headers") or {}))
        if url.endswith("/media"):
            assert kw["data"]["media_type"] == "REELS" and kw["data"]["upload_type"] == "resumable"
            return _R({"id": "C1", "uri": "x"})
        if "rupload.facebook.com/ig-api-upload" in url:
            assert kw["headers"]["file_size"] == "1000" and kw["headers"]["Authorization"].startswith("OAuth ")
            return _R({"success": True})
        if url.endswith("/media_publish"):
            return _R({"id": "M9"})
        raise AssertionError(url)

    status = iter(["IN_PROGRESS", "FINISHED"])

    def fake_get(url, **kw):
        if url.endswith("/C1"):
            return _R({"status_code": next(status)})
        if url.endswith("/M9"):
            return _R({"permalink": "https://instagram.com/reel/M9"})
        raise AssertionError(url)

    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr(httpx, "get", fake_get)
    ig = meta.InstagramReels()
    st = {}
    r1 = ig.publish({"user_token": "T"}, {"ig_user_id": "17"}, video, "legenda", "", st)
    assert r1.status == "processing" and st["uploaded"]
    r2 = ig.check_status({"user_token": "T"}, {"ig_user_id": "17"}, "", st)
    assert r2.status == "published" and r2.external_id == "M9" and r2.url.endswith("M9")


def test_tiktok_falls_back_to_private_when_unaudited(monkeypatch, tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"1" * 2000)
    seen = {}

    def fake_post(url, **kw):
        if url.endswith("creator_info/query/"):
            return _R({"data": {"privacy_level_options": ["SELF_ONLY"]}})
        if url.endswith("video/init/"):
            seen["privacy"] = kw["json"]["post_info"]["privacy_level"]
            assert kw["json"]["source_info"]["total_chunk_count"] == 1
            return _R({"data": {"publish_id": "P1", "upload_url": "https://up"}, "error": {"code": "ok"}})
        if url.endswith("status/fetch/"):
            return _R({"data": {"status": "PUBLISH_COMPLETE", "publicaly_available_post_id": [123]}})
        raise AssertionError(url)

    def fake_put(url, **kw):
        assert kw["headers"]["Content-Range"] == "bytes 0-1999/2000"
        return _R({}, 201)

    monkeypatch.setattr(httpx, "post", fake_post)
    monkeypatch.setattr(httpx, "put", fake_put)
    r = tiktok.TikTok().publish({"access_token": "a"}, {"tiktok_post": {"privacy_level": "SELF_ONLY"}}, video, "cap", "", {})
    assert seen["privacy"] == "SELF_ONLY" and r.status == "published" and r.external_id == "123"


def test_publisher_retries_then_fails(monkeypatch, tmp_path):
    from test_engine import _profile_with_clip

    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    with session_scope() as db:
        p, c = _profile_with_clip(db, "retry1")
        c.output_path = str(video)
        acc = Account(profile_id=p.id, platform="instagram", status="connected", publish_mode="api",
                      credentials=encrypt({"user_token": "T"}), extra={"ig_user_id": "1"})
        db.add(acc)
        db.flush()
        post = Post(clip_id=c.id, profile_id=p.id, account_id=acc.id, platform="instagram", status="scheduled",
                    scheduled_at=publisher.utcnow(), dedupe_key="retry-1")
        db.add(post)
        db.flush()
        pid = post.id

    def boom(*a, **k):
        raise IntegrationError("503 instável", retryable=True)

    monkeypatch.setattr(meta.InstagramReels, "publish", boom)
    publisher.publish_one(pid)
    with session_scope() as db:
        p = db.get(Post, pid)
        assert p.status == "scheduled" and p.attempts == 1 and p.next_attempt_at
        p.attempts = publisher.MAX_ATTEMPTS - 1
    publisher.publish_one(pid)
    with session_scope() as db:
        assert db.get(Post, pid).status == "failed"
    assert Path(video).exists()


def test_publisher_network_error_is_warning_not_traceback(monkeypatch, tmp_path, caplog):
    """Queda de DNS (getaddrinfo failed) deve reagendar e logar só um aviso, sem traceback de 'Erro inesperado'."""
    import logging

    from test_engine import _profile_with_clip

    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    with session_scope() as db:
        p, c = _profile_with_clip(db, "net1")
        c.output_path = str(video)
        acc = Account(profile_id=p.id, platform="instagram", status="connected", publish_mode="api",
                      credentials=encrypt({"user_token": "T"}), extra={"ig_user_id": "1"})
        db.add(acc)
        db.flush()
        post = Post(clip_id=c.id, profile_id=p.id, account_id=acc.id, platform="instagram", status="scheduled",
                    scheduled_at=publisher.utcnow(), dedupe_key="net-1")
        db.add(post)
        db.flush()
        pid = post.id

    def offline(*a, **k):
        raise httpx.ConnectError("[Errno 11001] getaddrinfo failed")

    monkeypatch.setattr(meta.InstagramReels, "publish", offline)
    with caplog.at_level(logging.WARNING):
        publisher.publish_one(pid)
    with session_scope() as db:
        p = db.get(Post, pid)
        # 2.4.3: falha de rede não gasta tentativa; o post espera a internet voltar
        assert p.status == "scheduled" and p.attempts == 0 and p.next_attempt_at
        assert (p.state or {}).get("net_fail_since")
    assert not any(r.levelno >= logging.ERROR for r in caplog.records)
    assert any("Falha de rede" in r.getMessage() for r in caplog.records)


def test_collect_metrics_stops_on_network_error(monkeypatch, caplog):
    """Uma queda de DNS durante a coleta de métricas deve gerar 1 aviso e parar o ciclo,
    não um aviso por post (em 11/11 foram 59 avisos no mesmo minuto)."""
    import logging

    from test_engine import _profile_with_clip

    with session_scope() as db:
        p, c = _profile_with_clip(db, "netm")
        acc = Account(profile_id=p.id, platform="instagram", status="connected", publish_mode="api",
                      credentials=encrypt({"user_token": "T"}), extra={"ig_user_id": "1"})
        db.add(acc)
        db.flush()
        for i in range(5):
            db.add(Post(clip_id=c.id, profile_id=p.id, account_id=acc.id, platform="instagram", status="published",
                        external_id=f"ext{i}", scheduled_at=publisher.utcnow(), published_at=publisher.utcnow(),
                        dedupe_key=f"netm-{i}"))

    calls = []

    def offline(self, creds, extra, ext):
        calls.append(ext)
        raise httpx.ConnectError("[Errno 11001] getaddrinfo failed")

    monkeypatch.setattr(meta.InstagramReels, "refresh", lambda self, creds: creds)
    monkeypatch.setattr(meta.InstagramReels, "metrics", offline)
    with caplog.at_level(logging.WARNING):
        assert publisher.collect_metrics() == 0
    assert len(calls) <= 1  # parou no primeiro post que falhou por rede
    avisos = [r for r in caplog.records if "métricas" in r.getMessage().lower()]
    assert len(avisos) == 1 and "interrompida" in avisos[0].getMessage()
