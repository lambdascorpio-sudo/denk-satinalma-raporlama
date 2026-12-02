"""Tur 90-C: peş peşe alım Notu tabloyla çelişmez (uydurma veri). Not "Peş peşe alım" diyorsa ya hesap yazılır ("… teklif
setiyle hesaplandı", Bizim/Diğer dolu) ya da NEDEN yazılır ("kıyaslanmadı: …", Diğer boş). kullanıcının ekranı: önceki
siparişin 7 teklifli seti var ama rakiplerin hepsi başka para biriminde — eskiden Not "önceki teklif …, 7 teklif" deyip
Bizim/Diğer boş kalıyordu."""
import pytest

from app.services.analytics import onceki_durum as OD
from tests import test_t81_pes_pese_tasarruf as T81
from tests.test_t81_pes_pese_tasarruf import _oz, _set, _o, _s, _t, _u, kur  # noqa: F401  (kur: fikstür)

UCLU = {1: 100.0, 2: 120.0, 3: 140.0}
YENI = {
    # kullanıcının satırı: kalem USD; önceki talep setinde kalemin tedarikçisi USD, 5 rakip EUR
    "SC": _s("T-SC", 4.1, _set("T-SCE", 35, {1: 4.1}, pb="USD") + _set("T-SCE", 35, {2: 3.7, 3: 4.2, 4: 3.8, 5: 4.22, 6: 3.9},
                                                                      pb="EUR"),
             [_o(35, "T-SCE", fiyat=4.1, pb="USD")], pb="USD", kur=30.0),
    # rakipler başka birimde
    "SB": _s("T-SB", 100.0, _set("T-SBE", 35, {1: 100.0}) + _set("T-SBE", 35, {2: 90.0, 3: 95.0}, birim="KG"),
             [_o(35, "T-SBE")]),
    # kalemin tedarikçisinin teklifi başka birimde, rakipler uyuyor
    "SKU": _s("T-SKK", 100.0, _set("T-SKKE", 35, {1: 100.0}, birim="KG") + _set("T-SKKE", 35, {2: 90.0, 3: 95.0}),
             [_o(35, "T-SKKE")]),
}
NEDEN = {
    "SC": OD.PN_RAKIP_PB, "SB": OD.PN_RAKIP_BIRIM, "SKU": OD.PN_KENDI_UYMAZ,
    # Tur 81 senaryoları (tests/test_t81_pes_pese_tasarruf.py SENARYO)
    "YT": OD.PN_KENDI_YOK, "YP": OD.PN_KENDI_YOK, "TS": OD.PN_RAKIP_YOK, "X10": OD.PN_OLCEK, "PD": OD.PN_SET_YOK,
    "PS": OD.PN_PENCERE, "SK": OD.PN_PENCERE, "YF": OD.PN_SET_YOK,
}


@pytest.fixture
def senaryo(monkeypatch):
    for k, v in YENI.items():
        monkeypatch.setitem(T81.SENARYO, k, v)
    return T81.SENARYO


def _tutarli(u):
    """Not ↔ tablo: her peş peşe cümlesi ya hesaplandı ya kıyaslanmadı der; hesap yoksa Diğer boştur."""
    n = u["neden"] or ""
    pes, hesap, neden = n.count("Peş peşe alım"), n.count("teklif setiyle hesaplandı"), n.count("kıyaslanmadı: ")
    assert pes == hesap + neden, n
    if pes and not hesap:
        assert u["diger_fiyat"] is None and u["pes_pese_kalem"] == 0, (u["product_code"], n)
    if hesap:
        assert u["diger_fiyat"] is not None and u["pes_pese_kalem"] >= 1, (u["product_code"], n)


def test_sercan_satiri_neden_yazar_tablo_bos(kur, senaryo):
    u = _u(_oz(kur("SC")), "SC")
    assert f"önceki teklif {_t(35)}, 6 teklif" in u["neden"]
    assert u["neden"].endswith(f"kıyaslanmadı: {OD.PN_RAKIP_PB}"), u["neden"]
    assert u["diger_fiyat"] is None and u["teklifli_birim_fiyat"] is None
    _tutarli(u)


@pytest.mark.parametrize("kod", sorted(NEDEN))
def test_her_dalda_neden_dogru(kur, senaryo, kod):
    u = _u(_oz(kur(kod)), kod)
    assert f"kıyaslanmadı: {NEDEN[kod]}" in u["neden"], u["neden"]
    _tutarli(u)


def test_tum_senaryolarda_not_tablo_tutarli(kur, senaryo):
    """Tur 81 + 90-C senaryolarının hepsi tek veritabanında: hiçbir satırda Not ile tablo çelişmez."""
    oz = _oz(kur(*senaryo))
    pesli = [u for u in oz["urunler"] if "Peş peşe alım" in (u["neden"] or "")]
    assert len(pesli) >= 12
    for u in oz["urunler"]:
        _tutarli(u)


