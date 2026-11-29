"""v2.4.5: formatos "O que acontece depois?" (suspense + resposta) e "cena x vida real"."""
from datetime import timedelta

from backend.ai_engine import content, formats
from backend.database.db import session_scope
from backend.models.models import Account, Clip, Post, Profile, Video
from backend.services import pipeline, publisher


def test_tag_roundtrip():
    assert formats.parse(formats.tag("resposta", 42) + "IA: boa cena") == ("resposta", 42)
    assert formats.parse("sem formato") == (None, None)
    assert formats.strip(formats.tag("vida_real") + "motivo") == "motivo"


def test_apply_alternates_and_splits_suspense(monkeypatch):
    monkeypatch.setattr(formats.llm, "configured", lambda: False)
    clips = [{"start": 0, "end": 20, "headline": "a", "reason": "r1", "score": .9},
             {"start": 30, "end": 50, "headline": "b", "reason": "r2", "score": .8}]
    out = formats.apply(clips, {"transcript": []}, start_index=0)
    assert [formats.parse(c["reason"])[0] for c in out] == ["suspense", "resposta", "vida_real"]
    p1, p2 = out[0], out[1]
    assert p1["end"] < 20 and p1["end"] - p1["start"] >= 6      # a Parte 1 para antes do fim
    assert p2["start"] == 0 and p2["end"] == 20 and p2["answer_of"] == 0  # a resposta mostra a cena inteira
    assert p1["headline"] in formats.SUSPENSE_HOOKS


def test_short_scene_is_not_split(monkeypatch):
    monkeypatch.setattr(formats.llm, "configured", lambda: False)
    out = formats.apply([{"start": 0, "end": 8, "headline": "x", "reason": ""}], {}, start_index=0)
    assert len(out) == 1 and formats.parse(out[0]["reason"])[0] == "vida_real"


def test_ai_cut_is_respected_when_valid(monkeypatch):
    monkeypatch.setattr(formats.llm, "configured", lambda: True)
    monkeypatch.setattr(formats.llm, "chat", lambda *a, **k: {"cortes": [{"i": 0, "headline": "E agora, Peter?", "cut": 13.5}]})
    out = formats.apply([{"start": 0, "end": 20, "reason": ""}], {"transcript": [{"s": 0, "e": 20, "text": "oi"}]})
    assert out[0]["end"] == 13.5 and out[0]["headline"] == "E agora, Peter?"


def test_pinned_comment_follows_format(monkeypatch):
    monkeypatch.setattr(content.llm, "configured", lambda: False)
    r = content.generate(["youtube", "facebook"], "O que acontece depois?", {"name": "P"}, "", formats.tag("suspense") + "x")
    assert r["youtube"]["pinned_comment"] in formats.PINNED["suspense"]
    assert "Parte 2" in r["facebook"]["description"]


def _setup():
    with session_scope() as db:
        prof = Profile(name="Formatos", networks=["facebook"], mode="auto")
        db.add(prof); db.flush()
        v = Video(profile_id=prof.id, filename="f.mp4", path="f.mp4", sha256="f" * 64, status="analyzed")
        db.add(v); db.flush()
        fb = Account(profile_id=prof.id, platform="facebook", status="connected", publish_mode="api")
        db.add(fb); db.flush()
        p1 = Clip(video_id=v.id, profile_id=prof.id, start=0, end=12, status="rendered", reason=formats.tag("suspense"))
        db.add(p1); db.flush()
        p2 = Clip(video_id=v.id, profile_id=prof.id, start=0, end=20, status="rendered",
                  reason=formats.tag("resposta", p1.id))
        db.add(p2); db.flush()
        return prof.id, fb.id, p1.id, p2.id


def test_answer_waits_for_part1_and_follows_it(monkeypatch):
    pid, fb, p1, p2 = _setup()
    monkeypatch.setattr(pipeline, "generate_content", lambda *a, **k: 0)
    flags = {"analyze": False, "render": False, "content": False, "schedule": True, "publish": True}
    pipeline._step_profile(pid, "auto", flags, ["facebook"])
    with session_scope() as db:
        assert db.query(Post).filter(Post.clip_id == p1).count() == 1
        assert db.query(Post).filter(Post.clip_id == p2).count() == 0  # ainda não: a Parte 1 acabou de entrar
    pipeline._step_profile(pid, "auto", flags, ["facebook"])
    with session_scope() as db:
        a = db.query(Post).filter(Post.clip_id == p1).one()
        b = db.query(Post).filter(Post.clip_id == p2).one()
        assert b.scheduled_at - a.scheduled_at == timedelta(hours=2)
        assert (b.state or {}).get("slot_basis") == "parte2"
