"""Tur 4 M1b — karne (5 boyut, null puan, aylık OTIF), tasarruf bulucu, fiyat sapması + kalem ucu + seçili
kalem Excel'i, kalan dürüstlük açıkları (kur çevrimi, veri tarihi, süzgeç). Uydurma fixture; gerçek veri YOK.

Firmalar: 1 A, 2 B. Tedarikçiler: 1 X, 2 Y, 3 Z, 4 Q (yalnız teklif veren).
Sipariş ürünleri (kod dolu): p1 'AB 12' · p2 'KB-7' · p3 'CC1' · p4 'cc 1' (p3 ile normalde ÇAKIŞIR) · p5 'DD9'
Teklif ürünleri (kod BOŞ, kod name'de — Tur 2 B): p11 'ab12'→p1 · p12 'KB-7'→p2 · p13 'CC1'→belirsiz · p15 'DD9'→p5

  Sip  Firma Ted Onay        Para/kur        Talep  Kalem: ürün miktar birim fiyat tutar teslim/fatura stok
  PO1  A     X   2025-03-01  TRY / NULL      T1     I1 p1 10 AD 12 120 OK/OK 03-11 · I2 p1 5 AD 11 55 Kısmen/Hiç 03-20
  PO2  A     X   2025-04-01  EUR / 30        T2     I3 p2 2 M 100 200 Fazla/OK 04-05
  PO3  A     Y   2025-05-01  TRY / 1,0       —      I4 p2 3 M 90 270 OK/OK 05-11 · I5 p3 1 AD 50 50 Hiç/Hiç —
  PO4  A     Y   2025-06-01  TRY / 1,0       —      I6 p5 4 KG 20 80 OK/OK 06-21 · I7 p1 10 AD 10 100 OK/OK 06-10
  PO6  A     Z   2025-06-01  USD / 1,0 (KUR YOK) —  I9 p3 1 AD 1000 1000 ''/NULL · I10 p4 1 AD 40 40 ''/NULL
  PO5  B     X   2025-12-01  TRY / 1,0       B1     I8 p1 1 AD 777777.77 (B işareti) Hiç/Hiç
Veri tarihi: A 2025-06-01, B 2025-12-01 (farklı firmalarda farklı).
Teklifler (A): Q1 T1 p11 Q 9 AD TRY 02-20 · Q2 T1 p11 X 12 AD TRY 02-21 · Q3 TX p12 Q 80 M EUR 03-15 ·
  Q8 T2 p12 Q 50 KG EUR 03-30 · Q9 T2 p12 Y 80 M EUR 03-31 · Q4 TY p13 Q 40 AD TRY 04-01 · Q5 TZ p15 Q 1 KG TRY 05-01
Teklif (B): Q6 B1 p11 Q 1 AD TRY 2025-11-01 (A kalemine ASLA bağlanmaz).
"""
import io
import sqlite3

import openpyxl
import pytest
from fastapi.testclient import TestClient

A, B = 1, 2
X, Y, Z, QS = 1, 2, 3, 4


from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _seed(db_path):
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO companies(id, code, name) VALUES(1,'A1','Firma A'),(2,'B2','Firma B')")
    x("INSERT INTO suppliers(id, name) VALUES(1,'TedX'),(2,'TedY'),(3,'TedZ'),(4,'TedQ')")       # Tur 81-B: 'Ted X'/'Ted Y' ad benzer sayılır, rakip olmaz
    x("INSERT INTO products(id, code, name) VALUES(1,'AB 12','Vida'),(2,'KB-7','Kablo'),(3,'CC1','Conta'),"
      "(4,'cc 1','Conta Iki'),(5,'DD9','Boya'),(11,'','ab12'),(12,NULL,'KB-7'),(13,'','CC1'),(15,'','DD9')")
    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, "
          "exchange_rate, internal_req_no, source) VALUES(?,?,?,?,?,?,?,?,'SA')")
    for r in [(1, 'PO1', A, X, '2025-03-01', 'TRY', None, 'T1'), (2, 'PO2', A, X, '2025-04-01', 'EUR', 30.0, 'T2'),
              (3, 'PO3', A, Y, '2025-05-01', 'TRY', 1.0, None), (4, 'PO4', A, Y, '2025-06-01', 'TRY', 1.0, None),
              (6, 'PO6', A, Z, '2025-06-01', 'USD', 1.0, None), (5, 'PO5', B, X, '2025-12-01', 'TRY', 1.0, 'B1')]:
        x(po, r)
    oi = ("INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax, "
          "delivery_status, invoice_status, stock_entry_date) VALUES(?,?,?,?,?,?,?,?,?,?)")
    for r in [(1, 1, 1, 10, 'AD', 12, 120, 'OK', 'OK', '2025-03-11'),
              (2, 1, 1, 5, 'AD', 11, 55, 'Kısmen', 'Hiç', '2025-03-20'),
              (3, 2, 2, 2, 'M', 100, 200, 'Fazla', 'OK', '2025-04-05'),
              (4, 3, 2, 3, 'M', 90, 270, 'OK', 'OK', '2025-05-11'),
              (5, 3, 3, 1, 'AD', 50, 50, 'Hiç', 'Hiç', None),
              (6, 4, 5, 4, 'KG', 20, 80, 'OK', 'OK', '2025-06-21'),
              (7, 4, 1, 10, 'AD', 10, 100, 'OK', 'OK', '2025-06-10'),
              (9, 6, 3, 1, 'AD', 1000, 1000, '', None, None),
              (10, 6, 4, 1, 'AD', 40, 40, '', None, None),
              (8, 5, 1, 1, 'AD', 777777.77, 777777.77, 'Hiç', 'Hiç', None)]:
        x(oi, r)
    q = ("INSERT INTO quotes(id, company_id, internal_req_no, product_id, supplier_id, price, unit, currency, "
         "quote_date) VALUES(?,?,?,?,?,?,?,?,?)")
    for r in [(1, A, 'T1', 11, QS, 9, 'AD', 'TRY', '2025-02-20'), (2, A, 'T1', 11, X, 12, 'AD', 'TRY', '2025-02-21'),
              (3, A, 'TX', 12, QS, 80, 'M', 'EUR', '2025-03-15'), (8, A, 'T2', 12, QS, 50, 'KG', 'EUR', '2025-03-30'),
              (9, A, 'T2', 12, Y, 80, 'M', 'EUR', '2025-03-31'), (4, A, 'TY', 13, QS, 40, 'AD', 'TRY', '2025-04-01'),
              (5, A, 'TZ', 15, QS, 1, 'KG', 'TRY', '2025-05-01'), (6, B, 'B1', 11, QS, 1, 'AD', 'TRY', '2025-11-01')]:
        x(q, r)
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


