"""Tur 42 K1 — kayan çeyrek (zamanlama), hazır raporun Raporlarım'a kaydı, söz verilen/gerçekleşen teslim süresi, parçalı
alım. Veriler uydurma."""
import sqlite3
from datetime import datetime

import pytest

from app.services import rapor_paylasim as P
from app.services.analytics import icgoru as I
from app.services.analytics import parcali_alim as PA
from tests.test_t41a_donem_ozeti import Q3, c  # noqa: F401  (fikstür)

TOHUM = """
INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'Firma A');
INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (1, 'Ted Bir', '1001', 'T1'), (2, 'Ted Iki', '1002', 'T2');
INSERT INTO product_categories(id, name, parent_id) VALUES (1, 'Hammadde', NULL);
INSERT INTO products(id, code, name, unit, category_id) VALUES (1, 'P-1', 'Urun Bir', 'AD', 1),
    (2, 'P-2', 'Urun Iki', 'AD', NULL), (3, 'P-3', 'Urun Uc', 'AD', 1), (4, 'P-4', 'Urun Dort', 'AD', 1),
    (5, 'P-5', 'Urun Bes', 'AD', 1);
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency,
    exchange_rate, source) VALUES
    (1, 'S-1', 1, 1, '2025-07-01', '2025-07-01', 'PO001', 'TRY', 1.0, 'SA'),
    (2, 'S-2', 1, 1, '2025-07-05', '2025-07-05', 'PO001', 'TRY', 1.0, 'SA'),
    (3, 'S-3', 1, 2, '2025-08-01', '2025-08-01', 'PO001', 'TRY', 1.0, 'SA'),
    (4, 'S-4', 1, 2, '2025-09-01', '2025-09-01', 'PO001', 'TRY', 1.0, 'SA'),
    (5, 'S-5', 1, 2, '2025-09-20', '2025-09-20', 'PO001', 'TRY', 1.0, 'SA'),
    (11, 'P-11', 1, 1, '2025-07-01', '2025-07-01', 'PO001', 'TRY', 1.0, 'SA'),
    (12, 'P-12', 1, 1, '2025-07-08', '2025-07-08', 'PO001', 'TRY', 1.0, 'SA'),
    (13, 'P-13', 1, 1, '2025-07-15', '2025-07-15', 'PO001', 'TRY', 1.0, 'SA'),
    (14, 'P-14', 1, 1, '2025-07-20', '2025-07-20', 'PO001', 'TRY', 1.0, 'SA'),
    (21, 'P-21', 1, 2, '2025-07-02', '2025-07-02', 'PO001', 'TRY', 1.0, 'SA'),
    (22, 'P-22', 1, 2, '2025-08-02', '2025-08-02', 'PO001', 'TRY', 1.0, 'SA'),
    (23, 'P-23', 1, 2, '2025-07-03', '2025-07-03', 'PO001', 'TRY', 1.0, 'SA'),
    (24, 'P-24', 1, 2, '2025-07-04', '2025-07-04', 'PO001', 'TRY', 1.0, 'SA'),
    (31, 'P-31', 1, 1, '2025-08-10', '2025-08-10', 'PO001', 'TRY', 1.0, 'SA'),
    (32, 'P-32', 1, 1, '2025-08-12', '2025-08-12', 'PO001', 'TRY', 1.0, 'SA');
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status, promised_date,
    stock_entry_date) VALUES
    (1, 1, 1, 'AD', 10.0, 10.0, NULL, '2025-07-11', '2025-07-21'),
    (1, 1, 1, 'AD', 10.0, 10.0, 'iptal', '2025-07-02', '2025-08-30'),
    (2, 1, 1, 'AD', 10.0, 10.0, NULL, '2025-07-15', '2025-07-13'),
    (3, 2, 1, 'AD', 10.0, 10.0, NULL, '2025-08-21', '2025-08-21'),
    (4, 2, 1, 'AD', 10.0, 10.0, NULL, '2025-09-05', NULL),
    (5, 2, 1, 'AD', 10.0, 10.0, NULL, '2025-10-30', NULL),
    (5, 2, 1, 'AD', 10.0, 10.0, NULL, '2025-10-01', '2025-09-10'),
    (11, 3, 5, 'AD', 2.0, 10.0, NULL, NULL, NULL),
    (12, 3, 5, 'AD', 2.0, 10.0, NULL, NULL, NULL),
    (13, 3, 4, 'AD', 2.0, 8.0, NULL, NULL, NULL),
    (13, 3, 6, 'AD', 2.0, 12.0, NULL, NULL, NULL),
    (14, 3, 5, 'AD', 2.0, 10.0, NULL, NULL, NULL),
    (21, 4, 5, 'AD', 2.0, 10.0, NULL, NULL, NULL),
    (22, 4, 5, 'AD', 2.0, 10.0, NULL, NULL, NULL),
    (23, 4, 5, 'AD', 2.0, 10.0, 'iptal', NULL, NULL),
    (24, 4, 5, 'AD', 2.0, 10.0, 'iptal', NULL, NULL),
    (31, 5, 5, 'AD', 2.0, 10.0, NULL, NULL, NULL),
    (32, 5, 2, 'KG', 2.0, 4.0, NULL, NULL, NULL);
"""


