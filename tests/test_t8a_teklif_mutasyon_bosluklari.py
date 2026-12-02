"""
Tur 8 · T8A — DENETIM-T7B test boşlukları (D1, D2, D3, D5, D6, D12). Tur 7'de bu mutasyonlar tüm paketi YEŞİL
bırakıyordu; her test aşağıdaki mutasyonda KIRMIZI olmalıdır (kanıt: iç kayıt).

- D1 `quotes._sonuc`: sipariş bu tedarikçi kaydına verildi ama kazanan teklif başka kayıtta (fiyatla) → Belirsiz (Kazandı DEĞİL)
- D2 `quotes._sonuc`: sipariş fiyatı bu tedarikçi dahil birden çok teklifle örtüşüyor → Belirsiz (Elendi DEĞİL)
- D3 `quotes.tedarikci_sonucu`: sıra yalnız 10× TEMİZ rakiplere göre (şüpheli ucuz rakip sırayı düşürmez)
- D5 `analiz_ekranlari.teklif_ozeti`: elenme kovası alt sınırı açık (f > a) — tam sınır tek kovaya girer
- D6 `suppliers._kimlik`: VKN'siz tedarikçi, fiyatla/belirsiz grubu olmasa da kimlik KISMİ
- D12 `teklif_ozeti` sadakat: yalnız kimlikle kazanılan grup ölçülür; fiyatla eşleşen "ölçülemez"

Veri uydurma (gerçek ad/kod yok). Tek firma F1; tedarikçiler S1 (VKN yok), S2, S3 (VKN yok), S4:
- GA (A1, ürün 10): S1 10 EUR · S2 100 TL; sipariş S1'e 100 TL → kazanan S2 (fiyatla), S1 Belirsiz (order_supplier_other_quote)
- GB (A2, ürün 10): S1 100 · S2 100,5 · S3 130; sipariş teklif vermeyen S4'e 100,2 → S1, S2 Belirsiz (winner_ambiguous) · S3 Elendi
- GC (A3, ürün 11): S1 100 · S2 105 · S3 5 (10× şüpheli); sipariş S2'ye 105 → S1 Elendi, sıra 1 (S3 sayılmaz)
"""
import sqlite3

import pytest

from app.routers import analiz_ekranlari as AE
from app.routers import suppliers as SUP

F1 = 1


def _seed(db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1,'01','Firma Bir')")
    c.execute("INSERT INTO suppliers(id, name, vkn) VALUES(1,'Ted Bir',NULL),(2,'Ted Iki','2000000002'),(3,'Ted Uc',NULL),"
              "(4,'Ted Dort','4000000004')")
    c.execute("INSERT INTO product_categories(id, name, parent_id) VALUES(1,'Kok Kategori',NULL)")
    c.execute("INSERT INTO products(id, code, name, category_id) VALUES(10,'U-10','Vida',1),(11,'U-11','Somun',1)")

    def q(req, product, sup, price, cur="TL"):
        c.execute("INSERT INTO quotes(company_id, internal_req_no, product_id, supplier_id, price, quantity, currency, "
                  "quote_date) VALUES(?,?,?,?,?,1,?,'2026-02-01')", (F1, req, product, sup, price, cur))

    oid = [0]

    def order(req, sup, product, price):
        oid[0] += 1
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, "
                  "exchange_rate, internal_req_no, order_type) VALUES(?,?,?,?,'2026-02-10','TL',1.0,?,'PO001')",
                  (oid[0], f"S{oid[0]}", F1, sup, req))
        c.execute("INSERT INTO order_items(order_id, product_id, unit_price, quantity, amount_excl_tax) "
                  "VALUES(?,?,?,1,?)", (oid[0], product, price, price))

    q("A1", 10, 1, 10, "EUR"); q("A1", 10, 2, 100); order("A1", 1, 10, 100)
    q("A2", 10, 1, 100); q("A2", 10, 2, 100.5); q("A2", 10, 3, 130); order("A2", 4, 10, 100.2)
    q("A3", 11, 1, 100); q("A3", 11, 2, 105); q("A3", 11, 3, 5); order("A3", 2, 11, 105)
    c.commit()
    c.close()


@pytest.fixture
def ortam(admin_client, db_path):
    _seed(db_path)
    return admin_client


def _get(c, yol, **q):
    r = c.get(yol, params=q)
    assert r.status_code == 200, r.text
    return r.json()


def _satirlar(c, sid):
    return {r["key"]: r for r in _get(c, f"/api/suppliers/{sid}/teklifler", page_size=500)["data"]}


GA, GB, GC = "1_A1_10", "1_A2_10", "1_A3_11"


# ═══ D1 · sipariş bu kayda, kazanan teklif başka kayıtta → Belirsiz ══════════════════════════════════════════════

def test_d1_siparis_bu_kayda_kazanan_baska_kayitta_belirsiz(ortam):
    s1 = _satirlar(ortam, 1)[GA]
    assert (s1["sonuc"], s1["sonuc_neden"]) == ("belirsiz", "order_supplier_other_quote")
    assert s1["eslesme"] is None and s1["siparis_nolari"] is None
    s2 = _satirlar(ortam, 2)[GA]
    assert (s2["sonuc"], s2["eslesme"]) == ("kazandi", "price")
    # Belirsiz paydaya girmez: S1 = GA Belirsiz + GB Belirsiz + GC Elendi → payda 1, oran 0
    kz = _get(ortam, "/api/suppliers/1/teklifler")["ozet"]["kazanim"]
    assert (kz["kazandi"], kz["payda"], kz["sonucu_bilinmeyen"], kz["oran_pct"]) == (0, 1, 2, 0.0)


