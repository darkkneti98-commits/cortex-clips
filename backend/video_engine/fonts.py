"""Localiza fontes TrueType no Windows/Linux para Pillow e libass."""
from __future__ import annotations

import os
from pathlib import Path

from backend.core import config

CANDIDATES = {
    "bold": ["arialbd.ttf", "segoeuib.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"],
    "regular": ["arial.ttf", "segoeui.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"],
    "impact": ["impact.ttf", "ariblk.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"],
    "mono": ["consola.ttf", "DejaVuSansMono.ttf"],
}
FAMILY = {"arialbd.ttf": "Arial", "arial.ttf": "Arial", "segoeuib.ttf": "Segoe UI", "segoeui.ttf": "Segoe UI",
          "impact.ttf": "Impact", "ariblk.ttf": "Arial Black", "DejaVuSans-Bold.ttf": "DejaVu Sans",
          "DejaVuSans.ttf": "DejaVu Sans", "LiberationSans-Bold.ttf": "Liberation Sans",
          "LiberationSans-Regular.ttf": "Liberation Sans", "consola.ttf": "Consolas", "DejaVuSansMono.ttf": "DejaVu Sans Mono"}

_DIRS = [config.ROOT / "config" / "fonts", Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts",
         Path("/usr/share/fonts/truetype/dejavu"), Path("/usr/share/fonts/truetype/liberation"),
         Path("/usr/share/fonts/truetype"), Path("/System/Library/Fonts/Supplemental")]


def find(kind: str = "bold") -> Path | None:
    for name in CANDIDATES.get(kind, CANDIDATES["bold"]):
        for d in _DIRS:
            p = d / name
            if p.exists():
                return p
    return None


def family(path: Path | None) -> str:
    return FAMILY.get(path.name, "Arial") if path else "Arial"
