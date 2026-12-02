"""
Veri kapsamı — `GET /api/capabilities` (Temel ilke 1: ne kadar veri, o kadar çıktı).
Kapsam gerçek sorguyla ölçülür; gereken alan hiç yoksa analiz KAPALI der ve "açmak için" eylemi verir.
Veri deseni: tests/test_kirilim.py (uydurma; kategori yok, 'Proje kodu' %50 dolu).
"""
import pytest

from tests.test_kirilim import seed

CAP = "/api/capabilities"


@pytest.fixture
def api(admin_client, db_path):
    seed(db_path)
    return admin_client


def _get(api, url):
    r = api.get(url)
    assert r.status_code == 200, r.text
    return r.json()


def _an(body, key):
    return next(a for a in body["analyses"] if a["key"] == key)


def _req(analysis, field):
    return next(r for r in analysis["requires"] if r["field"] == field)


def test_tum_analizler_tanimli_ve_ozet_tutarli(api):
    b = _get(api, CAP)
    keys = {a["key"] for a in b["analyses"]}
    assert keys == {"ozet_kpi", "akis_haritasi", "pareto_abc", "kraljic", "teslim_suresi", "otif",
                    "faturalama", "teklif_karsilastirma", "talep_onay_suresi", "mali_isler_vade",
                    "cari_bakiye", "tedarikci_karnesi", "serbest_kirilim",
                    "siparis_sureleri"}                                    # Tur 24-A
    assert sum(b["summary"].values()) == len(b["analyses"])
    for a in b["analyses"]:
        assert a["status"] in ("acik", "kismi", "kapali")
        assert a["requires"], a["key"]
        assert (a["action"] is None) == (a["status"] == "acik"), a["key"]


def test_kategori_yok_akis_haritasi_kapali(api):
    a = _an(_get(api, CAP), "akis_haritasi")
    assert a["status"] == "kapali"
    kat = _req(a, "kalem.kategori")
    assert (kat["filled"], kat["total"], kat["pct"]) == (0, 8, 0.0)
    assert a["action"] == "Malzeme grubu sütununu yükle veya yapıştır"


def test_kategori_kismi_akis_haritasi_kismi(admin_client, db_path):
    seed(db_path, categories=True)                 # yalnız p1 kategorili → I1, I3, I7 = 3/8
    a = _an(_get(admin_client, CAP), "akis_haritasi")
    kat = _req(a, "kalem.kategori")
    assert (kat["filled"], kat["total"], kat["pct"]) == (3, 8, 37.5)
    assert kat["status"] == "kismi" and a["status"] == "kismi"
    assert a["action"] == "Malzeme grubu sütununu yükle veya yapıştır"


def test_veri_yoksa_eylem_ice_aktar(api):
    b = _get(api, CAP)
    teklif = _an(b, "teklif_karsilastirma")
    assert teklif["status"] == "kapali" and teklif["action"] == "Teklif listesini içeri aktar"
    cari = _an(b, "cari_bakiye")
    assert cari["status"] == "kapali" and "cari bakiye" in cari["action"]
    # tutar 7/8 (%87,5) < %90 eşik → özet KPI kısmi; diğer alanlar tam
    ozet = _an(b, "ozet_kpi")
    assert _req(ozet, "kalem.tutar")["pct"] == 87.5
    assert _req(ozet, "siparis.tedarikci")["filled"] == 5      # 6 siparişten O5 tedarikçisiz
    assert ozet["status"] == "kismi"


def test_serbest_alan_kapsami_yuzde_elli(api):
    b = _get(api, CAP)
    f = {x["key"]: x for x in b["fields"]}
    pk = f["proje_kodu"]
    assert (pk["filled"], pk["total"], pk["pct"]) == (4, 8, 50.0)     # I7 "  " boş sayılır
    assert pk["distinct_values"] == 3 and pk["source"] == "serbest" and pk["label"] == "Proje kodu"
    assert pk["breakdown_dim"] == "alan:proje_kodu"
    mm = f["masraf_merkezi"]
    assert (mm["filled"], mm["pct"], mm["distinct_values"], mm["source"]) == (4, 50.0, 3, "taninan")
    assert f["teklif_notu"]["breakdown_dim"] is None and f["teklif_notu"]["total"] == 0
    dims = {d["dim"] for d in b["breakdown_dims"]}
    assert {"firma", "tedarikci", "kategori", "ay", "alan:proje_kodu", "alan:masraf_merkezi"} <= dims
    assert "alan:teklif_notu" not in dims


def test_filtre_kapsama_uygulanir(api):
    b = _get(api, CAP + "?year=2025&company_id=1")
    pk = next(x for x in b["fields"] if x["key"] == "proje_kodu")
    assert (pk["filled"], pk["total"], pk["pct"]) == (3, 5, 60.0)      # I1, I2, I3 / I1-I4, I8
    assert b["basis"]["bases"]["kalem"]["total"] == 5
    assert b["basis"]["bases"]["siparis"]["total"] == 4                 # O1, O2, O5, O6
    assert b["basis"]["period"] == {"year": 2025, "company_id": 1}


def test_bos_veritabani_hepsi_kapali(admin_client):
    b = _get(admin_client, CAP)
    assert b["summary"] == {"acik": 0, "kismi": 0, "kapali": len(b["analyses"])}
    assert _an(b, "pareto_abc")["action"] == "Sipariş listesini içeri aktar"
    assert b["fields"] == []


def test_oturumsuz_erisim_yok(client):
    assert client.get(CAP).status_code == 401
