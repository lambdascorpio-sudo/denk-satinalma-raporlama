"""Tur 77 P8: rapor motorunda tesis. Atanmamış kalem firma başına ayrı satır · teklif ve talep tesis grubu · talep `f=tesis:` ·
kapı kapalıyken tesis boyutu 400 · `_teklif_filtre` kalem koşulu üretmez, kalem düzeyi yetki bozulmaz. Yalnız uydurma veri.

Aynı kod iki firmada ve tesis tabanı süzgeç özeti `test_tesis_yetki_detektor`, teklif tesis süzgeci tutarları `test_tesis_kirilim2`de.
"""
import json
import sqlite3

import pytest

from app.database import get_db
from app.services import rapor_motoru as RM
from tests.test_tesis_hazir_rapor import E_A01, E_A02, E_B01, GIZLI, _kapat
from tests.test_tesis_hazir_rapor2 import ATANMAMIS, _motor_satirlari, _tesis_gruplari
from tests.test_tesis_yetki_detektor import A, A01_TOPLAM, B, PO_B01, T_A01, T_A02, kur  # noqa: F401  (fikstür)

URUN_B = 4
B_ATANMAMIS_TUTAR = 33.0


def _calistir(istemci, **tanim):
    return istemci.get("/api/raporlar/calistir", params={"tanim": json.dumps(tanim)})


def _tamam(istemci, **tanim):
    r = _calistir(istemci, **tanim)
    assert r.status_code == 200, (tanim, r.text[:400])
    return r


def _b_atanmamis_kalem(db_path):
    """B firmasında da atanmamış kalem: atanmamış satırı firma başına ayrılmalı."""
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax, tesis_id) "
              "VALUES (?, ?, 1, 'AD', ?, ?, ?, NULL)", (PO_B01, URUN_B, B_ATANMAMIS_TUTAR, B_ATANMAMIS_TUTAR, B_ATANMAMIS_TUTAR))
    c.commit()
    c.close()


# ── Tesis tabanı ─────────────────────────────────────────────────────────────

def test_atanmamis_firma_basina_ayri_satir(kur):
    admin, _ = kur("s1", on=_b_atanmamis_kalem)
    r = _tamam(admin, taban="tesis", olculer=["harcama"])
    satirlar = _motor_satirlari(r)
    atanmamis = {s["anahtar"]: s for s in satirlar if s["hucreler"]["tesis"] == ATANMAMIS}
    assert set(atanmamis) == {-A, -B}, atanmamis
    assert atanmamis[-B]["kalem"] == 1 and atanmamis[-B]["degerler"]["harcama"] == pytest.approx(B_ATANMAMIS_TUTAR)
    assert atanmamis[-A]["kalem"] == 2                      # kalem 6 ve 10: aynı firmanın atanmamışı tek satırda
    assert atanmamis[-A]["hucreler"]["firma"] != atanmamis[-B]["hucreler"]["firma"]
    assert sum(s["kalem"] for s in satirlar) == r.json()["toplam"]["kalem"]
    assert {E_A01, E_A02, E_B01} <= {s["hucreler"]["tesis"] for s in satirlar}


def test_atanmamis_satiri_yalniz_gorebilen_kullanicida(kur):
    _, izleyici = kur("s3")                                 # A-01 + A'nın atanmamışı
    r = _tamam(izleyici, taban="tesis", olculer=["harcama"])
    satirlar = _motor_satirlari(r)
    assert {s["hucreler"]["tesis"] for s in satirlar} == {E_A01, ATANMAMIS}
    assert [s["anahtar"] for s in satirlar if s["hucreler"]["tesis"] == ATANMAMIS] == [-A]
    assert not [g for g in GIZLI if g in r.text]


def test_kisitli_kullanici_atanmamis_gormez(kur):
    _, izleyici = kur("s1", on=_b_atanmamis_kalem)
    r = _tamam(izleyici, taban="tesis", olculer=["harcama"])
    assert {s["hucreler"]["tesis"] for s in _motor_satirlari(r)} == {E_A01}
    assert r.json()["toplam"]["degerler"]["harcama"] == pytest.approx(A01_TOPLAM)
    assert not [g for g in GIZLI if g in r.text]


# ── Teklif ve talep tesis grubu ──────────────────────────────────────────────

GRUPLU = [("teklif", "teklif_tutari"), ("talep", "talep_sayisi")]


@pytest.mark.parametrize("taban,olcu", GRUPLU)
def test_tesis_grubu_etiket_ve_toplam(kur, taban, olcu):
    admin, _ = kur("s1")
    r = _tamam(admin, taban=taban, gruplar=["tesis"], olculer=[olcu])
    gruplar = _tesis_gruplari(r)
    assert {E_A01, E_A02, E_B01, ATANMAMIS} == {s["etiket"] for s in gruplar}
    assert sum(s["degerler"][olcu] for s in gruplar) == pytest.approx(r.json()["toplam"]["degerler"][olcu])


@pytest.mark.parametrize("taban,olcu", GRUPLU)
def test_tesis_grubu_kisitli_kullanici(kur, taban, olcu):
    _, izleyici = kur("s1")
    r = _tamam(izleyici, taban=taban, gruplar=["tesis"], olculer=[olcu])
    assert {s["etiket"] for s in _tesis_gruplari(r)} == {E_A01}
    assert not [g for g in GIZLI if g in r.text]


