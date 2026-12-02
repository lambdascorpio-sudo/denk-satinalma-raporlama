"""Tur 77 tesis yetkisi çekirdeği (docs/tesis/SEMA-YETKI-TASARIMI.md D). Veri uydurmadır.

| sipariş | firma | kalemler (ürün, tutar @ tesis)   | not                            |
| 1       | A     | P1 100 @A1, P2 900000 @A2        | karışık: S1'in sınandığı belge |
| 2       | A     | P2 800000 @A2                    | A1 yetkilisine hiç görünmez    |
| 3       | A     | P3 700000 @boş                   | atanmamış                      |
| 4       | A     | kalemsiz                         | yalnız "atanmamış" açıkken     |
| 5       | B     | P1 600000 @B1                    | başka firma                    |
"""
import hashlib
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import yetki_profili as YP
from app.auth import KAPSAM_DISI_TESIS_NEDEN, TESIS_YETKISIZ, kapsam_disi, kapsam_disi_durumu
from app.database import (TesisKapsami, aktif_tesis, firma_gorunumleri_sql, gecici_kapsam, get_db, siparis_kisitli,
                          tesis_kapsami_ayarla)
from app.filters import po_filter
from app.services import tesis as T
from tests.test_firma_yetki_detektor import A, B, _giris, _izleyici_ac

A1, A2, B1 = 10, 11, 20
A2_ISARETLERI = ("URUNA2ADI", "URUN-A2-KOD", "TESISA2ADI", "900000", "800000", "UYD-2")
SADECE_A1 = TesisKapsami(frozenset({A1}), frozenset())
A1_ATANMAMIS = TesisKapsami(frozenset({A1}), frozenset({A}))


