"""m29c — Nakliye analizi TEK oran tanımı + 4. hazır rapor + KAPI kararı 1'in teklif toplam maliyetine etkisi.

Kök neden (demo kopyası, KAPI ekran görüntüsü): başlık/şerit "malın %71,2'si" = kesin nakliye / YALNIZ karışık
siparişlerin malı; tablo satırı = tedarikçinin TÜM nakliyesi (olası + bağlanamayan dahil) / TÜM malı; Toplam satırı
Mal = TÜM tedarikçilerin malı (4,0 Mr), Nakliye = tüm nakliye. Üç farklı pay/payda. Tek tanım: kesin bağlı nakliye /
ayrı nakliye ödediğimiz tedarikçilerin mal tutarı; Toplam = satırların toplamı. Fixture uydurmadır."""
import sqlite3

import pytest

from tests.test_veri_girisi import _kural, nakliyeli  # noqa: F401 (fixture)

KESIN = 50 + 777777.77                      # UP-1 (Bir) + UP-5 (Üç) — mal kalemiyle aynı siparişte


def _sql(db_path, *komutlar):
    c = sqlite3.connect(db_path)
    for k in komutlar:
        c.execute(*k) if isinstance(k, tuple) else c.execute(k)
    c.commit()
    c.close()


def _yalniz_mal_siparisi(db_path):
    """Bir'e pencere DIŞINDA (UP-3'ten > 15 gün) yalnız mal siparişi: tedarikçinin malı karışık siparişten büyük."""
    _sql(db_path,
         "INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate) "
         "VALUES (6, 'UP-6', 1, 1, '2026-06-01', 'TRY', 1.0)",
         "INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax) VALUES (6, 1, 20, 100, 2000)")


def _ted(a):
    return {x["tedarikci"]: x for x in a["tedarikci"]}


# ─── 1. Tek tanım: başlık = şerit = tablo satırları = Toplam ─────────────────────────────────────────────────────

def test_malin_yuzdesi_tek_tanim_satirlar_toplami_toplam_satiri(nakliyeli, db_path):
    _yalniz_mal_siparisi(db_path)
    _kural(nakliyeli)
    a = nakliyeli.get("/api/analytics/nakliye").json()
    m = a["malin_yuzdesi"]
    mal = 3000 + 777777.77                  # ayrı nakliye ödediğimiz iki tedarikçinin (Bir, Üç) TÜM malı
    assert m["nakliye_try"] == pytest.approx(KESIN) and m["mal_try"] == pytest.approx(mal)
    assert m["oran_pct"] == round(KESIN / mal * 100, 2)
    # satırların toplamı = Toplam satırı (aynı küme, aynı alanlar)
    assert sum(x["nakliye_kesin_try"] or 0 for x in a["tedarikci"]) == pytest.approx(m["nakliye_try"])
    assert sum(x["mal_try"] or 0 for x in a["tedarikci"]) == pytest.approx(m["mal_try"])
    assert m["tedarikci"] == a["tedarikci_sayisi"] == len(a["tedarikci"]) == 2 and a["tedarikci_diger"] is None
    # satır oranı da kesin / mal — olası (30) ve bağlanamayan (40) paya girmez
    b = _ted(a)["Uyd Ted Bir"]
    assert (b["nakliye_kesin_try"], b["nakliye_olasi_try"], b["nakliye_baglanamayan_try"]) == (50.0, 30.0, 40.0)
    assert b["nakliye_try"] == 120.0 and b["mal_try"] == 3000.0 and b["oran_pct"] == round(50 / 3000 * 100, 2)
    # olası + bağlanamayan ayrı; üçü birlikte başlıktaki "nakliye kalemlerine ödedik" tutarı
    assert (m["olasi_try"], m["baglanamayan_try"]) == (30.0, 40.0)
    assert m["nakliye_try"] + m["olasi_try"] + m["baglanamayan_try"] == pytest.approx(a["toplam"]["nakliye_try"])
    assert a["baglanti"]["kesin"]["nakliye_try"] == pytest.approx(m["nakliye_try"])
    assert "oran_pct" not in a["baglanti"]["kesin"]          # ikinci (eşli sipariş) tanım kalmadı
    assert "paya da paydaya da girmez" in m["kural"] and "Toplam = satırların toplamı" in m["kural"]


