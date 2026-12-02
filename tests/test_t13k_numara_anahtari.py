"""T13K — kalıcı numara anahtarı: veritabanı düzeyinde tekillik (SEMA-SOZLESMESI §6; KAPI kararı PLAN-TUR14 "T13K").
order_key / req_key / cari_key UNIQUE (firma iç kimliği [+ kaynak]); bağlantı anahtarları dizinli, tekil değil.
Göç: aynı anahtara düşen mevcut kayıtlardan en küçük kimlikli anahtarı alır, diğerleri NULL + anahtar_cakisma=1 —
kayıt SİLİNMEZ/BİRLEŞMEZ. Veri UYDURMA; gerçek firma/ürün adı yok."""
import io
import json
import os
import sqlite3

import openpyxl
import pytest

from app import database
from app.services import birlestir as B
from app.services import yeniden_esleme as ye

XLSX = "application/octet-stream"
PAROLA = "Test-Sifre-2026"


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


# ─── Göç: sütun + dizin + doldurma, çakışma NULL + işaret, idempotent ─────────────────────────────────────────

def _eski_db(db_path):
    """T13K öncesi veritabanı: anahtar sütunu yok; aynı firmada yazımı farklı ama anahtarı aynı numaralar var."""
    c = sqlite3.connect(db_path)
    c.executescript(database.SCHEMA)
    x = c.execute
    x("INSERT INTO companies(id, code, name) VALUES(1,'Z01','Uyd Firma A'),(2,'Z02','Uyd Firma B')")
    po = "INSERT INTO purchase_orders(id, order_no, company_id, source, rfq_no, internal_req_no) VALUES(?,?,?,?,?,?)"
    for r in ((1, '00123', 1, 'SA', 'rfq 9', None), (2, '123', 1, 'SA', None, 'ir-1'),   # 2 → 1'in anahtarına düşer
              (3, '123', 1, 'SD', None, None),      # T16B: eski SD, aynı firma+numara SA'da var → çevrilmez, işaretli
              (4, '123', 2, 'SA', None, None),      # başka firma: ayrı
              (5, ' 123 ', 1, 'SA', None, None)):   # üçüncü yazım: o da çakışır
        x(po, r)
    x("ALTER TABLE order_items ADD COLUMN invoice_no TEXT")      # Tur 13 veritabanı (goc_t13 sütunu)
    x("INSERT INTO order_items(order_id, req_no, invoice_no) VALUES(1,'t-01','F 7'),(2,NULL,NULL)")
    x("INSERT INTO requisitions(id, req_no, company_id) VALUES(1,'T-1',1),(2,'t-1',1),(3,'T-1',2)")
    x("INSERT INTO ledger_balances(id, cari_code, company_id) VALUES(1,'C 10',1),(2,'c10',1),(3,'C10',NULL),"
      "(4,'c 10',NULL)")
    x("INSERT INTO quotes(id, rfq_no, internal_req_no, company_id) VALUES(1,'r-5','00IR7',1)")
    c.commit()
    return c


def test_goc_anahtar_doldurur_cakisani_isaretler_silmez_ve_idempotent(db_path):
    c = _eski_db(db_path)
    sayi_once = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                 for t in ("purchase_orders", "requisitions", "ledger_balances", "quotes", "order_items")}
    c.close()
    database.init_db()
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT id, order_key, anahtar_cakisma FROM purchase_orders ORDER BY id").fetchall() == [
        (1, "123", 0), (2, None, 1), (3, None, 1), (4, "123", 0), (5, None, 1)]
    assert c.execute("SELECT id, req_key, anahtar_cakisma FROM requisitions ORDER BY id").fetchall() == [
        (1, "T-1", 0), (2, None, 1), (3, "T-1", 0)]
    # firması boş cari tekillik dışı (SQLite de NULL'ları eşit saymaz): ikisi de anahtar alır, işaret yok
    assert c.execute("SELECT id, cari_key, anahtar_cakisma FROM ledger_balances ORDER BY id").fetchall() == [
        (1, "C10", 0), (2, None, 1), (3, "C10", 0), (4, "C10", 0)]
    assert c.execute("SELECT rfq_key, internal_req_key FROM purchase_orders WHERE id IN (1,2) ORDER BY id").fetchall() \
        == [("RFQ9", None), (None, "İR-1")]
    assert c.execute("SELECT req_key, invoice_key FROM order_items ORDER BY id").fetchall() == [("T-01", "F7"), (None, None)]
    assert c.execute("SELECT rfq_key, internal_req_key FROM quotes").fetchall() == [("R-5", "00IR7")]
    # hiçbir kayıt silinmedi / birleşmedi; ham numara aynen duruyor
    assert {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in sayi_once} == sayi_once
    assert c.execute("SELECT order_no FROM purchase_orders WHERE id=5").fetchone() == (" 123 ",)
    ayar = json.loads(c.execute("SELECT value FROM settings WHERE key='anahtar_cakisma'").fetchone()[0])
    assert ayar == {"toplam": 5, "tablolar": {"purchase_orders": 3, "requisitions": 1, "ledger_balances": 1}}
    ilk_sema = sorted(r[0] or "" for r in c.execute("SELECT sql FROM sqlite_master"))
    ilk_veri = {t: c.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall() for t in (*sayi_once, "settings")}
    assert database.anahtar_tamamla(c) == 5
    c.commit()
    c.close()
    database.init_db()                                        # ikinci açılış: hiçbir şey değişmez
    c = sqlite3.connect(db_path)
    assert sorted(r[0] or "" for r in c.execute("SELECT sql FROM sqlite_master")) == ilk_sema
    assert {t: c.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall() for t in ilk_veri} == ilk_veri
    c.close()


