"""karar 2026-10-04 — Ürün çekmecesi › Özet: grafiğin altındaki liste GERÇEK alımlardır ("Son alımlar"), "önceki alıma
göre" programda TEK tanım (KAPI 2026-10-04 düzeltmesi): bu alımın tarihinden önceki EN SON ALIM GÜNÜ; o gün birden çok
alım varsa günün miktar ağırlıklı ortalaması; AYNI GÜNDEKİ alımlar birbiriyle kıyaslanmaz; kayıt sırasından bağımsız.
Ürün çekmecesi = kalem çekmecesi = sipariş kalem listesi = bulgu (icgoru.onceki_alim). Teklif pop-up'ında en yeni
GEÇERLİ teklif. Uydurma fixture; gerçek veri YOK.

Desen (ürün 70, firma 1, EUR/KG — beş alım):
  K1 2026-04-28 Ted Bir 16,75 · K2 2026-05-11 Ted Iki 32,30 · K3 2026-09-09 Ted Bir 16,75 · K4 2026-09-09 Ted Uc 26,00 ·
  K5 2026-09-16 Ted Bir 16,75. 09-09 günü (2 alım, eşit miktar) ortalaması 21,375 yalnız ÖNCEKİ GÜN referansıdır.
Ürün 72: aynı desen, 09-09'un iki alımı TERS kayıt sırasıyla (Ted Uc önce) → aynı yüzdeler (kayıt sırası etkisiz).
Ürün 71 (TRY/AD): 10 · 11 · 2000 (10× şüpheli) · 12 → şüpheli satır listede ama kıyaslanmaz ve referans olmaz.
"""
import sqlite3

import pytest

A = 1
EUR_DESEN = [  # (kalem, sipariş, tarih, tedarikçi, fiyat, miktar)
    (1, 1, '2026-04-28', 1, 16.75, 100), (2, 2, '2026-05-11', 2, 32.30, 50), (3, 3, '2026-09-09', 1, 16.75, 200),
    (4, 4, '2026-09-09', 3, 26.00, 200), (5, 5, '2026-09-16', 1, 16.75, 100),
]
TERS_DESEN = [  # ürün 72 — 09-09'da Ted Uc kaydı Ted Bir'den ÖNCE
    (21, 21, '2026-04-28', 1, 16.75, 100), (22, 22, '2026-05-11', 2, 32.30, 50), (23, 23, '2026-09-09', 3, 26.00, 200),
    (24, 24, '2026-09-09', 1, 16.75, 200), (25, 25, '2026-09-16', 1, 16.75, 100),
]
TRY_DESEN = [(6, 6, '2026-01-05', 1, 10, 1), (7, 7, '2026-02-05', 1, 11, 1), (8, 8, '2026-03-05', 2, 2000, 1),
             (9, 9, '2026-04-05', 1, 12, 1)]


def _seed(db_path):
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO companies(id, code, name) VALUES(1,'UF1','Uyd Firma')")
    x("INSERT INTO suppliers(id, name) VALUES(1,'Uyd Ted Bir'),(2,'Uyd Ted Iki'),(3,'Uyd Ted Uc')")
    x("INSERT INTO products(id, code, name) VALUES(70,'UYD70','Uyd Aroma'),(71,'UYD71','Uyd Parca'),(72,'UYD72','Uyd Ters')")
    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, "
          "order_type, source) VALUES(?,?,?,?,?,?,?,'PO001','SA')")
    oi = ("INSERT INTO order_items(id, order_id, product_id, quantity, unit_price, amount_excl_tax, unit, "
          "delivery_status, invoice_status) VALUES(?,?,?,?,?,?,?,'OK','OK')")
    for (k, p, t, s, f, q) in EUR_DESEN:
        x(po, (p, f'UYD-{p}', A, s, t, 'EUR', 35.0))
        x(oi, (k, p, 70, q, f, f * q, 'KG'))
    for (k, p, t, s, f, q) in TERS_DESEN:
        x(po, (p, f'UYD-{p}', A, s, t, 'EUR', 35.0))
        x(oi, (k, p, 72, q, f, f * q, 'KG'))
    for (k, p, t, s, f, q) in TRY_DESEN:
        x(po, (p, f'UYD-{p}', A, s, t, 'TRY', 1.0))
        x(oi, (k, p, 71, q, f, f * q, 'AD'))
    c.commit()
    c.close()


@pytest.fixture
def ac(admin_client, db_path):
    _seed(db_path)
    return admin_client


