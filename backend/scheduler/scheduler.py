"""Agendador em segundo plano (APScheduler)."""
from __future__ import annotations

from apscheduler.schedulers.background import BackgroundScheduler

from backend.core import config
from backend.core.logs import jarvis
from backend.services import affiliate, backup, engagement, maintenance, pipeline, publisher, ready, settings

_sched: BackgroundScheduler | None = None


def start() -> None:
    global _sched
    if _sched:
        return
    _sched = BackgroundScheduler(timezone=config.TIMEZONE, job_defaults={"coalesce": True, "max_instances": 1})
    _sched.add_job(publisher.tick, "interval", seconds=30, id="publisher")
    _sched.add_job(pipeline.run_autopilot, "interval", minutes=int(settings.get("autopilot_interval_min") or 10),
                   id="autopilot")
    _sched.add_job(publisher.collect_metrics, "interval", minutes=int(settings.get("metrics_interval_min") or 180),
                   id="metrics")
    _sched.add_job(ready.tick, "interval", minutes=2, id="ready")
    _sched.add_job(engagement.tick, "interval", minutes=5, id="engagement")
    _sched.add_job(lambda: settings.get("backup_daily") and backup.run_backup(), "cron", hour=3, minute=17, id="backup")
    _sched.add_job(maintenance.run, "cron", hour=6, minute=0, id="maintenance", misfire_grace_time=3600)
    _sched.add_job(affiliate.daily, "cron", hour=5, minute=41, id="affiliate", misfire_grace_time=6 * 3600)
    # PC desligado às 06:00 → roda 3 min depois de abrir o app (uma vez por dia)
    from datetime import datetime, timedelta
    _sched.add_job(maintenance.catch_up, "date", run_date=datetime.now(_sched.timezone) + timedelta(minutes=3), id="maintenance_catchup")
    _sched.start()
    jarvis("Agendador iniciado (publicação 30s, autopiloto, métricas, backup diário, checagem 06:00)", source="SISTEMA")


def reschedule() -> None:
    """Aplica na hora os intervalos alterados em Configurações."""
    if not _sched:
        return
    _sched.reschedule_job("autopilot", trigger="interval", minutes=max(2, int(settings.get("autopilot_interval_min") or 10)))
    _sched.reschedule_job("metrics", trigger="interval", minutes=max(30, int(settings.get("metrics_interval_min") or 180)))


def stop() -> None:
    global _sched
    if _sched:
        _sched.shutdown(wait=False)
        _sched = None
