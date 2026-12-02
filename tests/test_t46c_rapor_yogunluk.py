"""Tur 46-C — Mesaj 35 hazır rapor yoğunluğu (sunucu tarafı): sütun grubu (`grup`) yanıtta, Kapsam sayaçları Kalem
hücresinde (`icinde`), sıralanan sütun (`sirali_sutun`), dönem özetinde "Kıyas fiyat" (KAPI — Mazot elmayla armut:
Ort. fiyat TÜM kalemlerden, Diğer ort. yalnız teklifli kalemlerden; Kıyas fiyat = teklifli kalemlerde bizim fiyat).
Veriler uydurma."""
import sqlite3

import pytest

from app.routers import raporlar as RR
from app.services import hazir_raporlar as H
from app.services.analytics import icgoru as I

Q3 = {"bas": "2025-07-01", "bit": "2025-09-30", "f": "evrak_tipi:PO001"}

# Mazot benzeri: aynı ürün iki siparişte. Teklifli sipariş 10 LT × 60 (diğer teklif 70 → +100 tasarruf); teklifsiz
# sipariş 10 LT × 90 (kıyasa girmez). Ort. fiyat = 75 > Diğer ort. 70 ama tasarruf pozitif — Kıyas fiyat 60 < 70.
TOHUM = """
INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'Firma A');
INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (1, 'Ted Bir', '1001', 'T1'), (2, 'Ted Iki', '1002', 'T2');
INSERT INTO products(id, code, name, unit, category_id) VALUES (1, 'M-1', 'Mazot', 'LT', NULL);
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency,
    exchange_rate, source, internal_req_no, buyer, payment_terms) VALUES
    (1, 'S-1', 1, 1, '2025-07-10', '2025-07-10', 'PO001', 'TRY', 1.0, 'SA', 'TA', 'Alici Bir', '30 GÜN'),
    (2, 'S-2', 1, 1, '2025-09-25', '2025-09-25', 'PO001', 'TRY', 1.0, 'SA', NULL, 'Alici Bir', '30 GÜN');
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status, extra) VALUES
    (1, 1, 10, 'LT', 60.0, 600.0, NULL, NULL),
    (2, 1, 10, 'LT', 90.0, 900.0, NULL, NULL);
INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, currency,
    quote_date, odeme_kosulu) VALUES
    ('RA', 'TA', 1, 1, 1, 60.0, 1, 'LT', 'TRY', '2025-07-01', '30 GÜN'),
    ('RA', 'TA', 2, 1, 1, 70.0, 1, 'LT', 'TRY', '2025-07-01', '30 GÜN');
"""


@pytest.fixture
def c(admin_client, db_path):
    k = sqlite3.connect(db_path)
    k.executescript(TOHUM)
    k.execute("INSERT INTO settings(key, value) VALUES ('onceki_teklif_gun', '0')")
    k.commit()
    k.close()
    I.onbellek_temizle()
    return admin_client


def _do(c):
    r = c.get("/api/raporlar/hazir/donem-ozeti", params=Q3)
    assert r.status_code == 200, r.text
    return r.json()["tablo"]


def test_sutun_grubu_ve_kapsam_yanitta(c):
    t = _do(c)
    s = {x["anahtar"]: x for x in t["sutunlar"]}
    # Tur 47-N: "Tüm alım" (kıyas değil) · "Kıyas" (Bizim · Diğer · Tasarruf · iki vade aynı kalemlerden)
    assert [s[k]["grup"] for k in ("miktar", "ort_fiyat", "bizim_vade")] == ["Tüm alım"] * 3
    assert [s[k]["grup"] for k in ("kiyas_fiyat", "diger_fiyat", "tasarruf", "kiyas_vade", "teklif_vade",
                                   "teklifli")] == ["Kıyas"] * 6
    # Tur 48-B (Mesaj 37): Ürün / Ürün kodu / Not grupsuz değil — başlıksız ilk ve son grup ("")
    assert [s[k]["grup"] for k in ("urun", "kod", "neden")] == ["", "", ""]
    # KAPI: Olası / Önceki / Ek sipariş ekranda Kalem hücresinin içinde (yanıtta ve Excel'de ayrı sütun kalır)
    assert {k for k, x in s.items() if x["icinde"]} == {"olasi", "onceki", "ek_siparis", "diger_orijinal"}  # Tur 91: Diğer hücresinin eki
    assert all(s[k]["icinde"] == "kalem" for k in ("olasi", "onceki", "ek_siparis"))
    assert t["sirali_sutun"] == "harcama"
    # grup sırası bitişik (bir grup araya başka grup girip yeniden açılmaz)
    gruplar = [x["grup"] for x in t["sutunlar"] if x["grup"]]
    assert gruplar == sorted(gruplar, key=gruplar.index)


