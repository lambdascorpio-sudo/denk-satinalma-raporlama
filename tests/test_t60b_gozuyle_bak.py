"""Tur 60-B — "Gözüyle bak" kişi bazlı önizleme + rapor yetki borçları (docs/BORC.md B5, B6). Yüzey: YETKİ.

1. Kişi önizlemesi (POST /api/auth/kullanici-onizle): yalnız Yönetici; etkin yetki önizlenen KİŞİNİN (profil + firma
   kapsamı + "yalnız kendi" sipariş kapsamı onun ERP adlarıyla + ad gizleme) — kişinin kendi oturumuyla AYNI yanıt;
   salt okunur (yazma 403 onizleme:true, yönetim uçları 403); çıkış tek uç; denetim kaydı.
2. B5: paylaşım kaldırılınca gelen kayıt "paylasim_kaldirildi" der (Denk'te aç 404'e düşmez); silinen rapor "silindi".
3. B6 (DOGRULAMA-50): Ş2 alıcı görünümü paylaş/zamanla izni ister · Ş3 Paylaşamaz kullanıcının zamanlaması yalnız
   kendine (yazmada 403, koşuda başkası düşer + sayılır) · Ş4 "Yeniden dene" yakın zamanda teslim alana gitmez.
"""
import re
import sqlite3
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

import test_firma_yetki_detektor as FD
from app import yetki_profili as YP
from app.services import rapor_paylasim as P
from tests import test_t53_yetki_devri as T53
from tests.test_r3_paylasim_zamanlama import HAZIR, TANIM, _istemci, _kullanici as _r3_kullanici, _profil

ONIZLE = "/api/auth/kullanici-onizle"
CIK = "/api/auth/profil-onizle/cik"
# Kişinin kendi oturumuyla BİREBİR aynı dönmesi gereken okuma uçları (kapsam + ad gizleme + sipariş kapsamı)
AYNI_UCLAR = ("/api/orders/", "/api/suppliers/", "/api/filters/values?field=buyer")


def _me_ozeti(c):
    m = c.get("/api/auth/me").json()
    return {k: m.get(k) for k in ("ekranlar", "ozel_anahtarlar", "tum_firmalar", "firmalar", "veri_yetkisi",
                                  "siparis_kapsami", "satinalmaci_adlari", "kisi_izni", "kapsam_kisitli")}


def _ayni_mi(admin, kisi, uid):
    """Kişinin kendi yanıtları ↔ yöneticinin kişi önizlemesindeki yanıtları."""
    kendi = {u: (kisi.get(u).status_code, kisi.get(u).json()) for u in AYNI_UCLAR}
    kendi_me = _me_ozeti(kisi)
    r = admin.post(ONIZLE, json={"user_id": uid})
    assert r.status_code == 200, r.text
    try:
        onizleme = {u: (admin.get(u).status_code, admin.get(u).json()) for u in AYNI_UCLAR}
        return kendi, onizleme, kendi_me, _me_ozeti(admin), admin.get("/api/auth/me").json()["onizleme"]
    finally:
        assert admin.post(CIK).status_code == 200


# ═══ 1. Kişi önizlemesi ═══════════════════════════════════════════════════════════════════════════════════════════════

def test_kisi_onizleme_yalniz_yonetici_ve_girdi(admin_client, db_path):
    FD._seed(db_path)
    k, uid, _pid = T53._kullanici(admin_client, "izleyen1")
    admin_id = next(u["id"] for u in admin_client.get("/api/auth/users").json() if u["username"] == "admin")
    assert k.post(ONIZLE, json={"user_id": admin_id}).status_code == 403          # izleyici: kapı
    assert admin_client.post(ONIZLE, json={"user_id": admin_id}).status_code == 400   # kendi hesabı
    assert admin_client.post(ONIZLE, json={"user_id": 987654}).status_code == 404
    assert admin_client.post(ONIZLE, json={"user_id": "1"}).status_code == 400
    assert admin_client.post(ONIZLE, json={"user_id": True}).status_code == 400
    assert admin_client.get("/api/auth/me").json()["onizleme"] is None            # hiçbiri önizleme açmadı


