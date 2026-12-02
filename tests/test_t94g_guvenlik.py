"""Tur 94-G G-A: yayın öncesi kimlik/oturum düzeltmeleri. A1 CSRF köken katmanı · A2 olmayan kullanıcıda da PBKDF2 ·
A3 şifre değiştirmede eski şifre denemesi giriş kilidine bağlı · A4 yerel istek kullanıcı adı kilidine takılmaz ·
A5 yaygın şifre listesi. Tüm adlar/şifreler UYDURMADIR (kırmızı çizgi 2)."""
import pytest

YENI = "Test-Sifre-2026"
KOTU = "http://kotu.example"


def _giris(c, ad="admin", sifre="admin123", **kw):
    return c.post("/api/auth/login", json={"username": ad, "password": sifre}, **kw)


# ── A1: CSRF ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("basliklar", [
    {"origin": KOTU},
    {"origin": "null"},
    {"origin": "http://testserver:8080"},
    {"origin": "http://alt.testserver"},
    {"sec-fetch-site": "cross-site"},
    {"sec-fetch-site": "same-site"},
])
def test_baska_kokenden_yazma_403(client, basliklar):
    r = _giris(client, headers=basliklar)
    assert r.status_code == 403, r.text
    assert "başka bir siteden" in r.json()["detail"]
    assert "set-cookie" not in r.headers
    assert r.headers.get("x-frame-options") == "DENY"           # 403 de güvenlik başlıklarını alır


@pytest.mark.parametrize("yol,yontem", [("/api/auth/ornek-veri", "POST"), ("/api/import/apply", "POST"),
                                        ("/api/auth/users/1", "PUT"), ("/api/auth/users/1", "DELETE"),
                                        ("/api/auth/users/1", "PATCH")])
def test_saldiri_senaryosu_oturumlu_yonetici_403(admin_client, yol, yontem):
    r = admin_client.request(yontem, yol, headers={"origin": "http://127.0.0.1:5500"})
    assert r.status_code == 403, r.text


@pytest.mark.parametrize("basliklar", [
    {"origin": "http://testserver"},
    {"origin": "http://TestServer:80"},
    {"sec-fetch-site": "same-origin"},
    {"sec-fetch-site": "none"},
    {},
])
def test_ayni_koken_ve_basliksiz_gecer(client, basliklar):
    assert _giris(client, headers=basliklar).status_code == 200


def test_get_etkilenmez(client):
    r = client.get("/api/auth/me", params={"yokla": 1}, headers={"origin": KOTU, "sec-fetch-site": "cross-site"})
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("origin,host,beklenen", [
    ("https://denk.ornek.com", "denk.ornek.com", True),             # TLS vekil arkası: Origin https, Host kapısız
    ("http://192.168.1.20:9000", "192.168.1.20:9000", True),        # ofis ağında IP ile açılan /app
    ("http://[::1]:9000", "[::1]:9000", True),
    ("http://192.168.1.20:9000", "192.168.1.21:9000", False),
    ("http://denk.ornek.com", "denk.ornek.com:9000", False),
    ("ftp://denk.ornek.com", "denk.ornek.com", False),
    ("http://denk.ornek.com:abc", "denk.ornek.com", False),
    ("http://denk.ornek.com", "", False),
])
def test_koken_karsilastirma(origin, host, beklenen):
    from app.main import _koken_ayni
    assert _koken_ayni(origin, host) is beklenen


# ── A2: olmayan kullanıcıda da PBKDF2 ────────────────────────────────────────

def test_olmayan_kullanicida_da_sifre_ozeti_hesaplanir(client, monkeypatch):
    from app.routers import auth as rauth
    sayac = []
    gercek = rauth.verify_password
    monkeypatch.setattr(rauth, "verify_password", lambda *a: sayac.append(1) or gercek(*a))
    assert _giris(client, ad="yok-boyle-biri", sifre="Uyd-Sifre-2026").status_code == 401
    assert len(sayac) == 1
    assert _giris(client, ad="admin", sifre="Uyd-Yanlis-2026").status_code == 401
    assert len(sayac) == 2


# ── A3: şifre değiştirme eski şifre denemesi kilide bağlı ────────────────────

