"""m29a (Mesaj 29 · KAPI kararları 3 ve 5): teklif karşılaştırma pop-up'ının ticari şart özeti (en ucuz fiyat ≠ en ucuz
toplam · toplam maliyete göre sıra · şart sayaçları), teklif grubu çekmecesinin teklif başına toplam maliyeti ve
"En ucuz teklif seçilmedi" bulgusunun İKİ sayısı (fiyat farkı + bilinen toplam maliyet farkı) ile satır notu.
Veri UYDURMA (test_veri_girisi.py fikstürü)."""
import sqlite3

from tests.test_veri_girisi import _kural, _teklif_ekle, nakliyeli  # noqa: F401 (fikstür)


def _kars(c):
    return c.get("/api/orders/1/teklif-karsilastirma").json()


def _ad(e, anahtar):
    return next(x["tedarikci"] for x in e["sutunlar"] if x["anahtar"] == anahtar) if anahtar else None


def _yt(db_path, harita):
    c = sqlite3.connect(db_path)
    for qid, yt in harita.items():
        c.execute("UPDATE quotes SET yukleme_tipi = ? WHERE id = ?", (yt, qid))
    c.commit()
    c.close()


# ─── pop-up: ticari şart özeti ───────────────────────────────────────────────────────────────────────────────────

def test_ozet_en_ucuz_fiyat_ayni_zamanda_en_ucuz_toplam(nakliyeli):
    _kural(nakliyeli)
    e = _kars(nakliyeli)
    o = e["ticari_ozet"]
    # Bir (seçilen) hariç 1000 + 50 kesin = 1050 · Iki dahil 950 → fiyatta da toplamda da en ucuz Iki
    assert (_ad(e, o["en_ucuz_fiyat"]), _ad(e, o["en_ucuz_toplam"]), o["durum"]) == ("Uyd Ted Iki", "Uyd Ted Iki", "ayni")
    assert (o["sutun"], o["yukleme_tipi_bilinen"], o["nakliye_bedeli_bilinen"], o["nakliye_bedeli_gereken"]) == (2, 2, 1, 1)
    assert [_ad(e, a) for a in o["toplam_maliyet_sira"]] == ["Uyd Ted Iki", "Uyd Ted Bir"]
    assert o["kural"]


def test_ozet_en_ucuz_fiyat_toplamda_pahali_ayrisir(nakliyeli, db_path):
    # Bir (seçilen) hariç 100 + 50 KESİN nakliye → 1050 (olası 30 girmez, KAPI kararı 1 — m29c) · Iki hariç 95 → bedeli
    # bilinmiyor · Uc dahil 104 → 1040
    _yt(db_path, {2: "nakliye_haric"})
    _teklif_ekle(db_path, [(3, 3, 1, 104.0, "nakliye_dahil")])
    _kural(nakliyeli)
    e = _kars(nakliyeli)
    o = e["ticari_ozet"]
    # fiyatta en ucuz Iki ama TOPLAMI BİLİNMİYOR → "ayrışıyor" iddia edilmez: karşılaştırılamaz
    assert _ad(e, o["en_ucuz_fiyat"]) == "Uyd Ted Iki" and o["durum"] == "karsilastirilamaz"
    assert _ad(e, o["en_ucuz_toplam"]) == "Uyd Ted Uc"
    assert (o["nakliye_bedeli_bilinen"], o["nakliye_bedeli_gereken"]) == (1, 2)
    # sıra: bilinen toplam artan, bilinmeyen SONDA
    assert [_ad(e, a) for a in o["toplam_maliyet_sira"]] == ["Uyd Ted Uc", "Uyd Ted Bir", "Uyd Ted Iki"]


def test_ozet_secilen_fiyatta_en_ucuz_toplamda_degil_ayrisir(nakliyeli, db_path):
    # Bir (seçilen) hariç 94 → 940 + 50 kesin = 990 · Iki dahil 95 → 950: fiyatta en ucuz seçilen, toplamda Iki
    c = sqlite3.connect(db_path)
    c.execute("UPDATE quotes SET price = 94.0 WHERE id = 1")
    c.commit()
    c.close()
    _kural(nakliyeli)
    e = _kars(nakliyeli)
    o = e["ticari_ozet"]
    assert (_ad(e, o["en_ucuz_fiyat"]), _ad(e, o["en_ucuz_toplam"]), o["durum"]) == ("Uyd Ted Bir", "Uyd Ted Iki", "ayrisiyor")
    s = {x["tedarikci"]: x for x in e["sutunlar"]}
    assert s["Uyd Ted Iki"]["en_ucuz_toplam_sutun"] is True and s["Uyd Ted Bir"]["en_ucuz_toplam_sutun"] is False


def test_ozet_kural_yokken_secilenin_bedeli_bilinmez(nakliyeli):
    e = _kars(nakliyeli)                       # nakliye kalemi kuralı yok → ayrı nakliye bilinmez
    o = e["ticari_ozet"]
    assert o["nakliye_bedeli_bilinen"] == 0 and o["nakliye_bedeli_gereken"] == 1
    assert _ad(e, o["en_ucuz_toplam"]) == "Uyd Ted Iki"


# ─── teklif grubu çekmecesi: teklif başına toplam maliyet ────────────────────────────────────────────────────────

def _grup(c):
    g = c.get("/api/quotes/comparisons").json()["data"]
    key = next(x["key"] for x in g if x["internal_req_no"] == "T-1")
    return c.get(f"/api/quotes/comparisons/{key}").json()


