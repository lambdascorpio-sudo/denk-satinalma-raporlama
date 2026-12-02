"""T13A — yazım farkına dayanıklı kimlik eşleşmesi (yüzey: içe aktarma motoru). Tüm veri UYDURMA.

Kural tek kaynak `app/services/kimlik.py`: numara/kod `numara_anahtari`, ad `ad_anahtari`. İçe aktarma (firma, tedarikçi,
ürün, sipariş/talep/teklif/cari numarası) ve analiz (tasarruf teklif bağı, rapor motoru talep no eşleşmesi) aynı
anahtarı kullanır. Saklanan değer HAM kalır; numara araması FİRMA içinde; bulanık eşleşme yok.
"""
import io
import json
import sqlite3

import openpyxl
import pytest

from app.services.kimlik import ad_anahtari, numara_anahtari


# ─── Birim: ad_anahtari ─────────────────────────────────────────────────────────

def test_ad_buyuk_kucuk_nokta_bosluk_ayni():
    assert ad_anahtari("Uyd Ted A") == ad_anahtari("UYD TED A") == ad_anahtari("uyd ted a.") \
        == ad_anahtari("  Uyd   Ted\tA ")


@pytest.mark.parametrize("yazim", ["Uyd Alfa Ltd Şti", "UYD ALFA LTD. ŞTİ.", "uyd alfa ltd.şti", "Uyd Alfa LTD.ŞTİ.",
                                   "UYD ALFA LİMİTED ŞİRKETİ", "Uyd Alfa Ltd Sti", "UYD ALFA LTDŞTİ"])
def test_ad_ltd_sti_yazimlari_tek(yazim):
    assert ad_anahtari(yazim) == ad_anahtari("UYD ALFA LTD. ŞTİ.") == "UYD ALFA LTD STI"


@pytest.mark.parametrize("yazim", ["Uyd Beta A.Ş.", "UYD BETA AŞ", "uyd beta a.s.", "Uyd Beta A. Ş.",
                                   "UYD BETA ANONİM ŞİRKETİ"])
def test_ad_as_yazimlari_tek(yazim):
    assert ad_anahtari(yazim) == "UYD BETA AS"


def test_ad_ek_silinmez_ltd_as_farkli():
    assert ad_anahtari("Uyd Gama Ltd") != ad_anahtari("Uyd Gama A.Ş.")
    assert ad_anahtari("Uyd Gama") != ad_anahtari("Uyd Gama Ltd")          # ek silinmez
    assert ad_anahtari("Uyd Gama San. ve Tic. Ltd. Şti.") == ad_anahtari("UYD GAMA SANAYİ TİCARET LTD ŞTİ")


def test_ad_turkce_buyuk_harf_ascii_katlama_yok():
    # T13F #8 (KAPI): Türkçe-doğru büyük harf (ı→I, i→İ) VAR; Türkçe harfin ASCII'ye katlanması YOK
    assert ad_anahtari("ışık") == ad_anahtari("IŞIK") == ad_anahtari("Işık") == "IŞIK"
    assert ad_anahtari("İzmir Uyd") == ad_anahtari("izmir uyd") != ad_anahtari("IZMIR UYD")
    assert ad_anahtari("Çağ Öz Ün") != ad_anahtari("CAG OZ UN")


def test_ad_bulanik_eslesme_yok():
    assert ad_anahtari("Uyd Delta") != ad_anahtari("Uyd Delte")           # benzer ama farklı: insan kararı


@pytest.mark.parametrize("bos", [None, "", "   ", "\t", "..."])
def test_ad_bos(bos):
    assert ad_anahtari(bos) is None


# ─── Birim: numara_anahtari ─────────────────────────────────────────────────────

@pytest.mark.parametrize("yazim", ["00123", "123", 123, 123.0, " 1 23 ", "１２３"])   # T13F ş1: metin "123.0" yok
def test_numara_bastaki_sifir_ve_excel_artigi(yazim):
    assert numara_anahtari(yazim) == "123"


def test_numara_harfli_kodda_sifir_korunur():
    assert numara_anahtari("A00123") != numara_anahtari("A123")
    assert numara_anahtari("000") == numara_anahtari("0") == "0"
    assert numara_anahtari("12.5") == "12.5"                                # ondalık artık değil: dokunulmaz


def test_numara_turkce_buyuk_harf():
    assert numara_anahtari("uk-i1") == numara_anahtari("UK-İ1")            # i → İ
    assert numara_anahtari("uk-ı1") == numara_anahtari("UK-I1")            # ı → I
    assert numara_anahtari("ab 12") == numara_anahtari("AB12") == "AB12"


@pytest.mark.parametrize("bos", [None, "", "   ", "\xa0"])
def test_numara_bos(bos):
    assert numara_anahtari(bos) is None


