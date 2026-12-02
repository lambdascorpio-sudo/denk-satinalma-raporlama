"""
Ürün kategorilendirme (app/services/categories.py + app/routers/categories.py).
Tüm kod ve adlar UYDURMADIR (kırmızı çizgi 2) — gerçek önek/ürün kullanılmaz.

Kural önceliği: elle > veri (malzeme_grubu/alt_grup) > kod-oneki > ad-kodu > kullanıcı anahtar kelimesi.
Koda sabitlenmiş sözlük YOK (Temel ilke 1) — anahtar kelime testleri kullanıcının tanımladığı
uydurma sözlükle koşar.
"""
import json
import sqlite3

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from app.services import categories as svc

# Kullanıcının settings.category_keywords ile tanımlayacağı türden UYDURMA sözlük (kodda varsayılan yok)
KW = {"Ambalaj": ["koli", "karton"], "Yapı malzemesi": ["demir", "profil"],
      "Yakıt ve enerji": ["kömür"], "Elektrik malzemesi": ["kablo"], "Kırtasiye": ["kırtasiye"]}


# ─── Saf kurallar ────────────────────────────────────────────────────────────

def test_kod_hiyerarsisi_son_parca_kalem_no():
    cp = svc.parse_code("ZX.A.1.01.07.0003")
    assert cp.group == ("ZX", "A", "1", "01", "07")
    assert cp.path() == ["ZX", "ZX.A"]


def test_firma_oneki_kategoriye_girmez_ve_harf_buyuklugu_birlesir():
    a = svc.parse_code("07GID-Abc-003")
    b = svc.parse_code("12GID-ABC-915")
    assert a.firm == "07" and b.firm == "12"
    assert a.path() == b.path() == ["GID", "GID-ABC"]
    # firma kodu hiçbir kategori anahtarında yok
    assert all("07" not in k and "12" not in k for k in a.path() + b.path())


@pytest.mark.parametrize("kod", ["123456789", "ABC", "10.20.30", "", None, "ZX..1"])
def test_hiyerarsisiz_kod_kural_disi(kod):
    assert svc.parse_code(kod) is None


def test_oncelik_kod_ad_kodu_anahtar_kelime():
    tops, codes = {"ZX", "QK"}, {"QK.B.2.05.0001"}
    # 1) kodu olan ürün: adında hem başka kod hem anahtar kelime olsa da kod kazanır
    a = svc.classify("ZX.A.1.01.0001", "QK.B.2.05.0001 KOLİ", tops, codes, KW)
    assert (a.source, a.path) == ("kod-oneki", ["kod:ZX", "kod:ZX.A"])
    # 2) kodsuz ürün: addaki kod anahtar kelimeden önce gelir
    b = svc.classify(None, "QK.B.2.05.0001 kablo koli", tops, codes, KW)
    assert (b.source, b.path, b.confidence) == ("ad-kodu", ["kod:QK", "kod:QK.B"], svc.CONF_AD_KODU_BIREBIR)
    c = svc.classify("", "QK.C.9.9.0042 kablo", tops, codes, KW)
    assert (c.source, c.path, c.confidence) == ("ad-kodu", ["kod:QK", "kod:QK.C"], svc.CONF["ad-kodu"])
    # 3) addaki kodun üst öneki veride bilinmiyorsa kod sayılmaz → anahtar kelime
    d = svc.classify(None, "YY.B.1.01 koli", tops, codes, KW)
    assert (d.source, d.path) == ("anahtar-kelime", ["kw:Ambalaj"])
    # 4) hiçbiri yoksa kategorisiz
    assert svc.classify(None, "tanımsız kalem", tops, codes, KW) is None


