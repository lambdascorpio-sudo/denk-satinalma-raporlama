"""Tur 47 B — miktar toleransı (tam teslim TEK kural) + fatura farkının yeniden kurulumu + Ayarlar değişiklik kaydı.
karar 2026-10-09 (iç kayıt "kullanıcının tanımları" 4-5; SOZLESME kural 3-4-6).
Tüm veri UYDURMADIR. Beklenen sayılar fixture'dan elle hesaplandı (yorumlarda)."""
import json
import sqlite3

import pytest

from app.services.analytics import icgoru as I
from app.services.analytics import metrikler as M

# Tek firma, tek TL sipariş; birim fiyat 100, sipariş miktarı 100, termin 2026-02-10, stok girişi 2026-02-05 (hepsi zamanında)
#   a1 gelen 100 OK          → tam (her eşikte)                  · fatura br 100 (eşit)
#   a2 gelen 115 OK          → %20'de tam, %10'da FAZLA          · fatura br 110 → fiyat farkı (110−100)×115 = +1.150
#   a3 gelen  88 OK          → %20'de tam, %10'da EKSİK          · fatura br 0 + 'Hiç' → FATURASIZ
#   a4 gelen 130 Fazla       → FAZLA (her eşikte)                · fatura br 0 + 'OK'  → FİYATSIZ FATURALI
#   a5 gelen  70 OK          → EKSİK (her eşikte)                · fatura br 100 → miktar farkı (70−100)×100 = −3.000
#   a6 gelen 100 OK          → tam                               · fatura br 50 → fiyat farkı (50−100)×100 = −5.000;
#                                                                  durum 'Hiç' ama fiyat > 0 → faturasız DEĞİL (Tur 47)
TOHUM = """
INSERT INTO companies(id, code, name) VALUES(1, 'U01', 'Uyd Firma');
INSERT INTO suppliers(id, name) VALUES(1, 'Uyd Tedarik');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_date, currency, exchange_rate)
VALUES (1, 'T47-1', 1, 1, '2026-01-15', '2026-01-15', 'TL', NULL);
INSERT INTO order_items(id, order_id, quantity, unit_price, amount_excl_tax, delivery_status, invoice_status,
                        received_qty, stock_entry_date, promised_date, invoice_unit_price, invoice_no) VALUES
  (1, 1, 100, 100, 10000, 'OK',    'OK',  100, '2026-02-05', '2026-02-10', 100, 'F1'),
  (2, 1, 100, 100, 10000, 'OK',    'OK',  115, '2026-02-05', '2026-02-10', 110, 'F2'),
  (3, 1, 100, 100, 10000, 'OK',    'Hiç',  88, '2026-02-05', '2026-02-10', 0,   NULL),
  (4, 1, 100, 100, 10000, 'Fazla', 'OK',  130, '2026-02-05', '2026-02-10', 0,   'F4'),
  (5, 1, 100, 100, 10000, 'OK',    'OK',   70, '2026-02-05', '2026-02-10', 100, 'F5'),
  (6, 1, 100, 100, 10000, 'OK',    'Hiç', 100, '2026-02-05', '2026-02-10', 50,  'F6');
"""


def _x(db_path, sql, params=()):
    c = sqlite3.connect(db_path)
    if params:
        c.execute(sql, params)
    else:
        c.executescript(sql)
    c.commit()
    c.close()


@pytest.fixture
def tohum(db_path, admin_client):
    _x(db_path, TOHUM)
    return db_path


def _conn(db_path):
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    return c


def _kalemler(db_path):
    c = _conn(db_path)
    sql = I._KALEM_SQL.format(cur=M.para_birimi_sql(), ukey=M.birim_sql(), kur=M.spend_sql("1.0"),
                              tl=M.spend_sql(), flt="")
    ks = [dict(r) for r in c.execute(sql + " ORDER BY oi.id")]
    c.close()
    return ks


