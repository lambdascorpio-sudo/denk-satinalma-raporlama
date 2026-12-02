"""Tur 14B — Karşılaştır, seçim kapsamı (Toplu analiz), kayıtlı listeler. Uydurma fixture (gerçek ad/kod yok)."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

A, B = 1, 2


from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _seed(db_path):
    c = sqlite3.connect(db_path)
    c.executescript(f"""
        INSERT INTO companies(id, code, name) VALUES ({A}, 'KA', 'Kurgu Firma A'), ({B}, 'KB', 'Kurgu Firma B');
        INSERT INTO suppliers(id, name, vkn) VALUES (1, 'Kurgu Ted 1', '100'), (2, 'Kurgu Ted 2', '200'),
                                                   (3, 'Kurgu Ted B', '300');
        INSERT INTO products(id, code, name, unit) VALUES (1, 'KU-1', 'Kurgu Urun 1', 'AD'), (2, 'KU-2', 'Kurgu Urun 2', 'AD'),
            (3, 'KU-3', 'Kurgu Urun Euro', 'AD'), (4, 'KU-4', 'Kurgu Urun Alimsiz', 'AD'), (5, 'KU-5', 'Kurgu Urun B', 'AD');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, request_date, approval_date, currency,
                                    exchange_rate, source) VALUES
            (1, 'S-1', {A}, 1, '2025-01-01', '2025-01-05', 'TRY', 1, 'SA'),
            (2, 'S-2', {A}, 2, '2025-03-01', '2025-03-04', 'TRY', 1, 'SA'),
            (3, 'S-3', {A}, 1, '2025-06-01', '2025-06-10', 'TRY', 1, 'SA'),
            (4, 'S-4', {A}, 2, '2025-08-01', '2025-08-02', 'EUR', 40, 'SA'),
            (5, 'S-5', {A}, 1, '2024-02-01', '2024-02-02', 'TRY', 1, 'SA'),
            (6, 'S-6', {B}, 3, '2025-05-01', '2025-05-02', 'TRY', 1, 'SA');
        INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax,
                                delivery_status, invoice_status, received_qty, stock_entry_date) VALUES
            (1, 1, 1, 10, 'AD', 10, 100, 'OK', 'OK', 10, '2025-01-15'),
            (2, 1, 2, 10, 'AD', 5, 50, 'OK', 'OK', 10, '2025-01-15'),
            (3, 2, 1, 10, 'AD', 12, 120, 'Hiç', 'Hiç', 0, NULL),
            (4, 2, 2, 10, 'AD', 5, 50, 'OK', 'OK', 10, '2025-03-20'),
            (5, 3, 1, 10, 'AD', 11, 110, 'OK', 'OK', 10, '2025-06-20'),
            (6, 4, 3, 10, 'AD', 2, 20, 'OK', 'OK', 10, '2025-08-12'),
            (7, 5, 4, 1, 'AD', 99, 99, 'OK', 'OK', 1, '2024-02-10'),
            (8, 6, 5, 1, 'AD', 777777, 777777, 'OK', 'OK', 1, '2025-05-10');
    """)
    c.commit()
    c.close()


@pytest.fixture
def api(admin_client, db_path):
    _seed(db_path)
    return admin_client


def _izleyici(admin, ad, firmalar):
    r = admin.post("/api/auth/users", json={"username": ad, "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200, r.text
    uid = next(u["id"] for u in admin.get("/api/auth/users").json() if u["username"] == ad)
    _firma_ver(admin, uid, firmalar, tum=False)
    from app.main import app
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"username": ad, "password": "Gecici-1234"}).status_code == 200
    assert c.post("/api/auth/change-password", json={"old_password": "Gecici-1234",
                                                      "new_password": "Kurgu-Sifre-2026"}).status_code == 200
    return c


def _satir(j, anahtar):
    return next(s for s in j["satirlar"] if s.get("anahtar") == anahtar)["degerler"]


def test_urun_karsilastir_isaret_kurallari(api):
    j = api.get("/api/karsilastir/urun", params={"id": [1, 2, 3, 4, 999], "year": 2025}).json()
    assert [s["bulunamadi"] for s in j["sutunlar"]] == [False, False, False, False, True]
    harcama = _satir(j, "harcama_try")
    assert harcama[0]["deger"] == 330 and harcama[0]["dayanak"] == "3 siparişten"
    assert all(h["isaret"] is None for h in harcama)                    # harcama işaretsiz (PUAN 1)
    assert all(h["isaret"] is None for h in _satir(j, "siparis"))       # sipariş sayısı işaretsiz
    assert harcama[3]["deger"] is None and harcama[3]["not"] == "bu süzgeçte alım yok"   # 0 değil
    assert harcama[4]["not"] == "bulunamadı"
    ted = _satir(j, "tedarikci_sayisi")
    assert [h["deger"] for h in ted[:3]] == [2, 2, 1] and ted[2]["isaret"] == "en_kotu" and ted[0]["isaret"] == "en_iyi"
    fiyat = _satir(j, "son_fiyat")
    # TRY/AD: ürün 1 son fiyat 11, ürün 2 = 5 → 2 en iyi, 1 en kötü; EUR ürün işaret ALMAZ (farklı para birimi)
    assert (fiyat[0]["deger"], fiyat[0]["isaret"]) == (11, "en_kotu")
    assert (fiyat[1]["deger"], fiyat[1]["isaret"]) == (5, "en_iyi")
    assert fiyat[2]["para_birimi"] == "EUR" and fiyat[2]["isaret"] is None and fiyat[2]["tl_karsiligi"] == 80
    d = _satir(j, "degisim_12_ay")
    assert d[0]["deger"] == 10.0 and d[0]["dayanak"] == "3 alımdan"      # 10 → 11 (ilk/son alım günü)
    assert d[1]["deger"] == 0.0
    assert d[0]["isaret"] == "en_kotu" and d[1]["isaret"] == "en_iyi"
    assert d[2]["deger"] is None and d[2]["not"] == "tek alım günü"
    paneller = {(p["para_birimi"], p["birim"]) for p in j["fiyat_serileri"]}
    assert paneller == {("TL", "AD"), ("EUR", "AD")}                    # para birimi ayrı panel


def test_karsilastir_sayi_siniri(api):
    assert api.get("/api/karsilastir/urun", params={"id": [1]}).status_code == 400
    assert api.get("/api/karsilastir/urun", params={"id": list(range(1, 8))}).status_code == 400
    assert api.get("/api/karsilastir/urun").status_code == 400


def test_tedarikci_karsilastir_ortak_urun(api):
    j = api.get("/api/karsilastir/tedarikci", params={"id": [1, 2], "year": 2025}).json()
    ou = j["ortak_urunler"]
    assert ou["hepsinde"] == 2 and ou["ciftler"] == [{"a": 1, "b": 2, "ortak_urun": 2}]
    u1 = next(s for s in ou["satirlar"] if s["urun_id"] == 1)
    assert [h["deger"] for h in u1["fiyatlar"]] == [11, 12]
    assert u1["fiyatlar"][0]["isaret"] == "en_iyi" and u1["fiyatlar"][1]["isaret"] == "en_kotu"
    otif = _satir(j, "otif")
    assert otif[0]["deger"] == 100 and otif[1]["deger"] < 100 and otif[0]["isaret"] == "en_iyi"
    assert all(h["isaret"] is None for h in _satir(j, "harcama_try"))


def test_kalem_karsilastir(api):
    j = api.get("/api/karsilastir/kalem", params={"id": [1, 3, 6]}).json()
    f = _satir(j, "birim_fiyat")
    assert (f[0]["isaret"], f[1]["isaret"], f[2]["isaret"]) == ("en_iyi", "en_kotu", None)
    t = _satir(j, "onay_teslim_gun")
    assert t[0]["deger"] == 10 and t[1]["deger"] is None


def test_teklif_karsilastir_bulunamayan(api):
    r = api.get("/api/karsilastir/teklif", params={"key": ["yok-1", "yok-2"]})
    assert r.status_code == 200 and all(s["bulunamadi"] for s in r.json()["sutunlar"])


def test_toplu_analiz_kalem_duzeyi_ve_kesisim(api):
    j = api.get("/api/secim/analiz", params={"tur": "urun", "id": [1, 4, 999], "year": 2025}).json()
    k = j["kapsam"]
    assert (k["secilen"], k["bulunamayan"], k["gorunen"], k["suzgecte"], k["suzgec_disi"]) == (3, 1, 2, 1, 1)
    assert k["suzgec_disi_ids"] == [4]
    # yalnız ürün 1 ve 4'ün kalemleri (siparişteki ürün 2 kalemi GİRMEZ). Tur 18E6 KAPI kararı: seçim süzgeçten
    # BAĞIMSIZ — 2025 süzgecinin dışındaki ürün 4 kalemi (2024, 99) da analizde; suzgec_disi yalnız bilgi
    assert j["ozet"]["harcama_try"] == 429 and j["ozet"]["kalem"] == 4 and j["ozet"]["tedarikci"] == 2
    assert len(j["egilim"]) == 12 and any(a["harcama_try"] is None for a in j["egilim"])   # boş ay null
    assert j["yogunlasma"]["ilk"][0]["pay_pct"] == pytest.approx(309 / 429 * 100, abs=0.01)
    assert j["fiyat_degisimi"]["medyan_pct"] == 10.0
    assert api.get("/api/secim/analiz", params={"tur": "yok", "id": [1]}).status_code == 400


def test_toplu_analiz_tum_tedarikci_ve_pay_toplami(api, db_path):
    """Tur 80: kart seçimdeki tedarikçileri adıyla, harcama sırasıyla verir; iptal kalem paya girmez; tedarikçisi boş
    harcama kendi satırında (pay toplamı %100); kuru olmayan tedarikçi paya girmez, ayrı sayılır."""
    c = sqlite3.connect(db_path)
    c.executescript("""
        INSERT INTO suppliers(id, name, vkn) VALUES (11, 'Kurgu Ted 11', '11'), (12, 'Kurgu Ted 12', '12'),
            (13, 'Kurgu Ted 13', '13'), (14, 'Kurgu Ted 14', '14'), (15, 'Kurgu Ted 15', '15');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, request_date, approval_date, currency,
                                    exchange_rate, source) VALUES
            (21, 'S-21', 1, 11, '2025-02-01', '2025-02-02', 'TRY', 1, 'SA'),
            (22, 'S-22', 1, 12, '2025-02-01', '2025-02-02', 'TRY', 1, 'SA'),
            (23, 'S-23', 1, 13, '2025-02-01', '2025-02-02', 'TRY', 1, 'SA'),
            (24, 'S-24', 1, 14, '2025-02-01', '2025-02-02', 'EUR', NULL, 'SA'),
            (25, 'S-25', 1, 15, '2025-02-01', '2025-02-02', 'TRY', 1, 'SA'),
            (26, 'S-26', 1, NULL, '2025-02-01', '2025-02-02', 'TRY', 1, 'SA');
        INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax, delivery_status,
                                invoice_status, received_qty, line_status) VALUES
            (31, 21, 2, 1, 'AD', 400, 400, 'OK', 'OK', 1, NULL),
            (32, 22, 2, 1, 'AD', 300, 300, 'OK', 'OK', 1, NULL),
            (33, 23, 2, 1, 'AD', 200, 200, 'OK', 'OK', 1, NULL),
            (34, 24, 2, 1, 'AD', 5, 5, 'OK', 'OK', 1, NULL),
            (35, 25, 2, 1, 'AD', 9000, 9000, 'Hiç', 'Hiç', 0, 'iptal'),
            (36, 26, 2, 1, 'AD', 100, 100, 'OK', 'OK', 1, NULL);
    """)
    c.commit()
    c.close()
    j = api.get("/api/secim/analiz", params={"tur": "urun", "id": [2]}).json()
    y = j["yogunlasma"]
    assert [t["tedarikci"] for t in y["ilk"]] == ["Kurgu Ted 11", "Kurgu Ted 12", "Kurgu Ted 13", "Kurgu Ted 1", "Kurgu Ted 2"]
    assert y["diger"] == {"tedarikci": 0, "harcama_try": None, "pay_pct": None}
    assert y["tedarikcisiz"]["harcama_try"] == 100
    assert y["harcamasiz_tedarikci"] == 1                      # Ted 14: yalnız kursuz kalem; Ted 15: yalnız iptal, sayılmaz
    assert j["ozet"]["tedarikci"] == 6
    assert sum(t["pay_pct"] for t in y["ilk"]) + y["tedarikcisiz"]["pay_pct"] == pytest.approx(100, abs=0.05)


def test_toplu_analiz_tedarikci_ust_siniri_diger_satiri(api, db_path):
    """Tur 80: 12'den çok tedarikçide ilk 12 adıyla, kalan "Diğer"; pay toplamı yine %100."""
    c = sqlite3.connect(db_path)
    for i in range(40, 55):
        c.execute("INSERT INTO suppliers(id, name, vkn) VALUES (?, ?, ?)", (i, f"Kurgu Ted {i}", str(i)))
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, request_date, approval_date, currency,"
                  " exchange_rate, source) VALUES (?, ?, 1, ?, '2025-02-01', '2025-02-02', 'TRY', 1, 'SA')", (i, f"S-{i}", i))
        c.execute("INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax,"
                  " delivery_status, invoice_status, received_qty) VALUES (?, ?, 2, 1, 'AD', ?, ?, 'OK', 'OK', 1)",
                  (i, i, 100 + i, 100 + i))
    c.commit()
    c.close()
    y = api.get("/api/secim/analiz", params={"tur": "urun", "id": [2]}).json()["yogunlasma"]
    assert len(y["ilk"]) == 12 and y["ilk"][0]["tedarikci"] == "Kurgu Ted 54"
    harcamalar = [t["harcama_try"] for t in y["ilk"]]
    assert harcamalar == sorted(harcamalar, reverse=True)
    assert y["diger"]["tedarikci"] == 5                        # 15 yeni + Ted 1 ve Ted 2 = 17 tedarikçi
    assert sum(t["pay_pct"] for t in y["ilk"]) + y["diger"]["pay_pct"] == pytest.approx(100, abs=0.05)


