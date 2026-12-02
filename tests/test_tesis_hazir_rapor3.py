"""Tur 77 P8 (son grup): açık sipariş, kural dışı, dönem özeti, sipariş alışkanlığı raporlarında tesis.

Sözleşme `test_tesis_hazir_rapor2` ile aynı: iki ayrı etiket · kısıtlı kullanıcıda başka tesis yok · `f=tesis:` süzer, yetkiyi
genişletmez · kapı kapalıyken alan yok, sayı değişmez. Ek: Σ kırılım = satır, atanmamış kova görünür. Yalnız uydurma veri.
"""
import sqlite3

import pytest

from app.database import get_db
from app.services import hazir_raporlar as H
from app.services.analytics import acik_siparis as A
from app.services.kimlik import numara_anahtari
from tests.test_tesis_hazir_rapor import E_A01, E_A02, GIZLI, _hazir, _kapat, _p8_veri
from tests.test_tesis_hazir_rapor2 import (ATANMAMIS, KARISIK, _anahtar_var, _duz_satirlar, _etiketler, _gecikmis, _kova_toplami,
                                           _sayilar, _sql)
from tests.test_tesis_yetki_detektor import SUP_ORTAK, T_A01, T_A02, kur  # noqa: F401  (fikstür)

YAKIN_TERMIN = "2025-03-20"     # yönetici veri tarihi 2025-03-17, kısıtlı kullanıcı 2025-03-01: ikisi de 30 günlük pencerede
UZAK_TERMIN = "2099-12-31"
ONAY = "1 - Uyd Onayci / 01.03.2025 10:00:00"
SUP_KD, URUN_KD, URUN_KD_BAGLI = 70, 70, 71
KD_TUTAR = {"a01": 100.0, "a02": 200.0, "atn": 300.0, "kar_a01": 40.0, "kar_a02": 60.0}


def _yaklasan(db_path):
    """Tohumun tüm açık kalemleri veri tarihi penceresinde."""
    _sql(db_path, f"UPDATE order_items SET promised_date = '{YAKIN_TERMIN}'",
         "INSERT INTO settings(key, value) VALUES ('termin_yaklasan_gun', '30') "
         "ON CONFLICT(key) DO UPDATE SET value = excluded.value")


def _kural_disi_veri(db_path):
    """Teklifi olmayan tedarikçi + ürün: onaylı ama teklifsiz (kural dışı) A-01, A-02, atanmamış ve iki tesisli sipariş.
    Bir A-01 siparişi teklife bağlı: kilit açık kalsın, teklifsiz sınıfı hesaplansın."""
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO suppliers(id, name) VALUES (?, 'Uyd Kural Disi Ted')", (SUP_KD,))
    c.execute("INSERT INTO products(id, code, name, category_id, unit) VALUES (?, 'UY-KD', 'Uyd Kural Disi', 1, 'AD')", (URUN_KD,))
    c.execute("INSERT INTO products(id, code, name, category_id, unit) VALUES (?, 'UY-KDB', 'Uyd Bagli', 1, 'AD')", (URUN_KD_BAGLI,))

    def siparis(po, no, tesis, durum, talep=None):
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_type, currency, "
                  "exchange_rate, approval_info, tesis_id, tesis_durumu, internal_req_no, internal_req_key) "
                  "VALUES (?, ?, 1, ?, '2025-03-01', 'PO001', 'TRY', 1.0, ?, ?, ?, ?, ?)",
                  (po, no, SUP_KD, ONAY, tesis, durum, talep, numara_anahtari(talep) if talep else None))

    def kalem(po, urun, tutar, tesis, talep=None):
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax, "
                  "tesis_id, internal_req_no, internal_req_key) VALUES (?, ?, 1, 'AD', ?, ?, ?, ?, ?, ?)",
                  (po, urun, tutar, tutar, tutar, tesis, talep, numara_anahtari(talep) if talep else None))

    siparis(40, "UYD-KD-A01", T_A01, "tek")
    kalem(40, URUN_KD, KD_TUTAR["a01"], T_A01)
    siparis(41, "UYD-KD-A02", T_A02, "tek")
    kalem(41, URUN_KD, KD_TUTAR["a02"], T_A02)
    siparis(42, "UYD-KD-ATN", None, None)
    kalem(42, URUN_KD, KD_TUTAR["atn"], None)
    siparis(43, "UYD-KD-KAR", None, "karisik")
    kalem(43, URUN_KD, KD_TUTAR["kar_a01"], T_A01)
    kalem(43, URUN_KD, KD_TUTAR["kar_a02"], T_A02)
    siparis(44, "UYD-KD-BAGLI", T_A01, "tek", talep="UYD-KD-T")
    kalem(44, URUN_KD_BAGLI, 10.0, T_A01, talep="UYD-KD-T")
    c.execute("INSERT INTO quotes(rfq_no, internal_req_no, internal_req_key, supplier_id, company_id, product_id, price, quantity, "
              "unit, currency, quote_date, tesis_id, tesis_kaynak) VALUES ('RFQ-KD', 'UYD-KD-T', ?, ?, 1, ?, 10, 1, 'AD', 'TRY', "
              "'2025-02-20', ?, 'dosya')", (numara_anahtari("UYD-KD-T"), SUP_KD, URUN_KD_BAGLI, T_A01))
    c.commit()
    c.close()


