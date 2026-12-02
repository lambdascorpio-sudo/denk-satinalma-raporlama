"""Tur 43 T2 — raporlarda ürün bazlı teklif birim fiyatı: rapor motoru (teklif tabanı + kalem tabanları) en düşük /
ortalama / medyan teklif birim fiyatı ve teklif veren tedarikçi sayısı; karışık birim/para birimi/ürün/firma → veri yok +
neden (0 değil); 10× şüpheli teklif girmez; dönem = teklif tarihi. Hazır raporlar fiyat-artis / farkli-fiyat teklif
sütunları ("teklif yok", 0 değil). Vade biçimi: 0 gün = "Peşin". Veriler uydurma."""
import io
import json
import sqlite3
import statistics

import openpyxl
import pytest

from app.services import rapor_motoru as R
from app.services.analytics import icgoru as I
from tests.test_hazir_raporlar import VERI, _kul

TOHUM = """
INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'Firma A'), (2, 'B01', 'Firma B');
INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (1, 'Ted Bir', '1001', 'T1'), (2, 'Ted Iki', '1002', 'T2'),
    (3, 'Ted Uc', '1003', 'T3'), (4, 'Ted Dort', '1004', 'T4');
INSERT INTO products(id, code, name, unit) VALUES (1, 'P-1', 'Urun P', 'AD'), (2, 'R-1', 'Urun R', 'KG'),
    (3, 'S-1', 'Urun S', 'AD');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, currency, exchange_rate,
    source) VALUES
    (1, 'S-1', 1, 1, '2025-03-10', '2025-03-10', 'TRY', 1.0, 'SA'),
    (2, 'S-2', 1, 2, '2025-04-10', '2025-04-10', 'TRY', 1.0, 'SA'),
    (3, 'S-3', 1, 1, '2025-05-01', '2025-05-01', 'TRY', 1.0, 'SA'),
    (4, 'S-4', 2, 1, '2025-05-01', '2025-05-01', 'TRY', 1.0, 'SA'),
    (5, 'S-5', 1, 3, '2025-06-01', '2025-06-01', 'TRY', 1.0, 'SA'),
    (6, 'S-6', 1, 1, '2025-05-20', '2025-05-20', 'TRY', 1.0, 'SA');
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status) VALUES
    (1, 1, 10, 'AD', 100.0, 1000.0, NULL),
    (2, 1, 5, 'AD', 120.0, 600.0, NULL),
    (3, 2, 2, 'KG', 50.0, 100.0, NULL),
    (4, 1, 1, 'AD', 110.0, 110.0, NULL),
    (5, 3, 1, 'AD', 10.0, 10.0, NULL),
    (6, 1, 2, 'AD', 105.0, 210.0, NULL),
    (3, 3, 1, 'AD', 999.0, 999.0, 'iptal');
INSERT INTO quotes(rfq_no, supplier_id, company_id, product_id, price, quantity, unit, currency, quote_date) VALUES
    ('R1', 1, 1, 1, 95.0, 1, 'AD', 'TRY', '2025-03-01'),
    ('R1', 2, 1, 1, 90.0, 1, 'AD', 'TRY', '2025-03-01'),
    ('R1', 3, 1, 1, 99.0, 1, 'AD', 'TRY', '2025-03-02'),
    ('R2', 2, 1, 1, 91.0, 1, 'AD', 'TRY', '2025-04-01'),
    ('R3', 4, 1, 1, 5000.0, 1, 'AD', 'TRY', '2025-04-02'),
    ('R0', 1, 1, 1, 50.0, 1, 'AD', 'TRY', '2024-06-01'),
    ('RR', 1, 1, 2, 45.0, 1, 'KG', 'TRY', '2025-04-20'),
    ('RR', 2, 1, 2, 48.0, 1, 'AD', 'TRY', '2025-04-20'),
    ('RB', 4, 2, 1, 100.0, 1, 'AD', 'USD', '2025-04-25');
"""
S25 = {"firma": None, "yil": 2025, "f": []}
A25 = {"firma": 1, "yil": 2025, "f": []}
TF = ["teklif_en_dusuk_fiyat", "teklif_ort_fiyat", "teklif_medyan_fiyat", "teklif_tedarikci_sayisi"]
KF = ["kalem_teklif_en_dusuk", "kalem_teklif_ort", "kalem_teklif_medyan", "kalem_teklif_veren"]


