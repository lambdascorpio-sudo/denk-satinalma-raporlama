"""Tur 5 İş B — Ürünler listesi (`GET /api/products/`) + Excel (`/api/export/products.xlsx`). Uydurma fixture.

Firmalar: 1 A, 2 B. Tedarikçiler: 1 S1, 2 S2 (A) · 3 GIZLI-B-TED (B). Kategori 1 'Metal'.
Ürünler (kod, ad, kategori) ve A kalemleri (sipariş/tarih/tedarikçi · miktar × birim fiyat):
  p1 N2  'Nötr iki'   k1 · PO1 01-10 S1 1×98   · PO2 02-10 S1 1×102          → ort 100, sapma %2,0 (NÖTR sınırı)
  p2 S20 'Sapan'      k1 · PO1 1×100 · PO3 03-10 S2 1×150                     → ort 125, sapma %20,0 (sapan sınırı)
  p3 W   'Ağırlıklı'  —  · PO1 9×100 · PO4 04-10 S1 1×110                     → miktar ağırlıklı ort 101 → %8,9109
                             (B: PO21 05-05 GIZLI-B-TED 100×5 — A izleyicisinin ortalamasına GİRMEZ)
  p4 'AB 12' 'Vida' k1 · PO1 1×10 ; p5 'ab12' 'Vida Uzun' k1 · PO2 1×12       → aynı kod (AB12) iki ad, ortak ort 11
  p6 MC 'Çok para' k1 · PO1 TRY 1×40000 · PO5 05-10 EUR(30) 1×50 · PO6 06-10 EUR(30) 1×60 · PO7 05-01 USD kur yok 1×70
  p7 TK 'Tek kaynak' k1 · PO8 02-01 S2 1×30000 · PO9 06-01 S2 1×30000         → tek kaynak (≥2 sipariş, ≥50.000 TL)
  p8 Q 'Teklifli' k1 · PO10 06-15 S1 talep T1 10×100 (+ ürünsüz kalem 500)   → teklif 80 → tasarruf 200 TL
  p9 BX 'GIZLI-B-URUN' · yalnız B: PO20 06-01 1×777777.77
Eşik altı (A): p1, p3, p6 (pencerede tek tedarikçi, ≥2 sipariş, harcama < 50.000).
"""
import io
import json
import sqlite3

import openpyxl
import pytest
from fastapi.testclient import TestClient

A, B = 1, 2


from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _seed(db_path):
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO companies(id, code, name) VALUES(1,'A1','Firma A'),(2,'B2','Firma B')")
    x("INSERT INTO suppliers(id, name) VALUES(1,'S1'),(2,'S2'),(3,'GIZLI-B-TED')")
    x("INSERT INTO product_categories(id, name) VALUES(1,'Metal')")
    x("INSERT INTO products(id, code, name, category_id) VALUES(1,'N2','Nötr iki',1),(2,'S20','Sapan',1),"
      "(3,'W','Ağırlıklı',NULL),(4,'AB 12','Vida',1),(5,'ab12','Vida Uzun',1),(6,'MC','Çok para',1),"
      "(7,'TK','Tek kaynak',1),(8,'Q','Teklifli',1),(9,'BX','GIZLI-B-URUN',1)")
    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, "
          "internal_req_no, source) VALUES(?,?,?,?,?,?,?,?,'SA')")
    for r in [(1, 'PO1', A, 1, '2025-01-10', 'TRY', None, None), (2, 'PO2', A, 1, '2025-02-10', 'TRY', 1.0, None),
              (3, 'PO3', A, 2, '2025-03-10', 'TRY', 1.0, None), (4, 'PO4', A, 1, '2025-04-10', 'TRY', 1.0, None),
              (5, 'PO5', A, 1, '2025-05-10', 'EUR', 30.0, None), (6, 'PO6', A, 1, '2025-06-10', 'EUR', 30.0, None),
              (7, 'PO7', A, 1, '2025-05-01', 'USD', 1.0, None), (8, 'PO8', A, 2, '2025-02-01', 'TRY', 1.0, None),
              (9, 'PO9', A, 2, '2025-06-01', 'TRY', 1.0, None), (10, 'PO10', A, 1, '2025-06-15', 'TRY', 1.0, 'T1'),
              (20, 'B-SIPARIS-9999', B, 3, '2025-06-01', 'TRY', 1.0, None),
              (21, 'B-SIPARIS-9998', B, 3, '2025-05-05', 'TRY', 1.0, None)]:
        x(po, r)
    oi = "INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax) VALUES(?,?,?,?,?)"
    for r in [(1, 1, 1, 98, 98), (2, 1, 1, 102, 102), (1, 2, 1, 100, 100), (3, 2, 1, 150, 150),
              (1, 3, 9, 100, 900), (4, 3, 1, 110, 110), (21, 3, 100, 5, 500),
              (1, 4, 1, 10, 10), (2, 5, 1, 12, 12),
              (1, 6, 1, 40000, 40000), (5, 6, 1, 50, 50), (6, 6, 1, 60, 60), (7, 6, 1, 70, 70),
              (8, 7, 1, 30000, 30000), (9, 7, 1, 30000, 30000), (10, 8, 10, 100, 1000), (10, None, 1, 500, 500),
              (20, 9, 1, 777777.77, 777777.77)]:
        x(oi, r)
    # Tur 42 TEK birim kuralı: p8 kalemi ve teklifi AYNI birimde (birimsiz kalem teklifle kıyaslanmaz — unit_unknown)
    x("UPDATE order_items SET unit='AD' WHERE product_id=8")
    x("INSERT INTO quotes(company_id, internal_req_no, product_id, supplier_id, price, currency, quote_date, unit) "
      "VALUES(1,'T1',8,2,80,'TRY','2025-06-01','AD')")
    c.commit()
    c.close()


