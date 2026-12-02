"""Yayın profilleri (yerel / ozel-ag / internet) + güvenlik başlıkları + giriş kilidi + denetim kaydı.

KADEME: AĞIR — kimlik/oturum ve şema yüzeyi. Profil, testte conftest.yayin_yalitimi sayesinde her
test için geçici bir denk.ini yolunda ve ortam değişkenleri temizlenmiş hâlde başlar.
"""
import json
import os
import re
import sqlite3

import pytest
from fastapi.testclient import TestClient

import app.config as config
import app.main as main_mod
from app import auth
from tests.test_yedek import _post_apply, _rows
from tests.test_ice_aktarma import ORDERS_HEADERS, _xlsx_bytes

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
YENI_SIFRE = "Test-Sifre-2026"


def _ini(**yayin):
    with open(config.INI_PATH, "w", encoding="utf-8") as f:
        f.write("[yayin]\n" + "".join(f"{k} = {v}\n" for k, v in yayin.items()))


def _audit(db_path, action=None):
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    try:
        if action:
            return [dict(r) for r in c.execute(
                "SELECT * FROM audit_log WHERE action=? ORDER BY id", (action,))]
        return [dict(r) for r in c.execute("SELECT * FROM audit_log ORDER BY id")]
    finally:
        c.close()


# ── 1. Profil çözümleme sırası ───────────────────────────────────────────────

def test_profil_varsayilan_yerel():
    a = config.yukle()
    assert (a.profil, a.kaynak) == ("yerel", "varsayilan")


def test_profil_ini_varsayilani_ezer():
    _ini(profil="ozel-ag")
    a = config.yukle()
    assert (a.profil, a.kaynak) == ("ozel-ag", "denk.ini")


def test_profil_ortam_degiskeni_ini_yi_ezer(monkeypatch):
    _ini(profil="ozel-ag")
    monkeypatch.setenv("DENK_PROFIL", "internet")
    a = config.yukle()
    assert (a.profil, a.kaynak) == ("internet", "ortam")


@pytest.mark.parametrize("kaynak", ["ortam", "ini"])
def test_gecersiz_profil_sessizce_yerele_dusmez(monkeypatch, kaynak):
    if kaynak == "ortam":
        monkeypatch.setenv("DENK_PROFIL", "herkese-acik")
    else:
        _ini(profil="herkese-acik")
    with pytest.raises(config.YayinHatasi, match="Geçersiz yayın profili"):
        config.yukle()


def test_dinleme_adresi_profile_gore():
    assert config.Yayin("yerel", "x").dinle == "127.0.0.1"
    assert config.Yayin("ozel-ag", "x").dinle == "0.0.0.0"
    # internet: ters vekil aynı makinede → varsayılan yalnız 127.0.0.1, uyarı yok
    net = config.Yayin("internet", "x")
    assert net.dinle == "127.0.0.1" and net.bagla_uyarisi == ""
    # yerel'de bagla yok sayılır
    assert config.Yayin("yerel", "x", bagla="0.0.0.0").dinle == "127.0.0.1"


def test_internet_bagla_ini_den_acikca_degisir_ve_uyarir(capsys):
    _ini(**(TAM_INTERNET | dict(bagla="0.0.0.0")))
    a = config.yukle()
    assert a.dinle == "0.0.0.0" and "UYARI" in a.bagla_uyarisi
    config.reload()
    config.konsol_ozeti()
    assert "UYARI: internet profili 0.0.0.0" in capsys.readouterr().out


def test_bagla_gecersizse_hata():
    _ini(profil="internet", bagla="her-yer")
    with pytest.raises(config.YayinHatasi, match="bagla"):
        config.yukle()


def test_start_bat_adresi_profilden_alir():
    # Tur 94-B: start.bat sunucu giriş noktasını çağırır; adres/kapı/vekil kararı app/sunucu.py'de profilden
    bat = open(os.path.join(ROOT, "start.bat"), encoding="utf-8", errors="replace").read()
    assert "c.yukle()" in bat and "-m app.sunucu" in bat
    assert "--host" not in bat and "uvicorn" not in bat
    sunucu = open(os.path.join(ROOT, "app", "sunucu.py"), encoding="utf-8").read()
    assert "host, port = ayar.dinle, ayar.port" in sunucu
    assert "proxy_headers=False" in sunucu


def test_ornek_ini_uc_profili_anlatir():
    s = open(os.path.join(ROOT, "denk.ini.ornek"), encoding="utf-8").read()
    for p in config.PROFILLER:
        assert p in s
    assert "[yayin]" in s


# ── 2. internet profili şartları — her eksik ayrı, sunucu BAŞLAMAZ ───────────

def _sifreyi_degistir(db_path):
    """admin123'lü varsayılan hesabın şifresini doğrudan değiştirir (internet şartı için)."""
    from app.database import init_db
    init_db()
    salt, h = auth.hash_password(YENI_SIFRE)
    c = sqlite3.connect(db_path)
    c.execute("UPDATE users SET password_hash=?, salt=?, must_change_password=0", (h, salt))
    c.commit()
    c.close()


TAM_INTERNET = dict(profil="internet", izinli_alanlar="testserver", guvenilen_vekil="127.0.0.1",
                    guvenli_cerez="evet")


def _baslat():
    from app.main import app
    return TestClient(app)


def test_internet_tum_sartlar_tamamsa_baslar(db_path):
    _sifreyi_degistir(db_path)
    _ini(**TAM_INTERNET)
    with _baslat() as c:
        assert c.get("/api/auth/me").status_code == 401


