"""
Kırmızı çizgi 1 — "Pano yalan söylemez": /kpis, /lead-time, /monthly-trend yanıtlarındaki
`basis` (dayanak) sayıları elle kurulmuş veriyle BİREBİR karşılaştırılır.

Veri deseni (iki firma, iki yıl):
- Kalem A (sipariş 1, Firma 1, 2025): normal — stok tarihi var, teslim OK, TRY, tutar var.
- Kalem B (sipariş 1, Firma 1, 2025): stok tarihi 1975 (importer/init_db açılışında NULL'a
  döner) → avg_lead_time'a girmez, missing_stock_date sayılır.
- Kalem C (sipariş 2, Firma 1, 2025): teslim durumu boş (''), tutar boş (NULL).
- Kalem D (sipariş 3, Firma 1, 2025): USD, exchange_rate NULL → missing_rate.
- Kalem E (sipariş 4, Firma 1, 2025): negatif lead time (stok tarihi onaydan önce).
- Kalem F (sipariş 5, Firma 1, 2025): 400 günlük lead time (>365).
- Kalem G (sipariş 6, Firma 2, 2026): kontrol grubu — filtre dışı kalmalı.
- Kalem H (sipariş 7, Firma 1, 2025): currency='TL' — ERP dökümlerinde yerel para birimi
  TRY değil TL yazılıyor; non_try_items'a GİRMEMELİ.
"""
import sqlite3

import pytest

from app.database import _clean_placeholder_dates


def _seed(db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1,'01','Firma A')")
    c.execute("INSERT INTO companies(id, code, name) VALUES(2,'02','Firma B')")
    c.execute("INSERT INTO suppliers(id, name) VALUES(1,'Tedarikci X')")

    # Sipariş 1 — normal kalem (A) + 1975 stok tarihli kalem (B)
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate) "
              "VALUES(1,'P1',1,1,'2025-01-10','TRY',1.0)")
    c.execute("INSERT INTO order_items(order_id, amount_excl_tax, delivery_status, stock_entry_date) "
              "VALUES(1, 100, 'OK', '2025-01-20')")  # A: lead=10
    c.execute("INSERT INTO order_items(order_id, amount_excl_tax, delivery_status, stock_entry_date) "
              "VALUES(1, 100, 'OK', '1975-01-01')")  # B: 1975 -> init_db'de NULL'a doner

    # Sipariş 2 — teslim durumu boş, tutar boş (C)
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate) "
              "VALUES(2,'P2',1,1,'2025-02-10','TRY',1.0)")
    c.execute("INSERT INTO order_items(order_id, amount_excl_tax, delivery_status, stock_entry_date) "
              "VALUES(2, NULL, '', NULL)")  # C

    # Sipariş 3 — USD, kur boş (D)
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate) "
              "VALUES(3,'P3',1,1,'2025-03-10','USD',NULL)")
    c.execute("INSERT INTO order_items(order_id, amount_excl_tax, delivery_status, stock_entry_date) "
              "VALUES(3, 200, 'OK', '2025-03-15')")  # D

    # Sipariş 4 — negatif lead time (E): stok tarihi onaydan ÖNCE
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate) "
              "VALUES(4,'P4',1,1,'2025-04-10','TRY',1.0)")
    c.execute("INSERT INTO order_items(order_id, amount_excl_tax, delivery_status, stock_entry_date) "
              "VALUES(4, 50, 'OK', '2025-04-05')")  # E: lead=-5

    # Sipariş 5 — 400 günlük lead time (F)
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate) "
              "VALUES(5,'P5',1,1,'2025-05-10','TRY',1.0)")
    c.execute("INSERT INTO order_items(order_id, amount_excl_tax, delivery_status, stock_entry_date) "
              "VALUES(5, 75, 'OK', '2026-06-14')")  # F: lead=400

    # Sipariş 6 — Firma 2 / 2026, kontrol grubu (filtre dışı kalmalı)
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate) "
              "VALUES(6,'P6',2,1,'2026-01-10','TRY',1.0)")
    c.execute("INSERT INTO order_items(order_id, amount_excl_tax, delivery_status, stock_entry_date) "
              "VALUES(6, 500, 'OK', '2026-01-12')")  # G

    # Sipariş 7 — Firma 1 / 2025, currency='TL' (ERP dökümleri TRY yerine TL kullanabilir;
    # importer.py satır 495: yerel para birimi kümesi ('TRY','TL')). non_try'a GİRMEMELİ.
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate) "
              "VALUES(7,'P7',1,1,'2025-06-10','TL',1.0)")
    c.execute("INSERT INTO order_items(order_id, amount_excl_tax, delivery_status, stock_entry_date) "
              "VALUES(7, 90, 'OK', '2025-06-15')")  # H

    # Üründe importer 1975 gibi yer tutucu tarihleri hiç yazmaz (parse-time None);
    # burada üretim davranışını taklit etmek için init_db'nin çalıştırdığı AYNI temizliği
    # (database._clean_placeholder_dates) elle çağırıyoruz — B kalemi 1975 -> NULL olur.
    _clean_placeholder_dates(c)
    c.commit()
    c.close()


