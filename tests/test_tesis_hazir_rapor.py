"""Tur 77 P8: hazır raporlarda tesis. Yeni rapor `TEMEL`e bir satırla katılır.

`tablo`: GET /api/raporlar/hazir/{id} satırında Tesis etiketi · `motor`: raporun `motor_varyant` tanımı motor ucunda.
Sözleşme: iki ayrı etiket · kısıtlı kullanıcıda başka tesis yok · kapı kapalıyken başlık ve varyant yok. Yalnız uydurma veri.
"""
import io
import json
import sqlite3

import openpyxl
import pytest

from app.services import hazir_raporlar as H
from app.services.kimlik import numara_anahtari as _numara_anahtari
from tests.test_tesis_yetki_detektor import kur  # noqa: F401  (fikstür)

E_A01 = "A01 / 01 - Tesis A Bir"
E_A02 = "A01 / 02 - GIZLI-T-A02-TESIS"
E_B01 = "B02 / 01 - GIZLI-T-B01-TESIS"
GIZLI = ("GIZLI-T-A02-TESIS", "GIZLI-T-B01-TESIS")

TEMEL = [
    ("firma-harcama", "tablo"),
    ("vade", "tablo"),
    ("fatura-farki", "tablo"),
    ("acik-tesis", "tablo"),
    ("tesis-harcama", "tablo"),
    ("aylik-harcama", "motor"),
    ("kategori-tedarikci", "motor"),
    ("kategori-degisim", "motor"),
    ("doviz", "motor"),
    ("satinalmaci", "motor"),
]


def _faturali(db_path, kosul="tesis_id IS NOT NULL"):
    """Fatura farkı kalem düzeyinde: faturası karşılaştırılabilir kalem."""
    c = sqlite3.connect(db_path)
    c.execute(f"UPDATE order_items SET invoice_unit_price = unit_price * 1.1, received_qty = quantity, invoice_status = 'OK' "
              f"WHERE {kosul}")
    c.commit()
    c.close()


def _kapat(db_path):
    c = sqlite3.connect(db_path)
    c.execute("UPDATE settings SET value = 'kapali' WHERE key = 'tesis_boyutu'")
    c.commit()
    c.close()


def _hazir(istemci, rid):
    r = istemci.get(f"/api/raporlar/hazir/{rid}")
    assert r.status_code == 200, (rid, r.text[:300])
    return r


def _tablo_etiketleri(istemci, rid):
    r = _hazir(istemci, rid)
    t = r.json()["tablo"]
    anahtar = "ad" if H.RAPOR[rid].kapili else "tesis"       # tümüyle kapılı rapor zaten tesis satırıdır
    assert anahtar in {s["anahtar"] for s in t["sutunlar"]}, rid
    return {e for s in t["satirlar"] if s.get(anahtar) for e in s[anahtar].split(" · ")}, r.text


def _motor_etiketleri(istemci, rid):
    h = _hazir(istemci, rid).json()
    tanim = h["motor_varyant"]
    assert tanim["taban"] == "tesis" and tanim["gruplar"] == H.RAPOR[rid].motor["gruplar"]
    r = istemci.get("/api/raporlar/calistir", params={"tanim": json.dumps(tanim)})
    assert r.status_code == 200, (rid, r.text[:300])
    return {s["hucreler"]["tesis"] for s in r.json()["satirlar"] if s["tur"] == "satir"}, r.text


ETIKET = {"tablo": _tablo_etiketleri, "motor": _motor_etiketleri}


@pytest.mark.parametrize("rid,yol", TEMEL)
def test_iki_ayri_tesis_etiketi(kur, rid, yol):
    admin, _ = kur("s1", on=_faturali)
    etiket, _metin = ETIKET[yol](admin, rid)
    assert {E_A01, E_A02} <= etiket, (rid, etiket)


@pytest.mark.parametrize("rid,yol", TEMEL)
def test_kisitli_kullanicida_baska_tesis_yok(kur, rid, yol):
    _, izleyici = kur("s1", on=_faturali)
    etiket, metin = ETIKET[yol](izleyici, rid)
    assert etiket == {E_A01}, (rid, etiket)
    assert not [g for g in GIZLI if g in metin], rid
    if yol == "motor":                                       # hazır yanıtı da sızdırmaz
        assert not [g for g in GIZLI if g in _hazir(izleyici, rid).text], rid


