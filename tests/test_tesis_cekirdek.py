"""Tur 77 P1a — tesis çekirdeği: şema + içe aktarma (docs/tesis/SEMA-YETKI-TASARIMI.md B, C, F). Tüm veri UYDURMA.

Tesis kimliği (firma, tesis anahtarı); sipariş anahtarları değişmez; kolon yokken mevcut tesis silinmez; ad önceliği
panel > döküm > kod; kodsuz açıklama tesis açmaz; çelişen açıklama yazılmaz + uyarı.
"""
import sqlite3

import pytest

from app import database
from app.services import backup, importer, tesis as T

SIPARIS_BASLIK = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Kodu", "Malzeme Adı", "Miktar", "Birim Fiyat",
                  "Tutar"]
SIPARIS_ESLEME = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_code": 3, "product_name": 4,
                  "quantity": 5, "unit_price": 6, "amount_excl_tax": 7}
SIPARIS_TESISLI_ESLEME = dict(SIPARIS_ESLEME, tesis_kodu=8, tesis_aciklamasi=9)
TESIS_BASLIK = ["Tesis Kodu", "Tesis Açıklaması"]

TALEP_BASLIK = ["Talep No", "Firma Kodu", "Malzeme Kodu", "Malzeme Adı", "Miktar", "Birim"]
TALEP_ESLEME = {"req_no": 0, "company_code": 1, "product_code": 2, "product_name": 3, "quantity": 4, "unit": 5}

TEKLIF_BASLIK = ["Dahili Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Kodu", "Malzeme Adı", "Teklif Fiyatı",
                 "Para Birimi", "Miktar"]
TEKLIF_ESLEME = {"internal_req_no": 0, "company_code": 1, "supplier_name": 2, "product_code": 3, "product_name": 4,
                 "price": 5, "currency": 6, "quantity": 7}


def _yukle(c, satirlar, baslik, esleme, data_type="orders", mode="merge", dry_run=False):
    metin = "".join("\t".join(r) + "\r\n" for r in [baslik] + satirlar)
    r = c.post("/api/import/paste/apply", json={
        "metin": metin, "ilk_satir_baslik": True, "data_type": data_type, "mapping": esleme, "mode": mode,
        "match_key": "order_no", "dry_run": dry_run, "binlik_nokta": False, "gerekce": "uydurma test verisi",
        "replace_onay": mode == "replace"})
    assert r.status_code == 200, r.text[:600]
    return r.json()


def _db(db_path):
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    return c


def _sor(db_path, sql, *prm):
    c = _db(db_path)
    try:
        return [tuple(r) for r in c.execute(sql, prm).fetchall()]
    finally:
        c.close()


def _s(no, firma, urun, *tesis):
    return [no, firma, "Uyd Ted", urun, f"Uyd Urun {urun}", "2", "10", "20", *tesis]


def _tesisli():
    return [_s("S-1", "A01", "U1", "01", "Örnek Tesis"), _s("S-1", "A01", "U2", "01", "Örnek Tesis"),
            _s("S-2", "A01", "U1", "02", "İkinci Örnek")]


def _tesissiz():
    return [r[:8] for r in _tesisli()]


def _siparis_durumu(db_path):
    return _sor(db_path, "SELECT po.order_key, oi.product_id, t.tesis_kodu, po.tesis_durumu FROM purchase_orders po "
                         "JOIN order_items oi ON oi.order_id = po.id LEFT JOIN tesisler t ON t.id = oi.tesis_id "
                         "ORDER BY po.order_key, oi.product_id")


# ── Göç ───────────────────────────────────────────────────────────────────────────────────────────────────────────────

def _sutunlar(c, tablo):
    return {r[1] for r in c.execute(f"PRAGMA table_info({tablo})")}


def test_goc_iki_kez_kosar_mevcut_satir_ve_sutun_degismez(admin_client, db_path):
    _yukle(admin_client, _tesissiz(), SIPARIS_BASLIK, SIPARIS_ESLEME)
    tablolar = ("purchase_orders", "order_items", "companies", "settings", "access_profiles")
    c = _db(db_path)
    try:
        once = {t: (_sutunlar(c, t), [tuple(r) for r in c.execute(f"SELECT * FROM {t}")]) for t in tablolar}
        database.goc_tesis(c)
        database.goc_tesis(c)
        c.commit()
        assert once == {t: (_sutunlar(c, t), [tuple(r) for r in c.execute(f"SELECT * FROM {t}")]) for t in tablolar}
        for tablo, sutun, _ in database.TESIS_SUTUNLARI:
            assert c.execute(f"SELECT COUNT({sutun}) FROM {tablo}").fetchone()[0] == 0, (tablo, sutun)
        assert c.execute("SELECT value FROM settings WHERE key='tesis_boyutu'").fetchone()[0] == "acik"
        assert c.execute("SELECT COUNT(*) FROM tesisler").fetchone()[0] == 0
    finally:
        c.close()


def test_goc_eski_kurulumda_yedek_alir_ve_bir_kez(admin_client, db_path):
    _yukle(admin_client, _tesissiz(), SIPARIS_BASLIK, SIPARIS_ESLEME)
    c = sqlite3.connect(db_path)
    try:
        c.executescript("DROP TABLE access_profile_tesisler; DROP TABLE access_profile_tesis_firmalari;"
                        "DROP TABLE tesisler; DROP INDEX idx_items_tesis; DROP INDEX idx_po_tesis;"
                        "DROP INDEX idx_req_tesis; DROP INDEX idx_q_tesis;"
                        "DELETE FROM settings WHERE key='tesis_boyutu';"
                        "ALTER TABLE access_profiles DROP COLUMN tum_tesisler;")
        for tablo, sutun, _ in database.TESIS_SUTUNLARI:
            c.execute(f"ALTER TABLE {tablo} DROP COLUMN {sutun}")
        c.commit()
        sayi = len(backup.list_backups())
        database.goc_tesis(c)
        c.commit()
        assert sum(b["reason"] == database.GOC_TESIS_YEDEK for b in backup.list_backups()) == 1
        assert len(backup.list_backups()) == sayi + 1
        database.goc_tesis(c)
        assert len(backup.list_backups()) == sayi + 1
        assert c.execute("SELECT DISTINCT tum_tesisler FROM access_profiles").fetchall() == [(1,)]
    finally:
        c.close()