@pytest.mark.parametrize("ad,beklenen", [
    ("KIRTASİYE MALZEMESİ", "Kırtasiye"),     # İ → i (str.lower 'i̇' yapar, eşleşmez)
    ("DEMİR PROFİL 40X40", "Yapı malzemesi"),
    ("TAŞ KÖMÜRÜ", "Yakıt ve enerji"),        # ek: kömür+ü
    ("KOMUR TOZU", "Yakıt ve enerji"),        # ERP ASCII yazımı katlanır: KOMUR = kömür
    ("ISITICI KABLOSU", "Elektrik malzemesi"),  # I → ı
    ("ZIMPARA KAĞIDI", "Kağıt"),              # ünsüz yumuşaması: kağıt → kağıdı
])
def test_turkce_harf(ad, beklenen):
    a = svc.classify(None, ad, set(), set(), {**KW, "Kağıt": ["kağıt"]})
    assert a is not None and a.path == ["kw:" + beklenen], (ad, a)


def test_kisa_kelime_kok_eslesmesi_asiri_yakalamaz():
    # 'kum' kısa kelime: 'KUMANDA' içinde geçse de eşleşmez
    assert svc.classify(None, "KUMANDA ÜNİTESİ", set(), set(), {"Y": ["kum"]}) is None
    assert svc.classify(None, "DERE KUMU", set(), set(), {"Y": ["kum"]}).path == ["kw:Y"]


def test_uzun_kelime_kazanir_catismada_guven_duser():
    kw = {"Kagit": ["kağıt"], "Filtre": ["filtre kağıdı"], "Ambalaj": ["koli"]}
    a = svc.classify(None, "FİLTRE KAĞIDI 20CM", set(), set(), kw)
    assert a.path == ["kw:Filtre"] and a.confidence == svc.CONF_KELIME_CATISMA
    b = svc.classify(None, "KOLİ 30X40", set(), set(), kw)
    assert b.confidence == svc.CONF["anahtar-kelime"]


def test_kod_kategorisinin_adi_kodun_kendisi():
    # Kelimeden ad TAHMİN EDİLMEZ (eski auto_name "ZX.A · bobin mavi" üretiyordu — kaldırıldı)
    assert not hasattr(svc, "auto_name")
    assert svc.key_label("kod:ZX.A") == "ZX.A"
    assert svc.key_label("kw:Uydurma") == "Uydurma"
    assert svc.name_source_of("kod:ZX.A") == "kod"


# ─── API ─────────────────────────────────────────────────────────────────────

@pytest.fixture
def app_client(db_path):
    from app.auth import get_current_user
    from app.routers import analytics, auth, categories
    app = FastAPI()
    app.include_router(auth.router, prefix="/api/auth")
    dep = [Depends(get_current_user)]
    app.include_router(categories.router, prefix="/api/categories", dependencies=dep)
    app.include_router(analytics.router, prefix="/api/analytics", dependencies=dep)
    from app.database import init_db
    init_db()
    with TestClient(app) as c:
        r = c.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        assert r.status_code == 200
        r = c.post("/api/auth/change-password",
                   json={"old_password": "admin123", "new_password": "Test-Sifre-2026"})
        assert r.status_code == 200
        yield c


def _seed(db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1,'01','Firma A')")
    c.execute("INSERT INTO suppliers(id, name) VALUES(1,'Tedarikci X')")
    urunler = [
        (1, "ZX.A.1.01.0001", "Mavi bobin"),        # kod-oneki → ZX / ZX.A
        (2, "ZX.A.1.02.0002", "Mavi bobin geniş"),  # kod-oneki → ZX / ZX.A
        (3, "07GID-ABC-001", "Genel gider"),         # firma önekli → GID / GID-ABC
        (4, "12GID-Abc-001", "Genel gider"),         # aynı alt kategori, başka firma
        (5, None, "ZX.B.2.01.0009 Sarı etiket"),     # ad-kodu → ZX / ZX.B
        (6, None, "KOLİ 30X40"),                     # sözlük yok → kategorisiz
        (7, None, "Tanımsız kalem"),                 # kategorisiz
        (8, "ZX.A.1.03.0003", "Elle atanacak"),
    ]
    c.executemany("INSERT INTO products(id, code, name) VALUES(?,?,?)", urunler)
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate)"
              " VALUES(1,'P1',1,1,'2025-01-10','TRY',1.0)")
    for pid, tutar in [(1, 400), (2, 100), (3, 200), (4, 100), (5, 50), (6, 50), (7, 100), (8, 0)]:
        c.execute("INSERT INTO order_items(order_id, product_id, amount_excl_tax) VALUES(1,?,?)", (pid, tutar))
    c.commit()
    c.close()


