"""Tur 80-B (kullanıcı K1=A): satır durumu BOŞ, gelen miktar sipariş miktarına ulaşmış kalem KAPALI sayılır.

Tüm veri UYDURMADIR. Beklenen kümeler fikstürden elle yazıldı (yorumlarda). Veri tarihi = 2026-06-30.
Satır durumu doluysa dosya kazanır: durum 'acik' + miktar tam kalem AÇIK kalır (mevcut davranış sabitlendi).
Veri yoksa kapalı denmez: gelen boş/0 ya da sipariş miktarı boş/≤0 ise kalem eskisi gibi açık kalır."""
import io
import sqlite3

import pytest
from openpyxl import load_workbook

from app.services import tablo_filtre as TF
from app.services.analytics import icgoru as I
from app.services.analytics import metrikler as M
from app.services.analytics.teslim_sozu import teslim_sozu

TOHUM = """
INSERT INTO companies(id, code, name) VALUES(1, 'U01', 'Uyd Gida');
INSERT INTO suppliers(id, name, supplier_code, vkn) VALUES(1, 'Uyd Ted Bir', 'T-1', '1110000001');
INSERT INTO products(id, code, name) VALUES(1, 'UY-1', 'Uyd Urun Bir');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency)
VALUES (1, 'S-1', 1, 1, '2026-06-30', '2026-06-30', 'PO001', 'TL');
INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status, invoice_status,
                        received_qty, stock_entry_date, promised_date, line_status, unit)
VALUES
  (1,  1, 1, 10,   100, 1000, 'OK',     'Hiç', 10,   NULL,         '2026-06-01', NULL,      'AD'), -- boş + tam: KAPALI
  (2,  1, 1, 10,   100, 1000, 'Kısmen', 'Hiç', 4,    '2026-06-05', '2026-06-01', NULL,      'AD'), -- boş + kısmi: açık
  (3,  1, 1, 10,   100, 1000, 'OK',     'Hiç', NULL, NULL,         '2026-06-01', NULL,      'AD'), -- boş + gelen boş: açık
  (4,  1, 1, 10,   100, 1000, 'Hiç',    'Hiç', 0,    NULL,         '2026-06-01', NULL,      'AD'), -- boş + gelen 0: açık
  (5,  1, 1, NULL, 100, 1000, 'OK',     'Hiç', 10,   NULL,         '2026-06-01', NULL,      'AD'), -- boş + sipariş boş: açık
  (6,  1, 1, 0,    100, 1000, 'OK',     'Hiç', 10,   NULL,         '2026-06-01', NULL,      'AD'), -- boş + sipariş 0: açık
  (7,  1, 1, -5,   100, 1000, 'OK',     'Hiç', 3,    NULL,         '2026-06-01', NULL,      'AD'), -- boş + sipariş eksi: açık
  (8,  1, 1, 10,   100, 1000, 'OK',     'Hiç', 15,   NULL,         '2026-06-01', NULL,      'AD'), -- boş + aşan: KAPALI
  (9,  1, 1, 10,   100, 1000, 'OK',     'Hiç', 10,   NULL,         '2026-06-01', 'acik',    'AD'), -- durum dolu + tam: dosya kazanır, açık
  (10, 1, 1, 10,   100, 1000, 'Kısmen', 'Hiç', 4,    '2026-06-05', '2026-06-01', 'kapandi', 'AD'), -- kapandı + kısmi: kapalı (Tur 17 K4)
  (11, 1, 1, 10,   100, 1000, 'OK',     'Hiç', 10,   NULL,         '2026-06-01', 'iptal',   'AD'), -- iptal: açık değil, sayaca girmez
  (12, 1, 1, 10,   100, 1000, 'OK',     'Hiç', 10,   NULL,         '2026-06-01', '',        'AD'), -- boş metin + tam: KAPALI
  (13, 1, 1, 10,   100, 1000, 'Kısmen', 'Hiç', 10,   '2026-06-05', '2026-06-01', NULL,      'AD'), -- 'Kısmen' ama miktar tam: KAPALI
  (14, 1, 1, 10,   100, 1000, 'OK',     'Hiç', 10,   '2026-06-05', '2026-06-01', NULL,      'AD'), -- zaten teslim: açık değil, sayaca girmez
  (15, 1, 1, 10,   100, 1000, 'OK',     'Hiç', '',   NULL,         '2026-06-01', NULL,      'AD'); -- gelen metin boş: açık (veri yok)
"""
ACIK = {2, 3, 4, 5, 6, 7, 9, 15}
KURALLA_KAPALI = {1, 8, 12, 13}          # kuralın gerçekten açıktan çıkardığı kalemler (dayanak sayısı = 4)
METIN = "durum boş, miktar tamam: 4 kalem kapalı sayıldı"
SUTUNLAR = "oi.id, oi.stock_entry_date, oi.delivery_status, oi.line_status, oi.quantity, oi.received_qty, oi.promised_date"
REF = "2026-06-30"


