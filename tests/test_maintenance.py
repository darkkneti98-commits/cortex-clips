import json

import numpy as np


def test_daily_check_writes_report_without_touching_data(tmp_path, monkeypatch):
    from backend.services import maintenance as m

    monkeypatch.setattr(m, "DIR", tmp_path)
    monkeypatch.setattr(m, "REPORTS", tmp_path / "relatorios")
    monkeypatch.setattr(m, "check_dependencies", lambda r: r.add("dependências", "info", "pulado no teste"))
    checks = [m.check_database, m.check_posts, m.check_accounts, m.check_logs, m.check_environment, m.check_dependencies]
    rep = m.run(checks)
    assert rep["status"] in ("ok", "atenção", "crítico")
    areas = {c["area"] for c in rep["checks"]}
    assert {"banco", "publicação", "logs", "ambiente"} <= areas
    assert not any("A checagem falhou" in c["text"] for c in rep["checks"]), rep["checks"]
    saved = json.loads((tmp_path / "relatorios" / f"{rep['date']}.json").read_text(encoding="utf-8"))
    assert saved["version"] == rep["version"]
    assert (tmp_path / "SYSTEM_HEALTH.md").read_text(encoding="utf-8").startswith("# Saúde do sistema")


def test_log_check_groups_repeated_errors(tmp_path, monkeypatch):
    from datetime import datetime

    from backend.core import config
    from backend.services import maintenance as m

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    (tmp_path / "cortex_clips.log").write_text(
        "".join(f"{now},1 [WARNING] dme.analyze: Transcrição indisponível: open() falhou\n" for i in range(7)), encoding="utf-8")
    monkeypatch.setattr(config, "LOGS", tmp_path)
    r = m.Report()
    m.check_logs(r)
    c = r.checks[0]
    assert c["level"] == "warn" and "7x" in c["text"]


def test_check_failure_becomes_report_item(tmp_path, monkeypatch):
    from backend.services import maintenance as m

    monkeypatch.setattr(m, "DIR", tmp_path)
    monkeypatch.setattr(m, "REPORTS", tmp_path / "relatorios")

    def boom(r):
        raise RuntimeError("x")
    rep = m.run([boom])
    assert rep["status"] == "atenção" and "falhou" in rep["checks"][0]["text"]


def test_transcription_feeds_ffmpeg_audio_not_pyav(sample_video, monkeypatch):
    """faster-whisper 1.2.1 + PyAV 19 quebrava no decode interno (metadata_errors)."""
    from backend.video_engine import transcribe as tr

    seen = {}

    class Info:
        language = "pt"

    class Fake:
        def transcribe(self, audio, **kw):
            seen["audio"] = audio
            return iter([]), Info()
    monkeypatch.setattr(tr, "_get_model", lambda: Fake())
    out = tr.transcribe(sample_video)
    assert isinstance(seen["audio"], np.ndarray) and seen["audio"].dtype == np.float32
    assert abs(len(seen["audio"]) / 16000 - 40) < 1 and out["language"] == "pt"


def test_audience_reads_followers_and_shows_delta(tmp_path, monkeypatch):
    """2.3.0: seguidores (FB followers_count) e inscritos (YT) no relatório diário, só leitura."""
    import httpx

    from backend.integrations import meta, youtube
    from backend.services import maintenance as m

    calls = []

    class Resp:
        def __init__(self, data):
            self.status_code, self._d, self.text = 200, data, ""

        def json(self):
            return self._d

    def fake_get(url, params=None, headers=None, timeout=None):
        calls.append((url, params))
        if "graph.facebook.com" in url:
            assert params["fields"] == "followers_count,fan_count"
            return Resp({"followers_count": 250, "fan_count": 240, "id": "1"})
        return Resp({"items": [{"statistics": {"subscriberCount": "97", "hiddenSubscriberCount": False}}]})

    monkeypatch.setattr(httpx, "get", fake_get)
    monkeypatch.setattr(meta.httpx, "get", fake_get)
    monkeypatch.setattr(youtube.httpx, "get", fake_get)
    monkeypatch.setattr(m, "REPORTS", tmp_path)
    (tmp_path / "2000-01-01.json").write_text(json.dumps({"checks": [
        {"area": "audiência", "level": "info", "text": "x", "data": {"conta": "facebook:1", "seguidores": 245}}]}),
        encoding="utf-8")

    class Acc:
        def __init__(self, id, platform, extra):
            self.id, self.platform, self.extra = id, platform, extra

    r = m.Report()
    m._audience(r, Acc(1, "facebook", {"page_id": "1", "page_token": "t"}), "facebook 'P'", {})
    m._audience(r, Acc(2, "youtube", {}), "youtube 'C'", {"access_token": "a", "expires_at": 9e18})
    m._audience(r, Acc(3, "facebook_story", {}), "story", {})  # mesma Página: não repete
    texts = [c["text"] for c in r.checks]
    assert texts[0] == "facebook 'P': 250 seguidores (+5 desde o último relatório)."
    assert texts[1] == "youtube 'C': 97 inscritos."
    assert len(r.checks) == 2 and all(c["level"] == "info" for c in r.checks)
    assert len(calls) == 2


