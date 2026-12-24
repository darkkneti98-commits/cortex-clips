"""Contas das redes sociais e OAuth 2.0."""
from __future__ import annotations

import secrets
import time

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.api import serializers as S
from backend.core.logs import jarvis
from backend.core.security import decrypt, encrypt, mask
from backend.database.db import get_db
from backend.integrations import registry
from backend.integrations.base import app_ready, redirect_uri, uses_relay
from backend.models.models import Account, Profile
from backend.services import settings

router = APIRouter(prefix="/api/integrations", tags=["integrações"])
_states: dict[str, tuple[int, float]] = {}


@router.get("/platforms")
def platforms():
    out = []
    for p in registry.ALL_PLATFORMS:
        integ = registry.get(p)
        app_key = "meta" if p in ("instagram", "facebook") else p
        app = settings.get_secret(f"secret:app:{app_key}") or {}
        out.append({"platform": p, "label": registry.LABELS[p], "api": bool(integ),
                    "app_key": app_key, "needs": list(integ.needs_app) if integ else [],
                    "app_configured": bool(app), "app_preview": {k: mask(v) for k, v in app.items()},
                    "relay": uses_relay(app_key) if integ else False,
                    "redirect_uri": redirect_uri(p) if integ else None,
                    "notes": integ.notes if integ else registry.ASSISTED_INFO.get(p, ""),
                    "daily_limit": integ.daily_limit if integ else None})
    return out


class AppIn(BaseModel):
    values: dict[str, str]


@router.put("/apps/{app_key}")
def save_app(app_key: str, data: AppIn):
    if app_key not in ("meta", "youtube", "tiktok"):
        raise HTTPException(400, "App inválido")
    clean = {k: v.strip() for k, v in data.values.items() if v and v.strip()}
    current = settings.get_secret(f"secret:app:{app_key}") or {}
    settings.set_secret(f"secret:app:{app_key}", {**current, **clean})
    return {"ok": True}


@router.delete("/apps/{app_key}")
def delete_app(app_key: str):
    """Remove as chaves próprias desta rede: o app volta a usar o servidor de chaves do Cortex Clips."""
    if app_key not in ("meta", "youtube", "tiktok"):
        raise HTTPException(400, "App inválido")
    settings.set_secret(f"secret:app:{app_key}", None)
    return {"ok": True, "relay": uses_relay(app_key)}


@router.get("/accounts")
def list_accounts(profile_id: int | None = None, db: Session = Depends(get_db)):
    q = db.query(Account)
    if profile_id:
        q = q.filter(Account.profile_id == profile_id)
    return [S.account(a) for a in q.order_by(Account.id).all()]


class AccountIn(BaseModel):
    profile_id: int
    platform: str
    display_name: str = ""
    publish_mode: str = "api"
    extra: dict = {}


@router.post("/accounts")
def create_account(data: AccountIn, db: Session = Depends(get_db)):
    if data.platform not in registry.ALL_PLATFORMS:
        raise HTTPException(400, "Plataforma inválida")
    if not db.get(Profile, data.profile_id):
        raise HTTPException(404, "Perfil não encontrado")
    mode = data.publish_mode if registry.get(data.platform) else "assisted"
    a = Account(profile_id=data.profile_id, platform=data.platform, display_name=data.display_name or registry.LABELS[data.platform],
                publish_mode=mode, extra=data.extra, status="connected" if mode == "assisted" else "disconnected")
    db.add(a)
    db.commit()
    return S.account(a)


class AccountPatch(BaseModel):
    display_name: str | None = None
    publish_mode: str | None = None
    extra: dict | None = None


@router.patch("/accounts/{aid}")
def patch_account(aid: int, data: AccountPatch, db: Session = Depends(get_db)):
    a = db.get(Account, aid)
    if not a:
        raise HTTPException(404)
    if data.display_name is not None:
        a.display_name = data.display_name
    if data.publish_mode is not None:
        a.publish_mode = data.publish_mode if registry.get(a.platform) else "assisted"
        if a.publish_mode == "assisted":
            a.status = "connected"
        else:  # voltar para API exige conexão válida: reconectar ou "Testar"
            a.status = "disconnected"
    if data.extra is not None:
        a.extra = {**(a.extra or {}), **{k: v for k, v in data.extra.items() if "token" not in k}}
    db.commit()
    return S.account(a)


@router.delete("/accounts/{aid}")
def delete_account(aid: int, db: Session = Depends(get_db)):
    a = db.get(Account, aid)
    if a:
        db.delete(a)
        db.commit()
    return {"ok": True}