def test_kiyas_fiyat_mazot_tutarli(c):
    t = _do(c)
    x = next(r for r in t["satirlar"] if r["urun"] == "Mazot")
    assert x["ort_fiyat"] == pytest.approx(75.0)              # tüm kalemler: (600 + 900) / 20
    assert x["diger_fiyat"] == pytest.approx(70.0)            # yalnız teklifli kalem
    assert x["kiyas_fiyat"] == pytest.approx(60.0)            # aynı (teklifli) kalemde bizim fiyat
    assert x["tasarruf"] == pytest.approx(100.0)              # (70 − 60) × 10
    # elmayla elma: Kıyas fiyat < Diğer ort. ⇔ tasarruf pozitif (Ort. fiyat > Diğer ort. olsa da)
    assert x["ort_fiyat"] > x["diger_fiyat"] and x["kiyas_fiyat"] < x["diger_fiyat"] and x["tasarruf"] > 0
    s = next(c for c in t["sutunlar"] if c["anahtar"] == "kiyas_fiyat")
    assert (s["baslik"], s["dikkat_ust"]) == ("Bizim", "diger_fiyat")
    assert "yalnız rakip teklifi olan 1 kalem" in s["aciklama"]


def test_kiyas_fiyat_toplanmaz_ve_excelde(c):
    t = _do(c)
    s = {x["anahtar"]: x for x in RR.toplam_isaretle(t["sutunlar"])}
    assert s["kiyas_fiyat"]["toplanir"] is False             # birim fiyat toplanmaz (Toplam satırında "—")
    x = c.get("/api/raporlar/hazir/donem-ozeti.xlsx", params=Q3)
    assert x.status_code == 200 and x.content[:2] == b"PK"
    import io

    import openpyxl
    ws = openpyxl.load_workbook(io.BytesIO(x.content)).worksheets[0]
    hucre = {str(v) for row in ws.iter_rows(values_only=True) for v in row if v is not None}
    assert {"Bizim", "Diğer", "Olası", "Önceki teklif", "Ek sipariş"} <= hucre   # Excel'de sütunlar ayrı kalır


def test_diger_raporlar_grupsuz():
    for r in H.RAPORLAR:
        if r.tablo is None or r.id == "donem-ozeti":
            continue
        for x in H.tablo_sutunlari(r.tablo):
            assert x["grup"] is None and x["icinde"] is None and x["dikkat_ust"] is None, (r.id, x["anahtar"])


def test_icinde_ve_dikkat_hedefi_ayni_tabloda():
    for r in H.RAPORLAR:
        if r.tablo is None:
            continue
        anahtarlar = {c.anahtar for c in r.tablo.sutunlar}
        for c in r.tablo.sutunlar:
            assert c.icinde is None or (c.icinde in anahtarlar and c.icinde != c.anahtar), (r.id, c.anahtar)
            assert c.dikkat_ust is None or c.dikkat_ust in anahtarlar, (r.id, c.anahtar)
        sirali = r.tablo.sirali
        if callable(sirali):        # denetim B1: ölçüte bağlı (dönem özeti) — her ölçütün sütunu tabloda
            assert r.id == "donem-ozeti" and set(H._DO_SIRA_SUTUNU.values()) <= anahtarlar, r.id
        else:
            assert sirali is None or sirali in anahtarlar, r.id