def test_audience_failure_is_only_info(monkeypatch, tmp_path):
    import httpx

    from backend.integrations import meta
    from backend.services import maintenance as m

    def boom(*a, **k):
        raise httpx.ConnectError("dns")
    monkeypatch.setattr(meta.httpx, "get", boom)
    monkeypatch.setattr(m, "REPORTS", tmp_path)

    class Acc:
        id, platform, extra = 1, "facebook", {"page_id": "1", "page_token": "t"}

    r = m.Report()
    m._audience(r, Acc(), "facebook 'P'", {})
    assert r.checks[0]["level"] == "info" and "ConnectError" in r.checks[0]["text"]
    assert r.status == "ok"


def test_log_check_ignores_its_own_previous_summary(tmp_path, monkeypatch):
    """O aviso '[MANUTENÇÃO] Checagem diária: atenção' da véspera não é problema novo."""
    from datetime import datetime

    from backend.core import config
    from backend.services import maintenance as m

    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    (tmp_path / "cortex_clips.log").write_text(
        f"{now},923 [WARNING] dme: [MANUTENÇÃO] Checagem diária: atenção (2 ponto(s) de atenção). Relatório em manutencao/\n"
        f"{now},100 [WARNING] dme.publisher: Métricas do post 70 indisponíveis: timeout\n", encoding="utf-8")
    monkeypatch.setattr(config, "LOGS", tmp_path)
    r = m.Report()
    m.check_logs(r)
    c = r.checks[0]
    assert "0 erro(s), 1 aviso(s)" in c["text"], c["text"]
    assert all("MANUTENÇÃO" not in t["msg"] for t in c["data"]["top"])


def test_post_failure_counts_even_if_post_was_created_days_ago():
    """Post #292 (12/11): criado em 08/11, agendado e falhado em 12/11 — o relatório dizia "nenhuma falha"."""
    from datetime import datetime, timedelta

    from backend.database.db import session_scope
    from backend.models.models import Clip, Post, Profile, Video
    from backend.services import maintenance as m

    now = datetime.utcnow()
    with session_scope() as db:
        p = Profile(name="FalhaAntiga", networks=["facebook"])
        db.add(p); db.flush()
        v = Video(profile_id=p.id, filename="a.mp4", path="/a", sha256="falha-antiga", duration=30, width=1, height=1)
        db.add(v); db.flush()
        c = Clip(video_id=v.id, profile_id=p.id, start=0, end=10, status="rendered", output_hash="fa")
        db.add(c); db.flush()
        db.add(Post(clip_id=c.id, profile_id=p.id, platform="facebook_story", status="failed", dedupe_key="falha-antiga",
                    created_at=now - timedelta(days=5), scheduled_at=now - timedelta(hours=10),
                    published_at=now - timedelta(hours=10), error="Erro no processamento do Facebook: {'video_status': 'error'}"))
        db.add(Post(clip_id=c.id, profile_id=p.id, platform="facebook", status="failed", dedupe_key="falha-velha",
                    created_at=now - timedelta(days=5), scheduled_at=now - timedelta(days=3), error="velha"))
    r = m.Report()
    m.check_posts(r)
    pub = [c for c in r.checks if c["area"] == "publicação" and "falharam" in c["text"]]
    assert pub, r.checks
    assert pub[0]["level"] in ("warn", "crit")  # o banco de teste é compartilhado com outros testes
    assert any("processamento do Facebook" in e[0] for e in pub[0]["data"]["erros"])
    assert not any("velha" in e[0] for e in pub[0]["data"]["erros"])


