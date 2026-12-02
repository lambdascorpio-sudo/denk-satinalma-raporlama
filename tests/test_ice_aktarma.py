"""İçe aktarma motoru — veri kalitesi sayacı, kuru çalıştırma, kısmi hata (KADEME: AĞIR)."""
import datetime
import io
import json
import sqlite3

import openpyxl
import pytest


def _xlsx_bytes(headers, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(headers)
    for row in rows:
        ws.append(row)
    bio = io.BytesIO()
    wb.save(bio)
    bio.seek(0)
    return bio.read()


ORDERS_HEADERS = [
    "order_no", "company_code", "supplier_name", "product_name",
    "approval_date", "stock_entry_date", "amount_excl_tax", "quantity",
]
ORDERS_MAPPING = {
    "order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3,
    "approval_date": 4, "stock_entry_date": 5, "amount_excl_tax": 6, "quantity": 7,
}


def _future_ddmmyyyy(days=400):
    d = datetime.date.today() + datetime.timedelta(days=days)
    return d.strftime("%d.%m.%Y")


def _apply(admin_client, content, mapping=ORDERS_MAPPING, mode="merge",
           data_type="orders", match_key="order_no", dry_run=False, filename="veri.xlsx"):
    files = {"file": (filename, content,
                       "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    data = {
        "data_type": data_type,
        "mapping_json": json.dumps(mapping),
        "mode": mode, "replace_onay": str(mode == "replace").lower(),
        "match_key": match_key,
        "dry_run": "true" if dry_run else "false",
    }
    r = admin_client.post("/api/import/apply", files=files, data=data)
    assert r.status_code == 200, r.text
    return r.json()


# ── 1. Veri kalitesi sayaçları ──────────────────────────────────────────────

def test_kalite_sayaclari_birebir(admin_client):
    rows = [
        ["P1", "01", "Tedarikçi A", "Ürün A", "05.01.2026", "10.01.2026", 100, 5],       # temiz satır
        ["P2", "01", "Tedarikçi A", "Ürün A", "05.01.2026", "01.01.1975", 100, 5],        # yer tutucu
        ["P3", "01", "Tedarikçi A", "Ürün A", "05.01.2026", "abc", 100, 5],               # çözülemeyen tarih
        ["P4", "01", "Tedarikçi A", "Ürün A", "05.01.2026", _future_ddmmyyyy(), 100, 5],  # 365+ gün ileri
        ["P5", "01", "Tedarikçi A", "Ürün A", "05.01.2026", "10.01.2026", -50, 5],        # negatif tutar
        ["P6", "01", "Tedarikçi A", "Ürün A", "05.01.2026", "10.01.2026", "abc", 5],      # çözülemeyen sayı
    ]
    content = _xlsx_bytes(ORDERS_HEADERS, rows)
    result = _apply(admin_client, content)

    q = result["quality"]
    assert q["placeholder_date"]["fields"]["stock_entry_date"] == 1
    assert q["placeholder_date"]["examples"][0]["row"] == 3  # header(1) + P2 = satır 3
    assert q["unparsed_date"]["fields"]["stock_entry_date"] == 1
    assert q["future_date"]["fields"]["stock_entry_date"] == 1
    assert q["negative_amount"]["fields"]["amount_excl_tax"] == 1
    assert q["unparsed_number"]["fields"]["amount_excl_tax"] == 1
    assert result["inserted"] == 6  # hepsi kaydedildi (yer tutucu/negatif de dahil, sadece SAYILIYOR)
    assert result["partial"] is False
    assert result["dry_run"] is False


def test_importer_tarih_davranisi_ayni_kaliyor():
    # Mevcut kırmızı çizgi testi bozulmamalı (ayrı dosyada tekrar doğrulanır)
    from app.services.importer import _date
    assert _date(["01.01.1975"], 0) is None
    assert _date(["05.01.2026"], 0) == "2026-01-05"


# ── 2. Kuru çalıştırma (dry_run) ────────────────────────────────────────────

def _counts(db_path):
    c = sqlite3.connect(db_path)
    out = {
        t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
        for t in ("companies", "suppliers", "products", "purchase_orders", "order_items")
    }
    c.close()
    return out


def test_dry_run_iz_birakmaz_replace_dahil(admin_client, db_path):
    baseline_rows = [
        ["P1", "01", "Tedarikçi A", "Ürün A", "05.01.2026", "10.01.2026", 100, 5],
        ["P2", "01", "Tedarikçi B", "Ürün B", "06.01.2026", "11.01.2026", 200, 3],
    ]
    r1 = _apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, baseline_rows), mode="merge")
    assert r1["inserted"] == 2
    assert r1["dry_run"] is False
    baseline = _counts(db_path)
    assert baseline["purchase_orders"] == 2

    dry_rows = [
        ["P10", "01", "Tedarikçi C", "Ürün C", "07.01.2026", "12.01.2026", 300, 1],
        ["P11", "02", "Tedarikçi D", "Ürün D", "08.01.2026", "13.01.2026", 400, 2],
    ]
    r2 = _apply(admin_client, _xlsx_bytes(ORDERS_HEADERS, dry_rows), mode="replace", dry_run=True)
    assert r2["dry_run"] is True
    assert r2["inserted"] == 2  # yanıt sayıları dolu

    after = _counts(db_path)
    assert after == baseline  # replace modunun DELETE'i dahil hiçbir iz kalmadı


