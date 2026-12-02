"""Tur 13 T13C — şema sözleşmesi §1–§3, §5 (iç kayıt) + KAPI: sipariş no baştaki sıfır.
Uydurma veri; gerçek firma/ürün adı yok."""
import io
import json
import sqlite3

import openpyxl
import pytest

from app import database
from app.services.importer import durum_normalle

XLSX = "application/octet-stream"


from tests.test_firma_yetki_detektor import _firma_ver  # Tur 37-C: eski PUT /users/{id}/firmalar yerine profil düzenlemesi


def _xlsx(headers, rows) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    bio = io.BytesIO()
    wb.save(bio)
    return bio.getvalue()


def _yukle(c, headers, rows, mapping, data_type, *, mode="merge"):
    r = c.post("/api/import/apply", files={"file": ("uyd.xlsx", _xlsx(headers, rows), XLSX)},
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


# ─── Sipariş kalemi: termin / fatura / durum / kapanma (§1) ─────────────────────

SH = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Tutar", "Söz Verilen Teslim Tarihi",
      "Fatura Tutarı", "Fatura No", "Sipariş Durumu", "Kapanma/İptal Tarihi"]
SM = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "amount_excl_tax": 4,
      "termin_tarihi": 5, "fatura_tutari": 6, "fatura_no": 7, "siparis_durumu": 8, "kapanma_tarihi": 9}


