"""Tur 77 karışık belge kuralı (docs/tesis/SEMA-YETKI-TASARIMI.md satır 212-222, kullanıcı S1=A, S2=A). Veri uydurmadır.

Çekirdek tohumu (tests/test_tesis_yetki_cekirdek.py) üstüne:
| belge      | kalemler        | not                                                         |
| sipariş 1  | A1 + A2         | başlık rfq A1 kaleminden, dahili no A2 kaleminden, extra var |
| sipariş 6  | A1              | tek tesisli: kısmi biti yok                                  |
| talep 4    | A1 + A2         | başlık ürün, miktar, birim, not, extra A2'den                |
| talep 6    | A1 + boş        | boş kalem yalnız firma "atanmamış" açıkken görünür           |
| talep 7    | A2 + boş        | A1 yetkilisine görünmez; "atanmamış" açıkta yalnız boş kalem |
| talep 8    | A1 + boş        | başlık A1, kaynak bagli_siparis: boş kalem görünür           |
"""
import sqlite3

import pytest

from app.database import (TesisKapsami, firma_gorunumleri_sql, gecici_kapsam, get_db, satinalmaci_gizli_gorunumler,
                          tesis_atanmamis_gizli, tesis_baslik_maskeleri, tesis_kismi_kimlikler)
from app.filters import cevirme_gun_sql, po_filter
from app.routers.talepler import talep_kaynagi
from app.services import tesis as T
from app.services.ekip.hesap import BUYER_SQL
from tests.test_firma_yetki_detektor import A, B
from tests.test_tesis_yetki_cekirdek import (A1, A1_ATANMAMIS, A2, A2_ISARETLERI, SADECE_A1, _kimlikler, _kisitli, _seed)

IKI_TESIS = TesisKapsami(frozenset({A1, A2}), frozenset())
GIZLI_METIN = ("DAHILI-A2", "NOTUA2", "SERBESTA2", "gizli_anahtar", "ALICI-KARISIK", "TALEPCI-KARISIK", "VADE-KARISIK",
               "HAVALE-KARISIK", "BOLUM-KARISIK", "TIP-KARISIK")


@pytest.fixture
def api(admin_client, db_path):
    _seed(db_path)
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET internal_req_no='DAHILI-A2', internal_req_key='DAHILIA2', rfq_no='RFQ-ORTAK-A1', "
              "rfq_key='RFQORTAKA1', extra='{\"gizli_anahtar\":\"SERBESTA2\"}', requestor='TALEPCI-KARISIK', "
              "buyer='ALICI-KARISIK', payment_terms='VADE-KARISIK', payment_method='HAVALE-KARISIK', "
              "approval_to_order_days=100 WHERE id = 1")
    c.execute("UPDATE order_items SET internal_req_no='DAHILI-A1', rfq_no='RFQ-ORTAK-A1' WHERE order_id = 1 AND tesis_id = ?", (A1,))
    c.execute("UPDATE order_items SET internal_req_no='DAHILI-A2', rfq_no='RFQ-A2-KALEM' WHERE order_id = 1 AND tesis_id = ?", (A2,))
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_type, currency, "
              "exchange_rate, source, rfq_no, extra, requestor, buyer, payment_terms, payment_method, approval_to_order_days) "
              "VALUES(6, 'UYD-6', ?, 1, '2025-03-01', 'PO001', 'TRY', 1.0, 'SA', 'RFQ-TEK', "
              "'{\"satinalmaci\":\"ADSOYAD\",\"serbest\":\"TEKDEGER\"}', 'TALEPCI-TEK', 'ALICI-TEK', 'VADE-TEK', 'HAVALE-TEK', 10)",
              (A,))
    c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax, "
              "tesis_id) VALUES(6, 1, 1, 'AD', 5, 5, 5, ?)", (A1,))
    c.execute("UPDATE requisitions SET quantity = 7, unit = 'KG', notes = 'NOTUA2', requestor = 'TALEPCI-KARISIK', "
              "dept = 'BOLUM-KARISIK', req_type = 'TIP-KARISIK', currency = 'USD', "
              "extra = '{\"gizli_anahtar\":\"SERBESTA2\"}' WHERE id = 4")
    for rid in (6, 7, 8):
        c.execute("INSERT INTO requisitions(id, req_no, company_id, product_id, quantity, notes, request_date) "
                  "VALUES(?, ?, ?, 3, 9, 'NOTUBOS', '2025-02-01')", (rid, f"UYD-T{rid}", A))
    for rid, urun, tesis in ((6, 1, A1), (6, 3, None), (7, 2, A2), (7, 3, None), (8, 3, None)):
        c.execute("INSERT INTO requisition_items(requisition_id, product_id, tesis_id) VALUES(?, ?, ?)", (rid, urun, tesis))
    T.basliklari_turet(c, [1, 6])
    T.basliklari_turet(c, [4, 6, 7], "talep")
    c.execute("UPDATE requisitions SET tesis_id = ?, tesis_kaynak = 'bagli_siparis' WHERE id = 8", (A1,))
    c.execute("INSERT INTO field_registry(key, label, entity, source) VALUES('gizli_anahtar', 'Gizli', 'purchase_orders', 'serbest')")
    c.commit()
    c.close()
    return admin_client


