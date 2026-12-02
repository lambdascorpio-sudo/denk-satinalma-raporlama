"""Tur 91-B (karar 2026-11-25): teklif ile sipariş (ve teklifler kendi arasında) farklı para birimindeyse kıyas TL
karşılığı üzerinden yapılır; teklifin orijinal fiyatı ve para birimi küçük ek olarak görünür. Kur kuralı TEK yerde
(metrikler.teklif_cevir / teklif_tl_kuru). Tur 91-D KAPI kararları: kıyas tarihi SİPARİŞ TARİHİ (S1; siparişsiz grupta
teklifin tarihi) · TL teklif kur 1 · dövizli teklif önce kıyas günündeki aynı firma + aynı para birimli siparişlerin kuru
(en çok ±7 gün, eşitlikte önceki gün), yoksa teklifin kendi kuru (K1: geçerli ve kur medyanından 5 kat sapmıyorsa) · sipariş
tarafı kalemin kuru, kalemin kuru yoksa aynı kuralla sipariş günü kuru (S2) · tarihsiz teklif bağlı siparişin tarihiyle (S3)
· kur yoksa kıyas yok (veri yok, ayrı sayılır). Uydurma veri (tests/test_t81_pes_pese_tasarruf.py fikstürü + kur kaynağı
siparişleri; T81'de sipariş günü SIP = gün 0, `_g(n)` = SIP − n gün)"""
import sqlite3
from datetime import date

import pytest

from app.routers import quotes as QR
from app.services.analytics import icgoru as I
from app.services.analytics import metrikler as M
from app.services.analytics import onceki_durum as OD
from app.services.analytics import tasarruf as T
from tests import test_t81_pes_pese_tasarruf as T81
from tests.test_t81_pes_pese_tasarruf import Q, _g, _o, _oz, _s, _set, _u

EUR = 37.5          # EUR/TL kur kaynağı siparişinin kuru
USD = 30.0          # kalemin (USD sipariş) kuru
SENARYO = {
    # aynı para birimi: davranış birebir eski (çevrim yok)
    "AYNI": _s("T-AY", 100.0, _set("T-AY", 3, {1: 100.0, 2: 120.0, 3: 140.0}), []),
    # USD sipariş, EUR rakipler: 7,20 EUR × 37,5 = 270 TL = 9 USD; 9 EUR = 337,5 TL = 11,25 USD
    "EU": _s("T-EU", 10.0, _set("T-EU", 3, {1: 10.0}, pb="USD") + _set("T-EU", 3, {2: 7.2, 3: 9.0}, pb="EUR"), [],
             pb="USD", kur=USD),
    "EU3": _s("T-EU3", 10.0, _set("T-EU3", 20, {1: 10.0}, pb="USD") + _set("T-EU3", 20, {2: 7.2, 3: 9.0}, pb="EUR"), [],
              pb="USD", kur=USD),
    "EU8": _s("T-EU8", 10.0, _set("T-EU8", 40, {1: 10.0}, pb="USD") + _set("T-EU8", 40, {2: 7.2, 3: 9.0}, pb="EUR"), [],
              pb="USD", kur=USD),
    # USD sipariş, TL teklifler: 300 TL = 10 USD (kendi), 270 TL = 9 USD, 330 TL = 11 USD
    "TU": _s("T-TU", 10.0, _set("T-TU", 3, {1: 300.0, 2: 270.0, 3: 330.0}), [], pb="USD", kur=USD),
    # birim farklı: rakipler KG, sipariş AD (para birimi aynı) — Not yalnız birimi söyler
    "BF": _s("T-BF", 100.0, _set("T-BF", 3, {1: 100.0}) + _set("T-BF", 3, {2: 90.0, 3: 95.0}, birim="KG"), []),
    # peş peşe: önceki siparişin talep setinde kalemin tedarikçisi USD, rakipler EUR (Tur 90-C kullanıcı satırı)
    "PP": _s("T-PP", 4.1, _set("T-PPE", 35, {1: 4.1}, pb="USD") + _set("T-PPE", 35, {2: 3.7, 3: 4.2}, pb="EUR"),
             [_o(35, "T-PPE", fiyat=4.1, pb="USD")], pb="USD", kur=USD),
}


def _kur_siparisi(c, oid, gun, pb, kur, firma=1):
    """Kur kaynağı: aynı firmada o gün tarihli, o para birimli sipariş (başka ürün)."""
    c.execute("INSERT OR IGNORE INTO products(id, code, name, unit) VALUES (900, 'KURX', 'Kur kaynagi', 'AD')")
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, "
              "currency, exchange_rate, source) VALUES (?, ?, ?, 6, ?, ?, 'PO002', ?, ?, 'SA')",
              (oid, f"K-{oid}", firma, _g(gun), _g(gun), pb, kur))
    c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, currency, "
              "exchange_rate) VALUES (?, 900, 1, 'AD', 1, 1, ?, ?)", (oid, pb, kur))


@pytest.fixture
def veri(admin_client, db_path, monkeypatch):
    def _f(*kodlar, kurlar=()):
        for k in kodlar:
            monkeypatch.setitem(T81.SENARYO, k, SENARYO[k])
        T81._kur(db_path, kodlar)
        from app.database import anahtar_tamamla
        c = sqlite3.connect(db_path)
        for i, (gun, pb, kur) in enumerate(kurlar):
            _kur_siparisi(c, 9000 + i, gun, pb, kur)
        anahtar_tamamla(c)
        c.commit()
        c.close()
        I.onbellek_temizle()
        return admin_client
    return _f


