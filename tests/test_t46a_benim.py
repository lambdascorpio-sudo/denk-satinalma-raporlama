"""Tur 46-A — Mesaj 34 "Benim verilerim" arka ucu: users.satinalmaci_adlari (şema karar 2026-10-09), ben ucu,
kullanıcı CRUD (normalleştirme, bir ad = bir kullanıcı → 409, yalnız yönetici), satınalmacı adı listesi ucu, sistem
görünümü (açanın adına çözülür; kişi izni yoksa yok; ad tanımsızsa uyarı), süzgeç alan listesinde `tur` ve kümülatif sayı.
"""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from tests.test_firma_yetki_detektor import _giris, _izleyici_ac, _kisi_iznini_ac
from tests.test_t45c_suzgec import _seed

TANIMSIZ = "Profilinizde satınalmacı adı tanımlı değil — yöneticinize iletin"


def _oturum(ad, yeni):
    from app.main import app
    c = TestClient(app)
    _giris(c, ad, "Gecici-1234", yeni)
    return c


@pytest.fixture
def ortam(admin_client, db_path):
    """Seed (t45c): Ali = 1, 3 (eski extra), 5 · Veli = 2. elif + hakan kişi izinli (tüm firmalar), seda izinsiz."""
    _seed(db_path)
    ad = admin_client
    uid = {"elif": _izleyici_ac(ad, "elif", tum=True), "hakan": _izleyici_ac(ad, "hakan", tum=True)}
    _kisi_iznini_ac(ad)
    uid["seda"] = _izleyici_ac(ad, "seda", tum=True)          # kişi izni yok (izin açıldıktan SONRA eklendi)
    oturum = {"elif": _oturum("elif", "Elif-Kaya-2026"), "hakan": _oturum("hakan", "Hakan-Cakir-2026"),
              "seda": _oturum("seda", "Seda-Isik-2026")}
    return ad, uid, oturum


def _adlari_yaz(admin, uid, adlar, beklenen=200):
    r = admin.put(f"/api/auth/users/{uid}", json={"satinalmaci_adlari": adlar})
    assert r.status_code == beklenen, r.text
    return r


def _kullanici(admin, uid):
    return next(u for u in admin.get("/api/auth/users").json() if u["id"] == uid)


# ── 1) şema ──────────────────────────────────────────────────────────────────────────────────────────────────────

def test_sema_sutunu_var_ve_goc_es_guclu(client, db_path):
    from app.database import goc_satinalmaci_adlari, get_db
    conn = get_db()
    try:
        assert "satinalmaci_adlari" in {r[1] for r in conn.execute("PRAGMA table_info(users)")}
    finally:
        conn.close()
    eski = sqlite3.connect(":memory:")          # göç öncesi users tablosu (sütunsuz, satırlı)
    eski.row_factory = sqlite3.Row
    eski.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT, display_name TEXT)")
    eski.execute("INSERT INTO users(username) VALUES ('a')")
    eski.commit()
    assert goc_satinalmaci_adlari(eski) is True
    assert goc_satinalmaci_adlari(eski) is False          # ikinci koşu: dokunmaz
    satir = eski.execute("SELECT username, satinalmaci_adlari FROM users").fetchone()
    assert tuple(satir) == ("a", None)                     # mevcut veri korunur, yeni alan tanımsız


# ── 2) ben ucu ───────────────────────────────────────────────────────────────────────────────────────────────────

def test_ben_ucu_adlar_ve_kisi_izni(ortam):
    ad, uid, o = ortam
    me = o["elif"].get("/api/auth/me").json()
    assert me["kisi_izni"] is True and me["satinalmaci_adlari"] == []
    _adlari_yaz(ad, uid["elif"], ["Ali"])
    assert o["elif"].get("/api/auth/me").json()["satinalmaci_adlari"] == ["Ali"]
    # Tur 47-L (KAPI kararı): kendi adları kişi izninden BAĞIMSIZ döner (kendi verisiyle süzmek izin istemez)
    _adlari_yaz(ad, uid["seda"], ["Veli"])
    me = o["seda"].get("/api/auth/me").json()
    assert me["kisi_izni"] is False and me["satinalmaci_adlari"] == ["Veli"]


# ── 3) kullanıcı CRUD ────────────────────────────────────────────────────────────────────────────────────────────

