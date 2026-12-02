"""DETEKTÖR (AĞIR kademe): izleyici rolü hiçbir yazma/yönetim ucuna giremez.
Uç listesi SABİT DEĞİL — uygulamanın kendi rotalarından okunur; yeni eklenen uç otomatik denetlenir.
Neden: sabit listeli yetki testi Tur 2'de /api/categories/suggest açığını kaçırdı (2026-09-25)."""
import re

import pytest

# Kişinin kendi hesabıyla ilgili işlemler (herkese açık olması doğru)
KENDI_ISLEMI = {("POST", "/api/auth/login"), ("POST", "/api/auth/logout"),
                ("POST", "/api/auth/change-password"),
                # Kayıtlı görünüm (Tur 5 D): izleyici KENDİ görünümünü kaydeder/değiştirir/siler; başkasınınkine
                # dokunamaz (sahiplik: tests/test_suzgec.py::test_gorunum_sahiplik_ve_paylasim). Veri yazmaz.
                ("POST", "/api/views"), ("PUT", "/api/views/{view_id}"), ("DELETE", "/api/views/{view_id}"),
                # Kayıtlı rapor (Tur 5 D3b, saved_views deseni): izleyici KENDİ raporunu kaydeder/değiştirir/siler;
                # başkasınınkine dokunamaz (tests/test_rapor_motoru.py::test_paylasilan_rapor_alicinin_yetkisiyle). Veri yazmaz.
                ("POST", "/api/raporlar"), ("PUT", "/api/raporlar/{rapor_id}"), ("DELETE", "/api/raporlar/{rapor_id}"),
                # Kayıtlı liste (Tur 14B, KİŞİSEL): izleyici KENDİ listesini kaydeder/siler; başkasınınki 404, yalnız
                # görebildiği kimlik yazılır (tests/test_t14b_karsilastir_secim.py::test_kayitli_liste_yasam_dongusu). Veri yazmaz.
                ("POST", "/api/listeler/"), ("DELETE", "/api/listeler/{liste_id}"),
                # Tur 18E4: KENDİ listesini yeniden adlandırır / listeden kayıt çıkarır (kaydın kendisine dokunmaz);
                # başkasınınki 404 (tests/test_crud_18e4.py, test_firma_yetki_detektor.py::…yazma_404…). Veri yazmaz.
                ("PUT", "/api/listeler/{liste_id}"), ("POST", "/api/listeler/{liste_id}/cikar"),
                # Raporlar 3/3 (KİŞİSEL): KENDİ raporunun paylaşımı (yalnız sahibi), KENDİ zamanlaması (sahibi ya da
                # Yönetici; başkasınınki 404), KENDİ gelen kutusu (başkasınınki 404). Veri yazmaz; alıcı kendi yetkisiyle
                # alır (tests/test_r3_paylasim_zamanlama.py).
                ("PUT", "/api/raporlar/{rapor_id}/paylasim"), ("POST", "/api/raporlar/zamanlamalar"),
                ("PUT", "/api/raporlar/zamanlamalar/{zamanlama_id}"), ("DELETE", "/api/raporlar/zamanlamalar/{zamanlama_id}"),
                ("POST", "/api/raporlar/gelen/{gelen_id}/okundu"),
                # Tur 63-F/F2 (Mesaj 41): rapordan satır çıkarma = KENDİ raporunun tanımını değiştirmek (PUT /api/raporlar/
                # {rapor_id} ile aynı model). İstisna GEREKLİ (F2'de yeniden sınandı): bu detektörün kullanıcısı profilsiz
                # açılan 'viewer' — auth İzleyici'nin açık anahtarlarından ÖZEL profil kopyalar (rapor.kur açık) ve
                # satınalmacılar da 'viewer' rolündedir (users.role yalnız admin|viewer). Yerleşik İzleyici profili 6 uçta
                # gövde doğrulamasından ÖNCE 403 alır; rapor.kur kapalı 403; başkasının raporu 403; kalıcı kural yalnız
                # yönetici (tests/test_t63f_haric_tutma.py::test_yerlesik_izleyici_…, ::test_yetki_izleyici_satinalmaci_…).
                # F3 Ş4: istisna KÖR değil — bu dosyada test_izleyici_profili_istisnadaki_haric_uclarinda_403 sınar.
                ("POST", "/api/raporlar/{rapor_id}/haric/onizleme"), ("POST", "/api/raporlar/{rapor_id}/haric"),
                ("POST", "/api/raporlar/{rapor_id}/haric/{haric_id}/geri-al"), ("PUT", "/api/raporlar/{rapor_id}/haric/not"),
                ("POST", "/api/raporlar/hazir/{hazir_id}/haric/onizleme"), ("POST", "/api/raporlar/hazir/{hazir_id}/haric")}


