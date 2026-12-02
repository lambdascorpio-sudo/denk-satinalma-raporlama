"""Tur 5 D — gelişmiş süzgeç (?f=) + kayıtlı görünümler.

Kurallar (mesaj5 "Kurallar"): alanlar arası VE, alan içinde VEYA; "(boş)" ayrı kova; firma yetkisi her
zaman üstte; SQL metnine kullanıcı metni girmez; liste = Excel; görünüm yetki taşımaz, yalnız sahibi siler.
"""
import io
import json
import sqlite3

import openpyxl
import pytest
from fastapi.testclient import TestClient

from tests.test_firma_yetki_detektor import _giris, _izleyici_ac

A, B = 1, 2


def _seed(db_path):
    """A: 5 sipariş (PO001×3, PO002×1, boş tip×1), B: 2 sipariş (PO002). Serbest alanlar: sipariş PROJE_KODU,
    kalem TESLIM_YERI. Kalem durumu: A1 OK, A2 Hiç+OK, A3 kalemsiz."""
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO companies(id, code, name) VALUES ({A}, 'A01', 'Firma A'), ({B}, 'B02', 'Firma B');
        INSERT INTO suppliers(id, name) VALUES (1, 'Ted A'), (2, 'Ted Ortak'), (3, 'Ted B');
        INSERT INTO product_categories(id, name) VALUES (1, 'Kat 1');
        INSERT INTO products(id, code, name, category_id) VALUES (1, 'U1', 'Urun 1', 1), (2, 'U2', 'Urun 2', NULL);
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_type,
                                    payment_method, currency, exchange_rate, extra) VALUES
            (1, 'A-1', {A}, 1, '2026-01-10', 'PO001', 'Havale', 'TRY', 1.0, '{{"proje_kodu":"P-1"}}'),
            (2, 'A-2', {A}, 2, '2026-02-10', 'PO001', 'Peşin',  'USD', 30.0, '{{"proje_kodu":"P-2"}}'),
            (3, 'A-3', {A}, 1, '2026-03-10', 'PO001', 'Havale', '',    1.0, NULL),
            (4, 'A-4', {A}, 2, '2026-04-10', 'PO002', 'Havale', 'TL',  1.0, '{{"proje_kodu":"P-1"}}'),
            (5, 'A-5', {A}, 1, '2025-05-10', '  ',    NULL,     'TRY', 1.0, NULL),
            (6, 'B-1', {B}, 3, '2026-01-10', 'PO002', 'Havale', 'TRY', 1.0, '{{"proje_kodu":"P-B"}}'),
            (7, 'B-2', {B}, 2, '2026-02-10', 'PO002', 'Peşin',  'TRY', 1.0, NULL);
        INSERT INTO order_items(id, order_id, product_id, amount_excl_tax, delivery_status, unit, extra) VALUES
            (1, 1, 1, 100, 'OK',  'AD', '{{"teslim_yeri":"Depo 1"}}'),
            (2, 2, 1, 200, 'Hiç', 'AD', '{{"teslim_yeri":"Depo 2"}}'),
            (3, 2, 2, 300, 'OK',  NULL, NULL),
            (4, 4, 2, 400, NULL,  'KG', NULL),
            (5, 5, 1, 500, 'OK',  'AD', NULL),
            (6, 6, 1, 900, 'OK',  'AD', '{{"teslim_yeri":"Depo B"}}'),
            (7, 7, 1, 950, 'Hiç', 'AD', NULL);
        INSERT INTO field_registry(key, label, entity, source) VALUES
            ('proje_kodu', 'PROJE_KODU', 'purchase_orders', 'serbest'),
            ('teslim_yeri', 'TESLIM_YERI', 'order_items', 'serbest');
    """)
    c.commit()
    c.close()


@pytest.fixture
def ac(admin_client, db_path):
    _seed(db_path)
    return admin_client


def _ids(client, **params):
    r = client.get("/api/orders/", params={**params, "page_size": 1000})
    assert r.status_code == 200, r.text
    return sorted(d["id"] for d in r.json()["data"])


def _n(client, f=None, **params):
    r = client.get("/api/filters/count", params={**params, **({"f": f} if f is not None else {})})
    assert r.status_code == 200, r.text
    return r.json()["orders"]


# ── VE / VEYA / (boş) ───────────────────────────────────────────────────────────

def test_alan_icinde_veya_alanlar_arasi_ve(ac):
    assert _ids(ac, f="evrak_tipi:PO002") == [4, 6, 7]
    assert _ids(ac, f="evrak_tipi:PO001|PO002") == [1, 2, 3, 4, 6, 7]
    # aynı alan iki f ile de VEYA (birleşir)
    assert _ids(ac, f=["evrak_tipi:PO001", "evrak_tipi:PO002"]) == [1, 2, 3, 4, 6, 7]
    # alanlar arası VE
    assert _ids(ac, f=["evrak_tipi:PO002", "odeme_yontemi:Peşin"]) == [7]
    assert _ids(ac, f=["evrak_tipi:PO002", "odeme_yontemi:Peşin"], company_id=A) == []
    assert _ids(ac, f=["evrak_tipi:PO001|PO002", "odeme_yontemi:Havale"], year=2026) == [1, 3, 4, 6]


def test_bos_kovasi_ayri_ve_bosluk_metni_bos_sayilir(ac):
    assert _ids(ac, f="evrak_tipi:") == [5]                     # '  ' tip → boş
    assert _ids(ac, f="evrak_tipi:PO002|") == [4, 5, 6, 7]      # değer VEYA boş
    assert _ids(ac, f="odeme_yontemi:") == [5]                  # NULL → boş
    # para birimi kur kuralıyla normalleşir: '' / TRY / TL → TL; boş kovası YOK (hepsi TL sayılır)
    assert _ids(ac, f="para_birimi:TL") == [1, 3, 4, 5, 6, 7]
    assert _ids(ac, f="para_birimi:USD") == [2]
    assert _ids(ac, f="para_birimi:") == []


def test_serbest_alan_siparis_ve_kalem(ac):
    assert _ids(ac, f="alan:proje_kodu:P-1") == [1, 4]
    assert _ids(ac, f="alan:proje_kodu:") == [3, 5, 7]
    assert _ids(ac, f="alan:teslim_yeri:Depo 2") == [2]
    # kalem alanı: eşleşen kalemi olan sipariş (EXISTS) + kalemsiz sipariş (3) "(boş)" kovasında
    assert _ids(ac, f="alan:teslim_yeri:") == [2, 3, 4, 5, 7]
    assert _ids(ac, f="teslim_durumu:Hiç") == [2, 7]
    assert _ids(ac, f="teslim_durumu:") == [3, 4]
    assert _ids(ac, f="kategori:1") == [1, 2, 5, 6, 7]
    assert _ids(ac, f="tedarikci:2") == [2, 4, 7]
    assert _ids(ac, f="firma_kodu:B02") == [6, 7]


def test_kacisli_boru_degeri(ac, db_path):
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET order_type = 'X|Y' WHERE id = 3")
    c.commit(); c.close()
    from app.filters import deger_kacir
    assert _ids(ac, f="evrak_tipi:" + deger_kacir("X|Y")) == [3]
    assert _ids(ac, f="evrak_tipi:X|Y") == []                   # kaçışsız: iki ayrı değer


def test_po_filter_kullanan_analiz_ucu_suzgeci_alir(ac):
    tum = ac.get("/api/analytics/kpis", params={"year": 2026}).json()
    suz = ac.get("/api/analytics/kpis", params={"year": 2026, "f": "evrak_tipi:PO002"}).json()
    assert tum["order_count"] == 6 and suz["order_count"] == 3
    assert ac.get("/api/analytics/kpis", params={"f": "evrak_tipi:YOK"}).json()["order_count"] == 0


# ── Beyaz liste / SQL enjeksiyonu ─────────────────────────────────────────────

@pytest.mark.parametrize("f", [
    "order_no:A-1", "company_id:1", "po.id:1", "evrak_tipi", "yok_alan:1", "alan:yok_anahtar:1",
    "alan:PROJE_KODU:P-1", "alan:q:1", "Evrak_tipi:PO001",
    "evrak_tipi') OR 1=1 --:x", "evrak_tipi;DROP TABLE users:x", "alan:proje_kodu\") --:x",
    "alan:x' OR '1'='1:y", "tedarikci:1 OR 1=1", "tedarikci:abc", "kategori:1)--",
])
def test_bilinmeyen_alan_ve_enjeksiyon_alan_adinda_400(ac, f):
    r = ac.get("/api/orders/", params={"f": f})
    assert r.status_code == 400, (f, r.status_code, r.text)
    assert "users" not in r.text.lower() or "süzgeç" in r.text.lower()
    assert ac.get("/api/analytics/kpis", params={"f": f}).status_code == 400


@pytest.mark.parametrize("deger", ["x' OR '1'='1", "PO001') OR 1=1 --", "'; DROP TABLE purchase_orders; --",
                                   "\") OR 1=1 --", "%", "_", "*"])
def test_degerde_enjeksiyon_guvenli(ac, db_path, deger):
    for alan in ("evrak_tipi", "alan:proje_kodu", "alan:teslim_yeri", "firma_kodu"):
        assert _ids(ac, f=f"{alan}:{deger}") == []              # birebir karşılaştırma: hiçbir şey eşleşmez
        assert _n(ac, f=f"{alan}:{deger}") == 0
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT COUNT(*) FROM purchase_orders").fetchone()[0] == 7
    assert c.execute("SELECT COUNT(*) FROM users").fetchone()[0] >= 1
    c.close()


def test_sinirlar_400(ac):
    assert ac.get("/api/orders/", params={"f": ["evrak_tipi:PO001"] * 21}).status_code == 400
    assert ac.get("/api/orders/", params={"f": "evrak_tipi:" + "|".join(["a"] * 201)}).status_code == 400
    assert ac.get("/api/orders/", params={"f": "evrak_tipi:" + "a" * 201}).status_code == 400


def test_sql_metnine_kullanici_metni_girmez():
    """Birim: üretilen SQL metni kullanıcı değerini içermez; değerler yalnız parametrede."""
    from app.filters import AlanSuzgeci, alan_suzgec_sql
    s = [AlanSuzgeci("evrak_tipi", ("GIZLI'--",), True, "siparis"),
         AlanSuzgeci("alan:proje_kodu", ("P'1",), False, "siparis", "purchase_orders"),
         AlanSuzgeci("alan:teslim_yeri", ("D)",), True, "kalem", "order_items")]
    sql, params = alan_suzgec_sql(s)
    assert "GIZLI" not in sql and "P'1" not in sql and "D)" not in sql and "proje_kodu" not in sql
    assert "GIZLI'--" in params and "P'1" in params and '$."proje_kodu"' in params
    assert sql.count("?") == len(params)


# ── Firma yetkisi süzgeçle aşılamaz ───────────────────────────────────────────

@pytest.fixture
def kisitli(ac):
    _izleyici_ac(ac, "izle_a", [A])
    from app.main import app
    iz = TestClient(app)
    _giris(iz, "izle_a", "Gecici-1234", "Izleyici-A-2026")
    return iz


def test_kisitli_kullanici_baska_firma_degeriyle_hicbir_sey_goremez(ac, kisitli):
    assert _ids(kisitli, f="firma_kodu:B02") == []
    assert _ids(kisitli, f="tedarikci:3") == []
    assert _ids(kisitli, f="evrak_tipi:PO002") == [4]              # B'nin PO002'leri yok
    assert _n(kisitli, f="evrak_tipi:PO002") == 1
    assert kisitli.get("/api/orders/", params={"company_id": B, "f": "evrak_tipi:PO002"}).status_code == 403
    assert kisitli.get("/api/filters/count", params={"company_id": B}).status_code == 403
    assert kisitli.get("/api/analytics/kpis", params={"f": "firma_kodu:B02"}).json()["order_count"] == 0
    # değer listesinde B'nin firma kodu / tedarikçisi / serbest değeri YOK; sayılar A kapsamında
    fk = kisitli.get("/api/filters/values", params={"field": "firma_kodu"}).json()
    assert [v["value"] for v in fk["values"]] == ["A01"] and fk["total"] == 5
    td = kisitli.get("/api/filters/values", params={"field": "tedarikci"}).json()
    assert {v["label"] for v in td["values"]} == {"Ted A", "Ted Ortak"}
    pk = kisitli.get("/api/filters/values", params={"field": "alan:proje_kodu"}).json()
    assert "P-B" not in {v["value"] for v in pk["values"]}
    # yönetici aynı süzgeçle B'yi görür (test körleşmemiş)
    assert _ids(ac, f="firma_kodu:B02") == [6, 7]


def test_kisitli_kullanici_yalniz_b_de_dolu_serbest_alani_kullanamaz(ac, kisitli, db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO field_registry(key, label, entity, source) VALUES ('b_ozel', 'B OZEL', 'purchase_orders', 'serbest')")
    c.execute("""UPDATE purchase_orders SET extra = '{"b_ozel":"gizli"}' WHERE id = 7""")
    c.commit(); c.close()
    r = kisitli.get("/api/orders/", params={"f": "alan:b_ozel:gizli"})
    assert r.status_code == 400 and "gizli" not in r.text          # alan A kapsamında yok (varlığı sızmaz)
    assert r.json() == kisitli.get("/api/orders/", params={"f": "alan:hic_yok:gizli"}).json()
    assert "B OZEL" not in {f["label"] for f in kisitli.get("/api/filters/fields").json()["fields"]}
    assert _ids(ac, f="alan:b_ozel:gizli") == [7]


# ── Liste = Excel (süzgeçli varyant) ──────────────────────────────────────────

@pytest.mark.parametrize("params", [
    {"f": "evrak_tipi:PO002"}, {"f": ["evrak_tipi:PO001|PO002", "odeme_yontemi:Havale"]},
    {"f": "alan:teslim_yeri:"}, {"f": "teslim_durumu:Hiç", "year": 2026}, {"f": "evrak_tipi:YOK"},
])
def test_excel_suzgeci_tasir_liste_ile_ayni(ac, params):
    lst = ac.get("/api/orders/", params={**params, "page_size": 1000}).json()
    r = ac.get("/api/export/orders.xlsx", params=params)
    assert r.status_code == 200, r.text
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    rows = list(wb["Siparişler"].iter_rows(values_only=True))[1:]
    assert [x[0] for x in rows] == [d["order_no"] for d in lst["data"]]
    dayanak = {x[0]: x[1] for x in wb["Dayanak"].iter_rows(values_only=True)}
    assert any(str(k).startswith("Filtre: süzgeç:") for k in dayanak)   # süzgeç dosyada adıyla


def test_kalem_excel_ve_listesi_suzgecli_ayni(ac):
    p = {"f": "evrak_tipi:PO002"}
    lst = ac.get("/api/orders/items", params={**p, "limit": 500}).json()
    ids = sorted(r["item_id"] for r in lst["data"])
    assert ids == [4, 6, 7]
    wb = openpyxl.load_workbook(io.BytesIO(ac.get("/api/export/order-items.xlsx", params=p).content))
    assert len(list(wb["Kalemler"].iter_rows(values_only=True))) - 1 == 3


# ── Alan / değer / sayı uçları ─────────────────────────────────────────────────

def test_alan_listesi_dolu_yuzde_ve_bos_alan_gizli(ac):
    body = ac.get("/api/filters/fields").json()
    by = {f["field"]: f for f in body["fields"]}
    assert by["evrak_tipi"]["distinct_values"] == 2 and by["evrak_tipi"]["total"] == 7
    assert by["evrak_tipi"]["filled"] == 6 and by["evrak_tipi"]["group"] == "taninan"
    assert by["alan:proje_kodu"]["group"] == "serbest" and by["alan:proje_kodu"]["distinct_values"] == 3
    assert by["alan:teslim_yeri"]["level"] == "kalem"
    assert "talep_eden" not in by and {"field": "talep_eden", "label": "Talep eden"} in body["hidden_empty"]
    y = {f["field"]: f for f in ac.get("/api/filters/fields", params={"year": 2025}).json()["fields"]}
    assert "evrak_tipi" not in y                                              # 2025'te tip hep boş


def test_deger_listesi_diger_suzgeclerle_sayilir_kendi_suzgeci_daraltmaz(ac):
    v = ac.get("/api/filters/values", params={"field": "evrak_tipi", "f": "evrak_tipi:PO002"}).json()
    assert {x["value"]: x["count"] for x in v["values"]} == {"PO001": 3, "PO002": 3}
    assert v["empty"]["count"] == 1 and v["total"] == 7
    v = ac.get("/api/filters/values", params={"field": "evrak_tipi", "f": "odeme_yontemi:Havale"}).json()
    assert {x["value"]: x["count"] for x in v["values"]} == {"PO001": 2, "PO002": 2}
    assert v["empty"]["count"] == 0 and v["total"] == 4
    assert v["basis"]["other_filters"][0]["field"] == "odeme_yontemi"
    t = ac.get("/api/filters/values", params={"field": "tedarikci", "company_id": A}).json()
    assert {x["label"]: x["count"] for x in t["values"]} == {"Ted A": 3, "Ted Ortak": 2}


def test_baskin_deger_notu(ac, db_path):
    c = sqlite3.connect(db_path)
    c.executemany("INSERT INTO purchase_orders(order_no, company_id, approval_date, order_type) VALUES (?,?,?,?)",
                  [(f"X-{i}", A, "2026-06-01", "PO001") for i in range(40)])
    c.commit(); c.close()
    v = ac.get("/api/filters/values", params={"field": "evrak_tipi"}).json()
    assert v["dominant"]["value"] == "PO001" and v["dominant"]["share"] >= 0.9
    assert ac.get("/api/filters/values", params={"field": "odeme_yontemi", "company_id": B}).json()["dominant"] is None


def test_deger_ucu_gecersiz_alan_400(ac):
    for fld in ("order_no", "alan:yok", "x') --", "alan:PROJE"):
        assert ac.get("/api/filters/values", params={"field": fld}).status_code == 400


def test_sayi_ucu_kaldirinca_kac_kayit(ac):
    b = ac.get("/api/filters/count", params={"company_id": A, "year": 2026,
                                             "f": ["evrak_tipi:PO002", "odeme_yontemi:Peşin"]}).json()
    assert b["orders"] == 0 and b["base_orders"] == 4
    w = {x["field"]: x["orders"] for x in b["without"]}
    assert w == {"evrak_tipi": 1, "odeme_yontemi": 1, "company_id": 1, "year": 0}
    assert [x["label"] for x in b["filters"]] == ["Sipariş tipi", "Ödeme yöntemi"]


# ── Kayıtlı görünümler ────────────────────────────────────────────────────────

def _gor(client, **kw):
    body = {"name": "Yurtdışı 2026", "screen": "siparisler",
            "state": {"yil": 2026, "f": ["evrak_tipi:PO002"]}, "shared": False}
    body.update(kw)
    return client.post("/api/views", json=body)


def test_gorunum_sahiplik_ve_paylasim(ac, kisitli):
    r = _gor(ac)
    assert r.status_code == 200, r.text
    ozel = r.json()
    assert ozel["mine"] and ozel["state"]["f"] == ["evrak_tipi:PO002"] and ozel["owner"] == "admin"
    paylas = _gor(ac, name="Ekip görünümü", shared=True, state={"firma": B}).json()
    # kısıtlı kullanıcı yalnız paylaşılanı görür; B firmalı görünümü açsa da kendi yetkisiyle (403)
    liste = kisitli.get("/api/views", params={"screen": "siparisler"}).json()
    assert [v["name"] for v in liste] == ["Ekip görünümü"] and not liste[0]["mine"]
    # Ş1: yetkisiz firma alıcıya gitmez (403'e düşecek adres üretilmez), yalnız sayısı döner
    assert liste[0]["state"]["firma"] is None and liste[0]["dropped"] == 1
    assert liste[0]["warnings"] == ["Yetkiniz dışındaki ya da bulunamayan 1 süzgeç uygulanmadı"]
    assert "B02" not in json.dumps(liste, ensure_ascii=False)
    # sahibi olmayan: güncelleme / silme 403 (paylaşılan), 404 (özel — varlığı sızmaz)
    assert kisitli.put(f"/api/views/{paylas['id']}", json={"name": "ele geçir"}).status_code == 403
    assert kisitli.delete(f"/api/views/{paylas['id']}").status_code == 403
    assert kisitli.delete(f"/api/views/{ozel['id']}").status_code == 404
    assert kisitli.put(f"/api/views/{ozel['id']}", json={"shared": True}).status_code == 404
    assert kisitli.delete("/api/views/99999").status_code == 404
    # kısıtlı kullanıcı kendi görünümünü açar; yönetici onunkini SİLEMEZ (kural: sahibi siler)
    kendi = _gor(kisitli, name="Benim", shared=True).json()
    assert ac.delete(f"/api/views/{kendi['id']}").status_code == 403
    assert kisitli.delete(f"/api/views/{kendi['id']}").json()["ok"] is True
    # sahibi yeniden adlandırır, üzerine kaydeder, siler
    r = ac.put(f"/api/views/{ozel['id']}", json={"name": "Yeni ad", "state": {"yil": 2025}})
    assert r.status_code == 200 and r.json()["name"] == "Yeni ad" and r.json()["state"]["yil"] == 2025
    assert ac.delete(f"/api/views/{ozel['id']}").status_code == 200
    assert [v["id"] for v in ac.get("/api/views").json()] == [paylas["id"]]


def test_gorunum_dogrulama(ac):
    assert _gor(ac).status_code == 200
    assert _gor(ac).status_code == 409                                    # aynı ekran + ad
    assert _gor(ac, screen="fiyat").status_code == 200                     # başka ekranda aynı ad serbest
    for kotu in ({"name": " "}, {"name": "x" * 81}, {"screen": "../etc"}, {"screen": "A B"},
                 {"state": {"f": ["order_no:1"]}}, {"state": {"f": ["evrak_tipi"]}}, {"state": {"yil": 1800}},
                 {"state": {"rol": "admin"}}, {"state": {"firma": "1; DROP"}}, {"state": {"sekme": "<script>"}},
                 {"state": {"f": ["evrak_tipi:a"] * 21}}):
        assert _gor(ac, **{"name": "k", **kotu}).status_code in (400, 422), kotu
    assert ac.get("/api/views", params={"screen": "../x"}).status_code == 400


def test_gorunum_oturumsuz_401(client, db_path):
    assert client.get("/api/views").status_code == 401
    assert client.post("/api/views", json={}).status_code == 401


# ── Şema: _migrate idempotent, geri dönüşte korunur ──────────────────────────

def test_migrate_idempotent_ve_veriyi_korur(ac, db_path):
    from app import database
    assert _gor(ac).status_code == 200
    c = sqlite3.connect(db_path)
    database._migrate(c); database._migrate(c)
    c.commit()
    cols = [r[1] for r in c.execute("PRAGMA table_info(saved_views)")]
    assert cols == ["id", "user_id", "name", "screen", "state", "shared", "created_at", "updated_at"]
    assert c.execute("SELECT COUNT(*) FROM saved_views").fetchone()[0] == 1
    c.close()
    database.init_db()
    assert len(ac.get("/api/views").json()) == 1


def test_gorunum_geri_donuste_korunur_ve_kullanici_silinince_duser(ac, db_path):
    from app.services.backup import PRESERVED_TABLES
    assert "saved_views" in PRESERVED_TABLES
    elle = ac.post("/api/settings/backups").json()["name"]
    assert _gor(ac, name="yedekten sonra").status_code == 200
    assert ac.post(f"/api/settings/backups/{elle}/restore").status_code == 200
    assert [v["name"] for v in ac.get("/api/views").json()] == ["yedekten sonra"]
    uid = _izleyici_ac(ac, "gecici")
    c = sqlite3.connect(db_path)
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("INSERT INTO saved_views(user_id, name, screen, state) VALUES (?, 'g', 'ozet', '{}')", (uid,))
    c.commit(); c.close()
    assert ac.delete(f"/api/auth/users/{uid}").status_code == 200
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT COUNT(*) FROM saved_views WHERE user_id = ?", (uid,)).fetchone()[0] == 0
    c.close()


# ── Düzeltme turu (KAPI denetimi B1–B4, Ş1, Ş3) ─────────────────────────────────

def _ayar(ac, anahtar, deger):
    assert ac.put(f"/api/settings/{anahtar}", json={"value": str(deger)}).status_code == 200


def _tek_kaynak_dayanak(client, **params):
    return client.get("/api/orders/", params={"tek_kaynak": True, **params}).json()["basis"]["suzgecler"]["tek_kaynak"]


def test_b1_tedarikci_suzgeci_sahte_tek_kaynak_uretmez(ac):
    """Tur 83-G (KAPI B1'in yerine): tek kaynak alan süzgecine uyar, ama TEDARİKÇİ süzgeci kümeyi daraltmaz. Ürün 1'in
    tedarikçileri 1, 2, 3 → tek kaynak DEĞİL; `f=tedarikci:1` öbürlerini gizlese de tek kaynak olmaz. Süzgeç yalnız
    sonucu seçilen tedarikçinin gerçek tek kaynak ürünlerine indirir (ürün 2 yalnız tedarikçi 2'den)."""
    _ayar(ac, "analiz_tek_kaynak_esik_tl", 0)
    _ayar(ac, "analiz_tek_kaynak_min_siparis", 1)
    assert _ids(ac, tek_kaynak=True) == [2, 4]                      # yalnız ürün 2 (tedarikçi 2) tek kaynak
    assert _ids(ac, tek_kaynak=True, f="tedarikci:1") == []          # ürün 1 süzgeçle tek kaynak OLMAZ
    assert _ids(ac, tek_kaynak=True, f="tedarikci:3") == []
    assert _ids(ac, tek_kaynak=True, f="tedarikci:2") == [2, 4]
    b0 = _tek_kaynak_dayanak(ac)
    b1 = _tek_kaynak_dayanak(ac, f="tedarikci:1")
    b2 = _tek_kaynak_dayanak(ac, f="tedarikci:2")
    assert (b0["count"], b1["count"], b2["count"]) == (1, 0, 1)      # sonuç seçilen tedarikçiye iner
    assert b0["reference_date"] == b1["reference_date"] == "2026-04-10"


def test_b1_tek_kaynak_evrak_tipi_suzgecine_uyar(ac):
    """Tur 90 (KAPI; Tur 83-G'nin yerine): evrak tipi süzgeci tek kaynak HESABINI daraltmaz, yalnız LİSTEYİ — tek kaynak
    şirket geneli özelliktir. Boş evrak tipinde ürün 1'in yalnız A-5 siparişi (tedarikçi 1) görünür, ama şirket ürün 1'i
    tedarikçi 2 ve 3'ten de alıyor → tek kaynak DEĞİL (Tur 83-G'de sahte tek kaynaktı); ürün 2 o tipte alınmıyor.
    PO001'de ürün 2 (yalnız tedarikçi 2) listelenir. Veri tarihi süzgeçle kaymaz."""
    _ayar(ac, "analiz_tek_kaynak_esik_tl", 0)
    _ayar(ac, "analiz_tek_kaynak_min_siparis", 1)
    _ayar(ac, "analiz_tek_kaynak_pencere_ay", 12)
    assert _ids(ac, tek_kaynak=True) == [2, 4]
    assert _ids(ac, tek_kaynak=True, f="evrak_tipi:") == []        # Tur 90: özellik analizi şirket geneli; süzgeç yalnız liste (eski [5])
    assert _ids(ac, tek_kaynak=True, f="evrak_tipi:PO001") == [2]
    tum, bos = _tek_kaynak_dayanak(ac), _tek_kaynak_dayanak(ac, f="evrak_tipi:")
    assert tum["alan_suzgeci"].startswith("süzgeç yok") and bos["alan_suzgeci"].startswith("uygulanır")
    assert bos["count"] == 0                                         # Tur 90: özellik analizi şirket geneli; süzgeç yalnız liste (eski 1)
    assert bos["reference_date"] == tum["reference_date"] == "2026-04-10"


@pytest.mark.parametrize("ham", ["PO009 ", " PO009\t", "PO009\n", "　PO009 ", "﻿PO009"])
def test_b2_bosluk_normallestirmesi_sql_ve_python_ayni(ac, db_path, ham):
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET order_type = ? WHERE id = 3", (ham,))
    c.execute("UPDATE purchase_orders SET order_type = ? WHERE id = 5", ("\t \n ",))   # yalnız boşluk
    c.commit(); c.close()
    v = ac.get("/api/filters/values", params={"field": "evrak_tipi"}).json()
    vals = {x["value"]: x["count"] for x in v["values"]}
    assert vals == {"PO001": 2, "PO002": 3, "PO009": 1} and v["empty"]["count"] == 1
    for secilen in ("PO009", ham):                                  # listedeki değer = süzgeç sonucu
        assert _ids(ac, f=f"evrak_tipi:{secilen}") == [3]
    assert _ids(ac, f="evrak_tipi:") == [5]                         # yalnız boşluk = (boş)
    assert _ids(ac, f="evrak_tipi: ") == [5]
    from app.filters import BOSLUK, bosluk_kirp
    assert bosluk_kirp(ham) == "PO009" and not bosluk_kirp(BOSLUK)


def test_b3_gecikme_veri_tarihi_alan_suzgecinden_bagimsiz(ac):
    ref = lambda **p: ac.get("/api/orders/", params={"gecikmis": True, **p}).json()["basis"]["suzgecler"]["gecikmis"]["reference_date"]
    assert ref() == "2026-04-10"
    assert ref(f="evrak_tipi:") == "2026-04-10"                     # süzgeçli altküme 2025-05-10'da biter
    assert ref(f="alan:proje_kodu:P-2") == "2026-04-10"


def test_b4_fiyat_ortalamasi_alan_suzgecinden_bagimsiz(ac, db_path):
    c = sqlite3.connect(db_path)
    for iid, fiyat in ((1, 10), (2, 20), (5, 30), (6, 40), (7, 50)):
        c.execute("UPDATE order_items SET unit_price = ?, quantity = 1, unit = 'AD' WHERE id = ?", (fiyat, iid))
    c.commit(); c.close()

    def ort(**p):
        rows = ac.get("/api/orders/items", params={"limit": 500, **p}).json()["data"]
        return {r["item_id"]: (r["price_avg"], r["price_avg_n"]) for r in rows}
    tum = ort()
    suz = ort(f="tedarikci:1")
    assert set(suz) == {1, 5}
    assert suz[1] == tum[1] and suz[5] == tum[5]
    assert tum[1][1] == 4                                           # 4 TL kalemi (süzgeçle 2'ye düşmez)


def test_s3_gorunum_kodla_saklanir_kimlik_kaysa_da_dogru_acilir(ac, db_path):
    r = _gor(ac, name="kod", state={"firma": A, "f": ["tedarikci:1|", "kategori:1", "evrak_tipi:PO001"]})
    assert r.status_code == 200, r.text
    c = sqlite3.connect(db_path)
    saklanan = json.loads(c.execute("SELECT state FROM saved_views").fetchone()[0])
    assert saklanan["firma"] == {"kod": "A01"}
    assert saklanan["fk"] == [{"alan": "tedarikci", "kodlar": [{"kod": None, "vkn": None, "ad": "Ted A"}], "bos": True},
                              {"alan": "kategori", "kodlar": [{"ad": "Kat 1"}], "bos": False}]
    # "Tüm Veriler sil + yeniden içe aktar" benzeri: kimlikler kayar
    c.execute("PRAGMA foreign_keys = OFF")
    c.execute("UPDATE companies SET id = 10 WHERE id = 1"); c.execute("UPDATE purchase_orders SET company_id = 10 WHERE company_id = 1")
    c.execute("UPDATE suppliers SET id = 11 WHERE id = 1"); c.execute("UPDATE purchase_orders SET supplier_id = 11 WHERE supplier_id = 1")
    c.execute("UPDATE product_categories SET id = 12 WHERE id = 1"); c.execute("UPDATE products SET category_id = 12 WHERE category_id = 1")
    c.commit()
    g = ac.get("/api/views").json()[0]
    assert g["state"]["firma"] == 10 and g["dropped"] == 0
    assert sorted(g["state"]["f"]) == ["evrak_tipi:PO001", "kategori:12", "tedarikci:11|"]
    # kod artık yok → "bulunamadı" (sessizce başka firma açılmaz)
    c.execute("UPDATE companies SET code = 'Z99' WHERE id = 10"); c.execute("UPDATE suppliers SET name = 'Yeni Ad' WHERE id = 11")
    c.commit(); c.close()
    g = ac.get("/api/views").json()[0]
    assert g["state"]["firma"] is None and g["dropped"] == 2
    assert "Firma A01 bulunamadı" in g["warnings"] and "Tedarikçi Ted A bulunamadı" in g["warnings"]
    assert "tedarikci:|" in g["state"]["f"] or "tedarikci:" in g["state"]["f"]   # (boş) kovası kalır


def test_s1_paylasilan_gorunum_alicinin_yetkisiyle_ayiklanir(ac, kisitli):
    state = {"firma": B, "f": ["evrak_tipi:PO002|GIZLI-TIP", "tedarikci:3|1", "alan:proje_kodu:P-B|P-1",
                               "firma_kodu:B02|A01"]}
    assert _gor(ac, name="Ekip", shared=True, state=state).status_code == 200
    sahip = ac.get("/api/views").json()[0]
    assert sahip["dropped"] == 0 and sahip["state"]["firma"] == B and "evrak_tipi:PO002|GIZLI-TIP" in sahip["state"]["f"]
    r = kisitli.get("/api/views")
    g = r.json()[0]
    assert g["state"]["firma"] is None
    assert sorted(g["state"]["f"]) == ["alan:proje_kodu:P-1", "evrak_tipi:PO002", "firma_kodu:A01", "tedarikci:1"]
    assert g["dropped"] == 5 and g["warnings"] == ["Yetkiniz dışındaki ya da bulunamayan 5 süzgeç uygulanmadı"]
    for iz in ("B02", "P-B", "GIZLI", "Ted B", "Firma B"):
        assert iz not in r.text
    # uygulanan adres 403'e düşmez (oturum denetimi tetiklenmez)
    q = {"f": g["state"]["f"]}
    assert kisitli.get("/api/orders/", params=q).status_code == 200
    assert kisitli.get("/api/analytics/kpis", params=q).status_code == 200