def _sc(r):
    import json
    return json.loads(r.headers["X-Basis"])


# ── 5) Karne ────────────────────────────────────────────────────────────────

def test_karne_bes_boyut_null_puan_ve_toplam_kurali(ortam):
    admin, iz = ortam
    r = iz.get("/api/analytics/supplier-scorecard")
    rows = {i["supplier_id"]: i for i in r.json()}
    b = _sc(r)
    assert set(rows) == {X, Y}                           # Z tek sipariş → sıralamaya girmez
    x, y = rows[X], rows[Y]
    assert round(x["otif_pct"], 2) == 33.33              # OK / bilinen: I1 OK, I2 Kısmen, I3 Fazla
    assert round(x["invoice_pct"], 2) == 66.67
    assert x["price_stability"] == 96                    # (p1,TL,AD) 12 ve 11 → cv 0,0435; EUR p2 tek fiyat
    assert x["price_groups"] == 1
    assert x["avg_delivery_days"] == 11.0 and y["avg_delivery_days"] == 13.0
    assert x["speed_score"] == 15 and y["speed_score"] == 0
    # Veri tarihi A = 2025-06-01: tüm siparişler son 6 ayda, önceki dönem yok → trend null + neden
    assert x["trend_score"] is None and "önce" in x["null_reasons"]["trend_score"]
    # Y: aynı ürün+para birimi+birimde ≥2 fiyatı yok → fiyat istikrarı null (eski: 100)
    assert y["price_stability"] is None and "price_stability" in y["null_reasons"]
    # Toplam: yalnız dolu boyutlar; null 0 sayılmaz (sayılsaydı X = 42)
    assert x["total_score_dims"] == 4 and x["total_score"] == 53
    assert y["total_score_dims"] == 3 and y["total_score"] == 50
    assert [x["rank"], y["rank"]] == [1, 2]
    assert b["truncated_suppliers"] == 0 and b["min_dims_for_total"] == 3 and "null boyut" in b["total_score_rule"]
    assert b["null_dimension_counts_eligible"] == {"otif_pct": 0, "invoice_pct": 0, "price_stability": 1,
                                                   "speed_score": 0, "trend_score": 2}
    # Aylık OTIF serisi: son 6 ay veri tarihine göre (2025-01..2025-06)
    ay = {m["month"]: m for m in x["otif_6m"]}
    assert list(ay) == ["2025-01", "2025-02", "2025-03", "2025-04", "2025-05", "2025-06"]
    assert ay["2025-03"]["otif_pct"] == 50 and ay["2025-03"]["otif_n"] == 2
    assert ay["2025-04"]["otif_pct"] == 0 and ay["2025-01"]["otif_pct"] is None


def test_karne_toplam_min_boyut_altinda_null():
    from app.services.analytics import karne as K
    assert K.KARNE_MIN_BOYUT == 3


def test_karne_veri_tarihi_firmaya_gore_ve_yetki(ortam):
    """Farklı firmalarda farklı veri tarihi: A izleyicisi = yönetici company_id=A; yönetici tümü B'nin
    (daha geç) tarihini kullanır ve B kalemi X'in son dönemine girer. A izleyicisine B hiç karışmaz."""
    admin, iz = ortam
    ia = {i["supplier_id"]: i for i in iz.get("/api/analytics/supplier-scorecard").json()}
    aa = {i["supplier_id"]: i for i in admin.get("/api/analytics/supplier-scorecard?company_id=1").json()}
    at = {i["supplier_id"]: i for i in admin.get("/api/analytics/supplier-scorecard").json()}
    for k in ("otif_pct", "trend_score", "total_score", "otif_6m", "total_spend"):
        assert ia[X][k] == aa[X][k], k
    assert at[X]["trend_score"] == 17                     # 50 + (0 − 33,3): B'nin 2025-12 kalemi son dönem
    assert ia[X]["total_spend"] == 6175                   # TL kuru NULL = TL (175) + EUR 200×30


def test_tek_tedarikci_karnesi_ayni_hesap(ortam):
    admin, iz = ortam
    liste = {i["supplier_id"]: i for i in iz.get("/api/analytics/supplier-scorecard").json()}
    d = iz.get(f"/api/suppliers/{X}/scorecard").json()
    assert d["scores"] == {"delivery": liste[X]["otif_pct"], "invoice": liste[X]["invoice_pct"],
                           "price_stability": 96, "speed": 15, "trend": None, "total": 53}
    z = iz.get(f"/api/suppliers/{Z}/scorecard").json()   # tek sipariş: döner ama sıralanmaz
    assert z["karne"]["eligible"] is False and z["karne"]["rank"] is None
    assert z["karne"]["otif_pct"] is None                  # teslim durumu boş → veri yok (0 değil)
    yok = iz.get("/api/suppliers/999/scorecard").json()
    assert yok == {"supplier_id": 999, "scores": None, "karne": None}


