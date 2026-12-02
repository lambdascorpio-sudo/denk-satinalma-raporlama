"""Tur 60-D — BORC B4 kalan tavanlar: sessiz kesme yok.

  1. Sipariş alışkanlığı (hazır rapor): kaynak ucun iç tavanı (EN_COK_SATIR) tabloyu artık KESMEZ — tüm gruplar gelir
     (ekran sunucudan sayfalı, Excel tümü). HTTP ucunun kendi `limit` doğrulaması aynen; `toplam_satir` dürüst.
  2. Teklif özeti: hazır rapor tablosu `top=10` ile kesilmez (tüm fazla ödenen ürünler); /summary `top` ile kestiğinde
     `top_overpaid_total` kesilmeden önceki sayıyı söyler.
  3. Çapraz tablo: satır tavanı kalır ama yanıt "ilk N / toplam M" için `satir_toplam` + `satir_siniri` taşır.
Tavanlar monkeypatch ile küçültülür (binlerce satır kurmadan sınır davranışı). Fikstür UYDURMA, elle.
"""
import json
import sqlite3

import pytest

from app.services.analytics import icgoru as I
from tests.test_t48r_rapor_konulari import TOHUM as AL_TOHUM


def _x(db_path, sql):
    c = sqlite3.connect(db_path)
    c.executescript(sql)
    c.commit()
    c.close()
    I.onbellek_temizle()


# ── 1. sipariş alışkanlığı ─────────────────────────────────────────────────────────────────────────────────────────
def test_aliskanlik_hazir_rapor_ic_tavanla_kesilmez(admin_client, db_path, monkeypatch):
    from app.services.analytics import siparis_aliskanligi as S
    _x(db_path, AL_TOHUM)
    asil = S.EN_COK_SATIR
    for rid, kirilim in (("siparis-aliskanligi", "urun"), ("siparis-aliskanligi-tedarikci", "urun_tedarikci")):
        uc = admin_client.get("/api/analytics/siparis-aliskanligi", params={"kirilim": kirilim}).json()
        assert "toplam_satir" in uc, (rid, uc)
        n = uc["toplam_satir"]
        assert n >= 2, "ön koşul: en az iki grup"
        monkeypatch.setattr(S, "EN_COK_SATIR", n - 1)               # iç tavan grup sayısının altında
        I.onbellek_temizle()
        t = admin_client.get(f"/api/raporlar/hazir/{rid}").json()["tablo"]
        assert t["satir_sayisi"] == n and len(t["satirlar"]) == n and t["kesildi"] is False, rid
        s2 = admin_client.get(f"/api/raporlar/hazir/{rid}", params={"offset": 1, "limit": 1}).json()["tablo"]
        assert s2["sayfa"]["satir"] == n and s2["satirlar"] == t["satirlar"][1:2]   # sayfalı, kesik değil
        # HTTP ucu: kendi limit doğrulaması aynen (None HTTP'den gelemez), kesince toplam_satir dürüst
        assert admin_client.get("/api/analytics/siparis-aliskanligi",
                                params={"kirilim": kirilim, "limit": n}).status_code == 400
        d = admin_client.get("/api/analytics/siparis-aliskanligi", params={"kirilim": kirilim, "limit": 1}).json()
        assert len(d["satirlar"]) == 1 and d["toplam_satir"] == n
        monkeypatch.setattr(S, "EN_COK_SATIR", asil)               # undo() DEĞİL: istemci fikstürünün yamalarını da geri alır


def test_aliskanlik_servis_limit_none_tumu_gecersiz_limit_400(db_path, admin_client):
    from app.database import get_db
    from app.services.analytics import siparis_aliskanligi as S
    _x(db_path, AL_TOHUM)
    conn = get_db()
    try:
        tum = S.siparis_aliskanligi(conn, limit=None)
        assert len(tum["satirlar"]) == tum["toplam_satir"] and tum["limit"] is None
        assert tum["satirlar"] == S.siparis_aliskanligi(conn, limit=S.EN_COK_SATIR)["satirlar"]
        for kotu in (0, S.EN_COK_SATIR + 1, True, "5"):
            with pytest.raises(ValueError):
                S.siparis_aliskanligi(conn, limit=kotu)
    finally:
        conn.close()


