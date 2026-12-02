"""T12A — teklif birleştirme (merge) yüklemesinde sessiz veri kaybı (yüzey: içe aktarma motoru). Tüm veri UYDURMA.

Hata: aynı dahili sipariş no + firma + tedarikçi + ürün (rfq_no yok) taşıyan birden çok teklif satırı (farklı fiyat)
birleştirme modunda fiyatsız anahtarla `fetchone()` bulunup güncelleniyordu → grup tek satıra iniyor, yalnız sonuncusu
kalıyordu.
Kural (`importer.TeklifYenileme`, KalemYenileme kalıbı): dosyada geçen her teklif GRUBU için DB'deki satırlar dosyadaki
satırlarla değiştirilir; dosyada geçmeyen gruba dokunulmaz; tümünü yaz (replace) değişmez. Özet yanıtta.
"""
import io
import json
import sqlite3

import openpyxl

TH = ["Talep No", "Firma", "Tedarikci", "Malzeme", "Fiyat", "Para", "Not"]
TM = {"internal_req_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "price": 4, "currency": 5,
      "notes": 6}
# G1: aynı anahtarlı üç teklif (Ted A) · G2: aynı talep/ürün, başka tedarikçi · G3: başka talep
G1 = [["UQ-1", "Z01", "Uydurma Ted A", "Uydurma Vida", 10.0, "USD", "a1"],
      ["UQ-1", "Z01", "Uydurma Ted A", "Uydurma Vida", 12.0, "USD", "a2"],
      ["UQ-1", "Z01", "Uydurma Ted A", "Uydurma Vida", 15.5, "USD", "a3"]]
G2 = [["UQ-1", "Z01", "Uydurma Ted B", "Uydurma Vida", 11.0, "USD", "b1"]]
G3 = [["UQ-2", "Z01", "Uydurma Ted A", "Uydurma Pul", 3.0, "USD", "c1"]]
OZET = ("quote_groups_replaced", "quotes_deleted", "quotes_inserted")


def _xlsx(headers, rows) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _yukle(c, rows, *, mode="merge", data_type="quotes", headers=TH, mapping=TM, dry_run=False):
    r = c.post("/api/import/apply", files={"file": ("uyd.xlsx", _xlsx(headers, rows), "application/octet-stream")},
               data={"mapping_json": json.dumps(mapping), "data_type": data_type, "mode": mode, "replace_onay": str(mode == "replace").lower(),
                     "dry_run": str(dry_run).lower()})
    assert r.status_code == 200, r.text[:500]
    j = r.json()
    assert j["errors"] == [], j["errors"]
    return j


def _teklifler(db_path):
    c = sqlite3.connect(db_path)
    try:
        return sorted(c.execute(
            "SELECT q.internal_req_no, s.name, p.name, q.price, q.currency, q.notes FROM quotes q "
            "LEFT JOIN suppliers s ON s.id = q.supplier_id LEFT JOIN products p ON p.id = q.product_id").fetchall())
    finally:
        c.close()


def _fiyat(db_path, ted="Uydurma Ted A", talep="UQ-1"):
    return sorted(p for t, s, _u, p, _c, _n in _teklifler(db_path) if s == ted and t == talep)


def _ozet(j):
    return {k: j.get(k) for k in OZET}


def test_ayni_anahtarli_uc_teklif_birlestirmede_uc_kalir(admin_client, db_path):
    j = _yukle(admin_client, G1)
    assert _fiyat(db_path) == [10.0, 12.0, 15.5]                       # eski kod: [15.5]
    assert _ozet(j) == {"quote_groups_replaced": 0, "quotes_deleted": 0, "quotes_inserted": 3}
    assert (j["inserted"], j["updated"], j["skipped"]) == (3, 0, 0)


def test_ayni_dosya_ikinci_kez_birlestirme_ikilenmez(admin_client, db_path):
    _yukle(admin_client, G1 + G2 + G3)
    once = _teklifler(db_path)
    j = _yukle(admin_client, G1 + G2 + G3)
    assert _teklifler(db_path) == once and len(once) == 5
    assert _ozet(j) == {"quote_groups_replaced": 3, "quotes_deleted": 5, "quotes_inserted": 5}
    assert (j["inserted"], j["updated"], j["skipped"]) == (0, 0, 5)    # aynı fiyatlı satırın yerine geçen = atlandı


