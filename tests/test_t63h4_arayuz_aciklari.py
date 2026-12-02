"""Tur 63-H EK-H4 — arka ucun yeni alanlarının arayüz açıkları (sunucu tarafı):

  S  hazır rapor kopyasının eksik sütun notu TEK KAYNAKTAN: hazır tablo sütunları − motor çıktı sütunları (elle yazılmış
     rapor listesi değil). tedarikci-harcama da (Pay %, Segment) diğer iki rapor gibi not taşır; yeni motorlu raporda
     kendiliğinden çalışır (uydurma rapor ile).
  B  Bulgular Excel'i (/api/bulgular/excel) ekranın `basis.kalici_kural` notunu taşır; kural yoksa not yok.
  L  Motorun 5000 satır sınırı (SATIR_EN_COK) kopyayı KESMEZ: kopya tanımında `limit` yok → tüm satırlar, kesilen 0,
     toplam tümünden; sayfa sayfa son satıra erişilir. (Kesilseydi yanıtta `dayanak.kesilen_satir` söylerdi.)
Veriler uydurma."""
import io
import json
import sqlite3
from types import SimpleNamespace

import openpyxl
import pytest

from app.services import hazir_raporlar as H
from app.services import rapor_motoru as RM
from tests.test_t63f4_tutarlilik import _pahali_tohum
from tests.test_t63f3_denetim import _kural
from tests.test_t63f_haric_tutma import EPAL, _calis, _govde, kur  # noqa: F401  (kur = fikstür)


# ── S. Kopya eksik sütun notu ─────────────────────────────────────────────────────────────────────────────────────

def test_kopya_eksik_sutunlar_motor_farkindan():
    assert H.kopya_eksik_sutunlar(H.RAPOR["tedarikci-harcama"]) == ["Pay %", "Segment"]
    assert H.kopya_eksik_sutunlar(H.RAPOR["en-cok-urun"]) == ["Kategori", "Pay %", "ABC"]
    assert H.kopya_eksik_sutunlar(H.RAPOR["urun-aralik"]) == ["Son fiyat", "PB"]
    assert H.kopya_notu(H.RAPOR["tedarikci-harcama"]) == "Pay % ve Segment sütunları kopyada yok (motorda karşılığı yok)"
    # firma tabanlı motor: satır çıkarılmaz → kopya yok → not yok
    assert H.kopya_notu(H.RAPOR["aylik-harcama"]) is None
    # MOTOR_EKSIK artık türetilmiş: her girdi = kopya_notu
    assert H.MOTOR_EKSIK == {r.id: H.kopya_notu(r) for r in H.RAPORLAR if H.kopya_notu(r)}


def test_kopya_notu_yeni_raporda_kendiliginden():
    """Uydurma yeni motorlu rapor: motor ölçüsü olan sütun eksik sayılmaz, olmayan sayılır (liste elle güncellenmez)."""
    S = H.Sutun
    r = SimpleNamespace(motor={"taban": "tedarikci", "olculer": ["harcama", "kalem_sayisi"]},
                        tablo=SimpleNamespace(sutunlar=[S("tedarikci", "Tedarikçi", "text", H.Y("name")),
                                                        S("kalem", "Kalem", "int", H.Y("k")),
                                                        S("harcama", "Harcama (TL)", "money", H.Y("h")),
                                                        S("yeni_olcu", "Yeni ölçü", "num", H.Y("y"))]))
    assert H.kopya_eksik_sutunlar(r) == ["Yeni ölçü"]
    r.motor["olculer"].append("yeni_olcu")
    assert H.kopya_eksik_sutunlar(r) == [] and H.kopya_notu(r) is None


def test_tedarikci_harcama_kopya_notu_api(kur):
    b = kur["admin"].get("/api/raporlar/hazir/tedarikci-harcama", params={"year": 2025}).json()
    y = b["haric_yetki"]
    assert y["cikarabilir"] is True and y["duzey"] == "tedarikci"
    assert y["kopya_notu"] == "Pay % ve Segment sütunları kopyada yok (motorda karşılığı yok)"


