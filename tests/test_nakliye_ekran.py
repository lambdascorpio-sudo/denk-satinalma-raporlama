"""Mesaj 29 — nakliye EKRANLARI sunucu sözleşmesi (m29b): sipariş çekmecesi Nakliye satırı (kesin / olası / yok /
teklifteki yükleme tipi + çelişki), Analizler › Nakliye (bağlantı sınıfları, ayrı ödediklerimiz, teklif yükleme tipi
dağılımı), Ayarlar canlı önizleme + BT listesi, Bulgular çelişki satırı, Raporlar "Nakliye ve ticari şartlar".
KAPI kararları: 1) olası bağ TOPLAMLARA GİRMEZ · 2) çelişki = ayrı, düşük önem bulgu satırı. Fixture uydurmadır."""
import sqlite3

import pytest

from tests.test_veri_girisi import NAKLIYE_KURALI, SIZINTI, _kural, nakliyeli  # noqa: F401 (fixture)


def _quote_tipi(db_path, qid, tip):
    c = sqlite3.connect(db_path)
    c.execute("UPDATE quotes SET yukleme_tipi = ? WHERE id = ?", (tip, qid))
    c.commit()
    c.close()


# ─── Sipariş çekmecesi › Özet › Nakliye ──────────────────────────────────────────────────────────────────────────

def test_cekmece_kesin_ve_olasi_ayri_olasi_toplama_girmez(nakliyeli):
    _kural(nakliyeli)
    d = nakliyeli.get("/api/orders/1").json()["nakliye"]
    assert d["durum"] == "kesin"
    assert d["ayri_nakliye"]["tutar_try"] == 50.0 and d["nakliye_mal_orani_pct"] == 5.0
    o = d["olasi"]
    assert o["tutar_try"] == 30.0 and o["kaynak"][0]["order_no"] == "UP-2" and o["kaynak"][0]["gun_farki"] == 5
    assert o["nakliye_mal_orani_pct"] == 3.0 and "toplamlara girmez" in o["not"]
    assert "± 15 gün" in d["olasi_kurali"] and d["kesin_kurali"]


def test_cekmece_teklifteki_yukleme_tipi_ve_celiski(nakliyeli, db_path):
    _kural(nakliyeli)
    d = nakliyeli.get("/api/orders/1").json()["nakliye"]
    # bağlı teklif = seçilen tedarikçinin (Bir) mal kalemi teklifi → nakliye hariç; çelişki yok
    assert d["teklif"] == {"yukleme_tipi": "nakliye_haric", "etiket": "Nakliye hariç", "karisik": False,
                           "teklif": 1, "teklif_no": "T-1"}
    assert d["celiski"] is False
    _quote_tipi(db_path, 1, "nakliye_dahil")
    d = nakliyeli.get("/api/orders/1").json()["nakliye"]
    assert d["teklif"]["yukleme_tipi"] == "nakliye_dahil" and d["celiski"] is True
    _quote_tipi(db_path, 1, None)
    d = nakliyeli.get("/api/orders/1").json()["nakliye"]
    assert d["teklif"]["yukleme_tipi"] is None and d["celiski"] is False          # bilinmiyor: veri yok, çelişki yok


def test_cekmece_yok_ve_yalniz_nakliye_siparisi(nakliyeli):
    _kural(nakliyeli)
    y = nakliyeli.get("/api/orders/4").json()["nakliye"]
    assert y["durum"] == "yok" and y["ayri_nakliye"] == {"yok": "dahil olabilir, bilinmiyor"} and y["olasi"] is None
    assert y["teklif"] is None and y["celiski"] is False
    z = nakliyeli.get("/api/orders/2").json()["nakliye"]                          # UP-2: yalnız nakliye
    assert z["siparis_yalniz_nakliye"] is True
    assert z["bagli_mal_siparisi"]["order_no"] == "UP-1" and z["bagli_mal_siparisi"]["gun_farki"] == -5
    b = nakliyeli.get("/api/orders/3").json()["nakliye"]                          # UP-3: pencere dışı
    assert b["siparis_yalniz_nakliye"] is True and b["bagli_mal_siparisi"] is None


