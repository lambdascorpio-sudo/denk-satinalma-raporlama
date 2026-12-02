"""Tur 5 A — içgörü motoru (/api/icgoru/*). Uydurma fixture; gerçek veri YOK.

Firmalar: 1 A · 2 B (GIZLI — izleyici görmez) · 3 C (A'nın kardeşi, izleyici görür) · 4 D (siparişsiz).
Tedarikçiler: 1 X · 2 Y · 3 Z · 4 GIZLI-B-TED (yalnız B) · 5 Q (yalnız teklif) · 6 W (yalnız kursuz döviz).
Ürünler: 1 P1 · 2 P2 · 3 P3 · 4 P4 · 5 P5 · 11 teklif ürünü (kod boş, 'P1' adda).

  Sip  Firma Ted Talep       Onay        Vade     Para/kur  Kalem: ürün miktar fiyat teslim/fatura stok
  PO1  A  X  2025-01-05 2025-01-10 30 GÜN   TRY      I1 P1 10 100 OK/OK 01-20      (talep T1)
  PO2  A  X  2025-02-05 2025-02-10 30 GÜN   TRY      I2 P1 10 110 OK/OK 02-24      (onay kaydı boş)
  PO3  A  Y  2025-03-05 2025-03-10 45 GÜN   TRY      I3 P1 10  90 OK/Hiç 03-15     (faturasız)
  PO4  A  X  2025-03-21 2025-04-10 PEŞİN    TRY      I4 P1 20 120 Hiç/OK —         (talep T4, kart, 2 adım onay)
  PO14 A  X  2025-04-05 2025-04-10 30 GÜN   TRY      I14 P5 1 1000 OK/OK 04-12     (PO4 ile aynı gün → bölünme)
  PO6  C  Z  2025-03-15 2025-03-20 30 GÜN   TRY      I5 P1 10  95 OK/OK 03-30
  PO5  B  GZ 2025-03-20 2025-03-25 30 GÜN   TRY      I6 P1  1  50 OK/OK 03-30      (B — en ucuz, sızmamalı)
  PO7  A  X  2025-05-05 2025-05-10 60 GÜN   TRY      I7 P2  5 200 OK/OK 05-15
  PO8  A  X  2025-06-05 2025-06-10 30 GÜN   USD/30   I8 P2  5   7 OK/OK 06-30
  PO10 A  Y  2025-06-15 2025-06-20 45 GÜN   TRY      I10 P2 5 240 OK/OK 06-25
  PO9  A  X  2025-07-05 2025-07-10 30 GÜN   USD/32   I9 P2 10   8 OK/OK 07-20
  PO11 A  Z  2025-01-27 2025-02-01 60 GÜN   TRY      I11 P3 100 2 OK/OK 02-06
  PO12 A  Z  2025-02-28 2025-03-05 60 GÜN   TRY      I12 P3 100 30 OK/OK 03-10    (15× → şüphe)
  PO13 A  Y  2025-04-10 2025-04-15 45 GÜN   TRY      I13 P4 1 500 OK/OK 04-20     (ilk ve tek alım)
  PO15-19 A Y 2025-05-01..05 45 GÜN TRY    I15-19 P6 10 × 10 · 11 · 12 · 0,5 (10× şüpheli) · 11   (denetim B1)
  PO22 C  Z  2025-05-01 2025-05-06 30 GÜN   TRY      I22 P6 10 9 OK/OK 05-10     (grup ortalaması, şüpheli dışı — Ş1)
  PO20 A  W  2025-07-05 2025-07-10 30 GÜN   USD/1,0  I20 P2 4 7,5 Hiç/Hiç —      (KUR YOK; I9 ile aynı gün — B2/B4)
  PO21 A  W  2025-07-05 2025-07-10 30 GÜN   USD/1,0  I21 P7 1 50 OK/OK 07-10    (kur yok; PO20 ile aynı gün)
Teklifler (A, ürün 11 = P1): T4: X 118 · Q 105 · Y 112 · Z 20 USD (başka para birimi — kıyasa girmez) — T1: X 99 ·
  Y 101. (B, ürün 11): GIZLI-B-TED 40.
Veri tarihi A: 2025-07-10 (PO9). Sistem saati kullanılsaydı yaşlar yüzlerce gün farklı olurdu.
"""
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

A, B, C, D = 1, 2, 3, 4
X, Y, Z, GZ, Q = 1, 2, 3, 4, 5


