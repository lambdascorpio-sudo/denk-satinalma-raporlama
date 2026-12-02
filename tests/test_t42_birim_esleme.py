"""Tur 42 K2 — birim eşleme (Ayarlar) + TEK birim kuralı + pivot sütun kesme + tasarruf birim süzgeci + talep sütun kuralı.

Birim eşleme: yönetici veride geçen birimleri görür, "ADET = AD" gibi eş birim kurar (kanonik ad seçer). Sistem olası
eşleri ÖNERİR, kendisi UYGULAMAZ. Eşleme tüm hesaplarda TEK kural (metrikler.birim_sql / birim): miktar toplamı,
ortalama birim fiyat, fiyat geçmişi serisi, tasarruf birim şartı, motor Miktar ölçüleri. Yalnız yönetici; denetim
kaydına yazılır; silinince eski hâline döner. Veriler uydurma (tests.test_hazir_raporlar._tohum + küçük ekler)."""
import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.services.analytics import icgoru as I
from tests.test_hazir_raporlar import _tohum
from tests.test_iptal_detektor import _yaz

# Ürün 1'e (A, TRY) "Adet" birimli kalem + aynı birimde iki teklif (talep T-7) — veride AD ile ADET ayrı yazılmış.
ADET_EK = """
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency,
    exchange_rate, source, internal_req_no) VALUES (62, 'S-62', 1, 1, '2025-01-15', '2025-01-15', 'PO001', 'TRY', 1.0,
    'SA', 'T-7');
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status)
    VALUES (62, 1, 3, 'Adet', 100.0, 300.0, NULL);
INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, currency,
    quote_date) VALUES ('RFQ-T-7', 'T-7', 1, 1, 1, 100.0, 3, 'ADET', 'TRY', '2025-01-14'),
    ('RFQ-T-7', 'T-7', 2, 1, 1, 90.0, 3, 'adet', 'TRY', '2025-01-14');
"""
URL = "/api/settings/birim-esleme"


@pytest.fixture
def c(admin_client, db_path):
    _tohum(db_path)
    _yaz(db_path, ADET_EK)
    # Tur 42 L1: bu dosya önceki teklif referansını SINAMAZ (detektörü tests/test_t42l1_onceki_teklif.py) — fikstürün
    # talepsiz kalemleri pencere (olası) yolunda kalsın diye önceki teklif penceresi 0 gün (yalnız aynı gün)
    _yaz(db_path, "INSERT INTO settings(key, value) VALUES ('onceki_teklif_gun', '0');")
    I.onbellek_temizle()
    return admin_client


def _esle(c, birim, kanonik):
    r = c.post(URL, json={"birim": birim, "kanonik": kanonik})
    assert r.status_code == 200, r.text       # önbellek temizliği uç noktanın işi (test temizlemez)
    return r.json()


def _sil(c, birim):
    r = c.post(URL + "/sil", json={"birim": birim})
    assert r.status_code == 200, r.text



def _urun(c, pid):
    y = c.get("/api/products/", params={"page_size": 500})
    assert y.status_code == 200, y.text
    return next(r for r in y.json()["data"] if r["product_id"] == pid)


def _motor_u1(c):
    y = c.get("/api/raporlar/calistir", params={"tanim": json.dumps(
        {"taban": "urun", "gruplar": ["para_birimi"], "olculer": ["miktar", "ort_birim_fiyat"], "limit": 50})})
    assert y.status_code == 200, y.text
    pb = None
    for r in y.json()["satirlar"]:
        if r["tur"] == "grup":
            pb = r["anahtar"]
        elif (pb, r["anahtar"]) == ("TL", 1):
            return r
    raise AssertionError("ürün 1 TL satırı yok")


def _tasarruf_u1():
    from app.database import get_db
    from app.services.analytics.tasarruf import tasarruf
    conn = get_db()
    try:
        t = tasarruf(conn, None, None)
    finally:
        conn.close()
    return t, next(r for r in t["rows"] if r["product_id"] == 1 and r["currency"] == "TL")


# ─── Ekran verisi: liste, öneri (otomatik uygulama YOK), yetki, denetim ────────────────────────────────────────

def test_liste_birimler_sayisiyla_ve_oneri_uygulanmaz(c):
    d = c.get(URL).json()
    b = {x["birim"]: x for x in d["birimler"]}
    assert b["ADET"]["kalem"] == 1 and b["ADET"]["teklif"] == 2 and b["ADET"]["kanonik"] is None
    assert b["AD"]["kalem"] >= 1
    assert d["eslemeler"] == []                                    # öneri var, eşleme YOK
    assert any(set(o["birimler"]) == {"AD", "ADET"} for o in d["oneriler"])
    assert _urun(c, 1)["quantity"] is None                         # öneri hesabı değiştirmez


def test_yalniz_yonetici(c, db_path):
    from tests.test_firma_yetki_detektor import A, _giris, _izleyici_ac
    _izleyici_ac(c, "izle_birim", [A])
    from app.main import app
    iz = TestClient(app)
    _giris(iz, "izle_birim", "Gecici-1234", "Izleyici-Birim-2026")
    assert iz.get(URL).status_code == 403
    assert iz.post(URL, json={"birim": "ADET", "kanonik": "AD"}).status_code == 403
    assert iz.post(URL + "/sil", json={"birim": "ADET"}).status_code == 403


def test_denetim_kaydi_ve_geri_alma(c, db_path):
    _esle(c, "adet", "Ad")                                         # girdi de aynı kuralla normalleşir
    assert c.get(URL).json()["eslemeler"] == [{"birim": "ADET", "kanonik": "AD"}]
    _sil(c, "ADET")
    assert c.get(URL).json()["eslemeler"] == []
    islem = [r[0] for r in sqlite3.connect(db_path).execute("SELECT action FROM audit_log WHERE ok=1")]
    assert islem.count("birim_esleme_kaydet") == 1 and islem.count("birim_esleme_sil") == 1
    assert _urun(c, 1)["quantity"] is None                         # silinince eski hâl (karışık)


