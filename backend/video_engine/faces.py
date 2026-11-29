"""Rastreamento de rostos (OpenCV) para enquadramento inteligente no modo recorte 9:16."""
from __future__ import annotations

from pathlib import Path

from backend.core.logs import get_logger

log = get_logger("faces")


def track_centers(path: str | Path, start: float, end: float, every: float = 1.0) -> list[tuple[float, float]]:
    """Lista (tempo relativo, centro_x normalizado 0..1) do maior rosto em cada amostra."""
    try:
        import cv2
    except Exception:
        return []
    cascade_path = Path(getattr(cv2, "data", None).haarcascades if hasattr(cv2, "data") else "") / "haarcascade_frontalface_default.xml"
    if not cascade_path.exists():
        return []
    det = cv2.CascadeClassifier(str(cascade_path))
    cap = cv2.VideoCapture(str(path))
    out: list[tuple[float, float]] = []
    t = start
    while t < end:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, frame = cap.read()
        if not ok:
            break
        h, w = frame.shape[:2]
        scale = 480 / max(w, 1)
        small = cv2.resize(frame, (int(w * scale), int(h * scale)))
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        faces = det.detectMultiScale(gray, 1.15, 5, minSize=(24, 24))
        if len(faces):
            x, y, fw, fh = max(faces, key=lambda f: f[2] * f[3])
            out.append((round(t - start, 2), (x + fw / 2) / small.shape[1]))
        t += every
    cap.release()
    return out


def smooth(points: list[tuple[float, float]], alpha: float = 0.35) -> list[tuple[float, float]]:
    if not points:
        return []
    res, cur = [], points[0][1]
    for t, x in points:
        cur = cur + alpha * (x - cur)
        res.append((t, round(cur, 4)))
    return res


def crop_x_expr(points: list[tuple[float, float]], crop_w_expr: str = "ow") -> str:
    """Expressão FFmpeg para o x do crop interpolando linearmente os centros detectados."""
    if not points:
        return f"(iw-{crop_w_expr})/2"
    pts = points[:60]
    expr = f"{pts[-1][1]}"
    for (t0, x0), (t1, x1) in reversed(list(zip(pts, pts[1:]))):
        lerp = f"({x0}+({x1}-{x0})*(t-{t0})/{max(t1 - t0, 0.01)})"
        expr = f"if(lt(t,{t1}),{lerp},{expr})"
    expr = f"if(lt(t,{pts[0][0]}),{pts[0][1]},{expr})"
    return f"max(0,min(iw-{crop_w_expr},({expr})*iw-{crop_w_expr}/2))"