def _kalemler(db_path):
    return _q(db_path, "SELECT po.order_no, oi.promised_date, oi.invoice_amount, oi.invoice_no, oi.line_status, "
                       "oi.closed_date, oi.extra FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                       "ORDER BY oi.id")


def test_kalem_alanlari_yazilir_ve_yeniden_yuklemede_guncellenir(admin_client, db_path):
    _yukle(admin_client, SH, [["S-1", "Z01", "Uyd Ted", "Uyd Vida", 100, "01.03.2026", 118.5, "F-001", "Açık", None],
                              ["S-2", "Z01", "Uyd Ted", "Uyd Pul", 50, "05.03.2026", None, None, "KAPANDI",
                               "10.03.2026"]], SM, "orders")
    assert _kalemler(db_path) == [("S-1", "2026-03-01", 118.5, "F-001", "acik", None, None),
                                  ("S-2", "2026-03-05", None, None, "kapandi", "2026-03-10", None)]
    # yeniden yükleme: dosya kalemin tek doğruluk kaynağı — değerler güncellenir, kalem ikilenmez
    _yukle(admin_client, SH, [["S-1", "Z01", "Uyd Ted", "Uyd Vida", 100, "02.03.2026", 120.0, "F-002", "iptal edildi",
                               "04.03.2026"]], SM, "orders")
    assert _kalemler(db_path) == [("S-2", "2026-03-05", None, None, "kapandi", "2026-03-10", None),
                                  ("S-1", "2026-03-02", 120.0, "F-002", "iptal", "2026-03-04", None)]
    # termin artık serbest alan DEĞİL
    assert _q(db_path, "SELECT COUNT(*) FROM field_registry WHERE key='termin_tarihi'") == [(0,)]


def test_taninmayan_durum_null_ham_deger_extrada_sayac(admin_client, db_path):
    j = _yukle(admin_client, SH, [["S-1", "Z01", "Uyd Ted", "Uyd Vida", 100, None, None, None, "Onay Bekliyor X", None],
                                  ["S-2", "Z01", "Uyd Ted", "Uyd Pul", 50, "tarih degil", None, None, "Kapalı", None]],
               SM, "orders")
    rows = _kalemler(db_path)
    assert rows[0][4] is None and json.loads(rows[0][6]) == {"siparis_durumu": "Onay Bekliyor X"}
    assert rows[1][4] == "kapandi" and rows[1][1] is None
    assert j["quality"]["unknown_status"]["fields"] == {"siparis_durumu": 1}
    assert j["quality"]["unknown_status"]["examples"][0]["value"] == "Onay Bekliyor X"
    assert j["quality"]["unparsed_date"]["fields"] == {"termin_tarihi": 1}


@pytest.mark.parametrize("ham,beklenen", [
    ("Açık", "acik"), ("ACIK", "acik"), ("open", "acik"), ("Kısmen Teslim", "acik"), ("Beklemede", "acik"),
    ("Kapandı", "kapandi"), ("KAPALI", "kapandi"), ("Tamamlandı", "kapandi"), ("closed", "kapandi"),
    ("İptal", "iptal"), ("IPTAL EDILDI", "iptal"), ("Cancelled", "iptal"), ("canceled", "iptal"),
    ("Onaylandı", None), ("xyz", None), ("", None), (None, None)])
def test_durum_normalizasyonu(ham, beklenen):
    assert durum_normalle(ham) == beklenen


def test_turkce_erp_basliklari_onerilir():
    from app.services.importer import suggest_mapping
    h = ["Sipariş No", "Termin", "Fatura Tutarı", "Fatura No", "Durum", "Kapanış Tarihi"]
    m = suggest_mapping(h, "orders")
    assert (m["termin_tarihi"], m["fatura_tutari"], m["fatura_no"], m["siparis_durumu"], m["kapanma_tarihi"]) == \
        (1, 2, 3, 4, 5)
    m = suggest_mapping(["Teslim Tarihi (Söz)", "İptal Tarihi", "Satır Durumu"], "orders")
    assert (m["termin_tarihi"], m["kapanma_tarihi"], m["siparis_durumu"]) == (0, 1, 2)
    # genel sözcük "durum" başka sözcükle birlikte kısmi öneri yapmaz; yalın "Teslim Tarihi" söz tarihi sayılmaz
    m = suggest_mapping(["Fazla Ödenen Durumu", "Teslim Tarihi"], "orders")
    assert m["siparis_durumu"] is None and m["termin_tarihi"] is None


# ─── Talep kalemleri (§3) ────────────────────────────────────────────────────────

TH = ["Talep No", "Firma Kodu", "Malzeme Kodu", "Malzeme Adı", "Miktar", "Birim", "Tarih"]
TM = {"req_no": 0, "company_code": 1, "product_code": 2, "product_name": 3, "quantity": 4, "unit": 5,
      "request_date": 6}


def test_uc_kalemli_talep_uc_kalem_yeniden_yuklemede_degisir(admin_client, db_path):
    j = _yukle(admin_client, TH, [["T-1", "Z01", "UK-1", "Uyd Vida", 10, "AD", "01.02.2026"],
                                  ["T-1", "Z01", "UK-2", "Uyd Pul", 20, "AD", "01.02.2026"],
                                  ["T-1", "Z01", "UK-3", "Uyd Somun", 30, "KG", "01.02.2026"],
                                  ["T-2", "Z01", "UK-1", "Uyd Vida", 5, "AD", "02.02.2026"]], TM, "requisitions")
    assert _q(db_path, "SELECT COUNT(*) FROM requisitions") == [(2,)]
    k = _q(db_path, "SELECT r.req_no, i.line_no, i.product_code, i.product_name, i.quantity, i.unit, "
                    "p.code FROM requisition_items i JOIN requisitions r ON r.id = i.requisition_id "
                    "LEFT JOIN products p ON p.id = i.product_id ORDER BY r.req_no, i.line_no")
    assert k == [("T-1", 1, "UK-1", "Uyd Vida", 10.0, "AD", "UK-1"), ("T-1", 2, "UK-2", "Uyd Pul", 20.0, "AD", "UK-2"),
                 ("T-1", 3, "UK-3", "Uyd Somun", 30.0, "KG", "UK-3"), ("T-2", 1, "UK-1", "Uyd Vida", 5.0, "AD", "UK-1")]
    assert (j["inserted"], j["updated"]) == (2, 0)      # 17I: sayaç tekil talep (eski satır başı: (2, 2))
    # yeniden yükleme: T-1 artık 2 kalem (dosya tek doğruluk kaynağı); dosyada olmayan T-2'ye dokunulmaz
    _yukle(admin_client, TH, [["T-1", "Z01", "UK-2", "Uyd Pul", 25, "AD", "01.02.2026"],
                              ["T-1", "Z01", "UK-4", "Uyd Kelepce", 1, "AD", "01.02.2026"]], TM, "requisitions")
    assert _q(db_path, "SELECT r.req_no, i.line_no, i.product_code, i.quantity FROM requisition_items i "
                       "JOIN requisitions r ON r.id = i.requisition_id ORDER BY r.req_no, i.line_no") == \
        [("T-1", 1, "UK-2", 25.0), ("T-1", 2, "UK-4", 1.0), ("T-2", 1, "UK-1", 5.0)]


def test_siparis_detayi_talep_kalemlerini_listeler(admin_client, db_path):
    _yukle(admin_client, TH, [["T-1", "Z01", "UK-1", "Uyd Vida", 10, "AD", "01.02.2026"],
                              ["T-1", "Z01", "UK-2", "Uyd Pul", 20, "AD", "01.02.2026"]], TM, "requisitions")
    _yukle(admin_client, ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Talep No"],
           [["S-1", "Z01", "Uyd Ted", "Uyd Vida", "T-1"]],
           {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "req_no": 4}, "orders")
    oid = _q(db_path, "SELECT id FROM purchase_orders")[0][0]
    p = admin_client.get(f"/api/orders/{oid}/process").json()
    assert [(r["req_no"], r["line_no"], r["product_name"], r["quantity"]) for r in p["linked_requisitions"]] == \
        [("T-1", 1, "Uyd Vida", 10.0), ("T-1", 2, "Uyd Pul", 20.0)]


def test_talep_replace_modu_kalemleri_de_siler(admin_client, db_path):
    _yukle(admin_client, TH, [["T-1", "Z01", "UK-1", "Uyd Vida", 10, "AD", None],
                              ["T-1", "Z01", "UK-2", "Uyd Pul", 20, "AD", None]], TM, "requisitions")
    _yukle(admin_client, TH, [["T-9", "Z01", "UK-1", "Uyd Vida", 1, "AD", None]], TM, "requisitions", mode="replace")
    assert _q(db_path, "SELECT r.req_no, i.line_no FROM requisition_items i JOIN requisitions r "
                       "ON r.id = i.requisition_id") == [("T-9", 1)]
    assert _q(db_path, "SELECT COUNT(*) FROM requisition_items WHERE requisition_id NOT IN "
                       "(SELECT id FROM requisitions)") == [(0,)]


# ─── Teklif: kod / VKN bağı (§2) ─────────────────────────────────────────────────

QH = ["Dahili Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Fiyat", "Malzeme Kodu", "Tedarikçi VKN"]
QM = {"internal_req_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "price": 4, "product_code": 5,
      "supplier_vkn": 6}


def test_teklif_kod_ve_vkn_ile_baglanir_ad_yazimi_farkli_olsa_da(admin_client, db_path):
    _yukle(admin_client, ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "VKN", "Malzeme Kodu", "Malzeme Adı"],
           [["S-1", "Z01", "Uyd Tedarik Ltd", "1112223305", "UK-7", "Uyd Vida M6"]],
           {"order_no": 0, "company_code": 1, "supplier_name": 2, "supplier_vkn": 3, "product_code": 4,
            "product_name": 5}, "orders")
    sid, pid = _q(db_path, "SELECT supplier_id, product_id FROM purchase_orders po JOIN order_items oi "
                           "ON oi.order_id = po.id")[0]
    rows = [["D-1", "Z01", "BAMBASKA YAZIM AS", "vida m6 (teklif adı)", 9.5, "UK-7", "1112223305"]]
    _yukle(admin_client, QH, rows, QM, "quotes")
    assert _q(db_path, "SELECT supplier_id, product_id, product_code, supplier_vkn FROM quotes") == \
        [(sid, pid, "UK-7", "1112223305")]
    assert _q(db_path, "SELECT COUNT(*) FROM suppliers") == [(1,)] and _q(db_path, "SELECT COUNT(*) FROM products") == [(1,)]
    # yeniden yükleme: grup aynı (ikilenme yok)
    j = _yukle(admin_client, QH, rows, QM, "quotes")
    assert _q(db_path, "SELECT COUNT(*) FROM quotes") == [(1,)] and j["inserted"] == 0


