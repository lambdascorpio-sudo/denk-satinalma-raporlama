"""
Serbest kırılım — `GET /api/analytics/breakdown` (Temel ilke 1 + kırmızı çizgi 1).
Toplamlar /kpis ile BİREBİR tutarlı olmalı: "(boş)" ve "Diğer" satırları dahil hiçbir kalem düşmez.
Tüm adlar/kodlar UYDURMADIR (kırmızı çizgi 2).

Veri deseni (elle; beklenen sayılar bu tablodan elle hesaplandı):
  Firmalar 1 'Uydurma A', 2 'Uydurma B' · Tedarikçiler 1 X, 2 Y, 3 Z · KATEGORİ YOK
  Sip Firma Ted  Onay        Para/Kur  Tip
  O1  1     1    2025-01-10  TRY 1     PO001
  O2  1     2    2025-02-15  USD 30    PO003
  O3  2     3    2025-03-20  TRY 1     PO001
  O4  1     1    2026-01-05  TRY 1     PO001   (yıl filtresi dışı)
  O5  1     NULL 2025-04-01  TRY 1     PO001   (tedarikçisiz)
  O6  1     2    2025-05-01  TRY 1     PO001   (KALEMSİZ sipariş)

  Kalem Sip Ürün Tutar  TRY   Teslim  Stok        Lead  extra
  I1    O1  p1   100    100   OK      2025-01-20  10    proje_kodu=PRJ-A, masraf_merkezi=MM-1
  I2    O1  p2   50     50    Hiç     -           -     proje_kodu=PRJ-B
  I3    O2  p1   10     300   OK      2025-02-10  -5    proje_kodu=PRJ-A, masraf_merkezi=MM-2
  I4    O2  p3   NULL   -     ''      -           -     masraf_merkezi=MM-1
  I5    O3  p2   200    200   OK      2026-06-01  438   proje_kodu=PRJ-C
  I6    O3  p3   70     70    Kısmen  2025-04-01  12    (extra yok)
  I7    O4  p1   500    500   OK      2026-01-15  10    proje_kodu="  " (boşluk = boş)
  I8    O5  p2   30     30    OK      2025-04-11  10    masraf_merkezi=MM-3

  Toplam harcama 1250 · proje_kodu dolu 4/8 (%50) · F = year=2025&company_id=1 → I1,I2,I3,I4,I8 (480)
"""
import json
import sqlite3

import pytest

from app.services.analytics import metrikler as M

F = "?year=2025&company_id=1"
BD = "/api/analytics/breakdown"


def seed(db_path, categories=False):
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO companies(id, code, name) VALUES(1,'01','Uydurma A'),(2,'02','Uydurma B')")
    x("INSERT INTO suppliers(id, name) VALUES(1,'Uydurma Ted X'),(2,'Uydurma Ted Y'),(3,'Uydurma Ted Z')")
    x("INSERT INTO products(id, name) VALUES(1,'Uydurma Kalem 1'),(2,'Uydurma Kalem 2'),(3,'Uydurma Kalem 3')")
    if categories:
        x("INSERT INTO product_categories(id, name) VALUES(1,'Uydurma Grup')")
        x("UPDATE products SET category_id=1 WHERE id=1")
    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, "
          "exchange_rate, order_type, payment_method, source) VALUES(?,?,?,?,?,?,?,?,?,'SA')")
    x(po, (1, 'S1', 1, 1, '2025-01-10', 'TRY', 1.0, 'PO001', 'Havale'))
    x(po, (2, 'S2', 1, 2, '2025-02-15', 'USD', 30.0, 'PO003', None))
    x(po, (3, 'S3', 2, 3, '2025-03-20', 'TRY', 1.0, 'PO001', 'Havale'))
    x(po, (4, 'S4', 1, 1, '2026-01-05', 'TRY', 1.0, 'PO001', None))
    x(po, (5, 'S5', 1, None, '2025-04-01', 'TRY', 1.0, 'PO001', None))
    x(po, (6, 'S6', 1, 2, '2025-05-01', 'TRY', 1.0, 'PO001', None))
    oi = ("INSERT INTO order_items(id, order_id, product_id, amount_excl_tax, delivery_status, "
          "stock_entry_date, extra) VALUES(?,?,?,?,?,?,?)")
    j = lambda **k: json.dumps(k, ensure_ascii=False)  # noqa: E731
    x(oi, (1, 1, 1, 100, 'OK', '2025-01-20', j(proje_kodu="PRJ-A", masraf_merkezi="MM-1")))
    x(oi, (2, 1, 2, 50, 'Hiç', None, j(proje_kodu="PRJ-B")))
    x(oi, (3, 2, 1, 10, 'OK', '2025-02-10', j(proje_kodu="PRJ-A", masraf_merkezi="MM-2")))
    x(oi, (4, 2, 3, None, '', None, j(masraf_merkezi="MM-1")))
    x(oi, (5, 3, 2, 200, 'OK', '2026-06-01', j(proje_kodu="PRJ-C")))
    x(oi, (6, 3, 3, 70, 'Kısmen', '2025-04-01', None))
    x(oi, (7, 4, 1, 500, 'OK', '2026-01-15', j(proje_kodu="  ")))
    x(oi, (8, 5, 2, 30, 'OK', '2025-04-11', j(masraf_merkezi="MM-3")))
    reg = ("INSERT INTO field_registry(key, label, entity, source, first_seen, last_seen) "
           "VALUES(?,?,?,?,'2026-09-25','2026-09-25')")
    x(reg, ("proje_kodu", "Proje kodu", "order_items", "serbest"))
    x(reg, ("masraf_merkezi", "Masraf Merkezi", "order_items", "taninan"))
    x(reg, ("teklif_notu", "Teklif notu", "quotes", "serbest"))
    c.commit()
    c.close()


