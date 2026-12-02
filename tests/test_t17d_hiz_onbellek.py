"""Tur 17 T17D — hız: önbellekli hesaplar (içgörü önbelleği, veri sürümü anahtarı) ve saf yardımcı hızlandırmaları.
Uydurma fixture (test_t7d_risk_ozet_bulgular._seed); gerçek veri YOK.

Sözleşme (KAPI 17D): önbellek bayat sayı göstermez — HER yazma (başka bağlantının commit'i: içe aktarma, düzeltme,
silme) önbelleği geçersiz kılar; yanıt önbelleksiz hesapla BİREBİR aynıdır; firma yetkisi kümeleri karışmaz;
çağıranın aldığı kopya değiştirilse de önbellek bozulmaz; eşzamanlı istekler aynı hesabı bir kez yapar."""
import copy
import sqlite3
import threading
from datetime import datetime

import pytest

from tests.test_t7d_risk_ozet_bulgular import A, C, _kullanici, _seed

# Önbelleğe alınan hesapları kullanan uçlar (T17D)
UCLAR = [
    "/api/analiz/ozet-ek", "/api/analiz/risk-turleri", "/api/analiz/fiyat", "/api/analytics/uyum",
    "/api/analytics/risk", "/api/analytics/risk?limit=500", "/api/analytics/supplier-scorecard",
    "/api/products/?sort_by=total_spend&sort_dir=desc&page=1&page_size=500",
    "/api/quotes/savings?limit=50&offset=0", "/api/quotes/summary?tasarruf=true",
    "/api/suppliers/?page=1&page_size=1&ozet=true", "/api/bulgular/",
    "/api/quotes/comparisons?sort_by=overpaid&sort_dir=desc&page=1&page_size=200",
    "/api/quotes/comparisons?search=urun&page=1&page_size=200",
    "/api/suppliers/?sekme=stratejik&page=1&page_size=1",
]


@pytest.fixture
def ortam(admin_client, db_path):
    _seed(db_path)
    for k, v in [("analiz_tek_kaynak_esik_tl", 100), ("risk_kilit_kisi_min_siparis", 2)]:
        assert admin_client.put(f"/api/settings/{k}", json={"value": str(v)}).status_code == 200
    return admin_client


def _al(c, yol):
    r = c.get(yol)
    assert r.status_code == 200, (yol, r.text)
    return r.json()


def _onbelleksiz(c, yol):
    from app.services.analytics import icgoru as I
    I.onbellek_temizle()
    return _al(c, yol)


def _yaz(db_path, sql, *p):
    """Başka bir bağlantının commit'i — içe aktarma / veri düzeltme / silme gibi (önbelleği TEMİZLEMEDEN)."""
    c = sqlite3.connect(db_path)
    c.execute(sql, p)
    c.commit()
    c.close()


@pytest.mark.parametrize("yol", UCLAR)
def test_onbellekli_yanit_onbelleksizle_birebir(ortam, yol):
    ilk = _onbelleksiz(ortam, yol)
    assert _al(ortam, yol) == ilk                       # sıcak önbellek: aynı yanıt
    assert _al(ortam, yol) == ilk


@pytest.mark.parametrize("yol", UCLAR)
def test_yazma_onbellegi_gecersiz_kilar(ortam, db_path, yol):
    """Commit sonrası yanıt, önbellek temizlenmiş taze hesapla AYNI (bayat sayı yok)."""
    _al(ortam, yol)                                     # önbelleği doldur
    _yaz(db_path, "UPDATE order_items SET unit_price = unit_price * 3, amount_excl_tax = amount_excl_tax * 3 "
                  "WHERE id IN (SELECT MIN(id) FROM order_items)")
    _yaz(db_path, "UPDATE purchase_orders SET approval_date = '2025-03-21' WHERE id = 2")
    sonra = _al(ortam, yol)
    assert sonra == _onbelleksiz(ortam, yol)


def test_yazma_sayiyi_gercekten_degistirir_ve_onbellek_izler(ortam, db_path):
    """Geçersizleşme boşa değil: yazma Özet'in harcama/fiyat sayısını değiştirir ve önbellekli uç YENİ sayıyı verir."""
    once = _al(ortam, "/api/analiz/fiyat")
    _al(ortam, "/api/analiz/fiyat")
    _yaz(db_path, "UPDATE order_items SET unit_price = unit_price * 7, amount_excl_tax = amount_excl_tax * 7")
    sonra = _al(ortam, "/api/analiz/fiyat")
    assert sonra != once
    assert sonra == _onbelleksiz(ortam, "/api/analiz/fiyat")


def test_ayar_degisince_gecersiz(ortam):
    """Ayar (settings tablosu) da veridir: tasarruf penceresi değişince Teklifler özeti yeniden hesaplanır."""
    yol = "/api/quotes/savings?limit=50&offset=0"
    _al(ortam, yol)
    assert ortam.put("/api/settings/analiz_tasarruf_pencere_gun", json={"value": "1"}).status_code == 200
    assert _al(ortam, yol) == _onbelleksiz(ortam, yol)


@pytest.mark.parametrize("yol", ["/api/analiz/ozet-ek", "/api/analytics/uyum", "/api/analytics/risk",
                                 "/api/products/?sort_by=total_spend&sort_dir=desc&page=1&page_size=500",
                                 "/api/analiz/risk-turleri"])
