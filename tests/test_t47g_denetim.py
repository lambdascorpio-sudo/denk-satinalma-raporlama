"""Tur 47 G — taze göz denetimi (DOGRULAMA-47) düzeltmelerinin testleri. Tüm veri UYDURMADIR; beklenen sayılar
fixture'dan elle hesaplandı (yorumlarda).

1) Fatura fiyat sınıfı SINIRLARI (SQL + Python aynı anda): 'ayni' 0,8–1,25 · 'tl' r/kur 0,8–1,25 · 'supheli' >10 / <0,1.
2) Mükerrer fatura tutarı: 'supheli' kalem TL toplamına girmez (ayrı sayılır), 'tl' sınıfında fatura kurla ÇARPILMAZ.
3) Üçlü eşleşme: teslimi süren kalemde teslim farkı yok · 'tl' sınıfında fatura TL etiketiyle.
4) Tedarikçi "Onay → stok" başlangıcı onay ?? sipariş + yedek sayacı · "Talep → sipariş" = sipariş − talep (T5).
5) Paket içe aktarma: tüm teklifler değişmemişse "0 kayıt" uyarısı yok, değişmeyen sayı korunur.
"""
import sqlite3

import pytest

from app.services.analytics import icgoru as I
from app.services.analytics import metrikler as M


def _x(db_path, sql):
    c = sqlite3.connect(db_path)
    c.executescript(sql)
    c.commit()
    c.close()


def _conn(db_path):
    c = sqlite3.connect(db_path)
    c.row_factory = sqlite3.Row
    return c


# ═══ 1) Sınıf sınırları ═══════════════════════════════════════════════════════════════════════════════════════════
# O93 TL · O94 USD kur 30 (sipariş br 10 USD). r = fatura br ÷ sipariş br.
SINIR_TOHUM = """
INSERT INTO companies(id, code, name) VALUES (93, 'G1', 'G Firma');
INSERT INTO suppliers(id, name) VALUES (93, 'G Ted');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_date, currency, exchange_rate)
VALUES (93, 'G-1', 93, 93, '2026-01-01', '2026-01-01', 'TL', 1.0),
       (94, 'G-2', 93, 93, '2026-01-01', '2026-01-01', 'USD', 30.0);
INSERT INTO order_items(id, order_id, quantity, unit_price, amount_excl_tax, delivery_status, invoice_status,
                        received_qty, stock_entry_date, invoice_unit_price, currency, exchange_rate) VALUES
 (931, 93, 10, 100, 1000, 'OK', 'OK', 10, '2026-01-05', 126, 'TL', 1.0),    -- r 1,26: 'ayni' üst sınırın hemen dışı → normal
 (932, 93, 10, 100, 1000, 'OK', 'OK', 10, '2026-01-05', 79, 'TL', 1.0),     -- r 0,79: alt sınırın hemen dışı → normal
 (933, 93, 10, 100, 1000, 'OK', 'OK', 10, '2026-01-05', 10, 'TL', 1.0),     -- r 0,1 → Tur 89: supheli (K=2 bandı dışı; eski: normal)
 (934, 93, 10, 100, 1000, 'OK', 'OK', 10, '2026-01-05', 9.9, 'TL', 1.0),    -- r 0,099 → supheli
 (935, 93, 10, 100, 1000, 'OK', 'OK', 10, '2026-01-05', 1000, 'TL', 1.0),   -- r 10 = miktar → Tur 89: supheli (satır toplamı; eski: normal)
 (936, 93, 10, 100, 1000, 'OK', 'OK', 10, '2026-01-05', 1001, 'TL', 1.0),   -- r 10,01 → supheli
 (937, 93, 10, 100, 1000, 'OK', 'OK', 10, '2026-01-05', 125, 'TL', 1.0),    -- r 1,25 dahil → ayni
 (938, 93, 10, 100, 1000, 'OK', 'OK', 10, '2026-01-05', 80, 'TL', 1.0),     -- r 0,8 dahil → ayni
 (941, 94, 10, 10, 100, 'OK', 'OK', 10, '2026-01-05', 375, 'USD', 30.0),    -- r/kur 1,25 dahil → tl
 (942, 94, 10, 10, 100, 'OK', 'OK', 10, '2026-01-05', 240, 'USD', 30.0),    -- r/kur 0,8 dahil → tl
 (943, 94, 10, 10, 100, 'OK', 'OK', 10, '2026-01-05', 378, 'USD', 30.0),    -- r/kur 1,26 (r 37,8 > 10) → supheli
 (944, 94, 10, 10, 100, 'OK', 'OK', 10, '2026-01-05', 237, 'USD', 30.0),    -- r/kur 0,79 (r 23,7 > 10) → supheli
 (945, 94, 10, 10, 100, 'OK', 'OK', 10, '2026-01-05', 15, 'USD', 30.0),     -- r 1,5 → normal ('ayni' bandı 1,5'e kayarsa yakalar)
 (946, 94, 10, 10, 100, 'OK', 'OK', 10, '2026-01-05', 90, 'USD', 30.0);     -- r 9, r/kur 0,3 → Tur 89: supheli (K=2 bandı dışı; eski: normal)
"""
# Tur 90-B: 941/942 oran kurla 1,25 / 0,8 — TL dalının sınırları hâlâ DAHİL (943/944 dışarıda kalır, şüpheli), ama
# fatura günü kuru yok (fatura tarihi boş) ve |oran − 1| > %3 → 'kur_farki' (kur farkı olabilir; eski 'tl')
SINIR_BEKLENEN = {931: "normal", 932: "normal", 933: "supheli", 934: "supheli", 935: "supheli", 936: "supheli",
                  937: "ayni", 938: "ayni", 941: "kur_farki", 942: "kur_farki", 943: "supheli", 944: "supheli",
                  945: "normal", 946: "supheli"}


