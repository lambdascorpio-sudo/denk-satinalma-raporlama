"""
Tur 18E6 — son düzeltme pası (sunucu). Veri uydurma (14B ve 17J tohumları yeniden kullanılır).
- Seçim SÜZGEÇTEN BAĞIMSIZ (18E2 KAPI kararı) analiz uçlarında ve Toplu analizde de: yıl/firma/alan süzgeci seçimi
  daraltmaz; yalnız seçim + firma/sütun yetkisi. Toplu analiz sayıları seçili N ile tutarlı; süzgeç dışı = yalnız bilgi.
- GET /api/orders/{id}/process talep tarihi / talep eden liste + çekmeceyle (T17J/T17K) AYNI türetmeden; sızma yok.
- Oturum yoklaması: /api/auth/me?yokla=1 oturum yokken 200 {"girisli": false}; /me (yoklamasız) 401 sözleşmesi aynı.
"""
from fastapi.testclient import TestClient

from tests.test_t14b_karsilastir_secim import A, B, _izleyici as izleyici_14b, api  # noqa: F401 (fikstür)
from tests.test_t17j_talep_turetme import _cekmece, _izleyici as izleyici_17j, kur  # noqa: F401 (fikstür)


def _analiz(c, **q):
    r = c.get("/api/secim/analiz", params=q)
    assert r.status_code == 200, r.text
    return r.json()


# ── Madde 2: Toplu analiz seçimi süzgeçten bağımsız ──────────────────────────────────────────────────────────
def test_toplu_analiz_sayilari_secili_n_ile_tutarli_suzgecten_bagimsiz(api):
    tum = _analiz(api, tur="tedarikci", id=[1, 2])
    for suzgec in ({"year": 2024}, {"company_id": B}, {"year": 2019}):
        s = _analiz(api, tur="tedarikci", id=[1, 2], **suzgec)
        assert s["ozet"] == tum["ozet"], suzgec           # süzgeç seçimi DARALTMAZ
        assert s["ozet"]["tedarikci"] == 2                # seçili N = 2 tedarikçi
    o = tum["ozet"]
    assert (o["siparis"], o["kalem"]) == (5, 7)           # S-1..S-5 (2024 dahil), kalem 1..7
    assert o["harcama_try"] == 100 + 50 + 120 + 50 + 110 + 20 * 40 + 99
    # süzgeç dışı sayacı yalnız bilgi: 2024'te yalnız tedarikçi 1'in kaydı var
    k = _analiz(api, tur="tedarikci", id=[1, 2], year=2024)["kapsam"]
    assert (k["secilen"], k["gorunen"], k["suzgecte"], k["suzgec_disi"]) == (2, 2, 1, 1)
    assert k["suzgec_disi_ids"] == [2] and "bağımsız" in k["not"]


def test_toplu_analiz_genel_kiyas_suzgecli_kalir(api):
    s = _analiz(api, tur="tedarikci", id=[1], year=2024)
    assert s["genel"]["kalem"] == 1                       # pano geneli: yalnız 2024 kalemi (S-5)
    assert s["ozet"]["kalem"] == 4                        # seçim: tedarikçi 1'in tüm kalemleri (1, 2, 5, 7)


def test_toplu_analiz_yetkiyi_gevsetmez(api):
    iz = izleyici_14b(api, "kurgu_izle_e6", [A])
    s = _analiz(iz, tur="tedarikci", id=[1, 3], year=2019)
    assert s["kapsam"]["bulunamayan"] == 1 and s["ozet"]["tedarikci"] == 1 and "777777" not in str(s)


def test_analiz_uclari_secim_suzgecle_kesismez(api):
    q = {"secim": "tedarikci:2"}
    tek = api.get("/api/analytics/kpis", params=q).json()
    for suzgec in ({"year": 2024}, {"company_id": B}):
        d = api.get("/api/analytics/kpis", params={**q, **suzgec}).json()
        assert d["total_spend"] == tek["total_spend"] and d["total_spend"], suzgec
    # sipariş listesi (18E2) ile aynı küme
    assert api.get("/api/orders/", params={**q, "year": 2019}).json()["total"] == 2
    # seçimsiz süzgeç eskisi gibi
    assert api.get("/api/analytics/kpis", params={"year": 2019}).json()["total_spend"] in (0, None)


def test_analiz_ucu_secim_yetkisiz_firmayi_gostermez(api):
    iz = izleyici_14b(api, "kurgu_izle_e6b", [A])
    r = iz.get("/api/analytics/kpis", params={"secim": "tedarikci:3", "year": 2019})
    assert r.status_code == 200 and "777777" not in r.text


