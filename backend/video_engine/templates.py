"""Templates visuais (Pillow): post estilo "tweet", PNG personalizado, faixa de título.

Toda a composição é calculada em 1080x1920 e depois escalada para a qualidade de saída.
"""
from __future__ import annotations

import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from backend.video_engine import fonts

W, H = 1080, 1920

DEFAULT_PARAMS = {
    "layout": "post",           # post | png | blur | crop
    "quality": "1080",          # 480 | 720 | 1080
    "bg_color": "#FFFFFF",
    "text_color": "#0F1419",
    "sub_color": "#536471",
    "display_name": "",
    "handle": "",
    "verified": True,
    "show_avatar": True,
    "headline": "",             # texto padrão quando o corte não tem frase própria
    "headline_size": 46,
    "offset_y": 0,              # deslocamento vertical do vídeo (px em 1080x1920)
    "video_scale": 100,         # % da largura
    "fill_mode": "fit",         # fit (moldura) | fill (sem bordas, preenche a área)
    "fill_ratio": "4:5",        # proporção da área no modo fill
    "png_path": "",
    "png_box": None,            # {"x","y","w","h"} — vazio = detectar área transparente
    "subtitles": {"enabled": True, "style": "highlight", "position": "bottom", "size": 64, "uppercase": False,
                  "words_per_line": 3, "highlight_color": "#FFE600"},
    "logo": {"enabled": False, "position": "top-right", "size": 14, "opacity": 0.85},
    "intro_text": "",
    "cta_text": "",
    "audio": {"enhance": True, "denoise": True, "music_path": "", "music_volume": 0.15, "mute_original": False},
    "effects": {"fade": True, "zoom": "none", "face_tracking": True},
    "blur_strength": 30,
    "default_cover": "",        # capa padrão de todos os Reels (quando o vídeo não tem capa própria)
    "use_cover": True,
}


def merge(params: dict | None) -> dict:
    out = {**DEFAULT_PARAMS}
    for k, v in (params or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = {**out[k], **v}
        elif v is not None:
            out[k] = v
    return out


def _font(kind: str, size: int):
    p = fonts.find(kind)
    return ImageFont.truetype(str(p), size) if p else ImageFont.load_default()


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, max_w: int) -> list[str]:
    lines: list[str] = []
    for para in (text or "").split("\n"):
        words, cur = para.split(), ""
        for w in words:
            test = (cur + " " + w).strip()
            if draw.textlength(test, font=font) <= max_w:
                cur = test
            else:
                if cur:
                    lines.append(cur)
                cur = w
        lines.append(cur)
    return [line for line in lines if line is not None]


def _avatar(logo: str | None, size: int, color: str) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, size - 1, size - 1), fill=255)
    if logo and Path(logo).exists():
        img = ImageOps.fit(Image.open(logo).convert("RGBA"), (size, size))
    else:
        img = Image.new("RGBA", (size, size), color)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.paste(img, (0, 0), mask)
    return out


