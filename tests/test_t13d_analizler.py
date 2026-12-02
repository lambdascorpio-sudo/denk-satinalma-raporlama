"""Tur 14 T13D — Tur 13 sütunlarıyla açılan analizler (termin · fatura · kapanma) + iptal kalem hariç tutma.
Tüm veri UYDURMADIR (firma/tedarikçi/ürün adları sahte). Beklenen sayılar fixture'dan elle hesaplandı (yorumlarda)."""
import sqlite3

import pytest

from app.services.analytics import icgoru as I

REF = "2026-06-30"      # fixture'daki en son onay tarihi = veri tarihi


def _x(db_path, sql):
    from app.database import anahtar_tamamla
    c = sqlite3.connect(db_path)
    c.executescript(sql)
    anahtar_tamamla(c)      # T15A: ham SQL fixture'ı saklı anahtarları (invoice_key …) importer gibi doldurur
    c.commit()
    c.close()


# ─── Fixture: termin (O1, tedarikçi 1) · fatura (O2–O4, tedarikçi 2) · farklı tedarikçide aynı no (O5) ───────────
TOHUM = """
INSERT INTO companies(id, code, name) VALUES(1, 'U01', 'Uyd Firma');
INSERT INTO suppliers(id, name) VALUES(1, 'Uyd Termin Tedarik'), (2, 'Uyd Fatura Tedarik');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate) VALUES
  (1, 'U-1', 1, 1, '2026-01-15', 'TL', NULL),
  (2, 'U-2', 1, 2, '2026-02-01', 'TL', NULL),
  (3, 'U-3', 1, 2, '2026-03-01', 'USD', 30),
  (4, 'U-4', 1, 2, '2026-06-30', 'USD', NULL),
  (5, 'U-5', 1, 1, '2026-04-01', 'TL', NULL);
INSERT INTO order_items(id, order_id, quantity, unit_price, amount_excl_tax, delivery_status, invoice_status,
                        received_qty, stock_entry_date, promised_date, invoice_amount, invoice_no, line_status, closed_date,
                        invoice_unit_price)
VALUES
  -- O1 termin: k1 zamanında tam · k2 10 gün geç · k3 gecikmiş açık 121 · k4 kısmi zamanında, kalanı 140 gün gecikmiş
  (11, 1, 1, 100, 100, 'OK',     NULL, 1, '2026-02-05', '2026-02-10', NULL, NULL, 'kapandi', '2026-02-05', NULL),
  (12, 1, 1, 100, 100, 'OK',     NULL, 1, '2026-02-20', '2026-02-10', NULL, NULL, 'kapandi', '2026-02-25', NULL),
  (13, 1, 1, 100, 100, 'Hiç',    NULL, 0, NULL,         '2026-03-01', NULL, NULL, NULL, NULL, NULL),
  (14, 1, 2, 100, 200, 'Kısmen', NULL, 1, '2026-02-01', '2026-02-10', NULL, NULL, NULL, NULL, NULL),
  -- değerlendirilmez: k5 termini gelmedi · k6 termin boş · k7 stok girişi boş · k8 iptal · k9 teslim durumu boş
  (15, 1, 1, 100, 100, 'Hiç',    NULL, 0, NULL,         '2026-12-01', NULL, NULL, NULL, NULL, NULL),
  (16, 1, 1, 100, 100, 'OK',     NULL, 1, '2026-02-01', NULL,         NULL, NULL, 'kapandi', '2026-01-10', NULL),
  (17, 1, 1, 100, 100, 'OK',     NULL, 1, NULL,         '2026-02-10', NULL, NULL, 'kapandi', NULL, NULL),
  (18, 1, 1, 100, 100, 'Hiç',    NULL, 0, NULL,         '2026-01-01', NULL, NULL, 'iptal', '2026-01-20', NULL),
  (19, 1, 1, 100, 100, NULL,     NULL, NULL, NULL,      '2026-02-01', NULL, NULL, NULL, NULL, NULL),
  -- Tur 47 B: fatura = son sütun fatura birim fiyatı × gelen (invoice_amount Canias'ta yok, artık okunmaz)
  -- O2 (TL): f1 eşleşir · f2 200 fazla fatura · f4 faturasız 500 · f5 kısmi teslim 400 = fatura 400 (sipariş 800) · f6 iptal
  (21, 2, 1, 1000, 1000, 'OK',   'OK',     1, '2026-02-10', NULL, 1000, '0000123', NULL, NULL, 1000),
  (22, 2, 1, 1000, 1000, 'OK',   'OK',     1, '2026-02-10', NULL, 1200, '0000123', NULL, NULL, 1200),
  (24, 2, 1, 500,  500,  'OK',   'Hiç',    1, '2026-02-10', NULL, NULL, NULL,      NULL, NULL, 0),
  (25, 2, 4, 200,  800,  'Kısmen', 'Kısmen', 2, '2026-02-10', NULL, 400, '555',   NULL, NULL, 200),
  (26, 2, 1, 300,  300,  'OK',   'OK',     1, '2026-02-10', NULL, 300,  '999',     'iptal', '2026-02-11', 300),
  -- O3 (USD kur 30): f3 fatura 90 < sipariş 100 → 10 USD = 300 TL eksik · aynı fatura no '123' (mükerrer)
  (23, 3, 1, 100,  100,  'OK',   'OK',     1, '2026-03-10', NULL, 90,   '123',     NULL, NULL, 90),
  -- O4 (USD kur yok): f7 fazla fatura ama TL'ye çevrilemez
  (27, 4, 1, 100,  100,  'OK',   'OK',     1, '2026-06-30', NULL, 120,  '777',     NULL, NULL, 120),
  -- O5 (tedarikçi 1): aynı no '123' başka tedarikçide → mükerrer DEĞİL
  (28, 5, 1, 50,   50,   'OK',   'OK',     1, '2026-04-05', NULL, 50,   '123',     NULL, NULL, 50);
"""


