"""Tur 68-A: yerel ağ gecikmesi — yanıt sıkıştırma (gzip), derlenmiş statik dosyalara uzun önbellek, içe aktarma
uygulamasının olay döngüsünü kilitlememesi. Ölçüm: iç kayıt."""
import os
import threading

import app.main as main_mod
from app.routers import import_ as import_mod

GZIP = {"Accept-Encoding": "gzip"}


def _dist(tmp_path, monkeypatch):
    d = tmp_path / "dist"
    (d / "assets").mkdir(parents=True)
    (d / "index.html").write_text("<!doctype html><title>t</title>" + "<!-- dolgu -->" * 200, encoding="utf-8")
    (d / "assets" / "index-AbC123xy.js").write_text("console.log('denk');\n" * 500, encoding="utf-8")
    (d / "assets" / "yazi-Q1w2e3r4.woff2").write_bytes(os.urandom(4096))
    (d / "sw.js").write_text("self.addEventListener('fetch',()=>{});\n" * 100, encoding="utf-8")
    monkeypatch.setattr(main_mod, "WEB_DIST", str(d))
    return d


# ── Sıkıştırma ───────────────────────────────────────────────────────────────

def test_buyuk_json_gzip_ve_guvenlik_basliklari_korunur(client):
    r = client.get("/openapi.json", headers=GZIP)       # yerel profilde açık, birkaç yüz KB JSON
    assert r.status_code == 200
    assert r.headers.get("content-encoding") == "gzip"
    assert "Accept-Encoding" in r.headers.get("vary", "")
    assert r.headers.get_list("content-security-policy") == [main_mod.CSP]
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.json()["info"]["title"]                    # istemci açtığında gövde sağlam


def test_kucuk_yanit_sikistirilmaz(client):
    r = client.get("/api/orders/", headers=GZIP)        # oturumsuz → 401, birkaç bayt
    assert r.status_code == 401
    assert len(r.content) < main_mod.SIKISTIRMA_ESIGI
    assert "content-encoding" not in r.headers


def test_istemci_istemezse_sikistirilmaz(client):
    r = client.get("/openapi.json", headers={"Accept-Encoding": "identity"})
    assert r.status_code == 200
    assert "content-encoding" not in r.headers


def test_xlsx_sikistirilmaz(admin_client):
    r = admin_client.get("/api/export/orders.xlsx", headers=GZIP)
    assert r.status_code == 200
    assert len(r.content) > main_mod.SIKISTIRMA_ESIGI
    assert "content-encoding" not in r.headers
    assert r.content[:2] == b"PK"


# ── Statik önbellek ──────────────────────────────────────────────────────────

def test_assets_uzun_onbellek_ve_gzip(client, tmp_path, monkeypatch):
    _dist(tmp_path, monkeypatch)
    r = client.get("/app/assets/index-AbC123xy.js", headers=GZIP)
    assert r.status_code == 200
    assert r.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert r.headers.get("content-encoding") == "gzip"
    assert r.text.startswith("console.log('denk');")


def test_yazi_tipi_turu_dogru_ve_sikistirilmaz(client, tmp_path, monkeypatch):
    _dist(tmp_path, monkeypatch)
    r = client.get("/app/assets/yazi-Q1w2e3r4.woff2", headers=GZIP)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("font/woff2")
    assert "content-encoding" not in r.headers
    assert r.headers["cache-control"] == "public, max-age=31536000, immutable"


def test_index_ve_kok_dosyalar_uzun_onbellege_girmez(client, tmp_path, monkeypatch):
    _dist(tmp_path, monkeypatch)
    for yol in ("/app", "/app/ozet", "/app/assets-degil/x"):
        r = client.get(yol, headers=GZIP)
        assert r.status_code == 200, yol
        assert r.headers["cache-control"] == "no-cache", yol
    r = client.get("/app/sw.js", headers=GZIP)          # özetsiz ad: servis çalışanı güncellemesi gecikmesin
    assert r.status_code == 200
    assert "immutable" not in r.headers.get("cache-control", "")


def test_kismi_yanit_sikistirilmaz(client, tmp_path, monkeypatch):
    _dist(tmp_path, monkeypatch)
    # aralık eşikten (1 KB) BÜYÜK olmalı: küçük aralık muafiyetsiz de sıkıştırılmaz (denetim 68-A: sahte yeşildi)
    r = client.get("/app/assets/index-AbC123xy.js", headers={**GZIP, "Range": "bytes=0-4999"})
    assert r.status_code == 206
    assert "content-encoding" not in r.headers
    assert len(r.content) == 5000


# ── Eşzamanlılık: içe aktarma uygulaması olay döngüsünde koşmaz ───────────────

def test_ice_aktarma_uygulamasi_is_parcaciginda(admin_client, monkeypatch):
    gorulen = {}
    ana = threading.current_thread().name

    def sahte(request, user, **kw):
        gorulen["is_parcacigi"] = threading.current_thread().name
        return {"ok": True}

    monkeypatch.setattr(import_mod, "dosya_uygula", sahte)
    r = admin_client.post("/api/import/apply",
                          files={"file": ("v.xlsx", b"PK\x03\x04", "application/octet-stream")},
                          data={"data_type": "orders", "mapping_json": "{\"order_no\": 0}", "dry_run": "true"})
    assert r.status_code == 200, r.text
    # TestClient uygulamayı kendi olay döngüsü iş parçacığında koşar; uç iş parçacığı havuzundaysa ad farklıdır
    assert "AnyIO worker" in gorulen["is_parcacigi"], (ana, gorulen)


def test_esanli_iki_uygulama_siraya_girer(monkeypatch):
    # denetim 68-A: iş parçacığına geçince iki uygulama paralel yazıp SQLite kilidine takılabilirdi → sıraya girer
    import threading as th
    import time as tm
    ic, en_cok = [0], [0]

    def govde(*a, **k):
        ic[0] += 1
        en_cok[0] = max(en_cok[0], ic[0])
        tm.sleep(0.05)
        ic[0] -= 1
        return {}
    monkeypatch.setattr(import_mod, "_dosya_uygula_govde", govde)
    is_ler = [th.Thread(target=import_mod.dosya_uygula, args=(None, None)) for _ in range(4)]
    for t in is_ler:
        t.start()
    for t in is_ler:
        t.join()
    assert en_cok[0] == 1