@pytest.mark.parametrize("govde, kod", [
    ({"birim": "ADET", "kanonik": "ADET"}, 400),                   # kendisine
    ({"birim": "", "kanonik": "AD"}, 400),
    ({"birim": "12,5", "kanonik": "AD"}, 400),                     # birim sayılmayan değer (BIRIM_KURALI)
    ({"birim": "ADET"}, 400),
])
def test_gecersiz_govde(c, govde, kod):
    assert c.post(URL, json=govde).status_code == kod


def test_zincir_kurulmaz(c):
    _esle(c, "ADET", "AD")
    assert c.post(URL, json={"birim": "AD", "kanonik": "KG"}).status_code == 400     # kanonik başka birime bağlanmaz
    assert c.post(URL, json={"birim": "PK", "kanonik": "ADET"}).status_code == 400   # eşlenmiş birim kanonik olmaz
    assert c.post(URL + "/sil", json={"birim": "PK"}).status_code == 404


# ─── TEK birim kuralı: eşleme her hesaba aynı biçimde girer ─────────────────────────────────────────────────────

def test_python_ve_sql_birim_ayni(c):
    from app.database import get_db
    from app.services.analytics import metrikler as M
    _esle(c, "ADET", "AD")
    conn = get_db()
    try:
        es = M.birim_eslemesi(conn)
        for v in ["adet", " ADET ", "Ad", "kg", "", None, "12", "1e-09", "Adet."]:
            sql = conn.execute(f"SELECT {M.birim_sql('x')} FROM (SELECT ? AS unit) x", (v,)).fetchone()[0]
            assert sql == M.birim(v, es), v
        assert M.birim("adet", es) == "AD" and M.birim("adet") == "ADET"
    finally:
        conn.close()


def test_urunler_miktar_toplami_eslemeyle_tek_birim(c):
    assert _urun(c, 1)["quantity"] is None                         # 22 AD + 3 ADET toplanmaz
    _esle(c, "ADET", "AD")
    r = _urun(c, 1)
    assert (r["quantity"], r["quantity_unit"]) == (25, "AD")


def test_motor_miktar_ve_ortalama_eslemeyle(c):
    u = _motor_u1(c)
    assert u["degerler"]["miktar"] is None and u["olcu_birimleri"]["miktar"]["neden"] == "birim_karisik"
    _esle(c, "ADET", "AD")
    u = _motor_u1(c)
    assert u["degerler"]["miktar"] == 23                           # 10 + 4 + 6 AD + 3 ADET (TL)
    assert u["degerler"]["ort_birim_fiyat"] == pytest.approx((1000 + 440 + 540 + 300) / 23)
    assert u["olcu_birimleri"]["miktar"]["birim"] == "AD"


def test_fiyat_gecmisi_serisi_eslemeyle_birlesir(c):
    def seriler():
        d = c.get("/api/products/1/fiyat-gecmisi").json()
        return sorted(s["birim"] for s in d["seriler"] if s["para_birimi"] == "TL")
    assert seriler() == ["AD", "ADET"]
    _esle(c, "ADET", "AD")
    assert seriler() == ["AD"]


def test_tasarruf_miktar_ve_teklif_birimi_eslemeyle(c):
    _, u = _tasarruf_u1()
    assert u["quantity"] is None and u["quantity_reason"] == "birim_karisik"
    _esle(c, "ADET", "AD")
    t, u = _tasarruf_u1()
    assert (u["quantity"], u["unit"], u["quantity_reason"]) == (13, "AD", None)


# ─── Madde 4: tasarruf en ucuz teklif süzgeci TEK birim kuralıyla ─────────────────────────────────────────────

BIRIMSIZ_EK = """
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency,
    exchange_rate, source, internal_req_no) VALUES (63, 'S-63', 1, 1, '2025-01-16', '2025-01-16', 'PO001', 'TRY', 1.0,
    'SA', 'T-8'), (64, 'S-64', 1, 1, '2025-01-16', '2025-01-16', 'PO001', 'TRY', 1.0, 'SA', 'T-9');
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status)
    VALUES (63, 2, 2, NULL, 50.0, 100.0, NULL), (64, 2, 2, 'KG', 50.0, 100.0, NULL);
INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, currency,
    quote_date) VALUES ('RFQ-T-8', 'T-8', 2, 1, 2, 10.0, 2, 'KG', 'TRY', '2025-01-15'),
    ('RFQ-T-9', 'T-9', 2, 1, 2, 10.0, 2, NULL, 'TRY', '2025-01-15');
"""


def test_tasarruf_en_ucuz_teklif_birim_kurali(c, db_path):
    """Sipariş birimi boş → "birim bilinmiyor" (teklifle kıyaslanmaz); birimi boş teklif birimli siparişle eşleşmez.
    Dönem özeti / diğer teklif ortalamasıyla aynı kural (metrikler.teklif_birimi_uyar)."""
    from app.services.analytics import tasarruf as TS
    _yaz(db_path, BIRIMSIZ_EK)
    I.onbellek_temizle()
    t, _ = _tasarruf_u1()
    no = {k["order_no"] for k in t["items"]}
    assert "S-63" not in no and "S-64" not in no
    kn = t["kalem_nedeni"]
    ids = dict(sqlite3.connect(db_path).execute("SELECT order_id, id FROM order_items WHERE order_id IN (63, 64)"))
    assert kn[ids[63]] == "unit_unknown" and kn[ids[64]] == "unit_mismatch"
    assert "unit_unknown" in TS.NEDENLER


# ─── Madde 2: çapraz tablo sütun tavanı → KES (ret yok) ────────────────────────────────────────────────────────