# ═══ Ek iş (karar 2026-10-09): İlk N sıralama ölçütü — harcama · sipariş · miktar (tek birim) · fiyat (tek birim + PB) ═══
# Uydurma: A KG TRY 2 sipariş 150 × 10 · B KG TRY 1 sipariş 10 × 300 · C AD TRY 3 sipariş · D KG USD 500 × 2 (kur 30)
# · E karışık birim (KG + AD) 2 sipariş · F KG TRY 1 sipariş 10 × 150. Harcama TL: D 30.000 · B 3.000 · A = F 1.500 · C 300
# · E 100.
SIRA_TOHUM = """
INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'Firma A');
INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (1, 'Ted Bir', '1001', 'T1');
INSERT INTO products(id, code, name, unit, category_id) VALUES (1, 'A', 'Urun A', 'KG', NULL), (2, 'B', 'Urun B', 'KG', NULL),
    (3, 'C', 'Urun C', 'AD', NULL), (4, 'D', 'Urun D', 'KG', NULL), (5, 'E', 'Urun E', 'KG', NULL), (6, 'F', 'Urun F', 'KG', NULL);
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency,
    exchange_rate, source) VALUES
    (1, 'S-1', 1, 1, '2025-07-01', '2025-07-01', 'PO001', 'TRY', 1.0, 'SA'),
    (2, 'S-2', 1, 1, '2025-07-02', '2025-07-02', 'PO001', 'TRY', 1.0, 'SA'),
    (3, 'S-3', 1, 1, '2025-07-03', '2025-07-03', 'PO001', 'TRY', 1.0, 'SA'),
    (4, 'S-4', 1, 1, '2025-07-04', '2025-07-04', 'PO001', 'TRY', 1.0, 'SA'),
    (5, 'S-5', 1, 1, '2025-07-05', '2025-07-05', 'PO001', 'TRY', 1.0, 'SA'),
    (6, 'S-6', 1, 1, '2025-07-06', '2025-07-06', 'PO001', 'TRY', 1.0, 'SA'),
    (7, 'S-7', 1, 1, '2025-07-07', '2025-07-07', 'PO001', 'USD', 30.0, 'SA'),
    (8, 'S-8', 1, 1, '2025-07-08', '2025-07-08', 'PO001', 'TRY', 1.0, 'SA'),
    (9, 'S-9', 1, 1, '2025-07-09', '2025-07-09', 'PO001', 'TRY', 1.0, 'SA');
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status, extra) VALUES
    (1, 1, 100, 'KG', 10.0, 1000.0, NULL, NULL), (2, 1, 50, 'KG', 10.0, 500.0, NULL, NULL),
    (3, 2, 10, 'KG', 300.0, 3000.0, NULL, NULL),
    (4, 3, 1, 'AD', 100.0, 100.0, NULL, NULL), (5, 3, 1, 'AD', 100.0, 100.0, NULL, NULL), (6, 3, 1, 'AD', 100.0, 100.0, NULL, NULL),
    (7, 4, 500, 'KG', 2.0, 1000.0, NULL, NULL),
    (8, 5, 5, 'KG', 10.0, 50.0, NULL, NULL), (9, 5, 5, 'AD', 10.0, 50.0, NULL, NULL),
    (2, 6, 10, 'KG', 150.0, 1500.0, NULL, NULL);
INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, currency,
    quote_date, odeme_kosulu) VALUES ('RX', 'TX', 1, 1, 1, 10.0, 1, 'KG', 'TRY', '2025-01-01', NULL);
"""
QS = {"bas": "2025-07-01", "bit": "2025-09-30"}


@pytest.fixture
def s(admin_client, db_path):
    k = sqlite3.connect(db_path)
    k.executescript(SIRA_TOHUM)
    k.commit()
    k.close()
    I.onbellek_temizle()
    return admin_client


def _sira(s, **p):
    r = s.get("/api/quotes/donem-ozeti", params={**QS, "n": 50, **p})
    assert r.status_code == 200, r.text
    d = r.json()
    return [u["product_code"] for u in d["urunler"]], d


