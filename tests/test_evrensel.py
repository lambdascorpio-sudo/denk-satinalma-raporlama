"""Evrensel sütunlar (Temel ilke 1) — serbest alan, tanınan alan, field_registry, veriden kategori,
migration ve dışa aktarma. KADEME: AĞIR yüzeyleri (şema + içe aktarma motoru).
Tüm adlar/kodlar UYDURMADIR (kırmızı çizgi 2).
"""
import io
import json
import os
import sqlite3

import openpyxl
import pytest

from app.services import backup as backup_svc
from app.services import categories as cat_svc
from app.services.importer import suggest_mapping
from tests.test_ice_aktarma import _xlsx_bytes

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

HEADERS = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Malzeme Kodu", "Onay Tarihi",
           "Tutar", "Proje Kodu X", "Boş Sütun", "Renk Notu", "Malzeme Grubu", "Alt Grup",
           "Masraf Yeri", "Termin", "Departman"]
BASE_MAP = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3,
            "product_code": 4, "approval_date": 5, "amount_excl_tax": 6}
FULL_MAP = dict(BASE_MAP, malzeme_grubu=10, alt_grup=11, masraf_merkezi=12, termin_tarihi=13,
                departman=14)


def _rows():
    return [
        ["S1", "01", "Uydurma Ted A", "Uydurma Kalem 1", "QZ.K.1.0001", "05.01.2026", 100,
         "PRJ-7", None, "@uydurma", "Uydurma Grup Ç", "Alt Uydurma", "MM-10", "01.03.2026", "Uydurma Bölüm"],
        ["S1", "01", "Uydurma Ted A", "Uydurma Kalem 2", "QZ.K.1.0002", "05.01.2026", 50,
         "PRJ-8", "", 7, "Uydurma Grup Ç", None, None, "01.01.1975", None],
        ["S2", "01", "Uydurma Ted B", "Uydurma Kalem 3", "QZ.M.2.0003", "06.01.2026", 30,
         None, None, None, None, None, None, None, None],
    ]


def _post(client, content, mapping, data_type="orders", dry_run=False, store_unmapped=None,
          mode="merge"):
    data = {"data_type": data_type, "mapping_json": json.dumps(mapping), "mode": mode, "replace_onay": str(mode == "replace").lower(),
            "match_key": "order_no", "dry_run": "true" if dry_run else "false"}
    if store_unmapped is not None:
        data["store_unmapped"] = "true" if store_unmapped else "false"
    r = client.post("/api/import/apply", files={"file": ("veri.xlsx", content, XLSX)}, data=data)
    assert r.status_code == 200, r.text
    return r.json()


def _q(db_path, sql, args=()):
    c = sqlite3.connect(db_path)
    try:
        return c.execute(sql, args).fetchall()
    finally:
        c.close()


def _registry(db_path):
    return {r[0]: (r[1], r[2], r[3]) for r in _q(db_path, "SELECT key, label, entity, source FROM field_registry")}


# ── Serbest alan ─────────────────────────────────────────────────────────────

def test_bilinmeyen_sutun_extrada_ve_registryde_bos_sutun_yazilmaz(admin_client, db_path):
    res = _post(admin_client, _xlsx_bytes(HEADERS, _rows()), BASE_MAP)
    extras = [json.loads(r[0]) if r[0] else {} for r in
              _q(db_path, "SELECT extra FROM order_items ORDER BY id")]
    assert extras[0]["proje_kodu_x"] == "PRJ-7" and extras[1]["proje_kodu_x"] == "PRJ-8"
    assert extras[0]["renk_notu"] == "@uydurma" and extras[1]["renk_notu"] == 7     # sayı sayı kalır
    assert "proje_kodu_x" not in extras[2]                                     # boş hücre yazılmaz
    # eşlenmemiş Malzeme Grubu da atılmaz: serbest alan olarak kalemde
    assert extras[0]["malzeme_grubu_2"] == "Uydurma Grup Ç"
    reg = _registry(db_path)
    assert reg["proje_kodu_x"] == ("Proje Kodu X", "order_items", "serbest")
    # tamamen boş sütun: ne extra'da ne registry'de
    assert not any("bos_sutun" in e for e in extras) and "bos_sutun" not in reg
    assert res["unmapped_empty_columns"] == 1
    ff = {f["key"]: f for f in res["free_fields"]}
    assert ff["proje_kodu_x"]["rows"] == 2 and ff["proje_kodu_x"]["label"] == "Proje Kodu X"
    assert res["free_fields_dropped"] == []


