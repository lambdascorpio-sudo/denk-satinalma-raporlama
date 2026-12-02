"""
Kırmızı çizgi 1 — "Pano yalan söylemez", Tur 2 genişletmesi: TÜM analytics uçlarının `basis`
(dayanak) sayıları elle kurulmuş veriyle BİREBİR karşılaştırılır + genel detektör.

Dayanak nerede: dict dönen uçlarda gövdede `basis`; liste dönen uçlarda `X-Basis` başlığı (JSON).

Veri deseni (elle; sayılar aşağıdaki tablodan elle hesaplandı):
  Firmalar: 1 'Firma A', 2 'Firma B', 3 'Firma C' (hiç siparişi yok)
  Tedarikçiler: 1 X, 2 Y, 3 Z · Kategori: 1 'Elektrik'
  Ürünler: p1 Kablo (kategori 1) · p2 Vida, p3 Boya, p4 Somun (KATEGORİSİZ) · p5 Pul (hiç alınmamış)

  Sip. Firma Tarih        Ted Para    Talepçi Ödeme  Onay bilgisi
  O1   1     2025-01-10   1   TRY     Ali     Havale 1 - AHMET / 08.01.2025  (talep 2025-01-05, a2o 3)
  O2   1     2025-02-10   1   USD/NULL kur  -    -      -
  O3   1     NULL (boş)   2   TRY     Veli    -      -
  O4   1     2025-04-10   2   TRY     Ali     Havale "bozuk metin" (parse edilemez)
  O5   2     2026-01-10   1   TRY     -       -      -          (kontrol grubu, filtre dışı)
  O6   1     2025-05-10   3   TRY SD  Veli    Çek    1 - AYSE 12.05.2025 || 2 - MEHMET 01.10.2025 (a2o 2)

  Kalem Sip Ürün Tutar Teslim Fatura Stok        FaturaTarihi BirimFiyat  AlınanMiktar
  I1    O1  p1   100   OK     OK     2025-01-20  2025-01-25   10          10
  I2    O1  p4   NULL  OK     Hiç    2025-01-15  NULL         NULL        NULL
  I3    O2  p2   200   Hiç    OK     NULL        2025-02-12   20          -
  I4    O3  p3   50    ''     NULL   2025-03-01  NULL         5           -
  I5    O4  p1   80    OK     Hiç    2025-04-05  2025-04-20   8   (lead -5, negatif)
  I8    O4  p3   30    OK     OK     2026-05-15  NULL         3   (lead 400, >365)
  I6    O5  p1   500   OK     NULL   2026-01-12  2026-01-11   50
  I7    O6  p3   60    OK     OK     2025-05-20  2025-05-15   6

Filtre F = year=2025 & company_id=1 → siparişler O1,O2,O4,O6 · kalemler I1,I2,I3,I5,I8,I7 (6).
"""
import json
import sqlite3

import pytest

F = "?year=2025&company_id=1"


