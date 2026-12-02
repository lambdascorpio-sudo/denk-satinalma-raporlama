"""Tur 50-C (karar 2026-10-13) — rol/yetki profilinde üç rapor YAZMA izni: Paylaşabilir (`rapor.paylas`),
Zamanlayabilir (`rapor.zamanla`), Rapor kurabilir (`rapor.kur`). Yüzey: YETKİ → kırmızı-önce.

Kapsar: uç → izin eşlemesi AYRI beklenti listesinden (t32c kalıbı; koddan okunmaz) · izinsiz profilde yazma 403
(`ekran_kapali` + izin nedeni), okuma 200 · oluşturucunun serbest tanım çalıştırması (önizleme/Excel) rapor.kur ister,
kayıtlı raporu açmak istemez · varsayılan açık (İzleyici, yeni kullanıcı) · Yönetici her zaman açık · geriye uyum
(izin satırı olmayan eski profil = açık; satır 0 = kapalı) · /me ve ekran kataloğu. Veriler uydurma (detektör tohumu)."""
import json
import re
import sqlite3

import pytest

from app import yetki_profili as YP
from tests import test_firma_yetki_detektor as D
from tests.test_r3_paylasim_zamanlama import HAZIR, TANIM, _istemci, _kullanici, _profil

UC_IZNI = {
    # "YÖNTEM /yol" → onu açan rapor izinleri (VEYA). Liste web/src çağrılarından elle yazıldı; ESLEME değişince bilerek güncellenir.
    "POST /api/raporlar": {"rapor.kur"},                                   # Kaydet · Kopyasını kaydet · Raporlarım'a kaydet
    "PUT /api/raporlar/{rapor_id}": {"rapor.kur"},                         # Üzerine kaydet (düzenle)
    "PUT /api/raporlar/{rapor_id}/paylasim": {"rapor.paylas"},             # Paylaş penceresi
    "POST /api/raporlar/zamanlamalar": {"rapor.zamanla"},                  # Zamanla penceresi (+ simdi_gonder)
    "PUT /api/raporlar/zamanlamalar/{zamanlama_id}": {"rapor.zamanla"},    # Şimdi gönder · Durdur/Sürdür
    "GET /api/raporlar/zamanlamalar/onizle": {"rapor.zamanla"},            # Tur 78: Zamanla penceresi "Sonraki gönderim"
    "GET /api/raporlar/alicilar": {"rapor.paylas", "rapor.zamanla"},       # yalnız Paylaş/Zamanla pencereleri çağırır
    "GET /api/raporlar/alici-gorunumu": {"rapor.paylas", "rapor.zamanla"},  # Tur 60-B (DOGRULAMA-50 Ş2): aynı pencereler
}
IZINLER = ("rapor.paylas", "rapor.zamanla", "rapor.kur")
NEDEN = {"rapor.paylas": "Rolünüz paylaşmaya izin vermiyor", "rapor.zamanla": "Rolünüz zamanlamaya izin vermiyor",
         "rapor.kur": "Rolünüz rapor kurmaya izin vermiyor"}


def _kapali(r, izin=None):
    ok = r.status_code == 403 and r.json().get("ekran_kapali") is True
    return ok and (izin is None or izin in r.json().get("gereken_ekranlar", []))


@pytest.fixture
def kur(admin_client, db_path):
    """sahip (tüm izinler; raporların ve zamanlamanın sahibi) · izinsiz (üç izin kapalı) · her izin için tek izinli."""
    D._seed(db_path)
    a = admin_client
    tam = sorted(YP.IZLEYICI_EKRANLARI)
    hicbiri = sorted(set(YP.IZLEYICI_EKRANLARI) - set(IZINLER))
    pids = {"sahip": _profil(a, "Rapor tam", None, tam), "izinsiz": _profil(a, "Rapor izinsiz", None, hicbiri)}
    for iz in IZINLER:
        pids[iz] = _profil(a, f"Yalniz {iz}", None, hicbiri + [iz])
    out = {"admin": a, "db": db_path, "pids": pids, "ids": {}}
    for ad, pid in pids.items():
        k = "k_" + re.sub(r"\W", "_", ad)
        out["ids"][ad] = _kullanici(a, k, pid)
        out[ad] = _istemci(k, "Yeni-Sifre-2026")
    return out