def test_queue_check_reports_empty_reels_even_with_stories_scheduled():
    """20/11: a conta do FB tinha Stories agendados, mas nenhum Reel a partir de 21/11 — o relatório não avisava."""
    from datetime import datetime, timedelta

    from backend.database.db import session_scope
    from backend.models.models import Account, Clip, Post, Profile, Video
    from backend.services import maintenance as m

    now = datetime.utcnow()
    with session_scope() as db:
        p = Profile(name="FilaReels", networks=["facebook"])
        db.add(p); db.flush()
        acc = Account(profile_id=p.id, platform="facebook", display_name="Pagina Fila Reels", publish_mode="api",
                      status="connected", extra={"stories": True})
        db.add(acc); db.flush()
        v = Video(profile_id=p.id, filename="f.mp4", path="/f", sha256="fila-reels", duration=30, width=1, height=1)
        db.add(v); db.flush()
        c = Clip(video_id=v.id, profile_id=p.id, start=0, end=10, status="rendered", output_hash="fr")
        db.add(c); db.flush()
        for h in range(1, 80, 4):  # Stories cobrindo os próximos 3 dias
            db.add(Post(clip_id=c.id, profile_id=p.id, account_id=acc.id, platform="facebook_story", status="scheduled",
                        dedupe_key=f"fila-reels-{h}", scheduled_at=now + timedelta(hours=h)))
    r = m.Report()
    m.check_posts(r)
    fila = [c["text"] for c in r.checks if c["area"] == "fila" and "Pagina Fila Reels" in c["text"]]
    assert any(t.startswith("facebook 'Pagina Fila Reels'") for t in fila), fila
    assert not any(t.startswith("facebook_story 'Pagina Fila Reels'") for t in fila), fila


def test_queue_check_says_when_library_is_exhausted_for_the_network():
    """21/11: fila de Reels vazia porque os 90 cortes já tinham Reel na Página; o relatório não dizia o motivo."""
    from datetime import datetime, timedelta

    from backend.database.db import session_scope
    from backend.models.models import Account, Clip, Post, Profile, Video
    from backend.services import maintenance as m

    now = datetime.utcnow()
    with session_scope() as db:
        p = Profile(name="Esgotado", networks=["facebook", "youtube"])
        db.add(p); db.flush()
        fb = Account(profile_id=p.id, platform="facebook", display_name="Pagina Esgotada", publish_mode="api",
                     status="connected", extra={})
        yt = Account(profile_id=p.id, platform="youtube", display_name="Canal Com Inedito", publish_mode="api",
                     status="connected", extra={})
        db.add_all([fb, yt]); db.flush()
        v = Video(profile_id=p.id, filename="e.mp4", path="/e", sha256="esgotado", duration=30, width=1, height=1)
        db.add(v); db.flush()
        c1 = Clip(video_id=v.id, profile_id=p.id, start=0, end=10, status="rendered", output_hash="e1")
        c2 = Clip(video_id=v.id, profile_id=p.id, start=10, end=20, status="rendered", output_hash="e2")
        db.add_all([c1, c2]); db.flush()
        for c in (c1, c2):  # os dois cortes já saíram como Reel (um repost cancelado não conta como inédito)
            db.add(Post(clip_id=c.id, profile_id=p.id, account_id=fb.id, platform="facebook", status="published",
                        dedupe_key=f"esg-fb-{c.id}", scheduled_at=now - timedelta(days=2), published_at=now - timedelta(days=2)))
        db.add(Post(clip_id=c1.id, profile_id=p.id, account_id=fb.id, platform="facebook", status="cancelled",
                    dedupe_key="esg-fb-canc", scheduled_at=now + timedelta(hours=5)))
        db.add(Post(clip_id=c1.id, profile_id=p.id, account_id=yt.id, platform="youtube", status="published",
                    dedupe_key="esg-yt-1", scheduled_at=now - timedelta(days=1), published_at=now - timedelta(days=1)))
    r = m.Report()
    m.check_posts(r)
    fila = {c["text"].split(":")[0]: c for c in r.checks if c["area"] == "fila" and "'" in c["text"]}
    reels = fila["facebook 'Pagina Esgotada'"]
    assert "importe vídeos novos" in reels["text"] and reels["data"]["cortes_ineditos"] == 0
    canal = fila["youtube 'Canal Com Inedito'"]  # c2 ainda não foi para o YouTube: fila vazia, mas há o que agendar
    assert "importe" not in canal["text"] and canal["data"]["cortes_ineditos"] == 1