def test_siparis_duzeyi_karne_ve_tedarikci_ortalamalari(ortam):
    admin, iz = ortam
    p = iz.get("/api/orders/1/process").json()
    sc = p["order_scorecard"]
    assert sc["order"]["avg_delivery_days"] == 14.5 and sc["order"]["otif_pct"] == 50
    assert sc["supplier"]["avg_delivery_days"] == 11.0 and sc["supplier"]["order_count"] == 2
    assert sc["vs_supplier"]["avg_delivery_days"] == 3.5
    # Tedarikçi ortalaması izinli kapsamda: yönetici B'nin kalemini (stok yok) de sayar ama süre değişmez;
    # OTIF farklıdır (B'nin 'Hiç' kalemi)
    pa = admin.get("/api/orders/1/process").json()["order_scorecard"]["supplier"]
    assert pa["order_count"] == 3 and round(pa["otif_pct"], 2) == 25.0


# ── 6) Tasarruf bulucu ───────────────────────────────────────────────────────

TALEP_PO3_PO4 = ("UPDATE purchase_orders SET internal_req_no='TX', internal_req_key='TX' WHERE id=3",
                 "UPDATE purchase_orders SET internal_req_no='TZ', internal_req_key='TZ' WHERE id=4")


def test_tasarruf_para_birimi_basina_ayri_ve_dayanak(ortam, db_path):
    """Denetim siparis-kimlik B2 (2026-10-04): yalnız pencere eşleşmesi "olası teklif" — tasarrufa girmez. Sınanan
    durumlar (para birimi, ölçek) talep bağıyla kurulur: PO3 ↔ TX (Q3), PO4 ↔ TZ (Q5); I7 (p1, PO4) yalnız pencere."""
    admin, iz = ortam
    _ekle(db_path, *TALEP_PO3_PO4)
    r = iz.get("/api/quotes/savings").json()
    t = r["totals_by_currency"]
    assert set(t) == {"TL", "EUR"}                        # USD kalemi (I9) belirsiz ürün → hesap yok
    # I1 (120 → 90) + I2 (55 → 45); I7 (100 → 90) olası teklif: hesaba girmez (eskiden 50 / 275 / 225)
    assert t["TL"]["saving"] == 40.0 and t["TL"]["actual_amount"] == 175.0 and t["TL"]["cheapest_amount"] == 135.0
    assert t["EUR"]["saving"] == 40.0 and t["EUR"]["cheapest_amount"] == 160.0   # KG teklifi (50) birim farkı
    b = r["basis"]
    assert b["items_total"] == 9 and b["items_matched"] == 3
    assert b["matched_by"] == {"talep": 3, "pencere": 0, "onceki": 0}        # eşleşme yolları; I7 yalnız pencere = olası (eşleşme değil)
    assert b["excluded"]["window_only"] == 1 and b["olasi_teklif"]["kalem"] == 1      # I7
    # I4 TL, aday teklif yalnız EUR (Q3, 03-15, kendi kuru yok). Tur 91-B: başka para birimli teklif TL karşılığıyla
    # kıyaslanır; aynı firmanın kurlu EUR siparişi PO2 04-01 (17 gün, ±7 dışı) → kur bulunamadı = quote_rate_missing
    # (eskiden "başka para birimi, çevrilmez" = other_currency). Kalemin kendi kuru yoksa other_currency kalır.
    assert b["excluded"]["other_currency"] == 0 and b["excluded"]["quote_rate_missing"] == 1
    assert b["excluded"]["ambiguous_product"] == 3        # I5, I9, I10: 'CC1' = 'cc 1' A'nın iki ürünü
    assert b["excluded"]["scale_suspect"] == 1            # I6: 20 / 1
    assert sum(b["excluded"].values()) + b["items_matched"] == b["items_total"]
    assert b["ambiguous_quote_keys"] == 1
    # sıralama: para birimi içinde, tasarruf azalan
    assert [(d["currency"], d["product_id"]) for d in r["data"]] == [("EUR", 2), ("TL", 1)]
    d = iz.get("/api/quotes/savings?product_id=1").json()
    it = {k["item_id"]: k for k in d["items"]}
    assert set(it) == {1, 2}                              # aynı siparişte aynı ürünün iki kalemi ayrı ayrı; I7 olası
    assert it[1]["saving"] == 30.0 and it[2]["saving"] == 10.0
    assert it[1]["min_quote_price"] == 9 and it[1]["link"] == "talep"


def test_tasarruf_baska_firma_teklifi_kullanilmaz_ve_yetki(ortam, db_path):
    admin, iz = ortam
    _ekle(db_path, *TALEP_PO3_PO4)                        # I6 talep bağıyla (ölçek şüphesi sınanır; B2)
    a = admin.get("/api/quotes/savings?company_id=1").json()
    assert a["totals_by_currency"] == iz.get("/api/quotes/savings").json()["totals_by_currency"]
    tum = admin.get("/api/quotes/savings").json()
    # B'nin kalemi B'nin teklifiyle 777777/1 → ölçek şüphesi; B'nin 1 TL teklifi A kalemine bağlanmaz
    assert tum["totals_by_currency"]["TL"]["saving"] == 40.0          # I7 olası teklif (B2): eskiden 50
    assert tum["basis"]["excluded"]["scale_suspect"] == 2
    assert "777777" not in iz.get("/api/quotes/savings?product_id=1").text
    assert iz.get("/api/quotes/savings?company_id=2").status_code == 403


# ── 7) Fiyat sapması + kalem ucu + seçili kalem Excel'i ─────────────────────