def _temiz(r):
    for isaret in A2_ISARETLERI + GIZLI_METIN:
        assert isaret not in r.text, isaret


def _a1(api, ad="izle_a1", **ek):
    return _kisitli(api, ad, [A], tesisler=[A1], tesis_firmalari=[], **ek)[0]


# ── Kısmi biti ───────────────────────────────────────────────────────────────────────────────────────────────────────
def test_siparis_kismi_biti_detay_ve_liste_yalniz_true(api):
    iz = _a1(api)
    detay = iz.get("/api/orders/1")
    assert detay.status_code == 200, detay.text
    assert detay.json()["order"]["kismi"] is True
    assert "kismi" not in iz.get("/api/orders/6").json()["order"]
    liste = iz.get("/api/orders/", params={"page_size": 100})
    satirlar = {s["id"]: s for s in liste.json()["data"]}
    assert satirlar[1]["kismi"] is True and "kismi" not in satirlar[6]
    assert satirlar[1]["item_count"] == 1
    _temiz(detay), _temiz(liste)


def test_talep_kismi_biti_detay_ve_liste_yalniz_true(api):
    iz = _a1(api)
    detay = iz.get("/api/talepler/4")
    assert detay.status_code == 200, detay.text
    assert detay.json()["talep"]["kismi"] is True
    assert "kismi" not in iz.get("/api/talepler/1").json()["talep"]
    assert iz.get("/api/talepler/6").json()["talep"]["kismi"] is True   # dolu + boş: boş kalem görünmez
    assert "kismi" not in iz.get("/api/talepler/8").json()["talep"]     # bagli_siparis: boş kalem görünür
    liste = iz.get("/api/talepler/", params={"page_size": 100})
    satirlar = liste.json()["data"]
    assert [s["kismi"] for s in satirlar if s["id"] == 4] == [True]     # tek satır: yalnız A1 kalemi
    assert not any("kismi" in s for s in satirlar if s["id"] not in (4, 6))
    _temiz(detay), _temiz(liste)


def test_kisitsiz_ve_tam_kapsayan_kullanicida_alan_hic_yok(api):
    tam = _kisitli(api, "izle_tam", [A], tesisler=[A1, A2], tesis_firmalari=[])[0]
    for c in (api, tam):
        assert "kismi" not in c.get("/api/orders/1").json()["order"]
        assert "kismi" not in c.get("/api/talepler/4").json()["talep"]
        assert all("kismi" not in s for s in c.get("/api/orders/", params={"page_size": 100}).json()["data"])
        assert all("kismi" not in s for s in c.get("/api/talepler/", params={"page_size": 100}).json()["data"]
                   if c is api or s["id"] not in (6, 7))     # dolu + boş: atanmamış kapalı kullanıcıda kısmi


def test_kismi_tek_sorgu_ve_kisitsizda_sorgu_yok(api):
    izler = []
    with gecici_kapsam(None, tesis=SADECE_A1):
        conn = get_db()
        conn.set_trace_callback(izler.append)
        assert tesis_kismi_kimlikler(conn, "siparis", [1, 6]) == {1}
        assert tesis_kismi_kimlikler(conn, "talep", [1, 4, 6, 8]) == {4, 6}
        conn.set_trace_callback(None)
        conn.close()
    assert len(izler) == 2
    izler.clear()
    conn = get_db()
    conn.set_trace_callback(izler.append)
    assert tesis_kismi_kimlikler(conn, "siparis", [1, 6]) == set()
    conn.set_trace_callback(None)
    conn.close()
    assert izler == []


