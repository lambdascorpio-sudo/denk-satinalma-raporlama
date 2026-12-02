"""Tur 39 U2 — Ürünler tarih aralığı (`bas`/`bit`, ISO) + rapor dayanağında dönem biçimi. Uydurma fixture (test_urunler).

Kural: aralık (po.donem_tarihi, uçlar dahil) verilirse YIL YERİNE aralık geçer (yıl yok sayılır, dayanakta yazılır);
satırın harcama/adet/fiyat/sapma/tek kaynak/tasarruf hesabı yalnız aralıktaki kalemlerden. Firma yetkisi aynen.
"""
import io
import json
import sqlite3

import openpyxl
import pytest

from tests.test_urunler import A, _by, _excel, _liste, ortam  # noqa: F401 (ortam: pytest fikstürü)

OCAK_SUBAT = {"bas": "2025-01-01", "bit": "2025-02-28"}


def test_aralik_satirlari_ve_tutarlari_araliktaki_kalemlerden(ortam):
    admin, _ = ortam
    tum, ara = _by(_liste(admin, company_id=A)), _by(_liste(admin, company_id=A, **OCAK_SUBAT))
    # PO1 01-10, PO2 02-10, PO8 02-01 aralıkta; PO10 (p8, 06-15) dışarıda
    assert set(ara) == {1, 2, 3, 4, 5, 6, 7}
    assert 8 in tum and 8 not in ara
    assert ara[3]["total_spend"] == 900 and tum[3]["total_spend"] == 1010     # PO4 (04-10) aralık dışı
    assert ara[6]["item_count"] == 1 and ara[6]["currency_count"] == 1           # EUR/USD kalemleri dışarıda
    # sapma aralığın kalemlerinden: p2 aralıkta tek kalem → yetersiz (tüm yılda %20 sapan)
    assert tum[2]["deviation_state"] == "sapan"
    assert ara[2]["deviation_pct"] is None and ara[2]["not_comparable"] == "yetersiz_kalem"
    # son sipariş tarihi aralığın içinden
    assert all(r["last_order_date"] <= "2025-02-28" for r in ara.values())


def test_aralik_yil_yerine_gecer_ve_dayanakta_yazar(ortam):
    admin, _ = ortam
    d = _liste(admin, company_id=A, year=2024, **OCAK_SUBAT)
    assert {r["product_id"] for r in d["data"]} == {1, 2, 3, 4, 5, 6, 7}      # 2024'te veri yok — yıl yok sayıldı
    p = d["basis"]["period"]
    assert p["bas"] == "2025-01-01" and p["bit"] == "2025-02-28" and p["year"] is None
    assert p["yil_yok_sayildi"] == 2024 and "yıl" in p["donem_kurali"]
    assert d["counts"]["tumu"] == 7


def _p8_aralikta_siparis(db_path):
    """p8 'Teklifli' aralığın HEM içinde (PO11 01-20, teklifsiz → tasarruf yok) HEM dışında (PO10 06-15, tasarruf 200)."""
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, "
              "internal_req_no, source) VALUES(11, 'PO11', ?, 1, '2025-01-20', 'TRY', 1.0, NULL, 'SA')", (A,))
    c.execute("INSERT INTO order_items(order_id, product_id, quantity, unit_price, amount_excl_tax, unit) "
              "VALUES(11, 8, 1, 100, 100, 'AD')")       # Tur 42 TEK birim: p8'in diğer kalemi ve teklifiyle aynı birim
    c.commit()
    c.close()


