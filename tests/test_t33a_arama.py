"""Tur 33-A — kapsamlı arama: ayrıştırıcı, katlama, tür bazlı arama, VE / türler arası ilişki, YETKİ (sızıntı yok),
liste aramaları ve ekran kataloğunun arayüz menüsüyle aynılığı. Veriler UYDURMA."""
import os
import re
import sqlite3

import pytest

from app.services import arama as A
from tests import test_firma_yetki_detektor as D
from tests.test_t32a_yetki_profilleri import _istemci, _kullanici, _profil

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ═══ 1. Ayrıştırıcı + katlama (saf fonksiyon) ═══════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("a,b", [
    ("Çamkıya", "camkiya"), ("ÇAMKIYA", "camkiya"), ("camkıya", "camkiya"), ("ŞİŞEDAL", "sisedal"),
    ("Işık", "isik"), ("İstanbul", "istanbul"), ("ISIK", "isik"), ("Öğüt", "ogut"), ("Ünal", "unal"),
    ("Müller", "muller"), ("Straße", "strasse"), ("Ærø", "aero"),
])
def test_katlama_tablosu(a, b):
    assert A.bitisik(a) == b
    assert A.katla(a) == b


def test_katlama_bosluk_noktalama():
    assert A.bitisik("PO-0012") == A.bitisik("po 0012") == A.bitisik("Po.0012") == "po0012"
    assert A.katla("  Çam   Ltd. Şti. ") == "cam ltd sti"


@pytest.mark.parametrize("etiket,tur", [
    ("tedarikçi", "tedarikci"), ("tedarikci", "tedarikci"), ("TEDARİKÇİ", "tedarikci"), ("ted", "tedarikci"),
    ("supplier", "tedarikci"), ("vendor", "tedarikci"),
    ("ürün", "urun"), ("urun", "urun"), ("malzeme", "urun"), ("stok", "urun"), ("product", "urun"), ("item", "urun"),
    ("kod", "urun"), ("sipariş", "siparis"), ("siparis", "siparis"), ("po", "siparis"), ("order", "siparis"),
    ("talep", "talep"), ("req", "talep"), ("requisition", "talep"), ("teklif", "teklif"), ("rfq", "teklif"),
    ("quote", "teklif"), ("firma", "firma"), ("şirket", "firma"), ("sirket", "firma"), ("company", "firma"),
    ("kişi", "kisi"), ("kisi", "kisi"), ("satınalmacı", "kisi"), ("satinalmaci", "kisi"), ("onaycı", "kisi"),
    ("onayci", "kisi"), ("talepçi", "kisi"), ("talepci", "kisi"), ("buyer", "kisi"), ("approver", "kisi"),
    ("grup", "grup"), ("kategori", "grup"), ("category", "grup"),
    ("ekran", "ekran"), ("sayfa", "ekran"), ("analiz", "ekran"), ("rapor", "ekran"), ("report", "ekran"),
    ("page", "ekran"),
])
def test_etiket_esanlamlari(etiket, tur):
    t = A.ayristir(f"{etiket}: deger")
    assert [(x["etiket"], x["deger"]) for x in t] == [(tur, "deger")]


def test_firma_tedarikci_degildir():
    assert A.ayristir("firma: x")[0]["etiket"] == "firma"


def test_virgul_noktali_virgul_bosluk():
    t = A.ayristir(" tedarikçi:  artuyd ,ürün: çamkıya;  0120 ,, ; ")
    assert [(x["etiket"], x["deger"], x["katli"]) for x in t] == [
        ("tedarikci", "artuyd", "artuyd"), ("urun", "çamkıya", "camkiya"), (None, "0120", "0120")]


def test_bilinmeyen_ve_bos_etiket():
    t = A.ayristir("bilinmez: abc, ürün:, x")
    assert t[0]["etiket"] is None and t[0]["deger"] == "bilinmez: abc"   # 33-B: bilinmeyen önek → TAMAMI etiketsiz
    assert t[0]["bit"] == "bilinmezabc" and t[0]["etiket_ham"] is None
    assert t[1]["etiket"] == "urun" and t[1]["bos"]                   # boş değer terim sayılmaz
    assert t[2]["kisa"]                                               # tek harf yok sayılır
    assert [x["deger"] for x in A.gecerli(t)] == ["bilinmez: abc"]