def test_grup_dosyada_ikiye_inerse_db_de_iki_digerleri_korunur(admin_client, db_path):
    _yukle(admin_client, G1 + G2 + G3)
    yeni = [G1[0], ["UQ-1", "Z01", "Uydurma Ted A", "Uydurma Vida", 13.0, "USD", "a4"]]
    j = _yukle(admin_client, yeni)
    assert _fiyat(db_path) == [10.0, 13.0]
    assert _fiyat(db_path, "Uydurma Ted B") == [11.0]                 # dosyada olmayan grup (aynı talep) korunur
    assert _fiyat(db_path, talep="UQ-2") == [3.0]                     # dosyada olmayan grup (başka talep) korunur
    assert _ozet(j) == {"quote_groups_replaced": 1, "quotes_deleted": 3, "quotes_inserted": 2}
    assert (j["inserted"], j["updated"], j["skipped"]) == (0, 1, 1)


def test_tam_ayni_satir_iki_kez_gelirse_iki_satir_kalir(admin_client, db_path):
    j = _yukle(admin_client, [G1[0], G1[0]])
    assert _fiyat(db_path) == [10.0, 10.0]
    assert j["quotes_inserted"] == 2
    _yukle(admin_client, [G1[0], G1[0]])
    assert _fiyat(db_path) == [10.0, 10.0]


def test_rfq_no_grup_anahtarina_girer(admin_client, db_path):
    h = TH + ["RFQ"]
    m = dict(TM, rfq_no=7)
    _yukle(admin_client, [G1[0] + ["R-1"], G1[1] + ["R-2"]], headers=h, mapping=m)
    _yukle(admin_client, [G1[2] + ["R-1"]], headers=h, mapping=m)      # yalnız R-1 grubu değişir
    assert _fiyat(db_path) == [12.0, 15.5]


def test_serbest_alan_ayni_fiyatli_satira_tasinir(admin_client, db_path):
    h = TH + ["Kampanya"]
    _yukle(admin_client, [G1[0] + ["KMP-1"], G1[1] + ["KMP-2"]], headers=h)
    _yukle(admin_client, G1[:2])                                      # kampanya sütunu yok: değer korunur
    c = sqlite3.connect(db_path)
    ex = sorted((p, json.loads(e)) for p, e in c.execute("SELECT price, extra FROM quotes"))
    c.close()
    assert ex == [(10.0, {"kampanya": "KMP-1"}), (12.0, {"kampanya": "KMP-2"})]


def test_tumunu_yaz_davranisi_degismez(admin_client, db_path):
    _yukle(admin_client, G1 + G2 + G3)
    j = _yukle(admin_client, G1[:1] + G1[:1] + G2, mode="replace")
    # replace: talep (UQ-1, firma) tümüyle silinir, tam kopya satır tek yazılır; UQ-2 korunur
    assert _fiyat(db_path) == [10.0] and _fiyat(db_path, "Uydurma Ted B") == [11.0]
    assert _fiyat(db_path, talep="UQ-2") == [3.0]
    assert _ozet(j) == dict.fromkeys(OZET)
    assert (j["inserted"], j["updated"], j["skipped"]) == (2, 0, 1)


def test_kuru_calistirma_ozet_doner_yazmaz(admin_client, db_path):
    _yukle(admin_client, G1)
    once = _teklifler(db_path)
    j = _yukle(admin_client, G1[:1], dry_run=True)
    assert _ozet(j) == {"quote_groups_replaced": 1, "quotes_deleted": 3, "quotes_inserted": 1}
    assert _teklifler(db_path) == once


def test_siparis_turunde_teklif_ozeti_yok(admin_client, db_path):
    h = ["Siparis No", "Firma Kodu", "Tedarikci", "Malzeme", "Miktar", "Tutar"]
    m = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "quantity": 4, "amount_excl_tax": 5}
    j = _yukle(admin_client, [["P-1", "Z01", "A", "Vida", 1, 10.0]], data_type="orders", headers=h, mapping=m)
    assert _ozet(j) == dict.fromkeys(OZET)