# ─── 1. Tek kural: Python ↔ SQL birebir, sınır dahil ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("tol", [0.2, 0.1])
def test_miktar_sinifi_python_sql_ayni(db_path, admin_client, tol):
    ornek = [(100, 100), (100, 120), (100, 120.0001), (100, 80), (100, 79.9), (100, 110), (100, 90), (100, 0),
             (10, 12), (3, 3.6), (0, 5), (-1, 5), (None, 5), (100, None), (7, 8.4), (None, None)]
    c = sqlite3.connect(db_path)
    for q, g in ornek:
        for durum in ("OK", "Fazla", "Kısmen", "Hiç", None):
            sql = c.execute(f"SELECT {M.miktar_sapma_sql('oi', tol)}, {M.tam_teslim_sql('oi', tol)} FROM "
                            "(SELECT ? AS quantity, ? AS received_qty, ? AS delivery_status) oi", (q, g, durum)).fetchone()
            py = M.miktar_sinifi(q, g, tol, durum)
            assert sql[0] == py, (q, g, durum, tol)
            assert bool(sql[1]) == (py == "tam"), (q, g, durum, tol)
    c.close()
    # miktar bilinmiyorsa uydurulmaz: teslim durumu esas ('OK' tam, 'Fazla' fazla, başka dolu durum eksik, boş → yok)
    assert (M.miktar_sinifi(100, None, tol, "OK"), M.miktar_sinifi(100, None, tol, "Fazla"),
            M.miktar_sinifi(100, None, tol, "Kısmen"), M.miktar_sinifi(None, 5, tol, None)) == ("tam", "fazla", "eksik", None)
    assert M.miktar_sinifi(100, 50, tol, "OK") == "eksik"          # miktar biliniyorsa durum değil miktar esas
    assert M.miktar_sinifi(100, 120, 0.2) == "tam"           # tam sınır tamdır
    assert M.miktar_sinifi(100, 120.0001, 0.2) == "fazla"
    assert M.miktar_sinifi(100, 79.9, 0.2) == "eksik"
    assert M.miktar_sinifi(0, 5, 0.2) is None                 # sipariş ≤ 0 sınıflanmaz


@pytest.mark.parametrize("deger, beklenen", [(None, 0.20), ("20", 0.20), ("10", 0.10), ("12.5", 0.125), ('"15"', 0.15),
                                             (" 7 ", 0.07), ("", 0.20), ("abc", 0.20), ("-5", 0.20)])
def test_tolerans_sql_ayar_ile_ayni(db_path, admin_client, deger, beklenen):
    if deger is not None:
        _x(db_path, "INSERT INTO settings(key, value) VALUES('miktar_toleransi_yuzde', ?)", (deger,))
    c = _conn(db_path)
    try:
        assert M.miktar_toleransi(c) == pytest.approx(beklenen)
        assert c.execute(f"SELECT {M.tolerans_sql()}").fetchone()[0] == pytest.approx(beklenen)
    finally:
        c.close()


# ─── 2. Tolerans %20 → %10: aynı veride sınıf değişimi (OTIF · Tam teslim % · fatura miktar farkı) ─────────────

