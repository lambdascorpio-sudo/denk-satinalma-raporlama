"""Tur 37-D — teklif–sipariş bağı KALEM düzeyinde (karar 2026-10-03, şema onaylı). Tüm veri UYDURMA.

Sorun (Canias dökümü, iç kayıt): bir sipariş kalem düzeyinde birden çok
"Dahili Sipariş No" taşıyabilir; başlık (`purchase_orders.internal_req_key`) tek değer tuttuğu için kalemlerden
yalnız birinin teklif grubu bağlanıyordu (Excel %98,5 · program %69,3).
Kural: her kalem kendi dahili no'sunu taşır (`order_items.internal_req_no/_key`); okuyucular tek yardımcıdan
(`tasarruf.teklif_talep_anahtar_sql` / `siparis_teklif_bagi_sql`) okur. Kalem değeri yoksa (eski yükleme) sipariş
başlığının değerine düşer — bugünkü davranış birebir; göç bunu yönetici notuyla kaydeder.
"""
import sqlite3

from tests.test_kalem_yenileme import _yapistir

S_BASLIK = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Kodu", "Malzeme Adı", "Onay Tarihi",
            "Tutar (KDV Hariç)", "Miktar", "Dahili Sipariş No", "Birim Fiyat", "Birim"]
S_ESLEME = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_code": 3, "product_name": 4,
            "approval_date": 5, "amount_excl_tax": 6, "quantity": 7, "internal_req_no": 8, "unit_price": 9, "unit": 10}
T_ESLEME = {"internal_req_no": 0, "company_code": 1, "supplier_name": 2, "product_code": 3, "product_name": 4,
            "price": 5, "currency": 6, "quote_date": 7, "unit": 8}

# Tek sipariş, iki kalem, iki FARKLI dahili no (Canias: sipariş birden çok dahili siparişi toplar)
IKI_NO = [["UYD-37", "01", "Uyd Ted 1", "UK-1", "Uyd Urun 1", "05.01.2026", "100", "1", "DS-1", "100", "AD"],
          ["UYD-37", "01", "Uyd Ted 1", "UK-2", "Uyd Urun 2", "05.01.2026", "200", "2", "DS-2", "100", "AD"]]
# Tek dahili no'lu sipariş (geri uyum: sonuç değişmez)
TEK_NO = [["UYD-38", "01", "Uyd Ted 2", "UK-3", "Uyd Urun 3", "06.01.2026", "30", "3", "DS-3", "10", "AD"],
          ["UYD-38", "01", "Uyd Ted 2", "UK-4", "Uyd Urun 4", "06.01.2026", "40", "4", "DS-3", "10", "AD"]]
TEKLIF = [["DS-1", "01", "Uyd Ted 1", "UK-1", "Uyd Urun 1", "95", "TRY", "01.01.2026", "AD"],
          ["DS-1", "01", "Uyd Ted 9", "UK-1", "Uyd Urun 1", "99", "TRY", "01.01.2026", "AD"],
          ["DS-2", "01", "Uyd Ted 1", "UK-2", "Uyd Urun 2", "98", "TRY", "01.01.2026", "AD"],
          ["DS-2", "01", "Uyd Ted 9", "UK-2", "Uyd Urun 2", "97", "TRY", "01.01.2026", "AD"],
          ["DS-3", "01", "Uyd Ted 2", "UK-3", "Uyd Urun 3", "10", "TRY", "01.01.2026", "AD"],
          ["DS-3", "01", "Uyd Ted 9", "UK-3", "Uyd Urun 3", "11", "TRY", "01.01.2026", "AD"],
          # BAŞKA firma, aynı dahili no + aynı ürün kodu: firma koşulu bağlamamalı
          ["DS-2", "02", "Uyd Ted 5", "UK-2", "Uyd Urun 2", "50", "TRY", "01.01.2026", "AD"]]