def test_anahtar_kararli_ayni_baslik_ayni_anahtar(admin_client, db_path):
    _post(admin_client, _xlsx_bytes(HEADERS, _rows()), BASE_MAP)
    once = _registry(db_path)
    rows = [["S9", "01", "Uydurma Ted A", "Uydurma Kalem 9", None, "07.01.2026", 5, "PRJ-9"]]
    res = _post(admin_client, _xlsx_bytes(HEADERS[:8], rows), BASE_MAP)
    assert [f["key"] for f in res["free_fields"]] == ["proje_kodu_x"]
    assert _registry(db_path) == once


def test_store_unmapped_false_saklamaz_ama_bildirir(admin_client, db_path):
    res = _post(admin_client, _xlsx_bytes(HEADERS, _rows()), BASE_MAP, store_unmapped=False)
    assert _q(db_path, "SELECT COUNT(*) FROM order_items WHERE extra IS NOT NULL")[0][0] == 0
    assert _registry(db_path) == {}
    dropped = {d["label"]: d["rows"] for d in res["free_fields_dropped"]}
    assert dropped["Proje Kodu X"] == 2


# ── Tanınan alan ─────────────────────────────────────────────────────────────

def test_taninan_alanlar_kanonik_anahtarla_varliginda(admin_client, db_path):
    res = _post(admin_client, _xlsx_bytes(HEADERS, _rows()), FULL_MAP)
    p = {r[0]: json.loads(r[1]) if r[1] else {} for r in _q(db_path, "SELECT code, extra FROM products")}
    assert p["QZ.K.1.0001"] == {"malzeme_grubu": "Uydurma Grup Ç", "alt_grup": "Alt Uydurma"}
    assert p["QZ.K.1.0002"] == {"malzeme_grubu": "Uydurma Grup Ç"}
    items = [json.loads(r[0]) if r[0] else {} for r in _q(db_path, "SELECT extra FROM order_items ORDER BY id")]
    # Tur 13 (şema sözleşmesi §1): termin tarihi artık kalemin KENDİ sütunu (promised_date), extra'ya düşmez
    assert items[0]["masraf_merkezi"] == "MM-10" and "termin_tarihi" not in items[0]
    assert [r[0] for r in _q(db_path, "SELECT promised_date FROM order_items ORDER BY id")] ==         ["2026-03-01", None, None]                                  # 1975 yer tutucu = boş (_date kuralı)
    assert res["quality"]["placeholder_date"]["fields"]["termin_tarihi"] == 1
    po = json.loads(_q(db_path, "SELECT extra FROM purchase_orders WHERE order_no='S1'")[0][0])
    assert po == {"departman": "Uydurma Bölüm"}
    reg = _registry(db_path)
    assert reg["malzeme_grubu"] == ("Malzeme Grubu", "products", "taninan")
    assert "termin_tarihi" not in reg
    assert reg["departman"][1:] == ("purchase_orders", "taninan")
    # şemaya sütun eklenmedi
    assert "malzeme_grubu" not in {r[1] for r in _q(db_path, "PRAGMA table_info(products)")}


def test_esleme_onerisi_varyantlari_tanir():
    h = ["Sipariş No", "Malzeme Grubu", "Malzeme Adı", "Masraf Yeri", "Proje Kodu", "Marka", "Depo Kodu",
         "Satınalmacı", "Termin Tarihi"]
    m = suggest_mapping(h, "orders")
    assert m["malzeme_grubu"] == 1 and m["product_name"] == 2      # ürün adı grup sütununu çalmaz
    assert m["masraf_merkezi"] == 3 and m["proje"] == 4 and m["marka"] == 5 and m["depo"] == 6
    assert m["buyer"] == 7 and m["termin_tarihi"] == 8              # T31A: satınalmacı artık şema alanı (buyer)
    e = suggest_mapping(["PO Number", "Material Group", "Cost Center"], "orders")
    assert e["malzeme_grubu"] == 1 and e["masraf_merkezi"] == 2
    assert suggest_mapping(["Mal. Grubu", "Masraf Merkezi"], "orders")["malzeme_grubu"] == 0
    # alt-dize tuzağı: "Depozito" depo değildir
    assert suggest_mapping(["Depozito Tutarı"], "orders")["depo"] is None


# ── Kuru çalıştırma ──────────────────────────────────────────────────────────