def _ornek_yol(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "1", path)


def _izleyici(client):
    client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    client.post("/api/auth/change-password",
                json={"old_password": "admin123", "new_password": "Detektor-Admin-26"})
    client.post("/api/auth/users", json={"username": "izle", "password": "Gecici-1234", "role": "viewer"})
    client.post("/api/auth/logout")
    client.post("/api/auth/login", json={"username": "izle", "password": "Gecici-1234"})
    r = client.post("/api/auth/change-password",
                    json={"old_password": "Gecici-1234", "new_password": "Izleyici-Sifre-26"})
    assert r.status_code == 200
    return client


def _yazma_uclari():
    from app.main import app
    out = []
    for r in app.routes:
        p = getattr(r, "path", "")
        if not p.startswith("/api/"):
            continue
        for m in sorted(getattr(r, "methods", set()) - {"GET", "HEAD", "OPTIONS"}):
            if (m, p) not in KENDI_ISLEMI:
                out.append((m, p))
    return out


def test_detektor_uc_listesi_bos_degil():
    assert len(_yazma_uclari()) >= 10


def test_izleyici_hicbir_yazma_ucuna_giremez(client):
    c = _izleyici(client)
    acik = []
    for m, p in _yazma_uclari():
        st = c.request(m, _ornek_yol(p), json={}).status_code
        if st not in (403, 405):
            acik.append(f"{m} {p} -> {st}")
    assert acik == [], "izleyiciye açık yazma/yönetim ucu: " + "; ".join(acik)


# F3 (DOGRULAMA-63F Ş4): KENDI_ISLEMI'ndeki rapordan satır çıkarma uçları genel ağdan KÖR kalmaz — İZLEYİCİ PROFİLİ
# (yerleşik 'izleyici') bu uçların HER BİRİNDE gövde doğrulamasından önce 403 almalı. Liste istisnadan TÜRETİLİR:
# istisnaya yeni bir `/haric` ucu eklenirse kendiliğinden burada sınanır.
def _istisnadaki_haric_uclari():
    return sorted((m, p) for m, p in KENDI_ISLEMI if "/haric" in p)


def test_istisnadaki_haric_uclari_uygulamada_var():
    from app.main import app
    var = {(m, r.path) for r in app.routes for m in (getattr(r, "methods", None) or ())}
    uclar = _istisnadaki_haric_uclari()
    assert len(uclar) == 6 and set(uclar) <= var, "istisna listesi uygulamadaki uçlarla uyuşmuyor"


def test_izleyici_profili_istisnadaki_haric_uclarinda_403(client, db_path):
    import sqlite3

    from fastapi.testclient import TestClient

    from app.main import app
    client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    client.post("/api/auth/change-password", json={"old_password": "admin123", "new_password": "Detektor-Admin-26"})
    c = sqlite3.connect(db_path)
    izl = c.execute("SELECT id FROM access_profiles WHERE builtin = 'izleyici'").fetchone()[0]
    c.close()
    r = client.post("/api/auth/users", json={"username": "izprof", "password": "Gecici-1234", "role": "viewer",
                                             "profile_id": izl})
    assert r.status_code == 200, r.text
    i = TestClient(app)
    assert i.post("/api/auth/login", json={"username": "izprof", "password": "Gecici-1234"}).status_code == 200
    assert i.post("/api/auth/change-password", json={"old_password": "Gecici-1234",
                                                     "new_password": "Izleyici-Prof-26"}).status_code == 200
    acik = []
    for m, p in _istisnadaki_haric_uclari():
        st = i.request(m, _ornek_yol(p), json={}).status_code
        if st != 403:
            acik.append(f"{m} {p} -> {st}")
    assert acik == [], "izleyici profiline açık satır çıkarma ucu: " + "; ".join(acik)