from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _seed(db_path):
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO companies(id, code, name) VALUES(1,'A1','Firma A'),(2,'B2','GIZLI-B-FIRMA'),(3,'C3','Firma C'),"
      "(4,'D4','Firma D')")
    x("INSERT INTO suppliers(id, name) VALUES(1,'Ted X'),(2,'Ted Y'),(3,'Ted Z'),(4,'GIZLI-B-TED'),(5,'Ted Q'),"
      "(6,'Ted W')")
    x("INSERT INTO products(id, code, name) VALUES(1,'P1','Urun 1'),(2,'P2','Urun 2'),(3,'P3','Urun 3'),"
      "(4,'P4','Urun 4'),(5,'P5','Urun 5'),(6,'P6','Urun 6'),(7,'P7','Urun 7'),(11,'','P1')")
    iki = "1 - ALI / {a} 09:00:00 || 2 - VELI / {b}"
    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, request_date, approval_date, "
          "payment_method, payment_terms, currency, exchange_rate, approval_info, internal_req_no, requestor, source) "
          "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,'SA')")
    for r in [
        (1, 'PO1', A, X, '2025-01-05', '2025-01-10', 'HAVALE / EFT', '30 GÜN', 'TRY', 1.0,
         iki.format(a='10.01.2025', b='10.01.2025 15:00:00'), 'T1', 'ali'),
        (2, 'PO2', A, X, '2025-02-05', '2025-02-10', 'HAVALE / EFT', '30 GÜN', 'TRY', 1.0, '', 'T2', 'ali'),
        (3, 'PO3', A, Y, '2025-03-05', '2025-03-10', 'HAVALE / EFT', '45 GÜN', 'TRY', 1.0,
         '1 - ALI / 10.03.2025 10:00:00', None, 'ali'),
        (4, 'PO4', A, X, '2025-03-21', '2025-04-10', 'KREDİ KARTI', 'PEŞİN', 'TRY', 1.0,
         iki.format(a='10.04.2025', b='12.04.2025 09:00:00'), 'T4', 'ali'),
        (14, 'PO14', A, X, '2025-04-05', '2025-04-10', 'HAVALE / EFT', '30 GÜN', 'TRY', 1.0, '', None, 'ali'),
        (6, 'PO6', C, Z, '2025-03-15', '2025-03-20', 'HAVALE / EFT', '30 GÜN', 'TRY', 1.0,
         '1 - CEM / 20.03.2025 10:00:00', None, 'cem'),
        (5, 'PO5', B, GZ, '2025-03-20', '2025-03-25', 'HAVALE / EFT', '30 GÜN', 'TRY', 1.0, 'GIZLI-B-ONAY', 'B-T',
         'GIZLI-B-TALEPCI'),
        (7, 'PO7', A, X, '2025-05-05', '2025-05-10', 'HAVALE / EFT', '60 GÜN', 'TRY', 1.0, '', None, 'ali'),
        (8, 'PO8', A, X, '2025-06-05', '2025-06-10', 'HAVALE / EFT', '30 GÜN', 'USD', 30.0, '', None, 'ali'),
        (10, 'PO10', A, Y, '2025-06-15', '2025-06-20', 'HAVALE / EFT', '45 GÜN', 'TRY', 1.0, '', None, 'ali'),
        (9, 'PO9', A, X, '2025-07-05', '2025-07-10', 'HAVALE / EFT', '30 GÜN', 'USD', 32.0, '', None, 'ali'),
        (11, 'PO11', A, Z, '2025-01-27', '2025-02-01', 'HAVALE / EFT', '60 GÜN', 'TRY', 1.0, '', None, 'ali'),
        (12, 'PO12', A, Z, '2025-02-28', '2025-03-05', 'HAVALE / EFT', '60 GÜN', 'TRY', 1.0, '', None, 'ali'),
        (13, 'PO13', A, Y, '2025-04-10', '2025-04-15', 'HAVALE / EFT', '45 GÜN', 'TRY', 1.0, '', None, 'ali'),
        (15, 'PO15', A, Y, '2025-04-26', '2025-05-01', 'HAVALE / EFT', '45 GÜN', 'TRY', 1.0, '', None, 'ali'),
        (16, 'PO16', A, Y, '2025-04-27', '2025-05-02', 'HAVALE / EFT', '45 GÜN', 'TRY', 1.0, '', None, 'ali'),
        (17, 'PO17', A, Y, '2025-04-28', '2025-05-03', 'HAVALE / EFT', '45 GÜN', 'TRY', 1.0, '', None, 'ali'),
        (18, 'PO18', A, Y, '2025-04-29', '2025-05-04', 'HAVALE / EFT', '45 GÜN', 'TRY', 1.0, '', None, 'ali'),
        (19, 'PO19', A, Y, '2025-04-30', '2025-05-05', 'HAVALE / EFT', '45 GÜN', 'TRY', 1.0, '', None, 'ali'),
        (22, 'PO22', C, Z, '2025-05-01', '2025-05-06', 'HAVALE / EFT', '30 GÜN', 'TRY', 1.0, '', None, 'cem'),
        (20, 'PO20', A, 6, '2025-07-05', '2025-07-10', 'HAVALE / EFT', '30 GÜN', 'USD', 1.0, '', None, 'ali'),
        (21, 'PO21', A, 6, '2025-07-05', '2025-07-10', 'HAVALE / EFT', '30 GÜN', 'USD', 1.0, '', None, 'ali'),
    ]:
        x(po, r)
    oi = ("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status, "
          "invoice_status, received_qty, stock_entry_date, invoice_date) VALUES(?,?,?,?,?,?,?,?,?,?,?)")
    for (i, o, p, q, f, ds, inv, st) in [
        (1, 1, 1, 10, 100, 'OK', 'OK', '2025-01-20'), (2, 2, 1, 10, 110, 'OK', 'OK', '2025-02-24'),
        (3, 3, 1, 10, 90, 'OK', 'Hiç', '2025-03-15'), (4, 4, 1, 20, 120, 'Hiç', 'OK', None),
        (14, 14, 5, 1, 1000, 'OK', 'OK', '2025-04-12'), (5, 6, 1, 10, 95, 'OK', 'OK', '2025-03-30'),
        (6, 5, 1, 1, 50, 'OK', 'OK', '2025-03-30'), (7, 7, 2, 5, 200, 'OK', 'OK', '2025-05-15'),
        (8, 8, 2, 5, 7, 'OK', 'OK', '2025-06-30'), (10, 10, 2, 5, 240, 'OK', 'OK', '2025-06-25'),
        (9, 9, 2, 10, 8, 'OK', 'OK', '2025-07-20'), (11, 11, 3, 100, 2, 'OK', 'OK', '2025-02-06'),
        (12, 12, 3, 100, 30, 'OK', 'OK', '2025-03-10'), (13, 13, 4, 1, 500, 'OK', 'OK', '2025-04-20'),
        (15, 15, 6, 10, 10, 'OK', 'OK', '2025-05-06'), (16, 16, 6, 10, 11, 'OK', 'OK', '2025-05-07'),
        (17, 17, 6, 10, 12, 'OK', 'OK', '2025-05-08'), (18, 18, 6, 10, 0.5, 'OK', 'OK', '2025-05-09'),
        (19, 19, 6, 10, 11, 'OK', 'OK', '2025-05-10'), (22, 22, 6, 10, 9, 'OK', 'OK', '2025-05-10'),
        (20, 20, 2, 4, 7.5, 'Hiç', 'Hiç', None), (21, 21, 7, 1, 50, 'OK', 'OK', '2025-07-10')]:
        fatura = None if inv == 'Hiç' else (st or '2025-04-15')
        x(oi, (i, o, p, q, f, q * f, ds, inv, q if ds == 'OK' else 0, st, fatura))
    qq = ("INSERT INTO quotes(id, company_id, internal_req_no, product_id, supplier_id, price, currency, quote_date) "
          "VALUES(?,?,?,?,?,?,?,?)")
    for r in [(1, A, 'T4', 11, X, 118, 'TRY', '2025-04-01'), (2, A, 'T4', 11, Q, 105, 'TRY', '2025-04-02'),
              (3, A, 'T4', 11, Y, 112, 'TRY', '2025-04-03'), (4, A, 'T1', 11, X, 99, 'TRY', '2025-01-05'),
              (5, A, 'T1', 11, Y, 101, 'TRY', '2025-01-06'), (6, B, 'B-T', 11, GZ, 40, 'TRY', '2025-03-20'),
              (7, A, 'T4', 11, Z, 20, 'USD', '2025-04-04')]:
        x(qq, r)
    c.commit()
    c.close()


