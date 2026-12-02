"""Tur 10 T10B2 — KAPI karar 5: "uç yok" denip veri yok bırakılan KPI kartları MEVCUT tanımlara bağlandı.
Uydurma fixture (gerçek veri YOK):
  - Tedarikçiler "Kimlik tekrarı" = Bulgular 'tedarikci-tekrar' ile aynı sayı (aynı fonksiyon, aynı kapsam).
  - Tedarikçiler "Kazanma oranı" = tedarikçi başına oranın (tedarikçi Teklifler ucu, Mesaj 9 PUAN karar 1) medyanı.
  - Teklifler "Gerçekleşen tasarruf" = Özet ek ucunun `tasarruf` bloğuyla aynı (yıl/firma aynı).
"""
import sqlite3
import statistics

from tests.test_m1_api import _seed


def _ayar(db_path, key, value):
    c = sqlite3.connect(db_path)
    c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES(?, ?)", (key, str(value)))
    c.commit()
    c.close()


def _ted_ozet(c, q=""):
    return c.get(f"/api/suppliers/?page_size=1&ozet=true&{q}").json()["ozet"]


# ── Kimlik tekrarı ─────────────────────────────────────────────────────────────────────────────────

def test_kimlik_tekrari_bulgularla_ayni(admin_client, db_path):
    _seed(db_path)
    c = sqlite3.connect(db_path)
    # 'Ted X' ile aynı normalleştirilmiş ad (şirket türü ekleri atılır) → 2 kayıt, 1 küme
    c.execute("INSERT INTO suppliers(id, name) VALUES(4, 'TED X Ltd. Şti.')")
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, "
              "source) VALUES(11, 'P11', 1, 4, '2025-06-10', 'TRY', 1.0, 'SA')")
    c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax) VALUES(11, 5, 1, 10, 10)")
    c.commit()
    c.close()
    o = _ted_ozet(admin_client, "company_id=1")
    assert o["kimlik_tekrari"] == {"kayit": 2, "kume": 1, "tedarikci": 4}
    b = admin_client.get("/api/bulgular/", params={"company_id": 1}).json()["items"]
    t = next(x for x in b if x["kural"] == "tedarikci-tekrar")
    assert t["sayi"] == o["kimlik_tekrari"]["kayit"]               # aynı tanım, aynı kapsam
    assert "kimlik" in o["basis"]["kimlik_tekrari"] or "ad" in o["basis"]["kimlik_tekrari"]
    # firma B kapsamında tekrar yok → gerçek sıfır (hesaplandı)
    assert _ted_ozet(admin_client, "company_id=2")["kimlik_tekrari"]["kayit"] == 0


def test_kimlik_tekrari_veri_yokken_null(admin_client, db_path):
    _seed(db_path)
    assert _ted_ozet(admin_client, "year=1990")["kimlik_tekrari"] is None   # tedarikçi yok → 0 değil


# ── Kazanma oranı (liste geneli medyan) ──────────────────────────────────────────────────────────────

def test_kazanma_orani_medyani_tedarikci_oranlarindan(admin_client, db_path):
    from tests.test_teklif import _seed as teklif_seed
    teklif_seed(db_path)
    _ayar(db_path, "analiz_kazanim_min_talep", 1)
    o = _ted_ozet(admin_client)["kazanma_orani"]
    ids = [r["id"] for r in admin_client.get("/api/suppliers/?page_size=500").json()["data"]]
    oranlar = []
    for sid in ids:
        k = admin_client.get(f"/api/suppliers/{sid}/teklifler").json()["ozet"]["kazanim"]
        if k["payda"] >= 1 and k["oran_pct"] is not None:
            oranlar.append(k["oran_pct"])
    assert oranlar, "fixture en az bir sonucu belli tedarikçi içermeli"
    assert o["tedarikci"] == len(oranlar)
    assert o["medyan_pct"] == round(statistics.median(oranlar), 2)
    assert o["min_payda"] == 1
    assert "Kazandı ÷ (Kazandı + Elendi + Bölündü)" in admin_client.get(
        "/api/suppliers/?page_size=1&ozet=true").json()["ozet"]["basis"]["kazanma_orani"]


def test_kazanma_orani_esik_gecilmezse_null(admin_client, db_path):
    from tests.test_teklif import _seed as teklif_seed
    teklif_seed(db_path)
    _ayar(db_path, "analiz_kazanim_min_talep", 999)
    o = _ted_ozet(admin_client)["kazanma_orani"]
    assert (o["medyan_pct"], o["tedarikci"]) == (None, 0)          # 0 % değil — hesaplanamadı


# ── Gerçekleşen tasarruf ─────────────────────────────────────────────────────────────────────────────

def test_gerceklesen_tasarruf_ozet_ek_ile_ayni(admin_client, db_path):
    from tests.test_teklif import _seed as teklif_seed
    teklif_seed(db_path)
    for q in ({}, {"year": 2025}, {"company_id": 1}):
        s = admin_client.get("/api/quotes/summary", params={**q, "tasarruf": "true"}).json()["gerceklesen_tasarruf"]
        e = admin_client.get("/api/analiz/ozet-ek", params=q).json()["tasarruf"]
        assert s == e
    assert "gerceklesen_tasarruf" not in admin_client.get("/api/quotes/summary").json()   # istenmezse hesaplanmaz


def test_gerceklesen_tasarruf_veri_yokken_neden(admin_client, db_path):
    from tests.test_teklif import _seed as teklif_seed
    teklif_seed(db_path)
    s = admin_client.get("/api/quotes/summary", params={"year": 1990, "tasarruf": "true"}).json()["gerceklesen_tasarruf"]
    assert s["durum"] in ("veri_yok", "kapsam_disi") and s["neden"]
    assert s["try"] is None and s["doviz"] == []