def test_secim_parametresi_mevcut_ucu_daraltir(api):
    tum = api.get("/api/analytics/kpis", params={"year": 2025}).json()
    dar = api.get("/api/analytics/kpis", params={"year": 2025, "secim": "tedarikci:2"}).json()
    assert tum != dar
    assert api.get("/api/analytics/kpis", params={"secim": "urun:1"}).status_code == 400
    assert api.get("/api/analytics/kpis", params={"secim": "tedarikci:x"}).status_code == 400


def test_po_filter_acik_alanlar_secimi_almaz():
    """Önbellekli hesaplar (alanlar=() veren) seçimi almaz — önbellek anahtarında seçim yok."""
    from app.filters import Secim, po_filter, secim_ayarla
    secim_ayarla(Secim("tedarikci", (7,)))
    try:
        assert "supplier_id IN" in po_filter(izinli=None, sutun=())[0]
        assert "supplier_id IN" not in po_filter(izinli=None, sutun=(), alanlar=())[0]
        assert "supplier_id IN" not in po_filter(alias="q", izinli=None, sutun=())[0]
    finally:
        secim_ayarla(None)


def test_izleyici_b_kaydi_bulunamayanla_ayni(api):
    iz = _izleyici(api, "kurgu_izle", [A])
    b = iz.get("/api/karsilastir/urun", params={"id": [1, 5]}).json()
    yok = iz.get("/api/karsilastir/urun", params={"id": [1, 999]}).json()
    assert b["satirlar"] == yok["satirlar"] and "777777" not in str(b)
    s = iz.get("/api/secim/analiz", params={"tur": "tedarikci", "id": [1, 3]}).json()
    assert s["kapsam"]["bulunamayan"] == 1 and "777777" not in str(s)