def _birimli(db_path):
    """Tur 42 (madde 4) TEK birim kuralı: birimi bilinmeyen kalem teklifle kıyaslanmaz. Teklif içgörüsü testleri
    tohumun kalem ve tekliflerini aynı birimde (AD) kurar; tohum birimsiz kalır (birim_ppv "kilitli" testi)."""
    from app.services.analytics import icgoru as I
    k = sqlite3.connect(db_path)
    k.execute("UPDATE order_items SET unit = 'AD'")
    k.execute("UPDATE quotes SET unit = 'AD'")
    k.commit()
    k.close()
    I.onbellek_temizle()


def _izleyici(admin, ad, firmalar):
    r = admin.post("/api/auth/users", json={"username": ad, "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200, r.text
    uid = next(u["id"] for u in admin.get("/api/auth/users").json() if u["username"] == ad)
    _firma_ver(admin, uid, firmalar, tum=False)
    from app.main import app
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"username": ad, "password": "Gecici-1234"}).status_code == 200
    assert c.post("/api/auth/change-password",
                  json={"old_password": "Gecici-1234", "new_password": "Izleyici-2026-Q"}).status_code == 200
    return c


@pytest.fixture
def ortam(admin_client, db_path):
    _seed(db_path)
    return admin_client, _izleyici(admin_client, "iz_ac", [A, C])


ALANLAR = {"key", "tone", "sentence", "value", "unit", "impact_try", "impact_label", "ratio", "basis", "coverage",
           "status", "reason", "column", "action"}


def _al(client, yol):
    r = client.get(f"/api/icgoru/{yol}")
    assert r.status_code == 200, r.text
    d = r.json()
    for it in d["items"]:
        assert ALANLAR <= set(it), it
        assert it["tone"] in ("iyi", "kotu", "dikkat", "notr", "bilgi")
        assert it["status"] in ("hesaplandi", "hesaplanamaz", "kilitli")
        assert isinstance(it["sentence"], str) and it["sentence"]
        assert "text" in it["basis"] and "records" in it["basis"]
        if it["status"] == "hesaplanamaz":
            assert it["reason"] and it["impact_try"] is None
        if it["status"] == "kilitli":
            assert it["column"] and it["impact_try"] is None
        if it["impact_try"] is not None:
            assert it["impact_try"] >= 0
        if it["status"] == "hesaplandi":       # E1 düzeltme (KAPI): hesaplanan satır sayısız dönmez ("veri yok" değil)
            assert it["value"] is not None or it["impact_try"] is not None, it
    _sira_dogru(d["items"])
    return d


def _bul(d, key):
    return next(it for it in d["items"] if it["key"] == key)


def _sira_dogru(items):
    """X3 (mesaj7 kilitli): hesaplanan → hesaplanamaz → kilitli; hesaplananda olumlu en sonda; olumsuz/bilgi içinde
    TRY etkisi büyükten küçüğe, TRY etkisi olmayanlar (oran/gün) sonra."""
    d = {"hesaplandi": 0, "hesaplanamaz": 1, "kilitli": 2}
    anahtar = [(d[i["status"]], i["tone"] == "iyi", i["impact_try"] is None, -(i["impact_try"] or 0)) for i in items]
    assert anahtar == sorted(anahtar), [(i["key"], i["status"], i["tone"], i["impact_try"]) for i in items]


# ── Kalem ──────────────────────────────────────────────────────────────────────────────────────────

def test_kalem_dolu_izleyici_kapsaminda(ortam, db_path):
    _, iz = ortam
    _birimli(db_path)
    d = _al(iz, "kalem/4")
    k = _bul(d, "onceki_alim")
    assert k["status"] == "hesaplandi" and k["tone"] == "kotu"
    assert k["basis"]["onceki_kalem_id"] == 3 and round(k["value"], 2) == 33.33 and k["impact_try"] == 600.0
    assert "90,00 → 120,00 TL" in k["sentence"] and "%33,3 pahalı" in k["sentence"]
    s = _bul(d, "son_ort")
    assert s["status"] == "hesaplandi" and s["impact_try"] == 400.0 and round(s["value"], 2) == 20.0
    assert s["impact_label"] == "fazla ödeme (son 3 ort.)"                       # Ş4: etiket yönü taşır
    e = _bul(d, "en_ucuz_tedarikci")        # izleyici B'nin 50 TL'lik tedarikçisini GÖRMEZ → Ted Y 90
    assert e["basis"]["tedarikci_id"] == Y and e["basis"]["en_ucuz_fiyat"] == 90 and e["impact_try"] == 600.0
    assert e["tone"] == "dikkat" and e["impact_label"] == "fırsat"      # fırsat = dikkat; pahalı = kötü; ucuz = iyi
    assert "%33,3 pahalı" in e["sentence"]
    g = _bul(d, "grup_firmasi")             # görünen kardeş firma C (95), B (50) değil
    assert g["basis"]["firma_id"] == C and g["basis"]["firma_fiyat"] == 95 and g["impact_try"] == 500.0
    t = _bul(d, "teklif")
    assert t["status"] == "hesaplandi" and t["basis"]["secilen_sira"] == 3 and t["basis"]["en_ucuz_fiyat"] == 105
    assert t["impact_try"] == 300.0 and "3. sıra" in t["sentence"]
    tf = _bul(d, "teslim_fatura")
    assert tf["tone"] == "kotu" and "fatura var" in tf["sentence"] and tf["impact_try"] == 2400.0
    assert _bul(d, "teslim_suresi")["status"] == "hesaplanamaz"
    # T13D: kilitli kartlar hesaplı analizin anahtarıyla, "şu sütunu yükle" etiketi katalogdan
    assert _bul(d, "kalem_gecikme")["column"] == "Söz verilen / istenen teslim tarihi"
    assert _bul(d, "uclu_eslesme_tutar")["status"] == "kilitli"
    assert _bul(d, "anomali")["tone"] == "iyi"
    assert d["basis"]["karsilastirma_kurali"] == "aynı dönem, aynı ürün kodu, aynı para birimi"
    assert d["basis"]["reference_date"] == "2025-07-10"
    assert d["items"][0]["impact_try"] == max(i["impact_try"] or 0 for i in d["items"] if i["tone"] != "iyi")


def test_ton_sozlugu_ucuz_iyi(ortam):
    _, iz = ortam
    k = _bul(_al(iz, "kalem/3"), "onceki_alim")          # 110 → 90: ucuz
    assert k["tone"] == "iyi" and "%18,2 ucuz" in k["sentence"] and k["impact_label"] == "düşük ödeme"
    f = _bul(_al(iz, "firma/1"), "teklifsiz_pay")
    assert f["tone"] in ("kotu", "iyi", "notr")           # teklifsiz grubun üstündeyse uyum → kötü


