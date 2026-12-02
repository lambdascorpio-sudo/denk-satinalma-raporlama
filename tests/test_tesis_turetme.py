"""Tur 77: bağlı türetme (tasarım C "Hangi dökümde gelirse") ve veri düzeltme yollarında firma sınırı. Tüm veri UYDURMA.

Kendi kolonu → `dosya`, ezilmez · yalnız siparişte → `bagli_siparis` · bağ yok ya da çok tesisli → atanmamış. Sipariş yüklemesi,
silme, geri alma, firma birleşmesi sonrası doğru; kuru çalıştırma iz bırakmaz; tablo başına tek toplu UPDATE.
"""
import re
import sqlite3

import pytest

from app.services import tesis as T
from app.services import veri_duzeltme as vd
from tests.test_t14f_veri_yonetimi import _uygula, _yukle as _dosya_yukle
from tests.test_tesis_cekirdek import (SIPARIS_BASLIK, SIPARIS_ESLEME, TALEP_BASLIK, TALEP_ESLEME, TEKLIF_BASLIK,
                                       TEKLIF_ESLEME, TESIS_BASLIK, _s, _sor, _yukle)
from tests.test_tesis_duzeltme import _ayni_koda_indir, _birlestir, _birlestirmeyi_geri_al, _firma_id

SIP_BASLIK = SIPARIS_BASLIK + ["Talep No", "Dahili Sipariş No", "Teklif No"] + TESIS_BASLIK
SIP_ESLEME = dict(SIPARIS_ESLEME, req_no=8, internal_req_no=9, rfq_no=10, tesis_kodu=11, tesis_aciklamasi=12)
TEK_BASLIK = TEKLIF_BASLIK + ["Teklif No"]
TEK_ESLEME = dict(TEKLIF_ESLEME, rfq_no=8)
TALEP_DURUMU = ("SELECT r.req_no, t.tesis_kodu, r.tesis_durumu, r.tesis_kaynak FROM requisitions r "
                "LEFT JOIN tesisler t ON t.id = r.tesis_id ORDER BY r.company_id, r.req_no")
TEKLIF_DURUMU = ("SELECT q.internal_req_no, t.tesis_kodu, q.tesis_kaynak FROM quotes q "
                 "LEFT JOIN tesisler t ON t.id = q.tesis_id ORDER BY q.company_id, q.internal_req_no")
ATANMAMIS = (None, None, None)


def _sip(no, firma, urun, kod, talep="", dahili="", rfq="", ack=None):
    return _s(no, firma, urun, talep, dahili, rfq, kod, f"Uyd {kod}" if ack is None and kod else (ack or ""))


def _siparis(c, *satirlar, **kw):
    return _yukle(c, list(satirlar), SIP_BASLIK, SIP_ESLEME, **kw)


def _talep(c, *nolar, firma="A01", **kw):
    return _yukle(c, [[no, firma, "U1", "Uyd Urun U1", "2", "ADET"] for no in nolar], TALEP_BASLIK, TALEP_ESLEME,
                  data_type="requisitions", **kw)


def _talep_kolonlu(c, *satirlar, firma="A01"):
    return _yukle(c, [[no, firma, "U1", "Uyd Urun U1", "2", "ADET", kod, ""] for no, kod in satirlar],
                  TALEP_BASLIK + TESIS_BASLIK, dict(TALEP_ESLEME, tesis_kodu=6, tesis_aciklamasi=7), data_type="requisitions")


def _teklif(c, *satirlar, firma="A01", **kw):
    """satirlar: (dahili no, rfq)"""
    return _yukle(c, [[no, firma, "Uyd Ted", "U1", "Uyd Urun U1", "10", "TRY", "2", rfq] for no, rfq in satirlar],
                  TEK_BASLIK, TEK_ESLEME, data_type="quotes", **kw)


