"""Tur 83-G — KPI kutuları seçili süzgece uyar: "Tek kaynak" süzülmüş kümede yeniden hesaplanır (KAPI B1'in yerine).
Kırmızı çizgi 1 (pano yalan söylemez): süzgeçli ekranda tek kaynak tutarı / ürün sayısı süzülmüş toplamı aşamaz.
Uydurma fixture; gerçek veri YOK.

Firma A. Tedarikçiler 1 X · 2 Y · 3 Z. Ürünler 1 P1 · 2 P2 · 3 P3. İki sipariş tipi: PO001 / PO002.

  Sip  Tip    Ted  Onay        Ürün  Tutar
  1    PO001  X    2025-01-10  P1     1000
  2    PO001  X    2025-02-10  P1     1000
  3    PO002  Y    2025-01-15  P1     1000
  4    PO002  Y    2025-02-15  P1     1000
  5    PO002  Z    2025-01-20  P2    50000
  6    PO002  Z    2025-02-20  P2    50000
  7    PO001  X    2025-03-01  P3      500
  8    PO001  X    2025-03-05  P3      500

Süzgeçsiz: P1 iki tedarikçili → tek kaynak değil; P2 (Z) ve P3 (X) tek kaynak → 2 ürün · 2 tedarikçi · 101.000 TL.
Tur 90 (KAPI): tek kaynak niteliği şirket geneli özelliktir — evrak tipi süzgeci hesabı daraltmaz, yalnız listeyi.
PO001: P1 şirkette X ve Y'den alınıyor → tek kaynak DEĞİL (Tur 83-G'de sahte tek kaynaktı); yalnız P3 (X) → 1 ürün ·
1 tedarikçi · 1.000 TL (süzgece uyan kısım; süzülmüş toplam 3.000 TL'yi aşmaz).
PO002: P1 yine tek kaynak değil; yalnız P2 (Z) → 1 ürün · 1 tedarikçi · 100.000 TL.
KPI toplamları (harcama, aktif tedarikçi) Tur 83-G kuralıyla süzgeçle daralır — değişmedi.
"""
import json
import sqlite3

import pytest

A = 1
X, Y, Z = 1, 2, 3
P1, P2, P3 = 1, 2, 3
F1 = "evrak_tipi:PO001"
F2 = "evrak_tipi:PO002"


def _seed(db_path):
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO companies(id, code, name) VALUES(1,'A1','Firma A')")
    x("INSERT INTO suppliers(id, name) VALUES(1,'Ted X'),(2,'Ted Y'),(3,'Ted Z')")
    x("INSERT INTO products(id, code, name) VALUES(1,'P1','Urun 1'),(2,'P2','Urun 2'),(3,'P3','Urun 3')")
    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, "
          "order_type, source) VALUES(?,?,?,?,?,'TRY',1.0,?,'SA')")
    it = ("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status, "
          "invoice_status, stock_entry_date) VALUES(?,?,?,?,?,?,'OK','OK',?)")
    for i, tip, ted, tarih, urun, tutar in [
        (1, 'PO001', X, '2025-01-10', P1, 1000), (2, 'PO001', X, '2025-02-10', P1, 1000),
        (3, 'PO002', Y, '2025-01-15', P1, 1000), (4, 'PO002', Y, '2025-02-15', P1, 1000),
        (5, 'PO002', Z, '2025-01-20', P2, 50000), (6, 'PO002', Z, '2025-02-20', P2, 50000),
        (7, 'PO001', X, '2025-03-01', P3, 500), (8, 'PO001', X, '2025-03-05', P3, 500),
    ]:
        x(po, (i, f"S{i}", A, ted, tarih, tip))
        x(it, (i, i, urun, 1, tutar, tutar, tarih))
    c.commit()
    c.close()


def _get(c, yol, **q):
    r = c.get(yol, params={k: v for k, v in q.items() if v is not None})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def ortam(admin_client, db_path):
    _seed(db_path)
    for k, v in (("analiz_tek_kaynak_esik_tl", 0), ("analiz_tek_kaynak_min_siparis", 2),
                 ("analiz_tek_kaynak_pencere_ay", 12)):
        assert admin_client.put(f"/api/settings/{k}", json={"value": str(v)}).status_code == 200
    return admin_client


def _ozet(c, f=None):
    return _get(c, "/api/suppliers/", ozet="true", page=1, page_size=1, f=f)["ozet"]


def _bul(v, anahtar):
    """JSON içindeki her `anahtar` değeri (iç içe)."""
    if isinstance(v, dict):
        for k, w in v.items():
            if k == anahtar:
                yield w
            yield from _bul(w, anahtar)
    elif isinstance(v, list):
        for w in v:
            yield from _bul(w, anahtar)


# ── Tedarikçiler KPI şeridi: Tek kaynak kutusu ───────────────────────────────────────────────────────────────────

def test_tek_kaynak_kutusu_suzgecle_degisir_ve_suzulmus_toplami_asmaz(ortam):
    tum = _ozet(ortam)
    assert tum["tek_kaynak"]["urun"] == 2 and tum["tek_kaynak"]["tedarikci"] == 2
    assert tum["tek_kaynak"]["tutar_try"] == pytest.approx(101000)

    o1 = _ozet(ortam, F1)
    assert o1["toplam_try"] == pytest.approx(3000)
    assert o1["tek_kaynak"]["urun"] == 1 and o1["tek_kaynak"]["tedarikci"] == 1      # Tur 90: özellik analizi şirket geneli; süzgeç yalnız liste (eski 2 ürün: P1 sahte)
    assert o1["tek_kaynak"]["tutar_try"] == pytest.approx(1000)                       # Tur 90: özellik analizi şirket geneli; süzgeç yalnız liste (eski 3.000: yalnız P3)
    assert o1["tek_kaynak"]["tutar_try"] <= o1["toplam_try"]

    o2 = _ozet(ortam, F2)
    assert o2["tek_kaynak"]["tedarikci"] == 1                                         # Tur 90: özellik analizi şirket geneli; süzgeç yalnız liste (eski 2: Y'nin P1'i sahte)
    assert o2["tek_kaynak"]["tutar_try"] == pytest.approx(100000)                     # Tur 90: özellik analizi şirket geneli; süzgeç yalnız liste (eski 102.000: yalnız P2)
    assert o2["tek_kaynak"]["tutar_try"] <= o2["toplam_try"]
    # ürün sayısı süzgeçte alımı olan ürün sayısını aşamaz (PO001'de P2 yok)
    assert o1["tek_kaynak"]["urun"] <= 2