@pytest.mark.parametrize("eksik,kod", [
    (dict(guvenli_cerez="hayir"), "Güvenli çerez"),
    (dict(izinli_alanlar=""), "İzinli alan adları"),
    (dict(izinli_alanlar="*"), "İzinli alan adları"),
    (dict(guvenilen_vekil=""), "Güvenilen ters vekil"),
    (dict(guvenilen_vekil="0.0.0.0/0"), "Güvenilen ters vekil"),
    (dict(guvenilen_vekil="vekil-adi"), "Güvenilen ters vekil"),
])
def test_internet_sart_eksikse_baslamaz(db_path, eksik, kod):
    _sifreyi_degistir(db_path)
    _ini(**(TAM_INTERNET | eksik))
    with pytest.raises(config.BaslatmaHatasi) as e:
        with _baslat():
            pass
    msg = str(e.value)
    assert "BAŞLATILMADI" in msg and kod in msg
    # yalnız eksik olan madde listelenir
    assert msg.count("\n  - ") == 1


def test_internet_varsayilan_sifreli_hesap_varken_baslamaz(db_path):
    _ini(**TAM_INTERNET)   # şifre değiştirilmedi: init_db admin/admin123 kurar
    with pytest.raises(config.BaslatmaHatasi, match="Varsayılan şifreli"):
        with _baslat():
            pass


def test_internet_pasif_hesap_bile_admin123_ise_baslamaz(db_path):
    _sifreyi_degistir(db_path)
    salt, h = auth.hash_password("admin123")
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO users(username,password_hash,salt,role,is_active) VALUES('eski',?,?,'viewer',0)",
              (h, salt))
    c.commit()
    c.close()
    _ini(**TAM_INTERNET)
    with pytest.raises(config.BaslatmaHatasi, match="eski"):
        with _baslat():
            pass


# ── 3. internet profilinin çalışan kapıları ──────────────────────────────────

@pytest.fixture
def internet_client(db_path):
    _sifreyi_degistir(db_path)
    _ini(**TAM_INTERNET)
    with _baslat() as c:
        yield c


def test_internet_docs_kapali_hsts_acik(internet_client):
    for yol in ("/api/docs", "/openapi.json", "/redoc"):
        assert internet_client.get(yol).status_code == 404, yol
    r = internet_client.get("/", follow_redirects=False)
    assert r.headers["Strict-Transport-Security"].startswith("max-age=")


def test_ozel_agda_docs_kapali(db_path):
    _ini(profil="ozel-ag")
    with _baslat() as c:
        for yol in ("/api/docs", "/openapi.json", "/redoc"):
            assert c.get(yol).status_code == 404, yol
        assert "Strict-Transport-Security" not in c.get("/", follow_redirects=False).headers


def test_yerelde_docs_acik_hsts_yok(client):
    assert client.get("/api/docs").status_code == 200
    assert "Strict-Transport-Security" not in client.get("/", follow_redirects=False).headers


def test_internet_izinsiz_host_reddedilir(internet_client):
    r = internet_client.get("/", headers={"host": "kotu.example.com"}, follow_redirects=False)
    assert r.status_code == 400
    # reddedilen yanıtta da güvenlik başlıkları var
    assert r.headers["X-Frame-Options"] == "DENY"
    r = internet_client.get("/", follow_redirects=False)
    # izinli alan: kök /app'e yönlenir; Location göreli ve sabit (Host başlığı hedefe girmez)
    assert r.status_code == 307 and r.headers["location"] == "/app"


def test_internet_cerez_secure_strict_12_saat(internet_client):
    r = internet_client.post("/api/auth/login", json={"username": "admin", "password": YENI_SIFRE})
    assert r.status_code == 200, r.text
    sc = r.headers["set-cookie"].lower()
    assert "secure" in sc and "samesite=strict" in sc and "max-age=43200" in sc


def _proxy_app(vekil):
    """X-Forwarded-* kararını gözlemlemek için YayinKatmani'yi küçük bir uygulamaya sarar."""
    from starlette.applications import Starlette
    from starlette.responses import JSONResponse
    from starlette.routing import Route
    from app.main import YayinKatmani

    async def kim(request):
        return JSONResponse({"scheme": request.url.scheme, "ip": request.client.host})
    config._aktif = config.Yayin("internet", "test", izinli_alanlar=("testserver",),
                                 guvenilen_vekil=(vekil,), guvenli_cerez=True)
    return TestClient(YayinKatmani(Starlette(routes=[Route("/", kim)])))


def test_x_forwarded_yalniz_guvenilen_vekilden(monkeypatch):
    monkeypatch.setattr(config, "_aktif", None)
    h = {"x-forwarded-proto": "https", "x-forwarded-for": "203.0.113.9"}
    # TestClient'ın istemci adresi 'testclient' — güvenilen vekil DEĞİL → başlıklar yok sayılır
    assert _proxy_app("127.0.0.1").get("/", headers=h).json() == {"scheme": "http", "ip": "testclient"}
    # istemci güvenilen vekil → başlıklar kabul
    assert _proxy_app("testclient").get("/", headers=h).json() == {"scheme": "https", "ip": "203.0.113.9"}


# ── 4. Oturum süresi profile göre ────────────────────────────────────────────

def _oturum_saat(db_path):
    c = sqlite3.connect(db_path)
    try:
        return c.execute("SELECT (julianday(expires_at) - julianday(created_at)) * 24 FROM sessions "
                         "ORDER BY rowid DESC LIMIT 1").fetchone()[0]
    finally:
        c.close()


def test_yerel_oturum_30_gun_lax(client, db_path):
    r = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    sc = r.headers["set-cookie"].lower()
    assert "max-age=2592000" in sc and "samesite=lax" in sc and "secure" not in sc
    assert round(_oturum_saat(db_path)) == 720


def test_ozel_ag_oturum_12_saat_strict(db_path):
    _ini(profil="ozel-ag")
    with _baslat() as c:
        r = c.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        sc = r.headers["set-cookie"].lower()
        assert "max-age=43200" in sc and "samesite=strict" in sc
        assert round(_oturum_saat(db_path)) == 12