def _teklif_kolonlu(c, *satirlar, firma="A01"):
    return _yukle(c, [[no, firma, "Uyd Ted", "U1", "Uyd Urun U1", "10", "TRY", "2", kod, ""] for no, kod in satirlar],
                  TEKLIF_BASLIK + TESIS_BASLIK, dict(TEKLIF_ESLEME, tesis_kodu=8, tesis_aciklamasi=9), data_type="quotes")


def _firma_ihlali(db_path):
    """Bir satırın tesisi başka firmanın olamaz. Boş sözlük = ihlal yok."""
    sorgular = {
        "order_items": "SELECT COUNT(*) FROM order_items x JOIN purchase_orders b ON b.id = x.order_id "
                       "JOIN tesisler t ON t.id = x.tesis_id WHERE t.company_id <> b.company_id",
        "requisition_items": "SELECT COUNT(*) FROM requisition_items x JOIN requisitions b ON b.id = x.requisition_id "
                             "JOIN tesisler t ON t.id = x.tesis_id WHERE t.company_id <> b.company_id",
        **{tablo: f"SELECT COUNT(*) FROM {tablo} x JOIN tesisler t ON t.id = x.tesis_id WHERE t.company_id <> x.company_id"
           for tablo in ("purchase_orders", "requisitions", "quotes")}}
    return {k: n for k, s in sorgular.items() if (n := _sor(db_path, s)[0][0])}


def _ara(o, anahtar):
    if isinstance(o, dict):
        if anahtar in o:
            return o[anahtar]
        o = list(o.values())
    if isinstance(o, list):
        for x in o:
            r = _ara(x, anahtar)
            if r is not None:
                return r
    return None


def _tam_durum(db_path):
    return {"talep": _sor(db_path, TALEP_DURUMU), "teklif": _sor(db_path, TEKLIF_DURUMU),
            "kalem": _sor(db_path, "SELECT po.order_no, oi.product_id, oi.tesis_id, oi.req_no FROM order_items oi "
                                   "JOIN purchase_orders po ON po.id = oi.order_id ORDER BY 1, 2, 3"),
            "baslik": _sor(db_path, "SELECT order_no, company_id, tesis_id, tesis_durumu FROM purchase_orders ORDER BY 1, 2")}


# ── Türetme tablosu ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("siparis_once", [True, False])
def test_talep_tek_tesisli_siparisten_turer_dosya_sirasi_sonucu_degistirmez(admin_client, db_path, siparis_once):
    yukle = [lambda: _siparis(admin_client, _sip("S-1", "A01", "U1", "01", talep="T-1"),
                              _sip("S-1", "A01", "U2", "01", talep="T-1")),
             lambda: _talep(admin_client, "T-1")]
    for adim in (yukle if siparis_once else yukle[::-1]):
        adim()
    assert _sor(db_path, TALEP_DURUMU) == [("T-1", "01", "tek", "bagli_siparis")]
    assert _sor(db_path, "SELECT tesis_id FROM requisition_items") == [(None,)]    # kalem boş kalır, yalnız başlık türer
    assert _firma_ihlali(db_path) == {}


@pytest.mark.parametrize("siparis_once", [True, False])
def test_teklif_dahili_no_uzerinden_turer(admin_client, db_path, siparis_once):
    yukle = [lambda: _siparis(admin_client, _sip("S-1", "A01", "U1", "01", dahili="D-1")),
             lambda: _teklif(admin_client, ("D-1", ""))]
    for adim in (yukle if siparis_once else yukle[::-1]):
        adim()
    assert _sor(db_path, TEKLIF_DURUMU) == [("D-1", "01", "bagli_siparis")]


def test_teklif_rfq_eslesmesi_tesis_turetmez(admin_client, db_path):
    """Teklif No ve RFQ no ayrı numara uzayı (teklif_karsilastirma._siparis_teklifleri); doğrulanmayan bağ yanlış tesis
    yazar, yanlış tesis de yetkiyi bozar: bağ yoksa atanmamış, uydurulmaz."""
    _siparis(admin_client, _sip("S-1", "A01", "U1", "01", rfq="R-1"))
    _teklif(admin_client, ("D-9", "R-1"), ("D-8", "R-yok"))
    assert _sor(db_path, TEKLIF_DURUMU) == [("D-8", None, None), ("D-9", None, None)]


