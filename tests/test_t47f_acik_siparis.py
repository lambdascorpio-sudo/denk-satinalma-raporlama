"""Tur 47-F — Açık siparişler (Mesaj 36): dört kuyruk. Tüm veri UYDURMADIR (firma/tedarikçi adları sahte).
Beklenen sayılar fikstürden ELLE hesaplandı (yorumlarda). Veri tarihi = en son sipariş dönem tarihi = 2026-06-30
(S-2). Yaklaşan pencere 14 gün (varsayılan) → termin 30.06–14.07. Tolerans %20, fatura br eşiği %1 (varsayılan).
Kural f (fiyat/birim uyumsuz) ve fiyat farkı Ajan E'nin `metrikler.fatura_fiyat_sinifi_sql` / `fiyat_farki_sql`'ine
bağlı (Tur 47-H: tek tanım; 'beklemede' yolu kaldırıldı)."""
import sqlite3

import pytest

from app.services.analytics import metrikler as M

SINIF = callable(getattr(M, "fatura_fiyat_sinifi_sql", None))

TOHUM = """
INSERT INTO companies(id, code, name) VALUES(1, 'U01', 'Uyd Gida'), (2, 'U02', 'Uyd Ambalaj');
INSERT INTO suppliers(id, name, supplier_code, vkn) VALUES(1, 'Uyd Ted Bir', 'T-1', '1110000001'),
  (2, 'Uyd Ted Iki', 'T-2', '2220000002'), (3, 'Uyd Ted Uc', 'T-3', '3330000003');
INSERT INTO products(id, code, name) VALUES(1, 'UY-1', 'Uyd Urun Bir');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency,
                            exchange_rate, buyer) VALUES
  (1, 'S-1', 1, 1, '2026-06-01', '2026-06-02', 'PO001', 'TL', NULL, 'EKAYA'),
  (2, 'S-2', 1, 2, '2026-06-30', NULL,         'PO001', 'TL', NULL, 'HCAKIR'),   -- onay yok → sipariş tarihi
  (3, 'S-3', 2, 1, '2026-05-01', '2026-05-02', 'PO006', 'TL', NULL, 'EKAYA'),
  (4, 'S-4', 2, 3, '2026-04-01', '2026-04-01', 'PO003', 'USD', 30, 'MDEMIR');
INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status, invoice_status,
                        received_qty, stock_entry_date, promised_date, invoice_no, invoice_key, line_status,
                        invoice_unit_price, invoice_date, unit)
VALUES
  -- kuyruk 1 (açık, termin 30.06–14.07)
  (101, 1, 1, 10, 100, 1000, 'Hiç',    'Hiç', 0, NULL,         '2026-07-05', NULL, NULL, NULL, NULL, NULL, 'AD'), -- K1 · 1000 TL
  (102, 2, 1, 5,  200, 1000, 'Kısmen', 'Hiç', 2, '2026-06-20', '2026-06-30', NULL, NULL, NULL, NULL, NULL, 'AD'), -- K1 (termin = veri tarihi) · (5−2)×200 = 600 · faturasız teslim (2×200 = 400)
  (103, 1, 1, 1,  50,  50,   'Hiç',    NULL,  0, NULL,         '2026-07-20', NULL, NULL, NULL, NULL, NULL, 'AD'), -- pencere dışı
  -- kuyruk 2 (açık, termin < 30.06)
  (104, 1, 1, 10, 100, 1000, 'Hiç',    NULL,  0, NULL,         '2026-06-20', NULL, NULL, NULL, NULL, NULL, 'AD'), -- 10 g × 1000 = 10.000
  (105, 3, 1, 4,  100, 400,  'Kısmen', NULL,  1, '2026-05-20', '2026-05-31', NULL, NULL, NULL, NULL, NULL, 'AD'), -- 30 g × 300 = 9.000
  (106, 4, 1, 2,  10,  20,   'Hiç',    NULL,  0, NULL,         '2026-06-10', NULL, NULL, NULL, NULL, NULL, 'AD'), -- 20 g × 600 (20 USD × 30) = 12.000
  (107, 1, 1, 1,  999, 999,  'Hiç',    NULL,  0, NULL,         '2026-06-01', NULL, NULL, 'iptal', NULL, NULL, 'AD'), -- iptal: hiçbir kuyruğa girmez
  (108, 1, 1, 1,  110, 110,  'Hiç',    NULL,  0, NULL,         NULL,         NULL, NULL, NULL, NULL, NULL, 'AD'), -- termin boş (hariç) · kural d adayı (br 110)
  -- kuyruk 3
  (201, 1, 1, 10, 100, 1000, 'OK',     'OK',  10, '2026-06-05', '2026-06-10', 'F-1', 'F-1', NULL, 110, '2026-06-06', 'AD'), -- fiyat +100 · kural a · kural d (aday 108)
  (202, 2, 1, 10, 100, 1000, 'OK',     'OK',  10, '2026-06-30', '2026-06-30', 'F-2', 'F-2', NULL, 95,  '2026-06-29', 'AD'), -- fiyat −50 · kural c (fatura 29.06 < sipariş 30.06)
  (203, 1, 1, 10, 100, 1000, 'OK',     'OK',  10, '2026-06-05', '2026-06-10', 'F-3', 'F-3', NULL, 100.5, '2026-06-06', 'AD'), -- %0,5 < eşik %1: fark değil
  (204, 4, 1, 2,  10,  20,   'OK',     'OK',  2,  '2026-04-20', '2026-04-25', 'F-4', 'F-4', NULL, 300, '2026-04-21', 'AD'), -- USD kalem, fatura TL (300 = 10 × 30): fark yok
  (205, 1, 1, 10, 100, 1000, 'Fazla',  'OK',  13, '2026-06-05', '2026-06-10', 'F-5', 'F-5', NULL, 100, '2026-06-06', 'AD'), -- miktar fazla (13 vs 10, %30 > %20) · (13−10)×100 = +300
  (206, 1, 1, 10, 100, 1000, 'Kısmen', 'OK',  5,  '2026-06-05', '2026-08-01', 'F-6', 'F-6', NULL, 100, NULL, 'AD'),        -- açık (teslim sürüyor): miktar farkına girmez
  (207, 3, 1, 5,  100, 500,  'OK',     'Hiç', 5,  '2026-05-10', '2026-05-15', NULL, NULL, NULL, NULL, NULL, 'AD'),        -- faturasız teslim 500
  (208, 3, 1, 2,  100, 200,  'OK',     'OK',  2,  '2026-05-10', '2026-05-15', NULL, NULL, NULL, 0, NULL, 'AD'),           -- fiyatsız faturalı 200
  -- kuyruk 4
  (209, 2, 1, 1,  10,  10,   'OK',     'OK',  1,  '2026-06-30', '2026-06-30', 'F-1', 'F-1', NULL, 10, '2026-06-30', 'AD'), -- kural a: F-1 Ted Iki'de de
  (210, 3, 1, 1,  100, 100,  'OK',     'OK',  1,  '2026-05-10', '2026-05-10', 'F-10', 'F-10', NULL, 100, '2026-04-15', 'AD'), -- kural c, PO006 1/1 → yapısal
  (211, 1, 1, 4,  25,  100,  'Hiç',    'OK',  0,  NULL,         '2026-08-10', 'F-11', 'F-11', NULL, 25, '2026-06-15', 'AD'), -- kural e (gelen 0, faturalı)
  (212, 1, 1, 1,  10,  10,   'OK',     'OK',  1,  '2026-06-05', '2026-06-10', 'F-12', 'F-12', NULL, 500, '2026-06-06', 'AD'); -- oran 50 → 'supheli' (E) · E'siz: fiyat +490
"""
REF = "2026-06-30"