def test_teklif_vkn_bos_tedarikciyi_doldurur_dolu_uzerine_yazmaz(admin_client, db_path):
    _yukle(admin_client, QH, [["D-1", "Z01", "Uyd Ted", "Uyd Vida", 1, None, None]], QM, "quotes")
    j = _yukle(admin_client, QH, [["D-2", "Z01", "Uyd Ted", "Uyd Vida", 1, None, "5556667700"]], QM, "quotes")
    assert _q(db_path, "SELECT vkn FROM suppliers") == [("5556667700",)] and j["tedarikci_doldurulan"] == 1
    j = _yukle(admin_client, QH, [["D-3", "Z01", "Uyd Ted", "Uyd Vida", 1, None, None]], QM, "quotes")
    assert _q(db_path, "SELECT vkn FROM suppliers") == [("5556667700",)]


def test_teklif_kodsuz_eski_urune_kodla_baglanir(admin_client, db_path):
    """Eski teklif yüklemesi ürünü yalnız adla açtı; kodlu teklif dosyası aynı ürünü ikinci kez açmaz."""
    _yukle(admin_client, QH, [["D-1", "Z01", "Uyd Ted", "Uyd Vida", 1, None, None]], QM, "quotes")
    _yukle(admin_client, QH, [["D-1", "Z01", "Uyd Ted", "Uyd Vida", 1, "UK-1", None]], QM, "quotes")
    assert _q(db_path, "SELECT COUNT(*) FROM products") == [(1,)]
    assert _q(db_path, "SELECT COUNT(*) FROM quotes") == [(1,)]