def _dump(db_path):
    c = sqlite3.connect(db_path)
    out = (c.execute("SELECT id, category_id FROM products ORDER BY id").fetchall(),
           c.execute("SELECT * FROM product_categories ORDER BY id").fetchall(),
           c.execute("SELECT * FROM settings WHERE key LIKE 'category%'").fetchall())
    c.close()
    return out


def _cat_of(db_path, pid):
    c = sqlite3.connect(db_path)
    r = c.execute("SELECT pc.name FROM products p LEFT JOIN product_categories pc ON pc.id=p.category_id "
                  "WHERE p.id=?", (pid,)).fetchone()
    c.close()
    return r[0]


def test_suggest_db_ye_yazmaz(app_client, db_path):
    _seed(db_path)
    once = _dump(db_path)
    r = app_client.post("/api/categories/suggest")
    assert r.status_code == 200
    assert _dump(db_path) == once
    b = r.json()
    assert b["dry_run"] is True
    assert b["by_source"]["kod-oneki"]["products"] == 5
    assert b["by_source"]["ad-kodu"]["products"] == 1
    assert "anahtar-kelime" not in b["by_source"]          # varsayılan sözlük yok
    assert b["uncategorized"]["products"] == 2                # 6 (KOLİ) + 7
    assert b["uncategorized"]["spend_pct"] == 15.0           # 150 / 1000
    assert b["coverage"]["spend_pct"] == 85.0
    assert b["category_count"] == {"total": 5, "leaf": 3, "top_level": 2, "sub": 3}
    assert b["would_change"] == 6


def test_apply_agac_ve_diger_payi_duser(app_client, db_path):
    _seed(db_path)
    once = app_client.get("/api/analytics/sankey").headers["X-Basis"]
    assert json.loads(once)["uncategorized_spend"] == 1000
    r = app_client.post("/api/categories/apply")
    assert r.status_code == 200 and r.json()["products_changed"] == 6
    sonra = json.loads(app_client.get("/api/analytics/sankey").headers["X-Basis"])
    assert sonra["uncategorized_spend"] == 150
    assert _cat_of(db_path, 3) == _cat_of(db_path, 4) == "GID-ABC"      # ad = kodun kendisi
    agac = app_client.get("/api/categories/").json()
    ust = {n["name"]: n for n in agac["tree"]}
    assert ust["ZX"]["total_products"] == 4 and ust["ZX"]["products"] == 0
    assert {ch["name"] for ch in ust["ZX"]["children"]} == {"ZX.A", "ZX.B"}
    assert ust["ZX"]["name_source"] == "kod"
    assert agac["uncategorized"] == {"products": 2, "spend": 150, "spend_pct": 15.0}
    assert agac["pending_changes"] == 0
    # ikinci apply değişiklik yapmaz (idempotent)
    assert app_client.post("/api/categories/apply").json()["products_changed"] == 0


def test_elle_atama_yeniden_applyda_korunur(app_client, db_path):
    _seed(db_path)
    app_client.post("/api/categories/apply")
    agac = app_client.get("/api/categories/").json()
    gid = next(n for n in agac["tree"] if n["name"].startswith("GID"))["id"]
    r = app_client.put("/api/categories/products/8", json={"category_id": gid})
    assert r.status_code == 200 and r.json()["source"] == "elle"
    r = app_client.put("/api/categories/products/1", json={"category_id": None})   # kategorisiz kilidi
    assert r.status_code == 200
    r = app_client.post("/api/categories/apply")
    assert r.json()["manual_kept"] == 2
    assert _cat_of(db_path, 8).startswith("GID")
    assert _cat_of(db_path, 1) is None
    # kilidi kaldır → bir sonraki apply kurala döndürür
    assert app_client.put("/api/categories/products/8", json={"otomatik": True}).status_code == 200
    app_client.post("/api/categories/apply")
    assert _cat_of(db_path, 8).startswith("ZX.A")
    assert _cat_of(db_path, 1) is None