def _seed(db_path):
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO companies(id, code, name) VALUES(1,'01','Firma A'),(2,'02','Firma B'),(3,'03','Firma C')")
    x("INSERT INTO suppliers(id, name) VALUES(1,'Tedarikci X'),(2,'Tedarikci Y'),(3,'Tedarikci Z')")
    x("INSERT INTO product_categories(id, name) VALUES(1,'Elektrik')")
    x("INSERT INTO products(id, name, category_id) VALUES(1,'Kablo',1),(2,'Vida',NULL),(3,'Boya',NULL),"
      "(4,'Somun',NULL),(5,'Pul',NULL)")

    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, request_date, "
          "currency, exchange_rate, requestor, payment_method, approval_info, approval_to_order_days, "
          "source, order_type) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)")
    x(po, (1, 'P1', 1, 1, '2025-01-10', '2025-01-05', 'TRY', 1.0, 'Ali', 'Havale',
           '1 - AHMET YILMAZ / 08.01.2025 10:00:00', 3, 'SA', 'PO001'))
    x(po, (2, 'P2', 1, 1, '2025-02-10', None, 'USD', None, None, None, None, None, 'SA', 'PO001'))
    x(po, (3, 'P3', 1, 2, None, None, 'TRY', 1.0, 'Veli', None, None, None, 'SA', 'PO001'))
    x(po, (4, 'P4', 1, 2, '2025-04-10', None, 'TRY', 1.0, 'Ali', 'Havale', 'bozuk metin', None, 'SA', 'PO001'))
    x(po, (5, 'P5', 2, 1, '2026-01-10', None, 'TRY', 1.0, None, None, None, None, 'SA', 'PO001'))
    x(po, (6, 'P6', 1, 3, '2025-05-10', None, 'TRY', 1.0, 'Veli', 'Cek',
           '1 - AYSE / 12.05.2025 09:00:00 || 2 - MEHMET / 01.10.2025 09:00:00', 2, 'SD', 'PO001'))

    oi = ("INSERT INTO order_items(id, order_id, product_id, amount_excl_tax, delivery_status, invoice_status, "
          "stock_entry_date, invoice_date, unit_price, quantity, received_qty) VALUES(?,?,?,?,?,?,?,?,?,?,?)")
    x(oi, (1, 1, 1, 100, 'OK', 'OK', '2025-01-20', '2025-01-25', 10, 10, 10))
    x(oi, (2, 1, 4, None, 'OK', 'Hiç', '2025-01-15', None, None, None, None))
    x(oi, (3, 2, 2, 200, 'Hiç', 'OK', None, '2025-02-12', 20, 10, None))
    x(oi, (4, 3, 3, 50, '', None, '2025-03-01', None, 5, 10, None))
    x(oi, (5, 4, 1, 80, 'OK', 'Hiç', '2025-04-05', '2025-04-20', 8, 10, None))
    x(oi, (8, 4, 3, 30, 'OK', 'OK', '2026-05-15', None, 3, 10, None))
    x(oi, (6, 5, 1, 500, 'OK', None, '2026-01-12', '2026-01-11', 50, 10, None))
    x(oi, (7, 6, 3, 60, 'OK', 'OK', '2025-05-20', '2025-05-15', 6, 10, None))
    c.commit()
    c.close()


@pytest.fixture
def api(admin_client, db_path):
    _seed(db_path)
    return admin_client


def _basis(r):
    """Dayanağı nerede taşınıyorsa oradan al: gövde `basis` ya da `X-Basis` başlığı."""
    assert r.status_code == 200, r.text
    body = r.json()
    if isinstance(body, dict) and "basis" in body:
        return body["basis"]
    assert "X-Basis" in r.headers, f"{r.request.url}: basis yok"
    return json.loads(r.headers["X-Basis"])


# ── Genel detektör: yeni uç eklenince basis unutulmasın ─────────────────────

def test_tum_analytics_uclari_basis_tasir(api):
    from app.main import app
    uclar = [rt.path for rt in app.routes
             if getattr(rt, "path", "").startswith("/api/analytics/") and "GET" in getattr(rt, "methods", set())]
    assert len(uclar) >= 22, uclar  # boş listeyle sahte yeşil olmasın
    eksik = []
    for path in uclar:
        url = path.replace("{product_id}", "1").replace("{order_id}", "1")
        r = api.get(url)
        assert r.status_code == 200, f"{url}: {r.status_code}"
        body = r.json()
        if isinstance(body, dict) and "basis" in body:
            continue
        if "X-Basis" in r.headers:
            json.loads(r.headers["X-Basis"])  # geçerli JSON olmalı
            continue
        eksik.append(path)
    assert not eksik, f"basis tasimayan uclar: {eksik}"


def test_liste_uclari_govde_bicimi_liste_kalir(api):
    """Geriye uyumluluk: liste dönen uçlar hâlâ düz liste döner (API istemcileri kırılmaz)."""
    for e in ["companies", "monthly-trend", "pareto", "kraljic", "supplier-scorecard", "supplier-spend",
              "sankey", "supplier-segments", "activity-feed", "firm-discipline", "requestor-activity",
              "stock-delay", "category-spend", "three-way-match/1"]:
        r = api.get(f"/api/analytics/{e}")
        assert isinstance(r.json(), list), e
        assert "X-Basis" in r.headers, e


# ── Harcama + kategori dayanağı ──────────────────────────────────────────────

def _harcama_filtreli(b):
    assert b["item_count"] == 6
    assert b["order_count"] == 4
    assert b["missing_amount"] == 1            # I2
    assert b["non_try_items"] == 1             # I3 (USD)
    assert b["missing_rate"] == 1              # I3 kur NULL → "kur yok", tutara GİRMEZ (Tur 4 M1)
    assert b["spend_total"] == pytest.approx(270)   # 470 − I3 (USD 200, kursuz)


