"""Tur 17 hat 17B — metrik tanımları: her ölçü TEK tanım, tek yardımcı, tüm ekranlar aynı sayı.
Tüm veri UYDURMADIR. Beklenen sayılar fixture'dan ELLE hesaplandı (yorumlarda). Veri tarihi = en son onay = 2026-06-30.

K3 ödeme ŞEKLİ (payment_method) ↔ KOŞULU (payment_terms, vade) · K4 kısmi teslimle KAPANMIŞ kalem açık değil ·
H1 "Zamanında ve tam" (termine göre OTIF) ile "Tam teslim" ayrı ad, iptal paydada değil · H2 sipariş/kalem sayısı iptal
dışı (kırılım toplamı = Özet) · H6 ERP teslim/fatura durumu normalleme · H7 "tasarruf" adı tek tanım · 2.166↔2.167 ·
KDV dahil yüklenmemişken 0 değil veri yok."""
import csv
import io
import re
import sqlite3
from pathlib import Path

import pytest

TOHUM = """
INSERT INTO companies(id, code, name) VALUES(1, 'U01', 'Uyd Gida'), (2, 'U02', 'Uyd Ambalaj');
INSERT INTO suppliers(id, name) VALUES(1, 'Uyd Tedarik A'), (2, 'Uyd Tedarik B');
INSERT INTO products(id, code, name) VALUES(1, 'UY-1', 'Uyd Urun Bir');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate,
                            payment_method, payment_terms) VALUES
  (1, 'U-1', 1, 1, '2026-01-10', 'TL',  NULL, 'Kredi Kartı', '30 Gün'),
  (2, 'U-2', 1, 2, '2026-02-01', 'TL',  NULL, 'Havale/EFT',  'Peşin'),
  (3, 'U-3', 2, 1, '2026-03-01', 'TL',  NULL, 'Çek',         '60 Gün'),
  (4, 'U-4', 2, 2, '2026-06-30', 'USD', 30,   'Havale/EFT',  '30 Gün'),   -- yalnız iptal kalemli sipariş
  (5, 'U-5', 1, 1, '2026-02-15', 'USD', NULL, 'Çek',         '90 Gün');   -- kur yok
INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax, amount_incl_tax,
                        delivery_status, invoice_status, received_qty, stock_entry_date, promised_date, line_status)
VALUES
  (101, 1, 1, 10, 'AD', 100, 1000, NULL, 'OK',     'OK',  10, '2026-01-20', '2026-01-25', 'kapandi'), -- zamanında tam
  (102, 2, 1, 30, 'AD', 100, 3000, NULL, 'Kısmen', 'Hiç', 12, '2026-02-05', '2026-02-10', 'kapandi'), -- KISMİ TESLİMLE KAPANDI
  (103, 2, 1, 5,  'AD', 100, 500,  NULL, 'Hiç',    NULL,  0,  NULL,         '2026-03-01', 'acik'),    -- açık, gecikmiş
  (104, 3, 1, 20, 'AD', 100, 2000, NULL, 'OK',     'OK',  20, '2026-03-20', '2026-03-10', 'kapandi'), -- geç tam
  (105, 4, 1, 7,  'AD', 100, 700,  NULL, 'Hiç',    NULL,  0,  NULL,         '2026-06-01', 'iptal'),   -- iptal (USD)
  (106, 5, 1, 1,  'AD', 100, 100,  NULL, 'Hiç',    NULL,  0,  NULL,         '2026-03-01', 'acik'),    -- açık, kur yok
  (107, 1, 1, 10, 'AD', 100, 1000, NULL, 'Hiç',    NULL,  0,  NULL,         '2026-01-25', 'iptal');   -- iptal (TL)
INSERT INTO quotes(id, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, currency, quote_date)
VALUES (1, NULL, 2, 1, 1, 80, 10, 'AD', 'TL', '2025-12-01'), (2, NULL, 1, 1, 1, 90, 10, 'AD', 'TL', '2025-12-02');
"""


@pytest.fixture
def tohum(db_path, admin_client):      # admin_client şemayı kurar (init_db)
    c = sqlite3.connect(db_path)
    c.executescript(TOHUM)
    c.commit()
    c.close()
    return db_path


def _get(client, yol, **q):
    r = client.get(yol, params=q)
    assert r.status_code == 200, r.text
    return r.json()


# ─── K3: ödeme şekli ↔ ödeme koşulu ─────────────────────────────────────────────────────────────────

def test_k3_kart_sekilden_pesin_kosuldan(tohum, admin_client):
    pk = _get(admin_client, "/api/analiz/nakit")["pesin_kart"]
    # TL tutarı bilinen harcama: firma 1 = 1000 (U-1) + 3500 (U-2) = 4500 (U-5 kur yok); firma 2 = 2000 (+ iptal 0)
    f1 = next(r for r in pk["satirlar"] if r["company_id"] == 1)
    assert f1["kart_pct"] == pytest.approx(1000 / 4500 * 100, abs=0.01)     # 'Kredi Kartı' ŞEKİL
    assert f1["pesin_pct"] == pytest.approx(3500 / 4500 * 100, abs=0.01)    # 'Peşin' KOŞUL
    assert pk["grup_kart_pct"] == pytest.approx(1000 / 6500 * 100, abs=0.01)
    assert pk["vade_okunamayan_kalem"] == 0                                 # koşulların hepsi okunur