def test_kalem_yonetici_b_verisini_gorur(ortam):
    """Karşı-kanıt: aynı kalemde yönetici B'nin daha ucuz tedarikçisini/firmasını görür — izleyici testindeki
    fark gerçekten yetki süzgecinden gelir."""
    admin, _ = ortam
    d = _al(admin, "kalem/4")
    e = _bul(d, "en_ucuz_tedarikci")
    assert e["basis"]["tedarikci_id"] == GZ and e["impact_try"] == 1400.0
    g = _bul(d, "grup_firmasi")
    assert g["basis"]["firma_id"] == B and "GIZLI-B-FIRMA" in g["sentence"]


def test_kalem_para_birimi_karismaz(ortam):
    """I9 (USD 8) önceki alımı I8 (USD 7) — arada TL 240'lık alım (I10) var ama para birimi farklı, kıyasa girmez."""
    _, iz = ortam
    k = _bul(_al(iz, "kalem/9"), "onceki_alim")
    assert k["status"] == "hesaplandi" and k["basis"]["onceki_kalem_id"] == 8
    assert round(k["value"], 2) == 14.29 and k["impact_try"] == 320.0          # 1 USD × 10 × 32
    assert "USD" in k["sentence"]


def test_kalem_on_kat_birim_suphesi(ortam):
    _, iz = ortam
    k = _bul(_al(iz, "kalem/12"), "onceki_alim")
    assert k["status"] == "hesaplanamaz" and "şüphe" in k["reason"] and k["impact_try"] is None
    f = _bul(_al(iz, "siparis/12"), "fiyat_etkisi")                    # B3: neden "önceki alım yok" DEĞİL
    assert f["status"] == "hesaplanamaz" and "şüphe" in f["reason"] and "önceki alımı olan" in f["reason"]
    assert f["basis"]["text"].startswith("1/1 kalemde önceki alım var") and f["basis"]["records"] == 1
    u = _bul(_al(iz, "urun/3"), "fiyat_egilimi")
    assert u["status"] == "hesaplanamaz" and "şüphe" in u["reason"]


def test_kalem_hesaplanamaz_ilk_alim_tek_tedarikci_teklifsiz(ortam):
    _, iz = ortam
    d = _al(iz, "kalem/13")
    o = _bul(d, "onceki_alim")
    assert o["status"] == "hesaplanamaz" and "ilk alım" in o["reason"]
    assert o["coverage"]["total"] == 21 and 0 < o["coverage"]["pct"] < 100     # izleyici kapsamı: 21 kalem
    assert _bul(d, "en_ucuz_tedarikci")["status"] == "hesaplanamaz"
    assert _bul(d, "teklif")["status"] == "hesaplanamaz"
    assert _bul(d, "son_ort")["status"] == "hesaplanamaz"


def test_kalem_teslim_suresi_tedarikci_medyanina_gore(ortam):
    _, iz = ortam
    t = _bul(_al(iz, "kalem/8"), "teslim_suresi")
    assert t["status"] == "hesaplandi" and t["basis"]["teslim_gun"] == 20 and t["basis"]["medyan_gun"] == 10
    assert t["tone"] == "kotu" and t["value"] == 10


def test_kalem_faturasiz_yasi_veri_tarihine_gore(ortam):
    _, iz = ortam
    t = _bul(_al(iz, "kalem/3"), "teslim_fatura")
    assert "faturası gelmemiş" in t["sentence"] and t["value"] == 117      # 2025-03-15 → 2025-07-10
    assert t["tone"] == "kotu" and t["impact_try"] == 900.0


# ── Sipariş ────────────────────────────────────────────────────────────────────────────────────────

def test_siparis_icgoruleri(ortam, db_path):
    _, iz = ortam
    _birimli(db_path)
    d = _al(iz, "siparis/4")
    b = _bul(d, "bolunme")
    assert b["tone"] == "dikkat" and b["basis"]["siparisler"] == [14] and b["impact_try"] == 3400.0
    v = _bul(d, "vade")
    assert v["tone"] == "dikkat" and v["value"] == -30 and v["sentence"].startswith("Peşin ödeme")
    t = _bul(d, "talep_onay")
    assert t["basis"]["sure_gun"] == 20 and t["tone"] == "dikkat"
    a = _bul(d, "acik_kalem")                 # yaş VERİ tarihine (2025-07-10) göre: 2025-04-10 → 91 gün
    assert a["value"] == 91 and a["basis"]["esik_ustu"] == 1 and a["impact_try"] == 2400.0 and a["tone"] == "kotu"
    assert _bul(d, "teklif")["impact_try"] == 300.0
    assert _bul(d, "fiyat_etkisi")["impact_try"] == 600.0
    o = _bul(d, "onay_zinciri")
    assert o["value"] == 2.0 and [s["onaylayan"] for s in o["basis"]["adimlar"]] == ["ALI", "VELI"]
    assert _bul(d, "sozlesme_fiyati")["column"] == "sözleşme / çerçeve anlaşma no"
    teklifsiz = _bul(_al(iz, "siparis/14"), "teklif")
    assert teklifsiz["tone"] == "kotu" and teklifsiz["impact_try"] == 1000.0 and teklifsiz["impact_label"] == "teklifsiz"
    bos = _bul(_al(iz, "siparis/2"), "onay_zinciri")
    assert "Onay kaydı boş" in bos["sentence"] and bos["impact_try"] == 1100.0
    sifir = _bul(_al(iz, "siparis/1"), "acik_kalem")
    assert sifir["tone"] == "iyi" and sifir["value"] == 0 and "gerçek sıfır" in sifir["basis"]["text"]


# ── Ürün ───────────────────────────────────────────────────────────────────────────────────────────

def test_urun_icgoruleri_ve_yetki(ortam):
    admin, iz = ortam
    d = _al(iz, "urun/1")
    e = _bul(d, "fiyat_egilimi")                 # 100 (01-10) → 120 (04-10), 90 gün
    assert round(e["value"], 2) == 20.0 and e["basis"]["ara_gun"] == 90
    assert e["basis"]["yillik_cevrilmis_pct"] is not None and "Yıllığa çevrilmiş" in e["sentence"]
    t = _bul(d, "en_ucuz_tedarikci")
    assert t["impact_try"] == 950.0 and {r["tedarikci_id"] for r in t["basis"]["tablo"]} == {X, Y, Z}
    f = _bul(d, "firma_fiyat")
    assert {r["firma_id"] for r in f["basis"]["tablo"]} == {A, C}
    b = _bul(d, "teklif_bandi")
    assert b["basis"]["en_dusuk"] == 99 and b["basis"]["en_yuksek"] == 118 and b["basis"]["records"] == 5
    assert _bul(d, "birim_ppv")["status"] == "kilitli"
    assert "GIZLI" not in json.dumps(d, ensure_ascii=False)
    ad = _al(admin, "urun/1")
    assert GZ in {r["tedarikci_id"] for r in _bul(ad, "en_ucuz_tedarikci")["basis"]["tablo"]}
    assert _bul(ad, "teklif_bandi")["basis"]["en_dusuk"] == 40