T_BASLIK = ["Dahili Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Kodu", "Malzeme Adı", "Fiyat",
            "Para Birimi", "Teklif Tarihi", "Birim"]


def _yukle(c, siparis):
    import tests.test_kalem_yenileme as kv
    eski = kv.BASLIK
    try:
        kv.BASLIK = S_BASLIK
        _yapistir(c, siparis, esleme=S_ESLEME)
        kv.BASLIK = T_BASLIK
        _yapistir(c, TEKLIF, data_type="quotes", esleme=T_ESLEME)
    finally:
        kv.BASLIK = eski


def _gruplar(c, company_id=None):
    q = "/api/quotes/comparisons?page_size=500" + (f"&company_id={company_id}" if company_id else "")
    j = c.get(q).json()
    return {g["internal_req_no"]: g for g in j["data"]}, j["basis"]


def _firma(db_path, kod):
    c = sqlite3.connect(db_path)
    try:
        return c.execute("SELECT id FROM companies WHERE code=?", (kod,)).fetchone()[0]
    finally:
        c.close()


def test_iki_kalem_iki_dahili_no_ikisi_de_bagli(admin_client, db_path):
    _yukle(admin_client, IKI_NO + TEK_NO)
    g, basis = _gruplar(admin_client, _firma(db_path, "01"))
    assert g["DS-1"]["link_status"] == "linked"
    assert g["DS-2"]["link_status"] == "linked"          # bugün: başlık tek değer → biri kopuk
    assert g["DS-3"]["link_status"] == "linked"
    assert basis["groups_linked_to_order"] == 3


def test_kalem_kendi_dahili_nosunu_tasir(admin_client, db_path):
    _yukle(admin_client, IKI_NO)
    c = sqlite3.connect(db_path)
    try:
        rows = c.execute("SELECT p.code, oi.internal_req_no, oi.internal_req_key FROM order_items oi "
                         "JOIN products p ON p.id = oi.product_id ORDER BY p.code").fetchall()
    finally:
        c.close()
    assert rows == [("UK-1", "DS-1", "DS-1"), ("UK-2", "DS-2", "DS-2")]


def test_siparis_cekmecesi_iki_dahili_nonun_tekliflerini_gosterir(admin_client, db_path):
    _yukle(admin_client, IKI_NO)
    c = sqlite3.connect(db_path)
    oid = c.execute("SELECT id FROM purchase_orders WHERE order_no='UYD-37'").fetchone()[0]
    c.close()
    d = admin_client.get(f"/api/orders/{oid}/process").json()
    fiyatlar = sorted(x["price"] for x in d["actual_quotes"])
    assert fiyatlar == [95.0, 97.0, 98.0, 99.0]           # 02 firmasının 50'si YOK (firma koşulu)


def test_firma_kosulu_korunur(admin_client, db_path):
    _yukle(admin_client, IKI_NO)
    g, _ = _gruplar(admin_client, _firma(db_path, "02"))
    assert g["DS-2"]["link_status"] == "no_order"          # başka firmanın aynı numaralı siparişine bağlanmaz


def test_tasarruf_kalemleri_kendi_dahili_nosuyla_baglanir(admin_client, db_path):
    from app.database import get_db
    from app.services.analytics.tasarruf import _tasarruf_hesapla
    _yukle(admin_client, IKI_NO)
    conn = get_db()
    try:
        t = _tasarruf_hesapla(conn, None, None, None, None)
    finally:
        conn.close()
    assert t["basis"]["matched_by"] == {"talep": 2, "pencere": 0, "onceki": 0}, t["basis"]["excluded"]     # iki kalem de KENDİ dahili no'suyla


# ─── Göç: eski şemalı veritabanı (order_items'ta internal_req_no yok) ──────────────────────────────────────────────