def _kalem(kod):
    from app.database import get_db
    conn = get_db()
    try:
        ts = T.tasarruf(conn, aralik=(Q["bas"], Q["bit"]))
    finally:
        conn.close()
    return next((k for k in ts["items"] if k["product_code"] == kod), None), ts["basis"]


def _grup(kod):
    from app.database import get_db
    conn = get_db()
    try:
        groups, basis = QR.compute_comparisons(conn)
    finally:
        conn.close()
    return next(g for g in groups if g["product_code"] == kod), basis


def _bul(d, anahtar):
    if isinstance(d, dict):
        if anahtar in d:
            return d[anahtar]
        for v in d.values():
            x = _bul(v, anahtar)
            if x is not None:
                return x
    return None


def test_ayni_para_birimi_birebir_eski(veri):
    cl = veri("AYNI")
    k, basis = _kalem("AYNI")
    assert k["diger_fiyat"] == 130.0 and k["min_quote_price"] == 120.0 and k["saving"] == 0.0
    assert k["diger_ham"] is None and k["min_quote_ham_pb"] is None and k["tl_cevrili_aday"] == 0
    assert basis["tl_cevrili_kalem"] == 0
    u = _u(_oz(cl), "AYNI")
    assert u["diger_fiyat"] == 130.0 and u["diger_ham"] is None and u["diger_ham_metni"] is None
    assert "TL karşılığı" not in (u["neden"] or "")
    q = {"price": 5.0, "currency": "TRY", "company_id": 1, "quote_date": "2026-10-01"}
    assert M.teklif_cevir(q, "TL", 1.0, {})[0] is q        # aynı PB: nesne aynen döner, kur bakılmaz


def test_eur_teklif_usd_siparis_ayni_gun_kur(veri):
    cl = veri("EU", kurlar=[(3, "EUR", EUR)])
    k, basis = _kalem("EU")
    assert k["min_quote_price"] == pytest.approx(9.0) and k["min_quote_ham_fiyat"] == 7.2 and k["min_quote_ham_pb"] == "EUR"
    assert k["saving"] == pytest.approx(2.0)                          # (10 − 9) × 2 USD
    assert k["diger_fiyat"] == pytest.approx(10.125)                  # (9 + 11,25) / 2 USD
    assert k["ort_tasarruf_try"] == pytest.approx(0.25 * USD)         # (10,125 − 10) × 2 × 30 TL
    # kur notu kaynağı söyler (fikstürde teklif kuru boş → sipariş kuru). Tur 91-D S1: kıyas günü SİPARİŞ günü (gün 0),
    # kur siparişi gün 3 → "en yakın sipariş 3 gün önce" (eskiden teklif günüyle "aynı gün")
    assert "teklif 7,20 EUR · kur 37,50 (sipariş günü kuru, en yakın sipariş 3 gün önce)" == k["min_quote_kur_notu"]
    assert basis["tl_cevrili_kalem"] == 1
    u = _u(_oz(cl), "EU")
    assert u["diger_ham_metni"] == "orijinal 8,10 EUR"
    # Tur 93: Not kısa biçim — kur ve kaynağı kalır, "en yakın sipariş N gün" ayrıntısı teklif çekmecesinde
    assert "TL karşılığıyla: " in u["neden"] and "EUR · kur 37,50 (sipariş günü)" in u["neden"], u["neden"]
    assert "en yakın sipariş" not in u["neden"] and "kıyaslandı" not in u["neden"]
    assert "para birimi farklı" not in u["neden"]


def test_uc_gun_onceki_kur(veri):
    # Tur 91-D S1: kıyas günü sipariş günü (teklif 20 gün önce, bakılmaz). Kur siparişi siparişten 3 gün önce ve 3 gün
    # sonra: eşit uzaklıkta önceki gün kazanır (eskiden teklif gününe göre 3 gün önce / 8 gün sonra)
    veri("EU3", kurlar=[(3, "EUR", EUR), (-3, "EUR", 99.0)])
    k, _ = _kalem("EU3")
    assert k["min_quote_price"] == pytest.approx(9.0)
    assert k["min_quote_kur_notu"].endswith("(sipariş günü kuru, en yakın sipariş 3 gün önce)")


def test_sekiz_gun_kur_yok_veri_yok(veri):
    cl = veri("EU8", kurlar=[(8, "EUR", EUR)])        # Tur 91-D S1: kur siparişten 8 gün önce → yok (eskiden teklif günü)
    k, basis = _kalem("EU8")
    # kalemin tedarikçisinin USD teklifi aday, rakip EUR'ların kuru yok: rakipsiz → fırsat None (0 değil)
    assert k is None or (k["saving"] is None and k["diger_fiyat"] is None)
    u = _u(_oz(cl), "EU8")
    assert u["diger_fiyat"] is None and u["diger_ham_metni"] is None
    assert u["ort_tasarruf_try"] is None