def test_bastaki_sifir_ve_skor():
    t = A.ayristir("0120")[0]
    assert t["numara"] == "120"
    assert A.alan_skoru(t["bit"], t["numara"], "120") == A.TAM
    assert A.alan_skoru(t["bit"], t["numara"], "00120") == A.TAM
    assert A.alan_skoru(t["bit"], t["numara"], "PO-0120-A") == A.BAS            # sözcük başı
    assert A.alan_skoru(t["bit"], t["numara"], "PO0120A") == A.ICERIR
    c = A.ayristir("çam")[0]
    assert A.alan_skoru(c["bit"], c["numara"], "Çam") == A.TAM
    assert A.alan_skoru(c["bit"], c["numara"], "ÇAMKIYA Su") == A.BAS
    assert A.alan_skoru(c["bit"], c["numara"], "Kaya Çam Ltd") == A.BAS            # sözcük başı
    assert A.alan_skoru(c["bit"], c["numara"], "Akçam") == A.ICERIR
    assert A.alan_skoru(c["bit"], c["numara"], "Kum") == 0


# ═══ 1b. Tur 33-B — taze göz bulguları (DENETIM-33A) ════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("terim,alan,beklenen", [
    # baştaki sıfır YALNIZ sayı olarak eşit alan / rakam parçası için yok sayılır (DÜŞÜK-4)
    ("007", "K-77", 0), ("007", "77", 0), ("007", "7", A.TAM), ("007", "0007", A.TAM), ("007", "K-7", A.ICERIR),
    ("007", "K-0007", A.ICERIR), ("007", "0077", A.BAS),                       # 0077 yazıldığı gibi önek
    ("0001", "SA-1001", 0), ("0001", "1205", 0), ("0001", "1", A.TAM), ("0001", "A-0001", A.BAS),
    ("0120", "1205", 0), ("0120", "01205", A.BAS), ("0120", "120", A.TAM), ("0120", "PO-120/5", A.ICERIR),
    ("120", "0120", A.TAM), ("120", "K-00120", A.ICERIR), ("12", "0012345", A.ICERIR),
    ("a7", "K-77", 0), ("k07", "K-7", 0),                                     # rakam olmayan terimde sıfır anlamlı
])
def test_bastaki_sifir_yalniz_rakam_parcasi_esitliginde(terim, alan, beklenen):
    t = A.ayristir(terim)[0]
    assert A.alan_skoru(t["bit"], t["numara"], alan) == beklenen
    assert A._skor_h(t, (A._hazir(alan),)) == beklenen                        # dizin eşi aynı kural


def test_vurgu_bastaki_sifir_yalniz_esit_parca():
    p = A.vurgu("K-77 / K-0007", A.ayristir("007"))
    assert [x["metin"] for x in p if x["vurgu"]] == ["0007"]


def test_birlesik_noktali_i_katlamasi():
    birlesik = "i̇stanbul"                          # "i̇stanbul" — i + U+0307 (NFC'de birleşmez)
    assert A.katla(birlesik) == A.katla("İstanbul") == "istanbul"
    assert A.bitisik(birlesik) == "istanbul"
    assert A.katla("İSİK Ltd") == "isik ltd"
    from app.services.kimlik import ad_anahtari
    assert ad_anahtari("İstanbul") == "İSTANBUL"                # kimlik anahtarı DEĞİŞMEDİ (yalnız arama katlaması)


def test_bilinmeyen_onek_bolunmez():
    t = A.ayristir("ABC Ltd: Şube")
    assert len(t) == 1 and t[0]["etiket"] is None and t[0]["deger"] == "ABC Ltd: Şube" and t[0]["bit"] == "abcltdsube"
    assert A.ayristir("tedarikçi: ABC Ltd: Şube")[0]["deger"] == "ABC Ltd: Şube"   # bilinen etiket: değer bütün


def test_terim_ve_uzunluk_siniri_ayristirici():
    A.ayristir(", ".join(["ab"] * A.AZAMI_TERIM))
    with pytest.raises(A.AramaSiniri) as e:
        A.ayristir(", ".join(["ab"] * (A.AZAMI_TERIM + 1)))
    assert e.value.status_code == 422
    with pytest.raises(A.AramaSiniri):
        A.ayristir("a" * (A.AZAMI_UZUNLUK + 1))


def test_vurgu_ozgun_metinde():
    p = A.vurgu("ÇAMKIYA Su A.Ş.", A.ayristir("camkiya"))
    assert p[0] == {"metin": "ÇAMKIYA", "vurgu": True} and p[1]["vurgu"] is False