@pytest.fixture
def c(admin_client, db_path):
    k = sqlite3.connect(db_path)
    k.executescript(TOHUM)
    k.commit()
    k.close()
    I.onbellek_temizle()
    return admin_client


def _motor(c, durum=200, **t):
    tanim = {"taban": "teklif", "gruplar": ["urun"], "olculer": TF, "suzgec": S25, "limit": 100, **t}
    r = c.get("/api/raporlar/calistir", params={"tanim": json.dumps(tanim)})
    assert r.status_code == durum, r.text
    return r.json()


def _grup(m):
    return {s["etiket"]: s for s in m["satirlar"] if s["tur"] == "grup"}


# ─── Teklif tabanı ────────────────────────────────────────────────────────────────────────────────────────────────

def test_teklif_tabani_firma_suzgecli_fiyatlar(c):
    m = _motor(c, suzgec=A25)
    p = _grup(m)["P-1 · Urun P"]
    # 2025, Firma A, P: 95, 90, 99, 91 (5000 = 10× şüpheli girmez; 2024'teki 50 dönem dışı)
    assert p["degerler"] == {"teklif_en_dusuk_fiyat": 90, "teklif_ort_fiyat": 93.75, "teklif_medyan_fiyat": 93,
                             "teklif_tedarikci_sayisi": 4}
    assert p["n"]["teklif_en_dusuk_fiyat"] == 4
    assert p["olcu_birimleri"]["teklif_ort_fiyat"] == {"birim": "AD", "para_birimi": "TL", "neden": None}
    assert m["dayanak"]["teklif_fiyat_kurali"] == R.TEKLIF_FIYAT_KURALI


def test_teklif_tabani_karisik_veri_yok_ve_neden(c):
    m = _motor(c)
    g = _grup(m)
    # P: Firma A TRY + Firma B USD → para birimi karışık (kur çevrilmez) — 0 değil, None + neden
    assert g["P-1 · Urun P"]["degerler"]["teklif_en_dusuk_fiyat"] is None
    assert g["P-1 · Urun P"]["olcu_birimleri"]["teklif_en_dusuk_fiyat"]["neden"] == "para_birimi_karisik"
    assert g["R-1 · Urun R"]["degerler"]["teklif_medyan_fiyat"] is None                   # KG + AD
    assert g["R-1 · Urun R"]["olcu_birimleri"]["teklif_medyan_fiyat"]["neden"] == "birim_karisik"
    assert m["toplam"]["degerler"]["teklif_ort_fiyat"] is None                             # birden çok ürün
    assert m["toplam"]["olcu_birimleri"]["teklif_ort_fiyat"]["neden"] == "urun_karisik"
    pb = _motor(c, gruplar=["urun", "para_birimi"])
    satir = {(s["anahtar"]): s for s in pb["satirlar"] if s["tur"] == "grup" and s["seviye"] == 1}
    assert satir["USD"]["degerler"]["teklif_en_dusuk_fiyat"] == 100
    assert satir["USD"]["olcu_birimleri"]["teklif_en_dusuk_fiyat"]["para_birimi"] == "USD"


