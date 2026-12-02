"""Tur 15 T15D — Mesaj 14: Risk › Gecikmiş açık kalem · Karne Zamanında · Performans/Nakit firma göstergeleri.
Tüm veri UYDURMADIR (firma/tedarikçi adları sahte). Beklenen sayılar fixture'dan ELLE hesaplandı (yorumlarda).
Veri tarihi = en son onay = 2026-06-30."""
import sqlite3

import pytest

from app.services.analytics import icgoru as I

TOHUM = """
INSERT INTO companies(id, code, name) VALUES(1, 'U01', 'Uyd Gida'), (2, 'U02', 'Uyd Ambalaj'), (3, 'U03', 'Uyd Lojistik');
INSERT INTO suppliers(id, name) VALUES(1, 'Uyd Tedarik A'), (2, 'Uyd Tedarik B'), (3, 'Uyd Tedarik C');
INSERT INTO products(id, code, name) VALUES(1, 'UY-1', 'Uyd Urun Bir');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate) VALUES
  (1, 'U-1', 1, 1, '2026-01-10', 'TL', NULL),
  (2, 'U-2', 2, 2, '2026-02-01', 'USD', 30),
  (3, 'U-3', 1, 2, '2026-06-30', 'USD', NULL),
  (4, 'U-4', 3, 3, '2026-03-01', 'TL', NULL),
  (5, 'U-5', 1, 1, '2026-03-15', 'TL', NULL);
INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status, invoice_status,
                        received_qty, stock_entry_date, promised_date, invoice_amount, invoice_no, line_status, closed_date,
                        invoice_unit_price)
VALUES
  -- Tur 47 B: son sütun fatura birim fiyatı (fatura = br × gelen; invoice_amount artık okunmaz)
  -- firma 1 / tedarikçi A (TL)
  (101, 1, 1, 10, 100, 1000, 'Hiç',    'Hiç', 0, NULL,         '2026-06-20', NULL, NULL,   NULL, NULL, NULL),        -- gecikmiş açık 10 g · açık 1000
  (102, 1, 1, 10, 100, 1000, 'Kısmen', 'Hiç', 4, '2026-06-25', '2026-06-01', NULL, NULL,   NULL, NULL, NULL),        -- kısmi, geç başladı: 29 g · açık (10−4)×100=600 · faturasız 1000
  (103, 1, 1, 5,  100, 500,  'Kısmen', NULL,  2, '2026-05-01', '2026-05-10', NULL, NULL,   NULL, NULL, NULL),        -- eksik gecikmiş 51 g · açık 3×100=300
  (104, 1, 1, 2,  100, 200,  'OK',     'OK',  2, '2026-05-01', '2026-05-10', 200,  '0042', 'kapandi', '2026-01-30', 100), -- zamanında tam · kapanma 20 g
  (105, 1, 1, 1,  100, 100,  'Hiç',    NULL,  0, NULL,         '2026-12-01', NULL, NULL,   NULL, NULL, NULL),        -- termini gelmedi (terminli açık, gecikmiş değil)
  (106, 1, 1, 1,  999, 999,  'Hiç',    NULL,  0, NULL,         '2026-03-01', NULL, NULL,   'iptal', NULL, NULL),     -- iptal: hiçbir sayaca girmez
  (107, 1, 1, 1,  100, 100,  'Hiç',    NULL,  0, NULL,         NULL,         NULL, NULL,   NULL, NULL, NULL),        -- termin yok
  (108, 1, 1, 3,  100, 300,  'OK',     'OK',  3, '2026-02-20', '2026-02-10', 350,  'F-2',  'kapandi', '2026-02-19', 350.0 / 3), -- geç tam 10 g · fatura +50 · kapanma 40 g
  (501, 5, 1, 1,  100, 100,  'OK',     'OK',  1, '2026-03-20', NULL,         100,  '42',   NULL, NULL, 100),        -- '42' = '0042' farklı siparişte → mükerrer
  -- firma 2 / tedarikçi B (USD kur 30)
  (201, 2, 1, 2,  10,  20,   'Hiç',    NULL,  0, NULL,         '2026-04-30', NULL, NULL,   NULL, NULL, NULL),        -- gecikmiş açık 61 g · açık 20 USD = 600 TL
  (202, 2, 1, 1,  10,  10,   'OK',     'OK',  1, '2026-03-01', '2026-03-05', 8,    '0077', 'kapandi', '2026-02-11', 8), -- zamanında tam · fatura −2 USD = −60 TL · kapanma 10 g
  -- firma 1 / tedarikçi B (USD kur YOK)
  (301, 3, 1, 1,  50,  50,   'Hiç',    NULL,  0, NULL,         '2026-06-01', NULL, NULL,   NULL, NULL, NULL),        -- gecikmiş açık 29 g · kur yok (tutara girmez)
  -- firma 3 / tedarikçi C: termin yok, fatura yok, satır durumu yok
  (401, 4, 1, 1,  100, 100,  'OK',     NULL,  1, '2026-03-05', NULL,         NULL, NULL,   NULL, NULL, NULL);
"""