def _dump_all(db_path):
    """Tüm VERİ tabloları. import_runs (yükleme kaydı) hariç: kuru çalıştırma da kayıt düşer (Tur 3-c kararı),
    bu testlerde ayrıca doğrulanır."""
    c = sqlite3.connect(db_path)
    try:
        tables = [r[0] for r in c.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite%' "
            "AND name != 'import_runs' ORDER BY name")]
        return {t: sorted(map(repr, c.execute(f'SELECT * FROM "{t}"').fetchall())) for t in tables}
    finally:
        c.close()


def test_dry_run_hicbir_tabloya_yazmaz(admin_client, db_path):
    _post(admin_client, _xlsx_bytes(HEADERS, _rows()[:1]), BASE_MAP)
    once = _dump_all(db_path)
    rows = [r[:] for r in _rows()]
    rows[0][0] = "S77"
    res = _post(admin_client, _xlsx_bytes(HEADERS + ["Yeni Uydurma"], [r + ["Y"] for r in rows]),
                FULL_MAP, dry_run=True, mode="replace")
    assert res["dry_run"] is True and res["categories"] is None
    assert {f["key"] for f in res["free_fields"]} >= {"yeni_uydurma", "malzeme_grubu"}
    assert _dump_all(db_path) == once          # field_registry, products.extra, kategoriler dahil
    c = sqlite3.connect(db_path)
    son = c.execute("SELECT dry_run, satir FROM import_runs ORDER BY id DESC LIMIT 1").fetchone()
    c.close()
    assert son == (1, len(rows))               # kuru çalıştırma yalnız yükleme kaydını yazdı


# ── Kategori yalnız veriden ──────────────────────────────────────────────────

def _cat_names(db_path):
    return dict(_q(db_path, "SELECT p.code, pc.name FROM products p "
                            "LEFT JOIN product_categories pc ON pc.id = p.category_id"))


def test_kategori_malzeme_grubundan_birebir_ve_koddan_ad_kod(admin_client, db_path):
    res = _post(admin_client, _xlsx_bytes(HEADERS, _rows()), FULL_MAP)
    cats = res["categories"]
    assert cats["by_source"] == {"veri": 2, "kod-oneki": 1} and cats["uncategorized"] == 0
    names = _cat_names(db_path)
    assert names["QZ.K.1.0001"] == "Alt Uydurma"                 # alt_grup — veriden AYNEN
    assert names["QZ.K.1.0002"] == "Uydurma Grup Ç"              # yalnız malzeme_grubu
    assert names["QZ.M.2.0003"] == "QZ.M"                        # grup verisi yok → kodun kendisi
    parent = _q(db_path, "SELECT pp.name FROM product_categories pc JOIN product_categories pp "
                         "ON pp.id = pc.parent_id WHERE pc.name='Alt Uydurma'")
    assert parent == [("Uydurma Grup Ç",)]
    agac = admin_client.get("/api/categories/").json()
    kaynak = {n["name"]: n["name_source"] for n in agac["tree"]}
    assert kaynak == {"Uydurma Grup Ç": "veri", "QZ": "kod"}


def test_elle_atama_ice_aktarmada_ezilmez(admin_client, db_path):
    _post(admin_client, _xlsx_bytes(HEADERS, _rows()), FULL_MAP)
    pid, = _q(db_path, "SELECT id FROM products WHERE code='QZ.M.2.0003'")[0]
    hedef = _q(db_path, "SELECT id FROM product_categories WHERE name='Alt Uydurma'")[0][0]
    assert admin_client.put(f"/api/categories/products/{pid}", json={"category_id": hedef}).status_code == 200
    res = _post(admin_client, _xlsx_bytes(HEADERS, _rows()), FULL_MAP)
    assert res["categories"]["by_source"]["elle"] == 1
    assert _cat_names(db_path)["QZ.M.2.0003"] == "Alt Uydurma"


def test_sabit_sozluk_yok_bilinen_kelime_kategorisiz(admin_client, db_path):
    assert not hasattr(cat_svc, "DEFAULT_KEYWORDS")
    rows = [["S1", "01", "Uydurma Ted A", "KOLİ 30X40 KARTON", None, "05.01.2026", 10]]
    res = _post(admin_client, _xlsx_bytes(HEADERS[:7], rows), BASE_MAP)
    assert res["categories"]["uncategorized"] == 1 and res["categories"]["by_source"] == {"kategorisiz": 1}
    assert _cat_names(db_path) == {None: None}
    # kullanıcı kendi sözlüğünü tanımlarsa o uygulanır
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO settings(key, value) VALUES('category_keywords', ?)",
              (json.dumps({"Uydurma Paket": ["koli"]}),))
    c.commit()
    c.close()
    assert admin_client.post("/api/categories/apply").json()["by_source"] == {"anahtar-kelime": 1}


