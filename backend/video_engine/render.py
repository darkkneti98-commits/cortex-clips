"""Motor de renderização: monta o filtro FFmpeg (9:16, template, legenda, logo, áudio) e gera o MP4."""
from __future__ import annotations

import shutil
import uuid
from pathlib import Path
from typing import Callable

from backend.core import config
from backend.core.logs import get_logger
from backend.video_engine import faces, fonts, subtitles, templates
from backend.video_engine.ffmpeg import run_with_progress

log = get_logger("render")
QUALITY = {"480": (480, 854), "720": (720, 1280), "1080": (1080, 1920)}
W, H = templates.W, templates.H


def _logo_xy(pos: str, margin: int = 40) -> str:
    return {"top-left": f"{margin}:{margin}", "top-right": f"W-w-{margin}:{margin}",
            "bottom-left": f"{margin}:H-h-{margin}", "bottom-right": f"W-w-{margin}:H-h-{margin}"}.get(pos, f"W-w-{margin}:{margin}")


def build_command(src: str, start: float, end: float, meta: dict, params: dict, headline: str,
                  logo: str | None, words: list[dict], out_path: Path, workdir: Path) -> tuple[list[str], float]:
    p = templates.merge(params)
    dur = round(max(0.5, end - start), 3)
    ow, oh = QUALITY.get(str(p.get("quality", "1080")), QUALITY["1080"])
    aspect = (meta.get("width") or 16) / max(1, meta.get("height") or 9)
    layout = p["layout"]
    if layout == "png" and not (p.get("png_path") and Path(p["png_path"]).exists()):
        layout = "post"
    inputs: list[str] = ["-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", src]
    n = 1
    fc: list[str] = []
    ov_headline = None

    if layout in ("post", "png"):
        tpl = workdir / "tpl.png"
        box = templates.render_post(p, aspect, headline, logo, tpl) if layout == "post" else templates.render_png(p, aspect, tpl)
        if box.get("png_under"):
            inputs += ["-loop", "1", "-t", f"{dur:.3f}", "-i", box["png_under"]]
            fc.append(f"[{n}:v]scale={W}:{H},setsar=1[bg]")
            n += 1
        else:
            fc.append(f"color=c=black:s={W}x{H}:d={dur:.3f}[bg]")
        bw, bh = box["w"], box["h"]
        if p.get("fill_mode") == "fill" or box.get("cover"):
            fc.append(f"[0:v]scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},setsar=1[fg]")
        else:
            fc.append(f"[0:v]scale={bw}:{bh},setsar=1[fg]")
        fc.append(f"[bg][fg]overlay={box['x']}:{box['y']}:shortest=1[c0]")
        last = "c0"
        if box.get("png_over"):
            inputs += ["-loop", "1", "-t", f"{dur:.3f}", "-i", box["png_over"]]
            fc.append(f"[{n}:v]scale={W}:{H},format=rgba[ov];[{last}][ov]overlay=0:0:shortest=1[c1]")
            n += 1
            last = "c1"
    elif layout == "blur":
        vw, vh = templates.video_size(aspect, p)
        vy = max(0, min(H - vh, (H - vh) // 2 + int(p.get("offset_y", 0)))) // 2 * 2
        b = int(p.get("blur_strength", 30))
        fc.append("[0:v]split[a][b]")
        fc.append(f"[a]scale={W // 4}:{H // 4}:force_original_aspect_ratio=increase,crop={W // 4}:{H // 4},"
                  f"boxblur={max(2, b // 3)}:2,scale={W}:{H},eq=brightness=-0.06,setsar=1[bg]")
        fc.append(f"[b]scale={vw}:{vh},setsar=1[fg]")
        fc.append(f"[bg][fg]overlay=(W-w)/2:{vy}[c0]")
        last = "c0"
        ov_headline = headline
    else:  # crop 9:16 com rastreamento de rosto
        src_w, src_h = meta.get("width") or 1920, meta.get("height") or 1080
        if src_w / src_h > 9 / 16:
            cw = int(src_h * 9 / 16) // 2 * 2
            xexpr = f"(iw-{cw})/2"
            if p["effects"].get("face_tracking", True):
                pts = faces.smooth(faces.track_centers(src, start, end, every=1.0))
                if pts:
                    xexpr = faces.crop_x_expr(pts, str(cw))
            fc.append(f"[0:v]crop={cw}:ih:x='{xexpr}':y=0,scale={W}:{H},setsar=1[c0]")
        else:
            ch = int(src_w * 16 / 9) // 2 * 2
            fc.append(f"[0:v]crop=iw:{ch}:0:(ih-{ch})/2,scale={W}:{H},setsar=1[c0]")
        last = "c0"
        ov_headline = headline

    zoom = p["effects"].get("zoom", "none")
    if zoom in ("slow", "punch") and layout in ("crop", "blur"):
        amt = 0.12 if zoom == "slow" else 0.25
        fc.append(f"[{last}]scale=w='{W}*(1+{amt}*t/{dur})':h='{H}*(1+{amt}*t/{dur})':eval=frame,"
                  f"crop={W}:{H}[z]")
        last = "z"

    if ov_headline:
        hp = templates.headline_overlay(ov_headline, workdir / "headline.png")
        if hp:
            inputs += ["-loop", "1", "-t", f"{dur:.3f}", "-i", hp]
            fc.append(f"[{n}:v]format=rgba[hl];[{last}][hl]overlay=0:0:shortest=1[h]")
            n += 1
            last = "h"

    lg = p.get("logo", {})
    if lg.get("enabled") and logo and Path(logo).exists():
        inputs += ["-loop", "1", "-t", f"{dur:.3f}", "-i", logo]
        lw = int(W * max(4, min(40, lg.get("size", 14))) / 100)
        op = max(0.1, min(1.0, float(lg.get("opacity", 0.85))))
        fc.append(f"[{n}:v]scale={lw}:-1,format=rgba,colorchannelmixer=aa={op}[lg];"
                  f"[{last}][lg]overlay={_logo_xy(lg.get('position', 'top-right'))}:shortest=1[l]")
        n += 1
        last = "l"

    # Legendas / intro / CTA via libass (fontes copiadas para a pasta de trabalho)
    sub_opts = p.get("subtitles", {})
    has_text = (sub_opts.get("enabled") and words) or p.get("intro_text") or p.get("cta_text")
    if has_text:
        fdir = workdir / "fonts"
        fdir.mkdir(exist_ok=True)
        f_reg, f_imp = fonts.find("bold"), fonts.find("impact")
        for f in {f_reg, f_imp}:
            if f:
                shutil.copy(f, fdir / f.name)
        subtitles.build_ass(words if sub_opts.get("enabled") else [], start, end, sub_opts,
                            fonts.family(f_reg), fonts.family(f_imp), p.get("intro_text", ""), p.get("cta_text", ""),
                            out=workdir / "subs.ass")
        fc.append(f"[{last}]subtitles=subs.ass:fontsdir=fonts[s]")
        last = "s"

    cover = meta.get("cover")
    if cover and Path(cover).exists() and p.get("use_cover", True):
        # capa enviada pelo usuário ocupa os primeiros quadros: as redes usam o 1º quadro como capa
        inputs += ["-loop", "1", "-t", "0.2", "-i", cover]
        fc.append(f"[{n}:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},setsar=1,format=yuv420p[cov];"
                  f"[{last}][cov]overlay=0:0:enable='lt(t,0.1)':eof_action=pass[cv]")
        n += 1
        last = "cv"

    post = []
    if p["effects"].get("fade", True) and dur > 2:
        # sem fade de entrada: o 1º quadro (template + frase) vira a capa nas redes
        post.append(f"fade=t=out:st={dur - 0.35:.3f}:d=0.35")
    post.append(f"scale={ow}:{oh}:flags=lanczos,fps=30,format=yuv420p")
    fc.append(f"[{last}]{','.join(post)}[vout]")

    # ---------- Áudio ----------
    a = p.get("audio", {})
    music = a.get("music_path")
    music_ok = bool(music and Path(music).exists())
    use_orig = meta.get("has_audio", True) and not a.get("mute_original")
    achains = []
    if use_orig:
        chain = ["aresample=48000"]
        if a.get("denoise", True):
            chain.append("highpass=f=70,afftdn=nf=-25")
        if a.get("enhance", True):
            chain.append("loudnorm=I=-14:TP=-1.5:LRA=11")
        fc.append(f"[0:a]{','.join(chain)}[ao]")
        achains.append("ao")
    if music_ok:
        inputs += ["-stream_loop", "-1", "-t", f"{dur:.3f}", "-i", music]
        vol = max(0.0, min(1.0, float(a.get("music_volume", 0.15)))) if use_orig else 0.9
        fc.append(f"[{n}:a]aresample=48000,volume={vol}[am]")
        n += 1
        achains.append("am")
    if not achains:
        inputs += ["-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
        fc.append(f"[{n}:a]anull[asil]")
        n += 1
        achains.append("asil")
    amix = f"[{achains[0]}][{achains[1]}]amix=inputs=2:duration=first:dropout_transition=0:normalize=0" \
        if len(achains) == 2 else f"[{achains[0]}]anull"
    afade = f",afade=t=in:st=0:d=0.25,afade=t=out:st={max(0, dur - 0.4):.3f}:d=0.4" if p["effects"].get("fade", True) and dur > 2 else ""
    fc.append(f"{amix}{afade},aformat=sample_rates=48000:channel_layouts=stereo[aout]")

    cmd = [*inputs, "-filter_complex", ";".join(fc), "-map", "[vout]", "-map", "[aout]",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-profile:v", "high",
           "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
           "-movflags", "+faststart", "-map_metadata", "-1", "-t", f"{dur:.3f}", str(out_path)]
    return cmd, dur


def render_clip(src: str, start: float, end: float, meta: dict, params: dict, headline: str, logo: str | None,
                words: list[dict], out_path: Path, on_progress: Callable[[float], None] | None = None,
                cancel: Callable[[], bool] | None = None) -> Path:
    workdir = config.TEMP / f"job_{uuid.uuid4().hex[:10]}"
    workdir.mkdir(parents=True, exist_ok=True)
    try:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        cmd, dur = build_command(src, start, end, meta, params, headline, logo, words, out_path.resolve(), workdir)
        log.info("Render %s (%.1fs) -> %s", Path(src).name, dur, out_path.name)
        run_with_progress(cmd, dur, on_progress, cwd=workdir, cancel=cancel)
        return out_path
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
