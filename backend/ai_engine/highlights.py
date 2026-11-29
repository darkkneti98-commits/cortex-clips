"""Seleção dos melhores momentos (cortes) de um vídeo.

1. Heurística local (sempre disponível): energia do áudio, picos, densidade de cenas e fala.
2. Se houver IA configurada e transcrição, a IA reordena os candidatos pelo conteúdo
   (humor, emoção, curiosidade, impacto) e sugere um título-gancho.
Os limites dos cortes são ajustados para não interromper frases.
"""
from __future__ import annotations

import numpy as np

from backend.ai_engine import llm
from backend.core.logs import get_logger

log = get_logger("highlights")
SNAP = 3.0


def _speech_mask(transcript, n, hop):
    mask = np.zeros(n)
    for seg in transcript or []:
        a, b = int(seg["s"] / hop), int(seg["e"] / hop) + 1
        mask[max(0, a):min(n, b)] = 1
    return mask


def _boundaries(analysis):
    starts, ends = [0.0], []
    for seg in analysis.get("transcript") or []:
        starts.append(seg["s"])
        ends.append(seg["e"])
    for a, b in analysis.get("silences") or []:
        starts.append(b)
        ends.append(a)
    starts += analysis.get("scenes") or []
    ends += analysis.get("scenes") or []
    return sorted(set(round(x, 2) for x in starts)), sorted(set(round(x, 2) for x in ends))


def _snap(t, options, lo, hi):
    best = None
    for o in options:
        if lo <= o <= hi and abs(o - t) <= SNAP and (best is None or abs(o - t) < abs(best - t)):
            best = o
    return t if best is None else best


def _inside_speech(t, transcript):
    return any(seg["s"] + 0.15 < t < seg["e"] - 0.15 for seg in transcript or [])


def heuristic(analysis: dict, duration: float, targets: list[int], max_clips: int = 5) -> list[dict]:
    if duration <= 0:
        return []
    targets = sorted(t for t in targets if t > 0) or [30]
    # Vídeo curto: usa o vídeo inteiro (caso típico de memes/cortes prontos)
    if duration <= max(targets) * 1.15 or duration <= 20:
        return [{"start": 0.0, "end": round(duration, 2), "score": 1.0,
                 "reason": "Vídeo curto — usado inteiro"}]
    hop = analysis.get("hop", 0.5)
    energy = np.array(analysis.get("energy") or [0.5] * int(duration / hop))
    n = len(energy)
    speech = _speech_mask(analysis.get("transcript"), n, hop)
    scene_ts = np.array(analysis.get("scenes") or [])
    starts_opt, ends_opt = _boundaries(analysis)
    transcript = analysis.get("transcript")
    cands = []
    for target in targets:
        if target > duration:
            continue
        win = max(1, int(target / hop))
        step = max(1, int(1.0 / hop))
        for i in range(0, max(1, n - win), step):
            seg = energy[i:i + win]
            if seg.size == 0:
                continue
            t0 = i * hop
            t1 = t0 + target
            scenes_in = int(((scene_ts >= t0) & (scene_ts < t1)).sum()) if scene_ts.size else 0
            scene_rate = min(1.0, scenes_in / max(1.0, target / 4))
            sp = float(speech[i:i + win].mean()) if speech.size else 0
            hook = float(seg[: max(1, int(3 / hop))].mean())  # primeiros 3 s (gancho)
            score = 0.35 * float(seg.mean()) + 0.2 * float(np.percentile(seg, 90)) + 0.15 * scene_rate \
                + 0.15 * sp + 0.15 * hook
            cands.append((score, t0, t1, target, scenes_in, sp, hook))
    cands.sort(reverse=True)
    chosen: list[dict] = []
    for score, t0, t1, target, scenes_in, sp, hook in cands:
        s = _snap(t0, starts_opt, 0, duration)
        e = _snap(t1, ends_opt, s + target * 0.8, min(duration, s + target * 1.2))
        if _inside_speech(s, transcript) or _inside_speech(e, transcript):
            continue
        if any(not (e <= c["start"] or s >= c["end"]) for c in chosen):
            continue
        why = []
        if hook > 0.6:
            why.append("começo forte (gancho)")
        if scenes_in >= 3:
            why.append(f"{scenes_in} mudanças de cena")
        if sp > 0.6:
            why.append("fala contínua")
        part = energy[int(s / hop):int(e / hop)]
        why.append(f"energia média {float(part.mean()) if part.size else 0:.2f}")
        chosen.append({"start": round(s, 2), "end": round(min(e, duration), 2), "score": round(score, 3),
                       "reason": ", ".join(why)})
        if len(chosen) >= max_clips:
            break
    if not chosen:  # fallback: começo do vídeo
        chosen = [{"start": 0.0, "end": round(min(duration, targets[0]), 2), "score": 0.1, "reason": "Fallback"}]
    return sorted(chosen, key=lambda c: -c["score"])


