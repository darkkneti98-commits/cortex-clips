"""Engajamento automático na Página do Facebook.

1. Primeiro comentário: assim que o Reel é confirmado como publicado, a Página comenta uma pergunta.
2. Respostas: nas primeiras horas, responde comentários de seguidores com frases curtas e variadas.

Precisa da permissão pages_manage_engagement na conexão da Página. Cada conta liga/desliga em
Redes sociais (extra.auto_comment / extra.auto_reply / extra.reply_window_h).
"""
from __future__ import annotations

import random
import re
from datetime import datetime, timedelta, timezone

import httpx

from backend.core.logs import get_logger, jarvis
from backend.core.security import decrypt
from backend.database.db import session_scope
from backend.integrations.base import IntegrationError, check
from backend.integrations.meta import GRAPH, ver
from backend.models.models import Account, ClipContent, Post
from backend.services import settings

QUESTIONS = [
    "Qual personagem é pior: Peter ou Stewie? 👇",
    "De 0 a 10, quanto essa cena é sem noção? 👇",
    "Você lembra de qual episódio é esse? 🤔",
    "Marca aquele amigo que faria exatamente isso 😂",
    "Essa cena passaria na TV hoje? Sim ou não? 👇",
    "Quem é o melhor da família: Brian, Stewie ou Peter? 👇",
    "Comenta um 😂 se você riu nessa parte",
    "Qual é a melhor piada do Peter que você lembra? 👇",
    "Melhor desenho adulto de todos? Concorda ou discorda? 👇",
]
REPLIES = {
    "laugh": ["Kkkkk o Peter não tem limites 😂", "Kkkk essa parte é demais", "Né? Família da Pesada não perdoa 😂",
              "Kkkkk sempre ri nessa", "Essa nunca falha 😂"],
    "question": ["Boa pergunta! Responde aí quem souber 👇", "Fica de olho que vem mais cena assim 👀",
                 "Essa é clássica! Já já posto mais 😉"],
    "love": ["Valeu demais! ❤️ Tem cena nova todo dia", "Tamo junto! Segue a página pra não perder nada 🔔",
             "Obrigado! Manda pros amigos 😄"],
    "generic": ["Verdade kkkk 😂", "Concordo total 👏", "Família da Pesada é outro nível 😂", "Pensei a mesma coisa kkk",
                "Exatamente isso 😂", "Ri muito com essa também", "Pior que é verdade kkkk", "Essa série não tem igual 🔥"],
}
_LAUGH = re.compile(r"(k{3,}|rs{2,}|haha|hehe|😂|🤣|kkk)", re.I)
_LOVE = re.compile(r"(amo|adoro|melhor|top|show|incr[ií]vel|❤|😍|👏|🔥)", re.I)
_SPAM = re.compile(r"(https?://|www\.|wa\.me|pix|whats|ganhe|clique|promo[cç][aã]o|@\w{3,})", re.I)
MAX_REPLIES_PER_RUN = 8
log = get_logger("engagement")


def _now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def pick_reply(text: str, used: list[str]) -> str | None:
    t = (text or "").strip()
    if not t or _SPAM.search(t):
        return None  # não responde spam/links
    kind = "laugh" if _LAUGH.search(t) else "question" if "?" in t else "love" if _LOVE.search(t) else "generic"
    pool = [r for r in REPLIES[kind] if r not in used[-6:]] or REPLIES[kind]
    return random.choice(pool)


def first_comment_text(post_id: int) -> str:
    with session_scope() as db:
        p = db.get(Post, post_id)
        c = db.query(ClipContent).filter(ClipContent.clip_id == p.clip_id, ClipContent.platform == p.platform).first()
        pinned = (c.pinned_comment or "").strip() if c else ""
    # o comentário fixo vira pergunta quando ainda não é uma
    if pinned and "?" in pinned and not pinned.lower().startswith(("siga", "segue")):
        return pinned
    return random.Random(post_id).choice(QUESTIONS)


def _account(acc_id: int) -> tuple[dict, dict] | None:
    with session_scope() as db:
        a = db.get(Account, acc_id)
        if not a or a.status != "connected" or a.platform != "facebook" or a.publish_mode != "api":
            return None
        return decrypt(a.credentials) or {}, dict(a.extra or {})