@pytest.fixture
def api(admin_client, db_path):
    seed(db_path)
    return admin_client


def _get(api, url):
    r = api.get(url)
    assert r.status_code == 200, r.text
    return r.json()


def _vals(body):
    return {(r["kind"], r["label"]): r["value"] for r in body["rows"]}


# ── Tutarlılık: KPI toplamı ile birebir ─────────────────────────────────────

def test_serbest_alan_toplami_kpi_ile_birebir(api):
    b = _get(api, BD + "?dim=alan:proje_kodu&measure=harcama")
    kpi = _get(api, "/api/analytics/kpis")["total_spend"]
    assert kpi == pytest.approx(1250)
    assert b["total"] == pytest.approx(kpi)
    assert sum(r["value"] or 0 for r in b["rows"]) == pytest.approx(kpi)   # (boş) dahil
    assert _vals(b) == pytest.approx({("deger", "PRJ-A"): 400, ("deger", "PRJ-C"): 200,
                                      ("deger", "PRJ-B"): 50, ("bos", "(boş)"): 600})
    assert [r["label"] for r in b["rows"]] == ["PRJ-A", "PRJ-C", "PRJ-B", "(boş)"]
    basis = b["basis"]
    assert basis["item_count"] == 8 == sum(r["item_count"] for r in b["rows"])
    assert basis["dim_empty_items"] == 4                       # I4, I6, I7 (boşluk), I8
    assert basis["measure_excluded"] == {"missing_amount": 1, "non_try_items": 2, "missing_rate": 0}
    assert basis["orders_without_items"] == 1                  # O6
    assert b["dim"] == {"dim": "alan:proje_kodu", "title": "Proje kodu", "source": "serbest",
                        "entity": "order_items"}


def test_standart_boyut_ve_ciplak_anahtar(api):
    firma = _get(api, BD + "?dim=firma")
    assert _vals(firma) == pytest.approx({("deger", "Uydurma A"): 980, ("deger", "Uydurma B"): 270})
    ciplak = _get(api, BD + "?dim=proje_kodu")                 # alan: öneki olmadan da çözülür
    assert ciplak["dim"]["dim"] == "alan:proje_kodu"
    tanin = _get(api, BD + "?dim=masraf_merkezi")              # tanınan alan
    assert tanin["dim"]["source"] == "taninan"
    assert _vals(tanin) == pytest.approx({("deger", "MM-2"): 300, ("deger", "MM-1"): 100,
                                          ("deger", "MM-3"): 30, ("bos", "(boş)"): 820})
    tip = _get(api, BD + "?dim=kategori")                      # kategori yok → hepsi (boş), düşmez
    assert _vals(tip) == pytest.approx({("bos", "(boş)"): 1250})


