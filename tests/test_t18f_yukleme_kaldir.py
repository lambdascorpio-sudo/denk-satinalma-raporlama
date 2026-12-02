"""Tur 18F — içe aktarmada dosya kaldırma: önizleme belirteci (16F yükleme önbelleği) serbest bırakılır. UYDURMA veri.

DELETE /api/import/yukleme/{belirtec}: yalnız yükleyen kullanıcı kaldırır; kaldırılan belirteç önbellekten düşer (bellek
beklemez, sonraki önizleme 410). Başkasının belirteci ile olmayan belirteç AYNI yanıtı alır (404) — varlık sızdırılmaz,
başkasının belirteci yerinde kalır."""
import sqlite3

import pytest

from app.routers import import_ as R

SATIRLAR = [
    ["Siparis No", "Tedarikci", "Tutar"],
    ["S-100", "Uyd Tedarik A.S.", "62,50"],
    ["S-101", "Uyd Yapi Ltd.", "30,00"],
]


def _csv(rows):
    return "\n".join(",".join(f'"{v}"' for v in r) for r in rows).encode("utf-8")


@pytest.fixture(autouse=True)
def _bos_onbellek():
    R._ONBELLEK.bosalt()
    yield
    R._ONBELLEK.bosalt()


def _yukle(client, ad="e.csv"):
    r = client.post("/api/import/preview", files={"file": (ad, _csv(SATIRLAR))}, data={"otomatik_baslik": "true"})
    assert r.status_code == 200, r.text
    return r.json()["yukleme_belirteci"]


def _bekleyen():
    return set(R._ONBELLEK._d)


def test_sahibi_kaldirir_onbellekten_duser_sonraki_onizleme_410(admin_client):
    tok = _yukle(admin_client)
    diger = _yukle(admin_client, "f.csv")
    assert _bekleyen() == {tok, diger}
    r = admin_client.delete(f"/api/import/yukleme/{tok}")
    assert r.status_code == 200, r.text
    assert r.json() == {"kaldirildi": True}
    assert _bekleyen() == {diger}                      # yalnız kaldırılan düştü
    assert admin_client.post("/api/import/preview", data={"yukleme": tok, "otomatik_baslik": "true"}).status_code == 410
    # ikinci kez: artık yok → 404 (kaldırma tekrarlanabilir, yan etkisiz)
    assert admin_client.delete(f"/api/import/yukleme/{tok}").status_code == 404
    assert admin_client.post("/api/import/preview", data={"yukleme": diger, "otomatik_baslik": "true"}).status_code == 200


def test_olmayan_belirtec_404(admin_client):
    r = admin_client.delete("/api/import/yukleme/uyd-olmayan-belirtec")
    assert r.status_code == 404
    assert "bulunamadı" in r.json()["detail"]


def test_baskasinin_belirteci_404_ayni_yanit_ve_yerinde_kalir(admin_client, db_path):
    from fastapi.testclient import TestClient
    from app.auth import hash_password
    from app.main import app
    tok = _yukle(admin_client)
    salt, h = hash_password("Uyd-Baska-2026")
    con = sqlite3.connect(db_path)
    con.execute("INSERT INTO users(username, password_hash, salt, role, must_change_password) VALUES('uyd_admin2',?,?,'admin',0)",
                (h, salt))
    con.commit()
    con.close()
    with TestClient(app) as baska:
        assert baska.post("/api/auth/login", json={"username": "uyd_admin2", "password": "Uyd-Baska-2026"}).status_code == 200
        r_baska = baska.delete(f"/api/import/yukleme/{tok}")
        r_yok = baska.delete("/api/import/yukleme/uyd-olmayan-belirtec")
    assert r_baska.status_code == 404
    assert r_baska.json() == r_yok.json()             # varlık sızmaz: olmayanla birebir aynı yanıt
    assert _bekleyen() == {tok}                         # başkası kaldıramadı
    assert admin_client.post("/api/import/preview", data={"yukleme": tok, "otomatik_baslik": "true"}).status_code == 200


def test_yonetici_olmayan_kaldiramaz(client):
    r = client.delete("/api/import/yukleme/uyd-herhangi")
    assert r.status_code in (401, 403)