def test_talep_tesis_suzgeci(kur):
    admin, _ = kur("s1")
    tum = _tamam(admin, taban="talep", olculer=["talep_sayisi"]).json()
    assert tum["toplam"]["degerler"]["talep_sayisi"] == 4
    r = _tamam(admin, taban="talep", gruplar=["tesis"], olculer=["talep_sayisi"], suzgec={"f": [f"tesis:{T_A01}"]})
    assert {s["etiket"] for s in _tesis_gruplari(r)} == {E_A01}
    assert r.json()["toplam"]["degerler"]["talep_sayisi"] == 1
    assert "A-TALEP-1" in r.text and "GIZLI-T-A02-TALEP" not in r.text
    assert E_A01 in str(r.json()["dayanak"]["suzgec"])      # uygulanan tesis süzgeci özette


def test_talep_tesis_suzgeci_yetkiyi_genisletmez(kur):
    _, izleyici = kur("s1")
    r = _calistir(izleyici, taban="talep", olculer=["talep_sayisi"], suzgec={"f": [f"tesis:{T_A02}"]})
    assert r.status_code in (400, 403), r.status_code
    assert not [g for g in GIZLI if g in r.text] and "GIZLI-T-A02-TALEP" not in r.text


# ── Kapı ─────────────────────────────────────────────────────────────────────

KAPILI = [
    {"taban": "tesis", "olculer": ["harcama"]},
    {"taban": "kalem", "gruplar": ["tesis"], "olculer": ["harcama"]},
    {"taban": "teklif", "gruplar": ["tesis"], "olculer": ["teklif_tutari"]},
    {"taban": "talep", "gruplar": ["tesis"], "olculer": ["talep_sayisi"]},
]


@pytest.mark.parametrize("tanim", KAPILI, ids=lambda t: t["taban"])
def test_kapi_kapaliyken_tesis_boyutu_400(kur, db_path, tanim):
    admin, _ = kur("s1")
    _tamam(admin, **tanim)
    _kapat(db_path)
    r = _calistir(admin, **tanim)
    assert r.status_code == 400, (tanim, r.status_code)
    assert not [g for g in GIZLI if g in r.text]


# ── `_teklif_filtre`: kalem koşulu üretmez, kalem düzeyi yetki bozulmaz ──────

def test_teklif_filtre_kalem_kosulu_uretmez(kur):
    kur("s1")
    conn = get_db()
    try:
        flt, prm = RM._teklif_filtre(conn, {"suzgec": {"firma": None, "yil": None, "f": [f"tesis:{T_A01}"]}, "donem": None})
        assert "oi." not in flt, flt
        assert conn.execute(f"SELECT COUNT(*) FROM quotes q WHERE 1=1 {flt}", prm).fetchone()[0] == 3
    finally:
        conn.close()


@pytest.mark.parametrize("tanim,satir,toplam", [
    ({"taban": "teklif", "olculer": ["teklif_tutari"]}, 3, 300),      # A-RFQ 100 + 110, A-RFQ-BAG 90
    ({"taban": "teklif", "gruplar": ["firma"], "olculer": ["teklif_tutari"]}, 3, 300),
    ({"taban": "talep", "olculer": ["talep_sayisi"]}, 1, 1),
    ({"taban": "talep", "gruplar": ["firma"], "olculer": ["talep_kalem_sayisi"]}, 1, 1),
], ids=["teklif", "teklif-grup", "talep", "talep-grup"])
def test_kisitli_teklif_ve_talep_sorgulari_calisir(kur, tanim, satir, toplam):
    """Teklif/talep sorgusunda `oi` yok: kısıtlı kullanıcının kalem kapsamı buraya koşul olarak sızarsa sorgu 500 olur."""
    _, izleyici = kur("s1")
    r = _tamam(izleyici, **tanim)
    j = r.json()
    assert len(_motor_satirlari(r)) == satir
    assert j["toplam"]["degerler"][tanim["olculer"][0]] == pytest.approx(toplam)
    assert not [g for g in GIZLI if g in r.text] and "GIZLI-T-A02" not in r.text and "GIZLI-T-B01" not in r.text


def test_kisitli_teklif_tesis_suzgeci_calisir(kur):
    _, izleyici = kur("s1")
    r = _tamam(izleyici, taban="teklif", olculer=["teklif_tutari"], suzgec={"f": [f"tesis:{T_A01}"]})
    assert r.json()["toplam"]["degerler"]["teklif_tutari"] == pytest.approx(300)
    assert _calistir(izleyici, taban="teklif", olculer=["teklif_tutari"],
                     suzgec={"f": [f"tesis:{T_A02}"]}).status_code in (400, 403)


def test_kalem_duzeyi_yetki_bozulmaz(kur):
    """Karışık siparişin görünmeyen kalemi kalem ve sipariş tabanında toplama girmez; kalemsiz sipariş sayacı (`_filtre kalem=None`)
    kısıtlı kapsamda yalnız görünür siparişi sayar."""
    _, izleyici = kur("s1")
    r = _tamam(izleyici, taban="kalem", olculer=["harcama"])
    j = r.json()
    assert {s["anahtar"] for s in _motor_satirlari(r)} == {1, 2, 9}
    assert j["toplam"]["degerler"]["harcama"] == pytest.approx(A01_TOPLAM)
    assert j["dayanak"]["kalem"] == 3 and j["dayanak"]["siparis"] == 3
    r = _tamam(izleyici, taban="siparis", olculer=["harcama"])
    assert {s["hucreler"]["siparis_no"] for s in _motor_satirlari(r)} == {"A-SIPARIS-1", "A-SIPARIS-KARISIK", "A-SIPARIS-DOLU-BOS"}
    assert r.json()["toplam"]["degerler"]["harcama"] == pytest.approx(A01_TOPLAM)
    assert not [g for g in GIZLI if g in r.text] and "GIZLI-T-A02" not in r.text
