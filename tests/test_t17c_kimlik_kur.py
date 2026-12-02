"""T17C — kimlik + satır kuru (yüzey: şema/göç + içe aktarma motoru). Tüm veri UYDURMA.

K7: kur SATIR düzeyinde (order_items.currency / exchange_rate). Siparişin son satırının kuru bütün siparişe geçmez; boş
    kurlu satır kardeş satırın kuruyla doldurulmaz ("kur yok" sayılır). Göç: mevcut kalem sipariş değeriyle dolar.
K5: VKN her zaman önce — aynı VKN'nin farklı ad yazımları tek tedarikçi; birebir ad eşleşmesi farklı dolu VKN'yi ezmez.
K6: kodsuz teklif satırı, aynı firma + dahili no içinde AYNI ADLI tek kodlu ürüne bağlanır; aynı adla iki farklı kod
    varsa bağlanmaz ve sayılır (`teklif_kodsuz_belirsiz`).
H5: benzer ad kümesi VKN'ye göre bölünür: farklı dolu VKN aynı kümeye girmez; VKN'siz kayıt en benzer VKN'li kümeye.
"""
import io
import json
import sqlite3

import openpyxl


def _xlsx(headers, rows) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _yukle(c, headers, rows, mapping, data_type):
    r = c.post("/api/import/apply", files={"file": ("uyd.xlsx", _xlsx(headers, rows), "application/octet-stream")},
               data={"mapping_json": json.dumps(mapping), "data_type": data_type, "mode": "merge", "dry_run": "false"})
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


# ─── K7: satır kuru ──────────────────────────────────────────────────────────────

SH = ["Firma", "Sipariş No", "Tedarikçi", "VKN", "Malzeme Kodu", "Malzeme", "Tutar", "Para Birimi", "Kur", "Onay"]
SM = {"company_code": 0, "order_no": 1, "supplier_name": 2, "supplier_vkn": 3, "product_code": 4, "product_name": 5,
      "amount_excl_tax": 6, "currency": 7, "exchange_rate": 8, "approval_date": 9}


def _sip(no, ted, vkn, kod, tutar, pb, kur, ad=None):
    return ["UF1", no, ted, vkn, kod, ad or f"Uyd Ürün {kod}", tutar, pb, kur, "2025-03-10"]


def test_k7_satir_kuru_siparise_yayilmaz_bos_kur_bos_kalir(admin_client, db_path):
    rows = [
        # S-1: 1. satır kur 30, 2. satır kur BOŞ, 3. (son) satır kur 32 → eskiden üçü de 32
        _sip("S-1", "Uyd Ted A", "1000000000", "K-1", 100, "USD", 30),
        _sip("S-1", "Uyd Ted A", "1000000000", "K-2", 50, "USD", None),
        _sip("S-1", "Uyd Ted A", "1000000000", "K-3", 10, "USD", 32),
        # S-2: son satırın kuru BOŞ → eskiden bütün sipariş "kur yok" (2 kalem)
        _sip("S-2", "Uyd Ted A", "1000000000", "K-1", 20, "USD", 31),
        _sip("S-2", "Uyd Ted A", "1000000000", "K-2", 5, "USD", None),
        # S-3: TL satırında kur gerekmez
        _sip("S-3", "Uyd Ted A", "1000000000", "K-1", 7, "TRY", None),
    ]
    _yukle(admin_client, SH, rows, SM, "orders")
    kal = _q(db_path, "SELECT po.order_no, oi.amount_excl_tax, oi.currency, oi.exchange_rate FROM order_items oi "
                      "JOIN purchase_orders po ON po.id = oi.order_id ORDER BY oi.id")
    assert kal == [("S-1", 100, "USD", 30), ("S-1", 50, "USD", None), ("S-1", 10, "USD", 32),
                   ("S-2", 20, "USD", 31), ("S-2", 5, "USD", None), ("S-3", 7, "TRY", None)]
    k = admin_client.get("/api/analytics/kpis").json()
    assert k["total_spend"] == 100 * 30 + 10 * 32 + 20 * 31 + 7
    assert k["basis"]["total_spend"]["missing_rate"] == 2                 # boş kurlu iki döviz satırı
    # kalem listesi satır kurunu gösterir, TL karşılığı satır kuruyla
    it = admin_client.get("/api/orders/items", params={"limit": 50}).json()
    kur = sorted((r["amount_excl_tax"], r["exchange_rate"], r["amount_try"]) for r in it["data"])
    assert kur == [(5, None, None), (7, None, 7), (10, 32, 320), (20, 31, 620), (50, None, None), (100, 30, 3000)]


