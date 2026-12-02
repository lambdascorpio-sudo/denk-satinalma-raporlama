"""Tur 65-B (3) — Denk'in kendi dışa aktardığı Excel geri yüklenince EŞLENMEMİŞ sütunun serbest alan adı kısa başlıktan
değil TAM ADDAN kurulur (kaynak: dosyanın "Açıklamalar" sayfası, Tur 63-K öneri yoluyla aynı). Gidiş-dönüş: ilk yükleme
tam adlı başlıkla serbest alan açar; aynı veri kısa başlık + Açıklamalar ile geri gelince AYNI serbest alana düşer (yeni
alan açılmaz). Kapsam dar: eşleme sonucu, tanınan alan ve sözlükte olmayan başlık değişmez; Açıklamalar yoksa eski
davranış birebir. Veriler UYDURMA."""
import io
import json
import sqlite3

import openpyxl

from app.routers.export import ACIKLAMALAR
from app.routers.import_ import _ACIKLAMALAR_BASLIGI

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
VERI = "Siparişler"
TAM = ["Sipariş No", "Firma Kodu", "Tedarikçi Adı", "Malzeme Adı", "Onay Tarihi", "Tutar", "Proje Kodu Uydurma",
       "Renk Notu"]
# dışa aktarımın kısa başlıkları: eşlenen bir sütun (Tedarikçi Adı) ve serbest alan (Proje Kodu Uydurma) kısaltılmış
KISA = ["Sipariş No", "Firma Kodu", "Ted. adı", "Malzeme Adı", "Onay Tarihi", "Tutar", "Proje kd.", "Renk Notu"]
MAP = {"order_no": 0, "company_code": 1, "supplier_name": 2, "product_name": 3, "approval_date": 4,
       "amount_excl_tax": 5}
SATIRLAR = [["S65-1", "01", "Uydurma Ted A", "Uydurma Kalem 1", "05.01.2026", 100, "PRJ-65", "@mavi"],
            ["S65-2", "01", "Uydurma Ted B", "Uydurma Kalem 2", "06.01.2026", 40, "PRJ-66", None]]


def _xlsx(basliklar, aciklamalar=True) -> bytes:
    wb = openpyxl.Workbook()
    wb.active.title = "Dayanak"
    wb.active.append(["Uydurma dayanak"])
    ws = wb.create_sheet(VERI)
    ws.append(basliklar)
    for r in SATIRLAR:
        ws.append(r)
    if aciklamalar:
        a = wb.create_sheet(ACIKLAMALAR)
        a.append(_ACIKLAMALAR_BASLIGI + ["Açıklama"])
        a.append(["Ted. adı", "Tedarikçi Adı", ""])
        a.append(["Proje kd.", "Proje Kodu Uydurma", "uydurma açıklama"])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def _uygula(c, icerik, sheet=VERI):
    data = {"data_type": "orders", "mapping_json": json.dumps(MAP), "mode": "merge", "replace_onay": "false",
            "match_key": "order_no", "dry_run": "false", "sheet": sheet, "header_row": "0"}
    r = c.post("/api/import/apply", files={"file": ("geri.xlsx", icerik, XLSX)}, data=data)
    assert r.status_code == 200, r.text
    return r.json()


def _q(db_path, sql):
    c = sqlite3.connect(db_path)
    try:
        return c.execute(sql).fetchall()
    finally:
        c.close()


def _alanlar(res):
    return {f["key"]: f["label"] for f in res["free_fields"]}


def test_geri_yuklenen_excel_serbest_alan_tam_adla_ayni_alana_duser(admin_client, db_path):
    ilk = _uygula(admin_client, _xlsx(TAM, aciklamalar=False))
    assert _alanlar(ilk) == {"proje_kodu_uydurma": "Proje Kodu Uydurma", "renk_notu": "Renk Notu"}
    tedarikci_ilk = _q(db_path, "SELECT name FROM suppliers ORDER BY name")
    geri = _uygula(admin_client, _xlsx(KISA))
    # serbest alan adı tam ad: aynı anahtar, yeni alan açılmadı; sözlükte olmayan başlık aynen
    assert _alanlar(geri) == {"proje_kodu_uydurma": "Proje Kodu Uydurma", "renk_notu": "Renk Notu"}
    anahtarlar = {r[0] for r in _q(db_path, "SELECT key FROM field_registry")}
    assert "proje_kd" not in anahtarlar and not any(k.startswith("proje_kd") for k in anahtarlar)
    extra = [json.loads(r[0] or "{}") for r in _q(db_path, "SELECT extra FROM order_items ORDER BY id")]
    assert [e.get("proje_kodu_uydurma") for e in extra] == ["PRJ-65", "PRJ-66"]
    # eşleme değişmedi: kısa başlıklı eşlenen sütun (Ted. adı) yine tedarikçi; serbest alana düşmedi
    assert _q(db_path, "SELECT name FROM suppliers ORDER BY name") == tedarikci_ilk
    assert "tedarikci_adi" not in anahtarlar and "ted_adi" not in anahtarlar
    assert geri["inserted"] + geri["updated"] + geri["skipped"] >= 2 and not geri["errors"]


def test_aciklamalar_yoksa_eski_davranis_kisa_baslik_aynen(admin_client, db_path):
    res = _uygula(admin_client, _xlsx(KISA, aciklamalar=False))
    assert _alanlar(res) == {"proje_kd": "Proje kd.", "renk_notu": "Renk Notu"}


def test_bicimi_farkli_aciklamalar_sayfasi_cevirmez(admin_client, db_path):
    wb = openpyxl.load_workbook(io.BytesIO(_xlsx(KISA)))
    wb[ACIKLAMALAR]["A1"] = "Başka başlık"                # Denk'in biçimi değil → sözlük kurulmaz
    b = io.BytesIO()
    wb.save(b)
    res = _uygula(admin_client, b.getvalue())
    assert _alanlar(res) == {"proje_kd": "Proje kd.", "renk_notu": "Renk Notu"}


def test_harfsiz_tam_ad_basliksiz_koruma_asilmaz(admin_client, db_path):
    # denetim 65-B: Açıklamalar'da harf/rakamsız tam ad ("###") kısa başlığın yerine geçip sutun_<n> alanı açmamalı
    wb = openpyxl.load_workbook(io.BytesIO(_xlsx(KISA)))
    a = wb[ACIKLAMALAR]
    a.append(["Renk Notu", "###", ""])
    b = io.BytesIO()
    wb.save(b)
    res = _uygula(admin_client, b.getvalue())
    alanlar = _alanlar(res)
    assert alanlar.get("renk_notu") == "Renk Notu" and not any(k.startswith("sutun_") for k in alanlar)