def _x(db_path, sql):
    c = sqlite3.connect(db_path)
    c.executescript(sql)
    c.commit()
    c.close()


@pytest.fixture
def tohum(db_path, admin_client):      # admin_client şemayı kurar (init_db)
    _x(db_path, TOHUM)
    return db_path


def _get(client, yol, **q):
    r = client.get(yol, params=q)
    assert r.status_code == 200, r.text
    return r.json()


# ─── Risk › Gecikmiş açık kalem ────────────────────────────────────────────────────────────────────────────

def test_gecikmis_kalem_sayilari_elle_hesaplanan(tohum, admin_client):
    d = _get(admin_client, "/api/analiz/gecikmis-kalem")
    assert d["durum"] == "hesaplandi"
    assert d["sayi"] == 5                           # 101, 102, 103, 201, 301
    assert d["terminli_acik"] == 6                  # + 105 (termini gelmedi)
    assert d["acik_tutar_try"] == 2500.0            # 1000 + 600 + 300 + 600 (301 kur yok → girmez)
    assert d["kur_yok"] == 1 and d["tutar_yok"] == 0
    assert d["ort_gecikme"] == 36.0                 # (10 + 29 + 51 + 61 + 29) / 5
    assert d["en_uzun_gecikme"] == 61
    assert d["en_cok_geciken"] == {"supplier_id": 1, "supplier_name": "Uyd Tedarik A", "kalem": 3, "tutar_try": 1900.0}
    assert d["iptal_haric"] == 1                    # 106
    assert d["termin_yok"] == 3                     # 107, 501, 401
    assert d["sayaca_girer"] is True
    # gecikmeye göre sıralı; eşit günde tutarı bilinen önde (102 önce, 301 kur yok sonra)
    assert [s["item_id"] for s in d["satirlar"]] == [201, 103, 102, 301, 101]
    s102 = next(s for s in d["satirlar"] if s["item_id"] == 102)
    assert s102["acik_tutar_try"] == 600.0 and s102["gecikme_gun"] == 29 and s102["delivery_status"] == "Kısmen"
    assert s102["product_name"] == "Uyd Urun Bir" and s102["company_name"] == "Uyd Gida"
    s301 = next(s for s in d["satirlar"] if s["item_id"] == 301)
    assert s301["acik_tutar_try"] is None and s301["kur_yok"] is True
    assert {t["id"]: t["kalem"] for t in d["secenekler"]["tedarikciler"]} == {1: 3, 2: 2}
    assert {f["id"]: f["kalem"] for f in d["secenekler"]["firmalar"]} == {1: 4, 2: 1}


def test_gecikmis_kalem_sekme_suzgecleri_altkume(tohum, admin_client):
    t = _get(admin_client, "/api/analiz/gecikmis-kalem", supplier_id=2)
    assert (t["sayi"], t["terminli_acik"], t["acik_tutar_try"], t["kur_yok"]) == (2, 2, 600.0, 1)
    f = _get(admin_client, "/api/analiz/gecikmis-kalem", firma_id=2)
    assert (f["sayi"], f["ort_gecikme"], f["en_uzun_gecikme"]) == (1, 61.0, 61)
    # süzgeç seçenekleri süzgeçten bağımsız (tam küme)
    assert len(f["secenekler"]["tedarikciler"]) == 2
    s = _get(admin_client, "/api/analiz/gecikmis-kalem", limit=2, offset=1)
    assert [x["item_id"] for x in s["satirlar"]] == [103, 102] and s["sayi"] == 5


