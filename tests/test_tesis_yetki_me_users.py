"""Tur 77 P4: /api/auth/me ve /api/auth/users tesis kapsamı (kısıtlı, kapı kapalı, yönetici), profil özet sayısı ve düzenleyici
kapısı. Veri uydurma (tohum `tests/test_tesis_yetki_cekirdek.py`: A firmasında A1, A2; B firmasında B1)."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from tests.test_firma_yetki_detektor import A, B, _giris, _izleyici_ac
from tests.test_tesis_yetki_cekirdek import A1, A2, B1, _govde, _kisitli, _profil_id, api  # noqa: F401 (api: fikstür)

ETIKET_A1 = {"tesis_id": A1, "company_id": A, "tesis": "A01 / 01 - TESISA1ADI"}
ETIKET_A2 = {"tesis_id": A2, "company_id": A, "tesis": "A01 / 02 - TESISA2ADI"}
ETIKET_B1 = {"tesis_id": B1, "company_id": B, "tesis": "B02 / 01 - TESISB1ADI"}


def _kapi_kapat(db_path):
    c = sqlite3.connect(db_path)
    c.execute("UPDATE settings SET value = 'kapali' WHERE key = 'tesis_boyutu'")
    c.commit()
    c.close()


def _kullanici(admin, uid):
    return next(u for u in admin.get("/api/auth/users").json() if u["id"] == uid)


# ── Kısıtlı ──────────────────────────────────────────────────────

def test_me_kisitli_yalniz_kendi_tesisi(api):  # noqa: F811
    iz, _, _ = _kisitli(api, "p4kisitli", [A], tesisler=[A1])
    r = iz.get("/api/auth/me")
    assert r.status_code == 200, r.text
    me = r.json()
    assert me["tum_tesisler"] is False and me["tesisler"] == [ETIKET_A1]
    assert me["tesis_sayisi"] == 1 and me["tesis_atanmamis"] is False
    assert me["kapsam"]["tum_tesisler"] is False and me["kapsam"]["tesisler"] == [ETIKET_A1]
    # Kendi firmasındaki öteki tesisin ve başka firmanın tesisinin adı yanıtın HİÇBİR yerinde yok
    assert "TESISA2ADI" not in r.text and "TESISB1ADI" not in r.text


def test_users_kisitli_satiri_etiketli_yonetici_satiri_tum(api):  # noqa: F811
    _, uid, _ = _kisitli(api, "p4liste", [A], tesisler=[A1], tesis_firmalari=[{"company_id": A, "atanmamis": True}])
    u = _kullanici(api, uid)
    assert u["tum_tesisler"] is False and u["tesisler"] == [ETIKET_A1]
    assert u["tesis_sayisi"] == 1 and u["tesis_atanmamis"] is True
    yonetici = next(x for x in api.get("/api/auth/users").json() if x["profil"]["yonetici"])
    assert yonetici["tum_tesisler"] is True and yonetici["tesisler"] == [] and yonetici["tesis_sayisi"] is None


def test_firma_tumu_satiri_firmanin_tesislerini_verir_baska_firmayi_vermez(api):  # noqa: F811
    iz, _, _ = _kisitli(api, "p4firmatum", [A], tesisler=[], tesis_firmalari=[{"company_id": A, "tum": True}])
    me = iz.get("/api/auth/me").json()
    assert me["tesisler"] == [ETIKET_A1, ETIKET_A2] and me["tesis_sayisi"] == 2 and me["tesis_atanmamis"] is True
    assert ETIKET_B1 not in me["tesisler"]


def test_bos_kisit_hicbir_tesis_null_degil_sifir(api):  # noqa: F811
    iz, _, _ = _kisitli(api, "p4bos", [A], tesisler=[])
    me = iz.get("/api/auth/me").json()
    assert me["tum_tesisler"] is False and me["tesisler"] == [] and me["tesis_sayisi"] == 0


def test_tum_tesis_kisitsiz_firma_kisitli_kullanici_tesis_adi_gormez(api):  # noqa: F811
    uid = _izleyici_ac(api, "p4tumtesis", [A])
    iz = TestClient(api.app)
    _giris(iz, "p4tumtesis", "Gecici-1234", "Kisitli-Sifre-2026")
    r = iz.get("/api/auth/me")
    me = r.json()
    assert me["tum_tesisler"] is True and me["tesisler"] == [] and me["tesis_sayisi"] is None
    assert "TESIS" not in r.text
    assert _kullanici(api, uid)["tum_tesisler"] is True


# ── Yönetici ─────────────────────────────────────────────────────

def test_me_yonetici_tum_tesis(api):  # noqa: F811
    r = api.get("/api/auth/me")
    me = r.json()
    assert me["tum_tesisler"] is True and me["tesisler"] == [] and me["tesis_sayisi"] is None
    assert me["kapsam"]["tum_tesisler"] is True and me["kapsam"]["tesisler"] == []


# ── Kapı kapalı ──────────────────────────────────────────────────

def test_kapi_kapali_etiket_yok_kisit_gercegi_kalir(api, db_path):  # noqa: F811
    iz, uid, _ = _kisitli(api, "p4kapi", [A], tesisler=[A1])
    _kapi_kapat(db_path)
    r = iz.get("/api/auth/me")
    me = r.json()
    assert me["tum_tesisler"] is False and me["tesisler"] == [] and me["tesis_sayisi"] == 1
    assert "TESIS" not in r.text
    u = _kullanici(api, uid)
    assert u["tum_tesisler"] is False and u["tesisler"] == [] and u["tesis_sayisi"] == 1


def test_kapi_kapali_yonetici_yine_tum(api, db_path):  # noqa: F811
    _kapi_kapat(db_path)
    me = api.get("/api/auth/me").json()
    assert me["tum_tesisler"] is True and me["tesisler"] == [] and me["tesis_sayisi"] is None


def test_kapi_duzenleyici_katalogu(api, db_path):  # noqa: F811
    assert api.get("/api/auth/ekranlar").json()["tesis_boyut_acik"] is True
    iz, _, _ = _kisitli(api, "p4katalog", [A], tesisler=[A1])
    assert iz.get("/api/auth/ekranlar").json()["tesis_boyut_acik"] is False   # düzenleyici yalnız Yönetici'nin
    _kapi_kapat(db_path)
    assert api.get("/api/auth/ekranlar").json()["tesis_boyut_acik"] is False


# ── Kırmızı çizgi 4 ve profil özeti ──────────────────────────────

def test_sifre_degistirmesi_gereken_hesap_tesis_gormez(api):  # noqa: F811
    uid = _izleyici_ac(api, "p4sifre", [A])
    pid = _profil_id(api, uid)
    assert api.put(f"/api/auth/profiller/{pid}", json=_govde(api, pid, tum_tesisler=False, tesisler=[A1])).status_code == 200
    taze = TestClient(api.app)
    _giris(taze, "p4sifre", "Gecici-1234", None)         # geçici şifre değiştirilmedi
    r = taze.get("/api/auth/me")
    me = r.json()
    assert me["must_change_password"] is True
    assert me["tum_tesisler"] is False and me["tesisler"] == []
    assert "TESIS" not in r.text


def test_profil_ozet_sayisi_derlenmis_kapsamdan(api):  # noqa: F811
    _, _, pid = _kisitli(api, "p4ozet", [A], tesisler=[A1], tesis_firmalari=[{"company_id": A, "atanmamis": True}])
    p = api.get(f"/api/auth/profiller/{pid}").json()
    assert p["tesis_sayisi"] == 1 and p["tesis_atanmamis"] is True
    # Firma çıkarılınca eski satır etkisiz: kayıtlı ayar durur, özet sayısı genişlemez
    r = api.put(f"/api/auth/profiller/{pid}", json={**_govde(api, pid), "firmalar": [B]})
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["tum_tesisler"] is False and p["tesis_sayisi"] == 0 and p["tesis_atanmamis"] is False


@pytest.mark.parametrize("uc", ["/api/auth/me", "/api/auth/users", "/api/auth/profiller"])
def test_kisitsiz_kurulumda_tesis_alani_ek_sorgu_hatasi_yok(api, uc):  # noqa: F811
    assert api.get(uc).status_code == 200


def test_kapsam_kisitli_tum_firmali_tesis_kisitli_kullaniciyi_sayar(api):  # noqa: F811
    iz, _, pid = _kisitli(api, "p4tumfirma", [A], tesisler=[A1])
    r = api.put(f"/api/auth/profiller/{pid}", json={**_govde(api, pid), "tum_firmalar": True, "firmalar": []})
    assert r.status_code == 200, r.text
    me = iz.get("/api/auth/me").json()
    assert me["kapsam"]["tum_firmalar"] is True and me["kapsam"]["tum_siparis_tipleri"] is True
    assert me["veri_yetkisi"] == [] and me["tum_tesisler"] is False and me["tesis_sayisi"] == 1
    assert me["kapsam_kisitli"] is True
    assert api.get("/api/auth/me").json()["kapsam_kisitli"] is False    # Yönetici: tüm tesis, kısıt yok


def test_profil_tesisleri_sunucu_etiketi_tasir_ad_kalir(api):  # noqa: F811
    _, _, pid = _kisitli(api, "p4etiket", [A], tesisler=[A1])
    t = api.get(f"/api/auth/profiller/{pid}").json()["tesisler"]
    assert [x["tesis"] for x in t] == [ETIKET_A1["tesis"]]
    assert t[0]["id"] == t[0]["tesis_id"] == A1 and t[0]["company_id"] == A and t[0]["ad"]


def test_profil_tesisleri_kapi_kapali_etiket_yok_ad_kalir(api, db_path):  # noqa: F811
    _, _, pid = _kisitli(api, "p4etiketkapi", [A], tesisler=[A1])
    _kapi_kapat(db_path)
    t = api.get(f"/api/auth/profiller/{pid}").json()["tesisler"]
    assert len(t) == 1 and t[0]["tesis"] is None and t[0]["ad"]
