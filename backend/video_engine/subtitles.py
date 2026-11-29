"""Gera legendas .ASS (libass) com estilos de vídeos virais, sincronizadas palavra a palavra."""
from __future__ import annotations

from pathlib import Path


def _ts(t: float) -> str:
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def ass_color(hex_color: str, alpha: int = 0) -> str:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        h = "FFFFFF"
    r, g, b = h[0:2], h[2:4], h[4:6]
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "(").replace("}", ")").replace("\n", "\\N")


def build_ass(words: list[dict], clip_start: float, clip_end: float, opts: dict, font_family: str,
              title_font: str, intro: str = "", cta: str = "", out: Path | None = None) -> str:
    style = opts.get("style", "highlight")
    size = int(opts.get("size", 64))
    pos = opts.get("position", "bottom")
    upper = bool(opts.get("uppercase", False)) or style == "viral"
    per = max(1, int(opts.get("words_per_line", 3)))
    hl = ass_color(opts.get("highlight_color", "#FFE600"))
    align, margin_v = (2, 330) if pos == "bottom" else (5, 0) if pos == "center" else (8, 260)
    if style == "viral":
        size = int(size * 1.35)
    font = title_font if style == "viral" else font_family
    outline = 6 if style == "viral" else 4
    dur = clip_end - clip_start
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Sub,{font},{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,{outline},2,{align},70,70,{margin_v},1
Style: Title,{title_font},78,&H00FFFFFF,&H00FFFFFF,&H00000000,&H96000000,-1,0,0,0,100,100,1,0,1,6,3,8,60,60,180,1
Style: Cta,{title_font},64,{hl},&H00FFFFFF,&H00000000,&H96000000,-1,0,0,0,100,100,1,0,3,4,0,2,60,60,260,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events: list[str] = []
    ws = [w for w in words if w["e"] > clip_start and w["s"] < clip_end]
    if opts.get("enabled", True) and ws:
        chunks = [ws[i:i + per] for i in range(0, len(ws), per)]
        for ci, chunk in enumerate(chunks):
            c_start = max(0.0, chunk[0]["s"] - clip_start)
            nxt = chunks[ci + 1][0]["s"] - clip_start if ci + 1 < len(chunks) else chunk[-1]["e"] - clip_start + 0.3
            c_end = min(dur, max(chunk[-1]["e"] - clip_start, min(nxt, chunk[-1]["e"] - clip_start + 0.6)))
            texts = [(w["w"].upper() if upper else w["w"]) for w in chunk]
            if style == "classic":
                events.append(f"Dialogue: 0,{_ts(c_start)},{_ts(c_end)},Sub,,0,0,0,,{_esc(' '.join(texts))}")
                continue
            for wi, w in enumerate(chunk):
                ws_ = max(c_start, w["s"] - clip_start)
                we_ = (chunk[wi + 1]["s"] - clip_start) if wi + 1 < len(chunk) else c_end
                if we_ <= ws_:
                    continue
                parts = []
                for j, t in enumerate(texts):
                    if j == wi:
                        pop = "\\fscx112\\fscy112\\t(0,90,\\fscx100\\fscy100)" if style == "viral" else ""
                        parts.append(f"{{\\c{hl}{pop}}}{_esc(t)}{{\\c&H00FFFFFF&\\fscx100\\fscy100}}")
                    else:
                        parts.append(_esc(t))
                events.append(f"Dialogue: 0,{_ts(ws_)},{_ts(we_)},Sub,,0,0,0,,{' '.join(parts)}")
    if intro:
        events.append(f"Dialogue: 1,{_ts(0)},{_ts(min(2.8, dur))},Title,,0,0,0,,{{\\fad(150,250)}}{_esc(intro)}")
    if cta and dur > 4:
        events.append(f"Dialogue: 1,{_ts(dur - 3.2)},{_ts(dur)},Cta,,0,0,0,,{{\\fad(200,0)}}{_esc(cta)}")
    text = header + "\n".join(events) + "\n"
    if out:
        out.write_text(text, encoding="utf-8")
    return text


def words_from_transcript(transcript: list[dict] | None) -> list[dict]:
    out = []
    for seg in transcript or []:
        if seg.get("words"):
            out.extend(seg["words"])
        else:  # segmentos sem palavras: divide o tempo igualmente
            toks = seg["text"].split()
            if not toks:
                continue
            step = (seg["e"] - seg["s"]) / len(toks)
            out.extend({"w": t, "s": seg["s"] + i * step, "e": seg["s"] + (i + 1) * step} for i, t in enumerate(toks))
    return out
