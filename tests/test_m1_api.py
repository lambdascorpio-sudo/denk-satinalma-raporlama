"""Tur 4 M1 — API genişletme: tek kaynak tanımı, risk ucu, sipariş süzgeçleri, kur çevrimli tedarikçi
listesi, eski backlog (kpis null, pareto paydası, geç fatura eşiği). Uydurma fixture; gerçek veri YOK.

Veri tarihi (en son onay) = 2025-06-30. 12 ay penceresi: (2024-06-30, 2025-06-30].
  P1  A  X  2025-01-10 TRY  u1 30.000  OK/OK
  P2  A  X  2025-03-10 TRY  u1 30.000  OK/Hiç (stok 2025-03-20 → 102 gün faturasız)
  P3  A  X  2025-02-01 USD kur 40  u2 1.000 (=40.000 TL)  Hiç/Hiç (149 gün bekliyor → gecikmiş)
  P4  A  X  2025-05-01 USD kur 1,0 (= KUR YOK) u2 1.000  OK/OK
  P5  A  Y  2025-06-01 TRY  u3 70.000  OK/OK
  P6  A  Z  2025-06-30 TRY  u3 1.000   OK/Hiç (stok 2025-06-30 → 0 gün, eşik altı)
  P7  A  Y  2023-01-01 TRY  u4 90.000  OK/OK (pencere dışı)
  P8  A  Y  2025-04-01 TRY  u4 90.000  OK/OK
  P9  A  Y  2025-06-15 TRY  u5 60.000  OK/OK (tek sipariş)
  P10 B  Z  2025-06-20 TRY  u1 5.000   OK/OK (B firması: u1'e ikinci tedarikçi — yalnız B'yi görende)
Tek kaynak (firma A, eşik 50.000): u1 ✓ (2 sipariş, X, 60.000) · u2 ✗ eşik altı (40.000; kursuz P4 girmez)
· u3 ✗ çok tedarikçi · u4 ✗ pencerede 1 sipariş · u5 ✗ 1 sipariş.
"""
import sqlite3

import pytest
from fastapi.testclient import TestClient

F = "?company_id=1"


from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _seed(db_path):
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO companies(id, code, name) VALUES(1,'A1','Firma A'),(2,'B2','Firma B')")
    x("INSERT INTO suppliers(id, name) VALUES(1,'Ted X'),(2,'Ted Y'),(3,'Ted Z')")
    x("INSERT INTO products(id, code, name) VALUES(1,'U1','Urun 1'),(2,'U2','Urun 2'),(3,'U3','Urun 3'),"
      "(4,'U4','Urun 4'),(5,'U5','Urun 5')")
    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, "
          "exchange_rate, source) VALUES(?,?,?,?,?,?,?,'SA')")
    for r in [(1, 'P1', 1, 1, '2025-01-10', 'TRY', 1.0), (2, 'P2', 1, 1, '2025-03-10', 'TRY', 1.0),
              (3, 'P3', 1, 1, '2025-02-01', 'USD', 40.0), (4, 'P4', 1, 1, '2025-05-01', 'USD', 1.0),
              (5, 'P5', 1, 2, '2025-06-01', 'TRY', 1.0), (6, 'P6', 1, 3, '2025-06-30', 'TRY', 1.0),
              (7, 'P7', 1, 2, '2023-01-01', 'TRY', 1.0), (8, 'P8', 1, 2, '2025-04-01', 'TRY', 1.0),
              (9, 'P9', 1, 2, '2025-06-15', 'TRY', 1.0), (10, 'P10', 2, 3, '2025-06-20', 'TRY', 1.0)]:
        x(po, r)
    oi = ("INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax, "
          "delivery_status, invoice_status, stock_entry_date) VALUES(?,?,?,?,?,?,?,?)")
    for r in [(1, 1, 1, 30000, 30000, 'OK', 'OK', '2025-01-20'), (2, 1, 1, 30000, 30000, 'OK', 'Hiç', '2025-03-20'),
              (3, 2, 1, 1000, 1000, 'Hiç', 'Hiç', None), (4, 2, 1, 1000, 1000, 'OK', 'OK', '2025-05-10'),
              (5, 3, 1, 70000, 70000, 'OK', 'OK', '2025-06-05'), (6, 3, 1, 1000, 1000, 'OK', 'Hiç', '2025-06-30'),
              (7, 4, 1, 90000, 90000, 'OK', 'OK', '2023-01-05'), (8, 4, 1, 90000, 90000, 'OK', 'OK', '2025-04-05'),
              (9, 5, 1, 60000, 60000, 'OK', 'OK', '2025-06-20'), (10, 1, 1, 5000, 5000, 'OK', 'OK', '2025-06-25')]:
        x(oi, r)
    c.commit()
    c.close()


