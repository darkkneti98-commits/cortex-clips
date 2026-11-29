"""Facebook Reels (Página) e Instagram Reels (conta Profissional/Business ligada à Página)
via Graph API com Login do Facebook.

Fluxos oficiais:
* Facebook: POST /{page}/video_reels upload_phase=start → upload no rupload.facebook.com → finish (PUBLISHED)
* Instagram: POST /{ig}/media media_type=REELS upload_type=resumable → upload rupload → status_code FINISHED
  → POST /{ig}/media_publish
Limites: Facebook 30 reels/24h por Página; Instagram 100 posts/24h por conta.
"""
from __future__ import annotations

import time
from pathlib import Path
from urllib.parse import urlencode

import httpx

from backend.core.logs import jarvis
from backend.services import settings

from .base import Integration, IntegrationError, PublishResult, app_credentials, check, redirect_uri, relay_token, uses_relay

GRAPH = "https://graph.facebook.com"
RUPLOAD = "https://rupload.facebook.com"
SCOPES = ["pages_show_list", "pages_read_engagement", "pages_manage_posts", "pages_manage_engagement", "read_insights", "business_management",
          "instagram_basic", "instagram_content_publish", "instagram_manage_insights"]


def set_reel_thumbnail(vid: str, token: str, cover: Path) -> dict:
    """POST /{video_id}/thumbnails (is_preferred). Levanta IntegrationError se a Meta recusar."""
    if not cover.exists():
        raise IntegrationError(f"Arquivo da capa não existe: {cover}", retryable=False)
    with open(cover, "rb") as fh:
        r = httpx.post(f"{GRAPH}/{ver()}/{vid}/thumbnails", data={"is_preferred": "true", "access_token": token},
                       files={"source": (cover.name, fh, "image/jpeg")}, timeout=60)
    d = check(r, "Capa do reel FB")
    if isinstance(d, dict) and d.get("success") is False:
        raise IntegrationError(f"Capa do reel FB recusada: {d}", retryable=False)
    return d


def ver() -> str:
    return settings.get("graph_version") or "v25.0"


class _MetaBase(Integration):
    app_key = "meta"

    def auth_url(self, state: str) -> str:
        app = app_credentials(self.app_key)
        q = {"client_id": app.get("client_id"), "redirect_uri": redirect_uri(self.platform), "state": state,
             "response_type": "code"}
        if app.get("config_id"):  # Login do Facebook para Empresas: permissões vêm da configuração
            q.update(config_id=app["config_id"], override_default_response_type="true")
        else:
            q["scope"] = ",".join(SCOPES)
        return f"https://www.facebook.com/{ver()}/dialog/oauth?" + urlencode(q)

    def exchange(self, code: str) -> dict:
        if uses_relay(self.app_key):  # o servidor de chaves já devolve o token longo
            d = check(relay_token(self.app_key, {"grant_type": "authorization_code", "code": code,
                                                 "redirect_uri": redirect_uri(self.platform)}), "Token Meta")
            return {"user_token": d["access_token"], "obtained_at": time.time(), "expires_in": d.get("expires_in")}
        app = app_credentials(self.app_key)
        r = httpx.get(f"{GRAPH}/{ver()}/oauth/access_token", params={
            "client_id": app.get("client_id"), "client_secret": app.get("client_secret"),
            "redirect_uri": redirect_uri(self.platform), "code": code}, timeout=30)
        short = check(r, "Token Meta")["access_token"]
        r = httpx.get(f"{GRAPH}/{ver()}/oauth/access_token", params={
            "grant_type": "fb_exchange_token", "client_id": app.get("client_id"),
            "client_secret": app.get("client_secret"), "fb_exchange_token": short}, timeout=30)
        d = check(r, "Token longo Meta")
        return {"user_token": d["access_token"], "obtained_at": time.time(), "expires_in": d.get("expires_in")}

    def _pages(self, creds: dict) -> list[dict]:
        r = httpx.get(f"{GRAPH}/{ver()}/me/accounts", params={
            "fields": "id,name,access_token,instagram_business_account{id,username}", "limit": 100,
            "access_token": creds["user_token"]}, timeout=30)
        return check(r, "Páginas").get("data", [])