def test_sira_harcama_varsayilan_ve_eski_adres(s):
    eski, d = _sira(s)
    assert eski == ["D", "B", "A", "F", "C", "E"]                 # A = F 1.500 TL: ürün kimliğiyle (bugünkü kural)
    assert _sira(s, sira="harcama")[0] == eski and d["siralama"]["sira"] == "harcama"
    assert d["dayanak"]["siralama_notu"] is None and d["dayanak"]["kural"].startswith("ilk N ürün harcamaya")
    h = s.get("/api/raporlar/hazir/donem-ozeti", params=QS).json()     # eski URL: sira yok → harcama
    assert [r["kod"] for r in h["tablo"]["satirlar"]][:3] == ["D", "B", "A"]
    assert {"ad": "Sıralama", "deger": "En çok harcanan"} in h["parametreler"]


def test_sira_siparis_esitlikte_harcama(s):
    kod, d = _sira(s, sira="siparis")
    assert kod == ["C", "A", "E", "D", "B", "F"]                  # 3 · 2 (1.500 > 100) · 1 (30.000 > 3.000 > 1.500)
    assert "sipariş sayısına" in d["dayanak"]["kural"]


def test_sira_miktar_yalniz_ayni_birim(s):
    kod, d = _sira(s, sira="miktar")
    assert d["siralama"]["birim"] == "KG"                          # kapsamda en çok üründe geçen birim
    assert d["siralama"]["birimler"][0] == {"deger": "KG", "urun": 4}
    assert kod == ["D", "A", "B", "F"]                             # 500 · 150 · 10 = 10 (eşitlikte harcama)
    assert d["urun_sayisi"] == 4 and d["siralama"]["disarida"] == 2
    assert (d["siralama"]["disarida_farkli"], d["siralama"]["disarida_karisik"]) == (1, 1)   # C (AD) · E (karışık)
    assert d["dayanak"]["siralama_notu"] == ("Sıralama: En çok alınan — yalnız KG ürünler · 2 ürün dışarıda "
                                             "(farklı birim 1 · karışık 1)")
    assert "yalnız KG ürünler" in d["dayanak"]["kural"]
    kod2, d2 = _sira(s, sira="miktar", birim="AD")
    assert kod2 == ["C"] and d2["siralama"]["disarida"] == 5


def test_sira_fiyat_birim_ve_para_birimi(s):
    kod, d = _sira(s, sira="fiyat")
    assert (d["siralama"]["birim"], d["siralama"]["para_birimi"]) == ("KG", "TL")      # TRY → TL (para birimi eşlemesi)
    assert kod == ["B", "F", "A"]                                  # 300 · 150 · 10 TL/KG (kur çevrilmez)
    assert d["siralama"]["disarida"] == 3 and d["siralama"]["disarida_karisik"] == 1      # C · D (USD) · E
    assert "yalnız KG · TL ürünler · 3 ürün dışarıda" in d["dayanak"]["siralama_notu"]
    kod2, d2 = _sira(s, sira="fiyat", birim="KG", para_birimi="usd")
    assert kod2 == ["D"] and d2["siralama"]["para_birimi"] == "USD"


def test_sira_gecersiz_400_ve_hazir_rapor_tasir(s):
    assert s.get("/api/quotes/donem-ozeti", params={**QS, "sira": "rastgele"}).status_code == 400
    assert s.get("/api/raporlar/hazir/donem-ozeti", params={**QS, "sira": "rastgele"}).status_code == 400
    h = s.get("/api/raporlar/hazir/donem-ozeti", params={**QS, "sira": "miktar", "birim": "KG"}).json()
    assert [r["kod"] for r in h["tablo"]["satirlar"]][:2] == ["D", "A"]
    assert h["secenekler"]["birim"] == "KG" and h["secenekler"]["birimler"][0]["deger"] == "KG"
    assert {"ad": "Sıralama", "deger": "En çok alınan · birim KG"} in h["parametreler"]
    assert any(n.startswith("Sıralama: En çok alınan — yalnız KG") for n in h["dayanak"]["notlar"])
    x = s.get("/api/raporlar/hazir/donem-ozeti.xlsx", params={**QS, "sira": "fiyat", "birim": "KG", "para_birimi": "TRY"})
    assert x.status_code == 200 and x.content[:2] == b"PK"


