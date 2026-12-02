"""Tur 88-P — dönem özeti "Tasarruf oranı" (1. kutu): tasarruf TL ÷ aynı kalemlerin diğer-teklif-ortalamasıyla TL maliyeti.

Pay ve payda AYNI kalem kümesinden (başlık toplamına giren, kuru bilinen); payda yok/0 → None ("veri yok", 0 değil);
kilitli raporda değer null + kilit nedeni."""
import pytest

from app.services import hazir_raporlar as H
from app.services.analytics import donem_ozeti as DO
from tests.test_t41a_donem_ozeti import Q3, c  # noqa: F401  (fikstür)


def _k(up, diger, q, kur=1.0, pb="TL", guven=None, pid=1):
    fark = (diger - up) * q if diger is not None else None
    return {"product_id": pid, "currency": pb, "unit_price": up, "diger_fiyat": diger, "quantity": q, "kur": kur,
            "ort_tasarruf": None if fark is None else round(fark, 2),
            "ort_tasarruf_try": None if (fark is None or kur is None) else round(fark * kur, 2),
            "secilen_eslesme": "parmak_izi" if guven else "fiyat", "secilen_guven": guven}


def test_oran_olumlu_ayni_kalem_kumesi():
    t = DO._tasarruf_toplami([_k(90, 100, 10), _k(45, 50, 20, pid=2)])
    # tasarruf (10×10 + 5×20) = 200; taban (100×10 + 50×20) = 2000 → %10,0
    assert t["tl"] == 200 and t["oran_taban_tl"] == 2000 and t["oran_pct"] == 10.0 and t["oran_kalem"] == 2


def test_oran_olumsuz_eksi_kalir():
    t = DO._tasarruf_toplami([_k(120, 100, 10)])
    assert t["tl"] == -200 and t["oran_pct"] == -20.0


def test_oran_kur_ile_tl_karsiligi_ve_dusuk_guvenli_disarida():
    # USD kalem kur 30: tasarruf (11−10)×5×30 = 150, taban 11×5×30 = 1650; düşük güvenli kalem pay ve paydaya girmez
    t = DO._tasarruf_toplami([_k(10, 11, 5, kur=30.0, pb="USD"), _k(1, 1000, 1, guven="dusuk", pid=2)])
    assert t["oran_taban_tl"] == 1650 and t["oran_pct"] == round(150 / 1650 * 100, 1)
    assert t["dusuk_guven"]["kalem"] == 1


def test_payda_yoksa_veri_yok_sifir_degil():
    assert DO._tasarruf_toplami([])["oran_pct"] is None                       # kıyaslanan kalem yok
    t = DO._tasarruf_toplami([_k(0, 0, 10)])                                  # diğer tutarı 0 → bölünmez
    assert t["oran_pct"] is None and t["oran_taban_tl"] is None
    t = DO._tasarruf_toplami([_k(90, 100, 10, kur=None)])                     # kur yok: TL karşılığı yok
    assert t["oran_pct"] is None


def test_hazir_raporda_birinci_kutu_oran_alt_satir_tabani_soyler(c):  # noqa: F811
    uc = c.get("/api/quotes/donem-ozeti", params=Q3).json()
    b = c.get("/api/raporlar/hazir/donem-ozeti", params=Q3).json()
    s0 = b["sayilar"][0]
    assert s0["anahtar"] == "tasarruf_oran" and s0["birim"] == "%"
    assert s0["deger"] == uc["tasarruf_ilk_n"]["oran_pct"] is not None
    assert s0["alt"].startswith("taban: ") and "diğer-teklif tutarı" in s0["alt"]
    assert len(b["sayilar"]) <= 6
    assert "tasarruf_tl" not in {x["anahtar"] for x in b["sayilar"]}                 # tutar cevap cümlesinde
    assert f"{H.tl(uc['tasarruf_ilk_n']['tl'])} tasarruf ettik" in b["cevap"]


def test_kilitli_raporda_oran_null_ve_kilit_nedeni(c, db_path):  # noqa: F811
    r = next(x for x in H.RAPORLAR if x.id == "donem-ozeti")
    import sqlite3
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        out = H.calistir(conn, r, H.Baglam(None, None, [], None, {}, frozenset()), kilit_metni="Teklif dökümü yüklenmemiş")
    finally:
        conn.close()
    s0 = next(x for x in out["sayilar"] if x["anahtar"] == "tasarruf_oran")
    assert s0["deger"] is None and s0["neden"] == "Teklif dökümü yüklenmemiş" and "alt" not in s0


def test_sayi_alani_alt_yalniz_deger_varken():
    assert DO._tasarruf_toplami([_k(90, 100, 10)])["oran_taban_tl"] == 1000
    with pytest.raises(StopIteration):
        next(x for x in H.RAPORLAR if x.id == "donem-ozeti" and x.sayilar[0].anahtar != "tasarruf_oran")