def test_kur_yok_neden_kodu_ayri_sayilir():
    q = {"price": 9.0, "currency": "EUR", "unit": "AD", "company_id": 1, "quote_date": "2026-10-01"}
    kurlar = {(1, "EUR"): [(date(2026, 9, 23), EUR, 1)]}                      # 8 gün
    assert M.teklif_cevir(q, "USD", USD, kurlar)[1] == "kur_yok"
    assert T.aday_degerlendir("USD", "AD", 10.0, 2, [q], None, USD, kurlar)[0] == "quote_rate_missing"
    assert "quote_rate_missing" in T.NEDENLER
    kurlar = {(1, "EUR"): [(date(2026, 9, 24), EUR, 1)]}                      # 7 gün: sınır dahil
    x, d = M.teklif_cevir(q, "USD", USD, kurlar)
    assert d == "cevrildi" and x["price"] == pytest.approx(9.0 * EUR / USD) and x["kur_gun"] == 7
    kurlar = {(1, "EUR"): [(date(2026, 9, 28), 40.0, 1), (date(2026, 10, 4), 50.0, 1)]}   # eşit uzaklık: önceki gün
    assert M.teklif_cevir(q, "TL", None, kurlar)[0]["teklif_kuru"] == 40.0


def test_birim_farkli_metni_para_birimini_bahane_etmez(veri):
    cl = veri("BF")
    u = _u(_oz(cl), "BF")
    assert "birim farklı (teklif KG, sipariş AD)" in u["neden"], u["neden"]
    assert "para birimi" not in u["neden"]
    assert OD.BIRIM_FARKLI.format("teklif KG, sipariş AD") == "Teklif var, birim farklı (teklif KG, sipariş AD), kıyaslanmadı"


def test_tl_teklif_usd_siparis(veri):
    cl = veri("TU")
    k, _ = _kalem("TU")
    assert k["min_quote_price"] == pytest.approx(9.0) and k["min_quote_ham_pb"] == "TL" and k["min_quote_ham_fiyat"] == 270.0
    assert k["saving"] == pytest.approx(2.0) and k["diger_fiyat"] == pytest.approx(10.0)
    u = _u(_oz(cl), "TU")
    assert u["diger_ham_metni"] == "orijinal 300,00 TL"


def test_tasarruf_orani_tabani_tl(veri):
    cl = veri("EU", kurlar=[(3, "EUR", EUR)])
    t = _bul(_oz(cl), "tasarruf_tum")
    assert t["oran_taban_tl"] == pytest.approx(10.125 * 2 * USD)       # diğer (USD'ye çevrili) × miktar × kalem kuru = TL
    assert t["oran_pct"] == pytest.approx(round(0.25 * USD / (10.125 * 2 * USD) * 100, 1))


def test_rakip_teklif_fazla_odeme_tl(veri):
    veri("TU", "EU", kurlar=[(3, "EUR", EUR)])
    g, basis = _grup("TU")
    assert g["currency"] == "USD" and g["tl_cevrili_teklif"] == 3 and g["kur_yok_teklif"] == 0
    assert g["overpaid_status"] == "computed" and g["overpaid"] == pytest.approx(2.0)      # (10 − 9) × 2 USD
    assert QR.fazla_odenen_try([g])["tutar"] == pytest.approx(2.0 * USD)                   # kazananın TL karşılığı kuru
    g, _ = _grup("EU")
    assert g["rakip_en_ucuz"] == pytest.approx(9.0) and g["overpaid"] == pytest.approx(2.0)
    assert basis["tl_cevrili_teklif"] == 5


def test_grup_cekmecesi_kur_sutunu_teklifin_kendi_kuru(veri):
    """Grup çekmecesi (Tur 91-E, teklif karşılaştırmasıyla aynı karar): "Kur" teklifin KENDİ kuru (dökümdeki değer; bu
    fikstürde teklif kuru boş → None, eskiden kıyasta kullanılan kur yazılırdı); kıyasta kullanılan teklif PB kuru
    `kiyas_kuru` + kaynağı `kur_kaynak`, kıyas para biriminin (USD) kuru `kiyas_pb_kuru`. Çevrilmeyen satırda kıyas alanı yok."""
    cl = veri("EU", kurlar=[(3, "EUR", EUR)])
    g, _ = _grup("EU")
    rows = cl.get(f"/api/quotes/comparisons/{g['key']}").json()["quotes"]
    eur = [r for r in rows if r["ham_pb"] == "EUR"]
    assert len(eur) == 2 and all(r["currency"] == "USD" for r in eur)
    assert all(r["exchange_rate"] is None and r["kur_kaynak"] == "siparis" and r["kiyas_kuru"] == pytest.approx(EUR)
               and r["kiyas_pb_kuru"] == pytest.approx(USD) for r in eur)
    usd = [r for r in rows if r["ham_pb"] is None]
    assert usd and all(r["kur_kaynak"] is None and r["kiyas_kuru"] is None and r["kiyas_pb_kuru"] is None for r in usd)


def test_grup_cekmecesi_kur_kendi_kuru_dolu(veri, db_path):
    """Teklifin kendi kuru doluysa "Kur" onu gösterir; kıyasta sipariş günü kuru (S1) kullanılsa da kıyas kuru ayrı alanda."""
    import sqlite3
    cl = veri("EU", kurlar=[(3, "EUR", EUR)])
    c = sqlite3.connect(db_path)
    c.execute("UPDATE quotes SET exchange_rate = 38.0 WHERE currency = 'EUR'")
    c.commit()
    c.close()
    g, _ = _grup("EU")
    rows = cl.get(f"/api/quotes/comparisons/{g['key']}").json()["quotes"]
    eur = [r for r in rows if r["ham_pb"] == "EUR"]
    assert len(eur) == 2
    assert all(r["exchange_rate"] == pytest.approx(38.0) and r["kiyas_kuru"] == pytest.approx(EUR)
               and r["kur_kaynak"] == "siparis" for r in eur)