@pytest.fixture
def tohum(db_path, admin_client):      # admin_client şemayı kurar (init_db)
    _x(db_path, TOHUM)
    return db_path


def _kalemler(db_path, *ids):
    """İçgörü motorunun kalem sorgusu (I._KALEM_SQL) — fonksiyonlar gerçek satır sözlükleriyle sınanır."""
    from app.services.analytics import metrikler as M
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    sql = I._KALEM_SQL.format(cur=M.para_birimi_sql(), ukey=M.birim_sql(), kur=M.spend_sql("1.0"),
                              tl=M.spend_sql(), flt="")
    ks = {r["id"]: dict(r) for r in c.execute(sql)}
    c.close()
    return [ks[i] for i in ids] if ids else list(ks.values())


def _kart(client, yol, key):
    r = client.get(f"/api/icgoru/{yol}")
    assert r.status_code == 200, r.text
    return next(x for x in r.json()["items"] if x["key"] == key)


# ─── 1. termin: gercek_otif · gecikme_gunu · kalem_gecikme · teslim_guvenilirligi ──────────────────────────

def test_termin_siniflari_tek_tek(tohum):
    ks = {k["id"]: k for k in _kalemler(tohum, 11, 12, 13, 14, 15, 16, 17, 18, 19)}
    beklenen = {11: ("zamaninda_tam", 5), 12: ("gec_tam", 10), 13: ("gecikmis_acik", 121), 14: ("eksik_gecikmis", 140),
                15: ("bekliyor", None), 16: ("termin_yok", None), 17: ("tarih_yok", None), 18: ("iptal", None),
                19: ("durum_yok", None)}
    assert {i: I.termin_sinifi(k, REF) for i, k in ks.items()} == beklenen