def test_kisi_onizleme_yalniz_kendi_kisinin_erp_adiyla(admin_client, db_path):
    """Profil önizlemesinde kişi yok → "ad bağlı değil"; kişi önizlemesinde kişinin adlarıyla, kendi oturumu gibi."""
    FD._seed(db_path)
    k, uid, pid = T53._kullanici(admin_client, "kendici", kendi=True, sat_adi=T53.KENDI_ADI)
    kendi, onz, kendi_me, onz_me, bant = _ayni_mi(admin_client, k, uid)
    assert kendi == onz
    assert kendi_me == onz_me
    assert onz_me["siparis_kapsami"]["durum"] == "kendi" and onz_me["satinalmaci_adlari"] == [T53.KENDI_ADI]
    assert bant["kullanici_id"] == uid and bant["kullanici_adi"] == "kendici" and bant["profil_id"] == pid
    siparisler = onz["/api/orders/"][1]
    assert "A-SIPARIS-2" in str(siparisler) and "A-SIPARIS-1" not in str(siparisler)
    # profil önizlemesi (kişisiz) aynı rolde "ad bağlı değil" — kişi önizlemesi gerçekten kişiye özel
    assert admin_client.post("/api/auth/profil-onizle", json={"profile_id": pid}).status_code == 200
    try:
        assert admin_client.get("/api/auth/me").json()["siparis_kapsami"]["durum"] == "ad_bagli_degil"
    finally:
        admin_client.post(CIK)


def test_kisi_onizleme_firma_kapsami_ve_ad_gizleme(admin_client, db_path):
    FD._seed(db_path)
    k, uid, _ = T53._kullanici(admin_client, "dar", tum=False, firmalar=[FD.A], cikar={YP.SATINALMACI_ADI})
    kendi, onz, kendi_me, onz_me, _b = _ayni_mi(admin_client, k, uid)
    assert kendi == onz and kendi_me == onz_me
    assert onz_me["tum_firmalar"] is False and [f["id"] for f in onz_me["firmalar"]] == [FD.A]
    metin = str(onz["/api/orders/"][1])
    assert "B-SIPARIS" not in metin and "GIZLI-B" not in metin                    # firma kapsamı
    assert FD.ALICI_ORTAK not in metin and "Uyd Alici A" not in metin             # ad gizleme
    # yöneticinin kendi görünümü geniş (önizleme gerçekten daralttı)
    assert "B-SIPARIS" in str(admin_client.get("/api/orders/").json())


def test_kisi_onizleme_salt_okur_yonetim_kapali_cikis_ve_denetim(admin_client, db_path):
    FD._seed(db_path)
    _k, uid, _ = T53._kullanici(admin_client, "bakilan")
    assert admin_client.post(ONIZLE, json={"user_id": uid}).status_code == 200
    try:
        r = admin_client.post("/api/raporlar", json={"name": "x", "tanim": TANIM})
        assert r.status_code == 403 and r.json().get("onizleme") is True
        r = admin_client.put("/api/settings/teslim_esik", json={"value": 1})
        assert r.status_code == 403
        assert admin_client.get("/api/auth/users").status_code == 403             # require_admin önizlemede kapalı
        assert admin_client.post(ONIZLE, json={"user_id": uid}).status_code == 403  # önizlemede yeni önizleme yok
    finally:
        r = admin_client.post(CIK)
    assert r.status_code == 200 and r.json()["onizleme_vardi"] is True
    assert admin_client.get("/api/auth/users").status_code == 200
    assert admin_client.get("/api/auth/me").json()["onizleme"] is None
    c = sqlite3.connect(db_path)
    try:
        eylemler = [r[0] for r in c.execute("SELECT action FROM audit_log")]
    finally:
        c.close()
    assert "kullanici_onizleme_basla" in eylemler and "kullanici_onizleme_bitir" in eylemler


def test_kisi_onizleme_rol_degisince_bir_sonraki_istekte(admin_client, db_path):
    """Önizleme sürerken kişinin rolü değişirse etkin yetki bir sonraki istekte günceldir (DB'den)."""
    FD._seed(db_path)
    _k, uid, pid = T53._kullanici(admin_client, "degisen")
    assert admin_client.post(ONIZLE, json={"user_id": uid}).status_code == 200
    try:
        once = admin_client.get("/api/auth/me").json()["kapsam_surumu"]
        c = sqlite3.connect(db_path)
        try:
            c.execute("DELETE FROM access_profile_companies WHERE profile_id = ?", (pid,))
            c.execute("UPDATE access_profiles SET tum_firmalar = 0 WHERE id = ?", (pid,))
            c.execute("INSERT INTO access_profile_companies(profile_id, company_id) VALUES (?, ?)", (pid, FD.A))
            c.commit()
        finally:
            c.close()
        m = admin_client.get("/api/auth/me").json()
        assert m["kapsam_surumu"] != once and m["tum_firmalar"] is False
    finally:
        admin_client.post(CIK)


# ═══ 2. B5 — paylaşım kaldırılınca gelen kayıt ════════════════════════════════════════════════════════════════════════

