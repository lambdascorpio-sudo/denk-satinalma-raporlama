"""Raporlar 3/3 denetim düzeltmeleri (DENETIM-R3: B1–B5, test boşlukları, şüpheler). Yüzey: YETKİ + ŞEMA → kırmızı-önce.
Kapsar: kesişimin iki-kısıtlı dalı (B tutarı sızmaz) · sütun kuralı kesişimi (kurallı profil) · profil hedefinde alıcı dışı
göremez · "onun gözüyle" kapsam metni hedefin kural DEĞERİNİ yazmaz (B1) · denetim kaydı BAKANIN kimliğiyle (B2) · kişi izni
kesişime dahil · alıcı başına izolasyon + sahipsiz dosya yok (B3) · koşu boyunca yazma kilidi tutulmaz (B4) · /alicilar ve
"Tüm kullanıcılar" kapısı (B5) · pasif kurucu · yetki daralınca eski Gelen kaydı · yedekten dönüş · Excel tavanı · budama.
Veriler uydurma (detektör tohumu)."""
import json
import os
import sqlite3
from datetime import datetime, timedelta

from app.services import rapor_paylasim as P
from tests import test_firma_yetki_detektor as D
from tests.test_r3_paylasim_zamanlama import (HAZIR, _geri_al, _istemci, _kullanici, _profil,  # noqa: F401
                                              _rapor, _zamanla, kur)

YARIN = timedelta(days=1)


def _tipli(kur):
    """Tüm firmalar + sütun kuralı (yalnız GIZLI-B-TIP sipariş tipi) — kural değeri yalnız B'nin verisinde var."""
    from app import yetki_profili as YP
    r = kur["admin"].post("/api/auth/profiller", json={
        "ad": "Tipli", "tum_firmalar": True, "firmalar": [],
        "kurallar": [{"field": "evrak_tipi", "values": ["GIZLI-B-TIP"]}], "ekranlar": sorted(YP.IZLEYICI_EKRANLARI)})
    assert r.status_code == 200, r.text
    uid = _kullanici(kur["admin"], "tipli", r.json()["id"])
    return uid, _istemci("tipli", "Tipli-Sifre-2026")


def _gorunum(c, tur, hid, hazir=HAZIR, tam=1):
    return c.get("/api/raporlar/alici-gorunumu", params={"hedef_tur": tur, "hedef_id": hid, "hazir_id": hazir,
                                                         "tam": tam})


def _degerler(sayilar):
    return [s["deger"] for s in sayilar]


def _db(kur):
    return sqlite3.connect(kur["db"])


# ═══ Kesişim (öncelik 1) ════════════════════════════════════════════════════════════════════════════════════════════

def test_kesisim_iki_kisitli_farkli_firma_b_tutari_sizmaz(kur):
    """A'lı bakan, B'li hedef: kesişim boş — B'nin tutarı/adları hiçbir alanda görünmez."""
    uid = _kullanici(kur["admin"], "bci", _profil(kur["admin"], "Firma B", [D.B]))
    r = _gorunum(kur["ayse"], "kullanici", uid)
    assert r.status_code == 200
    t = json.dumps(r.json(), ensure_ascii=False)
    for i in D.ISARETLER + ["1555555"]:
        assert i not in t, i
    assert r.json()["bos"] or not any(s["deger"] for s in r.json()["sayilar"])


def test_kesisim_sutun_kurali_kurallı_profil(kur):
    """Kurallı hedef: Yönetici onun gözüyle = hedefin KENDİ sayıları; kurallı bakan geniş hedefe bakınca kendi sayıları
    (bakanın kuralı düşmez); zamanlanan rapor alıcının kurallı sayılarıyla."""
    uid, t = _tipli(kur)
    kendi = t.get(f"/api/raporlar/hazir/{HAZIR}").json()
    r = _gorunum(kur["admin"], "kullanici", uid).json()
    assert _degerler(r["rapor"]["sayilar"]) == _degerler(kendi["sayilar"])
    r2 = _gorunum(t, "kullanici", kur["ids"]["admin"], tam=0).json()
    assert _degerler(r2["sayilar"]) == _degerler(kendi["sayilar"][:2])
    z = _zamanla(kur["admin"], alicilar=[{"tur": "kullanici", "id": uid}])
    _geri_al(kur["db"], z["id"])
    P.vadesi_gelenler(datetime.now() + YARIN)
    g = t.get("/api/raporlar/gelen").json()["kayitlar"][0]
    oz = t.get(f"/api/raporlar/gelen/{g['id']}").json()["ozet"]
    assert _degerler(oz["sayilar"]) == _degerler(kendi["sayilar"][:4])


