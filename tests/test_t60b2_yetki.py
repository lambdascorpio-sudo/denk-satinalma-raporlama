"""Tur 60-B2 — DOGRULAMA-60B bulguları + KAPI kararları. Yüzey: YETKİ.

1. Kişi önizlemesi = kişinin KENDİ oturumunun çıktısı: "Benim verilerim" sistem görünümü, kayıtlı görünümler,
   Raporlarım, Gelen raporlar, Zamanlananlar, kayıtlı listeler, arama dizinindeki kayıtlı raporlar (auth.okuyan_uid).
2. Ş4: 10 dk tekrar gönderim sınırı TESLİM GEÇMİŞİNDEN — kaldır → yeniden ekle ile aşılmaz.
3. "Şimdi gönder" çift basış koruması zaman penceresi (60 sn) — dakika sınırı iki teslim üretmez (saat enjekte).
4. Paylaşamaz (yalnız Zamanlayabilir) kullanıcı alıcı listesi / alıcı görünümünden başkasının ad/kapsamını okumaz.
5. B5: gelen kaydında rapor kapalıysa NEDEN doğru (silindi · paylaşım kaldırıldı · hedefte değil · paylaşılmıyor).
6. Kurucunun paylaşma izni yoksa düşen alıcı sayısı kurana Gelen'de bilgi kaydıyla görünür.
"""
import json
import sqlite3
from datetime import datetime, timedelta

import pytest

import test_firma_yetki_detektor as FD
from app.routers import listeler as L
from app.routers import raporlar as RR
from app.services import rapor_paylasim as P
from tests import test_t53_yetki_devri as T53
from tests.test_r3_paylasim_zamanlama import HAZIR, TANIM
from tests.test_t60b_gozuyle_bak import CIK, ONIZLE, _paylas, izin, r3  # noqa: F401  (fikstürler)


def _db(path, sql, params=()):
    c = sqlite3.connect(path)
    try:
        out = c.execute(sql, params).fetchall()
        c.commit()
        return out
    finally:
        c.close()


# ═══ 1. Kişi önizlemesi = kişinin kendi oturumu ═══════════════════════════════════════════════════════════════════════

OKUMA_UCLARI = ("/api/views?sistem=1&screen=siparisler", "/api/views", "/api/raporlar", "/api/raporlar/gelen",
                "/api/raporlar/gelen/sayi", "/api/raporlar/zamanlamalar", "/api/listeler/",
                "/api/ara?q=Kisinin&tur=ekran", "/api/ara?q=Yoneticinin&tur=ekran")