def test_teklif_dahili_bag_cok_tesisliyse_rfqya_dusulmez(admin_client, db_path):
    _siparis(admin_client, _sip("S-1", "A01", "U1", "01", dahili="D-1"), _sip("S-2", "A01", "U2", "02", dahili="D-1"),
             _sip("S-3", "A01", "U1", "03", rfq="R-1"))
    _teklif(admin_client, ("D-1", "R-1"))
    assert _sor(db_path, TEKLIF_DURUMU) == [("D-1", None, None)]


def test_bag_yoksa_atanmamis_uydurulmaz(admin_client, db_path):
    _siparis(admin_client, _sip("S-1", "A01", "U1", "01", talep="T-1", dahili="D-1"))
    _talep(admin_client, "T-9")
    _teklif(admin_client, ("D-9", ""))
    assert _sor(db_path, TALEP_DURUMU) == [("T-9", *ATANMAMIS)]
    assert _sor(db_path, TEKLIF_DURUMU) == [("D-9", None, None)]


@pytest.mark.parametrize("ikinci", [("S-2", "U2", "02"), ("S-1", "U2", "")], ids=["iki_tesis", "dolu_bos_karisik"])
def test_bagli_kalemler_tek_tesisli_degilse_atanmamis(admin_client, db_path, ikinci):
    no, urun, kod = ikinci
    _siparis(admin_client, _sip("S-1", "A01", "U1", "01", talep="T-1", dahili="D-1"),
             _sip(no, "A01", urun, kod, talep="T-1", dahili="D-1"))
    _talep(admin_client, "T-1")
    _teklif(admin_client, ("D-1", ""))
    assert _sor(db_path, TALEP_DURUMU) == [("T-1", *ATANMAMIS)]
    assert _sor(db_path, TEKLIF_DURUMU) == [("D-1", None, None)]


def test_kendi_kolonu_dosya_kaynakli_siparis_ezmez(admin_client, db_path):
    _talep_kolonlu(admin_client, ("T-1", "02"))
    _teklif_kolonlu(admin_client, ("D-1", "02"))
    _siparis(admin_client, _sip("S-1", "A01", "U1", "01", talep="T-1", dahili="D-1"))
    assert _sor(db_path, TALEP_DURUMU) == [("T-1", "02", "tek", "dosya")]
    assert _sor(db_path, TEKLIF_DURUMU) == [("D-1", "02", "dosya")]


def test_kolonlu_dosyada_bos_hucre_atanmamis_kalir_turetilmez(admin_client, db_path):
    # T12F: dosya doğruluk kaynağı. Kolon var, hücre boş: bağlı sipariş dolu olsa da doldurulmaz
    _siparis(admin_client, _sip("S-1", "A01", "U1", "01", talep="T-1", dahili="D-1"))
    _talep_kolonlu(admin_client, ("T-1", ""), ("T-2", "02"))
    _teklif_kolonlu(admin_client, ("D-1", ""), ("D-2", "02"))
    assert _sor(db_path, TALEP_DURUMU) == [("T-1", None, None, "dosya"), ("T-2", "02", "tek", "dosya")]
    assert _sor(db_path, TEKLIF_DURUMU) == [("D-1", None, "dosya"), ("D-2", "02", "dosya")]


def test_kolonu_tamamen_bos_firma_eslenmemis_sayilir_turetilir(admin_client, db_path):
    _siparis(admin_client, _sip("S-1", "A01", "U1", "01", talep="T-1", dahili="D-1"))
    _talep_kolonlu(admin_client, ("T-1", ""))
    _teklif_kolonlu(admin_client, ("D-1", ""))
    assert _sor(db_path, TALEP_DURUMU) == [("T-1", "01", "tek", "bagli_siparis")]
    assert _sor(db_path, TEKLIF_DURUMU) == [("D-1", "01", "bagli_siparis")]