# ── Migration ────────────────────────────────────────────────────────────────

def _schema_and_data(path):
    c = sqlite3.connect(path)
    try:
        schema = sorted(r[0] or "" for r in c.execute("SELECT sql FROM sqlite_master"))
        data = {t: c.execute(f'SELECT * FROM "{t}" ORDER BY rowid').fetchall()
                for t in ("purchase_orders", "order_items", "products", "quotes", "users")}
        return schema, data
    finally:
        c.close()


T13K_SUTUNLARI = {"order_key", "req_key", "cari_key", "rfq_key", "internal_req_key", "invoice_key", "anahtar_cakisma"}


def test_migration_eski_semadan_yukseltir_ve_idempotent(db_path):
    from app import database
    c = sqlite3.connect(db_path)
    c.executescript(database.SCHEMA)            # Tur 2 şeması: extra / field_registry yok
    c.execute("INSERT INTO companies(id, code, name) VALUES(1, '01', 'Uydurma Firma')")
    c.execute("INSERT INTO products(id, code, name) VALUES(1, 'QZ.A.1', 'Uydurma Ürün')")
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, approval_date) VALUES(1,'S1',1,'2026-01-05')")
    c.execute("INSERT INTO order_items(order_id, product_id, amount_excl_tax) VALUES(1, 1, 42.5)")
    c.execute("INSERT INTO quotes(internal_req_no, company_id, price) VALUES('T1', 1, 9.0)")
    c.commit()
    assert "extra" not in {r[1] for r in c.execute("PRAGMA table_info(order_items)")}
    assert not c.execute("SELECT 1 FROM sqlite_master WHERE name='field_registry'").fetchone()
    eski = {t: c.execute(f"SELECT * FROM {t}").fetchall() for t in ("purchase_orders", "order_items",
                                                                   "products", "quotes")}
    # T11D: `extra` artık son sütun değil (ardından import_run_id eklenir) ve EXTRA_TABLES talep/cari'yi de kapsar —
    # eski sütunlar ADIYLA okunur, eklenen her sütun NULL olmalı
    eski_sutun = {t: [r[1] for r in c.execute(f"PRAGMA table_info({t})")] for t in database.EXTRA_TABLES}
    c.close()

    database.init_db()
    c = sqlite3.connect(db_path)
    for t in database.EXTRA_TABLES:
        cols = [r[1] for r in c.execute(f"PRAGMA table_info({t})")]
        assert "extra" in cols and cols[:len(eski_sutun[t])] == eski_sutun[t]
        if t in eski:                            # eski satırlar korunur
            assert c.execute(f"SELECT {', '.join(eski_sutun[t])} FROM {t}").fetchall() == eski[t]
        for yeni in cols[len(eski_sutun[t]):]:   # yeni sütunlar NULL
            if yeni in T13K_SUTUNLARI:           # T13K: kalıcı numara anahtarı göçte DOLDURULUR (ayrı testi var)
                continue
            if t == "order_items" and yeni in ("currency", "exchange_rate"):   # T17C: sipariş değeriyle dolar (ayrı testi
                continue                                                         # test_t17c_kimlik_kur.py)
            assert c.execute(f"SELECT COUNT(*) FROM {t} WHERE {yeni} IS NOT NULL").fetchone()[0] == 0
    assert c.execute("SELECT 1 FROM sqlite_master WHERE name='field_registry'").fetchone()
    c.close()

    ilk = _schema_and_data(db_path)
    database.init_db()                           # ikinci açılış hiçbir şey değiştirmez
    assert _schema_and_data(db_path) == ilk


