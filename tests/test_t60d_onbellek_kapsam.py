"""Tur 60-D2 (DOGRULAMA-60D B1/B2): Açık siparişler önbellek anahtarlarının KAPSAM ayrımı — regresyon kalkanı.

B1: t48g testleri ikinci kullanıcıyı oluştururken commit atar (yeni veri sürümü → eski girdi zaten okunmaz); kapsam
anahtardan düşse de yeşil kalıyordu. Burada tüm kapsamlar AYNI veri sürümünde (araya commit girmeden) doldurulup
önbellekten okunur; beklenen değer önbellek BYPASS edilerek (önbelleksiz fonksiyon / her kapsamdan önce temiz önbellek)
hesaplanır. B2: katalog anahtarına ham `alt` / `kural` girmez; bellek tavanı anahtar baytını da sayar.
"""
import uuid

import pytest

from tests.test_t47f_acik_siparis import TOHUM, _x
from tests.test_t48d_acik_kuyruk_filtre import EK
from tests.test_t48e_acik_tablo_katalog import KAT

TESIS_1_01, TESIS_1_02, TESIS_2_01 = 11, 12, 21

# Firma yetkisi (tümü / 1 / 2 / hiçbiri) · satınalmacı adı gizli · Benim verilerim (eşleşen / eşleşmeyen ad)
KAPSAMLAR = [dict(izinli=None), dict(izinli={1}), dict(izinli={2}), dict(izinli=set()),
             dict(izinli=None, satinalmaci_gizli=True), dict(izinli=None, siparis_kendi={"EKAYA"}),
             dict(izinli=None, siparis_kendi={"Yok Kisi"}),
             # Tur 77 P2-D (tasarım satır 230, 269): tesis kapsamı. Değer (kimlikler, atanmamış firmalar); nesne `_kapsamda`da
             # kurulur. Aynı firma kapsamında yalnız tesis farkı: anahtardan tesis düşerse ilk yazan öbürüne sızar.
             dict(izinli=None, tesis=((TESIS_1_01,), ())), dict(izinli=None, tesis=((TESIS_1_02,), ())),
             dict(izinli=None, tesis=((TESIS_1_01, TESIS_1_02), ())), dict(izinli=None, tesis=((TESIS_2_01,), ())),
             dict(izinli={1}, tesis=((TESIS_1_01,), ())), dict(izinli=None, tesis=((), (1,))), dict(izinli=None, tesis=((), ()))]


@pytest.fixture
def tohum(db_path, admin_client):
    _x(db_path, TOHUM)
    _x(db_path, EK)
    _x(db_path, "UPDATE purchase_orders SET buyer = 'Ali Veli' WHERE buyer IS NULL;")
    _x(db_path, f"""INSERT INTO tesisler(id, company_id, tesis_kodu, tesis_anahtari) VALUES
        ({TESIS_1_01}, 1, '01', '01'), ({TESIS_1_02}, 1, '02', '02'), ({TESIS_2_01}, 2, '01', '01');
        UPDATE order_items SET tesis_id = {TESIS_1_01} WHERE order_id = 1;
        UPDATE order_items SET tesis_id = {TESIS_1_02} WHERE order_id = 2;
        UPDATE order_items SET tesis_id = {TESIS_2_01} WHERE order_id IN (3, 4);""")
    _kapsamda(dict(izinli=None), lambda c: None)     # ilk açılış tohumdan sonra sürümü bir kez taşır; ölçüm bundan sonra
    return db_path


def _tesis_kapsami(ids, atanmamis):
    """Tasarım satır 180: `TesisKapsami(ids, atanmamis_firmalar)`; modülü tasarımda verilmedi, dört adaydan biri."""
    import importlib
    for m in ("app.database", "app.yetki_profili", "app.auth", "app.services.tesis"):
        sinif = getattr(importlib.import_module(m), "TesisKapsami", None)
        if sinif is not None:
            return sinif(frozenset(ids), frozenset(atanmamis))
    raise LookupError("TesisKapsami yok: yetki çekirdeği (P2) bu dalda değil")


def _kapsamda(s, fn):
    from app.database import gecici_kapsam, get_db
    if "tesis" in s:
        s = {**s, "tesis": _tesis_kapsami(*s["tesis"])}
    with gecici_kapsam(**s):
        conn = get_db()
        try:
            return fn(conn)
        finally:
            conn.close()


def _ozet(kur):
    return {x: sorted((r.get("item_id"), r.get("supplier_id"), r.get("buyer")) for r in kur[x]["satirlar"]
                      if r.get("item_id")) for x in kur}