def test_kalem_ucu_sapma_para_birimi_ayri(ortam):
    admin, iz = ortam
    r = iz.get("/api/orders/items", params={"limit": 500}).json()
    k = {d["item_id"]: d for d in r["data"]}
    assert r["total"] == 9 and set(k) == {1, 2, 3, 4, 5, 6, 7, 9, 10}
    assert k[1]["price_avg"] == 11 and k[1]["price_avg_n"] == 3 and k[1]["price_deviation_pct"] == 9.0909
    # p2: EUR (I3) ve TL (I4) ayrı ortalama → ikisi de tek kalemlik → sapma yok (karışsaydı 95 ortalama)
    assert k[3]["price_deviation_pct"] is None and k[3]["price_avg"] == 100
    assert k[4]["price_deviation_pct"] is None and k[4]["price_avg"] == 90
    assert k[9]["amount_try"] is None and k[9]["missing_rate"] == 1      # USD kur 1,0 = kur yok
    assert k[1]["amount_try"] == 120                                    # TL kuru NULL → TL
    cur = {c["currency"]: c for c in r["totals"]["by_currency"]}
    assert cur["TL"]["amount"] == 675 and cur["EUR"]["amount"] == 200 and cur["USD"]["amount_try"] is None
    assert r["totals"]["amount_try"] == 6675
    nd = r["basis"]["deviation_null"]
    assert nd["total"] == 6 and nd["under_min_items"] == 6


def test_kalem_ucu_suzgec_sayfa_toplam_tam(ortam):
    admin, iz = ortam
    tam = iz.get("/api/orders/items", params={"product_id": 1, "limit": 1}).json()
    assert tam["total"] == 3 and len(tam["data"]) == 1 and tam["totals"]["item_count"] == 3
    assert tam["data"][0]["item_id"] == 1                               # en büyük mutlak sapma önce
    ust = iz.get("/api/orders/items", params={"yon": "ust", "min_sapma": 5}).json()
    assert [d["item_id"] for d in ust["data"]] == [1]
    assert iz.get("/api/orders/items", params={"currency": "EUR"}).json()["total"] == 1
    assert iz.get("/api/orders/items", params={"yon": "yan"}).status_code == 400
    assert iz.get("/api/orders/items", params={"sort_by": "x; DROP"}).status_code == 400


def test_kalem_ucu_ortalama_yetkili_kapsamda(ortam):
    """B'nin 777777 fiyatlı p1 kalemi A izleyicisinin ortalamasına (dolaylı dahil) girmez."""
    admin, iz = ortam
    ia = {d["item_id"]: d for d in iz.get("/api/orders/items", params={"limit": 500}).json()["data"]}
    ad = {d["item_id"]: d for d in admin.get("/api/orders/items", params={"limit": 500}).json()["data"]}
    assert ia[1]["price_avg"] == 11 and 8 not in ia
    assert ad[1]["price_avg"] > 100000                                   # yönetici B'yi görür
    p = iz.get("/api/orders/1/process").json()
    assert p["item_price_avgs"]["1"]["avg"] == 11.0 and p["items_timeline"][0]["price_deviation_pct"] is not None
    assert iz.get("/api/orders/2/process").json()["item_price_avgs"]["2"]["currency"] == "EUR"


def test_secili_kalem_excel_ve_denetim(ortam, db_path):
    admin, iz = ortam
    r = iz.get("/api/export/order-items.xlsx", params={"item_ids": [1, 3, 8, 999]})
    assert r.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    satir = list(wb["Kalemler"].iter_rows(values_only=True))
    assert len(satir) == 3 and sorted(s[0] for s in satir[1:]) == ["PO1", "PO2"]
    metin = " ".join(str(v) for ws in wb.worksheets for row in ws.iter_rows(values_only=True) for v in row if v)
    assert "777777" not in metin and "atlanan (yetkisiz ya da bulunmayan): 2" in metin   # Tur 18E2 not metni
    k = sqlite3.connect(db_path)
    n = k.execute("SELECT COUNT(*) FROM audit_log WHERE action='disa_aktarma' AND target LIKE '%order-items%'").fetchone()[0]
    k.close()
    assert n == 1
    assert iz.get("/api/export/order-items.xlsx", params={"item_ids": list(range(1002))}).status_code == 400
    assert iz.get("/api/export/order-items.xlsx", params={"company_id": 2, "item_ids": [8]}).status_code == 403


def test_kalem_excel_ekran_ile_ayni(ortam):
    """Süzgeçli dışa aktarma = ekrandaki liste (aynı kalemler, aynı sıra, aynı sapma)."""
    admin, iz = ortam
    q = {"yon": "ust", "min_sapma": 0, "sort_by": "sapma", "sort_dir": "desc"}
    ekran = iz.get("/api/orders/items", params={**q, "limit": 500}).json()["data"]
    wb = openpyxl.load_workbook(io.BytesIO(iz.get("/api/export/order-items.xlsx", params=q).content))
    satir = list(wb["Kalemler"].iter_rows(values_only=True))[1:]
    assert [s[0] for s in satir] == [d["order_no"] for d in ekran]
    assert [s[14] for s in satir] == [d["price_deviation_pct"] for d in ekran]


# ── 9) Kalan dürüstlük açıkları ──────────────────────────────────────────────

def test_tedarikci_detayi_liste_ile_tutarli_ve_veri_tarihi(ortam):
    admin, iz = ortam
    lst = {s["id"]: s for s in iz.get("/api/suppliers/", params={"page_size": 100}).json()["data"]}
    for sid in (X, Y, Z):
        d = iz.get(f"/api/suppliers/{sid}").json()
        assert d["total_spend"] == lst[sid]["total_spend"], sid
        assert sum(v["total"] or 0 for v in d["spend_by_year"]) == (lst[sid]["total_spend"] or 0)
    d = iz.get(f"/api/suppliers/{X}").json()
    assert d["total_spend"] == 6175 and [m["month"] for m in d["monthly_trend"]] == ["2025-03", "2025-04"]
    assert d["basis"]["reference_date"] == "2025-06-01"
    z = iz.get(f"/api/suppliers/{Z}").json()
    assert z["total_spend"] is None and z["basis"]["missing_rate_items"] == 2


def test_genel_bakis_ve_tipler_kur_cevrimli(ortam):
    admin, iz = ortam
    o = iz.get("/api/orders/stats/overview").json()
    assert o["total_excl_tax"] == 6675 and o["basis"]["missing_rate_items"] == 2
    assert iz.get("/api/orders/stats/overview?year=2025").json()["total_excl_tax"] == 6675


