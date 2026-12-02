"""
Teklif karşılaştırma — kırmızı çizgi 1 ("Pano yalan söylemez") testleri. Veri elle kurulur.

Gruplar (firma, talep no, ürün):
- G1 (F1, T1, ürün 10, 2025): TL teklifler 100 / 120 / 150 + aynı tedarikçiden 125 (tekrar) + tedarikçisiz +
  sıfır fiyatlı teklif. Sipariş: tedarikçi 2, para birimi 'TRY' (TL ile aynı sayılmalı), 120 × 5.
  → medyan 120, fark %50, kazanan 2, fazla ödenen (120−100)×5 = 100.
- G2 (F1, T2, teklif ürünü 21 = kodu `name` alanında 'U-20'; sipariş ürünü 20 kodu 'U-20'): EUR 50 / 40 +
  USD 45 (kur yok → hariç). Sipariş: tedarikçi 1, EUR, 50 × 10 → ürün koduyla bağlanır, fazla ödenen 100 EUR.
- G3 (F1, T3): tek tedarikçi (iki satır) → rekabet yok; fark % ve fazla ödenen NULL (0 değil).
- G4 (F2, T1, 2026): siparişi yok → bağlantı yok; F1'in T1 siparişine BAĞLANMAMALI.
- G5 (F1, T5): kazanan sipariş tedarikçisi (4) teklif vermemiş görünüyor (farklı kayıt), fiyat 200 tek
  teklifle örtüşür → fiyatla eşleşir, en ucuz → fazla ödenen 0 (hesaplandı).
- G6 (F1, T6): teklif 0,60 ama sipariş birim fiyatı 0,0006 → fiyat birimi farkı, fazla ödenen NULL.
- G7 (F1, T7): 1 / 15 → 15× fark, kazanan 15 → ölçek şüphesi, fazla ödenen NULL.
"""
import sqlite3

import pytest


def _seed(db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1,'01','Firma A'),(2,'02','Firma B')")
    for i in range(1, 6):
        c.execute("INSERT INTO suppliers(id, name) VALUES(?, ?)", (i, f"Tedarikci{i}"))      # Tur 81-B: "Tedarikci 4"/"Tedarikci 5" ad benzer sayılır, rakip olmaz
    c.execute("INSERT INTO products(id, code, name) VALUES(10,'U-10','Vida')")
    c.execute("INSERT INTO products(id, code, name) VALUES(20,'U-20','Somun')")
    c.execute("INSERT INTO products(id, code, name) VALUES(21,NULL,'U-20')")  # içe aktarma tuhaflığı

    def q(company, req, product, sup, price, cur, date, qty=1):
        c.execute("INSERT INTO quotes(company_id, internal_req_no, product_id, supplier_id, price, quantity, "
                  "currency, quote_date) VALUES(?,?,?,?,?,?,?,?)",
                  (company, req, product, sup, price, qty, cur, date))

    def order(oid, company, req, sup, cur, product, unit_price, qty, date="2025-03-01"):
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, "
                  "internal_req_no) VALUES(?,?,?,?,?,?,?)", (oid, f"S{oid}", company, sup, date, cur, req))
        c.execute("INSERT INTO order_items(order_id, product_id, unit_price, quantity, amount_excl_tax) "
                  "VALUES(?,?,?,?,?)", (oid, product, unit_price, qty, unit_price * qty))

    # G1
    q(1, "T1", 10, 1, 100, "TL", "2025-02-01", 5)
    q(1, "T1", 10, 2, 120, "TL", "2025-02-01", 5)
    q(1, "T1", 10, 3, 150, "TL", "2025-02-02", 5)
    q(1, "T1", 10, 2, 125, "TL", "2025-02-03", 5)
    q(1, "T1", 10, None, 90, "TL", "2025-02-03", 5)   # tedarikçisiz
    q(1, "T1", 10, 4, 0, "TL", "2025-02-03", 5)       # sıfır fiyat
    order(1, 1, "T1", 2, "TRY", 10, 120, 5)
    # G2
    q(1, "T2", 21, 1, 50, "EUR", "2025-02-05", 10)
    q(1, "T2", 21, 3, 40, "EUR", "2025-02-05", 10)
    q(1, "T2", 21, 4, 45, "USD", "2025-02-05", 10)
    order(2, 1, "T2", 1, "EUR", 20, 50, 10)
    # G3
    q(1, "T3", 10, 1, 80, "TL", "2025-04-01", 2)
    q(1, "T3", 10, 1, 80, "TL", "2025-04-01", 2)
    order(3, 1, "T3", 1, "TL", 10, 80, 2)
    # G4
    q(2, "T1", 10, 1, 10, "TL", "2026-01-10")
    q(2, "T1", 10, 2, 12, "TL", "2026-01-10")
    # G5
    q(1, "T5", 10, 5, 200, "TL", "2025-05-01")
    q(1, "T5", 10, 3, 220, "TL", "2025-05-01")
    order(5, 1, "T5", 4, "TL", 10, 200, 1)
    # G6
    q(1, "T6", 10, 1, 0.55, "TL", "2025-06-01", 1000)
    q(1, "T6", 10, 2, 0.60, "TL", "2025-06-01", 1000)
    order(6, 1, "T6", 2, "TL", 10, 0.0006, 1000)
    # G7
    q(1, "T7", 10, 1, 1.0, "TL", "2025-07-01")
    q(1, "T7", 10, 2, 15.0, "TL", "2025-07-01")
    order(7, 1, "T7", 2, "TL", 10, 15.0, 1)
    c.commit()
    c.close()