@pytest.fixture
def k(admin_client, db_path):
    b = sqlite3.connect(db_path)
    b.executescript(TOHUM)
    b.commit()
    b.close()
    I.onbellek_temizle()
    return admin_client


def _h(k, rid, **p):
    r = k.get(f"/api/raporlar/hazir/{rid}", params=p)
    assert r.status_code == 200, r.text
    return r.json()


def _say(out):
    return {s["anahtar"]: s["deger"] for s in out["sayilar"]}


# ─── 3. Söz verilen ile gerçekleşen teslim süresi ───────────────────────────────────────────────────────────────

def test_teslim_sozu_tedarikci_kirilimi(k):
    b = k.get("/api/analytics/teslim-sozu", params={"year": 2025}).json()
    oz = b["ozet"]
    # kıyaslanan: S-1 (10/20), S-2 (10/8), S-3 (20/20); iptal kalem girmez; S-5'in stok girişi onaydan önce → tutarsız
    assert oz["kalem"] == 3 and oz["soz_ort"] == 13.3 and oz["gercek_ort"] == 16.0 and oz["sapma_ort"] == 2.7
    assert oz["gec_kalem"] == 1 and oz["gec_pct"] == 33.3
    # açık: S-4 (söz 05.09 < veri tarihi 20.09) geçmiş; S-5 (söz 30.10) geçmemiş
    assert oz["acik_gecmis"] == 1 and b["dayanak"]["acik_kalem"] == 2 and b["dayanak"]["reference_date"] == "2025-09-20"
    assert b["dayanak"]["tutarsiz_kalem"] == 1
    t1 = next(s for s in b["satirlar"] if s["id"] == 1)
    assert (t1["kalem"], t1["soz_ort"], t1["gercek_ort"], t1["sapma_ort"], t1["gec_kalem"]) == (2, 10.0, 14.0, 4.0, 1)
    assert t1["kayit_tur"] == "tedarikci" and b["satirlar"][0]["id"] == 1      # en geç önce


def test_teslim_sozu_urun_ve_kategori_kirilimi(k):
    u = k.get("/api/analytics/teslim-sozu", params={"year": 2025, "kirilim": "urun"}).json()
    assert {s["kod"]: s["kalem"] for s in u["satirlar"]} == {"P-1": 2, "P-2": 1}
    kt = k.get("/api/analytics/teslim-sozu", params={"year": 2025, "kirilim": "kategori"}).json()
    assert {s["ad"]: (s["kalem"], s["kayit_tur"]) for s in kt["satirlar"]} == {"Hammadde": (2, None),
                                                                               "Ürün grubu yok": (1, None)}
    assert k.get("/api/analytics/teslim-sozu", params={"kirilim": "x"}).status_code == 400