# ── /kpis basis ──────────────────────────────────────────────────────────────

def test_kpis_basis_filtresiz(admin_client, db_path):
    _seed(db_path)
    r = admin_client.get("/api/analytics/kpis")
    assert r.status_code == 200
    b = r.json()["basis"]

    # 8 kalem toplam (A..H), 7 sipariş
    assert b["order_count"] == 7
    assert b["item_count"] == 8
    assert b["period"] == {"year": None, "company_id": None}
    assert b["date_range"]["min"] == "2025-01-10"
    assert b["date_range"]["max"] == "2026-01-10"

    # avg_lead_time: A(10), B(1975->NULL, disi), C(NULL stok), D(5), E(-5), F(400), G(2), H(5)
    # Ortak sure kurali (KAPI 2026-09-25, app.filters.lead_ok): negatif (E) ve 365 ustu (F) DISLANIR.
    # n = iki tarih dolu VE 0..365 gun = A, D, G, H = 4 (eskiden E ve F de ortalamaya giriyordu: 6)
    assert b["avg_lead_time"]["n"] == 4
    assert b["avg_lead_time"]["excluded_negative"] == 1   # E
    assert b["avg_lead_time"]["excluded_over_365"] == 1   # F
    # missing_stock_date = stok tarihi NULL olan kalemler = B(1975->NULL), C = 2
    assert b["avg_lead_time"]["missing_stock_date"] == 2

    # otif: ortak kural (app.filters.otif_sql) — teslim durumu bos kalem (C) paydadan CIKAR.
    # n = durumu bilinen kalem = 8 - C = 7 (eskiden COUNT(*) = 8; C "zamaninda degil" sayiliyordu)
    assert b["otif_pct"]["n"] == 7
    # missing_delivery_status = C (delivery_status = '')
    assert b["otif_pct"]["missing_delivery_status"] == 1

    # total_spend: missing_amount = C (tutar NULL) = 1
    assert b["total_spend"]["missing_amount"] == 1
    # non_try_items = D (USD) = 1 — H (TL) SAYILMAZ, TL de yerel kabul edilir
    assert b["total_spend"]["non_try_items"] == 1
    # missing_rate = D (USD, exchange_rate NULL) = 1
    assert b["total_spend"]["missing_rate"] == 1


def test_kpis_basis_filtreli(admin_client, db_path):
    _seed(db_path)
    r = admin_client.get("/api/analytics/kpis?year=2025&company_id=1")
    assert r.status_code == 200
    b = r.json()["basis"]

    assert b["period"] == {"year": 2025, "company_id": 1}
    # Sadece Firma 1 / 2025 siparişleri: 1..5,7 (6 sipariş, 7 kalem — G haric)
    assert b["order_count"] == 6
    assert b["item_count"] == 7
    assert b["avg_lead_time"]["n"] == 3       # A, D, H (G filtre disi; E negatif, F >365 dislanir)
    assert b["avg_lead_time"]["excluded_negative"] == 1   # E
    assert b["avg_lead_time"]["excluded_over_365"] == 1   # F
    assert b["avg_lead_time"]["missing_stock_date"] == 2  # B, C
    assert b["otif_pct"]["missing_delivery_status"] == 1  # C
    assert b["total_spend"]["missing_amount"] == 1         # C
    assert b["total_spend"]["non_try_items"] == 1           # D
    assert b["total_spend"]["missing_rate"] == 1             # D