def _eski_sema_db(db_path):
    """Göç öncesi hâl: order_items.internal_req_no/_key sütunu YOK; başlık tek dahili no taşır."""
    from app.database import init_db
    init_db()
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO companies(id, code, name) VALUES(1,'01','Uyd Firma')")
    x("INSERT INTO suppliers(id, name) VALUES(1,'Uyd Ted 1')")
    x("INSERT INTO products(id, code, name) VALUES(1,'UK-1','Uyd Urun 1')")
    x("INSERT INTO products(id, code, name) VALUES(2,'UK-2','Uyd Urun 2')")
    x("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, "
      "internal_req_no, source) VALUES(1,'UYD-1',1,1,'2026-01-05','TRY',1.0,'DS-1','SA')")
    x("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax) "
      "VALUES(1,1,1,1,100,100)")
    x("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax) "
      "VALUES(2,1,2,1,200,200)")
    for i, (no, pid, fiyat) in enumerate((("DS-1", 1, 95), ("DS-1", 1, 99), ("DS-2", 2, 98)), start=1):
        x("INSERT INTO quotes(id, internal_req_no, supplier_id, company_id, product_id, price, quantity, currency, "
          "quote_date) VALUES(?,?,1,1,?,?,1,'TRY','2026-01-01')", (i, no, pid, fiyat))
    c.commit()
    # Göç öncesi şemaya indir: kalem sütunlarını düşür (SQLite ≥ 3.35 DROP COLUMN)
    for d in ("idx_order_items_internal_req_key",):
        x(f"DROP INDEX IF EXISTS {d}")
    cols = {r[1] for r in x("PRAGMA table_info(order_items)")}
    for col in ("internal_req_key", "internal_req_no"):
        if col in cols:
            x(f"ALTER TABLE order_items DROP COLUMN {col}")
    c.commit()
    c.close()


def _bag_ozeti(conn):
    from app.routers.quotes import compute_comparisons
    g, b = compute_comparisons(conn)
    return sorted((x["internal_req_no"], x["link_status"]) for x in g), b["groups_linked_to_order"]


def test_goc_eski_kalemler_siparis_degerine_duser_sonuc_degismez(db_path):
    from app.database import get_db, init_db
    _eski_sema_db(db_path)
    init_db()                                          # göç: sütun + dizin eklenir
    conn = get_db()
    try:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(order_items)")}
        assert {"internal_req_no", "internal_req_key"} <= cols
        dizin = {r[1] for r in conn.execute("PRAGMA index_list(order_items)")}
        assert "idx_order_items_internal_req_key" in dizin
        # kalem değeri kazanılamadı → NULL kalır (uydurma yok), okuma başlığa düşer: bağ bugünküyle BİREBİR
        assert conn.execute("SELECT COUNT(*) FROM order_items WHERE internal_req_no IS NOT NULL").fetchone()[0] == 0
        assert _bag_ozeti(conn) == ([("DS-1", "linked"), ("DS-2", "no_order")], 1)
        # sessiz bozulma YOK: yönetici notu kaydı
        import json
        r = conn.execute("SELECT value FROM settings WHERE key='goc_t37d'").fetchone()
        assert r is not None
        n = json.loads(r[0])
        assert n["siparis_degerine_dusen_kalem"] == 2 and "yeniden yükleyin" in n["not"]
    finally:
        conn.close()


def test_goc_idempotent(db_path):
    from app.database import get_db, init_db
    _eski_sema_db(db_path)
    init_db()
    init_db()
    conn = get_db()
    try:
        assert _bag_ozeti(conn) == ([("DS-1", "linked"), ("DS-2", "no_order")], 1)
    finally:
        conn.close()


