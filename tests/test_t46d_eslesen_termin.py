"""Tur 46-D — Mesaj 34 kalanları (arka uç): Siparişler listesinde kalem süzgeci varken "eşleşen / toplam kalem" ve yalnız
eşleşen kalemlerin tutarı (karar 4; kalem_suzgec_sql ile aynı koşul, bant sayısıyla parite) · tablo filtresinin
`termin_gecmis`'i = Süzgeç `soz_teslim~termin_gecmis` = Risk › Gecikmiş açık kalem (tek yardımcı:
metrikler.termin_gecmis_sql)."""
import sqlite3

import pytest

from tests.test_t45c_suzgec import _seed
from tests.test_t46a_benim import _termin_seed


@pytest.fixture
def ad(admin_client, db_path):
    _seed(db_path)
    _termin_seed(db_path)        # kalem 6 (sipariş 2) iptal: ne eşleşen ne toplam kaleme girer
    return admin_client


def _liste(c, **params):
    r = c.get("/api/orders/", params={"page_size": 100, **params})
    assert r.status_code == 200, r.text
    return r.json()


# ── Siparişler "Eşleşen" ─────────────────────────────────────────────────────────────────────────────────────────

def test_kalem_suzgecinde_eslesen_toplam_ve_eslesen_tutar(ad):
    b = _liste(ad, f="talep_no:TL-1")                              # kalem düzeyi: kalem 1 (sip. 1) + kalem 3 (sip. 2)
    assert b["kalem_suzgeci"] is True and "eslesen" in b["basis"]
    s = {r["id"]: r for r in b["data"]}
    assert sorted(s) == [1, 2]
    assert (s[1]["kalem_eslesen"], s[1]["kalem_toplam"]) == (1, 2)   # sipariş 1: 2 kalemden 1'i uyar
    assert s[1]["eslesen_tutar"] == 100 and s[1]["eslesen_tutar_try"] == 100.0
    assert s[1]["total_excl_tax"] == 20100                         # siparişin tamamı ayrıca durur (değişmedi)
    assert (s[2]["kalem_eslesen"], s[2]["kalem_toplam"]) == (1, 1)   # iptal kalem 6 toplama girmez
    assert s[2]["eslesen_tutar"] == 1000 and s[2]["eslesen_tutar_try"] == 30000.0 and s[2]["eslesen_kur_yok"] == 0
    # parite: satırların eşleşen kalem/TL toplamı = Benim verilerim bandının sayısı (/api/filters/count)
    n = ad.get("/api/filters/count", params={"f": "talep_no:TL-1"}).json()
    assert sum(r["kalem_eslesen"] for r in b["data"]) == n["kalem"] == 2
    assert sum(r["eslesen_tutar_try"] for r in b["data"]) == n["tutar_try"] == 30100.0
    # KAPI (46-D denetim): sonuç satırının toplamı da AYNI kümeden — siparişlerin tam tutarı değil eşleşen kalemler
    assert b["tablo_ozet"]["toplam_try"] == 30100.0 and "eşleşen kalemlerden" in b["tablo_ozet"]["kural"]


def test_kalem_suzgeci_yoksa_alanlar_yok(ad):
    for params in ({}, {"f": "evrak_tipi:PO001"}):
        b = _liste(ad, **params)
        assert "kalem_suzgeci" not in b
        assert all("kalem_eslesen" not in r and "eslesen_tutar" not in r for r in b["data"])


def test_eslesen_kur_yok_tutara_girmez_veri_yok(ad, db_path):
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET exchange_rate = NULL WHERE id = 2")
    c.commit()
    c.close()
    s = {r["id"]: r for r in _liste(ad, f="talep_no:TL-1")["data"]}
    assert s[2]["eslesen_tutar_try"] is None and s[2]["eslesen_kur_yok"] == 1   # 0 değil: veri yok
    assert s[2]["eslesen_tutar"] == 1000                                          # sipariş para biriminde tutar var


def test_eslesen_yetki_kumesi_disina_cikmaz(ad):
    # firma süzgeci + kalem süzgeci: liste kümesi daralır, eşleşen alanlar yalnız o satırlarda
    b = _liste(ad, f="talep_no:TL-1", company_id=1)
    assert sorted(r["id"] for r in b["data"]) == [1, 2]
    b = _liste(ad, f="talep_no:TL-1", company_id=2)
    assert b["data"] == [] and b["kalem_suzgeci"] is True