def _sinir(db_path):
    _x(db_path, SINIR_TOHUM)
    c = _conn(db_path)
    sql = dict(c.execute(f"SELECT oi.id, {M.fatura_fiyat_sinifi_sql()} FROM order_items oi "
                         "JOIN purchase_orders po ON po.id = oi.order_id WHERE oi.id BETWEEN 931 AND 946").fetchall())
    ks = [k for k in I._kapsam_kalemleri(c, None, None) if 931 <= k["id"] <= 946]
    c.close()
    return sql, ks


def test_t47g_sinif_sinirlari_sql(db_path, admin_client):
    sql, _ = _sinir(db_path)
    assert sql == SINIR_BEKLENEN


def test_t47g_sinif_sinirlari_python(db_path, admin_client):
    _, ks = _sinir(db_path)
    assert {k["id"]: M.fatura_fiyat_sinifi(k) for k in ks} == SINIR_BEKLENEN


# ═══ 2) Mükerrer fatura tutarı ════════════════════════════════════════════════════════════════════════════════════
# Tedarikçi 95, fatura no 'MF-1': ilk sipariş O95 (TL, 2026-01-01) · ikinci O96 (USD kur 30, 2026-02-01; sipariş br 10):
#   961 'tl'      fatura br 330 × gelen 10 = 3.300 (fatura TL yazılmış — kurla ÇARPILMAZ)       → 3.300 TL
#   962 'supheli' fatura br 500 (r 50, r/kur 1,67) — TL toplamına GİRMEZ, ayrı sayılır       → 0
#   963 'ayni'    fatura br 10 × 10 = 100 USD × 30                                         → 3.000 TL
# Mükerrer tutar = 6.300 TL, şüpheli 1. (Eski hata: 3.300×30 + 5.000×30 + 3.000 = 252.000)
MUKERRER_TOHUM = """
INSERT INTO companies(id, code, name) VALUES (95, 'M1', 'M Firma');
INSERT INTO suppliers(id, name) VALUES (95, 'M Ted');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_date, currency, exchange_rate)
VALUES (95, 'M-1', 95, 95, '2026-01-01', '2026-01-01', 'TL', 1.0),
       (96, 'M-2', 95, 95, '2026-02-01', '2026-02-01', 'USD', 30.0);
INSERT INTO order_items(id, order_id, quantity, unit_price, amount_excl_tax, delivery_status, invoice_status,
                        received_qty, stock_entry_date, invoice_unit_price, currency, exchange_rate, invoice_no,
                        invoice_key) VALUES
 (951, 95, 10, 100, 1000, 'OK', 'OK', 10, '2026-01-05', 100, 'TL', 1.0, 'MF-1', 'MF1'),
 (961, 96, 10, 10, 100, 'OK', 'OK', 10, '2026-02-05', 330, 'USD', 30.0, 'MF-1', 'MF1'),
 (962, 96, 10, 10, 100, 'OK', 'OK', 10, '2026-02-05', 500, 'USD', 30.0, 'MF-1', 'MF1'),
 (963, 96, 10, 10, 100, 'OK', 'OK', 10, '2026-02-05', 10, 'USD', 30.0, 'MF-1', 'MF1');
"""


def _mukerrer_kalemleri(db_path):
    _x(db_path, MUKERRER_TOHUM)
    c = _conn(db_path)
    ks = [k for k in I._kapsam_kalemleri(c, None, None) if k["supplier_id"] == 95]
    c.close()
    return ks


