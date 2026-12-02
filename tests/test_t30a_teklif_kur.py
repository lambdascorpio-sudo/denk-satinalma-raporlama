"""Tur 30-A — teklife kur alanı + ters/şüpheli kurlu döviz satırı toplama girmez (karar 2026-10-02, "2/3 olur").
Tüm veri UYDURMA (dosya ölçümü iç kayıt).

Göç       eski şemalı quotes'a exchange_rate eklenir (sona), mevcut satırlar birebir (NULL), ikinci koşu bir şey yapmaz.
Kural     metrikler.kur_durumu (gecerli | yok | supheli) tek yardımcı; toplam kuralı kur_gecerli (kur > 1,0) ↔ SQL birebir.
Toplam    döviz kuru ≤1,0 olan kalem toplama GİRMEZ, 'kur yok' dayanağında sayılır, hariç tutar kur_yok_tutar'da.
İçe akt.  "Kur"/"Döviz Kuru"/"Exchange Rate"/"Rate" → teklif exchange_rate; değer yazılır; birleştirmede eşlenmemiş kur
          korunur; sihirbaz alan listesi alanı gösterir (kaynak=dosya).
Sağlama   teklif türünde (fiyat sütunu) kur bloğu: kur yok · ≤1 şüpheli (toplama girmez) · medyandan 5 kat sapma (uyarı).
"""
import json
import sqlite3

import pytest

from app.services.analytics import metrikler as M
from app.services.importer import DATA_TYPES, suggest_mapping
from tests.test_ice_aktarma import _xlsx_bytes

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


# ─── Göç ───────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_goc_eski_semaya_teklif_kuru_ekler_veri_birebir_idempotent(db_path):
    import app.database as D
    D.init_db()
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1, '01', 'Uyd Firma')")
    c.execute("INSERT INTO quotes(internal_req_no, internal_req_key, company_id, price, currency) "
              "VALUES('T1', 'T1', 1, 10.5, 'USD')")
    c.execute("INSERT INTO quotes(internal_req_no, internal_req_key, company_id, price, currency) "
              "VALUES('T2', 'T2', 1, 7, 'TL')")
    c.execute("ALTER TABLE quotes DROP COLUMN exchange_rate")              # eski şema (T30A öncesi)
    c.commit()
    once = c.execute("SELECT * FROM quotes ORDER BY id").fetchall()
    c.close()
    D.init_db()
    D.init_db()                                                            # ikinci koşu: değişiklik yok
    c = sqlite3.connect(db_path)
    cols = [r[1] for r in c.execute("PRAGMA table_info(quotes)")]
    sonra = c.execute("SELECT * FROM quotes ORDER BY id").fetchall()
    c.close()
    assert cols.count("exchange_rate") == 1 and cols[-1] == "exchange_rate"
    assert [r[:-1] for r in sonra] == once and all(r[-1] is None for r in sonra)


def test_goc_fonksiyonu_idempotent_bellekte():
    from app.database import goc_t30a_teklif_kur
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE quotes(id INTEGER PRIMARY KEY, price REAL, currency TEXT)")
    c.execute("INSERT INTO quotes(price, currency) VALUES(1, 'EUR')")
    assert goc_t30a_teklif_kur(c) is True
    assert goc_t30a_teklif_kur(c) is False
    assert c.execute("SELECT id, price, currency, exchange_rate FROM quotes").fetchall() == [(1, 1.0, "EUR", None)]


# ─── Kural: tek yardımcı ───────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("pb,kur,medyan,beklenen", [
    ("TL", 1.0, None, "gecerli"), ("TRY", None, None, "gecerli"), ("TL", 0.0216, None, "gecerli"),
    (None, 5.0, None, "gecerli"),
    ("USD", None, None, "yok"), ("USD", 0.0, None, "yok"), ("USD", -2.0, None, "yok"), ("USD", 1.0, None, "yok"),
    ("USD", 0.87, None, "supheli"), ("EUR", 0.5, 50.0, "supheli"), ("XYZ", 0.3, None, "supheli"),
    ("USD", 40.0, None, "gecerli"), ("USD", 40.0, 45.0, "gecerli"), ("EUR", 1.14, None, "gecerli"),
    ("EUR", 1.14, 52.8, "supheli"), ("USD", 400.0, 45.0, "supheli"), ("$", 9.1, 45.0, "gecerli"),
])
def test_kur_durumu(pb, kur, medyan, beklenen):
    assert M.kur_durumu(pb, kur, medyan) == beklenen


def test_kur_gecerli_python_sql_birebir():
    degerler = [None, -1.0, 0.0, 0.5, 0.87, 0.9999, 1.0, 1.0001, 1.14, 40.0]
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE po(id INTEGER PRIMARY KEY, currency TEXT, exchange_rate REAL)")
    c.executemany("INSERT INTO po(currency, exchange_rate) VALUES('USD', ?)", [(v,) for v in degerler])
    sql = [bool(r[0]) for r in c.execute(f"SELECT {M.kur_gecerli_sql('po', None)} FROM po ORDER BY id")]
    assert sql == [M.kur_gecerli(v) for v in degerler]
    assert sql == [False] * 7 + [True] * 3