def _izleyici_a(admin):
    r = admin.post("/api/auth/users", json={"username": "iz_a", "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200, r.text
    uid = next(u["id"] for u in admin.get("/api/auth/users").json() if u["username"] == "iz_a")
    _firma_ver(admin, uid, [A], tum=False)
    from app.main import app
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"username": "iz_a", "password": "Gecici-1234"}).status_code == 200
    assert c.post("/api/auth/change-password",
                  json={"old_password": "Gecici-1234", "new_password": "Izleyici-A-2026"}).status_code == 200
    return c


@pytest.fixture
def ortam(admin_client, db_path):
    _seed(db_path)
    return admin_client, _izleyici_a(admin_client)


def _liste(c, **q):
    r = c.get("/api/products/", params={"page_size": 1000, **q})
    assert r.status_code == 200, r.text
    return r.json()


def _by(d):
    return {r["product_id"]: r for r in d["data"]}


def test_sekme_tanimlari_sayilar_tek_istekte(ortam):
    _, iz = ortam
    d = _liste(iz)
    assert sorted(_by(d)) == [1, 2, 3, 4, 5, 6, 7, 8]
    beklenen = {"tumu": {1, 2, 3, 4, 5, 6, 7, 8}, "tek_kaynakli": {7}, "fiyati_sapan": {2}, "tasarruf": {8},
                "kategorisiz": {3}, "a_sinifi": {r["product_id"] for r in d["data"] if r["abc_class"] == "A"}}
    assert d["counts"] == {k: len(v) for k, v in beklenen.items()}
    for sekme, ids in beklenen.items():
        s = _liste(iz, sekme=sekme)
        assert {r["product_id"] for r in s["data"]} == ids, sekme
        assert s["total"] == len(ids) and s["counts"] == d["counts"]
        assert sekme in s["basis"]["sekme_tanimlari"]
    # Tur 5 E2a son tur — "öncesi kümülatif" (Pareto ile aynı yardımcı): p7 60.000 öncesi %0 → A; p6 43.300 öncesi
    # %56,5 < %80 → A (eski kural: payı eklenmiş %97 → C); sonrakiler öncesi %97 → C
    assert beklenen["a_sinifi"] == {6, 7}
    assert iz.get("/api/products/", params={"sekme": "stratejik"}).status_code == 400


