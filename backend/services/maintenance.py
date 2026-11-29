"""Checagem diária de saúde do sistema (roda dentro do app às 06:00, horário de Brasília).

Só LÊ o estado real (banco, logs, contas, fila, disco, dependências) e grava um relatório em
manutencao/. Não corrige nada sozinho e não publica nada: as correções de código ficam com a
rotina do Claude, que lê este relatório depois.

Arquivos gerados (pasta manutencao/, fora do código — sobrevive às atualizações):
  relatorios/AAAA-MM-DD.json   dados brutos do dia
  relatorios/AAAA-MM-DD.md     o mesmo, legível
  SYSTEM_HEALTH.md             sempre o último estado
"""
from __future__ import annotations

import json
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from backend.core import config
from backend.core.logs import get_logger, jarvis

log = get_logger("maintenance")
TZ = ZoneInfo(config.TIMEZONE)
DIR = config.ROOT / "manutencao"
REPORTS = DIR / "relatorios"
LEVELS = {"ok": 0, "info": 0, "warn": 1, "crit": 2}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Report:
    def __init__(self) -> None:
        self.checks: list[dict] = []

    def add(self, area: str, level: str, text: str, data: dict | None = None) -> None:
        self.checks.append({"area": area, "level": level, "text": text, **({"data": data} if data else {})})

    @property
    def status(self) -> str:
        worst = max((LEVELS[c["level"]] for c in self.checks), default=0)
        return ["ok", "atenção", "crítico"][worst]


# ----------------------------------------------------------------------------- checagens
def check_database(r: Report) -> None:
    if not config.DATABASE_URL.startswith("sqlite"):
        r.add("banco", "info", "Banco não é SQLite — checagem de integridade pulada.")
        return
    path = Path(config.DATABASE_URL.replace("sqlite:///", ""))
    if not path.exists():
        r.add("banco", "crit", f"Arquivo do banco não encontrado: {path.name}")
        return
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=10)
    try:
        res = con.execute("PRAGMA quick_check").fetchone()[0]
    finally:
        con.close()
    size = path.stat().st_size / 1e6
    if res == "ok":
        r.add("banco", "ok", f"Integridade OK ({size:.1f} MB).")
    else:
        r.add("banco", "crit", f"Integridade com problema: {res[:200]}")