def test_sifre_degistirme_eski_sifre_denemesi_kilitlenir(admin_client):
    from app import auth
    kodlar = [admin_client.post("/api/auth/change-password",
                                json={"old_password": f"Uyd-Yanlis-{i}", "new_password": "Uyd-Yeni-2026"}).status_code
              for i in range(auth.GIRIS_HAK)]
    assert kodlar == [401] * (auth.GIRIS_HAK - 1) + [429]
    r = admin_client.post("/api/auth/change-password", json={"old_password": YENI, "new_password": "Uyd-Yeni-2026"})
    assert r.status_code == 429                                     # kilitliyken doğru eski şifre de reddedilir
    assert _giris(admin_client, sifre=YENI).status_code == 429       # giriş ile aynı sayaç


def test_sifre_degistirme_basarisi_sayaci_sifirlar(admin_client):
    for i in range(3):
        assert admin_client.post("/api/auth/change-password", json={
            "old_password": f"Uyd-Yanlis-{i}", "new_password": "Uyd-Yeni-2026"}).status_code == 401
    assert admin_client.post("/api/auth/change-password",
                             json={"old_password": YENI, "new_password": "Uyd-Yeni-2026"}).status_code == 200
    for i in range(3):
        assert admin_client.post("/api/auth/change-password", json={
            "old_password": f"Uyd-Yanlis-{i}", "new_password": "Uyd-Baska-2026"}).status_code == 401


# ── A4: yerel istek kullanıcı adı kilidine takılmaz ──────────────────────────

@pytest.fixture
def yerel_c(db_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app import auth, config
    from app.main import app
    monkeypatch.setattr(config, "_ipv4_adresleri", lambda: ["10.0.0.5"])
    ip = {"v": "127.0.0.1"}
    monkeypatch.setattr(auth, "istemci_ip", lambda request: ip["v"] if request is not None else None)
    with TestClient(app, base_url="http://127.0.0.1:9000") as istemci:
        istemci.ip = ip
        yield istemci


def _agdan_kilitle(ad="admin"):
    from app import auth
    for i in range(auth.KULLANICI_HAK):
        ip = f"203.0.113.{i + 1}"
        assert auth.giris_hakki_ayir(ad, ip)[0] == 0
        auth.giris_hatasi_kaydet(ad, ip)
    assert auth.giris_kilitli_mi(ad, "203.0.113.250") > 0


def test_agdan_kilitlenen_yonetici_kendi_bilgisayarindan_girer(yerel_c):
    _agdan_kilitle()
    yerel_c.ip["v"] = "192.168.1.50"                                 # ağdaki başka bilgisayar: kilitli
    r = _giris(yerel_c)
    assert r.status_code == 429 and "kullanıcı adı" in r.json()["detail"]
    yerel_c.ip["v"] = "127.0.0.1"                                    # programın kurulu olduğu bilgisayar
    assert _giris(yerel_c).status_code == 200


def test_yerelde_ip_kilidi_gecerli_ve_ad_kilidini_beslemez(yerel_c):
    from app import auth
    kodlar = [_giris(yerel_c, sifre=f"Uyd-Yanlis-{i}").status_code for i in range(auth.GIRIS_HAK)]
    assert kodlar == [401] * (auth.GIRIS_HAK - 1) + [429]
    assert _giris(yerel_c).status_code == 429                          # yerelde de 5 hata kilidi var
    assert auth.giris_kilitli_mi("admin", "198.51.100.7") == 0        # ağdaki kullanıcı adı kilidi beslenmedi


def test_yabanci_host_yerel_sayilmaz(yerel_c):
    _agdan_kilitle()
    assert _giris(yerel_c, headers={"host": "kotu.example:9000"}).status_code == 429   # DNS rebinding yerel değil


# ── A5: yaygın şifre listesi ─────────────────────────────────────────────────

@pytest.mark.parametrize("sifre", ["12345678", "Password", "QWERTY123", "sifre123", "Şifre123", "11111111"])
def test_yaygin_sifre_reddedilir(admin_client, sifre):
    r = admin_client.post("/api/auth/users", json={"username": "yaygin", "password": sifre})
    assert r.status_code == 400 and "yaygın" in r.json()["detail"], r.text
    r = admin_client.post("/api/auth/change-password", json={"old_password": YENI, "new_password": sifre})
    assert r.status_code == 400 and "yaygın" in r.json()["detail"], r.text


def test_yaygin_olmayan_8_karakter_kabul(admin_client):
    assert admin_client.post("/api/auth/users", json={"username": "ozgun", "password": "Kisa2026"}).status_code == 200
