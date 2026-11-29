"""Regressões encontradas na auditoria v2.0."""
from datetime import datetime, timedelta

from backend.database.db import session_scope
from backend.models.models import Account, Clip, Job, Post, Profile, Video
from backend.services import jobs, publisher


def _base(name="Aud"):
    with session_scope() as db:
        p = Profile(name=name, networks=["instagram"])
        db.add(p); db.flush()
        v = Video(profile_id=p.id, filename="a.mp4", path="/a", sha256=name, duration=30, width=1, height=1)
        db.add(v); db.flush()
        c = Clip(video_id=v.id, profile_id=p.id, start=0, end=10, status="rendered", output_hash="h1")
        db.add(c); db.flush()
        return p.id, v.id, c.id


def test_cancel_before_start_restores_clip():
    pid, vid, cid = _base("Canc")
    with session_scope() as db:
        db.get(Clip, cid).status = "queued"
        j = Job(kind="render", ref_id=cid, profile_id=pid, status="queued")
        db.add(j); db.flush(); jid = j.id
    jobs.cancel(jid)
    with session_scope() as db:
        assert db.get(Clip, cid).status == "approved"
        assert db.get(Job, jid).status == "cancelled"


def test_publishing_posts_resume_after_restart():
    pid, vid, cid = _base("Resume")
    with session_scope() as db:
        p = Post(clip_id=cid, profile_id=pid, platform="instagram", scheduled_at=datetime.utcnow(),
                 status="publishing", dedupe_key="r1")
        db.add(p); db.flush(); post_id = p.id
    jobs.resume_interrupted()
    with session_scope() as db:
        assert db.get(Post, post_id).status == "scheduled"


def test_no_duplicate_post_after_rerender():
    pid, vid, cid = _base("Dup")
    with session_scope() as db:
        a = Account(profile_id=pid, platform="instagram", status="connected")
        db.add(a); db.flush(); aid = a.id
        r1 = publisher.create_posts(db, [cid], [{"platform": "instagram", "account_id": aid}],
                                    when=datetime.utcnow() + timedelta(hours=1), auto_slots=False)
        assert len(r1["created"]) == 1
        db.get(Clip, cid).output_hash = "h2"  # renderizou de novo: arquivo diferente
        r2 = publisher.create_posts(db, [cid], [{"platform": "instagram", "account_id": aid}],
                                    when=datetime.utcnow() + timedelta(hours=2), auto_slots=False)
        assert r2["created"] == [] and r2["skipped"]


def test_overview_reports_pipeline_and_attention(client):
    pid, vid, cid = _base("Over")
    with session_scope() as db:
        db.add(Post(clip_id=cid, profile_id=pid, platform="instagram", scheduled_at=datetime.utcnow(),
                    status="failed", dedupe_key="o1"))
    r = client.get(f"/api/system/overview?profile_id={pid}")
    assert r.status_code == 200
    d = r.json()
    assert d["stages"]["ready"] == 1 and d["stages"]["failed"] == 1 and d["stages"]["text_pending"] == 1
    assert any(a["page"] == "calendario" for a in d["attention"])


def test_media_head_supported(client):
    r = client.head("/media/thumbs/nao_existe.jpg")
    assert r.status_code == 404  # antes: 405 (HEAD não suportado)


def test_approved_clip_skips_second_approval():
    from backend.models.models import ClipContent
    pid, vid, cid = _base("Aprov2")
    with session_scope() as db:
        db.add(ClipContent(clip_id=cid, platform="instagram", approved=True))
        db.flush()
        r = publisher.create_posts(db, [cid], [{"platform": "instagram", "account_id": None}],
                                   when=datetime.utcnow(), auto_slots=False, require_approval=True)
        assert db.get(Post, r["created"][0]).status == "scheduled"


def test_mention_only_instagram_gets_at():
    from backend.ai_engine import content
    prof = {"name": "Família da Pesada", "username": "petergriffinn75", "niche": "Humor"}
    assert content.mention("instagram", prof) == "@petergriffinn75"
    assert content.mention("facebook", prof) == "Família da Pesada"
    fb = content.rule_based("facebook", "Oi", prof)
    assert "@" not in fb["description"] and "@" not in fb["cta"]


