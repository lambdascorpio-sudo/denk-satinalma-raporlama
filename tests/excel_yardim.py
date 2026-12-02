"""Tur 78-X Excel düzeninin testlerde tek okuyucusu.

Düzen: ilk sayfa veri, başlık 1. satır (rapordan satır çıkarıldıysa üstte tek bilgi satırı; dondurma başlığın altından
geçer), veri bir sonraki satırdan; veriden bir boş satırla ayrı `Toplam`; ara toplamlar "Ara toplamlar" sayfasında;
Dayanak · Filtre · Açıklamalar veri sayfalarından sonra. Sayı/tarih sütununda değeri olmayan hücre BOŞ, sayısı Dayanak'ta.

`Toplam` hücresi `=SUBTOTAL(109,...)` formülüdür; DEĞERİ için dosya `kitap(icerik, degerli=True)` ile açılır.
"""
import io

import openpyxl

META_SAYFALAR = frozenset({"Dayanak", "Filtre", "Açıklamalar", "Ara toplamlar", "Kur yok", "Veri yok", "Kısa adlar"})
BOS_HUCRE = "Boş hücre · "


def kitap(icerik, degerli: bool = False):
    """`degerli=True`: formül metni yerine dosyadaki hesaplanmış değer (`data_only`)."""
    return openpyxl.load_workbook(io.BytesIO(icerik), data_only=degerli)


def veri_sayfasi(wb, ad=None):
    """Açılış veri sayfası (ya da adı verilen veri sayfası)."""
    if ad is not None:
        return wb[ad]
    ws = wb.worksheets[0]
    assert ws.title not in META_SAYFALAR, f"açılış sayfası veri değil: {wb.sheetnames}"
    return ws


def veri_sayfa_adlari(wb):
    """Veri sayfaları, dosya sırasıyla (Dayanak/Filtre/Açıklamalar ve ara toplam hariç)."""
    return [a for a in wb.sheetnames if a not in META_SAYFALAR]


def baslik_satiri(ws) -> int:
    """Başlık satırının numarası: dondurma başlığın hemen altından geçer (bilgi satırı varsa 2, yoksa 1)."""
    dondurma = ws.freeze_panes
    if not dondurma:
        return 1
    return int("".join(k for k in str(dondurma) if k.isdigit())) - 1


def basliklar(ws):
    b = baslik_satiri(ws)
    return [c for c in next(ws.iter_rows(min_row=b, max_row=b, values_only=True))]


def _satirlar(ws):
    yield from ws.iter_rows(min_row=baslik_satiri(ws) + 1, values_only=True)


def veri_satirlari(ws):
    """Başlıktan sonra, ilk tamamen boş satıra (Toplam ayracı) kadarki satırlar. Toplam bu listeye girmez."""
    out = []
    for r in _satirlar(ws):
        if not any(v not in (None, "") for v in r):
            break
        out.append(r)
    return out


def toplam_satiri(ws):
    """Veri bloğundan sonraki `Toplam` satırı; yoksa None. Veriye yapışık Toplam (ayraçsız) burada bulunmaz."""
    ayrac = False
    for r in _satirlar(ws):
        if not any(v not in (None, "") for v in r):
            ayrac = True
        elif ayrac:
            return r
    return None


def toplam_satir_no(ws):
    """`Toplam` satırının numarası (hücre erişimi için); yoksa None."""
    ayrac = False
    for i, r in enumerate(_satirlar(ws), start=baslik_satiri(ws) + 1):
        if not any(v not in (None, "") for v in r):
            ayrac = True
        elif ayrac:
            return i
    return None


def dayanak(wb):
    """Dayanak sayfası anahtar → değer (yinelenen anahtarda son değer; tüm notlar için `notlar`)."""
    return {r[0]: r[1] for r in wb["Dayanak"].iter_rows(values_only=True) if r and r[0] is not None}


def notlar(wb):
    return [r[1] for r in wb["Dayanak"].iter_rows(values_only=True) if r[0] == "Not"]


def dayanak_metni(wb) -> str:
    """Dayanak sayfasındaki bütün metin, tek dize."""
    return "\n".join(str(v) for r in wb["Dayanak"].iter_rows(values_only=True) for v in r if v is not None)


def bos_hucre_nedenleri(wb, sayfa, sutun) -> dict:
    """Dayanak'ın `sayfa · sutun` için yazdığı boş hücreler: neden ("veri yok", "kur yok", "—"…) → adet."""
    anahtar, out = f"{BOS_HUCRE}{sayfa} · {sutun}", {}
    for r in wb["Dayanak"].iter_rows(values_only=True):
        if r[0] == anahtar:
            adet, _, neden = str(r[1]).partition(" hücre: ")
            neden = neden.split(" (0 yazılmadı", 1)[0]
            out[neden] = out.get(neden, 0) + int(adet)
    return out


def bos_hucre_sayisi(wb, sayfa, sutun) -> int:
    """Dayanak'ın `sayfa · sutun` için yazdığı toplam boş hücre sayısı; satır yoksa 0."""
    return sum(bos_hucre_nedenleri(wb, sayfa, sutun).values())


def bos_hucre_denetle(wb, ws) -> None:
    """Kırmızı çizgi: veri satırındaki her boş hücre Dayanak'ta sütun sütun sayılıdır, sayılmayan boş hücre yoktur.
    (Eski kural "boş hücre yok, 'veri yok' yazılır"dı; yeni düzende bilgi kaybolmasın diye sayı tutmalı.)"""
    bas, sayim = basliklar(ws), {}
    for r in veri_satirlari(ws):
        for ad, v in zip(bas, r):
            if v is None:
                sayim[ad] = sayim.get(ad, 0) + 1
    onek = f"{BOS_HUCRE}{ws.title} · "
    yazili = {str(r[0])[len(onek):] for r in wb["Dayanak"].iter_rows(values_only=True) if str(r[0]).startswith(onek)}
    dayanakta = {ad: bos_hucre_sayisi(wb, ws.title, ad) for ad in yazili}
    assert sayim == dayanakta, f"{ws.title}: boş hücre {sayim}, Dayanak'ta {dayanakta}"


def alt_satirlar(ws):
    """Veri bloğundan sonraki dolu satırlar: `Toplam`, varsa `Genel toplam`."""
    ayrac, out = False, []
    for r in _satirlar(ws):
        if not any(v not in (None, "") for v in r):
            ayrac = True
        elif ayrac:
            out.append(r)
    return out


def ara_toplamlar(wb):
    """"Ara toplamlar" sayfasının satırları; sayfa yoksa boş liste."""
    return veri_satirlari(wb["Ara toplamlar"]) if "Ara toplamlar" in wb.sheetnames else []