def test_turetilmis_talebe_sonradan_kolonlu_dosya_gelince_dosya_kazanir(admin_client, db_path):
    _siparis(admin_client, _sip("S-1", "A01", "U1", "01", talep="T-1", dahili="D-1"))
    _talep(admin_client, "T-1")
    _teklif(admin_client, ("D-1", ""))
    _talep_kolonlu(admin_client, ("T-1", "02"))
    _teklif_kolonlu(admin_client, ("D-1", "02"))
    assert _sor(db_path, TALEP_DURUMU) == [("T-1", "02", "tek", "dosya")]
    assert _sor(db_path, TEKLIF_DURUMU) == [("D-1", "02", "dosya")]


def test_teklif_degistirme_kolonsuz_bos_hucre_isaretini_kaybetmez(admin_client, db_path):
    _siparis(admin_client, _sip("S-1", "A01", "U1", "01", dahili="D-1"))
    _teklif_kolonlu(admin_client, ("D-1", ""), ("D-2", "02"))
    _teklif(admin_client, ("D-1", ""), ("D-2", ""), mode="replace")
    assert _sor(db_path, TEKLIF_DURUMU) == [("D-1", None, "dosya"), ("D-2", "02", "dosya")]


def test_baslik_turetme_temizle_yalniz_istenince_dosya_isaretini_kaldirir(admin_client, db_path):
    _talep_kolonlu(admin_client, ("T-1", ""), ("T-2", "02"))
    c = sqlite3.connect(db_path)
    try:
        tid = c.execute("SELECT id FROM requisitions WHERE req_no = 'T-1'").fetchone()[0]
        assert T.basliklari_turet(c, [tid], "talep") == 0
        assert c.execute("SELECT tesis_kaynak FROM requisitions WHERE id = ?", (tid,)).fetchone() == ("dosya",)
        assert T.basliklari_turet(c, [tid], "talep", temizle=True) == 1
        assert c.execute("SELECT tesis_kaynak FROM requisitions WHERE id = ?", (tid,)).fetchone() == (None,)
        c.rollback()
    finally:
        c.close()


def test_baska_firmanin_siparisi_baglanmaz(admin_client, db_path):
    _siparis(admin_client, _sip("S-1", "B01", "U1", "01", talep="T-1", dahili="D-1"))
    _talep(admin_client, "T-1")
    _teklif(admin_client, ("D-1", ""))
    assert _sor(db_path, TALEP_DURUMU) == [("T-1", *ATANMAMIS)]
    assert _sor(db_path, TEKLIF_DURUMU) == [("D-1", None, None)]
    assert _firma_ihlali(db_path) == {}


# ── Yeniden hesaplama yolları ───────────────────────────────────────────────

def test_siparis_yuklemesi_turetmeyi_gunceller_ve_geri_ceker(admin_client, db_path):
    _siparis(admin_client, _sip("S-1", "A01", "U1", "01", talep="T-1", dahili="D-1"))
    _talep(admin_client, "T-1")
    _teklif(admin_client, ("D-1", ""))
    _siparis(admin_client, _sip("S-1", "A01", "U1", "02", talep="T-1", dahili="D-1"))
    assert _sor(db_path, TALEP_DURUMU) == [("T-1", "02", "tek", "bagli_siparis")]
    assert _sor(db_path, TEKLIF_DURUMU) == [("D-1", "02", "bagli_siparis")]
    _siparis(admin_client, _sip("S-2", "A01", "U2", "01", talep="T-1", dahili="D-1"))
    assert _sor(db_path, TALEP_DURUMU) == [("T-1", *ATANMAMIS)]
    assert _sor(db_path, TEKLIF_DURUMU) == [("D-1", None, None)]


def test_ayni_dosya_iki_kez_ayni_sonuc_ve_yanitta_turetilmis_sayisi(admin_client, db_path):
    _talep(admin_client, "T-1")
    _teklif(admin_client, ("D-1", ""))
    satir = [_sip("S-1", "A01", "U1", "01", talep="T-1", dahili="D-1")]
    j = _siparis(admin_client, *satir)
    assert _ara(j, "turetilmis") == {"talep": 1, "teklif": 1}
    once = _tam_durum(db_path)
    _siparis(admin_client, *satir)
    assert _tam_durum(db_path) == once