def test_cekmece_kural_yokken_teklif_bilgisi_doner_celiski_yok(nakliyeli):
    d = nakliyeli.get("/api/orders/1").json()["nakliye"]
    assert d["kural_tanimli"] is False and d["durum"] == "yok" and d["celiski"] is False
    assert d["teklif"]["yukleme_tipi"] == "nakliye_haric"


# ─── Analizler › Nakliye ─────────────────────────────────────────────────────────────────────────────────────────

def test_analiz_baglanti_siniflari_ve_kesin_oran(nakliyeli):
    _kural(nakliyeli)
    a = nakliyeli.get("/api/analytics/nakliye").json()
    b = a["baglanti"]
    # kesin: UP-1 (50, mal 1000) + UP-5 (firma B, 777777.77/777777.77) · olası: UP-2 (UP-1'e 5 gün) · bağlanamayan: UP-3
    assert (b["kesin"]["siparis"], b["olasi"]["siparis"], b["baglanamayan"]["siparis"]) == (2, 1, 1)
    assert b["olasi"]["nakliye_try"] == 30.0 and b["baglanamayan"]["nakliye_try"] == 40.0
    assert b["kesin"]["nakliye_try"] == pytest.approx(50 + 777777.77)
    # m29c tek tanım: kesin nakliye / ayrı nakliye ödediğimiz tedarikçilerin malı (bu fixture'da ikisi karışık siparişte)
    assert a["malin_yuzdesi"]["oran_pct"] == pytest.approx(round((50 + 777777.77) / (1000 + 777777.77) * 100, 2))
    assert a["pencere_gun"] == 15 and "± 15 gün" in a["baglanti_kurali"]
    t = a["toplam"]
    assert t["harcama_payi_pct"] == pytest.approx(round(t["nakliye_try"] / (t["nakliye_try"] + t["mal_try"]) * 100, 2))
    ted = {x["tedarikci"]: x for x in a["tedarikci"]}
    assert (ted["Uyd Ted Bir"]["siparis_kesin"], ted["Uyd Ted Bir"]["siparis_olasi"],
            ted["Uyd Ted Bir"]["siparis_baglanamayan"]) == (1, 1, 1)


def test_analiz_ayri_odenen_ve_teklif_yukleme_dagilimi(nakliyeli):
    _kural(nakliyeli)
    a = nakliyeli.get("/api/analytics/nakliye").json()
    ao = a["ayri_odenen"]
    assert (ao["nakliyeli"]["tedarikci"], ao["nakliyesiz"]["tedarikci"]) == (2, 1)
    assert ao["nakliyesiz"]["mal_try"] == 500.0 and ao["nakliyesiz"]["not"] == "dahil olabilir, bilinmiyor"
    ty = a["teklif_yukleme"]
    assert ty["teklif"] == 2 and ty["bilinen"] == 2 and ty["veri_yok"] is False
    assert {x["yukleme_tipi"]: (x["teklif"], x["pay_pct"]) for x in ty["dagilim"]} == {
        "nakliye_haric": (1, 50.0), "nakliye_dahil": (1, 50.0)}
    ted = {x["tedarikci"]: x for x in a["tedarikci"]}
    assert ted["Uyd Ted Bir"]["teklif_yukleme"] == {"nakliye_haric": 1}
    assert a["ayri_nakliyesiz_tedarikci"]["ilk"][0]["teklif_yukleme"] == {"nakliye_dahil": 1}
    # yıl kapsamı teklif tarihinin yılı: 2025'te teklif yok → veri yok (0 değil)
    y = nakliyeli.get("/api/analytics/nakliye", params={"year": 2025}).json()["teklif_yukleme"]
    assert y["teklif"] == 0 and y["veri_yok"] is True and y["dagilim"] == []