# ─── KAPI: sipariş no baştaki sıfır (T13A sapma 1 geri alındı) ───────────────────

OH = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Tutar"]
OM = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "amount_excl_tax": 4}


def test_siparis_no_sifirli_ayni_tedarikci_guncellenir(admin_client, db_path):
    _yukle(admin_client, OH, [["0000000020", "Z01", "Uyd Ted A", "Uyd Vida", 100]], OM, "orders")
    j = _yukle(admin_client, OH, [[20, "Z01", "UYD TED A.", "Uyd Vida", 150]], OM, "orders")
    assert _q(db_path, "SELECT order_no FROM purchase_orders") == [("0000000020",)]
    assert _q(db_path, "SELECT amount_excl_tax FROM order_items") == [(150.0,)]
    assert (j["updated"], j["numara_cakismasi"]) == (1, 0)


def test_siparis_no_sifirli_farkli_tedarikci_cakisma_veri_degismez(admin_client, db_path):
    _yukle(admin_client, OH, [["0000000020", "Z01", "Uyd Ted A", "Uyd Vida", 100]], OM, "orders")
    once = _q(db_path, "SELECT * FROM order_items"), _q(db_path, "SELECT * FROM purchase_orders")
    j = _yukle(admin_client, OH, [["20", "Z01", "Uyd Ted B", "Uyd Pul", 999]], OM, "orders")
    assert (_q(db_path, "SELECT * FROM order_items"), _q(db_path, "SELECT * FROM purchase_orders")) == once
    assert j["numara_cakismasi"] == 1 and j["skipped"] == 1 and j["inserted"] == 0
    assert j["quality"]["numara_cakismasi"]["fields"] == {"order_no": 1}
    assert "0000000020" in j["quality"]["numara_cakismasi"]["examples"][0]["value"]
    assert _q(db_path, "SELECT COUNT(*) FROM suppliers") == [(1,)]      # reddedilen satır iz bırakmaz