def test_t47g_mukerrer_supheli_haric_tl_kurla_carpilmaz(db_path, admin_client):
    ks = _mukerrer_kalemleri(db_path)
    # Tur 90-B: 961 TL fatura, fatura günü kuru yok, oran kurla ×1,1 → 'kur_farki'; fatura yine TL yazılmış sayılır —
    # tutarı kurla ÇARPILMAZ (icgoru.fatura_tutari_tl: 'tl' ve 'kur_farki'), mükerrer tutar değişmez
    assert {k["id"]: M.fatura_fiyat_sinifi(k) for k in ks} == {951: "ayni", 961: "kur_farki", 962: "supheli",
                                                                963: "ayni"}
    g = I.mukerrer_fatura_gruplari(ks)
    assert len(g["gruplar"]) == 1
    m = g["gruplar"][0]
    assert m["siparis"] == [95, 96]
    assert m["tutar_try"] == 6300.0                     # 3.300 (tl, kur yok) + 3.000 (ayni × 30); şüpheli girmez
    assert (m["supheli"], m["tutar_bilinmeyen"], g["supheli"]) == (1, 0, 1)


def test_t47g_bulgular_mukerrer_tutar_ve_dayanak(db_path, admin_client):
    _x(db_path, MUKERRER_TOHUM)
    by = {b["kural"]: b for b in admin_client.get("/api/bulgular/").json()["items"]}
    m = by["mukerrer-fatura"]
    assert (m["hesap"], m["sayi"], m["tutar_try"]) == ("bulgu", 1, 6300.0)
    assert "birim/tutar uyumsuz 1 kalem" in m["alt"]


def test_t47g_fatura_tutari_tl_tek_kural(db_path, admin_client):
    ks = {k["id"]: k for k in _mukerrer_kalemleri(db_path)}
    assert I.fatura_tutari_tl(ks[961]) == 3300.0         # 'tl': fatura zaten TL
    assert I.fatura_tutari_tl(ks[963]) == 3000.0         # 'ayni': kalem kuruyla
    assert I.fatura_para_birimi(ks[961]) == M.YEREL_PB and I.fatura_para_birimi(ks[963]) == ks[963]["cur"]


# ═══ 3) Üçlü eşleşme ══════════════════════════════════════════════════════════════════════════════════════════════
UCLU_TOHUM = """
INSERT INTO companies(id, code, name) VALUES (97, 'U1', 'U Firma');
INSERT INTO suppliers(id, name) VALUES (97, 'U Ted');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_date, currency, exchange_rate)
VALUES (97, 'U-1', 97, 97, '2026-01-01', '2026-01-01', 'TL', 1.0),
       (98, 'U-2', 97, 97, '2026-01-01', '2026-01-01', 'USD', 30.0);
INSERT INTO order_items(id, order_id, quantity, unit_price, amount_excl_tax, delivery_status, invoice_status,
                        received_qty, stock_entry_date, invoice_unit_price, currency, exchange_rate) VALUES
 (971, 97, 12, 100, 1200, 'Kısmen', 'Kısmen', 4, '2026-01-05', 100, 'TL', 1.0),   -- teslimi sürüyor → teslim farkı YOK
 (972, 97, 12, 100, 1200, 'OK', 'OK', 4, '2026-01-05', 100, 'TL', 1.0),           -- teslim edildi, eksik → teslim farkı
 (981, 98, 10, 10, 100, 'OK', 'OK', 10, '2026-01-05', 300, 'USD', 30.0);          -- 'tl' (r/kur 1,0), eşleşir
"""


def test_t47g_uclu_acik_kalemde_teslim_farki_yok(db_path, admin_client):
    _x(db_path, UCLU_TOHUM)
    c = _conn(db_path)
    ks = {k["id"]: k for k in I._kapsam_kalemleri(c, None, None) if k["supplier_id"] == 97}
    c.close()
    assert I.uclu_eslesme(ks[971], 0.20, 1.0) == ("eslesti", 0.0)
    s, f = I.uclu_eslesme(ks[972], 0.20, 1.0)
    assert s == "teslim_farki" and f == -800.0           # (4 − 12) × 100
    # fatura farkı kuralıyla aynı: açık kalemde miktar farkı aranmaz
    assert I.fatura_farki_kalemi(ks[971], 1.0, 0.20) == ("karsilastirildi", 0.0, 0.0)


def test_t47g_uclu_karti_tl_etiketi(db_path, admin_client):
    _x(db_path, UCLU_TOHUM)
    r = admin_client.get("/api/icgoru/kalem/981")
    assert r.status_code == 200, r.text
    k = next(x for x in r.json()["items"] if x["key"] == "uclu_eslesme_tutar")
    assert k["value"] == 0
    assert "fatura 3.000,00 TL" in k["sentence"] and "3.000,00 USD" not in k["sentence"], k["sentence"]
    o = admin_client.get("/api/orders/98").json()
    it = next(i for i in o["items"] if i["id"] == 981)
    assert (it["fatura_para_birimi"], it["fatura_fiyat_sinifi"], it["kalem_para_birimi"]) == ("TL", "tl", "USD")