def test_diger_kutular_suzgece_uyar(ortam):
    o1 = _ozet(ortam, F1)
    assert o1["aktif_tedarikci"] == 1                      # yalnız X
    assert o1["ilk_n_try"] == pytest.approx(3000)
    o2 = _ozet(ortam, F2)
    assert o2["aktif_tedarikci"] == 2 and o2["toplam_try"] == pytest.approx(102000)


# ── Tedarikçi tablosu Risk sütunu + Tek kaynak sekmesi ───────────────────────────────────────────────────────────

def test_risk_sutunu_tek_kaynak_sayaci_suzgecli(ortam):
    r1 = {r["id"]: r for r in _get(ortam, "/api/suppliers/", f=F1)["data"]}
    assert set(r1) == {X} and r1[X]["risk"]["single_source_products"] == 1          # Tur 90: özellik analizi şirket geneli; süzgeç yalnız liste (eski 2: P1 + P3)
    r2 = {r["id"]: r for r in _get(ortam, "/api/suppliers/", f=F2)["data"]}
    assert r2[Y]["risk"]["single_source_products"] == 0                               # Tur 90: özellik analizi şirket geneli; süzgeç yalnız liste (eski 1: P1 sahte)
    assert r2[Z]["risk"]["single_source_products"] == 1


def test_tek_kaynak_sekmesi_kart_sayisiyla_ayni(ortam):
    d = _get(ortam, "/api/suppliers/", sekme="tek_kaynakli", f=F2)
    assert sorted(r["id"] for r in d["data"]) == [Z]                                  # Tur 90: özellik analizi şirket geneli; süzgeç yalnız liste (eski [Y, Z])
    assert d["total"] == _ozet(ortam, F2)["tek_kaynak"]["tedarikci"]


# ── Diğer ekranlar: Risk / Genel bakış, Ürünler, Siparişler, Portföy, Pareto ─────────────────────────────────────

def test_risk_ucu_tek_kaynak_toplami_suzgecli(ortam):
    t = _get(ortam, "/api/analytics/risk", f=F1)["totals"]["single_source_products"]
    assert t["count"] == 1 and t["amount"] == pytest.approx(1000)                     # Tur 90: özellik analizi şirket geneli; süzgeç yalnız liste (eski 2 · 3.000)


def test_urun_listesi_tek_kaynak_rozeti_suzgecli(ortam):
    tum = {r["product_id"]: r["single_source"] for r in _get(ortam, "/api/products/")["data"]}
    assert tum[P1] is False
    s1 = {r["product_id"]: r["single_source"] for r in _get(ortam, "/api/products/", f=F1)["data"]}
    assert s1 == {P1: False, P3: True}                                                # Tur 90: özellik analizi şirket geneli; süzgeç yalnız liste (eski P1 True)


def test_siparis_tek_kaynak_sekmesi_suzgecli(ortam):
    assert _get(ortam, "/api/orders/", tek_kaynak="true", f=F1)["total"] == 2      # S7, S8 — Tur 90: özellik analizi şirket geneli; süzgeç yalnız liste (eski 4: S1, S2 de)


def test_portfoy_segment_tek_kaynakli_suzgecli(ortam):
    d = _get(ortam, "/api/analiz/portfoy", f=F2)
    satir = [s for v in _bul(d, "satirlar") for s in v if isinstance(s, dict) and "tek_kaynakli" in s]
    assert sum(s["tek_kaynakli"] for s in satir) == 1                              # yalnız Z — Tur 90: özellik analizi şirket geneli; süzgeç yalnız liste (eski 2: Y ve Z)


def test_pareto_sinif_ozeti_tek_kaynak_suzgecli(ortam):
    r = ortam.get("/api/analytics/pareto", params={"f": F2})
    assert r.status_code == 200, r.text
    sinif = json.loads(r.headers["X-Basis"])["class_summary"]          # dayanak liste uçlarında X-Basis başlığında
    assert sum(v["single_source_products"] for v in sinif.values()) == 1                  # yalnız P2 — Tur 90: özellik analizi şirket geneli; süzgeç yalnız liste (eski 2: P1 ve P2)


def test_tedarikci_suzgeci_sahte_tek_kaynak_uretmez(ortam):
    # P1 hem X hem Y'den alınıyor: Y süzgeci P1'i "tek kaynak" yapmaz; X süzgecinde yalnız X'in tek kaynak ürünü (P3)
    oy = _ozet(ortam, "tedarikci:2")
    assert oy["tek_kaynak"]["urun"] == 0
    ox = _ozet(ortam, "tedarikci:1")
    assert ox["tek_kaynak"]["urun"] == 1 and ox["tek_kaynak"]["tedarikci"] == 1
    assert ox["tek_kaynak"]["tutar_try"] == pytest.approx(1000)
    assert ox["tek_kaynak"]["tutar_try"] <= ox["toplam_try"]