def test_siparis_no_birebir_eslesme_once(admin_client, db_path):
    """İki yazım da varsa ("0020" ve "20") dosyadaki "20" birebir kendi kaydına gider — tedarikçi farklı olsa da."""
    _yukle(admin_client, OH, [["0020", "Z01", "Uyd Ted A", "Uyd Vida", 1]], OM, "orders")
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO suppliers(name) VALUES('Uyd Ted B')")
    c.execute("INSERT INTO purchase_orders(order_no, company_id, supplier_id, source) "
              "SELECT '20', company_id, (SELECT id FROM suppliers WHERE name='Uyd Ted B'), 'SA' FROM purchase_orders")
    database.anahtar_tamamla(c)   # T13K: ham SQL satırı göçteki gibi işaretlenir ("20" anahtarı 0020'nin → NULL + çakışma)
    c.commit()
    c.close()
    j = _yukle(admin_client, OH, [["20", "Z01", "Uyd Ted B", "Uyd Pul", 7]], OM, "orders")
    assert j["numara_cakismasi"] == 0 and j["updated"] == 1
    assert _q(db_path, "SELECT po.order_no, oi.amount_excl_tax FROM order_items oi JOIN purchase_orders po "
                       "ON po.id = oi.order_id ORDER BY po.order_no") == [("0020", 1.0), ("20", 7.0)]


# ─── Göç (§1–§3) ─────────────────────────────────────────────────────────────────

def _tur12_db(db_path):
    """Tur 12 şeması: SCHEMA + o güne kadarki göç sütunları; Tur 13 sütunları/tablosu YOK."""
    c = sqlite3.connect(db_path)
    c.executescript(database.SCHEMA)
    for t in database.EXTRA_TABLES:
        c.execute(f"ALTER TABLE {t} ADD COLUMN extra TEXT")
    for t in database.KAYNAK_DAMGALI_TABLOLAR:
        c.execute(f"ALTER TABLE {t} ADD COLUMN import_run_id INTEGER")
    c.execute(database.FIELD_REGISTRY_SQL)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1, 'Z01', 'Uyd Firma'), (2, 'Z02', 'Uyd Firma 2')")
    c.execute("INSERT INTO suppliers(id, name) VALUES(1, 'Uyd Ted')")
    c.execute("INSERT INTO products(id, code, name) VALUES(1, 'UK-1', 'Uyd Vida'), (2, 'UK-2', 'Uyd Pul')")
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id) VALUES(1, 'S-1', 1, 1)")
    c.execute("INSERT INTO order_items(id, order_id, product_id, quantity, extra) VALUES "
              "(1, 1, 1, 2, '{\"termin_tarihi\": \"2026-03-01\", \"masraf\": \"MM-1\"}'),"
              "(2, 1, 2, 3, '{\"termin_tarihi\": \"acil\"}'),"
              "(3, 1, 2, 4, NULL)")
    c.execute("INSERT INTO field_registry(key, label, entity, source) VALUES "
              "('termin_tarihi', 'Termin Tarihi', 'order_items', 'taninan'), ('masraf', 'Masraf', 'order_items', 'serbest')")
    c.execute("INSERT INTO quotes(id, internal_req_no, company_id, supplier_id, product_id, price, extra) VALUES "
              "(1, 'D-1', 1, 1, 1, 9.5, '{\"malzeme_kodu\": \"UK-1\", \"vkn\": \"1112223334\", \"not\": \"n\"}')")
    c.execute("INSERT INTO requisitions(id, req_no, company_id, product_id, quantity, unit) VALUES "
              "(1, 'T-1', 1, 1, 10, 'AD'), (2, 'T-2', 2, 2, 5, 'KG'), (3, 'T-3', 1, NULL, NULL, NULL)")
    c.commit()
    return c


