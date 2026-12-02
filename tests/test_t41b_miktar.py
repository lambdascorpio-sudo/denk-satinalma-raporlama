"""Tur 41 B — miktar aşama 1: ürün/tedarikçi/fiyat ekranlarında miktar + birim, alım sıklığı, tasarruf birim düzeltmesi,
rapor motoru "Miktar" ve "Ortalama birim fiyat" ölçüleri, miktarda 10× şüphe işareti.

Kural (hepsinde): farklı ölçü birimi TOPLANMAZ (boş + neden); iptal kalem hesaba girmez; veri yok = None (0 değil).
Veriler uydurma (tests.test_hazir_raporlar._tohum + bu dosyanın küçük ekleri)."""
import json
import sqlite3

import pytest

from app.services.analytics import icgoru as I
from tests.test_hazir_raporlar import A, _tohum  # noqa: F401
from tests.test_iptal_detektor import IPTAL_EK, TABAN_EK, _yaz

# Ürün 1 (A, TRY, AD): S-5 2024-06-01 6×90 · S-1 2025-01-10 10×100 · S-2 2025-01-12 4×110 · S-4 USD 2025-03-05 2×50
# KG kalemi: ürün 1'e farklı birim (Ted Bir, TRY, talep T-6, iki KG teklifi) → miktar ürün düzeyinde TOPLANMAZ
KG_EK = """
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency,
    exchange_rate, source, internal_req_no) VALUES (60, 'S-60', 1, 1, '2025-01-15', '2025-01-15', 'PO001', 'TRY', 1.0,
    'SA', 'T-6');
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status)
    VALUES (60, 1, 3, 'KG', 100.0, 300.0, NULL);
INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, currency,
    quote_date) VALUES ('RFQ-T-6', 'T-6', 1, 1, 1, 100.0, 3, 'KG', 'TRY', '2025-01-14'),
    ('RFQ-T-6', 'T-6', 2, 1, 1, 90.0, 3, 'KG', 'TRY', '2025-01-14');
"""


@pytest.fixture
def c(admin_client, db_path):
    _tohum(db_path)
    # Tur 42 L1: bu dosya önceki teklif referansını SINAMAZ (detektörü tests/test_t42l1_onceki_teklif.py) — fikstürün
    # talepsiz kalemleri pencere (olası) yolunda kalsın diye önceki teklif penceresi 0 gün (yalnız aynı gün)
    _yaz(db_path, "INSERT INTO settings(key, value) VALUES ('onceki_teklif_gun', '0');")
    I.onbellek_temizle()
    return admin_client


def _urun(c, pid, **p):
    y = c.get("/api/products/", params={"page_size": 500, **p})
    assert y.status_code == 200, y.text
    return next(r for r in y.json()["data"] if r["product_id"] == pid)


def _motor(c, **t):
    y = c.get("/api/raporlar/calistir", params={"tanim": json.dumps(t)})
    assert y.status_code == 200, y.text
    return y.json()


# ─── 2. Ürünler listesi: son alım miktarı ───────────────────────────────────────────────────────────────────────

def test_urunler_son_alim_miktari(c):
    r = _urun(c, 1)
    # son alım = en son iptal dışı kalem (S-4, 2025-03-05, 2 AD); toplam 22 AD (mevcut R1 alanı)
    assert (r["last_quantity"], r["last_quantity_unit"], r["last_quantity_date"]) == (2, "AD", "2025-03-05")
    assert (r["quantity"], r["quantity_unit"]) == (22, "AD")


def test_urunler_son_alim_miktari_iptal_degil(c, db_path):
    sqlite3.connect(db_path).executescript("""
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type,
            currency, exchange_rate, source) VALUES (61, 'S-61', 1, 1, '2025-04-01', '2025-04-01', 'PO001', 'TRY', 1.0, 'SA');
        INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status)
            VALUES (61, 1, 500, 'AD', 100.0, 50000.0, 'iptal');""")
    I.onbellek_temizle()
    r = _urun(c, 1)
    assert (r["last_quantity"], r["last_quantity_date"]) == (2, "2025-03-05")       # iptal kalem son alım değil