def test_ters_kur_matrisi_spend_ve_kur_yok():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE po(id INTEGER PRIMARY KEY, currency TEXT, exchange_rate REAL)")
    c.execute("CREATE TABLE oi(id INTEGER PRIMARY KEY, order_id INT, currency TEXT, exchange_rate REAL, "
              "amount_excl_tax REAL, line_status TEXT)")
    satir = [("USD", 0.87), ("EUR", 0.5), ("USD", 40.0), ("TL", 0.5), ("EUR", 1.14)]
    for i, (pb, kur) in enumerate(satir, 1):
        c.execute("INSERT INTO po VALUES(?,?,?)", (i, pb, kur))
        c.execute("INSERT INTO oi VALUES(?,?,?,?,?,NULL)", (i, i, pb, kur, 10.0))
    got = [tuple(r) for r in c.execute(
        f"SELECT {M.spend_sql('oi.amount_excl_tax')}, {M.rate_missing_sql()} FROM oi JOIN po ON po.id=oi.order_id "
        "ORDER BY oi.id")]
    assert got == [(None, 1), (None, 1), (400.0, 0), (10.0, 0), (pytest.approx(11.4), 0)]


# ─── Toplam: Özet dayanağı (her ekran aynı yardımcıdan) ──────────────────────────────────────────────────────────────

def _siparis(c, i, cur, kur, tutarlar):
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, "
              "exchange_rate, source, order_key) VALUES(?,?,1,1,'2025-01-10',?,?,'SA',?)", (i, f"P{i}", cur, kur, f"P{i}"))
    for t in tutarlar:
        c.execute("INSERT INTO order_items(order_id, amount_excl_tax, currency, exchange_rate) VALUES(?,?,?,?)",
                  (i, t, cur, kur))


def test_ozet_ters_kurlu_kalem_toplama_girmez_kur_yok_dayanaginda(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1,'A','A')")
    c.execute("INSERT INTO suppliers(id, name) VALUES(1,'X')")
    _siparis(c, 1, "TL", 1.0, [100.0])
    _siparis(c, 2, "USD", 40.0, [10.0])                     # geçerli
    _siparis(c, 3, "USD", 0.87, [144.0])                    # ters kur → toplama GİRMEZ
    _siparis(c, 4, "EUR", 0.9, [38.0])                      # ters kur → toplama GİRMEZ
    _siparis(c, 5, "USD", 1.0, [2061.22])                   # kur 1,0 → kur yok (27-A)
    c.commit(); c.close()
    k = admin_client.get("/api/analytics/kpis").json()
    assert k["total_spend"] == pytest.approx(100 + 400)
    sp = k["basis"]["total_spend"]
    assert sp["missing_rate"] == 3
    assert sp["kur_yok_tutar"] == [{"para_birimi": "EUR", "tutar": 38.0, "kalem": 1},
                                   {"para_birimi": "USD", "tutar": 2205.22, "kalem": 2}]


# ─── İçe aktarma ─────────────────────────────────────────────────────────────────────────────────────────────────────

def test_teklif_kur_alani_tanimli_ve_sihirbazda_dosya_grubunda():
    f = DATA_TYPES["quotes"]["fields"]["exchange_rate"]
    assert f["label"] == "Kur" and f["required"] is False and f["kaynak"] == "dosya"


@pytest.mark.parametrize("baslik", ["Kur", "Döviz Kuru", "Exchange Rate", "Rate", "Kurlar"])
def test_teklif_kur_basligi_onerilir(baslik):
    m = suggest_mapping(["Dahili Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Fiyat", "Para Birimi", baslik], "quotes")
    assert m.get("exchange_rate") == 5


@pytest.mark.parametrize("baslik", ["Tax Rate", "Discount Rate", "İskonto Oranı"])
def test_genel_rate_basligi_kura_onerilmez(baslik):
    m = suggest_mapping(["Fiyat", baslik], "quotes")
    assert m.get("exchange_rate") is None


H = ["Dahili Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Fiyat", "Para Birimi", "Kur", "Miktar"]
MP = {"internal_req_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "price": 4, "currency": 5,
      "exchange_rate": 6, "quantity": 7}
SATIR = [["T1", "01", "Uyd Ted A", "Uyd Kalem 1", 100, "TL", 1, 2],
         ["T1", "01", "Uyd Ted B", "Uyd Kalem 1", 3, "USD", 40.5, 2],
         ["T2", "01", "Uyd Ted A", "Uyd Kalem 2", 5, "EUR", 0.87, 1],
         ["T3", "01", "Uyd Ted B", "Uyd Kalem 3", 7, "EUR", None, 1]]