def test_kuru_calistirma_iz_birakmaz(admin_client, db_path):
    _talep(admin_client, "T-1")
    _teklif(admin_client, ("D-1", ""))
    once = _tam_durum(db_path)
    tesis_once = _sor(db_path, "SELECT * FROM tesisler")
    j = _siparis(admin_client, _sip("S-1", "A01", "U1", "01", talep="T-1", dahili="D-1"), dry_run=True)
    assert _ara(j, "turetilmis") == {"talep": 1, "teklif": 1}     # önizleme aynı sonucu söyler
    assert _tam_durum(db_path) == once and _sor(db_path, "SELECT * FROM tesisler") == tesis_once
    assert once["talep"] == [("T-1", *ATANMAMIS)]


def test_siparis_silinince_turetme_kalkar_dosya_kalir_sayim_iz_birakmaz(admin_client, db_path):
    _siparis(admin_client, _sip("S-1", "A01", "U1", "01", talep="T-1", dahili="D-1"))
    _talep(admin_client, "T-1")
    _teklif(admin_client, ("D-1", ""))
    _teklif_kolonlu(admin_client, ("D-2", "02"))
    kapsam = {"islem": "sil", "firmalar": [_firma_id(db_path, "A01")], "turler": ["siparis"]}
    once = _tam_durum(db_path)
    assert admin_client.post("/api/settings/veri/sayim", json=kapsam).status_code == 200
    assert _tam_durum(db_path) == once
    _sj, r = _uygula(admin_client, kapsam)
    assert r.status_code == 200, r.text[:500]
    assert _sor(db_path, "SELECT COUNT(*) FROM purchase_orders") == [(0,)]
    assert _sor(db_path, TALEP_DURUMU) == [("T-1", *ATANMAMIS)]
    assert _sor(db_path, TEKLIF_DURUMU) == [("D-1", None, None), ("D-2", "02", "dosya")]


def test_yukleme_geri_alininca_turetme_onceki_tesise_doner(admin_client, db_path):
    _talep(admin_client, "T-1")
    satir = lambda kod: _sip("S-1", "A01", "U1", kod, talep="T-1")      # noqa: E731
    _dosya_yukle(admin_client, SIP_BASLIK, [satir("01")], SIP_ESLEME, "orders")
    assert _sor(db_path, TALEP_DURUMU) == [("T-1", "01", "tek", "bagli_siparis")]
    run = _dosya_yukle(admin_client, SIP_BASLIK, [satir("02")], SIP_ESLEME, "orders")["import_run_id"]
    assert _sor(db_path, TALEP_DURUMU) == [("T-1", "02", "tek", "bagli_siparis")]
    _sj, r = _uygula(admin_client, {"islem": "geri_al", "run_id": run})
    assert r.status_code == 200, r.text[:500]
    assert _sor(db_path, TALEP_DURUMU) == [("T-1", "01", "tek", "bagli_siparis")]


def test_firma_birlesince_bag_kurulur_geri_alininca_kalkar_sinir_bozulmaz(admin_client, db_path):
    _siparis(admin_client, _sip("S-1", "A01", "U1", "01", talep="T-1", dahili="D-1"))
    _talep(admin_client, "T-1", firma="B01")
    _teklif(admin_client, ("D-1", ""), firma="B01")
    assert _sor(db_path, TALEP_DURUMU) == [("T-1", *ATANMAMIS)]
    _ayni_koda_indir(db_path, {"A01": "07", "B01": "7"})
    plan = _birlestir(db_path)
    assert _sor(db_path, TALEP_DURUMU) == [("T-1", "01", "tek", "bagli_siparis")]
    assert _sor(db_path, TEKLIF_DURUMU) == [("D-1", "01", "bagli_siparis")]
    assert _firma_ihlali(db_path) == {}
    _birlestirmeyi_geri_al(db_path, plan)
    assert _sor(db_path, TALEP_DURUMU) == [("T-1", *ATANMAMIS)]
    assert _sor(db_path, TEKLIF_DURUMU) == [("D-1", None, None)]
    assert _firma_ihlali(db_path) == {}