@pytest.fixture
def r3(admin_client, db_path):
    FD._seed(db_path)
    a = admin_client
    p_a = _profil(a, "Firma A satinalma", [FD.A])
    ids = {"ayse": _r3_kullanici(a, "ayse", p_a), "mert": _r3_kullanici(a, "mert", p_a)}
    return {"admin": a, "ids": ids, "db": db_path, "ayse": _istemci("ayse", "Ayse-Sifre-2026")}


def _paylas(a, rid, uids, yeniden=None):
    body = {"hedefler": [{"tur": "kullanici", "id": u} for u in uids]}
    if yeniden is not None:
        body["yeniden"] = yeniden
    r = a.put(f"/api/raporlar/{rid}/paylasim", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_b5_paylasim_kaldirilinca_gelen_kayit_anlasilir(r3):
    a, ayse, uid = r3["admin"], r3["ayse"], r3["ids"]["ayse"]
    rid = a.post("/api/raporlar", json={"name": "Ortak", "tanim": TANIM}).json()["id"]
    gid = _paylas(a, rid, [uid])["teslim"]["kisiler"][0]["gelen_id"]
    assert gid
    g = ayse.get(f"/api/raporlar/gelen/{gid}").json()
    assert g["rapor_erisim"] == "acik" and g["rapor_erisim_mesaji"] is None
    _paylas(a, rid, [])                                                            # paylaşım kaldırıldı
    assert ayse.get(f"/api/raporlar/{rid}").status_code == 404                     # rapor ucu yine kapalı (sızıntı yok)
    g = ayse.get(f"/api/raporlar/gelen/{gid}")
    assert g.status_code == 200
    g = g.json()
    assert g["rapor_erisim"] == "paylasim_kaldirildi" and "Sahibi paylaşımı kaldırdı" in g["rapor_erisim_mesaji"]
    liste = ayse.get("/api/raporlar/gelen").json()
    satirlar = liste["kayitlar"] if isinstance(liste, dict) else liste
    assert next(x for x in satirlar if x["id"] == gid)["rapor_erisim"] == "paylasim_kaldirildi"
    assert a.delete(f"/api/raporlar/{rid}").status_code == 200
    g = ayse.get(f"/api/raporlar/gelen/{gid}")
    if g.status_code == 200:                    # kayıt kalıyorsa: bağ koptu (rapor_id NULL → bağlantı yok) ya da "silindi"
        g = g.json()
        assert (g["rapor_id"] is None and g["rapor_erisim"] is None) or g["rapor_erisim"] == "silindi"


# ═══ 3. B6 — DOGRULAMA-50 Ş2-Ş4 ═══════════════════════════════════════════════════════════════════════════════════════

IZINLER = ("rapor.paylas", "rapor.zamanla", "rapor.kur")


@pytest.fixture
def izin(admin_client, db_path):
    FD._seed(db_path)
    a = admin_client
    tam = sorted(YP.IZLEYICI_EKRANLARI)
    hicbiri = sorted(set(YP.IZLEYICI_EKRANLARI) - set(IZINLER))
    pids = {"tam": _profil(a, "Rapor tam", None, tam), "izinsiz": _profil(a, "Rapor izinsiz", None, hicbiri)}
    for iz in IZINLER:
        pids[iz] = _profil(a, f"Yalniz {iz}", None, hicbiri + [iz])
    out = {"admin": a, "db": db_path, "pids": pids, "ids": {}}
    for ad, pid in pids.items():
        k = "k_" + re.sub(r"\W", "_", ad)
        out["ids"][ad] = _r3_kullanici(a, k, pid)
        out[ad] = _istemci(k, "Yeni-Sifre-2026")
    return out


def _kapali(r, iz):
    return r.status_code == 403 and r.json().get("ekran_kapali") is True and iz in r.json().get("gereken_ekranlar", [])


def test_s2_alici_gorunumu_paylas_ya_da_zamanla_izni_ister(izin):
    q = {"hedef_tur": "kullanici", "hedef_id": izin["ids"]["tam"], "hazir_id": HAZIR}
    for ad in ("izinsiz", "rapor.kur"):
        r = izin[ad].get("/api/raporlar/alici-gorunumu", params=q)
        assert r.status_code == 403, (ad, r.status_code)
    # Tur 60-B2 (KAPI): yalnız Zamanlayabilir (paylaşamaz) başkasının satırını okumaz — kendi satırı test_t60b2_yetki'de
    assert izin["rapor.zamanla"].get("/api/raporlar/alici-gorunumu", params=q).status_code == 403
    for ad in ("rapor.paylas", "tam"):
        assert izin[ad].get("/api/raporlar/alici-gorunumu", params=q).status_code == 200, ad
    # Yönetici profil önizlemesinde (salt okunur, paylaşamaz) de kapalı
    a = izin["admin"]
    assert a.post("/api/auth/profil-onizle", json={"profile_id": izin["pids"]["tam"]}).status_code == 200
    try:
        assert a.get("/api/raporlar/alici-gorunumu", params=q).status_code == 403
    finally:
        a.post(CIK)


def _zamanla(c, alicilar):
    return c.post("/api/raporlar/zamanlamalar", json={
        "hazir_id": HAZIR, "siklik": "gunluk", "saat": "08:00", "kayan_donem": "tum", "bicim": "xlsx",
        "alicilar": alicilar})


def test_s3_paylasamaz_kullanici_zamanlamayi_yalniz_kendine_kurar(izin):
    c, ids = izin["rapor.zamanla"], izin["ids"]
    r = _zamanla(c, [{"tur": "kullanici", "id": ids["tam"]}])
    assert _kapali(r, "rapor.paylas") and r.json()["detail"] == P.ZAMANLAMA_YALNIZ_KENDINE
    r = _zamanla(c, [{"tur": "profil", "id": izin["pids"]["tam"]}])
    assert _kapali(r, "rapor.paylas")
    r = _zamanla(c, [{"tur": "kullanici", "id": ids["rapor.zamanla"]}])             # yalnız kendine: serbest
    assert r.status_code == 200, r.text
    zid = r.json()["id"]
    r = c.put(f"/api/raporlar/zamanlamalar/{zid}", json={"alicilar": [{"tur": "kullanici", "id": ids["tam"]}]})
    assert _kapali(r, "rapor.paylas")
    # Paylaşabilen + zamanlayabilen başkasına kurar
    assert _zamanla(izin["tam"], [{"tur": "kullanici", "id": ids["rapor.zamanla"]}]).status_code == 200


def test_s3_paylasma_izni_sonradan_kalkarsa_kosu_yalniz_kurana(izin):
    tam, ids = izin["tam"], izin["ids"]
    r = _zamanla(tam, [{"tur": "kullanici", "id": ids["tam"]}, {"tur": "kullanici", "id": ids["rapor.kur"]}])
    assert r.status_code == 200, r.text
    zid = r.json()["id"]
    c = sqlite3.connect(izin["db"])
    try:
        c.execute("INSERT OR REPLACE INTO access_profile_screens(profile_id, screen_key, enabled) VALUES (?,?,0)",
                  (izin["pids"]["tam"], "rapor.paylas"))
        c.commit()
    finally:
        c.close()
    r = tam.put(f"/api/raporlar/zamanlamalar/{zid}", json={"simdi_gonder": True})
    assert r.status_code == 200, r.text
    simdi = r.json()["simdi"]
    assert simdi["paylasim_izni_yok"] == 1 and simdi["alici"] == 1
    c = sqlite3.connect(izin["db"])
    try:
        alanlar = {u for (u,) in c.execute("SELECT kullanici_id FROM gelen_raporlar WHERE zamanlama_id = ? AND "
                                            "json_extract(ozet_json, '$.tur') IS NOT 'bilgi'", (zid,))}
    finally:
        c.close()
    assert ids["rapor.kur"] not in alanlar


def test_s4_yeniden_dene_yakinda_teslim_alana_gitmez(r3):
    a, uid = r3["admin"], r3["ids"]["ayse"]
    rid = a.post("/api/raporlar", json={"name": "Tekrar", "tanim": TANIM}).json()["id"]
    assert _paylas(a, rid, [uid])["teslim"]["gonderilen"] == 1
    for _ in range(3):                                                             # art arda "Yeniden dene"
        t = _paylas(a, rid, [uid], yeniden=[uid])["teslim"]
        assert t["gonderilen"] == 0 and t["yeniden_atlanan"] == 1
    c = sqlite3.connect(r3["db"])
    try:
        assert c.execute("SELECT COUNT(*) FROM gelen_raporlar WHERE kullanici_id = ? AND rapor_id = ?",
                         (uid, rid)).fetchone()[0] == 1
        eski = (datetime.now() - timedelta(minutes=P.YENIDEN_ARALIK_DK + 1)).strftime(P.ZAMAN_BICIMI)
        c.execute("UPDATE gelen_raporlar SET olusma = ? WHERE kullanici_id = ? AND rapor_id = ?", (eski, uid, rid))
        c.commit()
    finally:
        c.close()
    t = _paylas(a, rid, [uid], yeniden=[uid])["teslim"]                            # aralık geçti: yeniden gider
    assert t["gonderilen"] == 1 and t["yeniden_atlanan"] == 0
