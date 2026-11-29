"""Criação de publicações, anti-duplicidade, publicação, reagendamento e coleta de métricas."""
from __future__ import annotations

import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy.orm import Session

from backend.ai_engine import content as content_ai
from backend.ai_engine import intelligence
from backend.core import config
from backend.core.logs import get_logger, jarvis
from backend.core.security import decrypt, encrypt
from backend.database.db import session_scope
from backend.integrations import registry
from backend.integrations.base import IntegrationError
from backend.models.models import Account, Clip, ClipContent, MetricSnapshot, Post, Profile, Video
from backend.services import settings

log = get_logger("publisher")
TZ = ZoneInfo(config.TIMEZONE)
MAX_ATTEMPTS = 4
# Sem internet/DNS (httpx.TransportError) a tentativa não conta: o post espera a rede voltar,
# tentando a cada NET_RETRY_MIN minutos por até NET_GIVE_UP_H horas (14/11, 18/11 e 19/11: 14 posts perdidos
# porque as 4 tentativas cabiam em ~70 min e a queda durou mais).
NET_RETRY_MIN = 15
NET_GIVE_UP_H = 24


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def dedupe_key(clip: Clip, account_id: int | None, platform: str, profile_id: int) -> str:
    # a rede entra na chave: um id de conta apagada pode ser reaproveitado por outra rede
    target = f"acc{account_id}-{platform}" if account_id else f"p{profile_id}-{platform}"
    return f"{target}:{clip.output_hash or 'clip' + str(clip.id)}"


def _clip_approved(db: Session, clip: Clip, prof: Profile) -> bool:
    nets = [n for n in (prof.networks or []) if n in content_ai.LIMITS] or ["instagram"]
    ok = {c.platform for c in db.query(ClipContent).filter(ClipContent.clip_id == clip.id, ClipContent.approved.is_(True))}
    return set(nets) <= ok


def _part1_post(db: Session, clip: Clip, platform: str, acc_id: int | None):
    from backend.ai_engine import formats

    fmt, ref = formats.parse(clip.reason)
    if fmt != "resposta" or not ref:
        return None
    q = db.query(Post).filter(Post.clip_id == ref, Post.platform == platform, Post.status != "cancelled")
    q = q.filter(Post.account_id == acc_id) if acc_id else q.filter(Post.account_id.is_(None))
    return q.order_by(Post.scheduled_at.desc()).first()


def create_posts(db: Session, clip_ids: list[int], targets: list[dict], when: datetime | None = None,
                 auto_slots: bool = True, require_approval: bool | None = None) -> dict:
    """targets: [{"platform": "instagram", "account_id": 3 | None}]. Retorna criados e ignorados."""
    created, skipped = [], []
    for cid in clip_ids:
        clip = db.get(Clip, cid)
        if not clip or clip.status != "rendered":
            skipped.append({"clip_id": cid, "reason": "corte ainda não renderizado"})
            continue
        prof = db.get(Profile, clip.profile_id)
        for t in targets:
            platform, acc_id = t["platform"], t.get("account_id")
            key = dedupe_key(clip, acc_id, platform, prof.id)
            same = db.query(Post).filter(Post.clip_id == cid, Post.status != "cancelled", Post.platform == platform)
            same = same.filter(Post.account_id == acc_id) if acc_id else same.filter(Post.account_id.is_(None))
            exists = db.query(Post).filter(Post.dedupe_key == key, Post.status != "cancelled").first() or same.first()
            if exists:
                skipped.append({"clip_id": cid, "platform": platform, "reason": f"já agendado/publicado (post #{exists.id})"})
                continue
            old = db.query(Post).filter(Post.dedupe_key == key).first()
            if old:  # cancelado antes: reaproveita a chave
                db.delete(old)
                db.flush()
            if when and not auto_slots:
                at, basis = when, "manual"
            else:
                slot = intelligence.next_slots(db, prof, 1, platform=platform)
                at, basis = (slot[0]["at"], slot[0]["basis"]) if slot else (utcnow() + timedelta(hours=1), "fallback")
                p1 = _part1_post(db, clip, platform, acc_id)
                if p1 is not None:  # Parte 2 do "O que acontece depois?" sai 2 h depois da pergunta
                    at, basis = max(p1.scheduled_at + timedelta(hours=2), utcnow() + timedelta(minutes=10)), "parte2"
            needs_tt = tiktok_needs_review(db, platform, acc_id)
            approval = require_approval if require_approval is not None else (
                prof.mode == "semi" or not (prof.pipeline or {}).get("publish", False) and prof.mode == "auto")
            if approval and _clip_approved(db, clip, prof):
                approval = False  # você já aprovou este vídeo na tela de IA: não pede de novo
            st = {"slot_basis": basis}
            if needs_tt:  # TikTok: cada post precisa da sua confirmação na tela do TikTok antes de sair
                approval, st["needs_tiktok"] = True, True
            p = Post(clip_id=cid, profile_id=prof.id, account_id=acc_id, platform=platform, scheduled_at=at,
                     status="awaiting_approval" if approval else "scheduled", dedupe_key=key, state=st)
            db.add(p)
            db.flush()
            created.append(p.id)
    return {"created": created, "skipped": skipped}