# ─── İçe aktarma uçtan uca ──────────────────────────────────────────────────────

def _xlsx(headers, rows) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _yukle(c, headers, rows, mapping, data_type, *, mode="merge"):
    r = c.post("/api/import/apply", files={"file": ("uyd.xlsx", _xlsx(headers, rows), "application/octet-stream")},
               data={"mapping_json": json.dumps(mapping), "data_type": data_type, "mode": mode, "replace_onay": str(mode == "replace").lower(), "dry_run": "false"})
    assert r.status_code == 200, r.text[:500]
    j = r.json()
    assert j["errors"] == [], j["errors"]
    return j


def _q(db_path, sql, prm=()):
    c = sqlite3.connect(db_path)
    try:
        return c.execute(sql, prm).fetchall()
    finally:
        c.close()


TH = ["Talep No", "Firma", "Tedarikci", "Malzeme", "Fiyat", "Para"]
TM = {"internal_req_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "price": 4, "currency": 5}


def test_teklif_iki_yazim_tek_tedarikci_tek_grup(admin_client, db_path):
    satir = [["00123", "Z01", "Uyd Ted Alfa Ltd. Şti.", "Uyd Vida M8", 10.0, "USD"],
             [123.0, "z01", "UYD TED ALFA LTD STI", "UYD VİDA M8", 12.0, "USD"],   # T13F #8: Türkçe-doğru büyük
             ["123", "Z01 ", "uyd ted alfa ltd.şti", "Uyd  Vida  M8.", 15.0, "USD"]]
    j = _yukle(admin_client, TH, satir, TM, "quotes")
    assert _q(db_path, "SELECT COUNT(*) FROM suppliers")[0][0] == 1
    assert _q(db_path, "SELECT COUNT(*) FROM products")[0][0] == 1
    assert _q(db_path, "SELECT COUNT(*) FROM companies WHERE code NOT IN ('')")[0][0] >= 1
    gruplar = _q(db_path, "SELECT DISTINCT internal_req_no, company_id, supplier_id, product_id FROM quotes")
    assert len(gruplar) == 1                                                # tek teklif grubu, tek talep yazımı
    assert gruplar[0][0] == "00123"                                         # saklanan değer HAM (ilk yazım)
    assert sorted(r[0] for r in _q(db_path, "SELECT price FROM quotes")) == [10.0, 12.0, 15.0]
    assert _q(db_path, "SELECT name FROM suppliers")[0][0] == "Uyd Ted Alfa Ltd. Şti."   # ad ham
    assert j["yazim_farki_cift"] == 0
    # aynı döküm farklı yazımla yeniden: grup DEĞİŞTİRİLİR, ikilenmez
    j2 = _yukle(admin_client, TH, [["0123", "Z01", "UYD TED ALFA LİMİTED ŞİRKETİ", "uyd vida m8", 11.0, "USD"]],
                TM, "quotes")
    assert j2["quote_groups_replaced"] == 1
    assert sorted(r[0] for r in _q(db_path, "SELECT price FROM quotes")) == [11.0]
    assert _q(db_path, "SELECT COUNT(*) FROM suppliers")[0][0] == 1


def test_teklif_ltd_ve_as_ayri_tedarikci(admin_client, db_path):
    _yukle(admin_client, TH, [["UQ-1", "Z01", "Uyd Ted Beta Ltd", "Uyd Pul", 1.0, "TRY"],
                              ["UQ-1", "Z01", "Uyd Ted Beta A.Ş.", "Uyd Pul", 2.0, "TRY"]], TM, "quotes")
    assert _q(db_path, "SELECT COUNT(*) FROM suppliers")[0][0] == 2


SH = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Kodu", "Malzeme Adı", "Onay Tarihi", "Tutar", "Miktar"]
SM = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_code": 3, "product_name": 4,
      "approval_date": 5, "amount_excl_tax": 6, "quantity": 7}