def test_k3_vade_farki_kosuldan_hesaplanir(tohum, admin_client):
    v = _get(admin_client, "/api/analiz/nakit")["vade"]
    # tedarikçi A: firma 1 vade 30 (U-1) ve 90 (U-5) → medyan 60; firma 2: 60 → 2 firma okunur
    assert v["tedarikci"] >= 1


def test_k3_detektor_vade_yalniz_kosuldan():
    """Vade/peşin payment_method'dan, kart payment_terms'ten okunamaz (ters okuma sınıfı — iki kez yaşandı)."""
    kok = Path(__file__).resolve().parents[1] / "app"
    ihlal = []
    for p in kok.rglob("*.py"):
        s = p.read_text(encoding="utf-8")
        for m in re.finditer(r"vade_gun\([^)]*payment_method|payment_terms[^\n]*KART|KART[^\n]*payment_terms", s):
            ihlal.append(f"{p.name}: {m.group(0)[:60]}")
    assert not ihlal, ihlal


# ─── K4: kısmi teslimle kapanmış kalem açık değil ─────────────────────────────────────────────────────

def test_k4_kapanmis_kalem_acik_taahhutte_yok(tohum, admin_client):
    a = _get(admin_client, "/api/analiz/ozet-ek")["acik_taahhut"]
    assert a["kalem"] == 2 and a["siparis"] == 2        # 103, 106 (102 kapandi → açık değil)
    assert a["toplam_try"] == 500.0 and a["kur_yok"] == 1


def test_k4_gecikmis_kalem_kapanmisi_saymaz(tohum, admin_client):
    d = _get(admin_client, "/api/analiz/gecikmis-kalem")
    assert d["sayi"] == 2                                # 103, 106 — 102 (kapandi) değil


# ─── H1: tek "zamanında" tanımı + "tam teslim" ayrı ad, iptal paydada değil ──────────────────────────

def test_h1_ozet_zamaninda_ve_tam_otif(tohum, admin_client):
    t = _get(admin_client, "/api/analiz/ozet-ek")["teslim"]
    z = t["zamaninda"]
    # değerlendirilen 5: 101 zamanında tam · 102 kapandı eksik · 103 gecikmiş açık · 104 geç tam · 106 gecikmiş açık
    assert z["degerlendirilen_kalem"] == 5 and z["zamaninda_kalem"] == 1
    assert z["pct"] == 20.0 and z["ad"] == "Zamanında ve tam teslim"
    assert t["tam_teslim"]["ad"] == "Tam teslim"


def test_h1_tam_teslim_iptal_paydada_degil(tohum, admin_client):
    k = _get(admin_client, "/api/analytics/kpis")
    # OK 101, 104 / durumu bilinen iptal dışı 101..104, 106 = 2/5 (iptal 105, 107 paydada değil)
    assert k["otif_pct"] == pytest.approx(40.0)
    assert k["basis"]["otif_pct"]["n"] == 5


def test_h1_karsilastir_iki_ayri_satir(tohum, admin_client):
    d = _get(admin_client, "/api/karsilastir/tedarikci", id=[1, 2])
    satir = {s["anahtar"] if "anahtar" in s else s.get("key"): s for s in d["satirlar"] if "grup" not in s}
    etiket = {k: (s.get("baslik") or s.get("etiket")) for k, s in satir.items()}
    assert etiket.get("zamaninda") == "Zamanında ve tam teslim"
    assert etiket.get("otif") == "Tam teslim"


# ─── H2: sayım iptal dışı, kırılım toplamı = Özet ─────────────────────────────────────────────────────

def test_h2_firma_kirilimi_ozetle_ayni(tohum, admin_client):
    k = _get(admin_client, "/api/analytics/kpis")
    assert k["order_count"] == 4                         # U-4 yalnız iptal → sayılmaz
    firmalar = {r["id"]: r["order_count"] for r in _get(admin_client, "/api/analytics/companies")}
    assert firmalar == {1: 3, 2: 1}
    assert sum(firmalar.values()) == k["order_count"]
    assert _get(admin_client, "/api/orders/stats/overview")["order_count"] == 4
    assert k["basis"]["total_spend"]["non_try_items"] == 1      # 106; iptal USD 105 sayılmaz


# ─── H6: ERP teslim/fatura durumu ─────────────────────────────────────────────────────────────────────