@pytest.mark.parametrize("rid,yol", TEMEL)
def test_kapi_kapaliyken_baslik_ve_varyant_yok(kur, db_path, rid, yol):
    admin, _ = kur("s1", on=_faturali)
    _kapat(db_path)
    out = _hazir(admin, rid).json()
    if H.RAPOR[rid].kapili:                                  # doğrudan istekte kilit: kaynak çağrılmaz, satır yok
        assert out["kilit"] == H.TESIS_KAPALI and out["tablo"]["satirlar"] == [], rid
        return
    assert "motor_varyant" not in out and "ikiz" not in out, rid
    assert "tesis" not in {s["anahtar"] for s in out["tablo"]["sutunlar"]}, rid
    assert not [s for s in out["tablo"]["satirlar"] if "tesis" in s], rid


def test_kapi_kapaliyken_yetki_kisiti_kalir(kur, db_path):
    _, izleyici = kur("s1", on=_faturali)
    _kapat(db_path)
    metin = _hazir(izleyici, "firma-harcama").text
    assert "GIZLI-T-A02-KATEGORI" not in metin and "GIZLI-T-B01-KATEGORI" not in metin


def test_fatura_farki_yalniz_karsilastirilan_kalemin_tesisini_gosterir(kur):
    admin, _ = kur("s1", on=lambda p: _faturali(p, "tesis_id = 501"))
    satirlar = _hazir(admin, "fatura-farki").json()["tablo"]["satirlar"]
    hucre = {s["firma"]: s["tesis"] for s in satirlar}
    assert hucre["Firma A"] == E_A01


def test_acik_firma_ikizi_kapiya_bagli(kur, db_path):
    admin, _ = kur("s1", on=_faturali)
    assert _hazir(admin, "acik-firma").json()["ikiz"] == "acik-tesis"
    _kapat(db_path)
    assert "ikiz" not in _hazir(admin, "acik-firma").json()


def _katalog_satirlari(istemci):
    r = istemci.get("/api/raporlar/katalog")
    assert r.status_code == 200, r.text
    return {x["id"]: x for k in r.json()["konular"] for x in k["raporlar"]}


def test_katalog_kapiya_uyar(kur, db_path):
    admin, _ = kur("s1", on=_faturali)
    acik = _katalog_satirlari(admin)
    assert "acik-tesis" in acik and acik["acik-firma"]["ikiz"] == "acik-tesis"
    assert acik["aylik-harcama"]["motor_varyant"]["taban"] == "tesis"
    _kapat(db_path)
    kapali = _katalog_satirlari(admin)
    assert "acik-tesis" not in kapali
    assert not [k for k, x in kapali.items() if "motor_varyant" in x or "ikiz" in x]


def test_kisi_izni_degismez():
    r = H.RAPOR["satinalmaci"]
    assert r.izinler == (H.KISI,) and "satinalmaci" in r.sutunlar and "alan:satinalmaci" in r.motor_varyant["gruplar"]


@pytest.mark.parametrize("satir,beklenen", [
    ({"tesis_id": 1, "tesis": "F / 01 - X"}, "F / 01 - X"),
    ({"tesis_id": None, "tesis": None}, "Tesis atanmamış"),
    ({"tesis_id": None, "tesis": "Karışık"}, "Karışık"),
    ({"tesis_kirilimi": [{"tesis": "F / 01 - X"}, {"tesis": "Tesis atanmamış"}]}, "F / 01 - X · Tesis atanmamış"),
    ({"tesis_kirilimi": []}, None),
    ({"company_name": "Firma A"}, None),                     # tesis anlamı olmayan satıra sahte değer yok
])
def test_tesis_hucresi(satir, beklenen):
    assert H._tesis_hucresi(satir) == beklenen
    assert H.al(satir, H.TESIS_SUTUNU.yol) == beklenen


def _excel_basliklari(icerik):
    wb = openpyxl.load_workbook(io.BytesIO(icerik), read_only=True)
    return {h for ws in wb.worksheets for satir in ws.iter_rows(max_row=30, values_only=True) for h in satir if isinstance(h, str)}


def test_excel_kapiya_uyar(kur, db_path):
    admin, _ = kur("s1", on=_faturali)
    r = admin.get("/api/raporlar/hazir/firma-harcama.xlsx")
    assert r.status_code == 200 and "Tesis" in _excel_basliklari(r.content)
    _kapat(db_path)
    r = admin.get("/api/raporlar/hazir/firma-harcama.xlsx")
    assert r.status_code == 200 and "Tesis" not in _excel_basliklari(r.content)


# ── İkinci parti: farkli-fiyat, kacan-tasarruf, tasarruf, teklifsiz-siparis, nakliye-tedarikci, en-ucuz-toplam, sart-farki,
#    birlestirme, parcali-alim (tablo) · tedarikci-harcama, urun-aralik (motor varyantı) · tesis-harcama (ikiz) ─────────
SUP_YEDEK, URUN_NAKLIYE, PO_ORTAK_A01, PO_ORTAK_A02 = 7, 30, 31, 32
TESIS_A01, TESIS_A02 = 501, 502
NAKLIYE_GIZLI = 51                                            # karışık siparişin A-02'deki nakliye kalemi; kısıtlı kullanıcıya görünmez
KARISIK = "Karışık"
ATANMAMIS = "Tesis atanmamış"