def test_teklif_tabani_medyan_python_ile_ayni_ve_birim_esleme(c, db_path):
    k = sqlite3.connect(db_path)
    k.execute("INSERT INTO quotes(supplier_id, company_id, product_id, price, quantity, unit, currency, quote_date) "
              "VALUES (1, 1, 1, 92.5, 1, 'ADET', 'TRY', '2025-05-01')")
    k.commit()
    k.close()
    g = _grup(_motor(c, suzgec=A25))["P-1 · Urun P"]
    assert g["olcu_birimleri"]["teklif_en_dusuk_fiyat"]["neden"] == "birim_karisik"     # ADET ≠ AD (eşleme yok)
    k = sqlite3.connect(db_path)
    k.execute("INSERT INTO code_dictionary(field, code, label) VALUES ('~birim_esleme', 'ADET', 'AD')")
    k.commit()
    k.close()
    I.onbellek_temizle()
    g = _grup(_motor(c, suzgec=A25))["P-1 · Urun P"]
    assert g["degerler"]["teklif_medyan_fiyat"] == statistics.median([95, 90, 99, 91, 92.5]) == 92.5
    o = R.teklif_fiyat_ozeti([{"fiyat": f, "kullanilir": True, "urun": 1, "birim": "AD", "pb": "TRY", "tedarikci": 1}
                              for f in (95, 90, 99, 91, 92.5)])
    assert (o["en_dusuk"], o["medyan"], o["ort"]) == (90, 92.5, g["degerler"]["teklif_ort_fiyat"])


def test_teklif_tabani_katalogda_sade_adlar(c):
    k = c.get("/api/raporlar/katalog").json()
    adlar = {o["key"]: o["title"] for o in k["teklif"]["olculer"]}
    assert adlar["teklif_en_dusuk_fiyat"] == "En düşük teklif birim fiyatı"
    assert adlar["teklif_ort_fiyat"] == "Ortalama teklif birim fiyatı"
    assert adlar["teklif_medyan_fiyat"] == "Medyan teklif birim fiyatı"
    # teklif veren sayısı teklif tabanında zaten var — tekrar yok
    assert sum("Teklif veren" in a for a in adlar.values()) == 1
    kalem = {o["key"]: o for o in k["olculer"]}
    assert {kalem[x]["title"] for x in KF} == {"En düşük teklif birim fiyatı", "Ortalama teklif birim fiyatı",
                                              "Medyan teklif birim fiyatı", "Teklif veren tedarikçi sayısı"}
    assert kalem["kalem_teklif_ort"]["bicim"] == "birim_fiyat"


# ─── Kalem tabanları ──────────────────────────────────────────────────────────────────────────────────────────────

def _satir(m):
    return {s["hucreler"]["urun_kodu"]: s for s in m["satirlar"] if s["tur"] == "satir"}


def test_kalem_tabani_urun_firma_suzgecli(c):
    m = _motor(c, taban="urun", gruplar=[], olculer=KF, suzgec=A25)
    s = _satir(m)
    assert s["P-1"]["degerler"] == {"kalem_teklif_en_dusuk": 90, "kalem_teklif_ort": 93.75, "kalem_teklif_medyan": 93,
                                    "kalem_teklif_veren": 4}
    assert s["P-1"]["n"]["kalem_teklif_ort"] == 4               # 3 kalem aynı teklifleri İKİ KEZ saymaz
    assert s["P-1"]["olcu_birimleri"]["kalem_teklif_ort"] == {"birim": "AD", "para_birimi": "TL", "neden": None}
    assert s["R-1"]["degerler"]["kalem_teklif_ort"] is None
    assert s["R-1"]["olcu_birimleri"]["kalem_teklif_ort"]["neden"] == "birim_karisik"
    assert s["R-1"]["degerler"]["kalem_teklif_veren"] == 2
    assert s["S-1"]["degerler"]["kalem_teklif_en_dusuk"] is None                       # teklif yok — 0 değil
    assert s["S-1"]["olcu_birimleri"]["kalem_teklif_en_dusuk"]["neden"] == "teklif_yok"
    assert s["S-1"]["degerler"]["kalem_teklif_veren"] == 0                             # gerçek sıfır (teklif verisi var)
    assert m["toplam"]["olcu_birimleri"]["kalem_teklif_ort"]["neden"] == "urun_karisik"
    assert R.MIKTAR_NEDENLERI["teklif_yok"] == m["dayanak"]["miktar_nedenleri"]["teklif_yok"]


