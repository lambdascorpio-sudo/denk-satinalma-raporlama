"""
Tur 18E2 — seçim Excel'i (KAPI kararı): seçim SÜZGEÇTEN BAĞIMSIZDIR, firma yetkisi GEVŞEMEZ.
Her varlık için: dosyadaki satır = seçilen (yetkili) kayıt sayısı birebir · süzgeç dışı seçili dahil · yetkisiz firmanın
kaydı düşer ve `X-Secim-Atlanan` başlığı + Dayanak notu sayısını söyler (hangisi olduğu değil).
Veri: tests.test_firma_yetki_detektor tohumu (A/B firmaları, uydurma adlar).
"""
import io
import sqlite3

import openpyxl
import pytest

from tests import excel_yardim as EY
from tests.test_firma_yetki_detektor import (ISARETLER, PO_A1, PO_A2, PO_B, PO_B_ORTAK, SUP_A, SUP_B, SUP_ORTAK,
                                             URUN_A, URUN_B, URUN_ORTAK, YOK, ortam)  # noqa: F401 (fikstür)

BASLIK = "X-Secim-Atlanan"
# Hiçbir tohum kaydına uymayan süzgeç: seçim bunlarla KESİŞSEYDİ dosya boş kalırdı
SUZGEC_DISI = {"year": 2019, "search": "hic-yok-zzz", "company_id": None}


def _wb(resp):
    assert resp.status_code == 200, resp.text
    return openpyxl.load_workbook(io.BytesIO(resp.content))


def _veri(wb):
    return EY.veri_satirlari(EY.veri_sayfasi(wb))


def _dayanak(wb):
    return {r[0]: r[1] for r in wb["Dayanak"].iter_rows(values_only=True)}


def _notlar(wb):
    return [r[1] for r in wb["Dayanak"].iter_rows(values_only=True) if r[0] == "Not"]


def _metin(wb):
    return " ".join(str(v) for ws in wb.worksheets for r in ws.iter_rows(values_only=True) for v in r if v is not None)


def _q(extra):
    return {k: v for k, v in {**SUZGEC_DISI, **extra}.items() if v is not None}


# ── Siparişler (YENİ-1: ?secim= yok sayılıyordu) ─────────────────────────────────────────────────────────────
def test_siparis_secim_excel_yalniz_secim_ve_suzgec_disi_dahil(ortam):
    admin, _ = ortam
    r = admin.get("/api/export/orders.xlsx", params=_q({"secim": f"siparis:{PO_A1}|{PO_B}"}))
    wb = _wb(r)
    satir = _veri(wb)
    assert sorted(x[0] for x in satir) == ["A-SIPARIS-1", "B-SIPARIS-9999"]
    assert _dayanak(wb)["Satır sayısı"] == 2
    assert r.headers[BASLIK] == "0"
    assert any("süzgeçten bağımsız" in n for n in _notlar(wb))


def test_siparis_secim_excel_yetkisiz_firma_duser_sayisi_basliktta(ortam):
    _, izleyici = ortam
    r = izleyici.get("/api/export/orders.xlsx", params={"secim": f"siparis:{PO_A1}|{PO_A2}|{PO_B}|{PO_B_ORTAK}|{YOK}"})
    wb = _wb(r)
    assert sorted(x[0] for x in _veri(wb)) == ["A-SIPARIS-1", "A-SIPARIS-2"]
    assert r.headers[BASLIK] == "3"          # 2 B siparişi + 1 olmayan — hangisi olduğu söylenmez
    assert any("atlanan (yetkisiz ya da bulunmayan): 3" in n for n in _notlar(wb))
    metin = _metin(wb)
    assert not [i for i in ISARETLER if i in metin]


def test_siparis_listesi_secim_ile_daralir(ortam):
    admin, izleyici = ortam
    d = admin.get("/api/orders/", params=_q({"secim": f"siparis:{PO_A1}|{PO_B}"})).json()
    assert d["total"] == 2 and sorted(x["order_no"] for x in d["data"]) == ["A-SIPARIS-1", "B-SIPARIS-9999"]
    d = izleyici.get("/api/orders/", params={"secim": f"siparis:{PO_A1}|{PO_B}"}).json()
    assert d["total"] == 1 and [x["order_no"] for x in d["data"]] == ["A-SIPARIS-1"]
    # seçimsiz liste eskisi gibi süzülür (seçim modu sızmadı)
    assert admin.get("/api/orders/", params={"year": 2019}).json()["total"] == 0


# ── Tedarikçiler (YENİ-1) ────────────────────────────────────────────────────────────────────────────────
def test_tedarikci_secim_excel_yalniz_secim_ve_suzgec_disi_dahil(ortam):
    admin, _ = ortam
    r = admin.get("/api/export/suppliers.xlsx", params=_q({"secim": f"tedarikci:{SUP_A}|{SUP_B}", "sekme": "stratejik"}))
    wb = _wb(r)
    assert sorted(x[0] for x in _veri(wb)) == ["GIZLI-B-TEDARIKCI", "Tedarikci A"]
    assert r.headers[BASLIK] == "0"


def test_tedarikci_secim_excel_yetkisiz_firma_duser(ortam):
    _, izleyici = ortam
    r = izleyici.get("/api/export/suppliers.xlsx", params={"secim": f"tedarikci:{SUP_A}|{SUP_ORTAK}|{SUP_B}"})
    wb = _wb(r)
    assert sorted(x[0] for x in _veri(wb)) == ["Ortak Tedarikci", "Tedarikci A"]
    assert r.headers[BASLIK] == "1"
    metin = _metin(wb)
    assert not [i for i in ISARETLER if i in metin]