def test_k7_goc_mevcut_kalemi_siparis_degeriyle_doldurur_ve_idempotent(db_path):
    import app.database as database
    database.init_db()
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1,'UF1','Uyd')")
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, currency, exchange_rate, source) "
              "VALUES(1,'P1',1,'USD',30,'SA'),(2,'P2',1,'TRY',1.0,'SA')")
    c.execute("INSERT INTO order_items(id, order_id, amount_excl_tax) VALUES(1,1,10),(2,1,20),(3,2,5)")
    c.execute("ALTER TABLE order_items DROP COLUMN currency")           # göç öncesi şema
    c.execute("ALTER TABLE order_items DROP COLUMN exchange_rate")
    c.commit(); c.close()
    database.init_db()                                                   # göç
    assert _q(db_path, "SELECT id, currency, exchange_rate FROM order_items ORDER BY id") == [
        (1, "USD", 30.0), (2, "USD", 30.0), (3, "TRY", 1.0)]
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO order_items(id, order_id, amount_excl_tax, currency, exchange_rate) VALUES(4,1,1,'USD',NULL)")
    c.commit(); c.close()
    database.init_db()                                                   # ikinci koşu: bilerek boş kur doldurulmaz
    assert _q(db_path, "SELECT id, currency, exchange_rate FROM order_items ORDER BY id") == [
        (1, "USD", 30.0), (2, "USD", 30.0), (3, "TRY", 1.0), (4, "USD", None)]


def test_k7_kalem_para_birimi_yoksa_siparis_degeri_gecerli(admin_client, db_path):
    # İçe aktarma dışı / göç öncesi yazılmış kalem (currency NULL): sipariş başlığının para birimi ve kuru geçerli
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1,'UF1','Uyd')")
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, approval_date, currency, exchange_rate, source) "
              "VALUES(1,'P1',1,'2025-01-10','EUR',40,'SA')")
    c.execute("INSERT INTO order_items(order_id, amount_excl_tax) VALUES(1,10)")
    c.execute("INSERT INTO order_items(order_id, amount_excl_tax, currency, exchange_rate) VALUES(1,10,'EUR',NULL)")
    c.commit(); c.close()
    k = admin_client.get("/api/analytics/kpis").json()
    assert k["total_spend"] == 400 and k["basis"]["total_spend"]["missing_rate"] == 1


# ─── K5: VKN önce ────────────────────────────────────────────────────────────────

def test_k5_ayni_vkn_farkli_yazim_tek_tedarikci(admin_client, db_path):
    ad = "Uyd Yıldız Kimya San. ve Tic. Ltd. Şti."
    rows = [_sip("S-1", "Uyd Yildiz Kimya", "3400000000", "K-1", 10, "TRY", None),     # ilk satır kısa ASCII yazım
            _sip("S-2", ad, "3400000000", "K-1", 10, "TRY", None),
            _sip("S-3", ad, "3400000000", "K-1", 10, "TRY", None),
            _sip("S-4", "UYD YILDIZ KIMYA SAN. VE TIC. LTD. STI.", "3400000000", "K-1", 10, "TRY", None)]
    _yukle(admin_client, SH, rows, SM, "orders")
    assert _q(db_path, "SELECT name, vkn FROM suppliers") == [(ad, "3400000000")]   # en sık yazım ad olur
    assert _q(db_path, "SELECT COUNT(DISTINCT supplier_id) FROM purchase_orders") == [(1,)]