def test_sapma_notr_sinir_sapan_sinir_ve_miktar_agirlikli(ortam):
    _, iz = ortam
    r = _by(_liste(iz))
    assert r[1]["deviation_pct"] == 2.0 and r[1]["deviation_state"] == "notr"        # ±%2 dahil NÖTR
    assert r[2]["deviation_pct"] == 20.0 and r[2]["deviation_state"] == "sapan"      # %20 dahil sapan
    assert "fiyati_sapan" in r[2]["risk"] and "fiyati_sapan" not in r[1]["risk"]
    assert r[3]["deviation_pct"] == pytest.approx(8.9109, abs=1e-4)                  # basit ortalama 105 → %4,76 olurdu
    assert r[3]["deviation_state"] == "yukari"
    assert r[7]["deviation_pct"] == 0.0 and r[7]["deviation_state"] == "notr"
    b = _liste(iz)["basis"]
    assert b["esikler"]["sapma_notr_pct"] == 2.0 and b["esikler"]["sapma_sapan_pct"] == 20.0
    k = b["karsilastirma"]
    assert k["karsilastirilan"] + sum(k["karsilastirilamayan"].values()) == b["sayilar"]["products"]
    assert k["karsilastirilamayan"]["yetersiz_kalem"] == 1 and r[8]["not_comparable"] == "yetersiz_kalem"
    assert r[8]["deviation_pct"] is None                                               # tek alım: veri yok, 0 değil


def test_para_birimleri_ayri_toplanmaz_kur_yok_sayilir(ortam):
    _, iz = ortam
    p = _by(_liste(iz))[6]
    assert p["currency"] == "EUR" and p["last_unit_price"] == 60                       # son alımın para biriminde
    assert p["total_spend"] == 40000 + 1500 + 1800 and p["missing_rate_items"] == 1      # USD kursuz: girmez
    pb = {c["currency"]: c for c in p["currencies"]}
    assert set(pb) == {"EUR", "TL", "USD"} and p["currency_count"] == 3
    assert pb["EUR"]["avg_price"] == 55 and pb["EUR"]["deviation_pct"] == pytest.approx(9.0909, abs=1e-4)
    assert pb["TL"]["spend_try"] == 40000 and pb["TL"]["not_comparable"] == "yetersiz_kalem"
    assert pb["USD"]["spend_try"] is None and pb["USD"]["missing_rate_items"] == 1 and pb["USD"]["last_unit_price"] == 70
    assert "kur_yok" in p["risk"]
    assert {r["product_id"] for r in _liste(iz, currency="EUR")["data"]} == {6}
    assert {r["product_id"] for r in _liste(iz, currency="usd")["data"]} == {6}


def test_ayni_kod_iki_ad_ortak_ortalama(ortam):
    _, iz = ortam
    r = _by(_liste(iz))
    for pid in (4, 5):
        assert r[pid]["name_count"] == 2 and r[pid]["names"] == ["Vida", "Vida Uzun"]
    assert r[4]["deviation_pct"] == pytest.approx(-9.0909, abs=1e-4) and r[4]["deviation_state"] == "asagi"
    assert r[5]["deviation_pct"] == pytest.approx(9.0909, abs=1e-4)
    assert r[1]["name_count"] == 1 and r[1]["names"] == []
    assert {x["product_id"] for x in _liste(iz, search="ab 12")["data"]} == {4, 5}
    assert {x["product_id"] for x in _liste(iz, search="VİDA")["data"]} == {4, 5}


@pytest.mark.parametrize("kim,q", [("iz", {}), ("admin", {}), ("admin", {"company_id": A}), ("iz", {"year": 2025})])
def test_abc_paydasi_pareto_ile_ayni(ortam, kim, q):
    admin, iz = ortam
    c = iz if kim == "iz" else admin
    par = c.get("/api/analytics/pareto", params=q)
    pb = json.loads(par.headers["X-Basis"])
    sinif = {i["product_id"]: i["abc_class"] for i in par.json() if i["product_id"] is not None}
    d = _liste(c, **q)
    assert {r["product_id"]: r["abc_class"] for r in d["data"]} == sinif
    assert d["basis"]["spend_total_try"] == pb["cumulative_pct_denominator"]
    ozet = {k: sum(1 for r in d["data"] if r["abc_class"] == k) for k in "ABC"}
    # Pareto sınıf özeti ürünü boş kalem grubunu da bir "ürün" sayar; liste yalnız gerçek ürünleri gösterir
    urunsuz = {k: sum(1 for i in par.json() if i["product_id"] is None and i["abc_class"] == k) for k in "ABC"}
    assert ozet == {k: v["products"] - urunsuz[k] for k, v in pb["class_summary"].items()}
    for r in d["data"]:
        if r["total_spend"] is not None:
            assert r["share_pct"] == pytest.approx(r["total_spend"] / pb["cumulative_pct_denominator"] * 100, abs=1e-3)