def test_kayitli_liste_yasam_dongusu(api, db_path):
    r = api.post("/api/listeler/", json={"ad": "Kurgu grup", "tur": "urun", "kayit_ids": [1, 2, 999]})
    assert r.status_code == 200 and r.json()["kayit"] == 2 and r.json()["eklenemeyen"] == 1
    lid = r.json()["id"]
    assert [x["id"] for x in api.get("/api/listeler/").json()["data"]] == [lid]
    ac = api.get(f"/api/listeler/{lid}").json()
    assert ac["kayit_ids"] == [1, 2] and ac["silinen"] == 0 and ac["kayitlar"][0]["ad"] == "Kurgu Urun 1"
    iz = _izleyici(api, "kurgu_iz2", [A])
    assert iz.get(f"/api/listeler/{lid}").status_code == 404           # kişisel
    assert iz.delete(f"/api/listeler/{lid}").status_code == 404
    assert iz.get("/api/listeler/").json()["data"] == []
    # izleyici B ürününü listeye koyamaz (görünmüyor)
    r2 = iz.post("/api/listeler/", json={"ad": "x", "tur": "urun", "kayit_ids": [5]})
    assert r2.status_code == 400
    c = sqlite3.connect(db_path)
    c.execute("DELETE FROM products WHERE id = 2")
    c.commit()
    c.close()
    ac = api.get(f"/api/listeler/{lid}").json()
    assert ac["kayit_ids"] == [1] and ac["silinen"] == 1
    assert api.delete(f"/api/listeler/{lid}").json() == {"ok": True}
    assert api.get(f"/api/listeler/{lid}").status_code == 404


