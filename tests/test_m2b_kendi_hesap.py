"""Tur 4 M2-b denetim B1: yönetici kendine geçici şifre veremez; son aktif yönetici kilitlenemez.
Kimlik yüzeyi — kendine şifre sıfırlama bütün oturumları siler ve yeni şifre hiç görünmez (sistem kilidi)."""
import sqlite3

from app.routers.auth import son_aktif_yonetici


def _me(c):
    return c.get("/api/auth/me").json()


def _hash(db_path, uid):
    con = sqlite3.connect(db_path)
    try:
        return con.execute("SELECT password_hash, must_change_password FROM users WHERE id=?", (uid,)).fetchone()
    finally:
        con.close()


def test_kendine_gecici_sifre_400_ve_hicbir_sey_degismez(admin_client, db_path):
    uid = _me(admin_client)["id"]
    once = _hash(db_path, uid)
    r = admin_client.put(f"/api/auth/users/{uid}", json={"password": "Baska-Sifre-2026"})
    assert r.status_code == 400
    assert "Kendi hesabınıza geçici şifre veremezsiniz" in r.json()["detail"]
    assert _hash(db_path, uid) == once                       # şifre ve must_change aynı
    assert admin_client.get("/api/auth/me").status_code == 200  # oturum düşmedi


def test_kendine_must_change_isareti_de_400(admin_client):
    uid = _me(admin_client)["id"]
    r = admin_client.put(f"/api/auth/users/{uid}", json={"must_change_password": 1})
    assert r.status_code == 400


def test_baskasina_gecici_sifre_calisir(admin_client, db_path):
    assert admin_client.post("/api/auth/users", json={"username": "ayse", "password": "Gecici-123",
                                                       "role": "admin"}).status_code == 200
    uid = next(u["id"] for u in admin_client.get("/api/auth/users").json() if u["username"] == "ayse")
    r = admin_client.put(f"/api/auth/users/{uid}", json={"password": "Yeni-Gecici-99"})
    assert r.status_code == 200
    assert _hash(db_path, uid)[1] == 1


def test_son_aktif_yonetici_korunur(admin_client, db_path):
    uid = _me(admin_client)["id"]
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    try:
        assert son_aktif_yonetici(con, uid) is True
        con.execute("INSERT INTO users(username, password_hash, salt, role, is_active) VALUES('b','x','y','admin',1)")
        bid = con.execute("SELECT id FROM users WHERE username='b'").fetchone()[0]
        assert son_aktif_yonetici(con, uid) is False
        assert son_aktif_yonetici(con, bid) is False
        con.execute("UPDATE users SET is_active=0 WHERE id=?", (bid,))
        assert son_aktif_yonetici(con, uid) is True
        assert son_aktif_yonetici(con, bid) is False            # pasif hesap "son yönetici" sayılmaz
        con.execute("INSERT INTO users(username, password_hash, salt, role, is_active) VALUES('iz','x','y','viewer',1)")
        iz = con.execute("SELECT id FROM users WHERE username='iz'").fetchone()[0]
        assert son_aktif_yonetici(con, iz) is False
    finally:
        con.rollback()
        con.close()


def test_son_aktif_yonetici_uclari_bagli(admin_client, monkeypatch):
    """Sayım fonksiyonu True derse sıfırlama / pasifleştirme / rol düşürme / silme 400 — uç bağlantısının kanıtı.
    (Oturum sahibi aktif yönetici olduğu için gerçek hayatta koruma dolaylı; sayım yukarıda doğrudan ölçüldü.)"""
    import app.routers.auth as auth_router
    admin_client.post("/api/auth/users", json={"username": "tek", "password": "Gecici-123", "role": "admin"})
    tek = next(u["id"] for u in admin_client.get("/api/auth/users").json() if u["username"] == "tek")
    monkeypatch.setattr(auth_router, "son_aktif_yonetici", lambda conn, uid: uid == tek)
    for body in ({"password": "Yeni-Gecici-99"}, {"is_active": 0}, {"role": "viewer"}):
        r = admin_client.put(f"/api/auth/users/{tek}", json=body)
        assert r.status_code == 400 and "Son aktif yönetici" in r.json()["detail"], body
    assert admin_client.delete(f"/api/auth/users/{tek}").status_code == 400
    assert admin_client.put(f"/api/auth/users/{tek}", json={"is_active": 1}).status_code == 200  # etkinleştirme serbest


# ── Denetim 2 · Y1: son aktif yönetici kontrolü yazmayla AYNI işlemde (gerçek iki yöneticili yarış) ──