def test_yonetici_notu_bag_dayanaginda(db_path):
    """Göç notu teklif ve tasarruf dayanağında (basis) görünür — sessiz değil; yeniden yükleme sonrası kendiliğinden
    sıfırlanır (canlı sayım: kalemlerinin HİÇBİRİ dahili no taşımayan ama başlığı taşıyan sipariş)."""
    from app.database import get_db, init_db
    from app.routers.quotes import compute_comparisons
    from app.services.analytics.tasarruf import _tasarruf_hesapla
    _eski_sema_db(db_path)
    init_db()
    conn = get_db()
    try:
        _, b = compute_comparisons(conn)
        assert b["kalem_bagi"]["siparis_degerine_dusen_kalem"] == 2
        assert "yeniden yükleyin" in b["kalem_bagi"]["not"]
        assert _tasarruf_hesapla(conn, None, None, None, None)["basis"]["kalem_bagi"]["siparis_degerine_dusen_kalem"] == 2
    finally:
        conn.close()


def test_yeni_yuklemede_not_yok(admin_client, db_path):
    _yukle(admin_client, IKI_NO + TEK_NO)
    _, b = _gruplar(admin_client)
    assert b["kalem_bagi"] == {"siparis_degerine_dusen_kalem": 0, "not": None}


# ─── Tur 37-I: 37-C/37-D denetiminin test boşlukları (iç kayıt) ────────────────────────

def _siparis_id(db_path, no):
    c = sqlite3.connect(db_path)
    try:
        return c.execute("SELECT id FROM purchase_orders WHERE order_no=?", (no,)).fetchone()[0]
    finally:
        c.close()


def _karsilastirma_tedarikcileri(c, oid):
    r = c.get(f"/api/orders/{oid}/teklif-karsilastirma")
    assert r.status_code == 200, r.text[:300]
    return sorted(s["tedarikci"] for s in r.json()["sutunlar"])


def test_karsilastirma_baska_firmanin_teklifini_gostermez(admin_client, db_path):
    """teklif_karsilastirma._siparis_teklifleri firma koşulu (`q.company_id = ?`): 01 siparişinde 02 firmasının aynı
    dahili no + aynı ürünlü teklifi ('Uyd Ted 5') görünmez — yönetici ve iki firmaya yetkili (tüm firmalar DEĞİL)
    izleyici için. İkisi de 02'yi gölge görünümde görür; tek koruma sorgudaki firma koşuludur."""
    from fastapi.testclient import TestClient
    from tests.test_firma_yetki_detektor import _giris, _izleyici_ac
    _yukle(admin_client, IKI_NO)
    oid = _siparis_id(db_path, "UYD-37")
    assert _karsilastirma_tedarikcileri(admin_client, oid) == ["Uyd Ted 1", "Uyd Ted 9"]
    _izleyici_ac(admin_client, "iki-firma", firmalar=[_firma(db_path, "01"), _firma(db_path, "02")])
    from app.main import app
    v = TestClient(app)
    _giris(v, "iki-firma", "Gecici-1234", "Iki-Firma-Izleyici-26")
    assert v.get("/api/auth/me").json()["tum_firmalar"] is False
    assert _karsilastirma_tedarikcileri(v, oid) == ["Uyd Ted 1", "Uyd Ted 9"]


def test_birlestirmede_eslenmemis_kalem_dahili_no_korunur(admin_client, db_path):
    """importer.KALEM_KAYNAK internal_req_no/_key: dahili no sütunu EŞLENMEDEN yapılan birleştirme kalemin mevcut
    değerini silmez (eşlenen sütun yine güncellenir)."""
    _yukle(admin_client, IKI_NO)
    esleme = {k: v for k, v in S_ESLEME.items() if k != "internal_req_no"}
    satirlar = [r[:8] + ["", "111"] + r[10:] for r in IKI_NO]          # dahili no hücresi boş + eşlenmemiş; birim fiyat değişti
    import tests.test_kalem_yenileme as kv
    eski = kv.BASLIK
    try:
        kv.BASLIK = S_BASLIK
        _yapistir(admin_client, satirlar, esleme=esleme)
    finally:
        kv.BASLIK = eski
    c = sqlite3.connect(db_path)
    try:
        rows = c.execute("SELECT p.code, oi.internal_req_no, oi.internal_req_key, oi.unit_price FROM order_items oi "
                         "JOIN products p ON p.id = oi.product_id ORDER BY p.code").fetchall()
    finally:
        c.close()
    assert rows == [("UK-1", "DS-1", "DS-1", 111.0), ("UK-2", "DS-2", "DS-2", 111.0)]


