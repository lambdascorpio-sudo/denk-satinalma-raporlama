"""Tur 83-C — Teklif karşılaştırması: teklif termini (teklif tarihi + teslim günü) ve teslim günü özeti.
Tüm veri UYDURMA; beklenen değerler ELLE hesaplandı.

Sipariş 1 (TRY, seçilen A) · kalemler K1..K4 (ürün 1..4) · istenen termin K1-K3 2025-03-20, K4 boş.
Teklif tarihi hepsinde 2025-03-01.
            K1        K2        K3        K4        termin (K1/K2/K3/K4)                     termine uyan
  A         10 gün    10 gün    10 gün    10 gün    03-11 (−9) · 03-11 · 03-11 · 03-11 (—)   3 / 3
  B         10 gün    10 gün    90 gün    90 gün    03-11 (−9) · 03-11 · 05-30 (+71) · —     2 / 3
  C         boş       boş       20 gün    boş       — · — · 03-21 (+1) · —                    0 / 1
  D         boş       boş       boş       0 (=bilinmiyor)   hepsi veri yok                  veri yok
Sipariş 2: tüm teslim günleri boş → termin_var False.
"""
import io
import sqlite3

import openpyxl
import pytest

A, B, C, D = 21, 22, 23, 24
URL = "/api/orders/{}/teklif-karsilastirma"


def _q(rfq, sup, urun, gun):
    g = "NULL" if gun is None else gun
    return f"('{rfq}', '{rfq}', {sup}, 1, {urun}, 10, 1, 'AD', 'TRY', NULL, '2025-03-01', {g})"


TESLIM = {A: (10, 10, 10, 10), B: (10, 10, 90, 90), C: (None, None, 20, None), D: (None, None, None, 0)}
TEKLIFLER = [_q("R1", s, u + 1, g) for s, gunler in TESLIM.items() for u, g in enumerate(gunler)]
TEKLIFLER += [_q("R2", s, 1, None) for s in (A, B)]

SEED = f"""
INSERT INTO companies(id, code, name) VALUES (1, 'U1', 'Uyd Firma');
INSERT INTO suppliers(id, name, supplier_code) VALUES ({A}, 'Uyd Ted A', 'TA'), ({B}, 'Uyd Ted B', 'TB'),
    ({C}, 'Uyd Ted C', 'TC'), ({D}, 'Uyd Ted D', 'TD');
INSERT INTO products(id, code, name, unit) VALUES (1, 'P1', 'Uyd Urun 1', 'AD'), (2, 'P2', 'Uyd Urun 2', 'AD'),
    (3, 'P3', 'Uyd Urun 3', 'AD'), (4, 'P4', 'Uyd Urun 4', 'AD');
INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_date, currency, exchange_rate,
    rfq_no, rfq_key, source) VALUES
    (1, 'UYD-1', 1, {A}, '2025-03-05', '2025-03-05', 'TRY', 1.0, 'R1', 'R1', 'SA'),
    (2, 'UYD-2', 1, {A}, '2025-03-05', '2025-03-05', 'TRY', 1.0, 'R2', 'R2', 'SA');
INSERT INTO order_items(id, order_id, product_id, quantity, unit, unit_price, amount_excl_tax, promised_date) VALUES
    (1, 1, 1, 1, 'AD', 10, 10, '2025-03-20'), (2, 1, 2, 1, 'AD', 10, 10, '2025-03-20'),
    (3, 1, 3, 1, 'AD', 10, 10, '2025-03-20'), (4, 1, 4, 1, 'AD', 10, 10, NULL),
    (5, 2, 1, 1, 'AD', 10, 10, '2025-03-20');
INSERT INTO quotes(rfq_no, rfq_key, supplier_id, company_id, product_id, price, quantity, unit, currency,
    exchange_rate, quote_date, teslim_gunu) VALUES
    {", ".join(TEKLIFLER)};
"""


@pytest.fixture
def ac(admin_client, db_path):
    c = sqlite3.connect(db_path)
    c.executescript(SEED)
    c.commit()
    c.close()
    return admin_client


def _d(ac, oid=1):
    r = ac.get(URL.format(oid))
    assert r.status_code == 200, r.text
    return r.json()


def _sutun(d, tid):
    return next(c for c in d["sutunlar"] if c["tedarikci_id"] == tid)