def test_kalem_tabani_iki_firma_ve_donem(c):
    s = _satir(_motor(c, taban="urun", gruplar=[], olculer=KF, suzgec=S25))
    assert s["P-1"]["degerler"]["kalem_teklif_ort"] is None
    assert s["P-1"]["olcu_birimleri"]["kalem_teklif_ort"]["neden"] == "firma_karisik"
    g = _grup(_motor(c, taban="kalem", gruplar=["firma"], olculer=KF, suzgec=S25))
    assert g["Firma B"]["degerler"]["kalem_teklif_en_dusuk"] == 100
    assert g["Firma B"]["olcu_birimleri"]["kalem_teklif_en_dusuk"]["para_birimi"] == "USD"
    # dönem = teklif tarihi (sipariş dönemiyle aynı aralık)
    s24 = _satir(_motor(c, taban="urun", gruplar=[], olculer=KF, suzgec={"firma": 1, "yil": None, "f": []},
                        donem={"bas": "2024-01-01", "bit": "2025-03-31"}))
    assert s24["P-1"]["degerler"]["kalem_teklif_en_dusuk"] == 50          # 2024-06 teklifi dönemde (04-01 dışarıda)
    assert s24["P-1"]["degerler"]["kalem_teklif_veren"] == 3


def test_kalem_tabani_siralama_karsilastirma_pivot(c):
    m = _motor(c, taban="urun", gruplar=[], olculer=["kalem_teklif_en_dusuk"], suzgec=A25,
               siralama={"alan": "olcu:kalem_teklif_en_dusuk", "yon": "artan"})
    assert [s["hucreler"]["urun_kodu"] for s in m["satirlar"]][:1] == ["P-1"]
    _motor(c, 400, taban="urun", gruplar=[], olculer=["harcama"], suzgec={"firma": 1, "yil": None, "f": []},
           karsilastirma={"c1": {"bas": "2024-01-01", "bit": "2024-12-31"},
                          "c2": {"bas": "2025-01-01", "bit": "2025-12-31"}, "olcu": "kalem_teklif_ort"})
    _motor(c, 400, taban="kalem", gruplar=[], olculer=["kalem_teklif_ort"], suzgec=A25,
           pivot={"satir": "urun", "sutun": "firma"})


def test_kalem_tabani_teklif_ekrani_kapaliysa_yok(c):
    ekranlar = [e for e in VERI if e != "teklifler"]
    k = _kul(c, "tekliz", ekranlar)
    assert not {o["key"] for o in k.get("/api/raporlar/katalog").json()["olculer"]} & set(KF)
    t = {"taban": "urun", "olculer": ["kalem_teklif_ort"], "suzgec": S25}
    assert k.get("/api/raporlar/calistir", params={"tanim": json.dumps(t)}).status_code in (403, 400)


def test_kalem_tabani_teklif_verisi_yoksa_sifir_degil(c, db_path):
    k = sqlite3.connect(db_path)
    k.execute("DELETE FROM quotes")
    k.commit()
    k.close()
    s = _satir(_motor(c, taban="urun", gruplar=[], olculer=KF, suzgec=A25))
    assert s["P-1"]["degerler"]["kalem_teklif_veren"] is None
    assert s["P-1"]["olcu_birimleri"]["kalem_teklif_ort"]["neden"] == "teklif_verisi_yok"


def test_motor_excel_birim_ve_neden_metni(c):
    t = {"taban": "urun", "olculer": ["kalem_teklif_en_dusuk"], "suzgec": A25}
    y = c.get("/api/raporlar/excel", params={"tanim": json.dumps(t)})
    assert y.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(y.content))
    hucre = {str(v) for ws in wb.worksheets for row in ws.iter_rows(values_only=True) for v in row if v is not None}
    notlar = {x.comment.text for ws in wb.worksheets for row in ws.iter_rows() for x in row if x.comment}
    # Tur 63-E: neden hücre NOTUNDA (hücre "veri yok"); ham kod hiçbir yerde yok
    assert R.MIKTAR_NEDENLERI["teklif_yok"] in notlar and "teklif_yok" not in hucre | notlar


