"""Tur 30-B (Mesaj 20) — sipariş › Teklifler › "Karşılaştırmayı göster": kalem × tedarikçi teklif matrisi.
Tüm veri UYDURMA; beklenen sayılar ELLE hesaplandı (aşağıdaki tablo).

Sipariş 1 (TRY, seçilen tedarikçi S1, teklif no R1) · kalemler: K1 ürün1 ×10 · K2 ürün2 ×20 · K3 ürün3 ×5 · K4 ürün4 ×100
            S1 (TRY)        S2 (USD, kur 30)              S3 (EUR, kur 0,5 → şüpheli)
  K1        10    → 100 TL  0,30 → 9 TL   → 90 TL         1
  K2         5    → 100 TL  0,15 → 4,5 TL → 90 TL         1
  K3       100    → 500 TL  —                             1
  K4         —              1,00 → 30 TL  → 3.000 TL      1
  Toplam   700 TL           106 USD ≈ 3.180 TL            135 EUR (TL yok)
  Seçilene göre (ortak K1,K2): (9−10)×10 + (4,5−5)×20 = −20 TL · 2 kalem → S2 "en düşük", sıra S2 · S1 · S3
  En düşük: K1 S2 · K2 S2 · K3 S1 · K4 S2 · Analiz fark: K1 (10−9)×10 = 10 · K2 (5−4,5)×20 = 10
"""
import io
import sqlite3

import openpyxl
import pytest

S1, S2, S3, S4 = 11, 12, 13, 14

SEED = f"""
INSERT INTO companies(id, code, name) VALUES (1, 'U1', 'Uyd Firma'), (2, 'U2', 'Uyd Diger');
INSERT INTO suppliers(id, name, supplier_code) VALUES ({S1}, 'Uyd Tedarikci Bir', 'T1'), ({S2}, 'Uyd Tedarikci Iki', 'T2'),
    ({S3}, 'Uyd Tedarikci Uc', 'T3'), ({S4}, 'Uyd Tedarikci Dort', 'T4');
INSERT INTO products(id, code, name, unit) VALUES (1, 'P1', 'Uyd Urun 1', 'AD'), (2, 'P2', 'Uyd Urun 2', 'KG'),
    (3, 'P3', 'Uyd Urun 3', 'AD'), (4, 'P4', 'Uyd Urun 4', 'AD'), (5, 'P5', 'Uyd Urun 5', 'AD');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_date, currency, exchange_rate,
    rfq_no, rfq_key, source) VALUES
    (1, 'UYD-1', 1, {S1}, '2025-03-01', '2025-03-01', 'TRY', 1.0, 'R1', 'R1', 'SA'),
    (2, 'UYD-2', 1, {S1}, '2025-03-02', '2025-03-02', 'TRY', 1.0, 'R2', 'R2', 'SA'),
    (3, 'UYD-3', 1, {S1}, '2025-03-03', '2025-03-03', 'TRY', 1.0, 'R3', 'R3', 'SA'),
    (4, 'UYD-4', 1, {S1}, '2025-03-04', '2025-03-04', 'TRY', 1.0, NULL, NULL, 'SA'),
    (5, 'UYD-5', 2, {S1}, '2025-03-05', '2025-03-05', 'TRY', 1.0, 'R5', 'R5', 'SA'),
    (6, 'UYD-6', 1, {S2}, '2025-04-06', '2025-04-06', 'USD', 30.0, 'R6', 'R6', 'SA');
INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax, promised_date) VALUES
    (1, 1, 1, 10, 'AD', 10, 100, '2025-03-20'), (2, 1, 2, 20, 'KG', 5, 100, NULL),
    (3, 1, 3, 5, 'AD', 100, 500, NULL), (4, 1, 4, 100, 'AD', 1, 100, NULL),
    (5, 2, 1, 1, 'AD', 10, 10, NULL), (6, 3, 1, 1, 'AD', 10, 10, NULL), (7, 4, 1, 1, 'AD', 10, 10, NULL),
    (8, 5, 1, 1, 'AD', 10, 10, NULL), (9, 6, 1, 10, 'AD', 0.3, 3, NULL);
INSERT INTO quotes(rfq_no, rfq_key, supplier_id, company_id, product_id, price, quantity, unit, currency,
    exchange_rate, quote_date) VALUES
    ('R1', 'R1', {S1}, 1, 1, 10, 10, 'AD', 'TRY', NULL, '2025-02-01'),
    ('R1', 'R1', {S1}, 1, 2, 5, 20, 'KG', 'TRY', 1.0, '2025-02-01'),
    ('R1', 'R1', {S1}, 1, 3, 100, 5, 'AD', 'TRY', NULL, '2025-02-01'),
    ('R1', 'R1', {S2}, 1, 1, 0.5, 10, 'AD', 'USD', 30, '2025-01-01'),
    ('R1', 'R1', {S2}, 1, 1, 0.3, 10, 'AD', 'USD', 30, '2025-02-02'),
    ('R1', 'R1', {S2}, 1, 2, 0.15, 20, 'KG', 'USD', 30, '2025-02-02'),
    ('R1', 'R1', {S2}, 1, 4, 1, 1000, 'AD', 'USD', 30, '2025-02-02'),
    ('R1', 'R1', {S3}, 1, 1, 1, 10, 'AD', 'EUR', 0.5, '2025-02-03'),
    ('R1', 'R1', {S3}, 1, 2, 1, 20, 'KG', 'EUR', 0.5, '2025-02-03'),
    ('R1', 'R1', {S3}, 1, 3, 1, 5, 'AD', 'EUR', 0.5, '2025-02-03'),
    ('R1', 'R1', {S3}, 1, 4, 1, 100, 'AD', 'EUR', 0.5, '2025-02-03'),
    ('R1', 'R1', {S4}, 1, 5, 1, 1, 'AD', 'TRY', NULL, '2025-02-03'),
    ('R2', 'R2', {S1}, 1, 1, 10, 1, 'AD', 'TRY', NULL, '2025-02-01'),
    ('R2', 'R2', {S2}, 1, 1, 0.4, 1, 'AD', 'USD', NULL, '2025-02-01'),
    ('R3', 'R3', {S1}, 1, 1, 10, 1, 'AD', 'TRY', NULL, '2025-02-01'),
    ('R3', 'R3', {S2}, 1, 1, 0.4, 1, 'AD', 'USD', 300, '2025-02-01'),
    ('R9', 'R9', {S2}, 1, 5, 1, 1, 'AD', 'USD', 30, '2025-02-01'),
    ('R9', 'R9', {S3}, 1, 5, 1, 1, 'AD', 'USD', 30, '2025-02-01'),
    ('R5', 'R5', {S1}, 2, 1, 10, 1, 'AD', 'TRY', NULL, '2025-02-01'),
    ('R5', 'R5', {S2}, 2, 1, 9, 1, 'AD', 'TRY', NULL, '2025-02-01'),
    ('R6', 'R6', {S2}, 1, 1, 0.3, 10, 'AD', 'USD', 30, '2025-02-01'),
    ('R6', 'R6', {S3}, 1, 1, 0.28, 10, 'AD', 'USD', 32, '2025-02-01');
"""
URL = "/api/orders/{}/teklif-karsilastirma"