def test_turetilmis_tesis_firma_birlesmesini_engellemez(admin_client, db_path):
    # Aynı talep iki firmada; yalnız birinde bağlı sipariş var. Türetilmiş değer içerik farkı sayılmaz, birleşme sonrası doğru.
    _siparis(admin_client, _sip("S-1", "A01", "U1", "01", talep="T-1"))
    _talep(admin_client, "T-1")
    _talep(admin_client, "T-1", firma="B01")
    assert _sor(db_path, TALEP_DURUMU) == [("T-1", "01", "tek", "bagli_siparis"), ("T-1", *ATANMAMIS)]
    _ayni_koda_indir(db_path, {"A01": "07", "B01": "7"})
    plan = _birlestir(db_path)
    assert plan["birlesen"][0]["silinen_cift"] == 1
    assert _sor(db_path, TALEP_DURUMU) == [("T-1", "01", "tek", "bagli_siparis")]
    _birlestirmeyi_geri_al(db_path, plan)
    assert _sor(db_path, TALEP_DURUMU) == [("T-1", "01", "tek", "bagli_siparis"), ("T-1", *ATANMAMIS)]


def test_dosya_kaynakli_farkli_tesis_firma_birlesmesini_hala_durdurur(admin_client, db_path):
    from app.services.birlestir import _ayni_mi
    a = {"__rowid": 1, "id": 1, "req_no": "T-1", "tesis_id": 5, "tesis_durumu": "tek", "tesis_kaynak": "dosya"}
    b = {"__rowid": 2, "id": 2, "req_no": "T-1", "tesis_id": None, "tesis_durumu": None, "tesis_kaynak": None}
    c = sqlite3.connect(db_path)
    try:
        assert _ayni_mi(c, "requisitions", "company_id", a, b) is False
        assert _ayni_mi(c, "requisitions", "company_id", dict(a, tesis_kaynak="bagli_siparis"), b) is True
    finally:
        c.close()


# ── Toplu çalışma ───────────────────────────────────────────────────────────

def test_tablo_basina_tek_toplu_update_satir_basina_sorgu_yok_ikinci_kosu_yazmaz(admin_client, db_path):
    _siparis(admin_client, *[_sip(f"S-{i}", "A01", "U1", "01", talep=f"T-{i}", dahili=f"D-{i}") for i in range(40)])
    _talep(admin_client, *[f"T-{i}" for i in range(40)])
    _teklif(admin_client, *[(f"D-{i}", "") for i in range(40)])
    c = sqlite3.connect(db_path)
    try:
        c.execute("UPDATE requisitions SET tesis_id = NULL, tesis_durumu = NULL, tesis_kaynak = NULL")
        c.execute("UPDATE quotes SET tesis_id = NULL, tesis_kaynak = NULL")
        izlenen = []
        c.set_trace_callback(izlenen.append)
        assert T.bagli_turet(c) == {"talep": 40, "teklif": 40}
        c.set_trace_callback(None)
        yazim = [s for s in izlenen if s.lstrip().upper().startswith("UPDATE")]
        assert len(yazim) == 2 and len(izlenen) <= 4, izlenen
        degisen = c.total_changes
        assert T.bagli_turet(c) == {"talep": 0, "teklif": 0}
        assert c.total_changes == degisen
        c.commit()
    finally:
        c.close()
    assert set(_sor(db_path, "SELECT tesis_kaynak FROM requisitions")) == {("bagli_siparis",)}