# ─── Hazır raporlar: fiyat-artis / farkli-fiyat teklif sütunları ─────────────────────────────────────────────────

def _hazir(c, rid, **p):
    r = c.get(f"/api/raporlar/hazir/{rid}", params={"year": 2025, **p})
    assert r.status_code == 200, r.text
    return r.json()


def test_fiyat_artis_teklif_sutunlari(c):
    h = _hazir(c, "fiyat-artis", company_id=1)
    basliklar = [s["anahtar"] for s in h["tablo"]["sutunlar"]]
    assert {"alim_fiyat", "teklif_en_dusuk", "teklif_ort", "alim_teklif_farki"} <= set(basliklar)
    p = next(s for s in h["tablo"]["satirlar"] if s["urun"] == "Urun P")
    # Firma A, 2025, P (TRY, AD): alım (10×100 + 5×120 + 2×105) / 17; teklifler 90/91/95/99
    assert p["teklif_en_dusuk"] == 90 and p["teklif_ort"] == 93.75
    assert p["alim_teklif_farki"] == pytest.approx(round(1810 / 17 - 90, 4))


def test_farkli_fiyat_teklif_yok_metni(c, db_path):
    k = sqlite3.connect(db_path)
    k.execute("DELETE FROM quotes WHERE product_id = 1 AND company_id = 1")
    k.commit()
    k.close()
    I.onbellek_temizle()
    h = _hazir(c, "farkli-fiyat", company_id=1)
    p = next(s for s in h["tablo"]["satirlar"] if s["urun"] == "Urun P")
    assert p["teklif_en_dusuk"] == p["teklif_ort"] == p["alim_teklif_farki"] == "teklif yok"     # 0 değil
    assert p["birim"] == "AD" and p["para_birimi"] == "TL"


def test_farkli_fiyat_teklifli(c):
    h = _hazir(c, "farkli-fiyat", company_id=1)
    p = next(s for s in h["tablo"]["satirlar"] if s["urun"] == "Urun P")
    assert p["teklif_en_dusuk"] == 90
    assert p["alim_teklif_farki"] == pytest.approx(round(1810 / 17 - 90, 4))


def test_hazir_teklif_sutunu_teklif_ekrani_kapaliysa_yetki_metni(c):
    ekranlar = [e for e in VERI if e != "teklifler"]
    k = _kul(c, "tekliz2", ekranlar)
    r = k.get("/api/raporlar/hazir/fiyat-artis", params={"year": 2025})
    assert r.status_code == 200, r.text
    assert r.json()["tablo"]["satirlar"]
    for s in r.json()["tablo"]["satirlar"]:
        assert s["teklif_en_dusuk"] == s["alim_teklif_farki"] == "teklif izni yok"


# ─── Vade: 0 gün = Peşin ──────────────────────────────────────────────────────────────────────────────────────────

def test_vade_hucresi():
    from app.services import hazir_raporlar as H
    assert H.vade_hucresi(0) == "Peşin" and H.vade_hucresi(0.0) == "Peşin"
    assert H.vade_hucresi(None) is None and H.vade_hucresi(45) == 45


def test_vade_bicimi_motor_ve_hazir():
    from app.services import hazir_raporlar as H
    assert R.OLCU_BICIM["siparis_vadesi"] == R.OLCU_BICIM["teklif_ort_vade"] == "vade"
    assert R.OLCU_BICIM["teslim_suresi"] == "gun"                  # teslim süresi 0 gün peşin DEĞİL
    d = next(r for r in H.RAPORLAR if r.id == "donem-ozeti")
    tur = {s.anahtar: s.tur for s in d.tablo.sutunlar}
    assert tur["bizim_vade"] == tur["teklif_vade"] == "vade"