@pytest.fixture
def api(admin_client, db_path):
    _seed(db_path)
    return admin_client


# ── 1) Tek kaynak tanımı ──────────────────────────────────────────────────────

def test_tek_kaynak_yeni_tanim(api):
    b = api.get("/api/analytics/risk" + F).json()
    ss = b["basis"]["single_source_products"]
    assert [r["product_id"] for r in b["single_source_products"]] == [1]
    r = b["single_source_products"][0]
    assert (r["supplier_id"], r["order_count"], r["total_spend"]) == (1, 2, 60000)
    assert ss["reference_date"] == "2025-06-30" and ss["window_start"] == "2024-06-30"
    assert ss["threshold_try"] == 50000 and ss["min_orders"] == 2 and "tek tedarikçi" in ss["tanim"]
    assert ss["legacy_definition_count"] == 4          # eski tanım: u1, u2, u4, u5
    assert ss["excluded_under_min_orders"] == 2        # u4 (pencerede 1), u5
    assert ss["excluded_below_threshold"] == 1         # u2
    assert ss["excluded_multi_supplier"] == 1          # u3
    assert b["totals"]["single_source_products"] == {"count": 1, "amount": 60000}


def test_tek_kaynak_esigi_ayardan(api):
    assert api.put("/api/settings/analiz_tek_kaynak_esik_tl", json={"value": "30000"}).status_code == 200
    b = api.get("/api/analytics/risk" + F).json()
    assert sorted(r["product_id"] for r in b["single_source_products"]) == [1, 2]   # u2 40.000 ≥ 30.000
    assert b["basis"]["single_source_products"]["threshold_try"] == 30000


def test_tek_kaynak_baska_firma_verisinden_etkilenmez(api):
    """B'nin u1 siparişi (Z) yönetici için u1'i çok tedarikçili yapar; firma A süzgecinde u1 tek kaynaktır."""
    tum = api.get("/api/analytics/risk").json()
    assert 1 not in [r["product_id"] for r in tum["single_source_products"]]
    assert [r["product_id"] for r in api.get("/api/analytics/risk" + F).json()["single_source_products"]] == [1]


# ── 2) Risk ucu: kimlik, toplam, sayfa, veri tarihi ─────────────────────────

def test_risk_kimlik_toplam_ve_sayfa(api):
    b = api.get("/api/analytics/risk" + F).json()
    old = b["old_pending_orders"]
    assert [(o["order_id"], o["supplier_id"], o["age_days"], o["company_id"]) for o in old] == [(3, 1, 149, 1)]
    assert old[0]["total_spend"] == 40000                         # USD 1.000 × 40
    assert b["basis"]["old_pending_orders"]["reference_date"] == "2025-06-30"
    li = b["late_invoice_suppliers"]
    assert [(x["supplier_id"], x["count"]) for x in li] == [(1, 1), (3, 1)]
    assert b["totals"]["late_invoice_suppliers"]["amount"] == 31000
    s2 = api.get("/api/analytics/risk" + F + "&limit=1&offset=1").json()
    assert [x["supplier_id"] for x in s2["late_invoice_suppliers"]] == [3]
    assert s2["totals"] == b["totals"] and s2["single_source_products"] == []


