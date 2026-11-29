"""v2.4.4: YouTube só recebe cortes curtos e não reagenda o que foi cancelado."""
from datetime import datetime

from backend.database.db import session_scope
from backend.models.models import Account, Clip, Post, Profile, Video
from backend.services import pipeline


def test_fits_limits_youtube_only():
    assert pipeline.fits("youtube", 29.9)
    assert not pipeline.fits("youtube", 90.6)
    assert pipeline.fits("facebook", 90.6)


def _setup():
    with session_scope() as db:
        prof = Profile(name="YT limite", networks=["facebook", "youtube"], mode="auto")
        db.add(prof); db.flush()
        v = Video(profile_id=prof.id, filename="v.mp4", path="v.mp4", sha256="x" * 64, status="analyzed")
        db.add(v); db.flush()
        fb = Account(profile_id=prof.id, platform="facebook", status="connected", publish_mode="api")
        yt = Account(profile_id=prof.id, platform="youtube", status="connected", publish_mode="api")
        db.add_all([fb, yt]); db.flush()
        short = Clip(video_id=v.id, profile_id=prof.id, start=0, end=20, status="rendered")
        long_ = Clip(video_id=v.id, profile_id=prof.id, start=0, end=90, status="rendered")
        cancelled = Clip(video_id=v.id, profile_id=prof.id, start=0, end=15, status="rendered")
        db.add_all([short, long_, cancelled]); db.flush()
        for c in (short, long_, cancelled):  # todos já foram para o Facebook
            db.add(Post(profile_id=prof.id, clip_id=c.id, account_id=fb.id, platform="facebook", status="published",
                          scheduled_at=datetime.utcnow(), dedupe_key=f"t-fb-{c.id}"))
        db.add(Post(profile_id=prof.id, clip_id=cancelled.id, account_id=yt.id, platform="youtube", status="cancelled",
                      scheduled_at=datetime.utcnow(), dedupe_key=f"t-yt-{cancelled.id}"))
        return prof.id, yt.id, short.id, long_.id, cancelled.id


def test_backfill_skips_long_and_cancelled(monkeypatch):
    pid, yt, short, long_, cancelled = _setup()
    calls = []
    monkeypatch.setattr(pipeline.publisher, "create_posts",
                        lambda db, cids, targets, require_approval=False: calls.append((list(cids), targets)) or {"created": []})
    monkeypatch.setattr(pipeline, "generate_content", lambda *a, **k: 0)
    pipeline._step_profile(pid, "auto", {"analyze": False, "render": False, "content": False, "schedule": True}, ["facebook", "youtube"])
    yt_cids = [c for cids, t in calls for c in cids if t[0]["platform"] == "youtube"]
    assert short in yt_cids
    assert long_ not in yt_cids
    assert cancelled not in yt_cids