def test_urunler_karisik_birim_bos_ve_neden(c, db_path):
    _yaz(db_path, KG_EK)
    r = _urun(c, 1)
    assert r["quantity"] is None and r["quantity_reason"] == "birim_karisik"
    assert r["last_quantity_unit"] == "AD"                    # son alımın KENDİ birimi (tek kalem — toplama yok)


def test_tf_katalog_urunler_miktar_sutunlari(c):
    y = c.get("/api/tablolar/urunler/sutunlar")
    assert y.status_code == 200, y.text
    anahtarlar = {s["anahtar"] for s in y.json()["sutunlar"]}
    assert {"quantity", "quantity_unit", "last_quantity"} <= anahtarlar


def test_urunler_tf_miktar_suzgeci(c):
    y = c.get("/api/products/", params={"page_size": 500, "tf": "last_quantity:gt:2"})
    assert y.status_code == 200, y.text
    assert {r["product_id"] for r in y.json()["data"]} == {2, 9}      # son alım 3 ve 7; ürün 1 = 2


# ─── 1. Ürün çekmecesi ──────────────────────────────────────────────────────────────────────────────────────────

def test_cekmece_siparisler_birim(c):
    y = c.get("/api/analytics/product/1/siparisler")
    assert y.status_code == 200, y.text
    assert {r["unit"] for r in y.json()["data"]} == {"AD"}


def test_cekmece_tedarikci_ortalamasi_miktar_agirlikli_ve_birim_bazinda(c, db_path):
    _yaz(db_path, KG_EK)
    d = c.get("/api/analytics/product/1").json()
    sat = {(r["supplier_id"], r["currency"], r["unit"]): r for r in d["supplier_comparison"]}
    # Ted Bir TRY AD: 10×100 + 4×110 → 1440/14 (ağırlıksız 105 olurdu); KG kalemi AYRI satır
    assert sat[(1, "TL", "AD")]["avg_price"] == pytest.approx(1440 / 14)
    assert sat[(1, "TL", "KG")]["avg_price"] == pytest.approx(100.0)


def test_cekmece_tedarikci_ortalamasi_iptal_disi(c):
    d = c.get("/api/analytics/product/2").json()
    sat = {(r["supplier_id"], r["currency"]): r for r in d["supplier_comparison"]}
    assert sat[(1, "TL")]["avg_price"] == pytest.approx(40.0)          # iptal 1×999 ortalamaya girmez


def test_fiyat_gecmisi_alim_sikligi_ve_son_alim_miktari(c):
    d = c.get("/api/products/1/fiyat-gecmisi").json()
    s = next(x for x in d["seriler"] if x["para_birimi"] == "TL")
    sk = s["ozet"]["siklik"]
    # alım günleri 2024-06-01, 2025-01-10, 2025-01-12 → (225 gün) / 2 aralık; veri tarihi 2025-03-05 (S-4)
    assert sk["alim_gunu"] == 3 and sk["ort_aralik_gun"] == pytest.approx(112.5)
    assert sk["son_alimdan_gun"] == 52 and sk["referans_tarih"] == "2025-03-05"
    assert s["ozet"]["son_alim"]["miktar"] == 4


def test_fiyat_gecmisi_alim_sikligi_iptal_alim_sayilmaz(c, db_path):
    _yaz(db_path, """
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type,
            currency, exchange_rate, source) VALUES (65, 'S-65', 1, 1, '2025-02-20', '2025-02-20', 'PO001', 'TRY', 1.0, 'SA');
        INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status)
            VALUES (65, 1, 3, 'AD', 100.0, 300.0, 'iptal');""")
    s = next(x for x in c.get("/api/products/1/fiyat-gecmisi").json()["seriler"] if x["para_birimi"] == "TL")
    sk = s["ozet"]["siklik"]
    assert (sk["alim_gunu"], sk["son_alim"], sk["son_alimdan_gun"]) == (3, "2025-01-12", 52)