def test_kpis_avg_lead_time_basis_n_ile_tutarli(admin_client, db_path):
    """avg_lead_time degeri, basis.n kadar kalemin ortalamasi olmali (elle hesapla)."""
    _seed(db_path)
    r = admin_client.get("/api/analytics/kpis?year=2025&company_id=1")
    body = r.json()
    # A=10, D=5, H=5 (E=-5 ve F=400 ortak kuralla dislanir) -> ortalama = 20/3
    # (eski deger 83.0: negatif ve 400 gunluk kalem ortalamayi bozuyordu — kirmizi cizgi 1)
    assert body["avg_lead_time"] == pytest.approx(20 / 3)
    assert body["basis"]["avg_lead_time"]["n"] == 3


# ── /monthly-trend ───────────────────────────────────────────────────────────

def test_monthly_trend_item_count_ve_missing_amount(admin_client, db_path):
    _seed(db_path)
    r = admin_client.get("/api/analytics/monthly-trend?year=2025&company_id=1")
    assert r.status_code == 200
    rows = {row["month"]: row for row in r.json()}

    assert rows["2025-01"]["item_count"] == 2   # A, B
    assert rows["2025-01"]["missing_amount"] == 0
    assert rows["2025-02"]["item_count"] == 1   # C
    assert rows["2025-02"]["missing_amount"] == 1
    assert rows["2025-03"]["item_count"] == 1   # D
    assert rows["2025-03"]["missing_amount"] == 0


# ── /lead-time basis ─────────────────────────────────────────────────────────

def test_lead_time_basis(admin_client, db_path):
    _seed(db_path)
    r = admin_client.get("/api/analytics/lead-time?year=2025&company_id=1")
    assert r.status_code == 200
    stats = r.json()["stats"]
    b = stats["basis"]

    # order_to_stock hesaplanan kalemler: A(10), D(5), E(-5), F(400), H(5) = 5
    # (B, C stok tarihi NULL oldugu icin order_to_stock NULL -> listeye girmiyor)
    assert b["n_order_to_stock"] == 5
    assert stats["order_to_stock"]["count"] == b["n_order_to_stock"]
    assert b["excluded_negative"] == 1   # E
    assert b["excluded_over_365"] == 1   # F

    # order_to_invoice: hicbir kalemde invoice_date yok -> 0
    assert b["n_order_to_invoice"] == 0
    # req_to_order: hicbir siparişte request_date yok -> 0
    assert b["n_req_to_order"] == 0


def test_lead_time_basis_filtre_uyumlu(admin_client, db_path):
    """Filtre disindaki kontrol grubu (Firma 2 / 2026) basis sayilarini etkilemez."""
    _seed(db_path)
    r_filtresiz = admin_client.get("/api/analytics/lead-time")
    r_filtreli = admin_client.get("/api/analytics/lead-time?year=2025&company_id=1")

    b_filtresiz = r_filtresiz.json()["stats"]["basis"]
    b_filtreli = r_filtreli.json()["stats"]["basis"]

    # Filtresiz: G de dahil (lead=2, pozitif, <=365) -> n_order_to_stock = 6
    assert b_filtresiz["n_order_to_stock"] == 6
    # Filtreli: G haric -> 5
    assert b_filtreli["n_order_to_stock"] == 5


def test_lead_time_histogram_negatif_ve_null_sizmiyor(admin_client, db_path):
    """Histogramin 0-30 kovasina negatif/NULL degerler karismiyor (rapor maddesi 2)."""
    _seed(db_path)
    r = admin_client.get("/api/analytics/lead-time?year=2025&company_id=1")
    hist = r.json()["histogram"]["order_to_stock"]
    kova_0_30 = next(h for h in hist if h["label"] == "0-30g")
    # A(10), D(5), H(5) -> ucu de 0-30 araliginda; E(-5) negatif, F(400) >365 haric.
    assert kova_0_30["count"] == 3
    assert sum(h["count"] for h in hist) == 3  # E(-5) ve F(400) hicbir kovaya girmiyor