def test_teslim_sozu_hazir_rapor_ve_parametre(k):
    out = _h(k, "teslim-sozu", year=2025, kirilim="urun")
    s = _say(out)
    assert s["kalem"] == 3 and s["sapma_ort"] == 2.7 and s["acik_gecmis"] == 1
    assert ["Kırılım", "Ürün"] in [list(x) if isinstance(x, (list, tuple)) else [x["ad"], x["deger"]]
                                   for x in out["parametreler"]]
    assert len(out["tablo"]["satirlar"]) == 2
    assert k.get("/api/raporlar/hazir/teslim-sozu", params={"kirilim": "y"}).status_code == 400


def test_teslim_sozu_sutun_yoksa_kilit(admin_client, db_path):
    b = sqlite3.connect(db_path)
    b.executescript("INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'A');"
                    "INSERT INTO purchase_orders(id, order_no, company_id, order_date, approval_date, currency, source) "
                    "VALUES (1, 'S', 1, '2025-01-01', '2025-01-01', 'TRY', 'SA');"
                    "INSERT INTO order_items(order_id, quantity, amount_excl_tax) VALUES (1, 1, 1);")
    b.commit()
    b.close()
    kat = {x["id"]: x for kn in admin_client.get("/api/raporlar/katalog").json()["konular"] for x in kn["raporlar"]}
    assert "Söz verilen teslim tarihi" in (kat["teslim-sozu"]["kilit"] or "")


# ─── 4. Parçalı alım ────────────────────────────────────────────────────────────────────────────────────────────

def test_pencere_en_cok_tek_tanim():
    t = ["2025-07-01", "2025-07-08", "2025-07-15", "2025-07-20"]
    assert PA.pencere_en_cok(t, 7) == (2, "2025-07-15", "2025-07-20")    # 7 gün arayla iki sipariş 7 günlük pencerede DEĞİL
    assert PA.pencere_en_cok(t, 8)[0] == 2
    assert PA.pencere_en_cok(t, 20) == (4, "2025-07-01", "2025-07-20")
    assert PA.pencere_en_cok(["2025-07-01", "2025-07-01"], 1)[0] == 2
    assert (PA.VARSAYILAN_GUN, PA.VARSAYILAN_EN_AZ) == (7, 2)


def test_parcali_alim_varsayilan_tanim(k):
    b = k.get("/api/analytics/parcali-alim", params={"year": 2025}).json()
    # P-1 (S-1 01.07 + S-2 05.07, aynı tedarikçi) de 7 gün içinde 2 sipariş
    assert [(s["product_code"], s["supplier_id"], s["birim"]) for s in b["satirlar"]] == [("P-3", 1, "AD"), ("P-1", 1, "AD")]
    s = b["satirlar"][0]
    # M42: yalnız eşiği karşılayan pencereye düşen siparişler sayılır — P-11 (01.07) ve P-12 (08.07) hiçbir 7 günlük
    # pencerede 2. siparişle buluşmuyor → parçalı DEĞİL; sayılan P-13 + P-14. Dönemdeki tümü ayrı alan (4).
    # sipariş başına miktar: P-13'te iki kalem (4+6) tek sipariş
    assert s["siparis"] == 2 and s["donem_siparis"] == 4 and s["pencere_siparis"] == 2
    assert (s["pencere_bas"], s["pencere_bit"]) == ("2025-07-15", "2025-07-20")
    assert (s["miktar_en_az"], s["miktar_medyan"], s["miktar_en_cok"], s["miktar_toplam"]) == (5, 7.5, 10, 15)
    assert s["harcama_try"] == 30.0
    # P-4: iptal kalemli 03.07/04.07 siparişleri sayılmaz → 02.07 ile 02.08 tek başına; P-5: AD ve KG ayrı grup
    assert b["ozet"]["isaretli_grup"] == 2 and b["ozet"]["isaretli_siparis"] == 4 and b["ozet"]["isaretli_urun"] == 2
    assert b["ozet"]["isaretli_harcama_try"] == 50.0                     # P-3 30 + P-1 20 (pencere dışı P-11/P-12 yok)
    assert "7 günlük pencerede en az 2 sipariş" in b["dayanak"]["kural"]