def test_po_filter_secimde_yil_firma_alan_yok_yetki_var():
    from app.filters import Secim, po_filter
    sql, p = po_filter(2024, 5, izinli={1}, sutun=(), secim=Secim("siparis", (9,)))
    assert "strftime" not in sql and "company_id = ?" not in sql      # süzgeç yok
    assert "company_id IN" in sql and 1 in p and "po.id IN" in sql    # yetki + seçim var
    sql, _ = po_filter(2024, 5, izinli={1}, sutun=(), secim=Secim("siparis", (9,)), alias="q")
    assert "strftime" in sql                                            # seçim yalnız `po` takma adında


# ── Madde 4: /process talep alanları türetilmiş, sızma yok ──────────────────────────────────────────────────
def _surec(c, oid):
    r = c.get(f"/api/orders/{oid}/process")
    assert r.status_code == 200, r.text
    o = r.json()["order"]
    return o["request_date"], o["requestor"]


def test_process_talep_alanlari_cekmece_ile_ayni(kur):
    assert _surec(kur, 1) == ("2026-01-20", "Uyd Kisi B")     # dosyada yok → talep dökümü
    assert _surec(kur, 2) == ("2026-02-01", "Uyd Kisi D")     # dosya değeri kazanır
    assert _surec(kur, 3) == (None, None)                     # boşluk + başka firmanın talebi
    assert _surec(kur, 4) == (None, None)
    assert all(_surec(kur, i) == _cekmece(kur, i) for i in (1, 2, 3, 4))


def test_process_sutun_kurali_altinda_turetilmis_deger_sizmaz(kapali_tablolar, kur, db_path):
    # Tur 49-Y2 (karar C): kural artık teklif/talebi kapatmaz; bu test Tur 5 F kapsam dışı makinesini KAPALI tablo
    # kipinde (conftest.kapali_tablolar — tabloyu kapatan kural) bilerek sınar.
    import sqlite3
    c0 = sqlite3.connect(db_path)
    c0.execute("UPDATE purchase_orders SET order_type='PO001'")
    c0.commit()
    c0.close()
    c = izleyici_17j(kur, [{"field": "evrak_tipi", "values": ["PO001"]}])
    assert _surec(c, 1) == (None, None) == _cekmece(c, 1)
    assert _surec(c, 2) == ("2026-02-01", "Uyd Kisi D")
    metin = c.get("/api/orders/1/process").text
    assert "Uyd Kisi B" not in metin and "2026-01-20" not in metin


# ── Madde 5: oturum yoklaması ────────────────────────────────────────────────────────────────────────────────
def test_me_yoklama_oturumsuz_200_girisli_false_baska_bilgi_yok(client):
    from app.main import app
    anonim = TestClient(app)
    r = anonim.get("/api/auth/me", params={"yokla": 1})
    assert r.status_code == 200 and r.json() == {"girisli": False}
    anonim.cookies.set("session_token", "gecersiz-belirtec")
    r = anonim.get("/api/auth/me", params={"yokla": 1})
    assert r.status_code == 200 and r.json() == {"girisli": False}


def test_me_yoklamasiz_401_sozlesmesi_ve_veri_ucu_kapisi_aynen(client):
    from app.main import app
    anonim = TestClient(app)
    assert anonim.get("/api/auth/me").status_code == 401
    assert anonim.get("/api/orders/", params={"yokla": 1}).status_code == 401      # yalnız /me yumuşar
    assert anonim.get("/api/analytics/kpis", params={"yokla": 1}).status_code == 401


def test_me_yoklama_girisli_yanit_yoklamasizla_ayni(admin_client):
    assert admin_client.get("/api/auth/me", params={"yokla": 1}).json() == admin_client.get("/api/auth/me").json()


def test_me_yoklama_sifre_kapisindaki_hesap_kisitli_kalir(admin_client):
    from app.main import app
    r = admin_client.post("/api/auth/users", json={"username": "e6_yeni", "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200, r.text
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"username": "e6_yeni", "password": "Gecici-1234"}).status_code == 200
    y, m = c.get("/api/auth/me", params={"yokla": 1}).json(), c.get("/api/auth/me").json()
    assert y == m and y["must_change_password"] is True and y["firmalar"] == []
    assert c.get("/api/orders/", params={"yokla": 1}).status_code == 403