def test_termin_ozeti_otif_guvenilirlik_gecikme(tohum):
    o = I.termin_ozeti(_kalemler(tohum, 11, 12, 13, 14, 15, 16, 17, 18, 19), REF)
    assert o["degerlendirilen"] == 4                     # k1..k4
    assert o["otif_pct"] == 25.0                         # yalnız k1 zamanında VE tam
    assert o["guvenilirlik_pct"] == 50.0                 # k1 + k4 (termine kadar teslimat başladı)
    assert (o["gec_kalem"], o["gecikmis_acik"]) == (3, 2)
    assert (o["ort_gecikme"], o["en_cok_gecikme"], o["medyan_gecikme"]) == (90.3, 140, 121)
    # basis: termini boş kalem hesaba girmez, sayısı söylenir
    assert o["haric"] == {"termin_yok": 1, "durum_yok": 1, "tarih_yok": 1, "iptal": 1, "bekliyor": 1}


def test_tedarikci_cekmecesi_termin_kartlari(tohum, admin_client):
    otif = _kart(admin_client, "tedarikci/1", "gercek_otif")
    assert otif["status"] == "hesaplandi" and otif["value"] == 25.0 and otif["basis"]["records"] == 4
    assert "termini boş 2" in otif["basis"]["text"]          # k6 + O5 kalemi
    gec = _kart(admin_client, "tedarikci/1", "gecikme_gunu")
    assert gec["value"] == 90.3 and gec["basis"]["gecikmis_acik"] == 2
    guv = _kart(admin_client, "tedarikci/1", "teslim_guvenilirligi")
    assert guv["value"] == 50.0


def test_kalem_cekmecesi_gecikme_karti(tohum, admin_client):
    assert _kart(admin_client, "kalem/13", "kalem_gecikme")["value"] == 121
    k = _kart(admin_client, "kalem/16", "kalem_gecikme")
    assert k["status"] == "hesaplanamaz" and "boş" in k["reason"]        # termin boş → 0 değil
    assert _kart(admin_client, "kalem/18", "kalem_gecikme")["status"] == "hesaplanamaz"   # iptal


def test_ozet_zamaninda_yarisi_acilir(tohum, admin_client):
    j = admin_client.get("/api/analiz/ozet-ek").json()
    z = j["teslim"]["zamaninda"]
    # O1'den 4 değerlendirilen kalem; zamanında VE tam 1 (k1) · O2–O5 termini boş → hariç
    # Tur 17 H1: Özet "Zamanında ve tam" = OTIF (tek tanım); tamlık aranmayan oran (k1, k4 = %50) guvenilirlik_pct'de
    assert (z["pct"], z["zamaninda_kalem"], z["degerlendirilen_kalem"]) == (25.0, 1, 4)
    assert z["guvenilirlik_pct"] == 50.0
    assert all(k["key"] != "zamaninda" for k in j["kilitli"])


# ─── 2. fatura: fatura_siparis_farki · faturalanmamis_tutar · mukerrer_fatura · uclu_eslesme_tutar ─────────

def test_fatura_siparis_farki(tohum):
    o = I.fatura_farki_ozeti(_kalemler(tohum, 21, 22, 23, 24, 25, 26, 27))
    # Tur 47 B: f5 (Kısmen fatura, br eşit) artık karşılaştırılır — fatura miktarı = gelen; teslimi süren kalemde miktar
    # farkı aranmaz → fark yok. f4 fatura br 0 + 'Hiç' = faturasız (sayılır)
    assert (o["karsilastirilan"], o["farkli"]) == (5, 3)             # f1 f2 f3 f5 f7 · farklı f2 f3 f7
    assert (o["fazla_kalem"], o["fazla_try"]) == (2, 200.0)          # f2 200 TL · f7 kur yok (TL'ye girmez)
    assert (o["eksik_kalem"], o["eksik_try"], o["kur_yok"]) == (1, 300.0, 1)   # f3 10 USD × 30
    assert o["haric"] == {"faturasiz": 1, "iptal": 1}
    assert (o["faturasiz"], o["fiyatsiz_faturali"]) == (1, 0)
    assert o["fiyat_farki"]["fazla_try"] == 200.0 and o["miktar_farki"]["fazla_kalem"] == 0