def _p8_veri(db_path):
    """Kaynak uçlar boş dönmesin diye küçük uydurma küme. Üç teklif grubu tek tesisli (A-01, A-02), biri karışık; ortak tedarikçiden
    aynı ürün iki tesiste aynı gün (fiyat farkı + parçalı alım); üç siparişte nakliye kalemi (kural `_nakliye_kurali` ile açılır)."""
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO suppliers(id, name) VALUES (?, 'Uyd Ted Yedek')", (SUP_YEDEK,))
    c.execute("INSERT INTO products(id, code, name, category_id, unit) VALUES (?, 'A01GDR-HZM-403', 'Uyd Nakliye', 1, 'AD')",
              (URUN_NAKLIYE,))
    for po, no, tesis in ((PO_ORTAK_A01, "UYD-ORTAK-1", TESIS_A01), (PO_ORTAK_A02, "UYD-ORTAK-2", TESIS_A02)):
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, "
                  "tesis_id, tesis_durumu) VALUES (?, ?, 1, 2, '2025-03-01', 'TRY', 1.0, ?, 'tek')", (po, no, tesis))
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax, "
                  "tesis_id) VALUES (?, 1, 10, 'AD', 150, 1500, 1500, ?)", (po, tesis))
    for po, tutar, tesis in ((1, 50, TESIS_A01), (3, 60000, TESIS_A02), (2, 40, TESIS_A01),
                             (PO_ORTAK_A01, 70, TESIS_A01), (PO_ORTAK_A02, 80, TESIS_A02)):
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax, "
                  "tesis_id) VALUES (?, ?, 1, 'AD', ?, ?, ?, ?)", (po, URUN_NAKLIYE, tutar, tutar, tutar, tesis))
    gruplar = (
        ("UYD-TALEP-A01", 1, 1, 1, ((1, 100, "nakliye_haric", TESIS_A01), (2, 80, "nakliye_haric", TESIS_A01),
                                    (SUP_YEDEK, 82, "nakliye_dahil", TESIS_A01))),
        ("UYD-TALEP-A02", 4, 3, 3, ((3, 777777.77, "nakliye_haric", TESIS_A02), (2, 700000, "nakliye_haric", TESIS_A02),
                                    (SUP_YEDEK, 720000, "nakliye_dahil", TESIS_A02))),
        ("UYD-TALEP-KAR", 9, 8, 1, ((1, 20, None, TESIS_A01), (2, 15, None, TESIS_A02))),
        ("UYD-TALEP-KSP", 2, 2, 2, ((2, 100, "nakliye_haric", TESIS_A01), (1, 70, "nakliye_haric", TESIS_A01),
                                    (SUP_YEDEK, 75, "nakliye_dahil", TESIS_A01))),
        ("UYD-TALEP-ATN", 6, 5, 5, ((5, 777777.77, None, None), (2, 700000, None, None))),
    )
    for talep, kalem, po, urun, teklifler in gruplar:
        anahtar = _numara_anahtari(talep)
        c.execute("UPDATE order_items SET internal_req_no = ?, internal_req_key = ? WHERE id = ?", (talep, anahtar, kalem))
        c.execute("UPDATE purchase_orders SET internal_req_no = ?, internal_req_key = ? WHERE id = ?", (talep, anahtar, po))
        for ted, fiyat, yukleme, tesis in teklifler:
            c.execute("INSERT INTO quotes(rfq_no, internal_req_no, internal_req_key, supplier_id, company_id, product_id, price, "
                      "quantity, unit, currency, quote_date, yukleme_tipi, odeme_kosulu, tesis_id, tesis_kaynak) "
                      "VALUES (?, ?, ?, ?, 1, ?, ?, 1, 'AD', 'TRY', '2025-02-20', ?, '30 GUN', ?, 'dosya')",
                      (f"RFQ-{talep}", talep, anahtar, ted, urun, fiyat, yukleme, tesis))
    c.execute("INSERT INTO products(id, code, name, category_id, unit) VALUES (33, 'UY-33', 'Uyd Yedek Urun', 1, 'AD')")
    for po in (33, 34):                                       # tek tesisli birleştirme grubu: hücre "Karışık" değil, tesisin kendisi
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, "
                  "tesis_id, tesis_durumu) VALUES (?, ?, 1, ?, '2025-03-01', 'TRY', 1.0, ?, 'tek')",
                  (po, f"UYD-YEDEK-{po}", SUP_YEDEK, TESIS_A02))
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax, "
                  "tesis_id) VALUES (?, 33, 1, 'AD', 10, 10, 10, ?)", (po, TESIS_A02))
    # Süzgeç tek tesise inince de iki tedarikçi kalsın (A-02'de fiyat farkı): aynı ürün, ortak tedarikçiden pahalıya
    c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax, tesis_id) "
              "VALUES (7, 33, 1, 'AD', 20, 20, 20, ?)", (TESIS_A02,))
    # Ayrışan sipariş (test_nakliye_m29c emsali): seçilen en ucuz fiyat 93 hariç + kesin nakliye > 95 dahil = 950 → ayrışıyor
    c.execute("INSERT INTO products(id, code, name, category_id, unit) VALUES (34, 'UY-34', 'Uyd Ayrisan Urun', 1, 'AD')")
    for po, no, baslik, durum, mal_tesis, nak_tesis, nakliye in (
            (35, "UYD-AYR-A01", TESIS_A01, "tek", TESIS_A01, TESIS_A01, 50),
            (36, "UYD-AYR-A02", TESIS_A02, "tek", TESIS_A02, TESIS_A02, 50),
            (37, "UYD-AYR-KAR", None, "karisik", TESIS_A01, TESIS_A02, NAKLIYE_GIZLI)):
        anahtar = _numara_anahtari(no)
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, "
                  "internal_req_no, internal_req_key, tesis_id, tesis_durumu) VALUES (?, ?, 1, 1, '2025-03-01', 'TRY', 1.0, ?, ?, ?, ?)",
                  (po, no, no, anahtar, baslik, durum))
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax, "
                  "tesis_id, internal_req_no, internal_req_key) VALUES (?, 34, 10, 'AD', 93, 930, 930, ?, ?, ?)",
                  (po, mal_tesis, no, anahtar))
        c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax, "
                  "tesis_id) VALUES (?, ?, 1, 'AD', ?, ?, ?, ?)", (po, URUN_NAKLIYE, nakliye, nakliye, nakliye, nak_tesis))
        for ted, fiyat, yukleme in ((1, 93, "nakliye_haric"), (SUP_YEDEK, 95, "nakliye_dahil")):
            c.execute("INSERT INTO quotes(rfq_no, internal_req_no, internal_req_key, supplier_id, company_id, product_id, price, "
                      "quantity, unit, currency, quote_date, yukleme_tipi, odeme_kosulu, tesis_id, tesis_kaynak) "
                      "VALUES (?, ?, ?, ?, 1, 34, ?, 10, 'AD', 'TRY', '2025-02-20', ?, '30 GUN', ?, 'dosya')",
                      (f"RFQ-{no}", no, anahtar, ted, fiyat, yukleme, mal_tesis))
    c.commit()
    c.close()