def test_yetki_kumeleri_karismaz(ortam, yol):
    """Anahtar firma yetkisini ve süzgeci taşır: A+C izleyicisi yöneticinin (B dahil) sonucunu almaz; tersi de."""
    iz = _kullanici(ortam, "izl17d", firmalar=[A, C])
    for _ in range(2):
        y = _al(ortam, yol)
        i = _al(iz, yol)
        assert "GIZLI" not in str(i)
        assert i == _onbelleksiz(iz, yol)
        assert y == _onbelleksiz(ortam, yol)


def test_yil_firma_suzgeci_anahtarda(ortam):
    yol = "/api/analiz/ozet-ek"
    tum = _al(ortam, yol)
    a = _al(ortam, f"{yol}?company_id={A}")
    assert a == _onbelleksiz(ortam, f"{yol}?company_id={A}")
    assert _al(ortam, yol) == tum


def test_kopya_degistirilse_de_onbellek_bozulmaz(ortam):
    from app.database import get_db
    from app.services.analytics import tasarruf as T
    from app.services.analytics import icgoru as I
    conn = get_db()
    try:
        ilk = T.tasarruf(conn)
        saf = copy.deepcopy(ilk)
        ilk["basis"]["items_total"] = -1
        for k in ilk["items"]:
            k["saving"] = -999
        ilk["rows"].clear()
        assert T.tasarruf(conn) == saf
        ks = I.kapsam_kalemleri(conn, None, None)
        n = len(ks)
        ks[0]["unit_price"] = -1
        ks.pop()
        ks2 = I.kapsam_kalemleri(conn, None, None)
        assert len(ks2) == n and ks2[0]["unit_price"] != -1
    finally:
        conn.close()


def test_tek_yapim_esz_istekte_bir_kez_hesaplar(ortam):
    from app.services.analytics import icgoru as I
    sayac = []
    kapi = threading.Event()

    def kur():
        sayac.append(1)
        kapi.wait(2)
        return {"deger": 42}

    sonuc = []
    ts = [threading.Thread(target=lambda: sonuc.append(I._onbellekten("t17d_deneme", None, kur))) for _ in range(5)]
    for t in ts:
        t.start()
    kapi.set()
    for t in ts:
        t.join(10)
    assert len(sonuc) == 5 and all(s == {"deger": 42} for s in sonuc)
    assert len(sayac) == 1


def test_tek_yapim_hata_kilit_birakir(ortam):
    from app.services.analytics import icgoru as I

    def bozuk():
        raise RuntimeError("x")
    with pytest.raises(RuntimeError):
        I._onbellekten("t17d_hata", None, bozuk)
    assert I._onbellekten("t17d_hata", None, lambda: 7) == 7
    assert not I._YAPIMDA


def test_hizli_kopya_deepcopy_esi():
    from collections import Counter
    from decimal import Decimal
    from app.services.analytics.icgoru import hizli_kopya
    ortak = {"a": 1}
    v = {"x": [ortak, ortak, {"s": {1, 2}, "c": Counter("aab"), "t": (1, [2])}], "d": Decimal("0.1"), "n": None}
    k = hizli_kopya(v)
    assert k == copy.deepcopy(v)
    assert k["x"][0] is k["x"][1] and k["x"][0] is not ortak           # takma ad korunur, asıl paylaşılmaz
    k["x"][2]["s"].add(3)
    k["x"][2]["c"]["z"] += 1
    k["x"][2]["t"][1].append(9)
    assert v["x"][2]["s"] == {1, 2} and "z" not in v["x"][2]["c"] and v["x"][2]["t"] == (1, [2])


@pytest.mark.parametrize("zaman", ["10.01.2025 10:00:00", "31.02.2024 10:00:00", "00.01.2024 10:00:00",
                                   "01.13.2024 10:00:00", "01.01.0000 10:00:00", "01.01.2024 24:00:00",
                                   "01.01.2024 23:60:00", "01.01.2024 23:59:60", "29.02.2024 23:59:59",
                                   "29.02.2023 01:00:00", "01.01.2100 00:00:00", "01.01.2024\t\t23:59:59"])
def test_onay_zamani_strptime_ile_ayni(zaman):
    from app.routers.analytics import _parse_approvals
    r = _parse_approvals(f"1 - Onayci Bir / {zaman}", yer_tutucu_dahil=True)
    try:
        beklenen = datetime.strptime(" ".join(zaman.split()), "%d.%m.%Y %H:%M:%S")
    except ValueError:
        beklenen = None
    assert len(r) == 1 and r[0]["ts"] == beklenen


def test_saf_yardimci_onbellegi_turleri_ayirir():
    """lru_cache(typed=True): 1, 1.0 ve True aynı anahtar SAYILMAZ (Excel sayı artığı kuralı türe bağlı)."""
    from app.services.analytics import metrikler as M
    from app.services.analytics.icgoru import _ondalik
    from app.services.analytics.tasarruf import _tarih
    from app.services.kimlik import numara_anahtari
    assert numara_anahtari(True) == "TRUE" and numara_anahtari(1) == "1" and numara_anahtari(1.0) == "1"
    assert numara_anahtari(1.5) == "1.5" and numara_anahtari("001") == "1"
    assert numara_anahtari("001", bastaki_sifir=False) == "001" and numara_anahtari("001", False) == "001"
    assert numara_anahtari(["liste"]) == "['LİSTE']"                  # hashlenemeyen girdi: önbelleksiz hesap
    assert M.birim("kg") == "KG" and M.birim(1.0) == "" and M.para_birimi(None) == "TL"
    assert str(_ondalik(0.1)) == "0.1" and str(_ondalik(1)) == "1" and str(_ondalik(1.0)) == "1.0"
    assert _tarih("2025-01-05 10:00") == _tarih("2025-01-05") and _tarih("x") is None and _tarih(None) is None