def test_tek_kaynak_esigi_ayardan(ortam):
    admin, iz = ortam
    t = _bul(_al(iz, "urun/3"), "tek_kaynak")
    assert t["tone"] == "iyi" and "eşik (Ayarlar): 50.000 TL" in t["basis"]["text"] and "12 ay" not in t["basis"]["text"]
    assert admin.put("/api/settings/analiz_tek_kaynak_esik_tl", json={"value": 1000}).status_code == 200
    t = _bul(_al(iz, "urun/3"), "tek_kaynak")
    assert t["tone"] == "dikkat" and t["impact_try"] == 3200.0 and "1.000 TL" in t["basis"]["text"]


# ── Tedarikçi ──────────────────────────────────────────────────────────────────────────────────────

def test_tedarikci_icgoruleri(ortam):
    _, iz = ortam
    d = _al(iz, "tedarikci/1")
    assert _bul(d, "fiyat_artis_hizi")["basis"]["records"] == 2
    t = _bul(d, "teslim_dagilimi")
    assert t["value"] == 10 and sum(k["kalem"] for k in t["basis"]["dagilim"]) == 6
    k = _bul(d, "teklif_kazanim")
    assert k["value"] == 100.0 and k["basis"]["records"] == 2
    assert _bul(d, "vade_firma_farki")["status"] == "hesaplanamaz"
    assert _bul(d, "doviz_payi")["value"] > 0
    assert _bul(d, "acik_teslim")["impact_try"] == 2400.0
    fz = _bul(d, "faturasiz")
    assert fz["tone"] == "iyi" and fz["value"] == 0
    assert _bul(d, "cari_bakiye")["column"] == "cari dökümü (borç/alacak)"
    z = _bul(_al(iz, "tedarikci/3"), "vade_firma_farki")      # Z: A'ya 60, C'ye 30 gün
    assert z["status"] == "hesaplandi" and z["value"] == 30 and z["basis"]["tablo"][0]["firma_id"] == C
    assert z["impact_try"] == round(1040 / 182 * 30, 2)
    q = _al(iz, "tedarikci/5")
    assert _bul(q, "harcama")["status"] == "hesaplanamaz" and _bul(q, "teklif_kazanim")["value"] == 0


# ── Firma ──────────────────────────────────────────────────────────────────────────────────────────

def test_firma_icgoruleri(ortam):
    admin, iz = ortam
    d = _al(iz, "firma/1")
    assert _bul(d, "ortak_tedarikci")["value"] == 1                 # Z, C'ye de satıyor
    g = _bul(d, "grup_pahali")
    assert g["tone"] == "dikkat" and g["value"] == 2 and g["impact_try"] > 0 and g["basis"]["dislanan"] == 1
    k = _bul(d, "kart_pay")
    assert k["impact_try"] == 2400.0 and k["impact_label"] == "kredi kartı"
    assert _bul(d, "acik_kalem")["value"] == 91
    assert "GIZLI" not in json.dumps(d, ensure_ascii=False)
    bos = _al(admin, "firma/4")
    assert bos["items"] and all(i["status"] == "hesaplanamaz" for i in bos["items"])
    assert all("%0 yazılmaz" in i["reason"] for i in bos["items"])


# ── Firma yetkisi ──────────────────────────────────────────────────────────────────────────────────

def test_yetkisiz_kayit_404_ve_sizinti_yok(ortam):
    admin, iz = ortam
    for yol in ("kalem/6", "siparis/5", "tedarikci/4", "firma/2", "kalem/999", "siparis/999", "urun/999",
                "tedarikci/999", "firma/999"):
        r = iz.get(f"/api/icgoru/{yol}")
        assert r.status_code == 404 and r.json() == {"detail": "Kayıt bulunamadı"}, yol
    for yol in ("kalem/6", "siparis/5", "tedarikci/4", "firma/2"):
        assert admin.get(f"/api/icgoru/{yol}").status_code == 200
    for yol in ("kalem/4", "kalem/1", "siparis/4", "urun/1", "urun/11", "tedarikci/1", "tedarikci/2", "tedarikci/3",
                "firma/1", "firma/3"):
        metin = json.dumps(iz.get(f"/api/icgoru/{yol}").json(), ensure_ascii=False)
        assert "GIZLI" not in metin, yol
    r = iz.get("/api/icgoru/firma/1", params={"company_id": B})
    assert r.status_code == 403


def test_oturumsuz_401(client):
    assert client.get("/api/icgoru/kalem/1").status_code == 401


# ── Eşdeğerlik ve kurallar ─────────────────────────────────────────────────────────────────────────

def test_teklif_eslesmesi_tasarruf_ile_esdeger(ortam, db_path):
    """Kalem teklif içgörüsü tasarruf bulucuyla (tasarruf.py) aynı kalemleri, aynı RAKİP en ucuz teklifi bulur. Tur 81-B:
    rakipsiz kalem bulucuda saving 0 + min_quote None, içgörüde hesaplanamaz; eşdeğerlik kıyası olan kalemlerde aranır."""
    import app.database as database
    from app.services.analytics import icgoru as I
    from app.services.analytics.tasarruf import tasarruf
    database.firma_kapsami_ayarla(None)
    _birimli(db_path)

    def iki_taraf():
        I.onbellek_temizle()
        conn = database.get_db()
        try:
            ts = {k["item_id"]: k for k in tasarruf(conn)["items"] if k["min_quote_price"] is not None}
            ic = {}
            for (iid,) in conn.execute("SELECT id FROM order_items").fetchall():
                t = _bul(I.kalem(conn, iid), "teklif")
                if t["status"] == "hesaplandi":
                    ic[iid] = t
        finally:
            conn.close()
        return ts, ic
    ts, ic = iki_taraf()
    assert set(ts) == set(ic) and ts
    eski = set(ts)
    # Tur 42 (madde 4) TEK birim kuralı: kalem birimi boşsa İKİ taraf da teklifle kıyaslamaz (aynı kural)
    k = sqlite3.connect(db_path)
    k.execute("UPDATE order_items SET unit = NULL WHERE id = ?", (min(eski),))
    k.commit()
    k.close()
    ts, ic = iki_taraf()
    assert set(ts) == set(ic) == eski - {min(eski)}
    for iid, k in ts.items():
        assert ic[iid]["basis"]["rakip_en_ucuz"] == k["min_quote_price"]
        assert ic[iid]["basis"]["rakip_en_ucuz_teklif_id"] == k["min_quote_id"]