def _p8_kur(kur):
    admin, izleyici = kur("s1", on=_p8_veri)
    r = admin.put("/api/settings/nakliye/kural", json={"kurallar": [{"tur": "kod", "deger": "*-HZM-403"}]})
    assert r.status_code == 200, r.text
    return admin, izleyici


def _hucreler(yanit):
    """Tesis sütununun etiketleri; sütun yoksa kırmızı (sessiz boş küme yeşil vermesin)."""
    t = yanit.json()["tablo"]
    assert "tesis" in {s["anahtar"] for s in t["sutunlar"]}
    return {e for s in t["satirlar"] if s.get("tesis") for e in s["tesis"].split(" · ")}


def _sizinti(metin):
    """Kapsam dışı tesisin etiketi, adlı kaydı ya da tutarı yanıt metninde yok (uydurma veride bu dizgiler yalnız gizlide)."""
    return [g for g in ("GIZLI-T-", "A01 / 02", "B02 / 01", "777777", "700000", "720000") if g in metin]


def _servis(fn):
    from app.database import get_db
    conn = get_db()
    try:
        return fn(conn)
    finally:
        conn.close()


# Rapor → yönetici görünümünde beklenen tesis etiketleri (uydurma küme `_p8_veri`)
P8_TABLO = {
    "farkli-fiyat": {E_A01, E_A02},
    "kacan-tasarruf": {E_A01, E_A02, KARISIK, ATANMAMIS},
    "tasarruf": {E_A01, E_A02, ATANMAMIS},
    "teklifsiz-siparis": {E_A01, E_A02, E_B01, ATANMAMIS},
    "nakliye-tedarikci": {E_A01, E_A02, E_B01, ATANMAMIS},
    "en-ucuz-toplam": {E_A01, E_A02, KARISIK},
    "sart-farki": {E_A01, E_A02, KARISIK, ATANMAMIS},
    "birlestirme": {E_A02, KARISIK},
    "parcali-alim": {E_A01, E_A02, E_B01},
}
# Etiketi başlıktan gelen raporda (sipariş / teklif grubu / birleştirme grubu) "Karışık" süzgeç altında da meşrudur (KAPI kararı)
P8_KARISIK_MESRU = {"kacan-tasarruf", "en-ucuz-toplam", "sart-farki", "birlestirme"}
P8_MOTOR = ["tedarikci-harcama", "urun-aralik"]
P8_KISITLI_KARISIK = {"en-ucuz-toplam"}                       # sipariş başlığı karışık; teklif grubu ise görünür teklifle tek tesise iner