def test_sira_zamanlama_ve_kayit_parametresi():
    from fastapi import HTTPException
    out = RR._zamanlama_parametreleri(None, {"sira": "fiyat", "birim": "KG", "para_birimi": "TRY"},
                                      {"hazir_id": "donem-ozeti"}, "sabit")
    assert out == {"sira": "fiyat", "birim": "KG", "para_birimi": "TRY"}
    with pytest.raises(HTTPException):
        RR._zamanlama_parametreleri(None, {"sira": "rastgele"}, {"hazir_id": "donem-ozeti"}, "sabit")
    assert {"sira", "birim", "para_birimi"} <= RR._HAZIR_ANAHTARLAR



# ═══ Denetim düzeltmeleri (DOGRULAMA-BC: B1 · S3 · S6) ═══
# B1: "↓" / kalınlık seçilen ölçütün sütununda; sipariş ölçütünde sıralanan değer "Sipariş" sütununda görünür
@pytest.mark.parametrize("sira, sutun", [(None, "harcama"), ("harcama", "harcama"), ("siparis", "siparis"),
                                         ("miktar", "miktar"), ("fiyat", "ort_fiyat")])
def test_denetim_b1_sirali_sutun_olcute_bagli(s, sira, sutun):
    h = s.get("/api/raporlar/hazir/donem-ozeti", params={**QS, "n": 50, **({"sira": sira} if sira else {})}).json()
    t = h["tablo"]
    assert t["sirali_sutun"] == sutun
    degerler = [r[sutun] for r in t["satirlar"]]
    assert None not in degerler and degerler == sorted(degerler, reverse=True)   # işaretli sütun gerçekten azalan


def test_denetim_b1_siparis_sutunu_kapsamda_toplanmaz(s):
    t = s.get("/api/raporlar/hazir/donem-ozeti", params={**QS, "sira": "siparis"}).json()["tablo"]
    c = next(x for x in t["sutunlar"] if x["anahtar"] == "siparis")
    assert (c["baslik"], c["tur"], c["grup"], c["toplanir"]) == ("Sipariş", "int", "Kapsam", False)   # S43
    assert {r["kod"]: r["siparis"] for r in t["satirlar"]}["C"] == 3


# S3: Kalem sütunu gizlense de Olası / Önceki / Ek sipariş toplamları Dayanak'ta (sayı + sayaç) ayrıca var
def test_denetim_s3_kapsam_sayaclari_dayanakta(s):
    r = next(x for x in H.RAPORLAR if x.id == "donem-ozeti")
    assert "olasi" in {x.anahtar for x in r.sayilar}
    adlar = {a for a, *_ in r.dayanak_sayaclari}
    assert {"Önceki teklif referansıyla hesaplanan kalem", "Ek sipariş olası kalem"} <= adlar


# S6: birimi (fiyatta + para birimi) uyan ama miktarı / fiyatı olmayan ürün "farklı birim" değil "miktar/fiyat yok"
S6_TOHUM = """
INSERT INTO products(id, code, name, unit, category_id) VALUES (7, 'G', 'Urun G', 'KG', NULL), (8, 'H', 'Urun H', 'KG', NULL);
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status, extra) VALUES
    (3, 7, NULL, 'KG', NULL, 80.0, NULL, NULL), (3, 8, 5, 'KG', 0, 60.0, NULL, NULL);
"""


def test_denetim_s6_miktar_fiyat_yok_ayri_sayilir(s, db_path):
    k = sqlite3.connect(db_path)
    k.executescript(S6_TOHUM)
    k.commit()
    k.close()
    I.onbellek_temizle()
    kod, d = _sira(s, sira="miktar")
    g = d["siralama"]
    assert "G" not in kod and "H" in kod
    assert (g["disarida"], g["disarida_farkli"], g["disarida_karisik"], g["disarida_eksik"]) == (3, 1, 1, 1)   # C · E · G
    assert d["dayanak"]["siralama_notu"].endswith("(farklı birim 1 · karışık 1 · miktar yok 1)")
    kod, d = _sira(s, sira="fiyat")
    g = d["siralama"]
    assert kod == ["B", "F", "A"]
    assert (g["disarida"], g["disarida_farkli"], g["disarida_karisik"], g["disarida_eksik"]) == (5, 2, 1, 2)   # C D · E · G H
    assert d["dayanak"]["siralama_notu"].endswith("(farklı birim / para birimi 2 · karışık 1 · fiyat yok 2)")