def test_sistem_saati_kullanilmaz():
    import inspect
    from app.services.analytics import icgoru as I
    kaynak = inspect.getsource(I)
    for yasak in ("now(", "today(", "'now'", "time.time"):
        assert yasak not in kaynak, yasak


def test_vade_okuma():
    from app.services.analytics.icgoru import vade_gun
    assert [vade_gun(v) for v in ("PEŞİN", "Nakit", "30 GÜN", " 120 GÜN ", "60-90 Gün Vadeli Çek", None, "")] == \
        [0, 0, 30, 120, None, None, None]


# ── Denetim düzeltme turu (DENETIM-A-icgoru.md) ─────────────────────────────────────────────────────

def test_b1_son_ort_supheli_onceki_alimi_disarida_birakir(ortam):
    """Kalem 19 (P6, 11 TL): son önceki alım 0,5 TL (22× → şüphe). onceki_alim 'farka katılmaz' derken son_ort aynı
    kaydı ortalamaya KATMAZ — son 3 = 10, 11, 12 → ortalama 11, sapma 0.
    KAPI Tur 7 kararı 1 (BEKLENTİ DEĞİŞTİ, gerekçe): onceki_alim de 0,5'i referans ALMAZ (10× grup şüphelisi atlanır);
    referans bir önceki temiz alım 12 → 11/12 − 1 = −%8,33 (eski: hesaplanamaz · şüphe)."""
    _, iz = ortam
    d = _al(iz, "kalem/19")
    o = _bul(d, "onceki_alim")
    assert o["status"] == "hesaplandi" and o["basis"]["onceki_fiyat"] == 12
    assert round(o["value"], 2) == round((11 / 12 - 1) * 100, 2)
    s = _bul(d, "son_ort")
    assert s["status"] == "hesaplandi" and s["value"] == 0 and s["basis"]["son3_ort"] == 11
    assert s["basis"]["dislanan"] == 1 and "şüphe" in s["basis"]["text"]
    a = _bul(d, "anomali")                               # medyan şüphelisiz (0,5 medyana girmez)
    assert a["basis"]["medyan"] == 11 and "medyan dışında" in a["basis"]["text"]


def test_s1_grup_ortalamasi_supheli_kaydi_disarida_birakir(ortam):
    """P6: A 10/11/12/0,5/11 (×10), C 9 (×10). 0,5 grup ortalamasına girmez: grup 10,6, A 11 → +%3,77."""
    _, iz = ortam
    f = _bul(_al(iz, "urun/6"), "firma_fiyat")
    assert f["basis"]["dislanan"] == 1 and "10× şüphesiyle ortalama dışında" in f["basis"]["text"]
    assert round(f["value"], 2) == round((11 / 10.6 - 1) * 100, 2)


def test_b4_miktar_agirlikli_ortalama(ortam):
    """P1 izleyici (A+C): A miktar ağırlıklı 108 (basit 105), grup 6.350/60 = 105,83 (basit 103) → +%2,05."""
    _, iz = ortam
    f = _bul(_al(iz, "urun/1"), "firma_fiyat")
    assert f["basis"]["tablo"][-1]["ortalama"] == 108 and round(f["value"], 2) == 2.05
    assert "miktar ağırlıklı ortalama" in f["basis"]["text"]


def test_s2_ortalama_miktar_eksikse_sessiz_dusmez():
    from app.services.analytics.icgoru import _ort
    k = lambda p, q: {"unit_price": p, "quantity": q}
    assert _ort([k(10, 1), k(20, 3)]) == (17.5, "miktar ağırlıklı ortalama")
    assert _ort([k(10, 1), k(20, 3), k(1000, None)]) == (17.5, "miktar ağırlıklı ortalama (1 kalem miktarsız, hariç)")
    assert _ort([k(10, None), k(20, 0)]) == (15.0, "basit ortalama (miktar yok)")


def test_b4_ayni_gun_onceki_alim_sayilmaz_ve_kur_yok_1_sayilmaz(ortam):
    """I20 (USD, kur 1,0 = KUR YOK) ile I9 aynı gün: I20'nin önceki alımı I8 (06-10), I9 değil; TL etkisi null
    (1,0 ile çarpılmaz). I9'un önceki alımı da hâlâ I8."""
    _, iz = ortam
    o = _bul(_al(iz, "kalem/20"), "onceki_alim")
    assert o["basis"]["onceki_kalem_id"] == 8 and round(o["value"], 2) == 7.14
    assert o["impact_try"] is None and "kur yok" in o["basis"]["text"]
    assert _bul(_al(iz, "kalem/9"), "onceki_alim")["basis"]["onceki_kalem_id"] == 8


def test_b2_kur_yok_tutar_sifir_toplanmaz(ortam):
    _, iz = ortam
    d = _al(iz, "siparis/20")                            # tek kalem, kursuz, açık
    a = _bul(d, "acik_kalem")
    assert a["status"] == "hesaplanamaz" and "kur yok 1 kalem" in a["reason"] and a["impact_try"] is None
    b = _bul(d, "bolunme")                               # PO20 + PO21 aynı gün, ikisi de kursuz
    assert b["status"] == "hesaplanamaz" and "kur yok 2 kalem" in b["reason"]
    t = _bul(d, "teklif")
    assert t["impact_try"] is None and "kur yok 1 kalem" in t["sentence"]
    assert _al(iz, "siparis/20")["basis"]["order_total_try"] is None
    w = _al(iz, "tedarikci/6")
    assert _bul(w, "harcama")["status"] == "hesaplanamaz" and _bul(w, "acik_teslim")["status"] == "hesaplanamaz"
    f = _bul(_al(iz, "firma/1"), "acik_kalem")           # karışık: I4 (2.400 TL) + I20 kursuz → 2.400, not düşülür
    assert f["impact_try"] == 2400.0 and f["basis"]["kur_yok"] == 1 and "kur yok 1 kalem" in f["sentence"]
    x = _bul(_al(iz, "firma/1"), "harcama")
    assert "kur yok 2 kalem" in x["sentence"] and x["basis"]["kur_yok"] == 2