def _transcript_text(transcript, limit=12000):
    lines = [f"[{s['s']:.1f}-{s['e']:.1f}] {s['text']}" for s in transcript or []]
    text = "\n".join(lines)
    return text[:limit]


def ai_rerank(analysis: dict, duration: float, candidates: list[dict], niche: str, language: str) -> list[dict]:
    """Usa IA para escolher/ajustar cortes pelo significado. Mantém os limites originais em caso de falha."""
    transcript = analysis.get("transcript")
    if not transcript or not llm.configured():
        return candidates
    if len(candidates) == 1 and candidates[0]["reason"].startswith("Vídeo curto"):
        if candidates:
            try:
                res = llm.chat(
                    f"Transcrição de um vídeo curto do nicho '{niche}':\n{_transcript_text(transcript, 4000)}\n\n"
                    f"Crie uma frase-gancho curta (máx 90 caracteres, idioma {language}) para aparecer no topo do vídeo. "
                    'Responda JSON: {"headline": "..."}', temperature=0.9)
                candidates[0]["headline"] = str(res.get("headline", ""))[:120]
            except Exception as e:
                log.warning("Gancho por IA falhou: %s", e)
        return candidates
    try:
        cand_txt = "\n".join(f"{i}: {c['start']:.1f}-{c['end']:.1f}s" for i, c in enumerate(candidates))
        res = llm.chat(
            "Você é editor de vídeos curtos virais. Analise a transcrição com tempos e os cortes candidatos. "
            f"Nicho do perfil: {niche}. Escolha os melhores cortes por humor, emoção, curiosidade ou impacto, "
            "que façam sentido sozinhos (início e fim de ideia completos). Pode ajustar início/fim em até 4 s "
            "para não cortar frases.\n\n"
            f"TRANSCRIÇÃO:\n{_transcript_text(transcript)}\n\nCANDIDATOS:\n{cand_txt}\n\n"
            f'Responda JSON: {{"clips": [{{"start": float, "end": float, "score": 0-1, "reason": "por que funciona", '
            f'"headline": "frase-gancho curta em {language}"}}]}} ordenado do melhor para o pior.',
            temperature=0.4,
        )
        out = []
        for c in res.get("clips", [])[: len(candidates)]:
            s, e = float(c["start"]), float(c["end"])
            if 0 <= s < e <= duration + 0.5 and e - s >= 5:
                out.append({"start": round(s, 2), "end": round(min(e, duration), 2),
                            "score": float(c.get("score", 0.5)), "reason": "IA: " + str(c.get("reason", ""))[:300],
                            "headline": str(c.get("headline", ""))[:120]})
        return out or candidates
    except Exception as e:
        log.warning("Reordenação por IA falhou, usando heurística: %s", e)
        return candidates


def suggest(analysis: dict, duration: float, targets: list[int], niche: str = "", language: str = "pt-BR",
            max_clips: int = 5) -> list[dict]:
    cands = heuristic(analysis, duration, targets, max_clips=max_clips + 3)
    out = ai_rerank(analysis, duration, cands, niche, language)[:max_clips]
    # Sem IA o corte sairia sem frase no topo; usa um gancho do banco (variado entre os cortes).
    from backend.ai_engine.content import pick_hook
    used: list[str] = []
    for c in out:
        if not (c.get("headline") or "").strip():
            c["headline"] = pick_hook(avoid=used)
        used.append(c["headline"])
    return out