def test_liste_yetki_disi_kayit_gorunmez(api):
    lid = api.post("/api/listeler/", json={"ad": "Karma", "tur": "urun", "kayit_ids": [1, 5]}).json()["id"]
    ac = api.get(f"/api/listeler/{lid}").json()
    assert ac["kayit_ids"] == [1, 5]
    # yönetici listesi; kalemleri izleyici yetkisiyle süzülür (doğrudan fonksiyonla)
    from app.database import gecici_kapsam, get_db
    from app.routers.listeler import _durum
    with gecici_kapsam(frozenset({A})):
        conn = get_db()
        try:
            d = _durum(conn, "urun", [1, 5])
        finally:
            conn.close()
    assert d == {"gorunen": [1], "silinen": 0}


def test_migrate_idempotent(db_path, client):
    from app.database import _migrate
    c = sqlite3.connect(db_path)
    _migrate(c)
    _migrate(c)
    tablolar = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    c.close()
    assert {"kayitli_listeler", "kayitli_liste_kalemleri"} <= tablolar


# ── Tur 14H-FIX-B (DENETIM-14H-B 3b · 3f · Ş1 · Ş2) ───────────────────────────────────────────────────

def _ek(db_path, sql):
    c = sqlite3.connect(db_path)
    c.executescript(sql)
    c.commit()
    c.close()
    from app.services.analytics import icgoru as I
    I.onbellek_temizle()