def test_eski_yedege_geri_donus_calisir(admin_client, db_path):
    _post(admin_client, _xlsx_bytes(HEADERS, _rows()[:1]), BASE_MAP)
    name = admin_client.post("/api/settings/backups").json()["name"]
    path = os.path.join(os.path.dirname(db_path), "yedekler", name)
    c = sqlite3.connect(path)                    # yedeği Tur 2 şemasına indir
    for t in ("purchase_orders", "order_items", "products", "quotes"):
        c.execute(f"ALTER TABLE {t} DROP COLUMN extra")
    c.execute("DROP TABLE field_registry")
    c.commit()
    c.close()
    _post(admin_client, _xlsx_bytes(HEADERS, _rows()[1:]), BASE_MAP)
    r = admin_client.post(f"/api/settings/backups/{name}/restore")
    assert r.status_code == 200, r.text
    assert _q(db_path, "SELECT COUNT(*) FROM purchase_orders")[0][0] == 1
    assert "field_registry" in r.json()["tables"]["_bosaltildi"]      # Tur 15H: yedekte yoktu → boşaltılır
    assert "extra" in {row[1] for row in _q(db_path, "PRAGMA table_info(order_items)")}
    assert admin_client.get("/api/export/orders.xlsx").status_code == 200


# ── Dışa aktarma ─────────────────────────────────────────────────────────────

def test_export_serbest_alan_sutunlari(admin_client, db_path):
    _post(admin_client, _xlsx_bytes(HEADERS, _rows()), FULL_MAP)
    r = admin_client.get("/api/export/orders.xlsx", params={"sort_by": "order_no", "sort_dir": "asc"})
    assert r.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    ws = wb["Siparişler"]
    rows = list(ws.iter_rows(values_only=True))
    ac = {k: t for k, t, *_ in wb["Açıklamalar"].iter_rows(min_row=2, values_only=True)}   # 63-K B3: kısa → tam ad
    head = [ac.get(h, h) for h in rows[0]]
    reg_order = [r_[0] for r_ in _q(db_path, "SELECT label FROM field_registry ORDER BY rowid")]
    # Tur 13: dolu kalem sütunu (söz verilen teslim tarihi) sabit sütunlardan sonra, sonra serbest alanlar
    # (T16B: "Kaynak" SA/SD sütunu kalktı; T29B: Dönem + Sipariş Tarihi eklendi; kod adı: Sipariş Tipi Adı + Ödeme Koşulu Adı — 21 sabit sütun)
    assert head[21:] == ["Söz Verilen Teslim Tarihi"] + reg_order
    s1 = dict(zip(head, rows[1]))
    assert s1["Proje Kodu X"] == "PRJ-7; PRJ-8"          # iki kalemin değeri birleşik
    assert s1["Renk Notu"] == "'@uydurma; 7"                 # formül kalkanı serbest alanda da
    assert s1["Malzeme Grubu"] == "Uydurma Grup Ç" and s1["Departman"] == "Uydurma Bölüm"
    assert s1["Söz Verilen Teslim Tarihi"].date().isoformat() == "2026-03-01"
    s2 = dict(zip(head, rows[2]))
    assert s2["Proje Kodu X"] is None                    # veri yok = boş, uydurma yok
    # liste ucu DEĞİŞMEDİ (B2 işi)
    lst = admin_client.get("/api/orders/").json()["data"][0]
    assert "extra" not in lst and "Proje Kodu X" not in lst


# ══ Taze-göz denetimi düzeltmeleri (KAPI, madde 1-10) ═══════════════════════

def _post_csv(client, headers, rows, mapping, data_type="orders", mode="merge"):
    import csv
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(headers)
    w.writerows(rows)
    data = {"data_type": data_type, "mapping_json": json.dumps(mapping), "mode": mode, "replace_onay": str(mode == "replace").lower(),
            "match_key": "order_no", "dry_run": "false"}
    r = client.post("/api/import/apply",
                    files={"file": ("veri.csv", buf.getvalue().encode("utf-8"), "text/csv")}, data=data)
    assert r.status_code == 200, r.text
    return r.json()


def test_m1_export_serbest_baslik_formul_olmaz(admin_client, db_path):
    kotu = '=HYPERLINK("http://uydurma.invalid","tikla")'
    _post_csv(admin_client, HEADERS[:7] + [kotu], [_rows()[0][:7] + ["deger"]], BASE_MAP)
    r = admin_client.get("/api/export/orders.xlsx")
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    ws = wb["Siparişler"]
    head = next(ws.iter_rows(min_row=1, max_row=1))
    assert all(c.data_type == "s" for c in head if c.value is not None)
    # 63-K B3: başlık kısa (kalkanlı); tam ad Açıklamalar'da — orada da kalkanlı metin, formül değil
    assert head[-1].value.startswith("'=")
    ac = {k.value: t for k, t, *_ in wb["Açıklamalar"].iter_rows(min_row=2)}
    assert ac[head[-1].value].value == "'" + kotu and ac[head[-1].value].data_type == "s"