def test_profil_kisalinca_eski_uzun_oturum_duser(db_path):
    """yerel'de açılmış 30 günlük oturum, ozel-ag'a geçince 12 saati aşmışsa geçersiz."""
    _ini(profil="ozel-ag")
    with _baslat() as c:
        c.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
        assert c.get("/api/auth/me").status_code == 200
        con = sqlite3.connect(db_path)
        con.execute("UPDATE sessions SET created_at=datetime('now','-13 hours'), "
                    "expires_at=datetime('now','+29 days')")
        con.commit()
        con.close()
        assert c.get("/api/auth/me").status_code == 401


# ── 5. Güvenlik başlıkları her yanıtta ───────────────────────────────────────

TUM_YOLLAR = ["/", "/?firma=3", "/api/auth/me", "/static/js/app.js", "/api/yok-boyle-uc",
              "/app", "/app/ozet", "/app/sw.js", "/app/manifest.webmanifest", "/siparisler",
              "/api/docs", "/openapi.json"]


@pytest.mark.parametrize("yol", TUM_YOLLAR)
def test_guvenlik_basliklari_her_yanitta(client, yol):
    h = client.get(yol, follow_redirects=False).headers
    assert h["X-Content-Type-Options"] == "nosniff"
    assert h["Referrer-Policy"] == "same-origin"
    assert h["X-Frame-Options"] == "DENY"
    csp = h["Content-Security-Policy"]
    for yonerge in ("frame-ancestors 'none'", "object-src 'none'", "base-uri 'self'",
                    "form-action 'self'", "default-src 'self'", "script-src 'self'", "style-src 'self'"):
        assert yonerge in csp, (yol, yonerge)


@pytest.mark.parametrize("yol", TUM_YOLLAR)
def test_tek_csp_ve_yasakli_kaynak_yok(client, yol):
    """Eski arayüz emekli (Tur 4 M4): her yanıtta TEK ve AYNI CSP; eski gevşeklik geri gelmez."""
    r = client.get(yol, follow_redirects=False)
    cspler = r.headers.get_list("content-security-policy")
    assert len(cspler) == 1, (yol, cspler)
    assert "content-security-policy-report-only" not in r.headers
    csp = cspler[0]
    assert csp == main_mod.CSP, yol
    for yasak in ("'unsafe-inline'", "'unsafe-eval'", "unpkg", "googleapis", "gstatic", "http:", "https:",
                  "*", "blob:"):
        assert yasak not in csp, (yol, yasak)
    # yönergeler tekrar etmez (tarayıcı ikinci kopyayı yok sayar → sessiz gevşeme riski)
    adlar = [p.strip().split()[0] for p in csp.split(";") if p.strip()]
    assert len(adlar) == len(set(adlar)), adlar


def test_csp_profilden_bagimsiz(db_path):
    """yerel / ozel-ag / internet: CSP aynı; yalnız HSTS profile bağlı."""
    _sifreyi_degistir(db_path)
    for ayar in ({"profil": "yerel"}, {"profil": "ozel-ag"}, TAM_INTERNET):
        _ini(**ayar)
        with _baslat() as c:
            r = c.get("/", follow_redirects=False)
            assert r.status_code == 307 and r.headers["location"] == "/app", ayar
            assert r.headers["Content-Security-Policy"] == main_mod.CSP, ayar


# ── 6. Giriş denemesi kilidi ─────────────────────────────────────────────────

def _yanlis(c, kullanici="admin"):
    return c.post("/api/auth/login", json={"username": kullanici, "password": "yanlis-sifre"})


def test_giris_kilidi_besinci_denemede_ve_dogru_sifre_de_reddedilir(client):
    for _ in range(4):
        assert _yanlis(client).status_code == 401
    r = _yanlis(client)
    assert r.status_code == 429 and "kilitli" in r.json()["detail"]
    r = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert r.status_code == 429
    assert "set-cookie" not in r.headers


def test_giris_kilidi_baska_kullanici_adini_etkilemez_basari_sayaci_sifirlar(client):
    for _ in range(4):
        assert _yanlis(client).status_code == 401
    assert client.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).status_code == 200
    # başarı kullanıcı+IP sayacını sıfırladı: 3 hata daha (sıfırlanmasaydı 7 ≥ 5) kilitlemez.
    # Kullanıcı adı sayacı (8) başarıyla SIFIRLANMAZ — 4+3 = 7 hata hâlâ eşiğin altında.
    for _ in range(3):
        assert _yanlis(client).status_code == 401
    for _ in range(5):
        _yanlis(client, "baskasi")
    assert client.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).status_code == 200


def test_giris_kilidi_sure_dolunca_acilir(client, monkeypatch):
    for _ in range(5):
        _yanlis(client)
    assert auth.giris_kilitli_mi("admin", "testclient") > 0
    gercek = auth.time.monotonic
    monkeypatch.setattr(auth.time, "monotonic", lambda: gercek() + auth.KILIT_SANIYE + 1)
    assert client.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).status_code == 200


# ── 7. Denetim kaydı ─────────────────────────────────────────────────────────

def test_migrate_idempotent_audit_log(db_path):
    from app.database import init_db
    init_db()
    init_db()
    c = sqlite3.connect(db_path)
    cols = [r[1] for r in c.execute("PRAGMA table_info(audit_log)")]
    c.close()
    assert cols == ["id", "ts", "user_id", "username", "ip", "action", "target", "detail", "ok"]


def test_denetim_giris_basarisiz_ve_basarili(client, db_path):
    _yanlis(client)
    client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    client.post("/api/auth/logout")
    kotu = _audit(db_path, "giris_basarisiz")
    assert len(kotu) == 1 and kotu[0]["ok"] == 0 and kotu[0]["username"] == "admin"
    assert kotu[0]["ip"] == "testclient"
    iyi = _audit(db_path, "giris")
    assert len(iyi) == 1 and iyi[0]["ok"] == 1 and iyi[0]["user_id"] == 1
    assert len(_audit(db_path, "cikis")) == 1


def test_denetim_kilitli_deneme_de_kaydedilir(client, db_path):
    for _ in range(6):
        _yanlis(client)
    sebepler = [json.loads(r["detail"])["sebep"] for r in _audit(db_path, "giris_basarisiz")]
    assert sebepler == ["hatali_bilgi"] * 5 + ["kilitli"]