def test_abc_paydasi_urunsuz_kalemi_icerir(ortam):
    _, iz = ortam
    d = _liste(iz)
    toplam = sum(r["total_spend"] for r in d["data"] if r["total_spend"] is not None)
    assert d["basis"]["spend_total_try"] == toplam + 500                              # ürünsüz kalem paydada
    assert d["basis"]["sayilar"]["items_no_product"] == 1


def test_tek_kaynak_ve_esik_alti(ortam):
    _, iz = ortam
    d = _liste(iz)
    r = _by(d)
    assert r[7]["single_source"] and "tek_kaynak" in r[7]["risk"] and not r[7]["below_threshold"]
    alti = {pid for pid, x in r.items() if x["below_threshold"]}
    assert alti == {1, 3, 6}
    assert all("esik_alti" in r[p]["risk"] and "tek_kaynak" not in r[p]["risk"] for p in alti)
    assert d["basis"]["tek_kaynak"]["excluded_below_threshold"] == len(alti)
    assert d["basis"]["esikler"]["tek_kaynak_esik_try"] == 50000.0
    # r2: tek tedarikçili ama tek siparişli ürün "tek sipariş" gerekçesi alır (eşik altı DEĞİL)
    neden = {pid: x["single_supplier_reason"] for pid, x in r.items() if x["single_supplier_reason"]}
    assert neden == {1: "esik_alti", 3: "esik_alti", 6: "esik_alti", 4: "tek_siparis", 5: "tek_siparis",
                     8: "tek_siparis"}
    assert r[7]["single_supplier_reason"] is None and r[2]["single_supplier_reason"] is None


def test_tasarruf_bulucu_ile_ayni_hesap(ortam):
    _, iz = ortam
    r = _by(_liste(iz))
    s = iz.get("/api/quotes/savings", params={"limit": 500}).json()
    bek = {}
    for x in s["data"] if "data" in s else s["rows"]:
        if x["saving"] > 0:
            bek.setdefault(x["product_id"], {})[x["currency"]] = x["saving"]
    assert bek == {8: {"TL": 200.0}}
    assert {pid: x["saving_by_currency"] for pid, x in r.items() if x["saving_by_currency"]} == bek
    assert "tasarruf" in r[8]["risk"]
    oz = _liste(iz)["basis"]["ozet"]["top_saving_by_currency"]
    assert oz == [{"product_id": 8, "name": "Teklifli", "code": "Q", "currency": "TL", "saving": 200.0}]


def test_firma_yetkisi(ortam):
    admin, iz = ortam
    r = iz.get("/api/products/", params={"page_size": 1000})
    assert "GIZLI-B" not in r.text and "777777" not in r.text
    assert iz.get("/api/products/", params={"company_id": B}).status_code == 403
    assert iz.get("/api/export/products.xlsx", params={"company_id": B}).status_code == 403
    ad = _by(_liste(admin))
    assert 9 in ad and ad[3]["supplier_count"] == 2                                     # yönetici B'yi görür
    # A izleyicisinin ortalamasına B kalemi girmez; yönetici A seçince aynı sonucu görür
    assert ad[3]["deviation_pct"] != _by(_liste(iz))[3]["deviation_pct"]
    assert _by(_liste(admin, company_id=A))[3]["deviation_pct"] == _by(_liste(iz))[3]["deviation_pct"]
    assert _liste(admin, company_id=A)["counts"] == _liste(iz)["counts"]


