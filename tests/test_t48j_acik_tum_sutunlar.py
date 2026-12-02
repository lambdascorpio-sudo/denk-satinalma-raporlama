"""Tur 48-J — Açık siparişler: kalemin TÜM alanları Sütunlar menüsünde + fatura kuyruğunda Fatura no / Sipariş tarihi.

karar: "sütunlar hâlâ yetersiz" · "sapmada ilgili fatura no da gelmiyor; fatura numarasına göre muhasebeye soracağım".
- Liste satırı `ham` taşır = kalem kataloğunun KENDİ gövdesi (orders.kalem_sorgusu, ek="hepsi") — talep eden kuralı tek
  kaynak (filters.talep_eden_sql: dosya değeri > talep dökümü), yeni formül yok.
- Excel: `sutunlar=` görünür sütunlar; verilmezse varsayılan (fatura kuyruğunda Sipariş Tarihi + Fatura No dahil).
- Fatura PB veride yok → `fatura_pb` TAHMİN (orders.kalem_kur_alanlari 'fatura_para_birimi' ile aynı kural).
Fikstür t47f (UYDURMA).
"""
import io

import openpyxl
import pytest

from tests.test_t47f_acik_siparis import TOHUM, _x

LISTE = "/api/acik-siparisler/liste"
EXCEL = "/api/acik-siparisler/excel"

TALEP = """
INSERT INTO requisitions(id, req_no, req_key, company_id, requestor, request_date)
  VALUES(1, 'T-77', 'T-77', 1, 'Uyd Talepci', '2026-05-20');
UPDATE order_items SET req_no = 'T-77', req_key = 'T-77' WHERE id = 201;
UPDATE purchase_orders SET requestor = NULL WHERE id = 1;
UPDATE purchase_orders SET requestor = 'Uyd Dosya Talepci' WHERE id = 2;
UPDATE order_items SET invoice_no = 'F-1;F-9; F-1' WHERE id = 201;
"""


@pytest.fixture
def tohum(db_path, admin_client):
    _x(db_path, TOHUM)
    _x(db_path, TALEP)
    return db_path


def _liste(c, **q):
    r = c.get(LISTE, params={"limit": 500, **q})
    assert r.status_code == 200, r.text
    return r.json()


def _sayfa(content, ad):
    wb = openpyxl.load_workbook(io.BytesIO(content))
    ws = wb[ad]
    rows = list(ws.iter_rows(values_only=True))
    return list(rows[0]), [dict(zip(rows[0], r)) for r in rows[1:]]


def test_ham_talep_eden_orders_kalem_sorgusuyla_ayni(tohum, admin_client):
    """Talep eden: 201 (sipariş 1, dosyası boş) talep dökümünden; 202 (sipariş 2) dosya değeri — orders kalem gövdesi ve
    sipariş çekmecesi (skaler biçim) ile AYNI değer."""
    from app.database import get_db
    from app.routers.orders import kalem_sorgusu
    d = _liste(admin_client, kuyruk="fatura", alt="fiyat")
    ham = {r["item_id"]: r["ham"] for r in d["satirlar"]}
    assert {201, 202} <= set(ham)
    conn = get_db()
    try:
        cte, p = kalem_sorgusu(conn, item_ids=[201, 202], ek={"requestor"})
        ref = {r[0]: r[1] for r in conn.execute(f"{cte} SELECT item_id, requestor FROM k", p)}
    finally:
        conn.close()
    assert ref == {201: "Uyd Talepci", 202: "Uyd Dosya Talepci"}
    assert {i: ham[i]["requestor"] for i in (201, 202)} == ref
    # sipariş çekmecesi (skaler talep_eden_sql) aynı
    assert admin_client.get("/api/orders/1").json()["order"]["requestor"] == "Uyd Talepci"
    # talep no + sipariş / onay tarihi + ürün kodu + tedarikçi kodu da ham'da
    h = ham[201]
    assert (h["req_no"], h["order_date"], h["approval_date"], h["product_code"], h["supplier_code"]) == \
        ("T-77", "2026-06-01", "2026-06-02", "UY-1", "T-1")


def test_satir_siparis_tarihi_ve_fatura_no_her_kuyrukta(tohum, admin_client):
    s = {r["item_id"]: r for r in _liste(admin_client, kuyruk="fatura", alt="fiyat")["satirlar"]}
    assert s[201]["order_date"] == "2026-06-01" and s[201]["invoice_no"] == "F-1;F-9; F-1"
    g = _liste(admin_client, kuyruk="gecikmis")["satirlar"]
    assert g and all("order_date" in r and "ham" in r for r in g)
    b = [r for r in _liste(admin_client, kuyruk="baglanti", kural="d")["satirlar"] if r.get("item_id") == 201]
    assert b and b[0]["invoice_no"] == "F-1;F-9; F-1" and b[0]["order_date"] == "2026-06-01" and b[0]["ham"]["item_id"] == 201