def test_aralik_tasarruf_rozeti_dis_siparisten_gelmez(ortam, db_path):
    """Aralıkta görünen ürünün tasarrufu yalnız aralıktaki kalemlerden: dışarıdaki (PO10) tasarruf aralığa sızmaz.
    Önce aralıksız liste çağrılır (önbellek dolar) — anahtarda aralık yoksa aralıklı çağrı onu döndürür (KIRMIZI)."""
    admin, _ = ortam
    _p8_aralikta_siparis(db_path)
    tum = _by(_liste(admin, company_id=A))
    assert tum[8]["saving_by_currency"] and "tasarruf" in tum[8]["risk"]          # tüm yıl: PO10 tasarrufu var
    d = _liste(admin, company_id=A, **OCAK_SUBAT)
    ara = _by(d)
    assert 8 in ara and ara[8]["total_spend"] == 100                              # ürün aralıkta (PO11)
    assert not ara[8]["saving_by_currency"]                                       # değer dışarıdan gelmez
    assert "tasarruf" not in ara[8]["risk"]                                       # rozet dışarıdan gelmez
    assert d["counts"]["tasarruf"] == 0
    assert not any(x["product_id"] == 8 for x in d["basis"]["ozet"]["top_saving_by_currency"] or [])


def test_aralik_tek_kaynak_ve_tasarruf_araliktan(ortam):
    admin, _ = ortam
    tum, ara = _by(_liste(admin, company_id=A)), _by(_liste(admin, company_id=A, **OCAK_SUBAT))
    assert tum[7]["single_source"] is True
    assert ara[7]["single_source"] is False         # aralıkta tek sipariş (PO8) — en az sipariş şartı yok
    d = _liste(admin, company_id=A, **OCAK_SUBAT)
    assert d["counts"]["tasarruf"] == 0              # tasarruflu kalem (PO10, 06-15) aralık dışında
    assert _liste(admin, company_id=A)["counts"]["tasarruf"] == 1


@pytest.mark.parametrize("q", [{"bas": "2025-01-01"}, {"bit": "2025-01-01"}, {"bas": "2025-03-01", "bit": "2025-01-01"},
                               {"bas": "2025-13-01", "bit": "2025-12-31"}, {"bas": "01.01.2025", "bit": "2025-12-31"}])
def test_aralik_gecersiz_400(ortam, q):
    admin, _ = ortam
    assert admin.get("/api/products/", params=q).status_code == 400
    assert admin.get("/api/export/products.xlsx", params=q).status_code == 400
    assert admin.get("/api/tablolar/urunler/degerler", params={"sutun": "name", **q}).status_code == 400


def test_aralik_onbellek_anahtarinda(ortam):
    admin, _ = ortam
    once = _liste(admin, company_id=A)["total"]
    ara = _liste(admin, company_id=A, **OCAK_SUBAT)["total"]
    sonra = _liste(admin, company_id=A)["total"]
    assert once == sonra == 8 and ara == 7


def test_aralik_excel_liste_ile_ayni_ve_donem_yazar(ortam):
    admin, _ = ortam
    q = {"company_id": A, "year": 2024, **OCAK_SUBAT}
    r = admin.get("/api/export/products.xlsx", params=q)
    assert r.status_code == 200, r.text
    satir, _ = _excel(r)
    assert [(s[0], s[1]) for s in satir] == [(x["code"], x["name"]) for x in _liste(admin, **q)["data"]]
    assert "Q" not in {s[0] for s in satir} and len(satir) == 7
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    metin = " ".join(str(v) for w in wb.worksheets for row in w.iter_rows(values_only=True) for v in row if v is not None)
    assert "01.01.2025–28.02.2025 (2024 yılı yerine)" in metin


def test_aralik_deger_listesi_araliktan(ortam):
    admin, _ = ortam
    r = admin.get("/api/tablolar/urunler/degerler", params={"sutun": "name", "company_id": A, **OCAK_SUBAT})
    assert r.status_code == 200, r.text
    adlar = {d["deger"] if isinstance(d, dict) and "deger" in d else json.dumps(d) for d in r.json()["degerler"]}
    assert "Teklifli" not in " ".join(adlar)
    r2 = admin.get("/api/tablolar/urunler/degerler", params={"sutun": "name", "company_id": A})
    assert "Teklifli" in r2.text


def test_aralik_firma_yetkisi_aynen(ortam):
    _, iz = ortam
    d = _liste(iz, bas="2025-01-01", bit="2025-12-31")
    assert 9 not in _by(d) and "GIZLI" not in json.dumps(d)
    # B'nin kalemi (PO21) A izleyicisinin p3 ortalamasına aralıkta da girmez
    assert _by(d)[3]["currencies"][0]["avg_n"] == 2


