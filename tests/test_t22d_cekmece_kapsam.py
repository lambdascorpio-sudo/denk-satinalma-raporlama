"""Tur 22-D — çekmece sayıları açıldığı kapsama (yıl + firma) göre hesaplanır: "pano yalan söylemez".

Çekmece kapsam çipi "2024 · Firma A" yazarken tedarikçi/ürün/firma uçları tüm dönemi döndürüyordu (RAPOR-22B).
Burada: aynı kapsamda çekmece ucu = sayfa ucu (harcama, sipariş/kalem sayısı); parametre yoksa tüm dönem (geri uyum);
yetkisiz firma kapsamı 403.
"""
import sqlite3

import pytest
from fastapi.testclient import TestClient

A, B = 1, 2
SUP_X, SUP_Y = 1, 2
URUN_P, URUN_Q = 1, 2


from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _seed(db_path):
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO companies(id, code, name) VALUES ({A}, 'A01', 'Firma A'), ({B}, 'B02', 'Firma B');
        INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES ({SUP_X}, 'Ted X', '1', 'TX'), ({SUP_Y}, 'Ted Y', '2', 'TY');
        INSERT INTO products(id, code, name, unit) VALUES ({URUN_P}, 'P-1', 'Urun P', 'AD'), ({URUN_Q}, 'Q-1', 'Urun Q', 'AD');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate) VALUES
            (1, 'S-1', {A}, {SUP_X}, '2024-03-01', 'TRY', 1.0),
            (2, 'S-2', {A}, {SUP_X}, '2025-03-01', 'TRY', 1.0),
            (3, 'S-3', {B}, {SUP_X}, '2024-05-01', 'TRY', 1.0),
            (4, 'S-4', {A}, {SUP_Y}, '2024-06-01', 'TRY', 1.0),
            (5, 'S-5', {A}, {SUP_X}, '2024-07-01', 'TRY', 1.0);
        INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, delivery_status) VALUES
            (1, {URUN_P}, 10, 'AD', 10, 100, 'OK'),
            (1, {URUN_Q}, 1, 'AD', 7, 7, 'OK'),
            (2, {URUN_P}, 10, 'AD', 20, 200, 'OK'),
            (3, {URUN_P}, 10, 'AD', 40, 400, 'OK'),
            (4, {URUN_P}, 10, 'AD', 80, 800, 'OK');
        -- yalnız iptal kalemli sipariş: sayfalar saymaz (Tur 17 H2) → çekmece de saymamalı; tutarı 0
        INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, delivery_status,
            line_status) VALUES (5, {URUN_P}, 1, 'AD', 0, 0, 'OK', 'iptal');
        INSERT INTO ledger_balances(supplier_id, company_id, cari_code, balance, currency, balance_tl, period) VALUES
            ({SUP_X}, {A}, 'CA', 5, 'TRY', 5, 'latest'), ({SUP_X}, {B}, 'CB', 50, 'TRY', 50, 'latest');
    """)
    c.commit()
    c.close()


@pytest.fixture
def adm(admin_client, db_path):
    _seed(db_path)
    return admin_client


def _liste_sup(cl, sid, **q):
    rows = cl.get("/api/suppliers/", params={**q, "page_size": 500}).json()["data"]
    # kapsamda siparişi olmayan tedarikçi listede yok → sayfada harcama/sipariş yok
    return next((r for r in rows if r["id"] == sid), {"total_spend": None, "order_count": 0})


KAPSAMLAR = [{}, {"year": 2024}, {"company_id": A}, {"year": 2024, "company_id": A}, {"year": 2025, "company_id": B}]


@pytest.mark.parametrize("q", KAPSAMLAR)
def test_tedarikci_cekmece_harcamasi_sayfayla_ayni(adm, q):
    d = adm.get(f"/api/suppliers/{SUP_X}", params=q)
    assert d.status_code == 200, d.text
    sayfa = _liste_sup(adm, SUP_X, **q)
    assert (d.json()["total_spend"] or 0) == pytest.approx(sayfa["total_spend"] or 0)
    # firma kırılımı sipariş sayısı toplamı = sayfanın sipariş sayısı (iptal yok)
    assert sum(r["order_count"] for r in d.json()["company_breakdown"]) == (sayfa["order_count"] or 0)


def test_tedarikci_cekmece_kapsam_degerleri(adm):
    tum = adm.get(f"/api/suppliers/{SUP_X}").json()
    assert tum["total_spend"] == pytest.approx(707)               # geri uyum: tüm dönem
    assert tum["basis"]["item_count"] == 5
    assert sum(r["order_count"] for r in tum["company_breakdown"]) == 3      # iptal-yalnız S-5 sayılmaz
    k = adm.get(f"/api/suppliers/{SUP_X}", params={"year": 2024, "company_id": A}).json()
    assert k["total_spend"] == pytest.approx(107)
    assert k["basis"]["item_count"] == 3
    assert [r["year"] for r in k["spend_by_year"]] == ["2024"]
    assert [p["product_id"] for p in k["top_products"]] == [URUN_P, URUN_Q]
    assert k["balance"]["balance_tl"] == pytest.approx(5)          # cari: firma kapsamı uygulanır
    assert k["basis"]["kapsam"] == {"year": 2024, "company_id": A, "uygulanmayan": ["balance:yil"]}
    assert tum["balance"]["balance_tl"] == pytest.approx(55)


def _liste_urun(cl, pid, **q):
    r = cl.get("/api/products/", params={**q, "page_size": 500}).json()
    return next(x for x in r["data"] if x["product_id"] == pid)


@pytest.mark.parametrize("q", KAPSAMLAR)
def test_urun_cekmece_harcamasi_sayfayla_ayni(adm, q):
    d = adm.get(f"/api/analytics/product/{URUN_P}", params=q)
    assert d.status_code == 200, d.text
    j = d.json()
    try:
        sayfa = _liste_urun(adm, URUN_P, **q)
    except StopIteration:
        sayfa = {"total_spend": None}
    toplam = sum(r["total_spend"] or 0 for r in j["spend_by_year"])
    assert toplam == pytest.approx(sayfa["total_spend"] or 0)
    assert sum(r["total_spend"] or 0 for r in j["supplier_comparison"]) == pytest.approx(sayfa["total_spend"] or 0)
    assert j["basis"]["filter_applied"] is bool(q)


def test_urun_cekmece_kapsam_degerleri(adm):
    tum = adm.get(f"/api/analytics/product/{URUN_P}").json()
    assert sum(r["order_count"] for r in tum["spend_by_year"]) == 4
    k = adm.get(f"/api/analytics/product/{URUN_P}", params={"year": 2024, "company_id": A}).json()
    assert [(r["year"], r["order_count"]) for r in k["spend_by_year"]] == [("2024", 2)]
    assert {r["supplier_id"] for r in k["supplier_comparison"]} == {SUP_X, SUP_Y}
    assert len(k["recent_orders"]) == 3        # kayıt listesi: iptal kalem satırı da görünür (durumuyla)


@pytest.mark.parametrize("q", [{}, {"year": 2024}, {"year": 2024, "company_id": A}])
def test_firma_cekmece_sayilari_kapsamli(adm, q):
    r = adm.get("/api/analytics/companies", params=q)
    assert r.status_code == 200, r.text
    a = next(x for x in r.json() if x["id"] == A)
    beklenen = {(): (3, 1107), (("year", 2024),): (2, 907), (("company_id", A), ("year", 2024)): (2, 907)}
    n, t = beklenen[tuple(sorted(q.items()))]
    assert (a["order_count"], a["total_spend"]) == (n, pytest.approx(t))
    b = next((x for x in r.json() if x["id"] == B), None)
    if "company_id" in q:
        assert b is None or not b["order_count"]                    # kapsam dışı firma sayı taşımaz


def test_yetkisiz_firma_kapsami_reddedilir(adm):
    r = adm.post("/api/auth/users", json={"username": "izle_a", "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200, r.text
    uid = next(u["id"] for u in adm.get("/api/auth/users").json() if u["username"] == "izle_a")
    _firma_ver(adm, uid, [A], tum=False)
    from app.main import app
    iz = TestClient(app)
    assert iz.post("/api/auth/login", json={"username": "izle_a", "password": "Gecici-1234"}).status_code == 200
    assert iz.post("/api/auth/change-password",
                   json={"old_password": "Gecici-1234", "new_password": "Izleyici-A-2026"}).status_code == 200
    for url in (f"/api/suppliers/{SUP_X}", f"/api/analytics/product/{URUN_P}", "/api/analytics/companies"):
        assert iz.get(url, params={"company_id": B}).status_code == 403, url
    # izinli kapsam: B'nin harcaması (400) sızmaz
    k = iz.get(f"/api/suppliers/{SUP_X}", params={"year": 2024}).json()
    assert k["total_spend"] == pytest.approx(107)