def test_pivot_sutun_tavani_keser_ve_soyler(c, monkeypatch):
    from app.services import rapor_motoru
    monkeypatch.setattr(rapor_motoru, "PIVOT_SUTUN_EN_COK", 2)
    r = c.get("/api/raporlar/calistir", params={"tanim": json.dumps(
        {"taban": "firma", "pivot": {"satir": "firma", "sutun": "ay"}})})
    assert r.status_code == 200, r.text
    p = r.json()["pivot"]
    assert len(p["sutunlar"]) == 2 and p["kesilen_sutun"] >= 1
    assert all(len(s["hucreler"]) == 2 for s in p["satirlar"])
    # Excel: çapraz tablo Excel'e yazılmaz — kesilen sütun Dayanak'ta AÇIK sınır notuyla söylenir (sessiz kesme yok)
    import io

    import openpyxl
    x = c.get("/api/raporlar/excel", params={"tanim": json.dumps(
        {"taban": "firma", "pivot": {"satir": "firma", "sutun": "ay"}})})
    assert x.status_code == 200, x.text
    hucre = [str(v) for row in openpyxl.load_workbook(io.BytesIO(x.content))["Dayanak"].iter_rows(values_only=True)
             for v in row if v is not None]
    assert any(h.startswith(f"Çapraz tablo: ekranda ilk 2 sütun, {p['kesilen_sutun']} sütun daha") for h in hucre), hucre


def test_donem_ozeti_urun_satiri_eslemeyle_tek_birim(c):
    """Dönem özeti ürün satırı da TEK birim kuralından (birimler_nedeni + eşleme)."""
    from app.database import get_db
    from app.services.analytics.donem_ozeti import donem_ozeti

    def u1():
        conn = get_db()
        try:
            return next(u for u in donem_ozeti(conn)["urunler"] if u["product_id"] == 1)
        finally:
            conn.close()
    assert u1()["birim"] is None and u1()["miktar"] is None          # AD + ADET toplanmaz
    _esle(c, "ADET", "AD")
    u = u1()
    assert u["birim"] == "AD" and u["miktar"] is not None


# ─── KAPI ek iş: dönem özeti "seçilen hariç ortalama" — kazanan teklif vermemişse ─────────────────────────────────
# (1) kazanan talebin teklif verenleri arasında yok (kimlik, VKN, ad benzerliği yok) → talebin TÜM teklifleri "diğer";
# (2) kazanan adı bir teklif verenle benziyor (VKN yok) → hesaplanmaz, not "farklı adla kayıtlı olabilir: <ad>";
# (3) "kıyaslanabilir teklif yok" yalnız gerçekten başka teklif yoksa. VKN eşleşmesi = aynı tedarikçi (farklı kayıt).
def _gecerli_vkn():
    """Baştaki sıfırı Excel'de düşmüş geçerli VKN: '0XXXXXXXXX' ve 'XXXXXXXXX' aynı kimlik (kimlik.vkn_gecerli_mi)."""
    from app.services.kimlik import vkn_gecerli_mi
    return next(str(n) for n in range(100000001, 100100000) if vkn_gecerli_mi("0" + str(n)))


def _kazanan_tohum():
    v = _gecerli_vkn()
    return f"""
INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (20, 'ARTUYD AMBALAJ', NULL, 'T20'), (21, 'Pukcayten', NULL, 'T21'),
    (22, 'PUKCAYTEN POSET', NULL, 'T22'), (23, 'BEKUZ', NULL, 'T23'), (24, 'Pukcayten Ambalaj Ltd', NULL, 'T24'),
    (25, 'Farkli Unvan', '0{v}', 'T25'), (26, 'Baska Kayit', '{v}', 'T26');
INSERT INTO products(id, code, name, unit, category_id) VALUES (20, 'P-1', 'Poset 1', 'AD', 1),
    (21, 'P-2', 'Poset 2', 'AD', 1), (22, 'P-3', 'Poset 3', 'AD', 1), (23, 'P-4', 'Poset 4', 'AD', 1);
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency,
    exchange_rate, source, internal_req_no, buyer, payment_terms) VALUES
    (20, 'S-20', 1, 20, '2025-08-15', '2025-08-15', 'PO001', 'TRY', 1.0, 'SA', 'T20', 'Alici Bir', '30 GÜN'),
    (21, 'S-21', 1, 24, '2025-08-15', '2025-08-15', 'PO001', 'TRY', 1.0, 'SA', 'T21', 'Alici Bir', '30 GÜN'),
    (22, 'S-22', 1, 23, '2025-08-15', '2025-08-15', 'PO001', 'TRY', 1.0, 'SA', 'T22', 'Alici Bir', '30 GÜN'),
    (23, 'S-23', 1, 25, '2025-08-15', '2025-08-15', 'PO001', 'TRY', 1.0, 'SA', 'T23', 'Alici Bir', '30 GÜN');
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status) VALUES
    (20, 20, 10, 'AD', 5.0, 50.0, NULL), (21, 21, 10, 'AD', 5.0, 50.0, NULL),
    (22, 22, 10, 'AD', 5.0, 50.0, NULL), (23, 23, 10, 'AD', 5.0, 50.0, NULL);
INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, currency,
    quote_date, odeme_kosulu) VALUES
    ('R20', 'T20', 23, 1, 20, 5.45, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN'),
    ('R20', 'T20', 21, 1, 20, 4.2, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN'),
    ('R20', 'T20', 22, 1, 20, 4.2, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN'),
    ('R21', 'T21', 21, 1, 21, 4.0, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN'),
    ('R21', 'T21', 23, 1, 21, 6.0, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN'),
    ('R22', 'T22', 23, 1, 22, 5.0, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN'),
    ('R23', 'T23', 26, 1, 23, 5.0, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN'),
    ('R23', 'T23', 23, 1, 23, 7.0, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN');
"""


@pytest.fixture
def oz(admin_client, db_path):
    from tests.test_t41a_donem_ozeti import TOHUM
    k = sqlite3.connect(db_path)
    k.executescript(TOHUM + _kazanan_tohum())
    k.commit()
    k.close()
    I.onbellek_temizle()
    from tests.test_t41a_donem_ozeti import _oz
    return _oz(admin_client, n=50)


def _u(b, kod):
    return next(u for u in b["urunler"] if u["product_code"] == kod)