def test_otif_ve_tam_teslim_tolerans_20_ve_10(tohum):
    ks = _kalemler(tohum)
    o20, o10 = I.termin_ozeti(ks, "2026-03-01", 0.20), I.termin_ozeti(ks, "2026-03-01", 0.10)
    assert (o20["degerlendirilen"], o20["zamaninda_tam"], o20["otif_pct"]) == (6, 4, 66.67)   # a1 a2 a3 a6
    assert (o10["degerlendirilen"], o10["zamaninda_tam"], o10["otif_pct"]) == (6, 2, 33.33)   # a1 a6
    assert o20["miktar_sapma"] == {"fazla": 1, "eksik": 1}                                     # a4 · a5
    assert o10["miktar_sapma"] == {"fazla": 2, "eksik": 2}                                     # a2 a4 · a3 a5
    assert I.termin_sinifi(ks[1], "2026-03-01", 0.20)[0] == "zamaninda_tam"
    assert I.termin_sinifi(ks[1], "2026-03-01", 0.10)[0] == "zamaninda_sapma"
    # tol=None: eski durum kuralı (yalnız açık/gecikme sınıflaması isteyen Risk için) — 'OK'/'Fazla' tam
    assert I.termin_ozeti(ks, "2026-03-01")["zamaninda_tam"] == 6
    c = _conn(tohum)
    from app.filters import otif_sql
    for tol, pct in ((0.20, 66.67), (0.10, 33.33)):
        r = c.execute(f"SELECT {otif_sql(tol=tol)} FROM order_items oi").fetchone()[0]
        assert round(r, 2) == pct                       # "Tam teslim %" OTIF ile AYNI tam kuralı (termine bakmaz)
    c.close()


def test_fatura_farki_miktar_tolerans_20_ve_10(tohum):
    ks = _kalemler(tohum)
    o20 = I.fatura_farki_ozeti(ks, 1.0, 0.20)
    assert o20["karsilastirilan"] == 4                                   # a1 a2 a5 a6 (a3 faturasız, a4 fiyatsız)
    assert (o20["faturasiz"], o20["fiyatsiz_faturali"]) == (1, 1)
    assert o20["haric"] == {"faturasiz": 1, "fiyatsiz_faturali": 1}
    assert (o20["fazla_kalem"], o20["fazla_try"]) == (1, 1150.0)          # a2 fiyat: 10 × GELEN 115 (sipariş 100 değil)
    assert (o20["eksik_kalem"], o20["eksik_try"]) == (2, 8000.0)          # a5 miktar −3.000 · a6 fiyat −5.000
    assert o20["miktar_farki"] == {"fazla_kalem": 0, "fazla_try": None, "eksik_kalem": 1, "eksik_try": 3000.0,
                                   "kur_yok": 0}
    assert o20["fatura_tutari_try"] == 100 * 100 + 110 * 115 + 100 * 70 + 50 * 100
    o10 = I.fatura_farki_ozeti(ks, 1.0, 0.10)
    assert (o10["fazla_kalem"], o10["fazla_try"]) == (1, 2650.0)          # a2: fiyat 1.150 + miktar (115−100)×100
    assert o10["miktar_farki"]["fazla_try"] == 1500.0
    assert o10["birim_fiyat"]["fazla_try"] == 1150.0                      # birim fiyat sınıfı da × gelen


def test_faturasiz_ve_fiyatsiz_faturali_sql(tohum):
    c = _conn(tohum)
    fs = c.execute(f"SELECT COUNT(*) FROM order_items oi WHERE {M.FATURASIZ_KALEM}").fetchone()[0]
    ff = c.execute(f"SELECT COUNT(*) FROM order_items oi WHERE {M.FIYATSIZ_FATURALI}").fetchone()[0]
    tutar = c.execute(f"SELECT SUM({M.FATURA_TUTARI_SQL}), SUM({M.fiyat_farki_sql()}) FROM order_items oi "
                      "JOIN purchase_orders po ON po.id = oi.order_id").fetchone()     # Tur 47 E: fiyat sınıfı kalem kuru
    c.close()
    assert (fs, ff) == (1, 1)              # a3 (br 0 + Hiç) · a4 (br 0 + OK); a6 'Hiç' ama br 50 → faturasız değil
    assert tutar[0] == 10000 + 12650 + 7000 + 5000
    assert tutar[1] == 1150 - 5000         # fiyat farkı ham toplam (a1 a5 0) — eşik yok, yalnız (br farkı) × gelen
    ks = _kalemler(tohum)
    assert [I._faturasiz(k) for k in ks] == [False, False, True, False, False, False]
    assert M.fatura_tutari(ks[2]) == 0.0 and M.fatura_tutari(ks[3]) is None
    f = I.faturalanmamis_ozeti(ks)
    assert (f["kalem"], f["tutar_try"]) == (1, 8800.0)                    # a3: gelen 88 × 100
    assert f["haric"] == {"fiyatsiz_faturali": 1}