def test_denetim_ice_aktarma_ve_geri_donus(admin_client, db_path):
    r = _post_apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, _rows(3)), dry_run=True)
    assert r.status_code == 200
    assert _audit(db_path, "ice_aktarma") == []          # kuru çalıştırma kayda girmez
    r = _post_apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, _rows(3)))
    assert r.status_code == 200, r.text
    ice = _audit(db_path, "ice_aktarma")
    assert len(ice) == 1 and ice[0]["ok"] == 1 and ice[0]["username"] == "admin"
    d = json.loads(ice[0]["detail"])
    assert d["veri_turu"] == "orders" and d["inserted"] == 3 and d["yedek"]

    r = admin_client.post("/api/settings/backups")
    assert r.status_code == 200
    ad = r.json()["name"]
    assert _audit(db_path, "yedek_elle")[0]["target"] == ad
    r = admin_client.post(f"/api/settings/backups/{ad}/restore")
    assert r.status_code == 200, r.text
    geri = _audit(db_path, "geri_donus")
    assert len(geri) == 1 and geri[0]["target"] == ad and geri[0]["ok"] == 1
    # Geri dönüş denetim izini eskiye çevirmez: önceki kayıtlar yerinde
    assert len(_audit(db_path, "ice_aktarma")) == 1
    assert admin_client.post("/api/settings/backups/yok.db/restore").status_code in (400, 404)
    assert _audit(db_path, "geri_donus")[-1]["ok"] == 0


def test_denetim_kullanici_islemleri_ve_disa_aktarma(admin_client, db_path):
    admin_client.post("/api/auth/users", json={"username": "ali", "password": "Gecici-1234", "role": "viewer"})
    uid = [u for u in admin_client.get("/api/auth/users").json() if u["username"] == "ali"][0]["id"]
    admin_client.put(f"/api/auth/users/{uid}", json={"role": "admin"})
    admin_client.delete(f"/api/auth/users/{uid}")
    assert admin_client.get("/api/export/orders.xlsx?year=2026").status_code == 200
    eylemler = [r["action"] for r in _audit(db_path)]
    for e in ("sifre_degistir", "kullanici_ekle", "kullanici_rol", "kullanici_sil", "disa_aktarma"):
        assert e in eylemler, e
    dis = _audit(db_path, "disa_aktarma")[0]
    assert dis["target"] == "/api/export/orders.xlsx"
    assert json.loads(dis["detail"]) == {"filtreler": ["year"], "satir": 0}


def test_denetim_detail_de_sifre_cerez_yok(client, db_path):
    gizliler = ["yanlis-GIZLI-1", "admin123", YENI_SIFRE, "Gecici-GIZLI-2", "Sifirla-GIZLI-3"]
    client.post("/api/auth/login", json={"username": "admin", "password": gizliler[0]})
    client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    client.post("/api/auth/change-password", json={"old_password": "admin123", "new_password": YENI_SIFRE})
    client.post("/api/auth/users", json={"username": "veli", "password": gizliler[3]})
    uid = [u for u in client.get("/api/auth/users").json() if u["username"] == "veli"][0]["id"]
    client.put(f"/api/auth/users/{uid}", json={"password": gizliler[4]})
    token = client.cookies.get("session_token")
    assert token
    dokum = json.dumps(_audit(db_path), ensure_ascii=False)
    assert len(_audit(db_path)) >= 5
    for g in gizliler + [token]:
        assert g not in dokum, g


def test_denetim_temizleyici_gizli_anahtarlari_ortuyor():
    t = auth._temizle({"password": "a", "yeni_sifre": "b", "erp": {"api_key": "c", "sir": "d"},
                       "Cookie": "e", "session_token": "f", "sirket": "Denk", "adet": 3})
    assert json.dumps(t).count("[gizli]") == 6
    assert t["sirket"] == "Denk" and t["adet"] == 3


def test_denetim_listesi_sayfali_ve_filtreli(admin_client, db_path):
    for _ in range(3):
        _yanlis(admin_client, "kimse")
    r = admin_client.get("/api/settings/denetim", params={"eylem": "giris_basarisiz", "boyut": 2})
    assert r.status_code == 200
    b = r.json()
    assert b["toplam"] == 3 and len(b["kayitlar"]) == 2 and b["kayitlar"][0]["ok"] is False
    assert admin_client.get("/api/settings/denetim",
                            params={"eylem": "giris_basarisiz", "boyut": 2, "sayfa": 2}).json()["kayitlar"][0]["username"] == "(bilinmeyen)"
    assert admin_client.get("/api/settings/denetim", params={"basarili": True}).json()["toplam"] >= 2


def test_izleyici_denetim_ve_yayin_goremez(admin_client):
    admin_client.post("/api/auth/users", json={"username": "izle", "password": "Gecici-1234", "role": "viewer"})
    admin_client.post("/api/auth/logout")
    admin_client.post("/api/auth/login", json={"username": "izle", "password": "Gecici-1234"})
    admin_client.post("/api/auth/change-password",
                      json={"old_password": "Gecici-1234", "new_password": "Izleyici-Sifre-26"})
    assert admin_client.get("/api/settings/denetim").status_code == 403
    assert admin_client.get("/api/settings/yayin").status_code == 403
    assert admin_client.put("/api/settings/yayin", json={"profil": "yerel"}).status_code == 403


# ── 8. Ayarlar → Yayın ───────────────────────────────────────────────────────

def test_yayin_put_ozel_ag_ini_ye_yazar_yeniden_baslatinca(admin_client, db_path):
    r = admin_client.put("/api/settings/yayin", json={"profil": "ozel-ag"})
    assert r.status_code == 200, r.text
    b = r.json()
    assert b["kayitli_profil"] == "ozel-ag" and b["calisan_profil"] == "yerel"
    assert "yeniden başlatınca" in b["mesaj"]
    assert config.yukle().profil == "ozel-ag"
    g = admin_client.get("/api/settings/yayin").json()
    assert g["calisan_profil"] == "yerel" and g["kayitli_profil"] == "ozel-ag"
    kayit = _audit(db_path, "yayin_profili")[-1]
    assert kayit["target"] == "ozel-ag" and kayit["ok"] == 1