def test_kisi_onizlemesi_kendi_kayitlari_kisinin_oturumuyla_ayni(admin_client, db_path):
    FD._seed(db_path)
    a = admin_client
    k, uid, _pid = T53._kullanici(a, "bakilan", sat_adi="KISI ADI")
    admin_id = next(u["id"] for u in a.get("/api/auth/users").json() if u["username"] == "admin")
    _db(db_path, "UPDATE users SET satinalmaci_adlari=? WHERE id=?", (json.dumps(["YONETICI ADI"]), admin_id))
    # her iki tarafın KENDİ kayıtları: görünüm, rapor, liste, gelen kaydı
    for c, ad in ((a, "Yoneticinin"), (k, "Kisinin")):
        assert c.post("/api/views", json={"name": f"{ad} gorunumu", "screen": "siparisler",
                                          "state": {"f": []}}).status_code == 200
        r = c.post("/api/raporlar", json={"name": f"{ad} raporu", "tanim": TANIM})
        assert r.status_code == 200, r.text
    tur = L.LISTE_TURLERI[0]
    _db(db_path, "INSERT INTO kayitli_listeler(ad, tur, sahip_kullanici) VALUES (?,?,?)", ("Yonetici listesi", tur, admin_id))
    _db(db_path, "INSERT INTO kayitli_listeler(ad, tur, sahip_kullanici) VALUES (?,?,?)", ("Kisi listesi", tur, uid))
    rid = next(x["id"] for x in a.get("/api/raporlar").json() if x["name"] == "Yoneticinin raporu")
    assert _paylas(a, rid, [uid])["teslim"]["gonderilen"] == 1                     # kişinin Gelen kutusunda 1 kayıt
    kendi = {u: (k.get(u).status_code, k.get(u).json()) for u in OKUMA_UCLARI}
    assert a.post(ONIZLE, json={"user_id": uid}).status_code == 200
    try:
        onz = {u: (a.get(u).status_code, a.get(u).json()) for u in OKUMA_UCLARI}
        gid = onz["/api/raporlar/gelen"][1]["kayitlar"][0]["id"]
        tek = (a.get(f"/api/raporlar/gelen/{gid}").status_code, k.get(f"/api/raporlar/gelen/{gid}").status_code)
    finally:
        assert a.post(CIK).status_code == 200
    for u in OKUMA_UCLARI:
        assert kendi[u] == onz[u], u
    sistem = [v for v in onz["/api/views?sistem=1&screen=siparisler"][1] if v.get("system")]
    assert sistem and sistem[0]["state"]["f"] == ["satinalmaci:KISI ADI"]           # yöneticinin adı DEĞİL
    assert "Yoneticinin gorunumu" not in str(onz["/api/views"][1])
    assert [x["name"] for x in onz["/api/raporlar"][1] if x["mine"]] == ["Kisinin raporu"]
    assert [x["ad"] for x in onz["/api/listeler/"][1]["data"]] == ["Kisi listesi"]
    assert onz["/api/raporlar/gelen"][1]["okunmamis"] == 1 and tek == (200, 200)
    # önizleme salt okur: kayıtlı raporu açmak (GET calistir) son çalıştırma zamanını YAZMAZ
    kid = next(x["id"] for x in kendi["/api/raporlar"][1] if x["name"] == "Kisinin raporu")
    assert a.post(ONIZLE, json={"user_id": uid}).status_code == 200
    try:
        assert a.get("/api/raporlar/calistir", params={"rapor_id": kid}).status_code == 200
    finally:
        a.post(CIK)
    assert _db(db_path, "SELECT last_run_at FROM saved_reports WHERE id=?", (kid,))[0][0] is None


def test_onizleme_disinda_kendi_kayitlari_degismedi(admin_client, db_path):
    """Regresyon: önizleme yokken yönetici KENDİ görünümünü ve kendi adlarıyla "Benim verilerim"i görür."""
    FD._seed(db_path)
    a = admin_client
    admin_id = next(u["id"] for u in a.get("/api/auth/users").json() if u["username"] == "admin")
    _db(db_path, "UPDATE users SET satinalmaci_adlari=? WHERE id=?", (json.dumps(["YONETICI ADI"]), admin_id))
    assert a.post("/api/views", json={"name": "Benimki", "screen": "siparisler", "state": {"f": []}}).status_code == 200
    v = a.get("/api/views?sistem=1&screen=siparisler").json()
    assert v[0]["system"] and v[0]["state"]["f"] == ["satinalmaci:YONETICI ADI"]
    assert any(x["name"] == "Benimki" and x["mine"] for x in v)


# ═══ 2. Ş4 — teslim geçmişinden sınır ════════════════════════════════════════════════════════════════════════════════