def test_pes_pese_notu_kurla_hesaplanir(veri):
    # Tur 91-D S1: kıyas günü değerlendirilen siparişin günü (gün 0; önceki siparişin/setin günü 35 değil)
    cl = veri("PP", kurlar=[(0, "EUR", EUR)])
    u = _u(_oz(cl), "PP")
    assert "teklif setiyle hesaplandı" in u["neden"], u["neden"]
    assert u["diger_fiyat"] is not None and "kıyaslanmadı" not in u["neden"]


def test_pes_pese_notu_kur_yoksa_durust_neden(veri):
    cl = veri("PP")
    u = _u(_oz(cl), "PP")
    assert u["neden"].endswith(f"kıyaslanmadı: {OD.PN_RAKIP_PB}"), u["neden"]
    assert "kur yok" in OD.PN_RAKIP_PB and u["diger_fiyat"] is None


# ─── Tur 91-D KAPI kur önceliği: 1) kıyas günündeki sipariş kuru 2) teklifin kendi kuru (K1 denetiminden geçerse) 3) yok ──
# Eski (91-B) sıra teklif kuru → sipariş kuru idi; S1 ile tersine döndü ("o gün bu tekliften alsaydık kaça gelirdi?").
SIP_KURU = {(1, "EUR"): [(date(2026, 10, 1), EUR, 2)]}          # teklif günü aynı firmada EUR sipariş kuru 37,5


def _tq(kur, pb="EUR", fiyat=9.0, gun="2026-10-01"):
    return {"price": fiyat, "currency": pb, "unit": "AD", "company_id": 1, "quote_date": gun, "exchange_rate": kur}


def test_siparis_gunu_kuru_teklif_kurunun_onune_gecer():
    # S1: sipariş kuru varsa teklifin geçerli kendi kuru (40) KULLANILMAZ (eskiden: teklif kuru siparişi ezerdi)
    x, d = M.teklif_cevir(_tq(40.0), "USD", USD, SIP_KURU, "2026-10-01")
    assert d == "cevrildi" and x["teklif_kuru"] == EUR and x["kur_kaynak"] == "siparis" and x["kur_esas"] == "siparis"
    assert x["price"] == pytest.approx(9.0 * EUR / USD) and x["fiyat_tl"] == pytest.approx(9.0 * EUR)
    assert M.teklif_kur_metni(x) == "teklif 9,00 EUR · kur 37,50 (sipariş günü kuru)"
    # sipariş kuru dizini yokken teklifin kendi kuru (teklif tarihindeki kur)
    x, _ = M.teklif_cevir(_tq(40.0), "USD", USD, {}, "2026-10-01")
    assert x["teklif_kuru"] == 40.0 and x["kur_kaynak"] == "teklif"
    assert M.teklif_kur_metni(x) == "teklif 9,00 EUR · kur 40,00 (teklif tarihindeki kur)"
    t = M.teklif_tl_kuru(_tq(40.0), SIP_KURU)
    assert (t["kur"], t["kaynak"], t["esas"]) == (EUR, "siparis", "teklif")


def test_teklif_kuru_bossa_siparis_kuru():
    x, d = M.teklif_cevir(_tq(None), "USD", USD, SIP_KURU)
    assert d == "cevrildi" and x["teklif_kuru"] == EUR and x["kur_kaynak"] == "siparis"
    # kıyas tarihi verilmedi → teklif tarihi esas (91-D metni; eskiden "(sipariş kuru, aynı gün)")
    assert M.teklif_kur_metni(x) == "teklif 9,00 EUR · kur 37,50 (teklif tarihindeki sipariş kuru)"
    x, _ = M.teklif_cevir(_tq(None), "USD", USD, SIP_KURU, "2026-10-01")
    assert M.teklif_kur_metni(x) == "teklif 9,00 EUR · kur 37,50 (sipariş günü kuru)"


@pytest.mark.parametrize("kur", [0, 0.0, 1.0, -5.0, 0.5])
def test_teklif_kuru_gecersiz_ya_da_supheliyse_siparis_kuru(kur):
    assert M.kur_durumu("EUR", kur) != "gecerli"                  # geçerlilik TEK yerde: kur_durumu
    x, d = M.teklif_cevir(_tq(kur), "USD", USD, SIP_KURU)
    assert d == "cevrildi" and x["teklif_kuru"] == EUR and x["kur_kaynak"] == "siparis"
    assert "(teklif tarihindeki sipariş kuru" in M.teklif_kur_metni(x)
    # şüpheli kendi kur notta söylenir (91-D); boş/geçersiz kur söylenmez
    assert ("teklif kuru şüpheli (0,50), sipariş kuru kullanıldı" in M.teklif_kur_metni(x)) == (kur == 0.5)


def test_teklif_ve_siparis_kuru_yoksa_kur_yok():
    q = _tq(1.0)
    assert M.teklif_cevir(q, "USD", USD, {}) == (q, "kur_yok")
    assert M.teklif_tl_kuru(q, {}) is None
    assert T.aday_degerlendir("USD", "AD", 10.0, 2, [q], None, USD, {})[0] == "quote_rate_missing"
    assert "teklif kuru boş/geçersiz/şüpheli" in M.teklif_kur_yok_metni("EUR")


