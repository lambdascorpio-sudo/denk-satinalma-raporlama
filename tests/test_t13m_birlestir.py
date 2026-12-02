"""T13M — mevcut çift firma/tedarikçi kayıtlarını birleştirme aracı (app.services.birlestir). Veri UYDURMA.

Kurgu: firma "01" (id 1, eski göç, damgasız) ↔ "1" (id 2, son yükleme damgalı) aynı ad; firma "09" tek.
Tedarikçi "Uyd Ted A.Ş." (id 1, VKN'siz, kodlu) ↔ "UYD TED ANONİM ŞİRKETİ" (id 2, VKN'li, kodsuz).
Her referans tablosu (sipariş, teklif, talep, cari, takip listesi, firma yetkisi) birleşen kayıtları anar."""
import hashlib
import json
import os
import sqlite3

import pytest

from app.services import birlestir as B


def _db(db_path):
    from app.database import init_db
    init_db()
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO companies(id, code, name) VALUES(1,'01','Uydurma Holding A.Ş.'),(2,'1','UYDURMA HOLDİNG AŞ'),"   # T13F #8: Türkçe-doğru büyük harf (HOLDİNG); ASCII 'HOLDING' artık farklı ad
      "(3,'09','Uydurma Tek Firma')")
    x("INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES(1,'Uyd Ted A.Ş.',NULL,'K-1'),"
      "(2,'UYD TED ANONİM ŞİRKETİ','1000000000',NULL),(3,'Baska Ted Ltd',NULL,NULL)")
    x("INSERT INTO products(id, code, name) VALUES(10,'UYD-10','Uydurma Vida')")
    x("INSERT INTO import_runs(id, ts, kaynak_tur, data_type) VALUES(7,'2026-09-01 10:00:00','excel','orders')")
    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, "
          "source, import_run_id) VALUES(?,?,?,?,'2026-02-10','TRY',1.0,'SA',?)")
    oi = "INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax) VALUES(?,10,1,?,?)"
    for pid, no, cid, sid, run, tutar in ((1, 'P-1', 1, 1, None, 100.0), (2, 'P-2', 1, 2, None, 50.0),
                                          (3, 'P-3', 2, 1, 7, 70.0), (4, 'P-4', 3, 3, None, 10.0)):
        x(po, (pid, no, cid, sid, run))
        x("UPDATE purchase_orders SET order_key=order_no WHERE id=?", (pid,))   # T29A: tekillik order_key'de
        x(oi, (pid, tutar, tutar))
    q = ("INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, currency) "
         "VALUES(?,?,?,?,10,?,'TRY')")
    x(q, ('R-1', 'D-1', 1, 1, 9.0))
    x(q, ('R-1', 'D-1', 2, 2, 8.0))          # tedarikçi + firma birleşince bu iki grup tek gruba düşer
    x("INSERT INTO requisitions(req_no, company_id, product_id) VALUES('T-1',1,10)")
    x("INSERT INTO ledger_balances(supplier_id, company_id, cari_code, balance) VALUES(1,1,'C-1',5.0)")
    x("INSERT INTO watchlist(entity_type, entity_id, note) VALUES('supplier',1,'izle')")
    c.commit()
    return c


def _ozet(db_path):
    c = sqlite3.connect(db_path)
    try:
        return {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in (
            "companies", "suppliers", "purchase_orders", "order_items", "quotes", "requisitions", "ledger_balances",
            "watchlist", "user_companies")} | {
            "harcama": c.execute("SELECT SUM(amount_excl_tax) FROM order_items").fetchone()[0]}
    finally:
        c.close()


def _hash(p):
    h = hashlib.sha256()
    for yol in (p, p + "-wal"):
        if os.path.exists(yol):
            with open(yol, "rb") as f:
                h.update(f.read())
    return h.hexdigest()


def test_kuru_mod_yazmaz(db_path, tmp_path):
    _db(db_path).close()
    once, h = _ozet(db_path), _hash(db_path)
    plan = B.calistir(db_path, gunluk_dizin=str(tmp_path / "g"))
    assert plan["mod"] == "kuru"
    assert plan["sayilar"]["firma_kume_birlesen"] == 1 and plan["sayilar"]["tedarikci_kume_birlesen"] == 1
    assert _ozet(db_path) == once and _hash(db_path) == h
    assert not (tmp_path / "g").exists()
    assert B.main(["--db", db_path]) == 0 and _ozet(db_path) == once


