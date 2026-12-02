"""Tur 6 — sipariş çekmecesi Teklifler: talep no FİRMAYA ÖZGÜ. Aynı talep numarası başka firmada da varsa, o firmanın
teklifleri bu siparişin çekmecesine KARIŞMAZ (eskiden karışıyordu). Uydurma fixture."""
import sqlite3

from tests.test_icgoru import A, C, _seed


def _tohum(db_path):
    _seed(db_path)
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, "
      "internal_req_no, rfq_no, source) VALUES(900,'PO900',?,1,'2025-06-01','TRY',1.0,'T-77',NULL,'SA')", (A,))
    x("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, "
      "internal_req_no, rfq_no, source) VALUES(901,'PO901',?,1,'2025-06-01','TRY',1.0,'R-1','R-1','SA')", (A,))
    q = ("INSERT INTO quotes(id, rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, "
         "currency, quote_date) VALUES(?,?,?,1,?,1,?,1,?,'2025-05-20')")
    x(q, (9001, None, 'T-77', A, 100.0, 'TRY'))       # bu siparişin firması
    x(q, (9002, None, 'T-77', C, 50.0, 'TRY'))        # BAŞKA firma, aynı talep no — karışmamalı
    x(q, (9003, None, 'T-77', A, 9.0, 'USD'))         # aynı firma, farklı para birimi
    x(q, (9004, 'R-1', 'R-1', A, 70.0, 'TRY'))        # rfq dalı: bu firma
    x(q, (9005, 'R-1', 'R-1', C, 60.0, 'TRY'))        # rfq dalı: BAŞKA firma
    c.commit()
    c.close()


def test_teklifler_yalniz_siparisin_firmasindan(admin_client, db_path):
    _tohum(db_path)
    d = admin_client.get("/api/orders/900/process").json()
    # karar 2026-10-04: ana liste = pop-up kümesi (kalemle aynı ürün); PO900 kalemsiz → bağlı teklifler diger_quotes'ta
    assert d["actual_quotes"] == []
    tum = d["actual_quotes"] + d["diger_quotes"]
    ids = [x["id"] for x in tum]
    assert 9002 not in ids                                   # başka firmanın teklifi yok
    assert sorted(ids) == [9001, 9003]
    # para birimleri tek fiyat sırasına dizilmez: önce para birimi, sonra fiyat
    assert [(x["currency"], x["price"]) for x in tum] == [("TRY", 100.0), ("USD", 9.0)]


def test_rfq_dali_da_firmaya_ozgu(admin_client, db_path):
    _tohum(db_path)
    d = admin_client.get("/api/orders/901/process").json()
    ids = [x["id"] for x in d["actual_quotes"] + d["diger_quotes"]]   # kalemsiz sipariş: ana liste boş (yukarıda)
    assert ids == [9004]
