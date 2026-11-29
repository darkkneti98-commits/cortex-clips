"""Garante que o frontend não volte para versões com falhas conhecidas (PostCSS/Vite)."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _ver(s: str) -> tuple:
    return tuple(int(p) for p in s.lstrip("^~").split("."))


def test_frontend_build_tools_are_patched():
    pkg = json.loads((ROOT / "frontend" / "package.json").read_text(encoding="utf-8"))
    dev = pkg["devDependencies"]
    # PostCSS < 8.5.33: GHSA-qx2v-qp2m-jg93, GHSA-6g55-p6wh-862q, GHSA-fxqj-rqcc-2cmp, GHSA-r28c-9q8g-f849
    assert _ver(dev["postcss"]) >= (8, 5, 33)
    assert _ver(dev["postcss"])[0] == 8
    # Vite: última da linha 5 (sem trocar versão principal)
    assert _ver(dev["vite"]) >= (5, 4, 21)
    assert _ver(dev["vite"])[0] == 5


def test_lockfile_matches_package_json():
    lock = json.loads((ROOT / "frontend" / "package-lock.json").read_text(encoding="utf-8"))
    pk = lock["packages"]
    assert pk["node_modules/postcss"]["version"] == "8.5.33"
    assert pk["node_modules/vite"]["version"] == "5.4.21"


def test_built_interface_present():
    index = (ROOT / "frontend" / "dist" / "index.html").read_text(encoding="utf-8")
    for ref in [l.split('"')[1] for l in index.split() if l.startswith(("src=", "href=")) and "/assets/" in l]:
        assert (ROOT / "frontend" / "dist" / ref.lstrip("/")).exists(), ref
