"""v2.4.6: Shopee Afiliados — assinatura, catálogo, 1 link a cada N Reels, vendas por post."""
import hashlib
import json
from datetime import datetime, timedelta

import httpx
import pytest

from backend.core.security import encrypt
from backend.database.db import session_scope
from backend.integrations import shopee_affiliate as sa
from backend.models.models import Account, Clip, Post, Profile, Video
from backend.services import affiliate, settings


class Resp:
    def __init__(self, data, status=200):
        self._d, self.status_code, self.text = data, status, json.dumps(data)

    def json(self):
        return self._d


def test_signature_and_body_match(monkeypatch):
    seen = {}

    def fake_post(url, content=None, headers=None, timeout=None, **k):
        seen.update(url=url, body=content.decode(), auth=headers["Authorization"])
        return Resp({"data": {"generateShortLink": {"shortLink": "https://s.shopee.com.br/abc"}}})

    monkeypatch.setattr(sa.httpx, "post", fake_post)
    monkeypatch.setattr(sa.time, "time", lambda: 1577836800)
    link = sa.Client("123456", "segredo").short_link("https://shopee.com.br/x-i.1.2", ["dme", "post9"])
    assert link == "https://s.shopee.com.br/abc"
    assert seen["url"] == sa.ENDPOINT
    expected = hashlib.sha256(f"1234561577836800{seen['body']}segredo".encode()).hexdigest()
    assert seen["auth"] == f"SHA256 Credential=123456, Signature={expected}, Timestamp=1577836800"
    assert '"post9"' in json.loads(seen["body"])["query"].replace('\\"', '"')


def test_graphql_error_raises(monkeypatch):
    monkeypatch.setattr(sa.httpx, "post", lambda *a, **k: Resp({"errors": [{"message": "Invalid Signature"}]}))
    with pytest.raises(sa.ShopeeError, match="Invalid Signature"):
        sa.Client("1", "2").search("family guy")


def test_keyword_is_escaped(monkeypatch):
    bodies = []
    monkeypatch.setattr(sa.httpx, "post", lambda url, content=None, **k: bodies.append(content.decode()) or
                        Resp({"data": {"productOfferV2": {"nodes": []}}}))
    sa.Client("1", "2").search('caneca "stewie" }')
    q = json.loads(bodies[0])["query"]
    assert 'keyword: "caneca \\"stewie\\" }"' in q


NODES = [
    {"itemId": 1, "productName": "Caneca Stewie Griffin Family Guy", "commissionRate": "0.08", "price": "39.9",
     "sales": 500, "ratingStar": "4.9", "imageUrl": "i", "shopName": "Loja", "productLink": "https://shopee.com.br/p1",
     "offerLink": "o1"},
    {"itemId": 2, "productName": "Fone bluetooth", "commissionRate": "0.1", "price": "50", "sales": 9000,
     "ratingStar": "4.9", "productLink": "https://shopee.com.br/p2"},   # sem relação com a série
    {"itemId": 3, "productName": "Boneco Peter Griffin", "commissionRate": "0.05", "price": "80", "sales": 3,
     "ratingStar": "4.9", "productLink": "https://shopee.com.br/p3"},   # poucas vendas
    {"itemId": 4, "productName": "Camiseta Família da Pesada", "commissionRate": "0.06", "price": "59", "sales": 300,
     "ratingStar": "4.2", "productLink": "https://shopee.com.br/p4"},   # nota baixa
]


def _keys(monkeypatch, nodes=NODES):
    settings.set_secret("secret:shopee_affiliate", {"app_id": "1", "secret": "2"})
    monkeypatch.setattr(sa.httpx, "post", lambda *a, **k: Resp({"data": {"productOfferV2": {"nodes": nodes}}}))