def tiktok_needs_review(db: Session, platform: str, acc_id: int | None) -> bool:
    """Publicação direta no TikTok (não rascunho) exige confirmação do usuário post a post."""
    if platform != "tiktok" or not acc_id:
        return False
    acc = db.get(Account, acc_id)
    return bool(acc and acc.publish_mode == "api" and (acc.extra or {}).get("mode") != "inbox")


def _caption(db: Session, post: Post) -> tuple[str, str, dict]:
    c = db.query(ClipContent).filter(ClipContent.clip_id == post.clip_id, ClipContent.platform == post.platform).first()
    if not c:
        c = db.query(ClipContent).filter(ClipContent.clip_id == post.clip_id).first()
    if not c:
        clip = db.get(Clip, post.clip_id)
        prof = db.get(Profile, post.profile_id)
        d = content_ai.rule_based(post.platform if post.platform in content_ai.LIMITS else "instagram",
                                  clip.headline, {"name": prof.name, "username": prof.username, "niche": prof.niche})
        return content_ai.compose_caption(d, post.platform), d.get("title", ""), d
    d = {"description": c.description, "hashtags": c.hashtags, "title": c.title}
    return content_ai.compose_caption(d, post.platform), c.title, d


def _published_last_24h(db: Session, account_id: int, platform: str | None = None) -> int:
    q = db.query(Post).filter(Post.platform == platform) if platform else db.query(Post)
    return q.filter(Post.account_id == account_id, Post.status.in_(["published", "processing"]),
                                 Post.published_at >= utcnow() - timedelta(hours=24)).count()


def _assisted(db: Session, post: Post, reason: str) -> None:
    clip = db.get(Clip, post.clip_id)
    prof = db.get(Profile, post.profile_id)
    caption, title, _ = _caption(db, post)
    local = post.scheduled_at.replace(tzinfo=timezone.utc).astimezone(TZ).strftime("%d/%m/%Y %H:%M")
    src = db.get(Video, clip.video_id)
    from backend.services.jobs import clip_params, pick_cover

    cover = pick_cover(src, clip_params(db, clip)) or clip.thumb
    folder = registry.export_assisted(post.id, f"perfil_{prof.id}_{prof.username or prof.id}", post.platform,
                                      Path(clip.output_path), caption, title, cover, local)
    post.status, post.export_path, post.error = "assisted", str(folder), None
    post.state = {**(post.state or {}), "assisted_reason": reason}
    jarvis(f"Post #{post.id} ({post.platform}) exportado para publicação assistida: {folder.name}", source="AGENDA")