def test_faturalanmamis_tutar(tohum):
    o = I.faturalanmamis_ozeti(_kalemler(tohum, 21, 22, 23, 24, 25, 26, 27))
    assert o["hesaplanan"] == 6                                     # iptal f6 hariç
    # Tur 47 B: faturalı kalemde fatura miktarı = gelen → kalan yok (f3'ün fiyat farkı faturalanmamış DEĞİL, fatura farkı)
    assert (o["kalem"], o["tutar_try"]) == (1, 500.0)                # f4 500 TL (br 0 + 'Hiç' → faturasız)


def test_mukerrer_fatura_anahtar_ve_ayni_siparis_kurali(tohum):
    g = I.mukerrer_fatura_gruplari(_kalemler(tohum))
    assert len(g["gruplar"]) == 1
    m = g["gruplar"][0]
    # '0000123' (O2, iki kalem — aynı sipariş tek başına mükerrer değil) + '123' (O3) aynı anahtar; O5 başka tedarikçi
    assert (m["supplier_id"], m["siparis"], m["kalem"]) == (2, [2, 3], 3)
    assert m["tutar_try"] == 2700.0                                 # ilk sipariş dışı: O3 fatura 90 USD × 30


def test_mukerrer_ayni_siparisin_cok_kalemi_mukerrer_degil(tohum):
    assert I.mukerrer_fatura_gruplari(_kalemler(tohum, 21, 22))["gruplar"] == []


def test_uclu_eslesme(tohum):
    o = I.uclu_ozeti(_kalemler(tohum, 21, 22, 23, 24, 25, 26, 27))
    # Tur 47 G: f5 teslimi süren (Kısmen) kalem — teslim farkı aranmaz (fatura farkı miktar kuralıyla aynı) → eşleşti
    assert (o["karsilastirilan"], o["eslesti"], o["fatura_farki"], o["teslim_farki"]) == (5, 2, 3, 0)
    assert (o["fark_try"], o["kur_yok"]) == (500.0, 1)              # 200 + 300 (f7 kur yok)
    assert o["haric"] == {"iptal": 1, "faturasiz": 1}                # Tur 47 B: f4 br 0 + 'Hiç' = faturasız


def test_bulgular_mukerrer_ve_fazla_fatura(tohum, admin_client):
    by = {b["kural"]: b for b in admin_client.get("/api/bulgular/").json()["items"]}
    m, f = by["mukerrer-fatura"], by["fatura-farki"]
    assert (m["hesap"], m["sayi"], m["tutar_try"]) == ("bulgu", 1, 2700.0)
    assert (f["hesap"], f["sayi"], f["tutar_try"], f["kur_yok"]) == ("bulgu", 2, 200.0, 1)


def test_siparis_cekmecesi_fatura_ve_kapanma(tohum, admin_client):
    f = _kart(admin_client, "siparis/2", "fatura_siparis_farki")
    assert (f["value"], f["impact_try"], f["basis"]["records"]) == (1, 200.0, 3)     # O2: f1 f2 f5 (Tur 47 B) karşılaştırıldı
    u = _kart(admin_client, "siparis/2", "faturalanmamis_tutar")
    assert u["value"] == 500.0
    k = _kart(admin_client, "siparis/1", "kapanma_suresi")
    # k1 21 gün, k2 41 gün · k7 tarih yok, k6 kapanış onaydan önce → hariç, sayısı söylenir
    assert (k["value"], k["basis"]["records"]) == (31, 2)
    assert "stok giriş tarihi boş" not in k["basis"]["text"] and "kapanışı onaydan önce 1" in k["basis"]["text"]