def test_facebook_story_publish_flow(monkeypatch, sample_video, tmp_path):
    import shutil

    import httpx

    from backend.integrations import meta, registry

    long_video = tmp_path / "longo.mp4"
    shutil.copy(sample_video, long_video)
    calls = []

    def fake_post(url, **kw):
        calls.append((url, kw.get("data", {}), len(kw.get("content") or b"")))
        req = httpx.Request("POST", url)
        if url.endswith("/video_stories") and kw["data"]["upload_phase"] == "start":
            return httpx.Response(200, json={"video_id": "S1", "upload_url": "https://rupload.facebook.com/video-upload/v25.0/S1"}, request=req)
        if "rupload" in url:
            return httpx.Response(200, json={"success": True}, request=req)
        return httpx.Response(200, json={"success": True, "post_id": "P_9"}, request=req)

    monkeypatch.setattr(meta.httpx, "post", fake_post)
    monkeypatch.setattr(meta.FacebookStories, "MAX_SECONDS", 20)  # força o corte para testar
    integ = registry.get("facebook_story")
    st = {}
    res = integ.publish({}, {"page_id": "PG", "page_token": "T"}, long_video, "x", "", st)
    assert res.status == "processing" and res.external_id == "S1" and st["story_post_id"] == "P_9"
    assert [c[1].get("upload_phase") for c in calls if c[0].endswith("/video_stories")] == ["start", "finish"]
    assert not (tmp_path / "longo_story.mp4").exists()  # arquivo temporário apagado
    assert registry.ACCOUNT_PLATFORM["facebook_story"] == "facebook"


def test_story_and_reel_same_account_both_scheduled():
    pid, vid, cid = _base("Story2")
    with session_scope() as db:
        a = Account(profile_id=pid, platform="facebook", status="connected", publish_mode="api")
        db.add(a); db.flush(); aid = a.id
        r = publisher.create_posts(db, [cid], [{"platform": "facebook", "account_id": aid},
                                              {"platform": "facebook_story", "account_id": aid}],
                                   when=datetime.utcnow() + timedelta(hours=1), auto_slots=False)
        assert len(r["created"]) == 2, r


def test_engagement_first_comment_and_replies(monkeypatch):
    import httpx

    from backend.services import engagement
    pid, vid, cid = _base("Engaj")
    with session_scope() as db:
        a = Account(profile_id=pid, platform="facebook", status="connected", publish_mode="api",
                    extra={"page_id": "PG", "page_token": "T", "auto_comment": True, "auto_reply": True})
        db.add(a); db.flush()
        p = Post(clip_id=cid, profile_id=pid, account_id=a.id, platform="facebook", status="published",
                 scheduled_at=datetime.utcnow(), published_at=datetime.utcnow(), external_id="V9", dedupe_key="eng1")
        db.add(p); db.flush(); post_id = p.id
    posted = []

    def fake_post(url, **kw):
        posted.append((url, kw["data"]["message"]))
        return httpx.Response(200, json={"id": f"c{len(posted)}"}, request=httpx.Request("POST", url))

    def fake_get(url, **kw):
        data = [{"id": "x1", "message": "kkkkkk o peter", "from": {"id": "U1"}},
                {"id": "x2", "message": "ganhe pix aqui https://golpe", "from": {"id": "U2"}},
                {"id": "x3", "message": "kkk", "from": {"id": "PG"}}]
        return httpx.Response(200, json={"data": data}, request=httpx.Request("GET", url))

    monkeypatch.setattr(engagement.httpx, "post", fake_post)
    monkeypatch.setattr(engagement.httpx, "get", fake_get)
    engagement.comment_first(post_id); engagement.reply_comments(post_id)
    assert posted[0][0].endswith("/V9/comments") and posted[0][1] in engagement.QUESTIONS
    assert [u for u, _ in posted[1:]] == [engagement.GRAPH + "/" + engagement.ver() + "/x1/comments"]  # só o comentário real
    engagement.comment_first(post_id); engagement.reply_comments(post_id)  # rodar de novo não repete nada
    assert len(posted) == 2
    with session_scope() as db:
        st = db.get(Post, post_id).state
        assert st["first_comment_id"] == "c1" and {"x1", "x2", "x3"} <= set(st["replied"])