def test_s4_kaldir_yeniden_ekle_sinira_takilir(r3):
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    rid = a.post("/api/raporlar", json={"name": "Kaldir ekle", "tanim": TANIM}).json()["id"]
    assert _paylas(a, rid, [uid])["teslim"]["gonderilen"] == 1
    for _ in range(3):                                                              # kaldır → yeniden ekle ×3
        _paylas(a, rid, [])
        t = _paylas(a, rid, [uid])["teslim"]
        assert t["gonderilen"] == 0 and t["yeniden_atlanan"] == 1
    assert _db(db, "SELECT COUNT(*) FROM gelen_raporlar WHERE kullanici_id=? AND rapor_id=?", (uid, rid))[0][0] == 1
    # yeni bir alıcı (geçmişi yok) aynı istekte yine gider
    mert = r3["ids"]["mert"]
    t = _paylas(a, rid, [uid, mert])["teslim"]
    assert t["gonderilen"] == 1 and [k["id"] for k in t["kisiler"]] == [mert]
    eski = (datetime.now() - timedelta(minutes=P.YENIDEN_ARALIK_DK + 1)).strftime(P.ZAMAN_BICIMI)
    _db(db, "UPDATE gelen_raporlar SET olusma=? WHERE kullanici_id=? AND rapor_id=?", (eski, uid, rid))
    _paylas(a, rid, [mert])
    assert _paylas(a, rid, [uid, mert])["teslim"]["gonderilen"] == 1               # aralık geçti: yeniden eklenen gider


# ═══ 3. Çift basış: zaman penceresi ═══════════════════════════════════════════════════════════════════════════════════

@pytest.fixture
def saat(monkeypatch):
    """`raporlar._simdi` enjekte: testi dakika sınırından bağımsız kılar."""
    an = {"t": datetime(2026, 10, 17, 9, 30, 10)}
    monkeypatch.setattr(RR, "_simdi", lambda: an["t"])
    yield an                    # Tur 62-A B8: pencere veritabanında (fikstür başına taze db) — temizlenecek bellek yok


def _zamanlama(a, uid):
    rid = a.post("/api/raporlar", json={"name": "Simdi", "tanim": TANIM}).json()["id"]
    r = a.post("/api/raporlar/zamanlamalar", json={
        "rapor_id": rid, "siklik": "aylik", "gun": 28, "saat": "08:00", "kayan_donem": "sabit",
        "alicilar": [{"tur": "kullanici", "id": uid}]})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _simdi(a, zid):
    r = a.put(f"/api/raporlar/zamanlamalar/{zid}", json={"simdi_gonder": True})
    assert r.status_code == 200, r.text
    return r.json()["simdi"]


def test_simdi_gonder_dakika_sinirinda_ikinci_basis_tek_teslim(r3, saat):
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _zamanlama(a, uid)
    saat["t"] = datetime(2026, 10, 17, 9, 30, 59)
    assert _simdi(a, zid)["gonderilen"] == 1
    saat["t"] = datetime(2026, 10, 17, 9, 31, 0)                                    # dakika döndü, 1 sn sonra
    s = _simdi(a, zid)
    assert s["gonderilen"] == 0 and s["zaten_alindi"] == 1
    saat["t"] = datetime(2026, 10, 17, 9, 31, 58)                                   # ilk basıştan 59 sn: hâlâ pencere
    assert _simdi(a, zid)["gonderilen"] == 0
    assert _db(db, "SELECT COUNT(*) FROM gelen_raporlar WHERE kullanici_id=? AND zamanlama_id=?", (uid, zid))[0][0] == 1
    saat["t"] = datetime(2026, 10, 17, 9, 32, 0)                                    # 61 sn: yeni tetikleme
    assert _simdi(a, zid)["gonderilen"] == 1


def test_simdi_gonder_ayni_dakikada_ikinci_basis_ve_pencere_uzamaz(r3, saat):
    a, uid = r3["admin"], r3["ids"]["ayse"]
    zid = _zamanlama(a, uid)
    assert _simdi(a, zid)["gonderilen"] == 1                                         # 09:30:10
    saat["t"] = datetime(2026, 10, 17, 9, 30, 50)
    assert _simdi(a, zid)["gonderilen"] == 0                                         # pencere içi basış tetikleme değil
    saat["t"] = datetime(2026, 10, 17, 9, 31, 11)                                    # ilk tetiklemeden 61 sn
    assert _simdi(a, zid)["gonderilen"] == 1