def test_cakismali_kaydin_sahibi_silinince_anahtari_alir(db_path):
    _eski_db(db_path).close()
    database.init_db()
    c = sqlite3.connect(db_path)
    c.execute("DELETE FROM order_items WHERE order_id=1")
    c.execute("DELETE FROM purchase_orders WHERE id=1")
    assert database.anahtar_tamamla(c) == 4            # 5 ve eski SD 3 hâlâ 2'nin anahtarına düşer (T16B: SA önce)
    assert c.execute("SELECT id, order_key, anahtar_cakisma FROM purchase_orders WHERE id IN (2,5) ORDER BY id"
                     ).fetchall() == [(2, "123", 0), (5, None, 1)]
    assert c.execute("SELECT source, order_key, anahtar_cakisma FROM purchase_orders WHERE id=3").fetchone() == (
        "SD", None, 1)
    c.close()


def test_temiz_veritabaninda_cakisma_ayari_yazilmaz(db_path):
    database.init_db()
    assert _q(db_path, "SELECT value FROM settings WHERE key='anahtar_cakisma'") == []


# ─── Tekillik VERİTABANI düzeyinde (doğrudan SQL) ───────────────────────────────────────────────────────────

def test_unique_dogrudan_sql_ile_engeller(db_path):
    database.init_db()
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1,'Z01','Uyd A'),(2,'Z02','Uyd B')")
    po = "INSERT INTO purchase_orders(order_no, company_id, source, order_key) VALUES(?,?,?,?)"
    c.execute(po, ("00123", 1, "SA", "123"))
    with pytest.raises(sqlite3.IntegrityError, match="order_key"):
        c.execute(po, ("123", 1, "SA", "123"))
    c.execute(po, ("123", 1, "SD", "123"))             # başka kaynak
    c.execute(po, ("123", 2, "SA", "123"))             # başka firma
    c.execute(po, ("0123", 1, "SA", None))             # anahtarsız (çakışma işaretli) satırlar çoğalabilir
    c.execute(po, ("  123", 1, "SA", None))
    with pytest.raises(sqlite3.IntegrityError, match="order_key"):
        c.execute("UPDATE purchase_orders SET order_key='123' WHERE order_no='0123'")
    c.execute("INSERT INTO requisitions(req_no, company_id, req_key) VALUES('T-1',1,'T-1')")
    with pytest.raises(sqlite3.IntegrityError, match="req_key"):
        c.execute("INSERT INTO requisitions(req_no, company_id, req_key) VALUES('t-1',1,'T-1')")
    c.execute("INSERT INTO ledger_balances(cari_code, company_id, cari_key) VALUES('C 1',1,'C1')")
    with pytest.raises(sqlite3.IntegrityError, match="cari_key"):
        c.execute("INSERT INTO ledger_balances(cari_code, company_id, cari_key) VALUES('c1',1,'C1')")
    # bağlantı anahtarları tekil DEĞİL
    c.execute("INSERT INTO quotes(rfq_key, internal_req_key, company_id) VALUES('R1','I1',1),('R1','I1',1)")
    uniq = {r[1] for t in ("order_items", "quotes") for r in c.execute(f"PRAGMA index_list({t})") if r[2]}
    assert not uniq
    c.close()


