"""Tur 80-A (pano yanıtı madde 2): grup VKN listesi, `is_group_co` yazımı, grup içi alım yardımcısı. Veriler uydurmadır."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import database
from app.services import grup_vkn as G
from app.services.analytics.grup_ici import grup_ici_alim_tutari
from app.yetki_profili import ESLEME as YETKI_ESLEME
from tests.test_firma_yetki_detektor import _giris, _izleyici_ac
from tests.test_tesis_cekirdek import SIPARIS_BASLIK, SIPARIS_ESLEME, _yukle

URL = "/api/settings/grup-vkn"
VKN_A, VKN_B = "1234567808", "1234567816"     # sağlaması tutan uydurma numara


def _db(db_path):
    k = sqlite3.connect(db_path)
    k.row_factory = sqlite3.Row
    return k


BASLIK = SIPARIS_BASLIK + ["Tedarikçi VKN", "Sipariş Tarihi"]
ESLEME = {**SIPARIS_ESLEME, "supplier_vkn": len(SIPARIS_BASLIK), "order_date": len(SIPARIS_BASLIK) + 1}


def _tedarikciler(c, satirlar):
    """satirlar: (ad, vkn, tutar) → her biri için bir sipariş, olağan içe aktarma yolundan."""
    _yukle(c, [[f"S-{i}", "K01", ad, f"U{i}", f"Uyd Urun {i}", "1", str(tutar), str(tutar), vkn or "", "2026-01-15"]
               for i, (ad, vkn, tutar) in enumerate(satirlar, start=1)], BASLIK, ESLEME)


def _olc(db_path, **kw):
    k = database.get_db()
    try:
        return grup_ici_alim_tutari(k, **kw)
    finally:
        k.close()


def _bayrak(db_path, vkn):
    k = _db(db_path)
    try:
        return k.execute("SELECT is_group_co FROM suppliers WHERE vkn=?", (vkn,)).fetchone()[0]
    finally:
        k.close()


def test_goc_idempotent_ve_veri_degismez(admin_client, db_path):
    k = _db(db_path)
    try:
        k.execute("INSERT INTO grup_vkn(vkn) VALUES (?)", (VKN_A,))
        database.goc_t80a(k)
        database.goc_t80a(k)
        k.commit()
        assert [r[0] for r in k.execute("SELECT vkn FROM grup_vkn")] == [VKN_A]
        assert sum(1 for r in k.execute("PRAGMA table_info(import_runs)") if r[1] == "dokum_araliklari") == 1
    finally:
        k.close()


@pytest.mark.parametrize("deger", ["123", "123456789", "123456789012", "12345678AB", "", None, 1234567801, "0000000000"])
def test_gecersiz_vkn_400_turkce(admin_client, deger):
    r = admin_client.post(URL, json={"vkn": deger})
    assert r.status_code == 400
    assert "VKN" in r.json()["detail"]


def test_tekrar_400_ve_liste(admin_client):
    assert admin_client.post(URL, json={"vkn": VKN_A}).status_code == 200
    r = admin_client.post(URL, json={"vkn": f" {VKN_A} "})
    assert r.status_code == 400 and r.json()["detail"] == G.HATA_TEKRAR
    b = admin_client.get(URL).json()
    assert b["toplam"] == 1 and [s["vkn"] for s in b["vknler"]] == [VKN_A]


def test_sayfalama_sessiz_kesmez(admin_client):
    for i in range(3):
        assert admin_client.post(URL, json={"vkn": ("1234567824", "1234567832", "1234567849")[i]}).status_code == 200
    b = admin_client.get(URL, params={"sayfa": 2, "boyut": 2}).json()
    assert b["toplam"] == 3 and len(b["vknler"]) == 1


def test_listeye_girince_isaretlenir_cikinca_kalkar_denetimli(admin_client, db_path):
    _tedarikciler(admin_client, [("Kurgu Grup", VKN_A, 100.0), ("Kurgu Dis", VKN_B, 50.0)])
    assert admin_client.post(URL, json={"vkn": VKN_A}).json()["degisen_tedarikci"] == 1
    assert _bayrak(db_path, VKN_A) == 1 and _bayrak(db_path, VKN_B) == 0
    satir = admin_client.get(URL).json()["vknler"][0]
    assert satir["eslesen_tedarikci"] == 1
    assert admin_client.delete(f"{URL}/{VKN_A}").status_code == 200
    assert _bayrak(db_path, VKN_A) == 0
    assert admin_client.delete(f"{URL}/{VKN_A}").status_code == 404
    k = _db(db_path)
    try:
        eylem = [r[0] for r in k.execute("SELECT action FROM audit_log WHERE target='grup_vkn' AND ok=1 ORDER BY id")]
    finally:
        k.close()
    assert eylem == ["sozluk_kaydet", "sozluk_sil"]


def test_yukleme_yeni_tedarikciyi_isaretler(admin_client, db_path):
    assert admin_client.post(URL, json={"vkn": VKN_A}).status_code == 200
    _tedarikciler(admin_client, [("Kurgu Grup", VKN_A, 100.0)])
    k = _db(db_path)
    try:
        r = k.execute("SELECT vkn, is_group_co FROM suppliers").fetchall()
    finally:
        k.close()
    assert [(x["vkn"], x["is_group_co"]) for x in r] == [(VKN_A, 1)]


def test_yetki_403(admin_client, db_path):
    _izleyici_ac(admin_client, "kurgu_izleyici")
    with TestClient(admin_client.app) as c:
        _giris(c, "kurgu_izleyici", "Gecici-1234", "Kurgu-Yeni-1234")
        assert c.get(URL).status_code == 403
        assert c.post(URL, json={"vkn": VKN_A}).status_code == 403
        assert c.delete(f"{URL}/{VKN_A}").status_code == 403
    assert admin_client.get(URL).json()["toplam"] == 0


def test_uclar_yetki_haritasinda():
    for uc in ("GET /api/settings/grup-vkn", "POST /api/settings/grup-vkn", "DELETE /api/settings/grup-vkn/{vkn}"):
        assert uc in YETKI_ESLEME


# ── Yardımcı: ölçülemiyor ≠ 0 ────────────────────────────────────────────────────────────────────────────────────────────


def test_liste_bos_olculemiyor_sifir_degil(admin_client, db_path):
    _tedarikciler(admin_client, [("Kurgu Grup", VKN_A, 100.0)])
    s = _olc(db_path)
    assert s["deger"] is None and s["durum"] == "olculemiyor" and s["neden"] == "Grup VKN listesi girilmemiş"


def test_vkn_kolonu_bos_olculemiyor_sifir_degil(admin_client, db_path):
    _tedarikciler(admin_client, [("Kurgu A", None, 100.0), ("Kurgu B", "", 50.0)])
    admin_client.post(URL, json={"vkn": VKN_A})
    s = _olc(db_path)
    assert s["deger"] is None and s["durum"] == "olculemiyor" and s["neden"] == "Tedarikçi VKN kolonu boş"


def test_tam_veri_gecerli_tutar(admin_client, db_path):
    _tedarikciler(admin_client, [("Kurgu Grup", VKN_A, 100.0), ("Kurgu Dis", VKN_B, 50.0)])
    admin_client.post(URL, json={"vkn": VKN_A})
    s = _olc(db_path)
    assert s["deger"] == pytest.approx(100.0) and s["durum"] == "gecerli"
    assert s["kapsam"]["grup_tedarikci"] == 1 and s["veri_tarihi"] == "2026-01-15"


def test_eslesen_yoksa_gercek_sifir(admin_client, db_path):
    _tedarikciler(admin_client, [("Kurgu Dis", VKN_B, 50.0)])
    admin_client.post(URL, json={"vkn": VKN_A})
    s = _olc(db_path)
    assert s["deger"] == 0 and s["durum"] == "gecerli"


def test_kismi_vkn_uyarili_alt_sinir(admin_client, db_path):
    _tedarikciler(admin_client, [("Kurgu Grup", VKN_A, 100.0), ("Kurgu Vknsiz", None, 50.0)])
    admin_client.post(URL, json={"vkn": VKN_A})
    s = _olc(db_path)
    assert s["deger"] == pytest.approx(100.0) and s["durum"] == "uyarili"
    assert s["kapsam"]["tedarikci"] == 2 and s["kapsam"]["vkn_li_tedarikci"] == 1


def test_ozet_kpis_grup_ici_ayni_yardimci(admin_client, db_path):
    # Tur 94-E: Özet (GET /api/analytics/kpis) grup içi alımı aynı yardımcıdan okur; liste boşken deger None (0 değil)
    _tedarikciler(admin_client, [("Kurgu Grup", VKN_A, 100.0), ("Kurgu Dis", VKN_B, 50.0)])
    g = admin_client.get("/api/analytics/kpis").json()["grup_ici"]
    assert g["deger"] is None and g["durum"] == "olculemiyor"
    admin_client.post(URL, json={"vkn": VKN_A})
    j = admin_client.get("/api/analytics/kpis").json()
    assert j["grup_ici"]["deger"] == pytest.approx(100.0) and j["grup_ici"]["durum"] == "gecerli"
    assert j["total_spend"] == pytest.approx(150.0)                 # harcamadan çıkarılmaz


def test_harcama_toplami_degismez(admin_client, db_path):
    _tedarikciler(admin_client, [("Kurgu Grup", VKN_A, 100.0), ("Kurgu Dis", VKN_B, 50.0)])
    once = admin_client.get("/api/analytics/companies").json()
    admin_client.post(URL, json={"vkn": VKN_A})
    sonra = admin_client.get("/api/analytics/companies").json()
    def toplam(g):
        satirlar = g if isinstance(g, list) else g.get("companies") or g.get("rows") or []
        return [x.get("total_spend") for x in satirlar]
    assert toplam(once) == toplam(sonra) and toplam(sonra) == [pytest.approx(150.0)]


# ─── Tur 80 denetim ──────────────────────────────────────────────────────
def test_birlestirme_geri_alininca_grup_isareti_yeniden_turer(admin_client, db_path):
    from tests.test_t15b_birlesme_hafizasi import _birlestir, _geri_al
    assert admin_client.post(URL, json={"vkn": VKN_A}).status_code == 200
    _tedarikciler(admin_client, [("Uyd Tedarik Kalan Ltd", VKN_A, 100.0), ("Uyd Tedarik Kalann Ltd", None, 50.0)])

    def bayraklar():
        k = _db(db_path)
        try:
            return {r["name"]: (r["id"], r["is_group_co"]) for r in k.execute("SELECT id, name, is_group_co FROM suppliers")}
        finally:
            k.close()
    b = bayraklar()
    kalan, giden = b["Uyd Tedarik Kalann Ltd"][0], b["Uyd Tedarik Kalan Ltd"][0]
    s = _birlestir(admin_client, "tedarikci", kalan, [giden])
    assert bayraklar()["Uyd Tedarik Kalann Ltd"][1] == 1     # VKN kalana geçti, işaret de
    _geri_al(admin_client, s["degisiklik_id"])
    b = bayraklar()
    assert b["Uyd Tedarik Kalann Ltd"][1] == 0 and b["Uyd Tedarik Kalan Ltd"][1] == 1


def test_zenginlestirme_isareti_dongu_disinda_bir_kez():
    import ast
    import inspect
    from app.services import zenginlestirme as Z
    agac = ast.parse(inspect.getsource(Z.calistir))
    cagri = lambda dugum: [n for n in ast.walk(dugum) if isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "isaretle"]
    assert len(cagri(agac)) == 1
    assert not [n for d in ast.walk(agac) if isinstance(d, (ast.For, ast.While)) for n in cagri(d)]
