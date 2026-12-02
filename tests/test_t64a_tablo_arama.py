"""Tur 64-A — liste araması GÖRÜNEN HER SÜTUNDA (karar: "sip no, tedarikçi adı, ürün adı, tutar vs ne yazarsa").
Genel tarayıcı: her liste ucunda (siparişler, kalemler, tedarikçiler, ürünler, talepler, teklifler, açık siparişler)
hedef satırın varsayılan görünen her sütun değeri ekrandaki Türkçe yazımıyla aranır → hedef satır sonuçta olmalı.
Ayrıca: sayı biçimleri, İ/ı, Excel aynı süzme. Veriler UYDURMA."""
import io
import sqlite3

import pytest

from app.services import arama as A


def _tohum(db_path):
    c = sqlite3.connect(db_path)
    c.executescript("""
        INSERT INTO companies(id, code, name) VALUES (1, 'K01', 'İzmir Merkez'), (2, 'K02', 'Bursa Şube');
        INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES
            (1, 'ILGAZ Döküm', '1234567890', 'T-001'), (2, 'Çınar Kimya', '2222222222', 'T-002');
        INSERT INTO product_categories(id, name) VALUES (1, 'Hammadde');
        INSERT INTO products(id, code, name, category_id, unit) VALUES
            (1, 'HM-501', 'Isıl Boya', 1, 'KG'), (2, 'HM-777', 'Vida M8', 1, 'AD');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, order_type,
            currency, exchange_rate, source, internal_req_no, rfq_no, requestor) VALUES
            (1, 'SA-4401', 1, 1, '2026-03-12', '2026-03-12', 'PO001', 'TRY', 1, 'SA', 'TLP-81', 'RFQ-31', 'İlker'),
            (2, 'SA-4402', 2, 2, '2026-04-20', '2026-04-20', 'PO001', 'TRY', 1, 'SA', NULL, NULL, 'Aslı');
        INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax, promised_date) VALUES
            (1, 1, 25, 50.02, 1250.5, '2026-09-30'), (2, 2, 400, 3, 1200, '2026-10-30');
        INSERT INTO requisitions(req_no, company_id, product_id, quantity, request_date, requestor) VALUES
            ('TLP-81', 1, 1, 25, '2026-03-02', 'İlker'), ('TLP-82', 2, 2, 400, '2026-04-02', 'Aslı');
        INSERT INTO quotes(rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, currency,
            quote_date) VALUES ('RFQ-31', 'TLP-81', 1, 1, 1, 50.02, 25, 'TRY', '2026-03-05'),
                               ('RFQ-31', 'TLP-81', 2, 1, 1, 61.5, 25, 'TRY', '2026-03-06'),
                               ('RFQ-32', 'TLP-82', 2, 2, 2, 3, 400, 'TRY', '2026-04-05');
    """)
    c.commit()
    c.close()


@pytest.fixture
def veri(admin_client, db_path):
    _tohum(db_path)
    return admin_client