# ═══ 4. Paylaşamaz kullanıcı başkasını okumaz ═════════════════════════════════════════════════════════════════════════

def test_paylasamaz_alici_listesi_yalniz_kendisi(izin):
    c, ids = izin["rapor.zamanla"], izin["ids"]
    r = c.get("/api/raporlar/alicilar")
    assert r.status_code == 200, r.text
    d = r.json()
    assert [k["id"] for k in d["kullanicilar"]] == [ids["rapor.zamanla"]] and d["kullanicilar"][0]["ben"]
    assert d["profiller"] == [] and d["tum_kullanicilar"] is None and d.get("yalniz_kendi") is True
    # paylaşabilen tam listeyi görür
    tam = izin["tam"].get("/api/raporlar/alicilar").json()
    assert len(tam["kullanicilar"]) > 1 and tam["profiller"] and not tam.get("yalniz_kendi")


def test_paylasamaz_alici_gorunumu_yalniz_kendi_satiri(izin):
    c, ids, pids = izin["rapor.zamanla"], izin["ids"], izin["pids"]
    for tur, hid in (("kullanici", ids["tam"]), ("profil", pids["tam"]), ("profil", 0)):
        r = c.get("/api/raporlar/alici-gorunumu", params={"hedef_tur": tur, "hedef_id": hid, "hazir_id": HAZIR})
        assert r.status_code == 403 and "rapor.paylas" in r.json().get("gereken_ekranlar", []), (tur, hid, r.text)
        assert "Rapor tam" not in r.text and "k_tam" not in r.text
    r = c.get("/api/raporlar/alici-gorunumu",
              params={"hedef_tur": "kullanici", "hedef_id": ids["rapor.zamanla"], "hazir_id": HAZIR})
    assert r.status_code == 200, r.text
    assert izin["tam"].get("/api/raporlar/alici-gorunumu",
                           params={"hedef_tur": "kullanici", "hedef_id": ids["rapor.zamanla"],
                                   "hazir_id": HAZIR}).status_code == 200


# ═══ 5. B5 neden metni ═══════════════════════════════════════════════════════════════════════════════════════════════

def _gelen(c, gid):
    r = c.get(f"/api/raporlar/gelen/{gid}")
    assert r.status_code == 200, r.text
    return r.json()


def test_b5_neden_paylasim_kaldirildi_hedef_disi_silindi(r3):
    a, ayse, ids, db = r3["admin"], r3["ayse"], r3["ids"], r3["db"]
    rid = a.post("/api/raporlar", json={"name": "Neden", "tanim": TANIM}).json()["id"]
    gid = _paylas(a, rid, [ids["ayse"]])["teslim"]["kisiler"][0]["gelen_id"]
    assert _gelen(ayse, gid)["rapor_erisim"] == "acik"
    # sahibi hedefleri değiştirdi (başkası kaldı) → hedef dışı; metin "kaldırdı" demez
    _paylas(a, rid, [ids["mert"]])
    g = _gelen(ayse, gid)
    assert g["rapor_erisim"] == "hedef_disi" and "hedefinde değilsiniz" in g["rapor_erisim_mesaji"]
    # sahibi paylaşımı tümüyle kaldırdı
    _paylas(a, rid, [])
    g = _gelen(ayse, gid)
    assert g["rapor_erisim"] == "paylasim_kaldirildi" and "Sahibi paylaşımı kaldırdı" in g["rapor_erisim_mesaji"]
    # profil hedefi duruyor, alıcının profili değişti → hedef dışı (eskiden "paylaşım kaldırıldı" yazıyordu)
    p_a = _db(db, "SELECT profile_id FROM users WHERE id=?", (ids["ayse"],))[0][0]
    a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [{"tur": "profil", "id": p_a}]})
    assert _gelen(ayse, gid)["rapor_erisim"] == "acik"
    p_b = _db(db, "SELECT id FROM access_profiles WHERE id != ? AND builtin = 'izleyici'", (p_a,))[0][0]
    _db(db, "UPDATE users SET profile_id=? WHERE id=?", (p_b, ids["ayse"]))
    assert _gelen(ayse, gid)["rapor_erisim"] == "hedef_disi"
    _db(db, "UPDATE users SET profile_id=? WHERE id=?", (p_a, ids["ayse"]))
    # rapor silindi → gerçek "silindi" (FK SET NULL; kaynak boş)
    assert a.delete(f"/api/raporlar/{rid}").status_code == 200
    g = _gelen(ayse, gid)
    assert g["rapor_id"] is None and g["rapor_erisim"] == "silindi" and "Rapor silindi" in g["rapor_erisim_mesaji"]


