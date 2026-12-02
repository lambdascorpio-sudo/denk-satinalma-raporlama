"""Tur 47-L (YETKİ YÜZEYİ) — Açık siparişler kendi ekran anahtarı (`acik_siparisler`) + "Benim verilerim" kişi iznisiz.

karar 2026-10-12: "bazı izleyicilere gözükmemesini istiyorum". Açık siparişler bugüne dek Siparişler ekranıyla açılıyordu.
(a) anahtar kapalı profil → 3 uç 403 ekran_kapali, aramada ekran satırı yok · (b) Siparişler ↔ Açık siparişler bağımsız
(c) geriye uyum: anahtar satırı HİÇ yazılmamış eski profil = Siparişler değeri (şema/veri yazımı yok, okumada devralma)
(d) KAPI kararı: kullanıcının KENDİ satınalmacı adlarıyla süzmesi kişi izni istemez; başka ad / koşul / boş kovası → 403.
"""
import sqlite3

import pytest

from app import yetki_profili as YP
from tests import test_firma_yetki_detektor as D
from tests.test_t32a_yetki_profilleri import _istemci, _kullanici, _profil, _yerlesik
from tests.test_t46a_benim import _adlari_yaz, ortam  # noqa: F401  (pytest fixture)

ACIK_UCLAR = ("/api/acik-siparisler/", "/api/acik-siparisler/liste", "/api/acik-siparisler/excel")


def _ekran_kapali(r):
    return r.status_code == 403 and r.json().get("ekran_kapali") is True


def _ekran_satirlari(c, q="açık sipariş"):
    r = c.get("/api/ara", params={"q": q})
    assert r.status_code == 200, r.text
    return [s for g in r.json()["gruplar"] if g["tur"] == "ekran" for s in g["sonuclar"]]


def _oturum(admin, ad, ekranlar):
    pid = _profil(admin, f"P47L {ad}", None, ekranlar=list(ekranlar) + ["export.excel"])
    _kullanici(admin, ad, pid)
    return pid, _istemci(ad)


# ── katalog ──────────────────────────────────────────────────────────────────────────────────────────────────────

def test_katalogda_siparislerin_hemen_altinda_ve_eslemede():
    k = list(YP.EKRAN_ANAHTARLARI)
    assert k[k.index("siparisler") + 1] == "acik_siparisler"
    assert {a: ad for a, ad, _g in YP.EKRANLAR}["acik_siparisler"] == "Açık siparişler"
    for u in ("GET /api/acik-siparisler/", "GET /api/acik-siparisler/liste"):
        assert YP.ESLEME[u] == (("acik_siparisler",),), u
    assert YP.ESLEME["GET /api/acik-siparisler/excel"] == (("acik_siparisler",), ("export.excel",))
    assert "acik_siparisler" in YP.CEKMECE_EKRANLARI and "acik_siparisler" in YP.IZLEYICI_EKRANLARI


def test_profil_duzenleyici_katalogunda_satir(admin_client):
    kat = admin_client.get("/api/auth/ekranlar").json()["ekranlar"]
    sira = [e["anahtar"] for e in kat]
    assert sira[sira.index("siparisler") + 1] == "acik_siparisler"
    e = next(e for e in kat if e["anahtar"] == "acik_siparisler")
    assert e["ad"] == "Açık siparişler" and e["grup"] == "Kayıtlar"


# ── (a) kapalı + (b) bağımsız ────────────────────────────────────────────────────────────────────────────────────

def test_kapali_profil_uclar_403_ve_aramada_yok(admin_client, db_path):
    D._seed(db_path)
    _p, c = _oturum(admin_client, "l47sip", ["siparisler"])
    for yol in ACIK_UCLAR:
        assert _ekran_kapali(c.get(yol)), yol
    assert c.get("/api/auth/me").json()["ekranlar"] == ["siparisler"]
    assert "Açık siparişler" not in str(_ekran_satirlari(c))
    assert c.get("/api/orders/", params={"page_size": 5}).status_code == 200        # Siparişler açık kalır


def test_yalniz_acik_siparisler_acik_siparisler_kapali(admin_client, db_path):
    D._seed(db_path)
    _p, c = _oturum(admin_client, "l47acik", ["acik_siparisler"])
    for yol in ACIK_UCLAR[:2]:
        r = c.get(yol)
        assert r.status_code == 200, (yol, r.status_code, r.text[:200])
    r = c.get(ACIK_UCLAR[2])                       # Excel: ekran kapısından geçer (kuyruk boşsa 400 iş kuralı)
    assert r.status_code != 403 and not _ekran_kapali(r), r.text[:200]
    assert _ekran_kapali(c.get("/api/orders/", params={"page_size": 5}))            # Siparişler listesi kapalı
    assert c.get(f"/api/orders/{D.PO_A1}").status_code == 200                       # çekmece zinciri açık
    assert "Açık siparişler" in str(_ekran_satirlari(c))


