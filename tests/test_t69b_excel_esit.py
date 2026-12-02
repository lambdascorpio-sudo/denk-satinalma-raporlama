"""Tur 69-B: hızlı Excel yazımı (export.HizliKitap / _HizliSayfa) eski openpyxl write_only yazımıyla AYNI içeriği üretir.

Karşılaştırma openpyxl ile okunan içerik üzerinden: sayfa adları ve sırası, her dolu/biçimli hücrenin değeri, türü,
sayı biçimi, kalın/punto, yorumu (metin + yazar), sütun genişlikleri, donmuş bölme. Eski yol = `HizliKitap` yerine
düz `Workbook(write_only=True)` (davranış Tur 69-B öncesi). Dışa aktarma zamanı damgası iki koşu arasında saniye
atlayabildiğinden zaman değerleri "<zaman>"a indirgenir (yalnız değer; tür ve biçim yine karşılaştırılır).
Kasten kırmızı: tek hücre değeri / sayı biçimi / yorum bozulunca karşılaştırma eşitsiz der.
"""
import io
import math
import re
from datetime import date, datetime, timedelta

import openpyxl
import pytest
from openpyxl import Workbook
from openpyxl.utils.exceptions import IllegalCharacterError

from app.routers import export as EX
from tests.test_hazir_raporlar import veri  # noqa: F401  (fixture)

_ZAMAN_RE = re.compile(r"\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}")


def _norm(v):
    if isinstance(v, datetime) and abs(v - datetime.now()) < timedelta(days=1):
        return "<zaman>"
    if isinstance(v, str):
        return _ZAMAN_RE.sub("<zaman>", v)
    if isinstance(v, float) and math.isnan(v):
        return "nan"
    return v


def icerik(b: bytes) -> list:
    wb = openpyxl.load_workbook(io.BytesIO(b))
    out = []
    for ws in wb.worksheets:
        hucre = []
        for row in ws.iter_rows():
            for c in row:
                if c.value is None and c.comment is None and not c.has_style:
                    continue
                hucre.append((c.coordinate, _norm(c.value), type(c.value).__name__, c.data_type, c.number_format,
                              bool(c.font.b), c.font.sz, c.comment.text if c.comment else None,
                              c.comment.author if c.comment else None))
        out.append({"ad": ws.title, "donmus": ws.freeze_panes, "hucre": hucre,
                    "genislik": sorted((k, d.width) for k, d in ws.column_dimensions.items() if d.customWidth)})
    return out


def _eski(monkeypatch):
    monkeypatch.setattr(EX, "HizliKitap", lambda: Workbook(write_only=True))


_COLS = [("Metin", "text", 20), ("Tarih", "date", 12), ("Tutar", "money", 14), ("Adet", "int", 8), ("Oran", "pct", 8),
         ("Sayı", "num", 10), ("Tam", "tam", 10), ("Serbest", "auto", 12)]
_SATIRLAR = [
    ["düz metin", "2026-03-01", 1234.5, 3, 12.345, 0.1, 7.6, 42],
    ["=1+1 kalkan", date(2025, 1, 2), "12,5", "7", None, -0.0, 1e20, "metin & <etiket> \"tırnak\""],
    ["  baş/son boşluk  ", "2026-03-01; 2026-04-01", None, None, "abc", 2 ** 60, -3, True],
    ["", datetime(2026, 5, 6, 7, 8, 9), float("nan"), 0, 0.0, float("inf"), None, 0],
    ["satır\nsonu\ttab", "tarih değil", 1e-7, -12, 100, 123456789.123456789, 0.5, 3.25],
    [EX.Notlu(5.5, "neden notu"), EX.Notlu(None, "değer yok"), EX.Notlu(10, None), 1, 2, 3, 4, "@komut"],
    ["x" * 40000, None, None, None, None, None, None, None],
    ["ğüşıöç İĞÜŞÖÇ", "2024-02-29T10:00:00", 99.99, 1, 1, 1, 1, "=SUM(A1:A2)"],
    ["#N/A", None, None, None, None, None, None, None],
]


def _build_bytes():
    ac = EX.aciklamalar_sayfasi([{"kisa": "Tutar", "ad": "Tutar (KDV Hariç)", "aciklama": "TL & <kur>"},
                                 {"kisa": "Adet", "ad": "Kalem Sayısı", "aciklama": None}])
    return EX._build("Deneme", "Veri", _COLS, iter(_SATIRLAR), {"yıl": 2026, "arama": "=tehlike", "bos": ""},
                     notes=["not 1"], extra_sheets=[("Ek", [("A", "text", 10), ("B", "money", 10)], [["a", 1.5]]), ac],
                     ust_satirlar=["Üst bilgi satırı"])


def test_build_eski_yeni_ayni_icerik(monkeypatch):
    yeni = _build_bytes()
    with monkeypatch.context() as m:
        _eski(m)
        eski = _build_bytes()
    assert icerik(yeni) == icerik(eski)
    adlar = [s["ad"] for s in icerik(yeni)]
    assert adlar == ["Veri", "Ek", "Dayanak", "Açıklamalar"]