def test_siparis_kuru_kaynak_metni_gun_ve_kiyas_tarihi():
    kurlar = {(1, "EUR"): [(date(2026, 9, 28), EUR, 1)]}
    x, _ = M.teklif_cevir(_tq(None), "USD", USD, kurlar)
    assert M.teklif_kur_metni(x).endswith("(teklif tarihindeki sipariş kuru, en yakın sipariş 3 gün önce)")
    # kıyas tarihi (sipariş) verilince ona göre (eskiden yalnız tarihsiz teklifte "yedek tarih" idi; kur_yedek_tarih kalktı)
    x, _ = M.teklif_cevir(_tq(None, gun=None), "USD", USD, kurlar, "2026-09-26")
    assert M.teklif_kur_metni(x).endswith("(sipariş günü kuru, en yakın sipariş 2 gün sonra)")
    assert x["kur_esas"] == "siparis" and "kur_yedek_tarih" not in x


def test_tl_teklifte_kur_bir_kendi_kuru_bakilmaz():
    x, d = M.teklif_cevir(_tq(5.0, pb="TRY", fiyat=270.0), "USD", USD, {})
    assert d == "cevrildi" and x["teklif_kuru"] == 1.0 and x["kur_kaynak"] == "tl"
    assert x["price"] == pytest.approx(9.0) and M.teklif_kur_metni(x) == "teklif 270,00 TL"


def test_ayni_para_biriminde_teklif_kuru_kiyasi_degistirmez():
    q = _tq(40.0, pb="USD")
    assert M.teklif_cevir(q, "USD", USD, SIP_KURU) == (q, "ayni")


def test_siparissiz_grupta_kiyas_kuru_once_siparis_kuru():
    # 91-D: sıra sipariş kuru (30) → grubun K1'den geçen teklif kuru (31); eskiden ters
    usd = _tq(31.0, pb="USD", fiyat=10.0)
    eur = _tq(None)
    sip = {(1, "USD"): [(date(2026, 10, 1), 30.0, 1)]}
    assert M.kiyas_kuru(sip, "USD", eur, [usd, eur]) == 30.0       # o günün sipariş kuru
    assert M.kiyas_kuru({}, "USD", eur, [usd, eur]) == 31.0        # sipariş kuru yok → grubun USD teklifinin kendi kuru
    assert M.kiyas_kuru({}, "USD", eur, [_tq(1.0, pb="USD"), eur]) is None   # kendi kuru geçersiz → yok
    assert M.kiyas_kuru({}, "USD", eur, [eur]) is None
    assert M.kiyas_kuru({}, "TL", eur, []) == 1.0
    # kıyas günü grubun siparişinin tarihi: 10 gün sonraki sipariş gününde sipariş kuru yok, teklif kuru 10 gün uzak → yok
    assert M.kiyas_kuru(sip, "USD", eur, [usd, eur], "2026-10-11") is None


def _teklif_kuru_yaz(db_path, talep, pb, kur):
    c = sqlite3.connect(db_path)
    c.execute("UPDATE quotes SET exchange_rate = ? WHERE internal_req_no = ? AND currency = ?", (kur, talep, pb))
    c.commit()
    c.close()
    I.onbellek_temizle()


def test_tasarruf_siparis_gunu_kuru_teklif_kurunu_ezer(veri, db_path):
    # 91-D S1 (eski test "teklif kuru sipariş kurunu ezer" tersine döndü): ±7 gün içinde sipariş kuru 40 → o kullanılır
    veri("EU", kurlar=[(3, "EUR", 40.0)])
    _teklif_kuru_yaz(db_path, "T-EU", "EUR", EUR)                  # teklifin kendi kuru 37,5 (geçerli)
    k, basis = _kalem("EU")
    assert k["min_quote_price"] == pytest.approx(7.2 * 40.0 / USD) and k["saving"] == pytest.approx((10 - 9.6) * 2)
    assert k["min_quote_kur_notu"] == "teklif 7,20 EUR · kur 40,00 (sipariş günü kuru, en yakın sipariş 3 gün önce)"
    assert basis["tl_cevrili_kalem"] == 1


def test_tasarruf_siparis_kuru_yoksa_teklif_kuru(veri, db_path):
    veri("EU", kurlar=[(10, "EUR", 40.0)])                         # 10 gün: pencere dışı (K1 medyanına girer)
    _teklif_kuru_yaz(db_path, "T-EU", "EUR", EUR)
    k, _ = _kalem("EU")
    assert k["min_quote_price"] == pytest.approx(9.0) and k["saving"] == pytest.approx(2.0)
    assert k["min_quote_kur_notu"] == "teklif 7,20 EUR · kur 37,50 (teklif tarihindeki kur)"


def test_tasarruf_teklif_kuru_gecersizse_siparis_kuru(veri, db_path):
    veri("EU", kurlar=[(3, "EUR", EUR)])
    _teklif_kuru_yaz(db_path, "T-EU", "EUR", 1.0)                  # dövizde 1 = kur yok (kur_durumu)
    k, _ = _kalem("EU")
    assert k["min_quote_price"] == pytest.approx(9.0)
    assert k["min_quote_kur_notu"].endswith("(sipariş günü kuru, en yakın sipariş 3 gün önce)")