def test_onbellek_yetki_kumelerini_karistirmaz(ortam):
    """Önbellek anahtarı izinli firma kümesini içerir: A+C izleyicisinin dizini A-yalnız izleyiciye verilmez."""
    admin, iz_ac = ortam
    iz_a = _izleyici(admin, "iz_a_yalniz", [A])
    for _ in range(2):                                   # ardışık, sıcak önbellek
        g_ac = _bul(_al(iz_ac, "kalem/4"), "grup_firmasi")
        g_a = _bul(_al(iz_a, "kalem/4"), "grup_firmasi")
        g_ad = _bul(_al(admin, "kalem/4"), "grup_firmasi")
        assert g_ac["basis"]["firma_id"] == C
        assert g_a["status"] == "hesaplanamaz" and "Firma C" not in json.dumps(_al(iz_a, "kalem/4"), ensure_ascii=False)
        assert g_ad["basis"]["firma_id"] == B
        assert "GIZLI" not in json.dumps(_al(iz_ac, "kalem/4"), ensure_ascii=False)


def test_onbellek_veri_degisince_gecersiz(ortam, db_path):
    """Başka bir bağlantının commit'i (içe aktarma/geri yükleme/silme gibi) önbelleği geçersiz kılar."""
    _, iz = ortam
    assert _bul(_al(iz, "kalem/4"), "onceki_alim")["basis"]["onceki_fiyat"] == 90
    c = sqlite3.connect(db_path)
    c.execute("UPDATE order_items SET unit_price = 60, amount_excl_tax = 600 WHERE id = 3")
    c.commit()
    c.close()
    o = _bul(_al(iz, "kalem/4"), "onceki_alim")
    assert o["basis"]["onceki_fiyat"] == 60 and o["value"] == 100.0


def test_icgoru_suzgecsiz_istek_birebir_ve_f_kapsamdir(ortam):
    """Tur 5 KAPI sözleşmesi ("içgörü ?f='den etkilenmez") Tur 37-K'da KAPI kararıyla değişti: gerekçesi (önbellek
    anahtarı süzgeç taşımıyordu) kalktı — anahtar artık süzgeci taşır; 37-H sonrası yıl/firma + ?f= zaten süzüyordu,
    yalnız ?f= süzmüyordu (tutarsız). Yeni kural: ?f= de çekmece kapsamıdır; süzgeçsiz istek önbellekten bağımsız AYNI.
    Arayüz çekmeceleri içgörüye ?f= göndermez (yalnız yıl/firma, cekmeceYoneticisi.kapsamParametresi)."""
    from app.services.analytics.icgoru import onbellek_temizle
    admin, _ = ortam
    for yol in ("urun/1", "tedarikci/1", "firma/1"):
        onbellek_temizle()
        b = admin.get(f"/api/icgoru/{yol}")
        b2 = admin.get(f"/api/icgoru/{yol}")
        assert b.status_code == b2.status_code == 200, (yol, b.text)
        assert b.json()["items"] == b2.json()["items"], yol
        a = admin.get(f"/api/icgoru/{yol}", params={"f": "tedarikci:2"})
        assert a.status_code == 200, (yol, a.text)
        assert admin.get(f"/api/icgoru/{yol}").json()["items"] == b.json()["items"], yol   # süzgeçli istek önbelleği zehirlemez


# ── E1 düzeltme turu: hesaplanmış ama sayısız satır kalmaz (ton/eşik/sıra değişmez) ─────────────────

def test_sayisiz_bolunme_iyi_gercek_sifir(ortam):
    _, iz = ortam
    b = _bul(_al(iz, "siparis/1"), "bolunme")                # PO1: aynı gün A + X'e başka sipariş yok
    assert b["tone"] == "iyi" and b["status"] == "hesaplandi" and b["impact_try"] is None
    assert b["value"] == 0 and b["unit"] == "aynı gün başka sipariş" and "gerçek sıfır" in b["basis"]["text"]


def test_sayisiz_teslim_fatura_tutarli_gercek_sifir(ortam):
    _, iz = ortam
    t = _bul(_al(iz, "kalem/1"), "teslim_fatura")            # I1: OK / OK
    assert t["tone"] == "iyi" and t["value"] == 0 and t["unit"] == "tutarsızlık"
    assert "gerçek sıfır" in t["basis"]["text"] and t["basis"]["records"] == 1


def test_sayisiz_teslim_fatura_fazla_teslim_miktari(ortam, db_path):
    _, iz = ortam
    c = sqlite3.connect(db_path)
    c.execute("UPDATE order_items SET received_qty=12 WHERE id=1")   # I1: sipariş 10, alınan 12, durum 'OK'
    c.commit()
    c.close()
    t = _bul(_al(iz, "kalem/1"), "teslim_fatura")
    assert t["tone"] == "bilgi" and "siparişten fazla" in t["sentence"]
    assert t["value"] == 2 and t["unit"] == "fazla alınan miktar" and t["impact_try"] is None


def test_sayisiz_firma_fiyat_yakin_gercek_sifir(ortam, db_path):
    _, iz = ortam
    c = sqlite3.connect(db_path)
    # P4: A 1 × 500 (I13) + C 10 × 500 (I22 P4'e taşınır) → iki firma aynı fiyat, ortalamanın üstünde firma yok
    c.execute("UPDATE order_items SET product_id=4, unit_price=500, amount_excl_tax=5000 WHERE id=22")
    c.commit()
    c.close()
    f = _bul(_al(iz, "urun/4"), "firma_fiyat")
    assert f["tone"] == "iyi" and f["status"] == "hesaplandi" and f["impact_try"] is None
    assert f["value"] == 0 and f["unit"] == "firma ortalamanın üstünde" and "gerçek sıfır" in f["basis"]["text"]
    assert {r["firma_id"] for r in f["basis"]["tablo"]} == {A, C}


def test_sayisiz_onay_kaydi_bos_kur_yok(ortam):
    _, iz = ortam
    o = _bul(_al(iz, "siparis/20"), "onay_zinciri")        # onay alanı boş + kursuz döviz → TL etkisi yok
    assert o["tone"] == "dikkat" and o["impact_try"] is None and "kur yok 1 kalem" in o["basis"]["text"]
    assert o["value"] == 0 and o["unit"] == "kayıtlı onay adımı"


# ── 10× şüphe kuralı: az örnekli grupta "belirsiz" (KAPI şüphe kuralı kararı) ─────────────────────────────────────
# İki değerin medyanı ortalamadır: 5 ile 500'de medyan 252,5 → 500 "temiz", 5 "şüpheli" çıkıyordu (ters). Kural:
# ≥3 değer → medyana göre 10× (eski kural); <3 değer ve en yüksek/en düşük 10×'u aşar → HEPSİ belirsiz; ≤10× → şüphe yok
# (G4 KAPI: eşik tek, "10× AŞAN" — tam 10× her yerde temiz; eskiden <3 değerde ≥10 idi).