def _x(db_path, sql):
    c = sqlite3.connect(db_path)
    c.executescript(sql)
    c.commit()
    c.close()


@pytest.fixture
def tohum(db_path, admin_client):
    _x(db_path, TOHUM)
    return db_path


def _get(client, yol, **q):
    r = client.get(yol, params=q)
    assert r.status_code == 200, r.text
    return r.json()


def _liste(c, kuyruk, **q):
    return _get(c, "/api/acik-siparisler/liste", kuyruk=kuyruk, **q)


# ─── özet: tanım satırı + dört sayaç ─────────────────────────────────────────────────────────────────────

def test_acik_tanim_satiri_elle(tohum, admin_client):
    d = _get(admin_client, "/api/acik-siparisler/")
    assert d["reference_date"] == REF and d["yaklasan_gun"] == 14 and d["tolerans_pct"] == 20
    a = d["acik"]
    assert a["toplam_kalem"] == 19                  # 20 kalem − iptal 107
    assert a["acik_kalem"] == 9                     # 101 102 103 104 105 106 108 206 211
    assert a["hic_gelmedi"] == 6 and a["eksik"] == 3  # gelen 0: 101 103 104 106 108 211 · kısmi: 102 105 206
    assert a["onay_yok"] == 1 and a["onay_yok_uyari"]   # 102 (S-2 onay yok)
    assert a["termin_bos"] == 1                     # 108
    assert d["tanim"] == M.TANIM_ACIK


