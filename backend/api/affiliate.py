"""Shopee Afiliados: chaves, produtos, liga/desliga e vendas (tela em /afiliados)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.core.security import mask
from backend.integrations.shopee_affiliate import ShopeeError
from backend.services import affiliate, settings

router = APIRouter(prefix="/api/affiliate", tags=["afiliados"])


@router.get("")
def status():
    keys = settings.get_secret("secret:shopee_affiliate") or {}
    return {"config": affiliate.config(), "has_keys": affiliate.has_keys(),
            "app_id_preview": mask(keys.get("app_id", "")) if keys.get("app_id") else "",
            "catalog": affiliate.catalog(),
            "blocked_shops": list(settings.get("affiliate_blocked_shops") or [])}


class KeysIn(BaseModel):
    app_id: str
    secret: str


@router.put("/keys")
def save_keys(k: KeysIn):
    if not k.app_id.strip() or not k.secret.strip():
        raise HTTPException(400, "Preencha o App ID e a Secret")
    settings.set_secret("secret:shopee_affiliate", {"app_id": k.app_id.strip(), "secret": k.secret.strip()})
    return {"ok": True}


@router.post("/test")
def test():
    try:
        kw = (affiliate.config().get("keywords") or ["presente"])[0]
        items = affiliate.client().search(kw, limit=3)
    except ShopeeError as e:
        raise HTTPException(400, str(e))
    return {"ok": True, "sample": [i["name"] for i in items]}


class ConfigIn(BaseModel):
    values: dict


@router.put("/config")
def save_config(c: ConfigIn):
    return affiliate.save_config(c.values)


@router.post("/refresh")
def refresh():
    try:
        return affiliate.refresh_catalog()
    except ShopeeError as e:
        raise HTTPException(400, str(e))


class StatusIn(BaseModel):
    status: str


@router.post("/items/{item_id}")
def item_status(item_id: str, s: StatusIn):
    try:
        affiliate.set_status(item_id, s.status)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@router.get("/sales")
def sales(days: int = 30):
    try:
        return affiliate.sales(days)
    except ShopeeError as e:
        raise HTTPException(400, str(e))


class ShopIn(BaseModel):
    shop: str


@router.post("/shops/block")
def block_shop(s: ShopIn):
    try:
        return {"rejected": affiliate.block_shop(s.shop)}
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/shops/unblock")
def unblock_shop(s: ShopIn):
    affiliate.unblock_shop(s.shop)
    return {"ok": True}