@pytest.fixture
def ac(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.executescript(SEED)
    c.commit()
    c.close()
    return admin_client


def _sutun(d, tid):
    return next(c for c in d["sutunlar"] if c["tedarikci_id"] == tid)


def test_matris_elle_hesapla_ayni(ac):
    r = ac.get(URL.format(1))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["kalem_sayisi"] == 4 and d["karsilastirilabilir"] == 3 and d["neden"] is None
    assert d["tum_yerel"] is False and d["eslesmeyen_teklif"] == 1          # S4'ün ürün5 teklifi kalemsiz
    s1, s2, s3 = _sutun(d, S1), _sutun(d, S2), _sutun(d, S3)
    # sütun özetleri
    assert (s1["secilen"], s1["kur_durumu"], s1["toplam"], s1["toplam_tl"]) == (True, "gecerli", 700, 700)
    assert (s1["teklif_verilen_kalem"], s1["eksik_kalem"], s1["en_dusuk_kalem"]) == (3, 1, 1)
    assert (s2["kur_durumu"], s2["kur"], s2["toplam"], s2["toplam_tl"]) == ("gecerli", 30, 106, 3180)
    assert (s2["teklif_verilen_kalem"], s2["en_dusuk_kalem"]) == (3, 3)
    assert (s2["secilene_gore"], s2["secilene_gore_kalem"]) == (-20, 2)
    assert s1["secilene_gore"] is None
    # kur sorunlu: TL yok, sıralamaya/en düşüğe/seçilene göreye girmez, toplam kendi para biriminde
    assert (s3["kur_durumu"], s3["toplam"], s3["toplam_tl"], s3["secilene_gore"]) == ("supheli", 135, None, None)
    assert s3["en_dusuk_kalem"] == 0 and s3["sorunlu_kur"] == 0.5
    # sıra: seçilene göre en düşük → seçilen → diğerleri → kur sorunlu
    assert [c["tedarikci_id"] for c in d["sutunlar"]] == [S2, S1, S3]
    assert [c["en_dusuk_sutun"] for c in d["sutunlar"]] == [True, False, False]
    # hücreler
    sat = {s["kalem_id"]: s for s in d["satirlar"]}
    h = sat[1]["hucreler"][s2["anahtar"]]
    assert (h["birim_fiyat"], h["kur"], h["tl_birim"], h["tutar"], h["tl_tutar"], h["adet"]) == (0.3, 30, 9, 3, 90, 2)
    assert sat[1]["hucreler"][s3["anahtar"]]["tl_birim"] is None
    assert sat[1]["hucreler"][s3["anahtar"]]["tutar"] == 10
    assert sat[4]["hucreler"][s2["anahtar"]]["teklif_miktari"] == 1000
    assert sat[4]["hucreler"][s2["anahtar"]]["miktar_farkli"] is True
    assert sat[1]["hucreler"][s2["anahtar"]]["miktar_farkli"] is False
    assert [sat[i]["en_dusuk"] for i in (1, 2, 3, 4)] == [[s2["anahtar"]], [s2["anahtar"]], [s1["anahtar"]],
                                                          [s2["anahtar"]]]
    assert s1["anahtar"] not in sat[4]["hucreler"]
    assert sat[1]["istenen_termin"] == "2025-03-20" and sat[2]["istenen_termin"] is None
    # termin / vade verisi yok → None (0 değil)
    assert h["termin"] is None and s1["termine_uyan"] is None and s1["odeme_vadesi"] is None
    # analiz: seçilenle fark en büyük kalemler
    an = d["analiz"]["en_buyuk_fark"]
    assert [(x["kalem_id"], x["fark_tl"], x["en_dusuk_tl"], x["secilen_tl"]) for x in an] == [(1, 10, 9, 10),
                                                                                         (2, 10, 4.5, 5)]


def test_kur_yok_sutunu_hesaba_girmez(ac):
    d = ac.get(URL.format(2)).json()
    s2 = _sutun(d, S2)
    assert (s2["kur_durumu"], s2["toplam_tl"], s2["secilene_gore"], s2["en_dusuk_kalem"]) == ("yok", None, None, 0)
    assert s2["toplam"] == 0.4
    assert [c["tedarikci_id"] for c in d["sutunlar"]] == [S1, S2]
    assert d["satirlar"][0]["en_dusuk"] == [_sutun(d, S1)["anahtar"]]


def test_medyandan_sapan_kur_supheli(ac):
    """K1 (Tur 91-D): medyan = aynı firma + USD sipariş kurları (UYD-6: 30; yoksa teklif kurları 30,…,32,300 → 30);
    300 > 5×30 → şüpheli (30-A medyan kuralı). Tur 91-D S1: UYD-6 siparişi ±7 gün dışında (2025-04-06) — içinde olsaydı
    sipariş günü kuru şüpheli teklif kurunun yerine geçer, sütun geçerli olurdu (fikstür bu yüzden 03-06'dan taşındı)."""
    d = ac.get(URL.format(3)).json()
    s2 = _sutun(d, S2)
    assert (s2["kur_durumu"], s2["toplam_tl"], s2["medyan_kur"]) == ("supheli", None, 30)


def test_teklif_kuru_siparis_kurundan_farkli(ac):
    d = ac.get(URL.format(6)).json()
    s2, s3 = _sutun(d, S2), _sutun(d, S3)
    assert s2["secilen"] and s2["siparis_kuru"] == 30 and s2["kur_farkli"] is False
    # Kur sütunu teklifin KENDİ kuru (32, bilgi); kıyas kuru Tur 91-D S1 ile sipariş günü kuru 30 → kur_farkli
    assert s3["kur"] == 32 and s3["kiyas_kur"] == 30 and s3["siparis_kuru"] == 30 and s3["kur_farkli"] is True
    # 0,28 × 30 = 8,40 TL < 0,30 × 30 = 9 TL → (8,40 − 9) × 10 = −6,00 (eskiden teklif kuru 32 ile −0,40)
    assert s3["secilene_gore"] == -6.0 and d["sutunlar"][0]["tedarikci_id"] == S3


def test_tek_tedarikci_ve_teklifsiz_karsilastirilamaz(ac, db_path):
    c = sqlite3.connect(db_path)
    c.execute("DELETE FROM quotes WHERE rfq_key = 'R2' AND supplier_id = ?", (S2,))
    c.commit()
    c.close()
    d = ac.get(URL.format(2)).json()
    assert d["karsilastirilabilir"] == 1 and d["neden"] == "Kalemlerle eşleşen teklif tek tedarikçiden"
    d = ac.get(URL.format(4)).json()
    assert d["karsilastirilabilir"] == 0 and d["neden"] == "Bu siparişe bağlı teklif yok"
    assert d["sutunlar"] == [] and len(d["satirlar"]) == 1


def test_tum_teklifler_tl(ac, db_path):
    c = sqlite3.connect(db_path)
    c.execute("UPDATE quotes SET currency = 'TRY', exchange_rate = NULL WHERE rfq_key = 'R2'")
    c.commit()
    c.close()
    d = ac.get(URL.format(2)).json()
    assert d["tum_yerel"] is True and all(x["kur"] is None for x in d["sutunlar"])


def test_olmayan_siparis_404(ac):
    assert ac.get(URL.format(999999)).status_code == 404


def test_firma_yetkisi_baska_firmanin_siparisi_404(ac):
    from fastapi.testclient import TestClient
    from app.main import app
    from tests.test_firma_yetki_detektor import _giris, _izleyici_ac
    _izleyici_ac(ac, "izle_u1", [1])
    iz = TestClient(app)
    _giris(iz, "izle_u1", "Gecici-1234", "Izleyici-U1-2026")
    assert iz.get(URL.format(1)).status_code == 200
    r = iz.get(URL.format(5))                     # firma 2'nin siparişi: var olmayanla AYNI yanıt
    assert r.status_code == 404 and r.json() == iz.get(URL.format(999999)).json()
    assert iz.get("/api/export/teklif-karsilastirma/5.xlsx").status_code == 404


def test_excel_aktarimi_ekrandaki_sayilar(ac):
    r = ac.get("/api/export/teklif-karsilastirma/1.xlsx")
    assert r.status_code == 200, r.text
    wb = openpyxl.load_workbook(io.BytesIO(r.content), read_only=True, data_only=True)
    ws = wb.worksheets[0]                         # ilk sayfa veri; Toplam hücresi hesaplanmış değeriyle okunur
    rows = [list(x) for x in ws.iter_rows(values_only=True)]
    bas = rows[0]
    assert bas[:3] == ["No", "Kalem", "Miktar"]
    assert any("Uyd Tedarikci Iki" in (b or "") for b in bas)
    toplam = next(x for x in rows if x[1] == "Toplam · TL karşılığı")
    i = bas.index("Uyd Tedarikci Iki · Tutar · TL")
    assert toplam[i] == 3180
    j = bas.index("Uyd Tedarikci Uc · Tutar · TL")
    assert toplam[j] == "kur şüpheli · 135 EUR"


def test_sifir_fiyatli_teklif_hesaba_girmez(ac, db_path):
    """Denetim 30-B (ORTA): 0 fiyatlı teklif gerçek fiyat gibi 'en düşük' olamaz (diğer teklif kodu q.price>0 sayar)."""
    once = ac.get(URL.format(1)).json()
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO quotes(rfq_no, rfq_key, supplier_id, company_id, product_id, price, quantity, unit, currency,"
              " exchange_rate, quote_date) VALUES('R1','R1',?,1,3,0,5,'AD','USD',30,'2025-02-04')", (S2,))
    c.commit()
    c.close()
    d = ac.get(URL.format(1)).json()
    s2 = _sutun(d, S2)
    assert (s2["secilene_gore"], s2["secilene_gore_kalem"], s2["en_dusuk_kalem"]) == (-20, 2, 3)
    sat = {s["kalem_id"]: s for s in d["satirlar"]}
    assert sat[3]["en_dusuk"] == [_sutun(d, S1)["anahtar"]]
    assert d["analiz"] == once["analiz"]


def test_kur_medyani_siparis_firmasindan_baska_firma_etkilemez(ac, db_path):
    """Denetim 30-B (ORTA): aynı sipariş her kullanıcıda aynı sayı; başka firmanın kurları medyanı kaydırmaz."""
    c = sqlite3.connect(db_path)
    for _ in range(20):
        c.execute("INSERT INTO quotes(rfq_no, rfq_key, supplier_id, company_id, product_id, price, quantity, unit,"
                  " currency, exchange_rate, quote_date) VALUES('RX','RX',?,2,1,1,1,'AD','USD',300,'2025-02-01')", (S2,))
    c.commit()
    c.close()
    s2 = _sutun(ac.get(URL.format(1)).json(), S2)
    assert (s2["kur_durumu"], s2["toplam_tl"]) == ("gecerli", 3180)
