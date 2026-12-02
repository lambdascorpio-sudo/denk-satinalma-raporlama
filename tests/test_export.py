"""
Excel dışa aktarma — dosya openpyxl ile GERİ OKUNUR: satır sayısı, hücre tipleri, filtre ekrandaki
listeyle aynı mı, formül enjeksiyonu kalkanı, Dayanak sayfası, oturum kapısı.
"""
import io
import sqlite3
from datetime import datetime

import openpyxl
import pytest

from tests.test_teklif import _seed as _seed_quotes

EVIL = ["=HYPERLINK(\"http://x\",\"tikla\")", "+cmd|' /C calc'!A0", "-2+3", "@SUM(A1:A2)"]


def _seed(db_path):
    _seed_quotes(db_path)  # firmalar, 5 tedarikçi, 6 sipariş (2025)
    c = sqlite3.connect(db_path)
    for i, name in enumerate(EVIL, start=10):
        c.execute("INSERT INTO suppliers(id, name, vkn) VALUES(?,?,?)", (i, name, f"00{i}"))
    # 2026 siparişleri — enjeksiyon adlı tedarikçilerden; biri tutarsız (NULL) kalem
    for oid, sup in zip(range(100, 104), range(10, 14)):
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, "
                  "internal_req_no) VALUES(?,?,?,?,?,?,?)", (oid, f"0000{oid}", 2, sup, "2026-02-0" + str(oid - 99),
                                                             "TL", None))
        c.execute("INSERT INTO order_items(order_id, amount_excl_tax, amount_incl_tax) VALUES(?,?,?)",
                  (oid, None if oid == 103 else 1234.5, None if oid == 103 else 1481.4))
    c.commit()
    c.close()


@pytest.fixture
def ec(admin_client, db_path):
    _seed(db_path)
    return admin_client


def _book(resp):
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    return openpyxl.load_workbook(io.BytesIO(resp.content))


def _rows(ws):
    return list(ws.iter_rows(values_only=True))


def _dayanak(wb):
    return {r[0]: r[1] for r in wb["Dayanak"].iter_rows(values_only=True)}


def _tam(wb, header):
    """Tur 63-K B3: seçimsiz liste Excel'i de KISA başlık yazar; tam başlık "Açıklamalar" sayfasında (kısa → tam ad)."""
    ac = {r[0]: r[1] for r in wb["Açıklamalar"].iter_rows(min_row=2, values_only=True)}         if "Açıklamalar" in wb.sheetnames else {}
    return [ac.get(h, h) for h in header]


def test_siparis_satir_sayisi_filtre_ve_sira_listeyle_ayni(ec):
    for params in ({}, {"year": 2026}, {"year": 2025, "company_id": 1},
                   {"search": "S1"}, {"sort_by": "order_no", "sort_dir": "asc"}):
        lst = ec.get("/api/orders/", params={**params, "page_size": 1000}).json()
        wb = _book(ec.get("/api/export/orders.xlsx", params=params))
        assert wb.sheetnames == ["Siparişler", "Dayanak", "Açıklamalar"]      # 63-K B3: kısa başlığın tam adı
        rows = _rows(wb["Siparişler"])
        assert len(rows) - 1 == lst["total"]
        assert [r[0] for r in rows[1:]] == [d["order_no"] for d in lst["data"]]
        assert _dayanak(wb)["Satır sayısı"] == lst["total"]


def test_siparis_hucre_tipleri_ve_bicim(ec):
    wb = _book(ec.get("/api/export/orders.xlsx", params={"year": 2026, "sort_by": "order_no", "sort_dir": "asc"}))
    ws = wb["Siparişler"]
    assert ws.freeze_panes == "A2"
    assert all(c.font.b for c in ws[1])
    header = _tam(wb, [c.value for c in ws[1]])
    i_amt, i_date, i_cnt = header.index("Tutar (KDV Hariç)"), header.index("Onay Tarihi"), header.index("Kalem Sayısı")
    row = ws[2]
    assert row[0].value == "0000100" and row[0].data_type == "s"  # baştaki sıfırlar korunur
    assert isinstance(row[i_amt].value, float) and row[i_amt].value == 1234.5
    assert row[i_amt].number_format == "#,##0.00"
    assert isinstance(row[i_date].value, datetime) and row[i_date].value.date().isoformat() == "2026-02-01"
    assert isinstance(row[i_cnt].value, int)
    assert ws[5][i_amt].value is None  # veri yok → boş, 0 değil
    assert ws.column_dimensions["D"].width >= 20       # Tedarikçi (T16B: "Kaynak" SA/SD sütunu kalktı)
    assert "Kaynak" not in header


def test_formul_enjeksiyonu_kalkani(ec):
    ws = _book(ec.get("/api/export/orders.xlsx", params={"year": 2026, "sort_by": "order_no",
                                                         "sort_dir": "asc"}))["Siparişler"]
    i_ted = [c.value for c in ws[1]].index("Tedarikçi")
    names = [r[i_ted] for r in _rows(ws)[1:]]
    assert names == ["'" + e for e in EVIL]
    for r in ws.iter_rows(min_row=2):
        assert r[i_ted].data_type == "s"  # formül değil, metin
    sup = _book(ec.get("/api/export/suppliers.xlsx", params={"search": "SUM"}))
    assert [r[0] for r in _rows(sup["Tedarikçiler"])[1:]] == ["'@SUM(A1:A2)"]
    # Kullanıcı arama metni Dayanak'a da kalkanlı yazılır
    wb = _book(ec.get("/api/export/orders.xlsx", params={"search": "=1+1"}))
    assert _dayanak(wb)["Filtre: arama"] == "'=1+1"