def test_vade_excel_pesin_metin(c, db_path):
    from app.routers.raporlar import _excel_satirlari
    out = {"olculer": [{"key": "siparis_vadesi", "title": "Sipariş vadesi", "bicim": "vade"}], "gruplar": [],
           "sutunlar": [{"key": "ad", "title": "Ad", "tur": "text"}],
           "satirlar": [{"tur": "satir", "hucreler": {"ad": "x"}, "degerler": {"siparis_vadesi": 0}, "kalem": 1},
                        {"tur": "satir", "hucreler": {"ad": "y"}, "degerler": {"siparis_vadesi": 45}, "kalem": 1},
                        {"tur": "satir", "hucreler": {"ad": "z"}, "degerler": {"siparis_vadesi": None}, "kalem": 1}],
           "toplam": {"degerler": {"siparis_vadesi": 30}, "kalem": 3}}
    _, rows = _excel_satirlari(out)
    assert [r[1] for r in rows] == ["Peşin", 45, None, 30]


def test_vade_hazir_excel_pesin(admin_client, db_path):
    from tests.test_t41a_donem_ozeti import Q3, TOHUM as T41
    k = sqlite3.connect(db_path)
    k.executescript(T41)
    k.execute("INSERT INTO settings(key, value) VALUES ('onceki_teklif_gun', '0')")
    k.commit()
    k.close()
    I.onbellek_temizle()
    j = admin_client.get("/api/raporlar/hazir/donem-ozeti", params=Q3).json()
    y = next(s for s in j["tablo"]["satirlar"] if s["kod"] == "Y-1")
    assert y["bizim_vade"] == 0                                   # sunucu değeri sayı kalır (ortalama değişmez)
    x = admin_client.get("/api/raporlar/hazir/donem-ozeti.xlsx", params=Q3)
    ws = openpyxl.load_workbook(io.BytesIO(x.content))["Rapor"]
    satirlar = list(ws.iter_rows(values_only=True))
    bas = next(i for i, r in enumerate(satirlar) if r and "Vade" in r)
    sutun = satirlar[bas].index("Vade")
    kod = satirlar[bas].index("Ürün kodu")
    yrow = next(r for r in satirlar[bas + 1:] if r[kod] == "Y-1")
    assert yrow[sutun] == "Peşin"
    assert all(r[sutun] != 0 for r in satirlar[bas + 1:])


def test_bos_birimli_teklif_veri_yok_iki_tabanda(c, db_path):
    k = sqlite3.connect(db_path)
    k.execute("INSERT INTO quotes(supplier_id, company_id, product_id, price, quantity, unit, currency, quote_date) "
              "VALUES (1, 1, 3, 9.0, 1, '', 'TRY', '2025-05-01'), (2, 1, 3, 9.5, 1, 'AD', 'TRY', '2025-05-01')")
    k.commit()
    k.close()
    s = _satir(_motor(c, taban="urun", gruplar=[], olculer=KF, suzgec=A25))
    assert s["S-1"]["degerler"]["kalem_teklif_en_dusuk"] is None
    assert s["S-1"]["olcu_birimleri"]["kalem_teklif_en_dusuk"]["neden"] == "teklif_birim_yok"
    g = _grup(_motor(c, suzgec=A25))["S-1 · Urun S"]
    assert g["degerler"]["teklif_en_dusuk_fiyat"] is None
    assert g["olcu_birimleri"]["teklif_en_dusuk_fiyat"]["neden"] == "teklif_birim_yok"


def test_hazir_teklif_yalniz_ayni_birimde(c, db_path):
    k = sqlite3.connect(db_path)
    k.execute("INSERT INTO quotes(supplier_id, company_id, product_id, price, quantity, unit, currency, quote_date) "
              "VALUES (3, 1, 1, 80.0, 1, 'KG', 'TRY', '2025-05-01')")
    k.commit()
    k.close()
    I.onbellek_temizle()
    p = next(s for s in _hazir(c, "fiyat-artis", company_id=1)["tablo"]["satirlar"] if s["urun"] == "Urun P")
    assert p["teklif_en_dusuk"] == 90                            # KG teklifi AD alımla kıyaslanmaz


