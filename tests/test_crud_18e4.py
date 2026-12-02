"""Tur 18E4 — CRUD boşlukları: şablon silme, kategori oluştur/sil/toplu atama, kayıtlı liste adlandır + kayıt çıkar.
Her işlem: yetki (yönetici / izleyici / başka firma ya da başka kullanıcı), denetim kaydı (audit_log), sayılar.
Fixture UYDURMA (gerçek firma/ürün yok)."""
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

A, B = 1, 2


from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _seed(db_path):
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO companies(id, code, name) VALUES ({A}, 'A01', 'Firma A'), ({B}, 'B02', 'Firma B');
        INSERT INTO suppliers(id, name, vkn) VALUES (1, 'Ted A', '11'), (2, 'Ted B', '22');
        INSERT INTO product_categories(id, name, parent_id) VALUES (1, 'Kok', NULL), (2, 'Ara', 1), (3, 'Yaprak', 2),
                                                                   (4, 'Baska', NULL);
        INSERT INTO products(id, code, name, category_id) VALUES
            (1, 'U1', 'Urun 1', 2), (2, 'U2', 'Urun 2', 2), (3, 'U3', 'Urun 3', 3), (4, 'U4', 'Urun 4', 4),
            (5, 'U5', 'Urun B', NULL);
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, currency, exchange_rate) VALUES
            (1, 'SA-1', {A}, 1, 'TRY', 1.0), (2, 'SB-1', {B}, 2, 'TRY', 1.0);
        INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax) VALUES
            (1, 1, 1, 10, 10), (1, 2, 1, 10, 10), (1, 3, 1, 10, 10), (2, 5, 1, 10, 10);
        INSERT INTO import_templates(id, name, data_type, mapping) VALUES (7, 'Sablon X', 'orders', '{{}}');
    """)
    c.commit()
    c.close()


def _giris(c, ad, sifre, yeni):
    r = c.post("/api/auth/login", json={"username": ad, "password": sifre})
    assert r.status_code == 200, r.text
    r = c.post("/api/auth/change-password", json={"old_password": sifre, "new_password": yeni})
    assert r.status_code == 200, r.text


@pytest.fixture
def ortam(admin_client, db_path):
    _seed(db_path)
    r = admin_client.post("/api/auth/users", json={"username": "izle_a", "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200, r.text
    uid = next(u["id"] for u in admin_client.get("/api/auth/users").json() if u["username"] == "izle_a")
    _firma_ver(admin_client, uid, [A], tum=False)
    from app.main import app
    izleyici = TestClient(app)
    _giris(izleyici, "izle_a", "Gecici-1234", "Izleyici-A-2026")
    return admin_client, izleyici


def _db(db_path, sql, p=()):
    c = sqlite3.connect(db_path)
    try:
        return c.execute(sql, p).fetchall()
    finally:
        c.close()


def _denetim(db_path, action):
    return [(json.loads(d), ok) for d, ok in _db(db_path, "SELECT detail, ok FROM audit_log WHERE action=? ORDER BY id",
                                                 (action,))]


def _durum(db_path):
    return json.loads(_db(db_path, "SELECT value FROM settings WHERE key='category_state'")[0][0])


# ── 1) Şablon silme ─────────────────────────────────────────────────────────────────────────────────────────────

def test_sablon_sil_yonetici_denetimli_izleyici_403_olmayan_404(ortam, db_path):
    admin, izleyici = ortam
    assert izleyici.delete("/api/settings/templates/7").status_code == 403
    assert _db(db_path, "SELECT COUNT(*) FROM import_templates")[0][0] == 1
    r = admin.delete("/api/settings/templates/7")
    assert r.status_code == 200, r.text
    assert _db(db_path, "SELECT COUNT(*) FROM import_templates")[0][0] == 0
    assert admin.delete("/api/settings/templates/7").status_code == 404
    kayit = _denetim(db_path, "sablon_sil")
    assert kayit[0][1] == 1 and kayit[0][0]["ad"] == "Sablon X"
    assert kayit[1][1] == 0                                      # olmayan şablon: başarısız kayıt


# ── 2) Toplu kategori atama ─────────────────────────────────────────────────────────────────────────────────────

def test_toplu_atama_elle_kilitli_sayili_denetimli(ortam, db_path):
    admin, izleyici = ortam
    assert izleyici.put("/api/categories/products", json={"product_ids": [1], "category_id": 4}).status_code == 403
    r = admin.put("/api/categories/products", json={"product_ids": [1, 3, 1, 999], "category_id": 4})
    assert r.status_code == 200, r.text
    assert r.json() | {} == {"ok": True, "category_id": 4, "atanan": 2, "bulunamayan": 1}
    assert _db(db_path, "SELECT id, category_id FROM products WHERE id IN (1,3) ORDER BY id") == [(1, 4), (3, 4)]
    assert _durum(db_path)["manual"] == {"1": 4, "3": 4}
    d, ok = _denetim(db_path, "kategori_toplu_atama")[0]
    assert ok == 1 and d["atanan"] == 2 and d["bulunamayan"] == 1
    # kategorisiz (null) toplu kilit
    r = admin.put("/api/categories/products", json={"product_ids": [2], "category_id": None})
    assert r.status_code == 200 and _db(db_path, "SELECT category_id FROM products WHERE id=2")[0][0] is None


@pytest.mark.parametrize("govde", [{"product_ids": [], "category_id": 1}, {"product_ids": [True], "category_id": 1},
                                   {"product_ids": [1]}, {"product_ids": [1], "category_id": "1"},
                                   {"product_ids": [1], "category_id": 999}])
def test_toplu_atama_gecersiz_400(ortam, govde):
    admin, _ = ortam
    assert admin.put("/api/categories/products", json=govde).status_code == 400


# ── 3) Kategori oluştur / sil ───────────────────────────────────────────────────────────────────────────────────

def test_kategori_olustur_ad_kurallari_ve_yetki(ortam, db_path):
    admin, izleyici = ortam
    assert izleyici.post("/api/categories/", json={"name": "Yeni"}).status_code == 403
    r = admin.post("/api/categories/", json={"name": "  Yeni Grup ", "parent_id": 1})
    assert r.status_code == 200, r.text
    yeni = r.json()["id"]
    assert _db(db_path, "SELECT name, parent_id FROM product_categories WHERE id=?", (yeni,)) == [("Yeni Grup", 1)]
    agac = admin.get("/api/categories/").json()
    kok = next(c for c in agac["tree"] if c["id"] == 1)
    assert any(c["id"] == yeni and c["name_source"] == "elle" for c in kok["children"])
    for govde in ({"name": ""}, {"name": "Kok"}, {"name": "Diğer"}, {"name": "x", "parent_id": 999},
                  {"name": "x" * 121}, {"name": "a\nb"}, {"name": "x", "parent_id": "1"}):
        assert admin.post("/api/categories/", json=govde).status_code == 400, govde
    d, ok = _denetim(db_path, "kategori_olustur")[0]
    assert ok == 1 and d["ad"] == "Yeni Grup"


def test_kategori_sil_urunler_kategorisiz_alt_kategori_uste_baglanir(ortam, db_path):
    admin, izleyici = ortam
    assert admin.put("/api/categories/products/1", json={"category_id": 2}).status_code == 200  # elle kilit
    assert izleyici.delete("/api/categories/2").status_code == 403
    assert _db(db_path, "SELECT COUNT(*) FROM product_categories WHERE id=2")[0][0] == 1
    r = admin.delete("/api/categories/2")
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["kategorisiz_kalan_urun"], j["elle_kilidi_kalkan"], j["ust_kategoriye_baglanan_alt"]) == (2, 1, 1)
    assert j["kuraldan_yeniden_olusabilir"] is False
    assert _db(db_path, "SELECT category_id FROM products WHERE id IN (1,2) ORDER BY id") == [(None,), (None,)]
    assert _db(db_path, "SELECT parent_id FROM product_categories WHERE id=3") == [(1,)]      # Yaprak → Kok
    assert _db(db_path, "SELECT category_id FROM products WHERE id=3") == [(3,)]              # alt kategori ürünü yerinde
    assert "1" not in _durum(db_path)["manual"]
    agac = admin.get("/api/categories/").json()
    assert agac["uncategorized"]["products"] == 3                                           # 1, 2 + zaten boş 5
    assert admin.delete("/api/categories/2").status_code == 404
    d, ok = _denetim(db_path, "kategori_sil")[0]
    assert ok == 1 and d["kategorisiz_kalan_urun"] == 2 and d["name"] == "Ara"


def test_kural_kategorisi_silinince_durumdan_duser_ve_bildirilir(ortam, db_path):
    admin, _ = ortam
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO settings(key, value) VALUES('category_state', ?)",
              (json.dumps({"keys": {"kod:U": 4}, "manual": {}, "renamed": [4]}),))
    c.commit()
    c.close()
    j = admin.delete("/api/categories/4").json()
    assert j["kuraldan_yeniden_olusabilir"] is True
    st = _durum(db_path)
    assert st["keys"] == {} and 4 not in st["renamed"]


# ── 4) Kayıtlı liste: yeniden adlandır + kayıt çıkar ────────────────────────────────────────────────────────────

def test_liste_adlandir_ve_kayit_cikar_sahip_yetki_denetim(ortam, db_path):
    admin, izleyici = ortam
    r = izleyici.post("/api/listeler/", json={"ad": "Benim", "tur": "urun", "kayit_ids": [1, 2, 3]})
    assert r.status_code == 200, r.text
    lid = r.json()["id"]
    r = admin.post("/api/listeler/", json={"ad": "Yonetici", "tur": "urun", "kayit_ids": [1, 5]})
    lid_admin = r.json()["id"]

    r = izleyici.put(f"/api/listeler/{lid}", json={"ad": "  Yeni ad "})
    assert r.status_code == 200 and r.json()["ad"] == "Yeni ad", r.text
    assert izleyici.put(f"/api/listeler/{lid}", json={"ad": "  "}).status_code == 422
    # başkasının listesi: var olmayanla aynı yanıt
    assert izleyici.put(f"/api/listeler/{lid_admin}", json={"ad": "x"}).json() == \
        izleyici.put("/api/listeler/99999", json={"ad": "x"}).json()
    assert izleyici.put(f"/api/listeler/{lid_admin}", json={"ad": "x"}).status_code == 404
    assert _db(db_path, "SELECT ad FROM kayitli_listeler WHERE id=?", (lid_admin,)) == [("Yonetici",)]

    r = izleyici.post(f"/api/listeler/{lid}/cikar", json={"kayit_ids": [2, 4, 77]})
    assert r.status_code == 200, r.text
    assert (r.json()["cikarilan"], r.json()["cikarilamayan"], r.json()["kayit"]) == (1, 2, 2)
    assert _db(db_path, "SELECT kayit_id FROM kayitli_liste_kalemleri WHERE liste_id=? ORDER BY 1", (lid,)) == [(1,), (3,)]
    assert _db(db_path, "SELECT COUNT(*) FROM products WHERE id=2")[0][0] == 1              # kaydın kendisi durur
    assert izleyici.post(f"/api/listeler/{lid_admin}/cikar", json={"kayit_ids": [1]}).status_code == 404
    assert _db(db_path, "SELECT COUNT(*) FROM kayitli_liste_kalemleri WHERE liste_id=?", (lid_admin,))[0][0] == 2

    d, ok = _denetim(db_path, "liste_yeniden_adlandir")[0]
    assert ok == 1 and d["eski_ad"] == "Benim" and d["yeni_ad"] == "Yeni ad"
    d, ok = _denetim(db_path, "liste_kayit_cikar")[0]
    assert ok == 1 and d["cikarilan"] == 1
    assert [ok for _, ok in _denetim(db_path, "liste_olustur")] == [1, 1]


def test_liste_yetki_disi_kayit_cikarilamaz_varligi_sizmaz(ortam, db_path):
    """Yönetici listesine sonradan yetki dışı (B firması) kayıt düşmüş olsun: izleyici kendi listesinden onu çıkaramaz ve
    'listede olmayan' kimlikle aynı sayıyı alır."""
    admin, izleyici = ortam
    lid = izleyici.post("/api/listeler/", json={"ad": "L", "tur": "urun", "kayit_ids": [1]}).json()["id"]
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO kayitli_liste_kalemleri(liste_id, kayit_id) VALUES (?, 5)", (lid,))
    c.commit()
    c.close()
    a = izleyici.post(f"/api/listeler/{lid}/cikar", json={"kayit_ids": [5]}).json()
    b = izleyici.post(f"/api/listeler/{lid}/cikar", json={"kayit_ids": [6]}).json()
    assert (a["cikarilan"], a["cikarilamayan"]) == (b["cikarilan"], b["cikarilamayan"]) == (0, 1)
    assert _db(db_path, "SELECT COUNT(*) FROM kayitli_liste_kalemleri WHERE liste_id=? AND kayit_id=5", (lid,))[0][0] == 1


def test_liste_sil_denetim_kaydi(ortam, db_path):
    _, izleyici = ortam
    lid = izleyici.post("/api/listeler/", json={"ad": "Silinecek", "tur": "urun", "kayit_ids": [1, 2]}).json()["id"]
    assert izleyici.delete(f"/api/listeler/{lid}").status_code == 200
    d, ok = _denetim(db_path, "liste_sil")[0]
    assert ok == 1 and d["ad"] == "Silinecek" and d["kalem"] == 2