def _kalem_dahili(db_path, kod, no, anahtar):
    """UYD-37 başlığını DS-1'e sabitler; `kod` ürünlü kalemin dahili no'sunu (no, anahtar) yapar (ham SQL)."""
    c = sqlite3.connect(db_path)
    try:
        c.execute("UPDATE purchase_orders SET internal_req_no='DS-1', internal_req_key='DS-1' WHERE order_no='UYD-37'")
        c.execute("UPDATE order_items SET internal_req_no=?, internal_req_key=? WHERE product_id="
                  "(SELECT id FROM products WHERE code=?)", (no, anahtar, kod))
        c.commit()
    finally:
        c.close()


def _bag_ve_tasarruf(db_path):
    from app.database import get_db
    from app.routers.quotes import compute_comparisons
    from app.services.analytics.tasarruf import _tasarruf_hesapla, teklif_talep_anahtar_sql, teklif_talep_no_sql
    conn = get_db()
    try:
        uk1 = tuple(conn.execute(f"SELECT {teklif_talep_no_sql()}, {teklif_talep_anahtar_sql()} FROM order_items oi "
                                 "JOIN purchase_orders po ON po.id = oi.order_id JOIN products p ON p.id = oi.product_id "
                                 "WHERE p.code = 'UK-1'").fetchone())
        g, _ = compute_comparisons(conn, company_id=_firma(db_path, "01"), alanlar=())     # önbelleksiz yol (ham SQL sonrası)
        bag = {x["internal_req_no"]: x["link_status"] for x in g}
        return uk1, bag, _tasarruf_hesapla(conn, None, None, None, None)["basis"]["matched_by"]
    finally:
        conn.close()


def test_bos_metin_kalem_dahili_no_bag_yok_basliga_dusmez(admin_client, db_path):
    """tasarruf.teklif_talep_no_sql / teklif_talep_anahtar_sql: kalem hücresi BOŞ ('') = dosyada boş → bağ YOK;
    başlıkta DS-1 olsa da kalem DS-1 teklifine bağlanmaz (grup no_order, tasarruf talep yolu kullanmaz)."""
    _yukle(admin_client, IKI_NO)
    _kalem_dahili(db_path, "UK-1", "", None)
    uk1, bag, yol = _bag_ve_tasarruf(db_path)
    assert uk1 == ("", None)                                   # no ve anahtar kalemden (başlığın DS-1'i değil)
    assert bag["DS-1"] == "no_order" and bag["DS-2"] == "linked"
    assert yol["talep"] == 1                                   # yalnız UK-2 kendi DS-2'siyle


def test_null_kalem_dahili_no_basliga_duser(admin_client, db_path):
    """Aynı kurgu, kalem değeri NULL (göç öncesi / eşlenmemiş): başlığın DS-1'ine düşer → bağlı."""
    _yukle(admin_client, IKI_NO)
    _kalem_dahili(db_path, "UK-1", None, None)
    uk1, bag, yol = _bag_ve_tasarruf(db_path)
    assert uk1 == ("DS-1", "DS-1")                             # ikisi de başlıktan
    assert bag["DS-1"] == "linked" and bag["DS-2"] == "linked"
    assert yol == {"talep": 2, "pencere": 0, "onceki": 0}   # Tur 42 L1: önceki teklif yolu da sayılır