def test_parcali_alim_esikler_parametre(k):
    b = k.get("/api/analytics/parcali-alim", params={"year": 2025, "gun": 20, "en_az": 4}).json()
    assert [s["product_code"] for s in b["satirlar"]] == ["P-3"] and b["satirlar"][0]["pencere_siparis"] == 4
    assert k.get("/api/analytics/parcali-alim", params={"year": 2025, "en_az": 5, "gun": 20}).json()["satirlar"] == []
    assert k.get("/api/analytics/parcali-alim", params={"en_az": 1}).status_code == 400
    assert k.get("/api/analytics/parcali-alim", params={"gun": 0}).status_code == 400
    tek = k.get("/api/analytics/parcali-alim", params={"year": 2025, "product_id": 4, "gun": 40}).json()
    assert [s["product_code"] for s in tek["satirlar"]] == ["P-4"]          # ürün çekmecesi aynı tanımı çağırır


def test_parcali_alim_hazir_rapor_dayanakta_esik(k):
    out = _h(k, "parcali-alim", year=2025, gun=20, en_az=3)
    assert _say(out)["grup"] == 1 and _say(out)["siparis"] == 4
    par = {(x["ad"] if isinstance(x, dict) else x[0]): (x["deger"] if isinstance(x, dict) else x[1])
           for x in out["parametreler"]}
    assert par["Pencere (gün)"] == "20" and par["Pencerede en az sipariş"] == "3"
    assert "20 günlük pencerede en az 3 sipariş" in par["Tanım"]
    assert k.get("/api/raporlar/hazir/parcali-alim", params={"en_az": "x"}).status_code == 400
    x = k.get("/api/raporlar/hazir/parcali-alim.xlsx", params={"year": 2025, "gun": 20, "en_az": 3})
    assert x.status_code == 200


# ─── 1. Kayan çeyrek ────────────────────────────────────────────────────────────────────────────────────────────

def test_ceyrek_araligi():
    assert P.ceyrek_araligi("bu_ceyrek", datetime(2026, 10, 7)) == ("2026-10-01", "2026-12-31")
    assert P.ceyrek_araligi("gecen_ceyrek", datetime(2026, 10, 7)) == ("2026-07-01", "2026-09-30")
    assert P.ceyrek_araligi("gecen_ceyrek", datetime(2026, 2, 1)) == ("2025-10-01", "2025-12-31")
    assert P.ceyrek_araligi("bu_ceyrek", datetime(2026, 5, 31)) == ("2026-04-01", "2026-06-30")
    assert P.ceyrek_araligi("bu_yil", datetime(2026, 5, 31)) is None
    assert P.KAYAN_DONEMLER["bu_ceyrek"] == "Bu çeyrek" and P.KAYAN_DONEMLER["gecen_ceyrek"] == "Geçen çeyrek"


def _admin_id(c):  # noqa: F811
    return c.get("/api/auth/me").json()["id"]


def _zamanla(c, kaynak, kapsam, kayan):  # noqa: F811
    return c.post("/api/raporlar/zamanlamalar", json={
        **kaynak, "siklik": "gunluk", "saat": "08:00", "kayan_donem": kayan, "bicim": "xlsx",
        "alicilar": [{"tur": "kullanici", "id": _admin_id(c)}], "kapsam": kapsam})


def _kos(z_id, vade):
    from app.database import get_db
    conn = get_db()
    try:
        z = conn.execute("SELECT * FROM rapor_zamanlama WHERE id = ?", (z_id,)).fetchone()
        return P.calistir_zamanlama(conn, z, vade)
    finally:
        conn.close()