# ── (c) geriye uyum ──────────────────────────────────────────────────────────────────────────────────────────────

def _satiri_sil(db_path, pid):
    """Tur 47-L öncesi kaydedilmiş profili taklit eder: acik_siparisler satırı hiç yok."""
    con = sqlite3.connect(db_path)
    con.execute("DELETE FROM access_profile_screens WHERE profile_id=? AND screen_key='acik_siparisler'", (pid,))
    con.commit()
    con.close()


def test_geriye_uyum_satiri_olmayan_profil_siparisler_degerini_alir(admin_client, db_path):
    D._seed(db_path)
    p_ac, c_ac = _oturum(admin_client, "l47eskiac", ["siparisler"])
    p_ka, c_ka = _oturum(admin_client, "l47eskikapali", ["ozet"])
    _satiri_sil(db_path, p_ac)
    _satiri_sil(db_path, p_ka)
    assert "acik_siparisler" in c_ac.get("/api/auth/me").json()["ekranlar"]           # açık olan kapanmaz
    assert c_ac.get("/api/acik-siparisler/liste").status_code == 200
    assert "acik_siparisler" not in c_ka.get("/api/auth/me").json()["ekranlar"]       # kapalı olan açılmaz
    assert _ekran_kapali(c_ka.get("/api/acik-siparisler/liste"))
    # profil düzenleyicisi devralınan değeri gösterir (bir kez kaydedilince satır açıkça yazılır)
    assert "acik_siparisler" in admin_client.get(f"/api/auth/profiller/{p_ac}").json()["ekranlar"]


def test_geriye_uyum_kaydedilmis_kapali_satir_devralinmaz(admin_client, db_path):
    D._seed(db_path)
    _p, c = _oturum(admin_client, "l47acikkapali", ["siparisler"])             # satır yazıldı: acik_siparisler=0
    assert "acik_siparisler" not in c.get("/api/auth/me").json()["ekranlar"]
    assert _ekran_kapali(c.get("/api/acik-siparisler/"))


def test_geriye_uyum_yerlesik_izleyici_ve_yonetici(admin_client, db_path):
    from app.database import get_db
    iz = _yerlesik(admin_client, "izleyici")
    _satiri_sil(db_path, iz)
    conn = get_db()
    try:
        assert "acik_siparisler" in YP.profil_acik(conn, iz)                        # izleyici: Siparişler açık → açık
        assert "acik_siparisler" in YP.profil_etkin(conn, YP.yerlesik_id(conn, "yonetici")).acik
    finally:
        conn.close()


# ── (d) Benim verilerim: kendi adıyla süzme kişi izni istemez ────────────────────────────────────────────────────

def _ids(c, f):
    r = c.get("/api/orders/", params={"f": f, "page_size": 100})
    return r.status_code, (sorted(d["id"] for d in r.json()["data"]) if r.status_code == 200 else None)


def test_izinsiz_kendi_adi_200_dogru_kume(ortam):  # noqa: F811
    ad, uid, o = ortam
    _adlari_yaz(ad, uid["seda"], ["Ali"])
    me = o["seda"].get("/api/auth/me").json()
    assert me["kisi_izni"] is False and me["satinalmaci_adlari"] == ["Ali"]
    assert _ids(o["seda"], "satinalmaci:Ali") == (200, [1, 3, 5])                     # izinli elif ile aynı küme
    assert _ids(o["elif"], "satinalmaci:Ali") == (200, [1, 3, 5])
    assert o["seda"].get("/api/acik-siparisler/liste", params={"f": "satinalmaci:Ali"}).status_code == 200


@pytest.mark.parametrize("f", [
    "satinalmaci:Veli",                       # başka ad
    "satinalmaci:Ali|Veli",                   # kendi + başka ad
    ["satinalmaci:Ali", "satinalmaci:Veli"],  # kendi + başka ad (ayrı parametre)
    "satinalmaci:Ali|",                       # (boş) kovası
    "satinalmaci~nin:Veli",                   # koşul
    "satinalmaci~icerir:Ali",                 # koşul (kendi adıyla bile)
    "alan:satinalmaci:Ali",                   # serbest kişi alanı (ayrı alan)
])
def test_izinsiz_baska_ad_ya_da_kosul_403(ortam, f):  # noqa: F811
    ad, uid, o = ortam
    _adlari_yaz(ad, uid["seda"], ["Ali"])
    assert _ids(o["seda"], f)[0] == 403


def test_izinsiz_ad_tanimsiz_eski_kural_ve_deger_listesi_kapali(ortam):  # noqa: F811
    ad, uid, o = ortam
    assert _ids(o["seda"], "satinalmaci:Ali")[0] == 403                                # ad yok → eski kural
    _adlari_yaz(ad, uid["seda"], ["x"])                                               # yer tutucu değere eş ad
    assert o["seda"].get("/api/filters/values", params={"field": "satinalmaci"}).status_code == 403