@router.post("/accounts/{aid}/connect")
def start_oauth(aid: int, db: Session = Depends(get_db)):
    a = db.get(Account, aid)
    integ = registry.get(a.platform) if a else None
    if not integ:
        raise HTTPException(400, "Esta rede não tem publicação por API — use o modo assistido")
    app_key = "meta" if a.platform in ("instagram", "facebook") else a.platform
    if not app_ready(app_key):
        raise HTTPException(400, "Esta rede ainda não está disponível pelo servidor do Cortex Clips. "
                                 "Para usar agora, cadastre o seu próprio app de desenvolvedor em “Avançado”.")
    state = secrets.token_urlsafe(24)
    _states[state] = (aid, time.time())
    return {"url": integ.auth_url(state)}


_DONE = """<!doctype html><html><head><meta charset="utf-8"><title>CORTEX CLIPS</title></head>
<body style="background:#050806;color:#39FF14;font-family:Consolas,monospace;display:flex;align-items:center;
justify-content:center;height:100vh;margin:0"><div style="border:1px solid #39FF14;padding:32px 40px;max-width:560px">
<h2 style="margin:0 0 12px">{title}</h2><p style="color:#b8ffb0">{msg}</p><p style="color:#5f7a5c">Pode fechar esta aba.</p>
</div><script>try{{window.opener&&window.opener.postMessage('dme-oauth-done','*')}}catch(e){{}}</script></body></html>"""


@router.get("/oauth/callback/{platform}", response_class=HTMLResponse)
def oauth_callback(platform: str, state: str = "", code: str = "", error: str = "", error_description: str = "",
                   db: Session = Depends(get_db)):
    entry = _states.pop(state, None)
    if not entry or time.time() - entry[1] > 900:
        return HTMLResponse(_DONE.format(title="✖ SESSÃO EXPIRADA", msg="Inicie a conexão novamente."), 400)
    if error or not code:
        return HTMLResponse(_DONE.format(title="✖ AUTORIZAÇÃO NEGADA", msg=error_description or error), 400)
    a = db.get(Account, entry[0])
    integ = registry.get(platform)
    try:
        creds = integ.exchange(code, state) if platform == "tiktok" else integ.exchange(code)
        ids = integ.identities(creds)
    except Exception as e:
        a.status, a.last_error = "error", str(e)[:500]
        db.commit()
        return HTMLResponse(_DONE.format(title="✖ FALHA NA CONEXÃO", msg=str(e)[:400]), 400)
    a.credentials = encrypt(creds)
    a.extra = {**(a.extra or {}), "choices": ids}
    if len(ids) == 1:
        _select(a, ids[0])
    elif not ids:
        a.status, a.last_error = "error", "Nenhuma página/conta/canal encontrado neste login"
    else:
        a.status = "choose"
    db.commit()
    jarvis(f"OAuth {platform}: {len(ids)} identidade(s) encontrada(s)", source="INTEGRAÇÕES")
    msg = "Conta conectada." if a.status == "connected" else (
        "Escolha qual página/conta usar na tela de Integrações." if a.status == "choose" else a.last_error)
    return HTMLResponse(_DONE.format(title="✔ CONEXÃO ESTABELECIDA" if a.status != "error" else "✖ ATENÇÃO", msg=msg))


def _select(a: Account, ident: dict) -> None:
    a.external_id, a.display_name = ident["id"], ident["name"]
    extra = {k: v for k, v in (a.extra or {}).items() if k != "choices"}
    extra.update(ident.get("extra", {}))
    if a.platform == "facebook":
        extra["page_id"] = ident["id"]
    if a.platform == "instagram":
        extra["ig_user_id"] = ident["id"]
    a.extra = extra
    a.status, a.last_error = "connected", None


class SelectIn(BaseModel):
    identity_id: str


@router.post("/accounts/{aid}/select")
def select_identity(aid: int, data: SelectIn, db: Session = Depends(get_db)):
    a = db.get(Account, aid)
    choice = next((c for c in (a.extra or {}).get("choices", []) if c["id"] == data.identity_id), None) if a else None
    if not choice:
        raise HTTPException(404, "Opção não encontrada")
    _select(a, choice)
    db.commit()
    return S.account(a)


@router.post("/accounts/{aid}/test")
def test_account(aid: int, db: Session = Depends(get_db)):
    a = db.get(Account, aid)
    integ = registry.get(a.platform) if a else None
    if not integ or not a.credentials:
        raise HTTPException(400, "Conta sem credenciais")
    try:
        creds = integ.refresh(decrypt(a.credentials))
        a.credentials = encrypt(creds)
        ids = integ.identities(creds)
        a.status, a.last_error = ("connected" if a.external_id else a.status), None
        db.commit()
        return {"ok": True, "identities": [i["name"] for i in ids]}
    except Exception as e:
        a.status, a.last_error = "error", str(e)[:500]
        db.commit()
        raise HTTPException(400, str(e)[:500])