# ── Karışık sipariş başlığı ──────────────────────────────────────────────────────────────────────────────────────────
def test_karisik_siparis_baslik_alani_yalniz_gorunen_kalemden(api):
    o = _a1(api).get("/api/orders/1").json()["order"]
    assert o["order_no"] == "UYD-1" and o["supplier_name"] == "TEDORTAK" and o["order_type"] == "PO001"
    assert o["approval_date"] == "2025-03-01"
    assert o["tesis_durumu"] == "karisik" and o["tesis_id"] is None
    assert o["rfq_no"] == "RFQ-ORTAK-A1" and o["rfq_key"] == "RFQ-ORTAK-A1"  # görünen kalemden türüyor
    assert o["internal_req_no"] is None and o["internal_req_key"] is None   # başka tesis kaleminden
    assert o["extra"] is None                                               # başlık birleşimi: kaynağı bilinmez


def test_karisik_siparis_tam_kapsayanda_ve_tek_tesisli_sipariste_alan_durur(api):
    with gecici_kapsam(None, tesis=IKI_TESIS):
        conn = get_db()
        r = conn.execute("SELECT internal_req_no, rfq_no, extra FROM purchase_orders WHERE id = 1").fetchone()
        conn.close()
    assert r["internal_req_no"] == "DAHILI-A2" and r["rfq_no"] == "RFQ-ORTAK-A1" and "SERBESTA2" in r["extra"]
    with gecici_kapsam(None, tesis=SADECE_A1):
        conn = get_db()
        r = conn.execute("SELECT rfq_no, extra FROM purchase_orders WHERE id = 6").fetchone()
        conn.close()
    assert r["rfq_no"] == "RFQ-TEK" and "TEKDEGER" in r["extra"]


def test_serbest_alan_kaydi_maskeli_basliktan_turer(api):
    with gecici_kapsam(None, tesis=SADECE_A1):
        assert "gizli_anahtar" not in _kimlikler("SELECT key FROM field_registry")
    with gecici_kapsam(None, tesis=IKI_TESIS):
        assert "gizli_anahtar" in _kimlikler("SELECT key FROM field_registry")