def test_pareto_basis(api):
    b = _basis(api.get("/api/analytics/pareto" + F))
    _harcama_filtreli(b)
    assert b["period"] == {"year": 2025, "company_id": 1}
    assert b["uncategorized_items"] == 4       # I2, I3, I8, I7
    assert b["uncategorized_spend"] == pytest.approx(90)  # I3 USD kursuz: tutara girmez (Tur 4 M1)
    assert b["product_groups"] == 4            # p1, p2, p3, p4
    assert b["returned"] == 4
    assert b["truncated_groups"] == 0
    assert b["null_spend_groups_as_zero"] == 2  # p4 (I2 tutar NULL) + p2 (I3 USD kursuz)
    assert b["cumulative_pct_denominator"] == pytest.approx(270)  # tüm harcama (I3 kursuz hariç)


def test_kraljic_basis(api):
    b = _basis(api.get("/api/analytics/kraljic" + F))
    _harcama_filtreli(b)
    assert b["product_groups"] == 4
    assert b["excluded_nonpositive_spend_groups"] == 2   # p4 + p2 (I3 kursuz → NULL)
    assert b["excluded_nonpositive_spend_items"] == 2    # I2, I3
    assert b["returned"] == 2


def test_sankey_kategorisiz_acikca_soyleniyor(api):
    r = api.get("/api/analytics/sankey" + F)
    b = _basis(r)
    _harcama_filtreli(b)
    assert b["uncategorized_items"] == 4
    assert b["uncategorized_spend"] == pytest.approx(90)  # I3 USD kursuz: tutara girmez (Tur 4 M1)
    assert b["groups"] == 5
    assert b["link_count"] == 4 == len(r.json())   # (A, Diğer, X) grubu: I2 NULL + I3 kursuz → dışarıda
    assert b["spend_in_links"] == pytest.approx(270)  # I3 USD kursuz: tutara girmez (Tur 4 M1)
    assert b["excluded_nonpositive_spend_groups"] == 1


def test_sankey_filtresiz(api):
    b = _basis(api.get("/api/analytics/sankey"))
    assert b["item_count"] == 8
    assert b["uncategorized_items"] == 5       # + I4
    assert b["uncategorized_spend"] == pytest.approx(140)  # I3 USD kursuz: tutara girmez (Tur 4 M1)
    assert b["spend_total"] == pytest.approx(820)  # I3 USD kursuz: tutara girmez (Tur 4 M1)


def test_category_spend_basis(api):
    r = api.get("/api/analytics/category-spend" + F)
    b = _basis(r)
    _harcama_filtreli(b)
    assert b["uncategorized_items"] == 4
    assert b["uncategorized_spend"] == pytest.approx(90)  # I3 USD kursuz: tutara girmez (Tur 4 M1)
    assert b["groups"] == 2 == b["returned"] == len(r.json())
    diger = next(x for x in r.json() if x["category"] == "Diğer")
    assert diger["total_spend"] == pytest.approx(b["uncategorized_spend"])


def test_supplier_spend_basis_ve_kesme(api):
    b = _basis(api.get("/api/analytics/supplier-spend" + F + "&top=2"))
    _harcama_filtreli(b)
    assert b["supplier_groups"] == 3
    assert b["returned"] == 2
    assert b["truncated_groups"] == 1
    assert b["spend_in_list"] == pytest.approx(210)   # X 100 (I3 USD kursuz girmez) + Y 110


def test_supplier_segments_basis(api):
    b = _basis(api.get("/api/analytics/supplier-segments" + F))
    _harcama_filtreli(b)
    assert b["supplier_groups"] == 3
    assert b["returned"] == 3
    assert b["excluded_nonpositive_spend_groups"] == 0