def _istek(c, anahtar, kur, kendi=None):
    """Uç anahtarı → geçerli gövdeli istek. `kendi`: istemcinin KENDİ raporu/zamanlaması (sahiplik 404'ü kapıyı gizlemesin)."""
    yontem, yol = anahtar.split(" ", 1)
    rid, zid = (kendi or {}).get("rapor", 1), (kendi or {}).get("zaman", 1)
    yol = yol.replace("{rapor_id}", str(rid)).replace("{zamanlama_id}", str(zid))
    govde = {
        "POST /api/raporlar": {"name": "Yeni", "tanim": TANIM},
        "PUT /api/raporlar/{rapor_id}": {"name": "Yeni ad"},
        "PUT /api/raporlar/{rapor_id}/paylasim": {"hedefler": []},
        "POST /api/raporlar/zamanlamalar": {"hazir_id": HAZIR, "siklik": "gunluk", "saat": "08:00", "kayan_donem": "tum",
                                            "bicim": "xlsx", "alicilar": [{"tur": "kullanici", "id": (kendi or {}).get("uid", 1)}]},
        "PUT /api/raporlar/zamanlamalar/{zamanlama_id}": {"aktif": False},
    }.get(anahtar)
    if anahtar == "GET /api/raporlar/alici-gorunumu":                # Tur 60-B: zorunlu sorgu (hedef + kaynak)
        yol += f"?hedef_tur=kullanici&hedef_id={(kendi or {}).get('uid', 1)}&hazir_id={HAZIR}"
    if anahtar == "GET /api/raporlar/zamanlamalar/onizle":           # Tur 78: zorunlu sorgu
        yol += "?siklik=gunluk&saat=08:00&kayan_donem=dun"
    return c.request(yontem, yol, json=govde) if govde is not None else c.request(yontem, yol)


def _kendi(c, db, uid):
    """İzinleri DOĞRUDAN tabloya yazarak (uçlar kapalı olabilir) istemcinin kendi raporu + zamanlaması."""
    s = sqlite3.connect(db)
    sira = s.execute("SELECT COUNT(*) FROM saved_reports").fetchone()[0]
    rid = s.execute("INSERT INTO saved_reports(user_id, name, base, definition, shared) VALUES (?,?,?,?,0)",
                    (uid, f"Kendi {uid} {sira}", "firma", json.dumps({**TANIM, "suzgec": {}}))).lastrowid
    zid = s.execute("INSERT INTO rapor_zamanlama(hazir_id, siklik, saat, kayan_donem, kapsam, bicim, alicilar, veri_yoksa,"
                    " sahip, aktif, olusma) VALUES (?,?,?,?,?,?,?,?,?,1,?)",
                    (HAZIR, "gunluk", "08:00", "tum", "{}", "xlsx", "[]", "gonder", uid, "2026-01-01 00:00:00")).lastrowid
    s.commit()
    s.close()
    return {"rapor": rid, "zaman": zid, "uid": uid}


# ═══ 1. Eşleme = ayrı beklenti listesi ═══════════════════════════════════════════════════════════════════════════════

def test_eslemedeki_izinli_uclar_beklenti_listesiyle_ayni():
    izinli = {k: {x for g in v for x in g if x in IZINLER} for k, v in YP.ESLEME.items()
              if v not in (YP.ORTAK, YP.YONETICI) and any(x in IZINLER for g in v for x in g)}
    assert izinli == UC_IZNI
    for k in UC_IZNI:                                   # izin, Raporlar ekranına EK koşuldur (yerine geçmez)
        assert ("raporlar",) in YP.ESLEME[k], k