def test_kuyruk1_gelmesi_gereken(tohum, admin_client):
    k = _get(admin_client, "/api/acik-siparisler/")["kuyruklar"]["gelecek"]
    assert k["sayi"] == 2 and k["tutar_try"] == 1600.0 and k["tedarikci"] == 2      # 101 (1000) + 102 (600)
    d = _liste(admin_client, "gelecek", grupla=True)
    assert d["toplam"] == 2 and [s["item_id"] for s in d["satirlar"]] == [102, 101]   # en erken termin önce
    g = {x["supplier_id"]: x for x in d["gruplar"]}
    assert g[1]["supplier_code"] == "T-1" and g[1]["supplier_vkn"] == "1110000001" and g[1]["kalem"] == 1
    assert g[1]["tutar_try"] == 1000.0 and g[1]["en_erken_termin"] == "2026-07-05"
    assert [x["supplier_id"] for x in d["gruplar"]] == [2, 1]
    s102 = d["satirlar"][0]
    assert s102["kalan"] == 3 and s102["tutar_try"] == 600.0 and s102["onay_yok"] is True
    assert d["dayanak"]["onay_yok_kalem"] == 1 and d["dayanak"]["termin_bos"] == 1


def test_kuyruk2_gecikmis_sira_gecikme_carpi_kalan(tohum, admin_client):
    k = _get(admin_client, "/api/acik-siparisler/")["kuyruklar"]["gecikmis"]
    assert k["sayi"] == 3 and k["tutar_try"] == 1900.0        # 1000 + 300 + 600
    d = _liste(admin_client, "gecikmis")
    assert [s["item_id"] for s in d["satirlar"]] == [106, 104, 105]   # 12.000 > 10.000 > 9.000
    s105 = d["satirlar"][2]
    assert s105["gecikme_gun"] == 30 and s105["kalan"] == 3 and s105["received_qty"] == 1
    assert s105["stock_entry_date"] == "2026-05-20"


def test_kuyruk2_tek_tanim_paritesi_risk_ve_suzgec(tohum, admin_client):
    """Kuyruk 2 = Risk › Gecikmiş açık kalem = termin_gecmis süzgeci (metrikler.termin_gecmis_sql)."""
    k2 = _get(admin_client, "/api/acik-siparisler/")["kuyruklar"]["gecikmis"]
    risk = _get(admin_client, "/api/analiz/gecikmis-kalem")
    c = sqlite3.connect(tohum)
    n = c.execute(f"SELECT COUNT(*) FROM order_items oi WHERE {M.termin_gecmis_sql('oi')}", [REF]).fetchone()[0]
    c.close()
    assert k2["sayi"] == risk["sayi"] == n == 3
    assert k2["tutar_try"] == risk["acik_tutar_try"]
    ids = {s["item_id"] for s in _liste(admin_client, "gecikmis")["satirlar"]}
    assert ids == {s["item_id"] for s in risk["satirlar"]}


@pytest.mark.skipif(not SINIF, reason="Risk termin_sinifi'nin Tur 47 A açık tanımına bağlanması Ajan E'de (SOZLESME EK) — "
                                      "E birleşince KAPI koşar; canlı kopyada bugün +370/−262 kalem fark var")
def test_kuyruk2_risk_paritesi_kenar_kalemler(tohum, admin_client):
    """Kenar: 'OK' + stok girişi boş + kısmi gelen (A: açık) · 'Hiç' + stok girişi dolu (A: teslim edildi) · 'OK' + stok
    girişi boş + gelen tam + durum boş (Tur 80-B K1=A: kapalı). Küme birebir aynı olmalı."""
    _x(tohum, """INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status,
                    invoice_status, received_qty, stock_entry_date, promised_date, unit) VALUES
                 (301, 1, 1, 10, 10, 100, 'OK',  NULL, 5,  NULL,         '2026-06-15', 'AD'),
                 (303, 1, 1, 10, 10, 100, 'OK',  NULL, 10, NULL,         '2026-06-15', 'AD'),
                 (302, 1, 1, 10, 10, 100, 'Hiç', NULL, 0,  '2026-06-25', '2026-06-15', 'AD');""")
    ids = {s["item_id"] for s in _liste(admin_client, "gecikmis", limit=500)["satirlar"]}
    risk = {s["item_id"] for s in _get(admin_client, "/api/analiz/gecikmis-kalem", limit=500)["satirlar"]}
    assert 301 in ids and 302 not in ids and 303 not in ids
    assert ids == risk


