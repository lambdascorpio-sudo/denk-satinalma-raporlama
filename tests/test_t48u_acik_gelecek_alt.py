"""Tur 48-U — Açık siparişler › Gelmesi gereken alt sekmeleri: Yaklaşan (N gün, eski kural) · Tümü (termin ≥ veri tarihi,
sınırsız) · Termin yok (açık, termini boş). karar: "açık siparişler ileriye dönük gelmiyor, az geldi".

Kilitler:
  1. Hiçbir açık kalem hiçbir kuyruktan düşmez: açık kalem kümesi = gecikmiş ∪ Tümü ∪ Termin yok (AYRIK, toplam eşit).
  2. Varsayılan alt sekme Yaklaşan — kuyruk sayacı ve liste eski davranışla aynı.
  3. Kalem kimlik kümesi önbelleği alt sekmeyi ANAHTARDA taşır (Yaklaşan kümesi Tümü'ye sızmaz).
  4. Excel dayanak notu alt sekmeyi yazar; kırılım ucu ve sayaçlar alt sekmeleri taşır.
Fikstür t47f (UYDURMA; elle). Veri tarihi 2026-06-30, pencere 14 gün.
  açık: 101 102 103 104 105 106 108 206 211
  gecikmiş (termin < 30.06): 104 105 106 · Yaklaşan (30.06–14.07): 101 102 · Tümü (≥ 30.06): 102 101 103 206 211 ·
  Termin yok: 108
"""
import io
import sqlite3

import pytest
from openpyxl import load_workbook

from app.services.analytics import metrikler as M
from tests.test_t47f_acik_siparis import TOHUM, _get, _liste, _x

LISTE = "/api/acik-siparisler/liste"


@pytest.fixture
def tohum(db_path, admin_client):
    _x(db_path, TOHUM)
    return db_path


def _ids(c, kuyruk, **q):
    d = _liste(c, kuyruk, limit=500, **q)
    assert d["durum"] == "hesaplandi", d
    assert d["toplam"] == len(d["satirlar"])
    return [s["item_id"] for s in d["satirlar"]]


def _acik_kume(db_path):
    c = sqlite3.connect(db_path)
    try:
        return {r[0] for r in c.execute(f"SELECT oi.id FROM order_items oi WHERE {M.ACIK_KALEM}")}
    finally:
        c.close()


def _kapsama(c, db_path):
    gec = _ids(c, "gecikmis")
    tum = _ids(c, "gelecek", alt="tumu")
    yok = _ids(c, "gelecek", alt="termin_yok")
    acik = _acik_kume(db_path)
    # ayrık: hiçbir kalem iki kümede değil (listelerde tekrar da yok)
    assert len(set(gec)) == len(gec) and len(set(tum)) == len(tum) and len(set(yok)) == len(yok)
    assert not (set(gec) & set(tum)) and not (set(gec) & set(yok)) and not (set(tum) & set(yok))
    # tam: birleşim = açık kalem kümesi, toplam eşit
    assert set(gec) | set(tum) | set(yok) == acik
    assert len(gec) + len(tum) + len(yok) == len(acik)
    o = _get(c, "/api/acik-siparisler/")
    assert o["acik"]["acik_kalem"] == len(acik)
    return gec, tum, yok


def test_acik_kume_ayrik_ve_tam(tohum, admin_client):
    gec, tum, yok = _kapsama(admin_client, tohum)
    assert sorted(gec) == [104, 105, 106]
    assert tum == [102, 101, 103, 206, 211]            # varsayılan sıra: en erken termin
    assert yok == [108]


def test_bozuk_ve_uzak_termin_de_dusmez(tohum, admin_client):
    """Geçerli tarih olmayan termin 'Termin yok'ta, çok uzak termin 'Tümü'nde — kapsama yine tam."""
    _x(tohum, """INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status,
                   received_qty, promised_date, unit) VALUES
                 (901, 1, 1, 1, 10, 10, 'Hiç', 0, 'bozuk', 'AD'),
                 (902, 1, 1, 1, 10, 10, 'Hiç', 0, '2027-12-31', 'AD');""")
    gec, tum, yok = _kapsama(admin_client, tohum)
    assert 901 in yok and 902 in tum and tum[-1] == 902


def test_ozet_alt_sayaclari_ve_varsayilan(tohum, admin_client):
    g = _get(admin_client, "/api/acik-siparisler/")["kuyruklar"]["gelecek"]
    assert g["varsayilan_alt"] == "yaklasan"
    assert g["sayi"] == 2 and g["tutar_try"] == 1600.0 and g["tedarikci"] == 2      # eski davranış: Yaklaşan
    a = g["alt"]
    assert a["yaklasan"]["sayi"] == 2 and a["yaklasan"]["tutar_try"] == 1600.0
    assert a["tumu"]["sayi"] == 5                       # 101 102 103 206 211
    assert a["tumu"]["tutar_try"] == 1000 + 600 + 50 + 500 + 100      # 206 kısmen: (10−5)×100
    assert a["termin_yok"]["sayi"] == 1 and a["termin_yok"]["tutar_try"] == 110.0
    # varsayılan liste = Yaklaşan; bilinmeyen alt da Yaklaşan
    for q in ({}, {"alt": "yaklasan"}, {"alt": "fiyat"}):
        d = _liste(admin_client, "gelecek", **q)
        assert d["alt"] == "yaklasan" and d["toplam"] == 2, q