def test_gecikmis_kalem_termin_yoksa_kilitli_sifir_degil(tohum, admin_client):
    d = _get(admin_client, "/api/analiz/gecikmis-kalem", company_id=3)
    assert d["durum"] == "kilitli"
    assert d["sayi"] is None and d["acik_tutar_try"] is None and d["terminli_acik"] is None
    assert d["satirlar"] == []


def test_gecikmis_kalem_termin_var_gecikme_yok_olumlu(db_path, admin_client):
    _x(db_path, """
    INSERT INTO companies(id, code, name) VALUES(1, 'U01', 'Uyd Gida');
    INSERT INTO suppliers(id, name) VALUES(1, 'Uyd Tedarik A');
    INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency) VALUES
      (1, 'U-1', 1, 1, '2026-06-30', 'TL');
    INSERT INTO order_items(id, order_id, quantity, unit_price, amount_excl_tax, delivery_status, received_qty,
                            stock_entry_date, promised_date) VALUES
      (1, 1, 1, 100, 100, 'Hiç', 0, NULL, '2026-07-15'),
      (2, 1, 1, 100, 100, 'OK', 1, '2026-06-01', '2026-06-10');
    """)
    d = _get(admin_client, "/api/analiz/gecikmis-kalem")
    assert d["durum"] == "hesaplandi" and d["sayi"] == 0 and d["terminli_acik"] == 1
    assert d["acik_tutar_try"] is None and d["ort_gecikme"] is None and d["en_cok_geciken"] is None
    r = _get(admin_client, "/api/analytics/risk")
    assert r["totals"]["gecikmis_kalem"]["count"] == 0 and r["totals"]["gecikmis_kalem"]["durum"] == "hesaplandi"


def test_risk_ucu_sayaci_sekme_ile_ayni_tek_tanim(tohum, admin_client):
    """Risk sayacına giren sayı (/api/analytics/risk totals) = sekme listesinin sayısı; kilitliyken null (0 değil)."""
    for q in ({}, {"company_id": 1}, {"company_id": 2}, {"year": 2026}):
        r = _get(admin_client, "/api/analytics/risk", **q)["totals"]["gecikmis_kalem"]
        s = _get(admin_client, "/api/analiz/gecikmis-kalem", **q)
        assert (r["count"], r["durum"], r["terminli_acik"], r["amount"]) == \
            (s["sayi"], s["durum"], s["terminli_acik"], s["acik_tutar_try"]), q
    k = _get(admin_client, "/api/analytics/risk", company_id=3)["totals"]["gecikmis_kalem"]
    assert k["durum"] == "kilitli" and k["count"] is None


def test_acik_kisim_tutari_tek_tanim():
    assert I.acik_kisim_tutari({"delivery_status": "Kısmen", "quantity": 10, "received_qty": 4, "unit_price": 100,
                                "amount_excl_tax": 1000}) == 600
    assert I.acik_kisim_tutari({"delivery_status": "Kısmen", "quantity": 10, "received_qty": None, "unit_price": 100,
                                "amount_excl_tax": 1000}) is None          # bilinmiyor → None, 0 değil
    assert I.acik_kisim_tutari({"delivery_status": "Hiç", "quantity": 10, "received_qty": 0, "unit_price": 100,
                                "amount_excl_tax": 1000}) == 1000


# ─── Karne › Zamanında ─────────────────────────────────────────────────────────────────────────────────────