def test_oneriler():
    assert {o["tur"] for o in A.oneriler("ted")} == {"tedarikci"}
    assert "urun" in {o["tur"] for o in A.oneriler("x, ür")}
    assert A.oneriler("ürün: ç") == []


# ═══ 2. Uç — sentetik veri (Türkçe adlar) ═══════════════════════════════════════════════════════════════════════════

def _tohum(db_path):
    c = sqlite3.connect(db_path)
    c.executescript("""
        INSERT INTO companies(id, code, name) VALUES (1, 'K01', 'İstanbul Merkez'), (2, 'K02', 'Ankara Şube');
        INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES
            (1, 'ARTUYD Makina', '1234567890', 'T-001'), (2, 'Işık Elektrik', '2222222222', 'T-002'),
            (3, 'ŞİŞEDAL Ambalaj', '3333333333', 'T-003');
        INSERT INTO product_categories(id, name) VALUES (1, 'Kırtasiye'), (2, 'Su ürünleri');
        INSERT INTO products(id, code, name, category_id, unit) VALUES
            (1, '0120', 'Çamkıya Su 0,5 L', 2, 'AD'), (2, 'K-77', 'Kâğıt A4', 1, 'PK'),
            (3, 'Z-9', 'Çamkıya Maden Suyu', 2, 'AD');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_type, currency,
            exchange_rate, source, internal_req_no, rfq_no, requestor) VALUES
            (1, 'SA-1001', 1, 1, '2025-03-01', 'PO001', 'TRY', 1, 'SA', 'TLP-55', 'RFQ-9', 'Ömer Çelik'),
            (2, 'SA-1002', 1, 2, '2025-04-01', 'PO001', 'TRY', 1, 'SA', NULL, NULL, 'Ayşe'),
            (3, 'SA-1003', 2, 1, '2025-05-01', 'PO003', 'TRY', 1, 'SA', NULL, NULL, 'Ayşe');
        INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax) VALUES
            (1, 1, 10, 5, 50), (2, 2, 3, 100, 300), (3, 2, 1, 100, 100), (2, 3, 1, 9, 9);
        INSERT INTO requisitions(req_no, company_id, product_id, quantity, request_date, requestor) VALUES
            ('TLP-55', 1, 1, 10, '2025-02-20', 'Ömer Çelik');
        INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, currency,
            quote_date) VALUES ('RFQ-9', 'TLP-55', 1, 1, 1, 5, 10, 'TRY', '2025-02-25'),
                               ('RFQ-9', 'TLP-55', 3, 1, 1, 6, 10, 'TRY', '2025-02-26');
    """)
    c.commit()
    c.close()


@pytest.fixture
def veri(admin_client, db_path):
    _tohum(db_path)
    return admin_client


def _ara(c, q, **k):
    r = c.get("/api/ara", params={"q": q, **k})
    assert r.status_code == 200, r.text
    return r.json()


def _grup(j, tur):
    return next((g for g in j["gruplar"] if g["tur"] == tur), None)


def _basliklar(j, tur):
    g = _grup(j, tur)
    return [s["baslik"] for s in g["sonuclar"]] if g else []


def test_girissiz_401(client):
    assert client.get("/api/ara", params={"q": "abc"}).status_code == 401


@pytest.mark.parametrize("q", ["Çamkıya", "camkiya", "ÇAMKIYA", "camkıya", "CAMKİYA"])
def test_turkce_ascii_ayni_sonuc(veri, q):
    j = _ara(veri, q)
    assert set(_basliklar(j, "urun")) == {"Çamkıya Su 0,5 L", "Çamkıya Maden Suyu"}