def test_b5_zamanlanmis_kayit_paylasilmiyor_der(r3, saat):
    a, ayse, uid = r3["admin"], r3["ayse"], r3["ids"]["ayse"]
    zid = _zamanlama(a, uid)
    assert _simdi(a, zid)["gonderilen"] == 1
    gid = ayse.get("/api/raporlar/gelen").json()["kayitlar"][0]["id"]
    g = _gelen(ayse, gid)
    assert g["rapor_erisim"] == "paylasilmiyor" and "zamanlanmış" in g["rapor_erisim_mesaji"]
    assert "kaldırdı" not in g["rapor_erisim_mesaji"]


# ═══ 6. paylasim_izni_yok kurana görünür ═════════════════════════════════════════════════════════════════════════════

def test_paylasim_izni_yok_kurana_gelende_bilgi(izin):
    tam, ids, db = izin["tam"], izin["ids"], izin["db"]
    r = tam.post("/api/raporlar/zamanlamalar", json={
        "hazir_id": HAZIR, "siklik": "gunluk", "saat": "08:00", "kayan_donem": "tum", "bicim": "xlsx",
        "alicilar": [{"tur": "kullanici", "id": ids["tam"]}, {"tur": "kullanici", "id": ids["rapor.kur"]}]})
    assert r.status_code == 200, r.text
    zid = r.json()["id"]
    _db(db, "INSERT OR REPLACE INTO access_profile_screens(profile_id, screen_key, enabled) VALUES (?,?,0)",
        (izin["pids"]["tam"], "rapor.paylas"))
    s = tam.put(f"/api/raporlar/zamanlamalar/{zid}", json={"simdi_gonder": True}).json()["simdi"]
    assert s["paylasim_izni_yok"] == 1
    bilgi = [x for x in tam.get("/api/raporlar/gelen").json()["kayitlar"] if x["tur"] == "bilgi"]
    assert bilgi and "1 alıcıya gitmedi" in bilgi[0]["cevap"] and P.PAYLASIM_IZNI_YOK in bilgi[0]["cevap"]
    z = next(x for x in tam.get("/api/raporlar/zamanlamalar").json() if x["id"] == zid)
    assert "paylasim_izni_yok" in json.dumps(z, ensure_ascii=False)                 # Zamanlananlar son sonuç taşır


# ═══ DOGRULAMA-60B2 kapanışı ═════════════════════════════════════════════════════════════════════════════════════════

