"""Tur 84: "Zamanla" / "Şimdi gönder" isteği raporu beklemez. Zamanlama kaydı ve pencere istek içinde; koşu arkada kendi
bağlantısıyla, her alıcı kendi yetkisiyle. Süresinde biterse tam sonuç, bitmezse {"durum": "suruyor", "alici": n}."""
import json
import threading
import time
from datetime import datetime, timedelta

import pytest

import test_firma_yetki_detektor as FD
from app.database import aktif_izinli, gecici_kapsam, get_db
from app.routers import raporlar as RR
from app.services import rapor_paylasim as P
from tests.test_r3_paylasim_zamanlama import TANIM, _kullanici as _r3_kullanici, _profil
from tests.test_t60b_gozuyle_bak import r3  # noqa: F401  (fikstür)
from tests.test_t62a_borc import _db, _gelen_sayisi, _pencere_kayitlari


def _kur(a, uids, simdi=False, ad="Arka"):
    rid = a.post("/api/raporlar", json={"name": ad, "tanim": TANIM}).json()["id"]
    r = a.post("/api/raporlar/zamanlamalar", json={
        "rapor_id": rid, "siklik": "aylik", "gun": 28, "saat": "08:00", "kayan_donem": "sabit", "simdi_gonder": simdi,
        "alicilar": [{"tur": "kullanici", "id": u} for u in uids]})
    assert r.status_code == 200, r.text
    return r.json()


def _bekle(kosul, sn=30.0):
    son = time.monotonic() + sn
    while time.monotonic() < son:
        if kosul():
            return True
        time.sleep(0.02)
    return False


def _satir(a, zid):
    return next(z for z in a.get("/api/raporlar/zamanlamalar").json() if z["id"] == zid)


@pytest.fixture
def engel(monkeypatch):
    """Koşu `birak` gelene dek durur; istek beklemez (SIMDI_BEKLEME_SN=0). `hata` verilirse koşu o istisnayla düşer."""
    basladi, birak = threading.Event(), threading.Event()
    gercek, durum = P.calistir_zamanlama, {"hata": None, "cagri": 0}

    def yavas(conn, z, vade):
        durum["cagri"] += 1
        basladi.set()
        assert birak.wait(30)
        if durum["hata"] is not None:
            raise durum["hata"]
        return gercek(conn, z, vade)
    monkeypatch.setattr(P, "calistir_zamanlama", yavas)
    monkeypatch.setattr(RR, "SIMDI_BEKLEME_SN", 0)
    yield {"basladi": basladi, "birak": birak, "durum": durum}
    birak.set()
    for t in threading.enumerate():
        if t.name.startswith("simdi-gonder-"):      # test DB'si kapanmadan koşu bitsin
            t.join(30)


def test_suruyor_doner_kayit_hemen_var_is_bitince_kutu_dolu(r3, engel):
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    r = _kur(a, [uid], simdi=True)
    zid = r["id"]
    assert r["simdi"] == {"durum": "suruyor", "alici": 1}
    assert r["gonderim_suruyor"] is True
    assert engel["basladi"].wait(10)
    assert _db(db, "SELECT COUNT(*) FROM rapor_zamanlama WHERE id=?", (zid,))[0][0] == 1
    assert _gelen_sayisi(db, uid, zid=zid) == 0
    assert _satir(a, zid)["gonderim_suruyor"] is True
    engel["birak"].set()
    assert _bekle(lambda: not _satir(a, zid)["gonderim_suruyor"])
    assert _gelen_sayisi(db, uid, zid=zid) == 1
    kayit = _pencere_kayitlari(db, zid)
    assert len(kayit) == 1 and kayit[0]["durum"] == "tamam" and kayit[0]["ok"] == 1
    assert _satir(a, zid)["son_sonuc"]["gonderilen"] == 1


def test_put_ayni_yol_ikinci_eszamanli_istek_suruyor_alir_hesap_tek(r3, engel):
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _kur(a, [uid])["id"]
    ilk = a.put(f"/api/raporlar/zamanlamalar/{zid}", json={"simdi_gonder": True}).json()["simdi"]
    assert ilk == {"durum": "suruyor", "alici": 1}
    assert engel["basladi"].wait(10)
    ikinci = a.put(f"/api/raporlar/zamanlamalar/{zid}", json={"simdi_gonder": True}).json()["simdi"]
    assert ikinci["pencere"] == "suruyor" and ikinci["atlandi"] == RR.SIMDI_SURUYOR and ikinci["gonderilen"] == 0
    assert ikinci["hata"] is None                      # bilinmiyor; 0 yazılmaz
    engel["birak"].set()
    assert _bekle(lambda: _gelen_sayisi(db, uid, zid=zid) == 1)
    assert engel["durum"]["cagri"] == 1


def test_is_parcacigi_hatasi_kayitta_hata_olarak_ve_loglanir(r3, engel, caplog):
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _kur(a, [uid])["id"]
    engel["durum"]["hata"] = RuntimeError("kasten")
    with caplog.at_level("ERROR", logger=RR.__name__):
        assert a.put(f"/api/raporlar/zamanlamalar/{zid}", json={"simdi_gonder": True}).json()["simdi"]["durum"] == "suruyor"
        engel["birak"].set()
        assert _bekle(lambda: _pencere_kayitlari(db, zid)[0]["durum"] != "suruyor")
    k = _pencere_kayitlari(db, zid)[0]
    assert k["durum"] == "hata" and k["ok"] == 0
    assert any("koşusu düştü" in x.getMessage() for x in caplog.records)
    assert _satir(a, zid)["gonderim_suruyor"] is False