def test_m2_grup_degisince_eski_alt_grup_silinir(admin_client, db_path):
    h = HEADERS[:7] + ["Malzeme Grubu", "Alt Grup", "Marka"]
    mp = dict(BASE_MAP, malzeme_grubu=7, alt_grup=8, marka=9)
    ilk = _rows()[0][:7]
    _post(admin_client, _xlsx_bytes(h, [ilk + ["Uydurma Elektrik", "Sarf", "Uydurma Marka"]]), mp)
    ikinci = ["S5"] + ilk[1:]
    res = _post(admin_client, _xlsx_bytes(h, [ikinci + ["Uydurma Mekanik", None, None]]), mp)
    extra = json.loads(_q(db_path, "SELECT extra FROM products WHERE code='QZ.K.1.0001'")[0][0])
    # alt_grup üstle birlikte yazıldı (boş → silindi); ilgisiz alan (marka) boş hücreyle SİLİNMEZ
    assert extra == {"malzeme_grubu": "Uydurma Mekanik", "marka": "Uydurma Marka"}
    assert _cat_names(db_path)["QZ.K.1.0001"] == "Uydurma Mekanik"
    assert res["categories"]["by_source"] == {"veri": 1}


def test_m3_ayni_teklif_yeni_serbest_sutunla_birlesir(admin_client, db_path):
    h = ["Dahili Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Fiyat", "Para Birimi"]
    mp = {"internal_req_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "price": 4,
          "currency": 5}
    satir = ["T1", "01", "Uydurma Ted", "Uydurma Kalem", 10, "TRY"]
    _post(admin_client, _xlsx_bytes(h, [satir]), mp, data_type="quotes")
    res = _post(admin_client, _xlsx_bytes(h + ["Teslim Notu"], [satir + ["uydurma not"]]), mp,
                data_type="quotes")
    assert res["skipped"] == 1
    assert [(f["key"], f["rows"]) for f in res["free_fields"]] == [("teslim_notu", 1)]
    assert json.loads(_q(db_path, "SELECT extra FROM quotes")[0][0]) == {"teslim_notu": "uydurma not"}


# test_m4_sonuc_ekrani_ek_alanlari_kacisli_listeler kaldırıldı (Tur 4 M4, 2026-09-26): eski arayüzün
# (static/js/pages/import.js) HTML kaçışını sınıyordu; eski arayüz silindi. Yeni arayüz ham HTML basmaz
# (web/src'de dangerouslySetInnerHTML/innerHTML yok) — React metni kendisi kaçışlar.


@pytest.mark.parametrize("baslik", ["Depo Giriş Tarihi", "Proje Durumu", "Marka Tescil No", "Buyer Group",
                                    "Termin Gün Sayısı"])
def test_m5_taninan_alan_icerir_eslesmesi_yok(baslik):
    m = suggest_mapping([baslik], "orders")
    assert all(m[k] is None for k in ("depo", "proje", "marka", "buyer", "termin_tarihi")), (baslik, m)


def test_m5_kisaltmalar_ve_tarih_tur_kalkani(admin_client):
    m = suggest_mapping(["SAS_NO", "MAL_GRP", "Depo Kodu", "Proje No"], "orders")
    assert (m["order_no"], m["malzeme_grubu"], m["depo"], m["proje"]) == (0, 1, 2, 3)
    assert suggest_mapping(["Termin"], "orders")["termin_tarihi"] == 0
    assert suggest_mapping(["Termin"], "orders", {0: ["2 hafta", "acil", "05.01.2026"]})["termin_tarihi"] is None
    assert suggest_mapping(["Termin"], "orders", {0: ["05.01.2026", "06.01.2026", "x"]})["termin_tarihi"] == 0
    # önizleme ucu örnekleri kullanır, yanıta örnek sızmaz
    content = _xlsx_bytes(["Sipariş No", "Onay Tarihi", "Termin"],
                          [["S1", "05.01.2026", "acil"], ["S2", "06.01.2026", "2 hafta"]])
    r = admin_client.post("/api/import/preview", files={"file": ("v.xlsx", content, XLSX)})
    sm = r.json()["suggested_mappings"]["orders"]
    assert sm["approval_date"] == 1 and sm["termin_tarihi"] is None
    # Tur 3-c: çok sayfalı Excel için sayfa listesi + okunan sayfa eklendi; örnek (samples) hâlâ SIZMAZ
    # Tur 4 (eşleme düzeltmesi): önerinin yanına `suspect_mappings` (şüpheli öneri bayrağı) eklendi — API sözleşmesi
    # iç kayıt; örnek (samples) hâlâ SIZMAZ
    # Tur 14A: kurallı tanıma motoru `tanima` anahtarı eklendi (geriye uyumlu ek; sütun başına ≤3 örnek değer taşır —
    # KAPI isteği, arayüz sol listesi; ham `samples` sözlüğü hâlâ SIZMAZ) — iç kayıt
    _onizleme_sozlesmesi(r.json())
    assert "sihirbaz_hata" not in r.json()
    assert "samples" not in r.json()["tanima"]