def test_kazanan_teklif_vermemis_tum_teklifler_diger(oz):
    from app.services.analytics import donem_ozeti as DO
    u = _u(oz, "P-1")
    assert u["diger_fiyat"] == pytest.approx((5.45 + 4.2 + 4.2) / 3, abs=1e-6)       # 3 tedarikçi, seçilen yok
    assert u["ort_tasarruf_try"] == pytest.approx(((5.45 + 4.2 + 4.2) / 3 - 5.0) * 10, abs=0.01)
    assert u["kazanan_teklif_vermemis_kalem"] == 1
    assert DO.KAZANAN_TEKLIF_VERMEMIS in (u["neden"] or "") and DO.DIGER_YOK not in (u["neden"] or "")
    assert oz["dayanak"]["kazanan_teklif_vermemis"] >= 1


def test_kazanan_adi_benzer_hesaplanmaz_not_adla(oz):
    from app.services.analytics import donem_ozeti as DO
    u = _u(oz, "P-2")
    assert u["diger_fiyat"] is None and u["ort_tasarruf_try"] is None
    assert "kazananın teklifi farklı adla kayıtlı olabilir: Pukcayten" in (u["neden"] or "")
    assert DO.DIGER_YOK not in (u["neden"] or "")
    assert oz["dayanak"]["kazanan_ad_benzer"] == 1


def test_kiyaslanabilir_teklif_yok_yalniz_gercekten_yoksa(oz):
    from app.services.analytics import donem_ozeti as DO
    u = _u(oz, "P-3")                       # tek teklif = kazananın
    assert u["diger_fiyat"] is None and DO.DIGER_YOK in (u["neden"] or "")


def test_kazanan_vkn_ile_bulunur_o_teklif_haric(oz):
    u = _u(oz, "P-4")                       # kazanan 25 ile teklif veren 26 aynı VKN → 26 seçilen; diğer yalnız BEKUZ
    assert u["diger_fiyat"] == pytest.approx(7.0) and u["ort_tasarruf_try"] == pytest.approx(20.0)
    assert u["kazanan_teklif_vermemis_kalem"] == 0


def test_ad_benzerligi_kurali():
    from app.services.analytics.tasarruf import ad_benzer_mi
    assert ad_benzer_mi("Pukcayten Ambalaj Ltd", "Pukcayten")
    assert ad_benzer_mi("PUKÇAYTEN", "Pukcayten")                 # Türkçe harf / büyük-küçük farkı
    assert not ad_benzer_mi("ARTUYD AMBALAJ", "Pukcayten")
    assert not ad_benzer_mi("Ted Dort", "Ted Bes")                 # ilk sözcük aynı, ikinci farklı, küme ⊄
    # KAPI kuralı (iç kayıt benzer): yasal ekler atılır; ilk çekirdek sözcük aynı VE
    # (ikinci çekirdek sözcük aynı YA DA kısa adın sözcükleri uzunun içinde)
    assert ad_benzer_mi("ARTUYD AMBALAJ LTD. ŞTİ.", "Artuyd Ambalaj A.Ş.")      # yalnız yasal ek farkı
    assert ad_benzer_mi("Artuyd Plastik San. Tic.", "ARTUYD PLASTIK AMBALAJ")   # ikinci sözcük aynı
    assert ad_benzer_mi("Artuyd Plastik Kalip", "ARTUYD PLASTIK AMBALAJ")      # ikinci sözcük aynı, küme ⊄
    assert ad_benzer_mi("Tedarik", "Tedarik Bes")                  # kısa ad ⊆ uzun ad (tek çekirdek ≥5 harf)
    assert not ad_benzer_mi("Ted", "Ted Bes")                      # M42: tek çekirdek <5 harf → alt küme kuralı yok
    assert ad_benzer_mi("Poset Pukcayten", "Pukcayten Poset") is False   # ilk çekirdek sözcük farklı
    assert not ad_benzer_mi("GZK PLASTIK", "BEKUZ") and not ad_benzer_mi("ARTUYD", "Pukcayten Ambalaj")  # örnek
    assert not ad_benzer_mi("LTD STI", "LTD AS")                   # yalnız ekten oluşan ad: çekirdek yok
    assert not ad_benzer_mi(None, "Pukcayten")


def test_hazir_rapor_dayanakta_kazanan_sayaclari(oz, admin_client):
    """KAPI ek: "kazanan teklif vermemiş" ve "kazananın adı benzer" sayaçları hazır rapor Dayanak'ında (ekran + Excel)
    dönem özetiyle AYNI sayıyla yazılır — sayaç yalnız API'de kalmaz."""
    import io

    import openpyxl
    from tests.test_t41a_donem_ozeti import Q3
    uc = admin_client.get("/api/quotes/donem-ozeti", params=Q3).json()["dayanak"]
    assert uc["kazanan_teklif_vermemis"] >= 1 and uc["kazanan_ad_benzer"] == 1
    beklenen = [f"Kazananın teklif vermediği kalem: {uc['kazanan_teklif_vermemis']} kalem",
                f"Kazananın adı bir teklif verenle benzeyen kalem: {uc['kazanan_ad_benzer']} kalem",
                f"Kazananın teklifi fiyat parmak iziyle bulunan kalem (güven düşük): {uc['kazanan_parmak_izi_dusuk']} kalem"]
    r = admin_client.get("/api/raporlar/hazir/donem-ozeti", params=Q3)
    assert r.status_code == 200, r.text
    notlar = r.json()["dayanak"]["notlar"]
    for b in beklenen:
        assert any(n.startswith(b) for n in notlar), (b, notlar)
    x = admin_client.get("/api/raporlar/hazir/donem-ozeti.xlsx", params=Q3)
    assert x.status_code == 200, x.text
    hucre = [str(v) for row in openpyxl.load_workbook(io.BytesIO(x.content))["Dayanak"].iter_rows(values_only=True)
             for v in row if v is not None]
    for b in beklenen:
        assert any(h.startswith(b) for h in hucre), b