def test_baglanti_kurallari_onbellegi_kapsamlar_arasi_sizmaz(tohum, admin_client):
    from app.services.analytics import acik_siparis as A
    from app.services.analytics import icgoru as I
    I.onbellek_temizle()
    surum = I.veri_surumu()
    # beklenen: önbelleksiz fonksiyon (baglanti_kurallari), her kapsamdan önce temiz önbellek
    beklenen = []
    for s in KAPSAMLAR:
        I.onbellek_temizle()
        beklenen.append(_ozet(_kapsamda(s, lambda c: A.baglanti_kurallari(c, A.kapsam(c, None, None)))))
    assert len({repr(b) for b in beklenen}) >= 3, "ön koşul: kapsamlar farklı sonuç vermeli"
    for sira in (KAPSAMLAR, list(reversed(KAPSAMLAR))):        # iki doldurma sırası: ilk yazan kim olursa olsun
        I.onbellek_temizle()
        for s in sira:
            _kapsamda(s, lambda c: A.baglanti_kurallari_onbellekli(c, A.kapsam(c, None, None)))
        for s, b in zip(KAPSAMLAR, beklenen):
            assert _ozet(_kapsamda(s, lambda c: A.baglanti_kurallari_onbellekli(c, A.kapsam(c, None, None)))) == b, s
    assert I.veri_surumu() == surum, "ön koşul: test boyunca veri sürümü değişmemeli (araya commit girmedi)"


@pytest.mark.parametrize("kuyruk", ["baglanti", "gecikmis"])
def test_kalem_kimlik_ve_katalog_onbellegi_kapsamlar_arasi_sizmaz(tohum, admin_client, kuyruk):
    from app.services.analytics import acik_siparis as A
    from app.services.analytics import icgoru as I
    I.onbellek_temizle()
    surum = I.veri_surumu()
    beklenen = []
    for s in KAPSAMLAR:                                         # her kapsamdan önce temiz önbellek → sızacak girdi yok
        I.onbellek_temizle()
        beklenen.append(tuple(sorted(_kapsamda(s, lambda c: A._kalem_kimlikleri_hesapla(
            c, A.kapsam(c, None, None), kuyruk, None, None, ())))))
    assert len(set(beklenen)) >= 2, "ön koşul: kapsamlar farklı kalem kümesi vermeli"
    for sira in (KAPSAMLAR, list(reversed(KAPSAMLAR))):
        I.onbellek_temizle()
        for s in sira:
            _kapsamda(s, lambda c: A.kuyruk_kalem_kimlikleri(c, None, None, kuyruk))
            _kapsamda(s, lambda c: A.kuyruk_onbellekli(c, None, None, "t60d2", (kuyruk,), lambda: tuple(sorted(
                A.kuyruk_kalem_kimlikleri(c, None, None, kuyruk)))))
        for s, b in zip(KAPSAMLAR, beklenen):
            assert tuple(sorted(_kapsamda(s, lambda c: A.kuyruk_kalem_kimlikleri(c, None, None, kuyruk)))) == b, s
            assert _kapsamda(s, lambda c: A.kuyruk_onbellekli(c, None, None, "t60d2", (kuyruk,), lambda: None)) == b, s
    assert I.veri_surumu() == surum


def _katalog_girdileri():
    from app.services.analytics import icgoru as I
    return [k for k in list(I._BUYUK) if k[0] == "acik_katalog_bos"]


@pytest.mark.parametrize("kuyruk,gecerli", [("gecikmis", {}), ("fatura", {"alt": "fiyat"}),
                                            ("gelecek", {}), ("baglanti", {})])
def test_katalog_anahtari_ham_alt_kural_ile_buyumez(tohum, admin_client, kuyruk, gecerli):
    from app.services.analytics import icgoru as I
    I.onbellek_temizle()
    r0 = admin_client.get(KAT, params={"kuyruk": kuyruk, **gecerli})
    assert r0.status_code == 200
    for _ in range(25):                                          # geçersiz alt/kural → varsayılan; yanıt aynı
        r = admin_client.get(KAT, params={"kuyruk": kuyruk, "alt": uuid.uuid4().hex, "kural": "x" * 150})
        assert r.status_code == 200 and r.json() == r0.json()
    assert len(_katalog_girdileri()) == 1, _katalog_girdileri()


def test_katalog_gecerli_alt_kural_ayri_anahtar(tohum, admin_client):
    from app.services.analytics import icgoru as I
    I.onbellek_temizle()
    for alt in ("fiyat", "miktar"):
        assert admin_client.get(KAT, params={"kuyruk": "fatura", "alt": alt}).status_code == 200
    for kural in ("a", "b"):
        assert admin_client.get(KAT, params={"kuyruk": "baglanti", "kural": kural}).status_code == 200
    assert len(_katalog_girdileri()) == 4


def test_buyuk_onbellek_tavani_anahtar_baytini_sayar(monkeypatch):
    from app.services.analytics import icgoru as I
    I.onbellek_temizle()
    anahtar = ("t60d2", "k" * 200_000)
    I.buyuk_koy(anahtar, (1,))
    assert I.buyuk_onbellek_bayt() >= I.bellek_boyu(anahtar) + I.bellek_boyu((1,))
    I.onbellek_temizle()
    monkeypatch.setattr(I, "BUYUK_ONBELLEK_BAYT", 100_000)      # değer küçük ama anahtar tavanı tek başına aşıyor
    I.buyuk_koy(anahtar, (1,))
    assert I.buyuk_al(anahtar) is None and I.buyuk_onbellek_bayt() == 0
    I.onbellek_temizle()