def test_rapor_dayanak_donem_gg_aa_yyyy(admin_client):
    r = admin_client.get("/api/raporlar/calistir", params={"tanim": json.dumps(
        {"taban": "firma", "donem": {"bas": "2025-01-01", "bit": "2025-03-31"}})})
    assert r.status_code == 200, r.text
    assert r.json()["dayanak"]["suzgec"]["dönem"] == "01.01.2025–31.03.2025"


# ─── Tur 40 R2: ürün çekmecesi + fiyat analizi tarih aralığı ─────────────────────────────────────────────────────────

def _detay(c, pid, **q):
    r = c.get(f"/api/analytics/product/{pid}", params=q)
    assert r.status_code == 200, r.text
    return r.json()


def _cekmece_toplam(d):
    return sum(r["total_spend"] or 0 for r in d["spend_by_year"])


def test_cekmece_tutari_satir_tutari_ile_ayni(ortam):
    """Ürünler'de aralık seçiliyken satıra tıklanınca açılan çekmece AYNI bas/bit ile hesaplar: satır tutarı = çekmece
    tutarı (her ürün). Aralıksız çekmece tüm yılı gösterir (p3: 900 ≠ 1010) — aralığı geçirmemek bu testi kırar."""
    admin, _ = ortam
    for q in ({"company_id": A, **OCAK_SUBAT}, {"company_id": A, "year": 2024, **OCAK_SUBAT}):
        satir = _by(_liste(admin, **q))
        for pid, r in satir.items():
            d = _detay(admin, pid, **q)
            assert _cekmece_toplam(d) == pytest.approx(r["total_spend"]), (pid, q)
            assert sum(x["order_count"] for x in d["spend_by_year"]) == r["order_count"], (pid, q)
    d = _detay(admin, 3, company_id=A, **OCAK_SUBAT)
    assert _cekmece_toplam(d) == 900 and _cekmece_toplam(_detay(admin, 3, company_id=A)) == 1010
    assert d["basis"]["kapsam"]["bas"] == "2025-01-01" and d["basis"]["kapsam"]["bit"] == "2025-02-28"
    assert d["basis"]["kapsam"]["year"] is None and d["basis"]["filter_applied"] is True
    assert all(o["donem_tarihi"][:10] <= "2025-02-28" for o in d["recent_orders"])
    assert {(s["supplier_id"], s["order_count"]) for s in d["supplier_comparison"]} == {(1, 1)}


def test_cekmece_aralik_firmasiz_da_kapsamdir(ortam):
    """Yalnız aralık (yıl/firma yok) da kapsamdır: çekmece tüm dönemi değil aralığı gösterir."""
    admin, _ = ortam
    satir = _by(_liste(admin, **OCAK_SUBAT))
    assert _cekmece_toplam(_detay(admin, 3, **OCAK_SUBAT)) == pytest.approx(satir[3]["total_spend"]) == 900


def test_cekmece_siparisler_araliktan(ortam):
    admin, _ = ortam
    r = admin.get("/api/analytics/product/3/siparisler", params={"company_id": A, **OCAK_SUBAT})
    assert r.status_code == 200, r.text
    assert r.json()["total"] == 1 and [x["order_no"] for x in r.json()["data"]] == ["PO1"]
    assert admin.get("/api/analytics/product/3/siparisler", params={"company_id": A}).json()["total"] == 2


@pytest.mark.parametrize("q", [{"bas": "2025-01-01"}, {"bas": "2025-03-01", "bit": "2025-01-01"},
                               {"bas": "01.01.2025", "bit": "2025-12-31"}])
def test_cekmece_ve_fiyat_gecersiz_aralik_400(ortam, q):
    admin, _ = ortam
    assert admin.get("/api/analytics/product/3", params=q).status_code == 400
    assert admin.get("/api/analytics/product/3/siparisler", params=q).status_code == 400
    assert admin.get("/api/analiz/fiyat", params=q).status_code == 400


