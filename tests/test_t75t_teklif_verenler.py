"""Tur 75-T (karar 2026-10-23: "Teklifler sayfasında teklifi veren tedarikçiyi listeleyebiliyor muyuz · teklif
çekmecesinde karşılaştırmayı ekleyebilir miyiz"): teklif grubunda `teklif_verenler` (en iyi fiyatı ucuzdan pahalıya,
fiyatı geçersiz olan sonda), `secilen_tedarikci` (kazanan teklif; yoksa siparişin tek tedarikçisi) ve
`bagli_siparisler` (çekmecedeki karşılaştırma bunlardan açılır). Tablo filtresi tedarikçi adıyla süzer.
Veri tests/test_teklif.py'nin uydurma kurulumu."""
import pytest

from tests.test_teklif import _groups, _seed


@pytest.fixture
def qc(admin_client, db_path):
    _seed(db_path)
    return admin_client


def test_teklif_verenler_ucuzdan_pahaliya_gecersiz_sonda(qc):
    g = _groups(qc)[0][(1, "T1")]
    # 1: 100 · 2: en iyi 120 · 3: 150 · 4: yalnız sıfır fiyat (geçerli fiyatı yok) → sonda; tedarikçisiz satır yok
    assert g["teklif_verenler"] == "Tedarikci1, Tedarikci2, Tedarikci3, Tedarikci4"
    assert g["secilen_tedarikci"] == "Tedarikci2"
    assert g["bagli_siparisler"] == [{"id": 1, "order_no": "S1"}]


def test_siparissiz_grupta_secilen_ve_bag_yok(qc):
    g = _groups(qc)[0][(2, "T1")]
    assert g["teklif_verenler"] == "Tedarikci1, Tedarikci2"
    assert g["secilen_tedarikci"] is None and g["bagli_siparisler"] == []


def test_fiyatla_eslesen_kazanan_secilen(qc):
    g = _groups(qc)[0][(1, "T5")]
    assert g["secilen_tedarikci"] == g["winner"]["supplier_name"] == "Tedarikci5"
    assert g["bagli_siparisler"] == [{"id": 5, "order_no": "S5"}]


def test_tablo_filtresi_tedarikci_adiyla_suzer_ve_katalogda(qc):
    gs, _ = _groups(qc, tf="teklif_verenler:icerir:Tedarikci3")
    assert {k[1] for k in gs} == {"T1", "T2", "T5"}
    gs, _ = _groups(qc, tf="secilen_tedarikci:icerir:Tedarikci2")
    assert all(g["secilen_tedarikci"] == "Tedarikci2" for g in gs.values()) and (1, "T1") in gs
    sutunlar = {s["anahtar"]: s for s in qc.get("/api/tablolar/teklifler/sutunlar").json()["sutunlar"]}
    assert sutunlar["teklif_verenler"]["ad"] == "Teklif verenler"
    assert sutunlar["secilen_tedarikci"]["ad"] == "Seçilen tedarikçi"