def test_ayri_odenen_cubugu_ayni_kume(nakliyeli, db_path):
    _yalniz_mal_siparisi(db_path)
    _kural(nakliyeli)
    a = nakliyeli.get("/api/analytics/nakliye").json()
    ao, m, t = a["ayri_odenen"], a["malin_yuzdesi"], a["toplam"]
    assert ao["nakliyeli"]["tedarikci"] == m["tedarikci"] and ao["nakliyeli"]["mal_try"] == pytest.approx(m["mal_try"])
    assert ao["nakliyeli"]["mal_try"] + ao["nakliyesiz"]["mal_try"] == pytest.approx(t["mal_try"])
    assert ao["nakliyeli"]["pay_pct"] == round(m["mal_try"] / t["mal_try"] * 100, 2)


def test_liste_kesikken_diger_satiri_toplami_tamamlar(nakliyeli, db_path):
    from app.database import get_db
    from app.services.analytics import nakliye as N
    _yalniz_mal_siparisi(db_path)
    _kural(nakliyeli)
    conn = get_db()
    try:
        a = N.nakliye_analizi(conn, "", [], ilk=1)
    finally:
        conn.close()
    d, m = a["tedarikci_diger"], a["malin_yuzdesi"]
    assert len(a["tedarikci"]) == 1 and d["tedarikci"] == 1
    assert a["tedarikci"][0]["nakliye_kesin_try"] + d["nakliye_try"] == pytest.approx(m["nakliye_try"])
    assert a["tedarikci"][0]["mal_try"] + d["mal_try"] == pytest.approx(m["mal_try"])


def test_rapor_malin_yuzdesi_ekranla_ayni(nakliyeli, db_path):
    _yalniz_mal_siparisi(db_path)
    _kural(nakliyeli)
    ekran = nakliyeli.get("/api/analytics/nakliye").json()
    r = nakliyeli.get("/api/raporlar/hazir/nakliye-tedarikci").json()
    s = {x["anahtar"]: x["deger"] for x in r["sayilar"]}
    assert s["kesin_oran"] == ekran["malin_yuzdesi"]["oran_pct"]
    sut = [c["anahtar"] for c in r["tablo"]["sutunlar"]]
    assert sut[:4] == ["tedarikci", "mal", "kesin_nakliye", "oran"]       # oran sütunu kesin nakliye / mal
    assert len(r["tablo"]["satirlar"]) == ekran["tedarikci_sayisi"] == 2


# ─── 2. 4. hazır rapor: en ucuz fiyat toplam maliyette en ucuz değildi ───────────────────────────────────────────

def test_rapor_en_ucuz_fiyat_toplamda_degil_popup_ile_ayni(nakliyeli, db_path):
    # Bir 93 nakliye hariç (+ siparişteki KESİN nakliye 50) = 980 · İki 95 nakliye dahil = 950 → ayrışıyor
    _sql(db_path, "UPDATE quotes SET price = 93 WHERE id = 1")
    _kural(nakliyeli)
    pop = nakliyeli.get("/api/orders/1/teklif-karsilastirma").json()
    oz = pop["ticari_ozet"]
    assert oz["durum"] == "ayrisiyor"
    sut = {c["anahtar"]: c for c in pop["sutunlar"]}
    f, t = sut[oz["en_ucuz_fiyat"]], sut[oz["en_ucuz_toplam"]]
    a = nakliyeli.get("/api/analytics/nakliye", params={"ayrisan": True}).json()["ayrisan"]
    assert a["ayrisiyor"] == 1 and a["incelenen"] >= 1
    x = a["satirlar"][0]
    assert x["order_no"] == "UP-1"
    assert (x["en_ucuz_fiyat_tedarikci"], x["en_ucuz_fiyat_toplam_maliyet"]) == (f["tedarikci"], f["toplam_maliyet"])
    assert (x["en_ucuz_toplam_tedarikci"], x["en_ucuz_toplam_maliyet"]) == (t["tedarikci"], t["toplam_maliyet"])
    assert (f["toplam_maliyet"], t["toplam_maliyet"]) == (980.0, 950.0) and x["fark_try"] == 30.0
    assert x["nakliye_bedeli"] == f["nakliye_bedeli"] == 50.0
    # rapor: sayılar ekran ucundan, konu Nakliye ve ticari şartlar, tasarım sırası (2. soru)
    kat = nakliyeli.get("/api/raporlar/katalog").json()
    konular = kat["konular"] if isinstance(kat, dict) else kat
    k = next(z for z in konular if z["anahtar"] == "nakliye")
    assert [r["id"] for r in k["raporlar"]] == ["nakliye-tedarikci", "en-ucuz-toplam", "sart-farki",
                                                 "nakliye-ayri-odenen"]
    r = nakliyeli.get("/api/raporlar/hazir/en-ucuz-toplam").json()
    s = {z["anahtar"]: z["deger"] for z in r["sayilar"]}
    assert s["ayrisan"] == a["ayrisiyor"] == 1 and s["karsilastirilamaz"] == a["karsilastirilamaz"]
    assert len(r["tablo"]["satirlar"]) == 1


