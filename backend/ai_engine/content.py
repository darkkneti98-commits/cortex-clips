"""Gerador de títulos, descrições, hashtags, CTA, texto de capa e comentário fixado por plataforma."""
from __future__ import annotations

import random
import re

from backend.ai_engine import llm
from backend.core.logs import get_logger

log = get_logger("content")

PLATFORMS = ["instagram", "facebook", "youtube", "tiktok", "pinterest", "threads", "x"]

LIMITS = {
    "instagram": {"desc": 2200, "tags": 5, "title": 0},
    "facebook": {"desc": 2000, "tags": 5, "title": 255},
    "youtube": {"desc": 4900, "tags": 5, "title": 100},
    "tiktok": {"desc": 2200, "tags": 6, "title": 0},
    "pinterest": {"desc": 500, "tags": 5, "title": 100},
    "threads": {"desc": 500, "tags": 1, "title": 0},
    "x": {"desc": 280, "tags": 2, "title": 0},
}

# Ganchos no formato dos Reels que mais performaram (pergunta / curiosidade / opinião).
# São genéricos de propósito: valem para qualquer cena e não prometem nada que o vídeo não tenha.
HOOKS = [
    "Essa cena é muito subestimada",
    "Quem tem razão nessa cena?",
    "Essa cena envelheceu mal ou bem?",
    "Assiste até o fim",
    "Essa cena nunca passaria hoje em dia",
    "Isso só podia acontecer em Quahog",
    "Você lembrava dessa cena?",
    "Qual o pior personagem dessa cena?",
    "Essa série não tinha limites mesmo",
    "Nota de 0 a 10 pra essa cena?",
    "Essa é uma das cenas mais absurdas da série",
    "O Peter não tem jeito",
    "Comenta o que você faria no lugar dele",
    "Melhor cena da temporada?",
    "Essa cena resume a série inteira",
]


def pick_hook(seed: int | None = None, avoid: list[str] | None = None) -> str:
    """Escolhe um gancho do banco, evitando os usados por último."""
    pool = [h for h in HOOKS if h not in set(avoid or [])] or HOOKS
    return (random.Random(seed) if seed is not None else random).choice(pool)


NICHE_TAGS = {
    "desenhos": ["desenhos", "nostalgia", "animação", "cartoon", "humor"],
    "humor": ["humor", "memes", "comedia", "engraçado", "risada"],
    "curiosidades": ["curiosidades", "vocesabia", "fatos", "conhecimento", "aprenda"],
    "filmes": ["filmes", "series", "cinema", "cenas", "netflix"],
    "futebol": ["futebol", "gols", "brasileirao", "futebolbrasileiro", "lances"],
    "motivação": ["motivação", "mentalidade", "disciplina", "foco", "sucesso"],
    "histórias": ["historias", "relatos", "storytelling", "misterio", "historia"],
    "tecnologia": ["tecnologia", "tech", "inovação", "ia", "gadgets"],
    "notícias": ["noticias", "atualidades", "brasil", "informação", "fatos"],
    "podcast": ["podcast", "cortes", "cortespodcast", "entrevista", "conversa"],
    "educação": ["educação", "aprender", "estudos", "dicas", "conhecimento"],
}

CTAS = ["Siga {u} para mais!", "Salva pra ver depois 📌", "Marca alguém que precisa ver isso 👇",
        "Comenta o que você achou 👇", "Segue {u} que todo dia tem mais", "Compartilha com quem vai gostar"]

SYSTEM = ("Você é social media especialista em vídeos curtos (Reels, Shorts, TikTok). Escreva textos naturais, "
          "variados e honestos. NUNCA faça promessas enganosas, clickbait falso, nem invente fatos que não estão no "
          "vídeo. Use hashtags relevantes ao conteúdo e ao nicho, nunca aleatórias ou genéricas demais. "
          "Responda somente JSON válido.")


def _niche_tags(niche: str) -> list[str]:
    n = (niche or "").lower()
    for k, v in NICHE_TAGS.items():
        if k[:5] in n or n[:5] in k:
            return v
    return []


def _clean_tags(tags, limit) -> list[str]:
    out = []
    for t in tags or []:
        t = re.sub(r"[^\wÀ-ÿ]", "", str(t).lstrip("#"))
        if t and t.lower() not in [o.lower() for o in out]:
            out.append(t)
    return out[:limit]


def mention(platform: str, profile: dict) -> str:
    """Como citar o perfil na legenda. O @ é do Instagram: em outra rede ele aponta para outra conta."""
    user = (profile.get("username") or "").lstrip("@")
    if platform == "instagram" and user:
        return "@" + user
    return profile.get("name") or "o perfil"


