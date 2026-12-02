"""Tur 35-B — arama artıkları + veri dürüstlüğü. Veriler UYDURMA.
1. Teklifler listesi teklif (RFQ) no ile bulunur (liste + /api/ara).
2. kimlik.ad_anahtari birleşik noktalı i'yi (i + U+0307) bölmez.
3. Negatif onay → stok süresi hesaba girmez, "tutarsız tarih N" olarak dayanakta döner (tek yardımcı).
4. /api/orders/stats/overview company_id süzgecine uyar."""
import sqlite3

import pytest

from app.services import kimlik as K


def _tohum(db_path):
    c = sqlite3.connect(db_path)
    c.executescript("""
        INSERT INTO companies(id, code, name) VALUES (1, 'K01', 'Deneme Merkez'), (2, 'K02', 'Deneme Şube');
        INSERT INTO suppliers(id, name) VALUES (1, 'Uydurma Tedarik'), (2, 'Hayali Tedarik');
        INSERT INTO products(id, code, name, unit) VALUES (1, 'U-1', 'Uydurma Vida', 'AD'), (2, 'U-2', 'Hayali Somun', 'AD');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_type, currency,
            exchange_rate, source) VALUES
            (1, 'X-1', 1, 1, '2025-03-10', 'PO001', 'TRY', 1, 'SA'),
            (2, 'X-2', 1, 1, '2025-03-01', 'PO001', 'TRY', 1, 'SA'),
            (3, 'X-3', 2, 2, '2025-03-01', 'PO001', 'TRY', 1, 'SA'),
            (4, 'X-4', 2, 2, '2025-03-05', 'PO001', 'TRY', 1, 'SA');
        INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax, amount_incl_tax,
            stock_entry_date, delivery_status) VALUES
            (1, 1, 1, 100, 100, 120, '2025-03-01', 'OK'),
            (2, 1, 1, 100, 100, 120, '2025-03-11', 'OK'),
            (3, 2, 1, 900, 900, 1080, '2025-03-05', 'OK'),
            (4, 2, 1, 50, 50, 60, '2025-03-05', 'OK');      -- 0 gün: GEÇERLİ süre, tutarsız DEĞİL
        INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, currency,
            quote_date) VALUES ('RFQ-7731', 'TLP-12', 1, 1, 1, 5, 10, 'TRY', '2025-02-25'),
                               ('RFQ-7731', 'TLP-12', 2, 1, 1, 6, 10, 'TRY', '2025-02-26');
    """)
    c.commit()
    c.close()


@pytest.fixture
def veri(admin_client, db_path):
    _tohum(db_path)
    return admin_client


def _get(c, url, **p):
    r = c.get(url, params=p)
    assert r.status_code == 200, r.text
    return r.json()


# ═══ 1. Teklif no ile liste + /api/ara ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("q", ["RFQ-7731", "rfq 7731", "7731"])
def test_teklif_listesi_teklif_no_ile_bulur(veri, q):
    j = _get(veri, "/api/quotes/comparisons", search=q)
    assert j["total"] == 1, j


def test_teklif_listesi_teklif_no_yanlis_terim_bulmaz(veri):
    assert _get(veri, "/api/quotes/comparisons", search="RFQ-9999")["total"] == 0


def test_ara_teklif_no_bulur_ve_hedef_listede_bulur(veri):
    j = _get(veri, "/api/ara", q="RFQ-7731")
    g = next(g for g in j["gruplar"] if g["tur"] == "teklif")
    assert [s["baslik"] for s in g["sonuclar"]] == ["RFQ-7731"]
    hedef = g["sonuclar"][0]["hedef"]["sorgu"]["ara"]
    assert _get(veri, "/api/quotes/comparisons", search=hedef)["total"] == 1


# ═══ 2. kimlik.ad_anahtari — birleşik noktalı i ════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("ham", ["i̇stanbul", "İSTANBUL", "İstanbul", "istanbul", "İSTANBUL"])
def test_ad_anahtari_birlesik_noktali_i(ham):
    assert K.ad_anahtari(ham) == "İSTANBUL"


def test_ad_anahtari_birlesik_noktali_i_ek_ve_gevsek():
    assert K.ad_anahtari("Ki̇li̇m Ti̇c. Ltd. Şti̇.") == K.ad_anahtari("KİLİM TİC LTD ŞTİ") \
        == "KİLİM TIC LTD STI"
    assert K.ad_anahtari_gevsek("Ki̇li̇m") == "KILIM"


