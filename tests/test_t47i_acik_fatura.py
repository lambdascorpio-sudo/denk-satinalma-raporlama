"""Tur 47 I — sipariş listesi açık kalem sayısı (`acik_items` = metrikler.ACIK_KALEM) ön yüz durumunu sunucu
"gecikmiş" süzgeciyle AYNI kümeye bağlar; kalem çekmecesi fatura tutarı = fatura br × gelen (M.fatura_tutari).
Veriler uydurma (ERP dökümü benzeri: 'OK' + stok boş → açık; 'Hiç' + stok dolu → teslim)."""
import sqlite3
from datetime import date

import pytest

from app.services.analytics import icgoru as I
from app.services.analytics import metrikler as M

TOHUM = """
INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'Firma A');
INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (1, 'Ted Bir', '1001', 'T1');
INSERT INTO products(id, code, name, unit) VALUES (1, 'P-1', 'Urun Bir', 'AD');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, order_type, currency, exchange_rate,
    source) VALUES
    (1, 'S-1', 1, 1, '2025-01-01', 'PO001', 'TRY', 1.0, 'SA'),
    (2, 'S-2', 1, 1, '2025-01-01', 'PO001', 'TRY', 1.0, 'SA'),
    (3, 'S-3', 1, 1, '2025-01-01', 'PO001', 'TRY', 1.0, 'SA'),
    (4, 'S-4', 1, 1, '2025-01-01', 'PO001', 'TRY', 1.0, 'SA'),
    (5, 'S-5', 1, 1, '2025-12-01', 'PO001', 'TRY', 1.0, 'SA'),
    (6, 'S-6', 1, 1, '2025-01-01', 'PO001', 'TRY', 1.0, 'SA'),
    (7, 'S-7', 1, 1, '2025-01-01', 'PO001', 'TRY', 1.0, 'SA'),
    (8, 'S-8', 1, 1, '2025-01-01', 'PO001', 'TRY', 1.0, 'SA'),
    (9, 'S-9', 1, 1, '2025-12-31', 'PO001', 'USD', 30.0, 'SA');
INSERT INTO order_items(id, order_id, product_id, quantity, received_qty, unit, unit_price, amount_excl_tax,
    delivery_status, invoice_status, line_status, stock_entry_date, invoice_unit_price) VALUES
    (11, 1, 1, 10, 0,  'AD', 1.0, 10.0, 'OK',     'Hiç',   NULL,      NULL,         NULL),
    (21, 2, 1, 10, 10, 'AD', 1.0, 10.0, 'Hiç',    'OK',    NULL,      '2025-01-10', 1.0),
    (31, 3, 1, 10, 4,  'AD', 1.0, 10.0, 'Kısmen', 'Hiç',   NULL,      '2025-01-10', NULL),
    (41, 4, 1, 10, 0,  'AD', 1.0, 10.0, 'OK',     'Hiç',   'iptal',   NULL,         NULL),
    (51, 5, 1, 10, 0,  'AD', 1.0, 10.0, 'OK',     'Hiç',   NULL,      NULL,         NULL),
    (61, 6, 1, 10, 3,  'AD', 1.0, 10.0, 'Hiç',    'Hiç',   'kapandi', NULL,         NULL),
    (71, 7, 1, 10, 10, 'AD', 1.0, 10.0, 'OK',     'OK',    NULL,      '2025-01-05', 1.0),
    (72, 7, 1, 10, 0,  'AD', 1.0, 10.0, NULL,     NULL,    NULL,      '  ',         NULL),
    (91, 9, 1, 10, 5,  'AD', 2.0, 20.0, 'OK',     'OK',    NULL,      '2025-12-31', 2.2),
    (92, 9, 1, 10, 5,  'AD', 1.0, 10.0, 'OK',     'OK',    NULL,      '2025-12-31', 50.0),
    (93, 9, 1, 10, 4,  'AD', 1.0, 10.0, 'OK',     'OK',    NULL,      '2025-12-31', 30.0),
    (94, 9, 1, 10, 4,  'AD', 1.0, 10.0, 'OK',     'Hiç',   NULL,      '2025-12-31', NULL),
    (95, 9, 1, 10, 4,  'AD', 1.0, 10.0, 'OK',     'Kısmen', NULL,     '2025-12-31', 0);
"""
# Veri tarihi = en son dönem tarihi 2025-12-31; eşik 90 gün. S-8 kalemsiz.
BEKLENEN_ACIK = {1: 1, 2: 0, 3: 1, 4: 0, 5: 1, 6: 0, 7: 1, 8: 0, 9: 0}


