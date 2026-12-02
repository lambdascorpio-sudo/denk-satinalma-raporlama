"""T13F — Tur 13 taze göz bulgularının düzeltmesi (DENETIM-T13: 1a, 3b, 4, 6b, 8, ş1, ş2). Tüm veri UYDURMA.

Denetim problarından (`%TEMP%\\t13den\\test_prob*.py`) taşındı; her test düzeltme ÖNCESİ kodda KIRMIZI verdi
(kanıt: iç kayıt)."""
import json
import os
import sqlite3

import pytest

from app import database
from app.services import birlestir as B
from app.services import kimlik
from app.services.kimlik import ad_anahtari, numara_anahtari
from test_t13c_sema import _q, _tur12_db, _yukle

OH = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Tutar"]
OM = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "amount_excl_tax": 4}
SIP = "SELECT po.order_no, s.name, oi.amount_excl_tax FROM purchase_orders po LEFT JOIN suppliers s " \
      "ON s.id = po.supplier_id JOIN order_items oi ON oi.order_id = po.id ORDER BY po.id, oi.id"


def _cakisma_ornekleri(j):
    return [e["value"] for e in j["quality"]["numara_cakismasi"]["examples"]]


# ─── 1a: yalnız anahtarla eşleşmede tedarikçi OLUMLU doğrulanmalı (fail-closed) ───────────────────────────────

def test_1a_tedarikci_bos_satir_anahtarla_eslesen_siparisi_ezmez(admin_client, db_path):
    _yukle(admin_client, OH, [["0000000020", "Z01", "Uyd Ted A", "Uyd Vida", 100]], OM, "orders")
    j = _yukle(admin_client, OH, [["20", "Z01", None, "Uyd Pul", 999]], OM, "orders")
    assert (j["updated"], j["inserted"], j["numara_cakismasi"]) == (0, 0, 1)
    assert _cakisma_ornekleri(j) == ["20 = 0000000020 (tedarikçi doğrulanamadı)"]
    assert _q(db_path, SIP) == [("0000000020", "Uyd Ted A", 100.0)]


def test_1a_tedarikci_sutunu_eslenmemisse_dogrulanamaz(admin_client, db_path):
    _yukle(admin_client, OH, [["0000000020", "Z01", "Uyd Ted A", "Uyd Vida", 100]], OM, "orders")
    m = {"order_no": 0, "company_code": 1, "product_name": 3, "amount_excl_tax": 4}
    j = _yukle(admin_client, OH, [["20", "Z01", "Uyd Ted B", "Uyd Pul", 999]], m, "orders")
    assert (j["updated"], j["numara_cakismasi"]) == (0, 1)
    assert _q(db_path, SIP) == [("0000000020", "Uyd Ted A", 100.0)]


def test_1a_mevcut_siparisin_tedarikcisi_null_ise_dogrulanamaz(admin_client, db_path):
    m = {"order_no": 0, "company_code": 1, "product_name": 3, "amount_excl_tax": 4}
    _yukle(admin_client, OH, [["0000000020", "Z01", None, "Uyd Vida", 100]], m, "orders")
    j = _yukle(admin_client, OH, [["20", "Z01", "Uyd Ted B", "Uyd Pul", 999]], OM, "orders")
    assert (j["updated"], j["numara_cakismasi"]) == (0, 1)
    assert _cakisma_ornekleri(j) == ["20 = 0000000020 (tedarikçi doğrulanamadı)"]
    assert _q(db_path, SIP) == [("0000000020", None, 100.0)]


def test_1a_ayni_tedarikci_dogrulaninca_yazilir(admin_client, db_path):
    """Olumlu doğrulama: iki tarafta dolu ve ad anahtarı eşit → satır yazılır (koruma aşırı engellemez)."""
    _yukle(admin_client, OH, [["0000000020", "Z01", "Uyd Ted A", "Uyd Vida", 100]], OM, "orders")
    j = _yukle(admin_client, OH, [["20", "Z01", "UYD TED A.", "Uyd Pul", 999]], OM, "orders")
    assert (j["updated"], j["numara_cakismasi"]) == (1, 0)
    assert _q(db_path, SIP) == [("0000000020", "Uyd Ted A", 999.0)]