def test_tur_bazinda(veri):
    assert _basliklar(_ara(veri, "sisedal"), "tedarikci") == ["ŞİŞEDAL Ambalaj"]
    assert _basliklar(_ara(veri, "ışık"), "tedarikci") == ["Işık Elektrik"]
    assert _basliklar(_ara(veri, "istanbul"), "firma") == ["İstanbul Merkez"]
    assert _basliklar(_ara(veri, "1234567890"), "tedarikci") == ["ARTUYD Makina"]       # VKN
    assert _basliklar(_ara(veri, "kirtasiye"), "grup") == ["Kırtasiye"]
    assert _basliklar(_ara(veri, "120"), "urun")[0] == "Çamkıya Su 0,5 L"               # kod "0120" baştaki sıfır
    j = _ara(veri, "tlp-55")
    assert _basliklar(j, "talep") == ["TLP-55"] and _basliklar(j, "siparis") == ["SA-1001"]
    assert _basliklar(j, "teklif") == ["RFQ-9"]
    assert _basliklar(_ara(veri, "teklif: rfq9"), "teklif") == ["RFQ-9"]
    j = _ara(veri, "kişi: ömer")
    assert _basliklar(j, "kisi") == ["Ömer Çelik"] and _grup(j, "tedarikci") is None
    assert _grup(j, "kisi")["sonuclar"][0]["hedef"]["rota"] == "/ekip"


def test_siralama_tam_bas_icerir(veri):
    j = _ara(veri, "urun: çamkıya su")
    assert _basliklar(j, "urun")[0] == "Çamkıya Su 0,5 L"
    g = _grup(_ara(veri, "sa-100"), "siparis")
    assert g["toplam"] == 3 and g["sonuclar"][0]["baslik"] == "SA-1003"                   # eşit skor → son tarih önce


def test_ve_mantigi_ve_iliski(veri):
    j = _ara(veri, "tedarikçi: artuyd, ürün: camkıya")
    assert _basliklar(j, "tedarikci") == ["ARTUYD Makina"]
    assert _basliklar(j, "urun") == ["Çamkıya Su 0,5 L"]           # Artuyd'dan alınmış Çamkıya ürünü
    assert _basliklar(j, "siparis") == ["SA-1001"]                 # Artuyd'ın Çamkıya ürünlü siparişi
    assert _grup(j, "firma") is None and _grup(j, "ekran") is None
    # aynı türde iki terim: ikisi de geçmeli
    assert _basliklar(_ara(veri, "ürün: çamkıya, ürün: maden"), "urun") == ["Çamkıya Maden Suyu"]
    assert _grup(_ara(veri, "ürün: çamkıya, ürün: kağıt"), "urun") is None
    j = _ara(veri, "tedarikci: isik")
    assert _basliklar(j, "siparis") == ["SA-1002"] and set(_basliklar(j, "urun")) == {"Kâğıt A4", "Çamkıya Maden Suyu"}


def test_vurgu_ve_hedef(veri):
    s = _grup(_ara(veri, "camkiya"), "urun")["sonuclar"][0]
    assert any(p["vurgu"] and p["metin"] == "Çamkıya" for p in s["parcalar"])
    assert s["hedef"]["cekmece"]["kind"] == "urun"
    g = _grup(_ara(veri, "artuyd"), "tedarikci")
    assert g["tumu"] == {"rota": "/tedarikciler", "sorgu": {"ara": "artuyd"}}


@pytest.mark.parametrize("q,yol", [("fiyat", "/analizler/fiyat"), ("tasarruf", "/teklifler"),
                                   ("onay süresi", "/analizler/surec-uyum"), ("abc", "/analizler/harcama"),
                                   ("kraljic", "/analizler/tedarikci-portfoyu"), ("risk", "/risk"),
                                   ("teklif karşılaştırma", "/teklifler"), ("rapor: kesfet", "/analizler/kesfet")])
def test_ekran_analiz_aramasi(veri, q, yol):
    j = _ara(veri, q)
    assert yol in [s["hedef"]["rota"] for s in _grup(j, "ekran")["sonuclar"]]


def test_oneri_ve_etiket_listesi(veri):
    j = _ara(veri, "tedar")
    assert j["oneriler"][0]["tur"] == "tedarikci"
    assert {e["tur"] for e in j["etiketler"]} == set(A.TURLER) - {"tesis"}     # kapı kapalı: tesis etiketi yanıtta yok


def test_gecersiz_tur_400(veri):
    assert veri.get("/api/ara", params={"q": "ab", "tur": "yok"}).status_code == 400


# ═══ 3. YETKİ — sonuç ve sayı SIZMAZ ════════════════════════════════════════════════════════════════════════════════

def _izleyici(admin, db_path, ad, firmalar=None, kurallar=(), ekranlar=None):
    pid = _profil(admin, f"P-{ad}", firmalar, kurallar, **({"ekranlar": ekranlar} if ekranlar is not None else {}))
    _kullanici(admin, ad, pid)
    return _istemci(ad)