def _varyant(istemci, rid, f=None):
    """Hazır yanıtın verdiği varyant tanımı, gerçek motor çağrısıyla: etiket satır hücresinde (taban tesis) ya da grup başlığında."""
    tanim = _hazir(istemci, rid).json()["motor_varyant"]
    if f:
        tanim = {**tanim, "suzgec": {"f": [f]}}
    r = istemci.get("/api/raporlar/calistir", params={"tanim": json.dumps(tanim)})
    assert r.status_code == 200, (rid, r.text[:300])
    satirlar = r.json()["satirlar"]
    hucre = {s["hucreler"]["tesis"] for s in satirlar if s["tur"] == "satir" and "tesis" in s["hucreler"]}
    grup = {s["etiket"] for s in satirlar if s["tur"] == "grup" and s["boyut"] == "tesis"}
    return hucre | grup, r


@pytest.mark.parametrize("rid,beklenen", P8_TABLO.items(), ids=list(P8_TABLO))
def test_p8_kapi_acik_tesis_sutunu_ve_etiket(kur, rid, beklenen):
    admin, _ = _p8_kur(kur)
    assert _hucreler(_hazir(admin, rid)) == beklenen, rid


@pytest.mark.parametrize("rid,taban,grup", [("tedarikci-harcama", "tesis", ["tedarikci"]), ("urun-aralik", "urun", ["tesis"])])
def test_p8_motor_varyanti_gercek_cagriyla_calisir(kur, rid, taban, grup):
    admin, _ = _p8_kur(kur)
    tanim = _hazir(admin, rid).json()["motor_varyant"]
    assert tanim["taban"] == taban and tanim["gruplar"] == grup
    etiket, _r = _varyant(admin, rid)
    assert {E_A01, E_A02, E_B01} <= etiket, (rid, etiket)
    assert not [e for e in etiket if e is None], rid


@pytest.mark.parametrize("rid", [*P8_TABLO, *P8_MOTOR])
def test_p8_kapi_kapali_yanitta_tesis_yok(kur, db_path, rid):
    admin, _ = _p8_kur(kur)
    _kapat(db_path)
    r = _hazir(admin, rid)
    out = r.json()
    assert "motor_varyant" not in out and "ikiz" not in out, rid
    assert "tesis" not in {s["anahtar"] for s in out["tablo"]["sutunlar"]}, rid
    assert not [s for s in out["tablo"]["satirlar"] if "tesis" in s or "tesis_kirilimi" in s], rid
    assert "tesis_kirilimi" not in r.text and "A01 / 01" not in r.text, rid


@pytest.mark.parametrize("rid", P8_MOTOR)
def test_p8_kapi_kapali_varyant_tanimi_reddedilir(kur, db_path, rid):
    admin, _ = _p8_kur(kur)
    _kapat(db_path)
    r = admin.get("/api/raporlar/calistir", params={"tanim": json.dumps(H.RAPOR[rid].motor_varyant)})
    assert r.status_code == 400, (rid, r.status_code, r.text[:200])


def test_p8_kapi_kapali_kaynak_uclar_kirilim_uretmez(kur, db_path):
    from app.routers import analiz_ekranlari as AE, quotes as Q, yonetici as Y
    from app.services.analytics import nakliye as N, parcali_alim as PA
    admin, _ = _p8_kur(kur)
    _kapat(db_path)
    # Yalnız bu partinin eklediği satırlar: başka bölümlerin kapalıyken boş `tesis_kirilimi: []` sözleşmesi ayrı
    assert "tesis_kirilimi" not in json.dumps(admin.get("/api/analiz/fiyat").json()["konsolidasyon"])
    assert "tesis_kirilimi" not in json.dumps(admin.get("/api/analytics/uyum").json()["bantlar"]["rows"])
    assert "tesis_kirilimi" not in json.dumps(admin.get("/api/analytics/nakliye").json()["tedarikci"])
    assert "tesis_kirilimi" not in json.dumps(Q.teklif_ozeti_hesapla(None, None, None)["top_overpaid_products"], default=str)
    for fn in (lambda c: AE.gerceklesen_tasarruf(c, None, None), lambda c: PA.parcali_alim(c),
               lambda c: Y.birlestirme_hesapla(c, None, None)["rows"]):
        assert "tesis_kirilimi" not in json.dumps(_servis(fn), default=str)
    assert not [s for s in _servis(lambda c: N.en_ucuz_ayrisan(c, "", []))["satirlar"] if "tesis" in s or "tesis_id" in s]