# ─── KAPI ek kural 2 (karar: "yalnız ad eşleşmesi yetmez, kalemleri de eşleştir") — FİYAT PARMAK İZİ ─────────────
# Kazanan (sipariş tedarikçisi) kimlik/VKN ile teklif verenler arasında yoksa: aynı talepte siparişin TÜM kalemlerinde
# (ürün + birim + para birimi) teklif fiyatı sipariş birim fiyatına ±%0,5 eşit olan TEK teklif veren firma kazananın
# teklifi (farklı kayıt) sayılır — ortak kalem ≥2 güven yüksek, 1 düşük. Birden çok firma tutarsa belirsiz (hesap yok).
# Bulunamazsa ad benzerliği, o da yoksa "teklif vermemiş". Fikstür uydurma.
PARMAK_TOHUM = """
INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES (30, 'Kazanan Bir', NULL, 'T30'), (31, 'Alfa', NULL, 'T31'),
    (32, 'Beta', NULL, 'T32'), (33, 'Gamma Kaz', NULL, 'T33'), (34, 'Delta', NULL, 'T34'), (35, 'Epsilon', NULL, 'T35'),
    (36, 'Zeta', NULL, 'T36'), (37, 'Eta', NULL, 'T37'), (38, 'Teta', NULL, 'T38'), (39, 'Iota', NULL, 'T39'),
    (40, 'Kappa', NULL, 'T40'), (41, 'Lambda', NULL, 'T41'), (42, 'Mu', NULL, 'T42'), (43, 'Nu', NULL, 'T43');
INSERT INTO products(id, code, name, unit, category_id) VALUES (30, 'PZ-30', 'Iz 30', 'AD', 1),
    (31, 'PZ-31', 'Iz 31', 'AD', 1), (32, 'PZ-32', 'Iz 32', 'AD', 1), (33, 'PZ-33', 'Iz 33', 'AD', 1),
    (34, 'PZ-34', 'Iz 34', 'AD', 1);
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency,
    exchange_rate, source, internal_req_no, buyer, payment_terms) VALUES
    (30, 'S-30', 1, 30, '2025-08-15', '2025-08-15', 'PO001', 'TRY', 1.0, 'SA', 'T30', 'Alici Bir', '30 GÜN'),
    (31, 'S-31', 1, 33, '2025-08-15', '2025-08-15', 'PO001', 'TRY', 1.0, 'SA', 'T31', 'Alici Bir', '30 GÜN'),
    (32, 'S-32', 1, 36, '2025-08-15', '2025-08-15', 'PO001', 'TRY', 1.0, 'SA', 'T32', 'Alici Bir', '30 GÜN'),
    (33, 'S-33', 1, 40, '2025-08-15', '2025-08-15', 'PO001', 'TRY', 1.0, 'SA', 'T33', 'Alici Bir', '30 GÜN');
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status) VALUES
    (30, 30, 10, 'AD', 5.0, 50.0, NULL), (30, 31, 10, 'AD', 8.0, 80.0, NULL),
    (31, 32, 10, 'AD', 10.0, 100.0, NULL), (32, 33, 10, 'AD', 7.0, 70.0, NULL), (33, 34, 10, 'AD', 5.0, 50.0, NULL);
INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, currency,
    quote_date, odeme_kosulu) VALUES
    ('R30', 'T30', 31, 1, 30, 5.0, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN'),
    ('R30', 'T30', 31, 1, 31, 8.0, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN'),
    ('R30', 'T30', 32, 1, 30, 6.0, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN'),
    ('R30', 'T30', 32, 1, 31, 9.0, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN'),
    ('R30', 'T30', 43, 1, 30, 5.0, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN'),
    ('R30', 'T30', 43, 1, 31, 9.5, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN'),
    ('R31', 'T31', 34, 1, 32, 10.04, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN'),
    ('R31', 'T31', 35, 1, 32, 12.0, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN'),
    ('R32', 'T32', 37, 1, 33, 7.0, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN'),
    ('R32', 'T32', 38, 1, 33, 7.02, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN'),
    ('R32', 'T32', 39, 1, 33, 9.0, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN'),
    ('R33', 'T33', 41, 1, 34, 6.0, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN'),
    ('R33', 'T33', 42, 1, 34, 7.0, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN');
"""


@pytest.fixture
def iz(admin_client, db_path):
    from tests.test_t41a_donem_ozeti import TOHUM
    k = sqlite3.connect(db_path)
    k.executescript(TOHUM + PARMAK_TOHUM)
    k.commit()
    k.close()
    I.onbellek_temizle()
    from tests.test_t41a_donem_ozeti import _oz
    return _oz(admin_client, n=50)


def _kalem(urun_id):
    from app.database import get_db
    from app.services.analytics.tasarruf import tasarruf
    conn = get_db()
    try:
        return next(k for k in tasarruf(conn)["items"] if k["product_id"] == urun_id)
    finally:
        conn.close()


def test_parmak_izi_iki_kalem_yuksek_guven(iz):
    k = _kalem(30)              # Alfa iki kalemde de sipariş fiyatında; Nu yalnız birinde (TÜM kalem şartı) → Alfa
    assert k["secilen_eslesme"] == "parmak_izi" and k["secilen_guven"] == "yuksek"
    assert k["secilen_quote_id"] is not None and k["secilen_parmak_tedarikci"] == "Alfa"
    u = _u(iz, "PZ-30")         # diğer = Beta 6,0 + Nu 5,0 (Alfa kazanan sayıldı, hariç)
    assert u["diger_fiyat"] == pytest.approx(5.5) and u["ort_tasarruf_try"] == pytest.approx(5.0)
    assert "fiyat parmak iziyle" in (u["neden"] or "") and "Alfa" in u["neden"]
    assert iz["dayanak"]["kazanan_parmak_izi_yuksek"] >= 2


def test_parmak_izi_tek_kalem_dusuk_guven(iz):
    k = _kalem(32)              # Delta 10,04 ≈ 10,0 (±%0,5) tek kalem
    assert k["secilen_eslesme"] == "parmak_izi" and k["secilen_guven"] == "dusuk"
    u = _u(iz, "PZ-32")
    assert u["diger_fiyat"] == pytest.approx(12.0) and u["ort_tasarruf_try"] == pytest.approx(20.0)
    assert "güven düşük" in (u["neden"] or "")
    assert iz["dayanak"]["kazanan_parmak_izi_dusuk"] >= 1