def test_sure_icinde_biterse_tam_sonuc_doner(r3):
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    r = _kur(a, [uid], simdi=True)                     # conftest: SIMDI_BEKLEME_SN büyük
    assert r["simdi"]["gonderilen"] == 1 and "durum" not in r["simdi"]
    assert r["gonderim_suruyor"] is False
    assert _gelen_sayisi(db, uid, zid=r["id"]) == 1


def test_sure_icinde_dusen_kosu_istege_hata_olarak_doner(r3, monkeypatch):
    """Süresinde biten koşunun istisnası bugünkü sözleşmeyle isteğe çıkar (yutulmaz), pencere "hata"."""
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _kur(a, [uid])["id"]
    monkeypatch.setattr(P, "calistir_zamanlama", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("kasten")))
    with pytest.raises(RuntimeError):
        a.put(f"/api/raporlar/zamanlamalar/{zid}", json={"simdi_gonder": True})
    assert _pencere_kayitlari(db, zid)[0]["durum"] == "hata"


def test_iki_alici_kendi_kapsami_istek_baglami_sizmaz(r3, monkeypatch):
    """İstek Firma A kapsamındayken başlatılan koşu kapsamsız başlar; her alıcı kendi firmasıyla hesaplanır."""
    a, ayse, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    veli = _r3_kullanici(a, "veli", _profil(a, "Firma B satinalma", [FD.B]))
    zid = _kur(a, [ayse, veli])["id"]
    gercek, gorulen = P.hesapla, {}

    def izle(kaynak, e, user, *x, **k):
        gorulen[user["id"]] = (set(e.firmalar) if e.firmalar is not None else None, aktif_izinli())
        return gercek(kaynak, e, user, *x, **k)
    monkeypatch.setattr(P, "hesapla", izle)
    conn = get_db()
    try:
        with gecici_kapsam(frozenset({FD.A}), ()):
            sonuc = RR._simdi_gonder(conn, zid, None)
    finally:
        conn.close()
    assert sonuc["gonderilen"] == 2, sonuc
    assert gorulen[ayse] == ({FD.A}, None), gorulen      # koşunun bağlamı boş: istek kapsamı sızmadı
    assert gorulen[veli] == ({FD.B}, None), gorulen
    icerik = {r[0]: json.loads(r[1]) for r in _db(db, "SELECT kullanici_id, kapsam FROM gelen_raporlar WHERE zamanlama_id=?", (zid,))}
    assert set(icerik) == {ayse, veli}


def _pencere_yaz(db, zid, **detay):
    """Koşuyu gerçek sürede beklemeden pencere kaydı kurar (satırın okuduğu tek kaynak)."""
    _db(db, "INSERT INTO audit_log(username, action, target, detail, ok) VALUES ('t', ?, ?, ?, 0)",
        (RR.SIMDI_EYLEMI, str(zid), json.dumps({"zamanlama_id": zid, **detay})))


def test_simdi_son_kayit_yok_null(r3):
    a, uid = r3["admin"], r3["ids"]["ayse"]
    zid = _kur(a, [uid])["id"]
    assert _satir(a, zid)["simdi_son"] is None


def test_simdi_son_tamam_zaman_son_calisma_bicimi_son_calismaya_yazmaz(r3):
    a, uid = r3["admin"], r3["ids"]["ayse"]
    r = _kur(a, [uid], simdi=True)
    satir = _satir(a, r["id"])
    assert satir["simdi_son"]["durum"] == "tamam"
    assert datetime.strptime(satir["simdi_son"]["zaman"], P.ZAMAN_BICIMI)
    assert satir["son_calisma"] is None


@pytest.mark.parametrize("durum", ["hata", RR.SIMDI_ATLANDI])
def test_simdi_son_kayittaki_durumu_tasir(r3, durum):
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _kur(a, [uid])["id"]
    an = datetime(2026, 11, 9, 10, 15, 42)
    _pencere_yaz(db, zid, an=an.isoformat(), vade=an.isoformat(), durum=durum)
    satir = _satir(a, zid)
    assert satir["simdi_son"] == {"durum": durum, "zaman": "2026-11-09 10:15"}
    assert satir["gonderim_suruyor"] is False


def _surec(kalp):
    return {"kimlik": "x", "pid": 1, "makine": "baska-makine", "baslangic": kalp.isoformat(), "kalp": kalp.isoformat()}


def test_simdi_son_kalp_bayat_yarim(r3):
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _kur(a, [uid])["id"]
    an = datetime.now() - timedelta(seconds=RR.SIMDI_KALP_BAYAT_SN * 3)
    _pencere_yaz(db, zid, an=an.isoformat(), vade=an.isoformat(), durum="suruyor",
                 surec=_surec(an + timedelta(seconds=1)))
    satir = _satir(a, zid)
    assert satir["gonderim_suruyor"] is False
    assert satir["simdi_son"] == {"durum": "yarim", "zaman": an.strftime(P.ZAMAN_BICIMI)}


def test_simdi_son_kalp_taze_suruyor(r3):
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _kur(a, [uid])["id"]
    an = datetime.now()
    _pencere_yaz(db, zid, an=an.isoformat(), vade=an.isoformat(), durum="suruyor", surec=_surec(an))
    satir = _satir(a, zid)
    assert satir["gonderim_suruyor"] is True and satir["simdi_son"]["durum"] == "suruyor"