def test_kayan_ceyrek_hazir_raporda_her_gonderimde_ilerler(c):  # noqa: F811
    r = _zamanla(c, {"hazir_id": "donem-ozeti"}, {"firma": None, "yil": None, "f": ["evrak_tipi:PO001"], "n": 2},
                 "gecen_ceyrek")
    assert r.status_code == 200, r.text
    assert r.json()["kayan_donem"] == "gecen_ceyrek" and r.json()["donem_metni"] == "Geçen çeyrek"
    s = _kos(r.json()["id"], datetime(2025, 10, 7, 8, 0))            # geçen çeyrek = 2025 Q3
    assert s["gonderilen"] == 1, s
    g = c.get("/api/raporlar/gelen").json()["kayitlar"][0]
    d = c.get(f"/api/raporlar/gelen/{g['id']}").json()
    assert d["kapsam"]["donem"] == "Geçen çeyrek (01.07.2025–30.09.2025)"
    ekran = c.get("/api/raporlar/hazir/donem-ozeti", params={**Q3, "n": 2}).json()
    assert [x["deger"] for x in d["ozet"]["sayilar"]] == [x["deger"] for x in ekran["sayilar"][:len(d["ozet"]["sayilar"])]]
    s2 = _kos(r.json()["id"], datetime(2026, 1, 7, 8, 0))            # bir çeyrek sonra: 2025 Q4 (veri yok)
    assert s2["gonderilen"] + s2["gonderilmeyen_veri_yok"] == 1, s2
    g2 = c.get("/api/raporlar/gelen").json()["kayitlar"][0]
    d2 = c.get(f"/api/raporlar/gelen/{g2['id']}").json()
    assert d2["kapsam"]["donem"] == "Geçen çeyrek (01.10.2025–31.12.2025)"


def test_kayan_ceyrek_dogrulama(c):  # noqa: F811
    taban = {"firma": None, "yil": None, "f": []}
    # saklı aralık + kayan çeyrek çelişir → 400 (sessiz düşme yok)
    assert _zamanla(c, {"hazir_id": "donem-ozeti"}, {**taban, "bas": "2025-07-01", "bit": "2025-09-30"},
                    "bu_ceyrek").status_code == 400
    # aralık almayan hazır rapor kayan çeyrekle zamanlanamaz
    assert _zamanla(c, {"hazir_id": "fiyat-artis"}, taban, "bu_ceyrek").status_code == 400
    assert _zamanla(c, {"hazir_id": "donem-ozeti"}, taban, "bu_ceyrek").status_code == 200


def test_kayan_ceyrek_rapor_olusturucu_kaydinda_donemi_ezer(c):  # noqa: F811
    tanim = {"taban": "firma", "olculer": ["harcama"], "donem": {"bas": "2025-04-01", "bit": "2025-06-30"}}
    rid = c.post("/api/raporlar", json={"name": "Firma harcama", "tanim": tanim}).json()["id"]
    r = _zamanla(c, {"rapor_id": rid}, {"firma": None, "yil": None, "f": []}, "gecen_ceyrek")
    assert r.status_code == 200, r.text
    s = _kos(r.json()["id"], datetime(2025, 10, 7, 8, 0))
    assert s["gonderilen"] == 1, s
    g = c.get("/api/raporlar/gelen").json()["kayitlar"][0]
    d = c.get(f"/api/raporlar/gelen/{g['id']}").json()
    ekran = c.get("/api/raporlar/calistir", params={"tanim": __import__("json").dumps(
        {**tanim, "donem": {"bas": "2025-07-01", "bit": "2025-09-30"}})}).json()
    assert d["kapsam"]["donem"] == "Geçen çeyrek (01.07.2025–30.09.2025)"
    assert d["ozet"]["sayilar"][0]["deger"] == ekran["toplam"]["degerler"]["harcama"]
    kars = {**tanim, "karsilastirma": {"c1": {"bas": "2024-04-01", "bit": "2024-06-30"},
                                       "c2": {"bas": "2025-04-01", "bit": "2025-06-30"}}}
    rid2 = c.post("/api/raporlar", json={"name": "Kars", "tanim": kars}).json()["id"]
    assert _zamanla(c, {"rapor_id": rid2}, {"firma": None, "yil": None, "f": []}, "bu_ceyrek").status_code == 400


# ─── 2. Hazır rapor Raporlarım'a kaydedilir ─────────────────────────────────────────────────────────────────────

