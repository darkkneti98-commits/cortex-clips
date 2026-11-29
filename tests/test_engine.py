"""Testes do motor de vídeo, IA local (heurística), legendas, agenda e inteligência."""
from datetime import datetime, timedelta, timezone

from backend.ai_engine import content, highlights, intelligence
from backend.database.db import session_scope
from backend.models.models import Clip, MetricSnapshot, Post, Profile, Video
from backend.services import publisher
from backend.video_engine import analyze, ffmpeg, render, subtitles, templates


def test_probe_and_thumbnail(sample_video, tmp_path):
    m = ffmpeg.probe(sample_video)
    assert m["width"] == 640 and m["height"] == 360 and m["has_audio"]
    assert 39 < m["duration"] < 41
    t = ffmpeg.thumbnail(sample_video, tmp_path / "t.jpg")
    assert (tmp_path / "t.jpg").stat().st_size > 1000 and t


def test_analysis_finds_loud_section(sample_video):
    a = analyze.analyze(sample_video, 40, transcribe=False)
    assert len(a["energy"]) >= 70
    clips = highlights.heuristic(a, 40, [10], max_clips=1)
    c = clips[0]
    assert 9 <= c["end"] - c["start"] <= 12.5
    assert c["start"] >= 9 and c["end"] <= 25, c  # deve achar o trecho alto (12–22 s)


def test_short_video_used_whole():
    clips = highlights.heuristic({"energy": [0.5] * 30, "hop": 0.5}, 15, [30])
    assert clips == [{"start": 0.0, "end": 15, "score": 1.0, "reason": "Vídeo curto — usado inteiro"}]


def test_subtitles_highlight_and_bounds():
    words = [{"w": "olá", "s": 10.0, "e": 10.4}, {"w": "mundo", "s": 10.5, "e": 11.0}, {"w": "fora", "s": 30, "e": 31}]
    ass = subtitles.build_ass(words, 10, 20, {"style": "highlight"}, "Arial", "Impact", intro="OI", cta="SIGA")
    assert "Dialogue" in ass and "fora" not in ass
    assert "\\c&H0000E6FF" in ass  # amarelo (#FFE600) em BGR
    assert "OI" in ass and "SIGA" in ass


def test_template_never_distorts_vertical_video():
    w, h = templates.video_size(9 / 16, templates.merge({}), max_h=1400)
    assert h <= 1400 and abs(w / h - 9 / 16) < 0.01


def test_render_all_layouts(sample_video, tmp_path):
    meta = ffmpeg.probe(sample_video)
    words = [{"w": "teste", "s": 1.0, "e": 1.5}, {"w": "legenda", "s": 1.6, "e": 2.2}]
    for layout in ("post", "blur", "crop"):
        out = tmp_path / f"{layout}.mp4"
        render.render_clip(str(sample_video), 0, 4, meta, {"layout": layout, "quality": "480", "cta_text": "SIGA"},
                           "Frase de teste", None, words, out)
        m = ffmpeg.probe(out)
        assert (m["width"], m["height"]) == (480, 854) and m["has_audio"], layout
        assert 3.8 < m["duration"] < 4.3


def test_rule_based_content_respects_limits():
    for p in content.LIMITS:
        d = content.rule_based(p, "Frase " * 100, {"name": "X", "username": "x", "niche": "Humor e memes"})
        assert len(content.compose_caption(d, p)) <= content.LIMITS[p]["desc"]
        assert len(d["hashtags"]) <= content.LIMITS[p]["tags"]
        assert d["source"] == "regra"


def _profile_with_clip(db, h="hash1"):
    p = Profile(name="Teste", username="t", preferred_hours=[12, 18, 21], posts_per_day=2, mode="manual")
    db.add(p)
    db.flush()
    v = Video(profile_id=p.id, filename="a.mp4", path="/x", sha256=h, duration=30, width=1080, height=1920)
    db.add(v)
    db.flush()
    c = Clip(video_id=v.id, profile_id=p.id, start=0, end=30, status="rendered", output_hash=h, output_path="/x")
    db.add(c)
    db.flush()
    return p, c


def test_dedupe_blocks_same_video_same_account():
    with session_scope() as db:
        p, c = _profile_with_clip(db, "dup1")
        r1 = publisher.create_posts(db, [c.id], [{"platform": "instagram", "account_id": None}])
        r2 = publisher.create_posts(db, [c.id], [{"platform": "instagram", "account_id": None}])
        r3 = publisher.create_posts(db, [c.id], [{"platform": "tiktok", "account_id": None}])
    assert len(r1["created"]) == 1 and not r2["created"] and r2["skipped"] and len(r3["created"]) == 1


def test_slots_respect_per_day_and_explore_without_data():
    with session_scope() as db:
        p, _ = _profile_with_clip(db, "slots1")
        slots = intelligence.next_slots(db, p, 6)
        intel = intelligence.analyze(db, p.id)
    assert len(slots) == 6 and not intel["confident"] and intel["best_hours"] == []
    from datetime import timezone as _tz
    per_day = {}
    for s in slots:
        day = s["at"].replace(tzinfo=_tz.utc).astimezone(intelligence.TZ).date()
        per_day[day] = per_day.get(day, 0) + 1
    assert max(per_day.values()) <= 2
    assert all(s["basis"] in ("hipótese", "teste") for s in slots)


def test_intelligence_needs_minimum_sample():
    with session_scope() as db:
        p, c = _profile_with_clip(db, "intel1")
        base = datetime(2026, 10, 5, 21, 0, tzinfo=timezone.utc).replace(tzinfo=None)  # 18h BRT
        for i in range(4):
            post = Post(clip_id=c.id, profile_id=p.id, platform="instagram", status="published",
                        scheduled_at=base + timedelta(days=i), published_at=base + timedelta(days=i),
                        dedupe_key=f"intel-{i}")
            db.add(post)
            db.flush()
            db.add(MetricSnapshot(post_id=post.id, views=1000 + i, likes=50))
        lone = Post(clip_id=c.id, profile_id=p.id, platform="instagram", status="published",
                    scheduled_at=base + timedelta(hours=-9), published_at=base + timedelta(hours=-9), dedupe_key="intel-x")
        db.add(lone)
        db.flush()
        db.add(MetricSnapshot(post_id=lone.id, views=99999))
        db.flush()
        res = intelligence.analyze(db, p.id)
    assert res["posts_measured"] == 5
    assert res["best_hours"] == [18]  # o horário com 1 post viral NÃO vira "melhor" (amostra pequena)