def test_goc_eski_db_veri_kaybi_yok_ve_idempotent(db_path):
    c = _tur12_db(db_path)
    tablolar = ("purchase_orders", "order_items", "quotes", "requisitions", "products", "suppliers", "companies")
    eski_sutun = {t: [r[1] for r in c.execute(f"PRAGMA table_info({t})")] for t in tablolar}
    eski = {t: c.execute(f"SELECT {', '.join(c_ for c_ in eski_sutun[t] if c_ != 'extra')} FROM {t}").fetchall()
            for t in tablolar}
    c.close()
    database.init_db()
    c = sqlite3.connect(db_path)
    for t in tablolar:          # eski sütunların değeri aynı (extra hariç — taşıma aşağıda)
        assert c.execute(f"SELECT {', '.join(c_ for c_ in eski_sutun[t] if c_ != 'extra')} FROM {t}").fetchall() \
            == eski[t], t
    assert c.execute("SELECT id, promised_date, extra FROM order_items ORDER BY id").fetchall() == [
        (1, "2026-03-01", '{"masraf": "MM-1"}'),          # taşındı, diğer anahtar kaldı
        (2, None, '{"termin_tarihi": "acil"}'),           # geçersiz: taşınmadı, kaybolmadı
        (3, None, None)]
    assert c.execute("SELECT product_code, supplier_vkn, extra FROM quotes").fetchall() == \
        [("UK-1", "1112223334", '{"not": "n"}')]
    assert c.execute("SELECT requisition_id, line_no, product_code, product_name, product_id, quantity, unit "
                     "FROM requisition_items ORDER BY requisition_id").fetchall() == [
        (1, 1, "UK-1", "Uyd Vida", 1, 10.0, "AD"), (2, 1, "UK-2", "Uyd Pul", 2, 5.0, "KG"),
        (3, 1, None, None, None, None, None)]
    kalite = json.loads(c.execute("SELECT value FROM settings WHERE key='goc_t13_kalite'").fetchone()[0])
    assert kalite["gecersiz"] == {"order_items.termin_tarihi": 1} and kalite["talep_kalemi"] == 3
    # termin_tarihi kaydı hâlâ duruyor: 1 satırda (geçersiz) extra'da değeri var — bayat değil
    assert c.execute("SELECT key FROM field_registry ORDER BY key").fetchall() == [("masraf",), ("termin_tarihi",)]
    sema1 = sorted(r[0] or "" for r in c.execute("SELECT sql FROM sqlite_master"))
    veri1 = {t: c.execute(f"SELECT * FROM {t}").fetchall() for t in tablolar + ("requisition_items",)}
    c.close()
    database.init_db()                                   # ikinci koşu: aynı şema, aynı veri
    c = sqlite3.connect(db_path)
    assert sorted(r[0] or "" for r in c.execute("SELECT sql FROM sqlite_master")) == sema1
    assert {t: c.execute(f"SELECT * FROM {t}").fetchall() for t in tablolar + ("requisition_items",)} == veri1
    assert database.goc_t13(c)["talep_kalemi"] == 0 and database.goc_t13(c)["tasinan"] == {}
    c.close()


# ─── Firma yetkisi: talep kalemi gölge görünümü ──────────────────────────────────

def test_firma_yetkisi_talep_kalemini_de_suzer(db_path):
    _tur12_db(db_path).close()
    database.init_db()
    c = sqlite3.connect(db_path)
    for sql in database.firma_gorunumleri_sql({1}):
        c.execute(sql)
    assert c.execute("SELECT requisition_id FROM requisition_items ORDER BY requisition_id").fetchall() == [(1,), (3,)]
    # ürün 2 yalnız firma 2'nin talep kaleminde + firma 1'in sipariş kaleminde; firma 1 kalemi olmayan ürün görünmez
    c.execute("DELETE FROM main.order_items WHERE product_id=2")
    assert c.execute("SELECT id FROM products ORDER BY id").fetchall() == [(1,)]
    c.close()
    c = sqlite3.connect(db_path)
    # Tur 49-Y2 (karar C): sipariş tipi talepte yok → kural talebe girmez (talep kalemi görünür); tabloyu kapatan
    # (doğrulanamayan) alan kuralı talebi ve kalemini kapatır (fail-closed)
    for sql in database.firma_gorunumleri_sql(None, (("evrak_tipi", ("X",)),)):
        c.execute(sql)
    assert c.execute("SELECT COUNT(*) FROM requisition_items").fetchone()[0] == \
        c.execute("SELECT COUNT(*) FROM main.requisition_items").fetchone()[0] > 0
    c.close()
    c = sqlite3.connect(db_path)
    for sql in database.firma_gorunumleri_sql(None, (("eski alan!", ("X",)),)):
        c.execute(sql)
    assert c.execute("SELECT COUNT(*) FROM requisition_items").fetchone()[0] == 0
    c.close()