ONIZLEME_TEMEL = {"headers", "preview_rows", "total_rows", "filename", "suggested_mappings",
                  "suspect_mappings", "sheets", "sheet", "uyarilar", "tanima",
                  # Tur 14D: K1 dosya zekâsı önerisi, K3 tür önerisi, K2 profil önerisi (hepsi öneri, uygulanmaz)
                  "dosya", "tur_onerisi", "profil",
                  # Tur 16F: sunucu önbelleğindeki yükleme (başlık seçimi dosyayı yeniden göndermez) — RAPOR-16F
                  "yukleme_belirteci"}
# Tur 20A: eşleme sihirbazı verisi (Mesaj 16 Data; ızgara için ≤200 örnek satır BİLEREK döner — ham `samples` sözlüğü
# hâlâ SIZMAZ) — iç kayıt. Hesap patlarsa bunların yerine yalnız `sihirbaz_hata` döner.
ONIZLEME_SIHIRBAZ = {"ornek_satirlar", "saglama", "kayit_karti", "sihirbaz_veri_turu"}
# Tur 20C (DENETIM-20 bulgu 3): `sihirbaz_hata` sözleşmenin izinli anahtarıdır
ONIZLEME_IZINLI = ONIZLEME_TEMEL | ONIZLEME_SIHIRBAZ | {"sihirbaz_hata"}


def _onizleme_sozlesmesi(j):
    k = set(j)
    assert k <= ONIZLEME_IZINLI, k - ONIZLEME_IZINLI
    assert ONIZLEME_TEMEL <= k, ONIZLEME_TEMEL - k
    if "sihirbaz_hata" in k:                          # ya sihirbaz verisi ya hata — ikisi birden / yarım veri yok
        assert not (k & ONIZLEME_SIHIRBAZ), k & ONIZLEME_SIHIRBAZ
    else:
        assert ONIZLEME_SIHIRBAZ <= k, ONIZLEME_SIHIRBAZ - k


def test_t20c_sihirbaz_hatasi_onizlemeyi_dusurmez(admin_client, monkeypatch):
    from app.routers import import_ as R

    def patla(*a, **k):
        raise ValueError("uydurma sihirbaz hatası")

    R._ONBELLEK.bosalt()
    monkeypatch.setattr(R, "_sihirbaz_verisi", patla)
    try:
        content = _xlsx_bytes(["Sipariş No", "Onay Tarihi", "Miktar"], [["S1", "05.01.2026", "3"], ["S2", "06.01.2026", "4"]])
        r = admin_client.post("/api/import/preview", files={"file": ("h.xlsx", content, XLSX)})
    finally:
        R._ONBELLEK.bosalt()
    assert r.status_code == 200, r.text
    j = r.json()
    _onizleme_sozlesmesi(j)
    assert j["sihirbaz_hata"].startswith("ValueError: uydurma sihirbaz hatası")
    assert j["headers"] == ["Sipariş No", "Onay Tarihi", "Miktar"] and j["total_rows"] == 2
    assert j["suggested_mappings"]["orders"]["order_no"] == 0     # eski akış aynen


def test_m6_urun_adi_onceligi_malzeme_adi():
    for h in (["Açıklama", "Malzeme Adı"], ["Malzeme Adı", "Açıklama"]):
        assert suggest_mapping(h, "orders")["product_name"] == h.index("Malzeme Adı"), h