def test_youtube_sets_custom_cover(monkeypatch, sample_video, tmp_path):
    import httpx
    from PIL import Image

    from backend.integrations import youtube
    cover = tmp_path / "capa.png"
    Image.new("RGB", (1080, 1920), (0, 0, 200)).save(cover)
    calls = []

    def fake_post(url, **kw):
        calls.append(url)
        req = httpx.Request("POST", url)
        if "uploadType" in str(kw.get("params")):
            return httpx.Response(200, headers={"Location": "https://up/1"}, request=req)
        return httpx.Response(200, json={}, request=req)

    monkeypatch.setattr(youtube.httpx, "post", fake_post)
    monkeypatch.setattr(youtube.httpx, "put", lambda url, **kw: httpx.Response(200, json={"id": "VID1"}, request=httpx.Request("PUT", url)))
    res = youtube.YouTube().publish({"access_token": "t", "expires_at": 9e12}, {}, sample_video, "x", "Título", {"cover_path": str(cover)})
    assert res.external_id == "VID1" and res.state.get("thumb_done") is True
    assert any("thumbnails/set" in u for u in calls)


def test_backfill_new_network_orders_by_performance(monkeypatch):
    from backend.models.models import MetricSnapshot
    from backend.services import pipeline
    with session_scope() as db:
        p = Profile(name="Backfill", networks=["facebook", "youtube"], mode="auto")
        db.add(p); db.flush(); pid = p.id
        fb = Account(profile_id=pid, platform="facebook", status="connected", publish_mode="api")
        yt = Account(profile_id=pid, platform="youtube", status="connected", publish_mode="api")
        db.add_all([fb, yt]); db.flush()
        ids = []
        for n, views in enumerate([10, 5000, 300]):
            v = Video(profile_id=pid, filename=f"b{n}.mp4", path="/b", sha256=f"bf{n}", duration=30, width=1, height=1)
            db.add(v); db.flush()
            c = Clip(video_id=v.id, profile_id=pid, start=0, end=10, status="rendered", output_hash=f"bh{n}")
            db.add(c); db.flush(); ids.append(c.id)
            db.add(ClipContentStub := __import__("backend.models.models", fromlist=["ClipContent"]).ClipContent(clip_id=c.id, platform="facebook"))
            post = Post(clip_id=c.id, profile_id=pid, account_id=fb.id, platform="facebook", status="published",
                        scheduled_at=datetime.utcnow(), dedupe_key=f"bk{n}")
            db.add(post); db.flush()
            db.add(MetricSnapshot(post_id=post.id, views=views))
        yt_id = yt.id
    order = []
    real = pipeline.publisher.create_posts
    def spy(db, cids, targets, **kw):
        if targets[0]["platform"] == "youtube":
            order.extend(cids)
        return real(db, cids, targets, **kw)
    monkeypatch.setattr(pipeline.publisher, "create_posts", spy)
    pipeline._step_profile(pid, "auto", {"analyze": False, "cut": False, "render": False, "content": False,
                                         "schedule": True, "publish": True}, ["facebook", "youtube"])
    assert order == [ids[1], ids[2], ids[0]]  # 5000, 300, 10 views


def test_sync_routes_reachable(client):
    with session_scope() as db:
        p = Profile(name="SyncR"); db.add(p); db.flush(); pid = p.id
    assert client.post("/api/sync/captions", json={"profile_id": pid}).status_code == 200
    assert client.post("/api/sync/covers", json={"profile_id": pid}).status_code == 200


def test_caption_without_headline_opens_with_hook():
    from backend.ai_engine import content
    r = content.rule_based("facebook", "", {"name": "Perfil X", "niche": "desenhos"})
    first = r["description"].split("\n")[0]
    assert first in content.HOOKS and first != "Perfil X"


def test_suggest_fills_missing_headlines_with_varied_hooks():
    from backend.ai_engine import highlights, content
    an = {"hop": 0.5, "energy": [0.5] * 400, "scenes": [], "transcript": None}
    out = highlights.suggest(an, 200.0, [15, 20], max_clips=4)
    hs = [c["headline"] for c in out]
    assert all(h in content.HOOKS for h in hs) and len(set(hs)) == len(hs)


def test_youtube_rule_caption_has_hook_title_and_subscribe_cta():
    from backend.ai_engine import content
    r = content.rule_based("youtube", "", {"name": "Canal X", "niche": "desenhos"})
    assert r["title"] in content.HOOKS and "Inscreva-se" in r["description"] and "Shorts" in r["hashtags"]


