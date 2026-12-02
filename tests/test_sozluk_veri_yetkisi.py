"""Tur 5 F: kod sözlüğü + sütun bazlı veri yetkisi (AĞIR yüzey: kimlik/yetki + şema).

Tohum uydurmadır (gerçek firma/kod yok). Sızıntı detektörü (her uç, kural dışı + boş değerli kayıt):
tests/test_firma_yetki_detektor.py — bu dosya sözlük CRUD'u, yönetim ucunu, önizleme = gerçek uç eşitliğini,
içgörü önbellek anahtarını, kayıtlı görünüm ayıklamasını, migrate idempotentliğini ve yedek/geri dönüşü sınar."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from tests.test_firma_yetki_detektor import (A, B, PO_A1, PO_A2, PO_B_ORTAK, PO_S_BOS, PO_S_TIP, _giris,
                                             _izleyici_ac, _kural_ver, _seed_sutun)

EVRAK_PO001 = [{"field": "evrak_tipi", "values": ["PO001"]}]


def _izleyici(admin, ad, firmalar=None, tum=False, kurallar=None):
    uid = _izleyici_ac(admin, ad, firmalar, tum=tum)
    if kurallar is not None:
        _kural_ver(admin, uid, kurallar)
    from app.main import app
    c = TestClient(app)
    _giris(c, ad, "Gecici-1234", "Sozluk-Izleyici-26")
    return uid, c


@pytest.fixture
def ortam(admin_client, db_path):
    _seed_sutun(db_path)
    return admin_client


# ── Kod sözlüğü ────────────────────────────────────────────────────────────────

def test_sozluk_crud_ve_izleyici_yazamaz(ortam, db_path):
    admin = ortam
    r = admin.post("/api/settings/sozluk", json={"field": "evrak_tipi", "code": " PO001 ", "label": "Yurtiçi"})
    assert r.status_code == 200 and r.json()["code"] == "PO001"
    assert admin.post("/api/settings/sozluk", json={"field": "evrak_tipi", "code": "PO009", "label": "Hizmet"}).status_code == 200
    # ad değiştirme (upsert) — kod değişmez
    assert admin.post("/api/settings/sozluk", json={"field": "evrak_tipi", "code": "PO001", "label": "Yurtiçi satınalma"}).status_code == 200
    d = admin.get("/api/settings/sozluk").json()
    ev = next(f for f in d["fields"] if f["field"] == "evrak_tipi")
    kayit = {e["code"]: e for e in ev["entries"]}
    assert kayit["PO001"]["label"] == "Yurtiçi satınalma" and kayit["PO001"]["count"] == 3 and kayit["PO001"]["in_data"]
    assert kayit["PO009"]["in_data"] is False and kayit["PO009"]["count"] == 0          # "veride yok", silinmez
    assert {u["code"] for u in ev["unlabeled"]} == {"GIZLI-B-TIP", "GIZLI-B-S-TIP"}    # etiketsiz kod uyarısı
    assert any(a["field"] == "odeme_yontemi" for a in d["available_fields"])
    assert not any(a["field"] == "tedarikci" for a in d["available_fields"])           # kimlik alanı adla görünür
    # geçersiz: kimlik alanı, bilinmeyen alan, boş ad/kod
    for govde in ({"field": "tedarikci", "code": "1", "label": "x"}, {"field": "yok_alan", "code": "a", "label": "x"},
                  {"field": "evrak_tipi", "code": "  ", "label": "x"}, {"field": "evrak_tipi", "code": "a", "label": " "},
                  {"field": "alan:yok_anahtar", "code": "a", "label": "x"}):
        assert admin.post("/api/settings/sozluk", json=govde).status_code == 400, govde
    # izleyici yazamaz, silemez
    _, iz = _izleyici(admin, "soz_iz", [A])
    assert iz.post("/api/settings/sozluk", json={"field": "evrak_tipi", "code": "PO001", "label": "X"}).status_code == 403
    assert iz.post("/api/settings/sozluk/sil", json={"field": "evrak_tipi", "code": "PO001"}).status_code == 403
    # sil → yeniden ham kodla
    assert admin.post("/api/settings/sozluk/sil", json={"field": "evrak_tipi", "code": "PO009"}).status_code == 200
    assert admin.post("/api/settings/sozluk/sil", json={"field": "evrak_tipi", "code": "PO009"}).status_code == 404
    k = sqlite3.connect(db_path)
    islemler = [r[0] for r in k.execute("SELECT action FROM audit_log WHERE action LIKE 'sozluk_%' AND ok=1")]
    k.close()
    assert islemler.count("sozluk_kaydet") == 3 and islemler.count("sozluk_sil") == 1


def test_sozluk_izleyici_yalniz_kendi_kapsamindaki_kodlari_gorur(ortam):
    admin = ortam
    for kod, ad in (("PO001", "Yurtiçi"), ("GIZLI-B-S-TIP", "Gizli tip"), ("GIZLI-B-TIP", "B tipi")):
        admin.post("/api/settings/sozluk", json={"field": "evrak_tipi", "code": kod, "label": ad})
    _, iz = _izleyici(admin, "soz_kisitli", [A], kurallar=EVRAK_PO001)
    d = iz.get("/api/settings/sozluk").json()
    assert d["labels"] == {"evrak_tipi": {"PO001": "Yurtiçi"}}
    ev = d["fields"][0]
    assert "unlabeled" not in ev and "available_fields" not in d
    assert [e["count"] for e in ev["entries"]] == [2]                     # yalnız kural içi siparişler
    assert "Gizli tip" not in str(d) and "B tipi" not in str(d)


def test_suzgec_deger_listesi_ve_cipte_sozluk_adi_kod_kaybolmaz(ortam):
    admin = ortam
    admin.post("/api/settings/sozluk", json={"field": "evrak_tipi", "code": "PO001", "label": "Yurtiçi"})
    v = admin.get("/api/filters/values", params={"field": "evrak_tipi"}).json()
    po = next(x for x in v["values"] if x["value"] == "PO001")
    assert po["label"] == "Yurtiçi"                                          # ad + kod (value) birlikte
    diger = next(x for x in v["values"] if x["value"] == "GIZLI-B-TIP")
    assert diger["label"] == "GIZLI-B-TIP"                                   # etiketsiz: ham kod, uydurma yok
    c = admin.get("/api/filters/count", params={"f": "evrak_tipi:PO001"}).json()
    assert c["filters"][0]["values"] == ["PO001"] and c["filters"][0]["value_labels"] == ["Yurtiçi"]


# ── Veri yetkisi: yönetim ucu ──────────────────────────────────────────────────

def test_veri_yetkisi_yonetim_ucu_dogrulama_ve_izleyici_yazamaz(ortam):
    """Tur 35-A: kural yazımı profil düzenlemesinden (`PUT /api/auth/profiller/{id}`, aynı `_kurallari_dogrula`);
    eski `PUT /users/{uid}/veri-yetkisi` kaldırıldı (404/405)."""
    admin = ortam
    uid, iz = _izleyici(admin, "vy", [A])
    for kurallar in (None, "x", [{"field": "evrak_tipi", "values": []}],
                     [{"field": "tedarikci", "values": ["1"]}],      # kimlik alanı kural olamaz
                     [{"field": "firma_kodu", "values": ["A01"]}],   # firma yetkisidir
                     [{"field": "birim", "values": ["AD"]}],         # kalem alanı kural olamaz
                     [{"field": "alan:serbest", "values": ["x"]}],   # kalem serbest alanı
                     [{"field": "evrak_tipi", "values": ["a"]}, {"field": "evrak_tipi", "values": ["b"]}],
                     [{"field": "evrak_tipi", "values": [" "]}],
                     [{"field": "evrak_tipi", "values": [1]}]):
        _kural_ver(admin, uid, kurallar, beklenen=400)
    assert admin.put(f"/api/auth/users/{uid}/veri-yetkisi", json={"kurallar": []}).status_code in (404, 405)
    pid = next(x for x in admin.get("/api/auth/users").json() if x["id"] == uid)["profil"]["id"]
    assert iz.put(f"/api/auth/profiller/{pid}", json={}).status_code == 403
    assert iz.post("/api/auth/profiller/kapsam-onizleme", json={"tum_firmalar": True, "firmalar": [],
                                                                 "kurallar": []}).status_code == 403
    assert iz.get("/api/auth/veri-yetkisi/alanlar").status_code == 403
    # serbest SİPARİŞ alanı kural olabilir
    ok = _kural_ver(admin, uid, [{"field": "alan:po_serbest", "values": ["a-po"]}])
    assert ok.status_code == 200
    u = next(x for x in admin.get("/api/auth/users").json() if x["id"] == uid)
    assert u["veri_yetkisi"] == [{"field": "alan:po_serbest", "label": "PO Serbest", "values": [{"value": "a-po", "label": "a-po"}]}]
    assert iz.get("/api/analytics/kpis").json()["order_count"] == 1           # yalnız PO_A1 (po_serbest=a-po)


def test_yetki_degisikligi_oturum_yenilemeden_gecerli_ve_me(ortam):
    admin = ortam
    admin.post("/api/settings/sozluk", json={"field": "evrak_tipi", "code": "PO001", "label": "Yurtiçi"})
    uid, iz = _izleyici(admin, "canli", [A])
    assert iz.get("/api/analytics/kpis").json()["order_count"] == 4           # A: PO_A1, PO_A2, PO_S_TIP, PO_S_BOS
    assert iz.get("/api/auth/me").json()["veri_yetkisi"] == []
    _kural_ver(admin, uid, EVRAK_PO001)
    assert iz.get("/api/analytics/kpis").json()["order_count"] == 2
    me = iz.get("/api/auth/me").json()
    assert me["veri_yetkisi"] == [{"field": "evrak_tipi", "label": "Sipariş tipi",
                                   "values": [{"value": "PO001", "label": "Yurtiçi"}]}]
    _kural_ver(admin, uid, [])
    assert iz.get("/api/analytics/kpis").json()["order_count"] == 4


def test_yonetici_kisitsiz_kural_olsa_bile(ortam, db_path):
    admin = ortam
    k = sqlite3.connect(db_path)
    k.execute("INSERT INTO user_field_rules(user_id, field, value) SELECT id, 'evrak_tipi', 'YOK' FROM users WHERE role='admin'")
    k.commit()
    k.close()
    assert admin.get("/api/analytics/kpis").json()["order_count"] == 6


def test_bos_degerli_kayit_kisitli_alanda_gizli_kisitsiz_alanda_gorunur(ortam):
    """PO_S_BOS: evrak tipi boşluk, talep eden dolu. Sipariş tipi kuralında görünmez; yalnız talep eden kuralında
    (değeri eşleşirse) görünür — kısıtlanmamış alandaki boşluk kaydı gizlemez."""
    admin = ortam
    _, iz1 = _izleyici(admin, "bos1", [A], kurallar=[{"field": "evrak_tipi", "values": ["PO001", "GIZLI-B-S-TIP"]}])
    ids = {o["id"] for o in iz1.get("/api/orders/", params={"page_size": 100}).json()["data"]}
    assert ids == {PO_A1, PO_A2, PO_S_TIP}
    _, iz2 = _izleyici(admin, "bos2", [A], kurallar=[{"field": "talep_eden", "values": ["GIZLI-B-S-TALEPCI"]}])
    ids = {o["id"] for o in iz2.get("/api/orders/", params={"page_size": 100}).json()["data"]}
    assert ids == {PO_S_BOS}
    # boş kovası kısıtlı alanda sayılmaz (değer listesi)
    v = iz1.get("/api/filters/values", params={"field": "evrak_tipi"}).json()
    assert v["empty"]["count"] == 0 and {x["value"] for x in v["values"]} == {"PO001", "GIZLI-B-S-TIP"}


def test_ve_birlesimi_iki_kural_ve_firma(ortam):
    admin = ortam
    _, iz = _izleyici(admin, "ve", None, tum=True,
                      kurallar=[{"field": "evrak_tipi", "values": ["PO001"]}, {"field": "talep_eden", "values": ["Ali"]}])
    ids = {o["id"] for o in iz.get("/api/orders/", params={"page_size": 100}).json()["data"]}
    assert ids == {PO_A1, PO_A2}                    # PO_B_ORTAK PO001 ama talep eden B → VE ile düşer
    _, iz2 = _izleyici(admin, "ve2", None, tum=True, kurallar=[{"field": "evrak_tipi", "values": ["PO001"]}])
    ids2 = {o["id"] for o in iz2.get("/api/orders/", params={"page_size": 100}).json()["data"]}
    assert ids2 == {PO_A1, PO_A2, PO_B_ORTAK}
    _, iz3 = _izleyici(admin, "ve3", [B], kurallar=[{"field": "evrak_tipi", "values": ["PO001"]}])
    ids3 = {o["id"] for o in iz3.get("/api/orders/", params={"page_size": 100}).json()["data"]}
    assert ids3 == {PO_B_ORTAK}


# ── Önizleme = gerçek uç ───────────────────────────────────────────────────────
# Tur 37-C: eski `POST /users/{id}/veri-yetkisi/onizleme` kaldırıldı (arayüzde çağıran yoktu); aynı sözleşme
# ("önizleme sayısı = kullanıcının gerçek uçta göreceği sayı, kaydetmez") profil önizlemesinde
# (`POST /api/auth/profiller/kapsam-onizleme`) sınanır. Eski "yönetici hedef kısıtsız" testi silindi: yeni önizleme
# kullanıcıya değil kapsama bakar, yönetici hedefi kavramı yok.

@pytest.mark.parametrize("firmalar,tum,kurallar", [
    ([A], False, EVRAK_PO001),
    (None, True, EVRAK_PO001),
    ([A, B], False, [{"field": "talep_eden", "values": ["Ali", "GIZLI-B-TALEPCI"]}]),
    ([A], False, []),
    ([], False, EVRAK_PO001),
])
def test_onizleme_sayisi_gercek_uc_sayisina_esit(ortam, firmalar, tum, kurallar):
    admin = ortam
    uid, iz = _izleyici(admin, "oniz", firmalar, tum=tum)
    on = admin.post("/api/auth/profiller/kapsam-onizleme",
                    json={"tum_firmalar": tum, "firmalar": firmalar or [], "kurallar": kurallar})
    assert on.status_code == 200, on.text
    on = on.json()
    # önizleme KAYDETMEZ
    assert iz.get("/api/auth/me").json()["veri_yetkisi"] == []
    _kural_ver(admin, uid, kurallar)
    k = iz.get("/api/analytics/kpis").json()
    assert on["siparis_sayisi"] == k["order_count"]
    assert on["tum_siparis"] == 6
    assert on["siparis_sayisi"] == iz.get("/api/orders/", params={"page_size": 1}).json()["total"]


def test_veri_yetkisi_alanlari_yalniz_siparis_metin_alanlari(ortam):
    admin = ortam
    d = admin.get("/api/auth/veri-yetkisi/alanlar").json()
    alanlar = {f["field"] for f in d["fields"]}
    assert "evrak_tipi" in alanlar and "talep_eden" in alanlar and "alan:po_serbest" in alanlar
    assert not alanlar & {"firma_kodu", "tedarikci", "kategori", "birim", "alan:serbest", "alan:p_serbest"}
    ev = next(f for f in d["fields"] if f["field"] == "evrak_tipi")
    assert ev["empty"] == 1 and {v["value"]: v["count"] for v in ev["values"]}["PO001"] == 3
    assert d["total_orders"] == 6


# ── Önbellek, görünüm, şema, yedek ─────────────────────────────────────────────

def test_icgoru_onbellek_anahtari_sutun_yetkisini_tasir(ortam):
    """Aynı firma kümesi (A), farklı sütun kuralı: kısıtsız izleyici önbelleği doldurduktan sonra kısıtlı izleyici
    gizli siparişin içgörüsünü ALAMAZ (anahtar sütun kuralını taşımasa 200 dönerdi)."""
    admin = ortam
    _, serbest = _izleyici(admin, "onb_serbest", [A])
    _, kisitli = _izleyici(admin, "onb_kisitli", [A], kurallar=EVRAK_PO001)
    assert serbest.get(f"/api/icgoru/siparis/{PO_S_TIP}").status_code == 200
    assert kisitli.get(f"/api/icgoru/siparis/{PO_S_TIP}").status_code == 404
    assert kisitli.get(f"/api/icgoru/siparis/{PO_A1}").status_code == 200
    assert serbest.get(f"/api/icgoru/siparis/{PO_S_TIP}").status_code == 200


def test_paylasilan_gorunumde_yetki_disi_deger_ayiklanir(ortam):
    admin = ortam
    r = admin.post("/api/views", json={"name": "Tipler", "screen": "siparisler", "shared": True,
                                       "state": {"f": ["evrak_tipi:PO001|GIZLI-B-S-TIP"]}})
    assert r.status_code == 200, r.text
    _, iz = _izleyici(admin, "gor", [A], kurallar=EVRAK_PO001)
    v = next(x for x in iz.get("/api/views").json() if x["name"] == "Tipler")
    assert v["state"]["f"] == ["evrak_tipi:PO001"] and v["dropped"] == 1
    assert "GIZLI-B-S-TIP" not in str(v)


def test_migrate_idempotent_ve_tablolar(db_path):
    from app import database
    database.init_db()
    c = sqlite3.connect(db_path)
    sema1 = sorted(c.execute("SELECT name, sql FROM sqlite_master").fetchall())
    c.execute("INSERT INTO code_dictionary(field, code, label) VALUES('evrak_tipi','PO001','Yurtiçi')")
    c.execute("INSERT INTO user_field_rules(user_id, field, value) SELECT id, 'evrak_tipi', 'PO001' FROM users")
    c.commit()
    c.close()
    database.init_db()
    database.init_db()
    c = sqlite3.connect(db_path)
    assert sorted(c.execute("SELECT name, sql FROM sqlite_master").fetchall()) == sema1
    assert c.execute("SELECT COUNT(*) FROM code_dictionary").fetchone()[0] == 1
    assert c.execute("SELECT COUNT(*) FROM user_field_rules").fetchone()[0] == 1
    assert {r[1] for r in c.execute("PRAGMA table_info(user_field_rules)")} == {"user_id", "field", "value"}
    c.close()


def test_kullanici_silinince_kurali_duser(ortam, db_path):
    admin = ortam
    uid, _ = _izleyici(admin, "silinecek", [A], kurallar=EVRAK_PO001)
    assert admin.delete(f"/api/auth/users/{uid}").status_code == 200
    k = sqlite3.connect(db_path)
    # Tur 32-A: kaynak profil — kullanıcıya özel profil (ve kuralı) kullanıcıyla birlikte gider
    assert k.execute("SELECT COUNT(*) FROM access_profiles WHERE builtin='ozel'").fetchone()[0] == 0
    assert k.execute("SELECT COUNT(*) FROM access_profile_rules").fetchone()[0] == 0
    k.close()


def test_geri_donus_sozluk_ve_yetkiyi_korur_onbellegi_bosaltir(ortam, db_path):
    from app.services import backup
    from app.services.analytics import icgoru
    admin = ortam
    assert "code_dictionary" in backup.PRESERVED_TABLES and "user_field_rules" in backup.PRESERVED_TABLES
    assert {"access_profiles", "access_profile_rules", "access_profile_companies",
            "access_profile_screens"} <= set(backup.PRESERVED_TABLES)
    uid, iz = _izleyici(admin, "yedek_iz", [A])
    admin.post("/api/settings/sozluk", json={"field": "evrak_tipi", "code": "PO001", "label": "Eski ad"})
    r = admin.post("/api/settings/backups")
    assert r.status_code == 200, r.text
    ad = r.json().get("name") or r.json().get("backup", {}).get("name")
    # yedekten SONRA: kural eklenir, sözlük adı değişir → geri dönüş bunları eskiye çevirmemeli
    _kural_ver(admin, uid, EVRAK_PO001)
    admin.post("/api/settings/sozluk", json={"field": "evrak_tipi", "code": "PO001", "label": "Yeni ad"})
    assert iz.get(f"/api/icgoru/siparis/{PO_A1}").status_code == 200        # önbellek dolar
    assert icgoru._ONBELLEK
    r = admin.post(f"/api/settings/backups/{ad}/restore")
    assert r.status_code == 200, r.text
    assert not icgoru._ONBELLEK                                              # geri dönüşte önbellek boşaldı
    k = sqlite3.connect(db_path)
    assert k.execute("SELECT label FROM code_dictionary WHERE code='PO001'").fetchone()[0] == "Yeni ad"
    assert k.execute("SELECT COUNT(*) FROM access_profile_rules r JOIN users u ON u.profile_id = r.profile_id "
                     "WHERE u.id=?", (uid,)).fetchone()[0] == 1
    k.close()
    assert iz.get("/api/analytics/kpis").json()["order_count"] == 2          # kural geri dönüşten sonra da geçerli


def test_kural_degeri_tirnak_ve_enjeksiyon_denemesi_sabit_olarak_kalir(ortam, db_path):
    """Gölge görünüm parametre alamaz: değer tırnaklanmış sabit olarak gömülür. Tırnaklı gerçek değer eşleşir;
    enjeksiyon denemesi hiçbir satır açmaz (ve 500 değil)."""
    admin = ortam
    k = sqlite3.connect(db_path)
    k.execute("UPDATE purchase_orders SET requestor=? WHERE id=?", ("O'Neil", PO_A1))
    k.commit()
    k.close()
    _, iz = _izleyici(admin, "tirnak", None, tum=True, kurallar=[{"field": "talep_eden", "values": ["O'Neil"]}])
    r = iz.get("/api/orders/", params={"page_size": 100})
    assert r.status_code == 200 and {o["id"] for o in r.json()["data"]} == {PO_A1}
    _, iz2 = _izleyici(admin, "enjeksiyon", None, tum=True,
                       kurallar=[{"field": "talep_eden", "values": ["x') OR 1=1 OR ('1'='1"]}])
    r = iz2.get("/api/analytics/kpis")
    assert r.status_code == 200 and r.json()["order_count"] == 0


# ── Takip turu (KAPI): sessiz boşluk yasak — kural varken gizli kayıt türleri açıkça bildirilir ─────────

def test_kisitli_kullanicida_her_veri_ucu_veri_yetkisi_basligini_tasir(kapali_tablolar, ortam):
    """Kural varken teklif/talep/cari görünmez; HER veri yanıtı (yeni uçlar dahil — rota listesi uygulamadan okunur)
    `X-Veri-Yetkisi` başlığıyla bunu söyler: boş teklif listesi "kayıt yok" değil "yetkiniz kapsamıyor"dur.
    Kısıtsız izleyici ve yönetici başlık ALMAZ."""
    # Tur 49-Y2 (karar C): kural artık teklif/talebi kapatmaz; bu test Tur 5 F kapsam dışı makinesini KAPALI tablo
    # kipinde (conftest.kapali_tablolar — tabloyu kapatan kural) bilerek sınar.
    import json as _json
    from tests.test_firma_yetki_detektor import _get_rotalari
    admin = ortam
    _, iz = _izleyici(admin, "baslik", [A], kurallar=EVRAK_PO001)
    _, serbest = _izleyici(admin, "baslik_yok", [A])
    eksik, bakilan = [], 0
    for path, yol, _q in _get_rotalari():
        # /api/surum: sürüm ucu (94-B), veri taşımaz — firma detektörü KAPISIZ_SERBEST ile aynı
        if path.startswith("/api/auth/") or path == "/api/surum" or yol:
            continue
        r = iz.get(path)
        if r.status_code != 200:
            continue
        bakilan += 1
        b = r.headers.get("X-Veri-Yetkisi")
        if not b or _json.loads(b) != {"alanlar": ["evrak_tipi"], "kapsam_disi": ["teklif", "talep", "cari"]}:
            eksik.append(path)
        assert "X-Veri-Yetkisi" not in serbest.get(path).headers, path
        assert "X-Veri-Yetkisi" not in admin.get(path).headers, path
    assert bakilan >= 30
    assert eksik == [], "veri yetkisi başlığı olmayan uç: " + ", ".join(eksik)
    # Kapsam dışı teklifin sayısı "0" DEĞİL, bilinmiyor (KAPI, denetim B1/B2): total None + açık kapsam_disi
    q = iz.get("/api/quotes/comparisons").json()
    assert "/api/quotes/comparisons" not in eksik and q["total"] is None and q["kapsam_disi"]["tur"] == "teklif"


def test_me_kapsam_disi_turleri(kapali_tablolar, ortam):
    # Tur 49-Y2 (karar C): kural artık teklif/talebi kapatmaz; bu test Tur 5 F kapsam dışı makinesini KAPALI tablo
    # kipinde (conftest.kapali_tablolar — tabloyu kapatan kural) bilerek sınar.
    admin = ortam
    uid, iz = _izleyici(admin, "me_kd", [A])
    assert iz.get("/api/auth/me").json()["veri_yetkisi_kapsam_disi"] == []
    _kural_ver(admin, uid, EVRAK_PO001)
    assert iz.get("/api/auth/me").json()["veri_yetkisi_kapsam_disi"] == ["teklif", "talep", "cari"]
    assert admin.get("/api/auth/me").json()["veri_yetkisi_kapsam_disi"] == []