def test_firma_ve_tedarikci_birlesir_tum_referanslar_tasinir(db_path, tmp_path):
    _db(db_path).close()
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO users(id, username, password_hash, salt, role) VALUES(50,'uyd_izleyici','x','s','viewer')")
    c.execute("INSERT INTO user_companies(user_id, company_id) VALUES(50,1),(50,2)")
    c.commit()
    c.close()
    once = _ozet(db_path)
    plan = B.calistir(db_path, uygula=True, gunluk_dizin=str(tmp_path))
    sonra = _ozet(db_path)
    assert sonra["companies"] == 2 and sonra["suppliers"] == 2
    for k in ("purchase_orders", "order_items", "quotes", "requisitions", "ledger_balances", "watchlist", "harcama"):
        assert sonra[k] == once[k], k
    assert sonra["user_companies"] == 1          # (50,1)→(50,2) aynı satır: çift silindi
    c = sqlite3.connect(db_path)
    # firma: kalan = son yüklemenin kodu "1" (id 2); tedarikçi: kalan = VKN'li (id 2), boş kodu doldurulur
    assert c.execute("SELECT id, code FROM companies WHERE id IN (1,2)").fetchall() == [(2, "1")]
    assert c.execute("SELECT id, vkn, supplier_code FROM suppliers WHERE id IN (1,2)").fetchall() == \
        [(2, "1000000000", "K-1")]
    for t, s, eski in (("purchase_orders", "company_id", 1), ("quotes", "company_id", 1),
                       ("requisitions", "company_id", 1), ("ledger_balances", "company_id", 1),
                       ("user_companies", "company_id", 1), ("purchase_orders", "supplier_id", 1),
                       ("quotes", "supplier_id", 1), ("ledger_balances", "supplier_id", 1)):
        assert c.execute(f"SELECT COUNT(*) FROM {t} WHERE {s}=?", (eski,)).fetchone()[0] == 0, (t, s)
    assert c.execute("SELECT entity_id FROM watchlist").fetchall() == [(2,)]
    assert c.execute("PRAGMA foreign_key_check").fetchall() == []
    # teklif grubu: iki grup tek gruba düştü, satır silinmedi
    assert c.execute("SELECT COUNT(*) FROM quotes WHERE rfq_no='R-1' AND company_id=2 AND supplier_id=2"
                     ).fetchone()[0] == 2
    c.close()
    assert plan["sayilar"]["teklif_grubu_birlesen"] == 1
    # tarama tabloları elle listelenmedi: şemadaki referansların hepsi bulundu
    firma_ref = {(r["tablo"], r["sutun"]) for r in plan["tarama"]["companies"]}
    assert {("purchase_orders", "company_id"), ("quotes", "company_id"), ("requisitions", "company_id"),
            ("ledger_balances", "company_id"), ("user_companies", "company_id")} <= firma_ref
    # günlük: geri dönüş için tam satırlar + taşınan satır kimlikleri
    g = json.load(open(plan["gunluk"], encoding="utf-8"))
    assert g["durum"] == "uygulandi"
    f = next(k for k in g["birlesen"] if k["varlik"] == "firma")
    assert f["kalan"]["id"] == 2 and [b["code"] for b in f["birlesenler"]] == ["01"]
    assert sorted(f["tasinan"]["purchase_orders.company_id"]["1"]) == [1, 2]
    assert f["silinen"][0]["tablo"] == "user_companies"
    t = next(k for k in g["birlesen"] if k["varlik"] == "tedarikci")
    assert t["doldurulan"]["supplier_code"] == {"onceki": None, "yeni": "K-1", "kaynak_id": 1}


def test_farkli_vkn_birlesmez(db_path, tmp_path):
    c = _db(db_path)
    c.execute("UPDATE suppliers SET vkn='2000000002' WHERE id=1")
    c.commit()
    c.close()
    plan = B.calistir(db_path, uygula=True, gunluk_dizin=str(tmp_path))
    assert plan["sayilar"]["tedarikci_kume_birlesen"] == 0
    assert any(a["varlik"] == "tedarikci" and "VKN" in a["neden"] for a in plan["atlanan"])
    assert _ozet(db_path)["suppliers"] == 3


def test_icerik_farkli_cakisma_kumeyi_atlar(db_path, tmp_path):
    c = _db(db_path)
    # iki firmada AYNI sipariş no + kaynak, FARKLI tutar → birleşince UNIQUE(order_no, company_id, source) çakışır
    c.execute("UPDATE purchase_orders SET order_no='P-3', order_key='P-3' WHERE id=1")
    c.commit()
    c.close()
    once = _ozet(db_path)
    plan = B.calistir(db_path, uygula=True, gunluk_dizin=str(tmp_path))
    assert plan["sayilar"]["firma_kume_birlesen"] == 0
    assert any(a["varlik"] == "firma" and "içerik farklı" in a["neden"] for a in plan["atlanan"])
    sonra = _ozet(db_path)
    assert sonra["companies"] == 3 and sonra["purchase_orders"] == once["purchase_orders"]
    c = sqlite3.connect(db_path)
    assert c.execute("SELECT company_id FROM purchase_orders WHERE id IN (1,2) ORDER BY id").fetchall() == [(1,), (1,)]
    c.close()


