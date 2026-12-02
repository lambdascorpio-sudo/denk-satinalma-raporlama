"""Yeni React arayüzünün /app altında sunumu (web/dist)."""
import app.main as main


def test_app_derleme_yokken_404(client, tmp_path, monkeypatch):
    monkeypatch.setattr(main, "WEB_DIST", str(tmp_path / "yok"))
    assert client.get("/app").status_code == 404
    assert client.get("/app/ozet").status_code == 404
    # Kök yine /app'e yönlenir (eski arayüz emekli; yedek sayfa yok)
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/app"


# ── Eski arayüz emekli (Tur 4 M4): kök ve eski derin bağlantılar /app'e ──────

def test_kok_app_e_yonlenir_sorgu_korunur(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/app"
    r = client.get("/?firma=3&yil=2026", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/app?firma=3&yil=2026"


def test_eski_derin_baglantilar_app_e_yonlenir(client):
    for yol in ("/static/x", "/static/js/app.js", "/static/index.html", "/siparisler",
                "/dashboard", "/index.html", "/manifest.webmanifest"):
        r = client.get(yol, follow_redirects=False)
        assert r.status_code == 307, yol
        assert r.headers["location"] == "/app", yol
    r = client.get("/static/css/app.css?v=2", follow_redirects=False)
    assert r.headers["location"] == "/app?v=2"


def test_yonlendirme_disari_kacmaz(client):
    """Hedef SABİT /app: istek yolu ya da sorgu Location'ın kökünü/alanını değiştiremez."""
    for yol in ("//kotu.example.com", "/%2F%2Fkotu.example.com", "/static/..%2F..%2Fkotu",
                "/?next=https://kotu.example.com"):
        loc = client.get(yol, follow_redirects=False).headers["location"]
        assert loc == "/app" or loc.startswith("/app?"), (yol, loc)


API_YOK = ("/api", "/api/", "/api/yok-boyle-uc", "/api/static/x", "/api/orders/yok/yok")


def test_api_asla_yonlenmez_oturumsuz(client):
    for yol in API_YOK:
        r = client.get(yol, follow_redirects=False)
        assert r.status_code in (401, 404), yol
        assert "location" not in r.headers, yol
        assert r.headers["content-type"].startswith("application/json"), yol
    assert client.get("/api/auth/me", follow_redirects=False).status_code == 401


def test_api_asla_yonlenmez_oturumlu(admin_client):
    for yol in API_YOK:
        r = admin_client.get(yol, follow_redirects=False)
        assert r.status_code == 404, yol
        assert "location" not in r.headers, yol
        assert r.headers["content-type"].startswith("application/json"), yol
    # gerçek API uçları etkilenmez
    assert admin_client.get("/api/auth/me").status_code == 200


def test_static_klasoru_ve_mount_yok():
    import os
    assert not hasattr(main, "STATIC_DIR")
    assert not os.path.exists(os.path.join(os.path.dirname(main.__file__), "..", "static"))
    assert not any(getattr(r, "path", "") == "/static" for r in main.app.routes)


def test_app_derleme_varken_index_varlik_ve_spa_donusu(client, tmp_path, monkeypatch):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><div id=root>REACT</div>", encoding="utf-8")
    (dist / "assets" / "app-1.js").write_text("console.log(1)", encoding="utf-8")
    (tmp_path / "gizli.txt").write_text("GIZLI", encoding="utf-8")
    monkeypatch.setattr(main, "WEB_DIST", str(dist))

    for yol in ("/app", "/app/", "/app/ozet", "/app/siparisler?firma=3&yil=2026"):
        r = client.get(yol)
        assert r.status_code == 200, yol
        assert "REACT" in r.text, yol

    r = client.get("/app/assets/app-1.js")
    assert r.status_code == 200 and "console.log" in r.text
    assert client.get("/app/assets/yok.js").status_code == 404

    # dist dışına kaçış yok
    for yol in ("/app/../gizli.txt", "/app/%2e%2e/gizli.txt", "/app/..%2fgizli.txt"):
        r = client.get(yol)
        assert "GIZLI" not in r.text, yol

    # /api hâlâ API — SPA'ya düşmez
    assert client.get("/api/auth/me").status_code == 401
