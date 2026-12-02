"""Tur 62-A5 (RAPOR-62A4 kapsam dışı #2): "Kurana bilgi" kaydı aynı vade için TEK.

Kurana bilgi (Gelen'de "N alıcı için üretilemedi …") eskiden koşulsuz yazılıyordu: aynı vade ikinci kez koşunca ("hata"
devralması, eşzamanlı iki koşu) kurana ikinci bilgi düşüyordu. Artık alıcı teslimiyle aynı koşullu yazım deseni
(`_kutuya_yaz(..., yoksa=...)` → tek INSERT … WHERE NOT EXISTS).
"""
from datetime import datetime

from app.database import get_db
from app.services import rapor_paylasim as P
from tests.test_t60b_gozuyle_bak import r3  # noqa: F401  (fikstür)
from tests.test_t62a_borc import _ayni_anda, _db, _zamanlama, saat  # noqa: F401  (saat fikstür)
from app.routers import raporlar as RR
import json


def _bilgiler(db, zid):
    return _db(db, "SELECT kullanici_id, json_extract(ozet_json,'$.bilgi.vade') FROM gelen_raporlar "
                   "WHERE zamanlama_id=? AND json_extract(ozet_json,'$.tur')='bilgi' ORDER BY id", (zid,))


def _hesap_bozuk(monkeypatch):
    def bozuk(*_a, **_k):
        raise RuntimeError("kasten: alıcı için üretim hatası")
    monkeypatch.setattr(P, "hesapla", bozuk)


def _kos(zid, vade):
    conn = get_db()
    try:
        z = conn.execute("SELECT * FROM rapor_zamanlama WHERE id=?", (zid,)).fetchone()
        return P.calistir_zamanlama(conn, z, vade)
    finally:
        conn.close()


def test_ayni_vade_ikinci_kosu_kurana_ikinci_bilgi_yazmaz(r3, monkeypatch):
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _zamanlama(a, uid)
    _hesap_bozuk(monkeypatch)
    vade = datetime(2026, 10, 17, 9, 30)
    assert _kos(zid, vade)["hata"] == 1
    assert _kos(zid, vade)["hata"] == 1                  # alıcı yine üretilemedi (sayılır) ama bilgi ikinci kez yok
    b = _bilgiler(db, zid)
    assert len(b) == 1 and b[0][1] == "2026-10-17 09:30"


def test_farkli_vade_kendi_bilgisini_yazar(r3, monkeypatch):
    """Aşırı bastırma yok: başka vadenin bilgisi ayrı kayıttır."""
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _zamanlama(a, uid)
    _hesap_bozuk(monkeypatch)
    _kos(zid, datetime(2026, 10, 17, 9, 30))
    _kos(zid, datetime(2026, 10, 17, 9, 41))
    assert [v for _u, v in _bilgiler(db, zid)] == ["2026-10-17 09:30", "2026-10-17 09:41"]


def test_eszamanli_iki_kosu_tek_bilgi(r3, monkeypatch):
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _zamanlama(a, uid)
    _hesap_bozuk(monkeypatch)
    vade = datetime(2026, 10, 17, 9, 30)
    sonuclar = _ayni_anda(2, lambda: _kos(zid, vade))
    assert [s["hata"] for s in sonuclar] == [1, 1]
    assert len(_bilgiler(db, zid)) == 1


def test_hata_devralmasi_kurana_ikinci_bilgi_yazmaz(r3, saat, monkeypatch):
    """Önceki koşu bilgiyi yazdı ama pencere kaydı "hata"da kaldı (süreç sonuç yazamadan düştü): sonraki "Şimdi gönder"
    basışı AYNI vadeyi devralır, alıcıyı yeniden dener — kurana ikinci bilgi düşmez."""
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _zamanlama(a, uid)
    _hesap_bozuk(monkeypatch)
    _kos(zid, datetime(2026, 10, 17, 9, 30))                                      # düşen sürecin koşusu
    _db(db, "INSERT INTO audit_log(action, target, detail, ok) VALUES (?,?,?,0)",
        (RR.SIMDI_EYLEMI, str(zid), json.dumps({"zamanlama_id": zid, "an": "2026-10-17T09:30:30",
                                                 "vade": "2026-10-17T09:30:00", "durum": "hata"})))
    r = a.put(f"/api/raporlar/zamanlamalar/{zid}", json={"simdi_gonder": True})
    assert r.status_code == 200, r.text
    s = r.json()["simdi"]
    assert s["vade"] == "2026-10-17 09:30" and s["hata"] == 1                     # devralındı, alıcı yeniden denendi
    assert len(_bilgiler(db, zid)) == 1