def test_1a_birebir_eslesmede_bos_tedarikci_dolu_tedarikciyi_null_yapmaz(admin_client, db_path):
    """Birebir eşleşmede davranış aynen (satır yazılır) — ama boş/eşlenmemiş tedarikçi başlığın DOLU tedarikçisini
    NULL'a çeviremez (genel kural)."""
    _yukle(admin_client, OH, [["S-1", "Z01", "Uyd Ted A", "Uyd Vida", 100]], OM, "orders")
    j = _yukle(admin_client, OH, [["S-1", "Z01", None, "Uyd Pul", 999]], OM, "orders")
    assert (j["updated"], j["numara_cakismasi"]) == (1, 0)
    assert _q(db_path, SIP) == [("S-1", "Uyd Ted A", 999.0)]
    m = {"order_no": 0, "company_code": 1, "product_name": 3, "amount_excl_tax": 4}
    j = _yukle(admin_client, OH, [["S-1", "Z01", "Uyd Ted B", "Uyd Somun", 5]], m, "orders")
    assert j["updated"] == 1
    assert _q(db_path, SIP) == [("S-1", "Uyd Ted A", 5.0)]


# ─── 4: teklif grubu eski kimlikle kurulmuşsa yenilenir, ikilenmez ─────────────────────────────────────────────

QH = ["Dahili Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Fiyat", "Malzeme Kodu", "Tedarikçi VKN"]
QM = {"internal_req_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "price": 4,
      "product_code": 5, "supplier_vkn": 6}