def test_p8_katalog_kapiya_uyar(kur, db_path):
    admin, _ = _p8_kur(kur)
    acik = _katalog_satirlari(admin)
    assert "tesis-harcama" in acik and acik["firma-harcama"]["ikiz"] == "tesis-harcama"
    assert {r: acik[r]["motor_varyant"]["taban"] for r in P8_MOTOR} == {"tedarikci-harcama": "tesis", "urun-aralik": "urun"}
    assert set(P8_TABLO) <= set(acik)
    _kapat(db_path)
    kapali = _katalog_satirlari(admin)
    assert "tesis-harcama" not in kapali and "ikiz" not in kapali["firma-harcama"]
    assert not [r for r in P8_MOTOR if "motor_varyant" in kapali[r]]
    assert set(P8_TABLO) <= set(kapali)
    k = _hazir(admin, "tesis-harcama").json()
    assert k["kilit"] == H.TESIS_KAPALI and k["tablo"]["satirlar"] == []


@pytest.mark.parametrize("rid", P8_TABLO)
@pytest.mark.parametrize("tesis,etiket,baska", [(TESIS_A01, E_A01, E_A02), (TESIS_A02, E_A02, E_A01)], ids=["A01", "A02"])
def test_p8_tesis_suzgeci_yalniz_o_tesisi_birakir(kur, rid, tesis, etiket, baska):
    admin, _ = _p8_kur(kur)
    gorunen = _hucreler(admin.get(f"/api/raporlar/hazir/{rid}", params={"f": f"tesis:{tesis}"}))
    izinli = {etiket, KARISIK} if rid in P8_KARISIK_MESRU else {etiket}
    assert gorunen and gorunen <= izinli, (rid, gorunen)
    assert baska not in gorunen and E_B01 not in gorunen and ATANMAMIS not in gorunen, (rid, gorunen)


def test_p8_tesis_harcama_suzgeci(kur):
    admin, _ = _p8_kur(kur)
    t = admin.get("/api/raporlar/hazir/tesis-harcama", params={"f": f"tesis:{TESIS_A01}"}).json()["tablo"]
    assert [s["ad"] for s in t["satirlar"]] == [E_A01], t["satirlar"]


@pytest.mark.parametrize("rid", P8_MOTOR)
def test_p8_varyant_ve_hazir_tablo_suzgece_uyar(kur, rid):
    admin, _ = _p8_kur(kur)
    etiket, _r = _varyant(admin, rid, f=f"tesis:{TESIS_A01}")
    assert etiket == {E_A01}, (rid, etiket)
    metin = admin.get(f"/api/raporlar/hazir/{rid}", params={"f": f"tesis:{TESIS_A01}"}).text
    assert "GIZLI-T-A02-TEDARIKCI" not in metin and "GIZLI-T-A02-URUN" not in metin and "GIZLI-T-B01" not in metin, rid


@pytest.mark.parametrize("rid", P8_TABLO)
def test_p8_kisitli_kullanicida_kapsam_disi_yok(kur, rid):
    _, izleyici = _p8_kur(kur)
    r = _hazir(izleyici, rid)
    izinli = {E_A01, KARISIK} if rid in P8_KISITLI_KARISIK else {E_A01}
    gorunen = _hucreler(r)
    assert E_A01 in gorunen and gorunen <= izinli, (rid, gorunen)
    assert not _sizinti(r.text), (rid, _sizinti(r.text))


@pytest.mark.parametrize("rid", [*P8_TABLO, *P8_MOTOR, "tesis-harcama"])
def test_p8_kisitli_baska_tesisi_suzemez(kur, rid):
    _, izleyici = _p8_kur(kur)
    r = izleyici.get(f"/api/raporlar/hazir/{rid}", params={"f": f"tesis:{TESIS_A02}"})
    assert not _sizinti(r.text), (rid, r.status_code, _sizinti(r.text))


@pytest.mark.parametrize("rid", P8_MOTOR)
def test_p8_kisitli_motor_varyanti(kur, rid):
    _, izleyici = _p8_kur(kur)
    assert not _sizinti(_hazir(izleyici, rid).text), rid
    etiket, r = _varyant(izleyici, rid)
    assert etiket == {E_A01}, (rid, etiket)
    assert not _sizinti(r.text), (rid, _sizinti(r.text))