# Tur 47-N (KAPI, Mazot — iç kayıt): 5 kalem; 2'sinde rakip teklif yok ve pahalı (biri talepte
# yalnız kazananın teklifi, biri talepsiz), 3'ünde rakipten ucuz. Eski ekran: Ort. fiyat (5 kalem) > Diğer ort. (3 kalem)
# → "pahalı almışız" görünümü. Kıyas grubu aynı 3 kalemden: Bizim < Diğer, Tasarruf > 0. El hesabı:
#   kıyas: (10 × 60, diğer 64) · (20 × 62, diğer 65) · (10 × 58, diğer (60 + 62) / 2 = 61) → 40 LT
#   Bizim = 2420 / 40 = 60,5 · Diğer = 2550 / 40 = 63,75 · Tasarruf = 40 + 60 + 30 = 130 = (63,75 − 60,5) × 40
#   Tüm alım ort. = (2420 + 10 × 75 + 15 × 80) / 65 = 4370 / 65 = 67,2308 > Diğer
#   vade: Bizim (kıyas) (30 + 60 + 30) / 3 = 40 · Diğer (30 + 60 + (30 + 0) / 2) / 3 = 35 · tüm alım 120 / 5 = 24
MAZOT5 = """
INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'Firma A');
INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (1, 'Ted Bir', '1001', 'T1'), (2, 'Ted Iki', '1002', 'T2'),
    (3, 'Ted Uc', '1003', 'T3');
INSERT INTO products(id, code, name, unit, category_id) VALUES (1, 'M-1', 'Mazot', 'LT', NULL);
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency,
    exchange_rate, source, internal_req_no, buyer, payment_terms) VALUES
    (1, 'S-1', 1, 1, '2025-07-10', '2025-07-10', 'PO001', 'TRY', 1.0, 'SA', 'TA', 'Alici Bir', '30 GÜN'),
    (2, 'S-2', 1, 1, '2025-08-10', '2025-08-10', 'PO001', 'TRY', 1.0, 'SA', 'TB', 'Alici Bir', '60 GÜN'),
    (3, 'S-3', 1, 1, '2025-08-20', '2025-08-20', 'PO001', 'TRY', 1.0, 'SA', 'TC', 'Alici Bir', '30 GÜN'),
    (4, 'S-4', 1, 1, '2025-09-20', '2025-09-20', 'PO001', 'TRY', 1.0, 'SA', 'TD', 'Alici Bir', 'PEŞİN'),
    (5, 'S-5', 1, 1, '2025-09-25', '2025-09-25', 'PO001', 'TRY', 1.0, 'SA', NULL, 'Alici Bir', 'PEŞİN');
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status, extra) VALUES
    (1, 1, 10, 'LT', 60.0, 600.0, NULL, NULL),
    (2, 1, 20, 'LT', 62.0, 1240.0, NULL, NULL),
    (3, 1, 10, 'LT', 58.0, 580.0, NULL, NULL),
    (4, 1, 10, 'LT', 75.0, 750.0, NULL, NULL),
    (5, 1, 15, 'LT', 80.0, 1200.0, NULL, NULL);
INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, currency,
    quote_date, odeme_kosulu) VALUES
    ('RA', 'TA', 1, 1, 1, 60.0, 1, 'LT', 'TRY', '2025-07-01', '30 GÜN'),
    ('RA', 'TA', 2, 1, 1, 64.0, 1, 'LT', 'TRY', '2025-07-01', '30 GÜN'),
    ('RB', 'TB', 1, 1, 1, 62.0, 1, 'LT', 'TRY', '2025-08-01', '60 GÜN'),
    ('RB', 'TB', 2, 1, 1, 65.0, 1, 'LT', 'TRY', '2025-08-01', '60 GÜN'),
    ('RC', 'TC', 1, 1, 1, 58.0, 1, 'LT', 'TRY', '2025-08-15', '30 GÜN'),
    ('RC', 'TC', 2, 1, 1, 60.0, 1, 'LT', 'TRY', '2025-08-15', '30 GÜN'),
    ('RC', 'TC', 3, 1, 1, 62.0, 1, 'LT', 'TRY', '2025-08-15', 'PEŞİN'),
    ('RD', 'TD', 1, 1, 1, 75.0, 1, 'LT', 'TRY', '2025-09-15', 'PEŞİN');
"""