def test_supplier_scorecard_basis(api):
    b = _basis(api.get("/api/analytics/supplier-scorecard" + F))
    _harcama_filtreli(b)
    assert b["supplier_count"] == 3
    assert b["eligible_suppliers"] == 1        # yalnız X'in 2 siparişi var
    assert b["excluded_under_2_orders"] == 2   # Y (O4), Z (O6)
    assert b["returned"] == 1
    assert b["lead_n"] == 3                    # I1, I2, I7
    assert b["lead_missing_date"] == 1         # I3
    assert b["lead_excluded_negative"] == 1    # I5
    assert b["lead_excluded_over_365"] == 1    # I8
    # Tur 4 M1b: varsayılan 50 kalktı. Veri tarihi (firma 1) = 2025-05-10; X'in iki siparişi son 6 ayda,
    # önceki dönemde kalemi yok → trend NULL + neden (eski: now()'a göre "son 6 ay dışında" → 50)
    assert b["null_dimension_counts_eligible"]["trend_score"] == 1
    assert b["reference_date"] == "2025-05-10"
    assert b["truncated_suppliers"] == 0


def test_companies_basis(api):
    r = api.get("/api/analytics/companies")
    b = _basis(r)
    assert b["company_count"] == 3
    assert b["item_count"] == 8
    assert b["order_count"] == 6
    assert b["companies_without_items"] == 1   # Firma C
    assert b["companies_null_spend"] == 1
    assert b["filter_applied"] is False


def test_monthly_trend_basis(api):
    bf = _basis(api.get("/api/analytics/monthly-trend" + F))
    _harcama_filtreli(bf)
    b = _basis(api.get("/api/analytics/monthly-trend"))
    assert b["item_count"] == 7                # I4 (tarih boş) dışarıda
    # T24A: sayaç DÖNEM tarihi boş kalemi sayar (onay ve sipariş tarihi ikisi de yok)
    assert b["excluded_missing_donem_tarihi"] == 1
    assert _basis(api.get("/api/analytics/monthly-trend" + F))["excluded_missing_donem_tarihi"] == 1  # yıl seçiliyken de


def test_kpis_yeni_sayaclar(api):
    b = _basis(api.get("/api/analytics/kpis" + F))
    assert b["total_spend"]["n"] == 5          # tutarı dolu kalem
    assert b["total_spend"]["zero_because_no_data"] is False
    assert b["hhi"]["supplier_groups"] == 3
    bos = _basis(api.get("/api/analytics/kpis?year=1999"))
    assert bos["total_spend"]["zero_because_no_data"] is True
    assert bos["hhi"]["zero_because_no_spend"] is True


# ── Süre / tarih dayanağı ───────────────────────────────────────────────────

def test_lead_time_percentile_ve_histogram_n_ayri(api):
    body = api.get("/api/analytics/lead-time" + F).json()
    b = body["stats"]["basis"]
    assert body["basis"]["percentile_n"] == b["percentile_n"]
    assert b["n_order_to_stock"] == 5          # I1, I2, I5, I8, I7
    # Ortak süre kuralı (KAPI 2026-09-25): median/p90 da histogram gibi negatif (I5) VE 365 üstü (I8)
    # dışlar. Eskiden percentile_n=4 idi (400 günlük I8 median/p90'a giriyordu — tutarsızlık kapandı).
    assert b["percentile_n"] == 3
    assert b["histogram_n"] == 3 == b["percentile_n"]
    assert sum(h["count"] for h in body["histogram"]["order_to_stock"]) == b["histogram_n"]
    assert b["missing_stock_date"] == 1        # I3
    assert b["percentile_n_order_to_invoice"] == 4
    # Tur 47 A (T5): Talep→Sipariş = sipariş tarihi − talep; bu veride sipariş tarihi (order_date) yok → 0 (eskiden onay)
    assert b["percentile_n_req_to_order"] == 0
    assert b["excluded_missing_approval_date"] == 0
    assert _basis(api.get("/api/analytics/lead-time"))["excluded_missing_approval_date"] == 1  # I4


def test_lead_time_karne_basis(api):
    body = api.get("/api/analytics/lead-time-karne" + F).json()
    b = body["basis"]
    assert b["item_count"] == 6
    # üst sınır 730 → 365 (ortak kural): 400 günlük I8 artık dışarıda ve sayılıyor (eskiden n=4)
    assert b["upper_bound_days"] == 365
    assert b["order_to_stock"] == {"n": 3, "missing_date": 1, "excluded_negative": 1, "excluded_over_365": 1}
    assert body["phases"]["order_to_stock"]["count"] == b["order_to_stock"]["n"]
    # Tur 47 A (T5): Talep→Sipariş = sipariş tarihi − talep; veride sipariş tarihi yok → hepsi tarih eksik (eskiden onay)
    assert b["req_to_order"]["n"] == 0
    assert b["req_to_order"]["missing_date"] == 6
    assert b["order_to_invoice"] == {"n": 4, "missing_date": 2, "excluded_negative": 0, "excluded_over_365": 0}