def test_cartoon_tags_do_not_target_children():
    """Desenho adulto marcado como infantil gera revisão mais rígida nas plataformas."""
    from backend.ai_engine import content
    for tags in content.NICHE_TAGS.values():
        assert not any(t.lower() in ("infância", "infancia", "kids", "infantil") for t in tags)


def test_tiktok_auth_uses_pkce_hex_and_sends_verifier(monkeypatch):
    import hashlib
    from urllib.parse import parse_qs, urlparse
    from backend.integrations import tiktok as tt

    monkeypatch.setattr(tt, "app_credentials", lambda p: {"client_key": "k", "client_secret": "s"})
    q = parse_qs(urlparse(tt.TikTok().auth_url("st1")).query)
    verifier = tt._VERIFIERS["st1"]
    assert q["code_challenge"][0] == hashlib.sha256(verifier.encode()).hexdigest()
    assert q["code_challenge_method"][0] == "S256" and q["redirect_uri"][0].startswith("http://localhost")
    sent = {}
    monkeypatch.setattr(tt.TikTok, "_token", lambda self, d: sent.update(d) or {"access_token": "a"})
    tt.TikTok().exchange("c", "st1")
    assert sent["code_verifier"] == verifier and "st1" not in tt._VERIFIERS


def test_tiktok_unaudited_falls_back_to_drafts(tmp_path, monkeypatch):
    from backend.integrations import tiktok as tt
    from backend.integrations.base import IntegrationError

    vid = tmp_path / "v.mp4"
    vid.write_bytes(b"0" * 1000)
    calls = []

    class R:
        def __init__(self, code=200):
            self.status_code = code
            self.text = ""

    def fake_post(url, **kw):
        calls.append(url)
        return R()

    def fake_check(r, what):
        url = calls[-1]
        if url.endswith("creator_info/query/"):
            return {"data": {"privacy_level_options": ["SELF_ONLY"]}}
        if url.endswith("/post/publish/video/init/"):
            raise IntegrationError('acesso negado (403) {"error":{"code":"unaudited_client_can_only_post_to_private_accounts"}}', retryable=False)
        if url.endswith("/inbox/video/init/"):
            return {"data": {"publish_id": "p1", "upload_url": "https://up"}}
        if url.endswith("/status/fetch/"):
            return {"data": {"status": "SEND_TO_USER_INBOX"}}
        raise AssertionError(url)

    monkeypatch.setattr(tt.httpx, "post", fake_post)
    monkeypatch.setattr(tt.httpx, "put", lambda *a, **k: R(201))
    monkeypatch.setattr(tt, "check", fake_check)
    res = tt.TikTok().publish({"access_token": "a"}, {"tiktok_post": {"privacy_level": "SELF_ONLY"}}, vid, "legenda", "t", {})
    assert res.status == "draft" and res.state["inbox"] is True
    assert any(u.endswith("/inbox/video/init/") for u in calls)


def test_tiktok_chunking_follows_tiktok_rules(tmp_path, monkeypatch):
    from backend.integrations import tiktok as tt

    bodies = []

    class R:
        status_code = 201
        text = ""

    def fake_post(url, **kw):
        if "json" in kw and "source_info" in (kw["json"] or {}):
            bodies.append(kw["json"]["source_info"])
        fake_post.last = url
        return R()

    def fake_check(r, what):
        u = fake_post.last
        if u.endswith("creator_info/query/"):
            return {"data": {"privacy_level_options": ["PUBLIC_TO_EVERYONE"]}}
        if u.endswith("/video/init/"):
            return {"data": {"publish_id": "p", "upload_url": "https://up"}}
        return {"data": {"status": "PROCESSING_UPLOAD"}}

    monkeypatch.setattr(tt.httpx, "post", fake_post)
    monkeypatch.setattr(tt.httpx, "put", lambda *a, **k: R())
    monkeypatch.setattr(tt, "check", fake_check)
    vid = tmp_path / "v.mp4"
    vid.write_bytes(b"0" * 19_000_000)  # o caso real que falhou: 19 MB
    tt.TikTok().publish({"access_token": "a"}, {"tiktok_post": {"privacy_level": "PUBLIC_TO_EVERYONE"}}, vid, "c", "t", {})
    assert bodies[-1] == {"source": "FILE_UPLOAD", "video_size": 19_000_000, "chunk_size": 19_000_000, "total_chunk_count": 1}