def test_kuyruk3_fatura_sapmalari(tohum, admin_client):
    k = _get(admin_client, "/api/acik-siparisler/")["kuyruklar"]["fatura"]
    alt = k["alt"]
    if SINIF:
        assert alt["fiyat"]["sayi"] == 2 and alt["fiyat"]["fazla_try"] == 100.0   # 201; 212 'supheli' girmez
    else:
        assert alt["fiyat"]["sayi"] == 3 and alt["fiyat"]["fazla_try"] == 590.0   # 201 +100, 212 +490
    assert alt["fiyat"]["eksik_try"] == 50.0                                       # 202
    assert alt["miktar"]["sayi"] == 1 and alt["miktar"]["tutar_try"] == 300.0     # 205 (206 açık)
    assert alt["faturasiz"]["sayi"] == 2 and alt["faturasiz"]["tutar_try"] == 900.0   # 102 (400) + 207 (500)
    assert alt["fiyatsiz"]["sayi"] == 1 and alt["fiyatsiz"]["tutar_try"] == 200.0     # 208
    assert k["sayi"] == (6 if SINIF else 7)           # ayrık kalem: 201 202 (212) 205 102 207 208
    d = _liste(admin_client, "fatura", alt="fiyat")
    assert d["satirlar"][0]["item_id"] == (201 if SINIF else 212)
    p = d["plan"]
    assert p["aylik"] == [{"ay": "2026-06", "kalem": 3 if not SINIF else 2, "fazla_try": 590.0 if not SINIF else 100.0,
                           "eksik_try": 50.0}]
    assert {t["supplier_id"]: t["net_try"] for t in p["tedarikci"]} == {1: 590.0 if not SINIF else 100.0, 2: -50.0}


def test_kuyruk4_kurallar_elle(tohum, admin_client):
    k = _get(admin_client, "/api/acik-siparisler/")["kuyruklar"]["baglanti"]
    kr = k["kurallar"]
    assert kr["a"]["sayi"] == 1                       # F-1: Ted Bir (201) + Ted Iki (209)
    assert kr["b"]["durum"] == "kapali" and kr["b"]["sayi"] is None   # irsaliye no yok → kapalı, ASLA 0
    assert kr["c"]["sayi"] == 2                       # 202 (PO001) + 210 (PO006)
    kir = {x["tip"]: x for x in kr["c"]["kirilim"]}
    assert kir["PO006"]["yapisal"] is True and kir["PO006"]["payda"] == 1
    assert kir["PO001"]["yapisal"] is False and kir["PO001"]["sayi"] == 1
    assert kr["d"]["sayi"] == 1 and kr["e"]["sayi"] == 1
    assert k["sayi"] == (6 if SINIF else 5) and k["kapali_kural"] == (1 if SINIF else 2)
    d = _liste(admin_client, "baglanti", kural="d")
    s = d["satirlar"][0]
    assert s["item_id"] == 201 and s["kanit"]["sag"]["item_id"] == 108 and s["kanit"]["sag"]["sapma_pct"] == 0.0
    assert s["kendi_sapma_pct"] == 10.0
    c = _liste(admin_client, "baglanti", kural="c")
    assert {(r.get("yapisal") is True, r.get("item_id")) for r in c["satirlar"]} == {(False, 202), (True, None)}
    a = _liste(admin_client, "baglanti", kural="a")["satirlar"][0]
    assert {a["kanit"]["sol"]["supplier_id"], a["kanit"]["sag"]["supplier_id"]} == {1, 2}


def test_kural_b_kapali_liste_sayi_vermez(tohum, admin_client):
    d = _liste(admin_client, "baglanti", kural="b")
    assert d["durum"] == "kapali" and d["toplam"] is None and "irsaliye" in d["neden"]


def test_kural_b_irsaliye_varsa_acilir(tohum, admin_client):
    _x(tohum, "UPDATE order_items SET waybill_no = 'IR-7' WHERE id IN (201, 209);"
              "UPDATE order_items SET waybill_no = 'IR-8' WHERE id IN (203, 205);")   # IR-8 aynı tedarikçi → değil
    kr = _get(admin_client, "/api/acik-siparisler/")["kuyruklar"]["baglanti"]["kurallar"]
    assert kr["b"]["durum"] == "hesaplandi" and kr["b"]["sayi"] == 1


@pytest.mark.skipif(not SINIF, reason="metrikler.fatura_fiyat_sinifi_sql (Ajan E) bu dalda yok — KAPI birleşince koşar")
def test_kural_f_fiyat_birim_uyumsuz(tohum, admin_client):
    kr = _get(admin_client, "/api/acik-siparisler/")["kuyruklar"]["baglanti"]["kurallar"]
    assert kr["f"]["durum"] == "hesaplandi" and kr["f"]["sayi"] == 1      # 212 (oran 50)
    s = _liste(admin_client, "baglanti", kural="f")["satirlar"][0]
    assert s["item_id"] == 212


# ─── kapsam: firma yetkisi + Benim verilerim + sayfalama ─────────────────────────────────────────────────

def test_firma_yetki_kapsami(tohum, admin_client):
    from tests.test_t7d_risk_ozet_bulgular import _kullanici
    izl = _kullanici(admin_client, "izl47f", firmalar=[1])
    d = _get(izl, "/api/acik-siparisler/")["kuyruklar"]
    assert d["gelecek"]["sayi"] == 2                 # 101, 102 (firma 1)
    assert d["gecikmis"]["sayi"] == 1                # 104 — 105 (firma 2) ve 106 (firma 2) görünmez
    assert {s["item_id"] for s in _liste(izl, "gecikmis")["satirlar"]} == {104}
    assert izl.get("/api/acik-siparisler/", params={"company_id": 2}).status_code == 403
    assert izl.get("/api/acik-siparisler/liste", params={"kuyruk": "gecikmis", "company_id": 2}).status_code == 403