def test_crud_normallestirir_tekrarsiz_ve_bosaltir(ortam):
    ad, uid, _ = ortam
    _adlari_yaz(ad, uid["elif"], ["  Ali ", "Ali", "", "E.KAYA "])
    u = _kullanici(ad, uid["elif"])
    assert u["satinalmaci_adlari"] == ["Ali", "E.KAYA"] and u["kisi_izni"] is True
    assert _kullanici(ad, uid["seda"])["satinalmaci_adlari"] == [] and _kullanici(ad, uid["seda"])["kisi_izni"] is False
    _adlari_yaz(ad, uid["elif"], [])                       # boş liste = tanımsız
    assert _kullanici(ad, uid["elif"])["satinalmaci_adlari"] == []
    _adlari_yaz(ad, uid["elif"], "Ali", beklenen=400)      # liste değil
    _adlari_yaz(ad, uid["elif"], ["A​li"], beklenen=400)


def test_baskasina_bagli_ad_409_ve_bagli_kullanici_adi(ortam):
    ad, uid, _ = ortam
    _adlari_yaz(ad, uid["elif"], ["Ali"])
    r = _adlari_yaz(ad, uid["hakan"], ["Veli", " Ali "], beklenen=409)
    assert "elif" in r.json()["detail"] and "Ali" in r.json()["detail"]
    assert _kullanici(ad, uid["hakan"])["satinalmaci_adlari"] == []          # hiçbir şey yazılmadı
    _adlari_yaz(ad, uid["elif"], ["Ali"])                                    # kendi adını yeniden yazmak serbest
    r = ad.post("/api/auth/users", json={"username": "yeni", "password": "Gecici-1234", "role": "viewer",
                                         "satinalmaci_adlari": ["Ali"]})
    assert r.status_code == 409, r.text
    assert all(u["username"] != "yeni" for u in ad.get("/api/auth/users").json())
    r = ad.post("/api/auth/users", json={"username": "yeni", "password": "Gecici-1234", "role": "viewer",
                                         "satinalmaci_adlari": ["Veli"]})
    assert r.status_code == 200, r.text
    assert next(u for u in ad.get("/api/auth/users").json() if u["username"] == "yeni")["satinalmaci_adlari"] == ["Veli"]


def test_yonetici_disi_403(ortam):
    _, uid, o = ortam
    assert o["elif"].put(f"/api/auth/users/{uid['elif']}", json={"satinalmaci_adlari": ["Ali"]}).status_code == 403
    assert o["elif"].get("/api/users/satinalmaci-adlari").status_code == 403
    assert o["seda"].get("/api/users/satinalmaci-adlari").status_code == 403


# ── 4) ad listesi ucu ────────────────────────────────────────────────────────────────────────────────────────────

def test_satinalmaci_ad_listesi_sayi_ve_bagli_kullanici(ortam):
    ad, uid, _ = ortam
    _adlari_yaz(ad, uid["elif"], ["Ali", "ESKI-AD"])
    r = ad.get("/api/users/satinalmaci-adlari")
    assert r.status_code == 200, r.text
    adlar = {x["ad"]: x for x in r.json()["adlar"]}
    assert adlar["Ali"]["siparis"] == 3 and adlar["Ali"]["bagli"] == {"id": uid["elif"], "ad": "elif"}
    assert adlar["Veli"]["siparis"] == 1 and adlar["Veli"]["bagli"] is None
    assert adlar["ESKI-AD"]["siparis"] == 0                       # bağlı ama dökümde yok: listede kalır
    assert [x["ad"] for x in r.json()["adlar"]][:2] == ["Ali", "Veli"]      # sipariş sayısına göre
    assert {x["ad"]: x["siparis"] for x in ad.get("/api/users/satinalmaci-adlari",
                                                  params={"company_id": 2}).json()["adlar"]}["Ali"] == 1


# ── 5) sistem görünümü "Benim verilerim" ─────────────────────────────────────────────────────────────────────────