QM_ESKI = {"internal_req_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "price": 4}
TEKLIF = "SELECT q.internal_req_no, s.name, p.name, p.code, q.price FROM quotes q JOIN suppliers s " \
         "ON s.id = q.supplier_id JOIN products p ON p.id = q.product_id ORDER BY q.id"


def test_4_kodlu_teklif_eski_kodsuz_urun_grubunu_yeniler(admin_client, db_path):
    _yukle(admin_client, ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Kodu", "Malzeme Adı"],
           [["S-1", "Z01", "Uyd Ted", "V-01", "Uyd Vida"]],
           {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_code": 3, "product_name": 4}, "orders")
    _yukle(admin_client, QH, [["D-1", "Z01", "Uyd Ted", "Uyd Vida", 10, None, None]], QM_ESKI, "quotes")
    assert _q(db_path, TEKLIF) == [("D-1", "Uyd Ted", "Uyd Vida", None, 10.0)]      # eski yükleme kodsuz ürün açtı
    j = _yukle(admin_client, QH, [["D-1", "Z01", "Uyd Ted", "Uyd Vida", 12, "V-01", None]], QM, "quotes")
    assert (j["teklif_yeniden_baglanan"], j["quote_groups_replaced"], j["quotes_deleted"]) == (1, 1, 1)
    assert _q(db_path, TEKLIF) == [("D-1", "Uyd Ted", "Uyd Vida", "V-01", 12.0)]    # bayat fiyat kalmadı


def test_4_vkn_ile_baglanan_teklif_eski_vknsiz_tedarikci_grubunu_yeniler(admin_client, db_path):
    _yukle(admin_client, ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "VKN", "Malzeme Adı"],
           [["S-1", "Z01", "Uyd Tedarik Ltd Sti", "1112223305", "Uyd Vida"]],
           {"order_no": 0, "company_code": 1, "supplier_name": 2, "supplier_vkn": 3, "product_name": 4}, "orders")
    _yukle(admin_client, QH, [["D-1", "Z01", "Uyd Tedarik Ltd", "Uyd Vida", 10, None, None]], QM_ESKI, "quotes")
    j = _yukle(admin_client, QH, [["D-1", "Z01", "Uyd Tedarik Ltd", "Uyd Vida", 12, None, "1112223305"]], QM, "quotes")
    assert (j["teklif_yeniden_baglanan"], j["quote_groups_replaced"]) == (1, 1)
    assert _q(db_path, TEKLIF) == [("D-1", "Uyd Tedarik Ltd Sti", "Uyd Vida", None, 12.0)]


def test_4_baska_kodlu_ayni_adli_urunun_grubuna_dokunmaz(admin_client, db_path):
    _yukle(admin_client, ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Kodu", "Malzeme Adı"],
           [["S-1", "Z01", "Uyd Ted", "V-01", "Uyd Vida"]],
           {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_code": 3, "product_name": 4}, "orders")
    _yukle(admin_client, QH, [["D-1", "Z01", "Uyd Ted", "Uyd Vida", 10, "V-02", None]], QM, "quotes")
    j = _yukle(admin_client, QH, [["D-1", "Z01", "Uyd Ted", "Uyd Vida", 12, "V-01", None]], QM, "quotes")
    assert (j["teklif_yeniden_baglanan"], j["quote_groups_replaced"]) == (0, 0)
    assert _q(db_path, TEKLIF) == [("D-1", "Uyd Ted", "Uyd Vida", "V-02", 10.0),
                                   ("D-1", "Uyd Ted", "Uyd Vida", "V-01", 12.0)]


# ─── 6b: birleştirme aracı Tur 13 şemasında durmaz ────────────────────────────────────────────────────────────

def test_6b_birlestir_tur13_sutunlari_dolu_iken_durmaz(db_path):
    database.init_db()
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1,'01','Uyd Firma'),(2,'1','Uyd Firma')")
    c.execute("INSERT INTO suppliers(id, name) VALUES(1,'Uyd Ted'),(2,'UYD TED.')")
    c.execute("INSERT INTO products(id, code, name) VALUES(1,'K1','Uyd Vida')")
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id) VALUES(1,'S-1',2,2)")
    c.execute("INSERT INTO order_items(order_id, product_id, quantity, promised_date, invoice_amount, invoice_no, "
              "line_status, closed_date) VALUES(1,1,2,'2026-03-01',10.5,'F-1','kapandi','2026-03-05')")
    c.execute("INSERT INTO requisitions(id, req_no, company_id) VALUES(1,'T1',2)")
    c.execute("INSERT INTO requisition_items(requisition_id, line_no, product_code, product_name, product_id, quantity)"
              " VALUES(1,1,'K1','Uyd Vida',1,5)")
    c.execute("INSERT INTO quotes(internal_req_no, company_id, supplier_id, product_id, price, product_code, "
              "supplier_vkn) VALUES('D1',2,2,1,3,'K1','1112223305')")
    c.commit()
    c.close()
    tara = B.referans_tara(sqlite3.connect(db_path))
    assert tara["tanınmayan"] == []
    p = B.calistir(db_path, uygula=True)
    assert p["sayilar"]
    (cid,), = _q(db_path, "SELECT id FROM companies")
    (sid,), = _q(db_path, "SELECT id FROM suppliers")
    assert _q(db_path, "SELECT company_id, supplier_id, product_code, supplier_vkn FROM quotes") == \
        [(cid, sid, "K1", "1112223305")]
    assert _q(db_path, "SELECT invoice_no, line_status FROM order_items") == [("F-1", "kapandi")]
    assert _q(db_path, "PRAGMA foreign_key_check") == []


# ─── 3b: göç kalite kaydı ikinci init_db'de ezilmez ──────────────────────────────────────────────────────────

def _goc_kaydi(db_path):
    return json.loads(_q(db_path, "SELECT value FROM settings WHERE key='goc_t13_kalite'")[0][0])


def test_3b_goc_kalite_kaydi_ikinci_kosuda_korunur_yeni_tasimada_eklenir(db_path):
    _tur12_db(db_path).close()
    database.init_db()
    ilk = _goc_kaydi(db_path)
    assert ilk["tasinan"] and ilk["talep_kalemi"] == 3
    database.init_db()
    assert _goc_kaydi(db_path) == ilk                        # yeni taşıma yok → ilk kayıt aynen
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO order_items(order_id, product_id, quantity, extra) "
              "VALUES(1, 1, 1, '{\"termin_tarihi\": \"2026-04-01\"}')")
    c.commit()
    c.close()
    database.init_db()
    son = _goc_kaydi(db_path)
    assert son["tasinan"]["order_items.termin_tarihi"] == ilk["tasinan"]["order_items.termin_tarihi"] + 1
    assert son["talep_kalemi"] == 3


# ─── 8: ad anahtarı Türkçe harfi ASCII'ye katlamaz ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("a,b", [("ÇAM LTD", "CAM LTD"), ("ŞEN", "SEN"), ("KÜL AŞ", "KUL AS"),
                                 ("ÖZ İNŞAAT", "OZ INSAAT"), ("İzmir Uyd", "Izmir Uyd"), ("Çağ Öz Ün", "CAG OZ UN")])
