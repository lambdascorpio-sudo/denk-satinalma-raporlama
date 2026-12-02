"""T13B — numara bağları (talep no, teklif/RFQ no, dahili sipariş no) HER ZAMAN firma içinde kurulur.

karar: "sip no aynı olabilir, firma kodu ile de başta filtrelemek gerekebilir". İki firmada AYNI talep no / RFQ no /
dahili no varken her yüzey yalnız kendi firmasının kaydını görür: sipariş detayı (talep, aynı teklif no'lu siparişler,
teklifler), teklif karşılaştırma listesi + kazanım, tasarruf, içgörü/uyum teklif durumu, rapor motoru teklif kuru.
Ölçüt: firma U1'in görünümü, firma U2 HİÇ yokken ne ise aynen o (değişmezlik) + beklenen değerler. Veri uydurma.

Kurgu (ürün 10, hepsi SA):
- U1: PO-A1 (Ted 1, dahili D-1, RFQ R-1, kalem talep no T-1) 100 TL · PO-A3 (Ted 1, dahili D-2, RFQ yok) 80 TL
      teklifler D-1/R-1: Ted 1 100 · Ted 2 110 ; D-2: Ted 1 80 · talep T-1 (talep eden 'Uyd Kisi 1')
- U2: PO-B2 (Ted 3, AYNI dahili D-1, AYNI RFQ R-1, AYNI talep no T-1) 50 TL
      teklifler D-1/R-1: Ted 3 50 · Ted 4 60 ; D-2: Ted 3 40 · talep T-1 (talep eden 'Uyd Kisi 2')
U2'nin teklifleri daha ucuz ve daha eski: firma koşulu düşerse U1'in kazananı, tasarrufu, teklif durumu değişir.
"""
import json
import sqlite3

import pytest

from app.database import get_db

U1, U2 = 1, 2


def _tohum(db_path, iki_firma: bool):
    c = sqlite3.connect(db_path)
    x = c.execute
    x("INSERT INTO companies(id, code, name) VALUES(1,'U1','Uydurma Firma 1')")
    x("INSERT INTO suppliers(id, name) VALUES(1,'Uyd Ted 1'),(2,'Uyd Ted 2'),(3,'Uyd Ted 3'),(4,'Uyd Ted 4')")
    x("INSERT INTO products(id, code, name) VALUES(10,'UYD-10','Uydurma Vida')")
    po = ("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, exchange_rate, "
          "internal_req_no, rfq_no, source) VALUES(?,?,?,?,?,'TRY',1.0,?,?,'SA')")
    oi = ("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, req_no) "
          "VALUES(?,10,1,'ADET',?,?,?)")
    q = ("INSERT INTO quotes(id, rfq_no, internal_req_no, supplier_id, company_id, product_id, price, quantity, unit, "
         "currency, quote_date) VALUES(?,?,?,?,?,10,?,1,'ADET','TRY',?)")
    rq = ("INSERT INTO requisitions(req_no, company_id, product_id, quantity, unit, request_date, requestor) "
          "VALUES('T-1',?,10,1,'ADET','2026-01-15',?)")
    x(po, (1, 'PO-A1', U1, 1, '2026-02-10', 'D-1', 'R-1'))
    x(oi, (1, 100.0, 100.0, 'T-1'))
    x(po, (3, 'PO-A3', U1, 1, '2026-02-10', 'D-2', None))
    x(oi, (3, 80.0, 80.0, None))
    for r in [(1, 'R-1', 'D-1', 1, U1, 100.0, '2026-02-01'), (2, 'R-1', 'D-1', 2, U1, 110.0, '2026-02-01'),
              (5, None, 'D-2', 1, U1, 80.0, '2026-02-01')]:
        x(q, r)
    x(rq, (U1, 'Uyd Kisi 1'))
    if iki_firma:
        x("INSERT INTO companies(id, code, name) VALUES(2,'U2','Uydurma Firma 2')")
        x(po, (2, 'PO-B2', U2, 3, '2026-02-12', 'D-1', 'R-1'))
        x(oi, (2, 50.0, 50.0, 'T-1'))
        for r in [(3, 'R-1', 'D-1', 3, U2, 50.0, '2026-01-20'), (4, 'R-1', 'D-1', 4, U2, 60.0, '2026-01-20'),
                  (6, None, 'D-2', 3, U2, 40.0, '2026-01-20')]:
            x(q, r)
        x(rq, (U2, 'Uyd Kisi 2'))
    c.commit()
    c.close()


def _detay(admin_client, order_id):
    d = admin_client.get(f"/api/orders/{order_id}/process").json()
    return {"talep": sorted(r["requestor"] for r in d["linked_requisitions"]),
            "rfq": sorted(r["order_no"] for r in d["rfq_comparison"]),
            "teklif": sorted(r["id"] for r in d["actual_quotes"])}


