"""Links de afiliado da Shopee nos Reels do Facebook (v2.4.6; buscas e filtros ajustados na v2.4.7).

* Catálogo: busca produtos da série na Shopee (mais vendidos), fica só com os de boa avaliação e vendas,
  e cujo nome cita a série. Produtos novos entram como "pendente" até você aprovar em /afiliados.
* Comentário: em 1 a cada N Reels publicados, depois da pergunta, a Página comenta o link de um
  produto aprovado (link curto com etiqueta do post, para saber qual vídeo vendeu).
* Vendas: lê o relatório de conversões e soma a comissão por post.
O banner de afiliado do Facebook não é usado: ele exige que o produto apareça no vídeo.
"""
from __future__ import annotations

import random
import re
import time
from datetime import datetime, timedelta, timezone

import httpx

from backend.core.logs import get_logger, jarvis
from backend.database.db import session_scope
from backend.integrations.shopee_affiliate import Client, ShopeeError
from backend.models.models import Post
from backend.services import settings

log = get_logger("afiliados")

# Buscas que trazem produto da série (testadas na Shopee BR em 28/11/2026)
KEYWORDS = [
    "uma familia da pesada", "family guy caneca", "family guy camiseta", "family guy boneco",
    "stewie griffin boneco", "stewie griffin camiseta", "peter griffin camiseta", "family guy funko",
    "family guy chaveiro", "familia da pesada quadro", "brian griffin boneco",
]
OLD_KEYWORDS = ["familia da pesada", "family guy", "stewie griffin", "peter griffin", "brian griffin"]

DEFAULT_CONFIG = {
    "enabled": False,
    "every_n": 4,  # 1 link a cada 4 Reels
    "keywords": KEYWORDS,
    "min_rating": 4.5,  # produto sem avaliação ainda (nota 0) passa; você decide na aprovação
    "min_sales": 0,  # no nicho da série quase tudo vende pouco: 20 vendas barrava tudo
    "require_approval": True,
    "max_age_h": 6,  # só comenta em Reel publicado há pouco
}
SERIES = re.compile(r"(fam[ií]lia da pesada|family\s*guy|stewie|peter griffin|brian griffin|quahog)", re.I)
# DVD/"todas as temporadas" costuma ser pirataria; o resto é homônimo (livro, disco de outro Peter Griffin)
EXCLUDE = re.compile(r"\b(dvd|blu-?ray|temporadas?|box|cds?|vinil|lp|compacto|livro|manual|medicine|xbox|ps[2-5]|"
                     r"playstation|game|fortnite|romance)\b", re.I)
TEMPLATES = [
    "🛒 Achado pros fãs: {name}\n👉 {link}\n(link de afiliado)",
    "Pra quem é fã de verdade 😂 {name}\n👉 {link}\n(link de afiliado)",
    "Olha o que eu achei na Shopee: {name}\n👉 {link}\n(link de afiliado)",
]


def config() -> dict:
    cfg = {**DEFAULT_CONFIG, **(settings.get("affiliate") or {})}
    if cfg["keywords"] == OLD_KEYWORDS:  # v2.4.6 vinha com buscas que quase não achavam produto
        cfg["keywords"] = list(KEYWORDS)
    if cfg.get("min_sales") == 20:
        cfg["min_sales"] = 0
    return cfg


def blocked_shops() -> set[str]:
    return {_shop_key(x) for x in (settings.get("affiliate_blocked_shops") or [])}


def _shop_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def block_shop(shop: str) -> int:
    """Bloqueia a loja (ex.: de férias, cópia sem licença): recusa todos os produtos dela e ignora nas próximas buscas."""
    key = _shop_key(shop)
    if not key:
        raise ValueError("loja sem nome")
    names = list(settings.get("affiliate_blocked_shops") or [])
    if key not in {_shop_key(n) for n in names}:
        names.append(shop)
        settings.set_("affiliate_blocked_shops", names)
    items, n = catalog(), 0
    for i in items:
        if _shop_key(i.get("shop", "")) == key and i.get("status") != "rejected":
            i["status"], n = "rejected", n + 1
    _save_catalog(items)
    return n