def test_refresh_catalog_filters_and_keeps_decisions(monkeypatch):
    _keys(monkeypatch)
    settings.set_("affiliate_catalog", [])
    affiliate.save_config({"keywords": ["family guy"], "require_approval": True,
                           "must_include": ["family guy", "família da pesada", "peter griffin"]})
    r = affiliate.refresh_catalog()
    cat = affiliate.catalog()
    assert r["added"] == 2 and sorted(i["item_id"] for i in cat) == ["1", "3"]  # o fone e a nota 4,2 ficam fora
    assert all(i["status"] == "pending" for i in cat)
    affiliate.set_status("1", "approved")
    affiliate.refresh_catalog()
    assert [i for i in affiliate.catalog() if i["item_id"] == "1"][0]["status"] == "approved"  # não desfaz a aprovação


def _fb_setup(n_posts):
    with session_scope() as db:
        prof = Profile(name="Afiliado", networks=["facebook"], mode="auto")
        db.add(prof); db.flush()
        v = Video(profile_id=prof.id, filename="a.mp4", path="a.mp4", sha256="a" * 64)
        db.add(v); db.flush()
        acc = Account(profile_id=prof.id, platform="facebook", status="connected", publish_mode="api",
                      credentials=encrypt({}), extra={"auto_comment": True, "page_token": "tok", "page_id": "9"})
        db.add(acc); db.flush()
        c = Clip(video_id=v.id, profile_id=prof.id, start=0, end=15, status="rendered")
        db.add(c); db.flush()
        ids = []
        base = datetime.utcnow() - timedelta(minutes=30)
        for k in range(n_posts):
            p = Post(clip_id=c.id, profile_id=prof.id, account_id=acc.id, platform="facebook", status="published",
                     scheduled_at=base, published_at=base + timedelta(minutes=k), external_id=f"vid{k}",
                     dedupe_key=f"af-{acc.id}-{k}", state={"first_comment_id": f"c{k}"})
            db.add(p); db.flush()
            ids.append(p.id)
        return ids


def test_one_link_every_n_reels(monkeypatch):
    settings.set_("affiliate_catalog", [{"item_id": "1", "name": "Caneca Stewie", "product_link": "https://shopee.com.br/p1",
                                         "status": "approved", "uses": 0, "sales": 1}])
    settings.set_secret("secret:shopee_affiliate", {"app_id": "1", "secret": "2"})
    affiliate.save_config({"enabled": True, "every_n": 3})
    monkeypatch.setattr(affiliate.Client, "short_link", lambda self, url, subs: "https://s.shopee.com.br/" + subs[1])
    comments = []
    monkeypatch.setattr(affiliate.httpx, "post", lambda url, data=None, **k: comments.append((url, data["message"])) or
                        httpx.Response(200, json={"id": "cm"}))
    ids = _fb_setup(6)
    done = [affiliate.comment_link(pid) for pid in ids]
    assert done == [True, False, False, True, False, False]
    assert "post%d" % ids[0] in comments[0][1] and "(link de afiliado)" in comments[0][1]
    assert affiliate.comment_link(ids[0]) is False  # nunca comenta duas vezes no mesmo Reel
    assert affiliate.catalog()[0]["uses"] == 2


def test_disabled_does_nothing(monkeypatch):
    affiliate.save_config({"enabled": False})
    ids = _fb_setup(1)
    assert affiliate.comment_link(ids[0]) is False


def test_sales_by_post(monkeypatch):
    settings.set_secret("secret:shopee_affiliate", {"app_id": "1", "secret": "2"})
    monkeypatch.setattr(sa.httpx, "post", lambda *a, **k: Resp({"data": {"conversionReport": {"nodes": [
        {"totalCommission": "3.5", "utmContent": "dme-post12-clip3"},
        {"totalCommission": "1.5", "utmContent": "dme-post12-clip3"},
        {"totalCommission": "2", "utmContent": ""}]}}}))
    s = affiliate.sales(30)
    assert s["orders"] == 3 and s["commission"] == 7.0
    assert s["by_post"][12] == {"orders": 2, "commission": 5.0}