def test_8_turkce_harf_farki_farkli_ad(a, b):
    assert ad_anahtari(a) != ad_anahtari(b)
    assert kimlik.ad_anahtari_gevsek(a) == kimlik.ad_anahtari_gevsek(b)        # yalnız öneri için gevşek anahtar eşit


@pytest.mark.parametrize("a,b", [("Uyd Alfa Ltd. Şti.", "UYD ALFA LTD STI"), ("Uyd Beta A.Ş.", "UYD BETA AS"),
                                 ("Uyd Gama San. ve Tic. Ltd. Şti.", "UYD GAMA SANAYI TICARET LTD STI"),
                                 ("ışık", "IŞIK"), ("izmir uyd", "İZMİR UYD"), ("Uyd Delta Anonim Şirketi", "UYD DELTA AŞ")])
def test_8_ek_yazimi_ve_turkce_buyuk_harf_ayni_ad(a, b):
    assert ad_anahtari(a) == ad_anahtari(b)


def test_8_ice_aktarma_ve_birlestir_gevsek_anahtari_kullanmaz(admin_client, db_path):
    _yukle(admin_client, OH, [["S-1", "Z01", "Uyd Çam Ltd", "Uyd Vida", 1]], OM, "orders")
    _yukle(admin_client, OH, [["S-2", "Z01", "UYD CAM LTD", "Uyd Vida", 1]], OM, "orders")
    assert _q(db_path, "SELECT name FROM suppliers ORDER BY id") == [("Uyd Çam Ltd",), ("UYD CAM LTD",)]
    B.calistir(db_path, uygula=True)                             # ASCII farkı = farklı ad → küme yok
    assert _q(db_path, "SELECT COUNT(*) FROM suppliers") == [(2,)]
    kok = os.path.join(os.path.dirname(__file__), "..", "app", "services")
    for ad in ("importer.py", "birlestir.py"):
        with open(os.path.join(kok, ad), encoding="utf-8") as f:
            assert "ad_anahtari_gevsek" not in f.read(), ad


# ─── ş1: ".0" temizliği yalnız GERÇEK Excel sayı artığında (float) ────────────────────────────────────────────

def test_s1_metin_nokta_sifir_oldugu_gibi_kalir():
    assert numara_anahtari("10.000") != numara_anahtari("10")
    assert numara_anahtari("1.00") != numara_anahtari("1")
    assert numara_anahtari("123.0") == "123.0"
    assert numara_anahtari(123.0) == numara_anahtari("123") == numara_anahtari("00123") == "123"