def test_siparis_no_firma_icinde_anahtarla_baska_firmada_ayri(admin_client, db_path):
    _yukle(admin_client, SH, [[4500123.0, "Z01", "Uyd Ted A", "UK-i1", "Uyd Urun", "05.01.2026", 100, 1],
                              ["uyd-s 7", "Z01", "Uyd Ted A", "UK-i1", "Uyd Urun", "05.01.2026", 50, 1]],
           SM, "orders")
    _yukle(admin_client, SH, [["04500123", "Z01", "UYD TED A.", "uk-İ1 ", "UYD URUN", "06.01.2026", 200, 2],   # T13F ş1
                              ["UYD-S7", "Z01", "UYD TED A.", "uk-İ1 ", "UYD URUN", "06.01.2026", 60, 5],
                              ["4500123", "Z02", "Uyd Ted A", "UK-İ1", "Uyd Urun", "07.01.2026", 300, 3]],
           SM, "orders")
    rows = _q(db_path, "SELECT po.order_no, c.code FROM purchase_orders po JOIN companies c ON c.id = po.company_id "
                       "ORDER BY po.id")
    assert rows == [("4500123", "Z01"), ("uyd-s 7", "Z01"), ("4500123", "Z02")]   # Z01: ham ilk yazım kalır
    assert _q(db_path, "SELECT COUNT(*) FROM suppliers")[0][0] == 1
    assert _q(db_path, "SELECT COUNT(*) FROM products")[0][0] == 1
    # Z01 siparişinin kalemi dosyadakiyle değişti (ikinci yükleme), Z02 ayrı
    assert sorted(r[0] for r in _q(db_path, "SELECT quantity FROM order_items")) == [2.0, 3.0, 5.0]


def test_siparis_no_bastaki_sifir_farkli_tedarikcide_cakisma(admin_client, db_path):
    """Tur 13 (KAPI, T13A sapma 1 geri alındı): "000000000020" ile "20" aynı anahtar; mevcut siparişin tedarikçisi
    FARKLIYSA üzerine yazılmaz, yeni sipariş de açılmaz — satır reddedilir ve "numara çakışması" sayılır."""
    _yukle(admin_client, SH, [["000000000020", "Z01", "Uyd Ted A", "UK-1", "Uyd Urun", "05.01.2026", 100, 1]],
           SM, "orders")
    _yukle(admin_client, SH, [["20", "Z01", "Uyd Ted B", "UK-2", "Uyd Urun 2", "06.01.2026", 200, 2]],
           SM, "orders")
    assert _q(db_path, "SELECT order_no FROM purchase_orders ORDER BY id") == [("000000000020",)]


def test_firma_kodu_birebir_once_sonra_anahtar(admin_client, db_path):
    RH, RM = ["Talep No", "Firma", "Malzeme"], {"req_no": 0, "company_code": 1, "product_name": 2}
    _yukle(admin_client, RH, [["T-1", "01", "Uyd Urun"], ["T-2", "1", "Uyd Urun"]], RM, "requisitions")
    assert _q(db_path, "SELECT code FROM companies") == [("01",)]      # aynı dosyada iki yazım → tek firma
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(code, name) VALUES('1', 'Uyd Firma')")   # geçmiş çift kayıt (yazım farkı)
    c.commit()
    c.close()
    fid = dict(_q(db_path, "SELECT code, id FROM companies"))
    assert fid["01"] != fid["1"]                        # ikisi de mevcut; bugünkü kayıt birebir yazımında kalır
    j = _yukle(admin_client, RH, [["T-3", "1", "Uyd Urun"], ["T-4", "001", "Uyd Urun"]], RM, "requisitions")
    firma = dict(_q(db_path, "SELECT req_no, company_id FROM requisitions"))
    assert firma["T-3"] == fid["1"]                     # birebir eşleşme önce
    assert firma["T-4"] == min(fid["01"], fid["1"])     # yeni yazım: anahtar → en küçük kimlik, çift sayılır
    assert j["yazim_farki_cift"] == 1
    assert len(fid) == 2 and _q(db_path, "SELECT COUNT(*) FROM companies")[0][0] == 2


def test_talep_ve_cari_kod_anahtarla(admin_client, db_path):
    RH, RM = ["Talep No", "Firma", "Malzeme"], {"req_no": 0, "company_code": 1, "product_name": 2}
    _yukle(admin_client, RH, [["007", "Z01", "Uyd Urun"]], RM, "requisitions")
    j = _yukle(admin_client, RH, [[7.0, "Z01", "UYD URUN"], ["7", "Z02", "Uyd Urun"]], RM, "requisitions")
    assert (j["inserted"], j["updated"]) == (1, 1)
    assert _q(db_path, "SELECT req_no FROM requisitions ORDER BY id") == [("007",), ("7",)]
    LH, LM = ["Firma", "Cari Kod", "Cari Adı"], {"company_code": 0, "cari_code": 1, "supplier_name": 2}
    _yukle(admin_client, LH, [["Z01", "c-01", "Uyd Ted A"]], LM, "ledger")
    j = _yukle(admin_client, LH, [["Z01", "C-01 ", "UYD TED A"]], LM, "ledger")
    assert j["updated"] == 1
    assert _q(db_path, "SELECT cari_code FROM ledger_balances") == [("c-01",)]


