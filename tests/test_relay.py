"""Servidor de chaves: o app troca tokens pelo relay quando não tem o segredo do app."""
import httpx
import pytest

from backend.core import config
from backend.integrations import base, meta, tiktok, youtube
from backend.services import settings


class Resp:
    def __init__(self, data, status=200):
        self._d, self.status_code, self.text = data, status, str(data)

    def json(self):
        return self._d


@pytest.fixture
def relay(monkeypatch):
    monkeypatch.setattr(config, "RELAY_URL", "https://relay.test")
    base._relay_cache.update(at=0.0, data=None)
    for k in ("tiktok", "youtube", "meta"):
        settings.set_secret(f"secret:app:{k}", {})
    posts = []

    def fake_get(url, **kw):
        assert url == "https://relay.test/v1/config"
        return Resp({"tiktok": {"client_key": "TK"}, "youtube": {"client_id": "GID"}, "meta": {"client_id": "MID"}})

    def fake_post(url, json=None, **kw):
        posts.append((url, json))
        if url.endswith("/meta/token"):
            return Resp({"access_token": "LONG", "expires_in": 5184000})
        return Resp({"access_token": "A", "refresh_token": "R", "expires_in": 3600})

    monkeypatch.setattr(httpx, "get", fake_get)
    monkeypatch.setattr(httpx, "post", fake_post)
    yield posts
    base._relay_cache.update(at=0.0, data=None)


def test_ids_publicos_vem_do_relay(relay):
    assert base.uses_relay("tiktok") and base.app_ready("youtube")
    assert base.app_credentials("tiktok") == {"client_key": "TK"}
    assert "client_key=TK" in tiktok.TikTok().auth_url("st")


def test_trocas_passam_pelo_relay(relay):
    d = tiktok.TikTok().exchange("code", "st")
    assert d["access_token"] == "A"
    y = youtube.YouTube().exchange("code")
    assert y["refresh_token"] == "R"
    m = meta.FacebookReels().exchange("code")
    assert m["user_token"] == "LONG"
    urls = [u for u, _ in relay]
    assert urls == ["https://relay.test/v1/tiktok/token", "https://relay.test/v1/youtube/token", "https://relay.test/v1/meta/token"]
    assert all("client_secret" not in body for _, body in relay)
    assert relay[1][1]["redirect_uri"].endswith("/api/integrations/oauth/callback/youtube")


def test_app_proprio_tem_prioridade(relay):
    settings.set_secret("secret:app:youtube", {"client_id": "MEU", "client_secret": "S"})
    assert not base.uses_relay("youtube")
    assert base.app_credentials("youtube")["client_id"] == "MEU"
    youtube.YouTube().refresh({"refresh_token": "r", "expires_at": 0})
    assert relay[-1][0] == "https://oauth2.googleapis.com/token"


def test_sem_relay(monkeypatch):
    monkeypatch.setattr(config, "RELAY_URL", "")
    base._relay_cache.update(at=0.0, data=None)
    settings.set_secret("secret:app:tiktok", {})
    assert not base.uses_relay("tiktok") and not base.app_ready("tiktok")