def test_fiyat_gecmisi_tek_alim_gunu_aralik_yok(c):
    d = c.get("/api/products/1/fiyat-gecmisi").json()
    s = next(x for x in d["seriler"] if x["para_birimi"] == "USD")
    sk = s["ozet"]["siklik"]
    assert sk["alim_gunu"] == 1 and sk["ort_aralik_gun"] is None and sk["neden"]


def test_fiyat_gecmisi_miktar_10x_isareti(c, db_path):
    sqlite3.connect(db_path).executescript("""
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type,
            currency, exchange_rate, source) VALUES (62, 'S-62', 1, 1, '2025-02-01', '2025-02-01', 'PO001', 'TRY', 1.0, 'SA');
        INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status)
            VALUES (62, 1, 900, 'AD', 100.0, 90000.0, NULL);""")
    I.onbellek_temizle()
    d = c.get("/api/products/1/fiyat-gecmisi").json()
    s = next(x for x in d["seriler"] if x["para_birimi"] == "TL")
    sinif = {a["miktar"]: a["miktar_sinif"] for a in s["son_alimlar"]}
    assert sinif[900] == "supheli" and sinif[10] == "temiz"           # medyan 8 → 900 > 10×; yalnız işaret
    assert any(a["miktar"] == 900 and a["fiyat"] == 100.0 for a in s["son_alimlar"])   # veri değişmez


# ─── 3. Tasarruf: ürün miktarı birim bazında ────────────────────────────────────────────────────────────────────

def test_tasarruf_urun_miktari_birimsiz_toplanmaz(c, db_path):
    _yaz(db_path, KG_EK)
    from app.database import get_db
    from app.services.analytics.tasarruf import tasarruf
    conn = get_db()
    try:
        t = tasarruf(conn, None, None)
    finally:
        conn.close()
    u = next(r for r in t["rows"] if r["product_id"] == 1 and r["currency"] == "TL")
    assert u["quantity"] is None and u["quantity_reason"] == "birim_karisik"      # 10 AD + 3 KG = 13 YAZILMAZ
    assert u["quantity_by_unit"] == {"AD": 10, "KG": 3}


def test_tasarruf_urun_miktari_tek_birim(c):
    from app.database import get_db
    from app.services.analytics.tasarruf import tasarruf
    conn = get_db()
    try:
        t = tasarruf(conn, None, None)
    finally:
        conn.close()
    u = next(r for r in t["rows"] if r["product_id"] == 1 and r["currency"] == "TL")
    assert (u["quantity"], u["unit"], u["quantity_reason"]) == (10, "AD", None)


# ─── 4. Tedarikçi çekmecesi + Fiyat sayfası ─────────────────────────────────────────────────────────────────────

def test_tedarikci_urunler_miktar_birim(c, db_path):
    y = c.get("/api/suppliers/1/urunler").json()
    sat = {r["product_id"]: r for r in y["data"]}
    assert (sat[1]["quantity"], sat[1]["quantity_unit"]) == (14, "AD")
    assert (sat[2]["quantity"], sat[2]["quantity_unit"]) == (5, "AD")             # iptal 1 AD toplanmaz
    _yaz(db_path, KG_EK)
    sat = {r["product_id"]: r for r in c.get("/api/suppliers/1/urunler").json()["data"]}
    assert sat[1]["quantity"] is None and sat[1]["quantity_reason"] == "birim_karisik"


def test_tedarikci_teklif_satiri_miktar_birim(c):
    y = c.get("/api/suppliers/1/teklifler").json()
    r = next(x for x in y["data"] if x["product_id"] == 1)
    assert (r["miktar"], r["birim"]) == (1, "AD")