# ─── İçe aktarma: anahtar yazımı + tekillik ihlali sessiz değil ─────────────────────────────────────────────

OH = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Tutar", "Talep No", "Fatura No", "Teklif No",
      "Dahili Sipariş No"]
OM = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "amount_excl_tax": 4, "req_no": 5,
      "fatura_no": 6, "rfq_no": 7, "internal_req_no": 8}


def test_importer_her_yazimda_anahtar_doldurur(admin_client, db_path):
    _yukle(admin_client, OH, [["s 0001", "Z01", "Uyd Ted", "Uyd Vida", 10, "t-9", "f 1", "r 2", "ir 3"]], OM,
           "orders")
    assert _q(db_path, "SELECT order_no, order_key, rfq_key, internal_req_key, anahtar_cakisma FROM purchase_orders"
              ) == [("s 0001", "S0001", "R2", "İR3", 0)]
    assert _q(db_path, "SELECT req_key, invoice_key FROM order_items") == [("T-9", "F1")]
    # güncelleme: bağlantı numarası değişince anahtarı da değişir; kimlik anahtarı aynı kalır
    j = _yukle(admin_client, OH, [["s 0001", "Z01", "Uyd Ted", "Uyd Vida", 10, "t-10", None, "r 5", "ir 3"]], OM,
               "orders")
    assert j["updated"] == 1
    assert _q(db_path, "SELECT order_key, rfq_key FROM purchase_orders") == [("S0001", "R5")]
    assert _q(db_path, "SELECT req_key, invoice_key FROM order_items") == [("T-10", None)]

    _yukle(admin_client, ["Talep No", "Firma Kodu", "Malzeme Adı", "Miktar"], [["tl 07", "Z01", "Uyd Vida", 2]],
           {"req_no": 0, "company_code": 1, "product_name": 2, "quantity": 3}, "requisitions")
    assert _q(db_path, "SELECT req_no, req_key FROM requisitions") == [("tl 07", "TL07")]
    _yukle(admin_client, ["Cari Kod", "Firma Kodu", "Tedarikçi Adı", "Bakiye"], [["c-0 1", "Z01", "Uyd Ted", 5]],
           {"cari_code": 0, "company_code": 1, "supplier_name": 2, "balance": 3}, "ledger")
    assert _q(db_path, "SELECT cari_code, cari_key FROM ledger_balances") == [("c-0 1", "C-01")]
    _yukle(admin_client, ["Dahili Sipariş No", "Teklif No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Fiyat"],
           [["ir 3", "r 2", "Z01", "Uyd Ted", "Uyd Vida", 9.5]],
           {"internal_req_no": 0, "rfq_no": 1, "company_code": 2, "supplier_name": 3, "product_name": 4, "price": 5},
           "quotes")
    assert _q(db_path, "SELECT rfq_key, internal_req_key FROM quotes") == [("R2", "İR3")]


@pytest.mark.anahtarsiz      # T15A kancası kapalı: anahtarsız satırı importer güncellemesi doldurmalı
def test_ham_sql_anahtarsiz_satir_guncellenince_anahtar_alir(admin_client, db_path):
    admin_client.get("/api/auth/me")
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1,'Z01','Uyd A')")
    c.execute("INSERT INTO purchase_orders(order_no, company_id, source) VALUES('S-5',1,'SA'),('S-6',1,'SA')")
    c.commit()
    c.close()
    j = _yukle(admin_client, OH[:5], [["S-5", "Z01", "Uyd Ted", "Uyd Vida", 1]], {k: OM[k] for k in list(OM)[:5]},
               "orders")
    assert j["updated"] == 1 and j["numara_cakismasi"] == 0
    assert _q(db_path, "SELECT order_no, order_key FROM purchase_orders ORDER BY id") == [("S-5", "S-5"), ("S-6", None)]