# (rapor, tohum). Hepsi `tablo` yolu: varyantları yok, satır içi Tesis
RAPORLAR3 = [
    ("acik-gecikme", _gecikmis),
    ("acik-yaklasan", _yaklasan),
    ("kural-disi", _kural_disi_veri),
    ("donem-ozeti", _p8_veri),
    ("siparis-aliskanligi", None),
    ("siparis-aliskanligi-tedarikci", None),
]


@pytest.mark.parametrize("rid,on", RAPORLAR3)
def test_iki_ayri_tesis_etiketi(kur, rid, on):
    admin, _ = kur("s1", on=on)
    assert not _hazir(admin, rid).json().get("kilit"), rid
    etiket, _metin = _etiketler(admin, rid, "tablo")
    assert {E_A01, E_A02} <= etiket, (rid, etiket)
    assert KARISIK not in etiket, rid                       # kalem kendi tesisinde; birden çok tesis etiketlerle yazılır


@pytest.mark.parametrize("rid,on", RAPORLAR3)
def test_kisitli_kullanicida_kapsam_disi_etiket_yok(kur, rid, on):
    _, izleyici = kur("s1", on=on)
    etiket, metin = _etiketler(izleyici, rid, "tablo")
    assert etiket == {E_A01}, (rid, etiket)
    assert not [g for g in GIZLI if g in metin], rid


@pytest.mark.parametrize("rid,on", RAPORLAR3)
def test_suzgec_tesise_daraltir(kur, rid, on):
    admin, _ = kur("s1", on=on)
    etiket, _metin = _etiketler(admin, rid, "tablo", f=f"tesis:{T_A01}")
    assert etiket == {E_A01}, (rid, etiket)
    etiket, _metin = _etiketler(admin, rid, "tablo", f=f"tesis:{T_A02}")
    assert etiket == {E_A02}, (rid, etiket)


@pytest.mark.parametrize("rid,on", RAPORLAR3)
def test_suzgec_yetkiyi_genisletmez(kur, rid, on):
    _, izleyici = kur("s1", on=on)
    r = izleyici.get(f"/api/raporlar/hazir/{rid}", params={"f": f"tesis:{T_A02}"})
    assert r.status_code == 403, (rid, r.status_code)
    assert not [g for g in GIZLI if g in r.text], rid
    assert izleyici.get(f"/api/raporlar/hazir/{rid}", params={"f": f"tesis:{T_A01}"}).status_code == 200, rid


@pytest.mark.parametrize("rid,on", RAPORLAR3)
def test_kapi_kapaliyken_alan_yok_ve_sayi_ayni(kur, db_path, rid, on):
    admin, _ = kur("s1", on=on)
    acik = _hazir(admin, rid).json()
    assert not acik.get("kilit"), (rid, acik.get("kilit"))  # kilitli raporda boş tablo eşitliği körlemesine geçerdi
    assert acik["tablo"]["satirlar"], rid
    assert "tesis" in {s["anahtar"] for s in acik["tablo"]["sutunlar"]}, rid
    _kapat(db_path)
    yanit = _hazir(admin, rid)
    kapali = yanit.json()
    assert "tesis_kirilimi" not in yanit.text, rid
    assert "tesis" not in {s["anahtar"] for s in kapali["tablo"]["sutunlar"]}, rid
    assert not [s for s in kapali["tablo"]["satirlar"] if "tesis" in s], rid
    assert _sayilar(acik) == _sayilar(kapali), rid          # eski sayı
    assert _duz_satirlar(acik) == _duz_satirlar(kapali), rid