def test_fiyat_sayfasi_liste_ve_kardes_birim(c, db_path):
    # B firması ürün 1'i 5 AD × 120 alır (kardeş satırı) · A'da 1 AD × 5000 (10× şüpheli listesi)
    _yaz(db_path, """
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type,
            currency, exchange_rate, source) VALUES (63, 'S-63', 2, 9, '2025-01-20', '2025-01-20', 'PO001', 'TRY', 1.0,
            'SA'), (64, 'S-64', 1, 1, '2025-01-21', '2025-01-21', 'PO001', 'TRY', 1.0, 'SA');
        INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status)
            VALUES (63, 1, 5, 'AD', 120.0, 600.0, NULL), (64, 1, 1, 'AD', 5000.0, 5000.0, NULL),
                   (64, 1, 50, 'AD', 100.0, 5000.0, 'iptal');""")
    d = c.get("/api/analiz/fiyat").json()
    k = next(r for r in d["kardes"]["satirlar"] if r["product_id"] == 1)
    # pahalı firma B (5 AD), ucuz firma A (10 + 4 + 6 AD; şüpheli 1 AD temiz kümede değil, iptal 50 AD miktara girmez)
    assert (k["unit"], k["pahali_miktar"], k["ucuz_miktar"]) == ("AD", 5, 20)
    s = next(r for r in d["suphe"]["liste"] if r["product_id"] == 1)
    assert (s["quantity"], s["unit"]) == (1, "AD")


# ─── 5. Rapor motoru ölçüleri ───────────────────────────────────────────────────────────────────────────────────

def test_motor_katalog_miktar_olculeri(c):
    k = c.get("/api/raporlar/katalog").json()
    olc = {o["key"]: o for o in k["olculer"]}
    assert olc["miktar"]["additive"] is False and olc["ort_birim_fiyat"]["additive"] is False


def test_motor_miktar_birim_bazinda(c):
    b = _motor(c, taban="urun", gruplar=["para_birimi"], olculer=["miktar", "ort_birim_fiyat"], limit=50)
    sat = {}
    pb = None
    for r in b["satirlar"]:
        if r["tur"] == "grup":
            pb = r["anahtar"]
        else:
            sat[(pb, r["anahtar"])] = r
    u1 = sat[("TL", 1)]
    # ürün 1 TL (A): 10 + 4 + 6 AD (iptal yok); ortalama miktar ağırlıklı (1000 + 440 + 540) / 20
    assert u1["degerler"]["miktar"] == 20
    assert u1["degerler"]["ort_birim_fiyat"] == pytest.approx(99.0)
    assert u1["olcu_birimleri"]["miktar"] == {"birim": "AD", "para_birimi": None, "neden": None}
    assert u1["olcu_birimleri"]["ort_birim_fiyat"]["para_birimi"] == "TL"
    u2 = sat[("TL", 2)]
    assert u2["degerler"]["miktar"] == 5                       # iptal 1 AD dışı
    assert u2["degerler"]["ort_birim_fiyat"] == pytest.approx(40.0)


def test_motor_karisik_para_birimi_ve_birim_bos_neden(c, db_path):
    b = _motor(c, taban="urun", olculer=["miktar", "ort_birim_fiyat"], suzgec={"firma": A, "yil": None, "f": []})
    u1 = next(r for r in b["satirlar"] if r["anahtar"] == 1)
    assert u1["degerler"]["miktar"] == 22                      # tek birim: para birimi miktarı bölmez
    assert u1["degerler"]["ort_birim_fiyat"] is None
    assert u1["olcu_birimleri"]["ort_birim_fiyat"]["neden"] == "para_birimi_karisik"
    _yaz(db_path, KG_EK)
    b = _motor(c, taban="urun", olculer=["miktar"], suzgec={"firma": A, "yil": None, "f": []})
    u1 = next(r for r in b["satirlar"] if r["anahtar"] == 1)
    assert u1["degerler"]["miktar"] is None and u1["olcu_birimleri"]["miktar"]["neden"] == "birim_karisik"
    assert b["toplam"]["degerler"]["miktar"] is None and b["toplam"]["olcu_birimleri"]["miktar"]["neden"]