def test_sunucu_metinleri_sihirbaz_yasak_listesinden_temiz():
    """Tur 43 (KAPI): kullanıcıya görünen neden metinleri ve sayı adları sihirbaz yasak listesinden (web sihirbaz.ts
    YASAK_KELIMELER — tek kaynak, buradan okunur) temiz; sözlüğe yeni metin eklenince de."""
    import pathlib
    import re
    kaynak = (pathlib.Path(__file__).parents[1] / "web/src/pages/raporlar/sihirbaz.ts").read_text(encoding="utf-8")
    satir = re.search(r"export const YASAK_KELIMELER = \[(.*?)\] as const", kaynak).group(1)
    yasak = [w.casefold() for w in re.findall(r"'([^']+)'", satir)]
    assert "ölçü" in yasak and len(yasak) >= 10

    def kirli(metin):
        m = metin.casefold()
        return [w for w in yasak if re.search(r"(^|[^\w])" + re.escape(w), m)]
    metinler = (list(R.MIKTAR_NEDENLERI.values()) + [v["title"] for v in R._BD_MEASURES.values()]
                + [v["title"] for v in R.TEKLIF_OLCULER.values()] + [v["title"] for v in R.TALEP_OLCULER.values()])
    assert [m for m in metinler if kirli(m)] == []


# ─── S43 (KAPI kararları 5 · 6) ───────────────────────────────────────────────────────────────────────────────────

BIRIMSIZ_URUN = """
INSERT INTO products(id, code, name, unit) VALUES (4, 'T-4', 'Urun T', NULL);
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, currency, exchange_rate,
    source) VALUES (40, 'S-40', 1, 1, '2025-07-01', '2025-07-01', 'TRY', 1.0, 'SA'),
    (41, 'S-41', 1, 2, '2025-07-02', '2025-07-02', 'TRY', 1.0, 'SA');
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status) VALUES
    (40, 4, 10, NULL, 20.0, 200.0, NULL), (41, 4, 10, NULL, 30.0, 300.0, NULL);
INSERT INTO quotes(rfq_no, supplier_id, company_id, product_id, price, quantity, unit, currency, quote_date) VALUES
    ('RT', 1, 1, 4, 5.0, 1, 'AD', 'TRY', '2025-06-20');
"""


def test_s43_farkli_fiyat_birimsiz_alim_birim_bilinmiyor(c, db_path):
    """KAPI 5: konsolidasyon satırında alımın birimi boşsa teklif hücreleri "birim bilinmiyor" ("teklif yok" DEĞİL) —
    ısı haritasıyla (fiyat-artis) aynı kural."""
    k = sqlite3.connect(db_path)
    k.executescript(BIRIMSIZ_URUN)
    k.commit()
    k.close()
    I.onbellek_temizle()
    t = next(s for s in _hazir(c, "farkli-fiyat", company_id=1)["tablo"]["satirlar"] if s["urun"] == "Urun T")
    assert t["teklif_en_dusuk"] == t["teklif_ort"] == t["alim_teklif_farki"] == "birim bilinmiyor"


def test_s43_kalem_tabani_teklif_para_birimi_karisik(c, db_path):
    """KAPI 6 (M3): aynı (firma, ürün, birim) teklifleri iki para biriminde → değer yok + neden; en düşük karışık
    para biriminden seçilmez."""
    k = sqlite3.connect(db_path)
    k.execute("INSERT INTO quotes(supplier_id, company_id, product_id, price, quantity, unit, currency, quote_date) "
              "VALUES (1, 1, 3, 9.0, 1, 'AD', 'TRY', '2025-05-01'), (2, 1, 3, 1.0, 1, 'AD', 'USD', '2025-05-01')")
    k.commit()
    k.close()
    I.onbellek_temizle()
    s = _satir(_motor(c, taban="urun", gruplar=[], olculer=KF, suzgec=A25))
    assert s["S-1"]["degerler"]["kalem_teklif_en_dusuk"] is None
    assert s["S-1"]["olcu_birimleri"]["kalem_teklif_en_dusuk"]["neden"] == "para_birimi_karisik"
