"""Tur 90-D — Tur 90 taze göz denetimi bulguları (tek paket). Tüm veri UYDURMADIR.

1) Tedarikçi sayısı: süzgeçli (şirket geneli kapsam) ve süzgeçsiz sayım AYNI iptal kuralı (M.tedarikci_sayisi_sql) —
   iptal kalemin tedarikçisi ikinci kaynak sayılmaz; "tek kaynak" bayrağı ile sayı çelişmez.
2) Kilit kişi: liste kümesi boşsa "veri yok" (0 DEĞİL) — yoğunlaşma ile aynı.
3) Hazır rapor: "Fiyat farkı" (seçilen − rakip en düşük) × miktar bir TUTAR; birim fiyat ("fiyat") türünde değil.
4) Fatura günü kuru kümesi iptal kalemi dışlar (iptal kalem kurun kaynağı olmaz).
5) Kur sütunları "kur" türünde: ekran/arama 2–4 ondalık, Excel #,##0.00## (49,8712 → 49,9 değil).
"""
import sqlite3

import pytest

from app.services import hazir_raporlar as H
from app.services.analytics import metrikler as M
from tests.test_t90a2_tek_kaynak import _get, _urun_satirlari

PO1 = "evrak_tipi:PO001"

# ── 1) + 2) ─────────────────────────────────────────────────────────────────────────────────────────────────────────
# Ürün X: T1'den 2 sipariş (aktif, 60.000 TL ≥ eşik) · T2'den 1 sipariş, kalemi İPTAL → şirkette tek kaynak (T1)
TOHUM_IPTAL = """
INSERT INTO companies(id, code, name) VALUES (1, 'U01', 'Uyd Gida');
INSERT INTO suppliers(id, name) VALUES (1, 'Uyd T1'), (2, 'Uyd T2');
INSERT INTO product_categories(id, name, parent_id) VALUES (1, 'Uyd Kok', NULL);
INSERT INTO products(id, code, name, category_id) VALUES (10, 'UY-X', 'Uyd Urun X', 1);
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, buyer, order_type)
VALUES
  (1, 'U-1', 1, 1, '2026-03-01', 'TL', NULL, 'Ali', 'PO001'),
  (2, 'U-2', 1, 1, '2026-04-01', 'TL', NULL, 'Ali', 'PO001'),
  (3, 'U-3', 1, 2, '2026-05-01', 'TL', NULL, 'Veli', 'PO001');
INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status, line_status) VALUES
  (101, 1, 10, 1, 30000, 30000, 'OK', NULL),
  (201, 2, 10, 1, 30000, 30000, 'OK', NULL),
  (301, 3, 10, 1, 30000, 30000, 'OK', 'iptal');
"""


