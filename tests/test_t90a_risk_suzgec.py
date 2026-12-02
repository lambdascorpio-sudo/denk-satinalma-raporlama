"""Tur 90-A — karar: "Risk kısmında süzgeç tam doğru çalışmıyor; kullanıcı kendini seçince kendiyle alakasız süzgeçler de
gelebiliyor." Kendini seçmek = "Benim verilerim" (`f=satinalmaci:<kendi adı>`; kişi izni İSTEMEZ, Tur 47-L).
Kök neden: `/api/filters/fields` (süzgeç panelinin alan menüsü) alan süzgeçlerini HİÇ uygulamıyordu (`alanlar=()`) — kendini
seçen kullanıcının panelinde bütün satınalmacıların alanları ve değer sayıları kalıyordu. Risk listesi/sayaçları/sekme
seçenekleri zaten süzgeçliydi; burada kilitlenir (yalnız kendi kayıtları, rozet = liste, süzgeçsiz eski davranış).
Tüm veri UYDURMADIR. Tohum: tests/test_t15d_gecikmis_firma.TOHUM (veri tarihi 2026-06-30) + satınalmacı / ödeme koşulu."""
import sqlite3

import pytest
from fastapi.testclient import TestClient

from tests.test_firma_yetki_detektor import _giris, _izleyici_ac
from tests.test_t15d_gecikmis_firma import TOHUM

ALI = "satinalmaci:Ali"
ALI_SIP = {1, 5}            # Ali: siparişler 1, 5 — tedarikçi 1, firma 1
ALI_TED = {1}
ALI_FIRMA = {1}
# Veli: siparişler 2 (firma 2, ted 2), 3 (firma 1, ted 2), 4 (firma 3, ted 3); ödeme koşulu yalnız Veli'de