def test_profil_hedefi_alici_olmayan_goremez(kur):
    a = kur["admin"]
    rid = _rapor(a)
    assert a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [{"tur": "profil", "id": kur["p_a"]}]}
                 ).status_code == 200
    _kullanici(a, "disari", _profil(a, "Baska", None))
    d = _istemci("disari", "Disari-Sifre-2026")
    assert d.get("/api/raporlar").json() == []
    assert d.get("/api/raporlar/calistir", params={"rapor_id": rid}).status_code == 404
    assert kur["ayse"].get("/api/raporlar/calistir", params={"rapor_id": rid}).status_code == 200


# ═══ B1 — kapsam metni hedefin kural değerini yazmaz ══════════════════════════════════════════════════════════════

def test_b1_kapsam_metni_hedefin_kural_degerini_yazmaz(kur):
    uid, _ = _tipli(kur)
    r = _gorunum(kur["mert"], "kullanici", uid, tam=0).json()
    assert "GIZLI-B-TIP" not in json.dumps(r, ensure_ascii=False)
    assert "1 kural uygulandı" in (r["kapsam"] or "")


def test_b1_bakanin_kendi_kural_degeri_yazilir(kur):
    uid, t = _tipli(kur)
    r = _gorunum(t, "kullanici", kur["ids"]["admin"], tam=0).json()
    assert "GIZLI-B-TIP" in (r["kapsam"] or "")            # bakanın kendi kuralı — kendi bildiği değer


# ═══ B2 — denetim kaydı bakanın kimliğiyle ═════════════════════════════════════════════════════════════════════════

def _izleyici_gizli(kur, ad, firmalar):
    uid = D._izleyici_ac(kur["admin"], ad, firmalar)
    from tests.test_firma_yetki_detektor import _gizli_ekranlari_ac
    _gizli_ekranlari_ac(kur["admin"], uid)
    return uid


def test_b2_denetim_kaydi_bakanin_kimligiyle(kur):
    uid = _izleyici_gizli(kur, "gizli_izl", [D.A, D.B])
    izl = _istemci("gizli_izl", "Gizli-Sifre-2026")
    c = _db(kur)
    once = c.execute("SELECT COALESCE(MAX(id), 0) FROM audit_log").fetchone()[0]
    r = _gorunum(izl, "kullanici", kur["ids"]["admin"], hazir="kural-disi")
    assert r.status_code == 200
    rows = c.execute("SELECT user_id, username, action, detail FROM audit_log WHERE id > ? AND action = 'yonetici_goster'",
                     (once,)).fetchall()
    assert rows, "kaynak uç denetim kaydı yazmadı"
    assert {x[0] for x in rows} == {uid}, rows                   # admin hiç bakmadı — kayıt admin adına yazılmaz
    d = json.loads(rows[0][3])
    assert d.get("onun_gozuyle") == {"hedef_tur": "kullanici", "hedef_id": kur["ids"]["admin"]}, d


def test_kisi_izni_kesisime_dahil_profil_hedefi(kur, monkeypatch):
    """Hedef profilin ekip.kisi'si kapalı: bakan (Yönetici) açık olsa da onun gözüyle kaynak uç kişi iznini KESİŞİMDEN
    okur (bakanınkinden değil) — hedefin göremediği kişi bağlantısı önizlemede kurulmaz."""
    from app import yetki_profili as YP
    from app.routers import yonetici as Y
    a = kur["admin"]
    pid = _profil(a, "Kisisiz yonetici ekrani", None, sorted(set(YP.IZLEYICI_EKRANLARI) | {"yonetici"}))
    _kullanici(a, "kisisiz", pid)
    asil, gorulen = Y.kisi_izni, []

    def casus(user):
        gorulen.append(asil(user))
        return gorulen[-1]
    monkeypatch.setattr(Y, "kisi_izni", casus)
    assert a.get("/api/raporlar/hazir/kural-disi").status_code == 200
    assert gorulen and all(gorulen), "ön koşul: Yönetici kendi raporunda kişi iznini görür"
    gorulen.clear()
    r = _gorunum(a, "profil", pid, hazir="kural-disi")
    assert r.status_code == 200 and r.json()["bos"] is None
    assert gorulen and not any(gorulen), gorulen
    gorulen.clear()
    _gorunum(a, "kullanici", kur["ids"]["admin"], hazir="kural-disi")      # kendine bakış: izin korunur
    assert gorulen and all(gorulen)


