"""Tur 4 M1a taze-göz denetimi (DENETIM-m1a.md) bulgularının testleri — uydurma fixture.

Temel veri `test_m1_api._seed` (veri tarihi firma A: 2025-06-30). Ek satırlar:
  P11 A X 2025-06-10 TRY kur NULL   u6 7.000  OK/OK     → TL satırı, kur NULL olsa da tutara girer (B3)
  P12 A Y 2025-06-20 TRY            u7 2.000  Kısmen/Hiç → 10 günlük: gecikmiş DEĞİL (B6); faturasız (S2)
  P13 A Y 2025-01-05 TRY            u7 3.000  Fazla/OK  → fazla teslim bekleyen değil: gecikmiş DEĞİL (S1)
  P14 B Z 2025-09-30 TRY            u1 1.000  OK/OK     → B'nin tarihi A'dan sonra (B1)
  P1'e durum boş ikinci kalem (eski sipariş → sayılır), P6'ya durum boş kalem (yeni → sayılmaz) (B7)
  P9'a u5 ikinci kalem 60.000 (aynı sipariş) → u5 hâlâ 1 sipariş: tek kaynak DEĞİL (B4)
"""
import io
import sqlite3

import openpyxl
import pytest
from fastapi.testclient import TestClient

from tests.test_m1_api import _seed, _ids

F = "?company_id=1"


from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _ek(db_path):
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO products(id, code, name) VALUES(6,'U6','Urun 6'),(7,'U7','Urun 7')")
    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, "
          "exchange_rate, source) VALUES(?,?,?,?,?,?,?,'SA')")
    for r in [(11, 'P11', 1, 1, '2025-06-10', 'TRY', None), (12, 'P12', 1, 2, '2025-06-20', 'TRY', 1.0),
              (13, 'P13', 1, 2, '2025-01-05', 'TRY', 1.0), (14, 'P14', 2, 3, '2025-09-30', 'TRY', 1.0)]:
        x(po, r)
    oi = ("INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax, "
          "delivery_status, invoice_status, stock_entry_date) VALUES(?,?,?,?,?,?,?,?)")
    for r in [(11, 6, 1, 7000, 7000, 'OK', 'OK', '2025-06-12'), (12, 7, 1, 2000, 2000, 'Kısmen', 'Hiç', '2025-06-25'),
              (13, 7, 1, 3000, 3000, 'Fazla', 'OK', '2025-01-10'), (14, 1, 1, 1000, 1000, 'OK', 'OK', '2025-10-01'),
              (1, 6, 1, 10, 10, None, None, None), (6, 6, 1, 10, 10, None, None, None),
              (9, 5, 1, 60000, 60000, 'OK', 'OK', '2025-06-20')]:
        x(oi, r)
    c.commit()
    c.close()


@pytest.fixture
def api(admin_client, db_path):
    _seed(db_path)
    _ek(db_path)
    return admin_client


