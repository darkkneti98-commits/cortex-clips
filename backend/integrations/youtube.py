"""YouTube Shorts — YouTube Data API v3 (OAuth 2.0, upload resumable).

Desde 02/11/2026 projetos de API não verificados não são mais forçados a enviar vídeos como privados
(o app sempre envia privacyStatus explícito). Desde 01/06/2026 o upload tem cota própria (~100 unidades cada).
"""
from __future__ import annotations

import time
from pathlib import Path
from urllib.parse import urlencode

import httpx

from .base import Integration, IntegrationError, PublishResult, app_credentials, check, redirect_uri, relay_token, uses_relay

SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"


class YouTube(Integration):
    platform = "youtube"
    label = "YouTube Shorts"
    daily_limit = 6
    notes = ("Crie um projeto no Google Cloud, ative a YouTube Data API v3 e um cliente OAuth do tipo 'App da Web' "
             "com o URI de redirecionamento exibido.")

    def auth_url(self, state: str) -> str:
        app = app_credentials(self.platform)
        q = {"client_id": app.get("client_id"), "redirect_uri": redirect_uri(self.platform), "response_type": "code",
             "scope": SCOPES, "access_type": "offline", "prompt": "consent", "state": state, "include_granted_scopes": "true"}
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode(q)

    def _token(self, data: dict) -> httpx.Response:
        if uses_relay(self.platform):
            return relay_token(self.platform, data)
        app = app_credentials(self.platform)
        return httpx.post("https://oauth2.googleapis.com/token", data={
            "client_id": app.get("client_id"), "client_secret": app.get("client_secret"), **data}, timeout=30)

    def exchange(self, code: str) -> dict:
        data = {"code": code, "redirect_uri": redirect_uri(self.platform), "grant_type": "authorization_code"}
        r = self._token(data)
        d = check(r, "Token Google")
        d["expires_at"] = time.time() + int(d.get("expires_in", 3600)) - 60
        return d

    def refresh(self, creds: dict) -> dict:
        if creds.get("expires_at", 0) > time.time() or not creds.get("refresh_token"):
            return creds
        r = self._token({"refresh_token": creds["refresh_token"], "grant_type": "refresh_token"})
        d = check(r, "Renovação Google")
        creds.update(access_token=d["access_token"], expires_at=time.time() + int(d.get("expires_in", 3600)) - 60)
        return creds

    def _h(self, creds):
        return {"Authorization": f"Bearer {creds['access_token']}"}

    def identities(self, creds: dict) -> list[dict]:
        r = httpx.get("https://www.googleapis.com/youtube/v3/channels", params={"part": "snippet", "mine": "true"},
                      headers=self._h(creds), timeout=30)
        return [{"id": c["id"], "name": c["snippet"]["title"], "extra": {}} for c in check(r, "Canais").get("items", [])]

    def publish(self, creds, account_extra, video: Path, caption, title, state) -> PublishResult:
        privacy = account_extra.get("privacy", "public")
        body = {"snippet": {"title": (title or caption[:90] or "Short")[:100], "description": caption[:4900],
                            "categoryId": account_extra.get("category_id", "24")},
                "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}}
        size = video.stat().st_size
        r = httpx.post("https://www.googleapis.com/upload/youtube/v3/videos",
                       params={"uploadType": "resumable", "part": "snippet,status"}, json=body,
                       headers={**self._h(creds), "X-Upload-Content-Type": "video/mp4",
                                "X-Upload-Content-Length": str(size)}, timeout=60)
        check(r, "Início do upload YouTube")
        url = r.headers.get("Location")
        if not url:
            raise IntegrationError("YouTube não retornou URL de upload")
        with open(video, "rb") as f:
            r2 = httpx.put(url, content=f.read(), headers={"Content-Type": "video/mp4"}, timeout=900)
        d = check(r2, "Upload YouTube")
        vid = d.get("id")
        st = {"privacy": privacy}
        cover = state.get("cover_path")
        if cover:
            try:
                self.set_thumbnail(creds, vid, Path(cover))
                st["thumb_done"] = True
            except Exception as e:  # capa é extra: o Short já foi publicado
                st["thumb_error"] = str(e)[:300]
        return PublishResult("published", vid, f"https://youtube.com/shorts/{vid}", st)

    def set_thumbnail(self, creds, video_id: str, cover: Path) -> None:
        """Capa personalizada (precisa do canal verificado por telefone no YouTube)."""
        import io

        from PIL import Image

        im = Image.open(cover).convert("RGB")
        im.thumbnail((1280, 1280))
        buf = io.BytesIO()
        q = 90
        while True:
            buf.seek(0); buf.truncate()
            im.save(buf, "JPEG", quality=q)
            if buf.tell() < 1_900_000 or q <= 50:
                break
            q -= 10
        r = httpx.post("https://www.googleapis.com/upload/youtube/v3/thumbnails/set", params={"videoId": video_id},
                       content=buf.getvalue(), headers={**self._h(creds), "Content-Type": "image/jpeg"}, timeout=60)
        check(r, "Capa do Short")

    def audience(self, creds, account_extra) -> dict:
        """Inscritos do canal (channels.list part=statistics, 1 unidade de cota)."""
        r = httpx.get("https://www.googleapis.com/youtube/v3/channels", params={"part": "statistics", "mine": "true"},
                      headers=self._h(creds), timeout=30)
        items = check(r, "Inscritos YouTube").get("items", [])
        st = (items[0].get("statistics") or {}) if items else {}
        if st.get("hiddenSubscriberCount") or "subscriberCount" not in st:
            return {}
        return {"followers": int(st["subscriberCount"])}

    def metrics(self, creds, account_extra, external_id) -> dict:
        r = httpx.get("https://www.googleapis.com/youtube/v3/videos", params={"part": "statistics", "id": external_id},
                      headers=self._h(creds), timeout=30)
        items = check(r, "Métricas YouTube").get("items", [])
        if not items:
            return {}
        s = items[0]["statistics"]
        return {"views": int(s.get("viewCount", 0)), "likes": int(s.get("likeCount", 0)),
                "comments": int(s.get("commentCount", 0))}