def _kisi_dolu(o) -> bool:
    if isinstance(o, dict):
        return any((k == "kisi_id" and v is not None) or _kisi_dolu(v) for k, v in o.items())
    if isinstance(o, list):
        return any(_kisi_dolu(x) for x in o)
    return False


# ═══ B3 — alıcı başına izolasyon ══════════════════════════════════════════════════════════════════════════════════

def _dosyalar():
    return sorted(os.listdir(P.klasor())) if os.path.isdir(P.klasor()) else []


def test_b3_tek_alicinin_uretim_hatasi_digerlerini_geri_almaz(kur, monkeypatch):
    ids = kur["ids"]
    z = _zamanla(kur["admin"], alicilar=[{"tur": "kullanici", "id": ids["ayse"]}, {"tur": "kullanici", "id": ids["mert"]}])
    _geri_al(kur["db"], z["id"])
    asil, n = P._xlsx_uret, []

    def bozuk(s, user):
        n.append(user["id"])
        if user["id"] == ids["mert"]:
            raise RuntimeError("disk dolu benzetimi")
        return asil(s, user)
    monkeypatch.setattr(P, "_xlsx_uret", bozuk)
    s = P.vadesi_gelenler(datetime.now() + YARIN)
    assert len(s) == 1 and (s[0]["gonderilen"], s[0]["hata"]) == (1, 1), s
    c = _db(kur)
    assert c.execute("SELECT COUNT(*) FROM gelen_raporlar WHERE kullanici_id = ?", (ids["ayse"],)).fetchone()[0] == 1
    assert c.execute("SELECT COUNT(*) FROM gelen_raporlar WHERE kullanici_id = ?", (ids["mert"],)).fetchone()[0] == 0
    # kurana bilgi: kim almadı
    bilgi = [x for x in kur["admin"].get("/api/raporlar/gelen").json()["kayitlar"] if x["tur"] == "bilgi"]
    assert len(bilgi) == 1 and "1 alıcı için üretilemedi" in bilgi[0]["cevap"] and "mert" in bilgi[0]["cevap"]
    son = json.loads(c.execute("SELECT son_sonuc FROM rapor_zamanlama").fetchone()[0])
    assert son["hata"] == 1
    # sahipsiz dosya yok: diskteki her dosyanın kaydı var
    kayitli = {r[0] for r in c.execute("SELECT dosya_yolu FROM gelen_raporlar WHERE dosya_yolu IS NOT NULL")}
    assert set(_dosyalar()) == kayitli


def test_b3_disk_yazim_hatasinda_kayit_ve_dosya_kalmaz(kur, monkeypatch):
    ids = kur["ids"]
    z = _zamanla(kur["admin"], alicilar=[{"tur": "kullanici", "id": ids["ayse"]}, {"tur": "kullanici", "id": ids["mert"]}])
    _geri_al(kur["db"], z["id"])
    asil = os.replace

    def bozuk_tasima(src, dst):
        if os.path.basename(str(dst)).startswith(tuple("0123456789")) and _son_alici.get("ad") == "mert":
            raise OSError("disk dolu benzetimi")
        return asil(src, dst)
    _son_alici = {}
    asil_uret = P._xlsx_uret

    def izle(s, user):
        _son_alici.clear()
        _son_alici["ad"] = user["username"]
        return asil_uret(s, user)
    monkeypatch.setattr(P, "_xlsx_uret", izle)
    monkeypatch.setattr(P.os, "replace", bozuk_tasima)
    s = P.vadesi_gelenler(datetime.now() + YARIN)
    assert (s[0]["gonderilen"], s[0]["hata"]) == (1, 1), s
    c = _db(kur)
    assert c.execute("SELECT COUNT(*) FROM gelen_raporlar WHERE kullanici_id = ?", (ids["mert"],)).fetchone()[0] == 0
    kayitli = {r[0] for r in c.execute("SELECT dosya_yolu FROM gelen_raporlar WHERE dosya_yolu IS NOT NULL")}
    assert set(_dosyalar()) == kayitli, (_dosyalar(), kayitli)