def _izleyici_a(admin):
    r = admin.post("/api/auth/users", json={"username": "iz_a", "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200
    uid = next(u["id"] for u in admin.get("/api/auth/users").json() if u["username"] == "iz_a")
    _firma_ver(admin, uid, [1], tum=False)
    from app.main import app
    iz = TestClient(app)
    iz.post("/api/auth/login", json={"username": "iz_a", "password": "Gecici-1234"})
    iz.post("/api/auth/change-password", json={"old_password": "Gecici-1234", "new_password": "Izleyici-A-2026"})
    return iz


# B1 — veri tarihi rolden bağımsız: firma seçen yönetici = o firmaya kısıtlı izleyici
def test_veri_tarihi_rolden_bagimsiz(api):
    iz = _izleyici_a(api)
    yon = api.get("/api/analytics/risk" + F).json()
    izl = iz.get("/api/analytics/risk").json()
    assert yon["basis"]["old_pending_orders"]["reference_date"] == "2025-06-30"
    assert izl["basis"]["old_pending_orders"]["reference_date"] == "2025-06-30"
    assert yon["totals"]["old_pending_orders"] == izl["totals"]["old_pending_orders"]
    # Tur 47 A: P1'in durumu boş + stok girişi boş kalemi açık → P1 (171 gün) de eski bekleyen/gecikmiş
    assert [o["age_days"] for o in yon["old_pending_orders"]] == [149, 171]
    assert _ids(api, "company_id=1&gecikmis=true") == _ids(iz, "gecikmis=true") == [1, 3]
    ry = api.get("/api/analytics/risky-suppliers" + F).json()["basis"]["late_invoice"]
    ri = iz.get("/api/analytics/risky-suppliers").json()["basis"]["late_invoice"]
    assert ry["item_count"] == ri["item_count"]
    # süzgeçsiz yönetici tüm grubun tarihini kullanır (B'nin 2025-09-30'u)
    assert api.get("/api/analytics/risk").json()["basis"]["old_pending_orders"]["reference_date"] == "2025-09-30"


# B3 — TL satırının kuru NULL ise "kur yok" sayılmaz
def test_tl_kuru_null_tutara_girer(api):
    k = api.get("/api/analytics/kpis" + F).json()
    assert k["total_spend"] == 411000 + 7000 + 2000 + 3000 + 20 + 60000
    assert k["basis"]["total_spend"]["missing_rate"] == 1          # yalnız P4 (USD kur 1,0)
    d = {r["id"]: r for r in api.get("/api/suppliers/").json()["data"]}
    assert d[1]["total_spend"] == 100000 + 7000 + 10 and d[1]["missing_rate_items"] == 1


# B4 — ≥2 SİPARİŞ (kalem değil)
def test_tek_kaynak_siparis_sayar_kalem_saymaz(api):
    b = api.get("/api/analytics/risk" + F).json()
    assert 5 not in [r["product_id"] for r in b["single_source_products"]]   # u5: 1 sipariş, 2 kalem


# B5 — Excel siparişler ucu yeni süzgeçleri uygular (listeyle aynı)
@pytest.mark.parametrize("q", [{"gecikmis": "true"}, {"faturasiz": "true"},
                               {"company_id": 1, "tek_kaynak": "true"}])
def test_excel_siparis_suzgecleri(api, q):
    lst = api.get("/api/orders/", params={**q, "page_size": 1000}).json()
    r = api.get("/api/export/orders.xlsx", params=q)
    assert r.status_code == 200
    rows = list(openpyxl.load_workbook(io.BytesIO(r.content))["Siparişler"].iter_rows(values_only=True))
    assert sorted(x[0] for x in rows[1:]) == sorted(d["order_no"] for d in lst["data"])
    assert len(rows) - 1 == lst["total"] > 0


# B6 + S1 + S2 — yaş veri tarihine göre; fazla teslim bekleyen değil; kısmen teslim faturasız
def test_gecikmis_ve_faturasiz_tanimlari(api):
    # P12 10 gün, P13 'Fazla'. Tur 47 A: P1 (durumu boş, stok girişi boş kalem → açık) gecikmiş sayılır
    assert _ids(api, "company_id=1&gecikmis=true") == [1, 3]
    assert _ids(api, "company_id=1&faturasiz=true") == [2, 6, 12]
    # Tedarikçi listesinde firma süzgeci yok: veri tarihi görünür verinin en sonu. A'ya kısıtlı izleyici
    # için 2025-06-30 → P12 (10 gün) gecikmiş değil. Süzgeçsiz yönetici için grup tarihi 2025-09-30
    # (B'nin P14'ü) → P12 102 gün, gecikmiş (REF_KURALI; bilerek).
    iz = _izleyici_a(api)
    d = {r["id"]: r for r in iz.get("/api/suppliers/").json()["data"]}
    assert d[2]["risk"]["delayed_orders"] == 0
    assert d[2]["risk"]["delivered_uninvoiced_items"] == 1
    y = {r["id"]: r for r in api.get("/api/suppliers/").json()["data"]}
    assert y[2]["risk"]["delayed_orders"] == 1


# B7 — durum boş kalem yalnız yaş eşiğini geçmiş siparişlerde sayılır
def test_durum_bos_kalem_yalniz_eski_sipariste(api):
    b = api.get("/api/analytics/risk" + F).json()
    # Tur 47 A tek açık tanımı: P1'in durumu boş kalemi stok girişi de boş → teslim edilmemiş, AÇIK sayılır (dışlanmaz);
    # sayaç yalnız gerçekten dışarıda kalan durumu boş kalemi sayar → 0 (eskiden 1)
    assert b["basis"]["old_pending_orders"]["excluded_null_delivery_status"] == 0


# Tedarikçi Excel'i sekme süzgecini alır
def test_tedarikci_excel_sekme(api):
    api.put("/api/settings/analiz_tek_kaynak_esik_tl", json={"value": "1000"})
    lst = api.get("/api/suppliers/?sekme=tek_kaynakli").json()
    r = api.get("/api/export/suppliers.xlsx", params={"sekme": "tek_kaynakli"})
    rows = list(openpyxl.load_workbook(io.BytesIO(r.content))["Tedarikçiler"].iter_rows(values_only=True))
    assert len(rows) - 1 == lst["total"] >= 1
    assert api.get("/api/export/suppliers.xlsx", params={"sekme": "yok"}).status_code == 400


# S3 — sonsuz/bozuk ayar varsayılana düşer, uç 500 dönmez
@pytest.mark.parametrize("v", ["inf", "-inf", "nan", "1e400"])
def test_ayar_sonsuz_varsayilana_duser(api, v):
    api.put("/api/settings/analiz_gecikme_esik_gun", json={"value": v})
    api.put("/api/settings/analiz_tek_kaynak_min_siparis", json={"value": v})
    r = api.get("/api/analytics/risk" + F)
    assert r.status_code == 200
    assert r.json()["basis"]["old_pending_orders"]["threshold_days"] == 90


# Sipariş detayı yaş/gecikme göstergesi için veri tarihini verir ("bugün" değil; firma süzgecine uyar)
def test_siparis_detayi_veri_tarihi(api):
    d = api.get("/api/orders/3").json()                 # P3: firma A, 2025-02-01, bekliyor
    assert d["basis"]["reference_date"] == "2025-06-30"  # A'nın en son onayı (B'nin 2025-09-30'u değil)
    assert d["basis"]["threshold_days"] == 90
    d14 = api.get("/api/orders/14").json()               # P14: firma B
    assert d14["basis"]["reference_date"] == "2025-09-30"