def check_posts(r: Report) -> None:
    from backend.database.db import session_scope
    from sqlalchemy import or_

    from backend.models.models import Account, Clip, Post

    now = _utcnow()
    with session_scope() as db:
        # A janela é pela hora da tentativa (envio/agendamento/última nova tentativa), não pela criação:
        # posts agendados com dias de antecedência também precisam aparecer quando falham.
        since = now - timedelta(days=2)
        failed = db.query(Post).filter(Post.status == "failed", or_(
            Post.created_at >= since, Post.scheduled_at >= since, Post.published_at >= since,
            Post.next_attempt_at >= since)).all()
        recent_failed = [p for p in failed if max(t for t in (p.published_at, p.next_attempt_at, p.scheduled_at)
                                                  if t is not None) >= now - timedelta(hours=24)]
        if recent_failed:
            errs = Counter(re.sub(r"\d{3,}", "N", (p.error or "sem mensagem"))[:120] for p in recent_failed)
            r.add("publicação", "crit" if len(recent_failed) >= 3 else "warn",
                  f"{len(recent_failed)} publicação(ões) falharam nas últimas 24h.",
                  {"erros": errs.most_common(5), "posts": [p.id for p in recent_failed][:20]})
        else:
            r.add("publicação", "ok", "Nenhuma falha de publicação nas últimas 24h.")

        stuck = db.query(Post).filter(Post.status.in_(["publishing", "processing"]),
                                      Post.scheduled_at < now - timedelta(minutes=45)).all()
        if stuck:
            r.add("publicação", "warn", f"{len(stuck)} post(s) parados em envio há mais de 45 min.",
                  {"posts": [p.id for p in stuck][:20]})

        overdue = db.query(Post).filter(Post.status == "scheduled", Post.next_attempt_at.is_(None),
                                        Post.scheduled_at < now - timedelta(minutes=20)).count()
        if overdue:
            r.add("publicação", "warn", f"{overdue} post(s) com horário vencido e não enviados "
                                         "(agendador parado, limite diário ou conta desconectada).")

        published = db.query(Post).filter(Post.status == "published",
                                          Post.published_at >= now - timedelta(hours=24)).all()
        by_pl = Counter(p.platform for p in published)
        r.add("publicação", "info", f"{len(published)} publicado(s) nas últimas 24h.", {"por_rede": dict(by_pl)})

        # fila dos próximos 3 dias por conta de API e por rede: a conta do Facebook publica Reels ("facebook")
        # e Stories ("facebook_story"); contar as duas juntas escondia a fila de Reels vazia (20/11).
        today = datetime.now(TZ).date()
        for acc in db.query(Account).filter(Account.publish_mode == "api").all():
            platforms = [acc.platform]
            if acc.platform == "facebook" and (acc.extra or {}).get("stories"):
                platforms.append("facebook_story")
            for platform in platforms:
                days_empty = []
                for i in range(3):
                    d = today + timedelta(days=i)
                    start = datetime(d.year, d.month, d.day, tzinfo=TZ).astimezone(timezone.utc).replace(tzinfo=None)
                    n = db.query(Post).filter(Post.account_id == acc.id, Post.platform == platform,
                                              Post.status.in_(["scheduled", "awaiting_approval"]),
                                              Post.scheduled_at >= max(start, now),
                                              Post.scheduled_at < start + timedelta(days=1)).count()
                    if n == 0 and not (i == 0 and datetime.now(TZ).hour >= 22):
                        days_empty.append(d.isoformat())
                if days_empty:
                    text = f"{platform} '{acc.display_name}': sem posts agendados em {', '.join(days_empty)}."
                    data = None
                    if platform != "tiktok":
                        # 21/11: a fila de Reels acabou porque todos os cortes já tinham Reel nessa conta — o
                        # autopiloto não repete corte na mesma rede, então só vídeos novos reabastecem a fila.
                        used = {cid for (cid,) in db.query(Post.clip_id).filter(
                            Post.account_id == acc.id, Post.platform == platform, Post.status != "cancelled")}
                        fresh = [cid for (cid,) in db.query(Clip.id).filter(Clip.profile_id == acc.profile_id,
                                                                            Clip.status == "rendered") if cid not in used]
                        pending = db.query(Clip).filter(Clip.profile_id == acc.profile_id,
                                                        Clip.status.in_(["suggested", "approved"])).count()
                        data = {"cortes_ineditos": len(fresh), "cortes_pendentes": pending}
                        if not fresh and not pending:
                            text += (" Todos os cortes do perfil já foram usados nesta rede: o autopiloto não tem o que"
                                     " agendar — importe vídeos novos.")
                    r.add("fila", "warn", text, data)
        awaiting = db.query(Post).filter(Post.status == "awaiting_approval").count()
        if awaiting:
            r.add("fila", "info", f"{awaiting} post(s) aguardando aprovação.")


def check_accounts(r: Report) -> None:
    from backend.core.security import decrypt
    from backend.database.db import session_scope
    from backend.models.models import Account

    with session_scope() as db:
        accs = db.query(Account).all()
        ok: list = []
        if not accs:
            r.add("contas", "info", "Nenhuma conta conectada.")
        for a in accs:
            name = f"{a.platform} '{a.display_name}'"
            if a.publish_mode != "api":
                continue
            if a.status != "connected":
                r.add("contas", "crit", f"{name} está '{a.status}': {(a.last_error or '')[:160]}")
                continue
            creds = decrypt(a.credentials) or {}
            if a.platform == "youtube" and not creds.get("refresh_token"):
                r.add("contas", "crit", f"{name} sem refresh_token — vai parar quando o token expirar.")
            exp = creds.get("expires_in")
            got = creds.get("obtained_at")
            if a.platform.startswith(("facebook", "instagram")) and exp and got:
                days_left = (float(got) + float(exp) - time.time()) / 86400
                if days_left < 7:
                    r.add("contas", "crit" if days_left < 2 else "warn",
                          f"{name}: token do usuário Meta expira em {max(0, days_left):.1f} dia(s). Reconecte a conta.")
            r.add("contas", "ok", f"{name} conectada.")
            ok.append((a, name, creds))
        for a, name, creds in ok:  # depois das contas, para o relatório agrupar a seção "Audiência"
            _audience(r, a, name, creds)


