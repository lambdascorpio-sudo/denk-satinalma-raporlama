"""Para birimi tek kuralı (KAPI, Tur 4): boş / yalnız boşluk / NULL / 'TRY' / ' tl ' → TL (kur çevrimsiz tutar);
kur kuralı, sayaçlar ve serbest kırılım AYNI normalleştirmeyi kullanır. Uydurma fixture."""
import sqlite3

import pytest

from app.services.analytics import metrikler as M


@pytest.mark.parametrize("v,beklenen", [(None, "TL"), ("", "TL"), ("   ", "TL"), ("TRY", "TL"), (" tl ", "TL"),
                                         ("usd", "USD"), (" EUR ", "EUR")])
def test_python_esi(v, beklenen):
    assert M.para_birimi(v) == beklenen


def test_sql_python_ayni():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE po(currency TEXT)")
    vals = [None, "", "   ", "TRY", " tl ", "usd", " EUR "]
    c.executemany("INSERT INTO po VALUES(?)", [(v,) for v in vals])
    sql = [r[0] for r in c.execute(f"SELECT {M.para_birimi_sql('po', None)} FROM po")]
    assert sql == [M.para_birimi(v) for v in vals]


def test_bos_para_birimi_tutara_girer_ve_kirilimda_tek_tl(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO companies(id, code, name) VALUES(1,'A','A')")
    c.execute("INSERT INTO suppliers(id, name) VALUES(1,'X')")
    for i, cur in enumerate(["TL", "TRY", "", "  ", None], start=1):
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, "
                  "exchange_rate, source) VALUES(?,?,1,1,'2025-01-10',?,NULL,'SA')", (i, f"P{i}", cur))
        c.execute("INSERT INTO order_items(order_id, amount_excl_tax) VALUES(?, 100)", (i,))
    c.commit(); c.close()
    k = admin_client.get("/api/analytics/kpis").json()
    assert k["total_spend"] == 500                          # beşi de TL: hiçbiri "kur yok" değil
    assert k["basis"]["total_spend"]["missing_rate"] == 0
    b = admin_client.get("/api/analytics/breakdown", params={"dim": "para_birimi", "measure": "harcama"}).json()
    rows = b.get("rows", b if isinstance(b, list) else [])
    etiketler = [r.get("label") for r in rows]
    assert etiketler == ["TL"], etiketler                   # TRY / TL / boş ayrı grup DEĞİL