def test_tesissiz_veride_sifir_yazim(admin_client, db_path):
    _yukle(admin_client, [_s("S-1", "A01", "U1")], SIPARIS_BASLIK, SIPARIS_ESLEME)
    _talep(admin_client, "T-1")
    c = sqlite3.connect(db_path)
    try:
        assert T.bagli_turet(c) == {"talep": 0, "teklif": 0} and c.total_changes == 0
    finally:
        c.close()
    assert _sor(db_path, TALEP_DURUMU) == [("T-1", *ATANMAMIS)]


# ── Veri düzeltme yolları: kalem order_id ve firma değiştiren yol yok, tesis ve başlık bozulmaz ──

def test_veri_duzeltme_alan_yazimi_order_id_firma_yazamaz():
    for tablo, alan in (("order_items", "order_id"), ("order_items", "tesis_id"), ("purchase_orders", "company_id"),
                        ("purchase_orders", "tesis_id"), ("quotes", "company_id"), ("requisitions", "company_id"),
                        ("suppliers", "company_id")):
        assert not vd._gecerli(tablo, alan), (tablo, alan)
    with open(vd.__file__, encoding="utf-8") as f:
        kaynak = f.read()
    assert not re.search(r"\bSET\s+\"?(order_id|company_id|tesis_id)", kaynak)


def _duzeltme_kurulumu(c):
    _siparis(c, _sip("S-1", "A01", "U1", "01", talep="T-1"), _sip("S-1", "A01", "U2", "02", talep="T-1"),
             _sip("S-2", "A01", "U2", "02", talep="T-2"), _sip("S-3", "A01", "U1", "01", talep="T-3"))
    _talep(c, "T-1", "T-2", "T-3")


def test_urun_birlestirme_kalemi_firma_disina_cikarmaz_baslik_ayni_geri_alinir(admin_client, db_path):
    _duzeltme_kurulumu(admin_client)
    kalan, gelen = _sor(db_path, "SELECT id FROM products WHERE code IN ('U1', 'U2') ORDER BY code")
    once = _tam_durum(db_path)
    r = admin_client.post("/api/veri-duzeltme/benzer/birlestir", json={"varlik": "urun", "kalan_id": kalan[0], "ids": [gelen[0]]})
    assert r.status_code == 200, r.text[:500]
    assert _sor(db_path, "SELECT DISTINCT product_id FROM order_items") == [(kalan[0],)]
    kesit = lambda d: {k: d[k] for k in ("talep", "baslik")}      # noqa: E731
    assert kesit(_tam_durum(db_path)) == kesit(once)
    assert sorted(x[2:] for x in _tam_durum(db_path)["kalem"]) == sorted(x[2:] for x in once["kalem"])
    assert _firma_ihlali(db_path) == {}
    assert admin_client.post("/api/veri-duzeltme/geri-al", json={"grup_id": r.json()["grup_id"]}).status_code == 200
    assert _tam_durum(db_path) == once


def test_tedarikci_birlestirme_tesise_dokunmaz_geri_alinir(admin_client, db_path):
    _duzeltme_kurulumu(admin_client)
    baska = _s("S-9", "A01", "U1", "T-9", "", "", "03", "Uyd 03")
    baska[2] = "Uyd Ted Ikinci"
    _yukle(admin_client, [baska], SIP_BASLIK, SIP_ESLEME)
    kalan = _sor(db_path, "SELECT id FROM suppliers WHERE name = 'Uyd Ted'")[0][0]
    gelen = _sor(db_path, "SELECT id FROM suppliers WHERE name = 'Uyd Ted Ikinci'")[0][0]
    once = _tam_durum(db_path)
    r = admin_client.post("/api/veri-duzeltme/benzer/birlestir", json={"varlik": "tedarikci", "kalan_id": kalan, "ids": [gelen]})
    assert r.status_code == 200, r.text[:500]
    assert _tam_durum(db_path) == once and _firma_ihlali(db_path) == {}
    assert _sor(db_path, "SELECT COUNT(DISTINCT supplier_id) FROM purchase_orders") == [(1,)]
    assert admin_client.post("/api/veri-duzeltme/geri-al", json={"grup_id": r.json()["grup_id"]}).status_code == 200
    assert _tam_durum(db_path) == once