# ═══ 4) Süre başlangıcı ═══════════════════════════════════════════════════════════════════════════════════════════
# Tedarikçi 99: S1 onaylı (onay 01-10, sipariş 01-01, stok 01-20 → 10 gün) · S2 onaysız (sipariş 01-01, stok 01-31 →
# sipariş tarihinden 30 gün; yedek 1). Ortalama (10 + 30) / 2 = 20 gün. Talep 2025-12-27 → sipariş 01-01 = 5 gün
# (T5; onaya göre olsaydı S1 14 gün).
SURE_TOHUM = """
INSERT INTO companies(id, code, name) VALUES (99, 'S1', 'S Firma');
INSERT INTO suppliers(id, name) VALUES (99, 'S Ted');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, request_date, approval_date, order_date, currency)
VALUES (991, 'S-1', 99, 99, '2025-12-27', '2026-01-10', '2026-01-01', 'TL'),
       (992, 'S-2', 99, 99, '2025-12-27', NULL, '2026-01-01', 'TL');
INSERT INTO order_items(id, order_id, quantity, unit_price, amount_excl_tax, delivery_status, invoice_status,
                        received_qty, stock_entry_date) VALUES
 (9911, 991, 1, 100, 100, 'OK', 'OK', 1, '2026-01-20'),
 (9921, 992, 1, 100, 100, 'OK', 'OK', 1, '2026-01-31');
"""


def test_t47g_tedarikci_onay_stok_baslangic_ve_yedek(db_path, admin_client):
    _x(db_path, SURE_TOHUM)
    j = admin_client.get("/api/suppliers/99").json()
    lt = j["lead_times"]
    assert lt["avg_order_to_stock"] == 20.0              # onaysız kalem sessizce DÜŞMEZ (eski: yalnız 10)
    assert lt["onay_yok"] == {"order_to_stock": 1, "order_to_invoice": 0}
    assert lt["onay_yok_uyari"] == M.onay_yok_metni(1)


def test_t47g_talep_siparis_t5(db_path, admin_client):
    from app.services.analytics.karne import surec_ortalamalari_sql
    _x(db_path, SURE_TOHUM)
    c = _conn(db_path)
    r = c.execute(f"SELECT {surec_ortalamalari_sql(tj=None)} FROM purchase_orders po JOIN order_items oi "
                  "ON oi.order_id = po.id WHERE po.id = 991").fetchone()
    c.close()
    assert (r["avg_req_to_order_days"], r["req_to_order_n"]) == (5.0, 1)   # talep → SİPARİŞ (onay → 14 olurdu)
    o = admin_client.get("/api/orders/991/process").json()
    sc = o["order_scorecard"]
    vals = [o["benchmarks"]["avg_req_to_order_days"]] + [sc[x]["avg_req_to_order_days"] for x in ("order", "supplier", "global")]
    assert vals == [5.0, 5.0, 5.0, 5.0], vals            # sipariş, tedarikçi, genel ortalama: aynı T5 tanımı


def test_t47g_gecikmis_tanim_metni_acik_tanimiyla_ayni():
    t = M.tanim_gecikmis(30)
    assert M.TANIM_ACIK in t and "'OK' ya da 'Fazla' olmayan" not in t


# ═══ 5) Paket içe aktarma: değişmeyen teklifler ═══════════════════════════════════════════════════════════════════

def test_t47g_paket_tum_teklifler_degismemis_uyari_yok(admin_client, db_path):
    from tests.test_t18c_toplu_ice_aktarma import H_SIP, H_TEK, _kitap, _onayli, _paket, _sip, _tek, _uygula
    ilk = _kitap([("Siparişler", [H_SIP] + _sip()), ("Teklifler", [H_TEK] + _tek())])
    pj = _paket(admin_client, ("ilk.xlsx", ilk))
    j = _uygula(admin_client, pj, _onayli(pj, *[k["kaynak"] for k in pj["kaynaklar"]]))
    assert j["ok"] is True, j
    tekrar = _kitap([("Teklifler", [H_TEK] + _tek())])                # aynı 9 teklif — hepsi veritabanında birebir aynı
    pj2 = _paket(admin_client, ("tekrar.xlsx", tekrar))
    j2 = _uygula(admin_client, pj2, _onayli(pj2, *[k["kaynak"] for k in pj2["kaynaklar"]]))
    x = j2["kaynaklar"][0]
    assert (x.get("inserted") or 0) + (x.get("updated") or 0) == 0, x
    assert x["quotes_unchanged"] == 9, x
    assert x["uyari"] is None, x
    assert j2["durum"] == "tamam" and j2["uyarilar"] == [], j2