def _post(client, headers, rows, mapping, mode="merge"):
    data = {"data_type": "quotes", "mapping_json": json.dumps(mapping), "mode": mode,
            "replace_onay": str(mode == "replace").lower(), "match_key": "order_no", "dry_run": "false"}
    r = client.post("/api/import/apply", files={"file": ("veri.xlsx", _xlsx_bytes(headers, rows), XLSX)}, data=data)
    assert r.status_code == 200, r.text
    return r.json()


def _kurlar(db_path):
    c = sqlite3.connect(db_path)
    try:
        return c.execute("SELECT internal_req_no, currency, exchange_rate FROM quotes ORDER BY internal_req_no, "
                         "currency").fetchall()
    finally:
        c.close()


def test_teklif_kuru_yazilir(admin_client, db_path):
    _post(admin_client, H, SATIR, MP)
    assert _kurlar(db_path) == [("T1", "TL", 1.0), ("T1", "USD", 40.5), ("T2", "EUR", 0.87), ("T3", "EUR", None)]
    c = sqlite3.connect(db_path)
    try:
        assert c.execute("SELECT COUNT(*) FROM quotes WHERE extra LIKE '%kur%'").fetchone()[0] == 0   # serbest alana düşmez
    finally:
        c.close()


def test_teklif_birlestirmede_eslenmemis_kur_korunur(admin_client, db_path):
    _post(admin_client, H, SATIR, MP)
    mp2 = {k: v for k, v in MP.items() if k != "exchange_rate"}
    _post(admin_client, H[:6] + ["Miktar"], [r[:6] + [r[7] + 1] for r in SATIR], dict(mp2, quantity=6))
    assert _kurlar(db_path) == [("T1", "TL", 1.0), ("T1", "USD", 40.5), ("T2", "EUR", 0.87), ("T3", "EUR", None)]


def test_teklif_birlestirmede_eslenmis_kur_guncellenir(admin_client, db_path):
    _post(admin_client, H, SATIR, MP)
    yeni = [r[:6] + [50.0 if r[5] == "EUR" else r[6]] + r[7:] for r in SATIR]
    _post(admin_client, H, yeni, MP)
    assert _kurlar(db_path) == [("T1", "TL", 1.0), ("T1", "USD", 40.5), ("T2", "EUR", 50.0), ("T3", "EUR", 50.0)]


# ─── Sağlama: teklif türü ────────────────────────────────────────────────────────────────────────────────────────────

def _kur_blogu(satirlar, mapping):
    from app.routers import import_ as I
    return I._kur_saglamasi(I._kolonlar(satirlar, 3), set(), mapping)


def test_teklif_kur_saglamasi_fiyat_sutunuyla():
    satirlar = [["TL", 1, 100], ["TL", 1, 50],
                ["USD", 40, 10], ["USD", 41, 10], ["USD", 42, 10],
                ["USD", None, 5],                                   # kur yok
                ["USD", 0.87, 3],                                   # ≤1 → şüpheli, toplama girmez
                ["EUR", 50, 2], ["EUR", 52, 2], ["EUR", 1.14, 4]]   # medyanın 1/5'inden küçük → uyarı, toplama girer
    k = _kur_blogu(satirlar, {"currency": 0, "exchange_rate": 1, "price": 2})
    assert k["durum"] == "hesaplandi" and k["tutar_alani"] == "price"
    pb = {p["para_birimi"]: p for p in k["para_birimleri"]}
    assert pb["USD"]["tl_karsiligi"] == pytest.approx(400 + 410 + 420)
    assert pb["USD"]["cevrilemeyen_tutar"] == pytest.approx(5 + 3)
    assert pb["EUR"]["tl_karsiligi"] == pytest.approx(100 + 104 + 4.56)
    u = {x["tur"]: x for x in k["uyarilar"]}
    assert "tl_kur_bir_degil" not in u                              # TL'de kur=1 normal
    assert u["doviz_kur_yok"]["satir"] == 1
    assert u["doviz_kur_supheli"]["satir"] == 1 and u["doviz_kur_supheli"]["ornekler"][0]["kur"] == 0.87
    assert "GİRMEZ" in u["doviz_kur_supheli"]["metin"]
    assert u["ters_kur"]["satir"] == 1 and u["ters_kur"]["ornekler"][0]["kur"] == 1.14
    assert k["cevrilemeyen"] == [{"para_birimi": "USD", "tutar": 8.0}]


def test_teklif_kur_saglamasi_temiz_dosya_sessiz():
    k = _kur_blogu([["TL", 1, 100], ["USD", 40, 10], ["EUR", 50, 3]], {"currency": 0, "exchange_rate": 1, "price": 2})
    assert k["durum"] == "hesaplandi" and k["uyarilar"] == []
