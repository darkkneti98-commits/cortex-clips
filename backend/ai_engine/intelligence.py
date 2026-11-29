"""DARK INTELLIGENCE — aprende com as métricas reais de cada perfil.

Regras de honestidade:
* Só afirma "melhor horário/dia" quando o grupo tem pelo menos MIN_N publicações medidas.
* Sem dados suficientes, trabalha em modo EXPLORAÇÃO: usa os horários preferidos como hipótese
  e reserva parte dos horários para testar faixas novas.
"""
from __future__ import annotations

import random
import statistics
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.core import config
from backend.models.models import Clip, MetricSnapshot, Post, Profile

MIN_N = 3
CONFIDENT_TOTAL = 12
# Faixas de teste: sem madrugada/manhã cedo (no perfil medido, 1h–11h ficou entre 4 e 31 views).
EXPLORE_HOURS = [11, 13, 14, 16, 17, 19, 21, 23]
EXPLORE_RATE = 0.15
WEEKDAYS = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]
TZ = ZoneInfo(config.TIMEZONE)


def _latest_metrics(db: Session, profile_id: int | None = None, platform: str | None = None):
    sub = db.query(MetricSnapshot.post_id, func.max(MetricSnapshot.id).label("mid")).group_by(MetricSnapshot.post_id).subquery()
    q = (db.query(Post, MetricSnapshot, Clip).join(sub, sub.c.post_id == Post.id)
         .join(MetricSnapshot, MetricSnapshot.id == sub.c.mid).join(Clip, Clip.id == Post.clip_id)
         .filter(Post.status.in_(["published", "assisted"])))
    if profile_id:
        q = q.filter(Post.profile_id == profile_id)
    if platform:
        q = q.filter(Post.platform == platform)
    return q.all()


def _dur_bucket(d: float) -> str:
    for lim, name in ((20, "até 20s"), (35, "21–35s"), (50, "36–50s"), (70, "51–70s")):
        if d <= lim:
            return name
    return "70s+"


def analyze(db: Session, profile_id: int | None = None, platform: str | None = None) -> dict:
    rows = _latest_metrics(db, profile_id, platform)
    n = len(rows)
    if n == 0:
        return {"posts_measured": 0, "confident": False, "message":
                "Ainda não há publicações com métricas. O sistema está em modo de exploração: "
                "usa seus horários preferidos como hipótese e testa outras faixas.",
                "by_hour": [], "by_weekday": [], "by_duration": [], "by_platform": [], "best_hours": [],
                "best_weekdays": [], "best_duration": None, "top_posts": []}
    med_views = statistics.median([max(1, m.views) for _, m, _ in rows])
    groups: dict[str, dict[str, list]] = {k: defaultdict(list) for k in ("hour", "weekday", "duration", "platform", "layout")}
    top = []
    for post, m, clip in rows:
        local = (post.published_at or post.scheduled_at).replace(tzinfo=timezone.utc).astimezone(TZ)
        eng = (m.likes + m.comments + m.shares + m.saves) / max(1, m.views)
        rel = m.views / med_views
        rec = {"rel": rel, "eng": eng, "views": m.views}
        groups["hour"][local.hour].append(rec)
        groups["weekday"][local.weekday()].append(rec)
        groups["duration"][_dur_bucket(clip.end - clip.start)].append(rec)
        groups["platform"][post.platform].append(rec)
        top.append({"post_id": post.id, "clip_id": clip.id, "platform": post.platform, "views": m.views,
                    "likes": m.likes, "eng": round(eng * 100, 2), "url": post.url, "headline": clip.headline})

    def summarize(g, label=lambda k: k):
        out = []
        for k, recs in g.items():
            out.append({"key": k, "label": label(k), "n": len(recs),
                        "median_views": int(statistics.median([r["views"] for r in recs])),
                        "score": round(statistics.median([r["rel"] for r in recs]), 3),
                        "eng": round(statistics.mean([r["eng"] for r in recs]) * 100, 2),
                        "reliable": len(recs) >= MIN_N})
        return sorted(out, key=lambda x: x["key"] if isinstance(x["key"], int) else str(x["key"]))

    by_hour = summarize(groups["hour"], lambda h: f"{h:02d}h")
    by_wd = summarize(groups["weekday"], lambda d: WEEKDAYS[d])
    by_dur = summarize(groups["duration"])
    by_pl = summarize(groups["platform"])
    rel_rank = lambda xs: [x for x in sorted(xs, key=lambda x: -x["score"]) if x["reliable"]]
    best_hours = [x["key"] for x in rel_rank(by_hour)][:3]
    best_wd = [x["label"] for x in rel_rank(by_wd)][:3]
    best_dur = (rel_rank(by_dur) or [None])[0]
    confident = n >= CONFIDENT_TOTAL and bool(best_hours)
    msg = (f"Baseado em {n} publicações medidas." if confident else
           f"Apenas {n} publicações medidas — conclusões ainda preliminares. Grupos com menos de {MIN_N} "
           f"publicações não são considerados; o sistema continua testando horários.")
    return {"posts_measured": n, "confident": confident, "message": msg, "by_hour": by_hour, "by_weekday": by_wd,
            "by_duration": by_dur, "by_platform": by_pl, "best_hours": best_hours, "best_weekdays": best_wd,
            "best_duration": best_dur["key"] if best_dur else None,
            "top_posts": sorted(top, key=lambda x: -x["views"])[:10]}