def _hepsi(j):
    return " ".join(f"{g['tur']}:{g['toplam']}:" + " ".join(f"{s['baslik']} {s.get('alt') or ''}" for s in g["sonuclar"])
                    for g in j["gruplar"])


GIZLI_SORGULAR = ["gizli", "b-siparis", "b-talep", "9999999999", "gizli-b-rfq", "ted: gizli", "urun: gizli",
                  "kategori: gizli", "firma: gizli", "kisi: gizli", "talep: b-talep-7", "teklif: gizli"]


def test_firma_kapsami_sizmaz(admin_client, db_path):
    D._seed(db_path)
    c = _izleyici(admin_client, db_path, "a33", firmalar=[D.A])
    for q in GIZLI_SORGULAR:
        j = _ara(c, q)
        assert "GIZLI" not in _hepsi(j).upper() and "B-SIPARIS" not in _hepsi(j), (q, j)
        assert j["gruplar"] == [] or all("gizli" not in s["baslik"].lower() for g in j["gruplar"] for s in g["sonuclar"])
    # kendi firması görünür (sağlama: arama gerçekten çalışıyor)
    assert _basliklar(_ara(c, "a-siparis"), "siparis")
    # yönetici her şeyi görür (sağlama)
    assert "GIZLI" in _hepsi(_ara(admin_client, "gizli")).upper()


def test_siparis_tipi_kapsami_sizmaz(kapali_tablolar, admin_client, db_path):
    # Tur 49-Y2 (karar C): kural artık teklif/talebi kapatmaz; bu test Tur 5 F kapsam dışı makinesini KAPALI tablo
    # kipinde (conftest.kapali_tablolar — tabloyu kapatan kural) bilerek sınar.
    D._seed(db_path)
    c = _izleyici(admin_client, db_path, "t33", kurallar=[{"field": "evrak_tipi", "values": ["PO001"]}])
    for q in GIZLI_SORGULAR:
        j = _ara(c, q)
        # B firması bu profilde KAPSAMDA (yalnız tip kuralı): firma adı görünebilir; GIZLI-B-TIP siparişi ve onun
        # tedarikçisi/ürünü/kategorisi/kişileri, teklif ve talep (sütun kuralında kapsam dışı) GÖRÜNMEZ
        j["gruplar"] = [g for g in j["gruplar"] if g["tur"] != "firma"]
        assert "GIZLI" not in _hepsi(j).upper() and "B-SIPARIS-9999" not in _hepsi(j), (q, j)
    assert _basliklar(_ara(c, "b-siparis"), "siparis") == ["B-SIPARIS-9998"]      # kapsamdaki tip görünür
    # sütun kuralı → teklif/talep türü kapsam dışı: grup yok
    j = _ara(c, "a-talep-1")
    assert _grup(j, "talep") is None and _grup(j, "teklif") is None


def test_tek_ekranli_profil_kapali_tur_yok(admin_client, db_path):
    _tohum(db_path)
    c = _izleyici(admin_client, db_path, "r33", ekranlar=["raporlar"])
    j = _ara(c, "camkiya")
    assert j["gruplar"] == []                                     # çekmece açamaz: kayıt türü YOK, sayı da yok
    j = _ara(c, "rapor")
    assert {g["tur"] for g in j["gruplar"]} == {"ekran"}
    assert {s["hedef"]["rota"] for s in _grup(j, "ekran")["sonuclar"]} == {"/raporlar"}
    assert _grup(_ara(c, "fiyat"), "ekran") is None              # Analizler kapalı
    assert _grup(_ara(c, "kullanıcılar"), "ekran") is None       # Ayarlar yalnız Yönetici
    # yalnız Teklifler: teklif grubu açık, tedarikçi/sipariş (çekmece) değil → Teklifler çekmece zincirinde OLDUĞU için açık
    c2 = _izleyici(admin_client, db_path, "q33", ekranlar=["teklifler"])
    j = _ara(c2, "rfq-9")
    assert _grup(j, "teklif") and _grup(j, "talep") is None       # talep → Siparişler ekranı ister


def test_kisi_izni_yoksa_kisi_sonucu_yok(admin_client, db_path):
    _tohum(db_path)
    from tests.test_t32a_yetki_profilleri import VERI_TUM
    c = _izleyici(admin_client, db_path, "k33", ekranlar=[k for k in VERI_TUM if k != "ekip.kisi"])
    j = _ara(c, "ömer")
    assert _grup(j, "kisi") is None
    assert _grup(_ara(admin_client, "ömer"), "kisi")