def test_risk_gecikmis_yil_suzgecine_uyar(api):
    b = api.get("/api/analytics/risk?year=2024").json()
    assert b["old_pending_orders"] == [] and b["totals"]["old_pending_orders"]["count"] == 0


def test_risk_gecikme_esigi_ayardan(api):
    api.put("/api/settings/analiz_gecikme_esik_gun", json={"value": "200"})
    assert api.get("/api/analytics/risk" + F).json()["totals"]["old_pending_orders"]["count"] == 0


# ── 3) Sipariş süzgeçleri ve yeni alanlar ────────────────────────────────────

def _ids(api, q):
    return sorted(r["id"] for r in api.get("/api/orders/?page_size=100&" + q).json()["data"])


def test_siparis_suzgecleri(api):
    assert _ids(api, "gecikmis=true") == [3]
    assert _ids(api, "faturasiz=true") == [2, 6]
    assert _ids(api, "company_id=1&tek_kaynak=true") == [1, 2]
    assert _ids(api, "tek_kaynak=true") == []                   # yönetici: u1 çok tedarikçili
    assert _ids(api, "company_id=1&tek_kaynak=true&faturasiz=true") == [2]
    body = api.get("/api/orders/?gecikmis=true").json()
    assert body["basis"]["suzgecler"]["gecikmis"]["threshold_days"] == 90


def test_siparis_satiri_alanlari(api):
    r = next(x for x in api.get("/api/orders/?page_size=100").json()["data"] if x["id"] == 2)
    assert r["supplier_id"] == 1 and r["company_name"] == "Firma A"
    assert (r["delivered_items"], r["delivery_known_items"], r["invoiced_items"],
            r["invoice_known_items"], r["delivered_uninvoiced_items"]) == (1, 1, 0, 1, 1)
    p4 = next(x for x in api.get("/api/orders/?page_size=100").json()["data"] if x["id"] == 4)
    assert p4["total_try"] is None and p4["missing_rate_items"] == 1     # kur 1,0 döviz → kur yok


# ── 4) Tedarikçi listesi: kur çevrimi, pay, eğilim, risk, sekme ─────────────

def test_tedarikci_toplam_kur_cevrimli(api):
    d = {r["id"]: r for r in api.get("/api/suppliers/").json()["data"]}
    assert d[1]["total_spend"] == 100000          # 30.000 + 30.000 + 1.000 USD × 40; P4 kursuz GİRMEZ
    assert d[1]["missing_rate_items"] == 1
    assert d[2]["total_spend"] == 310000 and d[3]["total_spend"] == 6000


def test_tedarikci_pay_egilim_risk(api):
    body = api.get("/api/suppliers/").json()
    d = {r["id"]: r for r in body["data"]}
    assert body["basis"]["grand_total_try"] == 416000
    assert d[1]["spend_share_pct"] == pytest.approx(100000 / 416000 * 100, abs=1e-3)
    assert [m["month"] for m in d[1]["trend_6m"]] == ["2025-01", "2025-02", "2025-03", "2025-04", "2025-05", "2025-06"]
    t = {m["month"]: m for m in d[1]["trend_6m"]}
    assert (t["2025-01"]["spend"], t["2025-02"]["spend"], t["2025-04"]["spend"]) == (30000, 40000, 0)
    assert t["2025-05"]["spend"] is None and t["2025-05"]["missing_rate_items"] == 1
    assert d[1]["risk"] == {"single_source_products": 0, "delayed_orders": 1, "delivered_uninvoiced_items": 1}
    assert [d[i]["segment"] for i in (2, 1, 3)] == ["strategic", "important", "routine"]   # önceki kümülatif: %0 · %74,5 · %98,6