def test_parmak_izi_iki_firma_tutarsa_belirsiz(iz):
    from app.services.analytics import tasarruf as T
    k = _kalem(33)              # Eta 7,00 ve Teta 7,02 (%0,29) ikisi de tutar
    assert k["secilen_eslesme"] == "belirsiz" and k["diger_fiyat"] is None and k["ort_tasarruf"] is None
    u = _u(iz, "PZ-33")
    assert u["diger_fiyat"] is None and T.SECILEN_ESLESME["belirsiz"] in (u["neden"] or "")


def test_parmak_izi_hic_tutmazsa_teklif_vermemis(iz):
    from app.services.analytics import donem_ozeti as DO
    k = _kalem(34)
    assert k["secilen_eslesme"] == "teklif_vermemis"
    u = _u(iz, "PZ-34")
    assert u["diger_fiyat"] == pytest.approx(6.5) and DO.KAZANAN_TEKLIF_VERMEMIS in (u["neden"] or "")


def test_parmak_izi_tolerans_yarim_yuzde():
    from app.services.analytics.tasarruf import fiyat_parmak_izi
    kal = [{"unit": "AD", "unit_price": 10.0, "currency": "TL", "product_id": 1}]

    def q(sid, p, birim="AD"):
        return {"supplier_id": sid, "price": p, "unit": birim, "currency": "TRY"}
    assert fiyat_parmak_izi(kal, lambda k: [q(1, 10.05), q(2, 10.06)]) == ([1], 1)    # %0,5 içi / dışı
    assert fiyat_parmak_izi(kal, lambda k: [q(1, 11.0)]) == ([], 1)
    assert fiyat_parmak_izi(kal, lambda k: [q(1, 10.0, "KG")]) == ([], 0)            # birim farklı: kıyas yok


# ─── Tur 42 M42 — taze-göz denetim bulguları ───────────────────────────────────────────────────────────────────────

def test_ad_noktali_kisaltma_ve_tek_cekirdek_esigi():
    """KAPI 4: "G.Z.K. Ambalaj" = "GZK Ambalaj" (noktalı kısaltma birleşir); tek çekirdek sözcüklü adda alt küme kuralı
    yalnız ilk sözcük aynı VE çekirdek ≥5 harf — "NOVA Ltd" ≁ "NOVA Gıda" (KAPI örneği; 4 harf)."""
    from app.services.analytics.tasarruf import _ad_cekirdegi, ad_benzer_mi
    assert _ad_cekirdegi("G.Z.K. Ambalaj") == ["GZK", "AMBALAJ"] == _ad_cekirdegi("GZK Ambalaj")
    assert ad_benzer_mi("G.Z.K. Ambalaj San. Tic. Ltd. Şti.", "GZK AMBALAJ A.Ş.")
    assert ad_benzer_mi("G.Z.K.", "GZK Ambalaj") is False                 # tek çekirdek 3 harf: alt küme kuralı yok
    assert not ad_benzer_mi("NOVA Ltd", "NOVA Gıda")
    assert not ad_benzer_mi("NOVA Gıda", "NOVA Ltd")
    assert ad_benzer_mi("NOVA Ltd", "Nova A.Ş.")                          # aynı çekirdek (yalnız ek farkı)
    assert ad_benzer_mi("Pukcayten", "Pukcayten Ambalaj Ltd")             # ≥5 harf: alt küme kuralı sürer
    assert not ad_benzer_mi("Gıda Nova", "NOVA Gıda")                     # ilk sözcük farklı


def test_kazanan_vkn_adimi_parmak_izi_tutmazken():
    """M8: parmak izi TUTMAYAN (fiyat farklı) ama VKN tutan kayıt → 'vkn' (adım kapalıysa 'teklif_vermemis' olur)."""
    from app.services.analytics.tasarruf import kazanan_durumu, kazanan_tedarikci
    v = _gecerli_vkn()
    it = {"supplier_id": 1, "supplier_vkn": "0" + v, "supplier_name": "Kazanan Bir"}
    tum = [{"supplier_id": 2, "supplier_vkn": v, "supplier_name": "Baska Unvan", "price": 9.0},
           {"supplier_id": 3, "supplier_vkn": None, "supplier_name": "Ucuncu", "price": 7.0}]
    durum, q = kazanan_durumu(it, tum, lambda: ([], 1))
    assert durum == "vkn" and q["supplier_id"] == 2 and kazanan_tedarikci(durum, q) == 2


def _yonetici_olmayan_ayar_izinli(c, ad, monkeypatch):
    """Ekran izni (birim eşleme ucunun ekranı) VERİLMİŞ ama yönetici olmayan kullanıcı — ekran kapısı geçer, uçtaki
    require_admin kalır. 'ayarlar' bugün yalnız Yönetici profilinde açılabildiği için (YP.YALNIZ_YONETICI) kilit bu test
    için kaldırılır: ekran kapısı ileride gevşerse ya da profil verisi bozulursa uç yine 403 vermeli."""
    from app import yetki_profili as YP
    from app.main import app
    monkeypatch.setattr(YP, "YALNIZ_YONETICI", frozenset(YP.YALNIZ_YONETICI) - {"ayarlar"})
    from tests.test_firma_yetki_detektor import A, _giris, _izleyici_ac
    uid = _izleyici_ac(c, ad, [A])
    u = next(x for x in c.get("/api/auth/users").json() if x["id"] == uid)
    p = c.get(f"/api/auth/profiller/{u['profil']['id']}").json()
    r = c.put(f"/api/auth/profiller/{p['id']}", json={
        "ad": p["ad"], "aciklama": p.get("aciklama"), "tum_firmalar": p["tum_firmalar"],
        "firmalar": [f["id"] for f in p["firmalar"]],
        "kurallar": [{"field": k["field"], "values": [v["value"] for v in k["values"]]} for k in p["kurallar"]],
        "ekranlar": sorted(set(p["ekranlar"]) | set(p["ozel_anahtarlar"]) | {"ayarlar"})})
    assert r.status_code == 200, r.text
    iz = TestClient(app)
    _giris(iz, ad, "Gecici-1234", "Izleyici-Ayar-2026")
    return iz


