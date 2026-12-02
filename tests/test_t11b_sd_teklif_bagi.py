"""T16B (KAPI, karar 2026-09-29) — teklif↔sipariş bağı TÜM siparişlere aynı kuralla kurulur.

Eski T11B kuralı ("yalnız SA siparişi teklif bağına girer") kalktı: "Satınalma / Satınalma dışı" ayrımı piyasada yok,
ayrım gerekiyorsa Sipariş Tipi sütunundan yapılır. purchase_orders.source artık anlamsızdır — aynı veri 'SA' ya da
eski 'SD' kaynağıyla yazılmış olsun, teklif bağlayan her yüzey (karşılaştırma + kazanım, tasarruf, içgörü/uyum teklif
durumu, rapor motoru teklif kuru, sipariş detayı teklif bağı) BİREBİR aynı sonucu verir. Veri uydurma.

Kurgu (firma 1, ürün 10):
- PO-A  (S1, talep T1, teklif no R1) 100 TL — T1 teklifleri S1 100 · S2 110 → S1 kazandı
- T2 teklifleri S1 90 · S3 95
- PO-D  (eski kaynak, S3, talep T2, teklif no R1) 95 TL — T2 grubu siparişe bağlanır, PO-A'nın teklif no
  karşılaştırmasına girer
- T3 teklifi 10 USD (kendi kuru yok); PO-U (eski kaynak, talep T3, USD kur 30) — rapor motoru teklif kuru ekranla TEK
  kur önceliği (Tur 91-D, metrikler.teklif_tl_kuru; kıyas tarihi teklifin bağlı siparişinin tarihi): PO-U varken
  bağlı sipariş gününün USD kuru 30 → 300 TL; PO-U yokken sipariş kuru da yok → 'kur yok'
"""
import json
import sqlite3

import pytest

from app.database import get_db


def _tohum(db_path, sd: str, kaynak: str = "SD"):
    """sd: 'yok' (PO-D/PO-U yok) · 'numarasiz' (talep/teklif no boş) · 'numarali'. kaynak: PO-D/PO-U'nun source'u."""
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO companies(id, code, name) VALUES(1,'U1','Uydurma Firma')")
    x("INSERT INTO suppliers(id, name) VALUES(1,'Uyd Ted 1'),(2,'Uyd Ted 2'),(3,'Uyd Ted 3')")
    x("INSERT INTO products(id, code, name) VALUES(10,'UYD-10','Uydurma Vida')")
    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, "
          "internal_req_no, rfq_no, source) VALUES(?,?,1,?,?,?,?,?,?,?)")
    oi = ("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax) "
          "VALUES(?,10,1,'ADET',?,?)")
    x(po, (1, 'PO-A', 1, '2026-02-10', 'TRY', 1.0, 'T1', 'R1', 'SA'))
    x(oi, (1, 100.0, 100.0))
    if sd != "yok":
        numara = sd == "numarali"
        x(po, (2, 'PO-D', 3, '2027-06-01', 'TRY', 1.0, 'T2' if numara else None, 'R1' if numara else None, kaynak))
        x(oi, (2, 95.0, 95.0))
        x(po, (3, 'PO-U', 3, '2027-06-01', 'USD', 30.0, 'T3' if numara else None, None, kaynak))
        x(oi, (3, 10.0, 10.0))
    q = ("INSERT INTO quotes(id, rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, "
         "currency, quote_date) VALUES(?,?,?,?,1,10,?,1,'ADET',?,'2026-02-01')")
    for r in [(1, 'R1', 'T1', 1, 100.0, 'TRY'), (2, 'R1', 'T1', 2, 110.0, 'TRY'),
              (3, None, 'T2', 1, 90.0, 'TRY'), (4, None, 'T2', 3, 95.0, 'TRY'),
              (5, None, 'T3', 2, 10.0, 'USD')]:
        x(q, r)
    c.commit()
    c.close()