def test_analiz_firma_kapsami_teklif_dagilimi_sizmaz(nakliyeli, db_path):
    from tests.test_t32a_yetki_profilleri import _istemci, _kullanici, _profil
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO quotes(id, internal_req_no, supplier_id, company_id, product_id, price, quantity, currency, "
              "quote_date, yukleme_tipi) VALUES (9, 'T-9', 3, 2, 1, 777777.77, 1, 'TRY', '2026-01-05', 'kargo')")
    c.commit()
    c.close()
    _kural(nakliyeli)
    assert nakliyeli.get("/api/analytics/nakliye").json()["teklif_yukleme"]["teklif"] == 3
    pid = _profil(nakliyeli, "P Nakliye E", [1])
    _kullanici(nakliyeli, "uyd_nakliye_e", pid)
    k = _istemci("uyd_nakliye_e")
    r = k.get("/api/analytics/nakliye")
    assert r.status_code == 200 and SIZINTI not in r.text
    j = r.json()
    assert j["teklif_yukleme"]["teklif"] == 2 and "kargo" not in {x["yukleme_tipi"] for x in j["teklif_yukleme"]["dagilim"]}
    assert j["baglanti"]["kesin"]["siparis"] == 1 and j["ayri_odenen"]["nakliyeli"]["tedarikci"] == 1


# ─── Ayarlar: canlı önizleme + BT listesi ────────────────────────────────────────────────────────────────────────

def test_ayarlar_onizleme_kaydetmez_ve_supheliyi_isaretler(nakliyeli):
    govde = {"kurallar": NAKLIYE_KURALI["kurallar"] + [{"tur": "ad", "deger": "Uyd Vida"}], "pencere_gun": 3}
    r = nakliyeli.post("/api/settings/nakliye/onizle", json=govde)
    assert r.status_code == 200, r.text
    o = r.json()
    k1, k2 = o["kurallar"]
    assert (k1["tur"], k1["kalem"], k1["siparis"]) == ("kod", 4, 4)
    assert (k2["tur"], k2["kalem"]) == ("ad", 3)
    assert o["toplam"]["kalem"] == 7
    supheli = {x["ad"]: x["supheli"] for x in o["ornek"]}
    assert supheli == {"Uyd Vida": True, "Uyd Nakliye Gideri": False}
    assert o["pencere_gun"] == 3 and "± 3 gün" in o["baglanti_kurali"]
    # kaydedilmedi: kayıtlı kural hâlâ boş
    assert nakliyeli.get("/api/settings/nakliye/oneri").json()["mevcut"] == []
    assert nakliyeli.post("/api/settings/nakliye/onizle", json={"kurallar": [{"tur": "x", "deger": "a"}]}).status_code == 400
    assert nakliyeli.post("/api/settings/nakliye/onizle",
                          json={"kurallar": [], "pencere_gun": 999}).status_code == 400


def test_ayarlar_onizleme_yalniz_yonetici(nakliyeli):
    from tests.test_t32a_yetki_profilleri import _istemci, _kullanici, _profil
    pid = _profil(nakliyeli, "P Nakliye O", None)
    _kullanici(nakliyeli, "uyd_nakliye_o", pid)
    k = _istemci("uyd_nakliye_o")
    assert k.post("/api/settings/nakliye/onizle", json=NAKLIYE_KURALI).status_code == 403


def test_ayarlar_bt_listesi_sekiz_sutun_ve_pencere(nakliyeli):
    o = nakliyeli.get("/api/settings/nakliye/oneri").json()
    assert o["pencere_gun"] == 15
    s = o["bt"]["sutunlar"]
    assert len(s) == 8 and [x["dokum"] for x in s].count("Teklif") == 4
    tg = next(x for x in s if x["sutun"] == "Teslim Günü")
    assert (tg["bugun"], tg["dolu"], tg["toplam"]) == ("kismi", 1, 2)          # fixture: bir teklifte 7 gün
    assert all(x["bugun"] == "yok" for x in s if x["sutun"] != "Teslim Günü")
    assert "Yükleme Tipi" in o["bt"]["zaten_var"]


# ─── Bulgular: çelişki satırı (KAPI kararı 2) ────────────────────────────────────────────────────────────────────

def _bulgu(c, **p):
    j = c.get("/api/bulgular/", params=p).json()
    items = j["items"] if isinstance(j, dict) else j
    return next(b for b in items if b["kural"] == "nakliye-celiski")