# ── Kaynak uçlar ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("uc,q,on", [
    ("/api/analytics/siparis-aliskanligi", {}, None),
    ("/api/analytics/siparis-aliskanligi", {"kirilim": "urun_tedarikci"}, None),
    ("/api/quotes/donem-ozeti", {}, _p8_veri),
])
def test_kaynak_ucta_kirilim_kapiya_bagli(kur, db_path, uc, q, on):
    admin, _ = kur("s1", on=on)
    assert _anahtar_var(admin.get(uc, params=q).json(), "tesis_kirilimi"), uc
    _kapat(db_path)
    assert not _anahtar_var(admin.get(uc, params=q).json(), "tesis_kirilimi"), uc


def test_acik_kirilim_ucu_rapordan_sonra_da_kirilim_tasimaz(kur):
    """`acik-gecikme` kırılımı rapor kaynağına eklenir: açık sipariş ekranının ucu (KAPI kabulü dışında) değişmez, sonuç paylaşılmaz."""
    admin, _ = kur("s1", on=_gecikmis)
    _hazir(admin, "acik-gecikme")
    j = admin.get("/api/acik-siparisler/kirilim", params={"kirilim": "tedarikci"})
    assert j.status_code == 200, j.text[:300]
    assert j.json()["satirlar"] and not _anahtar_var(j.json(), "tesis_kirilimi")


# ── acik-gecikme ─────────────────────────────────────────────────────────────

def _yalniz_kalem2_gecikmis(db_path):
    """Ortak tedarikçinin A-01, A-02 ve B-01 kalemleri var; yalnız A-01 kalemi (2) gecikmiş, öbürleri ileri tarihli."""
    _sql(db_path, f"UPDATE order_items SET promised_date = '{UZAK_TERMIN}'",
         "UPDATE order_items SET promised_date = '2020-01-15' WHERE id = 2")


def test_acik_gecikme_yalniz_gecikmis_kalemin_tesisini_gosterir(kur):
    admin, _ = kur("s1", on=_yalniz_kalem2_gecikmis)
    satirlar = _hazir(admin, "acik-gecikme").json()["tablo"]["satirlar"]
    assert [(s["tedarikci"], s["tesis"], s["kalem"]) for s in satirlar] == [("Ortak Tedarikci", E_A01, 1)]


def test_acik_gecikme_kirilim_toplami_ve_atanmamis(kur):
    kur("s1", on=_gecikmis)
    conn = get_db()
    try:
        satirlar = A.kirilim(conn, None, None, "tedarikci")["satirlar"]
        A.gecikmis_tesis_ekle(conn, None, None, satirlar)
    finally:
        conn.close()
    gecikmis = [s for s in satirlar if s["gecikmis_kalem"]]
    assert gecikmis
    for s in gecikmis:
        assert _kova_toplami(s, "gecikmis_kalem") == s["gecikmis_kalem"], s
        assert _kova_toplami(s, "gecikmis_try") == pytest.approx(s["gecikmis_try"], abs=0.01 * len(s["tesis_kirilimi"])), s
    etiketler = {k["tesis"] for s in gecikmis for k in s["tesis_kirilimi"]}
    assert {E_A01, E_A02, ATANMAMIS} <= etiketler and KARISIK not in etiketler
    ortak = next(s for s in gecikmis if s["anahtar"] == SUP_ORTAK)
    assert {E_A01, E_A02} <= {k["tesis"] for k in ortak["tesis_kirilimi"]}


def test_acik_gecikme_kapi_kapaliyken_kaynak_satirda_alan_yok(kur, db_path):
    kur("s1", on=_gecikmis)
    _kapat(db_path)
    conn = get_db()
    try:
        satirlar = A.kirilim(conn, None, None, "tedarikci")["satirlar"]
        A.gecikmis_tesis_ekle(conn, None, None, satirlar)
    finally:
        conn.close()
    assert satirlar and not _anahtar_var(satirlar, "tesis_kirilimi")


# ── acik-yaklasan ────────────────────────────────────────────────────────────

def test_acik_yaklasan_kalem_kovalari_toplama_esit(kur):
    admin, _ = kur("s1", on=_yaklasan)
    t = _hazir(admin, "acik-yaklasan").json()["tablo"]
    assert t["satirlar"]
    kovalar = {}
    for s in t["satirlar"]:
        kovalar[s["tesis"]] = kovalar.get(s["tesis"], 0) + (s["tutar"] or 0)
    assert ATANMAMIS in kovalar and KARISIK not in kovalar
    assert sum(kovalar.values()) == pytest.approx(t["toplam"]["tutar"])


# ── kural-disi ───────────────────────────────────────────────────────────────