def test_page_and_api(monkeypatch):
    from fastapi.testclient import TestClient

    from backend.core import config
    from backend.main import app

    c = TestClient(app, base_url="http://localhost")
    page = c.get("/afiliados")
    assert page.status_code == 200 and config.ACCESS_TOKEN in page.text and "%%DME_TOKEN%%" not in page.text
    assert c.put("/api/affiliate/keys", json={"app_id": "1", "secret": "2"}).status_code == 401  # sem token
    h = {"X-DME-Token": config.ACCESS_TOKEN}
    assert c.put("/api/affiliate/keys", json={"app_id": "18384911047", "secret": "abc"}, headers=h).json() == {"ok": True}
    st = c.get("/api/affiliate").json()
    assert st["has_keys"] and "abc" not in str(st) and st["app_id_preview"].startswith("1838")
    r = c.put("/api/affiliate/config", json={"values": {"every_n": 0, "keywords": [" stewie ", ""]}}, headers=h).json()
    assert r["every_n"] == 1 and r["keywords"] == ["stewie"]


REAL = {  # nomes devolvidos pela Shopee BR em 28/11/2026
    "Caneca Family Guy Uma Familia Da Pesada - Xícara Personalizada 325ML": True,
    "Chaveiro Brian Family Guy, Geek, Colecionável": True,
    "Funko Pop Family Guy Stewie Griffin 1943": True,
    "Boneco Brian Griffin 13cm – Uma Família da Pesada – Colecionável": True,
    "Camiseta Peter Griffin Family Guy Familia da Pesada Geek": True,
    "Dvd  Family Guy   As 20 Temporadas -  Dublado Ou Legendado": False,
    "Box DVDs - Family Guy - Uma família da pesada - 7ª temporada": False,
    "Manual of Cardiovascular Medicine 3ª Edition- M. D. Brian Griffin": False,
    "Vinil EP 7” Peter Griffin - Spiderman": False,
    "Family Guy Back To The Multiverse Xbox 360 (LT 3.0/LTU)": False,
    "Livro O Jovem Hemingway, 1987 Peter Griffin, Ed Jorge Zahar": False,
}


@pytest.mark.parametrize("name,ok", REAL.items())
def test_relevance_on_real_names(name, ok):
    p = {"name": name, "rating": 0, "sales": 0}
    assert affiliate.relevant(p, {"min_rating": 4.5, "min_sales": 0}) is ok


def test_must_include_is_optional():
    p = {"name": "Fone bluetooth", "rating": 0, "sales": 0}
    assert affiliate.relevant(p, {"min_rating": 4.5, "min_sales": 0}) is True            # sem termos: aceita
    assert affiliate.relevant(p, {"min_rating": 4.5, "min_sales": 0, "must_include": ["caneca"]}) is False
    assert affiliate.config()["keywords"] == [] or isinstance(affiliate.config()["keywords"], list)


def test_block_shop_rejects_and_filters(monkeypatch):
    settings.set_("affiliate_blocked_shops", [])
    settings.set_("affiliate_catalog", [
        {"item_id": "a", "name": "Camiseta Brian Griffin Family Guy", "shop": "vistanervous", "status": "approved",
         "product_link": "x", "sales": 0, "rating": 5, "uses": 0},
        {"item_id": "b", "name": "Caneca Family Guy", "shop": "- Rei Caneca -", "status": "approved",
         "product_link": "y", "sales": 3, "rating": 4.9, "uses": 5}])
    assert affiliate.block_shop("VistaNervous") == 1
    assert [i["status"] for i in affiliate.catalog()] == ["rejected", "approved"]
    assert affiliate.pick_product(1)["item_id"] == "b"
    p = {"name": "Camiseta Stewie Family Guy", "shop": "vista nervous", "rating": 0, "sales": 0}
    assert affiliate.relevant(p, {"min_rating": 4.5, "min_sales": 0}) is False  # próximas buscas ignoram a loja
    affiliate.unblock_shop("vistanervous")
    assert affiliate.relevant(p, {"min_rating": 4.5, "min_sales": 0}) is True