def _cekmece(cl, db_path, kod):
    c = sqlite3.connect(db_path)
    oid = c.execute("SELECT po.id FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id "
                    "WHERE oi.internal_req_no = ? ORDER BY po.id LIMIT 1", (kod,)).fetchone()[0]
    c.close()
    r = cl.get(f"/api/orders/{oid}/teklif-karsilastirma")
    assert r.status_code == 200, r.text
    return r.json()


def _sutun(d, ted, pb):
    return next(s for s in d["sutunlar"] if s["tedarikci_id"] == ted and s["para_birimi"] == pb)


def _hucre(d, s):
    return next(r["hucreler"][s["anahtar"]] for r in d["satirlar"] if s["anahtar"] in r["hucreler"])


def test_siparis_cekmecesi_teklif_kuru_bossa_siparis_kuruyla_tl(veri, db_path):
    cl = veri("EU", kurlar=[(3, "EUR", EUR)])
    d = _cekmece(cl, db_path, "T-EU")
    s = _sutun(d, 2, "EUR")
    # Ek karar (91-D): "Kur" teklifin KENDİ kuru (burada boş → None; eskiden kullanılan sipariş kuru 37,5); kıyas kuru ayrı
    assert (s["teklif_kur_durumu"], s["kur_durumu"], s["kur_kaynagi"], s["kur"]) == ("yok", "gecerli", "siparis", None)
    assert s["kiyas_kur"] == EUR and s["kur_farkli"] is False
    h = _hucre(d, s)
    assert h["tl_birim"] == pytest.approx(7.2 * EUR) and h["kur_kaynak"] == "siparis"
    assert h["kur"] is None and h["kiyas_kuru"] == EUR
    assert h["kur_notu"] == "kıyas kuru 37,50 (sipariş günü kuru, en yakın sipariş 3 gün önce)"


def test_siparis_cekmecesi_kur_sutunu_teklifin_kendi_kuru_kiyas_siparis_kuru(veri, db_path):
    # 91-D S1: sipariş kuru 40 kıyasa girer (eskiden teklif kuru 37,5); Kur sütunu bilgi olarak teklifin kendi kuru
    cl = veri("EU", kurlar=[(3, "EUR", 40.0)])
    _teklif_kuru_yaz(db_path, "T-EU", "EUR", EUR)
    d = _cekmece(cl, db_path, "T-EU")
    s = _sutun(d, 2, "EUR")
    assert (s["teklif_kur_durumu"], s["kur_durumu"], s["kur_kaynagi"], s["kur"]) == ("gecerli", "gecerli", "siparis", EUR)
    assert s["kiyas_kur"] == 40.0 and s["kur_farkli"] is True       # teklif kuru ≠ kıyas kuru
    h = _hucre(d, s)
    assert h["kur"] == EUR and h["kiyas_kuru"] == 40.0 and h["tl_birim"] == pytest.approx(7.2 * 40.0)


def test_siparis_cekmecesi_siparis_kuru_yoksa_teklif_kuru(veri, db_path):
    cl = veri("EU", kurlar=[(10, "EUR", 40.0)])                    # pencere dışı
    _teklif_kuru_yaz(db_path, "T-EU", "EUR", EUR)
    d = _cekmece(cl, db_path, "T-EU")
    s = _sutun(d, 2, "EUR")
    assert (s["teklif_kur_durumu"], s["kur_kaynagi"], s["kur"], s["kiyas_kur"]) == ("gecerli", "teklif", EUR, EUR)
    assert s["kur_farkli"] is False
    h = _hucre(d, s)
    assert h["tl_birim"] == pytest.approx(7.2 * EUR) and h["kur_notu"] == "kıyas kuru 37,50 (teklif tarihindeki kur)"


def test_siparis_cekmecesi_kur_hic_yoksa_eski_davranis(veri, db_path):
    cl = veri("EU")
    d = _cekmece(cl, db_path, "T-EU")
    s = _sutun(d, 2, "EUR")
    assert (s["kur_durumu"], s["kur_kaynagi"], s["toplam_tl"], s["kiyas_kur"]) == ("yok", None, None, None)


# ─── Tur 91-D: beş yol aynı sayı (K1 / S1 / S2 / S3), kur yok sayacı, önbellek, K2 ─────────────────────────────────────
SENARYO.update({
    # K1 (taze göz s1.py): TL sipariş 300 TL; rakip 7,20 EUR, teklif kuru HATALI 4,50 (medyan 37,5'ten 8 kat sapar)
    "K1": _s("T-K1", 300.0, _set("T-K1", 3, {1: 300.0}) + _set("T-K1", 3, {2: 7.2}, pb="EUR"), []),
    # S1: TL sipariş 310 TL (gün 0); rakip 10 USD teklif 30 gün önce; USD kuru teklif günü 30, sipariş günü 31
    "S1": _s("T-S1", 310.0, _set("T-S1", 30, {1: 310.0}) + _set("T-S1", 30, {2: 10.0}, pb="USD"), []),
    # S2: USD kalemin kuru YOK; sipariş günü USD kuru 30 (başka sipariş), EUR rakipler 37,5
    "S2": _s("T-S2", 10.0, _set("T-S2", 3, {1: 10.0}, pb="USD") + _set("T-S2", 3, {2: 7.2, 3: 9.0}, pb="EUR"), [],
             pb="USD", kur=None),
    # S3: EUR rakipler TARİHSİZ; kur siparişi yalnız sipariş günü (gün 0)
    "S3": _s("T-S3", 10.0, _set("T-S3", 3, {1: 10.0}, pb="USD") + _set("T-S3", 3, {2: 7.2, 3: 9.0}, pb="EUR"), [],
             pb="USD", kur=USD),
})