def _siparis(c):
    h = ["Siparis No", "Firma Kodu", "Tedarikci", "Malzeme", "Miktar", "Birim Fiyat", "Tutar", "Para", "Kur",
         "Dahili Sipariş No", "Onay Tarihi"]
    m = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "quantity": 4, "unit_price": 5,
         "amount_excl_tax": 6, "currency": 7, "exchange_rate": 8, "internal_req_no": 9, "approval_date": 10}
    _yukle(c, [["P-9", "Z01", "Uydurma Ted B", "Uydurma Vida", 4, 11.0, 44.0, "USD", 30.0, "UQ-1", "05.01.2026"]],
           data_type="orders", headers=h, mapping=m)


def test_teklif_karsilastirma_ve_tasarruf_dogru(admin_client, db_path):
    _siparis(admin_client)
    _yukle(admin_client, G1 + G2)
    _yukle(admin_client, G1 + G2)                                     # ikinci birleştirme sayıları değiştirmez
    grp = [g for g in admin_client.get("/api/quotes/comparisons").json()["data"] if g["internal_req_no"] == "UQ-1"]
    assert len(grp) == 1
    g = grp[0]
    # eski kod: Ted A tek satıra (15,5) iniyordu → quote_count 2, min 11,0, fazla ödenen 0
    assert (g["quote_count"], g["supplier_count"], g["min_price"], g["max_price"]) == (4, 2, 10.0, 11.0)
    assert g["overpaid_status"] == "computed" and g["overpaid"] == 4.0          # (11 − 10) × 4
    s = admin_client.get("/api/quotes/summary").json()
    assert s["overpaid_by_currency"] == {"USD": 4.0}


# ─── yeniden eşleme (T11D/E) T12A birleştirmesiyle uyumlu ────────────────────────────────────────────────────

def _esle(c, run_id, mapping, dry_run=False):
    r = c.post(f"/api/import/runs/{run_id}/yeniden-esle", json={"mapping": mapping, "dry_run": dry_run})
    assert r.status_code == 200, r.text[:500]
    return r.json()


def _not_fiyat(db_path):
    return sorted((p, n) for _t, _s, _u, p, _c, n in _teklifler(db_path))


def test_birlestirme_yuklemesi_yeniden_eslenir_uc_satir_korunur(admin_client, db_path):
    h = TH + ["Ek"]
    rows = [r + [f"e{i}"] for i, r in enumerate(G1)]
    rid = _yukle(admin_client, rows, headers=h)["import_run_id"]
    y = _esle(admin_client, rid, dict(TM, notes=7))
    assert y["yeniden_esleme"]["uyusmayan_grup"] == 0 and y["yeniden_esleme"]["dokunulmayan_grup"] == 0
    assert _not_fiyat(db_path) == [(10.0, "e0"), (12.0, "e1"), (15.5, "e2")]


def test_birlestirme_tam_kopya_iki_satir_yeniden_eslemede_iki_kalir(admin_client, db_path):
    h = TH + ["Ek"]
    rid = _yukle(admin_client, [G1[0] + ["x"], G1[0] + ["x"]], headers=h)["import_run_id"]
    assert _fiyat(db_path) == [10.0, 10.0]
    y = _esle(admin_client, rid, dict(TM, notes=7))
    assert y["yeniden_esleme"]["uyusmayan_grup"] == 0
    assert _not_fiyat(db_path) == [(10.0, "x"), (10.0, "x")]


def test_tumunu_yaz_tam_kopya_tek_satir_yeniden_eslemede_tek_kalir(admin_client, db_path):
    h = TH + ["Ek"]
    rid = _yukle(admin_client, [G1[0] + ["x"], G1[0] + ["x"]], headers=h, mode="replace")["import_run_id"]
    assert _fiyat(db_path) == [10.0]
    y = _esle(admin_client, rid, dict(TM, notes=7))
    assert y["yeniden_esleme"]["uyusmayan_grup"] == 0
    assert _not_fiyat(db_path) == [(10.0, "x")]
