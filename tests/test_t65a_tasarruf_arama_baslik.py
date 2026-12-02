"""Tur 65-A — (1) Tasarruf sekmesi araması (liste + Excel aynı süzme), (3) "1250,5" tek ondalık terim,
(4) tüm ekran Excel'lerinde kısa başlık + "Açıklamalar". Veriler UYDURMA."""
import io
import sqlite3

import pytest
from openpyxl import load_workbook

from app.routers import export as E
from app.services import arama as A
from app.services.kisaltmalar import KISA_EN_COK


def _tohum(db_path):
    c = sqlite3.connect(db_path)
    c.executescript("""
        INSERT INTO companies(id, code, name) VALUES (1, 'K01', 'İzmir Merkez');
        INSERT INTO suppliers(id, name, vkn, supplier_code) VALUES
            (1, 'ILGAZ Döküm', '1234567890', 'T-001'), (2, 'Çınar Kimya', '2222222222', 'T-002');
        INSERT INTO product_categories(id, name) VALUES (1, 'Hammadde');
        INSERT INTO products(id, code, name, category_id, unit) VALUES
            (1, 'HM-501', 'Isıl Boya', 1, 'KG'), (2, 'HM-777', 'Vida M8', 1, 'AD');
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate,
            internal_req_no, source) VALUES
            (1, 'SA-4401', 1, 2, '2026-03-12', 'TRY', 1, 'TLP-81', 'SA'),
            (2, 'SA-4402', 1, 2, '2026-04-20', 'TRY', 1, 'TLP-82', 'SA');
        INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax) VALUES
            (1, 1, 25, 'KG', 61.5, 1537.5), (2, 2, 400, 'AD', 3.5, 1400);
        INSERT INTO quotes(internal_req_no, supplier_id, company_id, product_id, price, unit, quantity, currency,
            quote_date) VALUES ('TLP-81', 1, 1, 1, 50.02, 'KG', 25, 'TRY', '2026-03-05'),
                               ('TLP-81', 2, 1, 1, 61.5, 'KG', 25, 'TRY', '2026-03-06'),
                               ('TLP-82', 1, 1, 2, 3, 'AD', 400, 'TRY', '2026-04-05'),
                               ('TLP-82', 2, 1, 2, 3.5, 'AD', 400, 'TRY', '2026-04-06');
    """)
    c.commit()
    c.close()


@pytest.fixture
def veri(admin_client, db_path):
    _tohum(db_path)
    return admin_client


def _kodlar(r):
    assert r.status_code == 200, r.text
    return sorted(x["product_code"] for x in r.json()["data"])


# ── (1) Tasarruf araması ────────────────────────────────────────────────────────────────────────────────────────────
def test_tasarruf_aramasiz_iki_urun(veri):
    assert _kodlar(veri.get("/api/quotes/savings")) == ["HM-501", "HM-777"]


@pytest.mark.parametrize("q", ["HM-501", "hm501", "ısıl", "ISIL boya", "1.537,50", "1537,5", "1250,5", "287"])
def test_tasarruf_gorunen_sutunla_bulunur(veri, q):
    """Ürün kodu/adı (katlamalı) ve tutarlar Türkçe yazımla: gerçekleşen 1.537,50 · en ucuz 1.250,50 · tasarruf 287."""
    r = veri.get("/api/quotes/savings", params={"search": q})
    assert _kodlar(r) == ["HM-501"], q
    assert r.json()["total"] == 1
    assert r.json()["tablo_ozet"]["satir"] == 1


def test_tasarruf_arama_ve_terimleri_ve_bos(veri):
    assert _kodlar(veri.get("/api/quotes/savings", params={"search": "vida, 400"})) == ["HM-777"]   # ad VE miktar
    assert _kodlar(veri.get("/api/quotes/savings", params={"search": "boya, vida"})) == []
    r = veri.get("/api/quotes/savings", params={"search": "yokboyle"})
    assert r.json()["total"] == 0 and r.json()["data"] == []


def test_tasarruf_arama_siniri_422(veri):
    assert veri.get("/api/quotes/savings", params={"search": ",".join(f"a{i}" for i in range(25))}).status_code == 422


def test_tasarruf_excel_ayni_suzme(veri):
    r = veri.get("/api/export/savings.xlsx", params={"search": "ısıl"})
    assert r.status_code == 200, r.text
    wb = load_workbook(io.BytesIO(r.content))
    satir = [x for x in wb["Tasarruf"].iter_rows(min_row=2, values_only=True) if any(v is not None for v in x)]
    assert [x[0] for x in satir] == ["HM-501"]
    dayanak = {str(k): v for k, v, *_ in wb["Dayanak"].iter_rows(values_only=True)}
    assert dayanak.get("Filtre: arama") == "ısıl"
    tum = load_workbook(io.BytesIO(veri.get("/api/export/savings.xlsx").content))
    assert len([x for x in tum["Tasarruf"].iter_rows(min_row=2, values_only=True) if any(v is not None for v in x)]) == 2