# ── 3. Kısmi hata dürüstlüğü ────────────────────────────────────────────────

def test_hatali_satir_partial_true(admin_client):
    headers = ORDERS_HEADERS + ["internal_req_no"]
    mapping = dict(ORDERS_MAPPING, internal_req_no=8)
    rows = [
        # Aynı order_no + company + source, farklı internal_req_no → ikinci satır
        # UNIQUE(order_no, company_id, source) ihlali ile hata verir.
        ["DUP", "01", "Tedarikçi A", "Ürün A", "05.01.2026", "10.01.2026", 100, 5, "R1"],
        ["DUP", "01", "Tedarikçi A", "Ürün A", "05.01.2026", "10.01.2026", 100, 5, "R2"],
    ]
    content = _xlsx_bytes(headers, rows)
    result = _apply(admin_client, content, mapping=mapping, match_key="internal_req_no")

    assert result["partial"] is True
    assert len(result["errors"]) == 1
    assert result["inserted"] == 1
    assert result["stopped_early"] is False


# ── 4. Mevcut çekirdek testler yeşil kalmalı (ayrıca burada da hızlı kontrol) ─

def test_bos_dosya_quality_bos_gelir(admin_client):
    content = _xlsx_bytes(ORDERS_HEADERS, [])
    result = _apply(admin_client, content)
    assert result["total_rows"] == 0
    assert result["quality"]["placeholder_date"]["fields"] == {}
    assert result["partial"] is False


def test_satir_numarasi_atlanan_satirlarla_excel_satirina_uyar(admin_client):
    """skip_rows>0 iken kalite örneği ve hata satırı Excel'deki gerçek satırı göstermeli (taze-göz bulgusu)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(ORDERS_HEADERS)                    # Excel satır 1
    ws.append(["not satırı"])                    # 2 — atlanır
    ws.append(["not satırı 2"])                  # 3 — atlanır
    ws.append(["P1", "01", "Ted A", "Ürün A", "05.01.2026", "01.01.1975", 100, 5])  # 4
    bio = io.BytesIO()
    wb.save(bio)
    files = {"file": ("veri.xlsx", bio.getvalue(),
                      "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")}
    data = {"data_type": "orders", "mapping_json": json.dumps(ORDERS_MAPPING),
            "mode": "merge", "match_key": "order_no", "skip_rows": "2", "dry_run": "true"}
    r = admin_client.post("/api/import/apply", files=files, data=data)
    assert r.status_code == 200, r.text
    assert r.json()["quality"]["placeholder_date"]["examples"][0]["row"] == 4