def test_icerik_ayni_cakisma_cift_silinir(db_path, tmp_path):
    c = _db(db_path)
    # firma 1'deki P-1'in birebir kopyası firma 2'de (aynı dökümün iki kodla yüklenmesi)
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, "
              "exchange_rate, source, import_run_id, order_key) VALUES(9,'P-1',2,1,'2026-02-10','TRY',1.0,'SA',7,'P-1')")
    c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax) "
              "VALUES(9,10,1,100.0,100.0)")
    c.commit()
    c.close()
    once = _ozet(db_path)
    plan = B.calistir(db_path, uygula=True, gunluk_dizin=str(tmp_path))
    assert plan["sayilar"]["silinen_cift"] == 1
    sonra = _ozet(db_path)
    assert sonra["purchase_orders"] == once["purchase_orders"] - 1 and sonra["order_items"] == once["order_items"] - 1
    g = json.load(open(plan["gunluk"], encoding="utf-8"))
    sil = next(k for k in g["birlesen"] if k["varlik"] == "firma")["silinen"]
    assert sil[0]["satir"]["id"] == 1 and sil[0]["cocuklar"]["order_items.order_id"][0]["amount_excl_tax"] == 100.0


def test_idempotent(db_path, tmp_path):
    _db(db_path).close()
    B.calistir(db_path, uygula=True, gunluk_dizin=str(tmp_path / "a"))
    ara = _ozet(db_path)
    plan = B.calistir(db_path, uygula=True, gunluk_dizin=str(tmp_path / "b"))
    assert plan["birlesen"] == [] and plan["gunluk"] is None
    assert _ozet(db_path) == ara and not (tmp_path / "b").exists()


def _gorunen_harcama(uid):
    from app.auth import izinli_firmalar
    from app.database import get_db
    izin = izinli_firmalar({"id": uid})
    conn = get_db()
    try:
        ph = ",".join("?" * len(izin))
        return tuple(conn.execute(f"SELECT COUNT(DISTINCT po.id), SUM(oi.amount_excl_tax) FROM purchase_orders po "
                            f"JOIN order_items oi ON oi.order_id = po.id WHERE po.company_id IN ({ph})",
                                  list(izin)).fetchone())
    finally:
        conn.close()


def test_firma_yetkili_kullanici_ayni_veriyi_gorur(db_path, tmp_path):
    c = _db(db_path)
    c.execute("INSERT INTO users(id, username, password_hash, salt, role, all_companies) VALUES(50,'uyd_tam','x','s','viewer',0)")
    c.execute("INSERT INTO user_companies(user_id, company_id) VALUES(50,1),(50,2)")
    c.commit()
    c.close()
    once = _gorunen_harcama(50)
    assert once == (3, 220.0)
    plan = B.calistir(db_path, uygula=True, gunluk_dizin=str(tmp_path))
    assert plan["sayilar"]["firma_kume_birlesen"] == 1
    assert _gorunen_harcama(50) == once


def test_kismi_firma_yetkisi_kumeyi_atlar(db_path, tmp_path):
    c = _db(db_path)
    c.execute("INSERT INTO users(id, username, password_hash, salt, role, all_companies) VALUES(51,'uyd_kismi','x','s','viewer',0)")
    c.execute("INSERT INTO user_companies(user_id, company_id) VALUES(51,2)")
    c.commit()
    c.close()
    once = _gorunen_harcama(51)
    plan = B.calistir(db_path, uygula=True, gunluk_dizin=str(tmp_path))
    assert any(a["varlik"] == "firma" and "kısmi firma yetkisi" in a["neden"] for a in plan["atlanan"])
    assert _gorunen_harcama(51) == once           # yetki genişlemedi


def test_metinde_anilan_kayit_kumeyi_atlar(db_path, tmp_path):
    c = _db(db_path)
    c.execute("INSERT INTO users(id, username, password_hash, salt, role) VALUES(52,'uyd_g','x','s','viewer')")
    c.execute("INSERT INTO saved_views(user_id, name, screen, state) VALUES(52,'g','siparisler',?)",
              (json.dumps({"surum": 2, "firma": {"kod": "01"}, "f": [], "fk": []}),))
    c.execute("INSERT INTO finding_state(kimlik, kural, kapsam) VALUES('k1','r',?)",
              (json.dumps({"company_id": None, "f": [], "year": None}),))
    c.commit()
    c.close()
    plan = B.calistir(db_path, uygula=True, gunluk_dizin=str(tmp_path))
    assert any(a["varlik"] == "firma" and "saved_views#" in a["neden"] for a in plan["atlanan"])
    assert plan["sayilar"]["tedarikci_kume_birlesen"] == 1     # null kapsam kimseyi anmaz


def test_taninmayan_dolu_referans_sutunu_durdurur(db_path, tmp_path):
    c = _db(db_path)
    c.execute("CREATE TABLE ek_tablo(id INTEGER PRIMARY KEY, firma_kodu TEXT)")
    c.execute("INSERT INTO ek_tablo(firma_kodu) VALUES('01')")
    c.commit()
    c.close()
    once = _ozet(db_path)
    with pytest.raises(B.Dur):
        B.calistir(db_path, uygula=True, gunluk_dizin=str(tmp_path))
    assert _ozet(db_path) == once
    assert B.main(["--db", db_path]) == 2