# ── (3) Rakam,rakam tek ondalık terim ───────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("q, beklenen", [
    ("1250,5", ["1250,5"]),
    ("1.250,50", ["1.250,50"]),
    ("elma, armut", ["elma", "armut"]),
    ("elma,armut", ["elma", "armut"]),
    ("1250,5, vida", ["1250,5", "vida"]),
    ("1250, 5", ["1250", "5"]),
    ("12,ab", ["12", "ab"]),
    ("ab,12", ["ab", "12"]),
    ("1250,5;vida", ["1250,5", "vida"]),
    ("tedarikçi: ILGAZ, 50,02", ["tedarikçi: ILGAZ", "50,02"]),
])
def test_ondalik_virgul_ayirmaz(q, beklenen):
    assert [t["ham"] for t in A.ayristir(q)] == beklenen


def test_ondalik_terim_sayi_alanini_bulur():
    t = A.ayristir("1250,5")[0]
    assert A.alan_skoru(t["bit"], t["numara"], 1250.5) > 0
    assert A.alan_skoru(t["bit"], t["numara"], 1250) == 0      # "1250,5" artık "1250" VE "5" değil


# ── (4) Ekran Excel'leri kısa başlık ────────────────────────────────────────────────────────────────────────────────
def test_kisa_ekran_tablolari_ek_tablolar_ve_cakisma():
    g = lambda r: r
    ana = E.EkranTablosu("Ana", [("Harcama TL (kur çevrimli)", "money", 14, g), ("Firma", "text", 10, g)], [])
    ek1 = E.EkranTablosu("Ek", [("Maruz kalan harcama", "money", 14, g)], [])
    ek2 = E.EkranTablosu("Ek2", [("Harcama TL (kur hariç)", "money", 14, g)], [])   # aynı kısa, başka tam ad
    a, ekler, ac = E.kisa_ekran_tablolari(ana, [ek1, ek2])
    assert [s[0] for s in a.sutunlar] == ["Harcama TL", "Firma"]
    assert [s[0] for s in ekler[0].sutunlar] == ["Maruz kalan"]
    assert [s[0] for s in ekler[1].sutunlar] == ["Harcama TL (kur hariç)"]     # çakışma: tam başlık korunur
    assert ac[0] == E.ACIKLAMALAR
    harita = {r[0]: r[1] for r in ac[2]}
    assert harita == {"Harcama TL": "Harcama TL (kur çevrimli)", "Maruz kalan": "Maruz kalan harcama"}
    assert a.sutunlar[0][3] is g                                                 # değer okuyucu değişmez


def test_kisa_ekran_tablolari_baska_sayfanin_tam_basligi():
    """Kısa, başka sayfadaki bir sütunun TAM başlığına eşitse kullanılmaz (Açıklamalar dosya genelinde tek sözlük)."""
    g = lambda r: r
    ana = E.EkranTablosu("Ana", [("Maruz kalan", "int", 10, g)], [])
    ek = E.EkranTablosu("Ek", [("Maruz kalan harcama", "money", 14, g)], [])
    a, ekler, ac = E.kisa_ekran_tablolari(ana, [ek])
    assert [s[0] for s in ekler[0].sutunlar] == ["Maruz kalan harcama"]
    assert ac[2] == []
    # kayıtlı kısa (LISTE_KISA): Kraljic evet/hayır sütunu ABC'nin "Tek kaynak" sayısıyla çakışmaz
    abc = E.EkranTablosu("ABC", [("Tek kaynak", "int", 12, g)], [])
    kr = E.EkranTablosu("Kraljic", [("Tek kaynak (Risk tanımı)", "text", 14, g)], [])
    _a, ekler, ac = E.kisa_ekran_tablolari(abc, [kr])
    assert [s[0] for s in ekler[0].sutunlar] == ["Tek kaynak mı"]
    assert {r[0]: r[1] for r in ac[2]} == {"Tek kaynak mı": "Tek kaynak (Risk tanımı)"}


@pytest.mark.parametrize("uc", ["harcama", "fiyat", "portfoy", "ozet", "uyum", "performans", "mali-isler", "nakliye",
                                "veri-kapsami", "yonetici"])
def test_ekran_excel_basliklari_kisa(veri, uc):
    r = veri.get(f"/api/export/{uc}.xlsx")
    if r.status_code in (403, 404, 409):
        pytest.skip(f"{uc}: {r.status_code} (kilit/izin)")
    assert r.status_code == 200, r.text
    wb = load_workbook(io.BytesIO(r.content))
    ac = ({str(k): v for k, v, *_ in wb[E.ACIKLAMALAR].iter_rows(min_row=2, values_only=True)}
          if E.ACIKLAMALAR in wb.sheetnames else {})
    uzun = []
    for ws in wb.worksheets:
        if ws.title in ("Dayanak", E.ACIKLAMALAR):
            continue
        bas = next(ws.iter_rows(min_row=1, max_row=1, values_only=True), ())
        uzun += [(ws.title, h) for h in bas if isinstance(h, str) and len(h) > KISA_EN_COK]
        for h in bas:
            if isinstance(h, str) and h in ac:
                assert len(ac[h]) >= len(h)
    assert uzun == [], uzun