def test_hizli_yol_gercekten_kullanildi_ve_dusus_satirlari(monkeypatch):
    hizli, dusus = [], []
    asil = EX._HizliSayfa._hizli_satir

    def say(self, row, row_idx, harf):
        x = asil(self, row, row_idx, harf)
        (dusus if x is None else hizli).append((self.title, row_idx))
        return x
    monkeypatch.setattr(EX._HizliSayfa, "_hizli_satir", say)
    _build_bytes()
    veri_hizli = [r for t, r in hizli if t == "Veri"]
    veri_dusus = sorted(r for t, r in dusus if t == "Veri")
    # 1 üst satır + başlık + 9 veri: nan/inf (6), yorum (8), 32.767'den uzun metin (9), hata kodu (11) eski yoldan
    assert veri_dusus == [6, 8, 9, 11]
    assert sorted(veri_hizli) == [1, 2, 3, 4, 5, 7, 10]


def test_gecersiz_karakter_eski_gibi_hata(monkeypatch):
    satir = [["bozuk\x01karakter"] + [None] * 7]
    with pytest.raises(IllegalCharacterError):
        EX._build("D", "Veri", _COLS, satir, {})
    _eski(monkeypatch)
    with pytest.raises(IllegalCharacterError):
        EX._build("D", "Veri", _COLS, satir, {})


@pytest.mark.parametrize("url", ["/api/export/orders.xlsx", "/api/export/order-items.xlsx", "/api/export/ozet.xlsx",
                                 "/api/raporlar/hazir/tedarikci-harcama.xlsx", "/api/raporlar/hazir/en-cok-urun.xlsx"])
def test_uclar_eski_yeni_ayni_icerik(veri, monkeypatch, url):  # noqa: F811
    yeni = veri.get(url, params={"year": 2025})
    assert yeni.status_code == 200, yeni.text
    with monkeypatch.context() as m:
        _eski(m)
        eski = veri.get(url, params={"year": 2025})
    assert eski.status_code == 200
    a, b = icerik(yeni.content), icerik(eski.content)
    assert a == b
    assert sum(len(s["hucre"]) for s in a) > 10


def _ham_kitap(kitap):
    from decimal import Decimal

    from openpyxl.cell import WriteOnlyCell
    from openpyxl.comments import Comment
    from openpyxl.styles import Font
    wb = kitap()
    ws = wb.create_sheet("Ham")
    ws.freeze_panes = "B2"
    ws.column_dimensions["A"].width = 22
    ws.row_dimensions[4].height = 30
    kalin = WriteOnlyCell(ws, value="Başlık")
    kalin.font = Font(bold=True, size=13)
    f = WriteOnlyCell(ws, value="=SUM(B2:B3)")
    f.number_format = "#,##0.00"
    bos = WriteOnlyCell(ws, value=None)
    bos.font = Font(bold=True)
    notlu = WriteOnlyCell(ws, value=7)
    notlu.comment = Comment("not", "Denk Dashboard")
    ws.append([kalin, "a", 1])
    ws.append(["düz", 1.25, 3])
    ws.append(("demet", 2, -1.5))
    ws.append(["boylu satır", 5])
    ws.append([True, False, "=A1&B1", "#DIV/0!", date(2026, 1, 2), datetime(2026, 1, 2, 3, 4, 5), Decimal("1.10")])
    ws.append([f, bos, notlu, "", " ", "x"])
    ws.append(x for x in ["üreteç", 9, None, "son"])
    ws.append([])
    ws.append([None, None, "boşluklu"])
    wb.create_sheet("Boş")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_ham_satirlar_eski_yeni_ayni_icerik():
    yeni, eski = icerik(_ham_kitap(EX.HizliKitap)), icerik(_ham_kitap(lambda: Workbook(write_only=True)))
    assert yeni == eski
    assert [s["ad"] for s in yeni] == ["Ham", "Boş"]


def _boz(b: bytes, fn) -> bytes:
    wb = openpyxl.load_workbook(io.BytesIO(b))
    fn(wb)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_kasten_kirmizi_karsilastirma_bozulmayi_yakalar():
    b = _build_bytes()
    temel = icerik(_boz(b, lambda wb: None))       # kaydet-yeniden-oku tek başına eşitliği bozmaz
    assert temel == icerik(b)

    def deger(wb):
        wb["Veri"]["C3"].value = 1234.51

    def bicim(wb):
        wb["Veri"]["C3"].number_format = "0.00"

    def yorum(wb):
        wb["Veri"]["A8"].comment.text = "başka not"

    def aciklama(wb):
        wb["Açıklamalar"]["C2"].value = "TL & <kur> değişti"
    for fn in (deger, bicim, yorum, aciklama):
        assert icerik(_boz(b, fn)) != temel, fn.__name__