def test_iptal_kalem_kur_yok_sayilmaz_tum_ekranlar_ayni(api, db_path):
    """3b: kursuz döviz İPTAL kalem harcamada 0 ve 'kur yok' sayısına GİRMEZ; karşılaştır, toplu analiz, ürün listesi
    ve veri düzeltme aynı sayıyı verir (burada 1 = yalnız iptal olmayan kursuz kalem)."""
    _ek(db_path, """
      INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, request_date, approval_date, currency,
                                  exchange_rate, source) VALUES (7, 'S-7', 1, 1, '2025-07-01', '2025-07-02', 'EUR', NULL, 'SA');
      INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax, delivery_status,
                              invoice_status, received_qty, line_status) VALUES
        (9, 7, 2, 1, 'AD', 3, 3, 'Hiç', 'Hiç', 0, 'iptal'),
        (10, 7, 2, 1, 'AD', 3, 3, 'OK', 'OK', 1, NULL);
    """)
    k = api.get("/api/karsilastir/urun", params={"id": [1, 2], "year": 2025}).json()
    kars = _satir(k, "harcama_try")[1]["kur_yok"]
    s = api.get("/api/secim/analiz", params={"tur": "urun", "id": [2], "year": 2025}).json()
    p = api.get("/api/products/", params={"year": 2025}).json()
    urun = next(r for r in p.get("rows", p.get("data", [])) if r.get("product_id") == 2)["missing_rate_items"]
    from app.database import get_db
    from app.services import veri_duzeltme as VD
    conn = get_db()
    try:
        vd = VD._istatistik(conn, "products", [2])[2]["kur_yok"]
    finally:
        conn.close()
    assert (kars, s["ozet"]["kur_yok_kalem"], s["risk"]["kur_yok_kalem"], urun, vd) == (1, 1, 1, 1, 1)