# ── 2. teklif özeti ────────────────────────────────────────────────────────────────────────────────────────────────
EK_TEKLIF = """
INSERT INTO products(id, code, name) VALUES (30, 'U-30', 'Pul'), (31, 'U-31', 'Civata');
INSERT INTO quotes(company_id, internal_req_no, product_id, supplier_id, price, quantity, currency, quote_date) VALUES
  (1, 'T9', 30, 1, 100, 5, 'TL', '2025-02-01'), (1, 'T9', 30, 2, 130, 5, 'TL', '2025-02-01'),
  (1, 'T8', 31, 1, 10, 4, 'TL', '2025-02-01'), (1, 'T8', 31, 3, 12, 4, 'TL', '2025-02-01');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, internal_req_no) VALUES
  (90, 'S90', 1, 2, '2025-03-01', 'TRY', 'T9'), (91, 'S91', 1, 3, '2025-03-01', 'TRY', 'T8');
INSERT INTO order_items(order_id, product_id, unit_price, quantity, amount_excl_tax) VALUES
  (90, 30, 130, 5, 650), (91, 31, 12, 4, 48);
"""


def test_teklif_ozeti_hazir_rapor_top10_ile_kesilmez(admin_client, db_path, monkeypatch):
    from app.routers import quotes as Q
    from tests.test_teklif import _seed
    _seed(db_path)
    _x(db_path, EK_TEKLIF)
    s = admin_client.get("/api/quotes/summary").json()
    tl = [p["product_code"] for p in s["top_overpaid_products"]["TL"]]
    assert tl == ["U-30", "U-10", "U-31"] and s["top_overpaid_total"] == {"TL": 3, "EUR": 1}   # 150 · 100 · 8
    k = admin_client.get("/api/quotes/summary", params={"top": 2}).json()
    assert [p["product_code"] for p in k["top_overpaid_products"]["TL"]] == ["U-30", "U-10"]
    assert k["top_overpaid_total"]["TL"] == 3                         # kesik liste toplamı söyler
    # hazır rapor: ucun varsayılan top'u ne olursa olsun TÜM ürünler (tavan 1'e insin — tablo yine 3)
    gercek = Q.teklif_ozeti_hesapla
    monkeypatch.setattr(Q, "teklif_ozeti_hesapla", lambda y, f, top, t=False: gercek(y, f, 1 if top else top, t))
    I.onbellek_temizle()
    t = admin_client.get("/api/raporlar/hazir/kacan-tasarruf").json()["tablo"]
    assert [r["kod"] for r in t["satirlar"]] == ["U-30", "U-10", "U-31"]
    assert t["satir_sayisi"] == 3 and t["kesildi"] is False


# ── 3. çapraz tablo ────────────────────────────────────────────────────────────────────────────────────────────────
PIVOT_TOHUM = """
INSERT INTO companies(id, code, name) VALUES (1, 'K1', 'Firma Bir'), (2, 'K2', 'Firma Iki'), (3, 'K3', 'Firma Uc');
INSERT INTO suppliers(id, name, supplier_code) VALUES (1, 'Ted Bir', 'T1');
INSERT INTO products(id, code, name) VALUES (1, 'U1', 'Urun Bir');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate) VALUES
  (1, 'S-1', 1, 1, '2025-01-10', 'TRY', 1.0), (2, 'S-2', 2, 1, '2025-02-10', 'TRY', 1.0),
  (3, 'S-3', 3, 1, '2025-03-10', 'TRY', 1.0);
INSERT INTO order_items(order_id, product_id, quantity, amount_excl_tax) VALUES (1, 1, 1, 300), (2, 1, 1, 200), (3, 1, 1, 100);
"""


def test_capraz_tablo_ilk_n_toplam_m(admin_client, db_path, monkeypatch):
    from app.services import rapor_motoru as R
    _x(db_path, PIVOT_TOHUM)
    tanim = {"taban": "firma", "pivot": {"satir": "firma", "sutun": "ay", "deger": "harcama"}}

    def calistir():
        r = admin_client.get("/api/raporlar/calistir", params={"tanim": json.dumps(tanim)})
        assert r.status_code == 200, r.text
        return r.json()["pivot"]

    tam = calistir()
    assert tam["satir_toplam"] == 3 and tam["kesilen_satir"] == 0 and tam["satir_siniri"] == R.PIVOT_SATIR_EN_COK
    monkeypatch.setattr(R, "PIVOT_SATIR_EN_COK", 2)
    I.onbellek_temizle()
    p = calistir()
    assert len(p["satirlar"]) == 2 and p["satir_siniri"] == 2
    assert p["satir_toplam"] == 3 and p["kesilen_satir"] == 1
    assert p["toplam"] == tam["toplam"] == 600                       # toplamlar tümünden
