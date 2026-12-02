"""Tur 90-C (KAPI): küçük birim fiyat "0,0" görünmez (uydurma veri).
Biçim: |x| ≥ 1 → 2 ondalık · 0 < |x| < 1 → en az 3 anlamlı basamak, en çok 6 ondalık · 0 → "0".
Excel: hücre değeri ham, biçim kodu FIYAT_FMT. JSON: fiyat en az 6 ondalık; daha küçükte anlamlı basamak kaybolmaz."""
import io

import pytest

from app.routers import export as EX
from app.services import hazir_raporlar as H
from app.services.analytics import metrikler as M
from tests import test_t81_pes_pese_tasarruf as T81
from tests.test_t81_pes_pese_tasarruf import Q, _o, _oz, _s, _set, _u, kur  # noqa: F401  (kur: fikstür)


@pytest.mark.parametrize("v,metin", [
    (0.000321, "0,000321"),
    (0.0000321, "0,000032"),
    (0.2345, "0,235"),
    (0.01, "0,0100"),
    (0.999, "0,999"),
    (4.1, "4,10"),
    (1234.5, "1.234,50"),
    (0, "0"),
    (0.0, "0"),
    (-0.000321, "-0,000321"),
    (1e-8, "< 0,000001"),
])
def test_fiyat_metni_tablosu(v, metin):
    assert H.fiyat_metni(v) == metin


@pytest.mark.parametrize("v,ondalik", [(0.000321, 6), (0.2345, 3), (0.01, 4), (4.1, 2), (0, 0), (0.0000321, 6)])
def test_fiyat_basamagi(v, ondalik):
    assert H.fiyat_basamagi(v) == ondalik


@pytest.mark.parametrize("v,bek", [
    (0.0000321, 0.0000321),          # 6 ondalığa yuvarlansa 0,000032 olurdu
    (0.000321, 0.000321),
    (0.12345678, 0.123457),          # en az 6 ondalık
    (130.00000000001, 130.0),        # kayan nokta gürültüsü temizlenir
    (None, None),
    (0, 0),
])
def test_json_fiyat_yuvarlamasi(v, bek):
    assert M.fiyat_yuvarla(v) == bek


def test_excel_fiyat_bicim_kodu():
    assert EX.FIYAT_FMT == "#,##0.00####"


KUCUK = {
    # kalem USD 0,000321; önceki siparişin teklif seti: kalemin tedarikçisi + 2 rakip (aynı birim ve para birimi)
    "KUC": _s("T-KUC", 0.000321, _set("T-KUCE", 35, {1: 0.000321, 2: 0.000345, 3: 0.0004}, pb="USD"),
              [_o(35, "T-KUCE", fiyat=0.000321, pb="USD")], pb="USD", kur=30.0),
    # 6 ondalıktan küçük anlamlı basamak
    "MIK": _s("T-MIK", 0.0000321, _set("T-MIKE", 35, {1: 0.0000321, 2: 0.0000345, 3: 0.00004}, pb="USD"),
              [_o(35, "T-MIKE", fiyat=0.0000321, pb="USD")], pb="USD", kur=30.0),
}


@pytest.fixture
def kucuk(monkeypatch, kur):
    for k, v in KUCUK.items():
        monkeypatch.setitem(T81.SENARYO, k, v)
    return kur("KUC", "MIK")


def test_donem_ozeti_json_kucuk_fiyati_korur(kucuk):
    oz = _oz(kucuk)
    u = _u(oz, "KUC")
    assert u["ort_birim_fiyat"] == 0.000321 and u["teklifli_birim_fiyat"] == 0.000321
    assert u["diger_fiyat"] == pytest.approx(0.0003725, abs=1e-12)
    m = _u(oz, "MIK")
    assert m["ort_birim_fiyat"] == 0.0000321 and m["teklifli_birim_fiyat"] == 0.0000321


def test_hazir_rapor_json_ve_excel(kucuk):
    import openpyxl
    r = kucuk.get("/api/raporlar/hazir/donem-ozeti", params=Q)
    assert r.status_code == 200, r.text
    t = r.json()["tablo"]
    tur = {c["anahtar"]: c["tur"] for c in t["sutunlar"]}
    assert tur["ort_fiyat"] == tur["kiyas_fiyat"] == tur["diger_fiyat"] == "fiyat"
    ort = [s["ort_fiyat"] for s in t["satirlar"]]
    assert 0.000321 in ort and 0.0000321 in ort, ort

    x = kucuk.get("/api/raporlar/hazir/donem-ozeti.xlsx", params=Q)
    assert x.status_code == 200
    kitap = openpyxl.load_workbook(io.BytesIO(x.content))
    hucre = [h for s in kitap.worksheets for sat in s.iter_rows() for h in sat if h.value is not None]
    for deger in (0.000321, 0.0000321):
        bul = [h for h in hucre if isinstance(h.value, float) and h.value == deger]
        assert bul, deger                                   # değer ham (metne çevrilmez, yuvarlanmaz)
        assert all(h.number_format == EX.FIYAT_FMT for h in bul), [h.number_format for h in bul]
