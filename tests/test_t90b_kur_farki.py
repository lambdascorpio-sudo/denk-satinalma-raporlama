"""Tur 90-B — fatura sapmasında kur farkı (karar 2026-11-16: "sipariş 4 €, fatura 200 ₺; fark varmış gibi algılanıyor").

TL faturalı dövizli kalemde fark FATURA GÜNÜ kuruyla (fk) ölçülür; aradaki kur hareketi fiyat farkı DEĞİLDİR. fk = aynı
firmada, dönem tarihi fatura tarihine eşit, aynı PB'li siparişlerin kalem kuru (en çok %2 ayrışıyorsa ortalama, değilse
bilinmiyor). Kural (KAPI 2026-11-16):
  fk VAR → r = fatura br ÷ (sipariş br × fk); fiyat farkı fk ile, kur farkı = sipariş br × (fk − kalem kuru) × gelen AYRI.
  fk YOK → kalem kuruyla oran ±tolerans (%3) içi 'tl' ama fiyat farkı 0 · dışı ama bantta 'kur_farki' (toplama girmez) ·
  bant dışı 'supheli'. EUR → EUR değişmez. SQL sınıflayıcı ile Python eşi birebir (fuzz: 2000 uydurma kalem).
Veriler UYDURMADIR; beklenenler fikstürden elle hesaplandı."""
import random
import sqlite3

import pytest

from app.services.analytics import icgoru as I
from app.services.analytics import metrikler as M

# O1: kalemlerin siparişi (EUR, kalem kuru 45, 2026-06-01) · O3/O4: 2026-07-10 tarihli iki EUR siparişi (kur 50 → fk 50,
# "aynı gün 2 siparişin kurundan") · O5/O6: 2026-08-05 tarihli kurları %4 ayrışan iki sipariş (50 / 52 → fk bilinmiyor).
# 2026-06-20 tarihli EUR siparişi YOK (fk bilinmiyor).
TOHUM = """
INSERT INTO companies(id, code, name) VALUES (1, 'K01', 'Uyd Kur Firma');
INSERT INTO suppliers(id, name, supplier_code, vkn) VALUES (1, 'Uyd Kur Ted', 'KT-1', '8890000001');
INSERT INTO products(id, code, name) VALUES (1, 'KU-1', 'Uyd Kur Urun');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency,
                            exchange_rate) VALUES
  (1, 'K-1', 1, 1, '2026-06-01', '2026-06-01', 'PO001', 'EUR', 45.0),
  (3, 'K-3', 1, 1, '2026-07-10', '2026-07-10', 'PO001', 'EUR', 50.0),
  (4, 'K-4', 1, 1, '2026-07-10', '2026-07-10', 'PO001', 'EUR', 50.0),
  (5, 'K-5', 1, 1, '2026-08-05', '2026-08-05', 'PO001', 'EUR', 50.0),
  (6, 'K-6', 1, 1, '2026-08-05', '2026-08-05', 'PO001', 'EUR', 52.0);
INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status, invoice_status,
                        received_qty, stock_entry_date, invoice_unit_price, currency, exchange_rate, invoice_currency,
                        invoice_date, invoice_no) VALUES
  (901, 1, 1, 10, 4, 40, 'OK', 'OK', 10, '2026-06-05', 200,    'EUR', 45.0, NULL,  '2026-06-20', 'KF-1'),
  (902, 1, 1, 10, 4, 40, 'OK', 'OK', 10, '2026-06-05', 200,    'EUR', 45.0, NULL,  '2026-07-10', 'KF-2'),
  (903, 1, 1, 10, 4, 40, 'OK', 'OK', 10, '2026-06-05', 250,    'EUR', 45.0, NULL,  '2026-07-10', 'KF-3'),
  (904, 1, 1, 10, 4, 40, 'OK', 'OK', 10, '2026-06-05', 183.6,  'EUR', 45.0, NULL,  '2026-06-20', 'KF-4'),
  (905, 1, 1, 10, 4, 40, 'OK', 'OK', 10, '2026-06-05', 185.4,  'EUR', 45.0, 'TL',  '2026-06-20', 'KF-5'),
  (906, 1, 1, 10, 4, 40, 'OK', 'OK', 10, '2026-06-05', 185.58, 'EUR', 45.0, NULL,  '2026-06-20', 'KF-6'),
  (907, 1, 1, 10, 4, 40, 'OK', 'OK', 10, '2026-06-05', 200,    'EUR', 45.0, NULL,  '2026-08-05', 'KF-7'),
  (908, 1, 1, 10, 4, 40, 'OK', 'OK', 10, '2026-06-05', 4.4,    'EUR', 45.0, 'EUR', '2026-07-10', 'KF-8'),
  (909, 1, 1, 10, 4, 40, 'OK', 'OK', 10, '2026-06-05', 4.4,    'EUR', 45.0, NULL,  '2026-07-10', 'KF-9'),
  (930, 3, 1, 1, 1, 1, 'OK', NULL, 1, '2026-07-11', NULL, 'EUR', 50.0, NULL, NULL, NULL),
  (940, 4, 1, 1, 1, 1, 'OK', NULL, 1, '2026-07-11', NULL, 'EUR', 50.0, NULL, NULL, NULL),
  (950, 5, 1, 1, 1, 1, 'OK', NULL, 1, '2026-08-06', NULL, 'EUR', 50.0, NULL, NULL, NULL),
  (960, 6, 1, 1, 1, 1, 'OK', NULL, 1, '2026-08-06', NULL, 'EUR', 52.0, NULL, NULL, NULL);
"""
# 901: 200 ₺ ÷ (4 € × 45) = ×1,111 — fk yok, tolerans dışı → kur farkı olabilir
# 902: fk 50 → ×1,00 'tl', fiyat farkı 0, kur farkı 4 × (50 − 45) × 10 = 200 TL
# 903: fk 50 → ×1,25 'tl' (5 €'luk TL), fiyat farkı (250 − 200) × 10 = 500 TL, kur farkı 200 TL
# 904: ×1,02 (tolerans içi) · 905: ×1,03 (sınır dahil, fatura PB dökümden TL) → 'tl', fark 0 · 906: ×1,031 → kur_farki
# 907: o günün kurları %4 ayrışıyor → fk bilinmiyor → kur_farki · 908/909: EUR → EUR (×1,1 'ayni'; 909 tahmin) fark 180 TL
SINIF = {901: "kur_farki", 902: "tl", 903: "tl", 904: "tl", 905: "tl", 906: "kur_farki", 907: "kur_farki", 908: "ayni",
         909: "ayni"}