def test_s4_eszamanli_iki_put_tek_teslim(r3):
    """Ş1: aynı rapora aynı anda iki PUT /paylasim — rapor başına kilit: alıcıya TEK teslim (5 deneme)."""
    import threading
    from fastapi.testclient import TestClient
    from app.main import app
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    sayilar, kodlar = [], []
    for tur in range(5):
        rid = a.post("/api/raporlar", json={"name": f"Yaris {tur}", "tanim": TANIM}).json()["id"]
        c2 = TestClient(app)
        c2.cookies.update(a.cookies)
        bar = threading.Barrier(2)

        def is_(c):
            bar.wait()
            kodlar.append(c.put(f"/api/raporlar/{rid}/paylasim",
                                json={"hedefler": [{"tur": "kullanici", "id": uid}]}).status_code)
        ts = [threading.Thread(target=is_, args=(c,)) for c in (a, c2)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        sayilar.append(_db(db, "SELECT COUNT(*) FROM gelen_raporlar WHERE kullanici_id=? AND rapor_id=?", (uid, rid))[0][0])
    assert kodlar == [200] * 10 and sayilar == [1] * 5, (kodlar, sayilar)


def test_profil_onizlemesi_son_calistirma_yazmaz(admin_client, db_path):
    """Ş2: profil önizlemesinde okuyan_uid = yönetici → kendi raporu "mine"; GET /calistir ve /excel last_run_at YAZMAZ
    (_son_calistirma önizleme kapısı tek kilit). Önizleme dışında yazar (kapı her şeyi kapatmıyor)."""
    FD._seed(db_path)
    a = admin_client
    rid = a.post("/api/raporlar", json={"name": "Benim", "tanim": TANIM}).json()["id"]
    pid = _db(db_path, "SELECT id FROM access_profiles WHERE builtin='yonetici'")[0][0]
    assert a.post("/api/auth/profil-onizle", json={"profile_id": pid}).status_code == 200
    try:
        assert a.get("/api/raporlar/calistir", params={"rapor_id": rid}).status_code == 200
        assert a.get("/api/raporlar/excel", params={"rapor_id": rid}).status_code == 200
    finally:
        a.post(CIK)
    assert _db(db_path, "SELECT last_run_at FROM saved_reports WHERE id=?", (rid,))[0][0] is None
    assert a.get("/api/raporlar/calistir", params={"rapor_id": rid}).status_code == 200
    assert _db(db_path, "SELECT last_run_at FROM saved_reports WHERE id=?", (rid,))[0][0] is not None


def test_bulgular_bana_atanan_onizlemede_kisinin(admin_client, db_path):
    from tests import test_bulgular as TB
    TB._seed(db_path)
    a = admin_client
    izl, uid = TB._izleyici(a, "murat", tum=True)          # kısıtsız izleyici atamayı görür
    assert TB._eylem(a, "faturasiz-30", "ata", atanan_id=uid).status_code == 200
    assert izl.get(TB.URL).json()["sayac"]["bana_atanan"] == 1
    assert a.get(TB.URL).json()["sayac"]["bana_atanan"] == 0
    assert a.post(ONIZLE, json={"user_id": uid}).status_code == 200
    try:
        assert a.get(TB.URL).json()["sayac"] == izl.get(TB.URL).json()["sayac"]
    finally:
        a.post(CIK)


def test_onizlenen_yoneticinin_zamanlananlari_kendi_oturumuyla_ayni(r3):
    from tests.test_r3_paylasim_zamanlama import SIFRE, _istemci
    a, ids = r3["admin"], r3["ids"]
    r = a.post("/api/auth/users", json={"username": "yonetici2", "password": SIFRE, "role": "admin"})
    assert r.status_code == 200, r.text
    y2 = next(u["id"] for u in a.get("/api/auth/users").json() if u["username"] == "yonetici2")
    c2 = _istemci("yonetici2", "Yonetici2-Sifre-2026")
    zid = _zamanlama(a, ids["ayse"])                                             # birinci yöneticinin zamanlaması
    kendi = c2.get("/api/raporlar/zamanlamalar").json()
    assert zid in [z["id"] for z in kendi]                                       # yönetici hepsini görür
    assert a.post(ONIZLE, json={"user_id": y2}).status_code == 200
    try:
        onz = a.get("/api/raporlar/zamanlamalar").json()
    finally:
        a.post(CIK)
    assert onz == kendi
    # önizlenen izleyici yalnız kendininkini görür (değişmedi)
    assert a.post(ONIZLE, json={"user_id": ids["ayse"]}).status_code == 200
    try:
        assert a.get("/api/raporlar/zamanlamalar").json() == []
    finally:
        a.post(CIK)
