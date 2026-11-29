"""Transcrição local com faster-whisper (gratuito, roda no seu PC).

O modelo é baixado automaticamente do HuggingFace na primeira vez (small ≈ 460 MB).
"""
from __future__ import annotations

import threading
from pathlib import Path

from backend.core import config

_model = None
_lock = threading.Lock()


def _get_model():
    global _model
    with _lock:
        if _model is None:
            from faster_whisper import WhisperModel

            device = config.WHISPER_DEVICE
            if device == "auto":
                try:
                    import ctranslate2

                    device = "cuda" if ctranslate2.get_cuda_device_count() > 0 else "cpu"
                except Exception:
                    device = "cpu"
            compute = "float16" if device == "cuda" else "int8"
            _model = WhisperModel(config.WHISPER_MODEL, device=device, compute_type=compute,
                                  download_root=str(config.ROOT / "storage" / "models"))
        return _model


def _audio_16k(path: str | Path):
    """Decodifica o áudio com o FFmpeg do app (16 kHz mono float32).

    Não usa o decodificador interno do faster-whisper: ele chama av.open(metadata_errors=...),
    argumento removido no PyAV 19 — com PyAV novo TODA transcrição falhava.
    """
    import subprocess

    import numpy as np

    from backend.video_engine.ffmpeg import _NO_WINDOW, require

    require()
    proc = subprocess.run(
        [config.FFMPEG, "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
        capture_output=True, creationflags=_NO_WINDOW,
    )
    if proc.returncode != 0 or not proc.stdout:
        raise RuntimeError("FFmpeg não conseguiu extrair o áudio: " + proc.stderr.decode(errors="ignore")[:200])
    return np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0


def transcribe(path: str | Path, language: str | None = None) -> dict:
    model = _get_model()
    audio = _audio_16k(path)
    segments, info = model.transcribe(audio, language=language, word_timestamps=True, vad_filter=True)
    out = []
    for s in segments:
        words = [{"w": w.word.strip(), "s": round(w.start, 2), "e": round(w.end, 2)} for w in (s.words or []) if w.word.strip()]
        out.append({"s": round(s.start, 2), "e": round(s.end, 2), "text": s.text.strip(), "words": words})
    return {"segments": out, "language": info.language}