def _rapor(kod):
    """Rapor motoru teklif tabanı (ekranla TEK kur tablosu): ürünün teklifleri → {(tedarikçi, PB): (TL tutar, kur yok)}."""
    from app.database import get_db
    from app.services import rapor_motoru as RM
    conn = get_db()
    try:
        flt, fprm = RM._teklif_filtre(conn, {"suzgec": {"firma": None, "yil": None, "f": []}, "donem": None})
        ic, iprm = RM._teklif_ic_sorgu(conn, [], flt, RM.teklif_supheli(conn))
        pid = conn.execute("SELECT id FROM products WHERE code = ?", (kod,)).fetchone()[0]
        return {(r["sid"], r["pb"]): (r["spend"], r["no_rate"]) for r in conn.execute(
            f"SELECT sid, pb, spend, no_rate FROM ({ic}) WHERE qpid = ?", iprm + fprm + [pid])}
    finally:
        conn.close()


def test_k1_bes_yol_ayni_270_tl_sahte_tasarruf_yok(veri, db_path):
    """Taze göz senaryosu (s1.py): teklifin kendi kuru 4,50 hatalı; sipariş günü EUR kuru 37,5 → 7,20 × 37,5 = 270 TL her
    yolda. Hatalı kurla 32,40 TL olurdu (sahte tasarruf (300 − 32,4) × 2 = 535,2)."""
    cl = veri("K1", kurlar=[(3, "EUR", EUR)])
    _teklif_kuru_yaz(db_path, "T-K1", "EUR", 4.5)
    k, _ = _kalem("K1")                                                         # 1) Tasarruf
    assert k["min_quote_price"] == pytest.approx(270.0) and k["saving"] == pytest.approx(60.0)
    assert "teklif kuru şüpheli (4,50), sipariş kuru kullanıldı" in k["min_quote_kur_notu"]
    g, _ = _grup("K1")                                                          # 2) Teklifler
    assert g["rakip_en_ucuz"] == pytest.approx(270.0) and g["overpaid"] == pytest.approx(60.0)
    assert _rapor("K1")[(2, "EUR")] == (pytest.approx(270.0 * 2), 0)          # 3) rapor motoru (miktar 2)
    d = _cekmece(cl, db_path, "T-K1")                                           # 4) sipariş çekmecesi
    s = _sutun(d, 2, "EUR")
    assert _hucre(d, s)["tl_birim"] == pytest.approx(270.0)
    assert (s["teklif_kur_durumu"], s["kur"], s["kiyas_kur"], s["sorunlu_kur"]) == ("supheli", None, EUR, 4.5)
    assert _u(_oz(cl), "K1")["diger_fiyat"] == pytest.approx(270.0)             # 5) dönem özeti


def test_k1_siparis_kuru_yoksa_supheli_teklif_kuru_hicbir_yolda_kullanilmaz(veri, db_path):
    """Sipariş kuru pencere dışında (10 gün) ama medyanda: 4,50 K1'e takılır → her yolda kur yok (32,40 TL değil)."""
    cl = veri("K1", kurlar=[(10, "EUR", EUR)])
    _teklif_kuru_yaz(db_path, "T-K1", "EUR", 4.5)
    k, _ = _kalem("K1")
    assert k is None or (k["saving"] is None and k["diger_fiyat"] is None)
    g, _ = _grup("K1")
    assert g["rakip_en_ucuz"] is None and g["kur_yok_teklif"] == 1
    assert _rapor("K1")[(2, "EUR")] == (None, 1)
    d = _cekmece(cl, db_path, "T-K1")
    s = _sutun(d, 2, "EUR")
    assert (s["kur_durumu"], s["toplam_tl"]) == ("supheli", None) and _hucre(d, s)["tl_birim"] is None
    assert _u(_oz(cl), "K1")["diger_fiyat"] is None


def test_s1_kiyas_tarihi_siparis_tarihi_fark_sifir(veri, db_path):
    """10 USD teklif (USD 30 iken), 30 gün sonra 310 TL sipariş (USD 31): o gün bu tekliften alsaydık 310 TL → fark 0.
    Teklif tarihiyle 300 TL olurdu (sahte fazla ödeme 20 TL)."""
    cl = veri("S1", kurlar=[(30, "USD", 30.0), (0, "USD", 31.0)])
    k, _ = _kalem("S1")
    assert k["min_quote_price"] == pytest.approx(310.0) and k["saving"] == pytest.approx(0.0)
    g, _ = _grup("S1")
    assert g["rakip_en_ucuz"] == pytest.approx(310.0) and g["overpaid"] == pytest.approx(0.0)
    assert _rapor("S1")[(2, "USD")] == (pytest.approx(620.0), 0)
    d = _cekmece(cl, db_path, "T-S1")
    assert _hucre(d, _sutun(d, 2, "USD"))["tl_birim"] == pytest.approx(310.0)


