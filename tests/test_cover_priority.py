"""v2.4.10: a capa padrão do template vale para todos os cortes."""
from types import SimpleNamespace

from backend.services.jobs import pick_cover


def test_default_cover_wins_by_default(tmp_path):
    padrao = tmp_path / "padrao.jpg"; padrao.write_bytes(b"x")
    v = SimpleNamespace(cover_path=str(tmp_path / "cena.jpg"))
    assert pick_cover(v, {"default_cover": str(padrao)}) == str(padrao)


def test_video_mode_keeps_old_behavior(tmp_path):
    padrao = tmp_path / "padrao.jpg"; padrao.write_bytes(b"x")
    v = SimpleNamespace(cover_path="cena.jpg")
    assert pick_cover(v, {"default_cover": str(padrao), "cover_mode": "video"}) == "cena.jpg"


def test_fallbacks(tmp_path):
    v = SimpleNamespace(cover_path="cena.jpg")
    assert pick_cover(v, {}) == "cena.jpg"                                    # sem capa padrão
    assert pick_cover(v, {"default_cover": str(tmp_path / "sumiu.jpg")}) == "cena.jpg"  # arquivo apagado
    assert pick_cover(None, {}) is None