def test_firma_yetkisi_api_siparis_detayi_baska_firmanin_talep_kalemini_gostermez(admin_client, db_path):
    """Firma 2'de aynı talep no'lu talep kalemi, firma 1 siparişinin detayına sızmaz.
    T13F ş3: YALNIZ firma 1'e yetkili izleyiciyle koşar (admin tüm firmaları görür → gölge görünümü ölçmezdi).
    Sipariş detayı uç sorgusu kendi firma JOIN'iyle de süzer; talep kalemi gölge görünümü (database.py
    `CREATE TEMP VIEW requisition_items`) yalnız bu JOIN'le ölçülemez. Bu yüzden aynı kimlik doğrulama + firma kapsamı
    bağımlılıklarıyla (`main._auth`) test süresince açılan salt-okur uç, izleyicinin istek bağlantısında görünen talep
    kalemlerini döker — görünüm kaldırılırsa (mutasyon, RAPOR-T13F) firma 2'nin kalemi görünür → KIRMIZI."""
    from fastapi import APIRouter
    from fastapi.testclient import TestClient
    from app.main import app, _auth
    _yukle(admin_client, TH, [["T-1", "Z01", "UK-1", "Uyd Vida", 10, "AD", None],
                              ["T-1", "Z02", "UK-9", "Uyd Gizli", 99, "AD", None]], TM, "requisitions")
    _yukle(admin_client, ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Talep No"],
           [["S-1", "Z01", "Uyd Ted", "Uyd Vida", "T-1"]],
           {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "req_no": 4}, "orders")
    oid = _q(db_path, "SELECT id FROM purchase_orders")[0][0]
    z01 = _q(db_path, "SELECT id FROM companies WHERE code='Z01'")[0][0]
    r = admin_client.post("/api/auth/users", json={"username": "izle_z01", "password": "Gecici-1234", "role": "viewer"})
    assert r.status_code == 200, r.text
    uid = next(u["id"] for u in admin_client.get("/api/auth/users").json() if u["username"] == "izle_z01")
    _firma_ver(admin_client, uid, [z01], tum=False)
    izleyici = TestClient(app)
    assert izleyici.post("/api/auth/login", json={"username": "izle_z01", "password": "Gecici-1234"}).status_code == 200
    assert izleyici.post("/api/auth/change-password", json={"old_password": "Gecici-1234",
                                                            "new_password": "Izleyici-Z01-2026"}).status_code == 200

    p = izleyici.get(f"/api/orders/{oid}/process")
    assert p.status_code == 200, p.text
    assert [r["product_name"] for r in p.json()["linked_requisitions"]] == ["Uyd Vida"]

    olcum = APIRouter()

    @olcum.get("/talep-kalemleri")
    def _gorunen_talep_kalemleri():
        return [x[0] for x in database.get_db().execute(
            "SELECT product_name FROM requisition_items ORDER BY product_name").fetchall()]

    once = list(app.router.routes)
    app.include_router(olcum, prefix="/api/_t13f_olcum", dependencies=_auth)
    yeni = [r for r in app.router.routes if r not in once]
    app.router.routes[:] = yeni + once        # SPA yakalayıcı rotadan ÖNCE eşleşsin
    # Tur 32-A: ekran kapısı eşlemesiz ucu kapalı tutar (fail-closed) — ölçüm ucu ortak veri ucu olarak eşlenir
    from app import yetki_profili as YP
    YP.ESLEME["GET /api/_t13f_olcum/talep-kalemleri"] = YP.ORTAK
    try:
        assert izleyici.get("/api/_t13f_olcum/talep-kalemleri").json() == ["Uyd Vida"]
        assert sorted(admin_client.get("/api/_t13f_olcum/talep-kalemleri").json()) == ["Uyd Gizli", "Uyd Vida"]
    finally:
        app.router.routes[:] = once
        YP.ESLEME.pop("GET /api/_t13f_olcum/talep-kalemleri", None)