# ── B. Bulgular Excel'i kural notu ────────────────────────────────────────────────────────────────────────────────

def _excel_metni(c) -> str:
    r = c.get("/api/bulgular/excel")
    assert r.status_code == 200, r.text
    wb = openpyxl.load_workbook(io.BytesIO(r.content))
    return "\n".join(str(v) for ws in wb.worksheets for row in ws.iter_rows(values_only=True) for v in row if v is not None)


def test_bulgular_exceli_kural_notunu_tasir(kur):
    a = kur["admin"]
    _pahali_tohum(kur["db"])
    assert "Kalıcı kural:" not in _excel_metni(a)                    # kural yok: not yok (birebir eski)
    kid = _kural(a, duzey="urun", hedefler=[EPAL])
    ekran = a.get("/api/bulgular/").json()["basis"]["kalici_kural"]
    m = _excel_metni(a)
    assert f"Kalıcı kural: {ekran['metin']}" in m                    # ekranla aynı cümle
    assert "1 bulgu kural gereği gösterilmiyor" in m
    assert "4 kalem hesaba girmedi" in m                              # kural başına hesaba girmeyen kalem
    assert a.post(f"/api/ayarlar/haric-tutma/{kid}/geri-al").status_code == 200
    assert "Kalıcı kural:" not in _excel_metni(a)


# ── L. 5000 satır sınırı kopyayı kesmez ───────────────────────────────────────────────────────────────────────────

N_EK = RM.SATIR_EN_COK + 7          # 5007 ek ürün → sınırın üstü


def _cok_urun(db):
    c = sqlite3.connect(db)
    try:
        c.execute("INSERT INTO purchase_orders(id, order_no, company_id, supplier_id, approval_date, currency, "
                  "exchange_rate, order_type) VALUES (900, 'SP-900', 1, 1, '2025-06-01', 'TRY', 1.0, 'PO001')")
        c.executemany("INSERT INTO products(id, code, name, unit) VALUES (?,?,?,'AD')",
                      [(1000 + i, f"C{i}", f"Cok urun {i}") for i in range(N_EK)])
        c.executemany("INSERT INTO order_items(order_id, product_id, quantity, unit, unit_price, amount_excl_tax, "
                      "delivery_status) VALUES (900, ?, 1, 'AD', ?, ?, 'OK')",
                      [(1000 + i, 1 + i % 3, 1 + i % 3) for i in range(N_EK)])
        c.commit()
    finally:
        c.close()


def test_kopya_5000_satir_sinirinda_kesilmez_toplam_tumunden(kur):
    a = kur["admin"]
    _cok_urun(kur["db"])
    tum = a.get("/api/raporlar/calistir", params={"tanim": json.dumps({"taban": "urun", "olculer": ["harcama"]})}).json()
    n_tum = tum["dayanak"]["satir"]
    assert n_tum > RM.SATIR_EN_COK
    r = a.post("/api/raporlar/hazir/en-cok-urun/haric",
               json=_govde("urun", [EPAL], rapor_adi="cok urun kopyasi"))
    assert r.status_code == 200, r.text
    rid = r.json()["rapor_id"]
    b = _calis(a, rid)
    d = b["dayanak"]
    assert d["limit"] is None and d["kesilen_satir"] == 0                    # kopya sınırsız: kesilmez
    assert d["satir"] == d["gosterilen_satir"] == n_tum - 1                  # yalnız çıkarılan ürün düştü
    assert len([s for s in b["satirlar"] if s.get("tur") == "satir"]) == n_tum - 1
    toplam = sum(s["degerler"]["harcama"] or 0 for s in b["satirlar"] if s.get("tur") == "satir")
    assert b["toplam"]["degerler"]["harcama"] == pytest.approx(toplam)      # toplam = TÜM satırların toplamı
    son = _calis(a, rid, offset=n_tum - 2, limit=50)                          # sayfa sayfa son satıra erişilir
    assert len([s for s in son["satirlar"] if s.get("tur") == "satir"]) == 1
    assert son["toplam"]["degerler"]["harcama"] == pytest.approx(toplam)    # sayfa toplamı değiştirmez