def _badge(size: int) -> Image.Image:
    b = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(b)
    d.ellipse((0, 0, size - 1, size - 1), fill="#1D9BF0")
    s = size
    d.line([(s * .28, s * .52), (s * .44, s * .68), (s * .74, s * .34)], fill="white", width=max(2, s // 8))
    return b


def video_size(aspect: float, p: dict, max_h: int = H - 120) -> tuple[int, int]:
    """Tamanho do vídeo dentro do template (aspect = largura/altura do recorte), sem distorcer."""
    vw = int(W * max(30, min(100, p.get("video_scale", 100))) / 100)
    if p.get("fill_mode") == "fill":
        a, _, b = str(p.get("fill_ratio", "4:5")).partition(":")
        r = float(a) / float(b or 1)
    else:
        r = max(aspect, 0.2)
    vh = vw / r
    if vh > max_h:  # vídeo alto demais: reduz a largura mantendo a proporção
        vh = max_h
        vw = vh * r
    return int(vw) // 2 * 2, int(vh) // 2 * 2


def render_post(p: dict, aspect: float, headline: str, logo: str | None, out_png: Path) -> dict:
    """Template estilo post (cabeçalho com avatar/nome/@ e frase). Retorna a caixa do vídeo."""
    img = Image.new("RGBA", (W, H), p["bg_color"])
    d = ImageDraw.Draw(img)
    pad = 60
    name_f, handle_f = _font("bold", 44), _font("regular", 36)
    head_f = _font("regular", int(p.get("headline_size", 46)))
    av = 116
    text = headline or p.get("headline") or ""
    lines = _wrap(d, text, head_f, W - 2 * pad) if text else []
    line_h = int(head_f.size * 1.28)
    header_h = (av if p.get("show_avatar", True) else 90) + (24 + len(lines) * line_h if lines else 0)
    vw, vh = video_size(aspect, p, max_h=H - header_h - 34 - 80)
    gap = 34
    total = header_h + gap + vh
    top = max(40, (H - total) // 2) + int(p.get("offset_y", 0))
    top = max(20, min(top, H - total - 20)) if total < H else 20
    x = pad
    if p.get("show_avatar", True):
        img.alpha_composite(_avatar(logo, av, p.get("text_color", "#000")), (pad, top))
        x = pad + av + 26
    name = p.get("display_name") or "Seu Perfil"
    d.text((x, top + 14), name, font=name_f, fill=p["text_color"])
    if p.get("verified", True):
        nx = x + int(d.textlength(name, font=name_f)) + 12
        img.alpha_composite(_badge(40), (nx, top + 20))
    handle = p.get("handle") or ""
    if handle:
        d.text((x, top + 66), "@" + handle.lstrip("@"), font=handle_f, fill=p.get("sub_color", "#536471"))
    y = top + (av if p.get("show_avatar", True) else 90) + 24
    for ln in lines:
        d.text((pad, y), ln, font=head_f, fill=p["text_color"])
        y += line_h
    vy = top + header_h + gap
    vx = (W - vw) // 2
    img.convert("RGB").save(out_png)
    return {"x": vx, "y": vy // 2 * 2, "w": vw, "h": vh, "png_under": str(out_png), "png_over": None}


def detect_hole(png: Image.Image) -> dict | None:
    alpha = png.getchannel("A")
    hole = alpha.point(lambda a: 255 if a < 16 else 0)
    bbox = hole.getbbox()
    if not bbox:
        return None
    x0, y0, x1, y1 = bbox
    if (x1 - x0) * (y1 - y0) < W * H * 0.05:
        return None
    return {"x": x0, "y": y0, "w": (x1 - x0) // 2 * 2, "h": (y1 - y0) // 2 * 2}


def render_png(p: dict, aspect: float, out_png: Path) -> dict:
    src = Image.open(p["png_path"]).convert("RGBA")
    png = ImageOps.fit(src, (W, H)) if abs(src.width / src.height - W / H) > 0.01 else src.resize((W, H))
    box = p.get("png_box") or detect_hole(png)
    if box:  # vídeo por baixo, PNG com "janela" transparente por cima
        png.save(out_png)
        return {"x": box["x"], "y": box["y"], "w": box["w"], "h": box["h"], "png_under": None,
                "png_over": str(out_png), "cover": True}
    vw, vh = video_size(aspect, p)
    vy = (H - vh) // 2 + int(p.get("offset_y", 0))
    png.convert("RGB").save(out_png)
    return {"x": (W - vw) // 2, "y": max(0, min(H - vh, vy)) // 2 * 2, "w": vw, "h": vh,
            "png_under": str(out_png), "png_over": None}


def headline_overlay(text: str, out_png: Path, y: int = 230, color: str = "#FFFFFF", size: int = 58) -> str | None:
    """Faixa de título (para layouts blur/crop)."""
    if not text:
        return None
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    f = _font("impact", size)
    lines = _wrap(d, text.upper(), f, W - 140)
    lh = int(size * 1.2)
    total = len(lines) * lh + 40
    box = Image.new("RGBA", (W - 80, total), (0, 0, 0, 165))
    box = box.filter(ImageFilter.GaussianBlur(0))
    img.alpha_composite(box, (40, y - 20))
    for i, ln in enumerate(lines):
        tw = d.textlength(ln, font=f)
        d.text(((W - tw) / 2, y + i * lh), ln, font=f, fill=color, stroke_width=3, stroke_fill="#000000")
    img.save(out_png)
    return str(out_png)


def preview(p: dict, aspect: float, headline: str, logo: str | None, frame: Path | None, out: Path) -> Path:
    """Gera uma prévia estática (JPG) do template com um quadro do vídeo."""
    p = merge(p)
    tmp = out.with_suffix(".tpl.png")
    layout = p["layout"]
    canvas = Image.new("RGB", (W, H), "#000000")
    fr = Image.open(frame).convert("RGB") if frame and frame.exists() else None
    if layout in ("post", "png") and (layout == "post" or p.get("png_path")):
        box = render_post(p, aspect, headline, logo, tmp) if layout == "post" else render_png(p, aspect, tmp)
        if box.get("png_under"):
            canvas.paste(Image.open(box["png_under"]).convert("RGB"), (0, 0))
        if fr:
            canvas.paste(ImageOps.fit(fr, (box["w"], box["h"])) if p.get("fill_mode") == "fill" or box.get("cover")
                         else fr.resize((box["w"], box["h"])), (box["x"], box["y"]))
        else:
            ph = Image.new("RGB", (box["w"], box["h"]), "#1b1f1b")
            dd = ImageDraw.Draw(ph)
            dd.rectangle((4, 4, box["w"] - 5, box["h"] - 5), outline="#39FF14", width=4)
            msg = "SEU VÍDEO FICARÁ AQUI"
            ff = _font("bold", 48)
            dd.text(((box["w"] - dd.textlength(msg, font=ff)) / 2, box["h"] / 2 - 24), msg, font=ff, fill="#39FF14")
            canvas.paste(ph, (box["x"], box["y"]))
        if box.get("png_over"):
            ov = Image.open(box["png_over"]).convert("RGBA")
            canvas = canvas.convert("RGBA")
            canvas.alpha_composite(ov)
            canvas = canvas.convert("RGB")
    else:
        if fr:
            bg = ImageOps.fit(fr, (W, H)).filter(ImageFilter.GaussianBlur(p.get("blur_strength", 30)))
            canvas.paste(bg if layout == "blur" else ImageOps.fit(fr, (W, H)), (0, 0))
            if layout == "blur":
                vw, vh = video_size(aspect, p)
                canvas.paste(fr.resize((vw, vh)), ((W - vw) // 2, (H - vh) // 2 + int(p.get("offset_y", 0))))
        if headline:
            hp = headline_overlay(headline, tmp)
            if hp:
                c = canvas.convert("RGBA")
                c.alpha_composite(Image.open(hp))
                canvas = c.convert("RGB")
    canvas.thumbnail((540, 960))
    canvas.save(out, quality=88)
    tmp.unlink(missing_ok=True)
    return out


__all__ = ["merge", "render_post", "render_png", "headline_overlay", "preview", "video_size", "DEFAULT_PARAMS",
           "textwrap"]
