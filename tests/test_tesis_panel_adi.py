"""Tur 77: `GET/PUT /api/settings/tesisler`, tesis panel adı. Öncelik panel > döküm açıklaması > kod. Tüm veri UYDURMA."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import database
from app.yetki_profili import ESLEME
from tests.test_firma_yetki_detektor import _giris, _izleyici_ac
from tests.test_t47l_sayfa_ekran_detektor import IKINCIL
from tests.test_tesis_cekirdek import SIPARIS_BASLIK, SIPARIS_TESISLI_ESLEME, TALEP_BASLIK, TALEP_ESLEME, TESIS_BASLIK, _s, _sor, _yukle

URL = "/api/settings/tesisler"


@pytest.fixture
def ortam(admin_client):
    _yukle(admin_client, [_s("S-1", "A01", "U1", "01", "Örnek Tesis"), _s("S-2", "A01", "U2", "02", "")],
           SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    return admin_client


def _tesis(c, kod):
    return next(t for t in c.get(URL).json()["tesisler"] if t["tesis_kodu"] == kod)


def _denetim(db_path):
    k = sqlite3.connect(db_path)
    try:
        return k.execute("SELECT action FROM audit_log WHERE target = 'tesis' AND ok = 1 ORDER BY id").fetchall()
    finally:
        k.close()


def test_liste_ad_onceligi_dokum_sonra_kod_etiket_ve_basis(ortam):
    r = ortam.get(URL)
    assert r.status_code == 200, r.text
    j = r.json()
    birinci, ikinci = j["tesisler"]
    assert (birinci["tesis_kodu"], birinci["aciklama"], birinci["ad_panel"], birinci["name"], birinci["etiket"]) == (
        "01", "Örnek Tesis", None, "Örnek Tesis", "A01 / 01 - Örnek Tesis")
    assert (ikinci["tesis_kodu"], ikinci["aciklama"], ikinci["ad_panel"], ikinci["name"], ikinci["etiket"]) == (
        "02", None, None, "02", "A01 / 02")
    assert birinci["company_code"] == "A01"
    assert j["basis"]["kayit"] == 2 and j["basis"]["turetilmis"] == {"talep": 0, "teklif": 0} and j["basis"]["rule"]


def test_tesis_yokken_bos_liste_veri_yok_der(admin_client):
    j = admin_client.get(URL).json()
    assert j["tesisler"] == [] and j["basis"]["kayit"] == 0


def test_basis_turetilmis_sayisini_ayri_soyler(ortam):
    ortam_satir = _s("S-3", "A01", "U1", "01", "Örnek Tesis")
    _yukle(ortam, [ortam_satir], SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    _yukle(ortam, [["T-1", "A01", "U1", "Uyd Urun U1", "2", "ADET", "01", ""]], TALEP_BASLIK + TESIS_BASLIK,
           dict(TALEP_ESLEME, tesis_kodu=6, tesis_aciklamasi=7), data_type="requisitions")
    assert ortam.get(URL).json()["basis"]["turetilmis"] == {"talep": 0, "teklif": 0}     # dosyadan gelen sayılmaz


def test_panel_adi_yazilir_kod_degismez_gorunume_gecer_denetim_yazilir(ortam, db_path):
    tid = _tesis(ortam, "01")["tesis_id"]
    r = ortam.put(f"{URL}/{tid}", json={"ad_panel": "  Uyd Panel Adı  "})
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["ad_panel"], j["name"], j["tesis_kodu"], j["aciklama"], j["etiket"]) == (
        "Uyd Panel Adı", "Uyd Panel Adı", "01", "Örnek Tesis", "A01 / 01 - Uyd Panel Adı")
    assert _tesis(ortam, "01")["name"] == "Uyd Panel Adı"
    c = database.get_db()
    try:
        assert c.execute("SELECT name FROM tesisler WHERE id = ?", (tid,)).fetchone()[0] == "Uyd Panel Adı"
    finally:
        c.close()
    assert _denetim(db_path) == [("sozluk_kaydet",)]


@pytest.mark.parametrize("bos", ["", "   ", None])
def test_bos_panel_adi_temizler_dokum_acikla_masina_doner(ortam, db_path, bos):
    tid = _tesis(ortam, "01")["tesis_id"]
    assert ortam.put(f"{URL}/{tid}", json={"ad_panel": "Uyd Panel"}).status_code == 200
    r = ortam.put(f"{URL}/{tid}", json={"ad_panel": bos})
    assert r.status_code == 200, r.text
    assert r.json()["ad_panel"] is None and r.json()["name"] == "Örnek Tesis"
    assert _sor(db_path, "SELECT ad_panel FROM tesisler WHERE id = ?", tid) == [(None,)]
    assert _denetim(db_path) == [("sozluk_kaydet",), ("sozluk_sil",)]


def test_acik_lamasiz_tesiste_panel_temizlenince_koda_doner(ortam):
    tid = _tesis(ortam, "02")["tesis_id"]
    assert ortam.put(f"{URL}/{tid}", json={"ad_panel": "Uyd Panel"}).json()["name"] == "Uyd Panel"
    assert ortam.put(f"{URL}/{tid}", json={"ad_panel": ""}).json()["name"] == "02"


def test_yeniden_yukleme_panel_adini_ezmez_aciklama_guncellenir(ortam, db_path):
    tid = _tesis(ortam, "01")["tesis_id"]
    ortam.put(f"{URL}/{tid}", json={"ad_panel": "Uyd Panel"})
    _yukle(ortam, [_s("S-1", "A01", "U1", "01", "Yeni Döküm Adı")], SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    assert _sor(db_path, "SELECT ad_panel, aciklama FROM tesisler WHERE id = ?", tid) == [("Uyd Panel", "Yeni Döküm Adı")]
    assert _tesis(ortam, "01")["name"] == "Uyd Panel"


@pytest.mark.parametrize("govde", [{}, {"ad_panel": 5}, {"ad_panel": ["a"]}, {"ad_panel": "x" * 121}, {"ad_panel": "a" + chr(1) + "b"}])
def test_gecersiz_govde_400_yazmaz(ortam, db_path, govde):
    tid = _tesis(ortam, "01")["tesis_id"]
    assert ortam.put(f"{URL}/{tid}", json=govde).status_code == 400
    assert _sor(db_path, "SELECT ad_panel FROM tesisler WHERE id = ?", tid) == [(None,)] and _denetim(db_path) == []


def test_olmayan_tesis_404(ortam):
    assert ortam.put(f"{URL}/99999", json={"ad_panel": "Uyd"}).status_code == 404


def test_tanimlar_izni_olmayan_goremez_yazamaz(ortam, db_path):
    from app.main import app
    fid = _sor(db_path, "SELECT id FROM companies WHERE code = 'A01'")[0][0]
    _izleyici_ac(ortam, "tesis_izleyici", [fid])
    iz = TestClient(app)
    _giris(iz, "tesis_izleyici", "Gecici-1234", "Sozluk-Izleyici-26")
    tid = _tesis(ortam, "01")["tesis_id"]
    assert iz.get(URL).status_code == 403
    assert iz.put(f"{URL}/{tid}", json={"ad_panel": "Uyd"}).status_code == 403
    assert _sor(db_path, "SELECT ad_panel FROM tesisler WHERE id = ?", tid) == [(None,)]


def test_uc_firma_adi_kapisina_ve_detektorlere_bagli():
    assert ESLEME["GET /api/settings/tesisler"] == ESLEME["POST /api/settings/sozluk"]
    assert ESLEME["PUT /api/settings/tesisler/{tesis_id}"] == ESLEME["POST /api/settings/sozluk"]
    assert IKINCIL["/api/settings/tesisler"].strip()


def test_tesis_listesi_sayfali_fazlasi_toplamda_gorunur(ortam):
    tam = ortam.get(URL).json()
    assert (tam["toplam"], tam["sayfa"], tam["boyut"]) == (2, 1, 200) and len(tam["tesisler"]) == 2
    s1, s2, s3 = (ortam.get(URL, params={"sayfa": n, "boyut": 1}).json() for n in (1, 2, 3))
    assert [s1["tesisler"][0]["tesis_id"], s2["tesisler"][0]["tesis_id"]] == [t["tesis_id"] for t in tam["tesisler"]]
    assert s3["tesisler"] == [] and s3["toplam"] == 2
    assert s1["basis"]["kayit"] == 2        # sayfadaki satır değil, kapsamın toplamı
    assert ortam.get(URL, params={"boyut": 501}).status_code == 422