FK = {902: 50.0, 903: 50.0}
KUR_FARKI_TL = {902: 200.0, 903: 200.0}
FARK_TL = {901: None, 902: 0.0, 903: 500.0, 904: 0.0, 905: 0.0, 906: None, 907: None, 908: 180.0, 909: 180.0}
KUR_FARKI_OLABILIR = {901, 906, 907}
SAPMA = {903, 908, 909}
IDLER = tuple(SINIF)


@pytest.fixture
def tohum(db_path, admin_client):
    c = sqlite3.connect(db_path)
    c.executescript(TOHUM)
    c.commit()
    c.close()
    I.onbellek_temizle()
    return db_path


def _conn(db_path):
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    return c


def _sql(db_path, ifade, alt=900, ust=999):
    c = _conn(db_path)
    try:
        return dict(c.execute(f"SELECT oi.id, {ifade} FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                              f"WHERE oi.id BETWEEN ? AND ?", (alt, ust)).fetchall())
    finally:
        c.close()


def _kalemler(db_path, alt=900, ust=999):
    I.onbellek_temizle()
    c = _conn(db_path)
    try:
        return {k["id"]: k for k in I._kapsam_kalemleri(c, None, None) if alt <= k["id"] <= ust}
    finally:
        c.close()


def _get(client, yol, **q):
    r = client.get(yol, params=q)
    assert r.status_code == 200, r.text
    return r.json()


def _ayarla(client, deger):
    return client.put(f"/api/settings/{M.FATURA_KUR_TOL_AYARI}", json={"value": deger}).status_code


def _py_fark(k):
    """`fiyat_farki_sql`'in Python karşılığı (kalem PB'sinde): ayni/normal (fbr − sbr) × gelen · 'tl' + fk
    (fn − sbr × fk) ÷ kalem kuru × gelen · 'tl' fk yok (tolerans içi) 0 · diğerleri None."""
    c = M.fatura_fiyat_sinifi(k)
    if c not in ("ayni", "tl", "normal") or k["received_qty"] is None:
        return None
    if M.kur_toleransi_ici(k, c):
        return 0.0
    return (M.fatura_br_kalem_pb(k, c) - k["unit_price"]) * k["received_qty"] * M.fark_kuru_carpani(k, c)


# ─── senaryolar ─────────────────────────────────────────────────────────────────────────────────────────────────

def test_siniflar_ve_fatura_gunu_kuru(tohum):
    sinif = _sql(tohum, M.fatura_fiyat_sinifi_sql())
    fk = _sql(tohum, M.fatura_gunu_kuru_ifadesi_sql())
    adet = _sql(tohum, M.fatura_gunu_kuru_adet_sql())
    assert {i: sinif[i] for i in IDLER} == SINIF
    assert {i: v for i, v in fk.items() if v is not None} == FK
    assert adet[902] == adet[903] == 2                         # aynı gün 2 sipariş (K-3, K-4)
    ham = _sql(tohum, M.fatura_gunu_kuru_sql())
    assert ham[907] is None and ham[901] is None              # %4 ayrışan kurlar / o gün sipariş yok → bilinmiyor
    assert ham[908] is None                                   # fatura PB dökümden EUR → aranmaz
    assert ham[909] == 50.0                                   # tahminde aranır ama 'ayni' sınıfında KULLANILMAZ
    assert fk.get(909) is None


def test_fiyat_farki_ve_kur_farki_tutarlari(tohum):
    fark = _sql(tohum, f"{M.fiyat_farki_sql()} * po.exchange_rate")
    kf = _sql(tohum, M.kur_farki_tl_sql())
    for i, beklenen in FARK_TL.items():
        if beklenen is None:
            assert fark[i] is None, i                         # kur farkı olabilir: toplama girmez
        else:
            assert fark[i] == pytest.approx(beklenen, abs=1e-9), i
    assert {i: v for i, v in kf.items() if v is not None} == pytest.approx(KUR_FARKI_TL)


def test_kur_farki_olabilir_fiyat_farkina_girmez_ozet(tohum):
    ks = _kalemler(tohum)
    assert set(ks) >= set(IDLER)
    o = I.fatura_farki_ozeti([ks[i] for i in IDLER], 1.0, 0.20)
    assert o["fatura_kur_farki"] == len(KUR_FARKI_OLABILIR)
    assert o["kur_farki_kalem"] == 2 and o["kur_farki_try"] == pytest.approx(400.0)
    assert o["fazla_try"] == pytest.approx(500.0 + 180.0 + 180.0) and o["eksik_try"] is None   # eksik yönde satır yok
    b = I._birim_fiyat_ozeti([ks[i] for i in IDLER], 1.0)
    assert {k["id"] for k in b["farkli_kalemler"]} == SAPMA       # 902 (kur hareketi) · 904/905 (tolerans içi) yok
    assert b["fatura_kur_farki"] == len(KUR_FARKI_OLABILIR)


def test_ozet_sayac_liste_satiri(tohum, admin_client):
    d = _get(admin_client, "/api/acik-siparisler/")
    alt = d["kuyruklar"]["fatura"]["alt"]["fiyat"]
    lst = _get(admin_client, "/api/acik-siparisler/liste", kuyruk="fatura", alt="fiyat")
    sat = {s["item_id"]: s for s in lst["satirlar"] if 900 <= s["item_id"] <= 999}
    day = lst["dayanak"]
    assert set(sat) == SAPMA | KUR_FARKI_OLABILIR
    assert alt["sayi"] == len(SAPMA)                          # sapma sayısı: kur farkı olabilir GİRMEZ
    assert alt["fatura_kur_farki"] == day["fatura_kur_farki"] == len(KUR_FARKI_OLABILIR)
    assert len([s for s in sat.values() if s["fiyat_sinifi"] == "kur_farki"]) == len(KUR_FARKI_OLABILIR)
    assert alt["kur_farki_kalem"] == day["kur_farki_kalem"] == 2
    assert alt["kur_farki_try"] == day["kur_farki_try"] == pytest.approx(400.0)
    for i in KUR_FARKI_OLABILIR:
        assert sat[i]["tutar_try"] is None and sat[i]["kur_notu"].startswith(M.KUR_FARKI_ADI)
    assert sat[903]["tutar_try"] == pytest.approx(500.0) and sat[903]["kur_farki_try"] == pytest.approx(200.0)
    assert "Fatura günü kuru 50,00 (aynı gün 2 siparişin kurundan)" in sat[903]["kur_notu"]
    assert sat[908]["kur_notu"] is None and sat[908]["tutar_try"] == pytest.approx(180.0)


def test_cekmece_kur_notu_ve_kaynak(tohum, admin_client):
    o = _get(admin_client, "/api/orders/1")
    its = {i["id"]: i for i in o["items"]}
    assert its[902]["fatura_gunu_kuru"] == 50.0 and its[902]["kur_farki_try"] == pytest.approx(200.0)
    assert its[902]["fatura_kur_notu"] == ("Fatura günü kuru 50,00 (aynı gün 2 siparişin kurundan); kalem kuru 45,00")
    assert its[904]["fatura_kur_toleransi_ici"] is True
    assert its[904]["fatura_kur_notu"].startswith(M.KUR_TOLERANS_ADI) and "fiyat farkı 0" in its[904]["fatura_kur_notu"]
    assert its[901]["fatura_fiyat_sinifi"] == "kur_farki" and its[901]["fatura_kur_notu"].startswith(M.KUR_FARKI_ADI)
    assert its[901]["fatura_para_birimi"] == "TL" and its[901]["fatura_gunu_kuru"] is None
    assert its[908]["fatura_kur_notu"] is None and its[908]["fatura_para_birimi"] == "EUR"


def test_tolerans_sinir_ve_ayar(tohum, admin_client):
    s = _sql(tohum, M.fatura_fiyat_sinifi_sql())
    assert s[905] == "tl" and s[906] == "kur_farki"           # ×1,03 dahil · ×1,031 dışı
    assert _ayarla(admin_client, "5") == 200
    s = _sql(tohum, M.fatura_fiyat_sinifi_sql())
    assert s[906] == "tl" and s[901] == "kur_farki"           # %5: ×1,031 içeri; ×1,111 hâlâ dışı
    assert _sql(tohum, f"{M.fiyat_farki_sql()} * po.exchange_rate")[906] == 0.0
    assert _ayarla(admin_client, "0") == 200
    s = _sql(tohum, M.fatura_fiyat_sinifi_sql())
    assert s[904] == s[905] == "kur_farki" and s[902] == "tl"  # %0: fk'sız her sapma kur farkı olabilir; fk'lı değişmez
    assert _ayarla(admin_client, "") == 200
    assert _sql(tohum, M.fatura_fiyat_sinifi_sql())[906] == "kur_farki"


def test_rozet_liste_sayisi_ve_sonuc_satiri_kayit(tohum, admin_client):
    """Tur 90-B (ekran ölçümü: sayaç 2.280, liste 2.357): listede görünen satır = sapma sayısı + ayrı sayılanlar (KDV
    doğrulanamaz · kur farkı olabilir) — sekme rozeti bunu yazar (istemci `listede`). Sonuç satırı `n` = toplama giren
    (tutarı bilinen) satır; eskiden sabit 0 ("… 0 kayıttan"). TL toplamı yalnız fiyat farkından."""
    alt = _get(admin_client, "/api/acik-siparisler/")["kuyruklar"]["fatura"]["alt"]
    f = alt["fiyat"]
    lst = _get(admin_client, "/api/acik-siparisler/liste", kuyruk="fatura", alt="fiyat")
    ayri = lst["kdv_belirsiz"] + lst["kdv_tutarsiz"] + lst["fatura_kur_farki"]
    assert f["sayi"] + f["kdv_belirsiz"] + f["kdv_tutarsiz"] + f["fatura_kur_farki"] == lst["toplam"]
    assert lst["tablo_ozet"]["satir"] == lst["toplam"] and lst["fatura_kur_farki"] == len(KUR_FARKI_OLABILIR)
    tutarli = lst["toplam"] - ayri - lst["tutar_yok"]
    assert lst["tablo_ozet"]["n"] == tutarli and tutarli >= len(SAPMA)          # 0 değil
    sat = {s["item_id"]: s for s in lst["satirlar"] if 900 <= s["item_id"] <= 999}
    assert all(sat[i]["tutar_try"] is None for i in KUR_FARKI_OLABILIR)         # kur farkı olabilir toplama girmez
    assert lst["fazla_try"] == f["fazla_try"] and lst["tutar_try"] == f["tutar_try"]
    for a in ("miktar", "faturasiz", "fiyatsiz"):                               # diğer alt sekmeler: sayaç = liste
        if alt[a]["durum"] != "hesaplandi":
            continue
        la = _get(admin_client, "/api/acik-siparisler/liste", kuyruk="fatura", alt=a)
        assert alt[a]["sayi"] == la["toplam"] == la["tablo_ozet"]["satir"], a
        assert la["tablo_ozet"]["n"] == la["toplam"] - la["tutar_yok"], a
    lb = _get(admin_client, "/api/acik-siparisler/liste", kuyruk="baglanti")
    if lb["durum"] == "hesaplandi":
        assert lb["tablo_ozet"]["n"] == lb["toplam"] - lb["tutar_yok"]


def test_tablo_ozet_tl_yoksa_kayit_sayisi_yok():
    from app.services import tablo_filtre as TF
    assert TF.tablo_ozet(3, 5, None)["n"] is None                              # "0 kayıttan" değil
    assert TF.tablo_ozet(3, 5, (100.0, 2, 1))["n"] == 2


@pytest.mark.parametrize("deger", ["26", "-1", "abc", "nan"])
def test_tolerans_ayari_sinir_disi_422(tohum, admin_client, deger):
    assert _ayarla(admin_client, deger) == 422


def test_fatura_tutari_sql_python_ve_pb(tohum):
    t = _sql(tohum, M.FATURA_TUTARI_SQL)
    pb = _sql(tohum, M.fatura_pb_sql())
    ks = _kalemler(tohum)
    for i in IDLER:
        assert M.fatura_tutari(ks[i]) == pytest.approx(t[i]), i
        assert M.fatura_para_birimi(ks[i]) == pb[i], i
    assert t[902] == pytest.approx(2000.0) and pb[902] == "TL"   # 'tl': fatura PB'sinde (TL), kalem PB'sine çevrilmez
    assert pb[901] == "TL" and pb[908] == pb[909] == "EUR"


# ─── SQL = Python: 2000 uydurma kalem ───────────────────────────────────────────────────────────────────────────

FUZZ_TARIHLER = ["2026-03-%02d" % g for g in range(1, 13)]


@pytest.fixture
def fuzz(db_path, admin_client):
    rnd = random.Random(9020)
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES (21, 'FZ1', 'Uyd Fuzz 1'), (22, 'FZ2', 'Uyd Fuzz 2')")
    c.execute("INSERT INTO suppliers(id, name, supplier_code, vkn) VALUES (21, 'Uyd Fz Ted', 'FZ-1', '8890000021')")
    c.execute("INSERT INTO products(id, code, name) VALUES (21, 'FZ-U', 'Uyd Fz Urun')")
    siparisler = []
    for o in range(60):
        pb = rnd.choice(["EUR", "EUR", "USD", "TL"])
        kur = 1.0 if pb == "TL" else round(rnd.uniform(30, 55), 4)
        siparisler.append((5000 + o, pb, kur))
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type,"
                  " currency, exchange_rate) VALUES (?, ?, ?, 21, ?, ?, 'PO001', ?, ?)",
                  (5000 + o, f"FZ-{o}", rnd.choice([21, 22]), rnd.choice(FUZZ_TARIHLER), None, pb, kur))
    satir = []
    for i in range(2000):
        oid, pb, kur = rnd.choice(siparisler)
        kk = None if rnd.random() < 0.05 else (kur if rnd.random() < 0.6 else round(kur * rnd.uniform(0.985, 1.015), 4))
        b = round(rnd.uniform(0.5, 200), 2)
        q = rnd.choice([1, 2, 5, 10, 40])
        g = None if rnd.random() < 0.05 else rnd.choice([0, q, max(1, q // 2)])
        mod = rnd.random()
        fpb = None
        if pb != "TL" and mod < 0.55:                          # TL fatura: kalem kuru etrafında ×0,7–×1,5
            f = round(b * (kk or kur) * rnd.choice([1.0, rnd.uniform(0.97, 1.035), rnd.uniform(0.7, 1.5)]), 2)
            fpb = rnd.choice([None, None, "TL"])
        elif mod < 0.8:
            f = round(b * rnd.choice([1.0, rnd.uniform(0.9, 1.3), rnd.uniform(0.3, 3)]), 4)
            fpb = rnd.choice([None, None, pb])
        else:
            f = rnd.choice([None, 0, round(b * q, 2)])
        kdv = rnd.choice([None, None, None, 0, 1])
        oran = rnd.choice([None, 20, 10]) if kdv == 1 else None
        if kdv == 1 and f:
            f = round(f * (1 + (oran or 20) / 100.0), 2)
        satir.append((10000 + i, oid, q, b, round(b * q, 2), g, f, pb, kk, fpb, kdv, oran,
                      rnd.choice(FUZZ_TARIHLER + [None]), rnd.choice([None, "iptal"]) if rnd.random() < 0.03 else None))
    # sınıfsız kalem (sipariş br boş / 0): fatura PB SQL = Python — fatura br > 0 ise kalem PB, yoksa boş (ayrı tohum: ana
    # dizinin rastgele akışı değişmez)
    r2 = random.Random(9021)
    for i in range(60):
        oid, pb, kur = r2.choice(siparisler)
        f = r2.choice([None, 0, round(r2.uniform(1, 500), 2)])
        satir.append((12000 + i, oid, 5, r2.choice([None, 0]), None, 5, f, pb, kur, r2.choice([None, None, "TL", pb]),
                      None, None, r2.choice(FUZZ_TARIHLER), None))
    c.executemany("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status,"
                  " invoice_status, received_qty, stock_entry_date, invoice_unit_price, currency, exchange_rate,"
                  " invoice_currency, invoice_vat_included, invoice_vat_rate, invoice_date, line_status, invoice_no)"
                  " VALUES (?, ?, 21, ?, ?, ?, 'OK', 'OK', ?, '2026-03-20', ?, ?, ?, ?, ?, ?, ?, ?, 'FZ')", satir)
    c.commit()
    c.close()
    I.onbellek_temizle()
    return db_path


def test_sql_python_birebir_fuzz(fuzz):
    alt, ust = 10000, 12059
    sinif = _sql(fuzz, M.fatura_fiyat_sinifi_sql(), alt, ust)
    oran = _sql(fuzz, M.fatura_orani_sql(), alt, ust)
    fbr = _sql(fuzz, M.fatura_br_kalem_pb_sql(), alt, ust)
    fark = _sql(fuzz, M.fiyat_farki_sql(), alt, ust)
    kf = _sql(fuzz, M.kur_farki_tl_sql(), alt, ust)
    fk = _sql(fuzz, M.fatura_gunu_kuru_ifadesi_sql(), alt, ust)
    pb = _sql(fuzz, M.fatura_pb_sql(), alt, ust)
    tut = _sql(fuzz, M.FATURA_TUTARI_SQL, alt, ust)
    ks = _kalemler(fuzz, alt, ust)
    assert len(ks) >= 1960                                    # iptaller yükleyene bağlı; hiçbiri sessizce düşmez
    sayac = {}
    for i, k in ks.items():
        c = M.fatura_fiyat_sinifi(k)
        assert c == sinif[i], (i, dict(k))
        sayac[c] = sayac.get(c, 0) + 1
        for ad, py, sq in (("oran", M.fatura_orani(k), oran[i]), ("fbr", M.fatura_br_kalem_pb(k, c), fbr[i]),
                           ("fark", _py_fark(k), fark[i]), ("kf", M.kur_farki_tl(k, c), kf[i]),
                           ("fk", M.fatura_gunu_kuru(k) if c == "tl" else None, fk[i]),
                           ("tutar", M.fatura_tutari(k, c), tut[i])):
            if py is None or sq is None:
                assert py is None and sq is None, (ad, i, py, sq)
            else:
                assert py == pytest.approx(sq, rel=1e-9, abs=1e-9), (ad, i)
        assert M.fatura_para_birimi(k, c) == pb[i], (i, c)  # Tur 90-B: sınıfsız kalem dahil (eskiden atlanıyordu)
    # fuzz anlamlı: her sınıf ve hem fk'lı hem fk'sız TL dalı gerçekten üretildi
    for c in ("tl", "kur_farki", "ayni", "normal", "supheli"):
        assert sayac.get(c, 0) >= 10, sayac
    assert sum(1 for v in fk.values() if v is not None) >= 10
    assert sum(1 for i, k in ks.items() if M.kur_toleransi_ici(k)) >= 10
    sinifsiz = [pb[i] for i in ks if sinif[i] is None]       # sınıfsız dal gerçekten sınandı: hem PB'li hem boş
    assert sum(1 for v in sinifsiz if v is not None) >= 5 and sum(1 for v in sinifsiz if v is None) >= 5