@pytest.fixture
def qc(admin_client, db_path):
    _seed(db_path)
    return admin_client


def _groups(client, **params):
    r = client.get("/api/quotes/comparisons", params={"page_size": 500, **params})
    assert r.status_code == 200, r.text
    body = r.json()
    return {(g["company_id"], g["internal_req_no"]): g for g in body["data"]}, body


def test_fark_yuzdesi_medyan_ve_fazla_odenen(qc):
    g = _groups(qc)[0][(1, "T1")]
    assert g["key"] == "1_T1_10"
    assert (g["min_price"], g["median_price"], g["max_price"]) == (100, 120, 150)
    assert g["spread_pct"] == 50.0
    assert g["supplier_count"] == 3 and g["quote_count"] == 4 and g["competition"] is True
    assert g["excluded_invalid"] == 2
    assert g["link_status"] == "linked"
    assert g["winner"]["supplier_id"] == 2 and g["winner"]["match"] == "supplier"
    assert g["winner"]["quote_price"] == 120 and g["winner"]["ordered_qty"] == 5
    assert g["winner_is_cheapest"] is False
    assert g["overpaid_status"] == "computed" and g["overpaid"] == 100.0


def test_karisik_para_birimi_ve_urun_kodu_baglantisi(qc):
    g = _groups(qc)[0][(1, "T2")]
    assert g["currency"] == "EUR"
    assert g["mixed_currency"] is True and g["excluded_other_currency"] == 1
    assert g["supplier_count"] == 2 and g["max_price"] == 50  # USD 45 karşılaştırmaya girmedi
    assert g["product_code"] == "U-20" and g["product_name"] == "Somun"
    assert g["link_status"] == "linked" and g["winner"]["supplier_id"] == 1
    assert g["overpaid"] == 100.0


def test_tek_teklif_rekabet_yok_sifir_gosterilmez(qc):
    g = _groups(qc)[0][(1, "T3")]
    assert g["competition"] is False and g["supplier_count"] == 1
    assert g["spread_pct"] is None
    assert g["overpaid"] is None and g["overpaid_status"] == "no_competition"


def test_baglanti_yok_ve_firmalar_arasi_karismaz(qc):
    g = _groups(qc)[0][(2, "T1")]
    assert g["link_status"] == "no_order" and g["winner"] is None
    assert g["overpaid"] is None and g["overpaid_status"] == "no_order"
    assert g["spread_pct"] == 20.0


def test_fiyatla_eslesen_kazanan_en_ucuz_ise_fazla_odenen_sifir(qc):
    g = _groups(qc)[0][(1, "T5")]
    assert g["winner"]["match"] == "price" and g["winner"]["supplier_id"] == 5
    assert g["winner"]["order_supplier_id"] == 4
    assert g["winner_is_cheapest"] is True
    assert g["overpaid_status"] == "computed" and g["overpaid"] == 0.0


def test_fiyat_birimi_farki_ve_olcek_suphesi_hesaba_girmez(qc):
    groups = _groups(qc)[0]
    assert groups[(1, "T6")]["overpaid"] is None
    assert groups[(1, "T6")]["overpaid_status"] == "price_basis_mismatch"
    g7 = groups[(1, "T7")]
    assert g7["scale_suspect"] is True
    assert g7["overpaid"] is None and g7["overpaid_status"] == "scale_suspect"