def test_p8_kisitli_tesis_harcama_ve_ikiz(kur):
    _, izleyici = _p8_kur(kur)
    r = _hazir(izleyici, "tesis-harcama")
    assert [s["ad"] for s in r.json()["tablo"]["satirlar"]] == [E_A01]
    assert not _sizinti(r.text)
    assert not _sizinti(_hazir(izleyici, "firma-harcama").text)


# ── Tutarlılık: tesis kovaları firma toplamına eşit, hiçbir tutar iki kez sayılmaz ──────────────────────────────────────
G = 777777.77


def _tesis_harcama(istemci, **q):
    t = istemci.get("/api/raporlar/hazir/tesis-harcama", params=q).json()["tablo"]
    return {s["ad"]: s["harcama"] for s in t["satirlar"]}, t


def _firma_toplam(istemci, **q):
    return sum(s["harcama"] for s in istemci.get("/api/raporlar/hazir/firma-harcama", params=q).json()["tablo"]["satirlar"])


def test_p8_tesis_harcama_toplami_firma_harcamaya_esit(kur):
    """Tohum: PO_KARISIK (A-01 500 + A-02 G) ve PO_A01_ATN (A-01 20 + atanmamış G) kalem düzeyinde bölünür."""
    admin, _ = kur("s1")
    kovalar, t = _tesis_harcama(admin)
    assert kovalar == pytest.approx({E_A01: 1520.0, E_A02: 3 * G, E_B01: 2 * G, ATANMAMIS: 2 * G})
    assert sum(kovalar.values()) == pytest.approx(_firma_toplam(admin)) == pytest.approx(1520.0 + 7 * G)
    assert t["toplam"]["harcama"] == pytest.approx(sum(kovalar.values()))
    sayi = {s["anahtar"]: s["deger"] for s in _hazir(admin, "tesis-harcama").json()["sayilar"]}
    assert sayi["tesis"] == 3 and sayi["atanmamis"] == pytest.approx(2 * G) and sayi["harcama"] == pytest.approx(1520.0 + 7 * G)


def test_p8_tesis_harcama_kisitli_kullanici_ve_suzgec_ayni_toplam(kur):
    admin, izleyici = kur("s1")
    kovalar, _t = _tesis_harcama(izleyici)
    assert kovalar == pytest.approx({E_A01: 1520.0})
    assert _firma_toplam(izleyici) == pytest.approx(1520.0)
    kovalar, _t = _tesis_harcama(admin, f=f"tesis:{TESIS_A02}")
    assert kovalar == pytest.approx({E_A02: 3 * G})
    assert _firma_toplam(admin, f=f"tesis:{TESIS_A02}") == pytest.approx(3 * G)


def test_p8_tesis_harcama_kuru_olmayan_kalem_iki_tarafa_da_girmez(kur):
    def kursuz(db_path):
        c = sqlite3.connect(db_path)
        c.execute("UPDATE purchase_orders SET currency = 'USD', exchange_rate = NULL WHERE id = 3")
        c.commit()
        c.close()
    admin, _ = kur("s1", on=kursuz)
    kovalar, _t = _tesis_harcama(admin)
    assert kovalar[E_A02] == pytest.approx(2 * G)
    assert sum(kovalar.values()) == pytest.approx(_firma_toplam(admin))


def test_p8_tesis_harcama_tutari_yoksa_satir_ve_atanmamis_uydurulmaz(kur):
    def atanmamissiz(db_path):
        c = sqlite3.connect(db_path)
        c.execute("DELETE FROM order_items WHERE tesis_id IS NULL")
        c.commit()
        c.close()
    admin, _ = kur("s1", on=atanmamissiz)
    kovalar, _t = _tesis_harcama(admin)
    assert ATANMAMIS not in kovalar
    sayi = {s["anahtar"]: s["deger"] for s in _hazir(admin, "tesis-harcama").json()["sayilar"]}
    assert sayi["atanmamis"] is None                          # atanmamış kalem yok: veri yok, 0 değil


def test_p8_uyum_bandi_tesis_harcamaya_esit(kur):
    """Süzgeç altında bant harcaması = tesis-harcama: iki rapor aynı kalemleri sayar."""
    admin, _ = _p8_kur(kur)
    for f in (f"tesis:{TESIS_A01}", f"tesis:{TESIS_A02}"):
        toplam = admin.get("/api/raporlar/hazir/teklifsiz-siparis", params={"f": f}).json()["tablo"]["toplam"]["harcama"]
        kovalar, _t = _tesis_harcama(admin, f=f)
        assert toplam == pytest.approx(sum(kovalar.values())), f


def _esit(satir, alan, kirilim_alani=None):
    k = kirilim_alani or alan
    assert sum(x.get(k) or 0 for x in satir["tesis_kirilimi"]) == pytest.approx(satir.get(alan) or 0, abs=0.05), (alan, satir)