def test_sistem_gorunumu_ilk_ve_acanin_adina_cozulur(ortam):
    ad, uid, o = ortam
    _adlari_yaz(ad, uid["elif"], ["Ali", "A|B"])
    r = o["elif"].post("/api/views", json={"name": "Aa ilk", "screen": "ozet", "state": {"f": ["evrak_tipi:PO001"]}})
    assert r.status_code == 200, r.text
    lst = o["elif"].get("/api/views", params={"screen": "ozet", "sistem": 1}).json()
    # geri uyum: bayraksız istek eski liste (sistem görünümünü tanımayan istemci)
    assert [x["id"] for x in o["elif"].get("/api/views", params={"screen": "ozet"}).json()] == [r.json()["id"]]
    assert [x["id"] for x in lst] == [0, r.json()["id"]] and lst[1]["system"] is False     # sistem görünümü İLK
    g = lst[0]
    assert g["id"] == 0 and g["name"] == "Benim verilerim" and g["system"] is True and g["warnings"] == []
    assert g["state"]["f"] == ["satinalmaci:Ali|A\\|B"] and g["state"]["benim"] is True
    # tablo görünümü ekranında yok (sayfa süzgecidir)
    assert all(x["id"] != 0 for x in o["elif"].get("/api/views", params={"screen": "tablo-siparisler", "sistem": 1}).json())
    # değiştirilemez / silinemez
    assert o["elif"].put("/api/views/0", json={"name": "x"}).status_code == 403
    assert o["elif"].delete("/api/views/0").status_code == 403
    # açılan süzgeç veri ucunda Ali'nin siparişleri
    r = o["elif"].get("/api/orders/", params={"f": "satinalmaci:Ali", "page_size": 100})
    assert sorted(d["id"] for d in r.json()["data"]) == [1, 3, 5]


def test_ad_tanimsiz_uyari_ve_izinsiz_hic_yok(ortam):
    _, _, o = ortam
    g = o["hakan"].get("/api/views", params={"sistem": 1}).json()[0]
    assert g["id"] == 0 and g["state"]["f"] == [] and g["warnings"] == [TANIMSIZ]
    assert all(x["id"] != 0 and x["name"] != "Benim verilerim" for x in o["seda"].get("/api/views", params={"sistem": 1}).json())
    # Tur 47-L: benim işareti açanın KENDİ adlarına çözülür → izinsiz kullanıcı da kaydeder; başkasının adı yine 403
    r = o["seda"].post("/api/views", json={"name": "b", "screen": "ozet", "state": {"benim": True}})
    assert r.status_code == 200, r.text
    r = o["seda"].post("/api/views", json={"name": "c", "screen": "ozet", "state": {"f": ["satinalmaci:Ali"]}})
    assert r.status_code == 403, r.text


def test_paylasilan_gorunumde_benim_acanin_adina_doner(ortam):
    ad, uid, o = ortam
    _adlari_yaz(ad, uid["elif"], ["Ali"])
    _adlari_yaz(ad, uid["hakan"], ["Veli"])
    r = o["elif"].post("/api/views", json={"name": "Benim PO001", "screen": "ozet", "shared": True,
                                           "state": {"benim": True, "f": ["evrak_tipi:PO001"]}})
    assert r.status_code == 200, r.text
    assert r.json()["state"]["f"] == ["satinalmaci:Ali", "evrak_tipi:PO001"]
    vid = r.json()["id"]
    hk = next(x for x in o["hakan"].get("/api/views").json() if x["id"] == vid)
    assert hk["state"]["f"] == ["satinalmaci:Veli", "evrak_tipi:PO001"] and hk["dropped"] == 0
    # Tur 47-L: kişi izni olmayan açan: benim KENDİ adına çözülür (tanımsızsa uyarı), Ali'nin adı geçmez
    sd = next(x for x in o["seda"].get("/api/views").json() if x["id"] == vid)
    assert all("satinalmaci" not in f for f in sd["state"]["f"])
    assert sd["dropped"] == 0 and TANIMSIZ in sd["warnings"]
    _adlari_yaz(ad, uid["seda"], ["SIsik"])
    sd = next(x for x in o["seda"].get("/api/views").json() if x["id"] == vid)
    assert sd["state"]["f"] == ["satinalmaci:SIsik", "evrak_tipi:PO001"] and sd["dropped"] == 0
    # adı tanımsız açan: görünüm açılır, uyarı
    _adlari_yaz(ad, uid["hakan"], [])
    hk = next(x for x in o["hakan"].get("/api/views").json() if x["id"] == vid)
    assert hk["state"]["f"] == ["evrak_tipi:PO001"] and TANIMSIZ in hk["warnings"]


# ── 6) süzgeç alanları: tür + kümülatif sayı ─────────────────────────────────────────────────────────────────────

def test_fields_tur_alani_ve_para_tarih_menude(ortam):
    ad, _, o = ortam
    fl = ad.get("/api/filters/fields").json()
    tur = {x["field"]: x["tur"] for x in fl["fields"]}
    assert tur["tutar"] == "para" and tur["donem_tarihi"] == "tarih"
    assert tur["evrak_tipi"] == "liste" and tur["tedarikci"] == "liste" and tur["urun"] == "liste"
    assert tur["teklif_no"] == "metin" and tur["talep_no"] == "metin"
    assert set(tur.values()) <= {"liste", "metin", "sayi", "para", "tarih"}
    assert "kategori_agaci" not in tur                      # bağlantı süzgeci hâlâ menüde yok
    assert "satinalmaci" not in {x["field"] for x in o["seda"].get("/api/filters/fields").json()["fields"]}