class FacebookReels(_MetaBase):
    platform = "facebook"
    label = "Facebook Reels"
    daily_limit = 30
    notes = ("App Meta (developers.facebook.com) com Login do Facebook. Permissões: pages_show_list, "
             "pages_read_engagement, pages_manage_posts. Uso público exige App Review.")

    def identities(self, creds):
        return [{"id": p["id"], "name": p["name"], "extra": {"page_token": p["access_token"]}} for p in self._pages(creds)]

    def publish(self, creds, extra, video: Path, caption, title, state) -> PublishResult:
        page, token = extra["page_id"], extra["page_token"]
        if not state.get("video_id"):
            d = check(httpx.post(f"{GRAPH}/{ver()}/{page}/video_reels",
                                 data={"upload_phase": "start", "access_token": token}, timeout=60), "Início reel FB")
            state["video_id"] = d["video_id"]
        vid = state["video_id"]
        try:
            return self._upload_finish(page, token, vid, video, caption, title, state)
        except IntegrationError as e:
            if e.auth:
                raise
            state.clear()  # sessão de upload estragada: a próxima tentativa começa um upload novo
            raise IntegrationError(str(e), retryable=True) from e

    def _upload_finish(self, page, token, vid, video: Path, caption, title, state) -> PublishResult:
        if not state.get("uploaded"):
            size = video.stat().st_size
            with open(video, "rb") as f:
                r = httpx.post(f"{RUPLOAD}/video-upload/{ver()}/{vid}", content=f.read(), timeout=900, headers={
                    "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size),
                    "Content-Type": "application/octet-stream"})
            check(r, "Upload reel FB")
            state["uploaded"] = True
        self._thumbnail(vid, token, state)  # a capa vai ANTES de finalizar (depois a Meta costuma ignorar)
        d = check(httpx.post(f"{GRAPH}/{ver()}/{page}/video_reels", data={
            "access_token": token, "video_id": vid, "upload_phase": "finish", "video_state": "PUBLISHED",
            "description": caption, **({"title": title} if title else {})}, timeout=60), "Publicação reel FB")
        if not d.get("success", True):
            raise IntegrationError(f"Facebook recusou a publicação: {d}")
        return PublishResult("processing", vid, f"https://www.facebook.com/reel/{vid}", state)

    @staticmethod
    def _thumbnail(vid: str, token: str, state: dict) -> None:
        """Envia a capa personalizada do Reel. Falha na capa não impede a publicação, mas fica registrada."""
        cover = state.get("cover_path")
        if not cover or state.get("thumb_done"):
            return
        try:
            set_reel_thumbnail(vid, token, Path(cover))
            state["thumb_done"], state["thumb_error"] = True, None
        except Exception as e:
            state["thumb_error"] = str(e)[:300]
            jarvis(f"Capa do Reel {vid} não foi aceita pelo Facebook: {str(e)[:200]}", "warn", "AGENDA")

    def check_status(self, creds, extra, external_id, state) -> PublishResult:
        d = check(httpx.get(f"{GRAPH}/{ver()}/{external_id}", params={"fields": "status",
                            "access_token": extra["page_token"]}, timeout=30), "Status reel FB")
        st = d.get("status", {})
        if st.get("video_status") == "error" or (st.get("processing_phase") or {}).get("status") == "error":
            raise IntegrationError(f"Erro no processamento do Facebook: {st}", retryable=False)
        pub = (st.get("publishing_phase") or {}).get("status")
        done = st.get("video_status") == "ready" or pub == "complete"
        return PublishResult("published" if done else "processing", external_id,
                             f"https://www.facebook.com/reel/{external_id}", state)

    def update_caption(self, creds, extra, external_id, caption) -> None:
        check(httpx.post(f"{GRAPH}/{ver()}/{external_id}", data={"description": caption, "access_token": extra["page_token"]},
                         timeout=60), "Editar legenda FB")

    def audience(self, creds, extra) -> dict:
        """Seguidores da Página (campo followers_count do nó da Página; a métrica page_fans foi descontinuada)."""
        d = check(httpx.get(f"{GRAPH}/{ver()}/{extra['page_id']}", params={
            "fields": "followers_count,fan_count", "access_token": extra["page_token"]}, timeout=30), "Seguidores FB")
        n = d.get("followers_count", d.get("fan_count"))
        return {"followers": int(n)} if isinstance(n, (int, float)) else {}

    def metrics(self, creds, extra, external_id) -> dict:
        token = extra["page_token"]
        out: dict = {}
        try:
            d = check(httpx.get(f"{GRAPH}/{ver()}/{external_id}/video_insights", params={"access_token": token},
                                timeout=30), "Insights FB")
            for m in d.get("data", []):
                val = (m.get("values") or [{}])[0].get("value")
                name = m.get("name")
                if name in ("fb_reels_total_plays", "blue_reels_play_count") and isinstance(val, (int, float)):
                    out["views"] = max(out.get("views", 0), int(val))
                elif name == "post_impressions_unique" and isinstance(val, (int, float)):
                    out["reach"] = int(val)
                elif name == "post_video_likes_by_reaction_type" and isinstance(val, dict):
                    out["likes"] = int(sum(val.values()))
                elif name == "post_video_social_actions" and isinstance(val, dict):
                    out["comments"] = int(val.get("COMMENT", 0))
                    out["shares"] = int(val.get("SHARE", 0))
        except IntegrationError:
            pass
        return out