def test_kalem_uclu_karti(tohum, admin_client):
    assert _kart(admin_client, "kalem/21", "uclu_eslesme_tutar")["value"] == 0
    k = _kart(admin_client, "kalem/25", "uclu_eslesme_tutar")
    assert k["value"] == 0 and "sinif" not in k["basis"]          # Tur 47 G: teslimi süren kalemde teslim farkı yok
    f = _kart(admin_client, "kalem/22", "uclu_eslesme_tutar")
    assert f["basis"]["sinif"] == "fatura_farki" and f["impact_try"] == 200.0


# ─── 3. boş veri → kilit (0 değil) · katalog ────────────────────────────────────────────────────────────────

BOS = """
INSERT INTO companies(id, code, name) VALUES(1, 'U01', 'Uyd Firma');
INSERT INTO suppliers(id, name) VALUES(1, 'Uyd Bos');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency) VALUES
  (1, 'B-1', 1, 1, '2026-01-15', 'TL');
INSERT INTO order_items(id, order_id, quantity, unit_price, amount_excl_tax, delivery_status, invoice_status,
                        received_qty, stock_entry_date) VALUES (1, 1, 1, 100, 100, 'OK', 'OK', 1, '2026-01-20');
"""


def test_bos_veri_kilitli_ve_etiket_katalogdan(db_path, admin_client):
    _x(db_path, BOS)
    from app.services.capabilities import katalog_yukle
    etiket = {c["key"]: c["label"] for c in katalog_yukle()["sutunlar"]}
    k = _kart(admin_client, "kalem/1", "kalem_gecikme")
    assert (k["status"], k["value"], k["column"]) == ("kilitli", None, etiket["soz_teslim_tarihi"])
    assert _kart(admin_client, "kalem/1", "uclu_eslesme_tutar")["column"] == etiket["fatura_tutari_no"]
    for key in ("gercek_otif", "gecikme_gunu", "teslim_guvenilirligi"):
        assert _kart(admin_client, "tedarikci/1", key)["status"] == "kilitli"
    for key in ("fatura_siparis_farki", "faturalanmamis_tutar", "kapanma_suresi"):
        assert _kart(admin_client, "siparis/1", key)["status"] == "kilitli"
    by = {b["kural"]: b for b in admin_client.get("/api/bulgular/").json()["items"]}
    for kural in ("mukerrer-fatura", "fatura-farki"):
        assert by[kural]["hesap"] == "kilitli" and by[kural]["tutar_try"] is None and by[kural]["sayi"] is None
    j = admin_client.get("/api/analiz/ozet-ek").json()
    assert j["teslim"]["zamaninda"] == "kilitli" and any(k["key"] == "zamaninda" for k in j["kilitli"])


def test_katalog_hesap_yok_kalkti_ceza_kilitli(db_path, admin_client):
    _x(db_path, TOHUM)
    an = {a["key"]: a for a in admin_client.get("/api/capabilities/katalog").json()["analizler"]}
    for key in ("gercek_otif", "gecikme_gunu", "kalem_gecikme", "teslim_guvenilirligi", "fatura_siparis_farki",
                "faturalanmamis_tutar", "mukerrer_fatura", "uclu_eslesme_tutar", "kapanma_suresi"):
        assert "hesap_yok" not in an[key] and "kilit_nedeni" not in an[key], key
    assert an["gecikme_cezasi"].get("kilit_nedeni")                  # ceza oranı verisi yok → kilitli kalır


def test_katalog_bos_veride_kilitli_sutun_ister(db_path, admin_client):
    _x(db_path, BOS)
    an = {a["key"]: a for a in admin_client.get("/api/capabilities/katalog").json()["analizler"]}
    assert "soz_teslim_tarihi" in an["gercek_otif"]["eksik"]
    assert "siparis_durumu_kapanma" in an["kapanma_suresi"]["eksik"]
    assert "fatura_tutari_no" in an["mukerrer_fatura"]["eksik"]