def test_s2_kursuz_kalem_teklifler_ile_tasarruf_ayni(veri):
    veri("S2", kurlar=[(0, "USD", USD), (3, "EUR", EUR)])
    k, _ = _kalem("S2")
    g, _ = _grup("S2")
    assert k["min_quote_price"] == pytest.approx(7.2 * EUR / USD) == g["rakip_en_ucuz"]
    assert k["saving"] == pytest.approx(2.0) and g["overpaid"] == pytest.approx(2.0)
    assert k["min_quote_kur_notu"].endswith("· kalem kuru yok, sipariş günü kuru 30,00")


def test_s3_tarihsiz_teklif_rapor_ekran_ayni(veri, db_path):
    cl = veri("S3", kurlar=[(0, "EUR", EUR)])
    c = sqlite3.connect(db_path)
    c.execute("UPDATE quotes SET quote_date = NULL WHERE internal_req_no = 'T-S3' AND currency = 'EUR'")
    c.commit()
    c.close()
    I.onbellek_temizle()
    rapor = _rapor("S3")
    d = _cekmece(cl, db_path, "T-S3")
    ekran = _hucre(d, _sutun(d, 2, "EUR"))["tl_birim"]
    assert rapor[(2, "EUR")] == (pytest.approx(7.2 * 2 * EUR), 0)
    assert ekran == pytest.approx(7.2 * EUR) == rapor[(2, "EUR")][0] / 2


def test_kur_yok_sayaci(veri):
    cl = veri("EU8", kurlar=[(8, "EUR", EUR)])
    g, basis = _grup("EU8")
    assert g["kur_yok_teklif"] == 2 and basis["kur_yok_teklif"] == 2 and g["tl_cevrili_teklif"] == 0
    r = _rapor("EU8")
    assert r[(2, "EUR")] == (None, 1) and r[(3, "EUR")] == (None, 1) and r[(1, "USD")][1] == 0
    from tests.test_rapor_duzeltme import _run
    b = _run(cl, {"taban": "teklif", "gruplar": ["tedarikci"], "olculer": ["teklif_tutari"]})
    assert b.status_code == 200, b.text
    assert b.json()["dayanak"]["kur_yok"] == 2                 # rapor dayanağı: kur yok ayrı sayılır (0 TL değil)


def test_bag_onbellegi_baglantisiz_kopya_bagli_kopyaya_sizmaz(monkeypatch):
    """`_bag` kopyalar arası ortak: bağlantısız kopyanın (kur dizini yok → EUR teklif uymaz) ve kursuz kalem sözlüğünün
    sonucu bağlı kopyanın çevrimli sonucunun yerine geçmez (önbellek anahtarı kalem + bağlı mı + kalem kuru)."""
    q = {"id": 1, "price": 7.2, "currency": "EUR", "unit": "AD", "company_id": 1, "quote_date": "2026-10-01",
         "exchange_rate": None, "supplier_id": 2, "internal_req_key": "X"}
    k = {"item_id": 7, "company_id": 1, "product_id": 5, "product_code": "P5", "unit": "AD", "currency": "USD",
         "internal_req_key": "X", "donem_tarihi": "2026-10-01", "kur": USD}
    monkeypatch.setattr(T, "teklif_bagi_nedeni",
                        lambda c, rk, dt, pen, onceki=None: (None, [x for x in c if onceki[1](x)], "talep"))
    monkeypatch.setattr(M, "teklif_kurlari", lambda conn: SIP_KURU)
    bl = T.TeklifBaglayici({(1, 5): [q]}, set(), 30, 30, {})
    assert bl.bag(k)[1] == []                                   # bağlantısız: çevrim yok → uymaz
    b = bl.baglan(object())
    assert b.bag({**k, "kur": None})[1] == []                   # kursuz USD kalem: sipariş günü USD kuru da yok
    assert b.bag(k)[1] == [q]                                   # bağlı + kurlu: çevrilir (önceki sonuçlar sızmaz)
    assert bl.bag(k)[1] == []                                   # bağlantısız kopya kendi sonucunu korur


def test_k2_tedarikci_sonucu_orijinal_fiyat(veri):
    veri("EU", "AYNI", kurlar=[(3, "EUR", EUR)])
    from app.database import get_db
    conn = get_db()
    try:
        groups, _ = QR.compute_comparisons(conn, ayrinti=True)
    finally:
        conn.close()
    g = next(x for x in groups if x["product_code"] == "EU")
    r2 = QR.tedarikci_sonucu(g, 2)
    assert (r2["bu_ham_fiyat"], r2["bu_ham_pb"]) == (7.2, "EUR") and r2["fiyat"] == pytest.approx(9.0)
    assert r2["bu_kur_notu"] == "teklif 7,20 EUR · kur 37,50 (sipariş günü kuru, en yakın sipariş 3 gün önce)"
    # kazanan (1) USD = kıyas para birimi: orijinal alanları None
    assert (r2["kazanan_ham_fiyat"], r2["kazanan_ham_pb"], r2["kazanan_kur_notu"]) == (None, None, None)
    r1 = QR.tedarikci_sonucu(g, 1)
    assert (r1["bu_ham_fiyat"], r1["bu_ham_pb"], r1["bu_kur_notu"]) == (None, None, None)
    ga = next(x for x in groups if x["product_code"] == "AYNI")
    for sid in ga["_ayrinti"]["teklifci"]:
        r = QR.tedarikci_sonucu(ga, sid)
        assert [r[f"{o}_{a}"] for o in ("bu", "kazanan") for a in ("ham_fiyat", "ham_pb", "kur_notu")] == [None] * 6