def test_benim_verilerim_suzgeci(tohum, admin_client):
    d = _get(admin_client, "/api/acik-siparisler/", f="satinalmaci:EKAYA")["kuyruklar"]
    assert d["gecikmis"]["sayi"] == 2                # 104 (S-1) + 105 (S-3); 106 MDEMIR
    assert d["gelecek"]["sayi"] == 1                 # 101; 102 HCAKIR


def test_sayfalama_toplam_tum_kumeden(tohum, admin_client):
    d = _liste(admin_client, "gecikmis", limit=1, offset=1)
    assert d["toplam"] == 3 and d["tutar_try"] == 1900.0 and [s["item_id"] for s in d["satirlar"]] == [104]


def test_gecersiz_kuyruk_400(tohum, admin_client):
    assert admin_client.get("/api/acik-siparisler/liste", params={"kuyruk": "x"}).status_code == 400


def test_excel_kuyruk_ve_tedarikci(tohum, admin_client):
    r = admin_client.get("/api/acik-siparisler/excel", params={"kuyruk": "gecikmis"})
    assert r.status_code == 200 and r.content[:2] == b"PK"
    r = admin_client.get("/api/acik-siparisler/excel", params={"kuyruk": "gelecek", "supplier_id": 1})
    assert r.status_code == 200
    assert admin_client.get("/api/acik-siparisler/excel", params={"kuyruk": "baglanti", "kural": "b"}).status_code == 400


# ─── Tur 47-H: taze göz (DOGRULAMA-47F) bulguları ─────────────────────────────────────────────────────────

FATURA_SUTUNLARI_BOS = ("UPDATE order_items SET invoice_unit_price = NULL, invoice_status = NULL, invoice_no = NULL, "
                        "invoice_key = NULL, invoice_date = NULL;")


def test_h_fatura_sutunu_yokken_sayi_yok(tohum, admin_client):
    """Kırmızı çizgi 1: fatura sütunları hiç yüklenmemişken kuyruk 3 ve kural a/c/d/e/f 0 DEĞİL — veri yok + neden."""
    _x(tohum, FATURA_SUTUNLARI_BOS)
    k = _get(admin_client, "/api/acik-siparisler/")["kuyruklar"]
    f = k["fatura"]
    assert f["durum"] == "veri-yok" and f["sayi"] is None and f["fazla_try"] is None and "Fatura Birim Fiyatı" in f["neden"]
    for alt in ("fiyat", "miktar", "faturasiz", "fiyatsiz"):
        assert f["alt"][alt]["durum"] == "veri-yok" and f["alt"][alt]["sayi"] is None, alt
    kr = k["baglanti"]["kurallar"]
    for x in "abcdef":
        assert kr[x]["durum"] == "kapali" and kr[x]["sayi"] is None and kr[x]["neden"], x
    assert "Fatura No" in kr["a"]["neden"] and "Fatura Tarihi" in kr["c"]["neden"]
    b = k["baglanti"]
    assert b["durum"] == "veri-yok" and b["sayi"] is None and b["ayrik_kalem"] is None and b["acik_kural"] == 0
    for alt in ("fiyat", "faturasiz"):
        d = _liste(admin_client, "fatura", alt=alt)
        assert d["durum"] == "veri-yok" and d["toplam"] is None and d["satirlar"] == [] and d["neden"], alt
    d = _liste(admin_client, "baglanti")
    assert d["durum"] == "veri-yok" and d["toplam"] is None
    d = _liste(admin_client, "baglanti", kural="d")
    assert d["durum"] == "kapali" and d["toplam"] is None and "Fatura Birim Fiyatı" in d["neden"]
    assert admin_client.get("/api/acik-siparisler/excel", params={"kuyruk": "fatura"}).status_code == 400


def test_h_fatura_birim_fiyati_yok_durum_var(tohum, admin_client):
    """Kısmi: fatura birim fiyatı yok ama fatura durumu / no / tarih var → yalnız br'ye bağlı olanlar kapalı."""
    _x(tohum, "UPDATE order_items SET invoice_unit_price = NULL;")
    k = _get(admin_client, "/api/acik-siparisler/")["kuyruklar"]
    alt = k["fatura"]["alt"]
    assert {a: alt[a]["durum"] for a in alt} == {"fiyat": "veri-yok", "miktar": "veri-yok", "faturasiz": "hesaplandi",
                                                 "fiyatsiz": "veri-yok"}
    assert alt["faturasiz"]["sayi"] == 2 and k["fatura"]["sayi"] == 2 and k["fatura"]["fazla_try"] is None  # 102, 207
    kr = k["baglanti"]["kurallar"]
    assert {x: kr[x]["durum"] for x in "acdef"} == {"a": "hesaplandi", "c": "hesaplandi", "d": "kapali", "e": "kapali",
                                                    "f": "kapali"}
    assert k["baglanti"]["sayi"] == 1 + 2                # yalnız açık kurallar: a 1 + c 2


