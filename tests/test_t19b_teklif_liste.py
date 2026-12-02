"""Tur 19B — teklif grubunu kayıtlı listeye kaydet (ŞEMA, onaylı 2026-10-01).

Şema: yeni tablo `kayitli_liste_anahtarlari(liste_id, anahtar TEXT)` — metin anahtarlı liste kalemi (teklif grup
anahtarı). Eski `kayitli_liste_kalemleri` (tamsayı kimlik) AYNEN kalır. Göç: yalnız yoksa ekle; idempotent.
Kurallar: liste kişisel (başkasınınki 404) · teklif grubu firma yetkisi dışındaysa görünmez/sayılmaz/eklenemez ·
silinmiş (artık bulunmayan) grup `silinen` sayacında (sessiz düşmez) · Excel (?keys=) satır sayısı listedekiyle aynı.
Fixture UYDURMA (gerçek firma/ürün yok)."""
import io
import sqlite3

import pytest
from fastapi.testclient import TestClient

A, B = 1, 2


from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _seed(db_path):
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO companies(id, code, name) VALUES ({A}, 'A01', 'Firma A'), ({B}, 'B02', 'Firma B');
        INSERT INTO suppliers(id, name, vkn) VALUES (1, 'Ted A', '11'), (2, 'Ted B', '22'), (3, 'Ted C', '33');
        INSERT INTO products(id, code, name) VALUES (1, 'U1', 'Urun 1'), (2, 'U2', 'Urun 2'), (3, 'U3', 'Urun B');
        INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit,
                           currency, quote_date) VALUES
            ('R1', 'TLP-1', 1, {A}, 1, 100, 1, 'AD', 'TRY', '2025-01-02'),
            ('R1', 'TLP-1', 3, {A}, 1, 110, 1, 'AD', 'TRY', '2025-01-03'),
            ('R2', 'TLP-2', 1, {A}, 2, 50, 1, 'AD', 'TRY', '2025-01-04'),
            ('R2', 'TLP-2', 3, {A}, 2, 55, 1, 'AD', 'TRY', '2025-01-05'),
            ('R9', 'TLP-9', 2, {B}, 3, 70, 1, 'AD', 'TRY', '2025-01-06');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, currency, exchange_rate) VALUES
            (1, 'SA-1', {A}, 1, 'TRY', 1.0);
        INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax) VALUES (1, 1, 1, 10, 10);
    """)
    c.commit()
    c.close()


def _k(cid, req, pid):
    from app.routers.quotes import make_key, parse_key
    return make_key(*parse_key(make_key(cid, req, pid)))


K1, K2, KB = (A, "TLP-1", 1), (A, "TLP-2", 2), (B, "TLP-9", 3)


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


def _kaydet(c, ad, keys):
    return c.post("/api/listeler/", json={"ad": ad, "tur": "teklif", "anahtarlar": keys})


# ─── Göç ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def _sema(db_path):
    return _db(db_path, "SELECT type, name, sql FROM sqlite_master WHERE name LIKE 'kayitli_liste%' ORDER BY name")


def test_goc_eski_semaya_tablo_eklenir_eski_liste_aynen_kalir_ve_idempotent(db_path):
    import app.database as database
    database.init_db()
    c = sqlite3.connect(db_path)
    # Tur 19B öncesi şema: metin anahtar tablosu yok; içinde tamsayı kimlikli eski bir liste var
    c.execute("DROP TABLE kayitli_liste_anahtarlari")
    c.execute("INSERT INTO kayitli_listeler(id, ad, tur, sahip_kullanici, olusturma) "
              "VALUES (5, 'Eski liste', 'urun', 1, '2026-09-01 10:00:00')")
    c.executemany("INSERT INTO kayitli_liste_kalemleri(liste_id, kayit_id) VALUES (5, ?)", [(3,), (1,), (2,)])
    c.commit()
    c.close()
    eski_liste = _db(db_path, "SELECT * FROM kayitli_listeler ORDER BY id")
    eski_kalem = _db(db_path, "SELECT liste_id, kayit_id FROM kayitli_liste_kalemleri ORDER BY rowid")
    eski_kalem_sema = _db(db_path, "SELECT sql FROM sqlite_master WHERE name='kayitli_liste_kalemleri'")
    assert not _db(db_path, "SELECT 1 FROM sqlite_master WHERE name='kayitli_liste_anahtarlari'")

    database.init_db()                                                     # göç
    assert _db(db_path, "SELECT * FROM kayitli_listeler ORDER BY id") == eski_liste
    assert _db(db_path, "SELECT liste_id, kayit_id FROM kayitli_liste_kalemleri ORDER BY rowid") == eski_kalem
    assert _db(db_path, "SELECT sql FROM sqlite_master WHERE name='kayitli_liste_kalemleri'") == eski_kalem_sema
    sutunlar = _db(db_path, "PRAGMA table_info(kayitli_liste_anahtarlari)")
    assert [(s[1], s[2], s[3]) for s in sutunlar] == [("liste_id", "INTEGER", 1), ("anahtar", "TEXT", 1)]
    fk = _db(db_path, "PRAGMA foreign_key_list(kayitli_liste_anahtarlari)")
    assert [(f[2], f[3], f[4], f[6]) for f in fk] == [("kayitli_listeler", "liste_id", "id", "CASCADE")]

    # yeni metin kayıt eklenebilir; aynı listeye aynı anahtar ikinci kez girmez
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO kayitli_listeler(id, ad, tur, sahip_kullanici) VALUES (6, 'Teklif', 'teklif', 1)")
    c.execute("INSERT INTO kayitli_liste_anahtarlari(liste_id, anahtar) VALUES (6, '1_X_1')")
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO kayitli_liste_anahtarlari(liste_id, anahtar) VALUES (6, '1_X_1')")
    with pytest.raises(sqlite3.IntegrityError):
        c.execute("INSERT INTO kayitli_liste_anahtarlari(liste_id, anahtar) VALUES (6, NULL)")
    c.commit()
    c.close()

    sema_1, veri_1 = _sema(db_path), _db(db_path, "SELECT * FROM kayitli_liste_anahtarlari")
    database.init_db()                                                     # ikinci koşu: idempotent
    assert _sema(db_path) == sema_1
    assert _db(db_path, "SELECT * FROM kayitli_liste_anahtarlari") == veri_1 == [(6, "1_X_1")]
    assert _db(db_path, "SELECT * FROM kayitli_listeler ORDER BY id")[0] == eski_liste[0]


def test_eski_tamsayi_liste_api_ile_aynen_calisir(ortam, db_path):
    admin, _ = ortam
    r = admin.post("/api/listeler/", json={"ad": "Urunler", "tur": "urun", "kayit_ids": [2, 1, 99]})
    assert r.status_code == 200, r.text
    assert (r.json()["kayit"], r.json()["eklenemeyen"]) == (2, 1)
    a = admin.get(f"/api/listeler/{r.json()['id']}").json()
    assert a["kayit_ids"] == [2, 1] and a["anahtarlar"] == [] and a["silinen"] == 0
    assert [k["id"] for k in a["kayitlar"]] == [2, 1]
    # tamsayı türde anahtar verilemez; teklifte kimlik verilemez
    assert admin.post("/api/listeler/", json={"ad": "x", "tur": "urun", "anahtarlar": ["1_X_1"]}).status_code == 422
    assert admin.post("/api/listeler/", json={"ad": "x", "tur": "teklif", "kayit_ids": [1]}).status_code == 422
    assert admin.post("/api/listeler/", json={"ad": "x", "tur": "teklif"}).status_code == 422


# ─── CRUD ────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_teklif_listesi_kaydet_ac_adlandir_cikar_sil(ortam, db_path):
    admin, _ = ortam
    k1, k2 = _k(*K1), _k(*K2)
    r = _kaydet(admin, "Teklif secimi", [k2, k1, k1, "gecersiz", _k(A, "YOK-1", 1)])
    assert r.status_code == 200, r.text
    lid = r.json()["id"]
    assert (r.json()["tur"], r.json()["kayit"], r.json()["eklenemeyen"]) == ("teklif", 2, 2)
    assert _db(db_path, "SELECT anahtar FROM kayitli_liste_anahtarlari WHERE liste_id=? ORDER BY rowid",
               (lid,)) == [(k2,), (k1,)]
    assert _db(db_path, "SELECT COUNT(*) FROM kayitli_liste_kalemleri WHERE liste_id=?", (lid,))[0][0] == 0

    ls = admin.get("/api/listeler/", params={"tur": "teklif"}).json()["data"]
    assert [(x["id"], x["kayit"], x["silinen"]) for x in ls] == [(lid, 2, 0)]
    a = admin.get(f"/api/listeler/{lid}").json()
    assert a["anahtarlar"] == [k2, k1] and a["kayit_ids"] == []
    assert [(x["anahtar"], x["ad"]) for x in a["kayitlar"]] == [(k2, "TLP-2"), (k1, "TLP-1")]
    assert "Urun 2" in a["kayitlar"][0]["alt"]

    assert admin.put(f"/api/listeler/{lid}", json={"ad": "Yeni ad"}).json()["ad"] == "Yeni ad"
    r = admin.post(f"/api/listeler/{lid}/cikar", json={"anahtarlar": [k1, _k(A, "YOK-1", 1)]})
    assert r.status_code == 200, r.text
    assert (r.json()["cikarilan"], r.json()["cikarilamayan"], r.json()["kayit"]) == (1, 1, 1)
    assert admin.get(f"/api/listeler/{lid}").json()["anahtarlar"] == [k2]
    # teklif listesinden tamsayı kimlikle çıkarılmaz (sessiz 0 değil, 422)
    assert admin.post(f"/api/listeler/{lid}/cikar", json={"kayit_ids": [1]}).status_code == 422
    eylemler = [e for (e,) in _db(db_path, "SELECT action FROM audit_log WHERE action LIKE 'liste_%' ORDER BY id")]
    assert eylemler == ["liste_olustur", "liste_yeniden_adlandir", "liste_kayit_cikar", "liste_kayit_cikar"]

    assert admin.delete(f"/api/listeler/{lid}").status_code == 200
    assert _db(db_path, "SELECT COUNT(*) FROM kayitli_liste_anahtarlari WHERE liste_id=?", (lid,))[0][0] == 0
    assert admin.get(f"/api/listeler/{lid}").status_code == 404


def test_silinmis_teklif_grubu_sayacta_gorunur_sessiz_dusmez(ortam, db_path):
    admin, _ = ortam
    lid = _kaydet(admin, "T", [_k(*K1), _k(*K2)]).json()["id"]
    c = sqlite3.connect(db_path)
    c.execute("DELETE FROM quotes WHERE internal_req_no='TLP-2'")
    c.commit()
    c.close()
    ls = admin.get("/api/listeler/", params={"tur": "teklif"}).json()["data"]
    assert [(x["kayit"], x["silinen"]) for x in ls] == [(1, 1)]
    a = admin.get(f"/api/listeler/{lid}").json()
    assert (a["kayit"], a["silinen"], a["anahtarlar"]) == (1, 1, [_k(*K1)])
    # kayıt listede durur (sayılır, gösterilmez) — sessizce silinmez
    assert _db(db_path, "SELECT COUNT(*) FROM kayitli_liste_anahtarlari WHERE liste_id=?", (lid,))[0][0] == 2


# ─── Yetki ───────────────────────────────────────────────────────────────────────────────────────────────────────

def test_yetki_disi_teklif_grubu_eklenmez_gorunmez_sayilmaz(ortam, db_path):
    admin, izleyici = ortam
    # izleyici (yalnız A) B grubunu ekleyemez: görünmeyen = bulunmayan (eklenemeyen, ikisi ayrılmaz)
    r = _kaydet(izleyici, "Iz", [_k(*K1), _k(*KB)])
    assert r.status_code == 200, r.text
    assert (r.json()["kayit"], r.json()["eklenemeyen"]) == (1, 1)
    assert _kaydet(izleyici, "Iz2", [_k(*KB)]).status_code == 400
    # yöneticinin listesindeki B grubu: izleyici bu listeyi hiç göremez (kişisel)
    lid = _kaydet(admin, "Adm", [_k(*K1), _k(*KB)]).json()["id"]
    assert admin.get(f"/api/listeler/{lid}").json()["kayit"] == 2
    assert izleyici.get(f"/api/listeler/{lid}").status_code == 404
    assert izleyici.put(f"/api/listeler/{lid}", json={"ad": "x"}).status_code == 404
    assert izleyici.post(f"/api/listeler/{lid}/cikar", json={"anahtarlar": [_k(*K1)]}).status_code == 404
    assert izleyici.delete(f"/api/listeler/{lid}").status_code == 404
    assert _db(db_path, "SELECT COUNT(*) FROM kayitli_liste_anahtarlari WHERE liste_id=?", (lid,))[0][0] == 2
    # izleyicinin kendi listesinde sonradan yetki dışına düşen grup görünmez ve SİLİNEN sayılmaz
    c = sqlite3.connect(db_path)
    iz_lid = r.json()["id"]
    c.execute("INSERT INTO kayitli_liste_anahtarlari(liste_id, anahtar) VALUES (?, ?)", (iz_lid, _k(*KB)))
    c.commit()
    c.close()
    a = izleyici.get(f"/api/listeler/{iz_lid}").json()
    assert (a["kayit"], a["silinen"], a["anahtarlar"]) == (1, 0, [_k(*K1)])
    assert "Firma B" not in str(a) and "TLP-9" not in str(a) and "Urun B" not in str(a)
    # yetki dışı grup çıkarılamaz ve listede olduğu sızmaz
    r = izleyici.post(f"/api/listeler/{iz_lid}/cikar", json={"anahtarlar": [_k(*KB)]})
    assert (r.json()["cikarilan"], r.json()["cikarilamayan"]) == (0, 1)


# ─── Excel satır sayısı ─────────────────────────────────────────────────────────────────────────────────────────

def test_teklif_listesi_excel_satir_sayisi_listedekiyle_ayni(ortam):
    from openpyxl import load_workbook
    admin, izleyici = ortam
    lid = _kaydet(admin, "X", [_k(*K1), _k(*K2), _k(*KB)]).json()["id"]
    keys = admin.get(f"/api/listeler/{lid}").json()["anahtarlar"]
    r = admin.get("/api/export/quotes.xlsx", params=[("keys", k) for k in keys])
    assert r.status_code == 200, r.text
    ws = load_workbook(io.BytesIO(r.content))["Teklifler"]
    satirlar = [row for row in ws.iter_rows(values_only=True) if row and row[0] in ("A01", "B02")]
    assert len(satirlar) == len(keys) == 3
    iz_lid = _kaydet(izleyici, "Y", [_k(*K1), _k(*KB)]).json()["id"]
    keys = izleyici.get(f"/api/listeler/{iz_lid}").json()["anahtarlar"]
    r = izleyici.get("/api/export/quotes.xlsx", params=[("keys", k) for k in keys])
    ws = load_workbook(io.BytesIO(r.content))["Teklifler"]
    assert len([row for row in ws.iter_rows(values_only=True) if row and row[0] in ("A01", "B02")]) == 1


# ─── Ek (KAPI): birleştirme anahtarı taşır · ürünsüz grup açıkça reddedilir · quotes.product_id dizini ─────────────

def _liste_durumu(c, lid):
    a = c.get(f"/api/listeler/{lid}").json()
    return a["kayit"], a["silinen"], a["anahtarlar"]


def test_urun_birlestirme_ve_geri_alma_teklif_listesi_anahtarini_tasir(ortam, db_path):
    admin, _ = ortam
    c = sqlite3.connect(db_path)
    # aynı talepte (TLP-1) ürün 2 için ayrı grup: birleşince K1 ile AYNI gruba düşer (çakışma yolu)
    c.execute(f"INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, "
              f"currency, quote_date) VALUES ('R1', 'TLP-1', 2, {A}, 2, 120, 1, 'AD', 'TRY', '2025-01-07')")
    c.commit()
    c.close()
    k1, k2, kb, k1u2 = _k(*K1), _k(*K2), _k(*KB), _k(A, "TLP-1", 2)
    lid = _kaydet(admin, "Uc grup", [k1, k2, kb]).json()["id"]
    lid2 = _kaydet(admin, "Cakisan", [k1, k1u2]).json()["id"]
    assert _liste_durumu(admin, lid) == (3, 0, [k1, k2, kb])
    once = _db(db_path, "SELECT liste_id, anahtar FROM kayitli_liste_anahtarlari ORDER BY liste_id, rowid")

    r = admin.post("/api/veri-duzeltme/benzer/birlestir", json={"varlik": "urun", "kalan_id": 1, "ids": [2]})
    assert r.status_code == 200, r.text
    k2_yeni = _k(A, "TLP-2", 1)
    assert _liste_durumu(admin, lid) == (3, 0, [k1, k2_yeni, kb])          # "artık bulunmuyor" yok
    assert _liste_durumu(admin, lid2) == (1, 0, [k1])                       # iki grup tek gruba düştü: tek kalem

    g = admin.post("/api/veri-duzeltme/geri-al", json={"degisiklik_id": r.json()["degisiklik_id"]})
    assert g.status_code == 200, g.text
    assert _liste_durumu(admin, lid) == (3, 0, [k1, k2, kb])
    assert _liste_durumu(admin, lid2)[:2] == (2, 0)
    assert _db(db_path, "SELECT liste_id, anahtar FROM kayitli_liste_anahtarlari ORDER BY liste_id, anahtar") == \
        sorted(once)


def test_urunsuz_teklif_grubu_aciklikla_reddedilir(ortam, db_path):
    from app.services.kimlik import numara_anahtari
    admin, _ = ortam
    c = sqlite3.connect(db_path)
    c.execute(f"INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, "
              f"currency, quote_date) VALUES ('R5', 'TLP-5', 1, {A}, NULL, 10, 1, 'AD', 'TRY', '2025-01-08')")
    c.commit()
    c.close()
    urunsuz = f"{A}_{numara_anahtari('TLP-5')}_None"
    gruplar = {g["key"] for g in admin.get("/api/quotes/comparisons", params={"limit": 100}).json()["data"]}
    assert urunsuz in gruplar                                              # ekranda seçilebilen gerçek anahtar
    r = _kaydet(admin, "Karma", [_k(*K1), urunsuz])
    assert r.status_code == 200, r.text
    assert (r.json()["kayit"], r.json()["eklenemeyen"], r.json()["urunsuz"]) == (1, 1, 1)
    r = _kaydet(admin, "Yalniz urunsuz", [urunsuz])
    assert r.status_code == 400 and "ürünü yok" in r.json()["detail"], r.text


def test_quotes_product_id_dizini_gocte_kurulur_ve_idempotent(db_path):
    import app.database as database
    database.init_db()
    c = sqlite3.connect(db_path)
    c.execute("DROP INDEX idx_quotes_product")                             # eski veritabanı taklidi
    c.commit()
    c.close()
    database.init_db()
    database.init_db()
    c = sqlite3.connect(db_path)
    try:
        assert _db(db_path, "SELECT sql FROM sqlite_master WHERE name='idx_quotes_product'") == \
            [("CREATE INDEX idx_quotes_product ON quotes(product_id)",)]
        plan = " ".join(r[3] for r in c.execute("EXPLAIN QUERY PLAN SELECT id FROM quotes WHERE product_id IN (1, 2)"))
        assert "idx_quotes_product" in plan
    finally:
        c.close()


# ─── Tur 19D: denetim bulguları (DENETIM-19AB B1 · T1 · Ş2) ──────────────────────────────────────────────────────

def _anahtarlar(db_path, lid=None):
    if lid is None:
        return _db(db_path, "SELECT liste_id, anahtar FROM kayitli_liste_anahtarlari ORDER BY liste_id, anahtar")
    return [r[0] for r in _db(db_path, "SELECT anahtar FROM kayitli_liste_anahtarlari WHERE liste_id=? ORDER BY anahtar",
                              (lid,))]


def _veri_uygula(c, kapsam):
    s = c.post("/api/settings/veri/sayim", json=kapsam)
    assert s.status_code == 200, s.text
    sj = s.json()
    u = c.post("/api/settings/veri/uygula", json={**kapsam, "onay": sj["onay_metni"], "beklenen_toplam": sj["toplam"],
                                                  "beklenen_geri_donen": sj["toplam_geri_donen"]})
    assert u.status_code == 200, u.text
    return sj, u.json()


def _etiketler(j):
    return {t["etiket"]: t["satir"] for t in j["tablolar"]}


def test_veri_silme_teklif_liste_anahtarini_da_siler_kimlik_yeniden_kullanilinca_dirilmez(ortam, db_path):
    """B1 (denetçi K2): firma B silinince B'nin teklif grubu listeden düşer ve sayımda 'liste teklif grubu' olarak
    görünür; aynı kimlik (firma 2 / ürün 3 / TLP-9) yeniden verilince eski liste ilgisiz grubu GÖSTERMEZ."""
    admin, _ = ortam
    lid = _kaydet(admin, "L", [_k(*K1), _k(*KB)]).json()["id"]
    kapsam = {"islem": "sil", "firmalar": [B], "turler": ["siparis", "talep", "teklif", "cari"]}
    sj, uj = _veri_uygula(admin, kapsam)
    assert _etiketler(sj).get("liste teklif grubu") == 1, sj["tablolar"]          # ön izleme söyler
    assert (sj["listeler"]["kalem"], sj["listeler"]["adlar"]) == (1, ["L"])
    assert _etiketler(uj).get("liste teklif grubu") == 1
    assert _anahtarlar(db_path, lid) == [_k(*K1)]                                 # yetim kalmadı
    assert _liste_durumu(admin, lid) == (1, 0, [_k(*K1)])
    assert _db(db_path, "SELECT COUNT(*) FROM companies WHERE id=?", (B,))[0][0] == 0
    # kimlik yeniden kullanımı: yeni firma (id 2) + yeni ürün (id 3) + aynı talep no
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(code, name) VALUES ('Z99', 'Yeni Ilgisiz Firma')")
    c.execute("INSERT INTO products(code, name) VALUES ('Z-URUN', 'Ilgisiz Urun')")
    c.execute("INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, "
              "currency, quote_date) SELECT 'RX', 'TLP-9', 1, (SELECT id FROM companies WHERE code='Z99'), "
              "(SELECT id FROM products WHERE code='Z-URUN'), 5, 1, 'AD', 'TRY', '2026-01-01'")
    c.commit()
    c.close()
    assert _db(db_path, "SELECT id FROM companies WHERE code='Z99'")[0][0] == B   # kimlik gerçekten yeniden verildi
    assert _liste_durumu(admin, lid) == (1, 0, [_k(*K1)])


def test_veri_silme_grubun_bir_teklifi_kalirsa_anahtar_kalir(ortam, db_path):
    """Grup yalnız TÜM teklifleri silinince düşer: tarih aralığıyla grubun bir teklifi silinip biri kalırsa anahtar kalır."""
    admin, _ = ortam
    lid = _kaydet(admin, "L", [_k(*K1), _k(*K2)]).json()["id"]
    sj, _uj = _veri_uygula(admin, {"islem": "sil", "turler": ["teklif"], "baslangic": "2025-01-03",
                                   "bitis": "2025-01-04"})   # K1'in 2. teklifi + K2'nin 1. teklifi
    assert _etiketler(sj).get("teklif") == 2, sj["tablolar"]
    assert "liste teklif grubu" not in _etiketler(sj)
    assert _anahtarlar(db_path, lid) == sorted([_k(*K1), _k(*K2)])
    assert _liste_durumu(admin, lid) == (2, 0, [_k(*K1), _k(*K2)])


def test_yukleme_geri_alma_teklif_liste_anahtarini_da_siler(admin_client, db_path):
    """B1 yükleme geri alma yolu: geri alınan yüklemenin eklediği teklif grubu listeden düşer ve sayılır; yüklemenin
    yalnız GÜNCELLEDİĞİ (eski değerine dönen) grup listede kalır."""
    from tests.test_t14f_veri_yonetimi import QH, QM, _yukle
    _yukle(admin_client, QH, [["TG-1", "A1", "Uyd Ted", "Uyd Vida", 10, "01.03.2024"]], QM, "quotes")
    r2 = _yukle(admin_client, QH, [["TG-1", "A1", "Uyd Ted", "Uyd Vida", 20, "02.03.2024"],
                                   ["TG-2", "A1", "Uyd Ted", "Uyd Vida", 30, "03.03.2024"]], QM, "quotes")["import_run_id"]
    gruplar = {r[0]: _k(r[1], r[0], r[2])
               for r in _db(db_path, "SELECT internal_req_no, company_id, product_id FROM quotes")}
    lid = _kaydet(admin_client, "G", [gruplar["TG-1"], gruplar["TG-2"]]).json()["id"]
    sj, _uj = _veri_uygula(admin_client, {"islem": "geri_al", "run_id": r2})
    assert _etiketler(sj).get("liste teklif grubu") == 1, sj["tablolar"]
    assert sj["listeler"]["kalem"] == 1
    assert _anahtarlar(db_path, lid) == [gruplar["TG-1"]]
    assert _liste_durumu(admin_client, lid) == (1, 0, [gruplar["TG-1"]])


def _seed_firma_ikizi(db_path):
    """Aynı firmanın iki yazımı (kod 'A01' / 'A 01' tek numara anahtarına düşer) → CLI firma birleştirmesi birleştirir."""
    c = sqlite3.connect(db_path)
    c.executescript("""
        INSERT INTO companies(id, code, name) VALUES (1, 'A01', 'Firma A'), (2, 'A 01', 'Firma A');
        INSERT INTO suppliers(id, name, vkn) VALUES (1, 'T1', '11'), (2, 'T2', '22');
        INSERT INTO products(id, code, name) VALUES (1, 'U1', 'Urun 1');
        INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, currency,
                           quote_date) VALUES
            ('R1', 'TLP-1', 1, 2, 1, 100, 1, 'AD', 'TRY', '2025-01-02'),
            ('R1', 'TLP-1', 2, 2, 1, 110, 1, 'AD', 'TRY', '2025-01-03'),
            ('R2', 'TLP-2', 1, 1, 1, 50, 1, 'AD', 'TRY', '2025-01-04'),
            ('R3', 'TLP-3', 1, 1, 1, 60, 1, 'AD', 'TRY', '2025-01-05'),
            ('R3', 'TLP-3', 2, 2, 1, 61, 1, 'AD', 'TRY', '2025-01-06');
    """)
    c.commit()
    c.close()


def _firma_birlestir(db_path, tmp_path):
    from app.services import birlestir as Bi
    plan = Bi.calistir(db_path, uygula=True, gunluk_dizin=str(tmp_path))
    birlesen = [k for k in plan["birlesen"] if k["varlik"] == "firma"]
    assert len(birlesen) == 1, plan.get("atlanan")
    assert (birlesen[0]["kalan"]["id"], [b["id"] for b in birlesen[0]["birlesenler"]]) == (1, [2])
    return birlesen[0]


def _firma_geri_al(db_path, kayit):
    from app.services import birlestir as Bi
    conn = sqlite3.connect(db_path)
    conn.isolation_level = None
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("BEGIN")
        Bi.geri_al(conn, kayit)
        conn.execute("COMMIT")
    finally:
        conn.close()


def test_firma_birlestirme_ve_geri_alma_teklif_listesi_anahtarini_tasir(admin_client, db_path, tmp_path):
    """T1 (denetçi K1): firma birleştirme (yalnız CLI yolu) birleşenin grup anahtarını kalana taşır; liste kalanı zaten
    içeriyorsa kalem düşer (tek grup); geri alma tabloyu birebir eski hâline döndürür."""
    k_b, k_a3, k_b3 = _k(2, "TLP-1", 1), _k(1, "TLP-3", 1), _k(2, "TLP-3", 1)
    _seed_firma_ikizi(db_path)
    r = _kaydet(admin_client, "F", [k_b, k_a3, k_b3])
    assert r.status_code == 200 and r.json()["kayit"] == 3, r.text
    lid = r.json()["id"]
    once = _anahtarlar(db_path)
    kayit = _firma_birlestir(db_path, tmp_path)
    assert kayit["teklif_liste"] == {"tasinan": [[lid, k_b, _k(1, "TLP-1", 1)]], "dusen": [[lid, k_b3, k_a3]]}
    assert _anahtarlar(db_path, lid) == sorted([_k(1, "TLP-1", 1), k_a3])
    a = admin_client.get(f"/api/listeler/{lid}").json()
    assert (a["kayit"], a["silinen"]) == (2, 0)                                  # "artık bulunmuyor" yok
    _firma_geri_al(db_path, kayit)
    assert _anahtarlar(db_path) == once
    a = admin_client.get(f"/api/listeler/{lid}").json()
    assert (a["kayit"], a["silinen"]) == (3, 0)


def test_firma_birlestirme_geri_alma_kullanicinin_cikardigi_grubu_geri_getirmez(admin_client, db_path, tmp_path):
    """Ş2: birleşmede düşen kalem (liste birleşik grubu zaten içeriyordu) geri almada YALNIZ birleşik grup hâlâ listedeyse
    geri gelir — kullanıcı birleşik grubu sonradan listeden çıkardıysa eski grup dirilmez."""
    k_b, k_a3, k_b3 = _k(2, "TLP-1", 1), _k(1, "TLP-3", 1), _k(2, "TLP-3", 1)
    _seed_firma_ikizi(db_path)
    lid = _kaydet(admin_client, "F", [k_b, k_a3, k_b3]).json()["id"]
    kayit = _firma_birlestir(db_path, tmp_path)
    c = admin_client.post(f"/api/listeler/{lid}/cikar", json={"anahtarlar": [k_a3]})
    assert c.status_code == 200 and c.json()["cikarilan"] == 1, c.text
    _firma_geri_al(db_path, kayit)
    assert _anahtarlar(db_path, lid) == [k_b]                                    # TLP-3 (iki yazım da) dönmez


def test_urun_birlestirme_iki_birlesen_tek_gruba_geri_alma_ikisini_de_dondurur(ortam, db_path):
    """Ş2 düzeltmesinin sınırı: iki birleşen aynı gruba düşer (biri taşınır, öteki düşer); geri alma ikisini de geri
    getirir — düşen kalemin koşulu (birleşik grup listede) taşınanın geri dönüşünden ÖNCE sınanır."""
    admin, _ = ortam
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit,
                           currency, quote_date) VALUES
            ('R5', 'TLP-5', 1, {A}, 2, 10, 1, 'AD', 'TRY', '2025-02-01'),
            ('R5', 'TLP-5', 1, {A}, 3, 11, 1, 'AD', 'TRY', '2025-02-02');
    """)
    c.commit()
    c.close()
    k52, k53 = _k(A, "TLP-5", 2), _k(A, "TLP-5", 3)
    lid = _kaydet(admin, "Iki", [k52, k53]).json()["id"]
    r = admin.post("/api/veri-duzeltme/benzer/birlestir", json={"varlik": "urun", "kalan_id": 1, "ids": [2, 3]})
    assert r.status_code == 200, r.text
    assert _anahtarlar(db_path, lid) == [_k(A, "TLP-5", 1)]
    g = admin.post("/api/veri-duzeltme/geri-al", json={"degisiklik_id": r.json()["degisiklik_id"]})
    assert g.status_code == 200, g.text
    assert _anahtarlar(db_path, lid) == sorted([k52, k53])