def test_firma_disiplini_veri_tarihine_gore(ortam):
    admin, iz = ortam
    r = iz.get("/api/analytics/firm-discipline")
    row = r.json()[0]
    # A veri tarihi 2025-06-01: I2 'Kısmen' 92 gün, I5 'Hiç' 31 gün; I3 'Fazla' (stok girişi dolu) bekleyen değil.
    # Tur 47 A tek açık tanımı (stok girişi boş = teslim edilmemiş): I9/I10 teslim durumu boş ama stok girişi YOK → açık,
    # 0 gün (PO6 dönem tarihi = veri tarihi). Eskiden durum boş kalem sayılmıyordu.
    assert (row["age_0_30"], row["age_31_90"], row["age_91_180"], row["age_180_plus"]) == (2, 1, 1, 0)
    assert _sc(r)["reference_date"] == "2025-06-01"


def test_kategori_harcamasi_kursuz_dovizi_toplamaz(ortam, db_path):
    from app.services import categories
    k = sqlite3.connect(db_path)
    k.row_factory = sqlite3.Row
    spend, basis, total = categories.spend_by_product(k)
    k.close()
    assert basis["missing_rate_items"] == 2
    assert total == 6675 + 777777.77                     # USD kur 1,0 (1000+40) girmez; TL kuru NULL girer


def test_teklif_siralamasi_para_birimi_icinde_ve_durum_suzgeci(ortam):
    from fastapi import HTTPException
    from app.routers.quotes import filter_groups, sort_groups
    g = [{"key": "a", "currency": "TL", "overpaid": 100.0}, {"key": "b", "currency": "EUR", "overpaid": 50.0},
         {"key": "c", "currency": "TL", "overpaid": 10.0}, {"key": "d", "currency": "EUR", "overpaid": None}]
    assert [x["key"] for x in sort_groups(g, "overpaid", "desc")] == ["b", "a", "c", "d"]
    assert [x["key"] for x in sort_groups(g, "overpaid", "asc")] == ["b", "c", "a", "d"]
    with pytest.raises(HTTPException):
        filter_groups(g, "bilinmeyen")
    admin, iz = ortam
    assert iz.get("/api/quotes/comparisons?status=yok").status_code == 400
    r = iz.get("/api/quotes/comparisons?status=rekabet_yok").json()
    assert r["total"] >= 1 and all(not x["competition"] for x in r["data"])
    assert all(x["currency"] == "EUR" for x in iz.get("/api/quotes/comparisons?currency=EUR").json()["data"])


# ── 10) Web'in bekleyen API eksikleri ────────────────────────────────────────

def test_kraljic_urun_kimligi_ve_pareto_sinif_ozeti(ortam):
    admin, iz = ortam
    kr = iz.get("/api/analytics/kraljic").json()
    assert all("product_id" in i for i in kr) and {i["product_id"] for i in kr} >= {1, 2}
    r = iz.get("/api/analytics/pareto")
    b = _sc(r)
    oz = b["class_summary"]
    assert b["class_summary_products"] == 5
    assert sum(v["products"] for v in oz.values()) == 5
    assert round(sum(v["spend"] for v in oz.values()), 2) == 6675
    # Tur 5 E2a son tur — "öncesi kümülatif" (metrikler.kumulatif_sinifla): p2 %93,9 baskın → A (öncesi %0; eski
    # kural B); sonraki ürün öncesi %93,9 → B; kalanlar öncesi ≥%95 → C; p4 kursuz → C (0)
    assert (oz["A"]["products"], oz["B"]["products"], oz["C"]["products"]) == (1, 1, 3)


def test_tr_sayi_bicimi_ve_tek_kaynak_tanimi(ortam):
    from app.services.analytics.metrikler import tr_sayi
    assert tr_sayi(50000) == "50.000" and tr_sayi(1234.5, 2) == "1.234,50" and tr_sayi(0) == "0"
    assert tr_sayi(-1234567.891, 1) == "-1.234.567,9" and tr_sayi(None) == "—"
    admin, iz = ortam
    t = iz.get("/api/analytics/risk").json()["basis"]["single_source_products"]["tanim"]
    assert "50.000 TL" in t and "50,000" not in t


def test_birim_kurali_sayisal_birim_bilinmiyor_ve_sql_python_esit():
    """Hatalı eşlemede içe aktarma birim fiyatını birim sütununa yazmış: sayısal 'birim' grup anahtarı olmaz
    (olsaydı her fiyat kendi grubunda kalır, sapma hep 0 çıkardı). SQL ve Python aynı sonucu verir."""
    from app.services.analytics.metrikler import birim, birim_sql, para_birimi, para_birimi_sql
    c = sqlite3.connect(":memory:")
    # Tur 42: birim_sql birim eşlemesini kod sözlüğünden okur (eşleme yok → BIRIM_KURALI ile birebir)
    c.execute("CREATE TABLE code_dictionary(field TEXT, code TEXT, label TEXT, PRIMARY KEY(field, code))")
    for u, beklenen in [("12.5", ""), (" ad ", "AD"), ("3600", ""), ("m2", "M2"), (None, ""), ("Kg", "KG")]:
        assert birim(u) == beklenen
        assert c.execute(f"SELECT {birim_sql('t')} FROM (SELECT ? AS unit) t", (u,)).fetchone()[0] == beklenen
    for v in [None, "TRY", "tl", "EUR", " usd", "YTL", ""]:
        assert para_birimi(v) == c.execute(f"SELECT {para_birimi_sql('t', None)} FROM (SELECT ? AS currency) t",
                                           (v,)).fetchone()[0], v


# ── Düzeltme turu (denetim M1b: MA, MB, MD, ME, sayaçlar, B5, S1, S4, S5, S6) ───────────────────