def test_tedarikci_sekmeleri(api):
    api.put("/api/settings/analiz_tek_kaynak_esik_tl", json={"value": "1000"})
    # yönetici (tüm firmalar): u2 (X) ve u4 hariç; u5 1 sipariş → tek kaynaklı tedarikçi = X (u2)
    assert [r["id"] for r in api.get("/api/suppliers/?sekme=tek_kaynakli").json()["data"]] == [1]
    assert [r["id"] for r in api.get("/api/suppliers/?sekme=stratejik").json()["data"]] == [2]   # Y (%74,5): öncesi %0 → stratejik
    assert api.get("/api/suppliers/?sekme=yok").status_code == 400


# ── 8) Eski backlog ──────────────────────────────────────────────────────────

def test_kpis_veri_yokken_null(api):
    k = api.get("/api/analytics/kpis?year=1999").json()
    assert k["total_spend"] is None and k["hhi"] is None
    assert k["basis"]["total_spend"]["zero_because_no_data"] is True


def test_kpis_kur_yok_toplama_girmez(api):
    k = api.get("/api/analytics/kpis" + F).json()
    assert k["total_spend"] == 411000              # A: 100.000 + 310.000 + 1.000; P4 (USD kur 1,0) hariç
    assert k["basis"]["total_spend"]["missing_rate"] == 1


def test_pareto_paydasi_tum_harcama(api, db_path):
    c = sqlite3.connect(db_path)
    c.executemany("INSERT INTO products(id, code, name) VALUES(?,?,?)", [(100 + i, f"K{i}", f"K{i}") for i in range(210)])
    c.executemany("INSERT INTO order_items(order_id, product_id, amount_excl_tax) VALUES(1,?,1000)",
                  [(100 + i,) for i in range(210)])
    c.commit(); c.close()
    r = api.get("/api/analytics/pareto")
    import json
    b = json.loads(r.headers["X-Basis"])
    rows = r.json()
    assert len(rows) == 200 and b["truncated_groups"] == 15
    assert b["cumulative_pct_denominator"] == pytest.approx(b["spend_total"])
    assert rows[-1]["cumulative_pct"] < 100          # 15 ürün listede yok → %100'e ulaşmaz


def test_gec_fatura_esigi(api):
    b = api.get("/api/analytics/risky-suppliers" + F).json()
    late = b["basis"]["late_invoice"]
    assert late["item_count"] == 1                   # P2 (102 gün); P6 (0 gün) eşik altı
    assert late["excluded_under_threshold"] == 1 and late["threshold_days"] == 30
    assert [x["avg_wait_days"] for x in b["late_invoice"]] == [102]


# ── Firma yetkisi: yeni alanlar/sayılar B verisi taşımaz ─────────────────────

def test_izleyici_a_yeni_alanlarda_b_gormez(admin_client, db_path):
    _seed(db_path)
    r = admin_client.post("/api/auth/users", json={"username": "iz_a", "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200
    uid = next(u["id"] for u in admin_client.get("/api/auth/users").json() if u["username"] == "iz_a")
    _firma_ver(admin_client, uid, [1], tum=False)
    from app.main import app
    iz = TestClient(app)
    iz.post("/api/auth/login", json={"username": "iz_a", "password": "Gecici-1234"})
    iz.post("/api/auth/change-password", json={"old_password": "Gecici-1234", "new_password": "Izleyici-A-2026"})
    # u1 izleyici için tek kaynak (B'nin Z siparişi görünmez)
    assert [r["product_id"] for r in iz.get("/api/analytics/risk").json()["single_source_products"]] == [1]
    sup = {r["id"]: r for r in iz.get("/api/suppliers/").json()["data"]}
    assert sup[3]["total_spend"] == 1000             # Z: yalnız A'daki P6 (B'nin 5.000'i yok)
    assert iz.get("/api/suppliers/").json()["basis"]["grand_total_try"] == 411000
    assert _ids(iz, "tek_kaynak=true") == [1, 2]
    assert 10 not in _ids(iz, "")
    assert iz.get("/api/orders/?company_id=2").status_code == 403