def test_count_adim_kumulatif(ortam):
    ad, _, _ = ortam
    r = ad.get("/api/filters/count", params={"f": ["evrak_tipi:PO001", "satinalmaci:Ali"], "adim": 1}).json()
    assert [a["orders"] for a in r["adimlar"]] == [3, 2] and r["orders"] == 2
    assert [a["field"] for a in r["adimlar"]] == ["evrak_tipi", "satinalmaci"]
    assert "adimlar" not in ad.get("/api/filters/count", params={"f": "evrak_tipi:PO001"}).json()


# ── 7) KAPI sözleşme eki: serbest alan türü, termin tarihi + termin_gecmis, count kalem/tutar ───────────────────

def _termin_seed(db_path):
    c = sqlite3.connect(db_path)
    c.executescript("""
        UPDATE order_items SET promised_date = '2026-01-20', delivery_status = 'Hiç'   WHERE id = 1;
        -- Tur 47 A: teslim edilmiş = stok girişi dolu (kullanıcı tanımı 3); 'OK' kalemin stok girişi verilir
        UPDATE order_items SET promised_date = '2026-01-20', delivery_status = 'OK', stock_entry_date = '2026-01-18'
            WHERE id = 2;
        UPDATE order_items SET promised_date = '2026-09-01', delivery_status = 'Hiç'   WHERE id = 3;
        UPDATE order_items SET promised_date = '2026-03-15', delivery_status = 'Kısmen', line_status = 'kapandi'
            WHERE id = 4;
        UPDATE order_items SET promised_date = '2026-04-01', delivery_status = 'Kısmen' WHERE id = 5;
        INSERT INTO order_items(id, order_id, product_id, amount_excl_tax, promised_date, delivery_status, line_status)
            VALUES (6, 2, 1, 500, '2026-02-01', 'Hiç', 'iptal');
    """)
    c.commit()
    c.close()


def test_fields_serbest_liste_ve_termin_tarihi(ortam, db_path):
    ad, _, _ = ortam
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO field_registry(key, label, entity, source) VALUES ('proje_kodu', 'Proje kodu', "
              "'purchase_orders', 'test')")
    c.execute("""UPDATE purchase_orders SET extra = '{"proje_kodu":"P1"}' WHERE id = 1""")
    c.commit()
    c.close()
    _termin_seed(db_path)
    fl = ad.get("/api/filters/fields").json()
    tur = {x["field"]: x["tur"] for x in fl["fields"]}
    assert tur["alan:proje_kodu"] == "liste" and tur["soz_teslim"] == "tarih"
    lv = {x["field"]: x["level"] for x in fl["fields"]}
    assert lv["soz_teslim"] == "kalem"