class FacebookStories(FacebookReels):
    """Story na Página do Facebook (usa a mesma conta/Página dos Reels). Vídeo vertical de 3 a 60 s."""
    platform = "facebook_story"
    label = "Facebook Stories"
    daily_limit = 25
    MAX_SECONDS = 60

    def publish(self, creds, extra, video: Path, caption, title, state) -> PublishResult:
        page, token = extra["page_id"], extra["page_token"]
        try:
            if not state.get("video_id"):
                d = check(httpx.post(f"{GRAPH}/{ver()}/{page}/video_stories",
                                     data={"upload_phase": "start", "access_token": token}, timeout=60), "Início story FB")
                state["video_id"], state["upload_url"] = d["video_id"], d.get("upload_url")
            vid = state["video_id"]
            if not state.get("uploaded"):
                src = _story_cut(video, self.MAX_SECONDS)
                try:
                    size = src.stat().st_size
                    with open(src, "rb") as f:
                        r = httpx.post(state.get("upload_url") or f"{RUPLOAD}/video-upload/{ver()}/{vid}", content=f.read(),
                                       timeout=900, headers={"Authorization": f"OAuth {token}", "offset": "0",
                                                             "file_size": str(size), "Content-Type": "application/octet-stream"})
                finally:
                    if src != video:
                        src.unlink(missing_ok=True)
                check(r, "Upload story FB")
                state["uploaded"] = True
            d = check(httpx.post(f"{GRAPH}/{ver()}/{page}/video_stories", data={
                "upload_phase": "finish", "video_id": vid, "access_token": token}, timeout=60), "Publicação story FB")
            if not d.get("success", True):
                raise IntegrationError(f"Facebook recusou o story: {d}")
            state["story_post_id"] = d.get("post_id")
        except IntegrationError as e:
            if e.auth:
                raise
            state.clear()  # recomeça do zero na próxima tentativa
            raise IntegrationError(str(e), retryable=True) from e
        return PublishResult("processing", vid, f"https://www.facebook.com/stories/{page}", state)

    def check_status(self, creds, extra, external_id, state) -> PublishResult:
        r = super().check_status(creds, extra, external_id, state)
        return PublishResult(r.status, external_id, f"https://www.facebook.com/stories/{extra['page_id']}", state)

    def update_caption(self, creds, extra, external_id, caption) -> None:
        raise IntegrationError("Stories não têm legenda editável", retryable=False)

    def metrics(self, creds, extra, external_id) -> dict:
        return {}  # a Meta não expõe métricas de Stories de Página por vídeo nesta API


def _story_cut(video: Path, max_s: int) -> Path:
    """Stories aceitam até 60 s: corta o começo do vídeo sem recodificar se ele for maior."""
    from backend.video_engine import ffmpeg

    try:
        dur = float(ffmpeg.probe(video).get("duration") or 0)
    except Exception:
        dur = 0
    if dur and dur <= max_s:
        return video
    out = video.with_name(video.stem + "_story.mp4")
    ffmpeg.run([ffmpeg.config.FFMPEG, "-y", "-v", "error", "-i", str(video), "-t", str(max_s - 0.5),
                "-c", "copy", "-movflags", "+faststart", str(out)])
    return out