# ─── Veri silme: talep kalemleri de silinir (KAPI notu) ──────────────────────────

@pytest.mark.parametrize("kapsam", [{"islem": "sil", "turler": ["talep"]}, {"islem": "sifirla"}])
def test_veri_silme_talep_kalemlerini_de_siler(admin_client, db_path, kapsam):
    # Tur 14F: eski yedeksiz DELETE /data/{hedef} kalktı; talep kalemleri şemadan (FK CASCADE) türetilir
    _yukle(admin_client, TH, [["T-1", "Z01", "UK-1", "Uyd Vida", 10, "AD", None],
                              ["T-1", "Z01", "UK-2", "Uyd Pul", 20, "AD", None]], TM, "requisitions")
    assert _q(db_path, "SELECT COUNT(*) FROM requisition_items") == [(2,)]
    s = admin_client.post("/api/settings/veri/sayim", json=kapsam).json()
    assert {x["tablo"]: x["satir"] for x in s["tablolar"]}["requisition_items"] == 2
    r = admin_client.post("/api/settings/veri/uygula", json=dict(kapsam, onay=s["onay_metni"], beklenen_toplam=s["toplam"],
                                                                 beklenen_geri_donen=s["toplam_geri_donen"]))
    assert r.status_code == 200, r.text
    assert _q(db_path, "SELECT COUNT(*) FROM requisition_items") == [(0,)]
    assert _q(db_path, "SELECT COUNT(*) FROM requisitions") == [(0,)]


# ─── Yeniden eşleme: talep kalemleri yeni yapıya uyar ───────────────────────────

def test_yeniden_esleme_talep_kalemlerini_ikilemeden_yeniden_yazar(admin_client, db_path):
    rows = [["T-1", "Z01", "UK-1", "Uyd Vida", 10, "AD", None], ["T-1", "Z01", "UK-2", "Uyd Pul", 20, "KG", None]]
    eski = {"req_no": 0, "company_code": 1, "product_code": 2, "product_name": 3, "quantity": 4}
    j = _yukle(admin_client, TH, rows, eski, "requisitions")
    assert _q(db_path, "SELECT line_no, unit FROM requisition_items ORDER BY line_no") == [(1, None), (2, None)]
    s = admin_client.post(f"/api/import/runs/{j['import_run_id']}/yeniden-esle",
                          json={"mapping": dict(eski, unit=5), "dry_run": True})
    assert s.status_code == 200, s.text
    y = s.json()["yeniden_esleme"]
    assert y["talep_kalem_sayisi"] == {"once": 2, "sonra": 2}
    assert [(f["tablo"], f["alan"], f["dolacak"]) for f in y["fark"]] == [("requisition_items", "unit", 2),
                                                                          ("requisitions", "unit", 1)]
    s = admin_client.post(f"/api/import/runs/{j['import_run_id']}/yeniden-esle",
                          json={"mapping": dict(eski, unit=5), "dry_run": False})
    assert s.status_code == 200, s.text
    assert _q(db_path, "SELECT line_no, product_code, unit FROM requisition_items ORDER BY line_no") == \
        [(1, "UK-1", "AD"), (2, "UK-2", "KG")]