def test_yayin_put_internet_sartlar_eksikse_kaydetmez(admin_client, db_path):
    r = admin_client.put("/api/settings/yayin", json={"profil": "internet"})
    assert r.status_code == 400
    kontrol = r.json()["detail"]["kontrol"]
    eksik = {m["kod"] for m in kontrol if not m["tamam"]}
    assert eksik == {"guvenli_cerez", "izinli_alanlar", "guvenilen_vekil"}
    assert not os.path.exists(config.INI_PATH)
    assert _audit(db_path, "yayin_profili")[-1]["ok"] == 0

    r = admin_client.put("/api/settings/yayin", json={
        "profil": "internet", "izinli_alanlar": "denk.sirket.com", "guvenilen_vekil": ["127.0.0.1"],
        "guvenli_cerez": True})
    assert r.status_code == 200, r.text
    a = config.yukle()
    assert (a.profil, a.izinli_alanlar, a.guvenilen_vekil, a.guvenli_cerez) == \
        ("internet", ("denk.sirket.com",), ("127.0.0.1",), True)


def test_yayin_put_gecersiz_profil_400(admin_client):
    assert admin_client.put("/api/settings/yayin", json={"profil": "acik"}).status_code == 400


# ── 9. Fail-closed denetim: kayıt yazılamazsa yönetim işlemi YAPILMAZ ─────────

def _denetimi_boz(db_path):
    """Gerçekçi arıza: audit_log tablosu yok (bozuk/eski veritabanı) → INSERT düşer."""
    c = sqlite3.connect(db_path)
    c.execute("DROP TABLE audit_log")
    c.commit()
    c.close()


def _kullanici_var(db_path, ad):
    c = sqlite3.connect(db_path)
    try:
        return c.execute("SELECT COUNT(*) FROM users WHERE username=?", (ad,)).fetchone()[0] == 1
    finally:
        c.close()


def test_denetim_yazilamazsa_yonetim_islemleri_yapilmaz(admin_client, db_path):
    admin_client.post("/api/auth/users", json={"username": "ayse", "password": "Gecici-1234"})
    uid = [u for u in admin_client.get("/api/auth/users").json() if u["username"] == "ayse"][0]["id"]
    _denetimi_boz(db_path)

    r = admin_client.post("/api/auth/users", json={"username": "mehmet", "password": "Gecici-1234"})
    assert r.status_code == 503 and "YAPILMADI" in r.json()["detail"]
    assert not _kullanici_var(db_path, "mehmet")

    assert admin_client.put(f"/api/auth/users/{uid}", json={"role": "admin"}).status_code == 503
    assert admin_client.put(f"/api/auth/users/{uid}", json={"password": "Baska-Sifre-9"}).status_code == 503
    assert admin_client.delete(f"/api/auth/users/{uid}").status_code == 503
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT role FROM users WHERE id=?", (uid,)).fetchone()[0] == "viewer"
    c.close()

    r = _post_apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, _rows(2)))
    assert r.status_code == 503
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT COUNT(*) FROM purchase_orders").fetchone()[0] == 0
    c.close()
    assert admin_client.post("/api/settings/backups").status_code == 503
    assert not os.path.isdir(os.path.join(os.path.dirname(db_path), "yedekler"))
    assert admin_client.post("/api/categories/apply").status_code == 503
    assert admin_client.post("/api/settings/veri/uygula", json={"islem": "sifirla", "onay": "SIFIRLA"}).status_code == 503
    assert admin_client.put("/api/settings/yayin", json={"profil": "ozel-ag"}).status_code == 503
    assert not os.path.exists(config.INI_PATH)


def test_denetim_yazilamazsa_giris_cikis_disa_aktarma_surer(admin_client, db_path):
    _denetimi_boz(db_path)
    assert admin_client.get("/api/export/orders.xlsx").status_code == 200
    assert admin_client.post("/api/auth/logout").status_code == 200
    r = admin_client.post("/api/auth/login", json={"username": "admin", "password": YENI_SIFRE})
    assert r.status_code == 200


def test_yonetim_kaydi_tek_satir_baslar_sonucla_guncellenir(admin_client, db_path):
    r = admin_client.post("/api/auth/users", json={"username": "ali", "password": "Gecici-1234"})
    assert r.status_code == 200
    r = admin_client.post("/api/auth/users", json={"username": "ali", "password": "Gecici-1234"})
    assert r.status_code == 409
    kayit = _audit(db_path, "kullanici_ekle")
    assert [k["ok"] for k in kayit] == [1, 0]
    d = [json.loads(k["detail"]) for k in kayit]
    assert d[0]["asama"] == d[1]["asama"] == "bitti"
    assert "zaten" in d[1]["hata"]


# ── 10. Saklama: 365 gün VE 200.000 satır ────────────────────────────────────

def test_saklama_satir_tavani(client, db_path, monkeypatch):
    monkeypatch.setattr(auth, "SAKLAMA_SATIR", 5)
    for i in range(8):
        auth.denetim(None, f"deneme_{i}")
    eylemler = [r["action"] for r in _audit(db_path)]
    assert eylemler == [f"deneme_{i}" for i in range(3, 8)]


