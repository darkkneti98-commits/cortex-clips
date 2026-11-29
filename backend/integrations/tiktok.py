"""TikTok — Content Posting API (Direct Post, FILE_UPLOAD).

Clientes NÃO auditados pelo TikTok só publicam em modo privado (SELF_ONLY).
Limite: 6 requisições de init por minuto por token.
"""
from __future__ import annotations

import hashlib
import secrets
import time
from pathlib import Path
from urllib.parse import urlencode

import httpx

from .base import Integration, IntegrationError, PublishResult, app_credentials, check, redirect_uri, relay_token, uses_relay

API = "https://open.tiktokapis.com/v2"
# video.list (métricas) exige o produto Display API; fora até ele ser aprovado.
SCOPES = "user.info.basic,video.publish,video.upload"
CHUNK = 10_000_000
# Login Kit para Desktop: único modo do TikTok que aceita redirect http://localhost (exige PKCE).
_VERIFIERS: dict[str, str] = {}


class TikTok(Integration):
    platform = "tiktok"
    label = "TikTok"
    daily_limit = 15
    needs_app = ("client_key", "client_secret")
    notes = ("App em developers.tiktok.com com Login Kit + Content Posting API (Direct Post). Sem auditoria, "
             "os vídeos ficam privados. Cadastre a plataforma Desktop no Login Kit com o redirect "
             "http://localhost:8767/api/integrations/oauth/callback/tiktok (PKCE é feito pelo app).")

    def auth_url(self, state: str) -> str:
        app = app_credentials(self.platform)
        verifier = secrets.token_urlsafe(64)[:96]
        _VERIFIERS[state] = verifier
        # O TikTok usa SHA256 em HEXADECIMAL (não base64url) no code_challenge.
        challenge = hashlib.sha256(verifier.encode()).hexdigest()
        q = {"client_key": app.get("client_key"), "scope": SCOPES, "response_type": "code",
             "redirect_uri": redirect_uri(self.platform), "state": state,
             "code_challenge": challenge, "code_challenge_method": "S256"}
        return "https://www.tiktok.com/v2/auth/authorize/?" + urlencode(q)

    def _token(self, data: dict) -> dict:
        if uses_relay(self.platform):
            r = relay_token(self.platform, data)
        else:
            app = app_credentials(self.platform)
            r = httpx.post(f"{API}/oauth/token/", data={"client_key": app.get("client_key"),
                           "client_secret": app.get("client_secret"), **data},
                           headers={"Content-Type": "application/x-www-form-urlencoded"}, timeout=30)
        d = check(r, "Token TikTok")
        if "access_token" not in d:
            raise IntegrationError(f"TikTok: {d}", retryable=False, auth=True)
        d["expires_at"] = time.time() + int(d.get("expires_in", 86400)) - 120
        return d

    def exchange(self, code: str, state: str = "") -> dict:
        data = {"code": code, "grant_type": "authorization_code", "redirect_uri": redirect_uri(self.platform)}
        verifier = _VERIFIERS.pop(state, None)
        if verifier:
            data["code_verifier"] = verifier
        return self._token(data)

    def refresh(self, creds: dict) -> dict:
        if creds.get("expires_at", 0) > time.time():
            return creds
        d = self._token({"grant_type": "refresh_token", "refresh_token": creds["refresh_token"]})
        creds.update(d)
        return creds

    def _h(self, creds):
        return {"Authorization": f"Bearer {creds['access_token']}", "Content-Type": "application/json; charset=UTF-8"}

    def identities(self, creds):
        r = httpx.get(f"{API}/user/info/", params={"fields": "open_id,display_name"}, headers=self._h(creds), timeout=30)
        u = check(r, "Usuário TikTok").get("data", {}).get("user", {})
        return [{"id": u.get("open_id", creds.get("open_id", "")), "name": u.get("display_name", "TikTok"), "extra": {}}]

    def publish(self, creds, extra, video: Path, caption, title, state) -> PublishResult:
        if not state.get("publish_id"):
            info = check(httpx.post(f"{API}/post/publish/creator_info/query/", headers=self._h(creds), timeout=30),
                         "Creator info").get("data", {})
            opts = info.get("privacy_level_options") or ["SELF_ONLY"]
            want = extra.get("privacy", "PUBLIC_TO_EVERYONE")
            privacy = want if want in opts else ("SELF_ONLY" if "SELF_ONLY" in opts else opts[0])
            size = video.stat().st_size
            # Regra do TikTok: até 64 MB vai num pedaço só (chunk_size = tamanho do vídeo); acima disso,
            # pedaços de 5–64 MB e total = floor(tamanho / chunk), com o resto somado ao último pedaço.
            if size <= 64_000_000:
                chunk, count = size, 1
            else:
                chunk = CHUNK
                count = size // chunk
            body = {"post_info": {"title": caption[:2200], "privacy_level": privacy,
                                  "disable_comment": False, "disable_duet": False, "disable_stitch": False,
                                  "video_cover_timestamp_ms": 1000, "is_aigc": bool(extra.get("is_aigc", False))},
                    "source_info": {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk,
                                    "total_chunk_count": count}}
            inbox = extra.get("mode") == "inbox"
            if not inbox:
                try:
                    d = check(httpx.post(f"{API}/post/publish/video/init/", json=body, headers=self._h(creds),
                                         timeout=60), "Init TikTok")
                    if d.get("error", {}).get("code") not in (None, "ok"):
                        raise IntegrationError(f"TikTok: {d['error']}", retryable=False)
                except IntegrationError as e:
                    # App sem auditoria só posta direto em conta PRIVADA. Caminho permitido: mandar para os
                    # rascunhos (inbox) do criador, que publica pelo app do TikTok com um toque.
                    if "unaudited_client" not in str(e):
                        raise
                    inbox = True
            if inbox:
                d = check(httpx.post(f"{API}/post/publish/inbox/video/init/", json={"source_info": body["source_info"]},
                                     headers=self._h(creds), timeout=60), "Init TikTok (rascunho)")
                if d.get("error", {}).get("code") not in (None, "ok"):
                    raise IntegrationError(f"TikTok: {d['error']}", retryable=False)
            data = d["data"]
            state.update(publish_id=data["publish_id"], privacy=privacy, chunk=chunk, count=count, inbox=inbox)
            with open(video, "rb") as f:
                for i in range(count):
                    first = i * chunk
                    part = f.read(chunk if i < count - 1 else size - first)
                    last = first + len(part) - 1
                    r = httpx.put(data["upload_url"], content=part, timeout=900, headers={
                        "Content-Type": "video/mp4", "Content-Length": str(len(part)),
                        "Content-Range": f"bytes {first}-{last}/{size}"})
                    if r.status_code not in (200, 201, 206):
                        raise IntegrationError(f"Upload TikTok parte {i + 1}: {r.status_code} {r.text[:300]}")
        return self.check_status(creds, extra, "", state)

    def check_status(self, creds, extra, external_id, state) -> PublishResult:
        d = check(httpx.post(f"{API}/post/publish/status/fetch/", json={"publish_id": state["publish_id"]},
                             headers=self._h(creds), timeout=30), "Status TikTok").get("data", {})
        st = d.get("status")
        if st == "FAILED":
            raise IntegrationError(f"TikTok falhou: {d.get('fail_reason')}", retryable=False)
        if st == "SEND_TO_USER_INBOX":  # chegou nos rascunhos do TikTok: falta o criador publicar no celular
            return PublishResult("draft", state["publish_id"], "", state)
        if st == "PUBLISH_COMPLETE":
            ids = d.get("publicaly_available_post_id") or d.get("publicly_available_post_id") or []
            vid = str(ids[0]) if ids else state["publish_id"]
            return PublishResult("published", vid, f"https://www.tiktok.com/video/{vid}" if ids else "", state)
        return PublishResult("processing", "", "", state)

    def metrics(self, creds, extra, external_id) -> dict:
        if not external_id.isdigit() or "video.list" not in str(creds.get("scope", "")):
            return {}  # sem o escopo video.list o TikTok recusa a consulta
        r = httpx.post(f"{API}/video/query/", params={"fields": "id,view_count,like_count,comment_count,share_count"},
                       json={"filters": {"video_ids": [external_id]}}, headers=self._h(creds), timeout=30)
        vids = check(r, "Métricas TikTok").get("data", {}).get("videos", [])
        if not vids:
            return {}
        v = vids[0]
        return {"views": v.get("view_count", 0), "likes": v.get("like_count", 0),
                "comments": v.get("comment_count", 0), "shares": v.get("share_count", 0)}