def test_arama_tedarikci_siralama_sayfa(ortam):
    _, iz = ortam
    assert {x["product_id"] for x in _liste(iz, supplier_id=2)["data"]} == {2, 7}
    ad = [x["name"] for x in _liste(iz, sort_by="name", sort_dir="asc")["data"]]
    assert ad[0] == "Ağırlıklı" and ad[-1] == "Vida Uzun"
    t = [x["total_spend"] for x in _liste(iz)["data"]]
    assert t == sorted(t, reverse=True)
    dv = [x["deviation_pct"] for x in _liste(iz, sort_by="deviation_pct")["data"]]
    dolu = [v for v in dv if v is not None]
    assert dolu == sorted(dolu, reverse=True) and dv[len(dolu):] == [None] * (len(dv) - len(dolu))   # boş en sonda
    assert iz.get("/api/products/", params={"sort_by": "p.id; DROP"}).status_code == 400
    s1 = iz.get("/api/products/", params={"page": 1, "page_size": 3}).json()
    s2 = iz.get("/api/products/", params={"page": 2, "page_size": 3}).json()
    assert s1["total"] == 8 and len(s1["data"]) == 3
    assert not {x["product_id"] for x in s1["data"]} & {x["product_id"] for x in s2["data"]}
    bos = _liste(iz, search="galvaniz sac")
    assert bos["total"] == 0 and bos["counts"]["tumu"] == 0


def _excel(r):
    ws = openpyxl.load_workbook(io.BytesIO(r.content))
    return list(ws["Ürünler"].iter_rows(values_only=True))[1:], [
        row for row in ws["Dayanak"].iter_rows(values_only=True)]


def test_excel_liste_ile_ayni_ve_secili_urunler(ortam):
    admin, iz = ortam
    for q in [{}, {"sekme": "a_sinifi"}, {"sekme": "kategorisiz"}, {"search": "vida"}, {"sort_by": "name"}]:
        beklenen = [(x["code"], x["name"]) for x in _liste(iz, **q)["data"]]
        satir, _ = _excel(iz.get("/api/export/products.xlsx", params=q))
        assert [(s[0], s[1]) for s in satir] == beklenen, q
    r = iz.get("/api/export/products.xlsx", params={"product_ids": [1, 9, 999]})
    satir, dayanak = _excel(r)
    assert [s[0] for s in satir] == ["N2"] and "GIZLI-B" not in str(dayanak)
    assert any("atlanan" in str(d[1]) and ": 2" in str(d[1]) for d in dayanak)
    assert iz.get("/api/export/products.xlsx", params={"product_ids": list(range(1001))}).status_code == 400
    ra, _ = _excel(admin.get("/api/export/products.xlsx", params={"product_ids": [9]}))
    assert [s[0] for s in ra] == ["BX"]                                              # yönetici B'yi görür
    p6 = next(s for s in _excel(iz.get("/api/export/products.xlsx"))[0] if s[0] == "MC")
    assert p6[3] == 43300 and p6[4] == 1 and p6[9] == "EUR" and p6[18] == 3


# ── Taze-göz B1/B2 (KAPI) ────────────────────────────────────────────────────

def test_ayni_kod_ad_listesi_baska_firmanin_adini_sizdirmaz(ortam, db_path):
    """B'nin yalnız kendi aldığı, A'nın 'AB 12' koduyla AYNI kodlu ürünü: A izleyicisinin ad listesine girmez."""
    admin, iz = ortam
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO products(id, code, name) VALUES(10,'AB12','GIZLI-B-VIDA')")
    c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax) VALUES(20,10,1,9,9)")
    c.commit(); c.close()
    govde = json.dumps(iz.get("/api/products/", params={"page_size": 500}).json(), ensure_ascii=False)
    assert "GIZLI-B" not in govde
    adlar_yon = json.dumps(admin.get("/api/products/", params={"page_size": 500}).json(), ensure_ascii=False)
    assert "GIZLI-B-VIDA" in adlar_yon                       # yönetici görür → test gerçekten bu yolu sınar