def publish_one(post_id: int) -> None:
    with session_scope() as db:
        post = db.get(Post, post_id)
        if not post or post.status not in ("scheduled", "publishing"):
            return
        clip = db.get(Clip, post.clip_id)
        if not clip or not clip.output_path or not Path(clip.output_path).exists():
            post.status, post.error = "failed", "Arquivo do vídeo não encontrado"
            return
        acc = db.get(Account, post.account_id) if post.account_id else None
        integ = registry.get(post.platform)
        if not acc or acc.publish_mode == "assisted" or not integ:
            _assisted(db, post, "sem integração por API" if not integ else "conta em modo assistido")
            return
        if acc.status != "connected":
            post.status, post.error = "failed", "Conta não conectada"
            return
        limit = int((acc.extra or {}).get("daily_limit") or integ.daily_limit)
        if _published_last_24h(db, acc.id, post.platform) >= limit:
            post.next_attempt_at = utcnow() + timedelta(hours=1)
            post.error = f"Limite diário ({limit}) atingido — reagendado em 1h"
            return
        tt = (post.state or {}).get("tiktok")
        if tiktok_needs_review(db, post.platform, acc.id) and not tt:
            post.status = "awaiting_approval"
            post.state = {**(post.state or {}), "needs_tiktok": True}
            post.error = "Confirme as opções do TikTok para publicar (abra a publicação no Calendário)"
            return
        post.status = "publishing"
        creds = decrypt(acc.credentials) or {}
        extra = {**(acc.extra or {})}
        if tt:
            extra["tiktok_post"] = tt
        caption, title, _ = _caption(db, post)
        state = dict(post.state or {})
        src = db.get(Video, clip.video_id)
        from backend.services.jobs import clip_params, pick_cover

        prm = clip_params(db, clip)
        cover_file = pick_cover(src, prm)
        if cover_file and prm.get("use_cover", True) and Path(cover_file).exists():
            state.setdefault("thumb_offset_ms", 0)  # a capa está no 1º quadro
            state["cover_path"] = cover_file
        video = Path(clip.output_path)
        acc_id = acc.id
    jarvis(f"Publicando post #{post_id} em {post.platform}…", source="AGENDA")
    try:
        creds = integ.refresh(creds)
        res = integ.publish(creds, extra, video, caption, title, state)
        with session_scope() as db:
            acc = db.get(Account, acc_id)
            acc.credentials = encrypt(creds)
            post = db.get(Post, post_id)
            post.state, post.error = res.state, None
            post.external_id = res.external_id or post.external_id
            post.url = res.url or post.url
            post.published_at = utcnow()
            post.status = {"published": "published", "draft": "assisted"}.get(res.status, "processing")
        msg = {"published": "publicado", "draft": "enviado aos rascunhos (publique pelo app)"}.get(res.status, "enviado (processando)")
        jarvis(f"Post #{post_id} {msg} em {post.platform}", source="AGENDA")
    except Exception as e:
        _handle_error(post_id, acc_id, e, state)


def _handle_error(post_id: int, acc_id: int | None, e: Exception, state: dict) -> None:
    retry = getattr(e, "retryable", True) and not isinstance(e, (KeyError, ValueError))
    auth = getattr(e, "auth", False)
    if isinstance(e, httpx.TransportError):
        # queda de internet/DNS ou timeout: é passageiro e já é tentado de novo; não é "erro inesperado"
        lvl = log.info if state.get("net_fail_since") else log.warning  # 1 aviso por queda, não 1 a cada 15 min
        lvl("Falha de rede ao publicar post #%s: %s: %s", post_id, type(e).__name__, str(e)[:200])
    elif not isinstance(e, IntegrationError):
        log.error("Erro inesperado: %s", traceback.format_exc())
    net = isinstance(e, httpx.TransportError) and not auth
    with session_scope() as db:
        post = db.get(Post, post_id)
        if net and post.status == "processing":
            # vídeo já enviado; só a consulta de status caiu. Continua "processando" e o próximo ciclo consulta de novo.
            return
        if net:
            now = utcnow()
            since = state.get("net_fail_since") or now.isoformat()
            try:
                started = datetime.fromisoformat(since)
            except ValueError:
                started, since = now, now.isoformat()
            if now - started < timedelta(hours=NET_GIVE_UP_H):
                first = "net_fail_since" not in state
                post.state = {**state, "net_fail_since": since}
                post.error = f"Sem internet — aguardando a rede voltar: {str(e)[:300]}"
                post.status = "scheduled"
                post.next_attempt_at = now + timedelta(minutes=NET_RETRY_MIN)
                if first:
                    jarvis(f"Post #{post_id} sem internet; nova tentativa a cada {NET_RETRY_MIN} min por até "
                           f"{NET_GIVE_UP_H} h (não conta como tentativa). {str(e)[:150]}", "warn", "AGENDA")
                return
            state = {**state, "net_fail_since": since}
            post.attempts = max(post.attempts, MAX_ATTEMPTS - 1)  # passou do prazo: desiste nesta
        post.attempts += 1
        post.state = state
        post.error = str(e)[:1000]
        if auth and acc_id:
            acc = db.get(Account, acc_id)
            acc.status, acc.last_error = "error", str(e)[:500]
        if retry and not auth and post.attempts < MAX_ATTEMPTS:
            post.status = "scheduled"
            post.next_attempt_at = utcnow() + timedelta(minutes=5 * 2 ** post.attempts)
            jarvis(f"Post #{post_id} falhou (tentativa {post.attempts}); reagendado. {str(e)[:150]}", "warn", "AGENDA")
        else:
            post.status = "failed"
            jarvis(f"Post #{post_id} falhou definitivamente: {str(e)[:200]}", "error", "AGENDA")