def test_stock_delay_basis(api):
    r = api.get("/api/analytics/stock-delay" + F)
    b = _basis(r)
    assert b["item_count"] == 6
    assert b["excluded_missing_invoice_date"] == 2  # I2, I8
    assert b["excluded_missing_stock_date"] == 1    # I3
    assert b["excluded_not_delayed"] == 2           # I1, I5
    assert b["delayed_total"] == 1 == b["returned"] == len(r.json())  # I7
    b2 = _basis(api.get("/api/analytics/stock-delay?company_id=1"))
    assert b2["item_count"] == 7                    # + I4 (tarih boş ama firma 1)


def test_firm_discipline_basis(api):
    b = _basis(api.get("/api/analytics/firm-discipline" + F))
    assert b["item_count"] == 6
    assert b["order_count"] == 4
    # T24A: dönem tarihi boş kalem hiçbir yıla düşmez → yıl seçiliyken de SAYILIR (eskiden 0: sessiz)
    assert b["excluded_missing_donem_tarihi"] == 1
    assert _basis(api.get("/api/analytics/firm-discipline"))["excluded_missing_donem_tarihi"] == 1


def test_requestor_activity_basis(api):
    b = _basis(api.get("/api/analytics/requestor-activity" + F))
    assert b["item_count"] == 5
    assert b["requestor_count"] == 2
    assert b["excluded_no_requestor_items"] == 1    # I3 (O2)
    assert b["excluded_no_requestor_orders"] == 1
    assert b["avg_lead_days_n"] == 3                # I1, I2, I7
    assert b["avg_lead_days_missing"] == 2          # I5, I8


def test_approval_process_basis(api):
    b = api.get("/api/analytics/approval-process" + F).json()["basis"]
    assert b["orders_in_filter"] == 4
    assert b["excluded_no_approval_info"] == 1      # O2
    assert b["orders_with_approval_info"] == 3
    assert b["excluded_unparseable_approval_info"] == 1   # O4
    assert b["orders_counted"] == 2
    assert b["req_to_first"]["n"] == 1              # O1: 3 gün
    assert b["req_to_first"]["missing_request_date"] == 1  # O6
    assert b["approver_days_excluded_out_of_0_90"] == 1    # MEHMET: 142 gün
    assert b["approvers_without_days"] == 2         # AYSE, MEHMET


# ── Durum alanı / risk dayanağı ─────────────────────────────────────────────

def test_risk_basis(api):
    b = api.get("/api/analytics/risk" + F).json()["basis"]
    ss = b["single_source_products"]
    # Tur 4 M1 tanımı: 12 ay penceresinde ≥2 sipariş + tek tedarikçi + eşik üstü harcama
    assert ss["products_in_window"] == 4            # p1..p4 (I4'ün onay tarihi yok → pencere dışı)
    assert ss["legacy_definition_count"] == 2       # eski tanım: p2, p4 (tek seferlik alımlar)
    assert ss["excluded_under_min_orders"] == 2     # p2, p4
    assert ss["excluded_multi_supplier"] == 2       # p1 (X+Y), p3 (Y+Z)
    assert ss["count"] == 0 and ss["returned"] == 0
    assert ss["reference_date"] == "2025-05-10"     # süzgeçteki en son onay (P6)
    li = b["late_invoice_suppliers"]
    assert li["item_count"] == 2                    # I2, I5
    assert li["delivered_missing_invoice_status"] == 0
    old = b["old_pending_orders"]
    assert old["filter_applied"] is True            # Tur 4 M1: yıl/firma süzgecine uyar
    # Tur 4 M1a denetimi B1: veri tarihi FİRMA süzgecine uyar (M.REF_KURALI) → firma A'nın en son onayı
    # 2025-05-10 (O6); I3 (O2, 2025-02-10) 89 gün < 90 → gecikmiş DEĞİL. Grup görünümünde (O5 2026-01-10) gecikmiş.
    assert old["item_count"] == 0
    assert old["reference_date"] == "2025-05-10"
    assert old["excluded_missing_donem_tarihi"] == 1  # T24A: yıl seçiliyken de sayılır (I4, firma 1; eskiden 0)
    tum = api.get("/api/analytics/risk").json()["basis"]
    assert tum["old_pending_orders"]["excluded_missing_donem_tarihi"] == 1  # I4
    assert tum["old_pending_orders"]["item_count"] == 1 and tum["old_pending_orders"]["reference_date"] == "2026-01-10"
    assert tum["late_invoice_suppliers"]["delivered_missing_invoice_status"] == 1  # I6