def _previous_followers() -> dict:
    """Seguidores registrados no relatório anterior mais recente (para mostrar a variação)."""
    try:
        today = datetime.now(TZ).date().isoformat()
        for f in sorted(REPORTS.glob("*.json"), reverse=True):
            if f.stem >= today:
                continue
            rep = json.loads(f.read_text(encoding="utf-8"))
            return {c["data"]["conta"]: c["data"]["seguidores"] for c in rep.get("checks", [])
                    if c.get("area") == "audiência" and isinstance(c.get("data"), dict) and "conta" in c["data"]}
    except Exception:
        pass
    return {}


def _audience(r: Report, a, name: str, creds: dict) -> None:
    """Somente leitura: seguidores/inscritos da conta. Falha de rede vira aviso informativo, nunca erro."""
    from backend.integrations import registry

    if a.platform not in ("facebook", "youtube"):
        return
    try:
        integ = registry.get(a.platform)
        if not hasattr(integ, "audience"):
            return
        c = integ.refresh(dict(creds))  # token renovado só em memória; nada é gravado
        n = integ.audience(c, dict(a.extra or {})).get("followers")
    except Exception as e:
        r.add("audiência", "info", f"{name}: não foi possível ler seguidores agora ({type(e).__name__}).")
        return
    if n is None:
        return
    key = f"{a.platform}:{a.id}"
    prev = _previous_followers().get(key)
    delta = f" ({n - prev:+d} desde o último relatório)" if isinstance(prev, int) else ""
    label = "inscritos" if a.platform == "youtube" else "seguidores"
    r.add("audiência", "info", f"{name}: {n} {label}{delta}.", {"conta": key, "seguidores": n})


def check_logs(r: Report) -> None:
    path = config.LOGS / "cortex_clips.log"
    if not path.exists():
        r.add("logs", "info", "Arquivo de log ainda não existe.")
        return
    cutoff = datetime.now() - timedelta(hours=24)
    counts: Counter = Counter()
    errors = warnings = 0
    with path.open(encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            m = re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d),\d+ \[(ERROR|WARNING|CRITICAL)\] ([\w.]+): (.*)", line)
            if not m:
                continue
            try:
                when = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S")
            except ValueError:
                continue
            if when < cutoff:
                continue
            if m.group(4).startswith("[MANUTENÇÃO] Checagem diária:"):
                continue  # resumo da checagem anterior: não é problema novo
            if m.group(2) == "WARNING":
                warnings += 1
            else:
                errors += 1
            msg = re.sub(r"\d{2,}", "N", m.group(4))[:140]
            counts[(m.group(2), m.group(3), msg)] += 1
    top = [{"nivel": k[0], "origem": k[1], "msg": k[2], "vezes": n} for k, n in counts.most_common(8)]
    repeated = [t for t in top if t["vezes"] >= 5]
    level = "crit" if errors >= 10 else "warn" if errors or repeated else "ok"
    r.add("logs", level, f"Últimas 24h: {errors} erro(s), {warnings} aviso(s)."
          + (f" Repetido: {repeated[0]['msg'][:80]} ({repeated[0]['vezes']}x)" if repeated else ""), {"top": top})


def check_environment(r: Report) -> None:
    from backend.video_engine import ffmpeg

    try:
        ffmpeg.require()
        r.add("ambiente", "ok", "FFmpeg encontrado.")
    except Exception as e:
        r.add("ambiente", "crit", f"FFmpeg indisponível: {e}")
    total, used, free = shutil.disk_usage(config.ROOT)
    gb = free / 1e9
    r.add("ambiente", "crit" if gb < 5 else "warn" if gb < 15 else "ok", f"Disco livre: {gb:.1f} GB.")
    backups = sorted(config.BACKUPS.glob("backup_*.zip"))
    if not backups:
        r.add("ambiente", "warn", "Nenhum backup do banco encontrado em backups/.")
    else:
        age_h = (time.time() - backups[-1].stat().st_mtime) / 3600
        r.add("ambiente", "warn" if age_h > 48 else "ok", f"Último backup há {age_h:.0f} h ({backups[-1].name}).")
    try:
        import faster_whisper  # noqa: F401

        r.add("ambiente", "ok", "Whisper (transcrição) instalado.")
    except Exception:
        r.add("ambiente", "info", "Whisper não instalado — cortes sem transcrição.")


