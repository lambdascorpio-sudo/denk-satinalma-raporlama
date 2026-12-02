"""Tur 89 — fatura fiyat farkı güvenilir bandı (KAPI kuralı, karar 2026-11-12 "bu analizde sıfır hata").

r = fatura br ÷ sipariş br (TL faturada ÷ kur) · 0,8–1,25 aynı/tl · satır toplamı yazılmış (miktar > 1, x ≈ miktar / gelen /
KDV hariç tutar ÷ sipariş br, ±%0,5) uyumsuz · 1/K ≤ r ≤ K (K = Ayarlar fatura_fark_bandi, varsayılan 2, sınırlar dahil)
fark · diğer "birim/tutar uyumsuz". Uyumsuz toplama ve sapma sayısına girmez, ayrı sayılır ve listelenir; fatura tutarı
None (0 değil). SQL sınıflayıcı ile Python eşi birebir. Veriler UYDURMADIR; beklenenler fikstürden elle hesaplandı."""
import sqlite3

import pytest

from app.services.analytics import icgoru as I
from app.services.analytics import metrikler as M

TOHUM = """
INSERT INTO companies(id, code, name) VALUES (1, 'B01', 'Uyd Bant Firma');
INSERT INTO suppliers(id, name, supplier_code, vkn) VALUES (1, 'Uyd Bant Ted', 'BT-1', '8880000001');
INSERT INTO products(id, code, name) VALUES (1, 'BU-1', 'Uyd Bant Urun');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency,
                            exchange_rate) VALUES
  (1, 'B-1', 1, 1, '2026-06-01', '2026-06-01', 'PO001', 'TL', 1.0),
  (2, 'B-2', 1, 1, '2026-06-01', '2026-06-01', 'PO001', 'USD', 30.0);
INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status, invoice_status,
                        received_qty, stock_entry_date, invoice_unit_price, currency, exchange_rate, invoice_currency,
                        line_status, invoice_no) VALUES
  (801, 1, 1, 4,  100, 400,  'OK', 'OK', 4,  '2026-06-05', 1000, 'TL',  1.0,  NULL, NULL,    'BF-1'),  -- r 10 → uyumsuz
  (802, 1, 1, 4,  100, 400,  'OK', 'OK', 4,  '2026-06-05', 500,  'TL',  1.0,  NULL, NULL,    'BF-2'),  -- r 5 → uyumsuz
  (803, 2, 1, 4,  10,  40,   'OK', 'OK', 4,  '2026-06-05', 72,   'USD', 30.0, 'TL', NULL,    'BF-3'),  -- TL fatura r/kur 0,24
  (804, 1, 1, 10, 100, 1000, 'OK', 'OK', 10, '2026-06-05', 1000, 'TL',  1.0,  NULL, NULL,    'BF-4'),  -- 1 × toplam (miktar)
  (805, 1, 1, 5,  100, 500,  'OK', 'OK', 2,  '2026-06-05', 200,  'TL',  1.0,  NULL, NULL,    'BF-5'),  -- 1 × toplam (gelen)
  (806, 1, 1, 4,  100, 400,  'OK', 'OK', 4,  '2026-06-05', 140,  'TL',  1.0,  NULL, NULL,    'BF-6'),  -- +%40 → fark
  (807, 1, 1, 4,  100, 400,  'OK', 'OK', 4,  '2026-06-05', 200,  'TL',  1.0,  NULL, NULL,    'BF-7'),  -- r 2,0 dahil
  (808, 1, 1, 4,  100, 400,  'OK', 'OK', 4,  '2026-06-05', 50,   'TL',  1.0,  NULL, NULL,    'BF-8'),  -- r 0,5 dahil
  (809, 1, 1, 4,  100, 400,  'OK', 'OK', 4,  '2026-06-05', 201,  'TL',  1.0,  NULL, NULL,    'BF-9'),  -- r 2,01 → uyumsuz
  (811, 1, 1, 4,  100, 400,  'OK', 'OK', 4,  '2026-06-05', 1000, 'TL',  1.0,  NULL, 'iptal', 'BF-11'); -- iptal: sayılmaz
"""
IDLER = (801, 802, 803, 804, 805, 806, 807, 808, 809, 811)
SINIF_K2 = {801: "supheli", 802: "supheli", 803: "supheli", 804: "supheli", 805: "supheli", 806: "normal",
            807: "normal", 808: "normal", 809: "supheli", 811: "supheli"}