def test_h_bos_veritabani(db_path, admin_client):
    k = _get(admin_client, "/api/acik-siparisler/")["kuyruklar"]
    assert k["gelecek"]["durum"] == k["gecikmis"]["durum"] == "kilitli" and k["gecikmis"]["neden"] == "veri yok"
    assert k["fatura"]["durum"] == "veri-yok" and k["fatura"]["sayi"] is None
    assert k["baglanti"]["durum"] == "veri-yok" and k["baglanti"]["sayi"] is None
    assert all(v["sayi"] is None for v in k["baglanti"]["kurallar"].values())
    for q in ("gelecek", "gecikmis"):
        d = _liste(admin_client, q)
        assert d["durum"] == "kilitli" and d["toplam"] is None and d["neden"] == "veri yok", q
    assert _liste(admin_client, "fatura")["durum"] == "veri-yok"


def test_h_termin_yokken_liste_de_kilitli(tohum, admin_client):
    """Özet kilitliyken liste 'hesaplandi / 0' dememeli (gövde "kalem yok" yazar) — ikisi aynı kilidi okur."""
    _x(tohum, "UPDATE order_items SET promised_date = NULL;")
    k = _get(admin_client, "/api/acik-siparisler/")["kuyruklar"]
    for q in ("gelecek", "gecikmis"):
        assert k[q]["durum"] == "kilitli" and k[q]["neden"] == "termin yok", q
        d = _liste(admin_client, q)
        assert d["durum"] == "kilitli" and d["toplam"] is None and d["neden"] == "termin yok", q
    assert admin_client.get("/api/acik-siparisler/excel", params={"kuyruk": "gecikmis"}).status_code == 400


ADAY_BASKA = """DELETE FROM order_items WHERE id = 108;
  INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency, buyer)
    VALUES (9, 'ADAY-F2', 2, 1, '2026-03-01', '2026-03-01', 'PO001', 'TL', 'EKAYA'),
           (10, 'ADAY-25', 1, 1, '2025-03-01', '2025-03-01', 'PO001', 'TL', 'BKISI');
  INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status,
                          received_qty, promised_date, unit)
  VALUES (901, 9, 1, 3, 110, 330, 'Hiç', 0, '2026-08-01', 'AD'),
         (902, 10, 1, 3, 110, 330, 'Hiç', 0, '2026-08-01', 'AD');"""


def test_h_kural_d_aday_ayni_firma_ve_kapsam(tohum, admin_client):
    """KAPI kararı: aday açık kalem AYNI firmadan (fatura başka tüzel kişinin siparişine bağlanamaz) + yıl / ?f= süzgeci
    aday CTE'ye de uygulanır. 201'in (firma 1, 2026) adayları: 901 firma 2 (asla) · 902 firma 1 ama 2025, BKISI."""
    _x(tohum, ADAY_BASKA)

    def d_adaylari(**q):
        d = _liste(admin_client, "baglanti", kural="d", **q)
        return [(s["item_id"], s["kanit"]["sag"]["item_id"]) for s in d["satirlar"]]

    assert d_adaylari() == [(201, 902)]                   # süzgeçsiz: yalnız aynı firmadaki 902 (901 firma 2)
    assert d_adaylari(year=2026) == []                    # 902 2025 siparişi → 2026 kapsamında aday değil
    assert d_adaylari(company_id=1) == [(201, 902)]
    assert d_adaylari(f="satinalmaci:EKAYA") == []        # 902 BKISI'nin; 901 EKAYA ama firma 2
    _x(tohum, "UPDATE purchase_orders SET company_id = 1 WHERE id = 9;")
    assert d_adaylari(year=2026) == [(201, 901)]          # aynı firma + kapsam içi → aday