@pytest.mark.anahtarsiz      # T15A kancası kapalı: ham SQL satırı anahtarsız kalmalı (ihlal senaryosu)
def test_unique_ihlali_satiri_reddeder_ve_numara_cakismasi_sayar(admin_client, db_path):
    """Ham SQL ile (göç/anahtar_tamamla GÖRMEDEN) aynı anahtarda ikinci kayıt: birebir eşleşen güncelleme anahtarı
    yazamaz → veritabanı reddeder → satır yazılmaz, hata değil numara çakışması olarak sayılır (sessiz değil)."""
    _yukle(admin_client, OH[:5], [["0020", "Z01", "Uyd Ted A", "Uyd Vida", 1]], {k: OM[k] for k in list(OM)[:5]},
           "orders")
    _yukle(admin_client, ["Talep No", "Firma Kodu", "Malzeme Adı", "Miktar"], [["T-01", "Z01", "Uyd Vida", 2]],
           {"req_no": 0, "company_code": 1, "product_name": 2, "quantity": 3}, "requisitions")
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO purchase_orders(order_no, company_id, supplier_id, source) "
              "SELECT '20', company_id, supplier_id, 'SA' FROM purchase_orders")
    c.execute("INSERT INTO requisitions(req_no, company_id) SELECT 't-01', company_id FROM requisitions")
    c.commit()
    c.close()
    j = _yukle(admin_client, OH[:5], [["20", "Z01", "Uyd Ted A", "Uyd Pul", 7]], {k: OM[k] for k in list(OM)[:5]},
               "orders")
    assert j["numara_cakismasi"] == 1 and j["updated"] == 0 and j["inserted"] == 0
    assert _q(db_path, "SELECT po.order_no, oi.amount_excl_tax FROM purchase_orders po LEFT JOIN order_items oi "
                       "ON oi.order_id = po.id ORDER BY po.id") == [("0020", 1.0), ("20", None)]
    j = _yukle(admin_client, ["Talep No", "Firma Kodu", "Malzeme Adı", "Miktar"], [["t-01", "Z01", "Uyd Pul", 3]],
               {"req_no": 0, "company_code": 1, "product_name": 2, "quantity": 3}, "requisitions")
    assert j["numara_cakismasi"] == 1 and j["updated"] == 0
    assert _q(db_path, "SELECT req_no, req_key, quantity FROM requisitions ORDER BY id") == [
        ("T-01", "T-01", 2.0), ("t-01", None, None)]
    # anahtar_tamamla (göçle aynı yordam) sonrası işaretli satır birebir güncellenebilir — anahtarına dokunulmaz
    c = sqlite3.connect(db_path)
    assert database.anahtar_tamamla(c) == 2
    c.commit()
    c.close()
    j = _yukle(admin_client, OH[:5], [["20", "Z01", "Uyd Ted A", "Uyd Pul", 7]], {k: OM[k] for k in list(OM)[:5]},
               "orders")
    assert j["numara_cakismasi"] == 0 and j["updated"] == 1
    assert _q(db_path, "SELECT order_no, order_key, anahtar_cakisma FROM purchase_orders ORDER BY id") == [
        ("0020", "20", 0), ("20", None, 1)]


def test_anahtar_ihlali_taniyici_yalniz_kimlik_anahtarlari():
    from app.services.importer import _anahtar_ihlali
    assert _anahtar_ihlali(sqlite3.IntegrityError(
        "UNIQUE constraint failed: purchase_orders.company_id, purchase_orders.source, purchase_orders.order_key"))
    assert not _anahtar_ihlali(sqlite3.IntegrityError(
        "UNIQUE constraint failed: purchase_orders.order_no, purchase_orders.company_id, purchase_orders.source"))
    assert not _anahtar_ihlali(sqlite3.IntegrityError("NOT NULL constraint failed: requisitions.req_no"))


# ─── Firma birleştirme: taşınan siparişin anahtarı kalan firmada çakışırsa ─────────────────────────────────────

def _birlestir_db(db_path, ikinci_no):
    database.init_db()
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1,'01','Uyd Holding A.Ş.'),(2,'1','Uyd Holding A.Ş.')")
    c.execute("INSERT INTO suppliers(id, name) VALUES(1,'Uyd Ted')")
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, source, currency) "
              "VALUES(1,'00123',1,1,'SA','TRY'),(2,?,2,1,'SA','TRY')", (ikinci_no,))
    database.anahtar_tamamla(c)
    c.commit()
    c.close()


def test_birlestir_anahtar_cakismasi_icerik_farkli_kume_atlanir(db_path, tmp_path):
    _birlestir_db(db_path, "123")          # iki firmada ayrı anahtar sahibi; firma birleşince (1, SA, "123") çakışır
    plan = B.calistir(db_path, uygula=True, gunluk_dizin=str(tmp_path))
    firma = [k for k in plan["atlanan"] if k["varlik"] == "firma"]
    assert len(firma) == 1 and "order_key" in firma[0]["neden"] and "içerik farklı" in firma[0]["neden"]
    assert _q(db_path, "SELECT id, company_id, order_key FROM purchase_orders ORDER BY id") == [
        (1, 1, "123"), (2, 2, "123")]
    assert _q(db_path, "SELECT COUNT(*) FROM companies") == [(2,)]