def test_count_tutar_bos_kalem_sayilir(ad, db_path):
    """KAPI eki: tutarı boş kalem tutara girmez ama SAYILIR (`tutar_bos`, 0 değil); iptal kalem sayılmaz."""
    b = ad.get("/api/filters/count", params={"f": "evrak_tipi:PO001"}).json()
    assert b["tutar_bos"] == 0 and b["kalem"] == 4
    c = sqlite3.connect(db_path)
    c.execute("UPDATE order_items SET amount_excl_tax = NULL WHERE id IN (1, 6)")    # 6 iptal: sayılmaz
    c.commit()
    c.close()
    b = ad.get("/api/filters/count", params={"f": "evrak_tipi:PO001"}).json()
    assert b["tutar_bos"] == 1 and b["kalem"] == 4 and b["tutar_try"] == 110000.0


# ── termin_gecmis: tablo filtresi = süzgeç = Risk ────────────────────────────────────────────────────────────────

def test_tablo_filtresi_termin_gecmis_suzgec_ve_risk_ile_ayni(ad):
    r = ad.get("/api/orders/items", params={"tf": "promised_date:termin_gecmis:", "page_size": 100})
    assert r.status_code == 200, r.text
    tablo = {d["item_id"] for d in r.json()["data"]}
    # süzgeç (kalem düzeyi: eşleşen kalemler) — aynı küme
    s = ad.get("/api/orders/items", params={"f": "soz_teslim~termin_gecmis:", "page_size": 100}).json()
    suzgec = {d["item_id"] for d in s["data"]}
    from app.database import get_db
    from app.services.analytics import icgoru as I, metrikler as M
    conn = get_db()
    try:
        ref = M.ref_date_firma(conn, None)
        risk = {dict(k)["id"] for k in conn.execute(
            "SELECT id, line_status, promised_date, delivery_status, stock_entry_date, quantity, received_qty FROM order_items")
            if I.termin_sinifi(dict(k), ref)[0] in I.GECIKMIS_KALEM_SINIF}
    finally:
        conn.close()
    # 1 (Hiç) + 5 (Kısmen) — 2 teslim (OK), 3 termini gelmedi, 4 kapanmış, 6 iptal dışarıda
    assert tablo == suzgec == risk == {1, 5}


def test_tablo_filtresi_termin_gecmis_python_esi_ayni(ad):
    """Python yolu (tf_python: Excel/rapor) SQL ile aynı kalemleri seçer."""
    from app.services import tablo_filtre as TF
    rows = [
        {"promised_date": "2026-01-20", "delivery_status": "Hiç", "line_status": None},       # gecikmiş açık
        {"promised_date": "2026-01-20", "delivery_status": "OK", "line_status": None,         # teslim edildi
         "stock_entry_date": "2026-01-18"},
        {"promised_date": "2026-01-20", "delivery_status": "Hiç", "line_status": "iptal"},    # iptal
        {"promised_date": "2026-01-20", "delivery_status": "Kısmen", "line_status": "kapandi"},  # kapandı
        {"promised_date": "2026-09-01", "delivery_status": "Hiç", "line_status": None},       # termin gelmedi
        {"promised_date": None, "delivery_status": "Hiç", "line_status": None},
        # Tur 80-B (K1=A): durum boş + kısmi gelen açık; durum boş + gelen tam kapalı (SQL eşiyle aynı)
        {"promised_date": "2026-01-20", "delivery_status": "Hiç", "line_status": None, "quantity": 10, "received_qty": 4},
        {"promised_date": "2026-01-20", "delivery_status": "Hiç", "line_status": None, "quantity": 10, "received_qty": 10},
    ]
    # Tur 47 A: açık tanımı stok giriş tarihine bakar (Python eşi bu anahtarı İSTER); teslim edilmiş kalemde dolu.
    # Tur 80-B: Python eşi quantity / received_qty anahtarlarını da İSTER (f20f0e85); üretimde bu yol yalnız SQL'den
    # gelen kalem satırını görür (kalem_ek_anahtarlari termin koşulunda received_qty'yi seçer, quantity hep var).
    # Satırda değer yok = NULL (SQL'de K1=A kuralı uygulanmaz) → anahtar None ile taşınır.
    for r in rows:
        r.setdefault("stock_entry_date", None)
        r.setdefault("quantity", None)
        r.setdefault("received_qty", None)
    kat = {"promised_date": next(s for s in TF.STANDART["kalemler"] if s.anahtar == "promised_date")}
    k = TF.tf_coz(kat, ["promised_date:termin_gecmis:"], "2026-06-01")
    assert [i for i, r in enumerate(rows) if TF.satir_uyar(r, k)] == [0, 6]


def test_termin_gecmis_yalniz_termin_sutununda(ad):
    r = ad.get("/api/orders/items", params={"tf": "donem_tarihi:termin_gecmis:"})
    assert r.status_code == 400
    r = ad.get("/api/orders/", params={"tf": "donem_tarihi:termin_gecmis:"})
    assert r.status_code == 400
    kat = ad.get("/api/tablolar/kalemler/sutunlar").json()
    termin = [s["anahtar"] for s in kat["sutunlar"] if s.get("termin")]
    assert termin == ["promised_date"]
