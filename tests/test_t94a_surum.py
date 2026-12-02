"""Tur 94-A: tek sürüm kaynağı (app/surum.py), GET /api/surum ve açık kaynak bileşen listesinin güncelliği."""
import json
import os
import re

from app import surum as S

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_surum_oturumsuz_401(client):
    assert client.get("/api/surum").status_code == 401


def test_surum_gecici_sifreyle_kapali(client):
    """Kırmızı çizgi 4: varsayılan şifreyle (değiştirilmeden) uç açılmaz."""
    assert client.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).status_code == 200
    assert client.get("/api/surum").status_code == 403


def test_surum_oturumlu_ad_ve_surum(admin_client, tmp_path, monkeypatch):
    monkeypatch.setattr(S, "SURUM_DOSYASI", str(tmp_path / "SURUM.txt"))
    r = admin_client.get("/api/surum")
    assert r.status_code == 200
    assert r.json() == {"ad": "Denk Satınalma Raporlama", "surum": S.SURUM, "kaynak_sha": None}


def test_kaynak_sha_surum_txt_den(tmp_path):
    p = tmp_path / "SURUM.txt"
    p.write_text("\n  87142c35abc  \nikinci\n", encoding="utf-8")
    assert S.kaynak_sha(str(p)) == "87142c35abc"
    p.write_text("   \n", encoding="utf-8")
    assert S.kaynak_sha(str(p)) is None
    assert S.kaynak_sha(str(tmp_path / "yok.txt")) is None


def test_surum_tek_kaynak():
    from app.main import app
    assert app.title == S.URUN_ADI and app.version == S.SURUM
    with open(os.path.join(KOK, "web", "package.json"), encoding="utf-8") as f:
        assert json.load(f)["version"] == S.SURUM
    with open(os.path.join(KOK, "web", "src", "urun.ts"), encoding="utf-8") as f:
        ts = f.read()
    assert f"URUN_KISA = '{S.URUN_KISA}'" in ts
    assert f"ad: '{S.GELISTIREN}'" in ts
    assert S.URUN_ADI == S.URUN_KISA + " " + re.search(r"URUN_ALT = '([^']+)'", ts).group(1)


def _normal(ad):
    return re.sub(r"[-_.]+", "_", ad).lower()


def test_acik_kaynak_listesi_guncel():
    """web/public/ucuncu-taraf.json = requirements.txt + web/package.json dependencies (ad + sürüm birebir). Bağımlılık
    değişip liste yeniden üretilmezse (python scripts/ucuncu_taraf.py) bu test kırmızı olur."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("ucuncu_taraf", os.path.join(KOK, "scripts", "ucuncu_taraf.py"))
    U = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(U)
    with open(os.path.join(KOK, "web", "public", "ucuncu-taraf.json"), encoding="utf-8") as f:
        liste = json.load(f)
    assert all(x["lisans"] and x["surum"] for x in liste)
    py = {_normal(x["ad"]): x["surum"] for x in liste if x["tur"] == "python"}
    assert py == {_normal(ad): s for ad, s in U.gereksinimler(os.path.join(KOK, "requirements.txt"))}
    with open(os.path.join(KOK, "web", "package.json"), encoding="utf-8") as f:
        bag = json.load(f)["dependencies"]
    web = {x["ad"]: x["surum"] for x in liste if x["tur"] == "web"}
    assert web == {ad: re.sub(r"^[\^~]", "", s) for ad, s in bag.items()}