# ─── Tur 62-A9 (DOGRULAMA-62A2 Ş-c): ilk bilgi "üretilemedi" dedi, sonraki koşu teslim etti → AYNI kayıt güncellenir ──

def _bilgi_kaydi(db, zid):
    return [(r[0], json.loads(r[1]), r[2]) for r in _db(
        db, "SELECT id, ozet_json, okundu FROM gelen_raporlar WHERE zamanlama_id=? AND "
            "json_extract(ozet_json,'$.tur')='bilgi' ORDER BY id", (zid,))]


def test_a9_sonradan_teslimde_bilgi_ayni_kayitta_guncellenir(r3, monkeypatch):
    a, uid, db = r3["admin"], r3["ids"]["ayse"], r3["db"]
    zid = _zamanlama(a, uid)
    vade = datetime(2026, 10, 17, 9, 30)
    gercek = P.hesapla
    _hesap_bozuk(monkeypatch)
    assert _kos(zid, vade)["hata"] == 1
    (gid, ilk, _o), = _bilgi_kaydi(db, zid)
    assert "üretilemedi" in ilk["cevap"] and ilk["bilgi"]["hata"] == 1
    monkeypatch.setattr(P, "hesapla", gercek)
    assert _kos(zid, vade)["gonderilen"] == 1                    # devralma / yeniden koşu alıcıya teslim etti
    b = _bilgi_kaydi(db, zid)
    assert len(b) == 1 and b[0][0] == gid, b                     # tek kayıt kuralı: yeni kayıt yok, aynı kimlik
    assert b[0][1]["cevap"] == P.BILGI_GIDERILDI and b[0][1]["bilgi"]["hata"] == 0
    assert "basarisiz" not in b[0][1]["bilgi"]


def test_a9_bilgi_guncellenince_okunma_durumu_degismez_ve_kalan_sorun_yazilir(r3, monkeypatch):
    """İki alıcı: ilk koşuda ikisi de üretilemedi; ikinci koşuda biri teslim aldı → bilgi yalnız kalanı söyler."""
    a, ids, db = r3["admin"], r3["ids"], r3["db"]
    zid = _zamanlama(a, ids["ayse"])
    _db(db, "UPDATE rapor_zamanlama SET alicilar=? WHERE id=?",
        (json.dumps([{"tur": "kullanici", "id": ids["ayse"]}, {"tur": "kullanici", "id": ids["mert"]}]), zid))
    vade = datetime(2026, 10, 17, 9, 30)
    gercek = P.hesapla
    _hesap_bozuk(monkeypatch)
    assert _kos(zid, vade)["hata"] == 2
    (gid, ilk, _o), = _bilgi_kaydi(db, zid)
    assert ilk["cevap"].startswith("2 alıcı için üretilemedi")
    _db(db, "UPDATE gelen_raporlar SET okundu=1 WHERE id=?", (gid,))

    def yalniz_ayse(kaynak, e, user, *x, **k):
        if user["id"] != ids["ayse"]:
            raise RuntimeError("kasten: mert yine üretilemedi")
        return gercek(kaynak, e, user, *x, **k)
    monkeypatch.setattr(P, "hesapla", yalniz_ayse)
    s = _kos(zid, vade)
    assert (s["gonderilen"], s["hata"]) == (1, 1), s
    b = _bilgi_kaydi(db, zid)
    assert len(b) == 1 and b[0][0] == gid and b[0][2] == 1, b
    assert b[0][1]["cevap"].startswith("1 alıcı için üretilemedi") and b[0][1]["bilgi"]["hata"] == 1