def _seri(client, pid, pb):
    r = client.get(f"/api/products/{pid}/fiyat-gecmisi")
    assert r.status_code == 200, r.text
    return next(s for s in r.json()["seriler"] if s["para_birimi"] in pb.split("|"))


ORT09 = 21.375     # 09-09 günü: (16,75×200 + 26×200) / 400


def _pct(a, b):
    return round((a / b - 1) * 100, 4)


def test_son_alimlar_her_satir_bir_alim_yeniden_eskiye(ac):
    s = _seri(ac, 70, "EUR")
    sa = s["son_alimlar"]
    assert [(r["kalem_id"], r["tarih"], r["tedarikci_id"], r["fiyat"]) for r in sa] == [
        (5, '2026-09-16', 1, 16.75), (4, '2026-09-09', 3, 26.0), (3, '2026-09-09', 1, 16.75),
        (2, '2026-05-11', 2, 32.3), (1, '2026-04-28', 1, 16.75)]
    assert {(r["para_birimi"], r["birim"]) for r in sa} == {("EUR", "KG")}
    assert [r["tedarikci"] for r in sa[:2]] == ["Uyd Ted Bir", "Uyd Ted Uc"]
    # önceki alım = önceki ALIM GÜNÜ; 09-09'un iki alımı birbiriyle kıyaslanmaz, ikisi de 05-11'e; 09-16 → 09-09 ortalaması
    assert [r["pct"] for r in sa] == [_pct(16.75, ORT09), _pct(26.0, 32.3), _pct(16.75, 32.3), _pct(32.3, 16.75), None]
    assert [r["onceki_fiyat"] for r in sa] == [ORT09, 32.3, 32.3, 16.75, None]
    assert [r["onceki_tarih"] for r in sa] == ['2026-09-09', '2026-05-11', '2026-05-11', '2026-04-28', None]
    assert [r["onceki_ayni_gun"] for r in sa] == [2, 1, 1, 1, 0]
    assert sa[-1]["durum"] == "ilk_alim"
    assert [r["ayni_gun"] for r in sa] == [1, 2, 2, 1, 1]
    assert all(abs(r["fiyat"] - ORT09) > 1e-6 for r in sa)   # satırın KENDİ fiyatı hiçbir zaman ortalama değil


def test_kayit_sirasi_sonucu_degistirmez(ac):
    a = [(r["tarih"], r["fiyat"], r["pct"], r["onceki_fiyat"]) for r in _seri(ac, 70, "EUR")["son_alimlar"]]
    b = [(r["tarih"], r["fiyat"], r["pct"], r["onceki_fiyat"]) for r in _seri(ac, 72, "EUR")["son_alimlar"]]
    assert sorted(a, key=str) == sorted(b, key=str)
    assert _seri(ac, 70, "EUR")["ozet"]["son_alim"]["pct"] == _seri(ac, 72, "EUR")["ozet"]["son_alim"]["pct"]


def test_son_fiyat_onceki_alima_gore_tek_yardimci(ac):
    s = _seri(ac, 70, "EUR")
    so = s["ozet"]["son_alim"]
    assert (so["fiyat"], so["onceki_fiyat"], so["onceki_tarih"]) == (16.75, ORT09, '2026-09-09')
    assert so["pct"] == _pct(16.75, ORT09) and so["onceki_ayni_gun"] == 2 and so["ton"] == "iyi"
    assert so == s["son_alimlar"][0]       # Özet kutusu = listenin ilk satırı (aynı yardımcı)


def test_tek_tanim_urun_kalem_liste_bulgu_esit(ac):
    """Ürün çekmecesi son alım % = kalem çekmecesi içgörüsü % = sipariş kalem listesi % = bulgu (son-alim-pahali)."""
    sa = {r["kalem_id"]: r for r in _seri(ac, 70, "EUR")["son_alimlar"]}
    liste = {x["item_id"]: x for x in ac.get("/api/orders/items", params={"limit": 500}).json()["data"]}
    for kid in (2, 3, 4, 5):
        row = next(i for i in ac.get(f"/api/icgoru/kalem/{kid}").json()["items"] if i["key"] == "onceki_alim")
        assert row["value"] == pytest.approx(sa[kid]["pct"], abs=1e-4), kid
        assert liste[kid]["son_alima_gore_pct"] == pytest.approx(sa[kid]["pct"], abs=1e-3), kid
    b = next(x for x in ac.get("/api/bulgular/", params={"year": 2026}).json()["items"] if x["kural"] == "son-alim-pahali")
    pahali = {k for k, r in sa.items() if r["ton"] == "kotu"}
    assert pahali == {2}
    satir = next(r for r in b["kanit"]["satirlar"] if (r.get("cekmece") or {}).get("id") == 2)
    assert f"%{sa[2]['pct']:.1f}".replace(".", ",") in satir["deger"]


