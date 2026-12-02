"""Tur 47 A — tarih kuralları tek yerde (termin başlangıcı = onay ?? sipariş tarihi), tek açık kalem tanımı, ad/hesap
uyumu (Talep→Sipariş, gecikme_gun) ve "termin onaydan önce" uyarısı. Veriler uydurma."""
import sqlite3

import pytest

from app.services.analytics import icgoru as I
from app.services.analytics import metrikler as M


# ─── 1. Yardımcılar: SQL ↔ Python eşleri birebir ─────────────────────────────────────────────────────────────

_SATIRLAR = [
    # approval, order_date, promised, stock, delivery, line_status, qty, received
    ("2025-03-10", "2025-03-01", "2025-03-20", "2025-03-25", "OK", None, 10, 10),
    (None, "2025-03-01", "2025-03-20", None, "Hiç", None, 10, None),
    ("", "2025-03-01", "2025-02-20", "2025-03-25", "Fazla", None, 10, 12),
    ("2025-03-10", None, "2025-03-05", "2025-03-25", "Kısmen", None, 10, 4),
    (None, None, "2025-03-05", None, None, None, None, None),
    ("2025-03-10", "2025-03-01", "2025-03-20", None, "OK", "iptal", 10, 0),
    ("2025-03-10", "2025-03-01", "2025-03-20", None, "Kısmen", "kapandi", 10, 3),
    ("2025-03-10", "2025-03-01", "2025-03-20", "2025-03-11", "Kısmen", "kapandi", 10, 3),
    # Tur 80-B: kısmi gelen — gelen tam olsaydı durum boş + miktar tamam kuralıyla kapalı sayılırdı (K1=A)
    ("2025-03-10", "2025-03-01", None, "  ", "OK", None, 5, 4),
]


@pytest.fixture
def mem():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.executescript("""CREATE TABLE po(id INTEGER PRIMARY KEY, approval_date TEXT, order_date TEXT);
        CREATE TABLE oi(id INTEGER PRIMARY KEY, order_id INT, promised_date TEXT, stock_entry_date TEXT,
                        delivery_status TEXT, line_status TEXT, quantity REAL, received_qty REAL);""")
    for i, (a, o, p, s, d, ls, q, r) in enumerate(_SATIRLAR, 1):
        c.execute("INSERT INTO po VALUES (?,?,?)", (i, a, o))
        c.execute("INSERT INTO oi VALUES (?,?,?,?,?,?,?,?)", (i, i, p, s, d, ls, q, r))
    yield c
    c.close()


def _sec(mem):
    return mem.execute(f"""SELECT po.approval_date, po.order_date, oi.*,
        {M.termin_baslangic_sql('po')} AS bas, {M.onay_yok_sql('po')} AS oy,
        {M.termin_onaydan_once_sql('po', 'oi')} AS tro, {M.acik_kalem_sql('oi')} AS acik,
        {M.kalan_miktar_sql('oi')} AS kalan
        FROM oi JOIN po ON po.id = oi.order_id ORDER BY oi.id""").fetchall()


def test_termin_baslangic_sql_ve_python_esi(mem):
    rows = _sec(mem)
    assert [r["bas"] for r in rows] == ["2025-03-10", "2025-03-01", "2025-03-01", "2025-03-10", None,
                                        "2025-03-10", "2025-03-10", "2025-03-10", "2025-03-10"]
    for r in rows:
        k = dict(r)
        assert M.termin_baslangic(k["approval_date"], k["order_date"]) == r["bas"]
        assert bool(r["oy"]) == M.onay_yok(k)
        assert bool(r["tro"]) == M.termin_onaydan_once(k)
    # onay yok + sipariş tarihi var → yedek (satır 2 ve 3: boş metin onay da yok sayılır); ikisi de yoksa yedek değil
    assert [bool(r["oy"]) for r in rows] == [False, True, True, False, False, False, False, False, False]
    # termin < başlangıç: satır 3 (termin 20.02 < sipariş 01.03) ve 4 (termin 05.03 < onay 10.03)
    assert [bool(r["tro"]) for r in rows] == [False, False, True, True, False, False, False, False, False]


def test_acik_kalem_tek_tanim_sql_python_ayni(mem):
    rows = _sec(mem)
    # açık: stok boş ya da Kısmen; iptal ve kapanmış değil. Satır 1 teslim (OK+stok), 3 teslim (Fazla+stok),
    # 4 Kısmen+stok → açık, 5 stok boş + durum boş → açık, 6 iptal, 7-8 kapandı, 9 stok boşluk → açık
    assert [bool(r["acik"]) for r in rows] == [False, True, False, True, True, False, False, False, True]
    for r in rows:
        assert I._bekleyen(dict(r)) == bool(r["acik"])
    assert M.BEKLEYEN_KALEM == M.ACIK_KALEM