def test_birim_esleme_ucu_ekran_izinli_ama_yonetici_olmayan_403(c, monkeypatch):
    """M1/M2: Ayarlar ekran izni verilmiş yönetici olmayan kullanıcı uca DOĞRUDAN çağrı yapar → 403 (asıl kapı
    require_admin). Ekran kapısının gerçekten geçtiği yetki profilinden doğrulanır (403 ekran kapısından gelmiyor)."""
    from app import yetki_profili as YP
    from app.database import get_db
    iz = _yonetici_olmayan_ayar_izinli(c, "ayar_izinli", monkeypatch)
    uid = next(x["id"] for x in c.get("/api/auth/users").json() if x["username"] == "ayar_izinli")
    conn = get_db()
    try:
        e = YP.kullanici_etkin(conn, uid)
    finally:
        conn.close()
    # Tur 53-P6 (S1=B): Birim eşleme `tanimlar` iznine bağlandı (uçta auth.tanimlar_yetkisi) — Ayarlar ekran izni YETMEZ
    for uc in ("GET /api/settings/birim-esleme", "POST /api/settings/birim-esleme", "POST /api/settings/birim-esleme/sil"):
        assert YP.ESLEME[uc] == (("tanimlar",),) and not YP.kosul_saglanir(YP.ESLEME[uc], e.acik), uc
    assert iz.get(URL).status_code == 403
    assert iz.post(URL, json={"birim": "ADET", "kanonik": "AD"}).status_code == 403
    assert iz.post(URL + "/sil", json={"birim": "ADET"}).status_code == 403
    assert c.get(URL).json()["eslemeler"] == []                    # hiçbir eşleme yazılmadı


def test_donem_ozeti_birimsiz_kalem_sayaci(c, db_path):
    """M10: tasarrufta 'unit_unknown' olan kalem dönem özetinde diger_birim_yok sayacına girer (sessiz düşmez)."""
    from app.database import get_db
    from app.services.analytics.donem_ozeti import donem_ozeti

    def sayac():
        I.onbellek_temizle()
        conn = get_db()
        try:
            return donem_ozeti(conn)["dayanak"]["diger_birim_yok"]
        finally:
            conn.close()
    once = sayac()
    _yaz(db_path, BIRIMSIZ_EK)                     # S-63 birimsiz kalem (T-8'de teklifli) → unit_unknown
    assert sayac() == once + 1


def test_icgoru_birimsiz_kalem_neden_kodu(c, db_path):
    """M11: içgörü teklif değerlendirmesi birimi bilinmeyen kalemde 'unit_unknown' döner (tasarrufla aynı kural)."""
    from app.database import get_db
    from app.services.analytics import metrikler as M
    _yaz(db_path, BIRIMSIZ_EK)
    I.onbellek_temizle()
    conn = get_db()
    try:
        tq = I._Teklifler(conn, 1)
        rk = conn.execute("SELECT internal_req_key FROM quotes WHERE internal_req_no = 'T-8'").fetchone()[0]
        kod = conn.execute("SELECT code FROM products WHERE id = 2").fetchone()[0]
        k = {"product_id": 2, "pcode": kod, "internal_req_key": rk, "donem_tarihi": "2025-01-16",
             "cur": M.para_birimi("TRY"), "ukey": M.birim(None), "unit_price": 50.0, "quantity": 2}
        assert tq.degerlendir(k)[0] == "unit_unknown"
        assert tq.degerlendir({**k, "ukey": M.birim("KG")})[0] is None        # birimli aynı kalem kıyaslanır
    finally:
        conn.close()


MOTOR_GRUP_EK = """
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency,
    exchange_rate, source, internal_req_no) VALUES (66, 'S-66', 1, 1, '2025-01-17', '2025-01-17', 'PO001', 'TRY', 1.0,
    'SA', 'T-11');
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status)
    VALUES (66, 1, 2, 'AD', 100.0, 200.0, NULL);
INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, currency,
    quote_date) VALUES ('RFQ-T-11', 'T-11', 1, 1, 1, 100.0, 2, 'AD', 'TRY', '2025-01-16'),
    ('RFQ-T-11', 'T-11', 2, 1, 1, 80.0, 2, 'AD', 'TRY', '2025-01-16');
"""


def test_motor_diger_teklif_grubu_birim_eslemesiyle(c, db_path):
    """KAPI 2 (rapor_motoru kalem_teklif_haritasi): diğer teklif ağırlıklı ortalamasının grup anahtarı TEK birim
    kuralıyla — ADET=AD eşlenince AD ve ADET kalemleri aynı grupta (ortalama hesaplanır); eşleme yokken karışık (boş)."""
    _yaz(db_path, MOTOR_GRUP_EK)
    I.onbellek_temizle()

    def deger():
        y = c.get("/api/raporlar/calistir", params={"tanim": json.dumps(
            {"taban": "urun", "gruplar": ["para_birimi"], "olculer": ["diger_teklif_fiyat"], "limit": 50})})
        assert y.status_code == 200, y.text
        pb = None
        for r in y.json()["satirlar"]:
            if r["tur"] == "grup":
                pb = r["anahtar"]
            elif (pb, r["anahtar"]) == ("TL", 1):
                return r["degerler"]["diger_teklif_fiyat"]
        raise AssertionError("ürün 1 TL satırı yok")
    assert deger() is None                                         # AD + ADET: iki grup → hesaplanmaz
    _esle(c, "ADET", "AD")
    t, _ = _tasarruf_u1()
    ks = [k for k in t["items"] if k["product_id"] == 1 and k["currency"] == "TL" and k["diger_fiyat"] is not None]
    assert {k["unit"].upper() for k in ks} >= {"AD", "ADET"}
    beklenen = sum(k["diger_fiyat"] * k["quantity"] for k in ks) / sum(k["quantity"] for k in ks)
    assert deger() == pytest.approx(beklenen, rel=1e-6)