def test_tedarikci_listesi_secim_ile_daralir(ortam):
    admin, _ = ortam
    d = admin.get("/api/suppliers/", params=_q({"secim": f"tedarikci:{SUP_A}|{SUP_B}"})).json()
    assert d["total"] == 2
    assert admin.get("/api/suppliers/", params={"search": "hic-yok-zzz"}).json()["total"] == 0


# ── Ürünler / kalem (bugün doğruydu; artık süzgeçten bağımsız) ────────────────────────────────────────────────
def test_urun_secim_excel_suzgec_disi_dahil_yetkisiz_duser(ortam):
    admin, izleyici = ortam
    r = admin.get("/api/export/products.xlsx",
                  params=[("product_ids", URUN_A), ("product_ids", URUN_B), ("year", 2019), ("search", "hic-yok-zzz")])
    wb = _wb(r)
    assert sorted(x[0] for x in _veri(wb)) == ["GIZLI-B-URUNKODU", "UA-1"]
    assert r.headers[BASLIK] == "0"
    r = izleyici.get("/api/export/products.xlsx",
                     params=[("product_ids", URUN_A), ("product_ids", URUN_ORTAK), ("product_ids", URUN_B)])
    wb = _wb(r)
    assert sorted(x[0] for x in _veri(wb)) == ["OU-1", "UA-1"]
    assert r.headers[BASLIK] == "1"
    assert not [i for i in ISARETLER if i in _metin(wb)]


def test_kalem_secim_excel_suzgec_disi_dahil_yetkisiz_duser(ortam, db_path):
    admin, izleyici = ortam
    c = sqlite3.connect(db_path)
    ids = [r[0] for r in c.execute("SELECT id FROM order_items ORDER BY id")]
    c.close()
    assert len(ids) == 4
    r = admin.get("/api/export/order-items.xlsx",
                  params=[("item_ids", i) for i in ids] + [("year", 2019), ("search", "hic-yok-zzz"), ("min_sapma", 50)])
    wb = _wb(r)
    assert len(_veri(wb)) == 4 and r.headers[BASLIK] == "0"
    r = izleyici.get("/api/export/order-items.xlsx", params=[("item_ids", i) for i in ids + [YOK]])
    wb = _wb(r)
    assert sorted(x[0] for x in _veri(wb)) == ["A-SIPARIS-1", "A-SIPARIS-2"]
    assert r.headers[BASLIK] == "3"
    assert not [i for i in ISARETLER if i in _metin(wb)]


# ── Teklifler: seçili grup Excel'i (yeni) ────────────────────────────────────────────────────────────────────
def _grup_anahtarlari(admin):
    d = admin.get("/api/quotes/comparisons", params={"page_size": 100}).json()
    return {g["company_code"]: g["key"] for g in d["data"]}


def test_teklif_secim_excel_suzgec_disi_dahil_yetkisiz_duser(ortam):
    admin, izleyici = ortam
    k = _grup_anahtarlari(admin)
    assert set(k) == {"A01", "B02"}
    r = admin.get("/api/export/quotes.xlsx",
                  params=[("keys", k["A01"]), ("keys", k["B02"]), ("year", 2019), ("status", "rekabet_yok")])
    wb = _wb(r)
    assert sorted(x[0] for x in _veri(wb)) == ["A01", "B02"]
    assert r.headers[BASLIK] == "0"
    r = izleyici.get("/api/export/quotes.xlsx", params=[("keys", k["A01"]), ("keys", k["B02"])])
    wb = _wb(r)
    assert [x[0] for x in _veri(wb)] == ["A01"]
    assert r.headers[BASLIK] == "1"
    assert not [i for i in ISARETLER if i in _metin(wb)]


def test_teklif_secim_gecersiz_anahtar_400_ve_sinir(ortam):
    admin, _ = ortam
    assert admin.get("/api/export/quotes.xlsx", params={"keys": "bozuk"}).status_code == 400
    assert admin.get("/api/export/quotes.xlsx", params=[("keys", "1|x|1")] * 1001).status_code in (400, 414)


# ── Tasarruf sekmesi Excel'i (yeni) ──────────────────────────────────────────────────────────────────────────
def test_tasarruf_excel_listeyle_ayni(ortam):
    admin, izleyici = ortam
    for cl in (admin, izleyici):
        d = cl.get("/api/quotes/savings", params={"limit": 500}).json()
        r = cl.get("/api/export/savings.xlsx")
        wb = _wb(r)
        satir = _veri(wb)
        assert len(satir) == (d["total"] or 0)
        assert [(x[0], x[2]) for x in satir] == [(s["product_code"], s["currency"]) for s in d["data"]]
        assert BASLIK not in r.headers
    assert not [i for i in ISARETLER if i in _metin(_wb(izleyici.get("/api/export/savings.xlsx")))]


def test_secimsiz_excel_suzgeci_uygular(ortam):
    """Seçim yokken eski kural: ekrandaki süzgeç (başlık yok)."""
    admin, _ = ortam
    r = admin.get("/api/export/orders.xlsx", params={"year": 2019})
    assert _veri(_wb(r)) == [] and BASLIK not in r.headers