def _hucre(d, kalem_no, tid):
    s = next(x for x in d["satirlar"] if x["no"] == kalem_no)
    return s["hucreler"][_sutun(d, tid)["anahtar"]]


def test_hepsi_10_gun_termine_uyar(ac):
    d = _d(ac)
    assert d["termin_var"] is True
    a = _sutun(d, A)
    assert a["teslim_gunu_dagilim"] == [{"gun": 10, "kalem": 4}] and a["teslim_gunu_kalem"] == 4
    assert a["ticari_sartlar"]["teslim_gunu"] == 10
    h = _hucre(d, 1, A)
    assert h["termin"] == "2025-03-11" and h["termin_gecikme_gun"] == -9
    # K4'ün istenen termini yok → termin var, gecikme yok, paydaya girmez
    h4 = _hucre(d, 4, A)
    assert h4["termin"] == "2025-03-11" and h4["termin_gecikme_gun"] is None
    assert (a["termine_uyan"], a["termin_bilinen"]) == (3, 3)


def test_karisik_10_90_dagilim_ve_gecikme(ac):
    d = _d(ac)
    b = _sutun(d, B)
    assert b["ticari_sartlar"]["teslim_gunu"] is None and "teslim_gunu" in b["ticari_sart_karisik"]
    assert b["teslim_gunu_dagilim"] == [{"gun": 10, "kalem": 2}, {"gun": 90, "kalem": 2}]
    h3 = _hucre(d, 3, B)
    assert h3["termin"] == "2025-05-30" and h3["termin_gecikme_gun"] == 71
    assert (b["termine_uyan"], b["termin_bilinen"]) == (2, 3)


def test_teslim_gunu_bos_termin_veri_yok(ac):
    d = _d(ac)
    c = _sutun(d, C)
    assert _hucre(d, 1, C)["termin"] is None and _hucre(d, 1, C)["termin_gecikme_gun"] is None
    assert c["teslim_gunu_dagilim"] == [{"gun": 20, "kalem": 1}] and c["teslim_gunu_kalem"] == 4
    h3 = _hucre(d, 3, C)
    assert h3["termin"] == "2025-03-21" and h3["termin_gecikme_gun"] == 1
    assert (c["termine_uyan"], c["termin_bilinen"]) == (0, 1)      # 0 uyan GERÇEK sayı (1 bilinen kalem)
    # "0" gün = bilinmiyor → termin yok, uyar sayılmaz; hiç bilinen yok → None (0 değil)
    dd = _sutun(d, D)
    assert all(_hucre(d, n, D)["termin"] is None for n in (1, 2, 3, 4))
    assert dd["termine_uyan"] is None and dd["termin_bilinen"] == 0 and dd["teslim_gunu_dagilim"] == []


def test_termin_var_ve_kural_kapsami(ac):
    d = _d(ac)
    assert "teklif tarihi + teslim günü" in d["basis"]["kural"]["termin"]
    assert d["basis"]["kural"]["termin"].endswith("4 / 4 kalemde hesaplanabildi.")
    d2 = _d(ac, 2)
    assert d2["termin_var"] is False
    assert all(c["termine_uyan"] is None for c in d2["sutunlar"])
    assert d2["basis"]["kural"]["termin"].endswith("0 / 1 kalemde hesaplanabildi.")


def test_excel_termine_uyan_ekranla_ayni(ac):
    r = ac.get("/api/export/teklif-karsilastirma/1.xlsx")
    assert r.status_code == 200, r.text
    wb = openpyxl.load_workbook(io.BytesIO(r.content), read_only=True, data_only=True)
    rows = [list(x) for ws in wb.worksheets for x in ws.iter_rows(values_only=True)]
    bi = next(i for i, x in enumerate(rows) if "Termine uyan" in x)
    j, t = rows[bi].index("Termine uyan"), rows[bi].index("Tedarikçi")
    deger = {x[t]: x[j] for x in rows[bi + 1:] if x and x[t] and str(x[t]).startswith("Uyd Ted")}
    assert deger["Uyd Ted A"] == "3 / 3" and deger["Uyd Ted B"] == "2 / 3" and deger["Uyd Ted C"] == "0 / 1"
    assert deger["Uyd Ted D"] in (None, "", "veri yok")