def rule_based(platform: str, headline: str, profile: dict, transcript_text: str = "") -> dict:
    """Sem IA: monta um texto simples e transparente a partir da frase do corte e do nicho."""
    u = mention(platform, profile)
    lim = LIMITS[platform]
    # Sem frase própria, abre com um gancho (o nome do perfil sozinho não prende ninguém).
    base = headline or pick_hook()
    tags = _clean_tags(_niche_tags(profile.get("niche", "")) + ([profile.get("category")] if profile.get("category") else []), lim["tags"])
    if platform == "youtube":
        tags = _clean_tags(["Shorts"] + tags, lim["tags"])
    cta = random.choice(CTAS).format(u=u)
    pinned = cta
    if platform == "youtube":  # no YouTube o pedido é inscrição; a pergunta vai no comentário fixado
        cta = f"Inscreva-se para mais cenas de {profile.get('name') or 'nosso canal'} todo dia 🔔"
        pinned = random.choice(["Nota de 0 a 10 pra essa cena? 👇", "Você lembrava dessa? 👇",
                                "Qual sua cena favorita da série? 👇", "Quem tem razão aqui? 👇"])
    desc = f"{base}\n\n{cta}" if platform not in ("x", "threads") else base
    return {
        "title": base[: lim["title"]] if lim["title"] else "",
        "description": desc[: lim["desc"]],
        "hashtags": tags, "keywords": tags[:5], "cta": cta,
        "cover_text": (headline or "")[:60], "pinned_comment": pinned, "source": "regra",
    }


def generate(platforms: list[str], headline: str, profile: dict, transcript_text: str = "",
             reason: str = "", previous: list[str] | None = None) -> dict[str, dict]:
    from backend.ai_engine import formats

    fmt, _ = formats.parse(reason)
    res = _generate(platforms, headline, profile, transcript_text, formats.strip(reason), previous,
                    formats.PROMPT_HINT.get(fmt, ""))
    return {p: formats.finish_content(d, fmt, p) for p, d in res.items()}


def _generate(platforms: list[str], headline: str, profile: dict, transcript_text: str = "",
              reason: str = "", previous: list[str] | None = None, hint: str = "") -> dict[str, dict]:
    platforms = [p for p in platforms if p in LIMITS] or ["instagram"]
    if not llm.configured():
        return {p: rule_based(p, headline, profile, transcript_text) for p in platforms}
    avoid = "\n".join(f"- {t}" for t in (previous or [])[:8])
    spec = "\n".join(
        f'"{p}": {{"title": "{"máx " + str(LIMITS[p]["title"]) + " caracteres" if LIMITS[p]["title"] else "vazio"}", '
        f'"description": "máx {LIMITS[p]["desc"]} caracteres incluindo CTA", "hashtags": ["até {LIMITS[p]["tags"]}"], '
        f'"keywords": [...], "cta": "...", "cover_text": "máx 40 caracteres", "pinned_comment": "..."}}'
        for p in platforms)
    prompt = (
        f"PERFIL: {profile.get('name')} (@{profile.get('username')}) — nicho: {profile.get('niche')}, "
        f"categoria: {profile.get('category')}. Estratégia: {profile.get('strategy') or 'crescer com conteúdo do nicho'}.\n"
        f"Idioma: {profile.get('language', 'pt-BR')}.\n"
        f"Ao citar o perfil: no Instagram use @{(profile.get('username') or '').lstrip('@')}; nas outras redes escreva "
        f"'{profile.get('name')}' sem @ (o @ do Instagram leva a outra conta nas outras redes).\n"
        f"FRASE DO VÍDEO: {headline or '(sem frase)'}\n"
        f"POR QUE ESTE CORTE: {reason}\n"
        + (f"{hint}\n" if hint else "") +
        f"TRANSCRIÇÃO (trecho): {transcript_text[:2500] or '(vídeo sem fala)'}\n\n"
        f"Crie uma versão DIFERENTE para cada plataforma (não repita o mesmo texto). "
        f"Evite repetir estas legendas anteriores do perfil:\n{avoid or '- (nenhuma)'}\n\n"
        f"Formato JSON:\n{{\n{spec}\n}}\nHashtags sem o símbolo #."
    )
    try:
        res = llm.chat(prompt, SYSTEM, temperature=0.9)
    except Exception as e:
        log.warning("IA indisponível para textos (%s) — usando regras", e)
        return {p: rule_based(p, headline, profile, transcript_text) for p in platforms}
    out = {}
    for p in platforms:
        d = res.get(p) if isinstance(res, dict) else None
        if not isinstance(d, dict):
            out[p] = rule_based(p, headline, profile, transcript_text)
            continue
        lim = LIMITS[p]
        tags = _clean_tags(d.get("hashtags"), lim["tags"])
        if p == "youtube" and "Shorts" not in tags:
            tags = _clean_tags(["Shorts"] + tags, lim["tags"])
        out[p] = {
            "title": str(d.get("title") or "")[: lim["title"]] if lim["title"] else "",
            "description": str(d.get("description") or "")[: lim["desc"]],
            "hashtags": tags, "keywords": [str(k) for k in (d.get("keywords") or [])][:10],
            "cta": str(d.get("cta") or ""), "cover_text": str(d.get("cover_text") or "")[:60],
            "pinned_comment": str(d.get("pinned_comment") or ""), "source": "ia",
        }
    return out


def compose_caption(c: dict, platform: str) -> str:
    """Texto final enviado à rede: descrição + hashtags (respeitando o limite)."""
    lim = LIMITS.get(platform, {"desc": 2200})["desc"]
    tags = " ".join("#" + t for t in c.get("hashtags") or [])
    desc = c.get("description") or ""
    text = f"{desc}\n\n{tags}".strip() if tags else desc
    return text[:lim]
