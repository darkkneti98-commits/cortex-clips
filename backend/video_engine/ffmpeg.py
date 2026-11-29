"""Utilitários FFmpeg/FFprobe: metadados, miniaturas, hash e execução com progresso."""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from typing import Callable

from backend.core import config

_NO_WINDOW = 0x08000000 if os.name == "nt" else 0  # evita janelas pretas no Windows


class FFmpegError(RuntimeError):
    pass


def require() -> None:
    if not config.FFMPEG or not config.FFPROBE:
        raise FFmpegError("FFmpeg não encontrado. Rode INSTALAR.bat ou coloque o ffmpeg em tools/ffmpeg/bin.")


def run(args: list[str], cwd: str | Path | None = None, timeout: int | None = None) -> subprocess.CompletedProcess:
    require()
    proc = subprocess.run(
        args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=timeout, creationflags=_NO_WINDOW,
    )
    if proc.returncode != 0:
        raise FFmpegError(proc.stderr[-2000:])
    return proc


def probe(path: str | Path) -> dict:
    require()
    out = run([config.FFPROBE, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)]).stdout
    data = json.loads(out or "{}")
    v = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    a = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    if not v:
        raise FFmpegError("Arquivo sem faixa de vídeo")
    w, h = int(v.get("width", 0)), int(v.get("height", 0))
    rot = 0
    for sd in v.get("side_data_list", []) or []:
        if "rotation" in sd:
            rot = abs(int(sd["rotation"]))
    if rot in (90, 270):
        w, h = h, w
    num, _, den = (v.get("avg_frame_rate") or "0/1").partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 0
    dur = float(data.get("format", {}).get("duration") or v.get("duration") or 0)
    return {"duration": dur, "width": w, "height": h, "fps": round(fps, 3), "has_audio": a is not None,
            "codec": v.get("codec_name"), "aspect": round(w / h, 4) if h else 0}


def sha256_file(path: str | Path, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(chunk):
            h.update(b)
    return h.hexdigest()


def _dhash_at(path: str | Path, at: float) -> int | None:
    require()
    proc = subprocess.run([config.FFMPEG, "-v", "error", "-ss", f"{max(0, at):.2f}", "-i", str(path), "-frames:v", "1",
                           "-vf", "scale=9:8:flags=area,format=gray", "-f", "rawvideo", "-"],
                          capture_output=True, creationflags=_NO_WINDOW, timeout=60)
    px = proc.stdout
    if len(px) < 72:
        return None
    bits = 0
    for y in range(8):
        for x in range(8):
            bits = (bits << 1) | (1 if px[y * 9 + x] > px[y * 9 + x + 1] else 0)
    return bits


def fingerprint(path: str | Path, duration: float) -> str | None:
    """Impressão visual: dHash de 3 quadros (20%, 50%, 80%). Reconhece o mesmo vídeo baixado de novo,
    com outro nome ou recomprimido."""
    hs = [_dhash_at(path, duration * f) for f in (0.2, 0.5, 0.8)]
    if any(h is None for h in hs):
        return None
    return ",".join(f"{h:016x}" for h in hs)


def similar(fp_a: str | None, fp_b: str | None, max_bits: int = 10) -> bool:
    if not fp_a or not fp_b:
        return False
    a, b = fp_a.split(","), fp_b.split(",")
    return len(a) == len(b) and all(bin(int(x, 16) ^ int(y, 16)).count("1") <= max_bits for x, y in zip(a, b))


def thumbnail(src: str | Path, dst: str | Path, at: float = 1.0, width: int = 360) -> str:
    run([config.FFMPEG, "-y", "-v", "error", "-ss", f"{max(0, at):.2f}", "-i", str(src), "-frames:v", "1",
         "-vf", f"scale={width}:-2", "-q:v", "4", str(dst)])
    return str(dst)


_TIME = re.compile(r"out_time_ms=(\d+)")


def run_with_progress(args: list[str], duration: float, on_progress: Callable[[float], None] | None = None,
                      cwd: str | Path | None = None, cancel: Callable[[], bool] | None = None) -> None:
    """Executa ffmpeg lendo o progresso (-progress pipe:1)."""
    require()
    full = [config.FFMPEG, "-y", "-hide_banner", "-nostats", "-progress", "pipe:1", *args]
    proc = subprocess.Popen(full, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            encoding="utf-8", errors="replace", creationflags=_NO_WINDOW)
    err_tail: list[str] = []

    import threading

    def _drain():
        for line in proc.stderr:  # type: ignore[union-attr]
            err_tail.append(line)
            if len(err_tail) > 60:
                err_tail.pop(0)

    t = threading.Thread(target=_drain, daemon=True)
    t.start()
    for line in proc.stdout:  # type: ignore[union-attr]
        if cancel and cancel():
            proc.kill()
            raise FFmpegError("Cancelado")
        m = _TIME.search(line)
        if m and duration > 0 and on_progress:
            on_progress(min(0.999, int(m.group(1)) / 1_000_000 / duration))
    proc.wait()
    t.join(timeout=2)
    if proc.returncode != 0:
        raise FFmpegError("".join(err_tail)[-2500:])
    if on_progress:
        on_progress(1.0)
