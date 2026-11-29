"""Análise do vídeo: mudanças de cena, energia do áudio, silêncios e fala."""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Callable

import numpy as np

from backend.core import config
from backend.core.logs import get_logger
from backend.video_engine.ffmpeg import _NO_WINDOW, require

log = get_logger("analyze")
SR = 16000
HOP = 0.5  # resolução da curva de energia (segundos)


def detect_scenes(path: str | Path, threshold: float = 27.0) -> list[float]:
    """Retorna os instantes (s) onde há corte de cena (PySceneDetect / ContentDetector)."""
    try:
        from scenedetect import ContentDetector, detect

        scenes = detect(str(path), ContentDetector(threshold=threshold), show_progress=False)
        return [round(s[0].get_seconds(), 2) for s in scenes[1:]]
    except Exception as e:  # pragma: no cover - depende do codec
        log.warning("Detecção de cenas falhou: %s", e)
        return []


def load_audio(path: str | Path) -> np.ndarray:
    require()
    proc = subprocess.run(
        [config.FFMPEG, "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
        capture_output=True, creationflags=_NO_WINDOW,
    )
    if proc.returncode != 0 or not proc.stdout:
        return np.zeros(0, dtype=np.float32)
    return np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0


def energy_curve(audio: np.ndarray) -> list[float]:
    """RMS em dB a cada HOP segundos, normalizado 0..1."""
    if audio.size == 0:
        return []
    hop = int(SR * HOP)
    n = audio.size // hop
    if n == 0:
        return []
    frames = audio[: n * hop].reshape(n, hop)
    rms = np.sqrt(np.mean(frames ** 2, axis=1) + 1e-10)
    db = 20 * np.log10(rms)
    lo, hi = np.percentile(db, 5), np.percentile(db, 99)
    norm = np.clip((db - lo) / max(hi - lo, 1e-6), 0, 1)
    return [round(float(x), 3) for x in norm]


def silences(curve: list[float], thr: float = 0.12, min_len: float = 0.5) -> list[tuple[float, float]]:
    out, start = [], None
    for i, v in enumerate(curve + [1.0]):
        t = i * HOP
        if v < thr and start is None:
            start = t
        elif v >= thr and start is not None:
            if t - start >= min_len:
                out.append((round(start, 2), round(t, 2)))
            start = None
    return out


def analyze(path: str | Path, duration: float, transcribe: bool = True,
            on_step: Callable[[str, float], None] | None = None) -> dict:
    step = on_step or (lambda *_: None)
    step("Detectando mudanças de cena", 0.1)
    scenes = detect_scenes(path)
    step("Medindo energia do áudio", 0.35)
    curve = energy_curve(load_audio(path))
    result: dict = {"scenes": scenes, "energy": curve, "hop": HOP, "silences": silences(curve),
                    "transcript": None, "language": None}
    if transcribe:
        step("Transcrevendo falas (Whisper)", 0.5)
        try:
            from backend.video_engine.transcribe import transcribe as _tr

            tr = _tr(path)
            result["transcript"], result["language"] = tr["segments"], tr["language"]
        except Exception as e:
            log.warning("Transcrição indisponível: %s", e)
            result["transcript_error"] = str(e)[:300]
    step("Análise concluída", 1.0)
    return result