@pytest.fixture
def ortam(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.executescript(TOHUM)
    c.executescript("""
        UPDATE purchase_orders SET buyer = 'Ali' WHERE id IN (1, 5);
        UPDATE purchase_orders SET buyer = 'Veli', payment_terms = 'VADE-60' WHERE id IN (2, 3, 4);
        INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, buyer)
        VALUES (6, 'U-6', 2, 3, '2026-06-01', 'TL', NULL, 'Veli');
        INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, delivery_status,
                                invoice_status, received_qty, stock_entry_date, promised_date)
        VALUES (601, 6, 1, 10, 100, 1000, 'OK', 'Hiç', 10, '2026-06-05', '2026-06-04');
    """)
    c.commit()
    c.close()
    uid = _izleyici_ac(admin_client, "ali", tum=True)          # kişi izni YOK: kendi adıyla süzmek izin istemez
    r = admin_client.put(f"/api/auth/users/{uid}", json={"satinalmaci_adlari": ["Ali"]})
    assert r.status_code == 200, r.text
    from app.main import app
    ali = TestClient(app)
    _giris(ali, "ali", "Gecici-1234", "Ali-Kendi-2026")
    return admin_client, ali


def _get(client, yol, **q):
    r = client.get(yol, params=q)
    assert r.status_code == 200, (yol, r.text)
    return r.json()


def _alanlar(d):
    return {x["field"]: x for x in d["fields"]}


# ── 1) kendini seçince Risk listesi ve sayaçları yalnız kendi kayıtları ─────────────────────────────────────────────

def test_kendini_secince_risk_listesi_ve_sayaclari_yalniz_kendi(ortam):
    admin, ali = ortam
    hepsi = _get(ali, "/api/analytics/risk", limit=500)
    benim = _get(ali, "/api/analytics/risk", limit=500, f=ALI)
    # süzgeçsiz kümede Veli'nin kayıtları VAR (aksi halde sınama boş geçerdi)
    assert {o["order_id"] for o in hepsi["old_pending_orders"]} - ALI_SIP
    assert {x["order_id"] for x in hepsi["gecikmis_kalem_items"]} - ALI_SIP
    assert {s["supplier_id"] for s in hepsi["late_invoice_suppliers"]} - ALI_TED
    # kendini seçince: yalnız kendi siparişleri / tedarikçileri
    assert {o["order_id"] for o in benim["old_pending_orders"]} <= ALI_SIP
    assert {x["order_id"] for x in benim["gecikmis_kalem_items"]} <= ALI_SIP
    assert {s["supplier_id"] for s in benim["late_invoice_suppliers"]} <= ALI_TED
    assert {x["item_id"] for x in benim["gecikmis_kalem_items"]} == {101, 102, 103}      # 201, 301 Veli'nin
    t = benim["totals"]
    assert t["gecikmis_kalem"]["count"] == 3 and hepsi["totals"]["gecikmis_kalem"]["count"] == 5
    assert t["old_pending_orders"]["count"] == len(benim["old_pending_orders"])
    assert t["late_invoice_suppliers"]["count"] == len(benim["late_invoice_suppliers"])
    # Risk sekmeleri: gecikmiş açık kalem satırları, onay kaydı boş, yapısal türler
    gk = _get(ali, "/api/analiz/gecikmis-kalem", f=ALI, limit=500)
    assert gk["sayi"] == 3 and {s["order_id"] for s in gk["satirlar"]} <= ALI_SIP
    uy = _get(ali, "/api/analytics/uyum", f=ALI)
    assert {r["order_id"] for r in uy["onaysiz"]["rows"]} <= ALI_SIP
    rt = _get(ali, "/api/analiz/risk-turleri", f=ALI)
    assert rt["turler"]["dovizli_taahhut"]["sayi"] == 0                    # USD siparişler (2, 3) Veli'nin
    assert _get(ali, "/api/analiz/risk-turleri")["turler"]["dovizli_taahhut"]["sayi"] == 2


# ── 2) süzgeç seçenekleri yalnız kapsamdan ──────────────────────────────────────────────────────────────────────────

def test_kendini_secince_sekme_ve_deger_secenekleri_yalniz_kapsamdan(ortam):
    _, ali = ortam
    sec = _get(ali, "/api/analiz/gecikmis-kalem", f=ALI)["secenekler"]
    assert {x["id"] for x in sec["tedarikciler"]} <= ALI_TED
    assert {x["id"] for x in sec["firmalar"]} <= ALI_FIRMA
    ted = _get(ali, "/api/filters/values", field="tedarikci", f=ALI)
    assert {int(v["value"]) for v in ted["values"]} == ALI_TED
    assert {int(v["value"]) for v in _get(ali, "/api/filters/values", field="tedarikci")["values"]} == {1, 2, 3}


def test_kendini_secince_alan_menusu_yalniz_kapsamdan(ortam):
    """Kök neden: alan menüsü (`/api/filters/fields`) alan süzgecini uygulamıyordu."""
    _, ali = ortam
    once = _alanlar(_get(ali, "/api/filters/fields"))
    sonra_d = _get(ali, "/api/filters/fields", f=ALI)
    sonra = _alanlar(sonra_d)
    assert once["tedarikci"]["distinct_values"] == 3 and once["firma_kodu"]["distinct_values"] == 3
    assert sonra["tedarikci"]["distinct_values"] == 1 and sonra["firma_kodu"]["distinct_values"] == 1
    assert sonra["tedarikci"]["total"] == 2                                  # Ali'nin 2 siparişi
    # yalnız başkasının siparişlerinde dolu alan (ödeme koşulu) kendini seçince menüde YOK, "bu kapsamda boş"
    assert "odeme_kosulu" in once and "odeme_kosulu" not in sonra
    assert "odeme_kosulu" in {h["field"] for h in sonra_d["hidden_empty"]}
    assert sonra_d["basis"]["other_filters"] == ["satinalmaci"]


def test_alanin_kendi_suzgeci_kendini_daraltmaz_degerlerle_ayni(ortam):
    admin, _ = ortam
    from tests.test_firma_yetki_detektor import _kisi_iznini_ac
    _kisi_iznini_ac(admin)
    d = _alanlar(_get(admin, "/api/filters/fields", f=[ALI, "tedarikci:1"]))
    # Satınalmacı kendi çipini saymaz (tedarikçi 1 = Ali + Veli'nin 0 siparişi → Ali) · tedarikçi kendi çipini saymaz (Ali → 1)
    deg = _get(admin, "/api/filters/values", field="satinalmaci", f=[ALI, "tedarikci:1"])
    assert d["satinalmaci"]["distinct_values"] == len(deg["values"]) == 1
    assert d["tedarikci"]["distinct_values"] == len(_get(admin, "/api/filters/values", field="tedarikci",
                                                         f=[ALI, "tedarikci:1"])["values"]) == 1
    # yalnız tedarikçi 2 çipi: Satınalmacı alanı süzülür (tedarikçi 2'den yalnız Veli aldı), tedarikçi alanı kendini saymaz
    d2 = _alanlar(_get(admin, "/api/filters/fields", f=["tedarikci:2"]))
    assert d2["satinalmaci"]["distinct_values"] == 1 and d2["tedarikci"]["distinct_values"] == 3


# ── 3) rozet = liste ────────────────────────────────────────────────────────────────────────────────────────────────

def test_rozet_liste_ile_ayni(ortam):
    _, ali = ortam
    for q in ({}, {"f": ALI}):
        r = _get(ali, "/api/analytics/risk", limit=500, **q)
        gk = _get(ali, "/api/analiz/gecikmis-kalem", limit=500, **q)
        uy = _get(ali, "/api/analytics/uyum", **q)
        t = r["totals"]
        # üst çubuk rozetinin girdileri (riskIslemSayilari) Risk sekmelerinin satır sayısıyla aynı
        assert t["single_source_products"]["count"] == len(r["single_source_products"])
        assert t["old_pending_orders"]["count"] == len(r["old_pending_orders"])
        assert t["late_invoice_suppliers"]["count"] == len(r["late_invoice_suppliers"])
        assert t["gecikmis_kalem"]["count"] == gk["sayi"] == len(gk["satirlar"])
        assert uy["onaysiz"]["siparis"] == len(uy["onaysiz"]["rows"])


# ── 4) kendini seçmeyince eski davranış aynen ───────────────────────────────────────────────────────────────────────

def test_suzgecsiz_alan_menusu_eskisi_gibi(ortam):
    admin, ali = ortam
    for c in (admin, ali):
        d = _get(c, "/api/filters/fields")
        a = _alanlar(d)
        assert a["tedarikci"]["distinct_values"] == 3 and a["tedarikci"]["total"] == 6
        assert a["odeme_kosulu"]["filled"] == 3 and a["odeme_kosulu"]["pct"] == 50.0
        assert d["basis"]["other_filters"] == []
    # firma/yıl kapsamı aynen uygulanır
    assert _alanlar(_get(ali, "/api/filters/fields", company_id=2))["tedarikci"]["distinct_values"] == 2
