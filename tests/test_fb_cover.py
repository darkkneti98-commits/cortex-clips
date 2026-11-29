"""v2.4.9: capa dos Reels do Facebook vai antes de finalizar e o erro deixa de ser engolido."""
import httpx

from backend.integrations import meta


def _fake(calls, thumb_status=200, thumb_body=None):
    def post(url, data=None, files=None, content=None, headers=None, timeout=None, **k):
        calls.append(url)
        if url.endswith("/thumbnails"):
            return httpx.Response(thumb_status, json=thumb_body or {"success": True})
        return httpx.Response(200, json={"success": True})
    return post


def test_thumbnail_goes_before_finish(monkeypatch, tmp_path):
    video = tmp_path / "v.mp4"; video.write_bytes(b"0" * 10)
    cover = tmp_path / "capa.jpg"; cover.write_bytes(b"jpg")
    calls = []
    monkeypatch.setattr(meta.httpx, "post", _fake(calls))
    state = {"cover_path": str(cover)}
    res = meta.FacebookReels()._upload_finish("page", "tok", "123", video, "legenda", "", state)
    kinds = ["thumb" if u.endswith("/thumbnails") else "finish" if u.endswith("/video_reels") else "upload" for u in calls]
    assert kinds == ["upload", "thumb", "finish"]
    assert res.state["thumb_done"] is True and res.status == "processing"


def test_thumbnail_error_is_recorded_but_publish_continues(monkeypatch, tmp_path):
    video = tmp_path / "v.mp4"; video.write_bytes(b"0")
    cover = tmp_path / "capa.jpg"; cover.write_bytes(b"jpg")
    calls = []
    monkeypatch.setattr(meta.httpx, "post", _fake(calls, 400, {"error": {"code": 380, "message": "thumbnail problem"}}))
    state = {"cover_path": str(cover)}
    res = meta.FacebookReels()._upload_finish("page", "tok", "123", video, "legenda", "", state)
    assert calls[-1].endswith("/video_reels")          # publicou mesmo assim
    assert "thumbnail problem" in res.state["thumb_error"] and not res.state.get("thumb_done")


def test_no_cover_no_thumbnail_call(monkeypatch, tmp_path):
    video = tmp_path / "v.mp4"; video.write_bytes(b"0")
    calls = []
    monkeypatch.setattr(meta.httpx, "post", _fake(calls))
    meta.FacebookReels()._upload_finish("page", "tok", "123", video, "legenda", "", {})
    assert not any(u.endswith("/thumbnails") for u in calls)


def test_meta_rate_limit_is_retryable_not_auth():
    import pytest
    from backend.integrations.base import IntegrationError, check
    r = httpx.Response(403, json={"error": {"message": "(#4) Application request limit reached", "type": "OAuthException",
                                            "is_transient": True, "code": 4}})
    with pytest.raises(IntegrationError) as e:
        check(r, "Capa do reel FB")
    assert e.value.retryable and not e.value.auth   # não pode marcar a conta como desconectada
    r2 = httpx.Response(403, json={"error": {"message": "Permissions error", "code": 200}})
    with pytest.raises(IntegrationError) as e2:
        check(r2, "x")
    assert e2.value.auth                            # falta de permissão continua sendo erro de acesso


def test_rate_limit_does_not_disable_account(monkeypatch):
    from backend.database.db import session_scope
    from backend.integrations.base import IntegrationError
    from backend.models.models import Account, Clip, Post, Profile, Video
    from backend.services import publisher
    with session_scope() as db:
        prof = Profile(name="RL", networks=["facebook"]); db.add(prof); db.flush()
        v = Video(profile_id=prof.id, filename="r.mp4", path="r.mp4", sha256="r" * 64); db.add(v); db.flush()
        acc = Account(profile_id=prof.id, platform="facebook", status="connected", publish_mode="api"); db.add(acc); db.flush()
        c = Clip(video_id=v.id, profile_id=prof.id, start=0, end=10); db.add(c); db.flush()
        from datetime import datetime
        p = Post(clip_id=c.id, profile_id=prof.id, account_id=acc.id, platform="facebook", status="publishing",
                 scheduled_at=datetime.utcnow(), dedupe_key=f"rl-{acc.id}"); db.add(p); db.flush()
        pid, aid = p.id, acc.id
    publisher._handle_error(pid, aid, IntegrationError("limite de chamadas", retryable=True), {})
    with session_scope() as db:
        assert db.get(Account, aid).status == "connected"
        assert db.get(Post, pid).status == "scheduled"