def test_bulgu_celiski_kural_yokken_veri_yok_sonra_temiz_sonra_bulgu(nakliyeli, db_path):
    b = _bulgu(nakliyeli)
    assert b["hesap"] == "veri_yok" and b["sayi"] is None and "kural" in b["neden"]
    _kural(nakliyeli)
    b = _bulgu(nakliyeli)
    assert b["hesap"] == "temiz" and b["sayi"] == 0 and b["tutar_try"] is None and b["grup"] == "kalite"
    _quote_tipi(db_path, 1, "nakliye_dahil")
    b = _bulgu(nakliyeli)
    assert b["hesap"] == "bulgu" and b["sayi"] == 1 and b["tutar_try"] is None       # para dışı: düşük önem
    assert b["kanit"]["satirlar"][0]["ad"] == "UP-1"
    assert b["kanit"]["satirlar"][0]["cekmece"] == {"kind": "siparis", "id": 1}
    # çekmece ile aynı tanım
    assert nakliyeli.get("/api/orders/1").json()["nakliye"]["celiski"] is True


def test_bulgu_celiski_tekliflerde_yukleme_tipi_yokken_veri_yok(nakliyeli, db_path):
    _quote_tipi(db_path, 1, None)
    _quote_tipi(db_path, 2, None)
    _kural(nakliyeli)
    b = _bulgu(nakliyeli)
    assert b["hesap"] == "veri_yok" and "Yükleme Tipi" in b["neden"]


# ─── Raporlar: "Nakliye ve ticari şartlar" ───────────────────────────────────────────────────────────────────────

def test_raporlar_nakliye_konusu_ve_sayilar_ekran_ucuna_esit(nakliyeli, db_path):
    _kural(nakliyeli)
    _quote_tipi(db_path, 1, "nakliye_dahil")
    kat = nakliyeli.get("/api/raporlar/katalog").json()
    konular = kat["konular"] if isinstance(kat, dict) else kat
    k = next(x for x in konular if x["anahtar"] == "nakliye")
    assert k["ad"] == "Nakliye ve ticari şartlar"
    assert [r["id"] for r in k["raporlar"]] == ["nakliye-tedarikci", "en-ucuz-toplam", "sart-farki",
                                                 "nakliye-ayri-odenen"]          # m29-raporlar sırası (m29c)
    ekran = nakliyeli.get("/api/analytics/nakliye").json()
    r = nakliyeli.get("/api/raporlar/hazir/nakliye-tedarikci").json()
    s = {x["anahtar"]: x["deger"] for x in r["sayilar"]}
    assert s["nakliye"] == ekran["toplam"]["nakliye_try"] and s["olasi"] == ekran["baglanti"]["olasi"]["siparis"] == 1
    assert s["kesin_oran"] == ekran["malin_yuzdesi"]["oran_pct"]
    assert r["tablo"]["satirlar"][0]["kayit"]["tur"] == "tedarikci"
    r2 = nakliyeli.get("/api/raporlar/hazir/nakliye-ayri-odenen").json()
    s2 = {x["anahtar"]: x["deger"] for x in r2["sayilar"]}
    assert (s2["nakliyeli"], s2["nakliyesiz"]) == (2, 1)
    r3 = nakliyeli.get("/api/raporlar/hazir/sart-farki").json()
    s3 = {x["anahtar"]: x["deger"] for x in r3["sayilar"]}
    g = nakliyeli.get("/api/quotes/comparisons", params={"status": "fark_var"}).json()
    assert s3["grup"] == g["total"] == 1
    # iki teklif de nakliye dahil → toplam maliyet farkı BİLİNİR; teslim günü biri boş → şart notu var
    assert s3["sartli"] == 1 and s3["bilinen"] == 1


def test_raporlar_nakliye_kural_yokken_null_ve_neden(nakliyeli):
    r = nakliyeli.get("/api/raporlar/hazir/nakliye-tedarikci").json()
    for x in r["sayilar"]:
        assert x["deger"] is None and x["neden"], x