class InstagramReels(_MetaBase):
    platform = "instagram"
    label = "Instagram Reels"
    daily_limit = 50
    notes = ("Conta Instagram Profissional (Business) conectada a uma Página do Facebook. Mesmo app Meta. "
             "Permissões: instagram_basic, instagram_content_publish, instagram_manage_insights. "
             "Uso público exige App Review.")

    def identities(self, creds):
        out = []
        for p in self._pages(creds):
            ig = p.get("instagram_business_account")
            if ig:
                out.append({"id": ig["id"], "name": "@" + ig.get("username", ig["id"]) + f" (Página {p['name']})",
                            "extra": {"page_token": p["access_token"]}})
        return out

    def publish(self, creds, extra, video: Path, caption, title, state) -> PublishResult:
        ig, token = extra["ig_user_id"], creds["user_token"]
        if not state.get("container_id"):
            d = check(httpx.post(f"{GRAPH}/{ver()}/{ig}/media", data={
                "media_type": "REELS", "upload_type": "resumable", "caption": caption, "share_to_feed": "true",
                "thumb_offset": str(int(state.get("thumb_offset_ms", extra.get("thumb_offset_ms", 800)))),  # capa: quadro aos 0,8 s
                "access_token": token}, timeout=60), "Contêiner IG")
            state["container_id"] = d["id"]
        cid = state["container_id"]
        if not state.get("uploaded"):
            size = video.stat().st_size
            with open(video, "rb") as f:
                r = httpx.post(f"{RUPLOAD}/ig-api-upload/{ver()}/{cid}", content=f.read(), timeout=900, headers={
                    "Authorization": f"OAuth {token}", "offset": "0", "file_size": str(size)})
            try:
                check(r, "Upload IG")
            except IntegrationError as e:
                if e.auth:
                    raise
                state.clear()  # contêiner com falha: cria outro na próxima tentativa
                raise IntegrationError(str(e), retryable=True) from e
            state["uploaded"] = True
        return self._try_publish(creds, extra, state)

    def _try_publish(self, creds, extra, state) -> PublishResult:
        ig, token, cid = extra["ig_user_id"], creds["user_token"], state["container_id"]
        st = check(httpx.get(f"{GRAPH}/{ver()}/{cid}", params={"fields": "status_code,status",
                             "access_token": token}, timeout=30), "Status IG").get("status_code")
        if st == "ERROR" or st == "EXPIRED":
            state.clear()
            raise IntegrationError(f"Instagram: contêiner {st}", retryable=True)
        if st != "FINISHED":
            return PublishResult("processing", "", "", state)
        d = check(httpx.post(f"{GRAPH}/{ver()}/{ig}/media_publish", data={"creation_id": cid, "access_token": token},
                             timeout=60), "Publicação IG")
        mid = d["id"]
        link = ""
        try:
            link = check(httpx.get(f"{GRAPH}/{ver()}/{mid}", params={"fields": "permalink", "access_token": token},
                                   timeout=30), "Link IG").get("permalink", "")
        except IntegrationError:
            pass
        state["published"] = True
        return PublishResult("published", mid, link, state)

    def check_status(self, creds, extra, external_id, state) -> PublishResult:
        if state.get("published"):
            return PublishResult("published", external_id, "", state)
        return self._try_publish(creds, extra, state)

    def metrics(self, creds, extra, external_id) -> dict:
        r = httpx.get(f"{GRAPH}/{ver()}/{external_id}/insights", params={
            "metric": "views,reach,likes,comments,shares,saved", "access_token": creds["user_token"]}, timeout=30)
        d = check(r, "Insights IG")
        vals = {m["name"]: (m.get("values") or [{}])[0].get("value", 0) for m in d.get("data", [])}
        return {"views": int(vals.get("views", 0)), "reach": int(vals.get("reach", 0)),
                "likes": int(vals.get("likes", 0)), "comments": int(vals.get("comments", 0)),
                "shares": int(vals.get("shares", 0)), "saves": int(vals.get("saved", 0))}

    def profile(self, creds, extra) -> dict:
        """Dados públicos da conta (seguidores, publicações, foto)."""
        r = httpx.get(f"{GRAPH}/{ver()}/{extra['ig_user_id']}", params={
            "fields": "username,name,followers_count,follows_count,media_count,profile_picture_url,biography",
            "access_token": creds["user_token"]}, timeout=30)
        return check(r, "Perfil IG")

    def account_insights(self, creds, extra, days: int = 7) -> dict:
        """Totais da conta no período (máx. 30 dias, regra da Meta)."""
        days = max(1, min(30, days))
        until = int(time.time())
        since = until - days * 86400
        r = httpx.get(f"{GRAPH}/{ver()}/{extra['ig_user_id']}/insights", params={
            "metric": "reach,views,accounts_engaged,total_interactions,likes,comments,shares,saves,follows_and_unfollows",
            "period": "day", "metric_type": "total_value", "since": since, "until": until,
            "access_token": creds["user_token"]}, timeout=30)
        d = check(r, "Insights da conta IG")
        out = {}
        for m in d.get("data", []):
            tv = m.get("total_value") or {}
            if m["name"] == "follows_and_unfollows":
                for b in (tv.get("breakdowns") or [{}])[0].get("results", []):
                    key = (b.get("dimension_values") or [""])[0].lower()
                    out["follows" if "follow" in key and "un" not in key else "unfollows"] = int(b.get("value", 0))
                if "value" in tv and "follows" not in out:
                    out["net_follows"] = int(tv["value"])
            else:
                out[m["name"]] = int(tv.get("value", 0))
        return out