def test_birlestir_anahtar_cakismasi_yoksa_tasir_anahtar_korunur(db_path, tmp_path):
    _birlestir_db(db_path, "124")
    plan = B.calistir(db_path, uygula=True, gunluk_dizin=str(tmp_path))
    assert plan["sayilar"]["firma_kume_birlesen"] == 1
    assert _q(db_path, "SELECT company_id, order_key FROM purchase_orders ORDER BY id") == [(1, "123"), (1, "124")]


# ─── Veri yönetimi (14F): yeni sütunlar + öğrenilen başlıklar + saklı kaynak dosyalar ──────────────────────────

def _uygula(c, kapsam, **ek):
    s = c.post("/api/settings/veri/sayim", json=kapsam)
    assert s.status_code == 200, s.text
    sj = s.json()
    body = dict(kapsam, onay=sj["onay_metni"], beklenen_toplam=sj["toplam"],
                beklenen_geri_donen=sj["toplam_geri_donen"], **ek)
    return sj, c.post("/api/settings/veri/uygula", json=body)


def _veri_ve_ogrenilen(c, db_path):
    _yukle(c, OH, [["S-1", "Z01", "Uyd Ted", "Uyd Vida", 10, "T-1", "F-1", "R-1", "IR-1"]], OM, "orders")
    k = sqlite3.connect(db_path)
    k.execute("INSERT INTO ogrenilen_basliklar(baslik_anahtari, baslik, alan, veri_turu, olumlu) "
              "VALUES('uyd baslik','Uyd Başlık','order_no','orders',1)")
    k.commit()
    k.close()


def test_sifirla_anahtarli_veriyi_siler_ogrenilen_baslik_kalir(admin_client, db_path):
    _veri_ve_ogrenilen(admin_client, db_path)
    ogrenilen = _q(db_path, "SELECT * FROM ogrenilen_basliklar ORDER BY id")
    assert len(ogrenilen) >= 1                     # elle eklenen + içe aktarmanın öğrendikleri (K8)
    _sj, r = _uygula(admin_client, {"islem": "sifirla"})
    assert r.status_code == 200, r.text
    assert _q(db_path, "SELECT COUNT(*) FROM purchase_orders") == [(0,)]
    assert _q(db_path, "SELECT * FROM ogrenilen_basliklar ORDER BY id") == ogrenilen
    # sıfırlamadan sonra aynı numara yeniden yüklenebilir (anahtar tekilliği boşalan tabloda engel olmaz)
    j = _yukle(admin_client, OH, [["S-1", "Z01", "Uyd Ted", "Uyd Vida", 10, "T-1", "F-1", "R-1", "IR-1"]], OM,
               "orders")
    assert j["inserted"] == 1 and j["numara_cakismasi"] == 0


def test_fabrika_ogrenilen_basligi_ve_sakli_kaynak_dosyalari_siler(admin_client, db_path):
    _veri_ve_ogrenilen(admin_client, db_path)
    d = ye.klasor()
    os.makedirs(d, exist_ok=True)
    for ad in ("41-uyd_dosya.xlsx", "42-uyd.csv.part"):
        with open(os.path.join(d, ad), "wb") as f:
            f.write(b"uyd")
    yabanci = os.path.join(d, "elle-konmus.txt")         # uygulamanın saklama biçiminde değil → dokunulmaz
    with open(yabanci, "wb") as f:
        f.write(b"uyd")
    onceki = set(os.listdir(d))
    sj, r = _uygula(admin_client, {"islem": "fabrika"}, parola=PAROLA)
    assert r.status_code == 200, r.text
    assert sj["kaynak_dosya"] == len([a for a in onceki if a != "elle-konmus.txt"]) >= 2
    assert _q(db_path, "SELECT COUNT(*) FROM ogrenilen_basliklar") == [(0,)]
    assert _q(db_path, "SELECT COUNT(*) FROM purchase_orders") == [(0,)]
    assert os.listdir(d) == ["elle-konmus.txt"]


# ─── T15A: bağlar saklı anahtar sütunlarında, SQL'de özel işlev yok (detektör) ───────────────────────────────

import ast as _ast  # noqa: E402
import pathlib as _pathlib  # noqa: E402
import re as _re  # noqa: E402