@pytest.fixture
def tohum(db_path, admin_client):
    c = sqlite3.connect(db_path)
    c.executescript(TOHUM)
    c.commit()
    c.close()
    return db_path


def _baglan(yol):
    c = sqlite3.connect(yol)
    c.row_factory = sqlite3.Row
    return c


def _kume(conn, kosul, *p):
    return {r["id"] for r in conn.execute(f"SELECT oi.id FROM order_items oi WHERE {kosul}", p)}


def _satirlar(conn):
    return [dict(r) for r in conn.execute(f"SELECT {SUTUNLAR} FROM order_items oi")]


def test_sql_acik_kumesi(tohum):
    conn = _baglan(tohum)
    assert _kume(conn, M.ACIK_KALEM) == ACIK
    conn.close()


def test_python_esi_ayni_kume(tohum):
    conn = _baglan(tohum)
    assert {r["id"] for r in _satirlar(conn) if I._bekleyen(r)} == _kume(conn, M.ACIK_KALEM) == ACIK
    conn.close()


def test_kapanmamis_sql_ve_python_tersi_ayni(tohum):
    conn = _baglan(tohum)
    sql_kapanmamis = _kume(conn, M.kapanmamis("oi"))
    py_kapanmamis = {r["id"] for r in _satirlar(conn) if not I.kapanmis_kalem(r)}
    assert sql_kapanmamis == py_kapanmamis
    # 14 zaten teslim alınmış, durumu boş ve miktarı tam: kapalı sayılır; 10 dosyada 'kapandi'
    assert sql_kapanmamis.isdisjoint(KURALLA_KAPALI | {10, 14})
    assert {2, 3, 9, 11} <= sql_kapanmamis          # iptal 'kapandı' değildir: iptal kuralı ayrı süzer
    conn.close()


def test_takma_adla_ayni_tanim(tohum):
    conn = _baglan(tohum)
    rows = conn.execute(f"SELECT x.id FROM order_items x WHERE {M.acik_kalem_sql('x')}").fetchall()
    assert {r["id"] for r in rows} == ACIK
    conn.close()


def test_gecikmis_sql_ve_tablo_filtresi_python_esi(tohum):
    conn = _baglan(tohum)
    sql = _kume(conn, M.termin_gecmis_sql("oi"), REF)
    assert sql == ACIK
    assert {r["id"] for r in _satirlar(conn) if TF._termin_gecmis_py(r, REF)} == sql
    conn.close()


def test_ozet_ve_dayanak_sayisi(tohum, admin_client):
    d = admin_client.get("/api/acik-siparisler/").json()
    assert d["reference_date"] == REF and d["tanim"] == M.TANIM_ACIK
    a = d["acik"]
    assert a["acik_kalem"] == len(ACIK)
    assert a["durum_bos_tamam"] == 4 and a["durum_bos_tamam_uyari"] == METIN
    assert "durumu boşsa" in d["tanim"]


def test_gecikmis_liste_kumesi_ve_ekranda_goruntulenen_dayanak(tohum, admin_client):
    d = admin_client.get("/api/acik-siparisler/liste", params={"kuyruk": "gecikmis", "limit": 500}).json()
    assert {s["item_id"] for s in d["satirlar"]} == ACIK
    assert d["dayanak"]["durum_bos_tamam_kalem"] == 4
    assert d["dayanak"]["durum_bos_tamam_uyari"] == METIN
    assert METIN in d["dayanak"]["kural"]           # DayanakSatiri 'kural' metnini gösterir