def comment_first(post_id: int) -> bool:
    with session_scope() as db:
        p = db.get(Post, post_id)
        if not p or p.platform != "facebook" or p.status != "published" or not p.external_id or not p.account_id:
            return False
        if (p.state or {}).get("first_comment_id"):
            return False
        acc_id, vid = p.account_id, p.external_id
    acc = _account(acc_id)
    if not acc or not acc[1].get("auto_comment"):
        return False
    _, extra = acc
    msg = first_comment_text(post_id)
    try:
        d = check(httpx.post(f"{GRAPH}/{ver()}/{vid}/comments",
                             data={"message": msg, "access_token": extra["page_token"]}, timeout=30), "Comentário FB")
    except IntegrationError as e:
        _note(post_id, "first_comment_error", str(e)[:300])
        log.warning("Primeiro comentário falhou (post %s): %s", post_id, e)
        return False
    _note(post_id, "first_comment_id", d.get("id"))
    jarvis(f"Post #{post_id}: primeiro comentário publicado — “{msg}”", source="ENGAJAMENTO")
    return True


def _note(post_id: int, key: str, value) -> None:
    with session_scope() as db:
        p = db.get(Post, post_id)
        p.state = {**(p.state or {}), key: value}


def reply_comments(post_id: int) -> int:
    with session_scope() as db:
        p = db.get(Post, post_id)
        if not p or p.platform != "facebook" or p.status != "published" or not p.external_id or not p.account_id:
            return 0
        acc_id, vid, state = p.account_id, p.external_id, dict(p.state or {})
    acc = _account(acc_id)
    if not acc or not acc[1].get("auto_reply"):
        return 0
    _, extra = acc
    token, page_id = extra["page_token"], str(extra.get("page_id", ""))
    replied: list[str] = list(state.get("replied", []))
    used: list[str] = list(state.get("used_replies", []))
    try:
        d = check(httpx.get(f"{GRAPH}/{ver()}/{vid}/comments", params={
            "fields": "id,message,from{id},created_time", "filter": "toplevel", "order": "chronological",
            "limit": 50, "access_token": token}, timeout=30), "Ler comentários FB")
    except IntegrationError as e:
        _note(post_id, "reply_error", str(e)[:300])
        return 0
    n = 0
    for c in d.get("data", []):
        if n >= MAX_REPLIES_PER_RUN:
            break
        cid = c.get("id")
        if not cid or cid in replied or cid == state.get("first_comment_id"):
            continue
        if str((c.get("from") or {}).get("id", "")) == page_id:  # comentário da própria Página
            replied.append(cid)
            continue
        text = pick_reply(c.get("message", ""), used)
        replied.append(cid)
        if not text:
            continue
        try:
            check(httpx.post(f"{GRAPH}/{ver()}/{cid}/comments", data={"message": text, "access_token": token},
                             timeout=30), "Responder comentário FB")
            used.append(text)
            n += 1
        except IntegrationError as e:
            log.warning("Resposta falhou (post %s, comentário %s): %s", post_id, cid, e)
            break
    _note(post_id, "replied", replied[-500:])
    _note(post_id, "used_replies", used[-20:])
    if n:
        jarvis(f"Post #{post_id}: {n} comentário(s) respondido(s)", source="ENGAJAMENTO")
    return n


def tick() -> None:
    """A cada 5 min: primeiro comentário nos Reels recém-publicados e respostas na janela configurada."""
    if settings.get("kill_switch"):
        return
    now = _now()
    with session_scope() as db:
        rows = db.query(Post).filter(Post.platform == "facebook", Post.status == "published",
                                     Post.published_at >= now - timedelta(hours=24)).all()
        items = []
        for p in rows:
            a = db.get(Account, p.account_id) if p.account_id else None
            if not a:
                continue
            window = float((a.extra or {}).get("reply_window_h") or 1)
            items.append((p.id, (p.state or {}).get("first_comment_id"), p.published_at >= now - timedelta(hours=window)))
    for pid, has_first, in_window in items:
        try:
            if not has_first:
                has_first = comment_first(pid)
            if has_first:  # v2.4.6: link de afiliado da Shopee em 1 a cada N Reels
                from backend.services import affiliate
                affiliate.comment_link(pid)
            if in_window:
                reply_comments(pid)
        except Exception as e:  # um post com problema não para os outros
            log.warning("Engajamento falhou no post %s: %s", pid, e)