def test_h_fiyat_farki_tek_tanim_e_ile_ayni(tohum, admin_client):
    """Fiyat farkı = metrikler.fiyat_farki_sql / fatura_fiyat_sinifi_sql (E) — kalem sayısı ve fazla/eksik TL,
    icgoru._birim_fiyat_ozeti ile BİREBİR; gelen miktar şart değil (gelen boş → tutar yok, toplama girmez)."""
    _x(tohum, """INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status,
                    invoice_status, received_qty, stock_entry_date, promised_date, invoice_no, invoice_key,
                    invoice_unit_price, invoice_date, unit)
                 VALUES (213, 1, 1, 10, 100, 1000, 'OK', 'OK', NULL, '2026-06-05', '2026-06-10', 'F-13', 'F-13', 120,
                         '2026-06-06', 'AD');""")
    from app.services.analytics import icgoru as I
    from tests.test_t47b_tolerans_fatura import _kalemler
    e = I._birim_fiyat_ozeti(_kalemler(tohum), None)
    f = _get(admin_client, "/api/acik-siparisler/")["kuyruklar"]["fatura"]["alt"]["fiyat"]
    assert f["sayi"] == e["farkli"] == 3                  # 201 · 202 · 213 (gelen boş) — 212 'supheli' girmez
    assert f["fazla_try"] == e["fazla_try"] == 100.0 and f["eksik_try"] == e["eksik_try"] == 50.0
    d = _liste(admin_client, "fatura", alt="fiyat")
    assert d["toplam"] == 3 and d["tutar_yok"] == 1
    assert {s["item_id"]: s["tutar_try"] for s in d["satirlar"]}[213] is None


def test_h_tek_tanim_cagrilir():
    from app.services.analytics import acik_siparis as A
    assert M.kalan_miktar_sql("oi") in A.ACIK_KISIM
    assert M.fiyat_farki_sql("oi", "po") in A._fiyat_ifadeleri({"esik": 0.01})[1]


def test_h_kuyruk4_isabet_ve_ayrik_kalem(tohum, admin_client):
    """Sayaç = kural isabeti (a 1 + c 2 + d 1 + e 1 + f 1 = 6); ayrık kalem c{202, 210} d{201} e{211} f{212} = 5;
    anahtar (fatura/irsaliye no) a = 1. Bir kalem iki kurala girerse isabet 2, ayrık 1."""
    b = _get(admin_client, "/api/acik-siparisler/")["kuyruklar"]["baglanti"]
    assert (b["sayi"], b["ayrik_kalem"], b["anahtar"], b["sayi_birimi"]) == (6, 5, 1, "kural isabeti")
    _x(tohum, "UPDATE order_items SET invoice_date = '2026-05-01' WHERE id = 201;")   # 201 artık c'de de
    b = _get(admin_client, "/api/acik-siparisler/")["kuyruklar"]["baglanti"]
    assert (b["sayi"], b["ayrik_kalem"]) == (7, 5)
    assert "kalemler" not in b["kurallar"]["c"]


# Taze göz bağımsız testlerinden uyarlandı (DOGRULAMA-47F scratchpad test_dg47f.py): firma 2'de aynı tedarikçinin açık
# kalemi (kural d adayı olamaz) + firmalar arası aynı fatura no (FX-9).
GIZLI_B = """DELETE FROM order_items WHERE id = 108;
  INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency, buyer)
    VALUES (9, 'GIZLI-B9', 2, 1, '2025-03-01', '2025-03-01', 'PO006', 'TL', 'BKISI');
  INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status, invoice_status,
    received_qty, stock_entry_date, promised_date, invoice_no, invoice_key, unit, invoice_unit_price, invoice_date)
  VALUES (901, 9, 1, 3, 110, 330, 'Hiç', NULL, 0, NULL, '2025-04-01', NULL, NULL, 'AD', NULL, NULL),
         (902, 4, 1, 1, 50, 50, 'OK', 'OK', 1, '2026-04-20', '2026-04-20', 'FX-9', 'FX-9', 'AD', 50, '2026-04-20'),
         (903, 1, 1, 1, 50, 50, 'OK', 'OK', 1, '2026-06-05', '2026-06-05', 'FX-9', 'FX-9', 'AD', 50, '2026-06-06');"""


def _xlsx_metin(content):
    import io as _io
    import openpyxl
    wb = openpyxl.load_workbook(_io.BytesIO(content))
    return " ".join(str(c.value) for ws in wb for row in ws.iter_rows() for c in row if c.value is not None)