# KAPI 1: parmak izi kalem SÜZGECİNDEN bağımsız — aynı siparişte iki kategori; Alfa iki kalemde de sipariş fiyatında
SUZGEC_IZ_EK = """
INSERT INTO product_categories(id, name, parent_id) VALUES (90, 'Iz Kat Iki', NULL);
INSERT INTO products(id, code, name, unit, category_id) VALUES (36, 'PZ-36', 'Iz 36', 'AD', 1),
    (37, 'PZ-37', 'Iz 37', 'AD', 90);
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type, currency,
    exchange_rate, source, internal_req_no, buyer, payment_terms) VALUES
    (36, 'S-36', 1, 30, '2025-08-16', '2025-08-16', 'PO001', 'TRY', 1.0, 'SA', 'T36', 'Alici Bir', '30 GÜN');
INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, line_status) VALUES
    (36, 36, 10, 'AD', 5.0, 50.0, NULL), (36, 37, 10, 'AD', 8.0, 80.0, NULL);
INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, currency,
    quote_date, odeme_kosulu) VALUES
    ('R36', 'T36', 31, 1, 36, 5.0, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN'),
    ('R36', 'T36', 31, 1, 37, 8.0, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN'),
    ('R36', 'T36', 32, 1, 36, 6.0, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN'),
    ('R36', 'T36', 32, 1, 37, 9.0, 1, 'AD', 'TRY', '2025-08-01', '30 GÜN');
"""


def test_parmak_izi_kalem_suzgecinden_bagimsiz(iz, admin_client, db_path):
    from tests.test_t41a_donem_ozeti import Q3
    _yaz(db_path, SUZGEC_IZ_EK)
    I.onbellek_temizle()

    def satir(f):
        r = admin_client.get("/api/quotes/donem-ozeti", params={**Q3, "n": 50, "f": f})
        assert r.status_code == 200, r.text
        return next(u for u in r.json()["urunler"] if u["product_code"] == "PZ-36")
    tam = satir([Q3["f"]])
    suzgecli = satir([Q3["f"], "kategori:1"])                      # PZ-37 (kategori 90) süzgeç dışında
    assert "güven yüksek" in (tam["neden"] or "") and "Alfa" in tam["neden"]
    assert suzgecli["neden"] == tam["neden"]
    assert (suzgecli["diger_fiyat"], suzgecli["ort_tasarruf_try"]) == (tam["diger_fiyat"], tam["ort_tasarruf_try"])


def test_dusuk_guven_tasarrufu_baslik_toplamina_girmez(iz, admin_client):
    """KAPI 3: tek ortak kalemli parmak izi (PZ-32, Delta) satırda hesaplanır ama başlık toplamına girmez; ayrı 'düşük
    güvenli tasarruf' (dönem özeti + hazır rapor ekranı + Excel)."""
    import io

    import openpyxl
    from app.services.analytics import donem_ozeti as DO
    from tests.test_t41a_donem_ozeti import Q3
    u = _u(iz, "PZ-32")
    assert u["ort_tasarruf_try"] == pytest.approx(20.0)            # satır hesaplanır
    dg = iz["tasarruf_tum"]["dusuk_guven"]
    assert dg["kalem"] >= 1 and dg["tl"] >= 20.0 and dg["not"] == DO.DUSUK_GUVEN_NOTU      # PZ-32 içinde
    assert "pazarlıkla eşitlenmiş olabilir" in DO.DUSUK_GUVEN_NOTU
    satir_toplami = sum(x["ort_tasarruf_try"] or 0 for x in iz["urunler"])
    assert iz["urun_sayisi"] == len(iz["urunler"])                # n=50: tüm ürünler satırda
    assert iz["tasarruf_tum"]["tl"] == pytest.approx(satir_toplami - dg["tl"], abs=0.02)
    pb_tl = next(p for p in iz["tasarruf_tum"]["para_birimleri"] if p["para_birimi"] == "TL")
    assert pb_tl["kalem"] == iz["tasarruf_tum"]["kalem"]           # para birimi satırı da düşük güvenliyi almaz
    uc = admin_client.get("/api/quotes/donem-ozeti", params={**Q3, "n": 50}).json()
    r = admin_client.get("/api/raporlar/hazir/donem-ozeti", params={**Q3, "n": 50})
    assert r.status_code == 200, r.text
    s = {x["anahtar"]: x for x in r.json()["sayilar"]}
    assert s["tasarruf_oran"]["deger"] == uc["tasarruf_ilk_n"]["oran_pct"]              # Tur 88-P: 1. kutu oran
    assert uc["tasarruf_ilk_n"]["oran_kalem"] <= uc["tasarruf_ilk_n"]["kalem"]          # başlık: düşük güvenli hariç
    du = uc["tasarruf_ilk_n"]["dusuk_guven"]
    assert du["kalem"] >= 1 and du["metin"] in r.json()["dayanak"]["notlar"]
    assert du["metin"].startswith(f"Düşük güvenli tasarruf (başlık toplamına girmez): {M_tr(du['tl'])} TL · "
                                  f"{du['kalem']} kalem — ")
    assert "fiyat tek kalemde tutuyor, pazarlıkla eşitlenmiş olabilir" in du["metin"]
    x = admin_client.get("/api/raporlar/hazir/donem-ozeti.xlsx", params={**Q3, "n": 50})
    assert x.status_code == 200, x.text
    hucre = [str(v) for ws in openpyxl.load_workbook(io.BytesIO(x.content)).worksheets
             for row in ws.iter_rows(values_only=True) for v in row if v is not None]
    assert du["metin"] in hucre, hucre[:40]


def M_tr(v):
    from app.services.analytics import metrikler as M
    return M.tr_sayi(v, 2)