def check_dependencies(r: Report, timeout: int = 120) -> None:
    """Pacotes desatualizados (pip). Só informa: atualizar é decisão da rotina/da pessoa."""
    try:
        proc = subprocess.run([sys.executable, "-m", "pip", "list", "--outdated", "--format=json",
                               "--disable-pip-version-check"], capture_output=True, text=True, timeout=timeout,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        items = json.loads(proc.stdout or "[]")
    except Exception as e:
        r.add("dependências", "info", f"Não foi possível consultar o pip agora ({type(e).__name__}).")
        return
    req = (config.ROOT / "requirements.txt")
    direct = set()
    if req.exists():
        for ln in req.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\s*([A-Za-z0-9_.-]+)", ln)
            if m:
                direct.add(m.group(1).lower().replace("_", "-"))
    mine = [i for i in items if i["name"].lower().replace("_", "-") in direct]
    major = [i for i in mine if i["version"].split(".")[0] != i["latest_version"].split(".")[0]]
    r.add("dependências", "info" if not mine else "warn" if major else "info",
          f"{len(mine)} dependência(s) direta(s) com versão nova ({len(major)} de versão principal).",
          {"diretas": [f"{i['name']} {i['version']} → {i['latest_version']}" for i in mine],
           "outras": len(items) - len(mine)})


CHECKS = [check_database, check_posts, check_accounts, check_logs, check_environment, check_dependencies]


# ----------------------------------------------------------------------------- relatório
def _markdown(rep: dict) -> str:
    icon = {"ok": "✅", "info": "ℹ️", "warn": "⚠️", "crit": "❌"}
    lines = [f"# Saúde do sistema — {rep['date']}", "",
             f"- Versão: **{rep['version']}**", f"- Status geral: **{rep['status']}**",
             f"- Gerado em: {rep['generated_at']} (America/Sao_Paulo)", ""]
    area = None
    for c in rep["checks"]:
        if c["area"] != area:
            area = c["area"]
            lines += ["", f"## {area.capitalize()}"]
        lines.append(f"- {icon.get(c['level'], '')} {c['text']}")
        d = c.get("data") or {}
        for key in ("erros", "top", "diretas"):
            for item in (d.get(key) or [])[:8]:
                if isinstance(item, dict):
                    lines.append(f"    - [{item['nivel']}] {item['origem']}: {item['msg']} ({item['vezes']}x)")
                elif isinstance(item, (list, tuple)):
                    lines.append(f"    - {item[0]} ({item[1]}x)")
                else:
                    lines.append(f"    - {item}")
    return "\n".join(lines) + "\n"


def run(checks=None) -> dict:
    r = Report()
    for fn in checks or CHECKS:
        try:
            fn(r)
        except Exception as e:  # uma checagem quebrada vira item do relatório, não derruba as outras
            log.exception("Checagem %s falhou", fn.__name__)
            r.add(fn.__name__.replace("check_", ""), "warn", f"A checagem falhou: {type(e).__name__}: {str(e)[:160]}")
    now = datetime.now(TZ)
    rep = {"date": now.date().isoformat(), "generated_at": now.strftime("%Y-%m-%d %H:%M"),
           "version": config.VERSION, "status": r.status, "checks": r.checks}
    REPORTS.mkdir(parents=True, exist_ok=True)
    (REPORTS / f"{rep['date']}.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    md = _markdown(rep)
    (REPORTS / f"{rep['date']}.md").write_text(md, encoding="utf-8")
    (DIR / "SYSTEM_HEALTH.md").write_text(md, encoding="utf-8")
    probs = sum(1 for c in r.checks if c["level"] in ("warn", "crit"))
    jarvis(f"Checagem diária: {rep['status']} ({probs} ponto(s) de atenção). Relatório em manutencao/",
           "info" if rep["status"] == "ok" else "warn", "MANUTENÇÃO")
    return rep


def latest() -> dict | None:
    files = sorted(REPORTS.glob("*.json")) if REPORTS.exists() else []
    if not files:
        return None
    return json.loads(files[-1].read_text(encoding="utf-8"))


def catch_up() -> None:
    """Se o PC estava desligado às 06:00, roda ao abrir o app (uma vez por dia)."""
    now = datetime.now(TZ)
    if now.hour >= 6 and not (REPORTS / f"{now.date().isoformat()}.json").exists():
        run()
