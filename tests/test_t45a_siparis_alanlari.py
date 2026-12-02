"""Tur 45-A — sipariş çekmecesi alanları: GET /api/orders/{id} satınalmacıyı Ekip ekranıyla AYNI kuraldan döndürür
(ekip.hesap.BUYER_SQL: dolu `buyer` > eski `extra.satinalmaci`) ve çekmecenin okuduğu ham alanlar yanıtta kalır.
Tüm veri UYDURMA."""
import sqlite3


def _tohum(db_path):
    c = sqlite3.connect(db_path)
    c.executescript("""
        INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'Uyd Firma A');
        INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (1, 'Uyd Ted 1', '1001', 'TED-1');
        INSERT INTO products(id, code, name) VALUES (1, 'UX1', 'Uyd Urun X');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, currency,
                                    exchange_rate, buyer, extra, approval_to_order_days, payment_terms,
                                    payment_method, internal_req_no) VALUES
          (1, 'S1', 1, 1, '2026-01-10', '2026-01-13', 'USD', 34.5, 'Uyd Ayşe Demir',
           '{"satinalmaci": "Uyd Eski Alici", "departman": "Uyd Uretim"}', 3, '60 GUN', 'HAVALE', 'DSN-1'),
          (2, 'S2', 1, 1, '2026-02-01', NULL, 'TRY', 1, '  ', '{"satinalmaci": "Uyd Eski Alici"}', NULL, NULL, NULL, NULL),
          (3, 'S3', 1, 1, '2026-02-05', NULL, 'TRY', 1, NULL, 'bozuk-json', NULL, NULL, NULL, NULL);
        INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax, amount_incl_tax,
                                promised_date, line_status, closed_date, invoice_no, invoice_amount, extra)
        VALUES (1, 1, 1, 100, 100, 120, '2026-02-01', 'kapandi', '2026-03-01', 'FTR-1', 118,
                '{"masraf_merkezi": "Uyd MM", "proje": "Uyd PRJ", "depo": "Uyd D1"}'),
               (2, 1, 1, 200, 200, NULL, NULL, NULL, NULL, NULL, NULL, NULL),
               (3, 1, 1, 300, 300, NULL, NULL, NULL, NULL, NULL, NULL, NULL);
    """)
    c.commit()
    c.close()


def _siparis(client, oid):
    r = client.get(f"/api/orders/{oid}")
    assert r.status_code == 200, r.text
    return r.json()


def test_satinalmaci_dolu_buyer_oncelikli(admin_client, db_path):
    _tohum(db_path)
    assert _siparis(admin_client, 1)["order"]["buyer"] == "Uyd Ayşe Demir"


def test_satinalmaci_bos_buyer_eski_extra_alanindan(admin_client, db_path):
    _tohum(db_path)
    assert _siparis(admin_client, 2)["order"]["buyer"] == "Uyd Eski Alici"


def test_satinalmaci_yoksa_none_bozuk_extra_patlamaz(admin_client, db_path):
    _tohum(db_path)
    assert _siparis(admin_client, 3)["order"]["buyer"] is None


def test_cekmece_ham_alanlari_yanitta(admin_client, db_path):
    _tohum(db_path)
    d = _siparis(admin_client, 1)
    o, i = d["order"], d["items"][0]
    assert "t45a_buyer" not in o
    assert (o["supplier_code"], o["supplier_vkn"], o["approval_to_order_days"]) == ("TED-1", "1001", 3)
    assert (o["payment_terms"], o["payment_method"], o["internal_req_no"], o["exchange_rate"]) == ("60 GUN", "HAVALE", "DSN-1", 34.5)
    assert "departman" in o["extra"]
    assert (i["product_code"], i["amount_incl_tax"], i["promised_date"], i["line_status"]) == ("UX1", 120, "2026-02-01", "kapandi")
    assert (i["closed_date"], i["invoice_no"], i["invoice_amount"]) == ("2026-03-01", "FTR-1", 118)
    assert "invoice_unit_price" in i and "masraf_merkezi" in i["extra"]