def test_s1_excel_sayi_hucresi_metin_numarayla_eslesir(admin_client, db_path):
    _yukle(admin_client, OH, [[4500123.0, "Z01", "Uyd Ted A", "Uyd Vida", 1]], OM, "orders")
    j = _yukle(admin_client, OH, [["4500123", "Z01", "Uyd Ted A", "Uyd Pul", 2]], OM, "orders")
    assert (j["inserted"], j["updated"]) == (0, 1)
    assert _q(db_path, "SELECT order_no FROM purchase_orders") == [("4500123",)]
    j = _yukle(admin_client, OH, [["4500123.0", "Z01", "Uyd Ted A", "Uyd Somun", 3]], OM, "orders")
    assert j["inserted"] == 1                                    # METİN "4500123.0" başka numara (KAPI ş1)


# ─── ş2: her numara türünde anahtarla eşleşme görünür ─────────────────────────────────────────────────────────

TH = ["Talep No", "Firma Kodu", "Malzeme Kodu", "Malzeme Adı", "Miktar", "Birim"]
TM = {"req_no": 0, "company_code": 1, "product_code": 2, "product_name": 3, "quantity": 4, "unit": 5}


def test_s2_talep_no_ve_firma_kodu_yazim_farki_gorunur(admin_client, db_path):
    _yukle(admin_client, TH, [["12", "01", "UK-1", "Uyd Vida", 1, "AD"]], TM, "requisitions")
    j = _yukle(admin_client, TH, [["0012", "1", "UK-9", "Uyd Somun", 9, "AD"]], TM, "requisitions")
    assert j["yazim_farkiyla_eslesen"] == {"company_code": 1, "req_no": 1}
    ornek = {e["field"]: e["value"] for e in j["quality"]["yazim_farkiyla_eslesen"]["examples"]}
    assert ornek == {"company_code": "1 = 01", "req_no": "0012 = 12"}
    assert j["updated"] == 1                                     # engel değil: satır yazıldı


def test_s2_teklif_ve_cari_no_yazim_farki_gorunur(admin_client, db_path):
    _yukle(admin_client, QH, [["0077", "Z01", "Uyd Ted", "Uyd Vida", 10, None, None]], QM_ESKI, "quotes")
    j = _yukle(admin_client, QH, [["77", "Z01", "Uyd Ted", "Uyd Vida", 11, None, None]], QM_ESKI, "quotes")
    assert j["yazim_farkiyla_eslesen"] == {"internal_req_no": 1}
    lh, lm = ["Cari Kod", "Firma Kodu", "Tedarikçi Adı"], {"cari_code": 0, "company_code": 1, "supplier_name": 2}
    _yukle(admin_client, lh, [["C-001", "Z01", "Uyd Ted"]], lm, "ledger")
    j = _yukle(admin_client, lh, [["c-001", "Z01", "Uyd Ted"]], lm, "ledger")
    assert j["yazim_farkiyla_eslesen"] == {"cari_code": 1}


def test_s2_birebir_eslesme_sayilmaz(admin_client, db_path):
    _yukle(admin_client, TH, [["12", "Z01", "UK-1", "Uyd Vida", 1, "AD"]], TM, "requisitions")
    j = _yukle(admin_client, TH, [["12", "Z01", "UK-1", "Uyd Vida", 2, "AD"]], TM, "requisitions")
    assert j["yazim_farkiyla_eslesen"] == {}


def test_ondalik_hucre_str_tam_sayiya_iner():
    """Yeniden doğrulama bulgusu: ondalık hücre dalı testsizdi (openpyxl 4500123.0'ı int okuyor).
    Doğrudan float değerle: 20.0 → "20" (sipariş ikilenmesin); 20.5 ve metin "20.0"/"10.000" dokunulmaz."""
    from app.services.importer import _str
    assert _str([20.0], 0) == "20"
    assert _str([4500123.0], 0) == "4500123"
    assert _str([20.5], 0) == "20.5"
    assert _str(["20.0"], 0) == "20.0"
    assert _str(["10.000"], 0) == "10.000"
    assert _str([None], 0) is None
