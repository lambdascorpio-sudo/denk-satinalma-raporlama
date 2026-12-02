"""Tur 37-F — 37-A/37-B artıkları (fixture uydurma; gerçek ad yok).

1. Kalem süzgeci aynı sınıf: tedarikçi listesi tutarı/payı/özeti ve Pareto/ABC kalem düzeyi süzgeçte yalnız EŞLEŞEN
   kalemleri sayar (filters.kalem_suzgec_sql — 37-B yardımcısı). Aynı süzgeçte ürün listesi ABC'si = Pareto ABC'si.
   Ürün listesindeki tasarruf rozeti de kalem düzeyinde; tek kaynak rozeti süzgece uyan kalemlerden (Tur 83-G, KAPI B1 yerine).
2. Satınalmacı döngü KPI'sı (`dongu_gun`) aylık seriyle AYNI tanım (talep → sipariş, orders.talep_siparis_gunu):
   KPI = seri kayıtlarının dönem medyanı, n = serinin kayıt toplamı; (i) metni tek kaynaktan.
"""
import json
import sqlite3
import statistics

import pytest

from tests.test_t37b_dogruluk import _pids, _seed, _urunler
from tests.test_t37a_seriler import _kisi_ozeti, _tohum
from tests.test_t31a_ekip import _ayar, _kisi, _ozet


@pytest.fixture
def ac(admin_client, db_path):
    _seed(db_path)
    return admin_client


def _tedarikciler(client, **params):
    r = client.get("/api/suppliers/", params={**params, "page_size": 1000})
    assert r.status_code == 200, r.text
    return r.json()


def _pareto(client, **params):
    r = client.get("/api/analytics/pareto", params=params)
    assert r.status_code == 200, r.text
    return r.json(), json.loads(r.headers["x-basis"])


# ── 1. Kalem süzgeci: tedarikçi listesi ────────────────────────────────────────────────────────────────────────────

def test_tedarikci_listesi_kalem_suzgeci_yalniz_eslesen_kalemler(ac):
    # Kök 10 ağacı: kalem 1 (100), 2 (200), 7 (700) — sipariş 2'deki kalem 3 (kat 20, 50 TL) siparişte birlikte diye
    # Ted Bir'in tutarına GİRMEZ (eskiden 1050).
    d = _tedarikciler(ac, f="kategori_agaci:10", ozet="true")
    sat = {s["id"]: s for s in d["data"]}
    assert set(sat) == {1}
    assert sat[1]["total_spend"] == pytest.approx(1000)
    assert sat[1]["spend_share_pct"] == pytest.approx(100)          # pay paydası da kalem düzeyinde
    assert d["ozet"]["toplam_try"] == pytest.approx(1000)
    assert d["ozet"]["ilk_n_try"] == pytest.approx(1000)


def test_tedarikci_listesi_kategori_tek_kalem(ac):
    d = _tedarikciler(ac, f="kategori:12", ozet="true")
    sat = {s["id"]: s for s in d["data"]}
    assert set(sat) == {1} and sat[1]["total_spend"] == pytest.approx(200)
    assert d["ozet"]["toplam_try"] == pytest.approx(200)


def test_tedarikci_listesi_siparis_duzeyi_suzgec_degismez(ac):
    """Sipariş düzeyi süzgeç (evrak tipi) siparişin TÜM kalemlerini kapsar — kilit."""
    d = _tedarikciler(ac, f="evrak_tipi:PO1")
    sat = {s["id"]: s for s in d["data"]}
    assert sat[1]["total_spend"] == pytest.approx(100 + 200 + 50 + 700)


# ── 1. Kalem süzgeci: Pareto / ABC ─────────────────────────────────────────────────────────────────────────────────

def test_pareto_kalem_suzgeci_yalniz_eslesen_kalemler(ac):
    rows, b = _pareto(ac, f="kategori:12")
    assert [r["product_id"] for r in rows] == [2]                   # ürün 5 (kat 20) sipariş 2'de diye girmez
    assert rows[0]["total_spend"] == pytest.approx(200)
    assert b["spend_total"] == pytest.approx(200)


def test_ayni_suzgecte_urun_listesi_abc_pareto_abc(ac):
    """Kök 10 ağacında: ürün 1 = 800, ürün 2 = 200 (toplam 1000). Pareto sipariş düzeyinde kalırsa ürün 5 (50) payda
    ve sıraya girer ve ürün 2'nin sınıfı ayrışır."""
    rows, _ = _pareto(ac, f="kategori_agaci:10")
    pareto = {r["product_id"]: r["abc_class"] for r in rows}
    liste = {s["product_id"]: s["abc_class"] for s in _urunler(ac, f="kategori_agaci:10")["data"]}
    assert liste == pareto
    assert set(pareto) == {1, 2}


# ── 1. Ürün listesi rozetleri ──────────────────────────────────────────────────────────────────────────────────────