def test_dayanak_sayilari(qc):
    _, body = _groups(qc)
    b = body["basis"]
    assert body["total"] == 7 and b["groups"] == 7
    assert b["quotes_total"] == 19
    assert b["excluded_quotes"] == {"no_req_no": 0, "no_supplier": 1, "no_price": 1,
                                    "no_currency": 0, "other_currency": 1}
    assert b["quotes_used"] == 16
    # Tur 91-B: G2'nin USD teklifi TL karşılığıyla çevrilemedi (EUR siparişin kuru yok) → kuru bulunamayan teklif.
    # Alt kırılımdır: other_currency'deki AYNI teklif; excluded_quotes'a ayrı anahtar girmez (çift sayım yok)
    assert b["kur_yok_teklif"] == 1
    assert b["quotes_used"] + sum(b["excluded_quotes"].values()) == b["quotes_total"]
    assert b["groups_no_competition"] == 1 and b["groups_mixed_currency"] == 1
    assert b["groups_overpaid_computed"] == 3
    assert b["overpaid_not_computed"] == {"no_competition": 1, "no_order": 1,
                                          "price_basis_mismatch": 1, "scale_suspect": 1}


def test_ozet_para_birimi_basina_toplam(qc):
    r = qc.get("/api/quotes/summary")
    assert r.status_code == 200
    s = r.json()
    assert s["total_groups"] == 7 and s["groups_no_competition"] == 1
    assert s["groups_mixed_currency"] == 1 and s["quotes_excluded_other_currency"] == 1
    assert s["overpaid_by_currency"] == {"TL": 100.0, "EUR": 100.0}  # para birimleri TOPLANMAZ
    assert [p["product_code"] for p in s["top_overpaid_products"]["TL"]] == ["U-10"]
    assert s["top_overpaid_products"]["EUR"][0]["overpaid"] == 100.0
    assert "basis" in s


def test_yil_firma_arama_filtresi(qc):
    groups, body = _groups(qc, year=2026)
    assert set(groups) == {(2, "T1")} and body["basis"]["quotes_total"] == 2
    groups, _ = _groups(qc, company_id=2)
    assert set(groups) == {(2, "T1")}
    groups, _ = _groups(qc, search="somun")
    assert set(groups) == {(1, "T2")}
    s = qc.get("/api/quotes/summary", params={"year": 2026}).json()
    assert s["total_groups"] == 1 and s["overpaid_by_currency"] == {}


def test_siralama_ve_sayfalama(qc):
    r = qc.get("/api/quotes/comparisons", params={"sort_by": "spread_pct", "sort_dir": "desc",
                                                  "page_size": 2, "page": 1}).json()
    assert r["total"] == 7 and len(r["data"]) == 2
    assert r["data"][0]["internal_req_no"] == "T7"  # %1400
    last = qc.get("/api/quotes/comparisons", params={"sort_by": "spread_pct", "page_size": 500}).json()
    assert last["data"][-1]["spread_pct"] is None  # rekabetsiz grup en sonda, 0 gibi sıralanmaz


def test_grup_detayi(qc):
    r = qc.get("/api/quotes/comparisons/1_T1_10")
    assert r.status_code == 200
    d = r.json()
    assert d["group"]["overpaid"] == 100.0
    assert len(d["quotes"]) == 6
    used = [x for x in d["quotes"] if x["excluded_reason"] is None]
    assert [x["price"] for x in used] == [100, 120, 125, 150]
    assert used[0]["is_lowest"] is True
    assert {x["price"] for x in d["quotes"] if x["is_winner"]} == {120, 125}
    assert sorted(x["excluded_reason"] for x in d["quotes"] if x["excluded_reason"]) == ["no_price", "no_supplier"]
    d2 = qc.get("/api/quotes/comparisons/1_T2_21").json()
    assert [x["excluded_reason"] for x in d2["quotes"]].count("other_currency") == 1
    assert qc.get("/api/quotes/comparisons/1_YOK_10").status_code == 404
    assert qc.get("/api/quotes/comparisons/bozuk").status_code == 400


def test_oturumsuz_401(client, db_path):
    for url in ("/api/quotes/comparisons", "/api/quotes/summary", "/api/quotes/comparisons/1_T1_10"):
        assert client.get(url).status_code == 401