def test_bekleyen_python_esi_stok_sutunu_ister():
    with pytest.raises(KeyError):
        I._bekleyen({"delivery_status": "Hiç", "line_status": None})


def test_kalan_miktar_negatif_olmaz(mem):
    assert [r["kalan"] for r in _sec(mem)] == [0, 10, 0, 6, 0, 10, 7, 7, 1]    # negatif sınır: satır 3 (10 / 12)


def test_metinler():
    assert M.onay_yok_metni(0) is None and M.termin_onaydan_once_metni(0) is None
    assert M.onay_yok_metni(3) == "onay tarihi yok — sipariş tarihi kullanıldı (3 kalem)"
    assert M.termin_onaydan_once_metni(2).startswith("termin onaydan önce 2 kalem")
    d = M.sure_dayanagi(3, 0)
    assert d["onay_yok_kalem"] == 3 and d["termin_onaydan_once_kalem"] == 0 and d["termin_onaydan_once_uyari"] is None
    assert d["termin_baslangic_kurali"] == M.TANIM_TERMIN_BASLANGIC


# ─── 2. Uçlar ─────────────────────────────────────────────────────────────────────────────────────────────────

TOHUM = """
INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'Firma A');
INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (1, 'Ted Bir', '1001', 'T1');
INSERT INTO products(id, code, name, unit) VALUES (1, 'P-1', 'Urun Bir', 'AD');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, request_date, order_type,
    currency, exchange_rate, source) VALUES
    (1, 'S-1', 1, 1, '2025-03-01', '2025-03-05', '2025-02-25', 'PO001', 'TRY', 1.0, 'SA'),
    (2, 'S-2', 1, 1, '2025-03-01', NULL,         '2025-02-21', 'PO006', 'TRY', 1.0, 'SA'),
    (3, 'S-3', 1, 1, '2025-03-01', '2025-03-20', NULL,         'PO001', 'TRY', 1.0, 'SA'),
    (4, 'S-4', 1, 1, '2025-04-01', NULL,         NULL,         'PO006', 'TRY', 1.0, 'SA'),
    (5, 'S-5', 1, 1, '2025-04-10', NULL,         NULL,         'PO006', 'TRY', 1.0, 'SA');
INSERT INTO order_items(id, order_id, product_id, quantity, received_qty, unit, unit_price, amount_excl_tax,
    delivery_status, invoice_status, line_status, promised_date, stock_entry_date) VALUES
    (1, 1, 1, 10, 10, 'AD', 1.0, 10.0, 'OK',     'OK',  NULL, '2025-03-15', '2025-03-25'),
    (2, 2, 1, 10, 10, 'AD', 1.0, 10.0, 'OK',     'OK',  NULL, '2025-03-11', '2025-03-11'),
    (3, 3, 1, 10, 10, 'AD', 1.0, 10.0, 'OK',     'OK',  NULL, '2025-03-10', '2025-03-30'),
    (4, 4, 1, 10, 4,  'AD', 1.0, 10.0, 'Kısmen', 'Hiç', NULL, '2025-04-05', '2025-04-03'),
    (5, 5, 1, 10, 0,  'AD', 1.0, 10.0, 'OK',     'Hiç', NULL, '2025-05-30', NULL);
"""
# Veri tarihi = en son dönem tarihi 2025-04-10.
# Kalem 1: onaylı, söz 10 gün, gerçek 20 gün. Kalem 2: onay yok → sipariş tarihi 01.03; söz 10, gerçek 10.
# Kalem 3: termin (10.03) onaydan (20.03) önce → söz süresi negatif sayılmaz; gerçek 10, sapma +20.
# Kalem 4: Kısmen + stok dolu → AÇIK (kalanı bekleniyor); termin 05.04 < veri tarihi → gecikmiş açık.
# Kalem 5: durum 'OK' ama stok girişi yok → AÇIK; termin gelecekte (30.05) → gecikme boş.


@pytest.fixture
def k(admin_client, db_path):
    b = sqlite3.connect(db_path)
    b.executescript(TOHUM)
    b.commit()
    b.close()
    I.onbellek_temizle()
    return admin_client