def test_b3_ayni_vade_alici_bazinda_bir_kez(kur):
    """Aynı vade yeniden koşsa (ör. alındı işareti elle geri alındı) alan alıcıya ikinci kez gitmez."""
    ids = kur["ids"]
    z = _zamanla(kur["admin"], alicilar=[{"tur": "kullanici", "id": ids["ayse"]}])
    _geri_al(kur["db"], z["id"])
    simdi = datetime.now() + YARIN
    P.vadesi_gelenler(simdi)
    c = _db(kur)
    c.execute("UPDATE rapor_zamanlama SET son_calisma = NULL")
    c.commit()
    s = P.vadesi_gelenler(simdi)
    assert s[0]["gonderilen"] == 0 and s[0].get("zaten_alindi") == 1, s
    assert c.execute("SELECT COUNT(*) FROM gelen_raporlar WHERE kullanici_id = ?", (ids["ayse"],)).fetchone()[0] == 1


# ═══ B4 — yazma kilidi kısa işlemlerle ════════════════════════════════════════════════════════════════════════════

def test_b4_kosu_sirasinda_baska_baglanti_yazabilir(kur, monkeypatch):
    ids = kur["ids"]
    z = _zamanla(kur["admin"], alicilar=[{"tur": "kullanici", "id": ids["ayse"]}, {"tur": "kullanici", "id": ids["mert"]}])
    _geri_al(kur["db"], z["id"])
    sonuc = []

    def dene():
        try:
            x = sqlite3.connect(kur["db"], timeout=0.2)
            x.execute("BEGIN IMMEDIATE")
            x.execute("ROLLBACK")
            x.close()
            sonuc.append("yazilabilir")
        except sqlite3.OperationalError as e:
            sonuc.append(str(e))
    asil_h, asil_x = P.hesapla, P._xlsx_uret

    def h(*a, **k):
        dene()
        return asil_h(*a, **k)

    def x(*a, **k):
        dene()
        return asil_x(*a, **k)
    monkeypatch.setattr(P, "hesapla", h)
    monkeypatch.setattr(P, "_xlsx_uret", x)
    s = P.vadesi_gelenler(datetime.now() + YARIN)
    assert s[0]["gonderilen"] == 2
    assert len(sonuc) == 4 and set(sonuc) == {"yazilabilir"}, sonuc


# ═══ B5 — alıcı listesi ve "Tüm kullanıcılar" ═════════════════════════════════════════════════════════════════════

def test_b5_alicilar_yalniz_paylasabilene_gorunen_ad(kur):
    a, ayse = kur["admin"], kur["ayse"]
    r = ayse.get("/api/raporlar/alicilar")
    assert r.status_code == 200
    assert {"ayse", "mert"} <= {u["ad"] for u in r.json()["kullanicilar"]}
    assert r.json()["tum_kullanicilar"] is None                  # "Tüm kullanıcılar" yalnız Yönetici'ye
    assert a.get("/api/raporlar/alicilar").json()["tum_kullanicilar"]["ad"] == P.TUM_KULLANICILAR_ADI
    # önizleme (yazamayan oturum) paylaşamaz/zamanlayamaz → liste yok
    assert a.post("/api/auth/profil-onizle", json={"profile_id": kur["p_a"]}).status_code == 200
    try:
        assert a.get("/api/raporlar/alicilar").status_code == 403
    finally:
        a.post("/api/auth/profil-onizle/cik")
    # Raporlar ekranı kapalı kullanıcı hiç alamaz
    e = _istemci("ekransiz", "Ekransiz-Sifre-2026")
    assert e.get("/api/raporlar/alicilar").status_code == 403