def _post_for_net_test(tag, status="publishing", attempts=0, state=None):
    from datetime import datetime

    from backend.database.db import session_scope
    from backend.models.models import Clip, Post, Profile, Video

    with session_scope() as db:
        p = Profile(name=f"Rede{tag}", networks=["youtube"])
        db.add(p); db.flush()
        v = Video(profile_id=p.id, filename="r.mp4", path="/r", sha256=f"rede-{tag}", duration=30, width=1, height=1)
        db.add(v); db.flush()
        c = Clip(video_id=v.id, profile_id=p.id, start=0, end=10, status="rendered", output_hash=f"rd{tag}")
        db.add(c); db.flush()
        post = Post(clip_id=c.id, profile_id=p.id, platform="youtube", status=status, attempts=attempts,
                    dedupe_key=f"rede-{tag}", scheduled_at=datetime.utcnow(), state=state or {})
        db.add(post); db.flush()
        return post.id


def test_network_outage_does_not_spend_attempts():
    """14/11, 18/11 e 19/11: 14 posts perdidos — as 4 tentativas cabiam em ~70 min e a queda de internet durou mais."""
    import httpx

    from backend.database.db import session_scope
    from backend.models.models import Post
    from backend.services import publisher as pub

    pid = _post_for_net_test("a")
    for _ in range(10):  # bem mais que MAX_ATTEMPTS quedas seguidas
        with session_scope() as db:
            state = dict(db.get(Post, pid).state or {})
            db.get(Post, pid).status = "publishing"
        pub._handle_error(pid, None, httpx.ConnectError("[Errno 11001] getaddrinfo failed"), state)
    with session_scope() as db:
        p = db.get(Post, pid)
        assert p.status == "scheduled" and p.attempts == 0, (p.status, p.attempts)
        assert p.state.get("net_fail_since") and p.next_attempt_at > pub.utcnow()


def test_network_outage_gives_up_after_deadline():
    from datetime import timedelta

    import httpx

    from backend.database.db import session_scope
    from backend.models.models import Post
    from backend.services import publisher as pub

    old = (pub.utcnow() - timedelta(hours=pub.NET_GIVE_UP_H + 1)).isoformat()
    pid = _post_for_net_test("b", state={"net_fail_since": old})
    pub._handle_error(pid, None, httpx.ConnectTimeout("handshake timed out"), {"net_fail_since": old})
    with session_scope() as db:
        assert db.get(Post, pid).status == "failed"


def test_network_error_while_processing_keeps_processing():
    import httpx

    from backend.database.db import session_scope
    from backend.models.models import Post
    from backend.services import publisher as pub

    pid = _post_for_net_test("c", status="processing")
    pub._handle_error(pid, None, httpx.ConnectError("getaddrinfo failed"), {})
    with session_scope() as db:
        p = db.get(Post, pid)
        assert p.status == "processing" and p.attempts == 0


def test_other_errors_still_use_attempts():
    from backend.database.db import session_scope
    from backend.integrations.base import IntegrationError
    from backend.models.models import Post
    from backend.services import publisher as pub

    pid = _post_for_net_test("d")
    pub._handle_error(pid, None, IntegrationError("quota"), {})
    with session_scope() as db:
        assert db.get(Post, pid).attempts == 1
