"""Tur 77 P1b: tesis süzgeci, kırılım, liste ucu ve görünürlük kapısı. Veri uydurmadır ("Örnek Tesis").

Fixture: iki firmada aynı `01` kodu iki ayrı tesis; tek tesisli, karışık, atanmamış ve kalemsiz sipariş.

| sipariş | firma | kalemler (tutar @ tesis)  | başlık    |
| 1       | A     | 100@A01, 50@A01           | tek       |
| 2       | A     | 200@A01, 300@A02          | karisik   |
| 3       | A     | 400@A02, 500@boş          | karisik   |
| 4       | B     | 1000@B01                  | tek       |
| 5       | B     | 2000@boş                  | atanmamış |
| 6       | A     | kalemsiz                  | atanmamış |
"""
import json
import os
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.auth import TESIS_YETKISIZ
from app.filters import AlanSuzgeci, po_filter
from app.services import tesis as T
from tests.test_firma_yetki_detektor import A, B, _giris, _gizli_ekranlari_ac, _izleyici_ac
from tests.test_tesis_yetki_cekirdek import _kisitli

A01, A02, B01, B_KALEMSIZ = 10, 11, 20, 21
TOPLAM = 4550


def _seed(db_path, bayrak="acik"):
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO companies(id, code, name) VALUES ({A}, 'A01', 'Örnek Firma A'), ({B}, 'B02', 'Örnek Firma B');
        INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (1, 'Uyd Ted', '1111', 'UT');
        INSERT INTO products(id, code, name, unit) VALUES (1, 'U1', 'Uyd Urun', 'AD');
        INSERT INTO tesisler(id, company_id, tesis_kodu, tesis_anahtari, aciklama) VALUES
            ({A01}, {A}, '01', '01', 'Örnek Tesis'), ({A02}, {A}, '02', '02', NULL),
            ({B01}, {B}, '01', '01', NULL), ({B_KALEMSIZ}, {B}, '09', '09', NULL);
    """)
    for sid, firma in ((1, A), (2, A), (3, A), (4, B), (5, B), (6, A)):
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_type, currency, "
                  "exchange_rate, source) VALUES(?, ?, ?, 1, '2025-03-01', 'PO001', 'TRY', 1.0, 'SA')",
                  (sid, f"UYD-{sid}", firma))
    for sid, tutar, tesis in ((1, 100, A01), (1, 50, A01), (2, 200, A01), (2, 300, A02), (3, 400, A02), (3, 500, None),
                              (4, 1000, B01), (5, 2000, None)):
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, "
                  "amount_incl_tax, tesis_id) VALUES(?, 1, 1, 'AD', ?, ?, ?, ?)", (sid, tutar, tutar, tutar, tesis))
    for rid, firma in ((1, A), (2, A), (3, A), (4, B)):
        c.execute("INSERT INTO requisitions(id, req_no, company_id, request_date) VALUES(?, ?, ?, '2025-02-01')",
                  (rid, f"UYD-T{rid}", firma))
    for rid, tesis in ((1, A01), (1, A01), (2, A01), (2, A02), (3, None), (3, None), (4, B01)):
        c.execute("INSERT INTO requisition_items(requisition_id, tesis_id) VALUES(?, ?)", (rid, tesis))
    for firma, tesis in ((A, A01), (A, A02), (A, None), (B, B01)):
        c.execute("INSERT INTO quotes(rfq_no, supplier_id, company_id, product_id, price, quantity, currency, quote_date, "
                  "tesis_id) VALUES('UYD-RFQ', 1, ?, 1, 10, 1, 'TRY', '2025-02-01', ?)", (firma, tesis))
    c.execute("INSERT INTO ledger_balances(supplier_id, company_id, cari_code, debt, credit, balance, currency, debt_tl, "
              "credit_tl, balance_tl, period) VALUES(1, ?, 'UYD-CARI', 1, 0, 1, 'TRY', 1, 0, 1, 'latest')", (A,))
    T.basliklari_turet(c, [1, 2, 3, 4, 5, 6])
    T.basliklari_turet(c, [1, 2, 3, 4], "talep")
    c.execute("UPDATE settings SET value = ? WHERE key = 'tesis_boyutu'", (bayrak,))
    c.commit()
    c.close()


@pytest.fixture
def api(admin_client, db_path):
    _seed(db_path)
    return admin_client


def _kpis(c, f=None):
    r = c.get("/api/analytics/kpis", params={"f": f} if f is not None else {})
    assert r.status_code == 200, r.text
    return r.json()


def _bd(c, **q):
    r = c.get("/api/analytics/breakdown", params={"dim": "tesis", **q})
    assert r.status_code == 200, r.text
    return r.json()


def _bazlar(c, f=None):
    r = c.get("/api/capabilities", params={"f": f} if f is not None else {})
    assert r.status_code == 200, r.text
    return r.json()["basis"]["bases"]


def _satir_toplami(j):
    return sum(x["value"] or 0 for x in j["rows"])


# ── Süzgeç: dört taban ───────────────────────────────────────────────────────

@pytest.mark.parametrize("tesis, harcama, siparis", [(A01, 350, 2), (A02, 700, 2), (B01, 1000, 1)])
def test_kalem_ve_siparis_tabani_suzulur(api, tesis, harcama, siparis):
    j = _kpis(api, f"tesis:{tesis}")
    assert j["total_spend"] == harcama
    assert j["order_count"] == siparis


def test_iki_firmada_ayni_kod_ayri_suzulur(api):
    a, b = _kpis(api, f"tesis:{A01}"), _kpis(api, f"tesis:{B01}")
    assert (a["total_spend"], b["total_spend"]) == (350, 1000)


def _kpi_kodu(c, f):
    return c.get("/api/analytics/kpis", params={"f": f})


@pytest.mark.parametrize("f", [
    "tesis:01", "tesis:1.0", "tesis: 1", "tesis:1 ", "tesis:x", "tesis:A01", "tesis:0", "tesis:-1", "tesis:+1", "tesis:1e3",
    "tesis:1234567890123",                                 # 13 hane: kimlik üst sınırı (_KIMLIK_RE ile aynı)
    f"tesis:{A01}|01", f"tesis:01|{A01}", "tesis:|01",     # çoklu değer: her değer denetlenir
    "tesis~nin:01", f"tesis~nin:{A01}|1.0",                # olumsuz işleç de
])
def test_ciplak_kod_ve_kanonik_olmayan_deger_400(api, f):
    r = _kpi_kodu(api, f)
    assert r.status_code == 400, r.text
    assert "yalnız kayıt kimliğiyle" in r.json()["detail"]
    assert "01" not in r.json()["detail"]                  # mesaja kullanıcı değeri yazılmaz


@pytest.mark.parametrize("f, harcama", [
    (f"tesis:{A01}", 350),
    (f"tesis:{A01}|{A02}", 1050),
    (f"tesis:{A01}|", 2850),                               # kimlik + boş kova birlikte
    ("tesis:", 2500),
    ("tesis: ", 2500),                                     # yalnız boşluk bugün de boş kovadır
    (f"tesis~nin:{A01}", 4200),                            # hariç: boş kalem kalır
    ("tesis~nin:", 2050),                                  # hariç boş kova
    ("tesis~bos:", 2500),
    ("tesis~dolu:", 2050),
])
def test_kanonik_kimlik_ve_bos_kova_calisir(api, f, harcama):
    assert _kpis(api, f)["total_spend"] == harcama


@pytest.mark.parametrize("f", ["tedarikci:01", "tedarikci: 1", "urun:01", "kategori:0"])
def test_baska_kimlik_alaninin_davranisi_degismez(api, f):
    assert _kpi_kodu(api, f).status_code == 200


def test_baska_kimlik_alani_cift_sifirli_deger_ayni_kaydi_suzer(api):
    assert _kpis(api, "tedarikci:01")["total_spend"] == TOPLAM


def test_atanmamis_suzgeci_yalniz_bos_kalem(api):
    assert _kpis(api, "tesis:")["total_spend"] == 2500


@pytest.mark.parametrize("f, kalem, siparis, teklif, talep", [
    (f"tesis:{A01}", 3, 2, 1, 2),      # talep 2 karışık: başlığı boş, kalemi bu tesiste, süzgeçte görünür
    (f"tesis:{A02}", 2, 2, 1, 1),
    (f"tesis:{B01}", 1, 1, 1, 1),
    ("tesis:", 2, 3, 1, 1),            # atanmamış: kalemsiz sipariş 6 da bu kovada; talep 2 karışık, buraya girmez
])
def test_capabilities_dort_taban(api, f, kalem, siparis, teklif, talep):
    b = _bazlar(api, f)
    assert (b["kalem"]["total"], b["siparis"]["total"], b["teklif"]["total"], b["talep"]["total"]) == (
        kalem, siparis, teklif, talep)
    for taban in ("kalem", "siparis", "teklif", "talep"):
        assert b[taban]["filter"]["tesis"], taban


def test_cari_suzulmez_ve_soyler(api):
    b = _bazlar(api, f"tesis:{A01}")
    assert b["cari"]["total"] == 1
    assert "uygulanmaz" in b["cari"]["filter"]["tesis"]


def test_suzgecsizken_dayanakta_tesis_anahtari_yok(api):
    for taban, d in _bazlar(api).items():
        assert "tesis" not in d["filter"], taban


def _qr_say(db_path, alias, tablo, s):
    flt, prm = po_filter(alias=alias, izinli=None, sutun=(), alanlar=(s,))
    c = sqlite3.connect(db_path)
    try:
        return c.execute(f"SELECT COUNT(*) FROM {tablo} {alias} WHERE 1=1 {flt}", prm).fetchone()[0]
    finally:
        c.close()


@pytest.mark.parametrize("alias, tablo, degerler, bos, beklenen", [
    ("q", "quotes", (str(A01),), False, 1),
    ("q", "quotes", (), True, 1),
    ("r", "requisitions", (str(A01),), False, 2),
    ("r", "requisitions", (str(A02),), False, 1),
    ("r", "requisitions", (), True, 1),
])
def test_po_filter_teklif_talep_takma_adi(api, db_path, alias, tablo, degerler, bos, beklenen):
    assert _qr_say(db_path, alias, tablo, AlanSuzgeci("tesis", degerler, bos, "kalem")) == beklenen


def test_q_r_baska_alan_suzgecini_almaz(api, db_path):
    s = AlanSuzgeci("evrak_tipi", ("YOK",), False, "siparis")
    assert _qr_say(db_path, "q", "quotes", s) == 4
    assert _qr_say(db_path, "r", "requisitions", s) == 4


def test_alanlar_bos_verilince_q_r_suzulmez(api, db_path):
    flt, prm = po_filter(alias="q", izinli=None, sutun=(), alanlar=())
    assert (flt, prm) == ("", [])


# ── Kırılım ──────────────────────────────────────────────────────────────────

def test_kirilim_iki_firmada_ayni_kod_ayri_satir(api):
    j = _bd(api)
    deger = {r["key"]: r for r in j["rows"] if r["kind"] == "deger"}
    assert set(deger) == {A01, A02, B01}
    assert deger[A01]["label"] == "A01 / 01 - Örnek Tesis"
    assert deger[A02]["label"] == "A01 / 02"
    assert deger[B01]["label"] == "B02 / 01"
    assert (deger[A01]["value"], deger[A02]["value"], deger[B01]["value"]) == (350, 700, 1000)


def test_atanmamis_ayri_kova_sifir_ve_tesis_degil(api):
    j = _bd(api)
    bos = [r for r in j["rows"] if r["kind"] == "bos"]
    assert len(bos) == 1
    assert bos[0]["label"] == "Tesis atanmamış"
    assert bos[0]["key"] is None
    assert bos[0]["value"] == 2500
    assert bos[0]["item_count"] == 2
    assert j["basis"]["dim_empty_items"] == 2


def test_toplam_kirilim_toplamina_esit_atanmamis_dahil(api):
    j = _bd(api)
    assert j["total"] == TOPLAM
    assert _satir_toplami(j) == TOPLAM
    assert _kpis(api)["total_spend"] == TOPLAM
    firma = api.get("/api/analytics/breakdown", params={"dim": "firma"}).json()
    assert firma["total"] == TOPLAM                  # LEFT JOIN tesisler satır çoğaltmaz


def test_kirilim_suzgecle_toplam_tutar(api):
    j = _bd(api, f=f"tesis:{A01}")
    assert j["total"] == 350
    assert _satir_toplami(j) == 350
    assert [r["key"] for r in j["rows"]] == [A01]


def test_iki_boyutlu_kirilimda_atanmamis_etiketi(api):
    j = api.get("/api/analytics/breakdown", params={"dim": "firma", "dim2": "tesis"}).json()
    assert j["total"] == TOPLAM
    assert "Tesis atanmamış" in [c["label"] for c in j["columns"]]
    assert sum(h["value"] or 0 for r in j["rows"] for h in r["cells"]) == TOPLAM
    assert j["basis"]["tesis_kapsama"]["kalem_atanmamis"] == 2


def test_dayanakta_kapsama(api):
    k = _bd(api)["basis"]["tesis_kapsama"]
    assert (k["kalem_atanmis"], k["kalem_atanmamis"]) == (6, 2)
    assert k["tum_veri"] == {"kalem_atanmis": 6, "kalem_atanmamis": 2, "siparis_tek": 2, "siparis_karisik": 2,
                             "siparis_atanmamis": 2}
    s = _bd(api, f=f"tesis:{A01}")["basis"]["tesis_kapsama"]
    assert (s["kalem_atanmis"], s["kalem_atanmamis"]) == (3, 0)
    assert "tesis_kapsama" not in api.get("/api/analytics/breakdown", params={"dim": "firma"}).json()["basis"]


# ── Liste ucu ────────────────────────────────────────────────────────────────

def test_tesisler_ucu(api):
    j = api.get("/api/analytics/tesisler").json()
    r = {x["tesis_id"]: x for x in j["tesisler"]}
    assert set(r) == {A01, A02, B01, B_KALEMSIZ}
    assert r[A01]["tesis"] == "A01 / 01 - Örnek Tesis"
    assert r[B01]["tesis"] == "B02 / 01"
    assert (r[A01]["item_count"], r[A01]["order_count"], r[A01]["total_spend"]) == (3, 2, 350)
    assert (r[B01]["company_id"], r[B01]["company_code"], r[B01]["tesis_kodu"]) == (B, "B02", "01")
    assert sum(x["total_spend"] or 0 for x in r.values()) == TOPLAM - 2500   # atanmamış hiçbir tesise sayılmaz
    assert j["basis"]["boyut_acik"] is True
    assert j["basis"]["tesis_kapsama"]["kalem_atanmamis"] == 2
    assert j["basis"]["tesis_without_items"] == 1


def test_tesisler_kapsamda_kalemi_olmayan_tesisi_dusurmez(api):
    # LEFT JOIN + WHERE süzgeci tuzağı: yılda kalemi olmayan tesis satırda kalır, sayısı 0, harcaması "veri yok"
    r = api.get("/api/analytics/tesisler", params={"year": 2099}).json()["tesisler"]
    assert len(r) == 4
    assert all(x["item_count"] == 0 and x["order_count"] == 0 and x["total_spend"] is None for x in r)


def test_tesisler_firma_kapsami(api):
    r = api.get("/api/analytics/tesisler", params={"company_id": B}).json()["tesisler"]
    assert {x["tesis_id"] for x in r} == {B01, B_KALEMSIZ}


def test_izleyici_yalniz_kendi_firmasinin_tesisini_gorur(admin_client, db_path):
    _seed(db_path)
    uid = _izleyici_ac(admin_client, "izle_a", [A])
    _gizli_ekranlari_ac(admin_client, uid)
    from app.main import app
    iz = TestClient(app)
    _giris(iz, "izle_a", "Gecici-1234", "Izleyici-A-2026")
    assert {x["tesis_id"] for x in iz.get("/api/analytics/tesisler").json()["tesisler"]} == {A01, A02}
    j = _bd(iz)
    assert {r["key"] for r in j["rows"] if r["kind"] == "deger"} == {A01, A02}
    assert j["total"] == 1550
    assert "B02" not in str(j)


# ── Kapı ─────────────────────────────────────────────────────────────────────

def _alanlar(c):
    j = c.get("/api/filters/fields").json()
    return {x["field"] for x in j["fields"]}, {x["field"] for x in j["hidden_empty"]}, j


def _kapali_dogrula(c):
    gorunen, bos, _ = _alanlar(c)
    assert "tesis" not in gorunen and "tesis" not in bos
    assert "tesis" not in {d["dim"] for d in c.get("/api/capabilities").json()["breakdown_dims"]}
    for q in ({"dim": "tesis"}, {"dim": "firma", "dim2": "tesis"}):
        r = c.get("/api/analytics/breakdown", params=q)
        assert r.status_code == 400
        assert "Tesis kırılımı kapalı" in r.json()["detail"]
    j = c.get("/api/analytics/tesisler")
    assert j.status_code == 200
    assert j.json()["tesisler"] == [] and j.json()["basis"]["boyut_acik"] is False


def test_kapi_bayrak_kapali(admin_client, db_path):
    _seed(db_path, bayrak="kapali")
    _kapali_dogrula(admin_client)


def test_kapi_atanmis_kalem_yok(admin_client, db_path):
    _seed(db_path)
    c = sqlite3.connect(db_path)
    c.execute("UPDATE order_items SET tesis_id = NULL")
    c.commit()
    c.close()
    _kapali_dogrula(admin_client)


def test_kapi_kapaliyken_suzgec_400_degil_ve_suzer(admin_client, db_path):
    # Tasarım H-P1 adım 5: kayıtlı süzgeç kapıda düşmez; düşseydi tüm veri "süzülü" diye görünürdü (pano yalan söyler)
    _seed(db_path, bayrak="kapali")
    assert _kpis(admin_client, f"tesis:{A01}")["total_spend"] == 350


def test_kapi_acikken_alan_ve_boyut_gorunur(api):
    gorunen, _, j = _alanlar(api)
    assert "tesis" in gorunen
    a = next(x for x in j["fields"] if x["field"] == "tesis")
    assert (a["level"], a["tur"], a["distinct_values"], a["filled"], a["total"]) == ("kalem", "liste", 3, 6, 8)
    assert "tesis" in {d["dim"] for d in api.get("/api/capabilities").json()["breakdown_dims"]}


def test_deger_listesi_etiketi_firma_kodlu(api):
    j = api.get("/api/filters/values", params={"field": "tesis"}).json()
    assert {v["label"] for v in j["values"]} == {"A01 / 01 - Örnek Tesis", "A01 / 02", "B02 / 01"}
    assert {v["value"] for v in j["values"]} == {str(A01), str(A02), str(B01)}


def test_kapi_tek_yardimci_yalniz_kapali_ayar_ve_atanmamis_veri_kapatir(api, db_path):
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    c.execute("DELETE FROM settings WHERE key = 'tesis_boyutu'")
    assert T.boyut_acik(c) is True  # satır yok, fabrika ayarı: atanmış kalem varsa açık
    c.commit()
    assert str(A01) in {v["value"] for v in api.get("/api/filters/values", params={"field": "tesis"}).json()["values"]}
    c.execute("INSERT INTO settings(key, value) VALUES('tesis_boyutu', 'kapali')")
    assert T.boyut_acik(c) is False
    c.execute("DELETE FROM settings WHERE key = 'tesis_boyutu'")
    c.execute("UPDATE order_items SET tesis_id = NULL")
    assert T.boyut_acik(c) is False  # atanmış kalem yok, ekran eskisi gibi
    c.close()


# ── Değer listesi kapıya uyar (Tur 77 P1c) ───────────────────────────────────

def _yaz(db_path, sql, *prm):
    c = sqlite3.connect(db_path)
    c.execute(sql, prm)
    c.commit()
    c.close()


def _degerler(c, field="tesis", **q):
    r = c.get("/api/filters/values", params={"field": field, **q})
    assert r.status_code == 200, r.text
    return r.json()


def _deger_listesi_bos_dogrula(c):
    j = _degerler(c)
    assert j["values"] == [] and j["distinct_values"] == 0 and j["empty"]["count"] == 0
    assert j["truncated"] is False and j["dominant"] is None


def test_deger_listesi_bayrak_kapaliyken_bos(admin_client, db_path):
    _seed(db_path, bayrak="kapali")
    _deger_listesi_bos_dogrula(admin_client)


def test_deger_listesi_atanmis_kalem_yokken_bos(admin_client, db_path):
    _seed(db_path)
    _yaz(db_path, "UPDATE order_items SET tesis_id = NULL")
    _deger_listesi_bos_dogrula(admin_client)


def test_deger_listesi_kapali_acik_ile_ayni_bicim(api, db_path):
    acik = _degerler(api, f="tedarikci:1")
    assert acik["values"] and acik["empty"]["count"]
    _yaz(db_path, "UPDATE settings SET value = 'kapali' WHERE key = 'tesis_boyutu'")
    kapali = _degerler(api, f="tedarikci:1")
    assert kapali["values"] == []
    assert set(kapali) == set(acik) and set(kapali["basis"]) == set(acik["basis"])
    assert kapali["basis"]["other_filters"] == acik["basis"]["other_filters"]
    assert kapali["total"] == acik["total"]


def test_baska_alan_degerleri_kapidan_etkilenmez(admin_client, db_path):
    _seed(db_path, bayrak="kapali")
    assert {v["value"] for v in _degerler(admin_client, "tedarikci")["values"]} == {"1"}


# ── Kısıtlı kullanıcı: tesis kimliği yetkiyi delmez (P1c) ────────────────────

def _izleyici_a(admin_client):
    uid = _izleyici_ac(admin_client, "izle_a", [A])
    _gizli_ekranlari_ac(admin_client, uid)
    from app.main import app
    iz = TestClient(app)
    _giris(iz, "izle_a", "Gecici-1234", "Izleyici-A-2026")
    return iz


def test_izleyici_baska_firmanin_tesis_kimligiyle_veri_gormez(admin_client, db_path):
    _seed(db_path)
    iz = _izleyici_a(admin_client)
    f = f"tesis:{B01}"
    # aynı süzgeç yöneticide veri döndürür: izleyicideki boş yanıt süzgeç bozukluğu değil, yetkidir
    assert _kpis(admin_client, f)["total_spend"] == 1000
    assert "UYD-4" in admin_client.get("/api/orders/", params={"f": f}).text
    assert _kpis(iz, f"tesis:{A01}")["total_spend"] == 350
    for yol, q in (("/api/analytics/kpis", {}), ("/api/filters/count", {}), ("/api/orders/", {}),
                   ("/api/analytics/breakdown", {"dim": "tesis"})):
        r = iz.get(yol, params={**q, "f": f})
        assert r.status_code == 403 and r.json()["detail"] == TESIS_YETKISIZ, (yol, r.text)
        assert "B02" not in r.text and "UYD-4" not in r.text, yol   # görmediği tesisin etiketi ve verisi yazmaz
        yok = iz.get(yol, params={**q, "f": "tesis:999999"})      # var olmayan kimlikle birebir aynı: varlık sızmaz
        assert (yok.status_code, yok.content) == (r.status_code, r.content), yol
    assert _kpi_kodu(iz, "tesis:01").status_code == 400


def test_izleyici_kapsaminda_atanmis_kalem_yoksa_deger_listesi_bos(admin_client, db_path):
    # Kapı bağlantının gördüğü veriye bakar: başka firmanın atanmış kalemi izleyicinin kapısını açmaz
    _seed(db_path)
    _yaz(db_path, f"UPDATE order_items SET tesis_id = NULL WHERE order_id IN (SELECT id FROM purchase_orders WHERE company_id = {A})")
    iz = _izleyici_a(admin_client)
    _deger_listesi_bos_dogrula(iz)
    assert {v["value"] for v in _degerler(admin_client)["values"]} == {str(B01)}


# ── Eski serbest alan `tesis` gölgelenmez (P1c) ──────────────────────────────

def _serbest_tesis_ekle(db_path):
    """Eski müşteri: kayıt defterinde anahtarı `tesis` olan serbest kalem alanı."""
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO field_registry(key, label, entity, source) VALUES('tesis', 'Eski Tesis', 'order_items', 'serbest')")
    c.execute("UPDATE order_items SET extra = '{\"tesis\": \"ESKI-X\"}' WHERE order_id IN (1, 2, 3)")
    c.execute("UPDATE order_items SET extra = '{\"tesis\": \"ESKI-Y\"}' WHERE order_id IN (4, 5)")
    c.commit()
    c.close()


def _deger_etiketleri(satirlar):
    return {r["label"] for r in satirlar if r["kind"] == "deger"}


def test_kapi_kapali_serbest_alan_eski_yoldan_calisir(admin_client, db_path):
    _seed(db_path, bayrak="kapali")
    _serbest_tesis_ekle(db_path)
    j = _bd(admin_client)
    assert _deger_etiketleri(j["rows"]) == {"ESKI-X", "ESKI-Y"}
    assert j["total"] == TOPLAM
    assert "tesis_kapsama" not in j["basis"]               # çekirdek tesis yanıtı değil
    alan = _bd(admin_client, dim="alan:tesis")
    assert _deger_etiketleri(alan["rows"]) == {"ESKI-X", "ESKI-Y"}
    iki = admin_client.get("/api/analytics/breakdown", params={"dim": "firma", "dim2": "tesis"})
    assert iki.status_code == 200, iki.text
    assert _deger_etiketleri(iki.json()["columns"]) == {"ESKI-X", "ESKI-Y"}


def test_kapi_kapali_serbest_alan_yoksa_400_kalir(admin_client, db_path):
    _seed(db_path, bayrak="kapali")
    r = admin_client.get("/api/analytics/breakdown", params={"dim": "tesis"})
    assert r.status_code == 400 and "Tesis kırılımı kapalı" in r.json()["detail"]


def test_kapi_acikken_cekirdek_kazanir_serbest_alan_onekle_ulasilir(api, db_path):
    _serbest_tesis_ekle(db_path)
    j = _bd(api)
    assert {r["key"] for r in j["rows"] if r["kind"] == "deger"} == {A01, A02, B01}
    assert "tesis_kapsama" in j["basis"]
    assert _deger_etiketleri(_bd(api, dim="alan:tesis")["rows"]) == {"ESKI-X", "ESKI-Y"}
    assert {v["value"] for v in _degerler(api, "alan:tesis")["values"]} == {"ESKI-X", "ESKI-Y"}


# ── Tarama: karışık sipariş süzgeçte öbür tesisin kalemini toplama sokmaz ─────────────

def test_toplu_analiz_genel_yalniz_suzgecin_kalemleri(api):
    """Bağlayıcı sınama: karışık sipariş 2 (200@A01, 300@A02) + ?f=tesis:A01 → genel = A01 kalemleri (100 + 50 + 200)."""
    j = api.get("/api/secim/analiz", params={"tur": "urun", "id": [1], "f": f"tesis:{A01}"})
    assert j.status_code == 200, j.text
    assert j.json()["genel"]["harcama_try"] == 350
    assert j.json()["genel"]["kalem"] == 3


def test_toplu_analiz_suzgec_disi_karisik_siparisin_obur_kalemi(api, db_path):
    c = sqlite3.connect(db_path)
    obur = c.execute("SELECT id FROM order_items WHERE order_id = 2 AND tesis_id = ?", (A02,)).fetchone()[0]
    c.close()
    j = api.get("/api/secim/analiz", params={"tur": "kalem", "id": [obur], "f": f"tesis:{A01}"}).json()
    assert j["kapsam"]["suzgecte"] == 0 and j["kapsam"]["suzgec_disi"] == 1


# ── İzi olmayan eski gelen kaydı: kısıtlı kullanıcıya kapalı (fail-closed) ─────────────

def _izsiz_gelen(db_path, uid):
    """`yetki_izi` taşımayan eski kayıt + diskte dosyası."""
    from app.services import rapor_paylasim as P
    ad = f"{uid}-izsiz-uydurma.xlsx"
    os.makedirs(P.klasor(), exist_ok=True)
    with open(os.path.join(P.klasor(), ad), "wb") as f:
        f.write(b"uydurma")
    c = sqlite3.connect(db_path)
    gid = c.execute("INSERT INTO gelen_raporlar(kullanici_id, olusma, baslik, ozet_json, dosya_yolu) VALUES(?, "
                    "'2025-01-01 08:00:00', 'Uydurma', ?, ?)",
                    (uid, json.dumps({"tur": "hazir", "cevap": "UYD-OZEL"}), ad)).lastrowid
    c.commit()
    c.close()
    return gid


def _giris_ac(ad):
    from app.main import app
    iz = TestClient(app)
    _giris(iz, ad, "Gecici-1234", "Kisitli-Sifre-2026")
    return iz


def _firma_kisitli(admin, ad):
    uid = _izleyici_ac(admin, ad, [A])
    return _giris_ac(ad), uid


def _tesis_kisitli(admin, ad):
    iz, uid, _ = _kisitli(admin, ad, [A], tesisler=[A01])
    return iz, uid


def _kisitsiz(admin, ad):
    uid = _izleyici_ac(admin, ad, tum=True)
    return _giris_ac(ad), uid


@pytest.mark.parametrize("kur", [_firma_kisitli, _tesis_kisitli])
def test_izsiz_gelen_kisitli_kullaniciya_kapali(api, db_path, kur):
    iz, uid = kur(api, f"izsiz_{kur.__name__.strip('_')}")
    gid = _izsiz_gelen(db_path, uid)
    j = iz.get(f"/api/raporlar/gelen/{gid}").json()
    assert j["yetki_degisti"] is True
    assert j["ozet"] is None and j["cevap"] is None and j["dosya"] is False
    assert "UYD-OZEL" not in json.dumps(iz.get("/api/raporlar/gelen").json(), ensure_ascii=False)
    assert iz.get(f"/api/raporlar/gelen/{gid}/dosya").status_code == 403


def test_izsiz_gelen_kisitsiz_kullaniciya_acik(api, db_path):
    iz, uid = _kisitsiz(api, "izsiz_kisitsiz")
    gid = _izsiz_gelen(db_path, uid)
    j = iz.get(f"/api/raporlar/gelen/{gid}").json()
    assert j["yetki_degisti"] is False and j["ozet"]["cevap"] == "UYD-OZEL" and j["dosya"] is True
    assert iz.get(f"/api/raporlar/gelen/{gid}/dosya").status_code == 200


def test_izsiz_gelen_yoneticiye_acik(api, db_path):
    uid = next(u["id"] for u in api.get("/api/auth/users").json() if u["username"] == "admin")
    gid = _izsiz_gelen(db_path, uid)
    j = api.get(f"/api/raporlar/gelen/{gid}").json()
    assert j["yetki_degisti"] is False and j["ozet"]["cevap"] == "UYD-OZEL"
    assert api.get(f"/api/raporlar/gelen/{gid}/dosya").status_code == 200