def test_saklama_365_gun(client, db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO audit_log(ts, action) VALUES(datetime('now','-400 days'), 'cok_eski')")
    c.execute("INSERT INTO audit_log(ts, action) VALUES(datetime('now','-300 days'), 'eski_ama_saklanir')")
    c.commit()
    c.close()
    auth.denetim(None, "yeni")
    eylemler = [r["action"] for r in _audit(db_path)]
    assert "cok_eski" not in eylemler
    assert "eski_ama_saklanir" in eylemler and "yeni" in eylemler


def test_saklama_varsayilanlari():
    assert auth.SAKLAMA_GUN == 365 and auth.SAKLAMA_SATIR == 200_000


# ── 11. Şifre kuralı: yeni kullanıcı ve yönetici sıfırlaması en az 8 karakter ─

def test_yeni_kullanici_ve_sifirlama_en_az_8_karakter(admin_client, db_path):
    from app.routers.auth import MIN_PASSWORD_LEN
    assert MIN_PASSWORD_LEN == 8
    r = admin_client.post("/api/auth/users", json={"username": "kisa", "password": "1234567"})
    assert r.status_code == 400 and "en az 8" in r.json()["detail"]
    assert not _kullanici_var(db_path, "kisa")
    r = admin_client.post("/api/auth/users", json={"username": "kisa", "password": "admin123"})
    assert r.status_code == 400
    assert admin_client.post("/api/auth/users", json={"username": "kisa", "password": "Kisa2026"}).status_code == 200
    uid = [u for u in admin_client.get("/api/auth/users").json() if u["username"] == "kisa"][0]["id"]
    r = admin_client.put(f"/api/auth/users/{uid}", json={"password": "kisa"})
    assert r.status_code == 400 and "en az 8" in r.json()["detail"]
    # kendi şifre değişimi aynı kural
    r = admin_client.post("/api/auth/change-password",
                          json={"old_password": YENI_SIFRE, "new_password": "1234567"})
    assert r.status_code == 400 and "en az 8" in r.json()["detail"]


def test_kullanici_guncellemede_bilinmeyen_rol_reddedilir(admin_client):
    r = admin_client.post("/api/auth/users", json={"username": "rolcu", "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200
    uid = [u for u in admin_client.get("/api/auth/users").json() if u["username"] == "rolcu"][0]["id"]
    r = admin_client.put(f"/api/auth/users/{uid}", json={"role": "superuser"})
    assert r.status_code == 400
    assert [u for u in admin_client.get("/api/auth/users").json() if u["id"] == uid][0]["role"] == "viewer"



# ══ Taze-göz denetimi düzeltmeleri (KAPI, 2026-09-25) ═══════════════════════

# D1 — kilit yarışı: deneme hakkı şifre kontrolünden ÖNCE atomik ayrılır
def test_d1_40_eszamanli_istekte_en_cok_5_sifre_dogrulamasi(client, monkeypatch):
    import threading
    import time as _t
    import app.routers.auth as rauth
    sayac = {"n": 0}
    kilit = threading.Lock()
    gercek = rauth.verify_password

    def yavas(*a, **k):
        with kilit:
            sayac["n"] += 1
        _t.sleep(0.05)
        return gercek(*a, **k)
    monkeypatch.setattr(rauth, "verify_password", yavas)
    sonuc = []
    ts = [threading.Thread(target=lambda: sonuc.append(_yanlis(client).status_code)) for _ in range(40)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert len(sonuc) == 40
    assert sayac["n"] <= 5, f"{sayac['n']} şifre doğrulandı"
    assert sonuc.count(401) + sonuc.count(429) == 40


# D2 — denk.ini enjeksiyonu
@pytest.mark.parametrize("deger", ["denk.test\rbagla = 0.0.0.0", "a\nb", "a[b", "a]b", "a=b", "a%b",
                                   "a;b", "a#b", "a\x01b", "a\x7fb"])
@pytest.mark.parametrize("alan", ["izinli_alanlar", "guvenilen_vekil"])
def test_d2_ini_enjeksiyonu_reddedilir_dosya_degismez(admin_client, deger, alan):
    assert admin_client.put("/api/settings/yayin", json={"profil": "ozel-ag"}).status_code == 200
    once = open(config.INI_PATH, "rb").read()
    r = admin_client.put("/api/settings/yayin", json={"profil": "ozel-ag", alan: deger})
    assert r.status_code == 400, r.text
    assert open(config.INI_PATH, "rb").read() == once
    assert config.yukle().bagla == ""


def test_d2_elle_yazilmis_yuzde_isareti_500_vermez(admin_client):
    _ini(profil="ozel-ag", izinli_alanlar="a%b")
    assert admin_client.get("/api/settings/yayin").status_code == 200
    r = admin_client.put("/api/settings/yayin", json={"profil": "yerel"})
    assert r.status_code in (200, 400), r.text


def test_d2_ini_yalniz_bilinen_anahtarlari_yazar(admin_client):
    _ini(profil="yerel", uydurma="x")
    assert admin_client.put("/api/settings/yayin", json={"profil": "ozel-ag"}).status_code == 200
    s = open(config.INI_PATH, encoding="utf-8").read()
    assert "uydurma" not in s and "profil = ozel-ag" in s


# D3 — güvenilen vekil: "herkese güven" CIDR kapsamıyla
@pytest.mark.parametrize("vekil", ["0.0.0.0/1,128.0.0.0/1", "10.0.0.0/7", "0.0.0.0/0", "::/0", "::/1,8000::/1"])
def test_d3_genis_vekil_reddedilir(admin_client, vekil):
    r = admin_client.put("/api/settings/yayin", json={"profil": "ozel-ag", "guvenilen_vekil": vekil})
    assert r.status_code == 400, r.text
    a = config.Yayin("internet", "x", guvenilen_vekil=tuple(vekil.split(",")))
    assert not [m for m in config.internet_kontrol(a) if m["kod"] == "guvenilen_vekil"][0]["tamam"]


def test_d3_dar_vekil_kabul(admin_client):
    r = admin_client.put("/api/settings/yayin", json={"profil": "ozel-ag", "guvenilen_vekil": "10.0.0.0/8,127.0.0.1"})
    assert r.status_code == 200, r.text


# D4 — joker alan adı
@pytest.mark.parametrize("alan", ["*.com", "*.*", "*", "a.*.com", "*a.com", "denk..com", "-denk.com"])
def test_d4_gecersiz_joker_alan_reddedilir(admin_client, alan):
    r = admin_client.put("/api/settings/yayin", json={"profil": "ozel-ag", "izinli_alanlar": alan})
    assert r.status_code == 400, r.text
    a = config.Yayin("internet", "x", izinli_alanlar=(alan,))
    assert not [m for m in config.internet_kontrol(a) if m["kod"] == "izinli_alanlar"][0]["tamam"]


@pytest.mark.parametrize("alan", ["*.sirket.com", "denk.sirket.com", "localhost", "127.0.0.1"])
def test_d4_gecerli_alan_kabul(admin_client, alan):
    r = admin_client.put("/api/settings/yayin", json={"profil": "ozel-ag", "izinli_alanlar": alan})
    assert r.status_code == 200, r.text


# D5 — başarısız giriş: bilinmeyen kullanıcı adı kayda düşmez
def test_d5_bilinmeyen_kullanici_adi_kayda_dusmez(client, db_path):
    client.post("/api/auth/login", json={"username": "Gizli-Ayse-11", "password": "x"})
    for _ in range(5):
        client.post("/api/auth/login", json={"username": "Gizli-Ayse-11", "password": "y"})
    dokum = json.dumps(_audit(db_path), ensure_ascii=False)
    assert "Gizli-Ayse-11" not in dokum
    k = _audit(db_path, "giris_basarisiz")
    assert {r["username"] for r in k} == {"(bilinmeyen)"}
    assert json.loads(k[0]["detail"])["uzunluk"] == 13
    assert json.loads(k[-1]["detail"])["sebep"] == "kilitli"


def test_d5_var_olan_kullanici_adi_yazilir(client, db_path):
    _yanlis(client)
    assert _audit(db_path, "giris_basarisiz")[0]["username"] == "admin"


# D6 — dışa aktarma: filtre DEĞERLERİ yazılmaz, satır sayısı yazılır
def test_d6_disa_aktarma_filtre_degeri_yazilmaz(admin_client, db_path):
    assert _post_apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, _rows(3))).status_code == 200
    r = admin_client.get("/api/export/orders.xlsx", params={"search": "", "year": "2026"})
    assert r.status_code == 200
    r = admin_client.get("/api/export/suppliers.xlsx", params={"search": "Gizli-Firma-77"})
    assert r.status_code == 200
    k = _audit(db_path, "disa_aktarma")
    assert json.loads(k[0]["detail"]) == {"filtreler": ["year"], "satir": 3}
    assert json.loads(k[1]["detail"]) == {"filtreler": ["search"], "satir": 0}
    assert "Gizli-Firma-77" not in json.dumps(_audit(db_path), ensure_ascii=False)
    admin_client.get("/api/export/orders.xlsx")
    assert json.loads(_audit(db_path, "disa_aktarma")[-1]["detail"]) == {"filtreler": [], "satir": 3}


# D7 — BOM'lu denk.ini
def test_d7_bom_lu_ini_okunur():
    with open(config.INI_PATH, "w", encoding="utf-8-sig") as f:
        f.write("[yayin]\nprofil = ozel-ag\n")
    assert config.yukle().profil == "ozel-ag"


# D8 — kilit gerçek soket IP'sine bağlı (X-Forwarded-For yok sayılır)
def test_d8_kilit_xff_ile_asilamaz_ip_soket_adresi(client, db_path):
    for i in range(5):
        r = client.post("/api/auth/login", json={"username": "admin", "password": "yanlis"},
                        headers={"X-Forwarded-For": f"10.0.0.{i}"})
    assert r.status_code == 429
    assert auth.giris_kilitli_mi("admin", "testclient") > 0
    assert auth.giris_kilitli_mi("admin", "10.0.0.4") == 0
    assert {k["ip"] for k in _audit(db_path, "giris_basarisiz")} == {"testclient"}


# D9 — çıplak uvicorn (proxy başlıkları AÇIK) ile XFF'li kilit aşımı
def test_d9_ciplak_uvicorn_xff_kilidi_asamaz(db_path):
    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware
    from app.main import app
    sarili = ProxyHeadersMiddleware(app, trusted_hosts="*")   # `uvicorn app.main:app` + FORWARDED_ALLOW_IPS
    with TestClient(sarili) as c:
        for i in range(5):
            r = c.post("/api/auth/login", json={"username": "admin", "password": "yanlis"},
                       headers={"X-Forwarded-For": f"10.9.0.{i}"})
        assert r.status_code == 429
        r = c.post("/api/auth/login", json={"username": "admin", "password": "admin123"},
                   headers={"X-Forwarded-For": "10.9.9.9"})
        assert r.status_code == 429


def test_d9_internet_guvenilen_vekil_gercek_ziyaretci_ip_si_ile_kilitler(db_path, monkeypatch):
    _sifreyi_degistir(db_path)
    _ini(**TAM_INTERNET)
    with _baslat() as c:
        # TestClient'ın soket adresi 'testclient' (IP değil, ini'de kabul edilmez) → çalışan ayarı değiştir
        monkeypatch.setattr(config, "_aktif", config.Yayin(
            "internet", "test", izinli_alanlar=("testserver",), guvenilen_vekil=("testclient",),
            guvenli_cerez=True))
        for _ in range(5):
            r = c.post("/api/auth/login", json={"username": "admin", "password": "yanlis"},
                       headers={"X-Forwarded-For": "203.0.113.9"})
        assert r.status_code == 429
        r = c.post("/api/auth/login", json={"username": "admin", "password": YENI_SIFRE},
                   headers={"X-Forwarded-For": "203.0.113.10"})
        assert r.status_code == 200


def test_d9_vekil_listesi_ip_disi_literal_kabul_etmez():
    assert not config.vekil_listesi_gecerli(("testclient",))
    assert config.vekil_listesi_gecerli(("127.0.0.1",))


# D10 — start.bat sunucu hata koduyla çıkarsa bekler
def test_d10_start_bat_hata_kodunda_pause():
    bat = open(os.path.join(ROOT, "start.bat"), encoding="utf-8", errors="replace").read()
    sonra = bat.split("-m app.sunucu --konsol", 1)[1]
    assert re.search(r"if errorlevel 1", sonra, re.I) and "pause" in sonra


# D11 — kalan yönetim uçları da fail-closed denetim altında
def test_d11_kalan_yonetim_uclari_denetimli(admin_client, db_path):
    assert admin_client.put("/api/settings/ornek_ayar", json={"value": "Gizli-Deger-5"}).status_code == 200
    assert admin_client.post("/api/settings/templates", json={
        "name": "s1", "data_type": "orders", "mapping": {"order_no": 0}}).status_code == 200
    tid = admin_client.get("/api/settings/templates").json()[0]["id"]
    assert admin_client.delete(f"/api/settings/templates/{tid}").status_code == 200
    admin_client.put("/api/categories/999999", json={"name": "Yeni"})
    eylem = {k["action"]: k for k in _audit(db_path)}
    for e in ("ayar_degistir", "sablon_kaydet", "sablon_sil", "kategori_yeniden_adlandir"):
        assert e in eylem, e
    assert eylem["ayar_degistir"]["target"] == "ornek_ayar"
    assert "Gizli-Deger-5" not in json.dumps(_audit(db_path), ensure_ascii=False)


def test_d11_kalan_yonetim_uclari_fail_closed(admin_client, db_path):
    _denetimi_boz(db_path)
    assert admin_client.put("/api/settings/ornek_ayar", json={"value": "x"}).status_code == 503
    assert admin_client.post("/api/settings/templates", json={
        "name": "s1", "data_type": "orders", "mapping": {"order_no": 0}}).status_code == 503
    assert admin_client.delete("/api/settings/templates/1").status_code == 503
    assert admin_client.put("/api/categories/1", json={"name": "Yeni"}).status_code == 503
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT COUNT(*) FROM settings WHERE key='ornek_ayar'").fetchone()[0] == 0
    assert c.execute("SELECT COUNT(*) FROM import_templates").fetchone()[0] == 0
    c.close()


@pytest.mark.parametrize("deger", ["denk.test\rbagla = 0.0.0.0", "a\nb", "[yayin]", "a=b", "%(x)s", "a;b",
                                   "a#b", "a\tb", "a\x7fb"])
def test_d2_ini_yaz_katmani_kendi_basina_reddeder(deger):
    """Router doğrulaması atlansa bile ini_yaz enjeksiyonu yazmaz (derinlemesine savunma)."""
    config.ini_yaz("ozel-ag")
    once = open(config.INI_PATH, "rb").read()
    assert not config.deger_gecerli(deger)
    with pytest.raises(config.YayinHatasi):
        config.ini_yaz("ozel-ag", izinli_alanlar=[deger])
    assert open(config.INI_PATH, "rb").read() == once
    assert config.deger_gecerli("denk.sirket.com") and config.deger_gecerli("10.0.0.0/8")


# K — IP'den bağımsız kullanıcı adı kilidi (10 dk'da 8 hata → o ad herkese 10 dk kilitli)
def _donen_ip(monkeypatch):
    import itertools
    import app.routers.auth as rauth
    sayac = itertools.count()
    monkeypatch.setattr(rauth, "istemci_ip", lambda request: f"198.51.100.{next(sayac)}")


def test_k_farkli_iplerden_8_hata_kullanici_adini_kilitler(client, db_path, monkeypatch):
    _donen_ip(monkeypatch)
    for _ in range(8):
        assert client.post("/api/auth/login", json={"username": "admin", "password": "yanlis"}).status_code in (401, 429)
    # 9. deneme: yeni IP, DOĞRU şifre, büyük/küçük harf ve boşluk farkıyla → yine 429
    r = client.post("/api/auth/login", json={"username": " ADMIN ", "password": "admin123"})
    assert r.status_code == 429 and "kullanıcı adı" in r.json()["detail"]
    sebepler = [json.loads(k["detail"])["sebep"] for k in _audit(db_path, "giris_basarisiz")]
    assert sebepler[-1] == "kullanici_kilidi"
    assert auth.giris_kilitli_mi("admin", "203.0.113.200") > 0     # hiç denememiş IP'ye de kilitli


def test_k_xff_kovasi_ve_soket_ip_si_toplami_8(db_path):
    """Elle `uvicorn` (proxy başlıkları açık): ortak kova 4 + doğrudan 4 = 8 → ad kilitli."""
    from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware
    from app.main import app
    with TestClient(ProxyHeadersMiddleware(app, trusted_hosts="*")) as vekilli, TestClient(app) as dogrudan:
        for i in range(4):
            vekilli.post("/api/auth/login", json={"username": "admin", "password": "yanlis"},
                         headers={"X-Forwarded-For": f"10.8.0.{i}"})
            dogrudan.post("/api/auth/login", json={"username": "admin", "password": "yanlis"})
        assert dogrudan.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).status_code == 429


def test_k_7_hata_kilitlemez_kullanici_ip_kilidi_ayrica_5te(client, monkeypatch):
    _donen_ip(monkeypatch)
    for _ in range(7):
        assert client.post("/api/auth/login", json={"username": "admin", "password": "yanlis"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).status_code == 200


def test_k_40_eszamanli_farkli_ipden_en_cok_8_sifre_dogrulamasi(client, monkeypatch):
    import threading
    import time as _t
    import app.routers.auth as rauth
    _donen_ip(monkeypatch)
    sayac, kilit, gercek = {"n": 0}, threading.Lock(), rauth.verify_password

    def yavas(*a, **k):
        with kilit:
            sayac["n"] += 1
        _t.sleep(0.05)
        return gercek(*a, **k)
    monkeypatch.setattr(rauth, "verify_password", yavas)
    ts = [threading.Thread(target=lambda: _yanlis(client)) for _ in range(40)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sayac["n"] <= 8, f"{sayac['n']} şifre doğrulandı"