# ─── 4. iptal kalem hariç tutma — TÜM sayaçlarda aynı tanım (eşitlik testi) ──────────────────────────────────

IPTAL_TABAN = """
INSERT INTO companies(id, code, name) VALUES(1, 'U01', 'Uyd Firma');
INSERT INTO suppliers(id, name) VALUES(1, 'Uyd Iptal Tedarik'), (2, 'Uyd Iptal Ikinci');
INSERT INTO products(id, code, name) VALUES(1, 'UY-1', 'Uyd Iptal Urun');
INSERT INTO settings(key, value) VALUES('analiz_tek_kaynak_esik_tl', '100');   -- T13D2: tek kaynak eşiği fixture'a göre
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency) VALUES
  (1, 'I-1', 1, 1, '2026-01-01', 'TL'), (2, 'I-2', 1, 1, '2026-06-30', 'TL');
INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status,
                        invoice_status, received_qty, stock_entry_date) VALUES
  (1, 1, 1, 1, 100, 100, 'Hiç', 'Hiç', 0, NULL),             -- açık (bekleyen), gecikmiş
  (2, 1, 1, 1, 200, 200, 'OK',  'Hiç', 1, '2026-01-10'),     -- faturası gelmemiş, geç fatura
  (3, 2, 1, 1, 300, 300, 'OK',  'OK',  1, '2026-06-30');     -- ürün 1: 2 sipariş, tek tedarikçi, 600 TL → tek kaynak
"""
IKIZ = """
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency) VALUES
  (3, 'I-3', 1, 1, '2026-01-01', 'TL');
INSERT INTO order_items(id, order_id, quantity, unit_price, amount_excl_tax, delivery_status, invoice_status,
                        received_qty, stock_entry_date, line_status) VALUES
  (11, 3, 1, 1000, 1000, 'Hiç', 'Hiç', 0, NULL, {d}),           -- yalnız iptal kalemli sipariş: bekleyen sipariş olmaz
  (13, 1, 1, 4000, 4000, 'Kısmen', 'Hiç', 0, NULL, {d}),        -- var olan açık siparişe iptal kalem
  (12, 1, 1, 2000, 2000, 'OK',  'Hiç', 1, '2026-01-10', {d});   -- faturası gelmemiş ikizi
-- T13D2: iptal kalem harcama, tek kaynak, erken fatura ve faturalı-teslimsiz hesabına da GİRMEZ
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency) VALUES
  (4, 'I-4', 1, 2, '2026-03-01', 'TL');
INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status,
                        invoice_status, received_qty, stock_entry_date, invoice_date, line_status) VALUES
  (14, 4, 1, 1, 500, 500, 'Hiç', 'OK', 0, NULL, '2026-03-05', {d});  -- ikinci tedarikçi + faturalı teslimsiz/erken
"""


