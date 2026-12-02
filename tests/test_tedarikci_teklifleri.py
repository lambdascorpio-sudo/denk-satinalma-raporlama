"""Tur 79-B: tedarikçinin teklif SATIRLARI ucu ve grup ucundaki satır durumu. Uydurma fixture (test_teklif._seed)."""
import sqlite3

import pytest

from tests.test_teklif import _seed


@pytest.fixture
def qc(admin_client, db_path):
    _seed(db_path)
    return admin_client, db_path


def _ekle_talepsiz(db_path, supplier_id):
    con = sqlite3.connect(db_path)
    p = con.execute("SELECT product_id, company_id FROM quotes WHERE product_id IS NOT NULL LIMIT 1").fetchone()
    con.execute("INSERT INTO quotes (company_id, supplier_id, product_id, price, currency, quote_date, quantity) "
                "VALUES (?, ?, ?, 10, 'TL', '2026-05-05', 3)", (p[1], supplier_id, p[0]))
    con.commit()
    con.close()


def _tedarikciler(db_path):
    con = sqlite3.connect(db_path)
    ids = [r[0] for r in con.execute("SELECT DISTINCT supplier_id FROM quotes WHERE supplier_id IS NOT NULL")]
    con.close()
    return ids


def test_talep_nosuz_sessiz_dusmez_karar_yok(qc):
    client, db = qc
    sid = _tedarikciler(db)[0]
    once = client.get(f"/api/suppliers/{sid}/quotes").json()
    _ekle_talepsiz(db, sid)
    r = client.get(f"/api/suppliers/{sid}/quotes").json()
    assert r["total"] == once["total"] + 1
    t = [x for x in r["data"] if x["talep_yok"]]
    assert len(t) == 1 and t[0]["durum"] == "karar_yok" and t[0]["grup_key"] is None
    assert t[0]["fark_en_dusuk_pct"] is None


def test_ozet_satirlarla_tutar_ve_sayfalama(qc):
    client, db = qc
    for sid in _tedarikciler(db):
        r = client.get(f"/api/suppliers/{sid}/quotes", params={"page_size": 1}).json()
        oz = r["ozet"]
        assert oz["toplam"] == r["total"] == oz["kazanilan"] + oz["kaybedilen"] + oz["karar_yok"]
        assert len(r["data"]) <= 1


def test_siralama_yeni_eski_tarihsiz_sonda(qc):
    client, db = qc
    for sid in _tedarikciler(db):
        d = client.get(f"/api/suppliers/{sid}/quotes").json()["data"]
        tarihli = [x["tarih"] for x in d if x["tarih"]]
        assert tarihli == sorted(tarihli, reverse=True)


def test_grup_kaybeden_durumu_tek_kural(qc):
    """Kaybeden sayısı satır durumlarıyla aynı; kazananı olmayan grupta sahte kaybeden yok."""
    client, _ = qc
    gruplar = client.get("/api/quotes/comparisons", params={"page_size": 500}).json()["data"]
    assert gruplar
    for g in gruplar:
        d = client.get(f"/api/quotes/comparisons/{g['key']}").json()
        assert "_ayrinti" not in d["group"]
        kaybeden = [q for q in d["quotes"] if q["durum"] == "kaybetti"]
        assert g["kaybeden_sayisi"] == len(kaybeden)
        if g["link_status"] != "linked":
            assert not kaybeden
        for q in kaybeden:
            assert q["bagli_siparis"] == []


def test_kaybedenler_suzgeci_ve_ozet(qc):
    client, _ = qc
    tum = client.get("/api/quotes/comparisons", params={"page_size": 500}).json()["data"]
    suz = client.get("/api/quotes/comparisons", params={"status": "kaybeden_var", "page_size": 500}).json()["data"]
    assert {g["key"] for g in suz} == {g["key"] for g in tum if g["kaybeden_sayisi"] > 0}
    oz = client.get("/api/quotes/summary").json()
    assert oz["kaybeden_teklif"] == sum(g["kaybeden_sayisi"] for g in tum)
    assert oz["kaybeden_grup"] == len(suz)