def test_dim2_capraz_toplam_tutarli(api):
    b = _get(api, BD + "?dim=alan:proje_kodu&dim2=firma&measure=harcama")
    for row in b["rows"]:
        assert sum(c["value"] or 0 for c in row["cells"]) == pytest.approx(row["value"] or 0), row["label"]
        assert sum(c["item_count"] for c in row["cells"]) == row["item_count"]
    assert sum(c["value"] for c in b["columns"]) == pytest.approx(b["total"])
    bos = next(r for r in b["rows"] if r["kind"] == "bos")
    assert {c["label"]: c["value"] for c in bos["cells"]} == pytest.approx({"Uydurma A": 530, "Uydurma B": 70})
    # oransal ölçüde de hücre kalem sayıları satırı korur (oran toplanmaz ama kayıt kaybolmaz)
    o = _get(api, BD + "?dim=firma&dim2=alan:proje_kodu&measure=otif")
    for row in o["rows"]:
        assert sum(c["item_count"] for c in row["cells"]) == row["item_count"]
    assert o["basis"]["dim2_empty_items"] == 4


def test_limit_diger_toplami_korur(api):
    b = _get(api, BD + "?dim=alan:proje_kodu&measure=harcama&limit=1")
    assert _vals(b) == pytest.approx({("deger", "PRJ-A"): 400, ("diger", "Diğer"): 250, ("bos", "(boş)"): 600})
    diger = next(r for r in b["rows"] if r["kind"] == "diger")
    assert diger["groups"] == 2
    assert b["basis"]["groups"] == 3 and b["basis"]["shown_groups"] == 1 and b["basis"]["other_groups"] == 2
    assert sum(r["value"] for r in b["rows"]) == pytest.approx(b["total"])
    # oransal ölçü: Diğer satırı kendi kalemlerinden YENİDEN hesaplanır (I2 Hiç + I5 OK → %50)
    o = _get(api, BD + "?dim=alan:proje_kodu&measure=otif&limit=1")
    assert {(r["kind"], r["label"]): r["value"] for r in o["rows"]}[("diger", "Diğer")] == pytest.approx(50)


def test_olculer_ve_dislananlar(api):
    o = _get(api, BD + "?dim=firma&measure=otif")
    assert _vals(o) == pytest.approx({("deger", "Uydurma A"): 80, ("deger", "Uydurma B"): 50})
    assert o["basis"]["measure_excluded"] == {"missing_delivery_status": 1}   # I4 '' paydaya girmez
    t = _get(api, BD + "?dim=firma&measure=teslim_suresi")
    assert _vals(t) == pytest.approx({("deger", "Uydurma B"): 12, ("deger", "Uydurma A"): 10})
    # Tur 47 A: süre dayanağına yedek başlangıç + termin onaydan önce sayaçları eklendi (bu veride hepsi onaylı → 0)
    assert t["basis"]["measure_excluded"] == {"missing_date": 2, "negative": 1, "over_365": 1,
                                              **M.sure_dayanagi(0, 0)}
    assert t["basis"]["measure_n"] == 4
    # yalnız negatif süresi olan grup: değer "veri yok" (None), 0 DEĞİL
    mm = _get(api, BD + "?dim=alan:masraf_merkezi&measure=teslim_suresi")
    mm2 = next(r for r in mm["rows"] if r["label"] == "MM-2")
    assert mm2["value"] is None and mm2["n"] == 0
    s = _get(api, BD + "?dim=firma&measure=siparis_sayisi")
    assert s["total"] == 5 and s["basis"]["rows_sum_to_total"] is False
    k = _get(api, BD + "?dim=tedarikci&measure=kalem_sayisi")
    assert _vals(k)[("bos", "(boş)")] == 1                    # tedarikçisiz I8
    ts = _get(api, BD + "?dim=firma&measure=tedarikci_sayisi")
    assert ts["total"] == 3 and ts["basis"]["measure_excluded"] == {"items_no_supplier": 1}