def _tr(v):
    """Ekranın yazımı: sayı Türkçe ("1.250,50"; tam sayı "1.250"), ISO tarih gg.aa.yyyy, diğerleri olduğu gibi."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        if float(v).is_integer():
            return f"{int(v):,}".replace(",", ".")
        return f"{v:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    s = str(v)
    if len(s) >= 10 and s[4] == "-" and s[7] == "-" and s[:4].isdigit():
        return f"{s[8:10]}.{s[5:7]}.{s[:4]}"
    return s


def _veri(r):
    j = r.json()
    return j.get("data", j.get("satirlar", j.get("groups", [])))


# (uç, tablo kataloğu, satır kimliği alanı, ek sorgu) — görünen sütun = katalogda varsayılan görünür + satırda dolu
UCLAR = [
    ("/api/orders/", "siparisler", "id", {}),
    ("/api/orders/items", "kalemler", "item_id", {}),
    ("/api/suppliers/", "tedarikciler", "id", {}),
    ("/api/products/", "urunler", "product_id", {}),
    ("/api/talepler/", "talepler", "kalem_id", {}),
    ("/api/quotes/comparisons", "teklifler", "key", {}),
]
# durum / evet-hayır sütunları ekranda kod değil ad gösterir (ad araması ayrıca: test_durum_adi_*); hesaplanan pay/sınıf
# değerleri satır kümesine göre değişir (aranınca küme değişir → değer de) — tarayıcı dışı
ATLA_TUR = ("durum", "evet_hayir")
ATLA = {"share_pct", "cumulative_pct", "abc_class", "deviation_pct", "spread_pct", "competition", "bekleme_gun"}


@pytest.mark.parametrize("uc,tablo,kimlik,ek", UCLAR)
def test_her_gorunen_sutun_aranir(veri, uc, tablo, kimlik, ek):
    kat = veri.get(f"/api/tablolar/{tablo}/sutunlar").json()["sutunlar"]
    gorunen = [s for s in kat if s["varsayilan_gorunur"] and s["tur"] not in ATLA_TUR and s["anahtar"] not in ATLA]
    rows = _veri(veri.get(uc, params=ek))
    assert rows, uc
    denenen, kacan = 0, []
    for hedef in rows:
        for s in gorunen:
            v = hedef.get(s["anahtar"])
            q = _tr(v) if v not in (None, "") else None
            if not q or not A.bitisik(q):
                continue
            r = veri.get(uc, params={**ek, "search": q})
            assert r.status_code == 200, (uc, q, r.text)
            if hedef[kimlik] not in {x[kimlik] for x in _veri(r)}:
                kacan.append((s["anahtar"], q))
            denenen += 1
    assert denenen >= len(rows) * 3, (uc, denenen)
    assert not kacan, (uc, kacan)


@pytest.mark.parametrize("q", ["1250,5", "1.250,50", "1.250,5", "1250.5"])
def test_tutar_turkce_yazim_siparis_ve_kalem(veri, q):
    assert {o["order_no"] for o in _veri(veri.get("/api/orders/", params={"search": q}))} == {"SA-4401"}
    assert {o["order_no"] for o in _veri(veri.get("/api/orders/items", params={"search": q}))} == {"SA-4401"}


@pytest.mark.parametrize("q", ["12.03.2026", "2026-03-12"])
def test_tarih_gg_aa_yyyy(veri, q):
    assert {o["order_no"] for o in _veri(veri.get("/api/orders/", params={"search": q}))} == {"SA-4401"}


@pytest.mark.parametrize("q", ["ılgaz", "ILGAZ", "ilgaz", "İLGAZ"])
def test_turkce_i_harfleri(veri, q):
    assert {o["order_no"] for o in _veri(veri.get("/api/orders/", params={"search": q}))} == {"SA-4401"}
    assert [s["name"] for s in _veri(veri.get("/api/suppliers/", params={"search": q}))] == ["ILGAZ Döküm"]


def test_tedarikci_toplam_tutariyla(veri):
    # tedarikçi satırının tutar sütunu (süzgeçli toplam, TL) Türkçe yazımla
    assert [s["name"] for s in _veri(veri.get("/api/suppliers/", params={"search": "1.250,50"}))] == ["ILGAZ Döküm"]


def test_terimler_ve(veri):
    assert {o["order_no"] for o in _veri(veri.get("/api/orders/", params={"search": "ılgaz, 1250"}))} == {"SA-4401"}
    assert _veri(veri.get("/api/orders/", params={"search": "ılgaz, 4402"})) == []


def test_ara_ekrani_davranisi_degismedi(veri):
    """Ctrl K (Ara) dizini liste aramasından ayrıdır: sipariş tutarı Ara'da sipariş bulmaz (yalnız liste kuralı genişledi)."""
    j = veri.get("/api/ara", params={"q": "1250"}).json()
    assert not any(g["tur"] == "siparis" for g in j["gruplar"])


def _xlsx_satirlari(r):
    from openpyxl import load_workbook
    assert r.status_code == 200, r.text
    wb = load_workbook(io.BytesIO(r.content), read_only=True)
    return [[c for c in row] for ws in wb.worksheets for row in ws.iter_rows(values_only=True)]


@pytest.mark.parametrize("uc,xlsx,q", [
    ("/api/orders/", "/api/export/orders.xlsx", "1.250,50"),
    ("/api/suppliers/", "/api/export/suppliers.xlsx", "ılgaz"),
])
def test_excel_ayni_suzme(veri, uc, xlsx, q):
    liste = _veri(veri.get(uc, params={"search": q}))
    satirlar = _xlsx_satirlari(veri.get(xlsx, params={"search": q}))
    metin = "\n".join(" ".join("" if c is None else str(c) for c in s) for s in satirlar)
    assert len(liste) == 1
    hedef = liste[0].get("order_no") or liste[0].get("name")
    assert hedef in metin
    baska = "SA-4402" if uc == "/api/orders/" else "Çınar Kimya"
    assert baska not in metin


def test_acik_siparisler_aramasi(veri):
    tum = veri.get("/api/acik-siparisler/liste", params={"kuyruk": "gelecek", "alt": "tumu"})
    assert tum.status_code == 200, tum.text
    satirlar = tum.json().get("satirlar") or []
    if not satirlar:
        pytest.skip("kuyrukta açık kalem yok (uydurma veride termin tanımı)")
    r = veri.get("/api/acik-siparisler/liste", params={"kuyruk": "gelecek", "alt": "tumu", "search": "ılgaz"})
    assert r.status_code == 200, r.text
    no = {s.get("siparis_no") or s.get("order_no") for s in r.json()["satirlar"]}
    assert no and no <= {"SA-4401"}, no
    x = veri.get("/api/acik-siparisler/excel", params={"kuyruk": "gelecek", "alt": "tumu", "search": "ılgaz"})
    metin = "\n".join(" ".join("" if c is None else str(c) for c in s) for s in _xlsx_satirlari(x))
    assert "SA-4402" not in metin


def test_bicimler():
    assert A.bicimler(1250.5) == ("1250.5", "1.250,50")
    assert A.bicimler(1250) == ("1250", "1.250,00", "1.250")
    assert A.bicimler("2026-03-12") == ("2026-03-12", "12.03.2026")
    assert A.bicimler("SA-1") == ("SA-1",)
    assert A.alan_skoru(A.bitisik("12.03.2026"), None, "2026-03-12 10:00:00") > 0