# ═══ D2 · fiyat birden çok teklifle örtüşüyor, bu tedarikçi dahil → Belirsiz ═════════════════════════════════════

def test_d2_birden_cok_teklifle_ortusen_fiyat_belirsiz(ortam):
    for sid in (1, 2):
        r = _satirlar(ortam, sid)[GB]
        assert (r["sonuc"], r["sonuc_neden"]) == ("belirsiz", "winner_ambiguous"), sid
        assert r["elenme_nedeni"] is None
    s3 = _satirlar(ortam, 3)[GB]
    assert (s3["sonuc"], s3["sonuc_neden"]) == ("elendi", "ambiguous_other")
    say = _get(ortam, "/api/suppliers/2/teklifler")["sayac"]
    assert (say["belirsiz"], say["elendi"]) == (1, 0)


# ═══ D3 · sıra yalnız 10× temiz rakiplere göre ═══════════════════════════════════════════════════════════════════

def test_d3_sira_supheli_rakibi_saymaz(ortam):
    s1 = _satirlar(ortam, 1)[GC]
    assert (s1["sonuc"], s1["suphe"], s1["sira"]) == ("elendi", None, 1)
    assert _satirlar(ortam, 2)[GC]["sira"] == 2
    s3 = _satirlar(ortam, 3)[GC]
    assert (s3["suphe"], s3["sira"]) == ("supheli", None)


# ═══ D6 · VKN'siz tedarikçi kimliği kısmi ═══════════════════════════════════════════════════════════════════════

def test_d6_vknsiz_tedarikci_fiyatla_ve_belirsiz_olmadan_kismi(ortam):
    k = _get(ortam, "/api/suppliers/3/teklifler")["kimlik"]    # S3: yalnız Elendi — fiyatla 0, belirsiz 0
    assert (k["vkn_var"], k["fiyatla_kazanilan"], k["kimlik_belirsiz"], k["vkn_siz_grup"]) == (False, 0, 0, 2)
    assert k["kismi"] is True


def test_d6_kimlik_birim():
    kazandi = [{"sonuc": "kazandi", "eslesme": "supplier", "sonuc_neden": "supplier"}]
    assert SUP._kimlik({"vkn": None}, kazandi)["kismi"] is True
    assert SUP._kimlik({"vkn": "  "}, kazandi)["kismi"] is True
    assert SUP._kimlik({"vkn": "1000000000"}, kazandi)["kismi"] is False
    assert SUP._kimlik({"vkn": None}, [])["kismi"] is False                    # grubu yoksa kısmilik iddiası yok


# ═══ D5 · elenme kovası sınırı: tam sınır tek (alt) kovaya girer ═════════════════════════════════════════════════

def _satir(sonuc, **k):
    base = {"key": f"k{id(k)}", "tarih": "2026-02-01", "product_name": "Ürün", "para_birimi": "TL", "sonuc": sonuc,
            "fark_pct": None, "fark_neden": None, "eslesme": None, "siparis_birim_fiyati": None, "fiyat": None,
            "rakip": 1}
    return {**base, **k}


def test_d5_elenme_kovasi_tam_sinir_tek_kovada():
    rows = [_satir("elendi", fark_pct=f) for f in (0.0, 2.0, 5.0, 10.0, 20.0, 20.01)]
    e = AE.teklif_ozeti(rows)["elenme_farki"]
    kova = {k["aralik"]: k["grup"] for k in e["kovalar"]}
    assert kova == {"≤ %2": 2, "%2–5": 1, "%5–10": 1, "%10–20": 1, "> %20": 1}
    assert sum(kova.values()) == e["hesaplanan"] == 6                 # her fark TEK kovada


def test_d5_zenginlik_ucu_sinir(ortam):
    # S1 GC: 100 / 105 − 1 = −%4,76 (kazanandan ucuz) → hiçbir kovaya girmez; kovalar toplamı ≤ hesaplanan
    e = _get(ortam, "/api/suppliers/1/zenginlik")["elenme_farki"]
    assert e["hesaplanan"] == 1 and e["kazanandan_ucuz"] == 1
    assert sum(k["grup"] for k in e["kovalar"]) == 0


# ═══ D12 · sadakat yalnız kimlikle kazanılanı ölçer ═════════════════════════════════════════════════════════════

def test_d12_sadakat_fiyatla_eslesen_olculmez_birim():
    rows = [_satir("kazandi", eslesme="price", siparis_birim_fiyati=100.0, fiyat=100.0),
            _satir("kazandi", eslesme="price", siparis_birim_fiyati=100.5, fiyat=100.0),
            _satir("kazandi", eslesme="supplier", siparis_birim_fiyati=110.0, fiyat=100.0)]
    s = AE.teklif_ozeti(rows)["sadakat"]
    assert (s["kazanilan_grup"], s["olculen"], s["teklif_fiyatiyla"], s["teklif_ustu"]) == (3, 1, 0, 1)
    assert s["olculemeyen"]["fiyatla_eslesen"] == 2


def test_d12_sadakat_zenginlik_ucu(ortam):
    # S2: GA fiyatla kazandı (ölçülemez) · GC kimlikle kazandı, sipariş = teklif (105)
    s = _get(ortam, "/api/suppliers/2/zenginlik")["sadakat"]
    assert (s["kazanilan_grup"], s["olculen"], s["teklif_fiyatiyla"]) == (2, 1, 1)
    assert s["olculemeyen"]["fiyatla_eslesen"] == 1