def _tasarruf_tohum(db_path):
    """Sipariş 1: ürün 1 pahalı (100, teslim OK) + ürün 2 (teslim BEKLIYOR). Sipariş 2: ürün 1 ucuz (10, BEKLIYOR).
    Teklif: ürün 1 için 20 TL. `teslim_durumu:BEKLIYOR` kalem düzeyinde ürün 1'in yalnız ucuz kalemi → tasarruf yok.
    Bağ dahili talep no ile (UYD-T1): denetim siparis-kimlik B2 — yalnız pencere eşleşmesi tasarrufa girmez."""
    c = sqlite3.connect(db_path)
    c.executescript("""
        INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'Firma A');
        INSERT INTO suppliers(id, name) VALUES (1, 'Ted Bir'), (2, 'Ted Iki');
        INSERT INTO products(id, code, name) VALUES (1, 'U1', 'Urun Bir'), (2, 'U2', 'Urun Iki');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, currency,
                                    exchange_rate, order_type, internal_req_no, internal_req_key) VALUES
            (1, 'S-1', 1, 1, '2026-01-10', '2026-01-10', 'TRY', 1.0, 'PO1', 'UYD-T1', 'UYD-T1'),
            (2, 'S-2', 1, 1, '2026-02-10', '2026-02-10', 'TRY', 1.0, 'PO1', 'UYD-T1', 'UYD-T1');
        INSERT INTO order_items(id, order_id, product_id, unit, unit_price, quantity, amount_excl_tax,
                                delivery_status) VALUES
            (1, 1, 1, 'AD', 100, 1, 100, 'OK'), (2, 1, 2, 'AD', 50, 1, 50, 'BEKLIYOR'),
            (3, 2, 1, 'AD', 10, 1, 10, 'BEKLIYOR');
        INSERT INTO quotes(id, company_id, supplier_id, product_id, price, quantity, unit, currency, quote_date,
                           internal_req_no, internal_req_key) VALUES
            (1, 1, 2, 1, 20, 1, 'AD', 'TRY', '2026-01-05', 'UYD-T1', 'UYD-T1');
    """)
    c.commit()
    c.close()


def test_urun_listesi_tasarruf_rozeti_kalem_duzeyinde(admin_client, db_path):
    _tasarruf_tohum(db_path)
    tum = {s["product_id"]: s for s in _urunler(admin_client)["data"]}
    assert "tasarruf" in tum[1]["risk"]                              # süzgeçsiz: pahalı kalem fırsat
    d = _urunler(admin_client, f="teslim_durumu:BEKLIYOR")
    sat = {s["product_id"]: s for s in d["data"]}
    assert sat[1]["total_spend"] == pytest.approx(10)
    assert "tasarruf" not in sat[1]["risk"]                          # süzgeçte yalnız ucuz kalem: fırsat yok
    assert all(c["saving"] is None for c in sat[1]["currencies"])
    assert _pids(admin_client, f="teslim_durumu:BEKLIYOR", sekme="tasarruf") == []


def test_urun_listesi_tek_kaynak_rozeti_kategori_suzgecinde_tutarli(ac):
    """Tur 83-G (KAPI B1'in yerine): tek kaynak kümesi süzgece uyan sipariş/kalemlerden kurulur (kural sınaması:
    test_t83g_kpi_suzgec). Bu tohumda kategori süzgeci hiçbir ürünün rozetini değiştirmez."""
    tum = {s["product_id"]: "tek_kaynak" in s["risk"] for s in _urunler(ac)["data"]}
    k = {s["product_id"]: "tek_kaynak" in s["risk"] for s in _urunler(ac, f="kategori_agaci:10")["data"]}
    assert all(k[p] == tum[p] for p in k)


# ── 2. Satınalmacı döngü KPI'sı ────────────────────────────────────────────────────────────────────────────────────

def test_satinalmaci_dongu_kpi_talep_siparis_seri_ile_ayni(admin_client, db_path):
    _tohum(db_path)
    _ayar(admin_client, az_veri_esik=1, ekip_esik=1)
    d = _ozet(admin_client, "satinalmaci", company_id=1)
    ay = _kisi(d, "ayşe")
    o = _kisi_ozeti(admin_client, "satinalmaci", "ayşe", company_id=1)
    # Seri: 2026-01 → 5 ve 10 gün, 2026-04 → 9 gün; KPI = aynı kayıtların dönem medyanı
    assert ay["kpi"]["dongu_gun"] == pytest.approx(statistics.median([5, 10, 9]))
    assert ay["kpi_n"]["dongu_gun"] == o["dongu_n"] == 3
    # Talep tarihi olmayan kişi (Mehmet): veri yok, 0 değil
    me = _kisi(d, "mehmet")
    assert me["kpi"]["dongu_gun"] is None and me["kpi_n"]["dongu_gun"] == 0


def test_satinalmaci_dongu_tanim_tek_kaynak():
    from app.routers.orders import TALEP_SIPARIS_GUN_KURALI
    from app.services.ekip.hesap import KPI_TANIMLARI, _dongu_tanimi
    t = next(x for x in KPI_TANIMLARI["satinalmaci"] if x["anahtar"] == "dongu_gun")
    assert TALEP_SIPARIS_GUN_KURALI in t["tanim"]
    assert "onay" not in t["gerekli_alan"].lower() and "talep" in t["gerekli_alan"].lower()
    assert t["tanim"] in _dongu_tanimi("satinalmaci")              # seri metni KPI metninden türetilir