def unblock_shop(shop: str) -> None:
    key = _shop_key(shop)
    settings.set_("affiliate_blocked_shops", [n for n in (settings.get("affiliate_blocked_shops") or [])
                                             if _shop_key(n) != key])


def relevant(p: dict, cfg: dict) -> bool:
    if not SERIES.search(p["name"]) or EXCLUDE.search(p["name"]):
        return False
    if _shop_key(p.get("shop", "")) in blocked_shops():
        return False
    if p["rating"] and p["rating"] < float(cfg["min_rating"]):
        return False
    return p["sales"] >= int(cfg["min_sales"])


def save_config(values: dict) -> dict:
    cur = config()
    for k in DEFAULT_CONFIG:
        if k in values:
            cur[k] = values[k]
    cur["every_n"] = max(1, int(cur["every_n"]))
    cur["keywords"] = [str(k).strip() for k in cur["keywords"] if str(k).strip()][:15]
    settings.set_("affiliate", cur)
    return cur


def client() -> Client:
    keys = settings.get_secret("secret:shopee_affiliate") or {}
    return Client(keys.get("app_id", ""), keys.get("secret", ""))


def has_keys() -> bool:
    keys = settings.get_secret("secret:shopee_affiliate") or {}
    return bool(keys.get("app_id") and keys.get("secret"))


def catalog() -> list[dict]:
    return list(settings.get("affiliate_catalog") or [])


def _save_catalog(items: list[dict]) -> None:
    settings.set_("affiliate_catalog", items)


def short_name(name: str, n: int = 70) -> str:
    name = re.sub(r"\s+", " ", name or "").strip()
    return name if len(name) <= n else name[: n - 1].rsplit(" ", 1)[0] + "…"


def refresh_catalog() -> dict:
    """Busca produtos novos. Mantém os que você já aprovou/recusou."""
    cfg = config()
    cl = client()
    found: dict[str, dict] = {}
    for kw in cfg["keywords"]:
        for p in cl.search(kw, limit=30):
            if relevant(p, cfg):  # a busca da Shopee traz muita coisa sem relação com a série
                found.setdefault(p["item_id"], p)
    # pendentes que não passam mais nos filtros saem da lista; aprovados/recusados ficam
    old = {i["item_id"]: i for i in catalog() if i.get("status") != "pending" or relevant(i, cfg)}
    added = 0
    for iid, p in found.items():
        if iid in old:
            old[iid].update({k: p[k] for k in ("price", "commission_rate", "sales", "rating", "image", "offer_link")})
            old[iid]["seen_at"] = _now_iso()
        else:
            old[iid] = {**p, "status": "pending" if cfg["require_approval"] else "approved",
                        "found_at": _now_iso(), "seen_at": _now_iso(), "uses": 0, "clicks": 0}
            added += 1
    _save_catalog(sorted(old.values(), key=lambda i: (i["status"] != "approved", -i.get("sales", 0),
                                                       -(i.get("rating") or 0), -(i.get("commission_rate") or 0))))
    if added:
        jarvis(f"Afiliados: {added} produto(s) novo(s) da Shopee para revisar em /afiliados", source="AFILIADOS")
    return {"found": len(found), "added": added, "total": len(old)}


def set_status(item_id: str, status: str) -> None:
    if status not in ("approved", "rejected", "pending"):
        raise ValueError("status inválido")
    items = catalog()
    for i in items:
        if i["item_id"] == str(item_id):
            i["status"] = status
    _save_catalog(items)


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _now_iso() -> str:
    return _now().isoformat(timespec="seconds")


def pick_product(seed: int) -> dict | None:
    """Produto aprovado menos usado (empate: sorteio estável pelo post)."""
    bl = blocked_shops()
    ok = [i for i in catalog() if i.get("status") == "approved" and _shop_key(i.get("shop", "")) not in bl]
    if not ok:
        return None
    least = min(i.get("uses", 0) for i in ok)
    pool = [i for i in ok if i.get("uses", 0) == least]
    return random.Random(seed).choice(pool)