def _kalemsiz_siparis(db_path):
    """01 firmasında KALEMSİZ sipariş (yalnız başlık, dahili no DS-9) + aynı firma/no'lu teklif (ham SQL)."""
    c = sqlite3.connect(db_path)
    try:
        f = c.execute("SELECT id FROM companies WHERE code='01'").fetchone()[0]
        t = c.execute("SELECT id FROM suppliers WHERE name='Uyd Ted 1'").fetchone()[0]
        p = c.execute("SELECT id FROM products WHERE code='UK-1'").fetchone()[0]
        c.execute("INSERT INTO purchase_orders(order_no, company_id, supplier_id, approval_date, currency, "
                  "exchange_rate, internal_req_no, internal_req_key, source) "
                  "VALUES('UYD-39',?,?,'2026-01-07','TRY',1.0,'DS-9','DS-9','SA')", (f, t))
        c.execute("INSERT INTO quotes(internal_req_no, internal_req_key, supplier_id, company_id, product_id, price, "
                  "quantity, currency, quote_date) VALUES('DS-9','DS-9',?,?,?,90,1,'TRY','2026-01-01')", (t, f, p))
        c.commit()
    finally:
        c.close()


def test_kalemsiz_siparis_alan_suzgecinde_grubunu_tasir(admin_client, db_path):
    """T37I ölçümü (quotes._suzgece_uyan_talepler `JOIN order_items`): teklif grubu bağı sipariş KALEMİNDEN kurulur —
    kalemsiz siparişin dahili no'lu grubu süzgeçsiz de 'no_order'; alan süzgeci o siparişi seçse de grup ALAN_KURALI
    gereği düşer (siparişe bağlanmayan grup). INNER JOIN bu kuralla tutarlı; LEFT JOIN no_order grubu süzgeçten geçirirdi."""
    from app.database import get_db
    from app.filters import AlanSuzgeci
    from app.routers.quotes import compute_comparisons
    _yukle(admin_client, IKI_NO)
    _kalemsiz_siparis(db_path)
    conn = get_db()
    try:
        g, _ = compute_comparisons(conn, alanlar=())
        assert {x["internal_req_no"]: x["link_status"] for x in g}["DS-9"] == "no_order"
        g, b = compute_comparisons(conn, alanlar=(AlanSuzgeci("evrak_tipi", (), True, "siparis"),))
    finally:
        conn.close()
    assert b["alan_suzgeci"]["uygulandi"] is True
    ler = {x["internal_req_no"] for x in g}
    assert "DS-9" not in ler and {"DS-1", "DS-2"} <= ler          # süzgeç kalemli siparişi seçer, kalemsizin grubu düşer


def test_kalem_bag_notu_suzgec_kapsamini_sayar(admin_client, db_path):
    """kalem_bag_notu (teklif + tasarruf dayanağı) ekranın süzgeç kapsamındaki kalemleri sayar: 01'in 2 NULL kalemi
    01 kapsamında 2, 02 kapsamında 0; tasarrufta yıl süzgeci (sipariş dönemi) de uygulanır."""
    from app.database import get_db
    from app.routers.quotes import compute_comparisons
    from app.services.analytics.tasarruf import _tasarruf_hesapla
    _yukle(admin_client, IKI_NO)
    c = sqlite3.connect(db_path)
    c.execute("UPDATE order_items SET internal_req_no=NULL, internal_req_key=NULL")
    c.commit()
    c.close()
    f1, f2 = _firma(db_path, "01"), _firma(db_path, "02")
    conn = get_db()
    try:
        def teklif(fid):
            return compute_comparisons(conn, company_id=fid, alanlar=())[1]["kalem_bagi"]["siparis_degerine_dusen_kalem"]

        def tasarruf(yil, fid):
            return _tasarruf_hesapla(conn, yil, fid, None, None)["basis"]["kalem_bagi"]["siparis_degerine_dusen_kalem"]
        assert (teklif(None), teklif(f1), teklif(f2)) == (2, 2, 0)
        assert (tasarruf(None, None), tasarruf(2026, f1), tasarruf(2026, f2), tasarruf(2025, None)) == (2, 2, 0, 0)
        assert _tasarruf_hesapla(conn, 2025, None, None, None)["basis"]["kalem_bagi"]["not"] is None
    finally:
        conn.close()