def test_firma_suzgeci_baska_firma_403(admin_client, db_path):
    D._seed(db_path)
    c = _izleyici(admin_client, db_path, "f33", firmalar=[D.A])
    assert c.get("/api/ara", params={"q": "ab", "company_id": D.B}).status_code == 403


# ═══ 4. Liste aramaları — aynı katlama + virgüllü çoklu terim ═══════════════════════════════════════════════════════

def test_liste_aramalari_katlama_ve_coklu(veri):
    r = veri.get("/api/suppliers/", params={"search": "sisedal"}).json()
    assert [s["name"] for s in r["data"]] == ["ŞİŞEDAL Ambalaj"]
    r = veri.get("/api/suppliers/", params={"search": "artuyd, makina"}).json()
    assert [s["name"] for s in r["data"]] == ["ARTUYD Makina"]
    r = veri.get("/api/orders/", params={"search": "işık"}).json()
    assert {o["order_no"] for o in r["data"]} == {"SA-1002"}
    r = veri.get("/api/orders/", params={"search": "tlp-55"}).json()        # talep no artık aranır
    assert {o["order_no"] for o in r["data"]} == {"SA-1001"}
    r = veri.get("/api/products/", params={"search": "camkiya, maden"}).json()
    assert [p["name"] for p in r["data"]] == ["Çamkıya Maden Suyu"]
    r = veri.get("/api/products/", params={"search": "kirtasiye"}).json()   # grup adı artık aranır
    assert [p["name"] for p in r["data"]] == ["Kâğıt A4"]


# ═══ 5. Ekran kataloğu = arayüz menü kataloğu (tek kaynak denetimi) ═══════════════════════════════════════════════

def _oku(yol):
    with open(os.path.join(KOK, yol), encoding="utf-8") as f:
        return f.read()


def test_katalog_arayuz_menusuyle_ayni():
    kat = {k: (a, y) for k, a, _u, y, _e, _kw in A.EKRAN_KATALOGU}
    nav = re.findall(r"\{ path: '([^']+)', label: '([^']+)', group:", _oku("web/src/nav.ts"))
    assert nav, "nav.ts okunamadı"
    for p, l in nav:
        assert kat.get(p) == (l, f"/{p}"), p
    for p, l in re.findall(r"\{ path: '([^']+)', label: '([^']+)', adminOnly", _oku("web/src/nav.ts")):
        assert kat.get(p) == (l, f"/{p}"), p
    sek = re.findall(r"\{ path: '([^']+)', label: '([^']+)'", _oku("web/src/pages/AnalizlerPage.tsx"))
    assert sek
    for p, l in sek:
        assert kat.get(p) == (l, f"/analizler/{p}"), p
    # Tur 53 (Mesaj 38): Ayarlar menüsü artık kayıt defterinde (web/src/pages/ayarlar/kayit.ts) — her bölüm rotasına
    # giden bir katalog satırı var; eski ?bolum= rota tablosu yalnız kayıttaki rotalara gider
    kayit = {f"/ayarlar/{g}/{b}" for g, b in re.findall(r"\{ grup: '([a-z]+)',[^}\n]*? anahtar: '([a-z]+)'", _oku("web/src/pages/ayarlar/kayit.ts"))}
    assert kayit, "kayit.ts okunamadı"
    rotalar = {y for _a, y in kat.values()}
    assert kayit <= rotalar, sorted(kayit - rotalar)
    assert set(A.AYAR_ROTALARI.values()) <= kayit, sorted(set(A.AYAR_ROTALARI.values()) - kayit)
    for y in A.AYAR_ROTALARI.values():
        assert re.fullmatch(r"/ayarlar/(veri|tanim|erisim|kurallar|sistem)/[a-z]+", y), y
    from app.yetki_profili import TUM_ANAHTARLAR
    assert {e for *_x, e, _kw in A.EKRAN_KATALOGU} <= set(TUM_ANAHTARLAR)


# ═══ 6. Tur 33-B — dizin kapsam anahtarı, sınırlar, liste davranışı, rol / önek ═════════════════════════════════════

def _liste_metni(c, uc, search):
    r = c.get(uc, params={"search": search})
    assert r.status_code == 200, (uc, r.text)
    return r.text.upper()