def test_k5_birebir_ad_farkli_dolu_vkn_yi_ezmez(admin_client, db_path):
    _yukle(admin_client, SH, [_sip("S-1", "Uyd Delta Ltd", "2000000010", "K-1", 10, "TRY", None)], SM, "orders")
    j = _yukle(admin_client, SH, [_sip("S-2", "Uyd Delta Ltd", "2000000002", "K-1", 10, "TRY", None),
                                  _sip("S-3", "Uyd Delta Ltd", None, "K-1", 10, "TRY", None)], SM, "orders")
    assert _q(db_path, "SELECT name, vkn FROM suppliers ORDER BY id") == [("Uyd Delta Ltd", "2000000010"),
                                                                         ("Uyd Delta Ltd", "2000000002")]
    sip = dict(_q(db_path, "SELECT po.order_no, s.vkn FROM purchase_orders po JOIN suppliers s ON s.id = po.supplier_id"))
    assert sip == {"S-1": "2000000010", "S-2": "2000000002", "S-3": "2000000010"}   # VKN'siz satır adla ilk kayda
    assert j["tedarikci_catisma"] == 0


# ─── K6: kodsuz teklif satırı ────────────────────────────────────────────────────

TH = ["Firma", "Dahili No", "Tedarikçi", "Malzeme Kodu", "Malzeme", "Fiyat", "Para Birimi"]
TM = {"company_code": 0, "internal_req_no": 1, "supplier_name": 2, "product_code": 3, "product_name": 4, "price": 5,
      "currency": 6}


def test_k6_kodsuz_teklif_ayni_adli_kodlu_urune_baglanir_belirsizse_sayilir(admin_client, db_path):
    rows = [["UF1", "T-1", "Uyd Ted A", "V-8", "Uyd Vida M8", 10, "TRY"],
            ["UF1", "T-1", "Uyd Ted B", None, "UYD VİDA M8", 11, "TRY"],        # kodsuz → V-8'e bağlanır
            ["UF1", "T-2", "Uyd Ted A", "N-1", "Uyd Somun", 5, "TRY"],
            ["UF1", "T-2", "Uyd Ted B", "N-2", "Uyd Somun", 6, "TRY"],
            ["UF1", "T-2", "Uyd Ted C", None, "Uyd Somun", 7, "TRY"]]           # aynı adla iki kod → bağlanmaz
    j = _yukle(admin_client, TH, rows, TM, "quotes")
    assert j["teklif_kodsuz_belirsiz"] == 1 and j["teklif_kod_tamamlanan"] == 1
    s = admin_client.get("/api/quotes/summary").json()
    assert s["total_groups"] == 4                          # T-1 tek grup (2 teklif) + T-2 üç grup
    assert s["groups_no_competition"] == 3
    # kodsuz satırın ham kodu saklanır (boş); ürünü kodlu ürün
    assert _q(db_path, "SELECT q.product_code, p.code FROM quotes q JOIN products p ON p.id = q.product_id "
                       "WHERE q.internal_req_no = 'T-1' ORDER BY q.id") == [("V-8", "V-8"), (None, "V-8")]
    # ikinci yükleme (birleştirme) aynı dosyayla ikilenmez
    _yukle(admin_client, TH, rows, TM, "quotes")
    assert _q(db_path, "SELECT COUNT(*) FROM quotes") == [(5,)]


def test_k6_kodsuz_satir_db_deki_kodlu_teklife_baglanir(admin_client, db_path):
    _yukle(admin_client, TH, [["UF1", "T-1", "Uyd Ted A", "V-8", "Uyd Vida M8", 10, "TRY"]], TM, "quotes")
    _yukle(admin_client, TH, [["UF1", "T-1", "Uyd Ted B", None, "Uyd Vida M8", 11, "TRY"]], TM, "quotes")
    assert admin_client.get("/api/quotes/summary").json()["total_groups"] == 1


