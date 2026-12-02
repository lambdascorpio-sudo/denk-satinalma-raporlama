"""Tur 35-D — çekmecelerde sessiz kesme yok + tıklanabilirlik için gereken kimlikler.

Sınırlı listeler GERÇEK toplamı döndürür (ya da sayfalı uçtan kalanı verir); tıklanacak varlığın kimliği uçta vardır.
Kapsam (yıl + firma) ve firma yetkisi çekmeceyle aynıdır (yetkisiz firma 403, izinli kapsamda öteki firma sızmaz).
"""
import sqlite3

import pytest
from fastapi.testclient import TestClient

A, B = 1, 2
TED = 1
URUN_SAYISI = 47          # e2e ile aynı senaryo: 47 ürünlü tedarikçi
B_URUN = 3                # B firmasının ayrıca aldığı (A'da olmayan) ürün sayısı


from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _seed(db_path):
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO companies(id, code, name) VALUES ({A}, 'A01', 'Firma A'), ({B}, 'B02', 'Firma B');
        INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES ({TED}, 'Ted Kirk', '1', 'TK'), (2, 'Ted Iki', '2', 'T2');
    """)
    for i in range(1, URUN_SAYISI + B_URUN + 1):
        c.execute("INSERT INTO products(id, code, name, unit) VALUES (?, ?, ?, 'AD')", (i, f"U-{i:03d}", f"Urun {i:03d}"))
    # A firması: 47 ürün, her biri ayrı siparişte, tutar ürün no'su kadar (sıralama kararlı ve bilinir)
    for i in range(1, URUN_SAYISI + 1):
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate)"
                  " VALUES (?, ?, ?, ?, ?, 'TRY', 1.0)", (i, f"S-{i:03d}", A, TED, f"2024-{(i % 12) + 1:02d}-01"))
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, delivery_status)"
                  " VALUES (?, ?, 1, 'AD', ?, ?, 'OK')", (i, i, i * 10, i * 10))
    # B firması: 3 ek ürün (A kapsamında görünmemeli)
    for j in range(1, B_URUN + 1):
        oid, pid = 100 + j, URUN_SAYISI + j
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate)"
                  " VALUES (?, ?, ?, ?, '2025-01-01', 'TRY', 1.0)", (oid, f"B-{j}", B, TED))
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, delivery_status)"
                  " VALUES (?, ?, 1, 'AD', 5, 5, 'OK')", (oid, pid))
    c.commit()
    c.close()


@pytest.fixture
def adm(admin_client, db_path):
    _seed(db_path)
    return admin_client


# ── Tedarikçi › Ürünler ────────────────────────────────────────────────────────────────────────────

def test_tedarikci_detay_ilk_10_ve_gercek_toplam(adm):
    d = adm.get(f"/api/suppliers/{TED}").json()
    assert len(d["top_products"]) == 10
    assert d["top_products_total"] == URUN_SAYISI + B_URUN
    assert all(isinstance(p["product_id"], int) for p in d["top_products"])      # çekmece açılabilir
    assert "ilk 10" in d["basis"]["top_products"]
    assert "100" in d["basis"]["lead_times_window"]                                # hesap penceresi dayanakta yazılı


def test_urunler_ucu_sayfali_toplam_ve_offset(adm):
    r1 = adm.get(f"/api/suppliers/{TED}/urunler", params={"limit": 10, "offset": 0})
    assert r1.status_code == 200, r1.text
    j1 = r1.json()
    assert j1["total"] == URUN_SAYISI + B_URUN
    assert [p["product_id"] for p in j1["data"]] == list(range(47, 37, -1))      # harcama azalan
    j2 = adm.get(f"/api/suppliers/{TED}/urunler", params={"limit": 50, "offset": 10}).json()
    assert len(j2["data"]) == URUN_SAYISI + B_URUN - 10
    hepsi = [p["product_id"] for p in j1["data"] + j2["data"]]
    assert len(hepsi) == len(set(hepsi)) == URUN_SAYISI + B_URUN                  # çakışma / boşluk yok
    # detaydaki ilk 10 = sayfalı ucun ilk sayfası
    assert [p["product_id"] for p in adm.get(f"/api/suppliers/{TED}").json()["top_products"]] == [p["product_id"] for p in j1["data"]]


@pytest.mark.parametrize("q,beklenen", [({"company_id": A}, URUN_SAYISI), ({"company_id": B}, B_URUN),
                                        ({"year": 2025}, B_URUN), ({"year": 2024, "company_id": A}, URUN_SAYISI)])
def test_urunler_ucu_kapsam(adm, q, beklenen):
    j = adm.get(f"/api/suppliers/{TED}/urunler", params={**q, "limit": 500}).json()
    assert j["total"] == beklenen
    assert len(j["data"]) == beklenen
    assert adm.get(f"/api/suppliers/{TED}", params=q).json()["top_products_total"] == beklenen


def test_urunler_ucu_gecersiz_sayfa_422(adm):
    assert adm.get(f"/api/suppliers/{TED}/urunler", params={"limit": 0}).status_code == 422
    assert adm.get(f"/api/suppliers/{TED}/urunler", params={"limit": 501}).status_code == 422
    assert adm.get(f"/api/suppliers/{TED}/urunler", params={"offset": -1}).status_code == 422


def test_urunler_ucu_firma_yetkisi(adm):
    r = adm.post("/api/auth/users", json={"username": "izle_35d", "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200, r.text
    uid = next(u["id"] for u in adm.get("/api/auth/users").json() if u["username"] == "izle_35d")
    _firma_ver(adm, uid, [A], tum=False)
    from app.main import app
    iz = TestClient(app)
    assert iz.post("/api/auth/login", json={"username": "izle_35d", "password": "Gecici-1234"}).status_code == 200
    assert iz.post("/api/auth/change-password",
                   json={"old_password": "Gecici-1234", "new_password": "Izleyici-35D-2026"}).status_code == 200
    assert iz.get(f"/api/suppliers/{TED}/urunler", params={"company_id": B}).status_code == 403
    j = iz.get(f"/api/suppliers/{TED}/urunler", params={"limit": 500}).json()
    assert j["total"] == URUN_SAYISI                                               # B'nin 3 ürünü sızmaz
    assert all(p["product_id"] <= URUN_SAYISI for p in j["data"])
    assert iz.get(f"/api/suppliers/{TED}", params={}).json()["top_products_total"] == URUN_SAYISI


# ── Sipariş › son siparişler ───────────────────────────────────────────────────────────────────────

def test_siparis_son_siparisler_gercek_toplam_ve_kimlik(adm):
    p = adm.get("/api/orders/1/process").json()
    assert len(p["supplier_history"]) == 5
    assert all(isinstance(h["id"], int) for h in p["supplier_history"])
    assert p["supplier_history_total"] == URUN_SAYISI + B_URUN - 1                 # bu sipariş hariç
    assert "kur çevrimli" in p["basis"]["total_spend"]                             # etiket: TL karşılığı


# ── Ürün › Siparişler: sayfalı uç (ürün çekmecesiyle aynı kapsam) ──────────────────────────────────

def test_urun_siparisleri_sayfali_uc(adm, db_path):
    # ürün 5'i 19 siparişte daha al (A firması) → toplam 20 kalem; ilk 15 + kalan 5, çakışma yok
    c = sqlite3.connect(db_path)
    for k in range(1, 20):
        oid = 500 + k
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate)"
                  " VALUES (?, ?, ?, 2, ?, 'TRY', 1.0)", (oid, f"S5-{k}", A, f"2023-01-{k:02d}"))
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, delivery_status)"
                  " VALUES (?, 5, 1, 'AD', 3, 3, 'OK')", (oid,))
    c.commit()
    c.close()
    j1 = adm.get("/api/analytics/product/5/siparisler").json()
    assert j1["total"] == 20 and len(j1["data"]) == 15                            # varsayılan ilk 15
    assert j1["data"][0]["id"] == 5 and j1["data"][0]["supplier_id"] == TED       # en yeni: 2024; satır → sipariş, ad → tedarikçi
    j2 = adm.get("/api/analytics/product/5/siparisler", params={"limit": 50, "offset": 15}).json()
    assert len(j2["data"]) == 5
    kimlik = [r["item_id"] for r in j1["data"] + j2["data"]]
    assert len(set(kimlik)) == 20
    assert adm.get("/api/analytics/product/5/siparisler", params={"company_id": B}).json()["total"] == 0
    assert adm.get("/api/analytics/product/5/siparisler", params={"year": 2023}).json()["total"] == 19
    assert adm.get("/api/analytics/product/5/siparisler", params={"limit": 0}).status_code == 422


# ── Denetim düzeltmeleri (DENETIM-35D) ─────────────────────────────────────────────────────────────

def test_urun_siparisleri_para_birimi_doner(adm, db_path):
    """Birim fiyat kalemin kendi para biriminde: uç para birimini verir (karışık dövizde birimsiz fiyat yok)."""
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate)"
              " VALUES (601, 'S5-EUR', ?, 2, '2025-06-01', 'EUR', 35.0)", (A,))
    c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, delivery_status)"
              " VALUES (601, 5, 1, 'AD', 2, 2, 'OK')")
    c.commit()
    c.close()
    rows = adm.get("/api/analytics/product/5/siparisler").json()["data"]
    pb = {r["order_no"]: r["currency"] for r in rows}
    assert pb == {"S5-EUR": "EUR", "S-005": "TL"}                                   # yerel → TL (kur kuralıyla aynı tanım)


def test_urun_siparisleri_olmayan_urun_404(adm):
    assert adm.get("/api/analytics/product/999999/siparisler").status_code == 404
    assert adm.get("/api/analytics/product/999999").status_code == 404             # kardeş uçla aynı yanıt


from tests.test_t31a_ekip import _ayar, _izleyici, _kisi, _kisi_profili, _ozet, _tohum as _ekip_tohum  # noqa: E402


def test_kisi_isler_sayfalama_toplam_offset_ve_kimlik(admin_client, db_path):
    _ekip_tohum(db_path)
    _ayar(admin_client, az_veri_esik=1, ekip_esik=1)
    ay = _kisi(_ozet(admin_client, "satinalmaci", company_id=1), "ayşe")
    yol, q = f"/api/ekip/kisi/{ay['kisi_id']}", {"rol": "satinalmaci", "company_id": 1, "sayfa_boyu": 1}
    s1 = admin_client.get(yol, params={**q, "sayfa": 1}).json()["isler"]
    s2 = admin_client.get(yol, params={**q, "sayfa": 2}).json()["isler"]
    s3 = admin_client.get(yol, params={**q, "sayfa": 3}).json()["isler"]
    assert s1["toplam"] == s2["toplam"] == s3["toplam"] == 2
    assert len(s1["satirlar"]) == len(s2["satirlar"]) == 1 and s3["satirlar"] == []
    assert {s1["satirlar"][0]["kimlik"], s2["satirlar"][0]["kimlik"]} == {1, 2}       # çakışma / boşluk yok
    assert all(x["tedarikci_id"] == 1 for x in s1["satirlar"] + s2["satirlar"])     # satır → tedarikçi çekmecesi
    assert admin_client.get(yol, params={**q, "sayfa": 0}).status_code == 422


def test_kisi_isler_sonraki_sayfa_ekip_kisi_izni(admin_client, db_path):
    _ekip_tohum(db_path)
    _ayar(admin_client, az_veri_esik=1, ekip_esik=1)
    ay = _kisi(_ozet(admin_client, "satinalmaci"), "ayşe")
    v = _izleyici(admin_client, "izle_a", [1])
    yol = f"/api/ekip/kisi/{ay['kisi_id']}"
    assert v.get(yol, params={"rol": "satinalmaci", "sayfa": 2, "sayfa_boyu": 1}).status_code == 403   # izin yok
    _kisi_profili(admin_client, "izle_a", [1])
    r = v.get(yol, params={"rol": "satinalmaci", "sayfa": 2, "sayfa_boyu": 1})
    assert r.status_code == 200 and r.json()["isler"]["toplam"] == 2
    assert "GIZLI" not in r.text and "777777" not in r.text


def test_kisi_portfoy_ayni_adli_farkli_tedarikci_ayri_satir(admin_client, db_path):
    """KAPI kararı (Tur 35-D denetimi): anahtar (kimlik, ad) — aynı adlı iki farklı tedarikçi İKİ satırdır."""
    _ekip_tohum(db_path)
    c = sqlite3.connect(db_path)
    c.execute("UPDATE suppliers SET name = 'Uyd Ted 1' WHERE id = 2")
    c.execute("UPDATE purchase_orders SET supplier_id = 2 WHERE id = 2")              # Ayşe: S1 → ted 1, S2 → ted 2
    c.commit()
    c.close()
    _ayar(admin_client, az_veri_esik=1, ekip_esik=1)
    ay = _kisi(_ozet(admin_client, "satinalmaci", company_id=1), "ayşe")
    t = admin_client.get(f"/api/ekip/kisi/{ay['kisi_id']}", params={"rol": "satinalmaci", "company_id": 1}).json()
    satir = sorted((x["tedarikci_id"], x["tedarikci"], x["tutar_tl"]) for x in t["portfoy"]["tedarikciler"])
    assert satir == [(1, "Uyd Ted 1", 100.0), (2, "Uyd Ted 1", 200.0)]