def test_dizin_kapsam_anahtari_yonetici_once_sonra_kapsamli_kullanicilar(kapali_tablolar, admin_client, db_path):
    """ORTA-2: aynı süreçte ÖNCE yönetici arar (tam kapsamın dizini önbelleğe girer), SONRA kapsamlı kullanıcılar —
    yöneticinin dizini onlara verilmemeli (dizin anahtarı = veri sürümü + firma + sütun yetkisi)."""
    # Tur 49-Y2 (karar C): kural artık teklif/talebi kapatmaz; bu test Tur 5 F kapsam dışı makinesini KAPALI tablo
    # kipinde (conftest.kapali_tablolar — tabloyu kapatan kural) bilerek sınar.
    D._seed(db_path)
    from tests.test_t32a_yetki_profilleri import VERI_TUM
    a = _izleyici(admin_client, db_path, "a33b", firmalar=[D.A])
    tip = _izleyici(admin_client, db_path, "t33b", kurallar=[{"field": "evrak_tipi", "values": ["PO001"]}])
    kisisiz = _izleyici(admin_client, db_path, "k33b", firmalar=[D.A], ekranlar=[k for k in VERI_TUM if k != "ekip.kisi"])
    for q in GIZLI_SORGULAR:                                   # ısıt: yönetici her şeyi görür
        _ara(admin_client, q)
    assert "GIZLI" in _hepsi(_ara(admin_client, "gizli")).upper()
    assert "GIZLI" in _liste_metni(admin_client, "/api/orders/", "gizli")
    for q in GIZLI_SORGULAR:
        for c in (a, kisisiz):
            assert "GIZLI" not in _hepsi(_ara(c, q)).upper(), q
        j = _ara(tip, q)
        j["gruplar"] = [g for g in j["gruplar"] if g["tur"] != "firma"]
        assert "GIZLI" not in _hepsi(j).upper() and "B-SIPARIS-9999" not in _hepsi(j), q
    assert _grup(_ara(kisisiz, "a-siparis"), "siparis")        # sağlama: arama çalışıyor
    assert _grup(_ara(kisisiz, "kisi: gizli"), "kisi") is None
    for uc in ("/api/orders/", "/api/suppliers/", "/api/products/"):
        assert "GIZLI" not in _liste_metni(a, uc, "gizli"), uc
    assert "B-SIPARIS-9999" not in _liste_metni(tip, "/api/orders/", "b-siparis")
    # ters sıra da: kapsamlı kullanıcı ısıttıktan sonra yönetici eksik görmez
    assert "GIZLI" in _hepsi(_ara(admin_client, "gizli")).upper()


def test_dizin_veri_degisince_bayat_degil(veri, db_path):
    """ORTA-2: veri değişince (başka bağlantının yazımı → veri sürümü artar) dizin yeniden kurulur: silinen / adı
    değişen kayıt eski hâliyle gelmez, yeni hâli bulunur (Ara + liste)."""
    assert _basliklar(_ara(veri, "artuyd"), "tedarikci") == ["ARTUYD Makina"]
    assert {o["order_no"] for o in veri.get("/api/orders/", params={"search": "işık"}).json()["data"]} == {"SA-1002"}
    c = sqlite3.connect(db_path)
    c.execute("UPDATE suppliers SET name = 'YENIAD Makina' WHERE id = 1")
    c.execute("DELETE FROM order_items WHERE order_id = 2")
    c.execute("DELETE FROM purchase_orders WHERE id = 2")
    c.commit()
    c.close()
    assert _grup(_ara(veri, "artuyd"), "tedarikci") is None
    assert _basliklar(_ara(veri, "yeniad"), "tedarikci") == ["YENIAD Makina"]
    assert "SA-1002" not in _hepsi(_ara(veri, "sa-1002"))
    assert veri.get("/api/orders/", params={"search": "işık"}).json()["data"] == []


@pytest.mark.parametrize("uc", ["/api/suppliers/", "/api/orders/", "/api/orders/items", "/api/products/",
                                "/api/quotes/comparisons", "/api/export/orders.xlsx", "/api/export/suppliers.xlsx"])