def _teklif_olcumleri(admin_client):
    """Teklif bağlayan her yüzeyin çıktısı (karşılaştırılabilir JSON)."""
    from app.routers import quotes as Q
    from app.services import rapor_motoru as RM
    from app.services.analytics import icgoru as I
    from app.services.analytics import tasarruf as T
    from app.services.analytics import uyum as U
    conn = get_db()
    try:
        groups, basis = Q.compute_comparisons(conn, ayrinti=True)
        karsilastirma = {
            "gruplar": sorted((g["internal_req_no"], g["link_status"], (g["winner"] or {}).get("supplier_name"),
                               g["quote_count"]) for g in groups),
            "basis": basis,
            "kazanim_s1": sorted((g["internal_req_no"], json.dumps(Q.tedarikci_sonucu(g, 1), default=str,
                                                                   sort_keys=True))
                                 for g in groups if 1 in g["_ayrinti"]["teklifci"]),
        }
        ts = T.tasarruf(conn)
        tasarruf = ts
        ks, _, kapsama = U.teklif_durumlu_kalemler(conn, None, None)
        uyum_durum = sorted((k["order_no"], k["_teklif"]) for k in ks)
        TQ = I._teklifler(conn, 1)
        icgoru = sorted((k["order_no"], TQ.bag(k)[0], TQ.bag(k)[2]) for k in I._Veri(conn).kalemler)
        # teklif kuru = rapor motorunun TL tutarı + kur yok bayrağı — gerçek kur yolu (Tur 91-D: `_teklif_ic_sorgu`,
        # geçici kur tablosu M.teklif_tl_kuru; eski `_Q_TL`/`_Q_KUR_YOK` SQL eşleri kalktı)
        ic, iprm = RM._teklif_ic_sorgu(conn, [], "", RM.teklif_supheli(conn))
        kur = [tuple(r) for r in conn.execute(f"SELECT iid, spend, no_rate FROM ({ic}) ORDER BY iid", iprm)]
    finally:
        conn.close()
    alan_suzgecli = admin_client.get("/api/quotes/comparisons", params={"f": "tedarikci:3"}).json()
    detay = admin_client.get("/api/orders/1/process").json()
    siparis_a = {"rfq": sorted(r["order_no"] for r in detay["rfq_comparison"]),
                 "teklif": sorted(q["id"] for q in detay["actual_quotes"])}
    return {"karsilastirma": karsilastirma, "alan_suzgecli": alan_suzgecli, "tasarruf": tasarruf, "uyum": uyum_durum, "icgoru": icgoru, "kur": kur,
            "siparis_a": siparis_a}


@pytest.fixture
def olc(admin_client, db_path):
    def _olc(sd, kaynak="SD"):
        c = sqlite3.connect(db_path)
        for t in ("quotes", "order_items", "purchase_orders", "products", "suppliers", "companies"):
            c.execute(f"DELETE FROM {t}")
        c.commit()
        c.close()
        _tohum(db_path, sd, kaynak)
        return json.loads(json.dumps(_teklif_olcumleri(admin_client), default=str))
    return _olc


def test_kaynak_teklif_bagini_degistirmez(olc):
    """Aynı veri: PO-D/PO-U eski 'SD' kaynağıyla ya da 'SA' ile yazılmış — her teklif yüzeyi birebir aynı."""
    sd = olc("numarali", "SD")
    sa = olc("numarali", "SA")
    assert [y for y in sa if sa[y] != sd[y]] == []


def test_teklif_bagi_tum_siparislerde(olc):
    """Eski "yalnız SA" koşulu kalktı: PO-D/PO-U'nun numaraları teklif bağına GİRER (eski kurgunun tersi)."""
    yok = olc("yok")
    numarali = olc("numarali")
    assert numarali["karsilastirma"] != yok["karsilastirma"]
    assert numarali["siparis_a"]["rfq"] == ["PO-A", "PO-D"]
    # Tur 91-D (S1): T3 teklifinin kıyas günü bağlı siparişin (PO-U) tarihi → o günün USD sipariş kuru 30 → 300 TL; PO-U
    # yokken kur yok, TL toplamı dışı (eskiden rapor yalnız teklifin kendi kurunu okuyordu: iki durumda da kur yok)
    assert {i: (tl, ky) for i, tl, ky in numarali["kur"]}[5] == (300.0, 0)
    assert {i: (tl, ky) for i, tl, ky in yok["kur"]}[5] == (None, 1)
    assert [r for r in numarali["kur"] if r[0] != 5] == [r for r in yok["kur"] if r[0] != 5]
    assert {i: tl for i, tl, _ in numarali["kur"]}[1] == 100.0
    assert numarali["alan_suzgecli"] != yok["alan_suzgecli"]


def test_eski_sd_siparis_detayinda_teklif_bagi_var(admin_client, db_path):
    _tohum(db_path, "numarali")
    d = admin_client.get("/api/orders/2/process").json()
    assert sorted(r["order_no"] for r in d["rfq_comparison"]) == ["PO-A", "PO-D"]
    assert d["actual_quotes"]