def test_cekmece_aralik_firma_yetkisi_aynen(ortam):
    _, iz = ortam
    q = {"bas": "2025-01-01", "bit": "2025-12-31"}
    d = _detay(iz, 3, **q)
    assert _cekmece_toplam(d) == 1010 and "GIZLI" not in json.dumps(d)        # B'nin PO21'i (500) girmez
    assert iz.get("/api/analytics/product/9", params=q).status_code == 404
    assert iz.get("/api/analytics/product/3", params={**q, "company_id": 2}).status_code == 403


def _fiyat(c, **q):
    r = c.get("/api/analiz/fiyat", params=q)
    assert r.status_code == 200, r.text
    return r.json()


def test_fiyat_aralik_kalemleri_ve_onceki_alim_aralik_icinde(ortam):
    """Fiyat analizi aralıkta: kalem kümesi aralığın kalemleri; ÖNCEKİ ALIM da aralığın içinde olmalı (yılın dönem içi
    anlamı). Şubat–Nisan: p1 PO2, p2 PO3, p3 PO4'ün önceki alımı (PO1, 01-10) aralık dışında → karşılaştırılmaz."""
    admin, _ = ortam
    yil = _fiyat(admin, company_id=A, year=2025)
    assert yil["onceki_alim"]["karsilastirilan"] >= 3 and yil["onceki_alim"]["kalem"] >= 3
    ara = _fiyat(admin, company_id=A, bas="2025-02-01", bit="2025-04-30")
    assert ara["onceki_alim"]["karsilastirilan"] == 0 and ara["onceki_alim"]["kalem"] == 0
    assert ara["basis"]["period"]["bas"] == "2025-02-01" and ara["basis"]["period"]["bit"] == "2025-04-30"
    assert ara["basis"]["kalem"] == 5                                   # PO2 ×2, PO3, PO4, PO8
    assert ara["endeks"]["aylar"] == ["2025-02", "2025-03", "2025-04"]
    assert "01.02.2025–30.04.2025" in ara["onceki_alim"]["kural"]
    oc = _fiyat(admin, company_id=A, **OCAK_SUBAT)                       # p1: PO2 (102) önceki PO1 (98) aralıkta → pahalı
    assert oc["onceki_alim"]["kalem"] == 1 and oc["onceki_alim"]["etki_try"] == pytest.approx(4.0)


def test_fiyat_aralik_yil_yerine_ve_onbellekte(ortam):
    admin, _ = ortam
    once = _fiyat(admin, company_id=A)
    ara = _fiyat(admin, company_id=A, **OCAK_SUBAT)
    yilli = _fiyat(admin, company_id=A, year=2024, **OCAK_SUBAT)
    sonra = _fiyat(admin, company_id=A)
    assert once == sonra
    yp, ap = yilli["basis"].pop("period"), ara["basis"].pop("period")
    assert ara == yilli and {**yp, "yil_yok_sayildi": None} == ap         # yıl yalnız dayanakta "yerine" diye yazılır
    assert once["basis"]["kalem"] != ara["basis"]["kalem"]
    assert ap["year"] is None and yp["yil_yok_sayildi"] == 2024


def test_fiyat_araliksiz_birebir_eski(ortam):
    """Aralık parametresi yoksa Fiyat ekranı yanıtı birebir eski: dayanak dönemi yalnız yıl/firma, aralık anahtarı yok."""
    admin, _ = ortam
    d = _fiyat(admin, company_id=A, year=2025)
    assert d["basis"]["period"] == {"year": 2025, "company_id": A}
    assert d["onceki_alim"]["donem"] == 2025


def test_fiyat_aralik_firma_yetkisi_aynen(ortam):
    _, iz = ortam
    d = _fiyat(iz, bas="2025-01-01", bit="2025-12-31")
    assert "GIZLI" not in json.dumps(d)
    assert iz.get("/api/analiz/fiyat", params={"bas": "2025-01-01", "bit": "2025-12-31", "company_id": 2}).status_code == 403