# K = 5: 802 (r 5, sınır dahil) normal · 803 (r/kur 0,24 ≥ 1/5) tl · 809 (r 2,01) normal; 801 (r 10) ve satır toplamı kalır
# Tur 90-B: 803 TL fatura, fatura günü kuru yok, oran kurla 0,24 — K=5 bandına girer ama ±%3 dışı → 'kur_farki' (eski
# 'tl'); bant kayması aynı kalemde sınanır (K=2 şüpheli → K=5 bant içi)
SINIF_K5 = {**SINIF_K2, 802: "normal", 803: "kur_farki", 809: "normal"}
UYUMSUZ_K2 = {801, 802, 803, 804, 805, 809}      # iptal 811 hariç
SATIR_TOPLAMI = {804, 805}
NEDEN_ORAN = "Fatura birimi ya da miktarı farklı olabilir (oran ×{})"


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


def _sql(db_path, ifade):
    c = _conn(db_path)
    try:
        return dict(c.execute(f"SELECT oi.id, {ifade} FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                              f"WHERE oi.id BETWEEN 801 AND 811").fetchall())
    finally:
        c.close()


def _kalemler(db_path):
    I.onbellek_temizle()
    c = _conn(db_path)
    try:
        return {k["id"]: k for k in I._kapsam_kalemleri(c, None, None) if 801 <= k["id"] <= 811}
    finally:
        c.close()


def _ayarla(client, deger):
    r = client.put(f"/api/settings/{M.FATURA_FARK_BANDI_AYARI}", json={"value": deger})
    return r.status_code


def _get(client, yol, **q):
    r = client.get(yol, params=q)
    assert r.status_code == 200, r.text
    return r.json()


# ─── senaryolar: oran 10 · oran 5 · TL faturada 0,24 · satır toplamı · bant içi %40 · sınır 2,0 / 0,5 dahil ─────────

def test_siniflar_varsayilan_bant(tohum):
    assert _sql(tohum, M.fatura_fiyat_sinifi_sql()) == SINIF_K2
    oran = _sql(tohum, M.fatura_orani_sql())
    assert oran[801] == pytest.approx(10.0) and oran[802] == pytest.approx(5.0)
    assert oran[803] == pytest.approx(0.24)                      # TL faturada x = fatura br ÷ (sipariş br × kur)
    assert oran[807] == pytest.approx(2.0) and oran[808] == pytest.approx(0.5)
    st = _sql(tohum, M.fatura_satir_toplami_sql())
    assert {i for i, v in st.items() if v} == SATIR_TOPLAMI     # 805: r 2 bant içi ama x = gelen → satır toplamı


def test_uyumsuz_neden_metinleri(tohum):
    ks = _kalemler(tohum)
    n = {i: M.fatura_uyumsuz_nedeni(k) for i, k in ks.items()}
    assert n[801] == NEDEN_ORAN.format("10")
    assert n[802] == NEDEN_ORAN.format("5")
    assert n[803] == NEDEN_ORAN.format("0,24")
    assert n[809] == NEDEN_ORAN.format("2,01")                  # sınıra yuvarlanıp "×2" yazılmaz
    assert n[804] == n[805] == M.SATIR_TOPLAMI_NEDENI == "Faturaya satır toplamı yazılmış (1 × toplam)"
    assert n[806] is None and n[807] is None and n[808] is None


def test_bant_ici_fark_sayilir_sinir_dahil(tohum):
    fark = _sql(tohum, M.fiyat_farki_sql())
    assert fark[806] == pytest.approx(160.0)                    # (140 − 100) × 4 — %40 artış bant içinde, sayılır
    assert fark[807] == pytest.approx(400.0)                    # r tam 2,0 dahil
    assert fark[808] == pytest.approx(-200.0)                   # r tam 0,5 dahil
    for i in UYUMSUZ_K2:
        assert fark[i] is None, i                               # uyumsuz farka girmez


# ─── uyumsuzda fatura tutarı None (0 değil) ────────────────────────────────────────────────────────────────────

def test_uyumsuzda_fatura_tutari_none(tohum, admin_client):
    t = _sql(tohum, M.FATURA_TUTARI_SQL)
    for i in UYUMSUZ_K2:
        assert t[i] is None, i
    assert t[806] == pytest.approx(560.0)                       # 140 × 4
    ks = _kalemler(tohum)
    for i, k in ks.items():
        assert M.fatura_tutari(k) == t[i], i                    # Python eşi
        assert M.fatura_tutari_ham(k) is not None, i            # ham kural: faturalı (yalnız sınıflama için)
    items = {x["id"]: x for x in _get(admin_client, "/api/orders/1")["items"]}
    assert items[801]["fatura_tutari"] is None and items[801]["fatura_fiyat_sinifi"] == "supheli"
    assert items[801]["fatura_uyumsuz_nedeni"] == NEDEN_ORAN.format("10")
    assert items[804]["fatura_tutari"] is None and items[804]["fatura_uyumsuz_nedeni"] == M.SATIR_TOPLAMI_NEDENI
    assert items[806]["fatura_tutari"] == pytest.approx(560.0) and items[806]["fatura_uyumsuz_nedeni"] is None
    usd = {x["id"]: x for x in _get(admin_client, "/api/orders/2")["items"]}
    assert usd[803]["fatura_tutari"] is None and usd[803]["fatura_uyumsuz_nedeni"] == NEDEN_ORAN.format("0,24")


# ─── özet sayaç = liste satırı; hiçbir kalem sessizce düşmez ───────────────────────────────────────────────────

def test_ozet_sayac_liste_satiri(tohum, admin_client):
    ks = _kalemler(tohum)
    o = I.fatura_farki_ozeti(list(ks.values()), 1.0, 0.20)
    assert o["supheli"] == len(UYUMSUZ_K2) and o["satir_toplami"] == len(SATIR_TOPLAMI)
    assert o["karsilastirilan"] == 3                            # 806 807 808 — uyumsuz karşılaştırmaya girmez
    assert o["fazla_try"] == pytest.approx(160.0 + 400.0) and o["eksik_try"] == pytest.approx(200.0)
    d = _get(admin_client, "/api/acik-siparisler/")
    f = d["kuyruklar"]["baglanti"]["kurallar"]["f"]
    alt = d["kuyruklar"]["fatura"]["alt"]["fiyat"]
    sat = _get(admin_client, "/api/acik-siparisler/liste", kuyruk="baglanti", kural="f")["satirlar"]
    day = _get(admin_client, "/api/acik-siparisler/liste", kuyruk="fatura", alt="fiyat")["dayanak"]
    assert {s["item_id"] for s in sat} == UYUMSUZ_K2
    assert f["sayi"] == len(sat) == alt["birim_tutar_uyumsuz"] == day["birim_tutar_uyumsuz"] == len(UYUMSUZ_K2)
    assert {s["item_id"] for s in sat if s["satir_toplami"]} == SATIR_TOPLAMI
    assert alt["satir_toplami"] == day["satir_toplami"] == len(SATIR_TOPLAMI)
    neden = {s["item_id"]: s["neden"] for s in sat}
    assert neden[804] == M.SATIR_TOPLAMI_NEDENI + "." and neden[802] == NEDEN_ORAN.format("5") + "."
    assert alt["sayi"] == 3                                     # sapma sayısı: yalnız bant içi farklar


# ─── Ayarlar değişince bant kayar; PUT sınırları ────────────────────────────────────────────────────────────────

def test_ayar_degisince_bant_kayar(tohum, admin_client):
    assert _ayarla(admin_client, "5") == 200
    assert _sql(tohum, M.fatura_fiyat_sinifi_sql()) == SINIF_K5
    ks = _kalemler(tohum)
    assert {i: M.fatura_fiyat_sinifi(k) for i, k in ks.items()} == {i: SINIF_K5[i] for i in ks}
    f = _get(admin_client, "/api/acik-siparisler/")["kuyruklar"]["baglanti"]["kurallar"]["f"]
    assert f["sayi"] == 3                                       # 801 + satır toplamı 804 805
    assert _ayarla(admin_client, "") == 200                     # boş → varsayılana dön
    assert _sql(tohum, M.fatura_fiyat_sinifi_sql()) == SINIF_K2


@pytest.mark.parametrize("deger", ["1", "1.05", "0.5", "0", "-2", "100.5", "101", "abc", "nan", "inf"])
def test_ayar_sinir_disi_422(tohum, admin_client, deger):
    assert _ayarla(admin_client, deger) == 422


def test_ayar_sinir_ici_yazilir(tohum, admin_client):
    for deger, yazilan in (("1.1", "1.1"), ("2,5", "2.5"), ("100", "100")):
        assert _ayarla(admin_client, deger) == 200
        c = _conn(tohum)
        try:
            assert c.execute("SELECT value FROM settings WHERE key = ?", (M.FATURA_FARK_BANDI_AYARI,)).fetchone()[0] \
                == yazilan
            assert M.fatura_fark_bandi(c) == pytest.approx(float(yazilan))
        finally:
            c.close()


def test_bozuk_ayar_varsayilana_doner(tohum):
    c = _conn(tohum)
    try:
        for bozuk in ("0.5", "abc", "", '"3"'):
            c.execute("INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                      (M.FATURA_FARK_BANDI_AYARI, bozuk))
            beklenen = 3.0 if bozuk == '"3"' else M.FATURA_FARK_BANDI_VARSAYILAN
            assert M.fatura_fark_bandi(c) == pytest.approx(beklenen), bozuk
    finally:
        c.close()


# ─── SQL ve Python eşi aynı sınıfı verir (varsayılan ve kaydırılmış bant) ────────────────────────────────────────

@pytest.mark.parametrize("bant", [None, "5", "1.5"])
def test_sql_python_birebir(tohum, admin_client, bant):
    if bant is not None:
        assert _ayarla(admin_client, bant) == 200
    sinif = _sql(tohum, M.fatura_fiyat_sinifi_sql())
    st = _sql(tohum, M.fatura_satir_toplami_sql())
    oran = _sql(tohum, M.fatura_orani_sql())
    ks = _kalemler(tohum)
    assert set(ks) >= set(IDLER) - {811}                       # hiçbir kalem sessizce düşmez (iptal yükleyene bağlı)
    for i, k in ks.items():
        assert M.fatura_fiyat_sinifi(k) == sinif[i], (bant, i)
        assert bool(M.fatura_satir_toplami(k)) == bool(st[i]), (bant, i)
        assert M.fatura_orani(k) == pytest.approx(oran[i], rel=1e-12), (bant, i)


# ─── Oran metni: 0,1 altı iki anlamlı basamak ("×0" yazılmaz); SQL satırı ile Python eşi aynı metni verir ─────────

def test_kat_metni_bicimleri():
    beklenen = {10.0: "10", 5.0: "5", 2.01: "2,01", 0.24: "0,24", 0.5: "0,5", 150.4: "150",
                0.035: "0,035", 0.00084: "0,00084", 0.000843882: "0,00084", 0.0999: "0,1", None: "?"}
    for x, metin in beklenen.items():
        assert M._kat_metni(x) == metin, x


KUCUK_ORAN = """
INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status, invoice_status,
                        received_qty, stock_entry_date, invoice_unit_price, currency, exchange_rate, invoice_currency,
                        line_status, invoice_no) VALUES
  (821, 1, 1, 1, 355.5, 355.5, 'OK', 'OK', 1, '2026-06-05', 0.3, 'TL', 1.0, NULL, NULL, 'BF-21'),  -- r 0,00084
  (822, 1, 1, 1, 100,   100,   'OK', 'OK', 1, '2026-06-05', 3.5, 'TL', 1.0, NULL, NULL, 'BF-22');  -- r 0,035
"""


def test_kucuk_oran_metni_sql_python_ayni(tohum):
    c = _conn(tohum)
    try:
        c.executescript(KUCUK_ORAN)
        c.commit()
        sql = {r[0]: M.uyumsuz_neden_metni(r[1], r[2]) for r in c.execute(
            f"SELECT oi.id, {M.fatura_orani_sql()}, {M.fatura_satir_toplami_sql()} FROM order_items oi "
            f"JOIN purchase_orders po ON po.id = oi.order_id WHERE oi.id IN (821, 822)")}
        I.onbellek_temizle()
        py = {k["id"]: M.fatura_uyumsuz_nedeni(k) for k in I._kapsam_kalemleri(c, None, None) if k["id"] in (821, 822)}
    finally:
        c.close()
    assert sql == py == {821: NEDEN_ORAN.format("0,00084"), 822: NEDEN_ORAN.format("0,035")}