def _yonetici_oturumu(app, ad):
    from fastapi.testclient import TestClient
    c = TestClient(app)
    c.__enter__()
    assert c.post("/api/auth/login", json={"username": ad, "password": "Gecici-123"}).status_code == 200
    assert c.post("/api/auth/change-password",
                  json={"old_password": "Gecici-123", "new_password": f"{ad}-Sifre-2026!"}).status_code == 200
    return c


def _aktif_yonetici(db_path):
    con = sqlite3.connect(db_path)
    try:
        return con.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND is_active=1").fetchone()[0]
    finally:
        con.close()


import pytest  # noqa: E402


@pytest.mark.parametrize("govde", [{"is_active": 0}, {"role": "viewer"}, "sil"])
def test_iki_yonetici_ayni_anda_birbirini_dusuremez(admin_client, db_path, monkeypatch, govde):
    """İki aktif yönetici (a, b) aynı anda birbirini pasifleştirir / düşürür / siler. İki istek de ilk (hızlı)
    kontrolü BİRLİKTE geçecek şekilde bariyerle kesiştirilir; asıl kontrol yazmayla aynı işlemde olduğu için
    biri 400 almalı ve en az bir aktif yönetici kalmalı."""
    import threading
    import app.routers.auth as auth_router
    from app.main import app

    for ad in ("a", "b"):
        assert admin_client.post("/api/auth/users", json={"username": ad, "password": "Gecici-123",
                                                           "role": "admin"}).status_code == 200
    ids = {u["username"]: u["id"] for u in admin_client.get("/api/auth/users").json()}
    ca, cb = _yonetici_oturumu(app, "a"), _yonetici_oturumu(app, "b")
    try:
        # başlangıç yöneticisi devreden çıkar → aktif yönetici tam 2: a ve b
        assert ca.put(f"/api/auth/users/{ids['admin']}", json={"is_active": 0}).status_code == 200
        assert _aktif_yonetici(db_path) == 2

        gercek = auth_router.son_aktif_yonetici
        bariyer = threading.Barrier(2, timeout=5)
        bariyer2 = threading.Barrier(2, timeout=1.5)
        sayac: dict = {}
        kilit = threading.Lock()

        def kesistir(conn, uid):
            sonuc = gercek(conn, uid)
            with kilit:
                n = sayac[threading.get_ident()] = sayac.get(threading.get_ident(), 0) + 1
            if n == 1:                       # her isteğin İLK kontrolü: ikisi de burada buluşur
                try:
                    bariyer.wait()
                except threading.BrokenBarrierError:
                    pass
            elif n == 2:
                # İşlem İÇİ kontrol: doğru uygulamada (BEGIN IMMEDIATE) ikinci istek kilitte bekler → bariyer
                # kısa sürede kırılır ve sıra korunur. Kilit kontrolden sonra alınsaydı (ertelenmiş BEGIN / ayrı
                # bağlantı) iki istek burada da buluşur, ikisi de "son değil" görür.
                try:
                    bariyer2.wait()
                except threading.BrokenBarrierError:
                    pass
            return sonuc

        monkeypatch.setattr(auth_router, "son_aktif_yonetici", kesistir)
        sonuc = {}

        def istek(c, hedef, anahtar):
            if govde == "sil":
                sonuc[anahtar] = c.delete(f"/api/auth/users/{hedef}").status_code
            else:
                sonuc[anahtar] = c.put(f"/api/auth/users/{hedef}", json=govde).status_code

        t1 = threading.Thread(target=istek, args=(ca, ids["b"], "a"))
        t2 = threading.Thread(target=istek, args=(cb, ids["a"], "b"))
        t1.start(); t2.start(); t1.join(20); t2.join(20)
        assert sorted(sonuc.values()) == [200, 400], sonuc      # biri reddedilir (500/kilit hatası da KIRMIZI)
        assert _aktif_yonetici(db_path) >= 1
    finally:
        for c in (ca, cb):
            c.__exit__(None, None, None)


@pytest.mark.parametrize("deger", ["evet", None, [1], 2, 0.5])
def test_is_active_bozuk_girdi_400(admin_client, deger):
    admin_client.post("/api/auth/users", json={"username": "iz", "password": "Gecici-123", "role": "viewer"})
    uid = next(u["id"] for u in admin_client.get("/api/auth/users").json() if u["username"] == "iz")
    r = admin_client.put(f"/api/auth/users/{uid}", json={"is_active": deger})
    assert r.status_code == 400 and "is_active" in r.json()["detail"], (deger, r.status_code, r.text)