def test_excel_ayni_kume_ve_dayanak_notu(tohum, admin_client):
    r = admin_client.get("/api/acik-siparisler/excel", params={"kuyruk": "gecikmis"})
    assert r.status_code == 200
    wb = load_workbook(io.BytesIO(r.content), read_only=True)
    hucre = [str(v) for ws in wb.worksheets for row in ws.iter_rows(values_only=True) for v in row if v is not None]
    assert any(METIN in h for h in hucre)


def test_hazir_rapor_kaynagi_ayni_kume(tohum, admin_client):
    from app.database import get_db
    conn = get_db()
    try:
        assert teslim_sozu(conn)["dayanak"]["acik_kalem"] == len(ACIK)
    finally:
        conn.close()


def _k(**kw):
    t = {"promised_date": "2026-06-01", "delivery_status": "Kısmen", "stock_entry_date": "2026-06-05", "quantity": 10,
         "received_qty": 20, "line_status": None, "closed_date": None, "termin_baslangic": "2026-05-01",
         "approval_date": "2026-05-01", "order_date": "2026-05-01"}
    return {**t, **kw}


def test_termin_sinifi_tamamlanan_eksik_yazilmaz():
    # 'Kısmen' + aşan miktar: teslim edilmiş sayılır, "kısmi teslimle kapandı (eksik)" DENMEZ; gecikme stok girişine göre
    assert I.termin_sinifi(_k(), REF, 0.2) == ("gec_sapma", 4)
    # Stok girişi yoksa gecikme uydurulmaz
    assert I.termin_sinifi(_k(delivery_status="Hiç", stock_entry_date=None, received_qty=10), REF, 0.2) == ("tarih_yok", None)
    # Dosyada durum dolu: eski kural (açık gecikmiş)
    assert I.termin_sinifi(_k(line_status="acik"), REF, 0.2)[0] == "gecikmis_acik"
    # Dosyada 'kapandi' + eksik: Tur 17 K4 aynen
    assert I.termin_sinifi(_k(line_status="kapandi", received_qty=4), REF, 0.2)[0] == "kapandi_eksik_gec"


def test_kapanma_ozeti_tek_tanimdan_geciyor():
    o = I.kapanma_ozeti([_k(), _k(line_status="acik")])
    assert o["haric"] == {"kapanis_yok": 1, "kapanmadi": 1}     # tarih uydurulmaz, kapanmış ama tarihsiz sayılır
    assert o["kapanan"] == 0


def test_eksik_miktar_anahtari_kurali_uygulamaz():
    # K1=A: gelen ya da sipariş miktarı yoksa kural uygulanmaz, kalem açık kalır; anahtar eksikliği boş miktarla aynıdır
    k = {"stock_entry_date": None, "delivery_status": "OK", "line_status": None}
    assert I._bekleyen(k) is True and I.kapanmis_kalem(k) is False
    assert I._bekleyen({**k, "quantity": 10}) is True and I._bekleyen({**k, "received_qty": 10}) is True
    assert I._bekleyen({**k, "quantity": 10, "received_qty": 10}) is False
    with pytest.raises(KeyError):       # stok girişi anahtarı hâlâ zorunlu (eksik sorgu "açık" saymasın)
        I._bekleyen({"delivery_status": "OK", "line_status": None})


# ─── Tur 80 denetim ──────────────────────────────────────────────────────
def test_kapanma_kurali_kapali_tanimini_soyler_tarihsiz_kapali_sayilir():
    from collections import defaultdict
    assert "yalnız durumu 'kapandi'" not in I.KAPANMA_KURALI and "durum boş" in I.KAPANMA_KURALI
    k = defaultdict(lambda: None, {"line_status": None, "quantity": 5, "received_qty": 5, "closed_date": None,
                                   "approval_date": "2026-01-01"})
    o = I.kapanma_ozeti([k])
    assert o["kapanan"] == 0 and o["haric"] == {"kapanis_yok": 1} and o["toplam"] == 1


def test_termin_python_esi_miktar_sutunu_yoksa_acik_demez():
    r = {"promised_date": "2026-01-01", "stock_entry_date": None, "delivery_status": "Bekliyor", "line_status": None}
    assert TF._termin_gecmis_py(r, "2026-06-01") is False
    assert TF._termin_gecmis_py({**r, "quantity": 5, "received_qty": None}, "2026-06-01") is True
    assert TF._termin_gecmis_py({**r, "quantity": 5, "received_qty": 5}, "2026-06-01") is False