def test_hazir_rapor_kaydi_parametreleriyle(c):  # noqa: F811
    r = c.post("/api/raporlar", json={"name": "Q3 özet", "hazir": {
        "id": "donem-ozeti", "bas": "2025-07-01", "bit": "2025-09-30", "f": ["evrak_tipi:PO001"], "n": 2,
        "hizmet": [2]}})
    assert r.status_code == 200, r.text
    x = r.json()
    assert x["taban"] == "hazir" and x["tanim"] is None
    h = x["hazir"]
    assert h["id"] == "donem-ozeti" and h["bas"] == "2025-07-01" and h["bit"] == "2025-09-30"
    assert h["n"] == 2 and h["hizmet"] == [2] and h["f"] == ["evrak_tipi:PO001"] and h["kayan"] is None
    liste = {y["id"]: y for y in c.get("/api/raporlar").json()}
    assert liste[x["id"]]["hazir"] == h
    # kayan çeyrek: açılışta o günün çeyreğine göre aralık
    r2 = c.post("/api/raporlar", json={"name": "Geçen çeyrek kişi", "hazir": {"id": "donem-ozeti-kisi",
                                                                               "kayan": "gecen_ceyrek"}})
    assert r2.status_code == 200, r2.text
    h2 = r2.json()["hazir"]
    beklenen = P.ceyrek_araligi("gecen_ceyrek", datetime.now())
    assert h2["kayan"] == "gecen_ceyrek" and (h2["bas"], h2["bit"]) == beklenen
    # motor tanımı gibi çalıştırılmaz: dürüst 400
    r3 = c.get("/api/raporlar/calistir", params={"rapor_id": x["id"]})
    assert r3.status_code == 400 and "hazır rapor" in r3.json()["detail"].lower()


def test_hazir_rapor_kaydi_dogrulama(c):  # noqa: F811
    def post(h):
        return c.post("/api/raporlar", json={"name": f"x{len(str(h))}", "hazir": h}).status_code
    assert post({"id": "yok-boyle"}) == 404
    assert post({"id": "donem-ozeti", "kayan": "bu_ceyrek", "bas": "2025-07-01", "bit": "2025-09-30"}) == 400
    assert post({"id": "donem-ozeti", "kayan": "bu_yil"}) == 400
    assert post({"id": "donem-ozeti", "n": 0}) == 400
    assert post({"id": "donem-ozeti", "hizmet": [999]}) == 400
    assert post({"id": "donem-ozeti", "bas": "2025-07-01"}) == 400
    assert post({"id": "fiyat-artis", "bas": "2025-07-01", "bit": "2025-09-30"}) == 400   # aralık almayan rapor
    assert c.post("/api/raporlar", json={"name": "iki", "hazir": {"id": "donem-ozeti"},
                                         "tanim": {"taban": "firma", "olculer": ["harcama"]}}).status_code == 400
    # hazır kaydı rapor_id ile zamanlanmaz (zamanlama hazır raporun kendi sayfasından)
    rid = c.post("/api/raporlar", json={"name": "z", "hazir": {"id": "donem-ozeti"}}).json()["id"]
    assert _zamanla(c, {"rapor_id": rid}, {"firma": None, "yil": None, "f": []}, "bu_yil").status_code == 400