def test_fatura_nolari_coklu_virgulle():
    from app.services.analytics.acik_siparis import fatura_nolari
    assert fatura_nolari("F-1;F-9; F-1") == "F-1, F-9"
    assert fatura_nolari("F-1\nF-2|F-3,F-2") == "F-1, F-2, F-3"
    assert fatura_nolari(None) is None and fatura_nolari(" ; ") is None


def test_excel_varsayilan_fatura_kuyrugunda_siparis_tarihi_ve_fatura_no(tohum, admin_client):
    r = admin_client.get(EXCEL, params={"kuyruk": "fatura", "alt": "fiyat"})
    assert r.status_code == 200, r.text
    bas, rows = _sayfa(r.content, "Fatura sapmaları")
    assert "Sipariş Tarihi" in bas and "Fatura No" in bas
    assert bas.index("Sipariş Tarihi") < bas.index("Fatura Tarihi") < bas.index("Fatura No")   # fatura tarihinin yanında
    s201 = next(x for x in rows if x["Fatura No"] and "F-9" in x["Fatura No"])
    assert s201["Fatura No"] == "F-1, F-9"
    bas_b, _ = _sayfa(admin_client.get(EXCEL, params={"kuyruk": "baglanti"}).content, "Yanlış bağlanma şüphesi")
    assert "Sipariş Tarihi" in bas_b and "Fatura No" in bas_b


def test_excel_gorunur_sutunlar(tohum, admin_client):
    """Görünür: Sipariş no, Fatura no, Talep eden, Fatura PB (tahmin) — Satınalmacı / Ürün gizli → Excel'de yok; bağlam
    sütunları (tedarikçi kodu, PB) kalır; Talep eden değeri ham'dan (ekranla aynı)."""
    r = admin_client.get(EXCEL, params={"kuyruk": "fatura", "alt": "fiyat",
                                        "sutunlar": "order_no,invoice_no,requestor,kuyruk_fatura_pb"})
    assert r.status_code == 200, r.text
    bas, rows = _sayfa(r.content, "Fatura sapmaları")
    assert "Satınalmacı" not in bas and "Ürün" not in bas and "Sipariş Tarihi" not in bas
    # Tur 48-L: başlık "Fatura PB" (tahmin hücrede "(tahmin)" ekiyle yazılır)
    assert {"Sipariş No", "Tedarikçi Kodu", "Para Birimi", "Fatura No", "Talep eden", "Fatura PB"} <= set(bas)
    assert bas.index("Fatura No") < bas.index("Talep eden") < bas.index("Fatura PB")     # ekran (seçim) sırası
    s201 = next(x for x in rows if x["Fatura No"] == "F-1, F-9")
    assert s201["Talep eden"] == "Uyd Talepci" and s201["Fatura PB"] == "TL (tahmin)"


def test_excel_bilinmeyen_sutun_400(tohum, admin_client):
    for s in ("order_no,yok_boyle", "kuyruk_yok"):
        r = admin_client.get(EXCEL, params={"kuyruk": "fatura", "alt": "fiyat", "sutunlar": s})
        assert r.status_code == 400, (s, r.text)


def test_fatura_pb_tahmini_kalem_cekmecesiyle_ayni_ve_filtrelenir(tohum, admin_client):
    """204: USD kalem, fatura TL yazılmış (300 = 10 × 30) → 'TL'; 201: TL kalem → 'TL'; fatura fiyatı olmayan → boş.
    Kural kalem çekmecesinin (orders.kalem_kur_alanlari 'fatura_para_birimi') aynısı."""
    from app.database import get_db
    from app.routers.orders import kalem_kur_alanlari
    conn = get_db()
    try:
        for kuyruk, alt in (("fatura", "fiyat"), ("fatura", "faturasiz"), ("gecikmis", None)):
            for s in _liste(admin_client, kuyruk=kuyruk, **({"alt": alt} if alt else {}))["satirlar"]:
                i = conn.execute("SELECT oi.currency, oi.exchange_rate, oi.invoice_unit_price, oi.unit_price, "
                                 "oi.received_qty, oi.invoice_status, po.currency AS pc, po.exchange_rate AS pk "
                                 "FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id WHERE oi.id = ?",
                                 (s["item_id"],)).fetchone()
                a = kalem_kur_alanlari({"currency": i["pc"], "exchange_rate": i["pk"]}, dict(i))
                beklenen = None if a["fatura_fiyat_sinifi"] is None else a["fatura_para_birimi"]
                if beklenen is not None:
                    from app.services.analytics import metrikler as M
                    beklenen = M.para_birimi(beklenen)
                assert s["fatura_pb"] == beklenen, (kuyruk, alt, s["item_id"])
    finally:
        conn.close()
    d = _liste(admin_client, kuyruk="fatura", alt="fiyat", tf="kuyruk_fatura_pb:in:TL")
    assert d["satirlar"] and all(r["fatura_pb"] == "TL" for r in d["satirlar"])
    v = _liste(admin_client, kuyruk="fatura", alt="fiyat", deger_sutun="kuyruk_fatura_pb", limit=1)["degerler"]
    assert {x["deger"] for x in v["degerler"]} == {"TL"}