def test_p8_kirilim_toplami_satira_esit(kur):
    from app.routers import analiz_ekranlari as AE, yonetici as Y
    from app.services.analytics import nakliye as N, parcali_alim as PA
    admin, _ = _p8_kur(kur)

    kons = admin.get("/api/analiz/fiyat").json()["konsolidasyon"]["satirlar"]
    assert kons
    for s in kons:
        _esit(s, "etki_try")

    bantlar = [b for b in admin.get("/api/analytics/uyum").json()["bantlar"]["rows"] if b["siparis"]]
    assert bantlar
    for b in bantlar:
        _esit(b, "harcama_try")
        _esit(b, "teklifsiz_try")

    a = _servis(lambda c: N.nakliye_analizi(c, "", []))
    assert a["tedarikci"]
    for s in a["tedarikci"]:
        _esit(s, "mal_try")
        _esit(s, "nakliye_try")

    pa = _servis(lambda c: PA.parcali_alim(c))["satirlar"]
    assert pa
    for s in pa:
        _esit(s, "harcama_try")
        _esit(s, "kur_yok")

    bl = _servis(lambda c: Y.birlestirme_hesapla(c, None, None))["rows"]
    assert bl
    for s in bl:
        _esit(s, "toplam_try", "harcama_try")

    tasarruf = _servis(lambda c: AE.gerceklesen_tasarruf(c, None, None))["try"]
    _esit(tasarruf, "tutar")
    _esit(tasarruf, "kalem")


def test_p8_karisik_teklif_grubu_kendi_kovasinda_iki_kez_sayilmaz(kur):
    from app.routers import quotes as Q
    _p8_kur(kur)
    urunler = {p["product_code"]: p for p in Q.teklif_ozeti_hesapla(None, None, None)["top_overpaid_products"]["TL"]}
    ua = urunler["UA-1"]
    assert ua["overpaid"] == pytest.approx(205.0) and ua["groups"] == 2     # A-01 grubu 20 × 10 + karışık grup 5 × 1
    assert {k["tesis"]: k["overpaid"] for k in ua["tesis_kirilimi"]} == pytest.approx({E_A01: 200.0, KARISIK: 5.0})
    for p in urunler.values():
        _esit(p, "overpaid")
        _esit(p, "groups")


def test_p8_en_ucuz_toplam_siparis_tesisini_tasir(kur):
    admin, _ = _p8_kur(kur)
    satirlar = _hazir(admin, "en-ucuz-toplam").json()["tablo"]["satirlar"]
    assert {s["siparis"]: s["tesis"] for s in satirlar} == {"UYD-AYR-A01": E_A01, "UYD-AYR-A02": E_A02, "UYD-AYR-KAR": KARISIK}


def test_p8_kisitli_kullanici_karisik_sipariste_gizli_kalem_tutarini_gormez(kur):
    admin, izleyici = _p8_kur(kur)
    yonetici = admin.get("/api/analytics/nakliye", params={"ayrisan": True}).json()["ayrisan"]["satirlar"]
    assert [x["nakliye_bedeli"] for x in yonetici if x["order_no"] == "UYD-AYR-KAR"] == [NAKLIYE_GIZLI]
    gorunen = izleyici.get("/api/analytics/nakliye", params={"ayrisan": True}).json()["ayrisan"]["satirlar"]
    assert "UYD-AYR-A01" in {x["order_no"] for x in gorunen}
    assert not [x for x in gorunen if x["nakliye_bedeli"] == NAKLIYE_GIZLI], gorunen


def test_p8_tasarruf_kalem_tesisini_tasir(kur):
    """Tasarruf kalem üstünde doğar: sipariş başlığı karışık olsa da kırılım kalemin tesisinde (KAPI kararı)."""
    from app.routers import analiz_ekranlari as AE
    _p8_kur(kur)
    kovalar = {k["tesis"]: k["kalem"] for k in _servis(lambda c: AE.gerceklesen_tasarruf(c, None, None))["try"]["tesis_kirilimi"]}
    assert KARISIK not in kovalar and kovalar.get(E_A01, 0) >= 3 and kovalar.get(E_A02, 0) >= 1, kovalar


def test_p8_birlestirme_tek_tesisli_grup_etiketi_karisik_grup_karisik(kur):
    admin, _ = _p8_kur(kur)
    satirlar = _hazir(admin, "birlestirme").json()["tablo"]["satirlar"]
    hucre = {s["tedarikci"]: s["tesis"] for s in satirlar}
    assert hucre == {"Uyd Ted Yedek": E_A02, "Ortak Tedarikci": KARISIK, "Tedarikci A": KARISIK}