def test_motor_miktar_toplam_satiri_tek_birimde(c):
    b = _motor(c, taban="tedarikci", olculer=["miktar"], suzgec={"firma": A, "yil": 2025, "f": []})
    # A 2025: 10 + 5 + 4 + 3 + 2 AD (iptal 1 AD dışı)
    assert b["toplam"]["degerler"]["miktar"] == 24
    assert b["toplam"]["olcu_birimleri"]["miktar"]["birim"] == "AD"
    assert b["dayanak"]["toplanabilir"]["miktar"] is False


def test_motor_miktar_iptal_eklemek_degistirmez(c, db_path):
    _yaz(db_path, TABAN_EK)
    tanimlar = [dict(taban=t, gruplar=g, olculer=["miktar", "ort_birim_fiyat"], limit=500,
                     suzgec={"firma": f, "yil": y, "f": []})
                for t in ("kalem", "siparis", "urun", "tedarikci", "firma") for g in ([], ["para_birimi"])
                for f, y in ((None, None), (A, 2025))]
    once = [_motor(c, **t) for t in tanimlar]
    _yaz(db_path, IPTAL_EK)
    sonra = [_motor(c, **t) for t in tanimlar]

    def ozet(b):
        # yalnız İPTAL DIŞI satırların değerleri (ürün tabanında yalnız iptal kalemli ürünün SATIRI bilinen açık —
        # tests/test_iptal_detektor.py URUN_UYE; değeri burada None olmalı)
        return {(r["tur"], json.dumps(r["anahtar"])): (r["degerler"], r.get("olcu_birimleri"))
                for r in b["satirlar"] if r["kalem"]}, (b["toplam"]["degerler"], b["toplam"].get("olcu_birimleri"))

    for t, a, b in zip(tanimlar, once, sonra):
        assert ozet(a) == ozet(b), t
        for r in b["satirlar"]:
            if not r["kalem"]:
                assert all(v is None for v in r["degerler"].values()), (t, r)


def test_motor_teklif_tabaninda_miktar_olcusu_yok(c):
    y = c.get("/api/raporlar/calistir", params={"tanim": json.dumps({"taban": "teklif", "olculer": ["miktar"]})})
    assert y.status_code == 400


# ─── Denetim T41: neden anahtarı Türkçe metne (bulgu 1) · teklif miktarı karışık (M11) ────────────────────────────

def test_motor_birim_karisik_neden_excelde_turkce_metin_ham_anahtar_yok(c, db_path):
    """Bulgu 1: motor `neden` ANAHTAR döner (sözleşme); Excel aynı Türkçe metni yazar (rapor_motoru.MIKTAR_NEDENLERI)
    — gerçek sunucu anahtarıyla (ürün tabanı + Miktar, ürün 1 KG+AD karışık)."""
    from app.routers.raporlar import _excel_satirlari
    from app.services.rapor_motoru import MIKTAR_NEDENLERI
    _yaz(db_path, KG_EK)
    b = _motor(c, taban="urun", olculer=["miktar", "ort_birim_fiyat"], suzgec={"firma": A, "yil": None, "f": []})
    u1 = next(r for r in b["satirlar"] if r["anahtar"] == 1)
    assert u1["olcu_birimleri"]["miktar"]["neden"] == "birim_karisik"            # sözleşme: anahtar
    _cols, rows = _excel_satirlari(b)
    # Tur 63-E: neden metni hücre NOTUNDA (Notlu.not_), hücre "veri yok"
    metinler = {h.not_ if hasattr(h, "not_") else h for row in rows for h in row}
    metinler = {h for h in metinler if isinstance(h, str)}
    assert MIKTAR_NEDENLERI["birim_karisik"] in metinler
    assert not metinler & set(MIKTAR_NEDENLERI)                                    # ham anahtar hiçbir hücrede yok
    import io
    import openpyxl
    y = c.get("/api/raporlar/excel", params={"tanim": json.dumps(
        {"taban": "urun", "olculer": ["miktar"], "suzgec": {"firma": A, "yil": None, "f": []}})})
    assert y.status_code == 200, y.text
    wb = openpyxl.load_workbook(io.BytesIO(y.content))
    hucre = {str(v) for ws in wb for row in ws.iter_rows(values_only=True) for v in row if v is not None}
    notlar = {x.comment.text for ws in wb for row in ws.iter_rows() for x in row if x.comment}
    assert MIKTAR_NEDENLERI["birim_karisik"] in notlar and not (hucre | notlar) & set(MIKTAR_NEDENLERI)
    assert MIKTAR_NEDENLERI["birim_karisik"] not in hucre          # Tur 63-E: neden hücrede değil, notta