def test_karne_zamaninda_ayri_sutun_harfe_katilmaz(tohum):
    from app.database import get_db
    from app.services.analytics import karne as K
    conn = get_db()
    try:
        rows = {r["supplier_id"]: r for r in K.karne(conn)["rows"]}
    finally:
        conn.close()
    a, b, c = rows[1], rows[2], rows[3]
    # A: değerlendirilen 101,102,103,104,108 = 5 · zamanında ve tam yalnız 104 → %20 · 5 < 10 → az veri
    assert (a["zamaninda_pct"], a["zamaninda_n"], a["zamaninda_az_veri"], a["zamaninda_neden"]) == (20.0, 5, True, None)
    # B: 201, 202, 301 → 202 zamanında tam → %33,33
    assert (b["zamaninda_pct"], b["zamaninda_n"]) == (33.33, 3)
    # C: termin yok → veri yok (0 değil)
    assert (c["zamaninda_pct"], c["zamaninda_n"], c["zamaninda_neden"], c["zamaninda_az_veri"]) == \
        (None, 0, "termin yüklenmedi", False)
    assert "zamaninda_pct" not in K.BOYUTLAR        # karne harfine / toplam puana KATILMAZ


def test_karne_ucu_zamaninda_alanlari(tohum, admin_client):
    rows = {r["supplier_id"]: r for r in _get(admin_client, "/api/analytics/supplier-scorecard")}
    assert rows[1]["zamaninda_pct"] == 20.0 and rows[1]["zamaninda_n"] == 5


# ─── Performans / Nakit ve vade firma göstergeleri ─────────────────────────────────────────────────────────

def test_firma_gostergeleri_performans(tohum, admin_client):
    d = _get(admin_client, "/api/analiz/firma-gostergeleri")
    f = {s["company_id"]: s for s in d["satirlar"]}
    assert [s["company_code"] for s in d["satirlar"]] == ["U01", "U02", "U03"]
    p1 = f[1]["performans"]
    # firma 1: değerlendirilen 101,102,103,104,108,301 = 6 · zamanında tam 104 → %16,67
    assert (p1["zamaninda"]["deger"], p1["zamaninda"]["n"]) == (16.67, 6)
    # geç: 101 10 · 102 29 · 103 51 · 108 10 · 301 29 → 5 kalem, ort 25,8
    assert (p1["ort_gecikme"]["deger"], p1["ort_gecikme"]["n"], p1["ort_gecikme"]["gecikme_yok"]) == (25.8, 5, False)
    # kapanma: 104 20 g · 108 40 g → medyan 30, 2 kapanmış (iptal 106 girmez)
    assert (p1["kapanma"]["deger"], p1["kapanma"]["n"]) == (30, 2)
    p2 = f[2]["performans"]
    assert (p2["zamaninda"]["deger"], p2["zamaninda"]["n"], p2["ort_gecikme"]["deger"]) == (50.0, 2, 61.0)
    assert (p2["kapanma"]["deger"], p2["kapanma"]["n"]) == (10, 1)
    p3 = f[3]["performans"]
    assert p3["zamaninda"] == {"deger": None, "n": None, "neden": "termin yok"}
    assert p3["ort_gecikme"]["deger"] is None and p3["ort_gecikme"]["neden"] == "termin yok"
    assert p3["kapanma"] == {"deger": None, "n": None, "neden": "satır durumu yok"}


