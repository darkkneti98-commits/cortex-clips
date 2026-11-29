"""Piloto automático: importa → analisa → corta → renderiza → gera textos → agenda (→ publica).

Modos por perfil:
* manual — nada acontece sozinho.
* semi   — a IA prepara tudo; as publicações ficam aguardando sua aprovação.
* auto   — a IA prepara e agenda; publica sozinha se a etapa "publish" estiver ligada.
Cada etapa pode ser ligada/desligada em profile.pipeline.
"""
from __future__ import annotations

from backend.ai_engine import content as content_ai
from backend.ai_engine import formats
from backend.core.logs import get_logger, jarvis
from backend.database.db import session_scope
from backend.models.models import Account, Clip, ClipContent, Post, Profile, Video
from backend.services import jobs, publisher, settings

log = get_logger("pipeline")

# Duração máxima por rede. No YouTube, trechos longos de conteúdo de terceiros costumam ser bloqueados pelo
# Content ID e Shorts acima de ~35 s quase não são distribuídos; os de 15–30 s são os que rendem.
MAX_DURATION = {"youtube": 30.0}


def fits(platform: str, duration: float) -> bool:
    lim = MAX_DURATION.get(platform)
    return lim is None or duration <= lim


def generate_content(clip_id: int, platforms: list[str] | None = None, overwrite: bool = False) -> int:
    with session_scope() as db:
        clip = db.get(Clip, clip_id)
        prof = db.get(Profile, clip.profile_id)
        video = db.get(Video, clip.video_id)
        plats = platforms or [n for n in (prof.networks or []) if n in content_ai.LIMITS] or ["instagram", "tiktok", "youtube"]
        existing = {c.platform: c for c in clip.contents}
        if not overwrite:
            plats = [p for p in plats if p not in existing or not existing[p].approved and existing[p].source != "manual"]
        transcript = " ".join(s["text"] for s in ((video.analysis or {}).get("transcript") or [])
                              if s["e"] > clip.start and s["s"] < clip.end)
        prev = [c.description[:120] for c in db.query(ClipContent).join(Clip).filter(Clip.profile_id == prof.id)
                .order_by(ClipContent.id.desc()).limit(8).all()]
        pdict = {"name": prof.name, "username": prof.username, "niche": prof.niche, "category": prof.category,
                 "strategy": prof.strategy, "language": prof.language}
        headline, reason = clip.headline, clip.reason
    if not plats:
        return 0
    res = content_ai.generate(plats, headline, pdict, transcript, reason, prev)
    with session_scope() as db:
        for p, d in res.items():
            row = db.query(ClipContent).filter(ClipContent.clip_id == clip_id, ClipContent.platform == p).first()
            if not row:
                row = ClipContent(clip_id=clip_id, platform=p)
                db.add(row)
            for k in ("title", "description", "hashtags", "keywords", "cta", "cover_text", "pinned_comment", "source"):
                setattr(row, k, d.get(k, getattr(row, k)))
            row.approved = False
    return len(res)


def run_autopilot() -> None:
    if settings.get("kill_switch"):
        return
    with session_scope() as db:
        profiles = [(p.id, p.mode, dict(p.pipeline or {}), list(p.networks or []))
                    for p in db.query(Profile).filter(Profile.active.is_(True), Profile.mode != "manual").all()]
    for pid, mode, flags, networks in profiles:
        try:
            _step_profile(pid, mode, flags, networks)
        except Exception as e:
            log.exception("Autopiloto perfil %s", pid)
            jarvis(f"Autopiloto perfil {pid}: {e}", "error", "AUTOPILOTO")


def _performance(db, clip_ids: list[int]) -> dict[int, int]:
    """Maior número de views que cada corte já teve em qualquer rede (última medição de cada post)."""
    from backend.models.models import MetricSnapshot

    best: dict[int, int] = {}
    rows = db.query(Post.clip_id, MetricSnapshot.views).join(MetricSnapshot, MetricSnapshot.post_id == Post.id).filter(
        Post.clip_id.in_(clip_ids or [-1])).all()
    for cid, views in rows:
        best[cid] = max(best.get(cid, 0), int(views or 0))
    return best