def due(post_id: int) -> bool:
    """1 a cada N: este post leva link se nenhum dos N-1 Reels anteriores levou."""
    n = config()["every_n"]
    with session_scope() as db:
        p = db.get(Post, post_id)
        prev = db.query(Post).filter(Post.platform == "facebook", Post.status == "published",
                                     Post.account_id == p.account_id, Post.published_at < p.published_at) \
            .order_by(Post.published_at.desc()).limit(max(0, n - 1)).all()
        return not any((x.state or {}).get("affiliate") for x in prev)


def comment_link(post_id: int) -> bool:
    """Comenta o link de afiliado no Reel (depois da pergunta). Retorna True se comentou."""
    cfg = config()
    if not cfg["enabled"] or not has_keys():
        return False
    from backend.services import engagement

    with session_scope() as db:
        p = db.get(Post, post_id)
        if not p or p.platform != "facebook" or p.status != "published" or not p.external_id:
            return False
        st = p.state or {}
        if st.get("affiliate") or st.get("affiliate_skip") or not st.get("first_comment_id"):
            return False
        if p.published_at and p.published_at < _now() - timedelta(hours=float(cfg["max_age_h"])):
            return False
        acc_id, vid, clip_id = p.account_id, p.external_id, p.clip_id
    if not due(post_id):
        _note(post_id, "affiliate_skip", True)
        return False
    prod = pick_product(post_id)
    if not prod:
        return False
    acc = engagement._account(acc_id)
    if not acc:
        return False
    try:
        link = client().short_link(prod["product_link"], ["dme", f"post{post_id}", f"clip{clip_id}"])
    except ShopeeError as e:
        _note(post_id, "affiliate_error", str(e)[:300])
        log.warning("Link de afiliado falhou (post %s): %s", post_id, e)
        return False
    msg = random.Random(post_id).choice(TEMPLATES).format(name=short_name(prod["name"]), link=link)
    try:
        d = engagement.check(httpx.post(f"{engagement.GRAPH}/{engagement.ver()}/{vid}/comments",
                                        data={"message": msg, "access_token": acc[1]["page_token"]}, timeout=30),
                             "Comentário afiliado FB")
    except engagement.IntegrationError as e:
        _note(post_id, "affiliate_error", str(e)[:300])
        return False
    _note(post_id, "affiliate", {"item_id": prod["item_id"], "link": link, "comment_id": d.get("id"),
                                 "at": _now_iso()})
    items = catalog()
    for i in items:
        if i["item_id"] == prod["item_id"]:
            i["uses"] = i.get("uses", 0) + 1
    _save_catalog(items)
    jarvis(f"Post #{post_id}: link de afiliado comentado ({short_name(prod['name'], 40)})", source="AFILIADOS")
    return True


def _note(post_id: int, key: str, value) -> None:
    with session_scope() as db:
        p = db.get(Post, post_id)
        p.state = {**(p.state or {}), key: value}


_POST = re.compile(r"post(\d+)")


def sales(days: int = 30) -> dict:
    """Comissão por post nos últimos dias (pelo subId 'post<id>' do link)."""
    end = int(time.time())
    rows = client().conversions(end - days * 86400, end)
    by_post: dict[int, dict] = {}
    total = 0.0
    for r in rows:
        com = _f(r.get("totalCommission"))
        total += com
        m = _POST.search(str(r.get("utmContent") or ""))
        if m:
            b = by_post.setdefault(int(m.group(1)), {"orders": 0, "commission": 0.0})
            b["orders"] += 1
            b["commission"] += com
    return {"days": days, "orders": len(rows), "commission": round(total, 2),
            "by_post": {k: {**v, "commission": round(v["commission"], 2)} for k, v in by_post.items()}}


def _f(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0


def daily() -> None:
    """Uma vez por dia: atualiza o catálogo (se houver chaves)."""
    if not has_keys() or not config()["enabled"]:
        return
    try:
        refresh_catalog()
    except ShopeeError as e:
        jarvis(f"Afiliados: não consegui atualizar os produtos ({e})", "warn", "AFILIADOS")