def test_tedarikci_filtre_listeyle_ayni(ec):
    for params in ({}, {"search": "Tedarikci"}, {"sort_by": "name", "sort_dir": "asc"}):
        lst = ec.get("/api/suppliers/", params={**params, "page_size": 1000}).json()
        wb = _book(ec.get("/api/export/suppliers.xlsx", params=params))
        assert wb.sheetnames == ["Tedarikçiler", "Dayanak", "Açıklamalar"]    # 63-K B3
        rows = _rows(wb["Tedarikçiler"])
        assert len(rows) - 1 == lst["total"]
        assert [r[0] for r in rows[1:]] == [safe for safe in (
            ("'" + d["name"]) if d["name"][0] in "=+-@" else d["name"] for d in lst["data"])]


def test_teklif_karsilastirma_aktarimi(ec):
    lst = ec.get("/api/quotes/comparisons", params={"page_size": 500}).json()
    wb = _book(ec.get("/api/export/quotes.xlsx"))
    ws = wb["Teklifler"]
    rows = _rows(ws)
    header = _tam(wb, rows[0])
    assert len(rows) - 1 == lst["total"] == 7
    assert [r[1] for r in rows[1:]] == [g["internal_req_no"] for g in lst["data"]]
    by_req = {(r[0], r[1]): dict(zip(header, r)) for r in rows[1:]}
    t1 = by_req[("01", "T1")]
    assert t1["Fazla Ödenen"] == 100.0 and t1["Fark %"] == 50.0 and t1["Tedarikçi Sayısı"] == 3
    t3 = by_req[("01", "T3")]
    assert t3["Rekabet"] == "Yok" and t3["Fark %"] is None and t3["Fazla Ödenen"] is None
    assert by_req[("01", "T2")]["Karışık Para Birimi"] == "Evet"
    d = _dayanak(wb)
    assert d["Satır sayısı"] == 7
    filtered = _book(ec.get("/api/export/quotes.xlsx", params={"year": 2026}))
    assert len(_rows(filtered["Teklifler"])) - 1 == 1


def test_dayanak_sayfasi(ec):
    wb = _book(ec.get("/api/export/orders.xlsx", params={"year": 2026, "company_id": 2}))
    d = _dayanak(wb)
    assert d["Rapor"] == "Siparişler"
    assert isinstance(d["Dışa aktarma zamanı"], datetime)
    assert d["Filtre: yıl"] == 2026 and d["Filtre: firma_id"] == 2
    assert d["Satır sayısı"] == 4


def test_oturumsuz_401(client, db_path):
    for name in ("orders", "suppliers", "quotes"):
        assert client.get(f"/api/export/{name}.xlsx").status_code == 401


def test_t29b_donem_ve_siparis_tarihi_sutunu_yil_dokumunde_bos_kalmaz(ec, db_path):
    """Tur 29-B (DENETIM-27 D2): onay tarihi yer tutucu (1975) ya da boş, sipariş tarihi 2026 olan siparişler yıl=2026
    listesinde görünür; Excel aynı kümeyi verir ve her satırda Dönem Tarihi dolu, Sipariş Tarihi kaynaktaki değer."""
    c = sqlite3.connect(db_path)
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_date, currency) "
              "VALUES(200, 'D-200', 2, 10, '1975-01-01', '2026-05-06', 'TL')")
    c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, order_date, currency) "
              "VALUES(201, 'D-201', 2, 11, NULL, '2026-07-08', 'TL')")
    c.execute("INSERT INTO order_items(order_id, amount_excl_tax) VALUES(200, 10), (201, 20)")
    c.commit()
    c.close()
    lst = ec.get("/api/orders/", params={"year": 2026, "page_size": 1000}).json()
    rows = _rows(_book(ec.get("/api/export/orders.xlsx", params={"year": 2026}))["Siparişler"])
    h = list(rows[0])
    i_no, i_donem, i_sip, i_onay = (h.index(x) for x in ("Sipariş No", "Dönem Tarihi", "Sipariş Tarihi", "Onay Tarihi"))
    assert sorted(r[i_no] for r in rows[1:]) == sorted(d["order_no"] for d in lst["data"])   # liste ↔ Excel aynı küme
    assert {"D-200", "D-201"} <= {r[i_no] for r in rows[1:]}
    assert all(r[i_donem] is not None and r[i_donem].year == 2026 for r in rows[1:])          # tarihsiz satır yok
    satir = {r[i_no]: r for r in rows[1:]}
    assert satir["D-200"][i_sip] == datetime(2026, 5, 6) and satir["D-200"][i_donem] == datetime(2026, 5, 6)
    assert satir["D-201"][i_onay] is None and satir["D-201"][i_donem] == datetime(2026, 7, 8)
    assert satir["0000100"][i_sip] is None and satir["0000100"][i_donem] == datetime(2026, 2, 1)  # onaydan
