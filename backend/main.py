"""DARK MEDIA ENGINE — ponto de entrada (FastAPI)."""
from __future__ import annotations

import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from sqlalchemy.orm import Session

from backend.api import affiliate, instagram, integrations, library, profiles, publishing, system
from backend.core import config
from backend.core.logs import jarvis
from backend.core.security import require_token
from backend.database.db import get_db, init_db
from backend.models.models import Clip, Profile, Video
from backend.scheduler import scheduler
from backend.services import jobs


def _cleanup_temp() -> None:
    now = time.time()
    for p in config.TEMP.glob("*"):
        try:
            if p.is_file() and now - p.stat().st_mtime > 3600:
                p.unlink()
        except OSError:
            pass


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    jobs.resume_interrupted()
    _cleanup_temp()
    jarvis("Conexão de render estável estabelecida.", source="SISTEMA")
    jarvis("Módulos de processamento detectados com sucesso." if config.FFMPEG
           else "FFmpeg NÃO encontrado — rode INSTALAR.bat", "info" if config.FFMPEG else "error", "J.A.R.V.I.S.")
    scheduler.start()
    yield
    scheduler.stop()


app = FastAPI(title="DARK MEDIA ENGINE", version=config.VERSION, lifespan=lifespan,
              dependencies=[Depends(require_token)])

from fastapi.middleware.trustedhost import TrustedHostMiddleware  # noqa: E402
from urllib.parse import urlparse  # noqa: E402

_hosts = ["localhost", "127.0.0.1"] + ([urlparse(config.PUBLIC_BASE_URL).hostname] if config.PUBLIC_BASE_URL else [])
app.add_middleware(TrustedHostMiddleware, allowed_hosts=_hosts)  # bloqueia DNS rebinding
app.add_middleware(
    CORSMiddleware,
    allow_origins=[],
    allow_origin_regex=r"^(http://(localhost|127\.0\.0\.1)(:\d+)?|chrome-extension://[a-p]{32})$",
    allow_methods=["*"], allow_headers=["*"],
)


@app.exception_handler(Exception)
async def unhandled(_req: Request, exc: Exception):
    jarvis(f"Erro interno: {exc}", "error", "API")
    return JSONResponse({"detail": f"Erro interno: {exc}"}, status_code=500)


for r in (profiles.router, library.router, publishing.router, integrations.router, system.router, instagram.router,
          affiliate.router):
    app.include_router(r)


# ------------------------------------------------------------------ mídia
@app.api_route("/media/cover/{name}", methods=["GET", "HEAD"])
def media_cover(name: str):
    p = config.COVERS / Path(name).name
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p, headers={"Cache-Control": "max-age=3600"})


@app.api_route("/media/thumbs/{name}", methods=["GET", "HEAD"])
def media_thumb(name: str):
    p = (config.THUMBS / Path(name).name)
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(p, headers={"Cache-Control": "max-age=3600"})


@app.api_route("/media/logo/{pid}", methods=["GET", "HEAD"])
def media_logo(pid: int, db: Session = Depends(get_db)):
    p = db.get(Profile, pid)
    if not p or not p.logo_path or not Path(p.logo_path).exists():
        raise HTTPException(404)
    return FileResponse(p.logo_path)


@app.api_route("/media/clip/{cid}", methods=["GET", "HEAD"])
def media_clip(cid: int, download: bool = False, db: Session = Depends(get_db)):
    c = db.get(Clip, cid)
    if not c or not c.output_path or not Path(c.output_path).exists():
        raise HTTPException(404)
    return FileResponse(c.output_path, media_type="video/mp4",
                        filename=f"corte_{cid}.mp4" if download else None)


@app.api_route("/media/video/{vid}", methods=["GET", "HEAD"])
def media_video(vid: int, db: Session = Depends(get_db)):
    v = db.get(Video, vid)
    if not v or not Path(v.path).exists():
        raise HTTPException(404)
    return FileResponse(v.path)


# ------------------------------------------------------------------ interface
def _index() -> HTMLResponse:
    idx = config.FRONTEND_DIST / "index.html"
    if not idx.exists():
        return HTMLResponse("<h1 style='font-family:monospace'>Interface não compilada. Rode scripts/build_frontend.bat</h1>")
    html = idx.read_text(encoding="utf-8").replace("%%DME_TOKEN%%", config.ACCESS_TOKEN)
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


@app.get("/afiliados", include_in_schema=False)
def affiliate_page() -> HTMLResponse:
    html = (Path(__file__).parent / "api" / "affiliate_page.html").read_text(encoding="utf-8")
    return HTMLResponse(html.replace("%%DME_TOKEN%%", config.ACCESS_TOKEN), headers={"Cache-Control": "no-store"})


@app.get("/{full_path:path}", include_in_schema=False)
def spa(full_path: str):
    if full_path.startswith(("api/", "media/")):
        raise HTTPException(404)
    f = (config.FRONTEND_DIST / full_path).resolve()
    if full_path and f.is_file() and config.FRONTEND_DIST.resolve() in f.parents:
        return FileResponse(f)
    return _index()


def _port_free(port: int) -> bool:
    import socket

    import os

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        if os.name != "nt":  # igual ao uvicorn: conexões antigas em TIME_WAIT não contam como "porta ocupada"
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind((config.HOST, port))
            return True
        except OSError:
            return False


def _is_dme(port: int) -> bool:
    import httpx

    try:
        r = httpx.get(f"http://127.0.0.1:{port}/api/system/status", timeout=1.5)
        return r.status_code == 200 and "speed_per_min" in r.json()
    except Exception:
        return False


def _save_port(port: int) -> None:
    """Grava a nova porta no .env para ela continuar a mesma nas próximas vezes (OAuth depende dela)."""
    env = config.ENV_FILE
    lines = env.read_text(encoding="utf-8").splitlines() if env.exists() else []
    found = False
    for i, line in enumerate(lines):
        if line.startswith("DME_PORT="):
            lines[i], found = f"DME_PORT={port}", True
    if not found:
        lines.append(f"DME_PORT={port}")
    env.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _open_browser_when_ready(port: int) -> None:
    import threading
    import webbrowser

    def wait():
        for _ in range(60):
            if _is_dme(port):
                webbrowser.open(f"http://localhost:{port}")
                return
            time.sleep(0.5)

    threading.Thread(target=wait, daemon=True).start()


def run() -> None:
    import uvicorn

    port = config.PORT
    if _is_dme(port):
        print(f"  [OK] Ja esta em execucao em http://localhost:{port} - abrindo o navegador")
        import webbrowser

        webbrowser.open(f"http://localhost:{port}")
        return
    if not _port_free(port):
        new = next((p for p in range(port + 1, port + 200) if _port_free(p) and not _is_dme(p)), None)
        if new is None:
            raise SystemExit(f"Nenhuma porta livre entre {port} e {port + 200}. Defina DME_PORT no .env.")
        print(f"  [!] Porta {port} ocupada por outro programa. Usando a porta {new} (salva no .env).")
        _save_port(new)
        config.PORT = port = new
    print(f"  [OK] Aplicativo em http://localhost:{port}")
    if "--no-browser" not in sys.argv:
        _open_browser_when_ready(port)
    uvicorn.run(app, host=config.HOST, port=port, log_level="warning")


if __name__ == "__main__":
    run()