def test_dayanak_alt_sekme_kurali(tohum, admin_client):
    d = _liste(admin_client, "gelecek", alt="tumu")["dayanak"]
    assert d["alt"] == "tumu" and "pencere sınırı yok" in d["kural"] and d["termin_bos"] == 1
    d = _liste(admin_client, "gelecek", alt="termin_yok")["dayanak"]
    assert d["alt"] == "termin_yok" and "termini boş" in d["kural"]
    assert "termin_bos" not in d                         # "termin boş N kalem hariç" bu sekmede yalan olur
    d = _liste(admin_client, "gelecek")["dayanak"]
    assert d["alt"] == "yaklasan" and "14 gün" in d["kural"]


def test_termin_yok_sekmesi_termin_kilidine_takilmaz(tohum, admin_client):
    _x(tohum, "UPDATE order_items SET promised_date = NULL;")
    g = _get(admin_client, "/api/acik-siparisler/")["kuyruklar"]["gelecek"]
    assert g["durum"] == "kilitli" and g["alt"]["tumu"]["durum"] == "kilitli"
    assert g["alt"]["termin_yok"]["durum"] == "hesaplandi" and g["alt"]["termin_yok"]["sayi"] == 9
    assert _liste(admin_client, "gelecek", alt="tumu")["durum"] == "kilitli"
    assert set(_ids(admin_client, "gelecek", alt="termin_yok")) == _acik_kume(tohum)


def test_kimlik_kumesi_alt_sekme_onbellekte_ayrilir(tohum, admin_client):
    from app.database import get_db
    from app.services.analytics import acik_siparis as A
    conn = get_db()
    try:
        sira = ("yaklasan", "tumu", "termin_yok", None, "yaklasan", "tumu")      # önbellekten ikinci tur dahil
        beklenen = {"yaklasan": {101, 102}, None: {101, 102}, "tumu": {101, 102, 103, 206, 211}, "termin_yok": {108}}
        for alt in sira:
            assert A.kuyruk_kalem_kimlikleri(conn, None, None, "gelecek", alt) == beklenen[alt], alt
    finally:
        conn.close()
    # sayfanın değer ucu (kalem kataloğu sütunu) alt sekmenin kümesinden: sipariş no — Tümü S-1 (101 103 206 211) + S-2
    # (102) · Termin yok yalnız S-1 (108) · Yaklaşan S-1 (101) + S-2 (102)
    def degerler(alt):
        r = admin_client.get("/api/acik-siparisler/tablo/degerler",
                             params={"sutun": "order_no", "kuyruk": "gelecek", **({"alt": alt} if alt else {})})
        assert r.status_code == 200, r.text
        return {x["deger"] for x in r.json()["degerler"]}

    assert degerler("termin_yok") == {"S-1"}
    assert degerler("tumu") == degerler(None) == {"S-1", "S-2"}
    r = admin_client.get("/api/acik-siparisler/tablo/sutunlar", params={"kuyruk": "gelecek", "alt": "termin_yok"})
    assert r.status_code == 200, r.text


def test_liste_tf_ve_deger_listesi_alt_sekmede(tohum, admin_client):
    """Kuyruk sütunu tf'si ve değer listesi seçili alt sekmenin kümesinden (Termine (gün) Tümü'de 0..41)."""
    d = _liste(admin_client, "gelecek", alt="tumu", limit=1, deger_sutun="kuyruk_termine")
    vals = sorted(int(x["deger"]) for x in d["degerler"]["degerler"])
    assert vals == [0, 5, 20, 32, 41]                   # 30.06→30.06, 05.07, 20.07, 01.08, 10.08
    d = _liste(admin_client, "gelecek", alt="tumu", tf="kuyruk_termine:ge:15", limit=50)
    assert [s["item_id"] for s in d["satirlar"]] == [103, 206, 211] and d["tablo_ozet"]["toplam_satir"] == 5


def test_excel_dayanak_notu_alt_sekmeyi_yazar(tohum, admin_client):
    for alt, ad in (("tumu", "Tümü"), ("termin_yok", "Termin yok"), (None, "Yaklaşan (14 gün)")):
        q = {"kuyruk": "gelecek", **({"alt": alt} if alt else {})}
        r = admin_client.get("/api/acik-siparisler/excel", params=q)
        assert r.status_code == 200, r.text
        wb = load_workbook(io.BytesIO(r.content))
        dayanak = " | ".join(str(v) for row in wb["Dayanak"].iter_rows(values_only=True) for v in row if v)
        assert f"Alt sekme: {ad}" in dayanak, (alt, dayanak)
        assert "termin hesapları bu tarihe göre" in dayanak
        satir = [ws for ws in wb.worksheets if ws.title != "Dayanak"][0]
        n = sum(1 for row in satir.iter_rows(values_only=True) if row and isinstance(row[0], str) and row[0].startswith("S-"))
        assert n == {"tumu": 5, "termin_yok": 1, None: 2}[alt], (alt, n)


def test_kirilim_alt_sekmeleri_tasir(tohum, admin_client):
    d = _get(admin_client, "/api/acik-siparisler/kirilim", kirilim="tedarikci")
    t = d["toplam"]
    o = _get(admin_client, "/api/acik-siparisler/")
    a = o["kuyruklar"]["gelecek"]["alt"]
    assert t["gelecek_kalem"] == a["yaklasan"]["sayi"] == 2
    assert t["gelecek_tumu_kalem"] == a["tumu"]["sayi"] == 5
    assert t["termin_yok_kalem"] == a["termin_yok"]["sayi"] == 1
    assert t["gecikmis_kalem"] + t["gelecek_tumu_kalem"] + t["termin_yok_kalem"] == o["acik"]["acik_kalem"] == 9
    assert sum(s["gelecek_tumu_kalem"] for s in d["satirlar"]) == 5
    assert sum(s["termin_yok_kalem"] for s in d["satirlar"]) == 1