_SQL_BAGLAM = _re.compile(r"\b(SELECT|FROM|WHERE|JOIN|CASE|COALESCE|NULLIF|TRIM|SUM|COUNT|CREATE|UPDATE|INSERT|"
                          r"GROUP BY|ORDER BY|ALTER)\b")
_CAGRI = _re.compile(r"(?<![\w.])([A-Za-z_]\w*)\(")
# CTE adı yalnız WITH [RECURSIVE] ardından ("x, AD(y) AS z" bir işlev çağrısıdır — CTE sayılmaz)
_CTE = _re.compile(r"\bWITH(?:\s+RECURSIVE)?\s+(\w+)\s*\([^()]*\)\s+AS\b", _re.I)
# SQL anahtar sözcüğü / tablo-değerli yerleşik (pragma_function_list'te yok) — işlev DEĞİL
_SQL_SOZCUK = {"cast", "values", "key", "unique", "conflict", "in", "exists", "over", "filter", "check", "primary",
               "json_each", "json_tree"}


def _sql_metinleri(agac):
    """Kaynak dosyadaki string sabitleri ve f-string'ler (docstring / tek başına ifade HARİÇ — düzyazı)."""
    belge = {id(n.value) for n in _ast.walk(agac) if isinstance(n, _ast.Expr)}
    ic = set()
    for n in _ast.walk(agac):
        if isinstance(n, _ast.JoinedStr):
            ic |= {id(v) for v in n.values}
            if id(n) not in belge:
                yield n.lineno, "".join(v.value if isinstance(v, _ast.Constant) else "{}" for v in n.values)
    for n in _ast.walk(agac):
        if isinstance(n, _ast.Constant) and isinstance(n.value, str) and id(n) not in belge and id(n) not in ic:
            yield n.lineno, n.value


_SORU_ARG = _re.compile(r"\s*\?")          # `ad(?, …)`: yer tutuculu argüman = SQL parçası (SQL sözcüğü olmasa da)
KAYIT_DOSYASI, KAYIT_ISLEVI = "database.py", "get_db"


def _islev_kayitlari(agac):
    """Kaynaktaki `….create_function(ad, …)` çağrıları → [(satır, ad, çevreleyen işlev adı | None)]. Ad sabit değilse
    '<dinamik>' (izinli listeye giremez)."""
    out = []

    def gez(n, islev):
        for c in _ast.iter_child_nodes(n):
            ic = c.name if isinstance(c, (_ast.FunctionDef, _ast.AsyncFunctionDef)) else islev
            if isinstance(c, _ast.Call) and isinstance(c.func, _ast.Attribute) and c.func.attr == "create_function":
                a = c.args[0] if c.args else None
                ad = a.value if isinstance(a, _ast.Constant) and isinstance(a.value, str) else "<dinamik>"
                out.append((c.lineno, ad, islev))
            gez(c, ic)
    gez(agac, None)
    return out


def ozel_sql_islevleri(kok, sema_adlari=()):
    """`kok` altındaki .py dosyalarının SQL metinlerinde sqlite3 YERLEŞİĞİ OLMAYAN ve KAYITLI OLMAYAN işlev çağrıları →
    [(dosya, satır, ad)]. Kural: büyük harfli ad her metinde, küçük harfli ad SQL bağlamlı metinde ya da `?` yer tutuculu
    argümanla (`ara_skor(?, ?, …)`); tablo/dizin/görünüm adı (`INSERT INTO t(`), CTE adı ve SQL anahtar sözcüğü işlev
    sayılmaz. Özel işlev KAYDI (Tur 33-B): TEK kayıt noktası `<kok>/database.py` içindeki `get_db` — oradaki sabit adlı
    `create_function` çağrıları izinli listeyi OLUŞTURUR (detektör listeyi buradan okur); başka her yerdeki kayıt
    `create_function:<ad>` bulgusudur (kayıt get_db dışına taşınırsa ya da ikinci kayıt yolu açılırsa kırmızı)."""
    yerlesik = {r[0].lower() for r in sqlite3.connect(":memory:").execute("SELECT name FROM pragma_function_list")}
    dosyalar = [(p, p.read_text(encoding="utf-8")) for p in sorted(_pathlib.Path(kok).rglob("*.py"))]
    agaclar = {p: _ast.parse(k) for p, k in dosyalar}
    kayitli, out = set(), []
    for p, _k in dosyalar:
        for satir, ad, islev in _islev_kayitlari(agaclar[p]):
            if p == _pathlib.Path(kok) / KAYIT_DOSYASI and islev == KAYIT_ISLEVI and ad != "<dinamik>":
                kayitli.add(ad.lower())
            else:
                out.append((str(p), satir, "create_function:" + ad))
    izinli = yerlesik | _SQL_SOZCUK | {a.lower() for a in sema_adlari} | kayitli
    for p, _k in dosyalar:
        for satir, metin in _sql_metinleri(agaclar[p]):
            cte = {m.group(1).lower() for m in _CTE.finditer(metin)}
            for m in _CAGRI.finditer(metin):
                ad = m.group(1)
                if ad.lower() in izinli or ad.lower() in cte:
                    continue
                if ad.isupper() or _SQL_BAGLAM.search(metin) or _SORU_ARG.match(metin, m.end()):
                    out.append((str(p), satir, ad))
    return out