def _ekle(db_path, *sqls):
    k = sqlite3.connect(db_path)
    for s in sqls:
        k.execute(s)
    k.commit()
    k.close()


def test_karne_toplam_iki_boyut_null_uc_boyut_dolu(ortam, db_path):
    """MA: davranış — 2 dolu boyutlu UYGUN tedarikçinin toplamı null ve sıralanmaz; 3 dolu boyutlu (Y) dolu.
    W: 2 sipariş (A), aynı ürün aynı fiyat → fiyat istikrarı 100; teslim OK → OTIF 100; fatura durumu boş,
    stok tarihi yok, önceki dönem yok → 3 boyut null."""
    admin, iz = ortam
    _ekle(db_path,
          "INSERT INTO suppliers(id, name) VALUES(5, 'Ted W')",
          "INSERT INTO products(id, code, name) VALUES(6, 'EE5', 'Pul')",
          "INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, source) "
          "VALUES(11,'PW1',1,5,'2025-05-15','TRY','SA'),(12,'PW2',1,5,'2025-05-16','TRY','SA')",
          "INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax, "
          "delivery_status) VALUES(21,11,6,1,'AD',10,10,'OK'),(22,12,6,1,'AD',10,10,'OK')")
    rows = {i["supplier_id"]: i for i in iz.get("/api/analytics/supplier-scorecard").json()}
    w = rows[5]
    assert w["eligible"] is True and w["total_score_dims"] == 2
    assert w["otif_pct"] == 100 and w["price_stability"] == 100
    assert w["total_score"] is None and w["rank"] is None            # 2 boyut → toplam yok
    assert rows[Y]["total_score_dims"] == 3 and rows[Y]["total_score"] == 50 and rows[Y]["rank"] is not None


def test_tasarruf_pencere_sayaclar_ve_teklif_duzeyi_olcek(ortam, db_path):
    """MB + dört sayaç + S4. PO7 (A, 2025-05-20, talep T1 — B2: pencere eşleşmesi olası teklif, sayaçlar talep bağıyla):
      I11 p7 'FF1' 2 AD 6 — tek teklifi 2024-01-01 (365 gün penceresinin DIŞINDA) → no_quote_in_window
      I12 p1 miktar 0 → no_price_or_qty · I13 p1 1 AD 8 / I15 p1 1 AD 9 → en ucuz teklif 9 → zaten en ucuz
    S4: T1'e 0,5 TL'lik ölçek şüpheli teklif eklenir → I1/I2 bu teklifi dışlar, 9 ile değerlendirilir."""
    admin, iz = ortam
    _ekle(db_path,
          "INSERT INTO products(id, code, name) VALUES(7,'FF1','Somun'),(17,'','FF1')",
          "INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, source) "
          "VALUES(7,'PO7',1,2,'2025-05-20','TRY','SA')",
          "UPDATE purchase_orders SET internal_req_no='T1', internal_req_key='T1' WHERE id=7", *TALEP_PO3_PO4,
          "INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax, "
          "delivery_status) VALUES(11,7,7,2,'AD',6,12,'OK'),(12,7,1,0,'AD',10,0,'OK'),(13,7,1,1,'AD',8,8,'OK'),"
          "(15,7,1,1,'AD',9,9,'OK')",
          "INSERT INTO quotes(id, company_id, internal_req_no, product_id, supplier_id, price, unit, currency, "
          "quote_date) VALUES(20,1,'TESKI',17,4,5,'AD','TRY','2024-01-01'),"
          "(21,1,'T1',11,4,0.5,'AD','TRY','2025-02-22')")
    r = iz.get("/api/quotes/savings").json()
    b = r["basis"]
    assert b["excluded"]["no_quote_in_window"] == 1                   # I11 (pencere dışı teklif sayılmaz)
    assert b["excluded"]["no_price_or_qty"] == 1                      # I12
    assert b["already_at_or_below_min"] == 2                          # I13 (8 < 9) ve I15 (9 = 9, eşitlik)
    assert b["items_with_saving"] == 3                                # I1, I2, I3 (I7 olası teklif)
    assert b["items_matched"] == 5 and b["items_total"] == 13
    assert b["excluded"]["window_only"] == 1                          # I7 (PO4 talebi TZ, p1 yalnız pencerede)
    assert b["excluded"]["scale_suspect"] == 1                        # I6: tek teklifi (1 KG) 20× → kalem dışı
    assert b["scale_suspect_quotes"] == 5          # Q21 × (I1, I2, I13, I15 talep) + (I6, Q5)
    assert r["totals_by_currency"]["TL"]["saving"] == 40.0            # Q21 ne kalemi düşürdü ne en ucuz oldu
    it = {k["item_id"]: k for k in iz.get("/api/quotes/savings?product_id=1").json()["items"]}
    assert it[1]["min_quote_price"] == 9 and it[13]["saving"] == 0 and it[13]["link"] == "talep"
    # Tur 81 hüküm 1 (K5): I15 kazananı teklif vermemiş, sipariş fiyatına %1 içindeki 9 (QS) kazanan tarafı, rakip 12 (X)
    assert it[15]["saving"] == 0 and it[15]["actual_amount"] == 9 and it[15]["cheapest_amount"] == 12
    # S3: basis'te açık. Tur 91-B: başka para birimli teklif artık TL karşılığıyla kıyaslanır (eski "kur çevrimiyle
    # KIYASLANMAZ" metni kalktı); kural ve kuru bulunamayan kalemin nedeni basis'te yazılı
    assert "TL karşılığı üzerinden" in b["para_birimi"] and "quote_rate_missing" in b["para_birimi"]