def test_uc_izin_matrisi(kur):
    hatalar = []
    for anahtar, gereken in UC_IZNI.items():
        for profil in ("izinsiz", *IZINLER, "sahip"):
            kendi = _kendi(kur[profil], kur["db"], kur["ids"][profil])
            r = _istek(kur[profil], anahtar, kur, kendi)
            acik = profil == "sahip" or profil in gereken
            if acik and _kapali(r):
                hatalar.append((anahtar, profil, "beklenen AÇIK, 403", r.text[:120]))
            elif not acik:
                if not _kapali(r):
                    hatalar.append((anahtar, profil, f"beklenen 403 ekran_kapali, gelen {r.status_code}", r.text[:120]))
                elif len(gereken) == 1 and r.json()["detail"] != NEDEN[next(iter(gereken))]:
                    hatalar.append((anahtar, profil, "neden yanlış", r.json()["detail"]))
            if acik and r.status_code >= 400:
                hatalar.append((anahtar, profil, f"açık uç hata verdi {r.status_code}", r.text[:120]))
    assert hatalar == []


# ═══ 2. Okuma açık kalır ═════════════════════════════════════════════════════════════════════════════════════════════

def test_izinsiz_profil_okur_yazamaz(kur):
    a, c = kur["admin"], kur["izinsiz"]
    r = a.post("/api/raporlar", json={"name": "Paylasilan", "tanim": TANIM})
    rid = r.json()["id"]
    assert a.put(f"/api/raporlar/{rid}/paylasim",
                 json={"hedefler": [{"tur": "kullanici", "id": kur["ids"]["izinsiz"]}]}).status_code == 200
    for yol in ("/api/raporlar", "/api/raporlar/katalog", f"/api/raporlar/hazir/{HAZIR}", "/api/raporlar/gelen",
                "/api/raporlar/gelen/sayi", "/api/raporlar/zamanlamalar", f"/api/raporlar/calistir?rapor_id={rid}"):
        r = c.get(yol)
        assert r.status_code == 200, (yol, r.text[:200])
    assert c.get("/api/raporlar/gelen").json()["okunmamis"] == 1          # paylaşım kutusuna düştü, okuyabilir
    kendi = _kendi(c, kur["db"], kur["ids"]["izinsiz"])
    assert c.delete(f"/api/raporlar/{kendi['rapor']}").status_code == 200       # kendi raporunu silmek izin istemez
    assert c.delete(f"/api/raporlar/zamanlamalar/{kendi['zaman']}").status_code == 200


def test_serbest_tanim_onizleme_ve_excel_rapor_kur_ister(kur):
    t = json.dumps(TANIM)
    for yol in (f"/api/raporlar/calistir?tanim={t}", f"/api/raporlar/excel?tanim={t}", "/api/raporlar/calistir"):
        r = kur["izinsiz"].get(yol)
        assert _kapali(r, "rapor.kur") and r.json()["detail"] == NEDEN["rapor.kur"], (yol, r.text[:200])
        assert kur["rapor.kur"].get(yol).status_code == 200, yol


def test_kayitli_rapor_acilir_degisen_tanim_uygulanmaz_ve_soylenir(kur):
    a, c = kur["admin"], kur["izinsiz"]
    rid = a.post("/api/raporlar", json={"name": "Acilir", "tanim": TANIM}).json()["id"]
    a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [{"tur": "kullanici", "id": kur["ids"]["izinsiz"]}]})
    kayit = next(x for x in c.get("/api/raporlar").json() if x["id"] == rid)
    ayni = c.get("/api/raporlar/calistir", params={"rapor_id": rid, "tanim": json.dumps(kayit["tanim"])})
    assert ayni.status_code == 200 and not any("kurmaya" in u for u in ayni.json()["uyarilar"]), ayni.text[:300]
    # arayüzün açtığı biçim: kayıtlı tanım + ekrandaki süzgeç (yıl) — süzgeç okumadır, uygulanır, uyarı yok
    yilli = {**kayit["tanim"], "suzgec": {**kayit["tanim"]["suzgec"], "yil": 2024}}
    r = c.get("/api/raporlar/calistir", params={"rapor_id": rid, "tanim": json.dumps(yilli)})
    assert r.status_code == 200 and not any("kurmaya" in u for u in r.json()["uyarilar"])
    degisik = {**kayit["tanim"], "olculer": ["harcama", "siparis_sayisi"]}
    r = c.get("/api/raporlar/calistir", params={"rapor_id": rid, "tanim": json.dumps(degisik)})
    assert r.status_code == 200
    assert any(u.startswith(NEDEN["rapor.kur"]) for u in r.json()["uyarilar"])     # sessiz değil
    assert r.json()["satirlar"] == ayni.json()["satirlar"]                         # kayıtlı tanım çalıştı
    # kurabilen aynı değişikliği çalıştırır (uyarısız)
    a.put(f"/api/raporlar/{rid}/paylasim", json={"hedefler": [{"tur": "kullanici", "id": kur["ids"]["rapor.kur"]}]})
    r2 = kur["rapor.kur"].get("/api/raporlar/calistir", params={"rapor_id": rid, "tanim": json.dumps(degisik)})
    assert r2.status_code == 200 and not any("kurmaya" in u for u in r2.json()["uyarilar"])