# ─── 3. Ayarlar: tolerans ucu · değişiklik kaydı (eski → yeni) · tüm raporlar yeni eşikle ──────────────────────

def _tam_teslim(client):
    r = client.get("/api/analiz/ozet-ek")
    assert r.status_code == 200, r.text
    return r.json()["teslim"]


def test_ayar_tolerans_degisince_raporlar_ve_kayit(tohum, admin_client):
    t = _tam_teslim(admin_client)
    assert t["tam_teslim"]["pct"] == 66.7 and t["tam_teslim"]["tolerans_pct"] == 20.0
    assert (t["tam_teslim"]["fazla_teslim_kalem"], t["tam_teslim"]["eksik_teslim_kalem"]) == (1, 1)
    assert "miktar toleransı %20" in t["tam_teslim"]["kural"]
    assert t["zamaninda"]["pct"] == 66.67 and "miktar toleransı %20" in t["zamaninda"]["kural"]

    assert admin_client.put("/api/settings/miktar_toleransi_yuzde", json={"value": "abc"}).status_code == 400
    assert admin_client.put("/api/settings/miktar_toleransi_yuzde", json={"value": "150"}).status_code == 400
    assert admin_client.put("/api/settings/miktar_toleransi_yuzde", json={"value": "10"}).status_code == 200
    t = _tam_teslim(admin_client)                       # önbellek temizlendi: aynı veri, yeni eşik
    assert t["tam_teslim"]["pct"] == 33.3 and t["zamaninda"]["pct"] == 33.33
    assert "miktar toleransı %10" in t["tam_teslim"]["kural"]
    assert admin_client.put("/api/settings/miktar_toleransi_yuzde", json={"value": "12,5"}).status_code == 200

    c = _conn(tohum)
    kayit = [dict(r) for r in c.execute("SELECT * FROM audit_log WHERE action='ayar_degistir' "
                                        "AND target='miktar_toleransi_yuzde' AND ok=1 ORDER BY id")]
    deger = c.execute("SELECT value FROM settings WHERE key='miktar_toleransi_yuzde'").fetchone()[0]
    c.close()
    assert deger == "12.5"                              # kanonik sayı (SQL eşi okuyabilsin)
    d = [json.loads(k["detail"]) for k in kayit]
    assert [(x["eski"], x["yeni"]) for x in d] == [(None, "10"), ("10", "12.5")]
    assert all(k["username"] == "admin" and k["ts"] for k in kayit)       # kim · ne zaman


def test_firma_gostergeleri_fatura_farki_bagli(tohum, admin_client):
    r = admin_client.get("/api/analiz/firma-gostergeleri")
    assert r.status_code == 200, r.text
    j = r.json()
    ff = j["satirlar"][0]["nakit"]["fatura_farki"]
    assert ff["deger"] == 1150.0 - 8000.0 and ff["fiyatsiz_faturali"] == 1 and ff["faturasiz"] == 1
    assert "miktar toleransı %20" in j["kurallar"]["fatura_farki"]
    rap = admin_client.get("/api/raporlar/hazir/fatura-farki")
    assert rap.status_code == 200, rap.text
    assert rap.json()["kilit"] in (None, "")           # fatura birim fiyatı yüklü → rapor açık (eskiden hep kilitli)
    s = {x["anahtar"]: x["deger"] for x in rap.json()["sayilar"]}
    assert (s["fazla"], s["eksik"], s["fiyatsiz"], s["karsilastirilan"]) == (1150.0, 8000.0, 1, 4)


# ═══ Tur 47 E — fatura fiyat sınıfı (SOZLESME "Fatura fiyat sınıfı", KAPI kuralı) ═══════════════════════════════════