def test_termin_gecmis_risk_tanimiyla_ayni_kume(ortam, db_path):
    ad, _, _ = ortam
    _termin_seed(db_path)
    r = ad.get("/api/filters/count", params={"f": "soz_teslim~termin_gecmis:"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["orders"] == 2 and b["kalem"] == 2                     # kalem 1 (Hiç) + 5 (Kısmen); 2 OK, 3 bekliyor,
    assert "termini geçmiş" in b["filters"][0]["text"]              # 4 kapanmış, 6 iptal dışarıda
    oids = sorted(d["id"] for d in ad.get("/api/orders/", params={"f": "soz_teslim~termin_gecmis:",
                                                                   "page_size": 100}).json()["data"])
    assert oids == [1, 5]
    # parite: TEK sınıflama (icgoru.termin_sinifi, Risk › Gecikmiş açık kalem) aynı kalemleri gecikmiş sayar
    from app.database import get_db
    from app.services.analytics import icgoru as I, metrikler as M
    conn = get_db()
    try:
        ref = M.ref_date_firma(conn, None)
        gecikmis = {dict(k)["id"] for k in conn.execute(
            "SELECT id, line_status, promised_date, delivery_status, stock_entry_date, quantity, received_qty FROM order_items")
            if I.termin_sinifi(dict(k), ref)[0] in I.GECIKMIS_KALEM_SINIF}
    finally:
        conn.close()
    assert gecikmis == {1, 5}
    # yalnız termin tarihinde; değer almaz
    assert ad.get("/api/filters/count", params={"f": "donem_tarihi~termin_gecmis:"}).status_code == 400
    assert ad.get("/api/filters/count", params={"f": "soz_teslim~termin_gecmis:2026-01-01"}).status_code == 400


def test_count_kalem_ve_tl_tutar(ortam, db_path):
    ad, _, _ = ortam
    _termin_seed(db_path)                                          # kalem 6 iptal: sayılmaz, tutara girmez
    b = ad.get("/api/filters/count", params={"f": "evrak_tipi:PO001"}).json()
    assert b["orders"] == 3 and b["kalem"] == 4 and b["tutar_try"] == 110100.0 and b["kur_yok"] == 0
    # kalem düzeyi süzgeç: yalnız eşleşen kalemler (TL-1 → kalem 1 ve 3)
    b = ad.get("/api/filters/count", params={"f": "talep_no:TL-1"}).json()
    assert b["orders"] == 2 and b["kalem"] == 2 and b["tutar_try"] == 30100.0
    # kur yok kalem tutara girmez, ayrı sayılır
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET exchange_rate = NULL WHERE id = 2")
    c.commit()
    c.close()
    b = ad.get("/api/filters/count", params={"f": "evrak_tipi:PO001"}).json()
    assert b["kalem"] == 4 and b["tutar_try"] == 80100.0 and b["kur_yok"] == 1
    # hiç tutar yoksa None (0 değil)
    b = ad.get("/api/filters/count", params={"f": "evrak_tipi:YOK"}).json()
    assert b["orders"] == 0 and b["kalem"] == 0 and b["tutar_try"] is None


# ── 46-A denetim test açıkları (M3b/M3c, M6) ─────────────────────────────────────────────────────────────────────

def test_409_islem_ici_kontrol_tek_basina_korur(ortam, monkeypatch):
    """Ön kontrol yarışta geçilirse (başka istek arada adı aldı) yazmayla AYNI işlemdeki kontrol yine 409 verir."""
    import app.routers.auth as A
    ad, uid, _ = ortam
    _adlari_yaz(ad, uid["elif"], ["Ali"])
    gercek = A.satinalmaci_cakismasi
    sayac = {"n": 0}

    def ilki_gecer(conn, adlar, u):          # yarış benzetimi: ön kontrol "boş" görür, işlem içindeki gerçek kontrol
        sayac["n"] += 1
        if sayac["n"] == 1:
            return None
        return gercek(conn, adlar, u)
    monkeypatch.setattr(A, "satinalmaci_cakismasi", ilki_gecer)
    _adlari_yaz(ad, uid["hakan"], ["Ali"], beklenen=409)
    assert sayac["n"] >= 2 and _kullanici(ad, uid["hakan"])["satinalmaci_adlari"] == []
    sayac["n"] = 0
    r = ad.post("/api/auth/users", json={"username": "yaris", "password": "Gecici-1234", "role": "viewer",
                                         "satinalmaci_adlari": ["Ali"]})
    assert r.status_code == 409 and sayac["n"] >= 2
    assert all(u["username"] != "yaris" for u in ad.get("/api/auth/users").json())


def test_409_on_kontrol_tek_basina_korur(ortam, monkeypatch):
    """İşlem içindeki kontrol devre dışı olsa da ön kontrol 409 verir (iki katman da ayrı ayrı ölçülür)."""
    import app.routers.auth as A
    ad, uid, _ = ortam
    _adlari_yaz(ad, uid["elif"], ["Ali"])
    gercek = A.satinalmaci_cakismasi
    sayac = {"n": 0}

    def yalniz_ilki(conn, adlar, u):
        sayac["n"] += 1
        return gercek(conn, adlar, u) if sayac["n"] == 1 else None
    monkeypatch.setattr(A, "satinalmaci_cakismasi", yalniz_ilki)
    _adlari_yaz(ad, uid["hakan"], ["Ali"], beklenen=409)
    assert _kullanici(ad, uid["hakan"])["satinalmaci_adlari"] == []


def test_count_tum_kalemler_kur_yok_ise_tutar_none(ortam, db_path):
    ad, _, _ = ortam
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET currency = 'USD', exchange_rate = NULL")
    c.execute("UPDATE order_items SET currency = NULL, exchange_rate = NULL")
    c.commit()
    c.close()
    b = ad.get("/api/filters/count").json()
    assert b["kalem"] > 0 and b["tutar_try"] is None and b["kur_yok"] == b["kalem"]