def test_filtre_uygulanir(api):
    b = _get(api, BD + "?dim=alan:proje_kodu&measure=harcama&year=2025&company_id=1")
    kpi = _get(api, "/api/analytics/kpis" + F)["total_spend"]
    assert kpi == pytest.approx(480)
    assert b["total"] == pytest.approx(kpi)
    assert _vals(b) == pytest.approx({("deger", "PRJ-A"): 400, ("deger", "PRJ-B"): 50, ("bos", "(boş)"): 30})
    assert b["basis"]["item_count"] == 5
    assert b["basis"]["period"] == {"year": 2025, "company_id": 1}
    ay = _get(api, BD + "?dim=ay&year=2025")
    assert {r["label"] for r in ay["rows"]} == {"2025-01", "2025-02", "2025-03", "2025-04"}


@pytest.mark.parametrize("qs", [
    "dim=yok_boyle_alan",
    "dim=x') OR 1=1--",
    "dim=alan:x') OR 1=1--",
    "dim=firma&dim2=x\" OR \"1\"=\"1",
    "dim=po.company_id",
    "dim=alan:teklif_notu",          # teklif varlığındaki alan kalemlere bağlı değil
    "dim=firma&dim2=firma",
    "dim=firma&measure=DROP TABLE users",
])
def test_bilinmeyen_ve_enjeksiyon_400(api, qs):
    r = api.get(BD + "?" + qs)
    assert r.status_code == 400, (qs, r.status_code, r.text)


def test_ice_aktarmadan_gelen_serbest_alan_kirilimda(admin_client, db_path):
    """Uçtan uca: gerçek içe aktarma hattının yazdığı serbest alan kırılımda kullanılabilir."""
    from tests.test_evrensel import BASE_MAP, HEADERS, _post, _rows
    from tests.test_ice_aktarma import _xlsx_bytes
    _post(admin_client, _xlsx_bytes(HEADERS, _rows()), BASE_MAP)
    cap = _get(admin_client, "/api/capabilities")
    dims = [d["dim"] for d in cap["breakdown_dims"] if d["source"] == "serbest"]
    assert dims, cap["fields"]
    kpi = _get(admin_client, "/api/analytics/kpis")["total_spend"]
    for d in dims:
        b = _get(admin_client, BD + f"?dim={d}")
        assert sum(r["value"] or 0 for r in b["rows"]) == pytest.approx(kpi), d


# ── Ortak kural (KAPI 2026-09-25): OTIF paydası + süre sınırı her uçta AYNI ─────────

def test_otif_bos_durum_her_ucta_paydadan_cikar(api):
    # durumu bilinen 7 kalem (I4 '' dışarıda, kalemsiz O6 hiç sayılmaz); OK = I1,I3,I5,I7,I8 → 5/7
    beklenen = 500 / 7
    k = _get(api, "/api/analytics/kpis")
    assert k["otif_pct"] == pytest.approx(beklenen)
    assert k["basis"]["otif_pct"] == {"n": 7, "missing_delivery_status": 1}
    assert _get(api, BD + "?dim=firma&measure=otif")["total"] == pytest.approx(beklenen)
    # tedarikçi Y: I3 OK + I4 boş → %100 (eskiden 1/2 = %50: boş durum "gecikti" sayılıyordu)
    sc = _get(api, "/api/suppliers/2/scorecard")
    assert sc["scores"]["delivery"] == 100
    # Tur 4 M1b: karne basis'i ortak karne dayanağıyla genişledi; bu üç sayı aynen doğrulanır
    assert {k: sc["basis"][k] for k in ("item_count", "delivery_n", "missing_delivery_status")} == {
        "item_count": 2, "delivery_n": 1, "missing_delivery_status": 1}
    det = _get(api, "/api/suppliers/2")
    assert det["company_breakdown"][0]["otif_pct"] == pytest.approx(100)
    assert det["company_breakdown"][0]["missing_delivery_status"] == 1
    pr = _get(api, "/api/analytics/product/3")          # Y: yalnız I4 (durum boş) · Z: I6 Kısmen
    y = next(r for r in pr["supplier_comparison"] if r["supplier_id"] == 2)
    assert y["otif_pct"] is None                        # yalnız boş durumlu kalem → veri yok, 0 DEĞİL
    assert pr["basis"]["missing_delivery_status"] == 1