def test_dis_atama_ve_bozuk_durum_ezilmez(app_client, db_path):
    _seed(db_path)
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO product_categories(id, name) VALUES(99, 'Dışarıdan gelen')")
    c.execute("UPDATE products SET category_id=99 WHERE id=2")
    c.commit()
    app_client.post("/api/categories/apply")
    assert _cat_of(db_path, 2) == "Dışarıdan gelen"
    # elle atama listesi okunamıyorsa apply HİÇ yazmaz
    c.execute("UPDATE settings SET value='{bozuk' WHERE key='category_state'")
    c.commit()
    c.close()
    once = _dump(db_path)
    assert app_client.post("/api/categories/apply").status_code == 409
    assert _dump(db_path) == once


def test_yeniden_adlandirma_kalici(app_client, db_path):
    _seed(db_path)
    app_client.post("/api/categories/apply")
    agac = app_client.get("/api/categories/").json()
    zx = next(n for n in agac["tree"] if n["name"].startswith("ZX"))
    r = app_client.put(f"/api/categories/{zx['id']}", json={"name": "  Uydurma Ana Grup "})
    assert r.status_code == 200 and r.json()["name"] == "Uydurma Ana Grup"
    app_client.post("/api/categories/apply")            # otomatik ad elle adı ezmez
    agac = app_client.get("/api/categories/").json()
    zx2 = next(n for n in agac["tree"] if n["id"] == zx["id"])
    assert zx2["name"] == "Uydurma Ana Grup" and zx2["name_source"] == "elle"
    diger = next(n for n in agac["tree"] if n["id"] != zx["id"])
    assert app_client.put(f"/api/categories/{zx['id']}", json={"name": "DİĞER"}).status_code == 400
    assert app_client.put(f"/api/categories/{zx['id']}", json={"name": diger["name"]}).status_code == 400
    assert app_client.put(f"/api/categories/{zx['id']}", json={"name": "  "}).status_code == 400
    assert app_client.put("/api/categories/9999", json={"name": "Yok"}).status_code == 404


def test_izleyici_yazamaz(app_client, db_path):
    _seed(db_path)
    app_client.post("/api/categories/apply")
    cid = app_client.get("/api/categories/").json()["tree"][0]["id"]
    assert app_client.post("/api/auth/users", json={"username": "izleyici", "password": "Gecici-123",
                                                    "role": "viewer"}).status_code == 200
    app_client.post("/api/auth/logout")
    app_client.post("/api/auth/login", json={"username": "izleyici", "password": "Gecici-123"})
    assert app_client.post("/api/auth/change-password", json={
        "old_password": "Gecici-123", "new_password": "Izleyici-Sifre-2026"}).status_code == 200
    once = _dump(db_path)
    assert app_client.post("/api/categories/apply").status_code == 403
    assert app_client.put(f"/api/categories/{cid}", json={"name": "X"}).status_code == 403
    assert app_client.put("/api/categories/products/1", json={"category_id": None}).status_code == 403
    assert _dump(db_path) == once
    assert app_client.get("/api/categories/").status_code == 200
    # KAPI hükmü (Tur 2 kapanışı): öneri de yönetici işlemi — izleyiciye kapalı
    assert app_client.post("/api/categories/suggest").status_code == 403


def test_oturumsuz_erisim_yok(app_client):
    app_client.post("/api/auth/logout")
    assert app_client.get("/api/categories/").status_code == 401
    assert app_client.post("/api/categories/suggest").status_code == 401