def test_grup_teklif_basina_tutar_ve_toplam_maliyet(nakliyeli):
    d = _grup(nakliyeli)
    q = {x["supplier_name"]: x for x in d["quotes"]}
    # miktar = kazananın sipariş miktarı (10) — fazla ödenen ile aynı taban
    assert (q["Uyd Ted Iki"]["tutar"], q["Uyd Ted Iki"]["toplam_maliyet"]) == (950.0, 950.0)
    # hariç: kaybeden ya da kazanan, grup düzeyinde bedel TAHMİN EDİLMEZ (KAPI 3) → toplam yok + not
    assert q["Uyd Ted Bir"]["tutar"] == 1000.0 and q["Uyd Ted Bir"]["toplam_maliyet"] is None
    assert q["Uyd Ted Bir"]["toplam_maliyet_notu"] == "nakliye hariç · bedeli bilinmiyor"
    assert d["ticari_ozet"]["nakliye_bedeli"] == {"bilinen": 0, "gereken": 1}
    assert d["ticari_ozet"]["yukleme_tipi"] == {"bilinen": 2, "teklif": 2}


# ─── Bulgular: "En ucuz teklif seçilmedi" iki sayı + satır notu (KAPI 5) ──────────────────────────────────────────

def _up4_talebe_bagla(db_path):
    """Tur 38 (siparkimlik): UP-4 fikstürde T-1 tekliflerine yalnız 365 gün penceresiyle bağlıydı → artık "olası teklif",
    bulguya girmez. Bulgunun niyeti (iki sipariş, iki sayı) için UP-4 aynı dahili talebe (T-1) bağlanır; sayılar aynı."""
    from app.services.kimlik import numara_anahtari as na
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET internal_req_no = 'T-1', internal_req_key = ? WHERE id = 4", (na("T-1"),))
    # Tur 42 (madde 4): TEK birim kuralı — birimi bilinmeyen kalem teklifle kıyaslanmaz; vida kalemleri ve teklifleri AD
    c.execute("UPDATE order_items SET unit = 'AD' WHERE product_id = 1")
    c.execute("UPDATE quotes SET unit = 'AD'")
    c.commit()
    c.close()


def _bulgu(c, db_path):
    _up4_talebe_bagla(db_path)
    v = c.get("/api/bulgular/").json()
    return next(x for x in v["items"] if x["kural"] == "en-ucuz-teklif")


def test_bulgu_iki_sayi_secilenin_nakliyesi_siparisten(nakliyeli, db_path):
    _kural(nakliyeli)
    b = _bulgu(nakliyeli, db_path)
    # fiyat farkı tasarruf bulucu ile AYNI sayı: UP-1 (10 × 5) = 50. Tur 81-B: UP-4 Iki'den 100, en ucuz 95 Iki'nin KENDİ
    # teklifi, rakip Bir 100 → fırsat değil (eski kural 5 × 5 = 25 ekleyip 75 derdi)
    assert b["hesap"] == "bulgu" and b["tutar_try"] == 50.0
    tm = b["toplam_maliyet"]
    # UP-1: seçilen Bir hariç + siparişin (tek mal kalemli) KESİN ayrı nakliyesi 50 (olası UP-2'nin 30'u girmez, KAPI
    # kararı 1 — m29c); en ucuz Iki dahil → 50 + 50 = 100 · UP-4 artık satır değil
    assert (tm["tutar_try"], tm["bilinen"], tm["toplam"], tm["sart_farkli"]) == (100.0, 1, 1, 1)
    r = b["kanit"]["satirlar"][0]
    assert r["toplam_maliyet_try"] == 100.0
    assert r["not"].startswith("fark ticari şarttan olabilir: nakliye dahil (seçilen: nakliye hariç)")
    assert b["kanit"]["sutunlar"][-2:] == ["Toplam maliyet farkı · bilinen", "Ticari şart"]


def test_bulgu_toplam_bilinmiyor_kural_yokken(nakliyeli, db_path):
    b = _bulgu(nakliyeli, db_path)                       # kural yok → seçilenin (hariç) bedeli bilinmez
    tm = b["toplam_maliyet"]
    assert b["tutar_try"] == 50.0 and (tm["tutar_try"], tm["bilinen"], tm["toplam"]) == (None, 0, 1)
    assert b["kanit"]["satirlar"][0]["toplam_maliyet_try"] is None


def test_bulgu_iki_taraf_dahil_toplam_fark_fiyat_farkina_esit(nakliyeli, db_path):
    _yt(db_path, {1: "nakliye_dahil"})
    b = _bulgu(nakliyeli, db_path)
    tm = b["toplam_maliyet"]
    assert (tm["tutar_try"], tm["bilinen"], tm["sart_farkli"]) == (50.0, 1, 1)   # teslim günü yalnız birinde
    assert b["kanit"]["satirlar"][0]["not"] == "fark ticari şarttan olabilir: teslim günü bilinmiyor"


def test_bulgu_cok_kalemli_sipariste_nakliye_kaleme_bolunmez(nakliyeli, db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO products(id, code, name) VALUES (9, 'UX-9', 'Uyd Pul')")
    c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax) VALUES (1, 9, 1, 5.0, 5.0)")
    c.commit()
    c.close()
    _kural(nakliyeli)
    tm = _bulgu(nakliyeli, db_path)["toplam_maliyet"]
    assert (tm["tutar_try"], tm["bilinen"]) == (None, 0)          # UP-1'in 80 TL'si hangi kaleme? uydurulmaz