def test_h6_erp_durumlari_normallesir():
    from app.services import importer as I
    assert I.teslim_normalle("Teslim Edildi") == "OK"
    assert I.teslim_normalle("KISMİ TESLİM") == "Kısmen"
    assert I.teslim_normalle("Teslim Edilmedi") == "Hiç"
    assert I.teslim_normalle("Fazla Teslim") == "Fazla"
    assert I.fatura_normalle("Faturalandı") == "OK"
    assert I.fatura_normalle("Kısmi Faturalandı") == "Kısmen"
    assert I.fatura_normalle("Faturalanmadı") == "Hiç"
    for v in ("OK", "Kısmen", "Hiç", "Fazla"):
        assert I.teslim_normalle(v) == v and I.fatura_normalle(v) == v


def test_h6_taninmayan_durum_sayilir_sessiz_dusmez():
    from app.services import importer as I
    q, extra = I.QualityTracker(), {}
    assert I._durum_esle(["Yolda değil mi"], 0, I.teslim_normalle, "delivery_status", extra, q, 7) is None
    assert extra["delivery_status"] == "Yolda değil mi"
    assert q.to_dict()["unknown_status"]["fields"] == {"delivery_status": 1}


# ─── H7: "tasarruf" tek tanım, tek sayı ────────────────────────────────────────────────────────────────

def _h7_talep_bagi(db_path):
    """Tur 38 (siparkimlik): yalnız 365 gün penceresiyle bağlanan teklif "olası teklif" — tasarrufa/bulguya girmez. H7'nin
    niyeti (bulucu = bulgu) için U-1/U-2 ve iki teklif AYNI dahili talebe bağlanır; beklenen sayılar değişmez."""
    from app.services.kimlik import numara_anahtari as na
    c = sqlite3.connect(db_path)
    c.execute("UPDATE purchase_orders SET internal_req_no = 'UT-H7', internal_req_key = ? WHERE id IN (1, 2)", (na("UT-H7"),))
    c.execute("UPDATE quotes SET internal_req_no = 'UT-H7', internal_req_key = ? WHERE id IN (1, 2)", (na("UT-H7"),))
    c.commit()
    c.close()


def test_h7_tasarruf_bulucu_ve_bulgular_ayni_sayi(tohum, admin_client):
    _h7_talep_bagi(tohum)
    s = _get(admin_client, "/api/quotes/savings")
    # Tur 81-B rakip en ucuz: 101 (ted 1, rakip 2'nin 80) (100−80)×10 = 200 · 102/103 (ted 2, kendi 80'i sayılmaz, rakip 1'in 90)
    # (100−90)×30 = 300 · ×5 = 50 → 550 (iptal 107 alınmadı → yok)
    assert s["toplam_try"]["tutar"] == 550.0 and s["toplam_try"]["ad"] == "Tasarruf fırsatı"
    b = _get(admin_client, "/api/bulgular/")
    e = next(i for i in b["items"] if i["baslik"].startswith("En ucuz teklif seçilmedi"))
    assert e["tutar_try"] == s["toplam_try"]["tutar"]


def test_h7_ortalama_teklif_farki_tasarruf_adini_tasimaz(tohum, admin_client):
    t = _get(admin_client, "/api/analiz/ozet-ek")["tasarruf"]
    assert t["ad"] == "Medyan teklife göre fark" and "tasarruf" not in t["ad"].lower()


# ─── Şüphe: Bulgular açık taahhüt sipariş sayısı = Özet ──────────────────────────────────────────────

def test_bulgular_acik_taahhut_siparis_ozetle_ayni(tohum, admin_client):
    oz = _get(admin_client, "/api/analiz/ozet-ek")["acik_taahhut"]
    b = _get(admin_client, "/api/bulgular/")
    e = next(i for i in b["items"] if i["baslik"].startswith("Açık taahhütte bağlı sermaye"))
    assert e["sayi"] == oz["siparis"] == 2               # U-5'in tek açık kalemi kursuz: TL-yıl yok ama açık


# ─── Düşük: KDV dahil yüklenmemişken 0 değil veri yok ─────────────────────────────────────────────────

def test_kdv_dahil_yuklenmemis_veri_yok(tohum, admin_client):
    assert _get(admin_client, "/api/orders/stats/overview")["total_incl_tax"] is None
    r = admin_client.get("/api/orders/export/csv")
    assert r.status_code == 200
    satirlar = list(csv.reader(io.StringIO(r.text.lstrip("﻿"))))
    i = satirlar[0].index("Tutar (KDV Dahil)")
    assert all(s[i] == "" for s in satirlar[1:])


def test_harcama_toplami_yalniz_iptal_ve_kursuz_kumede_veri_yok(tohum, admin_client, db_path):
    # U-4 (yalnız iptal) + U-5 (kur yok) içeren küme: harcama bilinmiyor → null, 0 değil
    c = sqlite3.connect(db_path)
    from app.services.analytics import metrikler as M
    v = c.execute(f"SELECT {M.harcama_toplam_sql()} FROM order_items oi JOIN purchase_orders po "
                  "ON po.id = oi.order_id WHERE po.id IN (4, 5)").fetchone()[0]
    c.close()
    assert v is None
