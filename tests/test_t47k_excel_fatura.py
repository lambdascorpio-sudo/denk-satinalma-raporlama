"""Tur 47-K — Sipariş Excel dökümlerinde türetilmiş fatura tutarı: ham "Fatura Tutarı" (invoice_amount, Canias'ta boş)
KALIR; yanına "Fatura tutarı (br × gelen)" + "Fatura tutarı para birimi" (kalem çekmecesiyle aynı tek kural
orders.kalem_kur_alanlari → M.fatura_tutari / M.fatura_fiyat_sinifi): 'tl' sınıfında TL, 'supheli' boş + not.
Veriler uydurma."""
import io
import sqlite3

import openpyxl
import pytest

from tests import excel_yardim as EY
from app.services.analytics import icgoru as I

TOHUM = """
INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'Firma A');
INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (1, 'Ted Bir', '1001', 'T1');
INSERT INTO products(id, code, name, unit) VALUES (1, 'P-1', 'Urun Bir', 'AD');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency,
    exchange_rate, source) VALUES
    (1, 'S-1', 1, 1, '2025-01-01', '2025-01-01', 'PO001', 'TRY', 1.0, 'SA'),
    (2, 'S-2', 1, 1, '2025-01-02', '2025-01-02', 'PO001', 'USD', 30.0, 'SA'),
    (3, 'S-3', 1, 1, '2025-01-03', '2025-01-03', 'PO001', 'USD', 30.0, 'SA'),
    (4, 'S-4', 1, 1, '2025-01-04', '2025-01-04', 'PO001', 'USD', 30.0, 'SA');
INSERT INTO order_items(id, order_id, product_id, quantity, received_qty, unit, unit_price, amount_excl_tax,
    delivery_status, invoice_status, invoice_unit_price, invoice_amount) VALUES
    (11, 1, 1, 10, 10, 'AD', 1.0, 10.0, 'OK', 'OK', 1.0,  NULL),
    (21, 2, 1, 10, 5,  'AD', 2.0, 20.0, 'OK', 'OK', 2.2,  NULL),
    (22, 2, 1, 10, 5,  'AD', 1.0, 10.0, 'OK', 'OK', 50.0, NULL),
    (31, 3, 1, 10, 5,  'AD', 2.0, 20.0, 'OK', 'OK', 2.2,  NULL),
    (32, 3, 1, 10, 4,  'AD', 1.0, 10.0, 'OK', 'OK', 30.0, NULL),
    (41, 4, 1, 10, 4,  'AD', 1.0, 10.0, 'OK', 'OK', 30.0, NULL);
"""
# 11 'ayni' TRY → 10 TL · 21/31 'ayni' USD → 2,2 × 5 = 11 USD · 22 r = 50 → 'supheli' → boş · 32/41 r ÷ kur = 1 → 'tl'
# (fatura TL yazılmış) → 30 × 4 = 120 TL (kurla ÇARPILMAZ)


@pytest.fixture
def k(admin_client, db_path):
    b = sqlite3.connect(db_path)
    b.executescript(TOHUM)
    b.commit()
    b.close()
    I.onbellek_temizle()
    return admin_client


def _sayfa(resp):
    assert resp.status_code == 200, resp.text[:300]
    wb = openpyxl.load_workbook(io.BytesIO(resp.content))
    ws = EY.veri_sayfasi(wb)
    ac = {k: t for k, t, *_ in wb["Açıklamalar"].iter_rows(min_row=2, values_only=True)}         if "Açıklamalar" in wb.sheetnames else {}                     # 63-K B3: kısa başlık → tam ad
    bas = [ac.get(h, h) for h in EY.basliklar(ws)]
    notlar = " ".join(str(v) for ws in wb.worksheets for r in ws.iter_rows(values_only=True) for v in r if v is not None)
    return bas, [dict(zip(bas, r)) for r in EY.veri_satirlari(ws)], notlar


def test_kalem_excel_ham_kalir_turetilmis_tek_kural(k):
    bas, rows, metin = _sayfa(k.get("/api/export/order-items.xlsx"))
    i = bas.index("Fatura Tutarı")
    assert bas[i + 1: i + 3] == ["Fatura tutarı (br × gelen)", "Fatura tutarı para birimi"]
    t = sorted(((r["Sipariş No"], r["Fatura Tutarı"], r["Fatura tutarı (br × gelen)"], r["Fatura tutarı para birimi"]) for r in rows), key=str)
    assert t == sorted([
        ("S-1", None, 10.0, "TL"),
        ("S-2", None, 11.0, "USD"), ("S-2", None, None, None),      # şüpheli: boş (uydurulmaz)
        ("S-3", None, 11.0, "USD"), ("S-3", None, 120.0, "TL"),     # 'tl' sınıfı: TL, kurla çarpılmaz
        ("S-4", None, 120.0, "TL"),
    ], key=str), t
    assert "Fatura tutarı (br × gelen)" in metin and "birim/tutar uyumsuz 1 kalem" in metin


def test_siparis_excel_turetilmis_toplam_tek_para_biriminde(k):
    bas, rows, metin = _sayfa(k.get("/api/export/orders.xlsx"))
    assert "Fatura tutarı (br × gelen)" in bas and "Fatura tutarı para birimi" in bas
    t = {r["Sipariş No"]: (r["Fatura tutarı (br × gelen)"], r["Fatura tutarı para birimi"]) for r in rows}
    assert t == {
        "S-1": (10.0, "TL"),
        "S-2": (None, None),        # şüpheli kalem var → sipariş toplamı boş
        "S-3": (None, None),        # USD + TL karışık → toplanmaz
        "S-4": (120.0, "TL"),
    }, t
    assert "tek para birimindeyse" in metin