def test_teslim_suresi_her_ucta_ayni_sinir(api):
    # geçerli süreler: I1 10, I6 12, I7 10, I8 10 → 10,5 · I3 (-5) ve I5 (438) dışlanır
    k = _get(api, "/api/analytics/kpis")
    assert k["avg_lead_time"] == pytest.approx(10.5)
    # Tur 47 A: başlangıçsız (onay da sipariş tarihi de yok) + yedek + termin onaydan önce sayaçları eklendi
    assert k["basis"]["avg_lead_time"] == {"n": 4, "missing_stock_date": 2, "excluded_negative": 1,
                                           "excluded_over_365": 1, "missing_start_date": 0, **M.sure_dayanagi(0, 0)}
    assert _get(api, BD + "?dim=firma&measure=teslim_suresi")["total"] == pytest.approx(10.5)
    kr = _get(api, "/api/analytics/lead-time-karne")
    assert kr["phases"]["order_to_stock"]["count"] == 4
    assert kr["basis"]["order_to_stock"]["excluded_over_365"] == 1
    lt = _get(api, "/api/analytics/lead-time")
    assert lt["basis"]["percentile_n"] == lt["basis"]["histogram_n"] == 4


# ── Tur 5 g1: harcama kayıt sayısında kur yok kalem AYRI (rapor motoru ile aynı kural) ──────────

def test_harcama_n_kur_yok_haric_ayri_sayilir(api, db_path):
    """Kurgu: O7 (firma 1, EUR, kur NULL) → I9 40 · O8 (firma 1, EUR, kur 1,0 = kur yok) → I10 60. Kur yok kalemler
    TL toplamına ve n'e GİRMEZ, satır/toplam `kur_yok`ta ayrı sayılır. Rapor motorunun firma satırları ile birebir."""
    c = sqlite3.connect(db_path)
    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, "
          "exchange_rate, order_type, source) VALUES(?,?,?,?,?,?,?,'PO001','SA')")
    c.execute(po, (7, 'S7', 1, 1, '2025-06-01', 'EUR', None))
    c.execute(po, (8, 'S8', 1, 2, '2025-06-02', 'EUR', 1.0))
    c.execute("INSERT INTO order_items(id, order_id, product_id, amount_excl_tax, delivery_status) "
              "VALUES(9, 7, 1, 40, 'OK'), (10, 8, 2, 60, 'OK')")
    c.commit()
    c.close()
    b = _get(api, BD + "?dim=firma&measure=harcama")
    a = next(r for r in b["rows"] if r["label"] == "Uydurma A")
    bb = next(r for r in b["rows"] if r["label"] == "Uydurma B")
    # A: I1 I2 I3 I7 I8 TL'ye girer (5) · I4 tutarsız · I9 I10 kur yok → n 5, kur_yok 2, kalem 8
    assert a["value"] == pytest.approx(980) and a["n"] == 5 and a["kur_yok"] == 2 and a["item_count"] == 8
    assert bb["n"] == 2 and bb["kur_yok"] == 0
    assert b["basis"]["measure_n"] == 7 and b["basis"]["kur_yok"] == 2
    assert b["basis"]["measure_excluded"]["missing_rate"] == 2
    # kalem sayısı ölçüsünde kur yok kalem sayılır (kur, sayımı etkilemez) — kural yalnız harcamanın n'i
    k = _get(api, BD + "?dim=firma&measure=kalem_sayisi")
    assert next(r for r in k["rows"] if r["label"] == "Uydurma A")["n"] == 8
    # çapraz: hücre ve sütun da aynı kural
    x = _get(api, BD + "?dim=firma&dim2=tedarikci&measure=harcama")
    ax = next(r for r in x["rows"] if r["label"] == "Uydurma A")
    assert sum(cc["n"] for cc in ax["cells"]) == 5 and sum(cc["kur_yok"] for cc in ax["cells"]) == 2
    assert sum(cc["kur_yok"] for cc in x["columns"]) == 2
    # rapor motoru ile aynı sayı (tek kural)
    r = api.get("/api/raporlar/calistir", params={"tanim": json.dumps({"taban": "firma", "olculer": ["harcama"]})})
    assert r.status_code == 200, r.text
    rm = {s["hucreler"]["firma"]: s for s in r.json()["satirlar"]}
    assert rm["Uydurma A"]["n"]["harcama"] == a["n"] and rm["Uydurma A"]["kur_yok"] == a["kur_yok"]
    assert rm["Uydurma B"]["n"]["harcama"] == bb["n"]