def test_cok_terim_ve_uzun_search_422_degil_500(veri, uc):
    """DÜŞÜK-3: ~1000 virgüllü terim 500 ("Expression tree is too large") veriyordu → 422; 20 terim çalışır."""
    assert veri.get(uc, params={"search": ",".join(["ab"] * 1000)}).status_code == 422
    assert veri.get(uc, params={"search": ",".join(["a"] * (A.AZAMI_TERIM + 1))}).status_code == 422
    assert veri.get(uc, params={"search": "a" * (A.AZAMI_UZUNLUK + 1)}).status_code == 422
    assert veri.get(uc, params={"search": ",".join(["a"] * A.AZAMI_TERIM)}).status_code == 200


def test_ara_cok_terim_422(veri):
    assert veri.get("/api/ara", params={"q": ",".join(["ab"] * (A.AZAMI_TERIM + 1))}).status_code == 422
    assert veri.get("/api/ara", params={"q": "x" * (A.AZAMI_UZUNLUK + 1)}).status_code == 422


def test_liste_tek_karakter_suzer_noktalama_yok_sayilir(veri):
    """DÜŞÜK-4: liste + Excel araması tek karakterle de süzer (33-A öncesi); yalnız noktalama terim yok sayılır."""
    assert [p["name"] for p in veri.get("/api/products/", params={"search": "z"}).json()["data"]] == ["Çamkıya Maden Suyu"]
    # Tur 64-A: liste araması satırın her katalog sütununda — SA-1001'in tedarikçi VKN'si (1234567890) "4" içerir
    assert {o["order_no"] for o in veri.get("/api/orders/", params={"search": "4"}).json()["data"]} == {"SA-1001", "SA-1002", "SA-1003"}
    assert [s["name"] for s in veri.get("/api/suppliers/", params={"search": "ı, e, k"}).json()["data"]] == [
        "Işık Elektrik"]
    assert len(veri.get("/api/suppliers/", params={"search": "'"}).json()["data"]) == 3
    assert len(veri.get("/api/orders/", params={"search": "-"}).json()["data"]) == 3


def test_liste_bastaki_sifir_fazla_eslesmez(veri):
    assert veri.get("/api/products/", params={"search": "007"}).json()["data"] == []           # K-77 gelmez
    assert [p["name"] for p in veri.get("/api/products/", params={"search": "120"}).json()["data"]] == ["Çamkıya Su 0,5 L"]
    assert {o["order_no"] for o in veri.get("/api/orders/", params={"search": "0001"}).json()["data"]} == set()  # SA-1001 değil


def test_siparis_listesi_urun_kodu_ve_grubuyla_eslesir(veri):
    """Davranış (belgelendi): Siparişler araması kalemin ürün kodu / adı / ürün grubu adıyla da eşleşir."""
    assert {o["order_no"] for o in veri.get("/api/orders/", params={"search": "k-77"}).json()["data"]} == {
        "SA-1002", "SA-1003"}
    assert {o["order_no"] for o in veri.get("/api/orders/", params={"search": "kirtasiye"}).json()["data"]} == {
        "SA-1002", "SA-1003"}


def test_rol_etiketi_iliskide_rolu_suzer(veri):
    """DÜŞÜK-6: 'onaycı: ömer' Ömer'in yalnız TALEPÇİ olduğu SA-1001'i getirmez; 'talepçi: ömer' getirir."""
    j = _ara(veri, "onaycı: ömer")
    assert _grup(j, "siparis") is None and _grup(j, "talep") is None
    assert _grup(_ara(veri, "satınalmacı: ömer"), "siparis") is None
    j = _ara(veri, "talepçi: ömer")
    assert _basliklar(j, "siparis") == ["SA-1001"] and _basliklar(j, "talep") == ["TLP-55"]
    assert _basliklar(_ara(veri, "kişi: ömer"), "siparis") == ["SA-1001"]                 # rolsüz etiket: üç rol


def test_bilinmeyen_onek_liste_aramasini_genisletmez(veri):
    """DÜŞÜK-7: 'ışık: makina' bilinmeyen önek → terimin tamamı aranır (eskiden yalnız 'makina' → ARTUYD gelirdi)."""
    assert veri.get("/api/suppliers/", params={"search": "ışık: makina"}).json()["data"] == []
    assert [s["name"] for s in veri.get("/api/suppliers/", params={"search": "artuyd: makina"}).json()["data"]] == [
        "ARTUYD Makina"]
    assert [s["name"] for s in veri.get("/api/suppliers/", params={"search": "tedarikçi: artuyd"}).json()["data"]] == [
        "ARTUYD Makina"]                                                      # bilinen etiket listede yok sayılır