def _seed(db_path):
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO companies(id, code, name) VALUES ({A}, 'A01', 'Örnek Firma A'), ({B}, 'B02', 'Örnek Firma B');
        INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (1, 'TEDORTAK', '1111', 'UT'), (2, 'TEDA2', '2222', 'U2');
        INSERT INTO products(id, code, name, unit) VALUES (1, 'URUN-A1-KOD', 'URUNA1ADI', 'AD'),
            (2, 'URUN-A2-KOD', 'URUNA2ADI', 'AD'), (3, 'URUN-BOS-KOD', 'URUNBOSADI', 'AD');
        INSERT INTO tesisler(id, company_id, tesis_kodu, tesis_anahtari, aciklama) VALUES
            ({A1}, {A}, '01', '01', 'TESISA1ADI'), ({A2}, {A}, '02', '02', 'TESISA2ADI'), ({B1}, {B}, '01', '01', 'TESISB1ADI');
    """)
    for sid, firma, ted in ((1, A, 1), (2, A, 2), (3, A, 1), (4, A, 1), (5, B, 1)):
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_type, currency, "
                  "exchange_rate, source) VALUES(?, ?, ?, ?, '2025-03-01', 'PO001', 'TRY', 1.0, 'SA')",
                  (sid, f"UYD-{sid}", firma, ted))
    for sid, urun, tutar, tesis in ((1, 1, 100, A1), (1, 2, 900000, A2), (2, 2, 800000, A2), (3, 3, 700000, None),
                                    (5, 1, 600000, B1)):
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, "
                  "amount_incl_tax, tesis_id) VALUES(?, ?, 1, 'AD', ?, ?, ?, ?)", (sid, urun, tutar, tutar, tutar, tesis))
    for rid, firma, urun in ((1, A, 1), (2, A, 2), (3, A, 3), (4, A, 2), (5, A, 2)):
        c.execute("INSERT INTO requisitions(id, req_no, company_id, product_id, request_date) VALUES(?, ?, ?, ?, '2025-02-01')",
                  (rid, f"UYD-T{rid}", firma, urun))
    for rid, urun, tesis in ((1, 1, A1), (2, 2, A2), (3, 3, None), (4, 1, A1), (4, 2, A2), (5, 2, None)):
        c.execute("INSERT INTO requisition_items(requisition_id, product_id, tesis_id) VALUES(?, ?, ?)", (rid, urun, tesis))
    for rfq, firma, tesis in (("RFQ-A1", A, A1), ("RFQ-A2", A, A2), ("RFQ-BOS", A, None), ("RFQ-B1", B, B1)):
        c.execute("INSERT INTO quotes(rfq_no, supplier_id, company_id, product_id, price, quantity, currency, quote_date, "
                  "tesis_id) VALUES(?, 1, ?, 1, 10, 1, 'TRY', '2025-02-01', ?)", (rfq, firma, tesis))
    c.execute("INSERT INTO ledger_balances(supplier_id, company_id, cari_code, debt, credit, balance, currency, debt_tl, "
              "credit_tl, balance_tl, period) VALUES(1, ?, 'UYD-CARI', 1, 0, 1, 'TRY', 1, 0, 1, 'latest')", (A,))
    T.basliklari_turet(c, [1, 2, 3, 4, 5])
    T.basliklari_turet(c, [1, 2, 3, 4], "talep")
    # Talep 5: kalemi boş, başlığı başka tesise bağlı siparişten türemiş (P3 kaynağı)
    c.execute("UPDATE requisitions SET tesis_id = ?, tesis_kaynak = 'bagli_siparis' WHERE id = 5", (A2,))
    c.execute("UPDATE settings SET value = 'acik' WHERE key = 'tesis_boyutu'")
    c.commit()
    c.close()


@pytest.fixture
def api(admin_client, db_path):
    _seed(db_path)
    return admin_client


def _profil_id(admin, uid):
    return next(x for x in admin.get("/api/auth/users").json() if x["id"] == uid)["profil"]["id"]


def _govde(admin, pid, **ek):
    p = admin.get(f"/api/auth/profiller/{pid}").json()
    return {"ad": p["ad"], "aciklama": p.get("aciklama"), "tum_firmalar": p["tum_firmalar"],
            "firmalar": [f["id"] for f in p["firmalar"]],
            "kurallar": [{"field": k["field"], "values": [v["value"] for v in k["values"]]} for k in p["kurallar"]],
            "ekranlar": list(p["ekranlar"]) + list(p["ozel_anahtarlar"]), **ek}


def _kisitli(admin, ad, firmalar, **tesis):
    uid = _izleyici_ac(admin, ad, firmalar)
    pid = _profil_id(admin, uid)
    r = admin.put(f"/api/auth/profiller/{pid}", json=_govde(admin, pid, tum_tesisler=False, **tesis))
    assert r.status_code == 200, r.text
    from app.main import app
    iz = TestClient(app)
    _giris(iz, ad, "Gecici-1234", "Kisitli-Sifre-2026")
    return iz, uid, pid


def _kimlikler(sql):
    conn = get_db()
    try:
        return sorted(r[0] for r in conn.execute(sql))
    finally:
        conn.close()


# ── Kapsam yokken: görünüm metinleri birebir ─────────────────────────────────────────────────────────────────────────

def test_kapsam_yokken_gorunum_metni_birebir():
    assert firma_gorunumleri_sql(None) == firma_gorunumleri_sql(None, (), None, None)
    assert len(firma_gorunumleri_sql(None)) == 2     # yalnız firma + tesis ad görünümü
    g = firma_gorunumleri_sql({2, 1})
    assert g == firma_gorunumleri_sql({1, 2}, (), None, None)
    bekle = {
        "tesisler": " WHERE t.company_id IN (1,2)",
        "purchase_orders": "CREATE TEMP VIEW purchase_orders AS SELECT x.* FROM main.purchase_orders x WHERE +x.company_id IN (1,2)",
        "order_items": "CREATE TEMP VIEW order_items AS SELECT * FROM main.order_items WHERE order_id IN "
                       "(SELECT x.id FROM main.purchase_orders x WHERE x.company_id IN (1,2))",
        "requisitions": "CREATE TEMP VIEW requisitions AS SELECT x.* FROM main.requisitions x WHERE x.company_id IN (1,2)",
        "requisition_items": "CREATE TEMP VIEW requisition_items AS SELECT * FROM main.requisition_items WHERE requisition_id "
                             "IN (SELECT x.id FROM main.requisitions x WHERE x.company_id IN (1,2))",
        "quotes": "CREATE TEMP VIEW quotes AS SELECT x.* FROM main.quotes x WHERE x.company_id IN (1,2)",
        "ledger_balances": "CREATE TEMP VIEW ledger_balances AS SELECT x.* FROM main.ledger_balances x WHERE x.company_id IN (1,2)",
        "products": "CREATE TEMP VIEW products AS SELECT * FROM main.products WHERE id IN ("
                    " SELECT product_id FROM main.order_items WHERE order_id IN (SELECT x.id FROM main.purchase_orders x WHERE x.company_id IN (1,2))"
                    " UNION SELECT x.product_id FROM main.quotes x WHERE x.company_id IN (1,2)"
                    " UNION SELECT x.product_id FROM main.requisitions x WHERE x.company_id IN (1,2)"
                    " UNION SELECT ri.product_id FROM main.requisition_items ri WHERE ri.requisition_id IN ("
                    "SELECT x.id FROM main.requisitions x WHERE x.company_id IN (1,2)))",
    }
    assert g[1].endswith(bekle.pop("tesisler"))
    for metin in bekle.values():
        assert metin in g
    # Sütun kuralı + "yalnız kendi" ile de tesis=None aynı metni üretir
    k = (("evrak_tipi", ("PO",)),)
    assert firma_gorunumleri_sql({1}, k, frozenset({"ad"})) == firma_gorunumleri_sql({1}, k, frozenset({"ad"}), None)


def test_kisitli_gorunumde_sabitler_int_e_zorlanir():
    metin = " ".join(firma_gorunumleri_sql(None, (), None, (["10"], ["1"])))
    assert "tesis_id IN (10)" in metin and "company_id IN (1)" in metin
    with pytest.raises(ValueError):
        firma_gorunumleri_sql(None, (), None, (["10) OR (1=1"], []))


# ── S1=A: karışık sipariş ────────────────────────────────────────────────────────────────────────────────────────────

def test_s1_gorunumler_yalniz_kendi_kalemi(api):
    with gecici_kapsam(None, tesis=SADECE_A1):
        assert _kimlikler("SELECT id FROM purchase_orders") == [1]
        assert _kimlikler("SELECT product_id FROM order_items") == [1]
        assert _kimlikler("SELECT id FROM products") == [1]
        assert _kimlikler("SELECT id FROM suppliers") == [1]      # başlıktaki tedarikçi görünür, yalnız A-2'deki görünmez
        assert _kimlikler("SELECT id FROM tesisler") == [A1]
        assert _kimlikler("SELECT id FROM ledger_balances") == []
        assert _kimlikler("SELECT id FROM companies") == [A, B]   # firma izni belirler
        conn = get_db()
        try:
            assert conn.execute("SELECT SUM(amount_excl_tax), COUNT(*) FROM order_items").fetchone()[:] == (100, 1)
            bas = conn.execute("SELECT tesis_id, tesis_durumu FROM purchase_orders WHERE id = 1").fetchone()
            assert (bas[0], bas[1]) == (None, "karisik")          # başlık başka tesis kimliği taşımaz
        finally:
            conn.close()


def test_s1_api_a2_hicbir_yanitta_yok(api):
    iz, _uid, _pid = _kisitli(api, "izle_a1", [A], tesisler=[A1], tesis_firmalari=[])
    liste = iz.get("/api/orders/")
    detay = iz.get("/api/orders/1")
    kpi = iz.get("/api/analytics/kpis")
    tesisler = iz.get("/api/analytics/tesisler")
    for r in (liste, detay, kpi, tesisler):
        assert r.status_code == 200, r.text
        for isaret in A2_ISARETLERI:
            assert isaret not in r.text, (r.url, isaret)
    assert "UYD-1" in detay.text and "TEDORTAK" in detay.text      # numara ve tedarikçi görünür
    assert "URUNA1ADI" in detay.text
    assert iz.get("/api/orders/2").status_code == 404              # A-2'ye özgü sipariş var olmayanla aynı
    assert iz.get("/api/orders/99999").status_code == 404


def test_po_filter_ikinci_kilit_ana_tablo_uzerinde(api):
    conn = get_db()
    try:
        flt, prm = po_filter(alias="po", izinli=None, sutun=(), alanlar=(), secim=None, tesis=SADECE_A1)
        assert sorted(r[0] for r in conn.execute(f"SELECT po.id FROM main.purchase_orders po WHERE 1 {flt}", prm)) == [1]
        flt, prm = po_filter(alias="po", izinli=None, sutun=(), alanlar=(), secim=None, tesis=SADECE_A1, kalem="oi")
        assert conn.execute(f"SELECT SUM(oi.amount_excl_tax) FROM main.purchase_orders po JOIN main.order_items oi "
                            f"ON oi.order_id = po.id WHERE 1 {flt}", prm).fetchone()[0] == 100
        # Kalemsiz sipariş (LEFT JOIN boş satırı) yalnız "atanmamış" açıkken
        sql = "SELECT DISTINCT po.id FROM main.purchase_orders po LEFT JOIN main.order_items oi ON oi.order_id = po.id WHERE 1 "
        flt, prm = po_filter(alias="po", izinli=None, sutun=(), alanlar=(), secim=None, tesis=SADECE_A1, kalem="oi")
        assert sorted(r[0] for r in conn.execute(sql + flt, prm)) == [1]
        flt, prm = po_filter(alias="po", izinli=None, sutun=(), alanlar=(), secim=None, tesis=A1_ATANMAMIS, kalem="oi")
        assert sorted(r[0] for r in conn.execute(sql + flt, prm)) == [1, 3, 4]
        # Boş kapsam hiçbir şey; kapsam yok = ek yok; değer metne gömülmez
        flt, prm = po_filter(alias="po", izinli=None, sutun=(), alanlar=(), secim=None,
                             tesis=TesisKapsami(frozenset(), frozenset()))
        assert flt == " AND 0" and prm == []
        assert po_filter(alias="po", izinli=None, sutun=(), alanlar=(), secim=None, tesis=None) == ("", [])
        flt, prm = po_filter(alias="po", izinli=None, sutun=(), alanlar=(), secim=None, tesis=SADECE_A1)
        assert str(A1) not in flt and prm == [A1]
    finally:
        conn.close()


def test_atanmamis_acikken_kalemsiz_ve_bos_kalem_gorunur(api):
    with gecici_kapsam(None, tesis=A1_ATANMAMIS):
        assert _kimlikler("SELECT id FROM purchase_orders") == [1, 3, 4]
        assert _kimlikler("SELECT product_id FROM order_items") == [1, 3]


# ── S2=A: tesisi atanmamış teklif ve talep ───────────────────────────────────────────────────────────────────────────

def _rfq():
    conn = get_db()
    try:
        return sorted(r[0] for r in conn.execute("SELECT rfq_no FROM quotes"))
    finally:
        conn.close()


def test_s2_atanmamis_teklif_talep_kapali_profilde_acilir(api):
    with gecici_kapsam(None, tesis=SADECE_A1):
        assert _rfq() == ["RFQ-A1"]
        assert _kimlikler("SELECT id FROM requisitions") == [1, 4]      # 4: A1 + A2 karışık (S1=A)
    with gecici_kapsam(None, tesis=A1_ATANMAMIS):
        assert _rfq() == ["RFQ-A1", "RFQ-BOS"]
        assert 3 in _kimlikler("SELECT id FROM requisitions")


def test_s2_tesis_bilgisi_yoksa_kapsam_disi_der(api, db_path):
    c = sqlite3.connect(db_path)
    c.execute("UPDATE quotes SET tesis_id = NULL")
    c.execute("UPDATE requisitions SET tesis_id = NULL, tesis_durumu = NULL, tesis_kaynak = NULL")
    c.commit()
    c.close()
    with gecici_kapsam(None, tesis=SADECE_A1):
        assert set(kapsam_disi()) == {"teklif", "talep", "cari"}
        assert kapsam_disi_durumu("teklif")["neden"] == KAPSAM_DISI_TESIS_NEDEN["teklif"]
        assert "tesis bilgisi yok" in kapsam_disi_durumu("talep")["neden"]
    with gecici_kapsam(None, tesis=A1_ATANMAMIS):          # profilde açıldı: görür
        assert kapsam_disi() == ("cari",)
    with gecici_kapsam(None):
        assert kapsam_disi() == () and kapsam_disi_durumu("cari") is None


def test_tesis_kisitinda_cari_hep_kapsam_disi_teklif_degil(api):
    with gecici_kapsam(None, tesis=SADECE_A1):
        assert kapsam_disi() == ("cari",)
        assert "tesis" in kapsam_disi_durumu("cari")["neden"]


def test_karisik_talep_baslik_baska_tesis_verisi_tasimaz(api):
    # Talep 4: A1 + A2 karışık, başlık ürünü P2 (A-2). S1=A: A1 yetkilisi başlığı görür, başlık ürünü boş, kendi kalemini görür.
    with gecici_kapsam(None, tesis=A1_ATANMAMIS):
        assert 4 in _kimlikler("SELECT id FROM requisitions")
        conn = get_db()
        try:
            assert conn.execute("SELECT product_id FROM requisitions WHERE id = 4").fetchone()[0] is None
            assert [r[0] for r in conn.execute("SELECT tesis_id FROM requisition_items WHERE requisition_id = 4")] == [A1]
        finally:
            conn.close()
        assert 2 not in _kimlikler("SELECT id FROM products")
    # Firmanın tüm tesisleri açık: bütün talep görünür
    with gecici_kapsam(None, tesis=TesisKapsami(frozenset({A1, A2}), frozenset({A}))):
        assert 4 in _kimlikler("SELECT id FROM requisitions")


def test_baska_tesisin_bos_kalemi_atanmamis_sayilmaz(api):
    # Talep 5: başlık A2, kalem boş. "Atanmamış" açık A1 yetkilisi bu kalemi görmez; A2 yetkilisi görür.
    with gecici_kapsam(None, tesis=A1_ATANMAMIS):
        assert 5 not in _kimlikler("SELECT requisition_id FROM requisition_items")
    with gecici_kapsam(None, tesis=TesisKapsami(frozenset({A2}), frozenset())):
        assert 5 in _kimlikler("SELECT requisition_id FROM requisition_items")


# ── Fail-closed ──────────────────────────────────────────────────────────────────────────────────────────────────────

def test_fail_closed_bos_kapsam_hicbir_kayit(api):
    with gecici_kapsam(None, tesis=TesisKapsami(frozenset(), frozenset())):
        for t in ("purchase_orders", "order_items", "quotes", "requisitions", "requisition_items", "ledger_balances",
                  "suppliers", "products", "tesisler"):
            assert _kimlikler(f"SELECT 1 FROM {t}") == [], t


def test_fail_closed_derleme(api, db_path):
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    pid = c.execute("INSERT INTO access_profiles(name, tum_firmalar, tum_tesisler) VALUES('uyd-p', 0, 0)").lastrowid
    # Satır yok: hiçbir şey
    assert YP.tesis_kapsami_derle(c, pid, 0, frozenset({A, B})) == (frozenset(), frozenset())
    # Satırı yalnız A'da: B'de hiçbir şey; tum=1 yeni tesisi kendiliğinden kapsar ve atanmamışı da açar
    c.execute("INSERT INTO access_profile_tesisler(profile_id, tesis_id) VALUES(?, ?)", (pid, A1))
    assert YP.tesis_kapsami_derle(c, pid, 0, frozenset({A, B})) == (frozenset({A1}), frozenset())
    c.execute("INSERT INTO access_profile_tesis_firmalari(profile_id, company_id, tum, atanmamis) VALUES(?, ?, 1, 0)", (pid, B))
    assert YP.tesis_kapsami_derle(c, pid, 0, frozenset({A, B})) == (frozenset({A1, B1}), frozenset({B}))
    # Firma çıkarılınca satır etkisiz: kapsam genişlemez
    assert YP.tesis_kapsami_derle(c, pid, 0, frozenset({A})) == (frozenset({A1}), frozenset())
    assert YP.tesis_kapsami_derle(c, pid, 0, frozenset()) == (frozenset(), frozenset())
    # tum_tesisler: None
    assert YP.tesis_kapsami_derle(c, pid, 1, frozenset({A})) is None
    c.close()


def test_api_bos_kisit_hicbir_siparis(api):
    iz, _u, _p = _kisitli(api, "izle_bos", [A])
    r = iz.get("/api/orders/")
    assert r.status_code == 200, r.text
    assert "UYD-" not in r.text
    assert json.loads(r.headers["X-Veri-Yetkisi"])["tesis"] is True


def test_yonetici_ve_kisitsiz_etkilenmez(api):
    assert "TEDA2" in api.get("/api/orders/").text
    uid = _izleyici_ac(api, "izle_tam", [A])
    from app.main import app
    iz = TestClient(app)
    _giris(iz, "izle_tam", "Gecici-1234", "Kisitli-Sifre-2026")
    r = iz.get("/api/orders/")
    assert "TEDA2" in r.text and "X-Veri-Yetkisi" not in r.headers
    assert api.get(f"/api/auth/profiller/{_profil_id(api, uid)}").json()["tum_tesisler"] is True


# ── 403 ──────────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_f_tesis_goruunur_kume_disi_ve_olmayan_ayni_403(api):
    iz, _u, _p = _kisitli(api, "izle_403", [A], tesisler=[A1], tesis_firmalari=[])
    assert iz.get("/api/analytics/kpis", params={"f": f"tesis:{A1}"}).status_code == 200
    gorunmez, yok = [iz.get("/api/analytics/kpis", params={"f": f"tesis:{t}"}) for t in (A2, 99999)]
    baska_firma = iz.get("/api/analytics/kpis", params={"f": f"tesis:{B1}"})
    for r in (gorunmez, yok, baska_firma):
        assert r.status_code == 403, r.text
        assert r.json()["detail"] == TESIS_YETKISIZ
    assert gorunmez.text == yok.text                       # varlık sızmaz
    assert iz.get("/api/analytics/kpis", params={"f": "tesis:01"}).status_code == 400     # çıplak kod kimlik değil


def test_firma_kisitli_kullanici_baska_firma_tesisinde_403(api):
    _izleyici_ac(api, "izle_firma", [A])
    from app.main import app
    iz = TestClient(app)
    _giris(iz, "izle_firma", "Gecici-1234", "Kisitli-Sifre-2026")
    assert iz.get("/api/analytics/kpis", params={"f": f"tesis:{B1}"}).status_code == 403
    assert iz.get("/api/analytics/kpis", params={"f": f"tesis:{A2}"}).status_code == 200


def test_kisitsiz_kullanicida_tesis_denetimi_yok(api):
    assert api.get("/api/analytics/kpis", params={"f": "tesis:99999"}).status_code == 200


# ── Profil API ───────────────────────────────────────────────────────────────────────────────────────────────────────

def _yeni(admin, **ek):
    return admin.post("/api/auth/profiller", json={"ad": ek.pop("ad", "Uyd Profil"), "aciklama": None, "tum_firmalar": False,
                                                   "firmalar": ek.pop("firmalar", [A]), "kurallar": [],
                                                   "ekranlar": ["ozet"], **ek})


def test_post_yoksa_tum_tesisler_varsayilan(api):
    j = _yeni(api).json()
    assert (j["tum_tesisler"], j["tesisler"], j["tesis_firmalari"]) == (True, [], [])


def test_post_kisit_ve_firmasi_olmayan_tesis_400(api):
    assert _yeni(api, tum_tesisler=False, tesisler=[B1]).status_code == 400
    assert _yeni(api, tum_tesisler=False, tesisler=[99999]).status_code == 400
    assert _yeni(api, tum_tesisler=False, tesis_firmalari=[{"company_id": B, "tum": True}]).status_code == 400
    assert _yeni(api, tum_tesisler="hayir").status_code == 400
    assert _yeni(api, tum_tesisler=False, tesisler=["10"]).status_code == 400
    # Kısıt listesi tum_tesisler'siz gelirse sessizce kısıtsız kalmaz
    assert _yeni(api, tesisler=[A1]).status_code == 400
    r = _yeni(api, tum_tesisler=False, tesisler=[A1], tesis_firmalari=[{"company_id": A, "tum": False, "atanmamis": True}])
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["tum_tesisler"] is False
    assert [t["id"] for t in j["tesisler"]] == [A1] and j["tesisler"][0]["ad"] == "TESISA1ADI"
    assert j["tesis_firmalari"] == [{"company_id": A, "tum": False, "atanmamis": True}]


def test_put_yoksa_mevcut_korunur(api):
    pid = _yeni(api, tum_tesisler=False, tesisler=[A1]).json()["id"]
    r = api.put(f"/api/auth/profiller/{pid}", json=_govde(api, pid))         # eski istemci: tesis alanı yok
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["tum_tesisler"] is False and [t["id"] for t in j["tesisler"]] == [A1]
    # Kısıtsız profilde de korunur: PUT kısıtlamaz
    pid2 = _yeni(api, ad="Uyd Profil 2").json()["id"]
    assert api.put(f"/api/auth/profiller/{pid2}", json=_govde(api, pid2)).json()["tum_tesisler"] is True
    # Açıkça tümü: satırlar temizlenir
    j = api.put(f"/api/auth/profiller/{pid}", json=_govde(api, pid, tum_tesisler=True)).json()
    assert (j["tum_tesisler"], j["tesisler"]) == (True, [])


def test_firma_cikarilinca_kapsam_genislemez(api, db_path):
    pid = _yeni(api, tum_tesisler=False, firmalar=[A, B], tesisler=[A1, B1]).json()["id"]
    g = _govde(api, pid)
    g["firmalar"] = [B]
    r = api.put(f"/api/auth/profiller/{pid}", json=g)
    assert r.status_code == 200, r.text
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    e = YP.profil_etkin(c, pid)
    assert e.tesisler.ids == frozenset({B1})
    c.close()


def test_kopya_ve_ozel_kopya_kapsami_genisletmez(api, db_path):
    pid = _yeni(api, tum_tesisler=False, tesisler=[A1]).json()["id"]
    r = api.post(f"/api/auth/profiller/{pid}/kopyala", json={"ad": "Uyd Kopya"})
    assert r.status_code == 200, r.text
    assert r.json()["tum_tesisler"] is False and [t["id"] for t in r.json()["tesisler"]] == [A1]
    uid = _izleyici_ac(api, "izle_ozel")
    assert api.put(f"/api/auth/users/{uid}/profil", json={"profile_id": pid}).status_code == 200
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    yeni = YP.ozel_profili_hazirla(c, uid)
    c.commit()
    assert yeni != pid and YP.tesis_ayari_oku(c, yeni)["tum"] is False
    c.close()


def test_yonetici_profili_tesis_satiri_olsa_da_etkilenmez(api, db_path):
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    pid = YP.yerlesik_id(c, "yonetici")
    c.execute("UPDATE access_profiles SET tum_tesisler = 0 WHERE id = ?", (pid,))
    c.commit()
    assert YP.profil_etkin(c, pid).tesisler is None
    c.close()
    assert api.get(f"/api/auth/profiller/{pid}").json()["tum_tesisler"] is True


def test_yetki_devri_tesis_kisitli_profilde_acilmaz(api):
    devir = dict(tum_firmalar=True, firmalar=[], ekranlar=sorted(YP.YONETIM_DEVREDILIR) + ["kisi.satinalmaci_adi", "ozet"])
    assert _yeni(api, ad="Uyd Tam", **devir).status_code == 200                  # sınama gerçek: kısıtsızda aynı gövde geçer
    r = _yeni(api, ad="Uyd Kisitli", tum_tesisler=False, **devir)
    assert r.status_code == 400 and YP.TAM_KAPSAM_GEREKLI in r.json()["detail"]
    assert YP.tam_kapsam(None, (), False, frozenset({"kisi.satinalmaci_adi"}), YP.TESIS_KISITLI) is False


# ── Sürüm, bağlam ────────────────────────────────────────────────────────────────────────────────────────────────────

def test_surum_yalniz_kisitliyken_degisir():
    acik = frozenset({"ozet"})
    e = YP.Etkin(7, "p", "adli", False, frozenset({1}), (), acik)
    ham = json.dumps([7, False, [1], [], ["ozet"], False], ensure_ascii=True, separators=(",", ":"))
    assert e.surum() == hashlib.sha1(ham.encode()).hexdigest()[:12]          # eski biçim birebir
    k = YP.Etkin(7, "p", "adli", False, frozenset({1}), (), acik, tesisler=SADECE_A1)
    assert k.surum() != e.surum()
    assert k.surum() != YP.Etkin(7, "p", "adli", False, frozenset({1}), (), acik, tesisler=A1_ATANMAMIS).surum()
    assert YP.Etkin(7, "p", "y", True, None, (), acik, tesisler=SADECE_A1).tesisler is None


def test_baglam_siparis_kisitli_ve_gecici_kapsam():
    tesis_kapsami_ayarla(None)
    assert aktif_tesis() is None and siparis_kisitli() is False
    with gecici_kapsam(None, tesis=SADECE_A1):
        assert aktif_tesis() == SADECE_A1 and siparis_kisitli() is True
        with gecici_kapsam(None):                       # verilmezse korunur: kapsam kendiliğinden genişlemez
            assert aktif_tesis() == SADECE_A1
        with gecici_kapsam(None, tesis=None):           # yalnız bilerek
            assert aktif_tesis() is None
    assert aktif_tesis() is None


def test_satinalmaci_gizliyle_birlikte_kurulur(api):
    with gecici_kapsam({A}, satinalmaci_gizli=True, tesis=SADECE_A1):
        assert _kimlikler("SELECT id FROM purchase_orders") == [1]
        assert _kimlikler("SELECT product_id FROM order_items") == [1]