SINIF_TOHUM = """
INSERT INTO companies(id, code, name) VALUES (91, 'E1', 'E Firma');
INSERT INTO suppliers(id, name) VALUES (91, 'E Ted');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_date, currency, exchange_rate)
VALUES (91, 'E-1', 91, 91, '2026-01-01', '2026-01-01', 'TL', 1.0),
       (92, 'E-2', 91, 91, '2026-01-01', '2026-01-01', 'USD', 30.0);
INSERT INTO order_items(id, order_id, quantity, unit_price, amount_excl_tax, delivery_status, invoice_status,
                        received_qty, stock_entry_date, invoice_unit_price, currency, exchange_rate) VALUES
 (911, 91, 10, 100, 1000, 'OK', 'OK', 10, '2026-01-05', 125, 'TL', 1.0),     -- r 1,25 sınır dahil → ayni
 (912, 91, 10, 100, 1000, 'OK', 'OK', 10, '2026-01-05', 80, 'TL', 1.0),      -- r 0,8 sınır dahil → ayni
 (913, 91, 10, 100, 1000, 'OK', 'OK', 10, '2026-01-05', 1001, 'TL', 1.0),    -- r 10,01 → supheli (Tur 89: x ≈ miktar 10 → satır toplamı)
 (914, 91, 10, 100, 1000, 'OK', 'OK', 10, '2026-01-05', 9.99, 'TL', 1.0),    -- r 0,0999 → supheli
 (915, 91, 10, 100, 1000, 'OK', 'OK', 10, '2026-01-05', 1000, 'TL', 1.0),    -- r 10 = miktar → Tur 89: supheli (satır toplamı; eski: normal)
 (916, 92, 10, 10, 100, 'OK', 'OK', 10, '2026-01-05', 330, 'USD', 30.0),     -- r 33, r/kur 1,1 → tl
 (917, 92, 10, 10, 100, 'OK', 'OK', 10, '2026-01-05', 12, 'USD', 30.0),      -- r 1,2 → ayni (tl'den önce)
 (918, 92, 10, 10, 100, 'OK', 'OK', 10, '2026-01-05', 500, 'USD', 30.0),     -- r 50, r/kur 1,67 → supheli
 (919, 92, 10, 10, 100, 'OK', 'OK', 10, '2026-01-05', 330, 'USD', NULL),     -- kur yok → tl olamaz → supheli
 (920, 92, 10, 10, 100, 'OK', 'OK', 10, '2026-01-05', 50, 'USD', 30.0),      -- r 5 → Tur 89: supheli (K=2 bandı dışı; eski: normal)
 (921, 92, 10, 0, 0, 'OK', 'OK', 10, '2026-01-05', 50, 'USD', 30.0);         -- sipariş br 0 → sınıf yok
"""
# Tur 90-B (kullanıcı/KAPI 2026-11-16): 916 TL fatura, fatura günü kuru YOK (fatura tarihi boş) ve kalem kuruyla oran ×1,1 —
# ±%3 toleransın dışında, 0,8–1,25 bandında → 'kur_farki' (kur farkı olabilir; eski 'tl'). TL dalının sınırı aynı yerde
# sınanır (917 'ayni' önce gelir, 918/919 şüpheli); fatura günü kurlu 'tl' dalı test_t90b_kur_farki'de.
SINIF_BEKLENEN = {911: "ayni", 912: "ayni", 913: "supheli", 914: "supheli", 915: "supheli", 916: "kur_farki",
                  917: "ayni", 918: "supheli", 919: "supheli", 920: "supheli", 921: None}