def test_maske_satinalmaci_gizlemesiyle_birlesir(api, db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    g = satinalmaci_gizli_gorunumler(conn, firma_gorunumleri_sql(None, (), None, SADECE_A1))
    for sql in tesis_baslik_maskeleri(conn, g, SADECE_A1):
        conn.execute(sql)
    assert conn.execute("SELECT extra FROM temp.purchase_orders WHERE id = 1").fetchone()[0] is None
    r = conn.execute("SELECT buyer, extra FROM temp.purchase_orders WHERE id = 6").fetchone()
    assert r["buyer"] is None and "ADSOYAD" not in r["extra"] and "TEKDEGER" in r["extra"]
    conn.close()


def test_maskeli_gorunum_duzlesir_dizin_kullanir(api):
    with gecici_kapsam(None, tesis=SADECE_A1):
        conn = get_db()
        for sorgu in ("SELECT * FROM purchase_orders WHERE id = 1", "SELECT * FROM requisitions WHERE id = 4"):
            plan = " | ".join(r[3] for r in conn.execute("EXPLAIN QUERY PLAN " + sorgu))
            assert "PRIMARY KEY" in plan and "CO-ROUTINE" not in plan and "MATERIALIZE" not in plan, plan
        conn.close()


# ── Karışık talep başlığı ────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("kapsam", [SADECE_A1, A1_ATANMAMIS])
def test_karisik_talep_gorunumde_baslik_var_kalem_alani_bos(api, kapsam):
    with gecici_kapsam(None, tesis=kapsam):
        conn = get_db()
        r = conn.execute("SELECT req_no, product_id, quantity, unit, notes, extra, tesis_id, tesis_durumu FROM requisitions "
                         "WHERE id = 4").fetchone()
        kalem = [k["tesis_id"] for k in conn.execute("SELECT tesis_id FROM requisition_items WHERE requisition_id = 4")]
        urunler = {k[0] for k in conn.execute("SELECT id FROM products")}
        conn.close()
    assert r["req_no"] == "UYD-T4" and r["tesis_id"] is None and r["tesis_durumu"] == "karisik"
    assert (r["product_id"], r["quantity"], r["unit"], r["notes"], r["extra"]) == (None,) * 5
    assert kalem == [A1]
    assert 2 not in urunler                                             # başlık ürünü başka tesisin


def test_karisik_talep_detay_ve_liste_sizdirmaz(api):
    iz = _a1(api)
    d = iz.get("/api/talepler/4")
    assert d.status_code == 200, d.text
    j = d.json()
    assert j["talep"]["talep_no"] == "UYD-T4" and j["talep"]["notlar"] is None
    assert [k["urun_id"] for k in j["kalemler"]] == [1]
    _temiz(d)
    l = iz.get("/api/talepler/", params={"page_size": 100, "search": "UYD-T4"})
    assert [s["product_name"] for s in l.json()["data"]] == ["URUNA1ADI"]
    _temiz(l)
    assert iz.get("/api/talepler/", params={"search": "NOTUA2"}).json()["total"] == 0   # maskeli alan aramada da yok


def test_karisik_talep_tam_kapsayanda_alanlar_durur(api):
    with gecici_kapsam(None, tesis=IKI_TESIS):
        conn = get_db()
        r = conn.execute("SELECT product_id, quantity, notes FROM requisitions WHERE id = 4").fetchone()
        conn.close()
    assert (r["product_id"], r["quantity"], r["notes"]) == (2, 7, "NOTUA2")


def _kalem_urunleri(rid):
    return _kimlikler(f"SELECT product_id FROM requisition_items WHERE requisition_id = {rid}")


def test_bos_talep_kalemi_s2_a_atanmamis_kapali_gorunmez(api):
    with gecici_kapsam(None, tesis=SADECE_A1):
        assert 6 in _kimlikler("SELECT id FROM requisitions")
        assert _kalem_urunleri(6) == [1]                                # A1 + boş: boş kalem yok, başlık maskeli
        conn = get_db()
        assert conn.execute("SELECT notes FROM requisitions WHERE id = 6").fetchone()[0] is None
        conn.close()
        assert 7 not in _kimlikler("SELECT id FROM requisitions")       # A2 + boş: ne başlık ne kalem
        assert _kalem_urunleri(7) == []
        assert _kalem_urunleri(8) == [3]                                # (b) bagli_siparis, başlık A1


def test_bos_talep_kalemi_s2_a_firma_atanmamis_acik_gorunur(api):
    with gecici_kapsam(None, tesis=A1_ATANMAMIS):
        assert _kalem_urunleri(6) == [1, 3]
        conn = get_db()
        assert conn.execute("SELECT notes FROM requisitions WHERE id = 6").fetchone()[0] == "NOTUBOS"
        assert conn.execute("SELECT notes FROM requisitions WHERE id = 7").fetchone()[0] is None     # A2 kalemi var: maskeli
        assert tesis_kismi_kimlikler(conn, "talep", [6, 7]) == {7}
        conn.close()
        assert _kalem_urunleri(7) == [3]                                # (a) boş kalem açık, A2 kalemi yok
    atanmamis = TesisKapsami(frozenset(), frozenset({A}))
    with gecici_kapsam(None, tesis=atanmamis):
        assert _kalem_urunleri(6) == [3] and 6 in _kimlikler("SELECT id FROM requisitions")


def test_bagli_siparis_baska_tesis_bos_kalemi_sizmaz(api):
    # Talep 5: başlık A2, kaynak bagli_siparis, boş kalem. A1 + atanmamış görmez; A2 yetkilisi görür.
    a2 = TesisKapsami(frozenset({A2}), frozenset())
    for kapsam in (SADECE_A1, A1_ATANMAMIS):
        with gecici_kapsam(None, tesis=kapsam):
            assert 5 not in _kimlikler("SELECT id FROM requisitions")
            assert _kalem_urunleri(5) == []
    with gecici_kapsam(None, tesis=a2):
        assert _kalem_urunleri(5) == [2]


# ── Genişleyen başlık maskesi ────────────────────────────────────────────────────────────────────────────────────────
_PO_ALANLARI = "requestor, buyer, payment_terms, payment_method, approval_to_order_days"
_TALEP_ALANLARI = "requestor, dept, req_type, currency"


def _satir(sql):
    conn = get_db()
    try:
        return tuple(conn.execute(sql).fetchone())
    finally:
        conn.close()


def test_genis_maske_kismide_bos_tam_kapsayanda_ve_kisitsizda_durur(api):
    tam_po = ("TALEPCI-KARISIK", "ALICI-KARISIK", "VADE-KARISIK", "HAVALE-KARISIK", 100)
    tam_talep = ("TALEPCI-KARISIK", "BOLUM-KARISIK", "TIP-KARISIK", "USD")
    po_sql = f"SELECT {_PO_ALANLARI} FROM purchase_orders WHERE id = 1"
    talep_sql = f"SELECT {_TALEP_ALANLARI} FROM requisitions WHERE id = 4"
    with gecici_kapsam(None, tesis=SADECE_A1):
        assert _satir(po_sql) == (None,) * 5
        assert _satir(talep_sql) == (None,) * 4
        assert _satir(f"SELECT {_PO_ALANLARI} FROM purchase_orders WHERE id = 6") == (
            "TALEPCI-TEK", "ALICI-TEK", "VADE-TEK", "HAVALE-TEK", 10)     # tek tesisli sipariş
        assert _satir("SELECT order_no, supplier_id, approval_date, order_type FROM purchase_orders WHERE id = 1") == (
            "UYD-1", 1, "2025-03-01", "PO001")
    with gecici_kapsam(None, tesis=IKI_TESIS):
        assert _satir(po_sql) == tam_po and _satir(talep_sql) == tam_talep
    assert _satir(po_sql) == tam_po and _satir(talep_sql) == tam_talep


def test_genis_maske_api_yanitinda_sizmaz(api):
    iz = _a1(api)
    d = iz.get("/api/orders/1")
    o = d.json()["order"]
    assert (o["buyer"], o["payment_terms"], o["payment_method"], o["approval_to_order_days"]) == (None,) * 4
    _temiz(d)
    t = iz.get("/api/talepler/4")
    j = t.json()["talep"]
    assert (j["talep_eden"], j["departman"], j["talep_tipi"], j["para_birimi"]) == (None,) * 4
    _temiz(t)


@pytest.mark.parametrize("gizli", [False, True])
def test_siparis_kendi_ana_alana_bakar_maskeyle_kirilmaz(api, gizli):
    # Sipariş 1 alıcısı ana tabloda ALICI-KARISIK, görünümde boş: "yalnız kendi" yine bulur, başkası bulamaz
    with gecici_kapsam(None, (), satinalmaci_gizli=gizli, siparis_kendi={"ALICI-KARISIK"}, tesis=SADECE_A1):
        assert _kimlikler("SELECT id FROM purchase_orders") == [1]
        assert _satir("SELECT buyer FROM purchase_orders WHERE id = 1") == (None,)
    with gecici_kapsam(None, (), satinalmaci_gizli=gizli, siparis_kendi={"ALICI-TEK"}, tesis=SADECE_A1):
        assert _kimlikler("SELECT id FROM purchase_orders") == [6]
        assert _satir("SELECT buyer FROM purchase_orders WHERE id = 6") == (None if gizli else "ALICI-TEK",)
    with gecici_kapsam(None, (), satinalmaci_gizli=gizli, siparis_kendi={"BASKASI"}, tesis=SADECE_A1):
        assert _kimlikler("SELECT id FROM purchase_orders") == []


def test_sutun_kurali_ikinci_kilit_ana_alana_bakar(api):
    # Görünüm ana alana bakar; ikinci kilit maskeli alana baksaydı karışık belge listeden sessizce düşerdi
    with gecici_kapsam(None, (("talep_eden", ("TALEPCI-KARISIK",)),), tesis=SADECE_A1):
        conn = get_db()
        ss, sp = po_filter(None, None, alias="po", alanlar=())
        assert [r[0] for r in conn.execute(f"SELECT po.id FROM purchase_orders po WHERE 1=1 {ss}", sp)] == [1]
        ss, sp = po_filter(None, None, alias="r", alanlar=())
        assert [r[0] for r in conn.execute(f"SELECT r.id FROM requisitions r WHERE 1=1 {ss}", sp)] == [4]
        src, kp = talep_kaynagi(conn)
        assert {r[0] for r in conn.execute(f"SELECT t.id FROM {src} t", kp)} == {4}
        conn.close()


def test_kirilim_ve_ortalama_bos_kovaya_duser_sifir_yazmaz(api):
    with gecici_kapsam(None, tesis=SADECE_A1):
        conn = get_db()
        ort, n = conn.execute(f"SELECT AVG({cevirme_gun_sql()}), COUNT({cevirme_gun_sql()}) FROM purchase_orders po").fetchone()
        assert (ort, n) == (10, 1)                                        # sipariş 1 hesap dışı: 5 ya da 0 değil
        yontem = {r[0]: r[1] for r in conn.execute("SELECT payment_method, COUNT(*) FROM purchase_orders GROUP BY 1")}
        assert yontem == {None: 1, "HAVALE-TEK": 1}
        alici = {r[0]: r[1] for r in conn.execute(f"SELECT {BUYER_SQL}, COUNT(*) FROM purchase_orders po GROUP BY 1")}
        assert alici == {None: 1, "ALICI-TEK": 1}
        conn.close()


# ── Atanmamış gizli biti ─────────────────────────────────────────────────────────────────────────────────────────────
def test_atanmamis_gizli_biti_liste_dayanaginda_yalniz_true(api):
    iz = _a1(api)
    talep = iz.get("/api/talepler/", params={"page_size": 100})
    teklif = iz.get("/api/quotes/comparisons")
    assert talep.status_code == 200 and teklif.status_code == 200
    tasarruf = iz.get("/api/quotes/savings")
    ozet = iz.get("/api/quotes/summary")
    assert tasarruf.status_code == 200 and ozet.status_code == 200
    for yanit in (talep.json(), teklif.json(), tasarruf.json(), ozet.json()):
        assert yanit.get("kapsam_disi") is None
        assert yanit["basis"]["atanmamis_gizli"] is True
        assert not any("atanmamis" in k and k != "atanmamis_gizli" for k in yanit["basis"])     # sayı yok
    assert 3 not in {s["id"] for s in talep.json()["data"]}
    assert "RFQ-BOS" not in teklif.text


def test_atanmamis_gizli_atanmamis_acikta_ve_kisitsizda_yok(api):
    acik = _kisitli(api, "izle_acik", [A], tesisler=[A1],
                     tesis_firmalari=[{"company_id": A, "tum": False, "atanmamis": True}])[0]
    for c in (acik, api):
        assert "atanmamis_gizli" not in c.get("/api/talepler/", params={"page_size": 100}).json()["basis"]
        for url in ("/api/quotes/comparisons", "/api/quotes/savings", "/api/quotes/summary"):
            assert "atanmamis_gizli" not in c.get(url).json()["basis"]


def test_atanmamis_gizli_gizlenen_yoksa_ya_da_baska_firmada_yok(api, db_path):
    with gecici_kapsam(None, tesis=SADECE_A1):
        conn = get_db()
        assert tesis_atanmamis_gizli(conn, "teklif") == {"atanmamis_gizli": True}
        assert tesis_atanmamis_gizli(conn, "teklif", A) == {"atanmamis_gizli": True}
        assert tesis_atanmamis_gizli(conn, "teklif", B) == {}             # süzülen firmada kullanıcının tesisi yok
        conn.close()
    with gecici_kapsam({B}, tesis=SADECE_A1):                             # firma izni bite de kilit
        conn = get_db()
        assert tesis_atanmamis_gizli(conn, "talep") == {}
        conn.close()
    c = sqlite3.connect(db_path)
    c.execute("DELETE FROM quotes WHERE tesis_id IS NULL")
    # Kalan tesissiz talep başlıkları: yalnız karışık sayılmaz
    c.execute("UPDATE requisitions SET tesis_id = ? WHERE tesis_id IS NULL AND COALESCE(tesis_durumu, '') <> 'karisik'", (A2,))
    c.commit()
    c.close()
    with gecici_kapsam(None, tesis=SADECE_A1):
        conn = get_db()
        assert tesis_atanmamis_gizli(conn, "teklif") == {}
        assert tesis_atanmamis_gizli(conn, "talep") == {}
        conn.close()
