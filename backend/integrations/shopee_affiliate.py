"""Shopee Afiliados — Open API (GraphQL) do Brasil.

Autenticação: cabeçalho
    Authorization: SHA256 Credential=<AppID>, Signature=<sha256(AppID + Timestamp + Payload + Secret)>, Timestamp=<epoch s>
O corpo enviado precisa ser exatamente o mesmo texto que foi assinado.
"""
from __future__ import annotations

import hashlib
import json
import time

import httpx

ENDPOINT = "https://open-api.affiliate.shopee.com.br/graphql"


class ShopeeError(Exception):
    pass


def signature(app_id: str, secret: str, timestamp: int, payload: str) -> str:
    return hashlib.sha256(f"{app_id}{timestamp}{payload}{secret}".encode("utf-8")).hexdigest()


def _q(s: str) -> str:
    """Texto seguro dentro de uma string GraphQL."""
    return json.dumps(str(s), ensure_ascii=False)


class Client:
    def __init__(self, app_id: str, secret: str, endpoint: str = ENDPOINT, timeout: float = 30):
        if not app_id or not secret:
            raise ShopeeError("App ID e Secret da Shopee não configurados")
        self.app_id, self.secret, self.endpoint, self.timeout = str(app_id).strip(), str(secret).strip(), endpoint, timeout

    def call(self, query: str) -> dict:
        payload = json.dumps({"query": query}, ensure_ascii=False)
        ts = int(time.time())
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"SHA256 Credential={self.app_id}, Signature={signature(self.app_id, self.secret, ts, payload)}, "
                             f"Timestamp={ts}",
        }
        try:
            r = httpx.post(self.endpoint, content=payload.encode("utf-8"), headers=headers, timeout=self.timeout)
        except httpx.HTTPError as e:
            raise ShopeeError(f"Shopee fora do ar ou sem internet: {e}") from e
        try:
            data = r.json()
        except ValueError:
            raise ShopeeError(f"Resposta inválida da Shopee (HTTP {r.status_code})")
        if data.get("errors"):
            msg = "; ".join(str(e.get("message", e)) for e in data["errors"])[:400]
            raise ShopeeError(f"Shopee recusou: {msg}")
        if r.status_code >= 400:
            raise ShopeeError(f"Shopee HTTP {r.status_code}")
        return data.get("data") or {}

    # ------------------------------------------------------------ produtos
    def search(self, keyword: str, limit: int = 20, sort_type: int = 2, page: int = 1) -> list[dict]:
        """sortType 2 = mais vendidos. Devolve os produtos já normalizados."""
        d = self.call(
            "{ productOfferV2(keyword: %s, sortType: %d, page: %d, limit: %d) { nodes { itemId productName "
            "commissionRate price sales imageUrl shopName productLink offerLink ratingStar } "
            "pageInfo { page limit hasNextPage } } }" % (_q(keyword), sort_type, page, limit))
        out = []
        for n in ((d.get("productOfferV2") or {}).get("nodes") or []):
            out.append({
                "item_id": str(n.get("itemId") or ""),
                "name": str(n.get("productName") or "")[:200],
                "price": _f(n.get("price")),
                "commission_rate": _f(n.get("commissionRate")),
                "sales": int(_f(n.get("sales"))),
                "rating": _f(n.get("ratingStar")),
                "image": n.get("imageUrl") or "",
                "shop": n.get("shopName") or "",
                "product_link": n.get("productLink") or "",
                "offer_link": n.get("offerLink") or "",
            })
        return [p for p in out if p["item_id"] and p["product_link"]]

    def short_link(self, url: str, sub_ids: list[str] | None = None) -> str:
        subs = ",".join(_q(s[:50]) for s in (sub_ids or [])[:5])
        d = self.call('mutation { generateShortLink(input: { originUrl: %s, subIds: [%s] }) { shortLink } }'
                      % (_q(url), subs))
        link = (d.get("generateShortLink") or {}).get("shortLink")
        if not link:
            raise ShopeeError("Shopee não devolveu o link curto")
        return link

    def conversions(self, start: int, end: int, limit: int = 500) -> list[dict]:
        """Vendas no período (epoch s). Melhor esforço: se a Shopee mudar os campos, o erro aparece na tela."""
        d = self.call(
            "{ conversionReport(purchaseTimeStart: %d, purchaseTimeEnd: %d, limit: %d) { nodes { purchaseTime "
            "conversionId totalCommission utmContent orders { orderStatus items { itemId itemName "
            "itemTotalCommission } } } pageInfo { hasNextPage scrollId } } }" % (start, end, limit))
        return list(((d.get("conversionReport") or {}).get("nodes")) or [])


def _f(v) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return 0.0