@pytest.fixture
def c5(admin_client, db_path):
    k = sqlite3.connect(db_path)
    k.executescript(MAZOT5)
    k.execute("INSERT INTO settings(key, value) VALUES ('onceki_teklif_gun', '0')")
    k.commit()
    k.close()
    I.onbellek_temizle()
    return admin_client


def test_t47n_mazot_kiyas_ayni_kume_el_hesabi(c5):
    t = _do(c5)
    x = next(r for r in t["satirlar"] if r["urun"] == "Mazot")
    assert (x["kalem"], x["teklifli"]) == (5, 3)
    assert x["kiyas_fiyat"] == pytest.approx(60.5)                    # Bizim (kıyas)
    assert x["diger_fiyat"] == pytest.approx(63.75)                   # Diğer (aynı 3 kalem, aynı ağırlık)
    assert x["tasarruf"] == pytest.approx(130.0)
    assert x["tasarruf"] == pytest.approx((x["diger_fiyat"] - x["kiyas_fiyat"]) * 40)   # Tasarruf yalnız bu ikisinden
    assert x["ort_fiyat"] == pytest.approx(4370 / 65, abs=1e-5)       # Tüm alım
    assert x["kiyas_fiyat"] < x["diger_fiyat"] < x["ort_fiyat"] and x["tasarruf"] > 0
    # vade: kıyas çifti aynı 3 kalemden; tüm alım ayrı
    assert (x["kiyas_vade"], x["teklif_vade"], x["bizim_vade"]) == (40, 35, 24)


def test_t47n_kiyas_grubu_bitisik_ve_ipucu_n(c5):
    t = _do(c5)
    sut = t["sutunlar"]
    s = {x["anahtar"]: x for x in sut}
    sira = [x["anahtar"] for x in sut]
    # Bizim · Diğer · Tasarruf yan yana; vade çifti hemen ardından — tek "diğer ortalama"
    i = sira.index("kiyas_fiyat")
    assert sira[i:i + 6] == ["kiyas_fiyat", "diger_fiyat", "diger_orijinal", "tasarruf", "kiyas_vade", "teklif_vade"]
    sira.remove("diger_orijinal")  # Tur 91: ekranda Diğer hücresinin içinde (icinde), görünür sıra aşağıda
    assert [s[k]["baslik"] for k in sira[i:i + 5]] == ["Bizim", "Diğer", "Tasarruf TL", "Bizim vade", "Diğer vade"]
    assert {x["grup"] for x in sut} == {"", "Tüm alım", "Kıyas", "Kapsam"}
    for k in ("kiyas_fiyat", "diger_fiyat", "tasarruf"):
        assert "yalnız rakip teklifi olan 3 kalem" in s[k]["aciklama"], k
    assert (s["ort_fiyat"]["baslik"], s["ort_fiyat"]["grup"]) == ("Ort. fiyat", "Tüm alım")
    assert "dönemdeki tüm alımlar, rakip teklifi olmayanlar dahil · 5 kalem" in s["ort_fiyat"]["aciklama"]
    assert all(len(x["baslik"].split()) <= 2 for x in sut)           # Mesaj 35: başlık ≤2 kısa kelime
    # Excel aynı sütun düzeni ve adlarıyla
    import io

    import openpyxl
    r = c5.get("/api/raporlar/hazir/donem-ozeti.xlsx", params=Q3)
    assert r.status_code == 200
    ws = openpyxl.load_workbook(io.BytesIO(r.content)).worksheets[0]
    basliklar = [x["baslik"] for x in sut]
    assert any(list(v[:len(basliklar)]) == basliklar for v in ws.iter_rows(values_only=True))