def test_excel_tum_sutunlar_liste_ile_ayni(ortam):
    """Excel = liste — yalnız kod/ad değil, sayısal sütunlar da (sütun kayması yakalanır)."""
    admin, _ = ortam
    lst = admin.get("/api/products/", params={"page_size": 500}).json()["data"]
    r = admin.get("/api/export/products.xlsx")
    assert r.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    ws = wb["Ürünler"]
    rows = list(ws.iter_rows(values_only=True))
    ac = {k: t for k, t, *_ in wb["Açıklamalar"].iter_rows(min_row=2, values_only=True)}   # 63-K B3: kısa → tam ad
    bas = [ac.get(h, h) for h in rows[0]]
    sutun = {ad: bas.index(ad) for ad in ("Ürün Kodu", "Harcama TL (kur çevrimli)", "Pay %", "ABC", "Tedarikçi Sayısı",
                                          "Son Birim Fiyat", "Sapma %", "Sipariş", "Kalem")}
    alan = {"Harcama TL (kur çevrimli)": "total_spend", "Pay %": "share_pct", "ABC": "abc_class",
            "Tedarikçi Sayısı": "supplier_count", "Son Birim Fiyat": "last_unit_price", "Sapma %": "deviation_pct",
            "Sipariş": "order_count", "Kalem": "item_count"}
    assert len(rows) - 1 == len(lst)
    for x, d in zip(rows[1:], lst):
        assert x[sutun["Ürün Kodu"]] == d["code"]
        for ad, key in alan.items():
            e, a = x[sutun[ad]], d[key]
            if isinstance(a, float) or isinstance(e, float):
                assert (e is None and a is None) or abs(float(e) - float(a)) < 1e-6, (d["code"], ad, e, a)
            else:
                assert e == a, (d["code"], ad, e, a)


def test_ozet_toplam_sifir_veya_yok_ise_a_sayisi_veri_yok():
    """Toplam ≤ 0 → sınıflama yapılamadı: karar cümlesi '0 üründe (A sınıfı)' DEMEZ (Tur 5 E2a denetim-3 B1)."""
    from app.routers.products import _ozet
    satir = {"abc_class": None, "total_spend": 0, "single_source": False, "saving_by_currency": None,
             "deviation_state": None, "product_id": 1, "name": "X", "code": "X"}
    for payda in (0, None, -5.0):
        o = _ozet([satir], payda)
        assert o["a_products"] is None and o["a_share_pct"] is None and o["a_single_source"] is None
    o = _ozet([dict(satir, abc_class="A", total_spend=10.0, single_source=True)], 10.0)
    assert o["a_products"] == 1 and o["a_share_pct"] == 100.0 and o["a_single_source"] == 1


def test_urun_cekmecesi_tedarikci_karsilastirmasi_para_birimi_ayri(ortam):
    """Tur 6 takip (X6): ürün çekmecesi Tedarikçiler — ortalama birim fiyat AYNI ürün + AYNI para birimi içinde.
    p6 S1: TRY 40000 · EUR 50, 60 · USD 70 → üç satır; eskiden tek satır (40000+50+60+70)/4 = 10045 'ortalama'."""
    admin, iz = ortam
    d = admin.get("/api/analytics/product/6").json()
    rows = d["supplier_comparison"]
    assert [(r["supplier_id"], r["currency"]) for r in rows if r["supplier_id"] == 1] and len(rows) == 3
    pb = {r["currency"]: r for r in rows}
    assert set(pb) == {"TL", "EUR", "USD"}                     # TRY/boş → 'TL' (tek normalleştirme)
    assert pb["TL"]["avg_price"] == 40000 and pb["TL"]["min_price"] == 40000
    assert pb["EUR"]["avg_price"] == 55 and (pb["EUR"]["min_price"], pb["EUR"]["max_price"]) == (50, 60)
    assert pb["EUR"]["order_count"] == 2
    assert pb["USD"]["avg_price"] == 70
    assert all(r["avg_price"] != pytest.approx(10045) for r in rows)
    assert d["basis"]["suppliers_multi_currency"] == 1
    assert "aynı para birimi" in d["basis"]["supplier_comparison_rule"]
    # tek para birimli ürün: tedarikçi başına tek satır (p2: S1 100, S2 150)
    p2 = {r["supplier_id"]: r for r in admin.get("/api/analytics/product/2").json()["supplier_comparison"]}
    assert {k: (v["currency"], v["avg_price"]) for k, v in p2.items()} == {1: ("TL", 100), 2: ("TL", 150)}
    assert admin.get("/api/analytics/product/2").json()["basis"]["suppliers_multi_currency"] == 0
    # firma yetkisi: A izleyicisi p3'te B'nin tedarikçisini görmez
    p3 = iz.get("/api/analytics/product/3").json()["supplier_comparison"]
    assert {r["supplier_id"] for r in p3} == {1}