def test_detektor_app_sql_metinlerinde_kayitsiz_ozel_islev_yok(db_path):
    """T15A (hata sınıfı iki kez yaşandı: "no such function: NUMARA_ANAHTARI" — işlev yalnız bir yerde
    kaydediliyordu). Bağlar saklı anahtar sütunlarına taşındı; app/ SQL metninde özel işlev kalmamalı."""
    database.init_db()
    c = sqlite3.connect(db_path)
    try:
        sema = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE name NOT LIKE 'sqlite_%'")]
    finally:
        c.close()
    kok = _pathlib.Path(__file__).resolve().parent.parent / "app"
    assert ozel_sql_islevleri(kok, sema + ["_goc_t29a_po"]) == []   # T29A göçünün geçici tablosu (tablo adı, işlev değil)


def test_detektor_ozel_islevi_yakalar(tmp_path):
    """Detektörün kendisi: özel işlev çağrısı (f-string parçası dahil) ve kaydı kırmızı; yerleşik, tablo adı, CTE,
    docstring ve Python çağrısı temiz."""
    kaynak = '''X = f"SELECT NUMARA_ANAHTARI({kol}) FROM t"
Y = "SELECT id FROM t WHERE numara_anahtari(x) = ?"
Z = "SELECT a, OZEL2(b) AS c FROM t"


def f(conn):
    """SELECT gibi düzyazı: Ornek(1) sayılmaz."""
    conn.create_function("OZEL", 1, str)
    return conn.execute("WITH w(a) AS (SELECT 1) INSERT INTO t(a) SELECT COALESCE(TRIM(a), json_extract(a, ?)) "
                        "FROM w, json_each(?)").fetchone()
'''
    (tmp_path / "a.py").write_text(kaynak, encoding="utf-8")
    bulunan = sorted(ad for _, _, ad in ozel_sql_islevleri(tmp_path, ["t"]))
    assert bulunan == ["NUMARA_ANAHTARI", "OZEL2", "create_function:OZEL", "numara_anahtari"]


def _kayit_kaynagi(get_db_govdesi: str, ek: str = "") -> str:
    return ("def get_db():\n    conn = object()\n" + get_db_govdesi + "    return conn\n" + ek)