def test_hazir_kayit_kimligiyle_serbest_tanim_calismaz(kur):
    """Kayıtlı tanımı olmayan (hazır rapor kaydı) rapor kimliği serbest çalıştırmaya kapı olmaz."""
    c = kur["izinsiz"]
    s = sqlite3.connect(kur["db"])
    rid = s.execute("INSERT INTO saved_reports(user_id, name, base, definition, shared) VALUES (?,?,?,?,0)",
                    (kur["ids"]["izinsiz"], "Hazir kayit", "hazir", json.dumps({"hazir_id": HAZIR, "suzgec": {}}))).lastrowid
    s.commit()
    s.close()
    r = c.get("/api/raporlar/calistir", params={"rapor_id": rid, "tanim": json.dumps(TANIM)})
    assert _kapali(r, "rapor.kur"), r.text[:200]


def test_paylasimi_degistiren_rapor_guncellemesi_paylas_ister(kur):
    c = kur["rapor.kur"]
    rid = c.post("/api/raporlar", json={"name": "Benim", "tanim": TANIM}).json()["id"]
    s = sqlite3.connect(kur["db"])
    s.execute("INSERT INTO rapor_paylasim(rapor_id, hedef_tur, hedef_id) VALUES (?, 'profil', 0)", (rid,))
    s.execute("UPDATE saved_reports SET shared = 1 WHERE id = ?", (rid,))
    s.commit()
    s.close()
    r = c.put(f"/api/raporlar/{rid}", json={"shared": False})
    assert _kapali(r, "rapor.paylas") and r.json()["detail"] == NEDEN["rapor.paylas"]
    assert c.put(f"/api/raporlar/{rid}", json={"name": "Benim 2"}).status_code == 200


# ═══ 3. Varsayılan açık · Yönetici · geriye uyum ═════════════════════════════════════════════════════════════════════