def test_kalem_ortalamasi_yonetici_firma_secince_b_girmez(ortam):
    """ME: gölge görünüm yöneticiyi korumaz — ortalama kapsamı yıl+firma süzgeciyle daralmalı."""
    admin, iz = ortam
    for q in ({"company_id": A}, {"company_id": A, "year": 2025}):
        k = {d["item_id"]: d for d in admin.get("/api/orders/items", params={**q, "limit": 500}).json()["data"]}
        assert k[1]["price_avg"] == 11 and k[1]["price_avg_n"] == 3, q     # B'nin 777777'si yok
        assert k[1]["price_deviation_pct"] == 9.0909
    tum = {d["item_id"]: d for d in admin.get("/api/orders/items", params={"limit": 500}).json()["data"]}
    assert tum[1]["price_avg_n"] == 4                                   # süzgeçsiz yönetici B'yi görür


def test_karne_yil_secilince_trend_referansi_o_yil(ortam, db_path):
    """S1: yıl seçiliyse trend/seri referansı seçili yılın süzgeçli son onayı (firmanın genel tarihi değil)."""
    admin, iz = ortam
    _ekle(db_path,
          "INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, source) "
          "VALUES(8,'PO8',1,1,'2024-06-01','TRY','SA')",
          "INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax, "
          "delivery_status) VALUES(14,8,1,1,'AD',12,12,'OK')")
    d = iz.get(f"/api/suppliers/{X}/scorecard", params={"year": 2024}).json()
    assert d["basis"]["reference_date"] == "2024-06-01"
    k = d["karne"]
    assert k["recent_n"] == 1 and k["recent_otif"] == 100              # eski: 2025-06-01'e göre boş pencere
    assert "öncesinde" in k["null_reasons"]["trend_score"]
    assert [m["month"] for m in k["otif_6m"]][-1] == "2024-06" and k["otif_6m"][-1]["otif_pct"] == 100
    assert _sc(iz.get("/api/analytics/supplier-scorecard"))["reference_date"] == "2025-06-01"


def test_birim_bilimsel_gosterim_ve_para_birimi_trim(ortam, db_path):
    """B5 + S5: '1e-09' birim sayılmaz; ' tl' / 'try ' kur çevriminde ve gruplamada TL (tek kural)."""
    from app.services.analytics.metrikler import birim, birim_sql, para_birimi, spend_sql, rate_missing_sql
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE code_dictionary(field TEXT, code TEXT, label TEXT, PRIMARY KEY(field, code))")   # Tur 42
    for u, bek in [("1e-09", ""), ("1E+03", ""), ("2.5e3", ""), ("KG", "KG"), ("M2", "M2"), ("E", "E")]:
        assert birim(u) == bek and c.execute(f"SELECT {birim_sql('t')} FROM (SELECT ? AS unit) t",
                                             (u,)).fetchone()[0] == bek, u
    for v in (" tl", "try ", " TRY "):
        assert para_birimi(v) == "TL"
        s, m = c.execute(f"SELECT {spend_sql('100', 't', None)}, {rate_missing_sql('t', None)} "
                         f"FROM (SELECT ? AS currency, NULL AS exchange_rate) t", (v,)).fetchone()
        assert (s, m) == (100, 0), v
    admin, iz = ortam
    _ekle(db_path, "UPDATE purchase_orders SET currency=' try ' WHERE id=3")
    k = {d["item_id"]: d for d in iz.get("/api/orders/items", params={"limit": 500}).json()["data"]}
    assert k[4]["currency"] == "TL" and k[4]["amount_try"] == 270 and k[4]["missing_rate"] == 0


def test_firma_disiplini_bos_durum_dislanan_sayilir(ortam):
    """S6: '' (ve yalnız boşluk) teslim durumu da dışlanan sayısına girer (BEKLEYEN_KALEM ile aynı)."""
    admin, iz = ortam
    # Tur 47 A: I9, I10 durumu boş ama stok girişi de boş → açık sayılır (dışlanmaz) → dışlanan durumu boş kalem 0
    assert _sc(iz.get("/api/analytics/firm-discipline"))["excluded_null_delivery_status"] == 0


# MD: Excel = ekran — TÜM Excel uçları, liste ucuyla aynı parametrelerle (M1a B5 sınıfını kapatır). Yeni bir
# .xlsx ucu eklenip buraya eşlenmezse test_her_excel_ucu_eslenmis KIRMIZI olur.
EXCEL_ESLEME = {
    "/api/export/orders.xlsx": ("/api/orders/", "Siparişler", lambda s: s[0], lambda d: d["order_no"],
                                {"page_size": 1000},
                                [{}, {"gecikmis": True}, {"faturasiz": True}, {"tek_kaynak": True},
                                 {"supplier_id": 1}, {"year": 2025}, {"search": "PO1"},
                                 {"sort_by": "order_no", "sort_dir": "asc"},
                                 {"tf": "total_try:gt:100"}, {"tf": "supplier_name:icerir:ted y"}]),
    "/api/export/suppliers.xlsx": ("/api/suppliers/", "Tedarikçiler", lambda s: s[0], lambda d: d["name"],
                                   {"page_size": 1000},
                                   [{}, {"sekme": "stratejik"}, {"sekme": "tek_kaynakli"}, {"search": "X"},
                                    {"sort_by": "name", "sort_dir": "asc"}, {"tf": "name:icerir:ted y"}]),
    "/api/export/quotes.xlsx": ("/api/quotes/comparisons", "Teklifler", lambda s: (s[1], s[2], s[4]),
                                lambda d: (d["internal_req_no"], d["product_code"], d["currency"]),
                                {"page_size": 500},
                                [{}, {"currency": "EUR"}, {"currency": "TRY"}, {"sort_by": "min_price"},
                                 {"tf": "currency:in:EUR"}]
                                + [{"status": s} for s in ("fark_var", "fark_yok", "rekabet_yok", "karisik",
                                                           "hesaplanamayan")]),
    "/api/export/order-items.xlsx": ("/api/orders/items", "Kalemler", lambda s: (s[0], s[4], s[14]),
                                     lambda d: (d["order_no"], d["product_code"], d["price_deviation_pct"]),
                                     {"limit": 500},
                                     [{}, {"currency": "EUR"}, {"yon": "ust", "min_sapma": 0}, {"product_id": 1},
                                      {"sort_by": "tutar"}, {"search": "PO4"}, {"tf": "amount_try:gt:100"},
                                      {"tf": "unit:in:AD"}, {"sort_by": "supplier_name", "sort_dir": "asc"}]),
    # Tur 5 İş B: ürün listesi — sekme süzgeçleri sunucuda
    "/api/export/products.xlsx": ("/api/products/", "Ürünler", lambda s: (s[0], s[1]),
                                  lambda d: (d["code"], d["name"]), {"page_size": 1000},
                                  [{}, {"sekme": "tek_kaynakli"}, {"sekme": "tasarruf"}, {"sekme": "a_sinifi"},
                                   {"sekme": "fiyati_sapan"}, {"sekme": "kategorisiz"}, {"currency": "EUR"},
                                   {"search": "cc"}, {"supplier_id": 2}, {"year": 2025},
                                   {"sort_by": "name", "sort_dir": "asc"}, {"sort_by": "deviation_pct"},
                                   {"tf": "name:icerir:conta"}]),
    # Tur 18E2: Teklifler › Tasarruf fırsatı — tasarruf bulucu ile aynı hesap ve sıra
    "/api/export/savings.xlsx": ("/api/quotes/savings", "Tasarruf", lambda s: (s[0], s[2]),
                                 lambda d: (d["product_code"], d["currency"]), {"limit": 500},
                                 [{}, {"currency": "EUR"}, {"currency": "TRY"}, {"year": 2025}, {"company_id": 1}]),
}


