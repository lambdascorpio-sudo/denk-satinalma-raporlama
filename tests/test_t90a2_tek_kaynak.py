"""Tur 90-A2 — satınalmacı süzgeci ("Benim verilerim") ürünün şirket genelindeki özelliğini değiştirmez (pano yalan söylemez).
Kök neden: metrikler.tek_kaynak süzgeçli kümede tedarikçi sayıyordu; Ali'nin süzgecinde Veli'nin ikinci tedarikçisi gizlenince
X ürünü sahte "tek kaynak" oluyordu. Kural (M.KAPSAM_HESAP_KURALI): HESAP firma/yıl + yetki kapsamından, süzgeç yalnız LİSTE.
Aynı sınıf: ürün tedarikçi sayısı (Ürünler, Pareto, Kraljic), yoğunlaşma (HHI), kilit kişi.
Tüm veri UYDURMADIR.

  Ürün X (10): Ali → T1 (firma 1, 2 sipariş) · Veli → T2 (firma 1, 1 sipariş)    → şirkette iki kaynak
  Ürün Y (11): yalnız Ali → T1 (firma 1, 2 sipariş)                               → gerçekten tek kaynak
  Ürün Z (12): Ali → T1 (firma 1, 2 sipariş) · Veli → T3 (FİRMA 2)                → firma 1 yetkilisi için tek kaynak
"""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from tests.test_firma_yetki_detektor import _giris, _izleyici_ac

ALI = "satinalmaci:Ali"
X, Y, Z = 10, 11, 12

TOHUM = """
INSERT INTO companies(id, code, name) VALUES (1, 'U01', 'Uyd Gida'), (2, 'U02', 'Uyd Ambalaj');
INSERT INTO suppliers(id, name) VALUES (1, 'Uyd T1'), (2, 'Uyd T2'), (3, 'Uyd T3');
INSERT INTO product_categories(id, name, parent_id) VALUES (1, 'Uyd Kok', NULL);
INSERT INTO products(id, code, name, category_id) VALUES
  (10, 'UY-X', 'Uyd Urun X', 1), (11, 'UY-Y', 'Uyd Urun Y', 1), (12, 'UY-Z', 'Uyd Urun Z', 1);
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, buyer,
                            approval_info) VALUES
  (1, 'U-1', 1, 1, '2026-03-01', 'TL', NULL, 'Ali',  NULL),
  (2, 'U-2', 1, 1, '2026-04-01', 'TL', NULL, 'Ali',  NULL),
  (3, 'U-3', 1, 2, '2026-05-01', 'TL', NULL, 'Veli', NULL),
  (4, 'U-4', 2, 3, '2026-06-01', 'TL', NULL, 'Veli', NULL);
INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status) VALUES
  (101, 1, 10, 1, 30000, 30000, 'OK'), (102, 1, 11, 1, 30000, 30000, 'OK'), (103, 1, 12, 1, 30000, 30000, 'OK'),
  (201, 2, 10, 1, 30000, 30000, 'OK'), (202, 2, 11, 1, 30000, 30000, 'OK'), (203, 2, 12, 1, 30000, 30000, 'OK'),
  (301, 3, 10, 1, 30000, 30000, 'OK'),
  (401, 4, 12, 1, 30000, 30000, 'OK');
"""