def test_teslim_sozu_yedek_baslangic_ve_termin_onaydan_once(k):
    b = k.get("/api/analytics/teslim-sozu").json()
    oz, d = b["ozet"], b["dayanak"]
    assert oz["kalem"] == 3                                   # 1, 2 (yedekle), 3 (termin onaydan önce, dışlanmaz)
    assert oz["soz_ort"] == 10.0                               # yalnız 1 ve 2 (3'ün söz süresi negatif → girmez)
    assert oz["gercek_ort"] == round((20 + 10 + 10) / 3, 1)
    assert oz["sapma_ort"] == round((10 + 0 + 20) / 3, 1)
    assert d["onay_yok_kalem"] == 1 and d["onay_yok_uyari"] == "onay tarihi yok — sipariş tarihi kullanıldı (1 kalem)"
    assert d["termin_onaydan_once_kalem"] == 1 and "termin onaydan önce 1 kalem" in d["termin_onaydan_once_uyari"]
    assert d["acik_kalem"] == 2 and oz["acik_gecmis"] == 1     # 4 (Kısmen) geçmiş; 5 (OK, stok boş) gelecekte
    assert d["tutarsiz_kalem"] == 0 and d["tarih_yok_kalem"] == 0


def test_ozet_avg_lead_time_onaysiz_kalem_sessiz_dislanmaz(k):
    b = k.get("/api/analytics/kpis").json()
    lt = b["basis"]["avg_lead_time"]
    # stoklu kalemler: 1 (20), 2 (onay yok → 10), 3 (10), 4 (onay yok → 04.03 − 01.04 = 2)
    assert lt["n"] == 4 and lt["onay_yok_kalem"] == 2 and lt["missing_start_date"] == 0
    assert lt["termin_onaydan_once_kalem"] == 1
    assert b["avg_lead_time"] == pytest.approx((20 + 10 + 10 + 2) / 4)


def test_lead_time_karne_talep_siparis_tarihine_kadar(k):
    b = k.get("/api/analytics/lead-time-karne").json()
    # Talep→Sipariş = sipariş tarihi − talep (onaydan bağımsız): S-1 4 gün, S-2 8 gün (onayı olmasa da)
    assert b["phases"]["req_to_order"]["count"] == 2
    assert b["phases"]["order_to_stock"]["count"] == 4
    assert b["basis"]["excluded_missing_approval_date"] == 0   # onay yok ama sipariş tarihi var → yedekle girer
    assert b["basis"]["onay_yok_kalem"] == 3 and b["basis"]["termin_onaydan_once_kalem"] == 1
    lt = k.get("/api/analytics/lead-time").json()["stats"]["basis"]
    assert lt["percentile_n_req_to_order"] == 2 and lt["onay_yok_kalem"] == 3


def test_gecikme_gun_negatif_yazilmaz(k, db_path):
    from app.routers.orders import kalem_ek_ifadeleri
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    ifade = kalem_ek_ifadeleri(c, None, toplu=False)["gecikme_gun"]
    g = {r[0]: r[1] for r in c.execute(f"""SELECT oi.id, {ifade} FROM order_items oi
        JOIN purchase_orders po ON po.id = oi.order_id LEFT JOIN products p ON p.id = oi.product_id""")}
    c.close()
    # 1: teslim 10 gün geç · 2: zamanında 0 · 3: teslim 20 gün geç · 4: açık, 10.04 − 05.04 = 5 · 5: termin gelecekte → boş
    assert g == {1: 10, 2: 0, 3: 20, 4: 5, 5: None}


def test_risk_gecikmis_acik_kalem_yeni_tanimla(k):
    from app.services.tablo_filtre import _termin_gecmis_py
    r = {"promised_date": "2025-04-05", "stock_entry_date": "2025-04-03", "delivery_status": "Kısmen",
         "line_status": None, "quantity": None, "received_qty": None}   # Tur 80: satır alanları taşır
    assert _termin_gecmis_py(r, "2025-04-10") is True
    assert _termin_gecmis_py({**r, "quantity": 10, "received_qty": 4}, "2025-04-10") is True     # kısmi: açık
    assert _termin_gecmis_py({**r, "quantity": 10, "received_qty": 10}, "2025-04-10") is False   # Tur 80-B (K1=A)
    assert _termin_gecmis_py({**r, "delivery_status": "OK"}, "2025-04-10") is False
    assert _termin_gecmis_py({k_: v for k_, v in r.items() if k_ != "stock_entry_date"}, "2025-04-10") is False