def _u1_gorunumu(admin_client):
    """Firma U1'e ait her numara-bağlı çıktının karşılaştırılabilir özeti (firma süzgeçsiz ve U1 süzgeçli)."""
    from app.routers import quotes as Q
    from app.services import rapor_motoru as RM
    from app.services.analytics import icgoru as I
    from app.services.analytics import tasarruf as T
    from app.services.analytics import uyum as U
    u1_siparis = {"PO-A1", "PO-A3"}
    conn = get_db()
    try:
        out = {}
        for ad, cid in (("tum", None), ("u1", U1)):
            groups, _ = Q.compute_comparisons(conn, company_id=cid, ayrinti=True)
            out[f"karsilastirma_{ad}"] = sorted(
                (g["internal_req_no"], g["link_status"], (g["winner"] or {}).get("supplier_name"), g["quote_count"],
                 g["min_price"], json.dumps({s: Q.tedarikci_sonucu(g, s)["sonuc"] for s in g["_ayrinti"]["teklifci"]},
                                            sort_keys=True))
                for g in groups if g["company_code"] == "U1")
            ts = T.tasarruf(conn, company_id=cid)
            out[f"tasarruf_{ad}"] = sorted((k["order_no"], k["link"], k["candidate_quotes"], k["min_quote_id"],
                                            k["saving"]) for k in ts["items"] if k["order_no"] in u1_siparis)
            ks, _, _ = U.teklif_durumlu_kalemler(conn, None, cid)
            out[f"uyum_{ad}"] = sorted((k["order_no"], k["_teklif"]) for k in ks if k["order_no"] in u1_siparis)
        tq = I._teklifler(conn, U1)
        out["icgoru"] = sorted((k["order_no"], tq.bag(k)[0], tq.bag(k)[2], sorted(q["id"] for q in tq.bag(k)[1]))
                               for k in I._Veri(conn).kalemler if k["order_no"] in u1_siparis)
        # rapor motoru teklif tabanı U1 firma süzgeciyle: TL tutar + kur yok (ortak yardımcı) + talep no grup
        # anahtarı (firma + SAKLI anahtar) — başka firmanın aynı numarası U1 satırını/grubunu değiştirmez
        flt, prm = RM._teklif_filtre(conn, {"suzgec": {"firma": U1, "yil": None, "f": []}, "donem": None})
        sup, bel = RM.teklif_supheli(conn, U1)
        # Tur 91-D: gerçek kur yolu (`_teklif_ic_sorgu`; eski `_Q_TL`/`_Q_KUR_YOK` SQL eşleri kalktı)
        ic, iprm = RM._teklif_ic_sorgu(conn, [RM._teklif_boyutu("talep_no")], flt, (sup, bel))
        out["kur"] = [tuple(r) for r in conn.execute(
            f"SELECT iid, spend, no_rate, g0k FROM ({ic}) ORDER BY iid", iprm + prm)]
    finally:
        conn.close()
    liste = admin_client.get("/api/quotes/comparisons").json()
    out["liste"] = sorted((g["internal_req_no"], g["quote_count"], (g["winner"] or {}).get("supplier_name"))
                          for g in liste["data"] if g["company_code"] == "U1")
    out["detay_a1"] = _detay(admin_client, 1)
    out["detay_a3"] = _detay(admin_client, 3)
    return json.loads(json.dumps(out, default=str))


@pytest.fixture
def olc(admin_client, db_path):
    def _olc(iki_firma):
        c = sqlite3.connect(db_path)
        for t in ("requisitions", "quotes", "order_items", "purchase_orders", "products", "suppliers", "companies"):
            c.execute(f"DELETE FROM {t}")
        c.commit()
        c.close()
        _tohum(db_path, iki_firma)
        return _u1_gorunumu(admin_client)
    return _olc


def test_baska_firmanin_ayni_numarasi_u1_gorunumunu_degistirmez(olc):
    tek = olc(False)
    iki = olc(True)
    assert [y for y in tek if iki[y] != tek[y]] == []


def test_siparis_detayi_yalniz_kendi_firmasi(olc, admin_client):
    olc(True)
    assert _detay(admin_client, 1) == {"talep": ["Uyd Kisi 1"], "rfq": ["PO-A1"], "teklif": [1, 2]}
    assert _detay(admin_client, 3)["teklif"] == [5]                      # dahili no dalı (RFQ yok)
    assert _detay(admin_client, 2) == {"talep": ["Uyd Kisi 2"], "rfq": ["PO-B2"], "teklif": [3, 4]}


def test_teklif_listesi_ve_kazanim_firma_basina(olc):
    iki = olc(True)
    # U1/D-1 grubu yalnız U1'in iki teklifi; kazanan siparişi veren Ted 1 (U2'nin ucuz Ted 3 teklifi karışmaz)
    d1 = [g for g in iki["karsilastirma_tum"] if g[0] == "D-1"]
    assert len(d1) == 1 and d1[0][2] == "Uyd Ted 1" and d1[0][3] == 2 and d1[0][4] == 100.0
    assert [g for g in iki["liste"] if g[0] == "D-1"] == [["D-1", 2, "Uyd Ted 1"]]
    # tasarruf: U1 kalemi yalnız U1 tekliflerine bağlanır. Tur 81 rakip kuralı: kazananın kendi teklifi (1) rakip değil,
    # kıyas rakibin en ucuzu (2, 110 TL) → tasarruf 0
    a1 = [k for k in iki["tasarruf_tum"] if k[0] == "PO-A1"]
    assert a1 == [["PO-A1", "talep", 2, 2, 0.0]]
