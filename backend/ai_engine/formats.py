"""Formatos de corte com contribuição própria (v2.4.5).

* suspense  — "O que acontece depois?": a Parte 1 para logo antes do desfecho e pergunta;
              a Parte 2 (resposta) mostra a cena inteira e só entra na fila depois da Parte 1.
* vida_real — a cena ganha uma frase do dia a dia brasileiro ("Eu quando…", "Todo pai no…").

O formato fica marcado no início do campo `reason` do corte, sem mudar o banco:
    [formato:suspense] …   [formato:resposta:<id da parte 1>] …   [formato:vida_real] …
"""
from __future__ import annotations

import random
import re

from backend.ai_engine import llm
from backend.core.logs import get_logger

log = get_logger("formats")

FORMATS = ("suspense", "vida_real")
MIN_SUSPENSE = 10.0  # cena curta demais não dá para dividir em pergunta + resposta

SUSPENSE_HOOKS = [
    "O que acontece depois? 👀",
    "Adivinha o que ele fez depois",
    "Você lembra como isso termina?",
    "Chuta aí: o que acontece agora?",
    "Ninguém espera o que vem depois",
    "O que você acha que rola agora?",
]
ANSWER_HOOKS = [
    "Parte 2: olha o que aconteceu 😂",
    "A resposta: ninguém esperava isso",
    "Parte 2: você acertou?",
    "E foi assim que terminou 😂",
]
PINNED = {
    "suspense": ["O que você acha que acontece? Chuta aí 👇 A resposta sai no próximo vídeo",
                 "Comenta seu palpite 👇 A Parte 2 já vem aí"],
    "resposta": ["Você acertou? 👇", "Alguém chutou certo? 👇"],
    "vida_real": ["Marca quem é assim 😂👇", "Quem nunca? 👇", "Manda pra quem faz isso 😂"],
}
PROMPT_HINT = {
    "suspense": "FORMATO: 'O que acontece depois?' — o vídeo PARA antes do desfecho. Não conte o final; "
                "provoque o público a dar o palpite nos comentários e avise que a Parte 2 vem a seguir.",
    "resposta": "FORMATO: Parte 2 (resposta) — mostra como a cena termina. Faça referência à Parte 1 e "
                "pergunte se a pessoa acertou o palpite.",
    "vida_real": "FORMATO: cena x vida real — a frase do vídeo liga a cena a uma situação do dia a dia "
                 "brasileiro. A legenda segue o mesmo humor e pede para marcar alguém que é assim.",
}

_TAG = re.compile(r"^\[formato:([a-z_]+)(?::(\d+))?\]\s*")


def tag(fmt: str, ref: int | None = None) -> str:
    return f"[formato:{fmt}{':' + str(ref) if ref else ''}] "


def parse(reason: str | None) -> tuple[str | None, int | None]:
    m = _TAG.match(reason or "")
    return (m.group(1), int(m.group(2)) if m.group(2) else None) if m else (None, None)


def strip(reason: str | None) -> str:
    return _TAG.sub("", reason or "")


def _segments(transcript, s: float, e: float) -> str:
    return "\n".join(f"[{x['s']:.1f}-{x['e']:.1f}] {x['text']}" for x in transcript or [] if x["e"] > s and x["s"] < e)


def _fallback_cut(s: float, e: float) -> float:
    return round(min(e - 3.0, s + max(6.0, (e - s) * 0.6)), 2)


def _ask_ai(clips: list[dict], fmts: list[str], transcript, niche: str, language: str) -> dict:
    if not transcript or not llm.configured():
        return {}
    blocks = []
    for i, (c, f) in enumerate(zip(clips, fmts)):
        blocks.append(f"CORTE {i} ({f}) {c['start']:.1f}-{c['end']:.1f}s:\n"
                      f"{_segments(transcript, c['start'], c['end']) or '(sem fala)'}")
    prompt = (
        f"Nicho: {niche}. Idioma: {language}. Para cada corte, siga o formato indicado:\n"
        "- suspense: escolha o segundo 'cut' em que o vídeo deve PARAR, logo antes do desfecho/piada final "
        "(entre início+6s e fim-3s), e escreva 'headline' = pergunta curta que provoca o palpite, sem revelar o final.\n"
        "- vida_real: escreva 'headline' = frase curta e engraçada ligando a cena a uma situação comum do dia a dia "
        "no Brasil (ex.: 'Eu quando o boleto vence', 'Todo pai no churrasco'). Tem que combinar com o que acontece "
        "na cena. Não invente fatos sobre a série.\n"
        "Máx 70 caracteres por headline.\n\n" + "\n\n".join(blocks) +
        '\n\nResponda JSON: {"cortes": [{"i": 0, "headline": "...", "cut": float ou null}]}'
    )
    try:
        res = llm.chat(prompt, temperature=0.9)
        return {int(x["i"]): x for x in res.get("cortes", []) if isinstance(x, dict) and "i" in x}
    except Exception as e:
        log.warning("IA dos formatos indisponível (%s) — usando regras", e)
        return {}


def apply(clips: list[dict], analysis: dict, niche: str = "", language: str = "pt-BR",
          start_index: int = 0) -> list[dict]:
    """Transforma os cortes sugeridos nos formatos. Um corte em suspense vira duas entradas
    (Parte 1 e resposta); a resposta traz `answer_of` = posição da Parte 1 na lista devolvida."""
    if not clips:
        return clips
    fmts = []
    for i, c in enumerate(clips):
        f = FORMATS[(start_index + i) % len(FORMATS)]
        if f == "suspense" and c["end"] - c["start"] < MIN_SUSPENSE:
            f = "vida_real"
        fmts.append(f)
    ai = _ask_ai(clips, fmts, analysis.get("transcript"), niche, language)
    rnd = random.Random()
    out: list[dict] = []
    for i, (c, f) in enumerate(zip(clips, fmts)):
        r = ai.get(i, {})
        head = str(r.get("headline") or "").strip()[:90]
        why = c.get("reason", "")
        if f == "vida_real":
            out.append({**c, "headline": head or c.get("headline", ""), "reason": tag("vida_real") + why})
            continue
        s, e = c["start"], c["end"]
        try:
            cut = float(r.get("cut"))
        except (TypeError, ValueError):
            cut = None
        if cut is None or not (s + 6 <= cut <= e - 3):
            cut = _fallback_cut(s, e)
        out.append({**c, "end": round(cut, 2), "headline": head or rnd.choice(SUSPENSE_HOOKS),
                    "reason": tag("suspense") + why})
        out.append({**c, "headline": rnd.choice(ANSWER_HOOKS), "reason": tag("resposta") + why,
                    "score": c.get("score", 0), "answer_of": len(out) - 1})
    return out


def finish_content(d: dict, fmt: str | None, platform: str) -> dict:
    """Ajusta o comentário fixado ao formato (a pergunta certa é o que faz o formato funcionar)."""
    if fmt in PINNED:
        d["pinned_comment"] = random.choice(PINNED[fmt])
        if platform != "youtube" and fmt in ("suspense", "resposta") and d.get("description"):
            extra = "A Parte 2 vem a seguir 👀" if fmt == "suspense" else "Viu a Parte 1? Tá no perfil 👆"
            if extra not in d["description"]:
                d["description"] = f"{d['description']}\n\n{extra}"
    return d