def test_b5_tum_kullanicilar_yalniz_yonetici(kur):
    a, ayse = kur["admin"], kur["ayse"]
    rid = _rapor(ayse, "Ayse raporu")
    herkes = [{"tur": "profil", "id": P.TUM_KULLANICILAR}]
    assert ayse.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": herkes}).status_code == 403
    assert ayse.put(f"/api/raporlar/{rid}", json={"shared": True}).status_code == 403
    assert ayse.post("/api/raporlar", json={"name": "x", "tanim": {"taban": "firma"}, "shared": True}).status_code == 403
    r = ayse.post("/api/raporlar/zamanlamalar", json={"hazir_id": HAZIR, "siklik": "gunluk", "saat": "08:00",
                                                       "alicilar": herkes})
    assert r.status_code == 403
    assert _zamanla(a, alicilar=herkes)["alicilar"][0]["ad"] == P.TUM_KULLANICILAR_ADI
    arid = _rapor(a, "Admin raporu")
    assert a.put(f"/api/raporlar/{arid}/paylasim", json={"hedefler": herkes}).status_code == 200


# ═══ Şüpheler ═════════════════════════════════════════════════════════════════════════════════════════════════════

def test_pasif_kurucunun_zamanlamasi_calismaz(kur):
    ids, ayse = kur["ids"], kur["ayse"]
    r = ayse.post("/api/raporlar/zamanlamalar", json={"hazir_id": HAZIR, "siklik": "gunluk", "saat": "08:00",
                                                       "kayan_donem": "tum", "alicilar": [{"tur": "kullanici",
                                                                                           "id": ids["mert"]}]})
    assert r.status_code == 200, r.text
    _geri_al(kur["db"], r.json()["id"])
    assert kur["admin"].put(f"/api/auth/users/{ids['ayse']}", json={"is_active": 0}).status_code == 200
    s = P.vadesi_gelenler(datetime.now() + YARIN)
    assert s and s[0]["gonderilen"] == 0 and s[0].get("atlandi"), s
    c = _db(kur)
    assert c.execute("SELECT COUNT(*) FROM gelen_raporlar").fetchone()[0] == 0
    assert "devre dışı" in json.loads(c.execute("SELECT son_sonuc FROM rapor_zamanlama").fetchone()[0])["atlandi"]


def test_yetki_daralinca_eski_gelen_kaydi_icerik_gostermez(kur):
    ids, ayse = kur["ids"], kur["ayse"]
    z = _zamanla(kur["admin"], alicilar=[{"tur": "kullanici", "id": ids["ayse"]}])
    _geri_al(kur["db"], z["id"])
    P.vadesi_gelenler(datetime.now() + YARIN)
    g = ayse.get("/api/raporlar/gelen").json()["kayitlar"][0]
    assert ayse.get(f"/api/raporlar/gelen/{g['id']}").json()["ozet"]["sayilar"]
    assert ayse.get(f"/api/raporlar/gelen/{g['id']}/dosya").status_code == 200
    # profil daraldı: A yerine B
    c = _db(kur)
    c.execute("UPDATE users SET profile_id = ? WHERE id = ?", (_profil(kur["admin"], "Yalniz B", [D.B]), ids["ayse"]))
    c.commit()
    r = ayse.get(f"/api/raporlar/gelen/{g['id']}").json()
    assert r["yetki_degisti"] is True and r["ozet"] is None and r["cevap"] is None, r
    liste = ayse.get("/api/raporlar/gelen").json()["kayitlar"][0]
    assert liste["yetki_degisti"] is True and liste["cevap"] is None
    assert ayse.get(f"/api/raporlar/gelen/{g['id']}/dosya").status_code == 403
    # geri genişledi → yine açılır
    c.execute("UPDATE users SET profile_id = ? WHERE id = ?", (kur["p_a"], ids["ayse"]))
    c.commit()
    assert ayse.get(f"/api/raporlar/gelen/{g['id']}").json()["yetki_degisti"] is False


# ═══ Test boşlukları ══════════════════════════════════════════════════════════════════════════════════════════════