def test_detektor_tek_kayit_noktasi_get_db(tmp_path):
    """Tur 33-B (ORTA-1): izinli özel işlev listesi YALNIZ database.get_db'deki kayıttan okunur.
    (a) kayıtlı işlevin SQL sözcüksüz kullanımı (`ara_skor(?, ?, …) > 0`) temiz; kayıtsız eşi yakalanır;
    (b) kayıt get_db DIŞINDA (başka işlev / başka dosya / dinamik ad) → kırmızı ve o ad izinli sayılmaz."""
    kullanim = 'K = f"ara_skor(?, ?, {kol}) > 0"\nL = "baska_skor(?, s.name) > 0"\nM = "Not: gorunum(a) duz metin"\n'
    (tmp_path / "arama.py").write_text(kullanim, encoding="utf-8")
    db = tmp_path / "database.py"
    db.write_text(_kayit_kaynagi('    conn.create_function("ara_skor", -1, len, deterministic=True)\n'),
                  encoding="utf-8")
    assert sorted(ad for _, _, ad in ozel_sql_islevleri(tmp_path)) == ["baska_skor"]
    # kayıt get_db'den kalktı → kullanım kayıtsız
    db.write_text(_kayit_kaynagi("    pass\n"), encoding="utf-8")
    assert sorted(ad for _, _, ad in ozel_sql_islevleri(tmp_path)) == ["ara_skor", "baska_skor"]
    # kayıt database.py'de ama get_db dışında (yardımcı) → kayıt bulgusu + kullanım kayıtsız
    db.write_text(_kayit_kaynagi("    kaydet(conn)\n", '\n\ndef kaydet(conn):\n    conn.create_function("ara_skor", -1, len)\n'),
                  encoding="utf-8")
    assert sorted(ad for _, _, ad in ozel_sql_islevleri(tmp_path)) == ["ara_skor", "baska_skor",
                                                                        "create_function:ara_skor"]
    # kayıt başka dosyada (33-A'daki gibi arama.py) → kırmızı
    db.write_text(_kayit_kaynagi("    pass\n"), encoding="utf-8")
    (tmp_path / "arama.py").write_text(kullanim + 'def kaydet(conn):\n    conn.create_function("ara_skor", -1, len)\n',
                                       encoding="utf-8")
    assert "create_function:ara_skor" in {ad for _, _, ad in ozel_sql_islevleri(tmp_path)}
    # dinamik adlı kayıt get_db içinde bile izinli listeye giremez
    (tmp_path / "arama.py").write_text(kullanim, encoding="utf-8")
    db.write_text(_kayit_kaynagi("    ad = 'ara_skor'\n    conn.create_function(ad, -1, len)\n"), encoding="utf-8")
    assert sorted(ad for _, _, ad in ozel_sql_islevleri(tmp_path)) == ["ara_skor", "baska_skor",
                                                                        "create_function:<dinamik>"]


def test_teklif_baglari_sakli_anahtarla_yazim_farki_ayni_grup_firma_korunur(admin_client, db_path):
    """T15A: "0123" / " 123" / "123" aynı talep no ANAHTARI → teklif karşılaştırmasında TEK grup, siparişe bağlı;
    tasarruf talep yolu; sipariş detayında teklif; başka firmanın aynı numarası KARIŞMAZ. Fixture ham SQL (test
    kancası anahtarları doldurur — üretimde importer yazar)."""
    from app.database import get_db
    from app.routers import quotes as Q
    from app.services.analytics import tasarruf as T
    admin_client.get("/api/auth/me")
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO companies(id, code, name) VALUES(1,'Z01','Uyd A'),(2,'Z02','Uyd B')")
    x("INSERT INTO suppliers(id, name) VALUES(1,'Uyd Ted 1'),(2,'Uyd Ted 2'),(3,'Uyd Ted 3')")
    x("INSERT INTO products(id, code, name) VALUES(1,'UV-1','Uyd Vida')")
    x("INSERT INTO purchase_orders(id, order_no, company_id, source, supplier_id, internal_req_no, approval_date, "
      "currency) VALUES(1,'S-1',1,'SA',1,'00123','2026-03-01','TRY'),(2,'S-2',2,'SA',3,'123','2026-03-01','TRY')")
    # Tur 42 TEK birim kuralı: kalem ve teklif AYNI birimde (birimsiz kalem teklifle kıyaslanmaz — unit_unknown)
    x("INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax, unit) VALUES(1,1,10,12,120,'AD'),"
      "(2,1,10,50,500,'AD')")
    x("INSERT INTO quotes(internal_req_no, company_id, supplier_id, product_id, price, currency, quote_date, unit) VALUES"
      "(' 123',1,1,1,12,'TRY','2026-02-01','AD'),('123',1,2,1,10,'TRY','2026-02-02','AD'),"
      "('0123',2,3,1,1,'TRY','2026-02-03','AD')")
    c.commit()
    c.close()
    conn = get_db()
    try:
        gruplar, _ = Q.compute_comparisons(conn, company_id=1, alanlar=())
        assert [(g["quote_count"], g["link_status"], g["winner"]["supplier_name"]) for g in gruplar] == \
            [(2, "linked", "Uyd Ted 1")]
        eski = Q.KEY_SEP.join(["1", "00123", "1"])       # T15A öncesi ham numaralı bağlantı aynı gruba çözülür
        assert Q.parse_key(gruplar[0]["key"]) == (1, "123", 1) == Q.parse_key(eski)
        ts = {k["order_no"]: k for k in T.tasarruf(conn)["items"]}
        assert ts["S-1"]["link"] == "talep" and ts["S-1"]["candidate_quotes"] == 2     # B firmasının teklifi girmez
    finally:
        conn.close()
    detay = admin_client.get("/api/orders/1/process").json()
    assert sorted(q["price"] for q in detay["actual_quotes"]) == [10, 12]