def test_varsayilan_acik_izleyici_ve_yeni_kullanici(kur):
    a = kur["admin"]
    r = a.post("/api/auth/users", json={"username": "yeni_k", "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200
    izl = next(p for p in a.get("/api/auth/profiller").json()["profiller"] if p["yerlesik"] == "izleyici")
    assert set(IZINLER) <= set(izl["ozel_anahtarlar"])
    uid = next(u["id"] for u in a.get("/api/auth/users").json() if u["username"] == "yeni_k")
    s = sqlite3.connect(kur["db"])
    pid = s.execute("SELECT profile_id FROM users WHERE id=?", (uid,)).fetchone()[0]
    s.close()
    assert set(IZINLER) <= set(a.get(f"/api/auth/profiller/{pid}").json()["ozel_anahtarlar"])


def test_yonetici_her_zaman_acik(kur):
    me = kur["admin"].get("/api/auth/me").json()
    assert set(IZINLER) <= set(me["ozel_anahtarlar"])
    s = sqlite3.connect(kur["db"])                     # satır 0 yazılsa bile Yönetici profili tüm anahtarlardır
    s.execute("UPDATE access_profile_screens SET enabled=0 WHERE screen_key LIKE 'rapor.%' AND profile_id ="
              " (SELECT id FROM access_profiles WHERE builtin='yonetici')")
    s.commit()
    s.close()
    assert set(IZINLER) <= set(kur["admin"].get("/api/auth/me").json()["ozel_anahtarlar"])
    assert kur["admin"].post("/api/raporlar", json={"name": "Yon", "tanim": TANIM}).status_code == 200


def test_geriye_uyum_satiri_olmayan_eski_profil_acik_satir_sifir_kapali(kur):
    pid, c = kur["pids"]["izinsiz"], kur["izinsiz"]
    assert not set(IZINLER) & set(c.get("/api/auth/me").json()["ozel_anahtarlar"])      # satır 0 → kapalı
    s = sqlite3.connect(kur["db"])
    s.execute("DELETE FROM access_profile_screens WHERE profile_id=? AND screen_key LIKE 'rapor.%'", (pid,))
    s.commit()
    s.close()
    assert set(IZINLER) <= set(c.get("/api/auth/me").json()["ozel_anahtarlar"])           # satır yok → açık
    assert c.post("/api/raporlar", json={"name": "Eski", "tanim": TANIM}).status_code == 200
    # profil yeni sürümle bir kez kaydedilince satırlar yazılır, değer gövdeden gelir (kapalı gönderilen kapalı)
    p = kur["admin"].get(f"/api/auth/profiller/{pid}").json()
    govde = {"ad": p["ad"], "aciklama": p.get("aciklama"), "tum_firmalar": True, "firmalar": [], "kurallar": [],
             "ekranlar": sorted(set(p["ekranlar"]) | (set(p["ozel_anahtarlar"]) - {"rapor.kur"}))}
    assert kur["admin"].put(f"/api/auth/profiller/{pid}", json=govde).status_code == 200
    ozel = set(c.get("/api/auth/me").json()["ozel_anahtarlar"])
    assert {"rapor.paylas", "rapor.zamanla"} <= ozel and "rapor.kur" not in ozel


def test_katalog_ve_me(kur):
    kat = {o["anahtar"]: o for o in kur["admin"].get("/api/auth/ekranlar").json()["ozel_anahtarlar"]}
    for iz in IZINLER:
        assert kat[iz]["grup"] == "Diğer" and kat[iz]["bagli_ekran"] is None
        assert kat[iz]["aciklama"] and kat[iz]["varsayilan_acik"] is True
    assert kat["export.excel"]["varsayilan_acik"] is False
    assert {o["ad"] for k, o in kat.items() if k in IZINLER} == {"Paylaşabilir", "Zamanlayabilir", "Rapor kurabilir"}
    me = kur["rapor.paylas"].get("/api/auth/me").json()
    assert [k for k in me["ozel_anahtarlar"] if k in IZINLER] == ["rapor.paylas"]


# ═══ Tur 50 DOGRULAMA Ş1: izni kalkan kurucunun zamanlaması durur ═════════════════════════════════════════════════════

def test_zamanla_izni_kalkan_kurucunun_zamanlamasi_calismaz(kur):
    from datetime import datetime
    from app.database import get_db
    from app.services import rapor_paylasim as P
    uid = kur["ids"]["sahip"]
    zid = _kendi(kur["sahip"], kur["db"], uid)["zaman"]

    def kos():
        conn = get_db()
        try:
            z = conn.execute("SELECT * FROM rapor_zamanlama WHERE id = ?", (zid,)).fetchone()
            return P.calistir_zamanlama(conn, z, datetime(2026, 3, 2, 8, 0))
        finally:
            conn.close()

    assert "atlandi" not in kos()                              # izin açık → çalışır
    s = sqlite3.connect(kur["db"])
    s.execute("INSERT OR REPLACE INTO access_profile_screens(profile_id, screen_key, enabled) VALUES (?, 'rapor.zamanla', 0)",
              (kur["pids"]["sahip"],))
    s.commit()
    s.close()
    sonuc = kos()
    assert sonuc["atlandi"] == "kurucunun zamanlama izni kapalı — zamanlama çalışmadı" and sonuc["gonderilen"] == 0