def test_kalem_karsilastir_termin_gecikme_satiri(api, db_path):
    """3f: termin içe aktarılıyor → kalem karşılaştırmasında gecikme satırı; termin yoksa 'veri yok' (0 değil)."""
    _ek(db_path, "UPDATE order_items SET promised_date = '2025-04-01' WHERE id = 3;"
                 "UPDATE order_items SET promised_date = '2025-01-20' WHERE id = 1;")
    j = api.get("/api/karsilastir/kalem", params={"id": [1, 2, 3]}).json()
    g = _satir(j, "termin_gecikme_gun")
    assert g[0]["deger"] == 0                                    # zamanında teslim
    assert g[1]["deger"] is None and g[1]["not"] == "veri yok"    # termin boş
    assert g[2]["deger"] == 123                                  # açık, veri tarihi 2025-08-02 − termin
    assert "içe aktarılmıyor" not in j["basis"]["termin"]


def test_teklif_fiyat_araligi_isareti_para_birimine_gore(api, db_path):
    """Ş1 (PUAN 12 karar 1): fiyat aralığı işareti yalnız aynı para biriminde; farklı pb'de işaret yok."""
    _ek(db_path, """
      INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, currency,
                         quote_date) VALUES
        ('R1', 'T-1', 1, 1, 1, 10, 1, 'AD', 'TRY', '2025-01-01'), ('R1', 'T-1', 2, 1, 1, 12, 1, 'AD', 'TRY', '2025-01-02'),
        ('R2', 'T-2', 1, 1, 2, 5, 1, 'AD', 'EUR', '2025-01-01'), ('R2', 'T-2', 2, 1, 2, 8, 1, 'AD', 'EUR', '2025-01-02'),
        ('R3', 'T-3', 1, 1, 3, 10, 1, 'AD', 'TRY', '2025-01-01'), ('R3', 'T-3', 2, 1, 3, 15, 1, 'AD', 'TRY', '2025-01-02');
    """)
    from app.routers.quotes import make_key
    k1, k2, k3 = make_key(1, "T-1", 1), make_key(1, "T-2", 2), make_key(1, "T-3", 3)
    farkli = _satir(api.get("/api/karsilastir/teklif", params={"key": [k1, k2]}).json(), "fiyat_araligi")
    assert [h["deger"] is not None for h in farkli] == [True, True]
    assert all(h["isaret"] is None for h in farkli)
    ayni = _satir(api.get("/api/karsilastir/teklif", params={"key": [k1, k3]}).json(), "fiyat_araligi")
    assert [h["isaret"] for h in ayni] == ["en_iyi", "en_kotu"]


def test_iptal_kalem_teslimsiz_faturali_icgorusu_yok(api, db_path):
    """Ş2: 'Teslim yok ama fatura var' iptal kalemi dışlar (IPTAL_DISI; faturalı teslimsiz paneliyle aynı tanım)."""
    _ek(db_path, """
      INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax, delivery_status,
                              invoice_status, received_qty, line_status) VALUES
        (11, 1, 1, 1, 'AD', 10, 10, 'Hiç', 'OK', 0, 'iptal'),
        (12, 1, 1, 1, 'AD', 10, 10, 'Hiç', 'OK', 0, NULL);
    """)
    assert "Teslim yok ama fatura var" in api.get("/api/icgoru/kalem/12").text
    assert "Teslim yok ama fatura var" not in api.get("/api/icgoru/kalem/11").text