def test_m7_bayat_kayit_replace_ve_acilista_temizlenir(admin_client, db_path):
    _post(admin_client, _xlsx_bytes(HEADERS[:8], [_rows()[0][:8]]), BASE_MAP)
    assert "proje_kodu_x" in _registry(db_path)
    # replace: Proje Kodu X'siz dosya → eski kalemler silindi, anahtar bayat
    _post(admin_client, _xlsx_bytes(HEADERS[:7] + ["Renk Notu"], [_rows()[0][:7] + ["mavi"]]), BASE_MAP,
          mode="replace")
    reg = _registry(db_path)
    assert "proje_kodu_x" not in reg and "renk_notu" in reg
    # veride karşılığı olmayan kayıt (ör. eski yedeğe dönüş sonrası): dışa aktarmada yok, açılışta silinir
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO field_registry(key, label, entity, source) "
              "VALUES('hayalet','Hayalet','order_items','serbest')")
    c.commit()
    c.close()
    ws = openpyxl.load_workbook(io.BytesIO(admin_client.get("/api/export/orders.xlsx").content))["Siparişler"]
    head = [c_.value for c_ in next(ws.iter_rows(min_row=1, max_row=1))]
    assert "Hayalet" not in head and "Renk Notu" in head
    from app import database
    database.init_db()
    assert "hayalet" not in _registry(db_path) and "renk_notu" in _registry(db_path)


def test_m8_grup_adi_bosluk_ve_harf_farki_tek_kategori(admin_client, db_path):
    h = HEADERS[:7] + ["Malzeme Grubu"]
    mp = dict(BASE_MAP, malzeme_grubu=7)
    rows = [["S1", "01", "T", "K1", "QZ.A.1", "05.01.2026", 1, "Uydurma Sarf"],
            ["S2", "01", "T", "K2", "QZ.A.2", "05.01.2026", 1, "  UYDURMA SARF "],
            ["S3", "01", "T", "K3", "QZ.A.3", "05.01.2026", 1, "uydurma   sarf"]]
    _post(admin_client, _xlsx_bytes(h, rows), mp)
    assert _q(db_path, "SELECT name FROM product_categories") == [("Uydurma Sarf",)]
    assert set(_cat_names(db_path).values()) == {"Uydurma Sarf"}


def test_m9_basliksiz_sutun_serbest_alan_olmaz(admin_client, db_path):
    h = HEADERS[:7] + [None, "Renk Notu"]
    res = _post(admin_client, _xlsx_bytes(h, [_rows()[0][:7] + ["kimsiz", "mavi"]]), BASE_MAP)
    assert [f["key"] for f in res["free_fields"]] == ["renk_notu"]
    assert res["free_fields_dropped"] == [{"label": "Sütun 8", "column": 8, "rows": 1, "reason": "başlıksız"}]
    assert not any(k.startswith("sutun_") for k in _registry(db_path))
    assert "sutun_8" not in (_q(db_path, "SELECT extra FROM order_items")[0][0] or "")


def test_m10_eski_serbest_alan_korunur(admin_client, db_path):
    h1 = HEADERS[:7] + ["Departman", "Marka"]
    _post(admin_client, _xlsx_bytes(h1, [_rows()[0][:7] + ["Uydurma Bölüm", "Uydurma Marka"]]),
          dict(BASE_MAP, departman=7, marka=8))
    h2 = HEADERS[:7] + ["Satınalmacı", "Malzeme Grubu"]
    _post(admin_client, _xlsx_bytes(h2, [_rows()[0][:7] + ["Uydurma Alıcı", "Uydurma Grup"]]),
          dict(BASE_MAP, buyer=7, malzeme_grubu=8))
    po = json.loads(_q(db_path, "SELECT extra FROM purchase_orders WHERE order_no='S1'")[0][0])
    assert po == {"departman": "Uydurma Bölüm"}                     # T31A: satınalmacı şema sütununda (buyer)
    assert _q(db_path, "SELECT buyer FROM purchase_orders WHERE order_no='S1'")[0][0] == "Uydurma Alıcı"
    pr = json.loads(_q(db_path, "SELECT extra FROM products WHERE code='QZ.K.1.0001'")[0][0])
    assert pr == {"marka": "Uydurma Marka", "malzeme_grubu": "Uydurma Grup"}


def test_uzun_baslik_anahtari_kisaltilir_ve_kararlidir():
    from app.services.importer import field_key, FREE_KEY_MAX
    uzun = "Çok " * 800
    k1, k2 = field_key(uzun, 0), field_key(uzun, 5)
    assert len(k1) <= FREE_KEY_MAX and k1 == k2
    assert field_key(uzun + "x", 0) != k1
    assert field_key("Proje Kodu", 0) == "proje_kodu"