@pytest.fixture
def ortam(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.executescript(TOHUM)
    c.commit()
    c.close()
    uid = _izleyici_ac(admin_client, "ali", firmalar=[1])        # YALNIZ firma 1; kendi adıyla süzmek izin istemez
    r = admin_client.put(f"/api/auth/users/{uid}", json={"satinalmaci_adlari": ["Ali"]})
    assert r.status_code == 200, r.text
    from app.main import app
    ali = TestClient(app)
    _giris(ali, "ali", "Gecici-1234", "Ali-Kendi-2026")
    return admin_client, ali


def _get(client, yol, **q):
    r = client.get(yol, params=q)
    assert r.status_code == 200, (yol, r.text)
    return r.json()


def _tk(client, **q):
    return {r["product_id"]: r for r in _get(client, "/api/analytics/risk", limit=500, **q)["single_source_products"]}


def _urun_satirlari(d):
    """Yanıtta product_id + supplier_count taşıyan satırlar (liste/sözlük biçiminden bağımsız)."""
    out = {}

    def gez(x):
        if isinstance(x, dict):
            if "product_id" in x and "supplier_count" in x:
                out[x["product_id"]] = x
            for v in x.values():
                gez(v)
        elif isinstance(x, list):
            for v in x:
                gez(v)
    gez(d)
    return out


# ── 1) tek kaynak ───────────────────────────────────────────────────────────────────────────────────────────────────

def test_benim_verilerimde_iki_kaynakli_urun_tek_kaynak_degil(ortam):
    _, ali = ortam
    assert X not in _tk(ali)                             # süzgeçsiz: firma 1'de X iki tedarikçili (T1, T2)
    benim = _tk(ali, f=ALI)
    assert X not in benim                                # Veli'nin T2'si sayılır: şirket X'i iki kaynaktan alıyor
    assert Y in benim and benim[Y]["supplier_id"] == 1   # gerçekten tek kaynak olan kalır


def test_satir_degeri_suzgece_uyan_kisim_nitelik_kapsamdan(ortam):
    _, ali = ortam
    r = _get(ali, "/api/analytics/risk", limit=500, f=ALI)
    y = {x["product_id"]: x for x in r["single_source_products"]}[Y]
    assert y["order_count"] == 2 and y["total_spend"] == 60000 and y["kapsam_total_spend"] == 60000
    assert r["totals"]["single_source_products"]["count"] == len(r["single_source_products"])


def test_firma_yetkisi_disindaki_ikinci_tedarikci_sayilmaz(ortam):
    admin, ali = ortam
    assert Z not in _tk(admin)                           # tüm firmalar: Z'nin firma 2'de T3'ü var
    assert Z in _tk(ali) and Z in _tk(ali, f=ALI)        # firma 1 yetkilisi: firma 2 hiçbir hesaba girmez
    assert Z in _tk(admin, company_id=1)


def test_suzgecsiz_sonuc_eskisiyle_ayni(ortam):
    admin, ali = ortam
    for c, beklenen in ((admin, {Y}), (ali, {Y, Z})):
        r = _get(c, "/api/analytics/risk", limit=500)
        rows = {x["product_id"]: x for x in r["single_source_products"]}
        assert set(rows) == beklenen
        assert rows[Y]["order_count"] == 2 and rows[Y]["total_spend"] == 60000 and rows[Y]["supplier_id"] == 1
        assert rows[Y]["kapsam_order_count"] == rows[Y]["order_count"]
        assert r["basis"]["single_source_products"]["alan_suzgeci"] == "süzgeç yok — küme firma/yıl kapsamında"


def test_tedarikci_suzgeci_onlemi_korunur(ortam):
    admin, _ = ortam
    assert set(_tk(admin, company_id=1, f="tedarikci:1")) == {Y, Z}     # X'in T2'si gizlenmez
    assert set(_tk(admin, company_id=1, f="tedarikci:2")) == set()


# ── 2) tedarikçi sayısı (Ürünler, Pareto, Kraljic) ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("yol", ["/api/products/", "/api/analytics/pareto", "/api/analytics/kraljic"])
def test_urun_tedarikci_sayisi_kapsamdan(ortam, yol):
    admin, ali = ortam
    hepsi = _urun_satirlari(_get(ali, yol))
    benim = _urun_satirlari(_get(ali, yol, f=ALI))
    assert hepsi[X]["supplier_count"] == benim[X]["supplier_count"] == 2
    assert benim[Y]["supplier_count"] == 1
    assert hepsi[Z]["supplier_count"] == benim[Z]["supplier_count"] == 1          # firma 2'nin T3'ü sayılmaz
    assert _urun_satirlari(_get(admin, yol))[Z]["supplier_count"] == 2


# ── 3) yoğunlaşma (firma × kategori HHI) ────────────────────────────────────────────────────────────────────────────

def test_yogunlasma_benim_verilerimde_sirket_hhi(ortam):
    _, ali = ortam
    hepsi = _get(ali, "/api/analiz/risk-turleri")["turler"]["yogunlasma"]
    benim = _get(ali, "/api/analiz/risk-turleri", f=ALI)["turler"]["yogunlasma"]
    h = {(r["company_id"], r["grup_id"]): r for r in hepsi["satirlar"]}
    b = {(r["company_id"], r["grup_id"]): r for r in benim["satirlar"]}
    # firma 1: T1 180.000, T2 30.000 → iki tedarikçi, yoğun. Ali'nin süzgecinde T2 gizlenip satır düşmez, HHI aynı.
    assert (1, 1) in h and (1, 1) in b
    assert b[(1, 1)]["tedarikci"] == h[(1, 1)]["tedarikci"] == 2 and b[(1, 1)]["hhi"] == h[(1, 1)]["hhi"]
    assert all(r["company_id"] == 1 for r in hepsi["satirlar"] + benim["satirlar"])   # firma 2 yetki dışı


# ── 4) Tur 90 (KAPI): HİÇBİR alan süzgeci şirket geneli özelliği daraltmaz — evrak tipi de yalnız listeyi daraltır ─────

PO1 = "evrak_tipi:PO001"


@pytest.fixture
def evrakli(ortam, db_path):
    """U-1, U-2 (Ali → T1) PO001; U-3 (Veli → T2) ve U-4 PO002. PO001 süzgecinde X'in T2'si görünmez."""
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET order_type = CASE WHEN id IN (1, 2) THEN 'PO001' ELSE 'PO002' END")
    c.commit()
    c.close()
    return ortam


def test_evrak_tipi_suzgeci_sahte_tek_kaynak_uretmez(evrakli):
    admin, ali = evrakli
    for c, beklenen in ((ali, {Y, Z}), (admin, {Y})):
        r = _get(c, "/api/analytics/risk", limit=500, f=PO1)
        rows = {x["product_id"]: x for x in r["single_source_products"]}
        assert X not in rows                                    # şirket X'i T2'den de alıyor (PO002): tek kaynak DEĞİL
        assert set(rows) == beklenen
        assert r["totals"]["single_source_products"]["count"] == len(beklenen)
        b = r["basis"]["single_source_products"]
        assert b["alan_suzgeci"].startswith("uygulanır") and "HİÇBİR alan süzgeci" in b["alan_suzgeci"]
    from app.services.analytics import metrikler as M
    assert M.TEDARIKCI_SAYISI_DAYANAGI in _get(ali, "/api/analytics/risk", limit=5)["basis"]["single_source_products"]["tanim"]
    # Ürünler rozeti aynı hesaptan: X rozetsiz, Y tek kaynak
    rozet = {r["product_id"]: r["single_source"] for r in _get(ali, "/api/products/", f=PO1)["data"]}
    assert rozet[X] is False and rozet[Y] is True


@pytest.mark.parametrize("yol", ["/api/products/", "/api/analytics/pareto", "/api/analytics/kraljic"])
def test_evrak_tipi_suzgecinde_urun_tedarikci_sayisi_sirket_geneli(evrakli, yol):
    _, ali = evrakli
    s = _urun_satirlari(_get(ali, yol, f=PO1))
    assert s[X]["supplier_count"] == 2 and s[Y]["supplier_count"] == 1


def test_evrak_tipi_suzgecinde_yogunlasma_sirket_geneli(evrakli):
    _, ali = evrakli
    hepsi = {(r["company_id"], r["grup_id"]): r for r in _get(ali, "/api/analiz/risk-turleri")["turler"]["yogunlasma"]["satirlar"]}
    po1 = _get(ali, "/api/analiz/risk-turleri", f=PO1)["turler"]["yogunlasma"]
    b = {(r["company_id"], r["grup_id"]): r for r in po1["satirlar"]}
    assert b[(1, 1)]["tedarikci"] == hepsi[(1, 1)]["tedarikci"] == 2 and b[(1, 1)]["hhi"] == hepsi[(1, 1)]["hhi"]


def test_urun_cekmecesi_tedarikci_sayisi_sirket_geneli(evrakli):
    _, ali = evrakli
    suzgecsiz = _get(ali, f"/api/analytics/product/{X}")
    assert suzgecsiz["supplier_count"] is None                 # süzgeç yok: arayüz listedeki sayıyı kullanır (aynı küme)
    d = _get(ali, f"/api/analytics/product/{X}", f=PO1)
    assert {r["supplier_id"] for r in d["supplier_comparison"]} == {1}   # LİSTE süzgeçle daralır
    assert d["supplier_count"] == 2                            # sayı şirket genelinden: X'in T2'si sayılır
    assert "şirket genelinden" in d["basis"]["tedarikci_sayisi_kurali"]
    assert _get(ali, f"/api/analytics/product/{Y}", f=PO1)["supplier_count"] == 1