def test_suphe_siniflari_tek_kaynak_kurali():
    from app.services.analytics.icgoru import suphe_siniflari as S
    assert S([5, 500]) == ["belirsiz", "belirsiz"]                  # hangisi yanlış bilinemez — tek taraf temiz sayılmaz
    assert S([4_090_290_909, 250]) == ["belirsiz", "belirsiz"]
    assert S([10, 100]) == ["temiz", "temiz"]                       # tam 10× temiz (G4 KAPI: tek eşik >10)
    assert S([10, 100.5]) == ["belirsiz", "belirsiz"]               # 10×'u aşan iki değer
    assert S([10, 99]) == ["temiz", "temiz"]                        # <10× iki değer: şüphe yok
    assert S([10, 12, 1000]) == ["temiz", "temiz", "supheli"]       # ≥3 değer: medyan kuralı aynen
    assert S([2, 30, 31]) == ["supheli", "temiz", "temiz"]
    assert S([7]) == ["temiz"] and S([]) == []
    assert S([0, 5]) == ["supheli", "temiz"]                        # boş/≤0 değer her zaman şüpheli (_supheli ile aynı)


def test_rapor_motoru_ayni_yardimciyi_kullanir(monkeypatch, ortam, db_path):
    """Tek yardımcı: teklif tutarı şüphesi icgoru.suphe_siniflari'nı çağırır (kopya kural yok) — yardımcı değişince
    teklif sınıflaması da değişir."""
    from app.services import rapor_motoru as R
    from app.services.analytics import icgoru as I
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    try:
        sup, bel = R.teklif_supheli(c)
        assert (sup, bel) == ([], [])                               # quotes'un quantity'si yok → tutar yok, sınanmaz
        c.execute("UPDATE quotes SET quantity = 1")
        monkeypatch.setattr(I, "suphe_siniflari", lambda xs: ["belirsiz"] * len(xs))
        sup, bel = R.teklif_supheli(c)
        assert sup == [] and bel == [1, 2, 3, 4, 5, 6, 7]
    finally:
        c.close()


def _p3_iki_firma_iki_tedarikci(db_path, fiyat=30):
    """P3: I11 A/Z 100 × 2 · I12 → C/Y 100 × fiyat (iki kayıt, iki firma, iki tedarikçi)."""
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET company_id = ?, supplier_id = ? WHERE id = 12", (C, Y))
    c.execute("UPDATE order_items SET unit_price = ?, amount_excl_tax = ? WHERE id = 12", (fiyat, fiyat * 100))
    c.commit()
    c.close()


def test_iki_degerli_10x_grup_ikisi_de_belirsiz(ortam, db_path):
    """P3 iki alım 2 ve 30 TL (15×): eski kural medyan 16'ya göre İKİSİNİ de geçerli sayıp tedarikçi/firma farkı
    hesaplıyordu. Yeni: ikisi de belirsiz → hesaplanamaz + dayanakta "10× belirsiz (az örnek)" sayacı."""
    _, iz = ortam
    _p3_iki_firma_iki_tedarikci(db_path)
    d = _al(iz, "urun/3")
    t = _bul(d, "en_ucuz_tedarikci")
    assert t["status"] == "hesaplanamaz" and "10× belirsiz (az örnek)" in t["reason"] and t["impact_try"] is None
    assert t["basis"]["text"] == "10× belirsiz (az örnek) 2 tedarikçi"
    f = _bul(d, "firma_fiyat")
    assert f["status"] == "hesaplanamaz" and "10× belirsiz (az örnek)" in f["reason"]
    assert f["basis"]["text"] == "10× belirsiz (az örnek) 2 kayıt"
    g = _bul(_al(iz, "firma/1"), "grup_pahali")                     # grup ortalamasına girmez, ayrı sayılır
    assert "10× belirsiz (az örnek) 2 kayıt" in g["basis"]["text"] and g["basis"]["belirsiz"] == 2


def test_iki_degerli_10x_alti_grup_supheli_degil(ortam, db_path):
    """P3 iki alım 2 ve 15 TL (7,5×): şüphe yok — tedarikçi ve firma farkı hesaplanır, belirsiz sayacı yok."""
    _, iz = ortam
    _p3_iki_firma_iki_tedarikci(db_path, fiyat=15)
    d = _al(iz, "urun/3")
    t = _bul(d, "en_ucuz_tedarikci")
    assert t["status"] == "hesaplandi" and t["value"] == 2 and "belirsiz" not in t["basis"]["text"]
    f = _bul(d, "firma_fiyat")
    assert f["status"] == "hesaplandi" and {r["firma_id"] for r in f["basis"]["tablo"]} == {A, C}
    assert "belirsiz" not in f["basis"]["text"]


def test_teklif_bandi_iki_teklif_10x_belirsiz_uc_teklif_medyan(ortam, db_path):
    """P4 teklifleri 5 ve 500 TL: eski kural 5'i atıp 500–500 bandı çiziyordu (aşırı değer 'temiz'). Yeni: bant
    uydurulmaz (belirsiz). Üçüncü teklif (6) eklenince ≥3 → medyan (6) kuralı: 500 şüpheli, bant 5–6."""
    _, iz = ortam
    c = sqlite3.connect(db_path)
    c.executemany("INSERT INTO quotes(id, company_id, internal_req_no, product_id, supplier_id, price, currency, "
                  "quote_date) VALUES(?,?,?,?,?,?,?,?)",
                  [(21, A, 'T9', 4, X, 5, 'TRY', '2025-04-01'), (22, A, 'T9', 4, Y, 500, 'TRY', '2025-04-02')])
    c.commit()
    b = _bul(_al(iz, "urun/4"), "teklif_bandi")
    assert b["status"] == "hesaplanamaz" and "10× belirsiz (az örnek)" in b["reason"]
    assert b["basis"]["text"] == "10× belirsiz (az örnek) 2 teklif"
    c.execute("INSERT INTO quotes(id, company_id, internal_req_no, product_id, supplier_id, price, currency, quote_date) "
              "VALUES(23, 1, 'T9', 4, 3, 6, 'TRY', '2025-04-03')")
    c.commit()
    c.close()
    b = _bul(_al(iz, "urun/4"), "teklif_bandi")
    assert b["status"] == "hesaplandi" and (b["basis"]["en_dusuk"], b["basis"]["en_yuksek"]) == (5, 6)
    assert "1 teklif medyandan 10× farklı" in b["basis"]["text"]
