"""
A) Ortak yıl/firma filtresi (app/filters.py) parametreli çalışıyor mu + SQL injection kalkanı.
B) /api/analytics/lead-time yanıtı küçültüldü mü (data <=200, total_rows doğru).
C) orders.py N+1 giderildikten sonra item_price_avgs sonucu aynı mı.
"""
import sqlite3

import pytest


def _seed_filtre_verisi(db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1,'01','Firma A')")
    c.execute("INSERT INTO companies(id, code, name) VALUES(2,'02','Firma B')")
    c.execute("INSERT INTO suppliers(id, name) VALUES(1,'Tedarikci X')")
    # Firma 1 / 2025
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date) "
              "VALUES(1,'P1',1,1,'2025-03-01')")
    c.execute("INSERT INTO order_items(order_id, amount_excl_tax, delivery_status) VALUES(1,100,'OK')")
    # Firma 1 / 2026
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date) "
              "VALUES(2,'P2',1,1,'2026-03-01')")
    c.execute("INSERT INTO order_items(order_id, amount_excl_tax, delivery_status) VALUES(2,100,'OK')")
    # Firma 2 / 2025
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date) "
              "VALUES(3,'P3',2,1,'2025-05-01')")
    c.execute("INSERT INTO order_items(order_id, amount_excl_tax, delivery_status) VALUES(3,100,'OK')")
    # Firma 2 / 2026
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date) "
              "VALUES(4,'P4',2,1,'2026-05-01')")
    c.execute("INSERT INTO order_items(order_id, amount_excl_tax, delivery_status) VALUES(4,100,'OK')")
    c.commit()
    c.close()


# ── A) Filtreli analiz uçları ───────────────────────────────────────────────

@pytest.mark.parametrize("qs, beklenen_order_count", [
    ("", 4),
    ("?year=2025", 2),
    ("?company_id=1", 2),
    ("?year=2025&company_id=1", 1),
])
def test_kpis_filtre_dogru_sayar(admin_client, db_path, qs, beklenen_order_count):
    _seed_filtre_verisi(db_path)
    r = admin_client.get(f"/api/analytics/kpis{qs}")
    assert r.status_code == 200
    assert r.json()["order_count"] == beklenen_order_count


@pytest.mark.parametrize("endpoint", [
    "/api/analytics/kpis", "/api/analytics/monthly-trend", "/api/analytics/pareto",
    "/api/analytics/kraljic", "/api/analytics/supplier-scorecard", "/api/analytics/supplier-spend",
    "/api/analytics/sankey", "/api/analytics/lead-time", "/api/analytics/risk",
    "/api/analytics/supplier-segments", "/api/analytics/payments", "/api/analytics/firm-discipline",
    "/api/analytics/requestor-activity", "/api/analytics/approval-process", "/api/analytics/risky-suppliers",
    "/api/analytics/lead-time-karne", "/api/analytics/stock-delay", "/api/analytics/category-spend",
    "/api/orders/types/list",
])
def test_filtreli_uclar_200_doner(admin_client, db_path, endpoint):
    _seed_filtre_verisi(db_path)
    r = admin_client.get(f"{endpoint}?year=2025&company_id=1")
    assert r.status_code == 200


# ── A) SQL injection regresyon kalkanı ──────────────────────────────────────

@pytest.mark.parametrize("endpoint", [
    "/api/analytics/kpis", "/api/orders/types/list",
])
def test_sql_injection_denemesi_422_doner(admin_client, db_path, endpoint):
    _seed_filtre_verisi(db_path)
    r = admin_client.get(f"{endpoint}?year=2026' OR '1'='1")
    assert r.status_code == 422


# ── B) lead-time yanıtı küçültüldü ───────────────────────────────────────────

def _seed_lead_time_verisi(db_path, n=250):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1,'01','Firma A')")
    c.execute("INSERT INTO suppliers(id, name) VALUES(1,'Tedarikci X')")
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date) "
              "VALUES(1,'P1',1,1,'2026-01-01')")
    for i in range(n):
        stok_tarihi = f"2026-01-{(i % 27) + 1:02d}"
        c.execute(
            "INSERT INTO order_items(order_id, amount_excl_tax, delivery_status, stock_entry_date) "
            "VALUES(1, 10, 'OK', ?)", (stok_tarihi,)
        )
    c.commit()
    c.close()


def test_lead_time_yaniti_kucultuldu(admin_client, db_path):
    _seed_lead_time_verisi(db_path, n=250)
    r = admin_client.get("/api/analytics/lead-time?year=2026&company_id=1")
    assert r.status_code == 200
    body = r.json()
    assert body["total_rows"] == 250
    assert len(body["data"]) <= 200
    assert "histogram" in body and "order_to_stock" in body["histogram"]
    assert "slowest_suppliers" in body
    assert "stats" in body and "order_to_stock" in body["stats"]


# ── C) N+1 giderildikten sonra item_price_avgs aynı sonucu verir ───────────

def _seed_order_process_verisi(db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1,'01','Firma A')")
    c.execute("INSERT INTO suppliers(id, name) VALUES(1,'Tedarikci X')")
    c.execute("INSERT INTO products(id, name) VALUES(1,'Urun 1')")
    c.execute("INSERT INTO products(id, name) VALUES(2,'Urun 2')")
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, request_date) "
              "VALUES(100,'P100',1,1,'2026-01-01','2025-12-01')")
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date) "
              "VALUES(101,'P101',1,1,'2026-02-01')")
    # Sorgunun altında olan sipariş: ürün 1 (100) ve ürün 2 (50)
    c.execute("INSERT INTO order_items(order_id, product_id, unit_price, amount_excl_tax, delivery_status) "
              "VALUES(100, 1, 100, 100, 'OK')")
    c.execute("INSERT INTO order_items(order_id, product_id, unit_price, amount_excl_tax, delivery_status) "
              "VALUES(100, 2, 50, 50, 'OK')")
    # Başka sipariş: ürün 1'in tarihsel fiyat geçmişini besler (200, 300)
    c.execute("INSERT INTO order_items(order_id, product_id, unit_price, amount_excl_tax, delivery_status) "
              "VALUES(101, 1, 200, 200, 'OK')")
    c.execute("INSERT INTO order_items(order_id, product_id, unit_price, amount_excl_tax, delivery_status) "
              "VALUES(101, 1, 300, 300, 'OK')")
    c.commit()
    c.close()


def test_order_process_item_price_avgs_n1_sonrasi_dogru(admin_client, db_path):
    _seed_order_process_verisi(db_path)
    r = admin_client.get("/api/orders/100/process")
    assert r.status_code == 200
    avgs = r.json()["item_price_avgs"]
    # Tur 4 M1b: ortalama ürün + para birimi + ölçü birimi başına; n ve anahtar yanıtta
    assert avgs["1"] == {"avg": 200.0, "min": 100.0, "n": 3, "currency": "TL", "unit": ""}
    assert avgs["2"] == {"avg": 50.0, "min": 50.0, "n": 1, "currency": "TL", "unit": ""}