def test_rapor_en_ucuz_toplam_yukleme_tipi_yokken_veri_yok(nakliyeli, db_path):
    _sql(db_path, "UPDATE quotes SET yukleme_tipi = NULL")
    _kural(nakliyeli)
    a = nakliyeli.get("/api/analytics/nakliye", params={"ayrisan": True}).json()["ayrisan"]
    assert a["veri_yok"] is True and a["ayrisiyor"] is None and "Yükleme Tipi" in a["neden"]
    r = nakliyeli.get("/api/raporlar/hazir/en-ucuz-toplam").json()
    for z in r["sayilar"]:
        assert z["deger"] is None and z["neden"], z
    assert "ayrisan" not in nakliyeli.get("/api/analytics/nakliye").json()      # istenmezse hesaplanmaz


# ─── 5. KAPI kararı 1 → m29a: nakliye hariç teklifte toplam maliyet yalnız KESİN nakliyeyle ───────────────────────

def test_haric_teklif_toplam_maliyeti_yalniz_kesin_nakliye(nakliyeli, db_path):
    _kural(nakliyeli)
    pop = nakliyeli.get("/api/orders/1/teklif-karsilastirma").json()
    bir = next(c for c in pop["sutunlar"] if c["tedarikci"] == "Uyd Ted Bir")
    # UP-1'in kesin nakliyesi 50; UP-2 olası 30 → toplam maliyete GİRMEZ
    assert bir["nakliye_bedeli"] == 50.0 and bir["toplam_maliyet"] == bir["toplam_tl"] + 50.0


def test_yalniz_olasi_nakliyede_haric_toplam_bilinmiyor_popup_ve_grup_tutarli(nakliyeli, db_path):
    _sql(db_path, "DELETE FROM order_items WHERE order_id = 1 AND product_id = 2")   # UP-1'in kesin nakliyesi yok
    _kural(nakliyeli)
    assert nakliyeli.get("/api/orders/1").json()["nakliye"]["durum"] == "olasi"
    pop = nakliyeli.get("/api/orders/1/teklif-karsilastirma").json()
    sut = {c["tedarikci"]: c for c in pop["sutunlar"]}
    assert sut["Uyd Ted Bir"]["toplam_maliyet"] is None and sut["Uyd Ted Bir"]["nakliye_bedeli"] is None
    key = nakliyeli.get("/api/quotes/comparisons").json()["data"][0]["key"]
    grup = nakliyeli.get(f"/api/quotes/comparisons/{key}").json()
    gq = {q["supplier_name"]: q for q in grup["quotes"]}
    assert gq["Uyd Ted Bir"]["toplam_maliyet"] is None                     # grup: hariçte bedel tahmin edilmez
    # nakliye dahil teklif: pop-up ve grup aynı toplam maliyet (fiyat × miktar)
    assert sut["Uyd Ted Iki"]["toplam_maliyet"] == gq["Uyd Ted Iki"]["toplam_maliyet"] == 950.0
    # olası nakliye en ucuz fiyatın toplamını "bilinir" yapmaz → ayrışma iddia edilmez
    assert pop["ticari_ozet"]["durum"] in ("ayni", "karsilastirilamaz")
    a = nakliyeli.get("/api/analytics/nakliye", params={"ayrisan": True}).json()["ayrisan"]
    assert a["ayrisiyor"] == 0 and a["satirlar"] == []


def test_rapor_en_ucuz_toplam_kural_yokken_veri_yok(nakliyeli, db_path):
    # nakliye kalemi tanımı yoksa bedel kaynağı yok: toplam maliyet = fiyat → ayrışma iddia edilmez, sayı null + neden
    _sql(db_path, "UPDATE quotes SET price = 93 WHERE id = 1")
    a = nakliyeli.get("/api/analytics/nakliye", params={"ayrisan": True}).json()["ayrisan"]
    assert a["veri_yok"] is True and a["ayrisiyor"] is None and "nakliye kalemi tanımı yok" in a["neden"]