def test_ad_anahtari_noktasiz_i_degismez():
    # ı ≠ i (T13F #8 — Türkçe harf katlanmaz); başka birleşen işaret davranışı değişmez
    assert K.ad_anahtari("ışık") == "IŞIK" != K.ad_anahtari("işik")


# ═══ 3. Negatif onay → stok süresi: hesap dışı + "tutarsız tarih N" ═════════════════════════════════════════════════

def test_yardimci_tek_kaynak():
    from app import filters as F
    assert F.lead_negatif(-1) and not F.lead_negatif(0) and not F.lead_negatif(None)
    assert "< 0" in F.lead_negative_sql("x") and "tutarsız tarih" in F.TUTARSIZ_TARIH_KURALI


def test_karne_negatif_sure_hesap_disi_ve_sayilir(veri):
    import json
    r = veri.get("/api/analytics/supplier-scorecard")
    assert r.status_code == 200, r.text
    satir = next(x for x in r.json() if x["supplier_id"] == 1)
    assert satir["avg_delivery_days"] == 10            # negatif kalem ortalamaya girmedi
    assert satir["delivery_n"] == 1
    assert satir["delivery_tutarsiz_tarih"] == 1
    b = json.loads(r.headers["X-Basis"])
    assert b["tutarsiz_tarih"] == 1 and b["lead_excluded_negative"] == 1
    assert b["tutarsiz_tarih_kurali"]
    s2 = next(x for x in r.json() if x["supplier_id"] == 2)       # 4 gün + 0 gün: ikisi de geçerli
    assert s2["avg_delivery_days"] == 2 and s2["delivery_n"] == 2 and s2["delivery_tutarsiz_tarih"] == 0


def test_siparis_karnesi_tutarsiz_tarih(veri):
    j = _get(veri, "/api/orders/1/process")
    sc = j["order_scorecard"]
    assert sc["order"]["avg_delivery_days"] is None and sc["order"]["delivery_tutarsiz_tarih"] == 1
    assert sc["supplier"]["delivery_tutarsiz_tarih"] == 1
    assert sc["global"]["delivery_tutarsiz_tarih"] == 1
    assert "tutarsız tarih" in j["basis"]["order_scorecard"]


def test_performans_dayanagi_tutarsiz_tarih(veri):
    j = _get(veri, "/api/analytics/lead-time")
    assert j["basis"]["tutarsiz_tarih"] == 1
    assert j["basis"]["excluded_negative"] == 1
    assert j["stats"]["order_to_stock"]["median"] is not None and j["basis"]["percentile_n"] == 3   # 0 gün dahil


# ═══ 4. /api/orders/stats/overview company_id ══════════════════════════════════════════════════════════════════════

def test_genel_bakis_firma_suzgeci(veri):
    hepsi = _get(veri, "/api/orders/stats/overview")
    assert hepsi["order_count"] == 4 and hepsi["total_excl_tax"] == 1150
    k1 = _get(veri, "/api/orders/stats/overview", company_id=1)
    assert k1["order_count"] == 2 and k1["total_excl_tax"] == 200
    k2 = _get(veri, "/api/orders/stats/overview", company_id=2)
    assert k2["order_count"] == 2 and k2["total_excl_tax"] == 950


# ═══ Denetim 35-B (B1/B3/B4) ═══════════════════════════════════════════════════════════════════════════════════════

def test_sifir_gun_tutarsiz_sayilmaz_breakdown(veri):
    j = _get(veri, "/api/analytics/breakdown", dim="tedarikci", measure="teslim_suresi")
    ex = j["basis"]["measure_excluded"]
    assert ex["negative"] == 1, ex          # 0 günlük kalem (X-4) tutarsız sayılmaz


@pytest.mark.parametrize("sid,ort,tutarsiz", [(1, 10, 1), (2, 2, 0)])
def test_tedarikci_cekmecesi_tutarsiz_tarih(veri, sid, ort, tutarsiz):
    j = _get(veri, f"/api/suppliers/{sid}")
    lt = j["lead_times"]
    assert lt["avg_order_to_stock"] == ort                  # negatif hariç, 0 gün dahil
    assert lt["tutarsiz_tarih"]["order_to_stock"] == tutarsiz
    assert lt["tutarsiz_tarih"]["order_to_invoice"] == 0
    assert "tutarsız tarih" in j["basis"]["lead_times"]


def test_kalem_karsilastirma_tutarsiz_tarih_dili(veri):
    j = _get(veri, "/api/karsilastir/kalem", id=[1, 2, 4])
    metin = str(j)
    assert "tutarsız tarih" in metin and "geçersiz süre" not in metin