def test_h_kisitli_izleyici_kuyruk_alt_kural_excel(tohum, admin_client):
    from tests.test_t7d_risk_ozet_bulgular import _kullanici
    _x(tohum, GIZLI_B)
    assert _liste(admin_client, "baglanti", kural="d")["toplam"] == 0     # admin: aday yalnız firma 2'de → aday değil
    izl = _kullanici(admin_client, "h47kis", firmalar=[1])
    kr = _get(izl, "/api/acik-siparisler/")["kuyruklar"]["baglanti"]["kurallar"]
    assert kr["d"]["sayi"] == 0 and kr["a"]["sayi"] == 1                  # yalnız kendi F-1; FX-9 firma 2 tarafı görünmez
    assert [r["anahtar"] for r in _liste(izl, "baglanti", kural="a")["satirlar"]] == ["F-1"]
    yasak = ("GIZLI-B9", "BKISI", "S-3", "S-4", "Uyd Ted Uc")
    for q in ([{"kuyruk": "baglanti", "kural": x} for x in ("a", "b", "c", "d", "e", "f")] + [{"kuyruk": "baglanti"}]
              + [{"kuyruk": "fatura", "alt": a} for a in ("fiyat", "miktar", "faturasiz", "fiyatsiz")]
              + [{"kuyruk": "gelecek"}, {"kuyruk": "gecikmis"}, {"kuyruk": "gecikmis", "supplier_id": 3}]):
        metin = str(_get(izl, "/api/acik-siparisler/liste", limit=500, **q))
        assert not [y for y in yasak if y in metin], (q, metin[:400])
        r = izl.get("/api/acik-siparisler/excel", params=q)
        if r.status_code == 200:
            m = _xlsx_metin(r.content)
            assert not [y for y in yasak if y in m], (q, m[:400])
        else:
            assert r.status_code == 400, (q, r.status_code)              # kural kapalı → tablo yok
    assert izl.get("/api/acik-siparisler/excel", params={"kuyruk": "baglanti", "company_id": 2}).status_code == 403


def test_h_sutun_kurali_kural_d(tohum, admin_client):
    from tests.test_t7d_risk_ozet_bulgular import _kullanici
    _x(tohum, GIZLI_B)
    izl = _kullanici(admin_client, "h47sut", kurallar=[{"field": "evrak_tipi", "values": ["PO001"]}])
    assert "GIZLI-B9" not in str(_liste(izl, "baglanti", kural="d", limit=500))


def test_h_ekran_kapali_403(tohum, admin_client):
    from tests.test_t32a_yetki_profilleri import _profil, _kullanici as _k, _istemci
    pid = _profil(admin_client, "Yalniz ekip h47", [1], ekranlar=["ekip"])
    _k(admin_client, "h47ekip", pid)
    c = _istemci("h47ekip")
    for yol in ("/api/acik-siparisler/", "/api/acik-siparisler/liste", "/api/acik-siparisler/excel"):
        r = c.get(yol)
        assert r.status_code == 403 and r.json().get("ekran_kapali"), (yol, r.status_code)
    pid2 = _profil(admin_client, "Sip h47", [1], ekranlar=["acik_siparisler"])   # Tur 47-L: kendi anahtarı
    _k(admin_client, "h47sip", pid2)
    c2 = _istemci("h47sip")
    assert c2.get("/api/acik-siparisler/liste").status_code == 200
    assert c2.get("/api/acik-siparisler/excel").status_code == 403       # export.excel kapalı


# ─── Tur 47-M: tablo filtresi (Mesaj 30 sunucu kalıbı, kalemler kataloğu) TÜM kümeye ──────────────────────────────

def test_m_tablo_filtresi_tum_kumeye_sayac_suzgecte(tohum, admin_client):
    # gecikmiş: 104 (S-1 EKAYA) · 105 (S-3 EKAYA) · 106 (S-4 MDEMIR) → buyer = EKAYA → 104 + 105
    d = _liste(admin_client, "gecikmis", grupla=True, limit=1, tf="buyer:in:EKAYA")
    assert d["toplam"] == 2 and len(d["satirlar"]) == 1            # sayfa 1 satır, toplam filtreli TÜM kümeden
    assert d["tablo_ozet"]["satir"] == 2 and d["tablo_ozet"]["toplam_satir"] == 3
    assert {g["supplier_id"] for g in d["gruplar"]} == {1}         # grup başlıkları da filtreli kümeden (S-4 ted 3 yok)
    assert sum(g["kalem"] for g in d["gruplar"]) == 2
    tum = _liste(admin_client, "gecikmis")
    assert tum["toplam"] == 3 and tum["tablo_ozet"] == {**tum["tablo_ozet"], "satir": 3, "toplam_satir": 3}
    # kuyruk sayacı tablo filtresini ALMAZ (Süzgeç kapsamı)
    assert _get(admin_client, "/api/acik-siparisler/", tf="buyer:in:EKAYA")["kuyruklar"]["gecikmis"]["sayi"] == 3


def test_m_tablo_filtresi_baglanti_ve_excel_ve_hata(tohum, admin_client):
    tum = _liste(admin_client, "baglanti")
    hic = _liste(admin_client, "baglanti", tf="buyer:in:YOK-KIMSE")
    assert hic["toplam"] == 0 and hic["tablo_ozet"]["toplam_satir"] == tum["toplam"]
    r = admin_client.get("/api/acik-siparisler/excel", params={"kuyruk": "gecikmis", "tf": "buyer:in:EKAYA"})
    assert r.status_code == 200 and r.content[:2] == b"PK"
    assert admin_client.get("/api/acik-siparisler/liste", params={"kuyruk": "gecikmis", "tf": "yok_sutun:in:x"}).status_code == 400