def test_belirsiz_urun_anahtari_nedeni():
    q = {"id": 1, "company_id": 1, "product_id": 9, "code": "X", "qkey": "X", "internal_req_key": "T", "rfq_no": None,
         "supplier_id": 1, "supplier_vkn": None, "price": 5.0, "unit": "AD", "currency": "TRY", "quote_date": "2026-10-01"}
    o = {"item_id": 7, "order_id": 8, "company_id": 1, "product_id": 2, "supplier_id": 1, "supplier_vkn": None, "talep": None,
         "iptal_disi": 1, "donem_tarihi": "2026-10-10", "unit": "AD", "unit_price": 5.0, "currency": "TL"}
    dz = OD.teklif_dizini([q], {(1, 2, "X"), (1, 3, "X")}, set(), [o])
    k = {"item_id": 70, "company_id": 1, "product_id": 2, "product_code": "X", "donem_tarihi": "2026-10-20", "unit": "AD",
         "currency": "TL", "unit_price": 5.0, "quantity": 2.0, "supplier_id": 1, "supplier_vkn": None}
    assert OD.pes_pese_seti(k, dz, 365) is None
    assert OD.onceki_teklif_durumu(k, dz, 365)["metin"].endswith(f"kıyaslanmadı: {OD.PN_BELIRSIZ}")


def _dz_saf(teklifler, kalem_ek=None):
    """Saf dizin: önceki sipariş 2026-09-10 (talep P, tedarikçi 1, 4,1 USD/KG); teklifler (tedarikçi, fiyat, birim, pb)."""
    qs = [{"id": i, "company_id": 1, "product_id": 2, "code": "X", "qkey": "X", "internal_req_key": "P", "rfq_no": None,
           "supplier_id": t, "supplier_vkn": None, "price": f, "unit": b, "currency": pb, "quote_date": "2026-09-10"}
          for i, (t, f, b, pb) in enumerate(teklifler, 1)]
    o = {"item_id": 7, "order_id": 8, "company_id": 1, "product_id": 2, "supplier_id": 1, "supplier_vkn": None, "talep": "P",
         "iptal_disi": 1, "donem_tarihi": "2026-09-10", "unit": "KG", "unit_price": 4.1, "currency": "USD"}
    dz = OD.teklif_dizini(qs, {(1, 2, "X")}, set(), [o])
    k = {"item_id": 70, "company_id": 1, "product_id": 2, "product_code": "X", "donem_tarihi": "2026-11-02", "unit": "KG",
         "currency": "USD", "unit_price": 4.1, "quantity": 591.6, "supplier_id": 1, "supplier_vkn": None, **(kalem_ek or {})}
    return dz, k


@pytest.mark.parametrize("teklifler,kalem_ek,neden", [
    ([(1, 4.1, "KG", "USD"), (2, 3.7, "KG", "EUR"), (3, 4.2, "KG", "EUR")], None, OD.PN_RAKIP_PB),
    ([(1, 4.1, "KG", "USD"), (2, 3.7, "AD", "USD")], None, OD.PN_RAKIP_BIRIM),
    ([(1, 4.1, "KG", "USD")], None, OD.PN_RAKIP_YOK),
    ([(2, 4.4, "KG", "USD"), (3, 4.5, "KG", "USD")], None, OD.PN_KENDI_YOK),
    ([(1, 4.1, "KG", "EUR"), (2, 4.4, "KG", "USD")], None, OD.PN_KENDI_UYMAZ),
    ([(1, 4.1, "KG", "USD"), (2, 60.0, "KG", "USD")], None, OD.PN_OLCEK),
    ([(1, 4.1, "KG", "USD"), (2, 4.4, "KG", "USD")], {"quantity": None}, OD.PN_FIYAT_YOK),
])
def test_saf_dallar_neden_ve_set_birlikte(teklifler, kalem_ek, neden):
    """Set bulunamayan her dalda Not nedeni yazar; set bulunuyorsa (hesaplanabilir) neden yoktur."""
    dz, k = _dz_saf(teklifler, kalem_ek)
    assert OD.pes_pese_seti(k, dz, 365) is None
    d = OD.onceki_teklif_durumu(k, dz, 365)
    assert d["sinif"] == "pes_pese" and d["metin"].endswith(f"kıyaslanmadı: {neden}"), d["metin"]


def test_saf_hesaplanabilir_set_bulunur():
    dz, k = _dz_saf([(1, 4.1, "KG", "USD"), (2, 4.4, "KG", "USD"), (3, 3.7, "KG", "EUR")])
    ref = OD.pes_pese_seti(k, dz, 365)
    assert ref is not None and ref["kaynak"] == "talep"
    assert OD._pes_pese_ara(k, dz, 365)[1] is None