def _sayaclar(c) -> dict:
    risk = c.get("/api/analytics/risk?limit=500").json()
    rs = c.get("/api/analytics/risky-suppliers").json()
    bul = {b["kural"]: b for b in c.get("/api/bulgular/").json()["items"]}
    sip = {x["key"]: x for x in c.get("/api/icgoru/siparis/1").json()["items"]}
    ted = {x["key"]: x for x in c.get("/api/icgoru/tedarikci/1").json()["items"]}
    kpi = c.get("/api/analytics/kpis").json()
    trend = c.get("/api/analytics/monthly-trend").json()
    return {
        "risk_faturasiz": risk["totals"]["late_invoice_suppliers"],
        "risk_acik": (risk["totals"]["old_pending_orders"], risk["basis"]["old_pending_orders"]["item_count"]),
        "gec_fatura": rs["basis"]["late_invoice"]["item_count"],
        "bekleyen_siparis_suzgeci": c.get("/api/orders/?status=pending_delivery").json()["total"],
        "bul_acik90": (bul["acik-90"]["sayi"], bul["acik-90"]["tutar_try"]),
        "bul_gec_fatura": (bul["faturasiz-30"]["sayi"], bul["faturasiz-30"]["tutar_try"]),
        "acik_taahhut": c.get("/api/analiz/ozet-ek").json()["acik_taahhut"],
        "sip_acik_kalem": (sip["acik_kalem"]["value"], sip["acik_kalem"]["impact_try"], sip["acik_kalem"]["basis"]["records"]),
        "ted_acik": (ted["acik_teslim"]["value"], ted["acik_teslim"]["basis"]["records"]),
        "ted_faturasiz": (ted["faturasiz"]["value"], ted["faturasiz"]["basis"]["records"]),
        # T13D2 — harcama ve iptalden etkilenen diğer hesaplar
        "harcama_kpi": c.get("/api/analytics/kpis").json()["total_spend"],
        "tek_kaynak": (risk["totals"]["single_source_products"], risk["basis"]["single_source_products"]["count"]),
        "erken_fatura": len(rs["early_invoice"]),
        "faturali_teslimsiz": _anahtar(c.get("/api/analiz/nakit").json(), "faturali_teslimsiz")["kalem"],
        # Tur 15B — sipariş / kalem SAYIM uçları: ana sayı iptal dışı (iptal ayrı alanda)
        "kpi_sayim": (kpi["order_count"], kpi["basis"]["item_count"]),
        "trend_sayim": (sum(r["order_count"] for r in trend), sum(r["item_count"] for r in trend)),
    }


def _anahtar(d, k):
    """Yanıtta iç içe `k` anahtarının ilk değeri (yanıt yapısına bağlı kalmamak için)."""
    if isinstance(d, dict):
        if k in d:
            return d[k]
        for v in d.values():
            r = _anahtar(v, k)
            if r is not None:
                return r
    return None


def test_iptal_kalem_hicbir_acik_faturasiz_sayaca_girmez(db_path, admin_client):
    _x(db_path, IPTAL_TABAN)
    once = _sayaclar(admin_client)
    _x(db_path, IKIZ.format(d="'iptal'"))
    assert _sayaclar(admin_client) == once
    # Tur 15B: iptal ayrı sayılır — sayının dayanağı (yalnız iptal kalemli 2 sipariş, 4 iptal kalem)
    ip = admin_client.get("/api/analytics/kpis").json()["basis"]["iptal"]
    assert (ip["siparis"], ip["kalem"]) == (2, 4)


def test_iptal_esitlik_testi_duyarli_durum_bossa_eski_davranis(db_path, admin_client):
    """Karşı sınama: aynı ikizler line_status BOŞ gelirse (sütun yüklenmemiş) HER sayaç değişir — eşitlik testi
    sayaçları gerçekten okuyor, line_status NULL bugünkü davranış."""
    _x(db_path, IPTAL_TABAN)
    once = _sayaclar(admin_client)
    _x(db_path, IKIZ.format(d="NULL"))
    sonra = _sayaclar(admin_client)
    degismeyen = [k for k in once if once[k] == sonra[k]]
    assert degismeyen == []


def test_iptal_tanimi_tek_yer():
    from app.services.analytics import metrikler as M
    assert M.IPTAL_DISI in M.BEKLEYEN_KALEM and M.IPTAL_DISI in M.FATURASIZ_KALEM
    from app.routers.analytics import gec_fatura_frm
    assert M.IPTAL_DISI in gec_fatura_frm("")
    # Tur 47 A: açık tanımı stok giriş tarihine bakar (Python eşi anahtarı ister) — boş = teslim edilmemiş
    k = {"delivery_status": "Hiç", "invoice_status": "Hiç", "line_status": "iptal", "stock_entry_date": None}
    assert not I._bekleyen(k) and not I._faturasiz({**k, "delivery_status": "OK"})
    assert I._bekleyen({**k, "line_status": None}) and I._faturasiz({**k, "delivery_status": "OK", "line_status": None})