def next_slots(db: Session, profile: Profile, count: int, after: datetime | None = None,
               platform: str | None = None) -> list[dict]:
    """Próximos horários (UTC) respeitando posts/dia, intervalo mínimo e o que já está agendado."""
    intel = analyze(db, profile.id, platform)
    preferred = [int(h) for h in (profile.preferred_hours or [12, 18, 21])]
    # Com dados: os melhores horários medidos vêm primeiro e os preferidos completam o dia
    # (antes o resto era sorteado e caía em horário morto).
    base_hours = list(dict.fromkeys((intel["best_hours"] if intel["confident"] else []) + preferred))
    per_day = max(1, profile.posts_per_day or 1)
    now_local = (after or datetime.now(timezone.utc)).astimezone(TZ)
    taken = defaultdict(list)
    q = db.query(Post.scheduled_at).filter(Post.profile_id == profile.id,
                                          Post.status.in_(["scheduled", "awaiting_approval", "publishing", "published"]))
    if platform:
        q = q.filter(Post.platform == platform)
    for (s,) in q.all():
        loc = s.replace(tzinfo=timezone.utc).astimezone(TZ)
        taken[loc.date()].append(loc.hour)
    slots: list[dict] = []
    day = now_local.date()
    rng = random.Random(profile.id * 1000 + now_local.toordinal())
    while len(slots) < count and (day - now_local.date()).days < 60:
        hours = [int(h) for h in base_hours][:per_day]
        while len(hours) < per_day:
            hours.append(rng.choice([h for h in EXPLORE_HOURS if h not in hours] or EXPLORE_HOURS))
        best = set(intel["best_hours"]) if intel["confident"] else set()
        labels = {h: ("dados" if h in best else "hipótese") for h in hours}
        swappable = [i for i, h in enumerate(hours) if h not in best]  # nunca troca um horário campeão
        if rng.random() < EXPLORE_RATE and per_day > 1 and swappable:  # troca um horário por teste
            cand = [h for h in EXPLORE_HOURS if h not in hours]
            if cand:
                old = hours.pop(rng.choice(swappable))
                labels.pop(old, None)
                new = rng.choice(cand)
                hours.append(new)
                labels[new] = "teste"
        for h in sorted(hours):
            if len([x for x in taken[day]]) >= per_day:
                break
            if any(abs(h - t) < 2 for t in taken[day]):
                continue
            minute = rng.choice([3, 7, 12, 18, 24, 33, 41, 48])
            dt = datetime(day.year, day.month, day.day, h, minute, tzinfo=TZ)
            if dt <= now_local + timedelta(minutes=10):
                continue
            taken[day].append(h)
            slots.append({"at": dt.astimezone(timezone.utc).replace(tzinfo=None), "basis": labels.get(h, "hipótese")})
            if len(slots) >= count:
                break
        day += timedelta(days=1)
    return slots