@pytest.fixture
def k(admin_client, db_path):
    b = sqlite3.connect(db_path)
    b.executescript(TOHUM)
    b.commit()
    b.close()
    I.onbellek_temizle()
    return admin_client


def _liste(c, **p):
    r = c.get("/api/orders/", params={"page_size": 100, **p})
    assert r.status_code == 200, r.text
    return {x["order_no"]: x for x in r.json()["data"]}


def _gun(a, b):
    return (date.fromisoformat(b[:10]) - date.fromisoformat(a[:10])).days


def test_liste_acik_kalem_sayisi_tek_tanim(k):
    rows = _liste(k)
    assert {int(no[2:]): r["acik_items"] for no, r in rows.items()} == BEKLENEN_ACIK


def test_on_yuz_kurali_gecikmis_suzgeciyle_ayni_kume(k):
    """orderState (veri.ts) kuralının Python eşi: acik_items > 0 ve dönem tarihinden veri tarihine gün > eşik."""
    tum = _liste(k)
    gec = k.get("/api/orders/", params={"page_size": 100, "gecikmis": True}).json()
    ref, esik = gec["basis"]["suzgecler"]["gecikmis"]["reference_date"], gec["basis"]["suzgecler"]["gecikmis"]["threshold_days"]
    assert (ref[:10], esik) == ("2025-12-31", 90)
    sunucu = {r["order_no"] for r in gec["data"]}
    on_yuz = {no for no, r in tum.items()
              if r["acik_items"] and r["donem_tarihi"] and _gun(r["donem_tarihi"], ref) > esik}
    assert on_yuz == sunucu == {"S-1", "S-3", "S-7"}
    # eski istemci kuralı (teslim durumu 'OK'/'Fazla' dışı) farklı küme verirdi: S-1 ('OK' + stok boş) kaçar,
    # S-2 ('Hiç' + stok dolu) yanlışlıkla gecikmiş olurdu — kanıt fikstürü gerçekten ayırt edici
    eski = {no for no, r in tum.items() if r["delivery_statuses"]
            and any(s not in ("OK", "Fazla") for s in r["delivery_statuses"].split(","))
            and _gun(r["donem_tarihi"], ref) > esik}
    assert "S-1" not in eski and "S-2" in eski


def test_kalem_fatura_tutari_fatura_br_carpi_gelen(k):
    items = {i["id"]: i for i in k.get("/api/orders/9").json()["items"]}
    alan = {i: (x["fatura_tutari"], x["fatura_para_birimi"], x["fatura_fiyat_sinifi"]) for i, x in items.items()}
    assert alan[91] == (pytest.approx(11.0), "USD", "ayni")       # 2,2 × 5
    # Tur 89: birim/tutar uyumsuz kalemde tutar YOK (eski: 50 × 5 = 250 gösterilirdi) — None, 0 değil; neden yazılı
    assert alan[92] == (None, "USD", "supheli")
    assert items[92]["fatura_uyumsuz_nedeni"] == "Fatura birimi ya da miktarı farklı olabilir (oran ×50)"
    assert items[91]["fatura_uyumsuz_nedeni"] is None
    assert alan[93] == (pytest.approx(120.0), M.YEREL_PB, "tl")   # fatura TL yazılmış: 30 × 4 TL
    # Tur 90-B: sınıfsız kalemde fatura PB yalnız fatura br > 0 ise kalem PB; br yok/0 → PB yok (SQL `fatura_pb_sql` eşi,
    # eskiden Python kalem PB'yi uyduruyordu — çekmecede "USD (tahmin)" yerine "veri yok")
    assert alan[94] == (0.0, None, None)                          # br yok + 'Hiç' → faturasız (0), PB yok
    assert alan[95] == (None, None, None)                         # br 0 + 'Kısmen' → fiyatsız faturalı, bilinmez, PB yok
    # tek kural: M.fatura_tutari ile aynı
    for x in items.values():
        assert x["fatura_tutari"] == M.fatura_tutari(x, x["fatura_fiyat_sinifi"])   # Tur 89: sınıf sunucudan (kursuz x)