def test_firma_gostergeleri_nakit(tohum, admin_client):
    d = _get(admin_client, "/api/analiz/firma-gostergeleri")
    f = {s["company_id"]: s["nakit"] for s in d["satirlar"]}
    # firma 1: faturası gelmemiş yalnız 102 (Kısmen teslim + fatura 'Hiç') → kalem tutarı 1000 TL
    assert (f[1]["faturasiz"]["deger"], f[1]["faturasiz"]["n"]) == (1000.0, 1)
    # fatura farkı: 104 eşit, 108 +50, 501 eşit → +50, 1 kalemde fark, 3 karşılaştırılan
    ff = f[1]["fatura_farki"]
    assert (ff["deger"], ff["n"], ff["fazla_try"], ff["eksik_try"], ff["karsilastirilan"]) == (50.0, 1, 50.0, None, 3)
    # mükerrer: (A, '42') O1 + O5 → 1 grup · 2 fatura anahtarı ('42', 'F-2')
    assert (f[1]["mukerrer"]["deger"], f[1]["mukerrer"]["n"]) == (1, 2)
    # firma 2: fatura durumu bilinen ama faturasız yok → GERÇEK sıfır · fatura −2 USD × 30 = −60 TL · mükerrer 0 / 1
    assert (f[2]["faturasiz"]["deger"], f[2]["faturasiz"]["n"]) == (0.0, 0)
    assert (f[2]["fatura_farki"]["deger"], f[2]["fatura_farki"]["eksik_try"]) == (-60.0, 60.0)
    assert (f[2]["mukerrer"]["deger"], f[2]["mukerrer"]["n"]) == (0, 1)
    # firma 3: veri yok + neden (0 değil)
    assert f[3]["faturasiz"]["deger"] is None and f[3]["faturasiz"]["neden"] == "fatura durumu yok"
    # Tur 47 B: fatura farkı fatura birim fiyatından (fatura br × gelen) — neden metni sütunun adını söyler
    assert f[3]["fatura_farki"]["deger"] is None and f[3]["fatura_farki"]["neden"] == "fatura birim fiyatı yok"
    assert f[3]["mukerrer"] == {"deger": None, "n": None, "neden": "fatura no yok"}


def test_firma_faturasiz_toplami_risk_ile_ayni(tohum, admin_client):
    """Faturası gelmemiş firma satırlarının toplamı = Risk › Faturası gelmemiş tutarı (tek tanım: FATURASIZ_KALEM)."""
    d = _get(admin_client, "/api/analiz/firma-gostergeleri")
    toplam = sum(s["nakit"]["faturasiz"]["deger"] or 0 for s in d["satirlar"])
    kalem = sum(s["nakit"]["faturasiz"]["n"] or 0 for s in d["satirlar"])
    r = _get(admin_client, "/api/analytics/risk")["totals"]["late_invoice_suppliers"]
    assert (toplam, kalem) == (r["amount"], r["item_count"])


def test_firma_gostergeleri_firma_suzgeci(tohum, admin_client):
    d = _get(admin_client, "/api/analiz/firma-gostergeleri", company_id=2)
    assert [s["company_id"] for s in d["satirlar"]] == [2]


def test_bos_veride_firma_gostergeleri_veri_yok(admin_client):
    d = _get(admin_client, "/api/analiz/firma-gostergeleri")
    assert d["satirlar"] == [] and d["veri_yok"] is True
    g = _get(admin_client, "/api/analiz/gecikmis-kalem")
    assert g["durum"] == "kilitli" and g["sayi"] is None


def test_risk_ucu_gecikmis_kalem_satirlari_telefon(tohum, admin_client):
    """Telefon 'Sizi bekleyenler' 5. tür: risk ucunun satırları = sayaçtaki sayı (sayfa boyu içinde), sekmeyle aynı sıra."""
    r = _get(admin_client, "/api/analytics/risk", limit=500)
    xs = r["gecikmis_kalem_items"]
    assert len(xs) == r["totals"]["gecikmis_kalem"]["count"] == 5
    assert [x["item_id"] for x in xs] == [201, 103, 102, 301, 101]
    x102 = next(x for x in xs if x["item_id"] == 102)
    assert (x102["supplier_name"], x102["product_name"], x102["delivery_status"], x102["received_qty"], x102["quantity"]) == \
        ("Uyd Tedarik A", "Uyd Urun Bir", "Kısmen", 4, 10)
    s = _get(admin_client, "/api/analiz/gecikmis-kalem", limit=500)["satirlar"]
    assert s == xs                                   # aynı satır biçimi, tek kaynak (icgoru.gecikmis_satirlari)
    sayfa = _get(admin_client, "/api/analytics/risk", limit=2, offset=1)["gecikmis_kalem_items"]
    assert [x["item_id"] for x in sayfa] == [103, 102]
    k = _get(admin_client, "/api/analytics/risk", company_id=3)
    assert k["gecikmis_kalem_items"] == [] and k["totals"]["gecikmis_kalem"]["durum"] == "kilitli"