def test_supheli_alim_listede_ama_kiyaslanmaz_referans_olmaz(ac):
    s = _seri(ac, 71, "TL|TRY")
    sa = {r["kalem_id"]: r for r in s["son_alimlar"]}
    assert [r["kalem_id"] for r in s["son_alimlar"]] == [9, 8, 7, 6]
    assert sa[8]["sinif"] == "supheli" and sa[8]["pct"] is None and sa[8]["neden"]
    assert sa[9]["onceki_kalem_id"] == 7 and sa[9]["pct"] == _pct(12, 11)    # şüpheli 8 atlanır
    assert s["ozet"]["son_alim"]["kalem_id"] == 9


def test_urun_ucu_son_siparisler_ayni_gun_kararli_sira(ac):
    d = ac.get("/api/analytics/product/70").json()
    assert [(r["donem_tarihi"][:10], r["unit_price"]) for r in d["recent_orders"][:3]] == [
        ('2026-09-16', 16.75), ('2026-09-09', 26.0), ('2026-09-09', 16.75)]


# ─── Teklif pop-up'ı: aynı tedarikçi + ürün için en yeni GEÇERLİ teklif ───────────────────────────────────────────

TEKLIF_SEED = """
INSERT INTO companies(id, code, name) VALUES (1, 'UF1', 'Uyd Firma');
INSERT INTO suppliers(id, name, supplier_code) VALUES (11, 'Uyd Tedarikci Bir', 'T1'), (12, 'Uyd Tedarikci Iki', 'T2');
INSERT INTO products(id, code, name, unit) VALUES (1, 'P1', 'Uyd Urun 1', 'AD'), (2, 'P2', 'Uyd Urun 2', 'AD');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_date, currency, exchange_rate,
    rfq_no, rfq_key, source) VALUES (1, 'UYD-1', 1, 11, '2025-03-01', '2025-03-01', 'TRY', 1.0, 'R1', 'R1', 'SA');
INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax) VALUES
    (1, 1, 1, 10, 'AD', 10, 100), (2, 1, 2, 5, 'AD', 20, 100);
INSERT INTO quotes(id, rfq_no, rfq_key, supplier_id, company_id, product_id, price, quantity, unit, currency,
    exchange_rate, quote_date) VALUES
    (1, 'R1', 'R1', 11, 1, 1, 10, 10, 'AD', 'TRY', NULL, '2025-02-01'),
    (2, 'R1', 'R1', 12, 1, 1, 9, 10, 'AD', 'TRY', NULL, '2025-02-01'),
    (3, 'R1', 'R1', 12, 1, 1, 0, 10, 'AD', 'TRY', NULL, '2025-02-10'),
    (4, 'R1', 'R1', 11, 1, 2, 20, 5, 'AD', 'TRY', NULL, '2025-02-01'),
    (5, 'R1', 'R1', 12, 1, 2, 0, 5, 'AD', 'TRY', NULL, '2025-02-01');
"""


@pytest.fixture
def tk(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.executescript(TEKLIF_SEED)
    c.commit()
    c.close()
    return admin_client


def test_en_yeni_fiyatsiz_teklif_eski_gecerli_fiyati_ezmez(tk):
    d = tk.get("/api/orders/1/teklif-karsilastirma").json()
    s2 = next(c for c in d["sutunlar"] if c["tedarikci_id"] == 12)["anahtar"]
    sat = {s["kalem_id"]: s for s in d["satirlar"]}
    h = sat[1]["hucreler"][s2]
    assert (h["teklif_id"], h["birim_fiyat"]) == (2, 9)        # en yeni GEÇERLİ teklif (3 numara 0 fiyatlı, daha yeni)
    assert h["daha_yeni_fiyatsiz"] == 1
    assert sat[1]["en_dusuk"] == [s2]                           # 9 < 10: fiyatsız teklif en düşüğü kaybettirmez
    # yalnız fiyatsız teklif varsa hücre "fiyat yok" kalır, not yok
    h2 = sat[2]["hucreler"][s2]
    assert (h2["teklif_id"], h2["birim_fiyat"], h2["daha_yeni_fiyatsiz"]) == (5, None, 0)