def check_processing(post_id: int) -> None:
    with session_scope() as db:
        post = db.get(Post, post_id)
        acc = db.get(Account, post.account_id) if post and post.account_id else None
        integ = registry.get(post.platform) if post else None
        if not post or not acc or not integ:
            return
        creds, extra, state, ext = decrypt(acc.credentials) or {}, dict(acc.extra or {}), dict(post.state or {}), post.external_id or ""
    try:
        creds = integ.refresh(creds)
        res = integ.check_status(creds, extra, ext, state)
        with session_scope() as db:
            post = db.get(Post, post_id)
            post.state = res.state
            if res.status == "published":
                post.status = "published"
                post.external_id = res.external_id or post.external_id
                post.url = res.url or post.url
                jarvis(f"Post #{post_id} confirmado como publicado em {post.platform}", source="AGENDA")
            elif res.status == "draft":
                post.status = "assisted"  # nos rascunhos do TikTok; a pessoa publica pelo celular
                post.external_id = res.external_id or post.external_id
                jarvis(f"Post #{post_id} chegou aos rascunhos do {post.platform}: publique pelo app", source="AGENDA")
    except Exception as e:
        _handle_error(post_id, acc.id if acc else None, e, state)


def tick() -> None:
    """Executado a cada 30 s pelo agendador."""
    if settings.get("kill_switch"):
        return
    now = utcnow()
    with session_scope() as db:
        due = [p.id for p in db.query(Post).filter(Post.status == "scheduled", Post.scheduled_at <= now).all()
               if not p.next_attempt_at or p.next_attempt_at <= now]
        processing = [p.id for p in db.query(Post).filter(Post.status == "processing").all()]
    for pid in due[:10]:
        publish_one(pid)
    for pid in processing[:20]:
        check_processing(pid)


def collect_metrics(days: int = 30) -> int:
    """Coleta métricas reais pelas APIs (posts publicados nos últimos N dias)."""
    n = 0
    with session_scope() as db:
        posts = [(p.id, p.platform, p.external_id, p.account_id) for p in db.query(Post).filter(
            Post.status == "published", Post.external_id.isnot(None),
            Post.published_at >= utcnow() - timedelta(days=days)).all()]
    for pid, platform, ext, acc_id in posts:
        integ = registry.get(platform)
        if not integ or not acc_id:
            continue
        with session_scope() as db:
            acc = db.get(Account, acc_id)
            if not acc or acc.status != "connected":
                continue
            creds, extra = decrypt(acc.credentials) or {}, dict(acc.extra or {})
        try:
            creds = integ.refresh(creds)
            m = integ.metrics(creds, extra, ext)
            if m:
                with session_scope() as db:
                    db.add(MetricSnapshot(post_id=pid, source="api", **{k: int(v) for k, v in m.items()
                                                                        if k in ("views", "reach", "likes", "comments",
                                                                                 "shares", "saves", "followers_gained")}))
                n += 1
        except httpx.TransportError as e:
            # Sem internet/DNS: os demais posts falhariam igual. Um aviso só e o ciclo para;
            # a próxima coleta agendada tenta de novo.
            log.warning("Coleta de métricas interrompida (falha de rede no post %s): %s", pid, e)
            break
        except Exception as e:
            log.warning("Métricas do post %s indisponíveis: %s", pid, e)
    if n:
        jarvis(f"Métricas atualizadas para {n} publicações", source="INTELLIGENCE")
    return n