def test_mevcut_cift_kayit_en_kucuk_id_ve_sayac(admin_client, db_path):
    _yukle(admin_client, TH, [["UQ-9", "Z01", "Uyd Ted Omega", "Uyd Pul", 1.0, "TRY"]], TM, "quotes")
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO suppliers(name) VALUES('UYD TED OMEGA.')")        # geçmiş çift kayıt (yazım farkı)
    c.commit()
    ilk = c.execute("SELECT MIN(id) FROM suppliers").fetchone()[0]
    c.close()
    j = _yukle(admin_client, TH, [["UQ-10", "Z01", "uyd ted omega", "Uyd Pul", 2.0, "TRY"]], TM, "quotes")
    assert j["yazim_farki_cift"] == 1
    assert _q(db_path, "SELECT supplier_id FROM quotes WHERE internal_req_no='UQ-10'") == [(ilk,)]
    # birebir yazım önce: mevcut ikinci kayıt kendi yazımıyla gelen satırı almaya devam eder (sayaç işlemez)
    j = _yukle(admin_client, TH, [["UQ-11", "Z01", "UYD TED OMEGA.", "Uyd Pul", 3.0, "TRY"]], TM, "quotes")
    assert j["yazim_farki_cift"] == 0
    assert _q(db_path, "SELECT supplier_id FROM quotes WHERE internal_req_no='UQ-11'") == [(ilk + 1,)]
    assert _q(db_path, "SELECT COUNT(*) FROM suppliers")[0][0] == 2          # birleştirme YAPILMAZ


# ─── Analiz aynı kuralı kullanır ────────────────────────────────────────────────

def test_tasarruf_teklif_bagi_talep_no_anahtarla():
    # T15A: teklif_bagi SAKLI anahtarları karşılaştırır (internal_req_key; içe aktarma numara_anahtari ile yazar)
    from app.services.analytics.tasarruf import anahtar, teklif_bagi
    from app.services.kimlik import numara_anahtari as na
    cands = [{"internal_req_no": "00123", "internal_req_key": na("00123"), "quote_date": None},
             {"internal_req_no": "124", "internal_req_key": na("124"), "quote_date": None}]
    secilen, yol = teklif_bagi(cands, na("123"), None, 30)
    assert yol == "talep" and secilen == [cands[0]]
    assert anahtar("uk-i1") == anahtar("UK-İ1") and anahtar("00123") == anahtar(123.0)


def test_rapor_motoru_ozel_sql_islevi_yok(db_path):
    # T15A: NUMARA_ANAHTARI SQL işlevi kalktı — teklif talep bağı SAKLI anahtar sütunuyla, işlevsiz HAM bağlantıda
    # çalışır. Rapor düzeltmesi: _Q_KUR_JOIN kalktı; Tur 91-D: teklif TL tutarı/kur yok gerçek kur yolundan
    # (`_teklif_ic_sorgu` → geçici kur tablosu, M.teklif_tl_kuru); aynı koruma teklif tabanı + talep no grup anahtarı
    # (firma + saklı anahtar) üzerinden. Ham bağlantı: gerçek şema (init_db — kendisi de ham bağlantı), özel işlev YOK.
    from app import database
    from app.services import rapor_motoru as RM
    assert not hasattr(RM, "anahtar_islevi")
    sqller = repr({k: v for k, v in vars(RM).items() if isinstance(v, (str, dict, list, tuple))})
    assert "NUMARA_ANAHTARI" not in sqller
    grup = RM._teklif_boyutu("talep_no")
    assert "internal_req_key" in grup["key"] and "q.company_id" in grup["key"]
    database.init_db()
    c = sqlite3.connect(db_path)                          # ham bağlantı: özel SQL işlevi YOK
    c.row_factory = sqlite3.Row
    c.executescript("""
        INSERT INTO quotes(id, company_id, supplier_id, product_id, price, quantity, currency, exchange_rate,
                           internal_req_no, internal_req_key, quote_date)
            VALUES (1, 1, NULL, NULL, 10, 2, 'USD', 30, '00123', '123', NULL),
                   (2, 1, NULL, NULL, 10, 2, 'USD', NULL, ' 123', '123', NULL),
                   (3, 2, NULL, NULL, 10, 2, 'TRY', NULL, '123', '123', NULL);
    """)
    ic, iprm = RM._teklif_ic_sorgu(c, [grup], "", ([], []))
    r = [tuple(x) for x in c.execute(f"SELECT iid, spend, no_rate, g0k FROM ({ic}) ORDER BY iid", iprm)]
    # numara katlama: "00123" ve " 123" aynı grup (saklı anahtar) · firma 2'nin "123"ü ayrı grup (firma koşulu)
    # kur: 1 teklifin kendi kuru 30 (sipariş kuru yok, K1 teklif kuru medyanı 30) · 2 kur yok · 3 TL
    assert r == [(1, 600.0, 0, "1|123"), (2, None, 1, "1|123"), (3, 20.0, 0, "2|123")]