def test_kural_disi_ay_kirilimi_toplama_esit(kur):
    admin, _ = kur("s1", on=_kural_disi_veri)
    ham = admin.get("/api/yonetici/kural-disi").json()
    assert ham["status"] == "hesaplandi", ham.get("reason")
    aylar = H._kural_disi_aylari(ham)
    assert aylar
    for a in aylar:
        assert _kova_toplami(a, "tutar_try") == pytest.approx(a["tutar_try"], abs=0.02), a
        ay_kalem = sum(s["kalem"] for s in ham["rows"] if (s["tarih"] or "")[:7] == a["ay"])
        assert _kova_toplami(a, "kalem") == ay_kalem, a
    etiketler = {k["tesis"] for a in aylar for k in a["tesis_kirilimi"]}
    assert {E_A01, E_A02, ATANMAMIS} <= etiketler and KARISIK not in etiketler


def test_kural_disi_iki_tesisli_siparis_ikiye_bolunur(kur):
    admin, _ = kur("s1", on=_kural_disi_veri)
    ham = admin.get("/api/yonetici/kural-disi").json()
    s = next(r for r in ham["rows"] if r["order_no"] == "UYD-KD-KAR")
    assert {k["tesis"]: (k["tutar_try"], k["kalem"]) for k in s["tesis_kirilimi"]} == {
        E_A01: (KD_TUTAR["kar_a01"], 1), E_A02: (KD_TUTAR["kar_a02"], 1)}


def test_kural_disi_aylari_kaynak_bos_ya_da_kapi_kapali():
    assert H._kural_disi_aylari(None) == []
    ay = {"ay": "2025-03", "tutar_try": 5.0, "siparis": 1}
    # Kapı kapalıyken sipariş satırı boş kırılım taşır: aylık satırda alan oluşmaz
    assert H._kural_disi_aylari({"rows": [{"tarih": "2025-03-01", "tesis_kirilimi": []}], "aylik": [ay]}) == [ay]


# ── donem-ozeti ──────────────────────────────────────────────────────────────

def test_donem_ozeti_kirilim_toplami_ve_atanmamis(kur):
    admin, _ = kur("s1", on=_p8_veri)
    r = admin.get("/api/quotes/donem-ozeti")
    assert r.status_code == 200, r.text[:300]
    urunler = r.json()["urunler"]
    assert urunler
    for s in urunler:
        assert _kova_toplami(s, "kalem") == s["kalem"], s
        assert _kova_toplami(s, "harcama_try") == pytest.approx(s["harcama_try"], abs=0.01 * len(s["tesis_kirilimi"])), s
    etiketler = {k["tesis"] for s in urunler for k in s["tesis_kirilimi"]}
    assert {E_A01, E_A02, ATANMAMIS} <= etiketler and KARISIK not in etiketler


# ── siparis-aliskanligi ──────────────────────────────────────────────────────

@pytest.mark.parametrize("kirilim", ["urun", "urun_tedarikci"])
def test_aliskanlik_kirilim_toplami_ve_atanmamis(kur, kirilim):
    admin, _ = kur("s1")
    j = admin.get("/api/analytics/siparis-aliskanligi", params={"kirilim": kirilim}).json()
    assert j["toplam_satir"] == len(j["satirlar"]) > 0
    d = j["dayanak"]
    kirilimda = sum(_kova_toplami(s, "kalem") for s in j["satirlar"])
    disarida = d["urunsuz_kalem"] + d["tarihsiz_kalem"] + (d["tedarikcisiz_kalem"] if kirilim == "urun_tedarikci" else 0)
    assert kirilimda + disarida == d["kalem"]
    etiketler = {k["tesis"] for s in j["satirlar"] for k in s["tesis_kirilimi"]}
    assert {E_A01, E_A02, ATANMAMIS} <= etiketler and KARISIK not in etiketler


def test_aliskanlik_ayni_urun_kendi_tesislerinde_sayilir(kur):
    admin, _ = kur("s1")
    j = admin.get("/api/analytics/siparis-aliskanligi").json()
    ortak = next(s for s in j["satirlar"] if s["product_code"] == "OU-1")      # kalemler: 2 (A-01), 7 (B-01), 8 (A-02)
    assert {k["tesis"]: k["kalem"] for k in ortak["tesis_kirilimi"] if k["tesis_id"] in (T_A01, T_A02)} == {E_A01: 1, E_A02: 1}
    assert _kova_toplami(ortak, "kalem") == 3


def test_aliskanlik_kisitli_kullanicida_yalniz_kendi_tesisi(kur):
    _, izleyici = kur("s1")
    r = izleyici.get("/api/analytics/siparis-aliskanligi")
    assert r.status_code == 200, r.text[:300]
    assert not [g for g in GIZLI if g in r.text]
    assert {k["tesis"] for s in r.json()["satirlar"] for k in s["tesis_kirilimi"]} == {E_A01}