def test_zamanlama_rapor_parametreleri_tasinir(k):
    def z(rid, kapsam):
        return k.post("/api/raporlar/zamanlamalar", json={
            "hazir_id": rid, "siklik": "gunluk", "saat": "08:00", "kayan_donem": "sabit", "bicim": "xlsx",
            "alicilar": [{"tur": "kullanici", "id": _admin_id(k)}], "kapsam": {"firma": None, "yil": 2025, "f": [], **kapsam}})
    assert z("teslim-sozu", {"kirilim": "x"}).status_code == 400
    assert z("parcali-alim", {"gun": 0}).status_code == 400
    assert z("parcali-alim", {"en_az": 1}).status_code == 400
    r = z("teslim-sozu", {"kirilim": "urun"})
    assert r.status_code == 200 and r.json()["kapsam"]["kirilim"] == "urun"
    r = z("parcali-alim", {"gun": 20, "en_az": 3})
    assert r.status_code == 200 and (r.json()["kapsam"]["gun"], r.json()["kapsam"]["en_az"]) == (20, 3)
    s = _kos(r.json()["id"], datetime(2025, 10, 7, 8, 0))
    assert s["gonderilen"] == 1, s
    g = k.get("/api/raporlar/gelen").json()["kayitlar"][0]
    d = k.get(f"/api/raporlar/gelen/{g['id']}").json()
    ekran = _h(k, "parcali-alim", year=2025, gun=20, en_az=3)
    assert [x["deger"] for x in d["ozet"]["sayilar"]] == [x["deger"] for x in ekran["sayilar"][:len(d["ozet"]["sayilar"])]]
    assert d["ozet"]["sayilar"][0]["deger"] == 1                   # varsayılan (7/2) olsaydı 2 grup



# ─── Tur 42 M42 — taze-göz denetim bulguları ───────────────────────────────────────────────────────────────────────

def test_pencere_siparisleri_yalniz_esigi_karsilayan():
    t = {1: "2025-07-01", 2: "2025-07-08", 3: "2025-07-15", 4: "2025-07-20", 5: "2025-07-21"}
    assert PA.pencere_siparisleri(t, 7, 2) == {3, 4, 5}
    assert PA.pencere_siparisleri(t, 7, 3) == {3, 4, 5}
    assert PA.pencere_siparisleri(t, 7, 4) == set()
    assert PA.pencere_siparisleri(t, 8, 2) == {1, 2, 3, 4, 5}


ADET_EK = """
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency,
    exchange_rate, source) VALUES (33, 'P-33', 1, 1, '2025-08-11', '2025-08-11', 'PO001', 'TRY', 1.0, 'SA');
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status)
    VALUES (33, 5, 3, 'Adet', 2.0, 6.0, NULL);
"""


def test_parcali_alim_birim_eslemesiyle_tek_grup(k, db_path):
    """M18: ADET = AD eşlenince P-31 (AD) ve P-33 (Adet) aynı grup → 7 günde 2 sipariş, parçalı; eşleme yokken ayrı."""
    from tests.test_iptal_detektor import _yaz
    _yaz(db_path, ADET_EK)
    I.onbellek_temizle()

    def p5():
        b = k.get("/api/analytics/parcali-alim", params={"year": 2025}).json()
        return [(s["birim"], s["siparis"]) for s in b["satirlar"] if s["product_code"] == "P-5"]
    assert p5() == []
    r = k.post("/api/settings/birim-esleme", json={"birim": "ADET", "kanonik": "AD"})
    assert r.status_code == 200, r.text
    assert p5() == [("AD", 2)]


def test_hazir_kayit_baska_firma_403(c):  # noqa: F811
    """M19: hazır rapor kaydında kapsam firması kaydedenin yetkisinde olmalı — başka firma parametreli kayıt 403."""
    from app.main import app
    from fastapi.testclient import TestClient
    from tests.test_firma_yetki_detektor import _giris, _izleyici_ac
    _izleyici_ac(c, "hazir_kayit_iz", [1])
    iz = TestClient(app)
    _giris(iz, "hazir_kayit_iz", "Gecici-1234", "Izleyici-Hazir-2026")
    r = iz.post("/api/raporlar", json={"name": "baska", "hazir": {"id": "donem-ozeti", "firma": 2}})
    assert r.status_code == 403, r.text
    r = iz.post("/api/raporlar", json={"name": "kendi", "hazir": {"id": "donem-ozeti", "firma": 1}})
    assert r.status_code == 200, r.text
    assert [x["name"] for x in iz.get("/api/raporlar").json() if x["mine"]] == ["kendi"]