def _step_profile(pid: int, mode: str, flags: dict, networks: list[str]) -> None:
    with session_scope() as db:
        used_videos = {vid for (vid,) in db.query(Clip.video_id).filter(Clip.profile_id == pid, Clip.status == "rendered")}
        to_analyze = [v.id for v in db.query(Video).filter(Video.profile_id == pid, Video.status == "imported").limit(10)
                      if v.id not in used_videos and not v.clips][:3]
        to_render = [c.id for c in db.query(Clip).filter(Clip.profile_id == pid, Clip.status.in_(["suggested", "approved"]))
                     .order_by(Clip.score.desc()).limit(60) if c.video_id not in used_videos][:30]
        rendered = [c.id for c in db.query(Clip).filter(Clip.profile_id == pid, Clip.status == "rendered")]
        no_content = [cid for cid in rendered if not db.query(ClipContent).filter(ClipContent.clip_id == cid).first()]
        posted = {p.clip_id for p in db.query(Post).filter(Post.profile_id == pid, Post.status != "cancelled",
                                                          Post.platform != "facebook_story")}
        # "O que acontece depois?": a resposta (Parte 2) só entra depois que a Parte 1 tem post
        part1 = {c.id: formats.parse(c.reason)[1] for c in db.query(Clip).filter(Clip.id.in_(rendered or [-1]))
                 if formats.parse(c.reason)[0] == "resposta"}
        to_schedule = [cid for cid in rendered if cid not in posted and (cid not in part1 or part1[cid] in posted)]
        storied = {p.clip_id for p in db.query(Post).filter(Post.profile_id == pid, Post.status != "cancelled",
                                                           Post.platform == "facebook_story")}
        story_accounts = [a.id for a in db.query(Account).filter(Account.profile_id == pid, Account.status == "connected",
                                                                 Account.platform == "facebook", Account.publish_mode == "api")
                          if (a.extra or {}).get("stories")]
        to_story = [cid for cid in rendered if cid in posted and cid not in storied]
        # rede nova numa conta já existente (ex.: YouTube ligado depois): cortes que nunca foram para essa conta,
        # na ordem do desempenho real nas outras redes (os que viralizaram primeiro)
        perf = _performance(db, rendered)
        dur = {c.id: float((c.end or 0) - (c.start or 0)) for c in db.query(Clip).filter(Clip.id.in_(rendered or [-1]))}
        backfill = []
        for a in db.query(Account).filter(Account.profile_id == pid, Account.status == "connected"):
            if (networks and a.platform not in networks) or a.publish_mode != "api":
                continue  # contas assistidas (postagem manual) não recebem a fila antiga
            # inclui os cancelados: corte cancelado por você numa rede não volta sozinho para a fila
            have = {c for (c,) in db.query(Post.clip_id).filter(Post.account_id == a.id, Post.platform == a.platform)}
            missing = [cid for cid in rendered if cid in posted and cid not in have and fits(a.platform, dur.get(cid, 0))
                       and (cid not in part1 or part1[cid] in have)]
            if missing:
                missing.sort(key=lambda c: perf.get(c, 0), reverse=True)
                backfill.append(({"platform": a.platform, "account_id": a.id}, missing[:10]))
        accounts = []
        for a in db.query(Account).filter(Account.profile_id == pid, Account.status == "connected"):
            if networks and a.platform not in networks:
                continue  # rede desligada no perfil
            accounts.append({"platform": a.platform, "account_id": a.id})
            if a.platform == "facebook" and a.publish_mode == "api" and (a.extra or {}).get("stories"):
                accounts.append({"platform": "facebook_story", "account_id": a.id})  # mesmo vídeo também no Story
    if flags.get("analyze", True):
        for vid in to_analyze:
            jobs.enqueue_analyze(vid, auto_clips=flags.get("cut", True))
    if flags.get("render", True) and flags.get("cut", True):
        for cid in to_render:
            jobs.enqueue_render(cid)
    if flags.get("content", True):
        for cid in no_content[:5]:
            generate_content(cid)
    if flags.get("schedule", True) and to_story and story_accounts:
        with session_scope() as db:  # vídeos que já têm Reel e ainda não foram para o Story
            res = publisher.create_posts(db, to_story[:10], [{"platform": "facebook_story", "account_id": a} for a in story_accounts],
                                         require_approval=False)
        if res["created"]:
            jarvis(f"Perfil {pid}: {len(res['created'])} Stories agendados", source="AUTOPILOTO")
    if flags.get("schedule", True):
        for target, cids in backfill:
            with session_scope() as db:
                res = publisher.create_posts(db, cids, [target], require_approval=False)
            if res["created"]:
                jarvis(f"Perfil {pid}: {len(res['created'])} vídeos já usados agendados em {target['platform']} "
                       "(os de melhor desempenho primeiro)", source="AUTOPILOTO")
    if flags.get("schedule", True) and to_schedule:
        targets = accounts or [{"platform": n, "account_id": None} for n in networks]
        if targets:
            batch = to_schedule[:5]
            created = []
            for t in targets:  # cada rede só recebe os cortes que cabem no limite de duração dela
                cids = [c for c in batch if fits(t["platform"], dur.get(c, 0))]
                if not cids:
                    continue
                with session_scope() as db:
                    r = publisher.create_posts(db, cids, [t],
                                               require_approval=(mode == "semi" or not flags.get("publish", False)))
                created += r["created"]
            res = {"created": created}
            if res["created"]:
                jarvis(f"Perfil {pid}: {len(res['created'])} publicações agendadas "
                       f"({'aguardando aprovação' if mode == 'semi' or not flags.get('publish') else 'automáticas'})",
                       source="AUTOPILOTO")