def test_yedekten_donuste_r3_tablolari_korunur(kur):
    a, ids = kur["admin"], kur["ids"]
    yedek = a.post("/api/settings/backups").json()["name"]
    rid = _rapor(a)
    a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [{"tur": "kullanici", "id": ids["ayse"]}]})
    z = _zamanla(a, alicilar=[{"tur": "kullanici", "id": ids["ayse"]}])
    _geri_al(kur["db"], z["id"])
    P.vadesi_gelenler(datetime.now() + YARIN)
    c = _db(kur)
    once = [c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in P.TABLOLAR]
    assert all(once), once
    assert a.post(f"/api/settings/backups/{yedek}/restore").status_code == 200
    c = _db(kur)
    assert [c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in P.TABLOLAR] == once


def test_excel_boyut_tavani_dosya_saklanmaz(kur, monkeypatch):
    monkeypatch.setattr(P, "DOSYA_TAVAN", 10)
    z = _zamanla(kur["admin"], alicilar=[{"tur": "kullanici", "id": kur["ids"]["ayse"]}])
    _geri_al(kur["db"], z["id"])
    assert P.vadesi_gelenler(datetime.now() + YARIN)[0]["gonderilen"] == 1
    g = kur["ayse"].get("/api/raporlar/gelen").json()["kayitlar"][0]
    assert g["dosya"] is False and _dosyalar() == []
    assert "tavan" in kur["ayse"].get(f"/api/raporlar/gelen/{g['id']}").json()["ozet"]["dosya_notu"]


def test_kisi_basi_kayit_budama(kur, monkeypatch):
    monkeypatch.setattr(P, "KUTU_SAKLAMA", 2)
    ids = kur["ids"]
    z = _zamanla(kur["admin"], alicilar=[{"tur": "kullanici", "id": ids["ayse"]}])
    _geri_al(kur["db"], z["id"], gun=10)
    simdi = datetime.now()
    for g in range(4, 0, -1):
        P.vadesi_gelenler(simdi - timedelta(days=g - 1) + YARIN)
    c = _db(kur)
    satir = c.execute("SELECT id, dosya_yolu FROM gelen_raporlar WHERE kullanici_id = ? ORDER BY id",
                      (ids["ayse"],)).fetchall()
    assert len(satir) == 2, satir
    assert set(_dosyalar()) == {r[1] for r in satir if r[1]}


def test_boyut_ekrani_kapaninca_eski_gelen_kaydi_icerik_gostermez(kur):
    """DENETIM-R3B (orta): Gelen kapısı yalnız firma/sütun kuralına bakıyordu — tedarikçi BOYUTLU kayıtlı rapor, alıcının
    Tedarikçiler ekranı sonradan kapatılınca hâlâ açılıyor ve dosyası iniyordu. Sahip yolu (mine) boyut ayıklamasını
    atladığı için kapı boyut ekranını AYRICA denetler."""
    from app import yetki_profili as YP
    ids, ayse = kur["ids"], kur["ayse"]
    r = ayse.post("/api/raporlar", json={"name": "Tedarikci kirilimi",
                                         "tanim": {"taban": "firma", "olculer": ["harcama"], "gruplar": ["tedarikci"]}})
    assert r.status_code == 200, r.text
    z = _zamanla(ayse, hazir_id=None, rapor_id=r.json()["id"], alicilar=[{"tur": "kullanici", "id": ids["ayse"]}])
    _geri_al(kur["db"], z["id"])
    P.vadesi_gelenler(datetime.now() + YARIN)
    g = ayse.get("/api/raporlar/gelen").json()["kayitlar"][0]
    assert ayse.get(f"/api/raporlar/gelen/{g['id']}").json()["yetki_degisti"] is False
    c = _db(kur)
    p = _profil(kur["admin"], "A tedarikcisiz", [D.A], sorted(set(YP.IZLEYICI_EKRANLARI) - {"tedarikciler"}))
    c.execute("UPDATE users SET profile_id = ? WHERE id = ?", (p, ids["ayse"]))
    c.commit()
    r = ayse.get(f"/api/raporlar/gelen/{g['id']}").json()
    assert r["yetki_degisti"] is True and r["ozet"] is None and r["cevap"] is None, r
    assert ayse.get(f"/api/raporlar/gelen/{g['id']}/dosya").status_code == 403
