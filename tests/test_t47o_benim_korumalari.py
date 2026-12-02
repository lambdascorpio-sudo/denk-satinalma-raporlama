"""Tur 47-O — 47-L "kendi adıyla süzme kişi izni istemez" istisnasının dört KORUMASI (DOGRULAMA-47L SARI-2: bu
korumalar mutasyonla bozulunca t47l/t46a yeşil kalıyordu). Her test tek korumaya bağlıdır:
(1) profil önizlemesinde isteyen = None (app/filters.py alan_suzgec_kapsami) — yöneticinin kendi adı önizlenen profile
    geçmez · (2) rapor paylaşımında isteyen = None (app/services/rapor_paylasim.hesapla) — tetikleyenin adı alıcıya geçmez
(3) /me önizlemede ad dönmez (app/routers/auth.py) — önizlenen profilin izni eski kural
(4) views `benim` işareti okuyansız + izinsiz düşer; başka adlı görünüm izinsiz okuyanda düşer (app/routers/views.py _coz).
"""
import json

from app import filters as F
from tests.test_t32a_yetki_profilleri import _profil
from tests.test_t46a_benim import _adlari_yaz, ortam  # noqa: F401  (pytest fixture)


def _admin_ad_ve_onizleme(ad, admin_adlari=("Ali",)):
    me = ad.get("/api/auth/me").json()
    _adlari_yaz(ad, me["id"], list(admin_adlari))
    pid = _profil(ad, "P47O onizleme izinsiz", None, ekranlar=["ozet", "siparisler"])       # ekip.kisi YOK
    r = ad.post("/api/auth/profil-onizle", json={"profile_id": pid})
    assert r.status_code == 200, r.text
    return me["id"]


# ── (1) önizlemede isteyen = None ────────────────────────────────────────────────────────────────────────────────

def test_onizlemede_yoneticinin_kendi_adi_istisna_acmaz(ortam):  # noqa: F811
    ad, _uid, _o = ortam
    assert ad.get("/api/orders/", params={"f": "satinalmaci:Ali", "page_size": 5}).status_code == 200   # önizleme öncesi
    _admin_ad_ve_onizleme(ad)
    try:
        r = ad.get("/api/orders/", params={"f": "satinalmaci:Ali", "page_size": 5})
        assert r.status_code == 403, r.text[:200]        # önizlenen profilin kişi izni yok; yöneticinin adı geçmez
    finally:
        ad.post("/api/auth/profil-onizle/cik")


# ── (3) /me önizlemede ad dönmez ─────────────────────────────────────────────────────────────────────────────────

def test_me_onizlemede_yoneticinin_adlarini_donmez(ortam):  # noqa: F811
    ad, _uid, _o = ortam
    _admin_ad_ve_onizleme(ad)
    try:
        me = ad.get("/api/auth/me").json()
        assert me["onizleme"] is not None
        assert me["kisi_izni"] is False and me["satinalmaci_adlari"] == []
    finally:
        ad.post("/api/auth/profil-onizle/cik")
    assert ad.get("/api/auth/me").json()["satinalmaci_adlari"] == ["Ali"]                 # önizleme dışı: kendi adı


# ── (2) rapor paylaşımında isteyen = None ────────────────────────────────────────────────────────────────────────

def test_rapor_paylasiminda_isteyen_bagladan_dusurulur(ortam, monkeypatch):  # noqa: F811
    from app import yetki_profili as YP
    from app.database import get_db
    from app.services import rapor_paylasim as RP
    goruldu = []

    def yakala(*_a, **_k):
        goruldu.append((F._ISTEYEN.get(), F.kendi_adlari(conn)))
        return {}

    monkeypatch.setattr(RP, "_hesapla_kapsamda", yakala)
    ad, uid, _o = ortam
    _adlari_yaz(ad, uid["seda"], ["Ali"])
    conn = get_db()
    tok = F.isteyen_ayarla(uid["seda"])          # paylaşımı tetikleyen istek (ör. "şimdi gönder") Seda'nın bağlamında
    try:
        assert F.kendi_adlari(conn) == frozenset({"Ali"})
        e = YP.profil_etkin(conn, YP.yerlesik_id(conn, "yonetici"))
        RP.hesapla({"hazir_id": "x"}, e, {"id": uid["seda"]}, None, None, None)
        assert goruldu == [(None, frozenset())]  # alıcı bağlamında kendi-ad istisnası KAPALI (fail-closed)
        assert F._ISTEYEN.get() == uid["seda"]    # çıkışta isteğin bağlamı geri gelir
    finally:
        F._ISTEYEN.reset(tok)
        conn.close()


# ── (4) views: benim / başka adlı görünüm ────────────────────────────────────────────────────────────────────────

def test_views_benim_okuyansiz_ve_izinsiz_duser(ortam):  # noqa: F811
    from app.database import get_db
    from app.routers import views as V
    ad, uid, _o = ortam
    _adlari_yaz(ad, uid["seda"], ["Ali"])
    conn = get_db()
    tok = F.kisi_izni_ayarla(False)
    try:
        state, dusen, uyari = V._coz(conn, json.dumps({"benim": True, "f": ["evrak_tipi:PO001"]}), True, None, None)
        assert state["f"] == ["evrak_tipi:PO001"] and dusen == 1 and V.BENIM_IZINSIZ_UYARI in uyari
        state, dusen, _u = V._coz(conn, json.dumps({"benim": True}), True, None, uid["seda"])   # okuyan var: kendi adı
        assert state["f"] == ["satinalmaci:Ali"] and dusen == 0
    finally:
        F._KISI_IZNI.reset(tok)
        conn.close()


def test_views_baska_adli_gorunum_izinsiz_okuyanda_duser(ortam):  # noqa: F811
    ad, uid, o = ortam
    _adlari_yaz(ad, uid["seda"], ["Ali"])
    vid = {}
    for adi, f in (("Veli'nin", "satinalmaci:Veli"), ("Ali'nin", "satinalmaci:Ali")):
        r = o["elif"].post("/api/views", json={"name": adi, "screen": "ozet", "shared": True, "state": {"f": [f]}})
        assert r.status_code == 200, r.text
        vid[adi] = r.json()["id"]
    sd = {x["id"]: x for x in o["seda"].get("/api/views").json()}
    assert sd[vid["Veli'nin"]]["state"]["f"] == [] and sd[vid["Veli'nin"]]["dropped"] == 1      # başkasının adı düşer
    assert sd[vid["Ali'nin"]]["state"]["f"] == ["satinalmaci:Ali"] and sd[vid["Ali'nin"]]["dropped"] == 0