def test_her_excel_ucu_eslenmis():
    from fastapi.routing import APIRoute
    from app.main import app
    from app.routers.export import EKRAN_EXCEL_UCLARI
    xlsx = {r.path for r in app.routes if isinstance(r, APIRoute) and r.path.endswith(".xlsx")}
    # Tur 19A1: ekran tablosu Excel'leri liste ucuyla değil EKRAN API'siyle eşlenir (satır = ekran API'si, başlık = ekran
    # sütunları, yetki, süzgeç) — tests/test_t19a1_ekran_excel.py; kayıtta olup orada testi olmayan uç orada KIRMIZI.
    # Tur 30-B: tek sipariş kapsamlı karşılaştırma Excel'i liste/ekran tablosu değil — kendi testi tests/test_t30b_*.py
    # (test_excel_aktarimi_ekrandaki_sayilar + firma yetki detektörü) kapsar.
    # Tur 38 Raporlar 1/3: hazır rapor Excel'i ekran tablosu değil — tests/test_hazir_raporlar.py (sayılar = ekran ucu) kapsar.
    # Mesaj 30: Talepler Excel'i — bu dosyanın tohumunda talep yok; satır eşitliği (tf, sıralama, arama, sütun seçimi)
    # tests/test_tablo_filtre.py::test_talepler_excel_liste_ile_ayni + test_excel_tf_sutunlar_satir_esitligi'nde.
    # Tur 43 T1: ürün teklif geçmişi Excel'i (çekmece) — satırlar = /api/products/{id}/teklifler (tests/test_t43a_*.py)
    ozel = {"/api/export/teklif-karsilastirma/{order_id}.xlsx", "/api/raporlar/hazir/{hazir_id}.xlsx",
            "/api/export/talepler.xlsx", "/api/export/products/{product_id}/teklifler.xlsx", "/api/karsilastir/tesis.xlsx"}
    beklenen = set(EXCEL_ESLEME) | set(EKRAN_EXCEL_UCLARI) | ozel
    assert xlsx == beklenen, xlsx ^ beklenen


def test_t60a_pano_excel_uclari_kayitli():
    """Tur 60-A: yeni pano Excel uçları (Nakliye · Veri kapsamı · Yönetici) ekran kaydında; satır/yetki testleri
    tests/test_t60a_pano_excel.py'de (kayıt eşitliği test_t19a1_ekran_excel.test_her_ekran_excel_ucu_bu_dosyada_sinanir)."""
    from fastapi.routing import APIRoute
    from app.main import app
    from app.routers.export import EKRAN_EXCEL_UCLARI
    yeni = {"/api/export/nakliye.xlsx", "/api/export/veri-kapsami.xlsx", "/api/export/yonetici.xlsx",
            # Tur 60-A2: Yönetici › Pazarlık kartı · Kategori paneli (varlık seçimli)
            "/api/export/yonetici/pazarlik/{supplier_id}.xlsx", "/api/export/yonetici/kategori/{category_id}.xlsx"}
    assert yeni <= set(EKRAN_EXCEL_UCLARI)
    assert yeni <= {r.path for r in app.routes if isinstance(r, APIRoute) and r.path.endswith(".xlsx")}


@pytest.mark.parametrize("excel", sorted(EXCEL_ESLEME))
def test_excel_satirlari_liste_ile_ayni(ortam, excel):
    admin, iz = ortam
    liste, sayfa, x_anahtar, l_anahtar, sayfalama, varyantlar = EXCEL_ESLEME[excel]
    hepsi = len(iz.get(liste, params=sayfalama).json()["data"])
    daralan = 0
    for q in varyantlar:
        lst = iz.get(liste, params={**q, **sayfalama})
        assert lst.status_code == 200, (liste, q)
        beklenen = [l_anahtar(d) for d in lst.json()["data"]]
        r = iz.get(excel, params=q)
        assert r.status_code == 200, (excel, q)
        satir = list(openpyxl.load_workbook(io.BytesIO(r.content))[sayfa].iter_rows(values_only=True))[1:]
        assert [x_anahtar(s) for s in satir] == beklenen, (excel, q)
        daralan += 0 < len(beklenen) < hepsi
    assert daralan >= 1, "varyantların hiçbiri listeyi daraltmadı — karşılaştırma kör"