@pytest.fixture
def iptalli(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.executescript(TOHUM_IPTAL)
    c.commit()
    c.close()
    return admin_client


@pytest.mark.parametrize("yol", ["/api/products/", "/api/analytics/pareto", "/api/analytics/kraljic"])
def test_iptal_kalemin_tedarikcisi_suzgecli_suzgecsiz_sayilmaz(iptalli, yol):
    hepsi = _urun_satirlari(_get(iptalli, yol))
    po1 = _urun_satirlari(_get(iptalli, yol, f=PO1))          # daraltmayan süzgeç: liste aynı, sayı da aynı olmalı
    assert hepsi[10]["supplier_count"] == po1[10]["supplier_count"] == 1


def test_urunler_tek_kaynak_ve_sayi_celismez(iptalli):
    for q in ({}, {"f": PO1}):
        x = {r["product_id"]: r for r in _get(iptalli, "/api/products/", **q)["data"]}[10]
        assert x["supplier_count"] == 1, q
        assert x.get("single_source"), q                            # bayrak süzgeçle değişmez, sayıyla çelişmez


def test_urun_cekmecesi_tedarikci_sayisi_iptal_disi(iptalli):
    d0 = _get(iptalli, "/api/analytics/product/10")
    d1 = _get(iptalli, "/api/analytics/product/10", f=PO1)
    assert d0["supplier_count"] is None and len(d0["supplier_comparison"]) == 1   # süzgeçsiz: arayüz listeden sayar
    assert d1["supplier_count"] == 1 and len(d1["supplier_comparison"]) == 1


def test_kapsam_tedarikci_sayisi_tek_tanim():
    import inspect
    assert "tedarikci_sayisi_sql()" in inspect.getsource(M.kapsam_tedarikci_sayilari)
    assert M.iptal_disi("oi") in M.tedarikci_sayisi_sql()


def test_kilit_kisi_bos_listede_veri_yok(iptalli):
    """Süzgece uyan alım yok (var olmayan evrak tipi ≈ alımı olmayan kullanıcının "Benim verilerim"): 0 DEĞİL, veri yok."""
    t = _get(iptalli, "/api/analiz/risk-turleri", f="evrak_tipi:PO999")["turler"]
    assert t["yogunlasma"]["veri_yok"] is True and t["yogunlasma"]["sayi"] is None
    assert t["kilit_kisi"]["veri_yok"] is True and t["kilit_kisi"]["sayi"] is None
    # süzgeçsiz: hesap yapılır (grup var, en az sipariş sayısının altında) → sayı 0 gerçek sonuçtur, veri yok değil
    k = _get(iptalli, "/api/analiz/risk-turleri")["turler"]["kilit_kisi"]
    assert k["veri_yok"] is False and k["sayi"] == 0


# ── 3) + 5) hazır rapor sütun türleri ───────────────────────────────────────────────────────────────────────────────

def _sutunlar():
    for r in H.RAPORLAR:
        t = getattr(r, "tablo", None)
        for c in (t.sutunlar if t else []):
            yield r.id, c


# "fiyat" (anlamlı basamak) yalnız BİRİM fiyat sütununda: kaynağı birim fiyat (ya da iki birim fiyatın farkı) olan anahtarlar
BIRIM_FIYAT_SUTUNLARI = {"son_fiyat", "alim_fiyat", "teklif_en_dusuk", "teklif_ort", "alim_teklif_farki", "ort_fiyat",
                         "kiyas_fiyat", "diger_fiyat", "siparis_br", "fatura_br"}


def test_fiyat_farki_tutar_birim_fiyat_degil():
    c = {c.anahtar: c for rid, c in _sutunlar() if rid == "sart-farki"}
    assert c["fiyat_farki"].tur == "num" and c["toplam_farki"].tur == "num"


def test_fiyat_turu_yalniz_birim_fiyat_sutununda():
    yanlis = [(rid, c.anahtar) for rid, c in _sutunlar() if c.tur == "fiyat" and c.anahtar not in BIRIM_FIYAT_SUTUNLARI]
    assert yanlis == []


def test_kur_sutunlari_kur_turunde():
    kur = [(rid, c.anahtar, c.tur) for rid, c in _sutunlar() if c.anahtar in ("kur", "fatura_kuru")]
    assert kur and all(t == "kur" for _, _, t in kur), kur
    assert H._VERI_EKRAN_TURU["kur"] == "sayi"


def test_kur_turu_ekran_arama_ve_excel_dort_ondalik():
    from app.routers import export as E
    from app.routers import raporlar as RR
    assert "49,8712" in RR._ekran_bicimleri(49.8712, "kur")
    assert "50,00" in RR._ekran_bicimleri(50.0, "kur")
    assert RR._TF_TURU["kur"] == "sayi"
    assert RR._EXCEL_TURU["kur"][0] == "num" and E.NUM_FMT == "#,##0.00##"   # Excel 2–4 ondalık


# ── 4) fatura günü kuru kümesi iptal kalemi dışlar ──────────────────────────────────────────────────────────────────
# Kalem 11 (sipariş 2026-03-01, EUR kur 35) 2026-04-10 TL faturalı; o gün aynı firmada EUR kuru taşıyan TEK sipariş
# FK-IPTAL (kur 50) ve kalemi iptal → fatura günü kuru BİLİNMİYOR. Kalem 51 (04-14) FK-OK (kur 50, aktif) → 50.
TOHUM_FK = """
INSERT INTO companies(id, code, name) VALUES (1, 'U01', 'Uyd A');
INSERT INTO suppliers(id, name) VALUES (1, 'Uyd T1');
INSERT INTO products(id, code, name) VALUES (10, 'UY-X', 'Uyd X');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, order_date, approval_date, currency, exchange_rate) VALUES
  (1, 'K-1', 1, 1, '2026-03-01', '2026-03-01', 'EUR', 35),
  (5, 'K-5', 1, 1, '2026-03-01', '2026-03-01', 'EUR', 35),
  (90, 'FK-IPTAL', 1, 1, '2026-04-10', '2026-04-10', 'EUR', 50),
  (95, 'FK-OK', 1, 1, '2026-04-14', '2026-04-14', 'EUR', 50);
INSERT INTO order_items(id, order_id, product_id, quantity, received_qty, unit_price, amount_excl_tax, delivery_status,
                        line_status, invoice_unit_price, invoice_date, invoice_status) VALUES
  (11, 1, 10, 10, 10, 4, 40, 'OK', NULL, 200, '2026-04-10', 'OK'),
  (51, 5, 10, 10, 10, 4, 40, 'OK', NULL, 200, '2026-04-14', 'OK'),
  (901, 90, 10, 1, 0, 1, 1, NULL, 'iptal', NULL, NULL, NULL),
  (951, 95, 10, 1, 0, 1, 1, NULL, NULL, NULL, NULL, NULL);
"""


def test_fatura_gunu_kuru_iptal_kalemden_turemez(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.executescript(TOHUM_FK)
    c.commit()
    fk = dict(c.execute(f"SELECT oi.id, {M.fatura_gunu_kuru_sql()} FROM order_items oi "
                        f"JOIN purchase_orders po ON po.id = oi.order_id WHERE oi.id IN (11, 51)").fetchall())
    c.close()
    assert fk[11] is None and fk[51] == 50
    # sınıflayıcı da (Python yolu SQL'in seçtiği kuru okur) aynı: kalem 11'de kullanılan fatura günü kuru yok
    it = {x["id"]: x for x in _get(admin_client, "/api/orders/1")["items"]}[11]
    assert it.get("fatura_gunu_kuru") is None
    it51 = {x["id"]: x for x in _get(admin_client, "/api/orders/5")["items"]}[51]
    assert it51.get("fatura_gunu_kuru") == 50