def test_istemci_neden_sozlugu_sunucuyla_birebir():
    """TEK sözlük: web satinalma/miktarNedeni.ts MIKTAR_NEDEN_METNI = rapor_motoru.MIKTAR_NEDENLERI (birebir). Tur 42:
    sözlük ortak yere taşındı; Teklifler sayfası ve rapor ekranları aynı dosyayı okur (kendi çevirisi yok)."""
    import pathlib
    import re
    from app.services.rapor_motoru import MIKTAR_NEDENLERI
    web = pathlib.Path(__file__).resolve().parents[1] / "web/src/pages"
    ts = (web / "satinalma/miktarNedeni.ts").read_text(encoding="utf-8")
    blok = re.search(r"MIKTAR_NEDEN_METNI[^=]*= \{(.*?)\n\}", ts, re.S).group(1)
    istemci = dict(re.findall(r"(\w+): '([^']*)'", blok))
    assert istemci == MIKTAR_NEDENLERI
    for f in ("TekliflerPage.tsx", "raporlar/veri.ts"):        # kendi satır içi çevirisi yok: ortak sözlükten okur
        kod = (web / f).read_text(encoding="utf-8")
        assert "satinalma/miktarNedeni" in kod and "'birden çok birim —" not in kod, f


def test_tedarikci_teklif_satiri_farkli_miktarli_iki_satir_toplanmaz(c, db_path):
    """M11: aynı tedarikçinin aynı gruptaki iki teklif satırı farklı miktarlıysa miktar/birim BOŞ + neden (biri
    seçilmez, toplanmaz)."""
    _yaz(db_path, """INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity,
        unit, currency, quote_date) VALUES ('RFQ-T-1', 'T-1', 1, 1, 1, 99.0, 5, 'AD', 'TRY', '2025-01-05');""")
    y = c.get("/api/suppliers/1/teklifler").json()
    r = next(x for x in y["data"] if x["product_id"] == 1)
    assert r["miktar"] is None and r["birim"] is None
    assert r["miktar_neden"] and "toplanmaz" in r["miktar_neden"]


def test_fiyat_gecmisi_son_alimdan_gun_serinin_firmasinin_veri_tarihine_gore(c, db_path):
    """Ş3 (denetim T41): "son alımdan bu yana" serinin FİRMASININ veri tarihine göre — B firmasının daha yeni siparişi
    A serisinin aralığını uzatmaz (ref_date_firma(conn, firma))."""
    from tests.test_hazir_raporlar import B
    _yaz(db_path, f"""
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type,
            currency, exchange_rate, source) VALUES (66, 'S-66', {B}, 9, '2025-06-30', '2025-06-30', 'PO001', 'TRY', 1.0, 'SA');
        INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status)
            VALUES (66, 9, 1, 'AD', 10.0, 10.0, NULL);""")
    s = next(x for x in c.get("/api/products/1/fiyat-gecmisi").json()["seriler"]
             if x["para_birimi"] == "TL" and x["firma_id"] == A)
    sk = s["ozet"]["siklik"]
    assert sk["referans_tarih"] == "2025-03-05" and sk["son_alimdan_gun"] == 52