def test_yabanci_anahtar_eklenen_sutunlarda_bildirilmez(admin_client, db_path):
    """FK kararı (tasarım B): eklenen sütunlar ilişki bildirmez; tesisler düşse de çocuk tabloya yazım kırılmaz."""
    _yukle(admin_client, _tesisli(), SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    c = _db(db_path)
    try:
        c.execute("PRAGMA foreign_keys = ON")
        for tablo in {t for t, _, _ in database.TESIS_SUTUNLARI}:
            assert not [r for r in c.execute(f"PRAGMA foreign_key_list({tablo})") if r["table"] == "tesisler"], tablo
        # Bilerek kopuk: tesis kimliği olmayan bir değer de yazılabilir; yalnız profil tabloları FK taşır
        c.execute("UPDATE order_items SET tesis_id = 999999")
        c.execute("DROP TABLE access_profile_tesisler")
        c.execute("DROP TABLE tesisler")
        assert c.execute("UPDATE purchase_orders SET tesis_id = 999999").rowcount == 2
    finally:
        c.rollback()
        c.close()


# ── Anahtar ───────────────────────────────────────────────────────────────────────────────────────────────────────────

def _kimlikler(db_path):
    return {"po": _sor(db_path, "SELECT id, order_key, company_id FROM purchase_orders ORDER BY id"),
            "kalem": _sor(db_path, "SELECT COUNT(*) FROM order_items"),
            "tesis": _sor(db_path, "SELECT COUNT(*) FROM tesisler")}


def test_anahtar_tesisli_tesissiz_ayni_kayit(admin_client, db_path):
    _yukle(admin_client, _tesissiz(), SIPARIS_BASLIK, SIPARIS_ESLEME)
    tesissiz = _sor(db_path, "SELECT id, order_key, company_id FROM purchase_orders ORDER BY id")
    kalem = _sor(db_path, "SELECT COUNT(*) FROM order_items")
    _yukle(admin_client, _tesisli(), SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    assert _sor(db_path, "SELECT id, order_key, company_id FROM purchase_orders ORDER BY id") == tesissiz
    assert _sor(db_path, "SELECT COUNT(*) FROM order_items") == kalem
    bir = _kimlikler(db_path)
    assert bir["tesis"] == [(2,)]
    _yukle(admin_client, _tesisli(), SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)   # aynı dosya iki kez
    assert _kimlikler(db_path) == bir


def test_anahtar_alanlari_ve_dizinleri_degismedi(db_path, client):
    assert not any("tesis" in str(v) for v in importer.ANAHTAR_ALANLARI.values())
    dizin = {r[0]: r[1] for r in _sor(db_path, "SELECT name, sql FROM sqlite_master WHERE type='index' AND sql NOT NULL")}
    for ad in ("ux_po_order_key", "ux_req_req_key", "ux_led_cari_key"):
        assert ad in dizin and "tesis" not in dizin[ad]


def test_birlestirme_tesissiz_yukleme_silmez(admin_client, db_path):
    _yukle(admin_client, _tesisli(), SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    once = _siparis_durumu(db_path)
    assert {r[2] for r in once} == {"01", "02"}
    j = _yukle(admin_client, _tesissiz(), SIPARIS_BASLIK, SIPARIS_ESLEME)
    assert _siparis_durumu(db_path) == once
    assert "tesis" not in j


def test_tum_kolon_bos_tesis_silmez_uyari(admin_client, db_path):
    _yukle(admin_client, _tesisli(), SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    once = _siparis_durumu(db_path)
    bos = [r + ["", ""] for r in _tesissiz()]
    j = _yukle(admin_client, bos, SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    assert _siparis_durumu(db_path) == once
    assert j["quality"]["tesis_kolonu_bos"]["fields"] == {"tesis_kodu": 1}


def test_tesisli_dosyada_bos_hucre_atanmamis(admin_client, db_path):
    """Kod eşlenmiş, o hücre boş, başka satırlar dolu: dosya doğruluk kaynağı (T12F), kalem atanmamış."""
    _yukle(admin_client, _tesisli(), SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    satir = [_s("S-1", "A01", "U1", "01", ""), _s("S-1", "A01", "U2", "", ""), _s("S-2", "A01", "U1", "02", "")]
    j = _yukle(admin_client, satir, SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    assert j["quality"]["tesis_kodu_bos"]["fields"] == {"tesis_kodu": 1}
    assert [r[2] for r in _siparis_durumu(db_path)] == ["01", None, "02"]


def test_degistirme_siparis_tesisi_korur(admin_client, db_path):
    _yukle(admin_client, _tesisli(), SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    once = _siparis_durumu(db_path)
    _yukle(admin_client, _tesissiz(), SIPARIS_BASLIK, SIPARIS_ESLEME, mode="replace")
    assert _siparis_durumu(db_path) == once


def test_degistirme_siparis_eslesmeyen_kalem_atanmamis_sayilir(admin_client, db_path):
    _yukle(admin_client, _tesisli(), SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    satir = [_s("S-1", "A01", "U1"), _s("S-1", "A01", "U9"), _s("S-2", "A01", "U1")]
    j = _yukle(admin_client, satir, SIPARIS_BASLIK, SIPARIS_ESLEME, mode="replace")
    assert j["items_alan_korunamadi"] == 1
    d = _sor(db_path, "SELECT p.code, t.tesis_kodu FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                      "JOIN products p ON p.id = oi.product_id LEFT JOIN tesisler t ON t.id = oi.tesis_id "
                      "WHERE po.order_no = 'S-1' ORDER BY p.code")
    assert d == [("U1", "01"), ("U9", None)]
    assert _sor(db_path, "SELECT tesis_id, tesis_durumu FROM purchase_orders WHERE order_no = 'S-1'") == [(None, "karisik")]


def _talep(*tesis):
    return [["T-1", "A01", "U1", "Uyd Urun U1", "2", "ADET", *tesis], ["T-1", "A01", "U2", "Uyd Urun U2", "3", "ADET", *tesis]]


def _talep_durumu(db_path):
    return (_sor(db_path, "SELECT t.tesis_kodu FROM requisition_items k LEFT JOIN tesisler t ON t.id = k.tesis_id ORDER BY k.line_no"),
            _sor(db_path, "SELECT r.tesis_durumu, r.tesis_kaynak, t.tesis_kodu FROM requisitions r "
                          "LEFT JOIN tesisler t ON t.id = r.tesis_id"))


@pytest.mark.parametrize("mode", ["merge", "replace"])
def test_talep_tesissiz_yukleme_korur(admin_client, db_path, mode):
    esleme = dict(TALEP_ESLEME, tesis_kodu=6, tesis_aciklamasi=7)
    _yukle(admin_client, _talep("01", "Örnek Tesis"), TALEP_BASLIK + TESIS_BASLIK, esleme, data_type="requisitions")
    once = _talep_durumu(db_path)
    assert once == ([("01",), ("01",)], [("tek", "dosya", "01")])
    _yukle(admin_client, _talep(), TALEP_BASLIK, TALEP_ESLEME, data_type="requisitions", mode=mode)
    assert _talep_durumu(db_path) == once


def _teklif(*tesis):
    return [["D-1", "A01", "Uyd Ted", "U1", "Uyd Urun U1", "10", "TRY", "2", *tesis],
            ["D-2", "A01", "Uyd Ted", "U2", "Uyd Urun U2", "20", "TRY", "3", *tesis]]


@pytest.mark.parametrize("mode", ["merge", "replace"])
def test_teklif_tesissiz_yukleme_korur(admin_client, db_path, mode):
    esleme = dict(TEKLIF_ESLEME, tesis_kodu=8, tesis_aciklamasi=9)
    _yukle(admin_client, _teklif("01", "Örnek Tesis"), TEKLIF_BASLIK + TESIS_BASLIK, esleme, data_type="quotes")
    durum = "SELECT q.internal_req_no, t.tesis_kodu, q.tesis_kaynak FROM quotes q LEFT JOIN tesisler t ON t.id = q.tesis_id ORDER BY 1"
    once = _sor(db_path, durum)
    assert once == [("D-1", "01", "dosya"), ("D-2", "01", "dosya")]
    _yukle(admin_client, _teklif(), TEKLIF_BASLIK, TEKLIF_ESLEME, data_type="quotes", mode=mode)
    assert _sor(db_path, durum) == once


# ── Kod tekrarı ───────────────────────────────────────────────────────────────────────────────────────────────────────

def test_kod_tekrari_iki_firmada_iki_tesis_ve_etiket(admin_client, db_path):
    satir = [_s("S-1", "A01", "U1", "01", ""), _s("S-2", "B01", "U1", "01", "Örnek Tesis")]
    _yukle(admin_client, satir, SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    assert _sor(db_path, "SELECT c.code, t.tesis_kodu FROM tesisler t JOIN companies c ON c.id = t.company_id "
                         "ORDER BY c.code") == [("A01", "01"), ("B01", "01")]
    c = database.get_db()
    try:
        etiket = T.tesis_etiket_sql("t", "c")
        assert [r[0] for r in c.execute(f"SELECT {etiket} FROM tesisler t JOIN companies c ON c.id = t.company_id "
                                        "ORDER BY c.code")] == ["A01 / 01", "B01 / 01 - Örnek Tesis"]
    finally:
        c.close()


def test_kod_yazim_farki_ayni_tesis(admin_client, db_path):
    _yukle(admin_client, [_s("S-1", "A01", "U1", "01", "")], SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    j = _yukle(admin_client, [_s("S-2", "A01", "U1", "1", "")], SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    assert _sor(db_path, "SELECT tesis_kodu, tesis_anahtari FROM tesisler") == [("01", "1")]
    assert j["quality"]["yazim_farkiyla_eslesen"]["fields"]["tesis_kodu"] == 1


def test_gecersiz_kod_tesis_acmaz(admin_client, db_path):
    j = _yukle(admin_client, [_s("S-1", "A01", "U1", "01", ""), _s("S-2", "A01", "U2", "--", "")], SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    assert _sor(db_path, "SELECT COUNT(*) FROM tesisler") == [(1,)]
    assert j["quality"]["tesis_kodu_gecersiz"]["fields"] == {"tesis_kodu": 1}


def test_kuru_calistirma_tesis_birakmaz(admin_client, db_path):
    j = _yukle(admin_client, _tesisli(), SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME, dry_run=True)
    assert j["tesis"]["yeni_tesis"] == 2 and j["tesis"]["kapsama"]["kalem_atanmis"] == 3
    assert _sor(db_path, "SELECT COUNT(*) FROM tesisler") == [(0,)]


def test_kapsamli_gorunum_yalniz_izinli_firmanin_tesisi(admin_client, db_path):
    satir = [_s("S-1", "A01", "U1", "01", ""), _s("S-2", "B01", "U1", "01", "")]
    _yukle(admin_client, satir, SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    a = _sor(db_path, "SELECT id FROM companies WHERE code='A01'")[0][0]
    c = sqlite3.connect(db_path)
    try:
        for sql in database.firma_gorunumleri_sql({a}):
            c.execute(sql)
        assert {r[0] for r in c.execute("SELECT company_id FROM tesisler")} == {a}
    finally:
        c.close()


# ── Açıklama ──────────────────────────────────────────────────────────────────────────────────────────────────────────

def _tesis_adi(db_path, firma="A01"):
    c = database.get_db()
    try:
        return c.execute("SELECT t.name FROM tesisler t JOIN companies co ON co.id = t.company_id WHERE co.code=?",
                         (firma,)).fetchone()[0]
    finally:
        c.close()


def test_aciklama_oncelik_panel_dokum_kod(admin_client, db_path):
    _yukle(admin_client, [_s("S-1", "A01", "U1", "01", "")], SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    assert _tesis_adi(db_path) == "01"
    _yukle(admin_client, [_s("S-1", "A01", "U1", "01", "Örnek Tesis")], SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    assert _tesis_adi(db_path) == "Örnek Tesis"
    c = sqlite3.connect(db_path)
    c.execute("UPDATE tesisler SET ad_panel='Panel Adı'")
    c.commit()
    c.close()
    _yukle(admin_client, [_s("S-1", "A01", "U1", "01", "Başka Örnek")], SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    assert _tesis_adi(db_path) == "Panel Adı"                                     # panel ezilmez
    assert _sor(db_path, "SELECT aciklama, ad_panel FROM tesisler") == [("Başka Örnek", "Panel Adı")]


def test_aciklama_celiski_yazilmaz_uyari(admin_client, db_path):
    _yukle(admin_client, [_s("S-1", "A01", "U1", "01", "Örnek Tesis")], SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    satir = [_s("S-1", "A01", "U1", "01", "Birinci"), _s("S-1", "A01", "U2", "01", "İkinci")]
    j = _yukle(admin_client, satir, SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    assert _sor(db_path, "SELECT aciklama FROM tesisler") == [("Örnek Tesis",)]
    assert j["quality"]["aciklama_celiskili"]["fields"] == {"tesis_aciklamasi": 1}


def test_kodsuz_aciklama_tesis_acmaz_bos_aciklama_ezmez(admin_client, db_path):
    j = _yukle(admin_client, [_s("S-1", "A01", "U1", "", "Örnek Tesis")], SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    assert _sor(db_path, "SELECT COUNT(*) FROM tesisler") == [(0,)]
    assert j["quality"]["tesis_aciklama_kodsuz"]["fields"] == {"tesis_aciklamasi": 1}
    _yukle(admin_client, [_s("S-1", "A01", "U1", "01", "Örnek Tesis")], SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    _yukle(admin_client, [_s("S-1", "A01", "U1", "01", "")], SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    assert _sor(db_path, "SELECT aciklama FROM tesisler") == [("Örnek Tesis",)]


FIRMA_BASLIK = SIPARIS_BASLIK + ["Firma Açıklaması"]
FIRMA_ESLEME = dict(SIPARIS_ESLEME, company_name=8)


def test_firma_adi_aciklamasiz_yukleme_korur_tek_deger_gunceller(admin_client, db_path):
    _yukle(admin_client, [_s("S-1", "A01", "U1", "Örnek Firma")], FIRMA_BASLIK, FIRMA_ESLEME)
    _yukle(admin_client, [_s("S-1", "A01", "U1")], SIPARIS_BASLIK, SIPARIS_ESLEME)
    _yukle(admin_client, [_s("S-1", "A01", "U1", "")], FIRMA_BASLIK, FIRMA_ESLEME)
    assert _sor(db_path, "SELECT name FROM companies") == [("Örnek Firma",)]
    j = _yukle(admin_client, [_s("S-1", "A01", "U1", "Yeni Örnek Firma")], FIRMA_BASLIK, FIRMA_ESLEME)
    assert _sor(db_path, "SELECT name FROM companies") == [("Yeni Örnek Firma",)]
    assert j["quality"]["aciklama_degisti"]["fields"] == {"company_name": 1}


def test_firma_celiskisi_yazilmaz_yeni_firma_kod_adiyla_kalir(admin_client, db_path):
    satir = [_s("S-1", "A01", "U1", "Birinci"), _s("S-1", "A01", "U2", "İkinci")]
    j = _yukle(admin_client, satir, FIRMA_BASLIK, FIRMA_ESLEME)
    assert _sor(db_path, "SELECT name FROM companies") == [("A01",)]
    assert j["quality"]["aciklama_celiskili"]["fields"] == {"company_name": 1}


@pytest.mark.parametrize("data_type,satir,baslik,esleme,sutun", [
    ("requisitions", _talep("Örnek Firma"), TALEP_BASLIK + ["Firma Açıklaması"], dict(TALEP_ESLEME, company_name=6), "requisitions"),
    ("quotes", _teklif("Örnek Firma"), TEKLIF_BASLIK + ["Firma Açıklaması"], dict(TEKLIF_ESLEME, company_name=8), "quotes"),
])
def test_firma_aciklamasi_talep_teklifte_firma_adina_baglanir(admin_client, db_path, data_type, satir, baslik, esleme, sutun):
    j = _yukle(admin_client, satir, baslik, esleme, data_type=data_type)
    assert _sor(db_path, "SELECT code, name FROM companies") == [("A01", "Örnek Firma")]
    assert "Firma Açıklaması" not in (j.get("free_fields") or [])
    assert not [r for r in _sor(db_path, f"SELECT extra FROM {sutun}") if r[0] and "Firma" in r[0]]


# ── Takma ad ──────────────────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("data_type", ["orders", "quotes", "requisitions"])
@pytest.mark.parametrize("baslik,alan", [
    ("Tesis Adı", "tesis_aciklamasi"), ("Tesis Açıklaması", "tesis_aciklamasi"),
    ("Tesis", "tesis_kodu"), ("Tesis Kodu", "tesis_kodu"),
    ("Firma Adı", "company_name"), ("Firma Açıklaması", "company_name"),
])
def test_takma_ad_tek_alan(data_type, baslik, alan):
    oneri = importer.suggest_mapping([baslik], data_type)
    assert oneri[alan] == 0
    assert [f for f, v in oneri.items() if v == 0] == [alan]


def test_takma_ad_baska_baslik_tesise_dusmez():
    oneri = importer.suggest_mapping(["Şube Müdürü", "Plant Manager", "Tesis Sorumlusu"], "orders")
    assert oneri["tesis_kodu"] is None and oneri["tesis_aciklamasi"] is None


def test_kolon_yok_uyari_yok_yanit_birebir(admin_client, db_path):
    j = _yukle(admin_client, _tesissiz(), SIPARIS_BASLIK, SIPARIS_ESLEME)
    assert "tesis" not in j
    assert not set(j["quality"]) & set(importer._TESIS_KALITE)
    assert _sor(db_path, "SELECT COUNT(*) FROM tesisler") == [(0,)]
    assert _sor(db_path, "SELECT COUNT(tesis_id), COUNT(tesis_durumu) FROM purchase_orders") == [(0, 0)]


def test_alan_etiketleri():
    for dt in ("orders", "quotes", "requisitions"):
        alanlar = importer.DATA_TYPES[dt]["fields"]
        assert alanlar["company_name"]["label"] == "Firma Açıklaması"
        assert alanlar["tesis_kodu"]["required"] is False and alanlar["tesis_aciklamasi"]["required"] is False
    assert "tesis_kodu" not in importer.RECOGNIZED_FIELDS and "tesis_aciklamasi" not in importer.RECOGNIZED_FIELDS
    assert "tesis_kodu" not in importer.DATA_TYPES["ledger"]["fields"]


# ── Başlık kuralı ve ölçüm ────────────────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("girdi,beklenen", [
    ((2, 2, 1, 7), (7, "tek")), ((2, 2, 2, 7), (None, "karisik")), ((2, 1, 1, 7), (None, "karisik")),
    ((2, 0, 0, None), (None, None)), ((0, 0, 0, None), (None, None)),
])
def test_baslik_kurali(girdi, beklenen):
    assert T.baslik_kurali(*girdi) == beklenen


def test_baslik_dort_satir_ve_duzey_olcumu(admin_client, db_path):
    satir = [_s("S-TEK", "A01", "U1", "01", ""), _s("S-TEK", "A01", "U2", "01", ""),
             _s("S-IKI", "A01", "U1", "01", ""), _s("S-IKI", "A01", "U2", "02", ""),
             _s("S-KAR", "A01", "U1", "01", ""), _s("S-KAR", "A01", "U2", "", ""),
             _s("S-BOS", "A01", "U1", "", ""), _s("S-BOS", "A01", "U2", "", "")]
    j = _yukle(admin_client, satir, SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    d = {r[0]: r[1:] for r in _sor(db_path, "SELECT po.order_no, t.tesis_kodu, po.tesis_durumu FROM purchase_orders po "
                                            "LEFT JOIN tesisler t ON t.id = po.tesis_id")}
    assert d == {"S-TEK": ("01", "tek"), "S-IKI": (None, "karisik"), "S-KAR": (None, "karisik"), "S-BOS": (None, None)}
    assert j["tesis"]["duzey"] == {"m1": 1, "m2": 1, "m3": 0.375, "durum": "B"}
    assert j["tesis"]["kapsama"] == {"kalem_atanmis": 5, "kalem_atanmamis": 3, "siparis_tek": 1, "siparis_karisik": 2,
                                     "siparis_atanmamis": 1}


def test_duzey_olcumu_veri_yoksa_olculemedi(client, db_path):
    c = database.get_db()
    try:
        assert T.duzey_olcumu(c) == {"m1": 0, "m2": 0, "m3": None, "durum": None}
    finally:
        c.close()


# ── Kolonsuz dosya: kalemin tesisi yanlış kaleme taşınmaz (Tur 77 ölçümü: 999 TL'lik kalem tesis 01'e geçiyordu) ───────

def _kt(no, urun, tutar, *tesis):
    r = _s(no, "A01", urun, *tesis)
    r[7] = tutar
    return r


def _kalem_tesisi(db_path, no):
    return _sor(db_path, "SELECT oi.amount_excl_tax, t.tesis_kodu FROM order_items oi "
                         "JOIN purchase_orders po ON po.id = oi.order_id LEFT JOIN tesisler t ON t.id = oi.tesis_id "
                         "WHERE po.order_no = ? ORDER BY oi.id", no)


def _urun_tesisi(db_path, no):
    return _sor(db_path, "SELECT p.code, t.tesis_kodu FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                         "LEFT JOIN products p ON p.id = oi.product_id LEFT JOIN tesisler t ON t.id = oi.tesis_id "
                         "WHERE po.order_no = ? ORDER BY oi.id", no)


def _baslik_tesisi(db_path, no):
    return _sor(db_path, "SELECT tesis_id, tesis_durumu FROM purchase_orders WHERE order_no = ?", no)


def _a01_izleyici(admin, db_path):
    """A01 firmasının yalnız 01 tesisini gören izleyici (uçtan uçta görünürlük için)."""
    from fastapi.testclient import TestClient
    from app.main import app
    from tests.test_firma_yetki_detektor import _giris, _gizli_ekranlari_ac, _izleyici_ac
    from tests.test_tesis_yetki_detektor import _tesis_ver
    firma = _sor(db_path, "SELECT id FROM companies WHERE code = 'A01'")[0][0]
    tesis = _sor(db_path, "SELECT id FROM tesisler WHERE company_id = ? AND tesis_kodu = '01'", firma)[0][0]
    uid = _izleyici_ac(admin, "a01_izle", [firma], tum=False)
    _gizli_ekranlari_ac(admin, uid)
    _tesis_ver(admin, uid, [tesis], ())
    c = TestClient(app)
    _giris(c, "a01_izle", "Gecici-1234", "Tesis-Izleyici-26")
    return c


@pytest.mark.parametrize("mode", ["merge", "replace"])
@pytest.mark.parametrize("ikinci", [("02", "İki"), ("", "")], ids=["iki_tesis", "tesisli_ve_atanmamis"])
def test_kolonsuz_ayni_urun_farkli_tesis_konumla_tasinmaz(admin_client, db_path, mode, ikinci):
    ilk = [_kt("S-5", "U1", "111", "01", "Bir"), _kt("S-5", "U1", "999", *ikinci)]
    _yukle(admin_client, ilk, SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    once = _kalem_tesisi(db_path, "S-5")
    assert once == [(111, "01"), (999, ikinci[0] or None)]
    sonra = [_kt("S-5", "U1", "999"), _kt("S-5", "U1", "111")]
    kuru = _yukle(admin_client, sonra, SIPARIS_BASLIK, SIPARIS_ESLEME, mode=mode, dry_run=True)
    assert kuru["quality"]["tesis_kalem_eslesmedi"]["fields"] == {"order_items": 2}
    assert _kalem_tesisi(db_path, "S-5") == once                     # kuru çalıştırma yazmaz
    j = _yukle(admin_client, sonra, SIPARIS_BASLIK, SIPARIS_ESLEME, mode=mode)
    assert j["quality"]["tesis_kalem_eslesmedi"]["fields"] == {"order_items": 2}
    assert "S-5" in j["quality"]["tesis_kalem_eslesmedi"]["examples"][0]["value"]
    assert _kalem_tesisi(db_path, "S-5") == [(999, None), (111, None)]
    assert _baslik_tesisi(db_path, "S-5") == [(None, None)]


@pytest.mark.parametrize("mode", ["merge", "replace"])
def test_kolonsuz_ayni_urun_ayni_tesis_yinelemede_tasima_surer(admin_client, db_path, mode):
    ilk = [_kt("S-5", "U1", "111", "01", "Bir"), _kt("S-5", "U1", "999", "01", "Bir")]
    _yukle(admin_client, ilk, SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    j = _yukle(admin_client, [_kt("S-5", "U1", "999"), _kt("S-5", "U1", "111")], SIPARIS_BASLIK, SIPARIS_ESLEME, mode=mode)
    assert "tesis_kalem_eslesmedi" not in j["quality"]
    assert j["items_alan_korunamadi"] == 0
    assert _kalem_tesisi(db_path, "S-5") == [(999, "01"), (111, "01")]


URUNSUZ_ESLEME = {k: v for k, v in SIPARIS_ESLEME.items() if k not in ("product_code", "product_name")}


@pytest.mark.parametrize("mode", ["merge", "replace"])
def test_kolonsuz_urunsuz_dosya_farkli_tesisli_sipariste_konumla_tasimaz(admin_client, db_path, mode):
    ilk = [_kt("S-1", "U1", "111", "01", "Bir"), _kt("S-1", "U2", "999", "02", "Iki")]
    _yukle(admin_client, ilk, SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    j = _yukle(admin_client, [_kt("S-1", "U2", "999"), _kt("S-1", "U1", "111")], SIPARIS_BASLIK, URUNSUZ_ESLEME, mode=mode)
    assert j["quality"]["tesis_kalem_eslesmedi"]["fields"] == {"order_items": 2}
    assert _kalem_tesisi(db_path, "S-1") == [(999, None), (111, None)]


@pytest.mark.parametrize("mode", ["merge", "replace"])
def test_kolonsuz_urunsuz_dosya_tek_tesisli_sipariste_tasima_surer(admin_client, db_path, mode):
    ilk = [_kt("S-1", "U1", "111", "01", "Bir"), _kt("S-1", "U2", "999", "01", "Bir")]
    _yukle(admin_client, ilk, SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    j = _yukle(admin_client, [_kt("S-1", "U1", "111"), _kt("S-1", "U2", "999")], SIPARIS_BASLIK, URUNSUZ_ESLEME, mode=mode)
    assert "tesis_kalem_eslesmedi" not in j["quality"]
    assert _kalem_tesisi(db_path, "S-1") == [(111, "01"), (999, "01")]


@pytest.mark.parametrize("mode", ["merge", "replace"])
def test_kolonsuz_urun_hucresi_bos_kalem_tesis_devralmaz(admin_client, db_path, mode):
    _yukle(admin_client, [_kt("S-1", "U1", "111", "01", "Bir")], SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    j = _yukle(admin_client, [["S-1", "A01", "Uyd Ted", "", "", "2", "10", "999"]], SIPARIS_BASLIK, SIPARIS_ESLEME, mode=mode)
    assert _kalem_tesisi(db_path, "S-1") == [(999, None)]
    assert j["items_alan_korunamadi"] == 1


def test_kolonsuz_birlestirme_yeni_kalem_tesis_devralmaz_ve_a01_gormez(admin_client, db_path):
    """Kök neden `KalemYenileme._eslestir` tek-eski-kalem yedeği: tek kalemli siparişin yeni kalemi eski kalemin tesisini alıyordu."""
    ilk = [_s("S-3", "A01", "U3", "01", "Bir"), _s("S-4", "A01", "U1", "01", "Bir"), _s("S-4", "A01", "U2", "01", "Bir"),
           _s("S-2", "A01", "U3", "02", "Iki")]
    _yukle(admin_client, ilk, SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    izle = _a01_izleyici(admin_client, db_path)
    j = _yukle(admin_client, [_s("S-3", "A01", "U6"), _s("S-4", "A01", "U1"), _s("S-4", "A01", "U6"), _s("S-2", "A01", "U6")],
               SIPARIS_BASLIK, SIPARIS_ESLEME)
    assert _urun_tesisi(db_path, "S-3") == [("U6", None)]
    assert _urun_tesisi(db_path, "S-4") == [("U1", "01"), ("U6", None)]
    assert _urun_tesisi(db_path, "S-2") == [("U6", None)]
    assert _baslik_tesisi(db_path, "S-3") == [(None, None)]
    assert _baslik_tesisi(db_path, "S-4") == [(None, "karisik")]
    assert j["items_alan_korunamadi"] == 3
    r = izle.get("/api/orders/items", params={"page_size": 100})
    assert r.status_code == 200, r.text[:300]
    gorunen = {x["item_id"] for x in r.json()["data"]}
    kalem = _sor(db_path, "SELECT oi.id, po.order_no, p.code FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                          "JOIN products p ON p.id = oi.product_id")
    assert {(no, kod) for i, no, kod in kalem if i in gorunen} == {("S-4", "U1")}


def test_yalniz_tesis_korunan_kalem_yazimi_eslesmeyen_ve_belirsizde_tesis_yazmaz():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("CREATE TABLE order_items(id INTEGER PRIMARY KEY, order_id, product_id, tesis_id, extra)")
    c.executemany("INSERT INTO order_items(order_id, product_id, tesis_id) VALUES(?, ?, ?)",
                  [(1, 7, 5), (2, 7, 5), (3, 7, 5), (3, 7, 6), (4, 7, None)])
    k = importer.KalemYenileme(("tesis_id",))
    for sip, urun in ((1, 8), (2, 7), (3, 7), (4, 8)):
        k.kalem_yaz(c, sip, ["order_id", "product_id", "extra"], [sip, urun, None])
    tesis = {r["order_id"]: r["tesis_id"] for r in c.execute("SELECT order_id, tesis_id FROM order_items")}
    assert tesis == {1: None, 2: 5, 3: None, 4: None}
    assert (k.korunamadi, k.tesis_eslesmedi) == (1, 1)


@pytest.mark.parametrize("mode", ["merge", "replace"])
def test_firmanin_tesis_hucreleri_bos_dosya_kolonsuz_gibi_konumla_tasimaz(admin_client, db_path, mode):
    ilk = [_kt("S-5", "U1", "111", "01", "Bir"), _kt("S-5", "U1", "999", "02", "Iki"), _s("S-9", "B01", "U1", "01", "Bir")]
    _yukle(admin_client, ilk, SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME)
    sonra = [_kt("S-5", "U1", "999", "", ""), _kt("S-5", "U1", "111", "", ""), _s("S-9", "B01", "U1", "01", "Bir")]
    j = _yukle(admin_client, sonra, SIPARIS_BASLIK + TESIS_BASLIK, SIPARIS_TESISLI_ESLEME, mode=mode)
    assert j["quality"]["tesis_kalem_eslesmedi"]["fields"] == {"order_items": 2}
    assert _kalem_tesisi(db_path, "S-5") == [(999, None), (111, None)]
    assert _urun_tesisi(db_path, "S-9") == [("U1", "01")]


def test_birlestirme_dosyada_olmayan_kalem_tesisten_bagimsiz_duser(admin_client, db_path):
    """Tasarım (Tur 6, T31E): dosya, içindeki siparişin kalemleri için tek doğruluk kaynağı; tesis yokken de aynı, sayaçla görünür."""
    _yukle(admin_client, [_s("S-1", "A01", "U1"), _s("S-1", "A01", "U2")], SIPARIS_BASLIK, SIPARIS_ESLEME)
    j = _yukle(admin_client, [_s("S-1", "A01", "U5")], SIPARIS_BASLIK, SIPARIS_ESLEME)
    assert _urun_tesisi(db_path, "S-1") == [("U5", None)]
    assert j["kalem_silinen_dosyada_yok"] == 2


# ── Talep kalemi: satır kimliği yok, konumla tesis taşınmaz (sipariş tarafıyla aynı kural) ─────────────

TALEP_TESISLI_ESLEME = dict(TALEP_ESLEME, tesis_kodu=6, tesis_aciklamasi=7)
TALEP_URUNSUZ_ESLEME = {"req_no": 0, "company_code": 1, "quantity": 4, "unit": 5}


def _tk(no, urun, miktar, *tesis):
    return [no, "A01", urun, f"Uyd Urun {urun}" if urun else "", miktar, "ADET", *tesis]


def _talep_kalemleri(db_path, no="T-1"):
    return _sor(db_path, "SELECT p.code, k.quantity, t.tesis_kodu FROM requisition_items k "
                         "JOIN requisitions r ON r.id = k.requisition_id LEFT JOIN products p ON p.id = k.product_id "
                         "LEFT JOIN tesisler t ON t.id = k.tesis_id WHERE r.req_no = ? ORDER BY k.line_no", no)


@pytest.mark.parametrize("mode", ["merge", "replace"])
def test_talep_kolonsuz_ayni_urun_farkli_tesis_atanmamis_kalir(admin_client, db_path, mode):
    ilk = [_tk("T-1", "U1", "1", "01", "Bir"), _tk("T-1", "U1", "2", "02", "Iki")]
    _yukle(admin_client, ilk, TALEP_BASLIK + TESIS_BASLIK, TALEP_TESISLI_ESLEME, data_type="requisitions")
    assert _talep_kalemleri(db_path) == [("U1", 1, "01"), ("U1", 2, "02")]
    # dosyada sıra ters: konumla eşlense 2 adet "01"e, 1 adet "02"ye yazılırdı
    j = _yukle(admin_client, [_tk("T-1", "U1", "2"), _tk("T-1", "U1", "1")], TALEP_BASLIK, TALEP_ESLEME,
               data_type="requisitions", mode=mode)
    assert _talep_kalemleri(db_path) == [("U1", 2, None), ("U1", 1, None)]
    assert j["quality"]["tesis_kalem_eslesmedi"]["fields"] == {"requisition_items": 2}


@pytest.mark.parametrize("mode", ["merge", "replace"])
def test_talep_kolonsuz_belirsiz_urun_digerini_bozmaz(admin_client, db_path, mode):
    ilk = [_tk("T-1", "U1", "1", "01", "Bir"), _tk("T-1", "U1", "2", "02", "Iki"), _tk("T-1", "U2", "3", "02", "Iki")]
    _yukle(admin_client, ilk, TALEP_BASLIK + TESIS_BASLIK, TALEP_TESISLI_ESLEME, data_type="requisitions")
    j = _yukle(admin_client, [_tk("T-1", "U1", "1"), _tk("T-1", "U1", "2"), _tk("T-1", "U2", "3")], TALEP_BASLIK,
               TALEP_ESLEME, data_type="requisitions", mode=mode)
    assert _talep_kalemleri(db_path) == [("U1", 1, None), ("U1", 2, None), ("U2", 3, "02")]
    assert j["quality"]["tesis_kalem_eslesmedi"]["fields"] == {"requisition_items": 2}


@pytest.mark.parametrize("mode", ["merge", "replace"])
def test_talep_kolonsuz_tek_tesisli_urun_korunur_sayac_dogmaz(admin_client, db_path, mode):
    ilk = [_tk("T-1", "U1", "1", "01", "Bir"), _tk("T-1", "U2", "2", "02", "Iki")]
    _yukle(admin_client, ilk, TALEP_BASLIK + TESIS_BASLIK, TALEP_TESISLI_ESLEME, data_type="requisitions")
    j = _yukle(admin_client, [_tk("T-1", "U2", "2"), _tk("T-1", "U1", "1")], TALEP_BASLIK, TALEP_ESLEME,
               data_type="requisitions", mode=mode)
    assert _talep_kalemleri(db_path) == [("U2", 2, "02"), ("U1", 1, "01")]
    assert "tesis_kalem_eslesmedi" not in j["quality"]


@pytest.mark.parametrize("mode", ["merge", "replace"])
def test_talep_kolonsuz_yeni_kalem_tesis_devralmaz(admin_client, db_path, mode):
    _yukle(admin_client, [_tk("T-1", "U1", "1", "01", "Bir")], TALEP_BASLIK + TESIS_BASLIK, TALEP_TESISLI_ESLEME,
           data_type="requisitions")
    _yukle(admin_client, [_tk("T-1", "U1", "1"), _tk("T-1", "U9", "4")], TALEP_BASLIK, TALEP_ESLEME,
           data_type="requisitions", mode=mode)
    assert _talep_kalemleri(db_path) == [("U1", 1, "01"), ("U9", 4, None)]


@pytest.mark.parametrize("mode", ["merge", "replace"])
def test_talep_kolonsuz_urun_hucresi_bos_kalem_tesis_devralmaz(admin_client, db_path, mode):
    _yukle(admin_client, [_tk("T-1", "U1", "1", "01", "Bir")], TALEP_BASLIK + TESIS_BASLIK, TALEP_TESISLI_ESLEME,
           data_type="requisitions")
    _yukle(admin_client, [_tk("T-1", "", "4")], TALEP_BASLIK, TALEP_ESLEME, data_type="requisitions", mode=mode)
    assert _talep_kalemleri(db_path) == [(None, 4, None)]


@pytest.mark.parametrize("mode", ["merge", "replace"])
def test_talep_urun_eslenmemis_farkli_tesis_konumla_eslenmez(admin_client, db_path, mode):
    ilk = [_tk("T-1", "U1", "1", "01", "Bir"), _tk("T-1", "U2", "2", "02", "Iki")]
    _yukle(admin_client, ilk, TALEP_BASLIK + TESIS_BASLIK, TALEP_TESISLI_ESLEME, data_type="requisitions")
    j = _yukle(admin_client, [_tk("T-1", "U1", "1"), _tk("T-1", "U2", "2")], TALEP_BASLIK, TALEP_URUNSUZ_ESLEME,
               data_type="requisitions", mode=mode)
    assert [t for *_, t in _talep_kalemleri(db_path)] == [None, None]
    assert j["quality"]["tesis_kalem_eslesmedi"]["fields"] == {"requisition_items": 2}


@pytest.mark.parametrize("mode", ["merge", "replace"])
def test_talep_urun_eslenmemis_tek_tesis_sirayla_korunur(admin_client, db_path, mode):
    ilk = [_tk("T-1", "U1", "1", "01", "Bir"), _tk("T-1", "U2", "2", "01", "Bir")]
    _yukle(admin_client, ilk, TALEP_BASLIK + TESIS_BASLIK, TALEP_TESISLI_ESLEME, data_type="requisitions")
    j = _yukle(admin_client, [_tk("T-1", "U1", "1"), _tk("T-1", "U2", "2")], TALEP_BASLIK, TALEP_URUNSUZ_ESLEME,
               data_type="requisitions", mode=mode)
    assert [t for *_, t in _talep_kalemleri(db_path)] == ["01", "01"]
    assert "tesis_kalem_eslesmedi" not in j["quality"]