def test_risky_suppliers_basis(api):
    b = api.get("/api/analytics/risky-suppliers" + F).json()["basis"]
    assert b["item_count"] == 6
    assert b["early_invoice"]["item_count"] == 1    # I3
    assert b["late_invoice"]["item_count"] == 2     # I2, I5
    assert b["late_invoice"]["missing_amount"] == 1  # I2
    assert b["late_invoice"]["excluded_missing_invoice_status"] == 0
    tum = api.get("/api/analytics/risky-suppliers").json()["basis"]
    assert tum["late_invoice"]["excluded_missing_invoice_status"] == 1  # I6


def test_payments_basis(api):
    b = api.get("/api/analytics/payments" + F).json()["basis"]
    assert b["by_method"]["item_count"] == 6
    assert b["by_method"]["missing_payment_method"] == 1   # I3 (O2)
    up = b["upcoming_payments"]
    # Tur 4 M1b: yaklaşan ödemeler artık yıl/firma süzgecine uyar
    assert up["filter_applied"] is True
    assert up["item_count"] == 2                    # I2, I5
    assert up["excluded_null_invoice_status"] == 0  # I6 firma 2 / 2026 → süzgeç dışı
    assert up["excluded_missing_donem_tarihi"] == 1  # T24A: I4 dönem tarihi boş → hiçbir yıla düşmez, yine de sayılır
    tum = api.get("/api/analytics/payments").json()["basis"]["upcoming_payments"]
    assert tum["excluded_null_invoice_status"] == 1  # I6
    assert tum["excluded_missing_donem_tarihi"] == 1  # I4


def test_activity_feed_basis(api):
    b = _basis(api.get("/api/analytics/activity-feed"))
    assert b["orders_with_date"] == 5
    assert b["excluded_missing_donem_tarihi"] == 1  # O3 (T24A: dönem tarihi boş)
    assert b["returned"] == 5


def test_sd_summary_kalkti(api):
    """T16B: "Satınalma dışı" sipariş ayrımı yok — yalnız SD siparişlerini özetleyen uç kaldırıldı."""
    assert api.get("/api/analytics/sd-summary" + F).status_code == 404


# ── Tekil kayıt uçları ──────────────────────────────────────────────────────

def test_product_basis(api):
    b = api.get("/api/analytics/product/1").json()["basis"]
    assert b["item_count"] == 3                     # I1, I5, I6
    # ortak süre kuralı: negatif süre artık ortalamaya GİRMEZ, dışlanan olarak sayılır
    # (eski anahtar negative_lead_in_avg "ortalamaya girdi" diyordu)
    assert b["lead_excluded_negative"] == 1         # I5
    assert b["lead_excluded_over_365"] == 0
    assert b["abc_found"] is True
    b2 = api.get("/api/analytics/product/2").json()["basis"]
    assert b2["non_try_items"] == 1 and b2["missing_rate"] == 1   # I3
    b5 = api.get("/api/analytics/product/5").json()   # hiç alınmamış ürün
    assert b5["abc_class"] == "C"                   # mevcut davranış: varsayılan C ...
    assert b5["basis"]["abc_default_c"] is True     # ... ve basis bunu açıkça söylüyor
    assert b5["basis"]["item_count"] == 0


def test_three_way_match_basis(api):
    b = _basis(api.get("/api/analytics/three-way-match/1"))
    assert b["order_exists"] is True
    assert b["item_count"] == 2
    assert b["missing_amount_as_zero"] == 1         # I2
    assert b["missing_received_qty_as_zero"] == 1   # I2
    assert b["missing_unit_price_as_zero"] == 1     # I2
    assert b["invoiced_zero_by_status"] == 1        # I2 (Hiç)
    yok = _basis(api.get("/api/analytics/three-way-match/999"))
    assert yok["order_exists"] is False and yok["item_count"] == 0