def test_k6_kodsuz_teklif_ayni_dahili_nolu_siparisin_kodlu_urunune_baglanir(admin_client, db_path):
    h = SH + ["Dahili No"]
    m = {**SM, "internal_req_no": len(SH)}
    _yukle(admin_client, h, [_sip("S-1", "Uyd Ted A", "1000000000", "V-8", 10, "TRY", None, ad="Uyd Vida M8")
                             + ["T-1"]], m, "orders")
    j = _yukle(admin_client, TH, [["UF1", "T-1", "Uyd Ted A", None, "Uyd Vida M8", 10, "TRY"],
                                  ["UF1", "T-1", "Uyd Ted B", None, "Uyd Vida M8", 12, "TRY"]], TM, "quotes")
    assert j["teklif_kod_tamamlanan"] == 2
    s = admin_client.get("/api/quotes/summary").json()
    assert (s["total_groups"], s["groups_no_order"]) == (1, 0)      # eskiden kodsuz ürün → "siparişsiz"


def test_k6_teklif_kardesi_varsa_siparisteki_ayni_adli_baska_kod_belirsiz_yapmaz(admin_client, db_path):
    h = SH + ["Dahili No"]
    m = {**SM, "internal_req_no": len(SH)}
    _yukle(admin_client, h, [_sip("S-1", "Uyd Ted A", "1000000000", "V-8", 10, "TRY", None, ad="Uyd Vida M8") + ["T-1"],
                             _sip("S-1", "Uyd Ted A", "1000000000", "V-9", 10, "TRY", None, ad="Uyd Vida M8") + ["T-1"]],
           m, "orders")
    j = _yukle(admin_client, TH, [["UF1", "T-1", "Uyd Ted A", "V-8", "Uyd Vida M8", 10, "TRY"],
                                  ["UF1", "T-1", "Uyd Ted B", None, "Uyd Vida M8", 12, "TRY"]], TM, "quotes")
    assert (j["teklif_kod_tamamlanan"], j["teklif_kodsuz_belirsiz"]) == (1, 0)
    assert admin_client.get("/api/quotes/summary").json()["total_groups"] == 1
    # sonraki yükleme: DB'deki teklif kardeşi (V-8) siparişteki ikinci koddan önce gelir
    j = _yukle(admin_client, TH, [["UF1", "T-1", "Uyd Ted C", None, "UYD VİDA M8 ", 9, "TRY"]], TM, "quotes")
    assert (j["teklif_kod_tamamlanan"], j["teklif_kodsuz_belirsiz"]) == (1, 0)      # DB'deki teklif kardeşi V-8


# ─── H5: benzer küme VKN'ye göre bölünür ─────────────────────────────────────────

def test_h5_kume_vkn_ye_gore_bolunur_kilitlenmez(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1,'UF1','Uyd')")
    c.executemany("INSERT INTO suppliers(id, name, vkn) VALUES(?,?,?)", [
        (1, "Uyd Filiz Kimya Ltd. Şti.", "2200000007"),        # en çok siparişli, farklı VKN
        (2, "Uyd Yıldız Kimya Ltd. Şti.", "1100000006"),
        (3, "Uyd Yildiz Kimya", None),                         # VKN'siz kısa ASCII yazım → Yıldız kümesi
        (4, "UYD YILDIZ KIMYA LTD STI", None),
        (5, "Uyd Ekin Petrol A.Ş.", "3300000004"),             # aynı gevşek ad, farklı VKN → aynı kümede OLMAZ
        (6, "UYD EKİN PETROL AŞ", "3300000012")])
    n = 0
    for sid, adet in ((1, 5), (2, 3), (3, 1), (4, 1), (5, 2), (6, 1)):
        for _ in range(adet):
            n += 1
            c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, "
                      "source) VALUES(?,?,1,?,'2025-01-10','TRY','SA')", (n, f"P{n}", sid))
    c.commit(); c.close()
    b = admin_client.get("/api/veri-duzeltme/benzer", params={"varlik": "tedarikci"}).json()
    kumeler = sorted(sorted(v["id"] for v in k["varyantlar"]) for k in b["kumeler"])
    assert kumeler == [[2, 3, 4]]
    assert all(k["engel"] is None for k in b["kumeler"])