def _sinif_kalemleri(db_path):
    from app.services.analytics import icgoru as I
    _x(db_path, SINIF_TOHUM)
    c = _conn(db_path)
    sql = dict(c.execute(f"SELECT oi.id, {M.fatura_fiyat_sinifi_sql()} FROM order_items oi "
                         "JOIN purchase_orders po ON po.id = oi.order_id WHERE oi.id BETWEEN 911 AND 921").fetchall())
    sup = c.execute(f"SELECT COUNT(*) FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                    f"WHERE oi.id BETWEEN 911 AND 921 AND {M.SUPHELI_FIYAT_SQL}").fetchone()[0]
    ks = [k for k in I._kapsam_kalemleri(c, None, None) if 911 <= k["id"] <= 921]
    c.close()
    return sql, sup, ks


def test_t47e_fatura_fiyat_sinifi_sql_python_birebir(db_path, admin_client):
    sql, sup, ks = _sinif_kalemleri(db_path)
    assert sql == SINIF_BEKLENEN
    assert {k["id"]: M.fatura_fiyat_sinifi(k) for k in ks} == SINIF_BEKLENEN
    assert sup == 6                                        # Tur 89: 915 + 920 eklendi (eski 4)


def test_t47e_supheli_toplama_girmez_tl_sinifi_kurla(db_path, admin_client):
    from app.services.analytics import icgoru as I
    _, _, ks = _sinif_kalemleri(db_path)
    o = I.fatura_farki_ozeti(ks, 1.0, 0.20)
    # Tur 90-B: 916 'kur_farki' (fatura günü kuru yok, oran kurla ×1,1) — karşılaştırmaya ve TL toplamına GİRMEZ, ayrı
    # sayılır (eski: 'tl', +300 TL fazla). Karşılaştırılan 4 → 3.
    assert o["supheli"] == 6 and o["haric"].get("supheli") == 6 and o["karsilastirilan"] == 3
    assert o["fatura_kur_farki"] == 1 and o["haric"].get("fatura_kur_farki") == 1
    # fazla: 911 (125−100)×10 = 250 TL · 917 (12−10)×10×30 = 600 TL · eksik: 912
    # (80−100)×10 = 200 TL. Şüpheli 6 kalem YOK — Tur 89: 915 (satır toplamı, eski 9.000 TL) ve 920 (×5 bant dışı, eski
    # 12.000 TL) artık uyumsuz; satır toplamı alt kümesi 913 + 915.
    assert o["fazla_kalem"] == 2 and abs(o["fazla_try"] - (250 + 600)) < 1e-6
    assert o["satir_toplami"] == 2
    assert o["eksik_kalem"] == 1 and o["eksik_try"] == 200.0
    assert o["birim_fiyat"]["tl_sinifi"] == 0 and o["birim_fiyat"]["supheli"] == 6     # Tur 90-B: 916 artık kur_farki
    u = I.uclu_ozeti(ks, 0.20, 1.0)
    assert u["supheli"] == 6 and u["haric"]["supheli"] == 6
    assert ("birim/tutar uyumsuz 6 kalem (toplama girmez · 2 kalemde faturaya satır toplamı yazılmış)"
            in I._haric_notu(o["haric"], o["satir_toplami"]))


def test_t47e_fiyat_farki_sql_sinifa_bagli(db_path, admin_client):
    _x(db_path, SINIF_TOHUM)
    c = _conn(db_path)
    r = dict(c.execute(f"SELECT oi.id, {M.fiyat_farki_sql()} FROM order_items oi JOIN purchase_orders po "
                       "ON po.id = oi.order_id WHERE oi.id IN (913, 916, 917)").fetchall())
    c.close()
    assert r[913] is None                                  # şüpheli → toplama girmez
    # Tur 90-B: 916 'kur_farki' (fatura günü kuru yok, oran kurla ×1,1 > %3) → fiyat farkı YOK, toplama girmez (eski:
    # kalem kuruyla (330 − 10×30)×10 = 300 TL). Fatura günü kurlu 'tl' farkı test_t90b_kur_farki'de sınanır.
    assert r[916] is None
    assert r[917] == 20.0                                  # ayni: (12 − 10) × 10 (kalem para biriminde)