def test_veri_tarihi_ceyregin_gerisinde_not(k):
    """KAPI 7: dönem (kayan çeyrek) veri tarihinin ilerisindeyse not — boş/eksik tablo sessiz gösterilmez."""
    from app.database import get_db
    from app.services import hazir_raporlar as H
    eksik = _h(k, "parcali-alim", bas="2025-07-01", bit="2025-09-30")
    beklenen = "Veri tarihi 20.09.2025 — bu çeyrekte (01.07.2025–30.09.2025) veri eksik"
    assert eksik["dayanak"]["veri_tarihi_notu"].startswith(beklenen)
    assert eksik["dayanak"]["notlar"][0] == eksik["dayanak"]["veri_tarihi_notu"]
    yok = _h(k, "parcali-alim", bas="2025-10-01", bit="2025-12-31")
    assert yok["dayanak"]["veri_tarihi_notu"].startswith("Veri tarihi 20.09.2025 — bu çeyrekte (01.10.2025–31.12.2025) veri yok")
    assert yok["tablo"]["satirlar"] == []
    assert any(v["anahtar"] == "tablo" and v["neden"] == yok["dayanak"]["veri_tarihi_notu"] for v in yok["dayanak"]["veri_yok"])
    tam = _h(k, "parcali-alim", bas="2025-07-01", bit="2025-09-20")      # veri tarihinde biten aralık: not yok
    assert tam["dayanak"]["veri_tarihi_notu"] is None
    assert _h(k, "parcali-alim", year=2025)["dayanak"]["veri_tarihi_notu"] is None      # aralık yok: not yok
    aralik = _h(k, "parcali-alim", bas="2025-08-01", bit="2025-12-15")["dayanak"]["veri_tarihi_notu"]
    assert aralik.startswith("Veri tarihi 20.09.2025 — bu dönemde")                   # takvim çeyreği değil
    x = k.get("/api/raporlar/hazir/parcali-alim.xlsx", params={"bas": "2025-10-01", "bit": "2025-12-31"})
    assert x.status_code == 200
    import io

    import openpyxl
    hucre = [str(v) for ws in openpyxl.load_workbook(io.BytesIO(x.content)).worksheets
             for row in ws.iter_rows(values_only=True) for v in row if v is not None]
    assert any(h.startswith("Veri tarihi 20.09.2025") for h in hucre)
    conn = get_db()
    try:
        assert H.veri_tarihi_notu(conn, None, None) is None
    finally:
        conn.close()


def test_kayan_ceyrek_zamanlama_veri_tarihi_notu(c):  # noqa: F811
    """KAPI 7: kayan çeyrek zamanlamasında (hazır + kayıtlı rapor) veri olmayan çeyrek gönderisi notu taşır."""
    r = _zamanla(c, {"hazir_id": "donem-ozeti"}, {"firma": None, "yil": None, "f": [], "n": 2}, "gecen_ceyrek")
    assert r.status_code == 200, r.text
    s = _kos(r.json()["id"], datetime(2026, 1, 7, 8, 0))               # geçen çeyrek = 2025 Q4 — veri yok
    assert s["gonderilen"] == 1, s
    g = c.get("/api/raporlar/gelen").json()["kayitlar"][0]
    notlar = c.get(f"/api/raporlar/gelen/{g['id']}").json()["ozet"]["dayanak"]["notlar"]
    assert any("bu çeyrekte (01.10.2025–31.12.2025) veri yok" in n for n in notlar), notlar
    rid = c.post("/api/raporlar", json={"name": "Firma harcama", "tanim": {"taban": "firma", "olculer": ["harcama"]}}).json()["id"]
    r = _zamanla(c, {"rapor_id": rid}, {"firma": None, "yil": None, "f": []}, "gecen_ceyrek")
    assert r.status_code == 200, r.text
    s = _kos(r.json()["id"], datetime(2026, 1, 7, 9, 0))
    assert s["gonderilen"] == 1, s
    g = c.get("/api/raporlar/gelen").json()["kayitlar"][0]
    notlar = c.get(f"/api/raporlar/gelen/{g['id']}").json()["ozet"]["dayanak"]["notlar"]
    assert any("bu çeyrekte (01.10.2025–31.12.2025) veri yok" in n for n in notlar), notlar
