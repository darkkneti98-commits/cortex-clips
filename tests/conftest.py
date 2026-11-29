import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
_tmp = tempfile.mkdtemp(prefix="dme_test_")
os.environ.setdefault("CORTEX_RELAY_URL", "off")
os.environ["DATABASE_URL"] = f"sqlite:///{Path(_tmp, 'test.db').as_posix()}"

from backend.core import config  # noqa: E402
from backend.database.db import init_db  # noqa: E402

init_db()


@pytest.fixture(scope="session")
def sample_video(tmp_path_factory) -> Path:
    """Vídeo sintético 16:9 de 40 s com áudio variando (gerado pelo FFmpeg)."""
    out = tmp_path_factory.mktemp("media") / "amostra.mp4"
    subprocess.run([config.FFMPEG, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=40",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=40",
                    "-af", "volume='if(between(t,12,22),1,0.05)':eval=frame",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(out)], check=True)
    return out


@pytest.fixture()
def client():
    from fastapi.testclient import TestClient

    from backend.main import app

    with TestClient(app, base_url="http://localhost") as c:
        c.headers["X-DME-Token"] = config.ACCESS_TOKEN
        yield c