def test_kapsam_disi_evrak_yuzunden_dusen_teklif_sayilir(qc):
    """Tur 79: kapsam dışı evrak tipine bağlı grup özetten düşer; düşen teklif SATIRI dayanakta sayılır, toplamla tutar."""
    client, db_path = qc
    c = sqlite3.connect(db_path)
    c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('teklif_analizi_evrak_tipleri', '[\"PO001\"]')")
    c.execute("UPDATE purchase_orders SET order_type = 'PO001'")
    c.execute("UPDATE purchase_orders SET order_type = 'PO006' WHERE company_id = 1 AND internal_req_no = 'T1'")
    dusen = c.execute("SELECT COUNT(*) FROM quotes WHERE company_id = 1 AND internal_req_no = 'T1'").fetchone()[0]
    ham = c.execute("SELECT COUNT(*) FROM quotes WHERE COALESCE(internal_req_no, '') != ''").fetchone()[0]
    c.commit()
    c.close()
    b = client.get("/api/quotes/summary").json()["basis"]
    assert dusen > 0
    assert b["evrak_kapsami"]["dusen_grup"] >= 1
    assert b["evrak_kapsami"]["dusen_teklif"] == dusen
    assert b["quotes_total"] == ham - dusen


def test_evrak_dusmesi_varken_talepsiz_teklif_dayanakta_kalir(qc):
    """Tur 79: evrak düşmesi `no_req_no`yu sıfırlamaz (talepsiz teklif gruba hiç girmez); süzgeçsiz dayanakta sayısı doğru kalır."""
    client, db_path = qc
    c = sqlite3.connect(db_path)
    sup = c.execute("SELECT supplier_id FROM quotes WHERE supplier_id IS NOT NULL LIMIT 1").fetchone()[0]
    c.close()
    _ekle_talepsiz(db_path, sup)
    c = sqlite3.connect(db_path)
    c.execute("INSERT OR REPLACE INTO settings(key, value) VALUES ('teklif_analizi_evrak_tipleri', '[\"PO001\"]')")
    c.execute("UPDATE purchase_orders SET order_type = 'PO001'")
    c.execute("UPDATE purchase_orders SET order_type = 'PO006' WHERE company_id = 1 AND internal_req_no = 'T1'")
    talepsiz = c.execute("SELECT COUNT(*) FROM quotes WHERE COALESCE(internal_req_no, '') = ''").fetchone()[0]
    c.commit()
    c.close()
    b = client.get("/api/quotes/summary").json()["basis"]
    assert talepsiz > 0
    assert b["evrak_kapsami"]["dusen_grup"] >= 1
    assert b["excluded_quotes"]["no_req_no"] == talepsiz


def test_kisitli_kullanici_yetkisiz_firma_teklifini_gormez(qc):
    """Uç yetki listesinde (`_C`): izleyici açar; ortak tedarikçide yalnız yetkili firmanın satırı, yetkisiz firma özette de yok."""
    from fastapi.testclient import TestClient
    from app.main import app
    from tests.test_firma_yetki_detektor import _giris, _izleyici_ac
    admin, db_path = qc
    con = sqlite3.connect(db_path)
    sup, a, urun = con.execute("SELECT supplier_id, company_id, product_id FROM quotes WHERE supplier_id IS NOT NULL LIMIT 1").fetchone()
    b = con.execute("INSERT INTO companies (code, name) VALUES ('YETKISIZ', 'Yetkisiz Firma')").lastrowid
    con.execute("INSERT INTO quotes (company_id, supplier_id, product_id, rfq_no, internal_req_no, internal_req_key, price, currency, "
                "quote_date, quantity) VALUES (?, ?, ?, 'YETKISIZ-RFQ', 'Y-1', 'Y-1', 10, 'TL', '2026-05-05', 3)", (b, sup, urun))
    con.commit()
    con.close()
    tum = admin.get(f"/api/suppliers/{sup}/quotes", params={"page_size": 500}).json()
    assert "YETKISIZ-RFQ" in {r["rfq_no"] for r in tum["data"]}      # koruma testi boş kalmasın
    _izleyici_ac(admin, "kisitli_t", [a])
    izleyici = TestClient(app)
    _giris(izleyici, "kisitli_t", "Gecici-1234", "Kisitli-T-2026")
    r = izleyici.get(f"/api/suppliers/{sup}/quotes", params={"page_size": 500})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["data"] and "YETKISIZ-RFQ" not in {x["rfq_no"] for x in d["data"]}
    kod = {x["company_code"] for x in d["data"]}
    assert len(kod) == 1 and "YETKISIZ" not in kod
    assert d["ozet"]["toplam"] == sum(1 for x in tum["data"] if x["company_code"] in kod) < tum["ozet"]["toplam"]
    assert all("tesis" in x and "tesis_id" in x for x in d["data"])


def test_gorunmeyen_tedarikci_404(qc):
    client, _ = qc
    assert client.get("/api/suppliers/999999/quotes").status_code == 404
