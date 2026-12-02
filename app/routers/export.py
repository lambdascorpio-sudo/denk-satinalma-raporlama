"""
Excel'e aktarma — ekrandaki listelerle AYNI filtre/sıralama mantığı (orders/suppliers/quotes
modüllerindeki sorgu yardımcıları paylaşılır, kopyalanmaz).

Biçim (Tur 78-X, `_Sheet` tek yazıcı): ilk sayfa veri, tablo 1. satırdan başlar (yalnız rapordan satır çıkarıldıysa üstte
tek bilgi satırı); başlık kalın + dolgulu + dondurulmuş, otomatik filtre, baskı A4 yatay + sayfaya sığdır. "Dayanak" (filtre,
zaman, satır sayısı, notlar, boş hücre sayıları) veri sayfalarından sonra. Sayı hücreleri sayı, tarih hücreleri tarih, kod metin;
para `#,##0.00`; sayı/tarih sütununda değer yoksa hücre BOŞ (0 değil, "veri yok" metni de değil), sayısı Dayanak'ta. Genişlik içeriğe
göre, en çok 45. Toplam satırı veriden bir boş satırla ayrı, filtre aralığının dışında.
Bellek: openpyxl write_only — satırlar imleçten akar; yalnız genişlik için ilk `ORNEK_SATIR` satır tamponlanır.
Güvenlik: `= + - @` (ve TAB/CR) ile başlayan METİN hücresinin başına `'` eklenir (formül enjeksiyonu); `- +` ile başlayıp formül
işareti taşımayan metin (`-5; 20`) `'` yazılmadan quotePrefix'li metin hücresidir (`_Sheet._metin`).
"""
import io
import json
import re
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from xml.etree.ElementTree import _escape_cdata as _xml_metin

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ERROR_CODES, ILLEGAL_CHARACTERS_RE, Cell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.utils.datetime import to_excel
from openpyxl.worksheet._write_only import WriteOnlyWorksheet
from openpyxl.worksheet.properties import PageSetupProperties
from openpyxl.xml.functions import Element

from app.auth import get_current_user, disa_aktarma_denetimi, kapsam_disi, kapsam_disi_durumu, yonetici_mi
from app.database import aktif_sutun, get_db
from app.surum import URUN_ADI
from app.services.arama import AZAMI_UZUNLUK as ARAMA_AZAMI
from app.filters import (STANDART_ALANLAR, aktif_alanlar, aktif_secim, alan_suzgec_ozeti, alanlari_ayarla, kalem_suzgec_sql, kod_adi,
                         secimde_suzgecsiz)
from app.routers.orders import ORDERS_FROM, orders_order_by, orders_query, orders_where, ozel_suzgecler
from app.routers.quotes import KALEM_KURALI_SINIRI as QUOTE_KALEM_KURALI_SINIRI
from app.routers.quotes import (OVERPAID_REASONS, compute_comparisons, filter_groups, make_key, parse_key,
                                sort_groups)
from app.routers.quotes import kural_isaretle as quotes_kural_isaretle
from app.routers.quotes import tasarruf_aramasi
from app.routers.suppliers import (SUZGEC_KURALI, sekme_kimlikleri, siparis_suzgeci, suppliers_query,
                                   suppliers_where, tedarikci_secimi)
from app.services.analytics import metrikler as M
from app.services import tablo_filtre as TF
from app.services import tesis as tesis_svc
from app.services.kisaltmalar import KATALOG_KISA, KISA_EN_COK, katalog_kisa
from app.services.analytics.metrikler import KUR_KURALI

router = APIRouter()

XLSX_MEDIA = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MONEY_FMT = "#,##0.00"
INT_FMT = "#,##0"
NUM_FMT = "#,##0.00##"
# Tur 90-C (KAPI): birim fiyat — hücre değeri ham; biçim 2–6 ondalık (0,000321 "0,00" görünmez). Ekran eşi
# web/src/ui/format.ts fmtAnlamli (Excel anlamlı basamak bilmez: en çok 6 ondalık, sondaki sıfırsız)
FIYAT_FMT = "#,##0.00####"
DATE_FMT = "DD.MM.YYYY"
_INJECTION_PREFIXES = ("=", "+", "-", "@", "\t", "\r")

# Tur 78-X ortak biçim: genişlik tavanı, genişlik için bakılan satır, başlık dolgusu, sayı/tarih türleri
GENISLIK_EN_COK = 45
ORNEK_SATIR = 5000
BASLIK_DOLGU = PatternFill("solid", fgColor="E8ECF1")
_SAYI_TURLERI = frozenset({"int", "num", "money", "pct", "tam", "fiyat"})
_DEGERSIZ_TURLER = _SAYI_TURLERI | {"date"}     # değer yoksa hücre boş kalır, sayısı Dayanak'a yazılır
_DEGERSIZ_METINLER = frozenset({"veri yok", "kur yok", "tutar yok", "—"})
_EXCEL_ALT_TOPLAM = "SUBTOTAL"     # Excel formül işlevi (SQL değil): toplam_formulu
# Sütun türüne göre en az genişlik: örnek dışındaki satırda ###### çıkmasın
_EN_AZ_GENISLIK = {"money": 16, "num": 12, "fiyat": 12, "pct": 11, "int": 11, "tam": 11, "date": 12}

# Sütun: (başlık, tür, genişlik) — tür: text | int | num | money | pct | date | datetime. Genişlik yalnız eski imza için durur:
# `_Sheet` içerikten ölçer (Tur 78-X).
Column = Tuple[str, str, int]


_ISARETLI_ZARARSIZ = re.compile(r"[-+][^=+*/^&|!(\"$<>@\t\r\n]*")


def safe_text(v):
    """Formül enjeksiyonu kalkanı: tehlikeli ilk karakterli metne `'` ön eki. Excel tablosunda `- +` ile başlayan zararsız metin
    için `_Sheet._metin` (quotePrefix); CSV'de bu kalkan olduğu gibi kalır."""
    if v is None:
        return None
    s = str(v)
    return "'" + s if s.startswith(_INJECTION_PREFIXES) else s


def _to_date(v):
    if v in (None, ""):
        return None
    if isinstance(v, (date, datetime)):
        return v
    s = str(v)
    if len(s) > 10 and s[10] not in " T":   # "2026-03-01; 2026-04-01" (birleşik kalem değerleri): ilk tarih seçilmez
        return safe_text(v)
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return safe_text(v)  # tarih değilse metin olarak (kalkanlı) yaz — uydurma tarih yok


def _to_num(v):
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return v
    try:
        return float(v)
    except (TypeError, ValueError):
        return safe_text(v)


@dataclass(frozen=True)
class Notlu:
    """Tur 63-E: hücre değeri + Excel NOTU (yorum). Neden metni ayrı sütuna değil hücrenin notuna yazılır (kullanıcı
    2026-10-18: "hücre açıklamaları kısa, gelince infoda geniş açıklama"). Değer None ise metin sütununda "veri yok", sayı/tarih sütununda boş
    hücre (neden notta)."""
    deger: Any
    not_: Optional[str] = None


NOT_YAZARI = URUN_ADI            # Tur 94-A: Excel notunun yazarı = ürün adı (app/surum.py)


ACIKLAMALAR = "Açıklamalar"


def aciklamalar_sayfasi(basliklar: Iterable[dict]) -> Tuple[str, List[Column], List[list]]:
    """Tur 63-E: "Açıklamalar" ek sayfası — kısa başlık → tam ad → açıklama (ekranda başlığın ipucu). Kısa ile adı aynı
    ve açıklaması olmayan sütun yazılmaz (söyleyecek bir şeyi yok). Aynı kısa iki kez yazılmaz."""
    rows, gor = [], set()
    for x in basliklar:
        kisa, ad, ac = x.get("kisa"), x.get("ad"), x.get("aciklama")
        if not kisa or kisa in gor or (kisa == ad and not ac):
            continue
        gor.add(kisa)
        rows.append([kisa, ad or kisa, ac])
    return (ACIKLAMALAR, [("Kısa başlık", "text", 18), ("Tam ad", "text", 36), ("Açıklama", "text", 90)], rows)


# Tur 63-K B3: seçimsiz liste Excel'lerinin (export *_COLUMNS, Risk) eşiği aşan STANDART başlıkları — katalog sözlüğünde
# (KATALOG_KISA, büyük/küçük harf duyarsız) karşılığı olmayan, otomatik kısası çakışan ya da anlamsız kalanlar. Otomatik kesme
# (katalog_kisa) yalnız buradan da geçmeyen dinamik başlığa (Keşfet ölçüsü). Detektör: tests/test_t63k_excel_gidis_donus.py.
LISTE_KISA = {
    "Ödeme Koşulu Adı": "Ödeme koş. adı",
    "Önceki Alım Değeri": "Önceki değer",
    "Önceki Alım Döviz": "Önceki döviz",
    "Önceki Alım Günü": "Önceki gün",
    "Önceki Alım Sipariş": "Önceki sip.",
    "Fatura tutarı (br × gelen)": "Fatura br×gelen",
    "Fatura tutarı para birimi": "Fatura PB",
    "Fazla Ödenen Durumu": "Fazla öd. durum",
    "TL’ye Çevrilemeyen Kalem": "Kursuz kalem",
    # Tur 91-E: otomatik kısa "Kuru" / yarım kalan kısa anlamsızdı ("Kursuz kalem" emsali); tam ad Açıklamalar sayfasında
    "Kuru Bulunamayan Teklif": "Kursuz teklif",
    "TL Karşılığıyla Kıyaslanan Teklif": "Çevrili teklif",
    "Söz Verilen Teslim Tarihi": "Termin",
    "Olası Fiyat Birimi Farkı": "Birim farkı",
    "Sipariş Birim Fiyatı": "Sip. fiyatı",
    "Kazanan Teklif Fiyatı": "Kazanan fiyat",
    "Kazanan Tedarikçi": "Kazanan ted.",
    "Bakiyesi Boş Cari Satırı": "Bakiyesiz satır",
    "Ortalamadaki Kalem": "Ort. kalem",
    "Son Alım Okunuşu": "Son alım okunuş",
    "Hariç Tutulan Teklif": "Hariç teklif",
    "Ürün Ortalama Fiyat": "Ürün ort. fiyat",
    "En Düşük Teklif Fiyatı": "En düşük teklif",
    "Sipariş Bağlantısı": "Sip. bağlantısı",
    "Firma · kategori": "Firma·kategori",
    # Tur 65-A: Harcama › Kraljic evet/hayır sütunu — otomatik kısası ("Tek kaynak") ABC sayfasındaki SAYI sütununun tam
    # başlığıyla çakışırdı (Açıklamalar dosya genelinde tek eşlemedir)
    "Tek kaynak (Risk tanımı)": "Tek kaynak mı",
}
_KATALOG_KISA_CI = {k.casefold(): v for k, v in KATALOG_KISA.items()}


def _liste_kisa(t: str) -> str:
    if len(t) <= KISA_EN_COK:
        return t
    return LISTE_KISA.get(t) or _KATALOG_KISA_CI.get(t.casefold()) or katalog_kisa(t) or t


def kisa_basliklar(columns: List[Column]) -> Tuple[List[Column], Tuple[str, List[Column], List[list]]]:
    """Tur 63-K (DOGRULAMA-63-SON B3): sütun seçimsiz liste / ekran Excel'i de seçimli yol gibi KISA başlık yazar
    (kisaltmalar.katalog_kisa) ve "Açıklamalar" sayfasında kısa → TAM BAŞLIK (dosyanın eski başlığı, birebir) verir —
    içe aktarma geri yüklemede bu sayfadan tam ada döner (import_._disa_aktarim_tam_adlari). Kısa, aynı dosyada başka bir
    sütunun kısasıyla ya da tam başlığıyla çakışırsa o sütun tam başlığını korur (aynı başlıklı iki sütun olmaz).
    Dönüş: (sütunlar, Açıklamalar sayfası)."""
    tamlar = [str(t or "") for t, _, _ in columns]
    kisalar = [_liste_kisa(t) for t in tamlar]
    sayi: dict = {}
    for k in kisalar:
        sayi[k.casefold()] = sayi.get(k.casefold(), 0) + 1
    tam_kume = {t.casefold() for t in tamlar}
    out, ac = [], []
    for (t, tur, g), tam, k in zip(columns, tamlar, kisalar):
        if k != tam and (sayi[k.casefold()] > 1 or k.casefold() in tam_kume):
            k = tam
        out.append((k, tur, g) if k != tam else (t, tur, g))
        ac.append({"kisa": k, "ad": tam})
    return out, aciklamalar_sayfasi(ac)


def icerik_genisligi(baslik: str, degerler: Iterable, en_az: int = 8, en_cok: int = 40) -> int:
    """Tur 63-E: Excel sütun genişliği İÇERİK KADAR — başlık ile en uzun değer metninden (karakter), sınırlı."""
    n = len(str(baslik or ""))
    for v in degerler:
        v = v.deger if isinstance(v, Notlu) else v
        if v is None:
            continue
        n = max(n, len(f"{v:,.2f}") if isinstance(v, float) else len(str(v)))
    return max(en_az, min(en_cok, n + 2))


_SONSUZ = (float("inf"), float("-inf"))


def _hizli_metin(ref: str, s_attr: str, v: str) -> str:
    """openpyxl etree_write_cell'in inlineStr çıktısı: boş metin kendiliğinden kapanan <c/>, baş/son boşlukta
    xml:space="preserve" (openpyxl.xml.functions.whitespace), metin ElementTree'nin kaçışıyla (& < >)."""
    if v == "":
        return f'<c r="{ref}"{s_attr} t="inlineStr" />'
    st = v.strip()
    sp = ' xml:space="preserve"' if st and st != v else ""
    return f'<c r="{ref}"{s_attr} t="inlineStr"><is><t{sp}>{_xml_metin(v)}</t></is></c>'


class _Bicimli:
    """Tur 69-B: `_Sheet._cell`in sayı biçimli hücresi (para/oran/tam/tarih) — hızlı sayfada Cell nesnesi yerine
    değer + biçim + hazır stil özniteliği. Stil, aynı (biçim, değer türü) için sayfada ilk kez GERÇEK bir WriteOnlyCell
    kurularak alınır (biçim kayıt sırası eskisiyle aynı); eski yola düşen satırda `hucre()` eskisinin aynısı hücreyi
    kurar."""
    __slots__ = ("deger", "bicim", "s_attr")

    def __init__(self, deger, bicim, s_attr):
        self.deger, self.bicim, self.s_attr = deger, bicim, s_attr

    def hucre(self, ws):
        c = WriteOnlyCell(ws, value=self.deger)
        c.number_format = self.bicim
        return c


class _Formullu:
    """Tur 78-X: formül + sunucuda hesaplanmış değer (`<f>..</f><v>..</v>`). openpyxl formül hücresine değer yazmaz; değersiz
    formül Korumalı Görünüm'de (hesap yapılmaz, internetten inen dosya böyle açılır) boş/0 görünür: kırmızı çizgi 1. Excel
    düzenlemeye açılınca yeniden hesaplar (kitapta `fullCalcOnLoad` açık). Satır hızlı yola sığmazsa (yorum, satır boyutu)
    `hucre()` SABİT sayı yazar: değersiz formül yazılmaz."""
    __slots__ = ("formul", "deger", "bicim", "s_attr")

    def __init__(self, formul, deger, bicim, s_attr):
        self.formul, self.deger, self.bicim, self.s_attr = formul, deger, bicim, s_attr

    def hucre(self, ws):
        c = WriteOnlyCell(ws, value=self.deger)
        c.number_format = self.bicim
        return c


def _hucre_uzunlugu(c) -> int:
    """Hücrenin ekranda kapladığı karakter (biçimiyle): genişlik ölçümü. `_Formullu` hesaplanmış değeriyle ölçülür."""
    bicim = None
    if type(c) is _Bicimli or type(c) is _Formullu:
        c, bicim = c.deger, c.bicim
    elif isinstance(c, Cell):
        c, bicim = c.value, c.number_format
    if c is None:
        return 0
    if isinstance(c, str):
        return 0 if c.startswith("=") else len(c)
    if isinstance(c, (date, datetime)):
        return 10
    if isinstance(c, bool):
        return 5
    if bicim == MONEY_FMT:
        return len(f"{c:,.2f}")
    if bicim == INT_FMT:
        return len(f"{c:,.0f}")
    if bicim == NUM_FMT:
        return len(f"{c:,.4f}")
    return min(len(str(c)), 12)


class _HizliSayfa(WriteOnlyWorksheet):
    """Tur 69-B: write_only sayfanın satır yazımı hızlı yoldan — sık hücre türleri (düz metin, int/float, biçimli
    sayı/tarih hücresi) satır XML'i olarak tek parça yazılır; openpyxl'in hücre başına Cell bağlama + Element kurma +
    et_xmlfile serileştirmesi atlanır (dışa aktarma süresinin çoğu oradaydı, RAPOR-68B §1). Çıktı openpyxl
    etree_write_cell ile aynı XML'dir. Satırda hızlı yolun bilmediği bir şey varsa (yorum, köprü, formül, hata kodu,
    bool, geçersiz karakter, 32.767'den uzun metin, nan/inf, satır boyutu, saat dilimli tarih...) O SATIR openpyxl'in
    kendi yolundan yazılır — davranış birebir eski. Eşitlik: tests/test_t69b_excel_esit.py.
    `yoksay_ref` (Tur 78-X): "metin olarak saklanan sayı" uyarısı kapalı alan — kod sütunlarında (`000000000429`) her hücrede
    yeşil üçgen çıkmasın. openpyxl bu öğeyi bilmez; şemadaki yeri rowBreaks/colBreaks'ten hemen sonra."""
    yoksay_ref: Optional[str] = None

    def _get_writer(self):
        if self._writer is not None:
            return
        super()._get_writer()
        yazici, kirilim = self._writer, self._writer.write_breaks

        def write_breaks():
            kirilim()
            if self.yoksay_ref:
                el = Element("ignoredErrors")
                alt = Element("ignoredError", {"sqref": self.yoksay_ref, "numberStoredAsText": "1"})
                el.append(alt)
                yazici.xf.send(el)
        yazici.write_breaks = write_breaks

    def _write_rows(self):
        try:
            xf = self._writer.xf.send(True)
        except StopIteration:
            self._already_saved()
        yaz, harf = xf._file, []
        with xf.element("sheetData"):
            row_idx = 1
            try:
                while True:
                    row = (yield)
                    if not isinstance(row, (list, tuple)):
                        row = list(row)
                    x = None if row_idx in self.row_dimensions else self._hizli_satir(row, row_idx, harf)
                    if x is None:
                        row = [v.hucre(self) if type(v) is _Bicimli or type(v) is _Formullu else v for v in row]
                        self._writer.write_row(xf, self._values_to_row(row, row_idx), row_idx)
                    else:
                        yaz(x)
                    row_idx += 1
            except GeneratorExit:
                pass
        self._writer.xf.send(None)

    def _hizli_satir(self, row, row_idx: int, harf: list) -> Optional[str]:
        while len(harf) < len(row):
            harf.append(get_column_letter(len(harf) + 1))
        rs = str(row_idx)
        parca = [f'<row r="{rs}">']
        ekle = parca.append
        for i, v in enumerate(row):
            if v is None:
                continue
            t = type(v)
            if t is str:
                if (len(v) > 32767 or (len(v) > 1 and v[0] == "=") or v in ERROR_CODES
                        or ILLEGAL_CHARACTERS_RE.search(v)):
                    return None
                ekle(_hizli_metin(harf[i] + rs, "", v))
                continue
            if t is int or t is float:
                val, s_attr = v, ""
            elif t is _Bicimli:
                val, s_attr = v.deger, v.s_attr
                tv = type(val)
                if tv is date or tv is datetime:
                    if self.parent.iso_dates or (tv is datetime and val.tzinfo is not None):
                        return None
                    val = to_excel(val, self.parent.epoch)
                elif not (tv is int or tv is float):
                    return None
            elif t is _Formullu:
                ekle(f'<c r="{harf[i]}{rs}"{v.s_attr}><f>{_xml_metin(v.formul)}</f><v>{"%.16g" % v.deger}</v></c>')
                continue
            elif isinstance(v, Cell):
                if v._comment is not None or v._hyperlink is not None:
                    return None
                val, dt, tv = v._value, v.data_type, type(v._value)
                s_attr = f' s="{v.style_id}"' if v.has_style else ""
                if dt == "s" and tv is str:
                    ekle(_hizli_metin(harf[i] + rs, s_attr, val))
                    continue
                if dt == "d" and (tv is date or tv is datetime):
                    if self.parent.iso_dates or getattr(val, "tzinfo", None) is not None:
                        return None
                    val = to_excel(val, self.parent.epoch)
                elif dt != "n" or not (tv is int or tv is float):
                    return None
            else:
                return None
            tv = type(val)
            if not (tv is int or tv is float) or (tv is float and (val != val or val in _SONSUZ)):
                return None
            ekle(f'<c r="{harf[i]}{rs}"{s_attr} t="n"><v>{"%.16g" % val}</v></c>')
        ekle("</row>")
        return "".join(parca)


class HizliKitap(Workbook):
    """Tur 69-B: `Workbook(write_only=True)` + sayfalar `_HizliSayfa` (satır yazımı hızlı yol, çıktı aynı)."""

    def __init__(self):
        super().__init__(write_only=True)

    def create_sheet(self, title=None, index=None):
        ws = _HizliSayfa(parent=self, title=title)
        self._add_sheet(sheet=ws, index=index)
        return ws


def baski_ayari(ws, baslik: Optional[str] = None) -> None:
    """A4 yatay, sayfa genişliğine sığdır, altta sayfa no. `sheet_properties` üst bilgide yazılır: ilk satırdan ÖNCE çağrılır."""
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = 9
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    ws.oddFooter.center.text = "&P / &N"
    if baslik:
        ws.oddHeader.left.text = str(baslik)[:80].replace("&", "&&")


class AltSatir(list):
    """Toplam satırı: veriden bir boş satırla ayrı, filtre aralığının dışında (filtre ve pivot onu veri sanmaz)."""


class AraToplam(list):
    """Grup ara toplamı: veri satırı değil; ayrı "Ara toplamlar" sayfasına yazılır (sütun toplamı iki kez saymasın)."""


class _Sheet:
    """Excel'in TEK tablo yazıcısı (Tur 78-X): ilk ORNEK_SATIR satır tamponlanır, genişlik içerikten ölçülür; başlık + veri
    `bitir` ile tamamlanır (filtre, baskı başlığı, kod sütunu uyarısı). `meta`: açıklama sayfası (filtre yok, metin kaydırılır).
    `toplamli`: alta Toplam gelir, sayı sütunu toplamı da sığacak genişlikte. `say_bos=False`: veri olmayan sayfa (ara toplam)."""

    def __init__(self, ws, columns: List[Column], ust: Optional[List[str]] = None, *, baski: Optional[str] = None,
                 meta: bool = False, toplamli: bool = False, say_bos: bool = True):
        self.ws, self.columns, self.count = ws, columns, 0
        ust = [u for u in (ust or []) if u]
        self.ust = " · ".join(ust) if ust else None   # Tur 63-F2 işareti tablonun hemen üstünde, TEK satır
        self.baslik_satiri = 2 if self.ust else 1
        self.baski, self.meta, self.toplamli, self.say_bos = baski, meta, toplamli, say_bos
        self.bos: Dict[Tuple[str, str], int] = {}     # (sütun, neden) → değeri olmayan sayı/tarih hücresi
        self.veri_toplami: Dict[int, Any] = {}        # sayı sütunu → YAZILAN veri hücrelerinin toplamı; sayısı olmayan sütun yok
        self._tampon: Optional[list] = []
        self.ornek = ORNEK_SATIR                      # genişlik için tamponlanan satır (bellekteki tablo tümünü verebilir)
        self._uzun = [len(str(t or "")) + 4 for t, _, _ in columns]    # + filtre oku payı

    def _olc(self, row) -> None:
        for j, c in enumerate(row[:len(self._uzun)]):
            n = _hucre_uzunlugu(c) + 2
            if n > self._uzun[j]:
                self._uzun[j] = n

    def _toplami_olc(self, tampon) -> None:
        for j, (_, kind, _) in enumerate(self.columns):
            if kind in _SAYI_TURLERI:
                t = 0.0
                for row in tampon:
                    c = row[j] if j < len(row) else None
                    c = c.deger if type(c) is _Bicimli else c
                    t += abs(c) if isinstance(c, (int, float)) and not isinstance(c, bool) else 0
                self._uzun[j] = max(self._uzun[j], len(f"{t:,.2f}") + 2)

    def _basla(self) -> None:
        """Üst bilgi (genişlik, dondurma, baskı) ilk satırdan önce yazılır; sonra başlık + tampon."""
        tampon, self._tampon = self._tampon, None
        ws = self.ws
        if self.toplamli:
            self._toplami_olc(tampon)
        for row in tampon:
            self._olc(row)
        for i, ((_, kind, _), n) in enumerate(zip(self.columns, self._uzun), start=1):
            ws.column_dimensions[get_column_letter(i)].width = max(_EN_AZ_GENISLIK.get(kind, 8), min(GENISLIK_EN_COK, n))
        ws.freeze_panes = f"A{self.baslik_satiri + 1}"
        baski_ayari(ws, self.baski)
        if self.ust:
            ws.append([safe_text(self.ust)])
        bold, orta = Font(bold=True), Alignment(vertical="center")
        header = []
        for title, _, _ in self.columns:
            c = WriteOnlyCell(ws, value=safe_text(title))   # başlık da dışarıdan gelebilir (serbest alan)
            c.font, c.fill, c.alignment = bold, BASLIK_DOLGU, orta
            header.append(c)
        ws.append(header)
        for row in tampon:
            ws.append(row)

    def bitir(self, alt: Optional[list] = None) -> None:
        """Tablo bitti: `alt` hazır hücreli Toplam satırları (boş bir satır arayla, filtre dışında)."""
        alt = alt or []
        if self._tampon is not None:
            for row in alt:
                self._olc(row)
            self._basla()
        if alt:
            self.ws.append([])
            for row in alt:
                self.ws.append(row)
        b, son, ws = self.baslik_satiri, self.baslik_satiri + self.count, self.ws
        ws.print_title_rows = f"{b}:{b}"
        if self.meta or not self.columns:
            return
        ws.auto_filter.ref = f"A{b}:{get_column_letter(len(self.columns))}{son}"
        if self.count and isinstance(ws, _HizliSayfa):
            ws.yoksay_ref = " ".join(f"{get_column_letter(i)}{b + 1}:{get_column_letter(i)}{son}"
                                     for i, (_, kind, _) in enumerate(self.columns, start=1)
                                     if kind in ("text", "auto")) or None

    def alt_satir(self, values, veri_toplami: Optional[dict] = None) -> list:
        """Toplam satırının hücreleri (veri değil: boş sayısına girmez). `veri_toplami` (sütun → yazılan veri satırlarının toplamı)
        verilirse değeri bu toplama eşit sütun `SUBTOTAL(109)` olur: dosyada filtre uygulanınca görünen satırları toplar.
        Eşit değilse (ortalama, oran, karışık birim, sınırlı liste) hesaplanan değer sabit kalır: formül başka sayı göstermesin."""
        hucreler = [self._notlu(kind, v) if isinstance(v, Notlu) else self._cell(kind, v)
                    for (_, kind, _), v in zip(self.columns, values)]
        if self.count:
            for j, t in (veri_toplami or {}).items():
                h = hucreler[j] if j < len(hucreler) else None
                if type(h) is _Bicimli and abs(h.deger - t) <= 0.01:
                    hucreler[j] = self.toplam_formulu(j, h.bicim, t)
        return hucreler

    def toplam_formulu(self, j: int, bicim: str, deger=None):
        """`j` sütununun `SUBTOTAL(109)` hücresi, değeri önbellekte (`_Formullu`): tablo yazıldıktan sonra çağrılır. `deger`
        verilmezse yazılan veri hücrelerinin toplamı. Sütunda hiç sayı yoksa boş: "veri yok" 0 diye gösterilmez."""
        t = self.veri_toplami.get(j) if deger is None else deger
        if t is None or t != t or t in _SONSUZ:
            return None
        L, b = get_column_letter(j + 1), self.baslik_satiri
        formul = f"{_EXCEL_ALT_TOPLAM}(109,{L}{b + 1}:{L}{b + self.count})"
        h = self._bicimli(t, bicim)
        if type(h) is not _Bicimli:                   # düz openpyxl sayfası (yalnız t69b eşitlik sınaması; üretim hızlı sayfa)
            h.value = "=" + formul
            return h
        return _Formullu(formul, t, bicim, h.s_attr)

    def _metin(self, v):
        """Metin hücresi. `- +` ile başlayıp formül işareti taşımayan metin (`-5; 20`, `- not`) `'` yazılmadan, quotePrefix'li
        metin hücresi olur: işaret değerin parçası değil, Excel'de düzenlenince de formüle dönmez. Formül görünümlü metin
        (`= @`, `-2+3`, `+cmd|...`) `safe_text` kalkanında kalır: dosya CSV'ye kaydedilince de çalışmaz."""
        if v is not None and _ISARETLI_ZARARSIZ.fullmatch(str(v)):
            c = WriteOnlyCell(self.ws, value=str(v))
            c.quotePrefix = True
            return c
        return safe_text(v)

    def _cell(self, kind, v):
        if kind == "text":
            return self._metin(v)
        if kind == "auto":                     # serbest alan: sayı sayı kalır, metin kalkanlı
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                return v
            return self._metin(v)
        if isinstance(v, str) and v.strip() in _DEGERSIZ_METINLER:   # kırmızı çizgi: 0 yazılmaz, sütun sayı kalır
            return None
        if kind == "date":
            v = _to_date(v)
            if isinstance(v, (date, datetime)):
                return self._bicimli(v, DATE_FMT)
            return v
        ham, v = v, _to_num(v)
        if not isinstance(v, (int, float)):
            return None if v is None else self._metin(ham)
        if kind == "int":
            return self._bicimli(int(v), INT_FMT)
        if kind in ("money", "pct"):
            return self._bicimli(v, MONEY_FMT)
        if kind == "fiyat":
            return self._bicimli(v, FIYAT_FMT)
        if kind == "tam":                     # ekran tam sayı gösterir (fmtInt); hücre değeri ham, görünüm yuvarlak
            return self._bicimli(v, INT_FMT)
        return self._bicimli(v, NUM_FMT)

    def _bicimli(self, v, bicim):
        """Sayı biçimli hücre. Hızlı sayfada `_Bicimli` (stil (biçim, tür) başına bir kez), değilse WriteOnlyCell."""
        if type(self.ws) is not _HizliSayfa:
            c = WriteOnlyCell(self.ws, value=v)
            c.number_format = bicim
            return c
        try:
            stiller = self._stiller
        except AttributeError:               # sayfa başına ilk çağrı: sözlük ilk biçimli hücrede kurulur
            stiller = self._stiller = {}
        k = (bicim, type(v))
        s_attr = stiller.get(k)
        if s_attr is None:
            c = WriteOnlyCell(self.ws, value=v)
            c.number_format = bicim
            s_attr = stiller[k] = f' s="{c.style_id}"' if c.has_style else ""
        return _Bicimli(v, bicim, s_attr)

    def _notlu(self, kind, v):
        """Notlu değer → hücre + yorum. Değeri yoksa metin sütununda "veri yok", sayı/tarih sütununda boş (neden yorumda)."""
        from openpyxl.comments import Comment
        if v.deger is not None:
            ic = self._cell(kind, v.deger)
        else:
            ic = None if kind in _DEGERSIZ_TURLER else "veri yok"
        if type(ic) is _Bicimli:
            ic = ic.hucre(self.ws)
        c = ic if isinstance(ic, Cell) else WriteOnlyCell(self.ws, value=ic)
        if v.not_:
            c.comment = Comment(safe_text(v.not_), NOT_YAZARI)
        return c

    def append(self, values):
        row = []
        toplam = self.veri_toplami
        for j, ((ad, kind, _), v) in enumerate(zip(self.columns, values)):
            c = self._notlu(kind, v) if isinstance(v, Notlu) else self._cell(kind, v)
            if kind in _SAYI_TURLERI:
                s = c.deger if type(c) is _Bicimli else (c.value if isinstance(c, Cell) else None)
                if type(s) is int or type(s) is float:
                    toplam[j] = toplam.get(j, 0) + s
            if self.meta and (isinstance(c, str) or (isinstance(c, Cell) and c.data_type == "s")):
                c = c if isinstance(c, Cell) else WriteOnlyCell(self.ws, value=c)
                c.alignment = Alignment(wrap_text=True, vertical="top")
            if self.say_bos and kind in _DEGERSIZ_TURLER and (c is None or (isinstance(c, Cell) and c.value is None)):
                v = v.deger if isinstance(v, Notlu) else v
                neden = v.strip() if isinstance(v, str) and v.strip() in _DEGERSIZ_METINLER else "veri yok"
                self.bos[(ad, neden)] = self.bos.get((ad, neden), 0) + 1
            row.append(c)
        self.count += 1
        if self._tampon is None:
            self.ws.append(row)
        else:
            self._tampon.append(row)
            if len(self._tampon) >= self.ornek:
                self._basla()


class _Xlsx(bytes):
    """Excel içeriği + yazılan veri satırı sayısı (denetim kaydı için)."""
    satir: int = 0


TESIS_SUTUNLARI: List[Column] = [("Tesis Kodu", "text", 12), ("Tesis", "text", 30)]
_FIRMA_BASLIKLARI = {"firma kodu", "firma"}


def _tesis_alani(r, k):
    try:
        return r[k]
    except (KeyError, IndexError, TypeError):
        return None


def _tesis_alan_var(r, k) -> bool:
    try:
        return k in r.keys()
    except AttributeError:
        return False


_TESIS_ALANLARI = ("tesis_id", "tesis", "tesis_durumu", "tesis_kirilimi")


class TesisHucre:
    """Tur 77 (tasarım E): Excel'in TEK tesis yardımcısı. Firma sütunlarının yanına "Tesis Kodu" + "Tesis" (etiket).
    Kapı kapalıyken (`boyut_acik`) sütun ve hücre yok, dosya bugünkü haliyle kalır. Sözlük bağlantının yetki görünümünden
    okunur: kısıtlı kullanıcıda başka tesisin adı buradan çıkamaz. Atanmamış "Tesis atanmamış", başlık düzeyinde birden çok
    tesis `KARISIK_ETIKET`, ikisi de YALNIZ "Tesis" hücresinde: kod yoktur, "Tesis Kodu" boş kalır (geri yüklemede kod sanılıp
    tesis açmasın). Satır tesis bilgisi taşımıyorsa ya da tesis sözlükte yoksa "veri yok" (atanmamış diye uydurulmaz)."""

    def __init__(self, conn=None):
        kendi = conn is None
        conn = get_db() if kendi else conn
        try:
            self.acik = tesis_svc.boyut_acik(conn)
            self.etiket = tesis_svc.etiket_sozlugu(conn) if self.acik else {}
            self.kod = {r[0]: r[1] for r in conn.execute("SELECT id, tesis_kodu FROM tesisler")} if self.acik else {}
        finally:
            if kendi:
                conn.close()
        self.etiket_kod = {self.etiket[k]: v for k, v in self.kod.items() if k in self.etiket}

    def sutunlar(self, columns: List[Column]) -> List[Column]:
        if not self.acik:
            return columns
        return _tesis_sutun_yerlestir(columns, TESIS_SUTUNLARI)

    def _kimlik(self, tid) -> Tuple[Any, Any]:
        return (self.kod[tid], self.etiket[tid]) if tid in self.kod and tid in self.etiket else (BOS_HUCRE, BOS_HUCRE)

    def __call__(self, r) -> tuple:
        """Satırın iki hücresi; kapı kapalıyken boş demet (`(*T(r), ...)` ile satıra açılır)."""
        if not self.acik:
            return ()
        tesis = _tesis_alani(r, "tesis")
        if _tesis_alani(r, "tesis_durumu") == "karisik" or tesis == tesis_svc.KARISIK_ETIKET:
            return (None, tesis_svc.KARISIK_ETIKET)
        tid = _tesis_alani(r, "tesis_id")
        if tid is not None:
            return self._kimlik(tid)
        kirilim = _tesis_alani(r, "tesis_kirilimi")
        if kirilim:                 # özet satırı: tek kovada o tesis, çok kovada karışık
            if len(kirilim) > 1:
                return (None, tesis_svc.KARISIK_ETIKET)
            tid = kirilim[0].get("tesis_id")
            return self._kimlik(tid) if tid is not None else (None, tesis_svc.ATANMAMIS_ETIKET)
        if tesis and tesis != tesis_svc.ATANMAMIS_ETIKET:
            return (self.etiket_kod.get(tesis, BOS_HUCRE), tesis)
        if tesis or _tesis_alan_var(r, "tesis_id") or _tesis_alan_var(r, "tesis"):
            return (None, tesis_svc.ATANMAMIS_ETIKET)
        return (BOS_HUCRE, BOS_HUCRE)

    def tablo(self, t: "EkranTablosu") -> "EkranTablosu":
        """Ekran tablosu: firma sütunu varsa hemen yanına iki tesis sütunu."""
        if not self.acik or not _firma_sutunu_var(t.sutunlar):
            return t
        satirlar = list(t.satirlar)
        t = replace(t, satirlar=satirlar)
        # Firma özeti satırı tesis alanı taşımaz: sütun dolusu "veri yok" yazılmaz. Boş sayfada başlık kalır.
        if satirlar and not any(_tesis_alan_var(r, k) for r in satirlar for k in _TESIS_ALANLARI):
            return t
        # Karışık ve atanmamış satırda kod yoktur: hücre BOŞ kalır ("veri yok" yazılmaz), etiket "Tesis" sütununda
        ekler = [("Tesis Kodu", "text", 12, lambda r: HUCRE_BOS if self(r)[0] is None else self(r)[0]),
                 ("Tesis", "text", 30, lambda r: self(r)[1])]
        return replace(t, sutunlar=_tesis_sutun_yerlestir(t.sutunlar, ekler))


def _firma_sutunu_var(sutunlar) -> bool:
    basliklar = {str(c[0] or "").casefold() for c in sutunlar}
    return bool(basliklar & _FIRMA_BASLIKLARI) and "tesis kodu" not in basliklar


def _tesis_sutun_yerlestir(sutunlar, ekler):
    """Son firma sütununun hemen sağına; firma sütunu yoksa ya da tesis zaten varsa dokunmaz."""
    if not _firma_sutunu_var(sutunlar):
        return sutunlar
    i = max(n for n, c in enumerate(sutunlar) if str(c[0] or "").casefold() in _FIRMA_BASLIKLARI)
    return [*sutunlar[:i + 1], *ekler, *sutunlar[i + 1:]]


def _tesis_dayanak_metni(filters: dict) -> dict:
    """Excel'e tesis süzgeci geldiyse Dayanak satırı kimlik değil tesis etiketini yazar; `?f=tesis:<id>` tek kaynak."""
    alanlar = [a for a in aktif_alanlar() if a.alan == "tesis"]
    anahtar = f"süzgeç: {STANDART_ALANLAR['tesis']['label']}"
    if not alanlar or anahtar not in filters:
        return filters
    conn = get_db()
    try:
        ad = tesis_svc.etiketler(conn, [v for a in alanlar for v in a.degerler if str(v).isdigit()])
    finally:
        conn.close()

    def okunus(a):
        degerler = [ad.get(int(v), BOS_HUCRE) if str(v).isdigit() else str(v) for v in a.degerler]
        return replace(a, degerler=degerler + ([tesis_svc.ATANMAMIS_ETIKET] if a.bos else []), bos=False)
    return {**filters, **alan_suzgec_ozeti([okunus(a) for a in alanlar])}


def dayanak_sayfasi(wb, index: Optional[int] = None) -> Tuple[Any, Callable[[Any, Any], None]]:
    """"Dayanak" sayfası (anahtar · değer, uzun metin kaydırılır) + satır yazıcısı. `_build` ve hazır rapor aynı biçim."""
    ws = wb.create_sheet("Dayanak", index)
    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 90
    baski_ayari(ws)
    bold, sar = Font(bold=True), Alignment(vertical="top", wrap_text=True)

    def kv(k, v):
        kc = WriteOnlyCell(ws, value=safe_text(k))
        kc.font, kc.alignment = bold, sar
        vc = v if isinstance(v, Cell) else WriteOnlyCell(ws, value=safe_text(v) if isinstance(v, str) else v)
        vc.alignment = sar if isinstance(vc.value, str) else Alignment(vertical="top", horizontal="left")
        ws.append([kc, vc])
    return ws, kv


def bos_hucre_satirlari(sayfalar: Iterable[_Sheet]) -> List[Tuple[str, str]]:
    """Değeri olmayan sayı/tarih hücreleri (Dayanak): sayfa · sütun → adet, neden. Hücre boştur, 0 yazılmadı, toplama girmez."""
    out = []
    for s in sayfalar:
        for (ad, neden), n in s.bos.items():
            out.append((f"Boş hücre · {s.ws.title} · {ad}", f"{n} hücre: {neden} (0 yazılmadı, toplama girmez)"))
    return out


_META_SAYFALAR = frozenset({ACIKLAMALAR, "Filtre"})


def _build(title: str, sheet_name: str, columns: List[Column], rows: Iterable, filters: dict,
           notes: Optional[List[str]] = None,
           extra_sheets: Optional[List[Tuple[str, List[Column], Iterable]]] = None,
           satir_sayisi: Optional[int] = None, ust_satirlar: Optional[List[str]] = None) -> bytes:
    """`extra_sheets`: veri sayfasından sonra eklenen (ad, sütunlar, satırlar) sayfaları (ör. Bulgular: Kanıt,
    Geçmiş). Dayanak "Satır sayısı" yalnız ana veri sayfasınındır; ek sayfanın sayısı kendi notunda.
    `satir_sayisi`: veri sayfasında kayıt OLMAYAN satırlar (rapor: Toplam, ara toplam) varsa çağıranın verdiği kayıt
    satırı sayısı; verilmezse sayfaya yazılan satır sayısı. `ust_satirlar`: veri sayfasında başlık satırının ÜSTÜNDEKİ
    tek bilgi satırı (Tur 63-F2). `rows` içinde `AltSatir` tablonun altına, `AraToplam` ayrı sayfaya gider.
    Sayfa sırası (Tur 78-X): veri sayfaları · Dayanak · Filtre · Açıklamalar; açılan sayfa ilk veri sayfası."""
    wb = HizliKitap()
    ws_data = wb.create_sheet(sheet_name)
    sheet = _Sheet(ws_data, columns, ust_satirlar, baski=title)
    if isinstance(rows, list) and rows and type(rows[-1]) is AltSatir:   # Toplam sığsın: genişlik veriden önce yazılır
        sheet._olc(sheet.alt_satir(rows[-1]))
    alt_satirlar, ara_satirlar = [], []
    for r in rows:
        if type(r) is AltSatir:
            alt_satirlar.append(r)
        elif type(r) is AraToplam:
            ara_satirlar.append(r)
        else:
            sheet.append(r)
    sheet.bitir([sheet.alt_satir(r, sheet.veri_toplami) for r in alt_satirlar])
    sayfalar, ek_sayilar = [sheet], []
    if ara_satirlar:
        ara = _Sheet(wb.create_sheet("Ara toplamlar"), columns, baski=title, say_bos=False)
        for r in ara_satirlar:
            ara.append(r)
        ara.bitir()
        ek_sayilar.append(("Ara toplamlar", ara.count))
    for ad, ek_cols, ek_rows in extra_sheets or []:
        ek = _Sheet(wb.create_sheet(ad), ek_cols, baski=title, meta=ad in _META_SAYFALAR, say_bos=ad not in _META_SAYFALAR)
        for r in ek_rows:
            ek.append(r)
        ek.bitir()
        sayfalar.append(ek)
        ek_sayilar.append((ad, ek.count))

    _, kv = dayanak_sayfasi(wb, sum(1 for w in wb.worksheets if w.title not in _META_SAYFALAR))
    kv("Rapor", title)
    now = WriteOnlyCell(wb["Dayanak"], value=datetime.now().replace(microsecond=0))
    now.number_format = "DD.MM.YYYY HH:MM:SS"
    kv("Dışa aktarma zamanı", now)
    kv("Satır sayısı", sheet.count if satir_sayisi is None else satir_sayisi)
    for ad, n in ek_sayilar:
        if ad != ACIKLAMALAR:       # Tur 63-E EK-2: başlık sözlüğü veri değildir — satır sayısı Dayanak'a yazılmaz
            kv(f"Satır sayısı: {ad}", n)
    active = {k: v for k, v in _tesis_dayanak_metni(filters).items() if v not in (None, "")}
    if not active:
        kv("Filtre", "yok (tüm kayıtlar)")
    for k, v in active.items():
        kv(f"Filtre: {k}", v)
    sutun = aktif_sutun()
    if sutun:   # kapsam dışı notu dosyanın İÇİNDE de (yanıt başlığı dosya kaydedilince kaybolur — Tur 5 F Ş2)
        alanlar = ", ".join(STANDART_ALANLAR.get(a, {}).get("label", a) for a, _ in sutun)
        kv("Veri yetkisi", f"alanlar: {alanlar} · kapsam dışı: {', '.join(kapsam_disi(sutun))}")
    for n in notes or []:
        kv("Not", n)
    for k, v in bos_hucre_satirlari(sayfalar):
        kv(k, v)

    buf = io.BytesIO()
    wb.save(buf)
    out = _Xlsx(buf.getvalue())
    out.satir = sheet.count
    return out


def _tablo_excel(secili, kosullar, columns, rows, filtreler: dict, sozluk_satirlar=None, secim_uyarisi: Optional[str] = None):
    """Mesaj 30: Excel tabloyu izler. `secili` (görünen sütunlar) verilirse veri sayfası o sütunlarla (katalog adıyla,
    ekran sırasıyla) satır sözlüklerinden yazılır; tablo filtresi Dayanak'a ve ayrı 'Filtre' sayfasına girer.
    Dönüş: (columns, rows, filtreler, extra_sheets)."""
    ek = [TF.filtre_sayfasi(kosullar)] if (kosullar or secili) else None
    filtreler = {**filtreler, **TF.dayanak_ozeti(kosullar)}
    if secili:
        # Tur 63-E EK-2: başlık = katalog KISA adı (≤ 15); tam ad + kural "Açıklamalar" sayfasında (ekranda ipucu)
        columns = [(s.kisa, TF.excel_turu(s), 18) for s in secili]
        rows = ([TF.excel_degeri(s, r) for s in secili] for r in (sozluk_satirlar or []))
        ac = aciklamalar_sayfasi({"kisa": s.kisa, "ad": s.ad, "aciklama": s.kural} for s in secili)
        if secim_uyarisi:                   # tam ad boş: içe aktarmanın kısa → tam ad sözlüğüne girmez
            ac[2].insert(0, ["Uyarı", None, secim_uyarisi])
    else:                                   # 63-K B3: seçimsiz (dosyanın standart sütunları) da kısa + Açıklamalar
        columns, ac = kisa_basliklar(columns)
    if ac[2]:
        ek = [*(ek or []), ac]
    return columns, rows, filtreler, ek


# Seçim dışa aktarması (Tur 18E2 KAPI kararı): seçim SÜZGEÇTEN BAĞIMSIZDIR — seçim varsa dosya yalnız seçilen kayıtları
# verir, ekrandaki süzgeç (yıl/firma/sekme/arama/alan süzgeci) uygulanmaz. Firma/sütun yetkisi GEVŞEMEZ (bağlantının
# gölge görünümleri): yetkisiz ya da bulunmayan kimlik düşer; yalnız SAYISI Dayanak notuna ve `X-Secim-Atlanan`
# başlığına yazılır (hangisinin yetkisiz olduğu söylenmez — varlığı sızmaz).
SECIM_ATLANAN_BASLIGI = "X-Secim-Atlanan"
SECIM_BAGIMSIZ_NOTU = ("Seçim süzgeçten bağımsızdır: ekrandaki süzgeç (yıl, firma, sekme, arama, alan süzgeci) "
                       "uygulanmadı; yalnız veri yetkiniz uygulandı.")


def _secim_notu(birim: str, istenen: int, aktarilan: int) -> str:
    return (f"Seçilen {birim}: {istenen}; aktarılan: {aktarilan}; atlanan (yetkisiz ya da bulunmayan): "
            f"{max(istenen - aktarilan, 0)}")


def _xlsx(content: bytes, filename: str, request: Request, user: dict, atlanan: Optional[int] = None) -> Response:
    # Denetim: filtre anahtarları + satır sayısı (değerler yazılmaz). Kayıt yazılamazsa indirme sürer.
    disa_aktarma_denetimi(request, user, getattr(content, "satir", None))
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
    if atlanan is not None:
        headers[SECIM_ATLANAN_BASLIGI] = str(max(int(atlanan), 0))
    return Response(content=content, media_type=XLSX_MEDIA, headers=headers)


SUTUN_SECIMI_UYARISI = "Bu dosyada sütun seçimi uygulandı; geri yüklerken 'değiştir' modunda kullanmayın, gizli sütunlar silinir."


ORDER_COLUMNS: List[Column] = [
    ("Sipariş No", "text", 16), ("Firma Kodu", "text", 10),
    ("Firma", "text", 32), ("Tedarikçi", "text", 40), ("Tedarikçi VKN", "text", 14),
    # Tur 29-B (DENETIM-27 D2): Dönem Tarihi = ekranların yıl süzgecinin tarihi (sipariş tarihi, yoksa onay tarihi —
    # database.DONEM_TARIHI_IFADE); yıl=2026 dökümünde onay tarihi yer tutucu/boş satır da tarihsiz kalmaz.
    ("Dönem Tarihi", "date", 12), ("Sipariş Tarihi", "date", 12),
    # Tur 38: kod sütunu KOD kalır (içe aktarmada order_type'a döner — gidiş-dönüş veri kaybı yok); yanında Kod sözlüğü
    # adı (filters.kod_adi: ad yoksa kodun kendisi). Firma için aynı ikili: "Firma Kodu" + "Firma" (ad katmanı).
    ("Onay Tarihi", "date", 12), ("Talep Tarihi", "date", 12), ("Sipariş Tipi", "text", 12),
    ("Sipariş Tipi Adı", "text", 22), ("Para Birimi", "text", 10), ("Kur", "num", 10), ("Kalem Sayısı", "int", 12),
    ("Tutar (KDV Hariç)", "money", 18), ("Tutar (KDV Dahil)", "money", 18),
    ("Teslim Durumu", "text", 16), ("Fatura Durumu", "text", 16),
    ("Ödeme Koşulu", "text", 18), ("Ödeme Koşulu Adı", "text", 22), ("Talepçi", "text", 20),
]


# Serbest alanlar (Temel ilke 1): field_registry'deki sırayla sipariş dökümüne sütun olarak eklenir.
# Sipariş satırı sipariş başına tektir; kalem/ürün düzeyindeki değerler siparişin kalemlerinde birden
# fazla ise kalem sırasıyla, tekrarsız ve "; " ile birleştirilir (değer atılmaz, uydurulmaz).
_ORDER_EXTRA_ENTITIES = ("purchase_orders", "order_items", "products")
_EXTRA_JOIN = "; "


def _loads(s):
    if not s:
        return {}
    try:
        d = json.loads(s)
    except (TypeError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def order_free_fields(conn):
    """[(key, label, entity)] — sipariş dökümüne girecek serbest alanlar, kayıt sırasıyla."""
    return [(r["key"], r["label"], r["entity"]) for r in conn.execute(
        "SELECT key, label, entity FROM field_registry WHERE entity IN (?,?,?) ORDER BY rowid",
        _ORDER_EXTRA_ENTITIES)]


def order_free_values(conn, fields):
    """sipariş id → {key: değer}. Sipariş düzeyi doğrudan; kalem/ürün düzeyi tekrarsız birleştirilir."""
    if not fields:
        return {}
    by_entity = {e: [k for k, _l, ent in fields if ent == e] for e in _ORDER_EXTRA_ENTITIES}
    out = {}
    if by_entity["purchase_orders"]:
        for r in conn.execute("SELECT id, extra FROM purchase_orders WHERE extra IS NOT NULL"):
            d = _loads(r["extra"])
            vals = {k: d[k] for k in by_entity["purchase_orders"] if d.get(k) not in (None, "")}
            if vals:
                out[r["id"]] = vals
    if by_entity["order_items"] or by_entity["products"]:
        multi = {}
        for r in conn.execute(
                "SELECT oi.order_id, oi.extra AS ie, p.extra AS pe FROM order_items oi "
                "LEFT JOIN products p ON p.id = oi.product_id "
                "WHERE oi.extra IS NOT NULL OR p.extra IS NOT NULL ORDER BY oi.order_id, oi.id"):
            acc = multi.setdefault(r["order_id"], {})
            for ent, raw in (("order_items", r["ie"]), ("products", r["pe"])):
                if not by_entity[ent] or not raw:
                    continue
                d = _loads(raw)
                for k in by_entity[ent]:
                    v = d.get(k)
                    if v not in (None, "") and v not in acc.setdefault(k, []):
                        acc[k].append(v)
        for oid, acc in multi.items():
            tgt = out.setdefault(oid, {})
            for k, vs in acc.items():
                if vs:
                    tgt[k] = vs[0] if len(vs) == 1 else _EXTRA_JOIN.join(str(v) for v in vs)
    return out


# Tur 13 kalem sütunları sipariş dökümünde (eskiden termin tarihi serbest alan olarak buraya giriyordu — göçle sütuna
# taşındı, dökümden düşmesin). (sütun, etiket, tür); yalnız en az bir dolu değeri olan sütun eklenir.
_SIPARIS_KALEM_SUTUNLARI = [("promised_date", "Söz Verilen Teslim Tarihi", "date"), ("invoice_amount", "Fatura Tutarı", "money"),
                       ("fatura_turetilmis", "Fatura tutarı (br × gelen)", "money"),
                       ("fatura_turetilmis_pb", "Fatura tutarı para birimi", "text"),   # 48-L: "Fatura para birimi" artık içe aktarma alanı
                       ("invoice_no", "Fatura No", "text"), ("line_status", "Sipariş Durumu", "text"),
                       ("closed_date", "Kapanma/İptal Tarihi", "date")]


# Tur 47-K: türetilmiş fatura tutarı — ham "Fatura Tutarı" (invoice_amount) KALIR (Canias'ta boş); yanında kalem çekmecesiyle
# AYNI tek kural (orders.kalem_kur_alanlari → M.fatura_tutari = fatura br × gelen + M.fatura_fiyat_sinifi): fatura TL yazılmış
# ('tl' sınıfı) kalemde TL, diğerlerinde kalemin para biriminde; birim/tutar uyumsuz ('supheli') kalemde BOŞ (+ not).
FATURA_TURETILMIS_NOTU = ("Fatura tutarı (br × gelen): ham 'Fatura Tutarı' kaynakta boş olabildiğinden türetildi — fatura birim "
                          "fiyatı × gelen miktar (kalem çekmecesiyle aynı kural); fatura TL yazılmış kalemde TL, diğerlerinde "
                          "kalemin para biriminde ('Fatura tutarı para birimi' sütunu); birim/tutar uyumsuz kalemde boş (toplama girmez); "
                          "faturasız teslimde 0; gelen miktar ya da fatura fiyatı bilinmiyorsa boş.")


def fatura_turetilmis(conn) -> dict:
    """kalem id → {order_id, tutar (None = bilinmez/şüpheli), pb, supheli} — tek kural `orders.kalem_kur_alanlari`."""
    from app.routers.orders import kalem_kur_alanlari
    out = {}
    for r in conn.execute("SELECT oi.id, oi.order_id, oi.currency, oi.exchange_rate, oi.invoice_unit_price, oi.unit_price, "
                          "oi.received_qty, oi.invoice_status, oi.invoice_currency, oi.invoice_vat_included, "
                          "oi.invoice_vat_rate, oi.amount_excl_tax, oi.amount_incl_tax, oi.extra, "   # Tur 48-T
                          "oi.quantity, " + M.FATURA_BANDI_SQL + " AS fatura_bant, "       # Tur 89
                          + M.fatura_gunu_kuru_sql("po", "oi") + " AS fatura_kuru, "         # Tur 90-B
                          + M.FATURA_KUR_TOL_SQL + " AS fatura_kur_tol, "
                          "po.currency AS po_cur, po.exchange_rate AS po_kur "
                          "FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id"):
        a = kalem_kur_alanlari({"currency": r["po_cur"], "exchange_rate": r["po_kur"]}, dict(r))
        supheli = a["fatura_fiyat_sinifi"] == "supheli"
        tutar = None if supheli or a["fatura_tutari"] is None else round(a["fatura_tutari"], 2)
        pb = (a["fatura_para_birimi"] if a["fatura_pb_dokumden"]               # Tur 48-L: dökümden (kanonik kod) aynen
              else M.YEREL_PB if a["yerel"] or a["fatura_para_birimi"] == M.YEREL_PB else a["fatura_para_birimi"])   # TRY/TL tek yazım
        out[r["id"]] = {"order_id": r["order_id"], "tutar": tutar, "pb": pb if tutar is not None else None,
                        "supheli": supheli}
    return out


def order_kalem_values(conn):
    """sipariş id → {sütun: değer}. Metin/tarih: kalem sırasıyla tekrarsız birleştirme; tutar: tüm kalemler doluysa toplam."""
    out = {}
    toplam = {}
    for r in conn.execute("SELECT order_id, promised_date, invoice_amount, invoice_no, line_status, closed_date "
                          "FROM order_items ORDER BY order_id, id"):
        acc = out.setdefault(r["order_id"], {})
        t = toplam.setdefault(r["order_id"], [0.0, True])
        if r["invoice_amount"] is None:
            t[1] = False
        else:
            t[0] += r["invoice_amount"]
        for k in ("promised_date", "invoice_no", "line_status", "closed_date"):
            v = KALEM_DURUMU.get(r[k], r[k]) if k == "line_status" else r[k]
            if v not in (None, "") and v not in acc.setdefault(k, []):
                acc[k].append(v)
    # Tur 47-K türetilmiş fatura tutarı: sipariş satırında yalnız TÜM kalemler biliniyor (şüpheli yok) ve tek para
    # birimindeyse toplam; değilse boş (karışık para birimi toplanmaz)
    tur = {}
    for t in fatura_turetilmis(conn).values():
        g = tur.setdefault(t["order_id"], [0.0, set(), True])
        if t["tutar"] is None:
            g[2] = False
        else:
            g[0] += t["tutar"]
            g[1].add(t["pb"])
    res = {}
    for oid, acc in out.items():
        d = {k: (vs[0] if len(vs) == 1 else _EXTRA_JOIN.join(str(v) for v in vs)) for k, vs in acc.items() if vs}
        if toplam[oid][1]:
            d["invoice_amount"] = round(toplam[oid][0], 2)
        g = tur.get(oid)
        if g and g[2] and len(g[1]) == 1:
            d["fatura_turetilmis"] = round(g[0], 2)
            d["fatura_turetilmis_pb"] = next(iter(g[1]))
        if d:
            res[oid] = d
    return res


@router.get("/orders.xlsx")
def export_orders(
    company_id: Optional[int] = None,
    supplier_id: Optional[int] = None,
    order_type: Optional[str] = None,
    status: Optional[str] = None,
    year: Optional[int] = None,
    search: Optional[str] = Query(None, max_length=ARAMA_AZAMI),  # Tur 33-B: /api/ara ile aynı sınır (aşan 422)
    sort_by: Optional[str] = None,
    sort_dir: Optional[str] = None,
    gecikmis: bool = False,
    faturasiz: bool = False,
    tek_kaynak: bool = False,
    tf: Optional[List[str]] = Query(None, description="Tablo filtresi `sütun:koşul:değer` (liste ucuyla aynı)"),
    sutunlar: Optional[str] = Query(None, max_length=8000, description="Görünen sütunlar `a,b,c` (katalog anahtarları, ekrandaki sıra); verilmezse dosyanın standart sütunları"),
    siralama: Optional[str] = Query(None, max_length=90, description="Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun; sort_by/sort_dir yerine)"),
    request: Request = None,
    user: dict = Depends(get_current_user),
):
    """Sipariş listesi (sipariş başına tek satır) — /api/orders/ ile aynı filtre ve sıralama. `?secim=siparis:…` ya da
    `tedarikci:…` verilirse yalnız seçilen kayıtlar (süzgeçten bağımsız; yetkisiz/bulunmayan düşer, sayısı notta)."""
    secim = aktif_secim()
    conn = get_db()
    T = TesisHucre(conn)
    ozel, _ = ozel_suzgecler(conn, year, company_id, gecikmis, faturasiz, tek_kaynak)
    free = order_free_fields(conn)
    free_vals = order_free_values(conn, free)
    # Yalnız en az bir dolu değeri olan alan sütun olur (bayat kayıt boş sütun üretmez)
    has_value = {k for vals in free_vals.values() for k in vals}
    free = [f for f in free if f[0] in has_value]
    kalem_vals = order_kalem_values(conn)
    kalem_cols = [c for c in _SIPARIS_KALEM_SUTUNLARI if any(c[0] in v for v in kalem_vals.values())]
    columns = T.sutunlar(ORDER_COLUMNS) + [(label, kind, 18) for _k, label, kind in kalem_cols] + [
        (label, "date" if key == "termin_tarihi" else "auto", 18) for key, label, _e in free]
    from app.routers.orders import siparis_ek_alanlar, siparis_tf_where
    if secim is not None:     # seçim süzgeçten bağımsız: tablo filtresi de düşer (kalem/ürün Excel'i ile aynı — B4)
        tf = None
    kat, kosullar = TF.istek_kosullari(conn, "siparisler", tf, company_id, sutunlar)
    sort_by, sort_dir = TF.siralama_coz(kat, siralama, sort_by, sort_dir)
    secili = TF.excel_sutunlari(kat, sutunlar)
    where_sql, params = orders_where(company_id, supplier_id, order_type, status, year, search, ozel, secim)
    where_sql, params = siparis_tf_where(conn, where_sql, params, kosullar)
    secim_notlari, atlanan = [], None
    if secim is not None:
        aktarilan = conn.execute(f"SELECT COUNT(DISTINCT po.id) {ORDERS_FROM} WHERE {where_sql}", params).fetchone()[0]
        if secim.tur == "siparis":
            atlanan = max(len(secim.ids) - aktarilan, 0)
            secim_notlari = [_secim_notu("sipariş", len(secim.ids), aktarilan), SECIM_BAGIMSIZ_NOTU]
        else:
            secim_notlari = [f"Seçilen tedarikçi: {len(secim.ids)}; aktarılan sipariş: {aktarilan}", SECIM_BAGIMSIZ_NOTU]
    # Sipariş tarihi liste yanıtında yok (API biçimi değişmesin): yalnız dolu olanlar kimliğe göre ayrıca okunur
    siparis_tarihi = dict(conn.execute("SELECT id, order_date FROM purchase_orders WHERE order_date IS NOT NULL")
                          .fetchall())
    tip_adi, kosul_adi = kod_adi(conn, "evrak_tipi"), kod_adi(conn, "odeme_kosulu")
    cur = conn.execute(orders_query(where_sql, orders_order_by(sort_by, sort_dir)), params)
    sozluk = siparis_ek_alanlar(conn, [dict(r) for r in cur]) if secili else None
    rows = ((r["order_no"], r["company_code"], r["company_name"], *T(r), r["supplier_name"],
             r["supplier_vkn"], r["donem_tarihi"], siparis_tarihi.get(r["id"]),
             r["approval_date"], r["request_date"], r["order_type"], tip_adi(r["order_type"]), r["currency"],
             r["exchange_rate"], r["item_count"], r["total_excl_tax"], r["total_incl_tax"],
             r["delivery_statuses"], r["invoice_statuses"], r["payment_terms"], kosul_adi(r["payment_terms"]),
             r["requestor"])
            + tuple(kalem_vals.get(r["id"], {}).get(k) for k, _l, _t in kalem_cols)
            + tuple(free_vals.get(r["id"], {}).get(key) for key, _l, _e in free)
            for r in cur)
    notes = []
    if kalem_cols:
        notes.append("Kalem sütunları (söz verilen teslim, fatura no, durum, kapanma): siparişin kalemlerindeki farklı "
                     f"değerler kalem sırasıyla '{_EXTRA_JOIN}' ile birleştirildi. Fatura Tutarı: siparişin TÜM "
                     "kalemlerinde doluysa kalem toplamı (sipariş para biriminde, kur çevrimsiz); eksik kalem varsa boş.")
    if any(c[0] == "fatura_turetilmis" for c in kalem_cols):
        notes.append(FATURA_TURETILMIS_NOTU + " Sipariş satırında: tüm kalemler biliniyor ve tek para birimindeyse "
                     "kalem toplamı; değilse boş.")
    if free:
        notes.append(f"Serbest alan sütunu: {len(free)} (içe aktarılan dosyadaki eşlenmemiş/tanınan "
                     f"sütunlar). Kalem düzeyindeki farklı değerler '{_EXTRA_JOIN}' ile birleştirildi.")
    siralama = f"{sort_by or 'approval_date'} {sort_dir or 'desc'}"
    if secim is not None:
        filtreler = {"seçim": f"seçili {len(secim.ids)} {'sipariş' if secim.tur == 'siparis' else 'tedarikçi'}",
                     "sıralama": siralama}
    else:
        filtreler = {"yıl": year, "firma_id": company_id, "tedarikçi_id": supplier_id,
                     "sipariş tipi": order_type, "durum": status, "arama": search,
                     "gecikmiş": gecikmis or None, "faturasız": faturasiz or None, "tek kaynak": tek_kaynak or None,
                     **alan_suzgec_ozeti(),     # ?f= alan süzgeçleri (liste ile aynı küme; dosyada adıyla)
                     "sıralama": siralama}
    columns, rows, filtreler, ek = _tablo_excel(secili, kosullar, columns, rows, filtreler, sozluk, SUTUN_SECIMI_UYARISI)
    try:
        content = _build(
            "Siparişler", "Siparişler", columns, rows, filtreler, extra_sheets=ek, notes=
            secim_notlari + ["Tutarlar siparişin kendi para biriminde; kur çevrimi yapılmadı, toplanmadan önce "
             "Para Birimi sütununa bakın.",
             "Boş tutar/tarih hücresi = kaynakta veri yok (0 yazılmadı)."] + notes,
        )
    finally:
        conn.close()
    return _xlsx(content, "siparisler.xlsx", request, user, atlanan)


SUPPLIER_COLUMNS: List[Column] = [
    ("Tedarikçi", "text", 44), ("VKN", "text", 14), ("Tedarikçi Kodu", "text", 16),
    ("Ülke", "text", 8), ("Grup Şirketi", "text", 12), ("Sipariş Sayısı", "int", 14),
    ("Toplam Tutar (KDV Hariç, TL kur çevrimli)", "money", 22), ("Son Sipariş", "date", 12),
    ("Güncel Bakiye (TL)", "money", 18),
    # T12D: TL bakiyesi boş cari satırı toplama girmez — sayısı yanında (>0 ise bakiye kısmi; ekrandaki "kısmi" ile aynı)
    ("Bakiyesi Boş Cari Satırı", "int", 14),
]


BAKIYE_KISMI_NOTU = ("Güncel Bakiye = cari satırlarının TL bakiye toplamı; TL bakiyesi boş cari satırı toplama girmez. "
                     "'Bakiyesi Boş Cari Satırı' doluysa bakiye kısmi toplamdır; bakiye boşsa tüm cari satırları boştur "
                     "(veri yok). Cari satırı olmayan ya da hiçbir satırı boş olmayan tedarikçide bu sütun boş kalır.")


def _bakiye_eksik(n) -> Optional[int]:
    """Bakiyesi boş cari satırı: yalnız >0 ise yazılır (0 = kısmi değil; boş hücre = bilgi yok değil 'eksik yok')."""
    return n if n else None


@router.get("/suppliers.xlsx")
def export_suppliers(
    search: Optional[str] = Query(None, max_length=ARAMA_AZAMI),  # Tur 33-B: /api/ara ile aynı sınır (aşan 422)
    is_group_co: Optional[bool] = None,
    sort_by: Optional[str] = None,
    sort_dir: Optional[str] = None,
    sekme: Optional[str] = None,
    year: Optional[int] = None,
    company_id: Optional[int] = None,
    tf: Optional[List[str]] = Query(None, description="Tablo filtresi `sütun:koşul:değer` (liste ucuyla aynı)"),
    sutunlar: Optional[str] = Query(None, max_length=8000, description="Görünen sütunlar `a,b,c` (katalog anahtarları, ekrandaki sıra); verilmezse dosyanın standart sütunları"),
    siralama: Optional[str] = Query(None, max_length=90, description="Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun; sort_by/sort_dir yerine)"),
    request: Request = None,
    user: dict = Depends(get_current_user),
):
    """Tedarikçi listesi — /api/suppliers/ ile aynı filtre, sekme, sıralama ve süzgeç (firma/yıl + alan süzgeci
    `?f=`; Tur 5 E2a son tur N2): satır kümesi ve tutarlar ekrandaki listeyle aynı yardımcılardan. `?secim=tedarikci:…`
    verilirse yalnız seçilen tedarikçiler (süzgeçten bağımsız; yetkisiz/bulunmayan düşer, sayısı notta)."""
    secili = tedarikci_secimi()
    suzgec = siparis_suzgeci(year, company_id) if secili is None else None
    conn = get_db()
    atlanan, secim_notlari = None, []
    try:
        if secili is None:
            ids = sekme_kimlikleri(conn, sekme, year, company_id, suzgec)
            where_sql, params = suppliers_where(search, is_group_co, ids, suzgec)
        else:
            where_sql, params = suppliers_where(ids=secili)
            aktarilan = conn.execute(f"SELECT COUNT(*) FROM suppliers s WHERE {where_sql}", params).fetchone()[0]
            atlanan = max(len(secili) - aktarilan, 0)
            secim_notlari = [_secim_notu("tedarikçi", len(secili), aktarilan), SECIM_BAGIMSIZ_NOTU]
    except Exception:
        conn.close()
        raise
    po_flt, po_params = suzgec if suzgec is not None else ("", [])
    oi_flt, oi_params = kalem_suzgec_sql() if suzgec is not None else ("", [])   # Tur 37-F: listeyle aynı kalem kuralı
    from app.routers.suppliers import tedarikci_tf_where
    try:
        # seçim süzgeçten bağımsız: tablo filtresi de düşer (kalem/ürün/sipariş Excel'i ile aynı — B4)
        kat, kosullar = TF.istek_kosullari(conn, "tedarikciler", None if secili is not None else tf, company_id,
                                           sutunlar)
        sort_by, sort_dir = TF.siralama_coz(kat, siralama, sort_by, sort_dir)
        sec_sutun = TF.excel_sutunlari(kat, sutunlar)     # (eskiden `secili` adını ezip seçimi kaybediyordu)
    except Exception:
        conn.close()
        raise
    where_sql, params = tedarikci_tf_where(where_sql, params, po_flt, po_params, oi_flt, oi_params, kosullar)
    cur = conn.execute(suppliers_query(where_sql, sort_by, sort_dir, po_flt, oi_flt),
                       list(po_params) + oi_params + params)
    sozluk = [dict(r) for r in cur] if sec_sutun else None
    rows = ((r["name"], r["vkn"], r["supplier_code"], r["country"],
             None if r["is_group_co"] is None else ("Evet" if r["is_group_co"] else "Hayır"),
             r["order_count"], r["total_spend"], r["last_order_date"], r["current_balance_tl"],
             _bakiye_eksik(r["bakiye_eksik_satir"]))
            for r in cur)
    notlar = secim_notlari + ["Toplam Tutar TL'ye kur çevrimlidir (ekrandaki liste ile aynı hesap): " + KUR_KURALI]
    if suzgec is not None:
        notlar.append(SUZGEC_KURALI)
    notlar.append(BAKIYE_KISMI_NOTU)
    notlar.append("Boş hücre = veri yok (0 yazılmadı).")
    try:
        siralama = f"{sort_by or 'total_spend'} {sort_dir or 'desc'}"
        if secili is not None:
            filtreler = {"seçim": f"seçili {len(secili)} tedarikçi", "sıralama": siralama}
        else:
            filtreler = {"yıl": year, "firma_id": company_id, "arama": search, "grup şirketi": is_group_co,
                         "sekme": sekme,
                         **alan_suzgec_ozeti(),     # ?f= alan süzgeçleri (liste ile aynı küme; dosyada adıyla)
                         "sıralama": siralama}
        cols, rows, filtreler, ek = _tablo_excel(sec_sutun, kosullar, SUPPLIER_COLUMNS, rows, filtreler, sozluk)
        content = _build("Tedarikçiler", "Tedarikçiler", cols, rows, filtreler, notlar, extra_sheets=ek)
    finally:
        conn.close()
    return _xlsx(content, "tedarikciler.xlsx", request, user, atlanan)


QUOTE_COLUMNS: List[Column] = [
    ("Firma", "text", 8), ("Talep No", "text", 16), ("Ürün Kodu", "text", 22),
    ("Ürün Adı", "text", 36), ("Para Birimi", "text", 10), ("Teklif Sayısı", "int", 12),
    ("Tedarikçi Sayısı", "int", 14), ("Rekabet", "text", 10), ("En Düşük", "fiyat", 14),
    ("Medyan", "fiyat", 14), ("En Yüksek", "fiyat", 14), ("Fark %", "pct", 10),
    ("Olası Fiyat Birimi Farkı", "text", 14), ("Karışık Para Birimi", "text", 12),
    ("Hariç Tutulan Teklif", "int", 12),
    # Tur 91-B: başka para birimli teklif TL karşılığıyla kıyaslanır — çevrilen ve kuru bulunamayan (kıyas dışı) ayrı sayılır
    ("TL Karşılığıyla Kıyaslanan Teklif", "int", 14), ("Kuru Bulunamayan Teklif", "int", 12),
    ("Sipariş Bağlantısı", "text", 18),
    ("Kazanan Tedarikçi", "text", 40), ("Eşleşme", "text", 12), ("Kazanan Teklif Fiyatı", "fiyat", 16),
    ("Sipariş Birim Fiyatı", "fiyat", 16), ("Sipariş Miktarı", "num", 14), ("Rakip En Düşük", "fiyat", 14),
    ("Fazla Ödenen", "money", 16), ("Fazla Ödenen Durumu", "text", 40),
    ("İlk Teklif", "date", 12), ("Son Teklif", "date", 12),
]

_LINK_TR = {"linked": "Bağlı", "no_order": "Bağlantı yok", "split_order": "Bölünmüş sipariş", "evrak_disi": "Evrak dışı",
            "yetki_disi": "Siparişe döndü · yetki dışı"}   # Tur 49-Z
_MATCH_TR = {"supplier": "Tedarikçi", "price": "Fiyat", "vkn": "VKN", "ad_benzer": "Ad benzerliği"}


def _yes_no(b):
    return "Evet" if b else "Hayır"


@router.get("/quotes.xlsx")
def export_quotes(
    year: Optional[int] = None,
    company_id: Optional[int] = None,
    search: Optional[str] = Query(None, max_length=ARAMA_AZAMI),  # Tur 33-B: /api/ara ile aynı sınır (aşan 422)
    sort_by: Optional[str] = None,
    sort_dir: Optional[str] = None,
    status: Optional[str] = None,
    currency: Optional[str] = None,
    keys: Optional[List[str]] = Query(None),
    tf: Optional[List[str]] = Query(None, description="Tablo filtresi `sütun:koşul:değer` (liste ucuyla aynı)"),
    sutunlar: Optional[str] = Query(None, max_length=8000, description="Görünen sütunlar `a,b,c` (katalog anahtarları, ekrandaki sıra); verilmezse dosyanın standart sütunları"),
    siralama: Optional[str] = Query(None, max_length=90, description="Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun; sort_by/sort_dir yerine)"),
    request: Request = None,
    user: dict = Depends(get_current_user),
):
    """Teklif karşılaştırma tablosu — /api/quotes/comparisons ile aynı filtre (durum, para birimi) ve sıralama.
    `keys` (grup anahtarı, tekrarlı, ≤1000) verilirse yalnız SEÇİLİ gruplar — süzgeçten bağımsız (Tur 18E2); yetkisiz
    ya da bulunmayan anahtar düşer, yalnız SAYISI notta ve `X-Secim-Atlanan` başlığında."""
    from fastapi import HTTPException
    secili = None
    if keys is not None:
        if len(keys) > MAX_SECIM:
            raise HTTPException(400, f"en çok {MAX_SECIM} teklif grubu seçilebilir; daha fazlası için süzgeçle dışa aktarın")
        secili = {make_key(*parse_key(k)) for k in keys}
    conn = get_db()
    T = TesisHucre(conn)
    try:
        kat, kosullar = TF.istek_kosullari(conn, "teklifler", tf, company_id, sutunlar)
        sort_by, sort_dir = TF.siralama_coz(kat, siralama, sort_by, sort_dir)
        gorunen = TF.excel_sutunlari(kat, sutunlar)
        if secili is None:
            groups, basis = compute_comparisons(conn, year, company_id, search)
        else:
            groups, basis = compute_comparisons(conn, None, None, None, alanlar=())
        atlanan, secim_notlari = None, []
        if secili is None:
            groups = TF.tf_python(sort_groups(filter_groups(groups, status, currency), sort_by, sort_dir), kosullar)
        else:
            groups = sort_groups([g for g in groups if g["key"] in secili], sort_by, sort_dir)
            atlanan = len(secili) - len(groups)
            secim_notlari = [_secim_notu("teklif grubu", len(secili), len(groups)), SECIM_BAGIMSIZ_NOTU]
        # F4: liste ucuyla aynı — kurala giren grup SİLİNMEZ, ayrı "Kural" sütununda işaretlenir (KPI şeridi saymaz)
        groups, kural_kapsam = quotes_kural_isaretle(conn, groups)
    finally:
        conn.close()

    def rows():
        for g in groups:
            w = g["winner"] or {}
            yield (g["company_code"], *T(g), g["internal_req_no"], g["product_code"], g["product_name"],
                   g["currency"], g["quote_count"], g["supplier_count"],
                   "Var" if g["competition"] else "Yok", g["min_price"], g["median_price"],
                   g["max_price"], g["spread_pct"], _yes_no(g["scale_suspect"]),
                   _yes_no(g["mixed_currency"]), g["excluded_other_currency"],
                   g.get("tl_cevrili_teklif", 0), g.get("kur_yok_teklif", 0),
                   _LINK_TR.get(g["link_status"], g["link_status"]), w.get("supplier_name"),
                   _MATCH_TR.get(w.get("match")), w.get("quote_price"), w.get("order_unit_price"),
                   w.get("ordered_qty"), g.get("rakip_en_ucuz"), g["overpaid"],
                   OVERPAID_REASONS.get(g["overpaid_status"], g["overpaid_status"]),
                   g["first_quote_date"], g["last_quote_date"])

    ex = basis["excluded_quotes"]
    kd = kapsam_disi_durumu("teklif")
    siralama = f"{sort_by or 'overpaid'} {sort_dir or 'desc'}"
    cols, satirlar, filtreler, ek = _tablo_excel(
        gorunen, kosullar, T.sutunlar(QUOTE_COLUMNS), rows(),
        {"seçim": f"seçili {len(secili)} teklif grubu", "sıralama": siralama} if secili is not None else
        {"yıl (ilk teklif)": year, "firma_id": company_id, "arama": search, "durum": status,
         "para birimi": currency,
         **alan_suzgec_ozeti(),     # ?f= alan süzgeçleri (karşılaştırma ile aynı küme; dosyada adıyla)
         "sıralama": siralama}, groups)
    kural_notu = []
    if any(g.get("kural_haric") for g in groups):
        cols = list(cols) + [("Kural", "text", 28)]
        satirlar = (list(r) + [f"Kural gereği hariç · kural #{g['kural_id']}" if g.get("kural_haric") else None]
                    for r, g in zip(satirlar, groups))
        kural_notu = [(kural_kapsam or {}).get("liste_farki") or "", QUOTE_KALEM_KURALI_SINIRI]
        kural_notu = [n for n in kural_notu if n]
    content = _build(
        "Teklif Karşılaştırma", "Teklifler", cols, satirlar, filtreler, extra_sheets=ek, notes=
        secim_notlari + kural_notu + [f"Hesaba giren teklif: {basis['quotes_used']} / {basis['quotes_total']}",
         f"Dışlanan teklif — başka para birimi (kur yok): {ex['other_currency']}, tedarikçi yok: {ex['no_supplier']}, "
         f"fiyat yok: {ex['no_price']}, para birimi yok: {ex['no_currency']}, talep no yok: {ex['no_req_no']}",
         f"TL karşılığıyla kıyaslanan teklif (başka para birimi): {basis.get('tl_cevrili_teklif', 0)}, kuru bulunamayan: "
         f"{basis.get('kur_yok_teklif', 0)} (başka para birimi sayısının içinde). Kur önceliği: teklifin kendi kuru, yoksa aynı firmanın aynı para birimli sipariş kuru "
         "(en çok ±7 gün); kur yoksa teklif karşılaştırılmaz. Tek tedarikçili grupta fark % ve "
         "fazla ödenen hesaplanmaz (boş). Fazla ödenen yalnız 'Hesaplandı' satırlarında sayıdır.",
         "Fazla ödenen = (kazanan teklif − Rakip En Düşük) × sipariş miktarı; kazanan tedarikçinin kendi teklifleri rakip "
         "sayılmaz. En Düşük tüm tekliflerin en düşüğüdür."]
        + _evrak_notu(basis.get("evrak_kapsami")) if kd is None
        else secim_notlari + [kd["neden"] + " — boş tablo \"teklif yok\" demek değildir"],
    )
    return _xlsx(content, "teklif-karsilastirma.xlsx", request, user, atlanan)


def _evrak_notu(ek) -> List[str]:
    """45-E2 B5: teklif grubu Excel'inde evrak kuralı + düşen / evrak dışı grup sayısı (kısıt yoksa not yok)."""
    if not ek:
        return []
    return [f"{ek['kural']} · {ek['not']} · yalnız kapsam dışı siparişe bağlı düşen grup: {ek.get('dusen_grup', 0)} · "
            f"evrak dışı (siparişi yalnız kapsam dışı) grup: {ek.get('evrak_disi_grup', 0)}"]


# ─── Seçili kalemler (Tur 4 M1b madde 7) — /api/orders/items ile AYNI sorgu (orders.kalem_sorgusu) ─────
ITEM_COLUMNS: List[Column] = [
    ("Sipariş No", "text", 16), ("Onay Tarihi", "date", 12), ("Firma Kodu", "text", 10),
    ("Tedarikçi", "text", 40), ("Ürün Kodu", "text", 22), ("Ürün Adı", "text", 36),
    ("Miktar", "num", 12), ("Birim", "text", 8), ("Birim Fiyat", "fiyat", 14), ("Para Birimi", "text", 10),
    ("Tutar (KDV Hariç)", "money", 18), ("Tutar TL (kur çevrimli)", "money", 18),
    ("Ürün Ortalama Fiyat", "fiyat", 16), ("Ortalamadaki Kalem", "int", 12), ("Fiyat Sapması %", "pct", 12),
    ("Teslim Durumu", "text", 14), ("Fatura Durumu", "text", 14),
    # Tur 6 K7: son alım (icgoru.onceki_alim — ekrandaki "Son alım" / "Değişim" ile aynı değer ve sıra)
    ("Önceki Alım Değeri", "money", 16), ("Önceki Alım Döviz", "text", 10), ("Önceki Alım Günü", "date", 12),
    ("Önceki Alım Sipariş", "text", 16), ("Son Alıma Göre %", "pct", 12), ("Son Alım Okunuşu", "text", 44),
    # Tur 13 kalem sütunları (sözleşme §1): ham değer; durum normalize (acik/kapandi/iptal), fatura tutarı kalemin para biriminde
    ("Söz Verilen Teslim Tarihi", "date", 12), ("Fatura Tutarı", "money", 16),
    # Tur 47-K: ham Fatura Tutarı kalır; yanında türetilmiş (fatura_turetilmis — tek kural) + yazıldığı para birimi
    ("Fatura tutarı (br × gelen)", "money", 16), ("Fatura tutarı para birimi", "text", 10), ("Fatura No", "text", 16),
    ("Sipariş Durumu", "text", 12), ("Kapanma/İptal Tarihi", "date", 12),
]
KALEM_DURUMU = {"acik": "Açık", "kapandi": "Kapandı", "iptal": "İptal"}
SON_ALIM_OKUNUS = {"notr": "nötr (±%2 içi)", "kotu": "pahalı", "iyi": "ucuz"}
MAX_SECIM = 1000      # adres uzunluğu sınırı; daha büyük seçim → süzgeçle dışa aktarma


@router.get("/order-items.xlsx")
def export_order_items(
    year: Optional[int] = None,
    company_id: Optional[int] = None,
    supplier_id: Optional[int] = None,
    product_id: Optional[int] = None,
    currency: Optional[str] = None,
    search: Optional[str] = Query(None, max_length=ARAMA_AZAMI),  # Tur 33-B: /api/ara ile aynı sınır (aşan 422)
    min_sapma: Optional[float] = Query(None, ge=0),
    yon: Optional[str] = None,
    sort_by: Optional[str] = None,
    sort_dir: Optional[str] = None,
    item_ids: Optional[List[int]] = Query(None),
    tf: Optional[List[str]] = Query(None, description="Tablo filtresi `sütun:koşul:değer` (liste ucuyla aynı)"),
    sutunlar: Optional[str] = Query(None, max_length=8000, description="Görünen sütunlar `a,b,c` (katalog anahtarları, ekrandaki sıra); verilmezse dosyanın standart sütunları"),
    siralama: Optional[str] = Query(None, max_length=90, description="Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun; sort_by/sort_dir yerine)"),
    request: Request = None,
    user: dict = Depends(get_current_user),
):
    """Kalem listesi → Excel: /api/orders/items ile AYNI sorgu, süzgeç, sıralama ve sapma (orders.kalem_sorgusu).
    `item_ids` (tekrarlı, ≤1000) verilirse yalnız SEÇİLİ kalemler — süzgeçten bağımsız (Tur 18E2: yıl/firma/tedarikçi/
    ürün/para birimi/arama/sapma/alan süzgeci uygulanmaz); görünmeyen (yetkisiz ya da olmayan) kimlik düşer, yalnız
    SAYISI Dayanak sayfasına ve `X-Secim-Atlanan` başlığına yazılır (varlığı sızmaz). GET: izleyici dışa
    aktarabilir (yazma ucu değildir). Denetim kaydı diğer dışa aktarmalarla aynı."""
    from fastapi import HTTPException
    from app.routers.orders import (KALEM_SIRALAMA, KALEM_YON, SON_ALIM_KURALI, SON_ALIM_SIRALAMA, kalem_sirali_satirlar,
                                    kalem_sorgusu, son_alim_alanlari)
    from app.services.analytics.icgoru import onceki_alim_haritasi, son_alim_tonu
    if item_ids is not None and len(item_ids) > MAX_SECIM:
        raise HTTPException(400, f"en çok {MAX_SECIM} kalem seçilebilir; daha fazlası için süzgeçle dışa aktarın")
    if yon is not None and yon not in KALEM_YON:
        raise HTTPException(400, f"yon şunlardan biri olmalı: {', '.join(KALEM_YON)}")
    from app.routers.orders import kalem_siralama_denetle
    yon_sql = "ASC" if (sort_dir or "").lower() == "asc" else "DESC"
    if item_ids is not None:      # seçim süzgeçten bağımsız: satır süzgeçleri düşer, yetki (gölge görünüm) kalır
        year = company_id = supplier_id = product_id = currency = search = min_sapma = yon = None
        tf = None
        alanlari_ayarla(())
    conn = get_db()
    T = TesisHucre(conn)
    try:
        kat, kosullar = TF.istek_kosullari(conn, "kalemler", tf, company_id, sutunlar)
        sort_by, sort_dir = TF.siralama_coz(kat, siralama, sort_by, sort_dir)
        yon_sql = "ASC" if (sort_dir or "").lower() == "asc" else "DESC"
        secili = TF.excel_sutunlari(kat, sutunlar)
        kalem_siralama_denetle(kat, sort_by)
        harita = onceki_alim_haritasi(conn)
        from app.routers.orders import kalem_ek_degerleri, kalem_tf_cte
        cte, params, _n = kalem_tf_cte(conn, kosullar, sort_by, year, company_id, supplier_id, product_id, currency,
                                       search, min_sapma, yon, item_ids)
        ids = [r[0] for r in conn.execute(f"{cte} SELECT item_id FROM k", params)]
        rows = [dict(r) | son_alim_alanlari(harita, r["item_id"])
                for r in kalem_sirali_satirlar(conn, cte, params, ids, harita, sort_by, yon_sql)]
        if secili:
            rows = kalem_ek_degerleri(conn, rows, company_id)
        tur = fatura_turetilmis(conn)
    finally:
        conn.close()

    def okunus(r):
        if r["son_alima_gore_pct"] is None:
            return r["son_alim_neden"]
        return SON_ALIM_OKUNUS[son_alim_tonu(r["son_alima_gore_pct"])]

    def sa(r, alan):
        return r["son_alim"][alan] if r["son_alim"] else None
    notlar, atlanan = [], None
    if item_ids is not None:
        istenen = len(set(item_ids))
        atlanan = max(istenen - len(rows), 0)
        notlar += [_secim_notu("kalem", istenen, len(rows)), SECIM_BAGIMSIZ_NOTU]
    supheli = sum(1 for r in rows if tur.get(r["item_id"], {}).get("supheli"))
    data = ((r["order_no"], r["approval_date"], r["company_code"], *T(r), r["supplier_name"], r["product_code"],
             r["product_name"], r["quantity"], r["unit"], r["unit_price"], r["currency"], r["amount_excl_tax"],
             r["amount_try"], r["price_avg"], r["price_avg_n"], r["price_deviation_pct"],
             r["delivery_status"], r["invoice_status"],
             sa(r, "birim_fiyat"), sa(r, "para_birimi"), sa(r, "tarih"), sa(r, "siparis_no"),
             r["son_alima_gore_pct"], okunus(r), r["promised_date"], r["invoice_amount"],
             tur.get(r["item_id"], {}).get("tutar"), tur.get(r["item_id"], {}).get("pb"), r["invoice_no"],
             KALEM_DURUMU.get(r["line_status"], r["line_status"]), r["closed_date"]) for r in rows)
    cols, data, filtreler, ek = _tablo_excel(
        secili, kosullar, T.sutunlar(ITEM_COLUMNS), data,
        {"yıl": year, "firma_id": company_id, "tedarikçi_id": supplier_id, "ürün_id": product_id,
         "para birimi": currency, "arama": search, "en az sapma %": min_sapma, "yön": yon,
         "seçim": "seçili kalemler" if item_ids is not None else None,
         **alan_suzgec_ozeti(),
         "sıralama": f"{sort_by or 'sapma_mutlak'} {yon_sql.lower()}"}, rows)
    content = _build(
        "Sipariş Kalemleri", "Kalemler", cols, data, filtreler, extra_sheets=ek, notes=
        notlar + ["Fiyat sapması: " + M.FIYAT_ORT_KURALI,
                  "Ortalama kapsamı yıl + firma süzgecidir; diğer süzgeçler ortalamayı değiştirmez (ekrandaki liste ile aynı)",
                  "Tutar sipariş para biriminde; TL sütunu kur çevrimli: " + KUR_KURALI,
                  "Son alım: " + SON_ALIM_KURALI,
                  FATURA_TURETILMIS_NOTU + (f" Bu dosyada birim/tutar uyumsuz {supheli} kalem." if supheli else ""),
                  "Boş hücre = veri yok (0 yazılmadı)."],
    )
    return _xlsx(content, "siparis-kalemleri.xlsx", request, user, atlanan)


# ─── Talepler (Mesaj 30) — /api/talepler/ ile AYNI satırlar, tablo filtresi ve sıralama (talepler.talep_satirlari) ─────
TALEP_COLUMNS: List[Column] = [
    ("Talep No", "text", 16), ("Tarih", "date", 12), ("Firma Kodu", "text", 10), ("Malzeme Kodu", "text", 22),
    ("Malzeme", "text", 40), ("Miktar", "num", 12), ("Birim", "text", 8), ("Talepçi", "text", 24),
    ("İstek Tipi", "text", 14), ("Durum", "text", 16), ("Sipariş", "text", 16), ("Bekleme (gün)", "int", 12),
]


@router.get("/talepler.xlsx")
def export_talepler(
    year: Optional[int] = None,
    company_id: Optional[int] = None,
    search: Optional[str] = Query(None, max_length=ARAMA_AZAMI),
    sort_by: Optional[str] = None,
    sort_dir: Optional[str] = None,
    tf: Optional[List[str]] = Query(None, description="Tablo filtresi `sütun:koşul:değer` (liste ucuyla aynı)"),
    sutunlar: Optional[str] = Query(None, max_length=8000, description="Görünen sütunlar `a,b,c` (katalog anahtarları, ekrandaki sıra); verilmezse dosyanın standart sütunları"),
    siralama: Optional[str] = Query(None, max_length=90, description="Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun; sort_by/sort_dir yerine)"),
    request: Request = None,
    user: dict = Depends(get_current_user),
):
    """Talepler listesi → Excel: /api/talepler/ ile AYNI satır kümesi, tablo filtresi ve sıralama."""
    from app.routers.talepler import LISTE_KURALI, talep_satirlari, talep_suzgec_dayanagi
    conn = get_db()
    T = TesisHucre(conn)
    try:
        kat, kosullar = TF.istek_kosullari(conn, "talepler", tf, company_id, sutunlar)
        sort_by, sort_dir = TF.siralama_coz(kat, siralama, sort_by, sort_dir)
        secili = TF.excel_sutunlari(kat, sutunlar)
        satirlar, _n, ozet = talep_satirlari(conn, kat, kosullar, year, company_id, search, sort_by, sort_dir)
        tesis_dayanak = talep_suzgec_dayanagi(conn)
    finally:
        conn.close()
    durum = dict(TF.TALEP_DURUMU)
    data = ((r["talep_no"], r["talep_tarihi"], r["company_code"], *T(r), r["product_code"], r["product_name"], r["quantity"],
             r["unit"], r["talep_eden"], r["talep_tipi"], durum.get(r["durum"], r["durum"]), r["siparis_no"],
             r["bekleme_gun"]) for r in satirlar)
    cols, data, filtreler, ek = _tablo_excel(
        secili, kosullar, T.sutunlar(TALEP_COLUMNS), data,
        {"yıl (talep tarihi)": year, "firma_id": company_id, "arama": search,
         "sıralama": f"{sort_by or 'talep_tarihi'} {sort_dir or 'desc'}", **tesis_dayanak}, satirlar)
    content = _build("Talepler", "Talepler", cols, data, filtreler,
                     [LISTE_KURALI, f"Ortalama bekleme (gün): {ozet['ort_bekleme_gun'] if ozet['ort_bekleme_gun'] is not None else 'veri yok'}",
                      "Boş hücre = veri yok (0 yazılmadı)."], extra_sheets=ek)
    return _xlsx(content, "talepler.xlsx", request, user)


# ─── Ürünler (Tur 5 İş B) — /api/products/ ile AYNI hesap, süzgeç, sekme ve sıralama (products.urun_listesi) ─────
PRODUCT_COLUMNS: List[Column] = [
    ("Ürün Kodu", "text", 22), ("Ürün Adı", "text", 40), ("Kategori", "text", 20),
    ("Harcama TL (kur çevrimli)", "money", 18), ("TL’ye Çevrilemeyen Kalem", "int", 14), ("Pay %", "pct", 10),
    ("ABC", "text", 6), ("Tedarikçi Sayısı", "int", 12), ("Son Birim Fiyat", "fiyat", 16),
    ("Para Birimi", "text", 10), ("Sapma %", "pct", 10), ("Sipariş", "int", 10), ("Kalem", "int", 10),
    ("Son Alım", "date", 12), ("Tek Kaynak", "text", 10), ("Eşik Altı", "text", 10),
    ("Tasarruf Fırsatı (para birimi başına)", "text", 30), ("Ad Sayısı (aynı kod)", "int", 12),
    ("Para Birimi Sayısı", "int", 12),
]


def _donem_metni(aralik, year=None) -> Optional[str]:
    """Tur 39 U2: tarih aralığı GG.AA.YYYY–GG.AA.YYYY (ekrandaki "Dönem:" ile aynı yazım); yoksa None. Yıl da
    istendiyse yok sayıldığı yazılır (aralık yıl yerine geçer)."""
    if not aralik:
        return None
    g = lambda v: f"{v[8:10]}.{v[5:7]}.{v[0:4]}"      # noqa: E731 — ISO doğrulanmış (filters.aralik_coz)
    return f"{g(aralik[0])}–{g(aralik[1])}" + (f" ({year} yılı yerine)" if year else "")


@router.get("/products.xlsx")
def export_products(
    year: Optional[int] = None,
    company_id: Optional[int] = None,
    sekme: Optional[str] = None,
    search: Optional[str] = Query(None, max_length=ARAMA_AZAMI),  # Tur 33-B: /api/ara ile aynı sınır (aşan 422)
    supplier_id: Optional[int] = None,
    currency: Optional[str] = None,
    sort_by: Optional[str] = None,
    sort_dir: Optional[str] = None,
    product_ids: Optional[List[int]] = Query(None),
    tf: Optional[List[str]] = Query(None, description="Tablo filtresi `sütun:koşul:değer` (liste ucuyla aynı)"),
    sutunlar: Optional[str] = Query(None, max_length=8000, description="Görünen sütunlar `a,b,c` (katalog anahtarları, ekrandaki sıra); verilmezse dosyanın standart sütunları"),
    siralama: Optional[str] = Query(None, max_length=90, description="Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun; sort_by/sort_dir yerine)"),
    bas: Optional[str] = Query(None, max_length=10, description="Tarih aralığı başlangıcı YYYY-AA-GG (liste ucuyla aynı; yıl yerine)"),
    bit: Optional[str] = Query(None, max_length=10, description="Tarih aralığı bitişi YYYY-AA-GG (dahil)"),
    request: Request = None,
    user: dict = Depends(get_current_user),
):
    """Ürün listesi → Excel: /api/products/ ile AYNI hesap (products.urun_listesi + suz_ve_sirala). `product_ids`
    (tekrarlı, ≤1000) verilirse yalnız SEÇİLİ ürünler — süzgeçten bağımsız (Tur 18E2: yıl/firma/sekme/arama/tedarikçi/
    para birimi/alan süzgeci uygulanmaz); görünmeyen kimlik düşer, yalnız SAYISI Dayanak sayfasına ve
    `X-Secim-Atlanan` başlığına yazılır (varlığı sızmaz)."""
    from fastapi import HTTPException
    from app.filters import aralik_coz
    from app.routers.products import SAPMA_KURALI, suz_ve_sirala, urun_listesi, urun_tf
    aralik = aralik_coz(bas, bit)          # Tur 39 U2: geçersiz aralık 400 (liste ucuyla aynı)
    if product_ids is not None and len(product_ids) > MAX_SECIM:
        raise HTTPException(400, f"en çok {MAX_SECIM} ürün seçilebilir; daha fazlası için süzgeçle dışa aktarın")
    if product_ids is not None:   # seçim süzgeçten bağımsız: satır süzgeçleri düşer, yetki (gölge görünüm) kalır
        year = company_id = sekme = search = supplier_id = currency = None
        tf = aralik = None
        alanlari_ayarla(())
    conn = get_db()
    try:
        if siralama:
            sort_by, sort_dir = TF.siralama_coz(TF.katalog_sozluk(conn, "urunler", False), siralama)
        sonuc = urun_listesi(conn, year, company_id, aralik)
        rows, _ = suz_ve_sirala(sonuc, sekme, search, supplier_id, currency, sort_by, sort_dir, conn, year, company_id,
                                aralik)
        rows, _oz, kat, kosullar = urun_tf(conn, rows, tf, company_id)
        secili = TF.excel_sutunlari(kat, sutunlar)
    finally:
        conn.close()
    notlar, atlanan = [], None
    if product_ids is not None:
        secim = set(product_ids)
        rows = [r for r in rows if r["product_id"] in secim]
        atlanan = max(len(secim) - len(rows), 0)
        notlar += [_secim_notu("ürün", len(secim), len(rows)), SECIM_BAGIMSIZ_NOTU]

    def firsat(r):
        s = r["saving_by_currency"]
        return "; ".join(f"{c} {M.tr_sayi(v, 2)}" for c, v in sorted(s.items())) if s else None

    data = ((r["code"], r["name"], r["category_name"], r["total_spend"], r["missing_rate_items"], r["share_pct"],
             r["abc_class"], r["supplier_count"], r["last_unit_price"], r["currency"], r["deviation_pct"],
             r["order_count"], r["item_count"], r["last_order_date"], _yes_no(r["single_source"]),
             _yes_no(r["below_threshold"]), firsat(r), r["name_count"], r["currency_count"]) for r in rows)
    b = sonuc["basis"]
    cols, data, filtreler, ek = _tablo_excel(
        secili, kosullar, PRODUCT_COLUMNS, data,
        {"yıl": None if aralik else year, "dönem": _donem_metni(aralik, year), "firma_id": company_id, "sekme": sekme,
         "arama": search, "tedarikçi_id": supplier_id,
         "para birimi": currency, "seçim": "seçili ürünler" if product_ids is not None else None,
         "sıralama": f"{sort_by or 'total_spend'} {sort_dir or ''}".strip()}, rows)
    content = _build(
        "Ürünler", "Ürünler", cols, data, filtreler, extra_sheets=ek, notes=
        notlar + ["Harcama TL'ye kur çevrimlidir (ekrandaki liste ile aynı hesap): " + KUR_KURALI,
                  "ABC: " + b["abc_kurali"],
                  "Sapma: " + SAPMA_KURALI,
                  "Son birim fiyat son alımın para biriminde; para birimleri toplanmaz. Tasarruf para birimi başına.",
                  "Tek kaynak: " + b["tek_kaynak"]["tanim"],
                  "Boş hücre = veri yok (0 yazılmadı)."],
    )
    return _xlsx(content, "urunler.xlsx", request, user, atlanan)



# ─── Tasarruf bulucu (Tur 18E2) — /api/quotes/savings ile AYNI hesap (services.analytics.tasarruf) ─────────────────
SAVING_COLUMNS: List[Column] = [
    ("Ürün Kodu", "text", 22), ("Ürün Adı", "text", 40), ("Para Birimi", "text", 10),
    ("Kalem", "int", 10), ("Sipariş", "int", 10), ("Miktar", "num", 12),
    ("Gerçekleşen Tutar", "money", 18), ("Rakip En Ucuzla Tutar", "money", 18), ("Tasarruf Fırsatı", "money", 18),
    ("Tasarruflu Kalem", "int", 12), ("Rakip En Düşük Teklif", "fiyat", 16),
]


@router.get("/savings.xlsx")
def export_savings(
    year: Optional[int] = None,
    company_id: Optional[int] = None,
    currency: Optional[str] = None,
    tf: Optional[List[str]] = Query(None, description="Tablo filtresi `sütun:koşul:değer` (liste ucuyla aynı)"),
    sutunlar: Optional[str] = Query(None, max_length=8000, description="Görünen sütunlar `a,b,c` (katalog anahtarları, ekrandaki sıra); verilmezse dosyanın standart sütunları"),
    siralama: Optional[str] = Query(None, max_length=90, description="Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun)"),
    search: Optional[str] = Query(None, max_length=ARAMA_AZAMI),  # Tur 65-A: ekrandaki tablo aramasıyla AYNI süzme
    request: Request = None,
    user: dict = Depends(get_current_user),
):
    """Teklifler › Tasarruf fırsatı listesi → Excel: ekrandaki tasarruf bulucu ile AYNI hesap, süzgeç (yıl/firma/para
    birimi), tablo filtresi (`tf`) ve sıra (varsayılan: para birimi, sonra tasarruf azalan; `siralama` verilirse o).
    Tutarlar ürünün para biriminde; para birimleri toplanmaz."""
    from app.services.analytics.tasarruf import tasarruf
    conn = get_db()
    try:
        kat, kosullar = TF.istek_kosullari(conn, "tasarruf", tf, company_id, sutunlar)
        sort_by, sort_dir = TF.siralama_coz(kat, siralama)
        gorunen = TF.excel_sutunlari(kat, sutunlar)
        t = tasarruf(conn, year, company_id, currency, None)
    finally:
        conn.close()
    satirlar = TF.tf_python(tasarruf_aramasi(t["rows"], search), kosullar)
    if sort_by:
        satirlar = TF.python_sirala(satirlar, kat, sort_by, sort_dir)
    data = ((r.get("product_code"), r.get("product_name"), r.get("currency"), r.get("items"), r.get("orders"),
             r.get("quantity"), r.get("actual_amount"), r.get("cheapest_amount"), r.get("saving"),
             r.get("items_with_saving"), r.get("min_quote_price")) for r in satirlar)
    b = t["basis"]
    kd = t.get("kapsam_disi")
    notlar = ([kd["neden"] + " — boş tablo \"tasarruf yok\" demek değildir"] if kd else
              ["Tanım: " + str(b.get("tanim")), "Para birimi: " + str(b.get("para_birimi")),
               "Tutarlar ürünün para biriminde; kur çevrilmedi, para birimleri toplanmaz.",
               "Boş hücre = veri yok (0 yazılmadı)."])
    cols, data, filtreler, ek = _tablo_excel(
        gorunen, kosullar, SAVING_COLUMNS, data,
        {"yıl": year, "firma_id": company_id, "para birimi": currency, "arama": search, **alan_suzgec_ozeti(),
         "sıralama": f"{sort_by} {sort_dir}" if sort_by else "para birimi, sonra tasarruf azalan"}, satirlar)
    content = _build("Tasarruf Fırsatı", "Tasarruf", cols, data, filtreler, notlar, extra_sheets=ek)
    return _xlsx(content, "tasarruf-firsati.xlsx", request, user)


URUN_TEKLIF_COLUMNS: List[Column] = [
    ("Teklif tarihi", "date", 13), ("Tedarikçi", "text", 32), ("Fiyat", "fiyat", 14), ("Ölçü birimi", "text", 10),
    ("Para birimi", "text", 10), ("Miktar", "num", 10), ("Dahili talep no", "text", 18), ("RFQ no", "text", 16),
    ("Vade (gün)", "int", 10), ("Ödeme koşulu", "text", 16), ("Durum", "text", 22), ("Bağlı sipariş", "text", 24),
]


@router.get("/products/{product_id}/teklifler.xlsx")
def export_urun_teklifleri(
    product_id: int,
    company_id: Optional[int] = None,
    bas: Optional[str] = Query(None, max_length=10, description="Teklif tarihi aralığı başlangıcı YYYY-AA-GG (dahil)"),
    bit: Optional[str] = Query(None, max_length=10, description="Teklif tarihi aralığı bitişi YYYY-AA-GG (dahil)"),
    request: Request = None,
    user: dict = Depends(get_current_user),
):
    """Ürün teklif geçmişi → Excel (Tur 43 T1): /api/products/{id}/teklifler ile AYNI hesap (tasarruf.urun_teklif_gecmisi).
    Fiyat teklifin kendi para birimi ve ölçü biriminde; kur çevrilmez. Görünmeyen ürün → 404."""
    from app.filters import aralik_coz
    from app.services.analytics.tasarruf import urun_teklif_gecmisi
    from app.services.hazir_raporlar import vade_hucresi
    _, company_id = secimde_suzgecsiz(None, company_id)      # S43: liste ucuyla aynı (seçim varken firma süzgeci düşer)
    aralik = aralik_coz(bas, bit)
    conn = get_db()
    try:
        out = urun_teklif_gecmisi(conn, product_id, company_id, aralik)
    finally:
        conn.close()
    if out is None:
        raise HTTPException(404, "Kayıt bulunamadı")
    data = ((x["tarih"], x["tedarikci"], x["fiyat"], x["birim"], x["para_birimi"], x["miktar"], x["talep_no"],
             x["rfq_no"], vade_hucresi(x["vade_gun"]), x["odeme_kosulu"], x["durum_adi"],
             ", ".join(x["siparisler"]) or None)
            for x in out["data"])
    kd = out.get("kapsam_disi")
    b = out["basis"]
    notlar = ([kd["neden"] + " — boş tablo \"teklif yok\" demek değildir"] if kd else
              ["Kural: " + b["kural"], "Vade: " + b["vade_kurali"],
               "Fiyat teklifin kendi para birimi ve ölçü biriminde; kur çevrilmedi, birimler karışmaz.",
               "Boş hücre = veri yok (0 yazılmadı)."])
    u = out["urun"]
    content = _build(f"Ürün teklif geçmişi — {u['kod'] or ''} {u['ad'] or ''}".strip(), "Teklifler", URUN_TEKLIF_COLUMNS,
                     data, {"ürün": f"{u['kod'] or ''} {u['ad'] or ''}".strip(), "firma_id": company_id,
                            "teklif tarihi": f"{aralik[0]} – {aralik[1]}" if aralik else None}, notlar)
    return _xlsx(content, f"urun-{product_id}-teklifler.xlsx", request, user)


# ═══ EKRAN TABLOSU → EXCEL (Tur 19A1 ortak yardımcı; 19A2 Analiz/Fiyat/Portföy/Keşfet de bunu kullanır) ═══════════
# onay (Tur 19): "her ekranda görünen tablo, ekrandaki sütunlarla iner".
# - Satırlar ekranın KENDİ API fonksiyonundan gelir (ör. analytics.risk_analysis) — hesap burada kopyalanmaz; bu
#   katman yalnız sütun seçer, ekrandaki sırayı ve görüntü ölçeğini (Mn TRY gibi) uygular.
# - Sekmeli ekranda AÇIK sekmenin tablosu (`sekme`); sekmesiz panoda ekrandaki her kart tablosu ayrı sayfa (ilk = ana).
# - Boş değer metin sütununda "veri yok", sayı/tarih sütununda boş hücre (0 DEĞİL; `_Sheet._cell`, sayısı Dayanak'ta);
#   Dayanak sayfası: ekran, sekme, süzgeç (yıl/firma/alan), kur notu.
# - Firma/sütun yetkisi: export router'ının bağımlılıkları (firma_kapsami, alan süzgeci, seçim) aynen geçerli; ekran
#   API fonksiyonu aynı istek bağlamında çağrılır, gölge görünümler değişmez.
BOS_HUCRE = "veri yok"
HUCRE_BOS = object()    # kasıtlı boş hücre: değer eksik değil, o satırda yoktur (`TesisHucre.tablo`); "veri yok" yazılmaz
BOS_HUCRE_NOTU = "Boş değer: metin sütununda “veri yok”, sayı ve tarih sütununda boş hücre (0 yazılmadı, toplama girmez)."
# Sütun: (başlık, tür, genişlik, satır → değer) — tür `_Sheet` türleri + "tam" (sayı ham, tam sayı görünür)
EkranSutun = Tuple[str, str, int, Callable[[Any], Any]]


@dataclass
class EkranTablosu:
    """Bir ekran tablosu: Excel sayfa adı (≤31 karakter) · ekrandaki sütunlar (sırayla) · ekran API'sinin satırları."""
    sayfa: str
    sutunlar: List[EkranSutun]
    satirlar: Iterable[Any]
    notlar: List[str] = field(default_factory=list)
    # Mesaj 30 yayma (G2): ekrandaki istemci tablo filtresi → satır anahtarı (ekran `satirAnahtari` ile aynı biçim)
    anahtar: Optional[Callable[[Any], str]] = None


def _ekran_hucre(v):
    if v is HUCRE_BOS:
        return None
    return BOS_HUCRE if v is None or v == "" else v


def _ekran_satirlari(t: EkranTablosu):
    for r in t.satirlar:
        yield [_ekran_hucre(f(r)) for _, _, _, f in t.sutunlar]


def _ekran_sutunlari(t: EkranTablosu) -> List[Column]:
    return [(b, tur, g) for b, tur, g, _ in t.sutunlar]


def satir_anahtari(*parcalar) -> str:
    """Ekran tablosu satır anahtarı: parçalar `|` ile; boş (None) parça boş metin. Ekran `ui/tabloKurali.satirAnahtari`
    ile AYNI biçim (sayı kimlik `str`, metin olduğu gibi)."""
    return "|".join("" if p is None else str(p) for p in parcalar)


SATIR_SUZ_EN_COK = 5000


def ekran_satir_suzgeci(request: Request, t: EkranTablosu, onek: str = "") -> Tuple[EkranTablosu, List[str]]:
    """Ekrandaki tablo filtresi (istemci tarafı — tam veri ekranda) Excel'e: `satir_suz=dahil` + tekrarlı `satir=<anahtar>`
    → yalnız bu anahtarlı satırlar (ekrandaki filtreli satırlar = Excel satırları). `filtre=<okunuş>` Dayanak notuna
    yazılır. Anahtarı tanımlı olmayan tabloda parametre 400 (sessizce tüm tablo verilmez).
    `onek`: ek sayfanın kendi filtresi (ör. Fiyat açık listesi `liste_satir_suz` / `liste_satir` / `liste_filtre`)."""
    q = request.query_params
    mod = q.get(f"{onek}satir_suz")
    if mod is None:
        return t, []
    if mod != "dahil":
        raise HTTPException(400, f"{onek}satir_suz yalnız 'dahil' olabilir")
    if t.anahtar is None:
        raise HTTPException(400, "bu tablo ekran filtresiyle dışa aktarılamaz")
    secili = q.getlist(f"{onek}satir")
    if len(secili) > SATIR_SUZ_EN_COK:
        raise HTTPException(400, f"en çok {SATIR_SUZ_EN_COK} satır")
    kume = set(secili)
    tum = list(t.satirlar)
    kalan = [r for r in tum if t.anahtar(r) in kume]
    okunus = [f for f in q.getlist(f"{onek}filtre") if isinstance(f, str)][:30]
    notlar = [f"Tablo filtresi (ekranda): {len(kalan)} / {len(tum)} satır — ekrandaki filtreli satırlar"
              + (": " + " · ".join(okunus) if okunus else "")]
    return replace(t, satirlar=kalan), notlar


def ekran_dosya_adi(ekran: str, sekme: Optional[str] = None) -> str:
    """Dosya adı = ekran + (açık) sekme + tarih: `risk-gecikmis-2026-10-01.xlsx` (ASCII anahtarlar)."""
    return "-".join([ekran] + ([sekme] if sekme else []) + [date.today().isoformat()]) + ".xlsx"


def kisa_ekran_tablolari(ana: EkranTablosu, ekler: Sequence[EkranTablosu]
                        ) -> Tuple[EkranTablosu, List[EkranTablosu], Tuple[str, List[Column], List[list]]]:
    """Tur 65-A (Tur 63-E kuralı tüm ekran Excel'lerine): ana + ek kart tablolarının başlıkları kısa (`kisa_basliklar`,
    tablo içi çakışma kuralı aynı), tam ad TEK "Açıklamalar" sayfasında. Dosya genelinde bir kısa başlık tek tam ada
    karşılık gelir: kısa, başka sayfada başka bir tam ada düşüyor ya da başka bir sütunun TAM başlığına eşitse o sütun
    tam başlığını korur (Açıklamalar'da belirsiz satır olmaz). Dönüş: (ana, ekler, Açıklamalar sayfası)."""
    kisa_tam: Dict[str, str] = {}
    ac: List[dict] = []
    # dosyadaki TÜM tam başlıklar: kısa, başka bir sütunun tam başlığına eşitse kullanılmaz (kisa_basliklar tablo içi
    # kuralının dosya geneli — okuyucu Açıklamalar'ı tek sözlük olarak kullanır)
    tamlar = {str(s[0] or "").casefold() for t in (ana, *ekler) for s in t.sutunlar}

    def kisalt(t: EkranTablosu) -> EkranTablosu:
        cols, _ = kisa_basliklar(_ekran_sutunlari(t))
        yeni = []
        for (k, _tur, _gen), s in zip(cols, t.sutunlar):
            tam = str(s[0] or "")
            if k != tam and (k.casefold() in tamlar or kisa_tam.setdefault(k.casefold(), tam) != tam):
                k = tam
            yeni.append((k, *s[1:]) if k != tam else s)
            ac.append({"kisa": k, "ad": tam})
        return replace(t, sutunlar=yeni)
    ana = kisalt(ana)
    ekler = [kisalt(t) for t in ekler]
    return ana, ekler, aciklamalar_sayfasi(ac)


def ekran_tablosu_xlsx(request: Request, user: dict, *, ekran: str, baslik: str, tablo: EkranTablosu,
                       suzgec: dict, sekme: Optional[str] = None, notlar: Sequence[str] = (),
                       ek_tablolar: Sequence[EkranTablosu] = (),
                       ek_sayfalar: Sequence[Tuple[str, List[Column], Iterable]] = (),
                       kisa_baslik: bool = False) -> Response:
    """ORTAK YARDIMCI: ekran tablosu (+ panoda ek kart tabloları) → xlsx yanıtı (Dayanak + veri sayfaları, denetim kaydı).
    `suzgec`: ekrandaki süzgeç (yıl/firma/sekme…) — alan süzgeci ve veri yetkisi notu otomatik eklenir.
    `ek_sayfalar`: hazır (ad, sütunlar, satırlar) sayfaları — ör. "Açıklamalar" (Tur 63-G).
    `kisa_baslik` (63-K B3; Tur 65-A tüm ekran Excel'leri): ana tablo VE ek kart tablolarının başlığı kısa, tam başlık
    "Açıklamalar"da (`kisa_ekran_tablolari`). Başlığı VERİ değeri olan tablo (Keşfet pivotu, teklif karşılaştırmasının
    tedarikçi sütunları) kısaltılmaz."""
    tablo, filtre_notu = ekran_satir_suzgeci(request, tablo)
    tesis_hucre = TesisHucre()
    tablo, ek_tablolar = tesis_hucre.tablo(tablo), [tesis_hucre.tablo(t) for t in ek_tablolar]
    if kisa_baslik:
        tablo, ek_tablolar, ac = kisa_ekran_tablolari(tablo, ek_tablolar)
        if ac[2]:
            ek_sayfalar = [*ek_sayfalar, ac]
    tum_notlar = filtre_notu + list(notlar) + list(tablo.notlar)
    for t in ek_tablolar:
        tum_notlar += [f"{t.sayfa}: {n}" for n in t.notlar]
    tum_notlar.append(BOS_HUCRE_NOTU)
    content = _build(
        baslik, tablo.sayfa, _ekran_sutunlari(tablo), _ekran_satirlari(tablo),
        {**suzgec, **alan_suzgec_ozeti()}, tum_notlar,
        [(t.sayfa, _ekran_sutunlari(t), _ekran_satirlari(t)) for t in ek_tablolar] + list(ek_sayfalar),
    )
    return _xlsx(content, ekran_dosya_adi(ekran, sekme), request, user)


def _kur_yok_notu(ne: str, n) -> Optional[str]:
    """Tur 5 A kuralı: kur yok kayıt TL toplamına girmez, sayısı yazılır (metin icgoru._eksik_not)."""
    from app.services.analytics.icgoru import _eksik_not
    return f"{ne}{_eksik_not(int(n))}" if n else None


def _azalan(rows, anahtar):
    """DataTable sıralaması: değer azalan, boş (null) sonda, eşitlerde API sırası korunur."""
    return sorted(rows, key=lambda r: (anahtar(r) is None, -(anahtar(r) or 0)))


def _artan(rows, anahtar):
    return sorted(rows, key=lambda r: (anahtar(r) is None, anahtar(r) or 0))


def _mn(v):
    """Ekranın "Mn TRY" ölçeği (görüntü ölçeği; hesap değil)."""
    return None if v is None else v / 1e6


def _g(k):
    return lambda r: r.get(k)


def _not(xs, kosul, metin):
    if kosul:
        xs.append(metin)


# ── Risk ──────────────────────────────────────────────────────────────────────────────────────────────────
RISK_SEKMELERI = ("tek", "gecikmis", "faturasiz", "onay", "gecikmis_kalem", "yogunlasma", "dovizli_taahhut",
                  "kilit_kisi", "oynak_tek_kaynak")
_RISK_SEKME_ADI = {"tek": "Tek kaynak", "gecikmis": "Gecikmiş", "faturasiz": "Faturası gelmemiş",
                   "onay": "Onay kaydı boş", "gecikmis_kalem": "Gecikmiş açık kalem", "yogunlasma": "Yoğunlaşma",
                   "dovizli_taahhut": "Dövizli taahhüt", "kilit_kisi": "Kilit kişi",
                   "oynak_tek_kaynak": "Oynak tek kaynak"}
_TUM = 10 ** 9      # ekran "sonrakini yükle" ile sayfalar; Excel tablonun TAMAMI (aynı fonksiyon, tek sayfa)


def _teslim_metni(s):
    """Gecikmiş açık kalem "Teslim durumu" hücresi (ekran gecikmisKalem.teslimMetni ile aynı metin)."""
    t = s.get("delivery_status")
    if t == "Kısmen":
        a, m = s.get("received_qty"), s.get("quantity")
        return f"Kısmi · {M.tr_sayi(a, 0)} / {M.tr_sayi(m, 0)}" if a is not None and m is not None else "Kısmi"
    return t if t and t != "Hiç" else "Teslim edilmedi"


def _gk_tutar(s):
    v = s.get("acik_tutar_try")
    return v if v is not None else ("kur yok" if s.get("kur_yok") else "tutar yok")


def _risk_tablosu(sekme, year, company_id, supplier_id, firma_id, user) -> Tuple[EkranTablosu, List[str]]:
    from app.routers import analytics as AN
    from app.routers import analiz_ekranlari as AE
    ad = _RISK_SEKME_ADI[sekme]
    if sekme in ("tek", "gecikmis", "faturasiz"):
        r = AN.risk_analysis(year, company_id, limit=_TUM, offset=0)
        b = r.get("basis") or {}
        notlar = ["Para: " + str(b.get("kur_kurali") or KUR_KURALI)]
        anahtar = {"tek": "single_source_products", "gecikmis": "old_pending_orders",
                   "faturasiz": "late_invoice_suppliers"}[sekme]
        bb = b.get(anahtar) or {}
        _not(notlar, bb.get("tanim"), f"Tanım: {bb.get('tanim')}")
        if sekme == "tek":
            t = EkranTablosu(ad, [("Ürün / hizmet", "text", 40, _g("product_name")),
                                  ("Tek tedarikçi", "text", 36, _g("supplier_name")),
                                  ("Maruz kalan harcama", "money", 20, _g("total_spend"))], r[anahtar])
        elif sekme == "gecikmis":
            _not(notlar, bb.get("reference_date"), f"Gün veri tarihine göre ({bb.get('reference_date')}).")
            t = EkranTablosu(ad, [("Sipariş", "text", 16, _g("order_no")), ("Tedarikçi", "text", 36, _g("supplier_name")),
                                  ("Onay", "date", 12, _g("approval_date")), ("Açık gün", "int", 10, _g("age_days")),
                                  ("Açık tutar", "money", 18, _g("total_spend"))],
                             _azalan(r[anahtar], _g("total_spend")))   # ekran: Açık tutar azalan
        else:
            _not(notlar, bb.get("missing_rate"), _kur_yok_notu("Açık tutar", bb.get("missing_rate")))
            t = EkranTablosu(ad, [("Tedarikçi", "text", 40, _g("supplier_name")), ("Kalem", "int", 10, _g("count")),
                                  ("Açık tutar", "money", 18, _g("total_amount"))], r[anahtar])
        return t, notlar
    if sekme == "onay":
        on = AN.surec_uyum(year, company_id).get("onaysiz") or {}
        notlar = [f"Eşik: {on.get('esik_metin') or BOS_HUCRE}", "Onay kaydı boş, onaysız demek değildir."]
        kur_yok = (on.get("basis") or {}).get("kur_yok_siparis")
        _not(notlar, kur_yok, f"Kur yok {kur_yok} sipariş değerlendirilemedi.")
        return EkranTablosu(ad, [("Sipariş", "text", 16, _g("order_no")), ("Tedarikçi", "text", 36, _g("supplier_name")),
                                 ("Firma", "text", 28, _g("company_name")), ("Tutar", "money", 18, _g("tutar_try"))],
                            on.get("rows") or []), notlar
    if sekme == "gecikmis_kalem":
        conn = get_db()
        try:
            g = AE.gecikmis_kalem(conn, year, company_id, supplier_id, firma_id, _TUM, 0)
        finally:
            conn.close()
        notlar = []
        _not(notlar, g.get("kural"), f"Tanım: {g.get('kural')}")
        _not(notlar, g.get("tutar_kurali"), f"Tutar: {g.get('tutar_kurali')}")
        _not(notlar, g.get("durum") == "kilitli", "Termin (söz verilen teslim tarihi) yüklenmedi: gecikmiş kalem "
                                                  "hesaplanamaz — boş tablo \"gecikme yok\" demek değildir.")
        _not(notlar, g.get("kur_yok"), _kur_yok_notu("Açık tutar", g.get("kur_yok")))
        _not(notlar, supplier_id is not None or firma_id is not None,
             f"Sekme süzgeci: tedarikçi_id={supplier_id or '—'}, firma_id={firma_id or '—'}")
        return EkranTablosu(ad, [("Sipariş", "text", 16, _g("order_no")), ("Tedarikçi", "text", 32, _g("supplier_name")),
                                 ("Kalem", "text", 36, _g("product_name")), ("Termin", "date", 12, _g("promised_date")),
                                 ("Gecikme", "int", 10, _g("gecikme_gun")), ("Tutar (TL)", "money", 16, _gk_tutar),
                                 ("Teslim durumu", "text", 22, _teslim_metni), ("Firma", "text", 24, _g("company_name"))],
                            g.get("satirlar") or []), notlar
    # yapısal türler (sayaca girmez) — ekranla aynı: /api/analiz/risk-turleri (seçimde süzgeçsiz)
    conn = get_db()
    try:
        y, c = secimde_suzgecsiz(year, company_id)
        rt = AE.risk_turleri(conn, y, c, admin=yonetici_mi(user))
    finally:
        conn.close()
    tur = (rt.get("turler") or {}).get(sekme) or {}
    notlar = []
    _not(notlar, tur.get("kural"), f"Kural: {tur.get('kural')}")
    notlar.append("Yapısal gösterge — Risk sayacına girmez; türler toplanmaz.")
    if sekme == "yogunlasma":
        return EkranTablosu(ad, [("Kategori", "text", 28, _g("grup")), ("Firma", "text", 28, _g("company_name")),
                                 ("HHI", "tam", 10, _g("hhi")), ("Baskın tedarikçi", "text", 32, _g("baskin_tedarikci")),
                                 ("Payı", "pct", 10, _g("en_buyuk_pay_pct")), ("Tedarikçi", "int", 10, _g("tedarikci")),
                                 ("Harcama", "money", 18, _g("harcama_try"))], tur.get("satirlar") or []), notlar
    if sekme == "dovizli_taahhut":
        return EkranTablosu(ad, [("Para birimi", "text", 12, _g("currency")),
                                 ("Tutar (kendi para biriminde)", "money", 22, _g("tutar")),
                                 ("TL karşılığı", "money", 18, _g("tutar_try")), ("Kur yok", "int", 10, _g("kur_yok")),
                                 ("Sipariş", "int", 10, _g("siparis"))], tur.get("para_birimleri") or []), notlar
    if sekme == "kilit_kisi":
        return EkranTablosu(ad, [("Firma · kategori", "text", 40,
                                  lambda r: f"{r.get('company_name') or '—'} · {r.get('grup') or '—'}"),
                                 ("Rol", "text", 14, lambda r: "onaylayan" if r.get("rol") == "onaylayan" else "talep eden"),
                                 ("Pay", "pct", 10, _g("pay_pct")), ("Sipariş", "int", 10, _g("siparis")),
                                 ("Kişi", "text", 24, lambda r: r.get("kisi") or "yalnız yönetici")],
                            tur.get("satirlar") or []), notlar
    return EkranTablosu(ad, [("Ürün", "text", 40, _g("product_name")), ("Tek tedarikçi", "text", 32, _g("supplier_name")),
                             ("Oynaklık", "pct", 12, _g("cv_pct")), ("Alım", "int", 10, _g("alim"))],
                        tur.get("satirlar") or []), notlar


# Ekran tablosu filtresi (G2): sekme → satır anahtarı (RiskPage `riskSatirAnahtari` ile aynı)
_RISK_ANAHTAR = {
    "tek": lambda r: satir_anahtari(r.get("product_id") if r.get("product_id") is not None else r.get("product_name")),
    "gecikmis": lambda r: satir_anahtari(r.get("order_id")),
    "faturasiz": lambda r: satir_anahtari(r.get("supplier_id") if r.get("supplier_id") is not None
                                          else r.get("supplier_name")),
    "onay": lambda r: satir_anahtari(r.get("order_id")),
    "gecikmis_kalem": lambda r: satir_anahtari(r.get("item_id")),
    "yogunlasma": lambda r: satir_anahtari(r.get("company_id"), r.get("grup")),
    "dovizli_taahhut": lambda r: satir_anahtari(r.get("currency")),
    "kilit_kisi": lambda r: satir_anahtari(r.get("company_name"), r.get("grup"),
                                           "onaylayan" if r.get("rol") == "onaylayan" else "talep eden"),
    "oynak_tek_kaynak": lambda r: satir_anahtari(r.get("product_id")),
}


@router.get("/risk.xlsx")
def export_risk(
    sekme: str = Query("tek", description="Risk ekranının AÇIK sekmesi: " + ", ".join(RISK_SEKMELERI)
                       + " (Kilitli sekmesinde tablo yok → 400)"),
    year: Optional[int] = None,
    company_id: Optional[int] = None,
    supplier_id: Optional[int] = Query(None, description="Gecikmiş açık kalem sekme süzgeci: tedarikçi"),
    firma_id: Optional[int] = Query(None, description="Gecikmiş açık kalem sekme süzgeci: firma"),
    request: Request = None,
    user: dict = Depends(get_current_user),
):
    """Risk › açık sekmenin tablosu → Excel (Tur 19A1): ekrandaki sütunlar ve sıra; satırlar ekranın uçlarıyla aynı
    fonksiyondan (`/api/analytics/risk`, `/uyum`, `/api/analiz/gecikmis-kalem`, `/risk-turleri`), tablonun tamamı."""
    if sekme not in RISK_SEKMELERI:
        raise HTTPException(400, "Bu sekmede dışa aktarılacak tablo yok")
    tablo, notlar = _risk_tablosu(sekme, year, company_id, supplier_id, firma_id, user)
    tablo.anahtar = _RISK_ANAHTAR.get(sekme)
    return ekran_tablosu_xlsx(request, user, ekran="risk", sekme=sekme, baslik=f"Risk › {tablo.sayfa}", tablo=tablo,
                              suzgec={"yıl": year, "firma_id": company_id, "sekme": tablo.sayfa}, notlar=notlar,
                              kisa_baslik=True)


# ── Süreç ve uyum (pano: kart tabloları ayrı sayfa) ──────────────────────────────────────────────────────────
def _mn_tutar(r):
    return _mn(r.get("tutar_try"))


def _adim(r):
    return f"{M.tr_sayi(r.get('gercek_adim'), 0)} / {M.tr_sayi(r.get('yer_tutucu_adim'), 0)}"


def _parcalar(r):
    return " + ".join(M.tr_sayi(_mn(p), 2) for p in r.get("parcalar_try") or []) or None


def _tr_tutar(v):
    return M.tr_sayi(v, 0 if float(v).is_integer() else 2)


@router.get("/teklif-karsilastirma/{order_id}.xlsx")
def export_teklif_karsilastirma(order_id: int, request: Request = None,
                                user: dict = Depends(get_current_user)):
    """Sipariş çekmecesi › Teklifler › karşılaştırma pop-up'ı → Excel (Tur 30-B, Mesaj 20). Kaynak ucu
    /api/orders/{id}/teklif-karsilastirma (AYNI fonksiyon, aynı sıra, aynı TL karşılığı; Excel yeniden hesaplamaz).
    Yetkisiz/olmayan sipariş 404 (uçla aynı)."""
    from app.routers.orders import get_teklif_karsilastirma
    d = get_teklif_karsilastirma(order_id)
    if "kapsam_disi" in d:
        # sütun kuralı teklifleri gizliyor: boş tablo + neden (yokluk iddiası yok; ekran da "yetkinizin dışında" der)
        bos = EkranTablosu("Kalemler", [("Durum", "text", 60, _g("durum"))], [],
                           ["Teklif kayıtları veri yetkinizin dışında (sütun kuralı)."])
        return ekran_tablosu_xlsx(request, user, ekran="teklif-karsilastirma", sekme=str(int(order_id)),
                                  baslik="Teklif karşılaştırması", tablo=bos, suzgec={})
    cols, tum_yerel = d["sutunlar"], d["tum_yerel"]
    kalem_sut: List[EkranSutun] = [
        ("No", "int", 6, _g("no")), ("Kalem", "text", 36, _g("kalem")), ("Miktar", "auto", 12, _g("miktar")),
        ("Birim", "text", 8, _g("birim")), ("Son alım birim fiyat", "auto", 14, _g("son_fiyat")),
        ("Son alım para birimi", "text", 10, _g("son_pb")), ("Son alım miktarı", "auto", 12, _g("son_miktar")),
        ("Son alım tarihi", "date", 12, _g("son_tarih")), ("İstenen termin", "date", 12, _g("istenen_termin")),
    ]
    tutar_adi = "Tutar" if tum_yerel else "Tutar · TL"
    for c in cols:
        a, ad = c["anahtar"], c["tedarikci"] or "—"
        kalem_sut += [(f"{ad} · Birim fiyat", "auto", 14, _g(f"{a}|fiyat")),
                      (f"{ad} · Para birimi", "text", 8, _g(f"{a}|pb"))]
        if not tum_yerel:
            kalem_sut.append((f"{ad} · TL karşılığı", "auto", 14, _g(f"{a}|tl")))
        kalem_sut.append((f"{ad} · {tutar_adi}", "auto", 16, _g(f"{a}|tutar")))
    satirlar = []
    for s in d["satirlar"]:
        sa = s.get("son_alim") or {}
        r = {"no": s["no"], "kalem": s["kalem"], "miktar": s["miktar"], "birim": s["birim"],
             "son_fiyat": sa.get("birim_fiyat"), "son_pb": sa.get("para_birimi"), "son_miktar": sa.get("miktar"),
             "son_tarih": sa.get("tarih"), "istenen_termin": s["istenen_termin"]}
        for c in cols:
            h = s["hucreler"].get(c["anahtar"])
            a = c["anahtar"]
            if h is None:
                r[f"{a}|fiyat"] = "teklif yok"
                continue
            r[f"{a}|fiyat"], r[f"{a}|pb"], r[f"{a}|tl"] = h["birim_fiyat"], h["para_birimi"], h["tl_birim"]
            r[f"{a}|tutar"] = h["tl_tutar"]
        satirlar.append(r)
    durum_adi = {"yok": "kur yok", "supheli": "kur şüpheli"}
    toplam = {"kalem": "Toplam" if tum_yerel else "Toplam · TL karşılığı"}
    verilen = {"kalem": "Teklif verilen kalem"}
    secilen = {"kalem": "Seçilene göre (TL)"}
    for c in cols:
        a = c["anahtar"]
        if c["kur_durumu"] != "gecerli":
            toplam[f"{a}|tutar"] = (f"{durum_adi[c['kur_durumu']]} · {_tr_tutar(c['toplam'])} {c['para_birimi']}"
                                    if c["toplam"] is not None else durum_adi[c["kur_durumu"]])
        else:
            toplam[f"{a}|tutar"] = c["toplam_tl"]
        verilen[f"{a}|fiyat"] = f"{c['teklif_verilen_kalem']} / {d['kalem_sayisi']}"
        secilen[f"{a}|tutar"] = ("siparişte seçilen" if c["secilen"] else c["secilene_gore"])
        if c["secilene_gore"] is not None:
            secilen[f"{a}|fiyat"] = f"{c['secilene_gore_kalem']} kalemde"
    satirlar += [toplam, verilen, secilen]
    ozet = EkranTablosu("Tedarikçi özeti", [
        ("Tedarikçi", "text", 36, _g("tedarikci")), ("Para birimi", "text", 10, _g("para_birimi")),
        ("Kur", "auto", 10, _g("kur")), ("Kur durumu", "text", 12, lambda c: durum_adi.get(c["kur_durumu"], "geçerli")),
        ("Siparişte seçilen", "text", 10, lambda c: "evet" if c["secilen"] else ""),
        ("Toplam (kendi para biriminde)", "auto", 16, _g("toplam")), ("Toplam · TL", "auto", 16, _g("toplam_tl")),
        ("Seçilene göre · TL", "auto", 16, _g("secilene_gore")), ("Seçilene göre · kalem", "auto", 10,
                                                                     _g("secilene_gore_kalem")),
        ("En düşük olduğu kalem", "int", 10, _g("en_dusuk_kalem")),
        ("Teklif verilen kalem", "int", 10, _g("teklif_verilen_kalem")), ("Eksik kalem", "int", 10, _g("eksik_kalem")),
        # ekrandaki ile aynı: "uyan / termini bilinen kalem" (teklif tarihi + teslim günü); bilinmiyorsa boş = veri yok
        ("Termine uyan", "text", 10, lambda c: (None if c["termine_uyan"] is None
                                                else f"{c['termine_uyan']} / {c['termin_bilinen']}")),
        ("Ödeme vadesi", "auto", 10, _g("odeme_vadesi")),
    ], cols)
    k = d["basis"]["kural"]
    tablo = EkranTablosu("Kalemler", kalem_sut, satirlar,
                         [k["tl_karsiligi"], k["secilene_gore"], k["en_dusuk"], k["kur"], k["eslesme"], k["termin"]])
    return ekran_tablosu_xlsx(request, user, ekran="teklif-karsilastirma", sekme=str(int(order_id)),
                              baslik=f"Teklif karşılaştırması › Sipariş {d['siparis']['siparis_no'] or ''}",
                              tablo=tablo, suzgec={"sipariş": d["siparis"]["siparis_no"]}, ek_tablolar=[ozet])


@router.get("/uyum.xlsx")
def export_uyum(year: Optional[int] = None, company_id: Optional[int] = None, request: Request = None,
                user: dict = Depends(get_current_user)):
    """Süreç ve uyum → Excel (Tur 19A1): ana sayfa "Onay kaydı boş" tablosu; ekrandaki diğer kart tabloları (yer tutucu,
    bantlar, bölünmüş, onay hızı, talep eden) ayrı sayfalar. Kaynak `/api/analytics/uyum` (aynı fonksiyon)."""
    from app.routers import analytics as AN
    u = AN.surec_uyum(year, company_id)
    on, yt, bo = u.get("onaysiz") or {}, u.get("yer_tutucu") or {}, u.get("bolunmus") or {}
    bt, oh, te = u.get("bantlar") or {}, u.get("onay_hizi") or {}, u.get("talep_eden") or {}
    sip, ted, firma = (("Sipariş", "text", 16, _g("order_no")), ("Tedarikçi", "text", 32, _g("supplier_name")),
                       ("Firma", "text", 28, _g("company_name")))
    notlar = ["Tutarlar KDV hariç, TRY (kur çevrimli; kursuz sipariş hariç). Mn TRY = milyon TRY.",
              "İşaret yargı değildir: onay kaydı boş, onaysız demek değildir."]
    for ne, n in (("Bantlar", (bt.get("basis") or {}).get("kur_yok_siparis")),
                  ("Onay kaydı boş", (on.get("basis") or {}).get("kur_yok_siparis"))):
        _not(notlar, n, f"{ne}: kur yok {n} sipariş — tutara girmedi.")
    ana = EkranTablosu("Onay kaydı boş", [sip, ted, firma, ("Mn TRY", "money", 12, _mn_tutar)], on.get("rows") or [],
                       [f"Eşik: {on.get('esik_metin') or BOS_HUCRE} · sıra tutara göre"],
                       anahtar=lambda r: satir_anahtari(r.get("order_id")))      # ekran tablo filtresi (G2)
    bant_kilit = bt.get("status") == "kilitli"
    bant_satir = list(bt.get("rows") or []) + ([{**bt["toplam"], "label": "Toplam"}] if bt.get("toplam") else [])
    bant = EkranTablosu("Teklifsiz bantlar", [
        ("bant", "text", 16, _g("label")), ("sipariş", "int", 10, _g("siparis")),
        ("bant harcaması (Mn TRY)", "money", 18, lambda r: _mn(r.get("harcama_try"))),
        ("teklifsiz (Mn TRY)", "money", 16, lambda r: _mn(r.get("teklifsiz_try"))),
        ("teklifsiz payı", "pct", 12, _g("teklifsiz_pct"))],
        [] if bant_kilit else bant_satir,
        [f"Kilitli: {bt.get('reason') or 'teklif dökümü yok'} — teklif verisi olmadan “teklifsiz” denmez."]
        if bant_kilit else [])
    yer = EkranTablosu("Yer tutucu onay", [sip, firma, ("Adım (gerçek / yer tutucu)", "text", 22, _adim),
                                           ("Mn TRY", "money", 12, _mn_tutar)], yt.get("rows") or [])
    bol_kilit = bo.get("status") == "kilitli"
    bol = EkranTablosu("Bölünmüş sipariş", [
        ("Tedarikçi", "text", 32, _g("supplier_name")), ("Firma", "text", 28, _g("company_name")),
        ("Gün", "date", 12, _g("gun")), ("Parçalar (Mn TRY)", "text", 28, _parcalar),
        ("Toplam (Mn TRY)", "money", 16, lambda r: _mn(r.get("toplam_try")))],
        [] if bol_kilit else bo.get("rows") or [],
        [f"Kilitli: {bo.get('reason') or 'onay sınırı ayarlanmamış'} — sınır olmadan bölünme iddia edilmez."]
        if bol_kilit else [])
    az = len(oh.get("az_ornek") or [])
    hiz = EkranTablosu("Onay hızı", [("onaylayan", "text", 36, _g("etiket")), ("medyan gün", "num", 12, _g("medyan_gun")),
                                     ("sipariş", "int", 10, _g("siparis"))], oh.get("rows") or [],
                       [f"az örnek ({az} onaylayan) sıralamaya girmez"] if az else [])
    bos = (te.get("basis") or {}).get("bos_alan_siparis")
    tal = EkranTablosu("Talep eden", [("talep eden", "text", 36, _g("etiket")), ("sipariş", "int", 10, _g("siparis")),
                                      ("harcama (TRY)", "money", 18, _g("harcama_try"))], te.get("rows") or [],
                       [f"talep eden alanı boş: {bos} sipariş (ayrı sayılır)"] if bos else [])
    return ekran_tablosu_xlsx(request, user, ekran="uyum", baslik="Süreç ve uyum", tablo=ana,
                              suzgec={"yıl": year, "firma_id": company_id}, notlar=notlar,
                              ek_tablolar=[yer, bant, bol, hiz, tal],
                              kisa_baslik=True)  # Tur 65-A: kısa başlık + Açıklamalar


# ── Performans ────────────────────────────────────────────────────────────────────────────────────────────
_KARNE_BOYUT = (("otif_pct", "Tam teslim"), ("invoice_pct", "Fatura"), ("price_stability", "Fiyat istikrarı"),
                ("speed_score", "Hız"), ("trend_score", "Eğilim"))   # ekran satinalma/veri.ts KARNE_BOYUT sırası


def _alti_ay(r):
    xs = [m for m in r.get("otif_6m") or [] if isinstance(m.get("month"), str)]
    return "; ".join(f"{m['month']} {BOS_HUCRE if m.get('otif_pct') is None else M.tr_sayi(m['otif_pct'], 1) + '%'}"
                     for m in xs) or None


def _analiz_kilidi(year, company_id):
    """Ekranın AnalysisLock kuralı (satinalma/kapsam.tsx): `/api/capabilities` analizi 'kapali' ise kart çizilmez →
    Excel'de de o tablo boş + kilit notu (ekranda görünmeyen tablo inmez). Dönüş: anahtar → not (yalnız kapalılar)."""
    from app.routers.capabilities import get_capabilities
    out = {}
    for a in get_capabilities(year, company_id).get("analyses") or []:
        if a.get("status") == "kapali":
            alan = next((r for r in a.get("requires") or [] if r.get("status") == "kapali"), None)
            out[a.get("key")] = (f"Kilitli: {(alan or {}).get('label') or 'gereken'} sütunu gerekli — ekranda tablo "
                                 "çizilmez; boş sayfa “değer yok” demek değildir.")
    return out


@router.get("/performans.xlsx")
def export_performans(
    year: Optional[int] = None,
    company_id: Optional[int] = None,
    min_kalem: int = Query(0, ge=0, description="Karne kapsamı: ekrandaki '≥N kalem' seçimi (0 = Tümü)"),
    onceki: bool = Query(False, description="Ekran 'Önceki' sütununu gösteriyorsa (yıl seçili, aynı aylar) 1"),
    request: Request = None,
    user: dict = Depends(get_current_user),
):
    """Performans → Excel (Tur 19A1): ana sayfa Tedarikçi karnesi (ekrandaki kapsam ve sıra: Tam teslim artan);
    ek sayfalar Firmaya göre tam teslim ve Teslim süresi dağılımı. Kaynak ekranın uçları (aynı fonksiyonlar)."""
    from app.routers import analytics as AN
    kilit = _analiz_kilidi(year, company_id)
    kart = [] if "otif" in kilit else AN.supplier_scorecard_all(Response(), year, company_id)
    onc = {}
    if onceki and year is not None:
        onc = {r.get("supplier_id"): r.get("otif_pct") for r in AN.supplier_scorecard_all(Response(), year - 1, company_id)}
    satir = [r for r in kart if not min_kalem or (r.get("total_items") is not None and r["total_items"] >= min_kalem)]
    sutun = [("Tedarikçi", "text", 36, _g("supplier_name"))]
    sutun += [(ad, "tam", 14 if k == "price_stability" else 12, _g(k)) for k, ad in _KARNE_BOYUT]
    sutun += [("Toplam", "tam", 10, _g("total_score")), ("6 ay OTIF", "text", 60, _alti_ay),
              ("Önceki", "pct", 10, (lambda r: onc.get(r.get("supplier_id"))) if onceki else (lambda r: "—")),
              ("Kalem", "int", 10, _g("total_items"))]
    karne = EkranTablosu("Tedarikçi karnesi", sutun, _artan(satir, _g("otif_pct")),
                         [f"Kapsam: en az {min_kalem} kalem" if min_kalem else "Kapsam: tümü",
                          "Önceki = geçen yılın aynı süzgeci" if onceki else "Önceki karşılaştırma yok (ekranda '—')"]
                         + ([kilit["otif"]] if "otif" in kilit else []))
    comps = [c for c in AN.list_companies(Response()) if company_id is None or c.get("id") == company_id]
    bd = AN.breakdown(dim="firma", measure="otif", dim2=None, limit=50, year=year, company_id=company_id)
    by = {r.get("key"): r for r in bd.get("rows") or [] if r.get("kind") == "deger"}
    firma = _azalan([{"ad": c.get("name") or c.get("code"), "otif": (by.get(c.get("id")) or {}).get("value"),
                      "n": (by.get(c.get("id")) or {}).get("n")} for c in comps], _g("otif"))
    firma_t = EkranTablosu("Firmaya göre tam teslim", [("Firma", "text", 32, _g("ad")),
                                                       ("Tam teslim", "pct", 12, _g("otif")),
                                                       ("Kalem", "int", 10, _g("n"))], [] if "otif" in kilit else firma,
                           [kilit["otif"]] if "otif" in kilit else
                           ["teslim durumu bilinen kalemi olmayan firmada OTIF hesaplanmadı (0 değil)"])
    lt = AN.lead_time(year, company_id)
    kova = EkranTablosu("Teslim süresi dağılımı", [("Kova (gün)", "text", 14, _g("label")),
                                                   ("Kalem", "int", 10, _g("count"))],
                        [] if "teslim_suresi" in kilit else (lt.get("histogram") or {}).get("order_to_stock") or [],
                        [kilit["teslim_suresi"]] if "teslim_suresi" in kilit else [])
    # T24A: Sipariş süreleri — ekranın kartıyla AYNI uç (firma göstergeleri → icgoru.siparis_sureleri)
    from app.routers.analiz_ekranlari import analiz_firma_gostergeleri
    sk = "siparis_sureleri" in kilit
    fg = {} if sk else analiz_firma_gostergeleri(year, company_id)
    kur = fg.get("kurallar") or {}

    def _sure(alan, parca):
        return lambda r: ((r.get("performans") or {}).get(alan) or {}).get(parca)
    sure_t = EkranTablosu("Sipariş süreleri", [
        ("Firma", "text", 32, lambda r: r.get("company_name") or r.get("company_code")),
        ("Talep → sipariş (medyan gün)", "num", 16, _sure("talep_siparis", "deger")),
        ("Talep → sipariş · sipariş", "int", 12, _sure("talep_siparis", "n")),
        ("Sipariş → onay (medyan gün)", "num", 16, _sure("siparis_onay", "deger")),
        ("Sipariş → onay · sipariş", "int", 12, _sure("siparis_onay", "n"))],
        [] if sk else fg.get("satirlar") or [],
        [kilit["siparis_sureleri"]] if sk else
        [f"Talep → sipariş: {kur.get('talep_siparis') or BOS_HUCRE}", f"Sipariş → onay: {kur.get('siparis_onay') or BOS_HUCRE}"])
    karne.anahtar = lambda r: satir_anahtari(r.get("supplier_id"))     # ekran tablo filtresi (G2)
    return ekran_tablosu_xlsx(request, user, ekran="performans", baslik="Performans", tablo=karne,
                              suzgec={"yıl": year, "firma_id": company_id}, ek_tablolar=[firma_t, kova, sure_t],
                              notlar=["Boyut puanları API'den aynen; boş = veri yok (varsayılan puan yok)."],
                              kisa_baslik=True)  # Tur 65-A: kısa başlık + Açıklamalar


# ── Mali İşler (Nakit ve vade) ────────────────────────────────────────────────────────────────────────────
def _pb_adi(c):
    return "TRY" if c == "TL" else c


def _doviz_try(r):
    return r.get("tutar_try") if r.get("tutar_try") is not None else "kur yok, hariç"


def _pesin_firma(r):
    return r.get("company") or f"Diğer {M.tr_sayi(r.get('firma'), 0)} firma"


@router.get("/mali-isler.xlsx")
def export_mali_isler(year: Optional[int] = None, company_id: Optional[int] = None, request: Request = None,
                      user: dict = Depends(get_current_user)):
    """Mali İşler (Nakit ve vade) → Excel (Tur 19A1): ekrandaki her kart tablosu ayrı sayfa (peşin/kart, vade, döviz,
    yaşlandırma, faturalı-teslimsiz). Kaynak `/api/analiz/nakit` (aynı fonksiyon); tutarlar KDV hariç, kur çevrimli TRY."""
    from app.routers import analiz_ekranlari as AE
    n = AE.analiz_nakit(year, company_id)
    pk, v, dv = n.get("pesin_kart") or {}, n.get("vade") or {}, n.get("doviz") or {}
    y, ft = n.get("yaslandirma") or {}, n.get("faturali_teslimsiz") or {}
    notlar = ["Tutarlar KDV hariç, kur çevrimli TRY; ödeme tarihi verisi yok."]
    for ne, k in (("Peşin/kart", pk.get("kur_yok")), ("Vade etkisi", v.get("kur_yok")), ("Döviz payı", dv.get("kur_yok")),
                  ("Yaşlandırma", y.get("kur_yok")), ("Faturalı teslimsiz", ft.get("kur_yok"))):
        _not(notlar, k, _kur_yok_notu(ne, k))
    # T27A: hariç kalan tutar kendi para biriminde (ekranla AYNI yardımcı metrikler.kur_yok_tutar; TL karşılığı yazılmaz)
    _not(notlar, dv.get("kur_yok_tutar"), f"Döviz payı: kur yok, toplama girmeyen tutar {M.kur_yok_metni(dv.get('kur_yok_tutar') or [])}.")
    notlar += [f"Kilitli: {k.get('neden')}" for k in n.get("kilitli") or [] if k.get("neden")]
    pesin_not = [f"grup peşin {M.tr_sayi(pk.get('grup_pesin_pct'), 1)}% · grup kart {M.tr_sayi(pk.get('grup_kart_pct'), 1)}%"]
    _not(pesin_not, pk.get("kural"), str(pk.get("kural")))
    pesin = EkranTablosu("Peşin ve kart", [
        ("Firma", "text", 32, _pesin_firma), ("Peşin", "pct", 10, _g("pesin_pct")), ("Kart", "pct", 10, _g("kart_pct")),
        ("Harcama (TRY)", "money", 18, _g("harcama_try"))],
        list(pk.get("satirlar") or []) + ([pk["diger"]] if pk.get("diger") else []), pesin_not)
    vade = EkranTablosu("Vade dağılımı", [("Tedarikçi", "text", 36, _g("supplier")), ("Firma", "text", 28, _g("company")),
                                          ("Vade (gün)", "num", 12, _g("gun"))],
                        [{"supplier": r.get("supplier"), "company": p.get("company"), "gun": p.get("gun"),
                          "tesis_kirilimi": p.get("tesis_kirilimi")}
                         for r in v.get("satirlar") or [] for p in r.get("noktalar") or [] if p.get("gun") is not None],
                        [f"işletme sermayesi etkisi ≈ {M.tr_sayi(v.get('etki_try'), 0)} TRY"] if v.get("etki_try") else [])
    doviz = EkranTablosu("Döviz payı", [
        ("Para birimi", "text", 12, lambda r: _pb_adi(r.get("currency"))), ("Kendi tutarı", "money", 18, _g("tutar")),
        ("TRY karşılığı", "money", 18, _doviz_try), ("Pay", "pct", 10, _g("pay_pct"))],
        dv.get("satirlar") or [], ["Tutarlar toplanmaz."])
    ty = y.get("tarih_yok") or {}
    kova_satir = [] if y.get("veri_yok") else list(y.get("kovalar") or []) + (
        [{**ty, "kova": "stok tarihi yok"}] if (ty.get("kalem") or 0) > 0 else [])
    yas = EkranTablosu("Yaşlandırma", [("Kova (gün)", "text", 16, _g("kova")), ("Kalem", "int", 10, _g("kalem")),
                                       ("Tutar (TRY)", "money", 18, _g("tutar_try"))], kova_satir,
                       [f"Veri tarihi {y.get('reference_date')}"] if y.get("reference_date") else [])
    ftp, ftd = ft.get("pesin") or {}, ft.get("vadeli_ya_da_bilinmeyen") or {}
    fts = EkranTablosu("Faturalandı teslim yok", [("Ödeme", "text", 24, _g("ad")), ("Kalem", "int", 10, _g("kalem")),
                                                  ("Tutar (TRY)", "money", 18, _g("tutar_try"))],
                       [] if ft.get("veri_yok") else [{"ad": "Peşin", **ftp}, {"ad": "Vadeli / bilinmeyen", **ftd}],
                       [str(ft["kural"])] if ft.get("kural") else [])
    return ekran_tablosu_xlsx(request, user, ekran="mali-isler", baslik="Mali İşler › Nakit ve vade", tablo=pesin,
                              suzgec={"yıl": year, "firma_id": company_id}, notlar=notlar,
                              ek_tablolar=[vade, doviz, yas, fts],
                              kisa_baslik=True)  # Tur 65-A: kısa başlık + Açıklamalar


# ── Harcama (Analizler › Harcama: Pareto/ABC · Kraljic · Paranın yolu) — Tur 19A2 ────────────────────────────
ABC_ESIKLERI_EKRAN = ("80/95", "70/90")      # ekrandaki "ABC eşikleri" seçimi (AnalizPage Thresholds)
_KRALJIC_BOLGE = {"strategic": "Stratejik", "leverage": "Kaldıraç", "bottleneck": "Darboğaz", "routine": "Rutin"}


def _abc_listeden(pareto: List[dict], toplam: float, gruplar: Optional[int], esik: str, tek: set):
    """Tur 20-D: ekranın `buildAbc`ı (AnalizPage.tsx) birebir — sunucu sınıf özeti yalnız 80/95 olduğundan 70/90
    sınıfları ekran gibi LİSTELENEN ürünlerden: harcaması > 0 olanlar azalan sırada, sınıf ürün girmeden önceki birikime
    göre; listede olmayan ürünler yalnız listelenenler B eşiğini aşmışsa C'ye eklenir. Pay paydası TÜM harcama.
    Dönen: (satırlar, listede olmayanın sınıfı biliniyor mu, listede olmayan ürün sayısı)."""
    a, b = (float(x) for x in esik.split("/"))
    sirali = sorted((r for r in pareto if (r.get("total_spend") or 0) > 0), key=lambda r: -r["total_spend"])
    sinif = {k: {"sinif": k, "products": 0, "spend": 0.0, "single_source_products": 0} for k in "ABC"}
    # kümülatif sınıflama TEK yardımcıdan (metrikler.kumulatif_sinifla — "öncesi kümülatif" kuralı, kümülatif detektörü)
    sonuc = M.kumulatif_sinifla([r["total_spend"] for r in sirali], toplam, ((a, "A"), (b, "B")), "C") or []
    birikim = sum(r["total_spend"] for r in sirali)
    for r, (sn, _once, _sonra) in zip(sirali, sonuc):
        s = sinif[sn]
        s["products"] += 1
        s["spend"] += r["total_spend"]
        s["single_source_products"] += r.get("product_id") in tek
    listede_yok = max(0, (gruplar if gruplar is not None else len(sirali)) - len(sirali))
    bilinen = listede_yok == 0 or birikim / toplam * 100 >= b
    if bilinen and listede_yok:
        sinif["C"]["products"] += listede_yok
        sinif["C"]["spend"] += max(0.0, toplam - birikim)
    # pay 4 basamağa yuvarlanır (ekran %0,1 gösterir; ham 27.777777… yetki detektörünün işaret taramasına takılıyordu)
    return [{**sinif[k], "pay": round(sinif[k]["spend"] / toplam * 100, 4)} for k in "ABC"], bilinen, listede_yok


def _liste_ve_dayanak(fn, *args):
    """Liste dönen analiz uçları dayanağı `X-Basis` başlığında verir (useApiGetWithBasis) — aynı fonksiyon, aynı dayanak."""
    r = Response()
    rows = fn(r, *args)
    return rows, json.loads(r.headers.get("X-Basis") or "{}")


@router.get("/harcama.xlsx")
def export_harcama(
    year: Optional[int] = None,
    company_id: Optional[int] = None,
    esik: str = Query("80/95", description="Ekrandaki ABC eşikleri: 80/95 | 70/90"),
    request: Request = None,
    user: dict = Depends(get_current_user),
):
    """Harcama (Analiz) → Excel (Tur 19A2): ana sayfa "Ürünler (harcamaya göre)" tablosu; ek sayfalar ABC sınıfları,
    Kraljic matrisi noktaları, Paranın yolu bağları. Kaynak ekranın uçları (`/api/analytics/pareto`, `/kraljic`,
    `/sankey`, tek kaynak = `/risk` limit 500) — aynı fonksiyonlar. Kilitli (AnalysisLock) kart → boş sayfa + not."""
    from app.routers import analytics as AN
    if esik not in ABC_ESIKLERI_EKRAN:
        raise HTTPException(400, "ABC eşiği 80/95 ya da 70/90 olmalı")
    kilit = _analiz_kilidi(year, company_id)
    pareto, pb = ([], {}) if "pareto_abc" in kilit else _liste_ve_dayanak(AN.pareto, year, company_id)
    rk = AN.risk_analysis(year, company_id, limit=500, offset=0)       # ekran: tek kaynak kümesi /risk limit 500
    tek = {r.get("product_id") for r in rk.get("single_source_products") or []} - {None}
    tanim = ((rk.get("basis") or {}).get("single_source_products") or {}).get("tanim")
    tek_metni = "Tek kaynak = Risk ekranının tanımı" + (f" ({tanim})" if tanim else "")

    def ted(r):
        n = r.get("supplier_count")
        return f"{M.tr_sayi(n, 0)} · tek kaynak" if n is not None and r.get("product_id") in tek else n

    urun_not = [kilit["pareto_abc"]] if "pareto_abc" in kilit else []
    _not(urun_not, (pb.get("truncated_groups") or 0) > 0,
         f"Sunucu yalnız en büyük {pb.get('returned')} ürünü verir; {pb.get('truncated_groups')} ürün listede yok.")
    _not(urun_not, pb.get("unknown_product_items"),
         f"{pb.get('unknown_product_items')} kalemde ürün kodu yok — tek “Bilinmeyen” satırında.")
    urunler = EkranTablosu("Ürünler", [("Ürün / hizmet", "text", 44, _g("product_name")),
                                       ("Tedarikçi", "auto", 20, ted), ("Harcama", "money", 18, _g("total_spend"))],
                           _azalan(pareto, _g("total_spend")), urun_not + [tek_metni + " (“· tek kaynak”)."])   # ekran: Harcama azalan
    cs, toplam = pb.get("class_summary") or {}, pb.get("spend_total")
    abc_not = [kilit["pareto_abc"]] if "pareto_abc" in kilit else []
    abc_satir = []
    if not abc_not:
        if esik != "80/95":
            if not toplam or toplam <= 0:
                abc_not.append("Toplam harcama yok — sınıf hesaplanmaz.")
            else:
                abc_satir, bilinen, listede_yok = _abc_listeden(pareto, toplam, pb.get("product_groups"), esik, tek)
                abc_not.append(f"Sunucunun tüm ürün özeti yalnız 80/95 eşiğinde; {esik} sınıfları listelenen "
                               f"{len(pareto)} üründen hesaplandı (ekrandakiyle aynı kural). {tek_metni}.")
                if listede_yok:
                    abc_not.append(f"{listede_yok} ürün listede yok; " + (
                        "listelenenler eşiği aştığı için C sınıfına eklendi." if bilinen else
                        "sınıfları bilinemez — C sınıfına eklenmedi (ekrandaki gibi)."))
        elif not cs or not toplam or toplam <= 0:
            abc_not.append("Toplam harcama ya da sunucu sınıf özeti yok — sınıf hesaplanmaz.")
        else:
            abc_satir = [{"sinif": k, **(cs.get(k) or {}), "pay": ((cs.get(k) or {}).get("spend") or 0) / toplam * 100}
                         for k in ("A", "B", "C")]
            abc_not.append(f"Sınıflar tüm {pb.get('class_summary_products')} üründen (sunucu özeti, 80/95). {tek_metni}.")
    abc = EkranTablosu("ABC sınıfları", [("Sınıf", "text", 8, _g("sinif")), ("Ürün", "int", 10, _g("products")),
                                         ("Harcama", "money", 18, _g("spend")), ("Pay", "pct", 10, _g("pay")),
                                         ("Tek kaynak", "int", 12, _g("single_source_products"))], abc_satir, abc_not)
    kr = [] if "kraljic" in kilit else [r for r in AN.kraljic(Response(), year, company_id)
                                        if r.get("spend_score") is not None and r.get("risk_score") is not None]
    kraljic = EkranTablosu("Kraljic matrisi", [
        ("Ürün / hizmet", "text", 44, _g("product_name")), ("Harcama", "money", 18, _g("total_spend")),
        ("Tedarikçi", "int", 10, _g("supplier_count")),
        ("Bölge", "text", 12, lambda r: _KRALJIC_BOLGE.get(r.get("quadrant"), r.get("quadrant"))),
        ("Tek kaynak (Risk tanımı)", "text", 14, lambda r: "evet" if r.get("product_id") in tek else "hayır")], kr,
        [kilit["kraljic"]] if "kraljic" in kilit else
        ["Tedarik riski yalnız tedarikçi sayısından: 100 − (tedarikçi sayısı − 1) × 20; Kraljic yalnız bölge verir."])
    yol = [r for r in AN.sankey(Response(), year, 10, 8, company_id) if (r.get("value") or 0) > 0]
    paranin = EkranTablosu("Paranın yolu", [("Firma", "text", 28, _g("company")), ("Kategori", "text", 28, _g("category")),
                                            ("Tedarikçi", "text", 32, _g("supplier")),
                                            ("Tutar (TRY)", "money", 18, _g("value"))], yol,
                           ["İlk 10 tedarikçi ve ilk 8 kategori ayrı; kalanlar “Diğer” (ekrandaki akış haritası)."])
    urunler.anahtar = lambda r: satir_anahtari(r.get("product_id"))   # ekran tablo filtresi (G2)
    return ekran_tablosu_xlsx(request, user, ekran="harcama", baslik="Harcama", tablo=urunler,
                              suzgec={"yıl": year, "firma_id": company_id, "ABC eşikleri": esik},
                              notlar=["Para: " + KUR_KURALI, "Yoğunlaşma tüm dönem harcamasına göre."],
                              ek_tablolar=[abc, kraljic, paranin],
                              kisa_baslik=True)  # Tur 65-A: kısa başlık + Açıklamalar


# ── Fiyat — Tur 19A2 ──────────────────────────────────────────────────────────────────────────────────────
def _sira(i):
    """Liste/dizi satırından i. öğe (yoksa None → "veri yok")."""
    return lambda xs: xs[i] if isinstance(xs, (list, tuple)) and i < len(xs) else None


FIYAT_LISTELERI = {"suphe": ("Birim-kayıt şüphesi kalemleri", "suphe"),
                   "anomali": ("Fiyat anomalisi kalemleri", "anomali")}


def _kalem_listesi(ad, f):
    return EkranTablosu(ad, [("Ürün", "text", 40, _g("product_name")), ("Firma", "text", 28, _g("company")),
                             ("Birim fiyat", "fiyat", 14, _g("unit_price")),
                             ("Para birimi", "text", 10, lambda r: _pb_adi(r.get("currency"))),
                             ("Medyan", "fiyat", 14, _g("medyan")), ("Oran", "num", 10, _g("oran"))],
                        f.get("liste") or [], [str(f["kural"])] if f.get("kural") else [],
                        anahtar=lambda r: satir_anahtari(r.get("item_id")))     # ekran rowKey = kalem kimliği


@router.get("/fiyat.xlsx")
def export_fiyat(
    year: Optional[int] = None,
    company_id: Optional[int] = None,
    liste: Optional[str] = Query(None, description="Anomaliler kartında AÇIK liste: suphe | anomali (kapalıysa boş)"),
    request: Request = None,
    user: dict = Depends(get_current_user),
):
    """Fiyat → Excel (Tur 19A2): ana sayfa Kardeş firma fiyat farkı; ek sayfalar Konsolidasyon fırsatı, Fiyat endeksi,
    İlk alıma göre değişim (ısı haritası) ve ekranda AÇIK anomali listesi. Kaynak `/api/analiz/fiyat` (aynı fonksiyon)."""
    from app.routers import analiz_ekranlari as AE
    if liste is not None and liste not in FIYAT_LISTELERI:
        raise HTTPException(400, "Liste suphe ya da anomali olmalı")
    f = AE.analiz_fiyat(year, company_id)
    kd, k, e, h = f.get("kardes") or {}, f.get("konsolidasyon") or {}, f.get("endeks") or {}, f.get("isi_haritasi") or {}
    p, b = f.get("onceki_alim") or {}, f.get("basis") or {}
    d = b.get("donem") or {}
    notlar = ["Karşılaştırma kuralı (ekranın tümü): aynı dönem, aynı ürün kodu, aynı para birimi; birim bilinmediği için "
              "aynı kod = aynı birim varsayılır."]
    _not(notlar, d.get("baslangic"), f"Dönem: {d.get('baslangic')} – {d.get('bitis') or '—'} ({d.get('ay')} ay)")
    _not(notlar, p.get("kural"), f"Son alıma göre pahalı: {p.get('kural')}")
    _not(notlar, p.get("kur_yok"), _kur_yok_notu("Son alıma göre pahalı", p.get("kur_yok")))
    _not(notlar, b.get("birim_bilinmeyen_kalem"), f"{b.get('birim_bilinmeyen_kalem')} kalemde ölçü birimi yok.")
    kd_not = []
    _not(kd_not, kd.get("kural"), str(kd.get("kural")))
    _not(kd_not, kd.get("kur_yok"), _kur_yok_notu("Kardeş firma farkı", kd.get("kur_yok")))
    kardes = EkranTablosu("Kardeş firma fiyat farkı", [
        ("Ürün", "text", 40, _g("product_name")), ("Pahalı alan", "text", 28, _g("pahali_firma")),
        ("Ucuz alan", "text", 28, _g("ucuz_firma")), ("Fark", "pct", 10, _g("fark_pct"))],
        [] if kd.get("neden") == "kur_yok" else kd.get("satirlar") or [], kd_not,
        # ekran rowKey: ürün kimliği (yoksa ad) + para birimi
        anahtar=lambda r: satir_anahtari(r.get("product_id") if r.get("product_id") is not None else r.get("product_name"),
                                         r.get("currency")))
    k_not, k_satir = [], []
    if k.get("neden") == "kur_yok":
        k_not.append("Fiyat farkı TL’ye çevrilemedi (kalemin kendi kuru ya da miktar yok) — hesaplanamadı.")
    elif k.get("neden") == "fark_yok":
        k_not.append("Fiyat farkı yok: en ucuz ortalamanın üstünde alım yok (gerçek sıfır).")
    elif k.get("toplam_try") is None:
        k_not.append("Aynı ürünü en az iki tedarikçiden alan kalem yok — hesaplanamadı.")
    else:
        dg = k.get("diger")
        k_satir = list(k.get("satirlar") or []) + (
            [{"product_name": f"Diğer {M.tr_sayi(dg.get('urun'), 0)} ürün", "etki_try": dg.get("etki_try")}] if dg else [])
        k_not += [f"Toplam {M.tr_sayi(k.get('toplam_try'), 0)} TRY — teslim süresi, vade, kalite ve kapasite hesaba "
                  "girmez; üst sınırdır."]
    _not(k_not, k.get("kural"), str(k.get("kural")))
    _not(k_not, k.get("kur_yok"), _kur_yok_notu("Konsolidasyon", k.get("kur_yok")))
    kons = EkranTablosu("Konsolidasyon fırsatı", [("Ürün", "text", 40, _g("product_name")),
                                                  ("Etki (TRY)", "money", 18, _g("etki_try"))], k_satir, k_not)
    seri = sorted([s for s in e.get("seriler") or [] if (s.get("urun") or 0) > 0],     # ekran: TRY önce, sonra eşleşen ürün
                  key=lambda s: (s.get("currency") != "TL", -(s.get("urun") or 0), s.get("currency") or ""))
    etiket = list(e.get("etiketler") or [])
    endeks = EkranTablosu("Fiyat endeksi", [("Ay", "text", 12, lambda r: r[0])] + [
        (_pb_adi(s.get("currency")), "num", 10, _sira(j + 1)) for j, s in enumerate(seri)],
        [[ad] + [_sira(i)(s.get("degerler")) for s in seri] for i, ad in enumerate(etiket)] if seri else [],
        ["Zincir endeks, ilk ay = 100, para birimi başına kendi para biriminde; endeksler birleştirilmez. "
         + " · ".join(f"{_pb_adi(s.get('currency'))} {s.get('urun')} ürün" for s in seri)] if seri else
        ["Endeks kurulamadı: ardışık iki ayda aynı ürün (aynı kod, aynı para birimi) alınmadı."])
    isi = EkranTablosu("İlk alıma göre değişim", [("Ürün", "text", 40, _g("product_name")),
                                                    ("Para birimi", "text", 10, lambda r: _pb_adi(r.get("currency")))] + [
        (ad, "pct", 9, (lambda i: lambda r: _sira(i)(r.get("degisim_pct")))(j)) for j, ad in enumerate(etiket)],
        h.get("satirlar") or [],
        [f"İlk alım ayına göre % değişim; en az 3 ayda alınan {h.get('aday')} üründen harcamaya göre ilk "
         f"{len(h.get('satirlar') or [])}; “veri yok” = o ay alım yok."])
    ek = [kons, endeks, isi]
    if liste:
        ad, anahtar = FIYAT_LISTELERI[liste]
        lt, lnot = ekran_satir_suzgeci(request, _kalem_listesi(ad, f.get(anahtar) or {}), onek="liste_")
        ek.append(replace(lt, notlar=lnot + list(lt.notlar)))
    return ekran_tablosu_xlsx(request, user, ekran="fiyat", baslik="Fiyat", tablo=kardes,
                              suzgec={"yıl": year, "firma_id": company_id, "açık liste": liste}, notlar=notlar,
                              ek_tablolar=ek,
                              kisa_baslik=True)  # Tur 65-A: kısa başlık + Açıklamalar


# ── Tedarikçi portföyü — Tur 19A2 ───────────────────────────────────────────────────────────────────────────
SEGMENT_ADI = {"strategic": "Stratejik", "important": "Önemli", "transactional": "İşlemsel", "routine": "Rutin"}


@router.get("/portfoy.xlsx")
def export_portfoy(year: Optional[int] = None, company_id: Optional[int] = None, request: Request = None,
                   user: dict = Depends(get_current_user)):
    """Tedarikçi portföyü → Excel (Tur 19A2): ekrandaki her kart ayrı sayfa (segmentler, HHI, kazanım, fiyat artış hızı,
    kuyruk, ortak tedarikçi). Kaynak `/api/analiz/portfoy` (aynı fonksiyon); tutarlar kur çevrimli TRY."""
    from app.routers import analiz_ekranlari as AE
    p = AE.analiz_portfoy(year, company_id)
    sg, h, kz = p.get("segmentler") or {}, p.get("hhi") or {}, p.get("kazanim") or {}
    a, t, o = p.get("artis") or {}, p.get("kuyruk") or {}, p.get("ortak") or {}
    oz = p.get("ozet") or {}
    notlar = [f"{oz.get('tedarikci')} tedarikçi · {oz.get('firma')} firma · tutarlar kur çevrimli TRY."]
    _not(notlar, sg.get("kur_yok"), _kur_yok_notu("Segmentler ve kuyruk", sg.get("kur_yok")))
    sg_not = [f"Segment: {sg.get('kural')} (Tedarikçiler › Stratejik sekmesiyle aynı tanım)."] if sg.get("kural") else []
    _not(sg_not, sg.get("tek_kaynak_notu"), str(sg.get("tek_kaynak_notu")))
    segment = EkranTablosu("Segmentler", [
        ("Segment", "text", 14, lambda r: SEGMENT_ADI.get(r.get("segment"), r.get("segment"))),
        ("Pay", "pct", 10, _g("pay_pct")), ("Tedarikçi", "int", 10, _g("tedarikci")),
        ("Harcama (TRY)", "money", 18, _g("harcama_try")), ("Tek kaynaklı", "int", 12, _g("tek_kaynakli"))],
        sg.get("satirlar") or [], sg_not)
    h_not = [f"0–10.000 · {h.get('esik')} üstü yoğun (eşik: Ayarlar) · harcamaya göre sıralı."]
    _not(h_not, h.get("kategorisiz_kalem"), f"Kategorisi olmayan {h.get('kategorisiz_kalem')} kalem hariç.")
    _not(h_not, h.get("kur_yok"), _kur_yok_notu("HHI", h.get("kur_yok")))
    hhi = EkranTablosu("Yoğunlaşma (HHI)", [
        ("Kategori grubu", "text", 32, _g("grup")), ("HHI", "tam", 10, _g("hhi")), ("Tedarikçi", "int", 10, _g("tedarikci")),
        ("Harcama (TRY)", "money", 18, _g("harcama_try")),
        ("Yoğun", "text", 8, lambda r: "evet" if r.get("yogun") is True else "hayır")], h.get("satirlar") or [], h_not)
    kd = kz.get("kapsam_disi")
    kz_not = ([f"Kapsam dışı: sütun kuralı teklifleri gizliyor ({kd}) — “teklif yok” demek değildir."] if kd else
              [f"≥ {kz.get('min_talep')} talebe teklif verenler · eşik {M.tr_sayi(kz.get('esik_pct'), 1)}% · talep "
               f"sayısına göre ilk {len(kz.get('satirlar') or [])} / {kz.get('tedarikci')}; {kz.get('hic_kazanamayan')} "
               "tanesi hiç kazanamadı."])
    kazanim = EkranTablosu("Kazanım oranı", [
        ("Tedarikçi", "text", 36, _g("supplier")), ("Kazanım", "pct", 10, _g("oran_pct")),
        ("Kazanılan", "int", 10, _g("kazanilan")), ("Talep", "int", 10, _g("talep"))],
        [] if kd else kz.get("satirlar") or [], kz_not)
    artis = EkranTablosu("Fiyat artış hızı", [("Tedarikçi", "text", 36, _g("supplier")),
                                              ("Aylık değişim", "pct", 12, _g("aylik_pct")), ("Ürün", "int", 10, _g("urun"))],
                         a.get("satirlar") or [],
                         [f"Aynı ürün, {a.get('min_ara_gun')}+ gün arayla · aylık medyan · grup medyanı "
                          f"{M.tr_sayi(a.get('grup_medyan_pct'), 1)}% · yıllığa çevrilmez."])
    kuyruk_satir = [] if t.get("bas_pay_pct") is None else [
        {"ad": "Baş (stratejik + önemli)", "n": t.get("bas_tedarikci"), "pay": t.get("bas_pay_pct"), "tutar": "—"},
        {"ad": "Kuyruk (işlemsel + rutin)", "n": t.get("kuyruk_tedarikci"), "pay": t.get("kuyruk_pay_pct"),
         "tutar": t.get("kuyruk_harcama_try")}]
    kuyruk = EkranTablosu("Kuyruk harcama", [("Kesim", "text", 28, _g("ad")), ("Tedarikçi", "int", 10, _g("n")),
                                             ("Pay", "pct", 10, _g("pay")), ("Harcama (TRY)", "money", 18, _g("tutar"))],
                          kuyruk_satir,
                          [f"Kuyrukta {t.get('tek_siparisli')} tedarikçiden tek sipariş; ortalama sipariş "
                           f"{M.tr_sayi(t.get('ortalama_siparis_try'), 0)} TRY."] if kuyruk_satir else ["Harcama yok."])
    ortak = EkranTablosu("Ortak tedarikçi", [("Tedarikçi", "text", 36, _g("supplier")), ("Firma", "text", 28, _g("company")),
                                             ("Harcama (TRY)", "money", 18, _g("harcama_try"))],
                         [{"supplier": r.get("supplier"), **f} for r in o.get("satirlar") or []
                          for f in r.get("firmalar") or []],
                         [f"≥ 2 firmaya satan {o.get('tedarikci')} tedarikçi; satır = tedarikçi × firma."])
    return ekran_tablosu_xlsx(request, user, ekran="portfoy", baslik="Tedarikçi portföyü", tablo=segment,
                              suzgec={"yıl": year, "firma_id": company_id}, notlar=notlar,
                              ek_tablolar=[hhi, kazanim, artis, kuyruk, ortak],
                              kisa_baslik=True)  # Tur 65-A: kısa başlık + Açıklamalar


# ── Keşfet (serbest kırılım) — Tur 19A2 ─────────────────────────────────────────────────────────────────────
_OLCU_TURU = {"harcama": "money", "otif": "pct", "teslim_suresi": "num"}   # diğerleri sayım (int)
KESFET_LIMIT = 50                                                       # ekran: ilk 50 değer, kalanı "Diğer"


def _kesfet_anahtari(r) -> str:
    """Keşfet satır anahtarı (ekran KesfetPage `cell`: tür + anahtar) — ekran tablo filtresi Excel'e (G2)."""
    tur = r.get("kind") if r.get("kind") in ("bos", "diger") else "deger"
    return satir_anahtari(tur, (r.get("key") if r.get("key") is not None else r.get("label")) if tur == "deger" else tur)


def _kirilim_etiketi(c, kolon=False):
    if c.get("kind") == "bos":
        return "(boş)"
    if c.get("kind") == "diger":
        return f"Diğer {c.get('groups')}" + ("" if kolon else " değer")
    return c.get("label")


@router.get("/kesfet.xlsx")
def export_kesfet(
    dim: str = Query("firma", description="Ekrandaki Boyut"),
    measure: str = Query("harcama", description="Ekrandaki Ölçü"),
    dim2: Optional[str] = Query(None, description="Ekrandaki İkinci boyut (yoksa boş)"),
    year: Optional[int] = None,
    company_id: Optional[int] = None,
    request: Request = None,
    user: dict = Depends(get_current_user),
):
    """Keşfet → Excel (Tur 19A2): ekrandaki kırılım tablosu (boyut × ölçü, varsa ikinci boyut sütunları), ilk 50 değer +
    "Diğer" + "(boş)" satırları. Kaynak `/api/analytics/breakdown` (aynı fonksiyon, aynı limit)."""
    from app.routers import analytics as AN
    kilit = _analiz_kilidi(year, company_id)
    if "serbest_kirilim" in kilit:
        t = EkranTablosu("Kırılım", [("Boyut", "text", 32, _g("label"))], [], [kilit["serbest_kirilim"]])
        return ekran_tablosu_xlsx(request, user, ekran="kesfet", baslik="Keşfet", tablo=t,
                                  suzgec={"yıl": year, "firma_id": company_id, "boyut": dim, "ölçü": measure})
    b = AN.breakdown(dim=dim, measure=measure, dim2=dim2, limit=KESFET_LIMIT, year=year, company_id=company_id)
    m, bs = b.get("measure") or {}, b.get("basis") or {}
    d1, d2 = (b.get("dim") or {}).get("title") or "Boyut", (b.get("dim2") or {}).get("title")
    tur = _OLCU_TURU.get(measure, "int")
    sutun = [(d1, "text", 36, _kirilim_etiketi)]
    if d2:
        for c in b.get("columns") or []:
            sutun.append((_kirilim_etiketi(c, kolon=True), tur, 14,
                          (lambda c: lambda r: next((x.get("value") for x in r.get("cells") or []
                                                     if x.get("kind") == c.get("kind") and x.get("key") == c.get("key")),
                                                    "—"))(c)))
        sutun.append(("Toplam", tur, 16, _g("value")))
    else:
        top = b.get("total")
        sutun += [(m.get("title") or "Ölçü", tur, 20, _g("value")),
                  ("Pay", "pct", 10, lambda r: r["value"] / top * 100
                   if m.get("additive") and top and r.get("value") is not None else "—"),
                  ("Kayıt", "int", 10, _g("n"))]
        if measure == "harcama" and bs.get("kur_yok"):
            sutun.append(("Kur yok", "int", 10, _g("kur_yok")))
    notlar = [f"Ölçü: {m.get('title')}" + ("" if m.get("additive") else " — oran/ortalama: satırlar toplanmaz"),
              f"{bs.get('item_count')} kalem; boş değer “(boş)” satırında kalır, bir değere dağıtılmaz."]
    _not(notlar, (bs.get("other_groups") or 0) > 0,
         f"İlk {KESFET_LIMIT} değer ayrı; kalan {bs.get('other_groups')} değer “Diğer” satırında toplandı.")
    _not(notlar, measure == "harcama" and bs.get("kur_yok"), _kur_yok_notu("Harcama", bs.get("kur_yok")))
    return ekran_tablosu_xlsx(request, user, ekran="kesfet", baslik=f"Keşfet › {' × '.join(x for x in (d1, d2) if x)}",
                              tablo=EkranTablosu("Kırılım", sutun, b.get("rows") or [], anahtar=_kesfet_anahtari),
                              suzgec={"yıl": year, "firma_id": company_id, "boyut": dim, "ölçü": measure,
                                      "ikinci boyut": dim2}, notlar=notlar,
                              kisa_baslik=not d2)      # 63-K B3: pivot sütunları VERİ değeridir (ad), kısaltılmaz


# ── Özet panosu (Tur 52b P2 · Mesaj 40 "Pano Excel = her kart ayrı sayfa") ───────────────────────────────────
# Sayfa = ekrandaki kart: Göstergeler · Paranın yolu · Risk defteri · Aylık harcama. Satırlar ekranın KENDİ uçlarının
# fonksiyonlarından (analytics.get_kpis / sankey / risk_analysis / monthly_trend) — hesap kopyalanmaz. Risk defteri
# ekranda ilk 20 satırı gösterir; Excel listelerin TAMAMINI verir (aynı fonksiyon, tek sayfa — Risk Excel'i gibi).
_OZET_RISK_BOLUM = (("single_source_products", "Tek kaynak"), ("late_invoice_suppliers", "Faturası gelmemiş"),
                    ("old_pending_orders", "Eski açık sipariş"))
_YOK = "—"      # bölüme ait olmayan sütun (veri yok DEĞİL: o bölümde bu ölçü yoktur)


def _ozet_risk_satiri(bolum: str, ad: str, r: dict) -> dict:
    if bolum == "single_source_products":
        return {"bolum": ad, "kayit": r.get("product_name"), "tedarikci": r.get("supplier_name"), "gun": _YOK,
                "kalem": _YOK, "tutar": r.get("total_spend")}
    if bolum == "late_invoice_suppliers":
        return {"bolum": ad, "kayit": _YOK, "tedarikci": r.get("supplier_name"), "gun": _YOK,
                "kalem": r.get("count"), "tutar": r.get("total_amount")}
    return {"bolum": ad, "kayit": r.get("order_no"), "tedarikci": r.get("supplier_name"), "gun": r.get("age_days"),
            "kalem": _YOK, "tutar": r.get("total_spend")}


# Tur 52b B3: Özet "ek kartlar" ızgarası (yapisal.tsx OzetEkBolumu) — veri `analiz_ekranlari.ozet_ek` (ekranın ucu
# `/api/analiz/ozet-ek` ile AYNI fonksiyon, AYNI seçim kuralı `secimde_suzgecsiz`); hesap burada kopyalanmaz.
_PARCA_ADI = {"teklifli_onayli": "teklifli ∩ onaylı", "yalniz_onayli": "yalnız onaylı",
              "yalniz_teklifli": "yalnız teklifli", "ikisi_yok": "ikisi de yok",
              "baglanamaz": "teklif bağı sınanamadı", "olasi": "olası teklif (ne teklifli ne teklifsiz)"}
_KART_SUTUN = [("Ölçü", "text", 36, _g("olcu")), ("Değer", "num", 18, _g("deger")), ("Birim", "text", 12, _g("birim"))]


def _olcu(olcu, deger, birim):
    return {"olcu": olcu, "deger": deger, "birim": birim}


def _hesaplanmadi(x: dict) -> List[dict]:
    """`durum != 'hesaplandi'`: ekran kartı yerine neden yazar (NoData) → sayfada tek neden satırı."""
    return [_olcu("Hesaplanmadı", x.get("neden") or BOS_HUCRE, x.get("durum") or "veri_yok")]


def _kur_tutar_satirlari(x: dict, girmedi: str = "TL'ye girmedi") -> List[dict]:
    """Ekranın 'kur yok N kalem / tutar boş N kalem' notu — yalnız varsa (ekran da yalnız varsa yazar)."""
    return ([_olcu(f"Kur yok ({girmedi})", x["kur_yok"], "kalem")] if x.get("kur_yok") else []) + \
           ([_olcu(f"Tutar boş ({girmedi})", x["tutar_yok"], "kalem")] if x.get("tutar_yok") else [])


def _ozet_ek_tablolari(e: dict) -> List[EkranTablosu]:
    kilitli = e.get("kilitli") or []
    k = e.get("kontrol") or {}
    if k.get("durum") == "hesaplandi":
        parca = k.get("parcalar") or {}
        kontrol = ([_olcu("Kontrol altındaki pay", k.get("pct"), "%")]
                   + [_olcu(ad, (parca.get(a) or {}).get("tutar_try"), "TL") for a, ad in _PARCA_ADI.items()]
                   + _kur_tutar_satirlari(k, "paya girmedi"))
    else:
        kontrol = _hesaplanmadi(k)
    t = e.get("teslim") or {}
    tam = t.get("tam_teslim") or {}
    teslim = [_olcu("Tam teslim", tam.get("pct"), "%"), _olcu("Tam teslim kalem", tam.get("tam_kalem"), "kalem"),
              _olcu("Teslimi bilinen kalem", tam.get("bilinen_kalem"), "kalem")]
    z = t.get("zamaninda")
    if isinstance(z, dict):
        teslim += [_olcu("Zamanında ve tam", z.get("pct"), "%"),
                   _olcu("Zamanında ve tam kalem", z.get("zamaninda_kalem"), "kalem"),
                   _olcu("Termini değerlendirilen kalem", z.get("degerlendirilen_kalem"), "kalem")]
    else:
        zk = next((x for x in kilitli if x.get("key") == "zamaninda"), {})
        teslim.append(_olcu("Zamanında ve tam", zk.get("neden") or "kilitli", "kilitli"))
    a = e.get("acik_taahhut") or {}
    kovalar = list(a.get("kovalar") or []) + ([a["tarih_yok"]] if a.get("tarih_yok") else [])
    dovizli = (e.get("dovizli_taahhut") or {}).get("para_birimleri") or []
    acik = ([_olcu("Toplam", a.get("toplam_try"), "TL")]
            + [_olcu(x.get("kova") if x.get("kova") == "tarih yok" else f"{x.get('kova')} gün", x.get("tutar_try"), "TL")
               for x in kovalar]
            + _kur_tutar_satirlari({"kur_yok": a.get("kur_yok")})
            + [_olcu("Dövizli (ayrı, çevrilmez)", d.get("tutar"), d.get("currency")) for d in dovizli])
    s = e.get("tasarruf") or {}
    if s.get("durum") == "hesaplandi":
        tr = s.get("try") or {}
        fark = ([_olcu("Fark", tr.get("tutar"), "TL"), _olcu("Kalem (rakip teklifli)", tr.get("kalem"), "kalem")]
                + [_olcu("Dövizli (ayrı, çevrilmez)", d.get("tutar"), d.get("currency")) for d in s.get("doviz") or []])
    else:
        fark = _hesaplanmadi(s)
    en = e.get("enflasyon") or {}
    enf = [_olcu("Değişim", en.get("degisim_pct"), "%"), _olcu("Sepet zincir endeksi", en.get("endeks_son"), "endeks"),
           _olcu("Ürün", en.get("urun"), "adet")]
    d = e.get("doviz") or {}
    ks = e.get("kur_sapmasi") or {}
    doviz = ([_olcu("Dövizli harcama payı", d.get("doviz_pay_pct"), "%")] + _kur_tutar_satirlari({"kur_yok": d.get("kur_yok")})
             + [_olcu("Kur sapması (Bulgular)", ks.get("sayi"), ks.get("birim") or "sipariş")])
    return [
        EkranTablosu("Kontrol altındaki harcama", _KART_SUTUN, kontrol, [k["kural"]] if k.get("kural") else []),
        EkranTablosu("Teslim", _KART_SUTUN, teslim, [t["not"]] if t.get("not") else []),
        EkranTablosu("Açık taahhüt", _KART_SUTUN, acik,
                     ([a["kural"]] if a.get("kural") else []) + ([] if dovizli else ["Dövizli açık taahhüt yok."])),
        EkranTablosu("Ortalama teklife göre fark", _KART_SUTUN, fark, [s["kural"]] if s.get("kural") else []),
        EkranTablosu("Fiyat enflasyonu", _KART_SUTUN, enf, [en["kural"]] if en.get("kural") else []),
        EkranTablosu("Döviz maruziyeti", _KART_SUTUN, doviz, ["Sipariş günü kuruyla; harcama dövizli payı."]),
        EkranTablosu("Kilitli göstergeler", [("Gösterge", "text", 28, _g("baslik")), ("Gereken", "text", 32, _g("gereken")),
                                             ("Neden", "text", 60, _g("neden"))], kilitli,
                     ["Ekranda kilit kartı olarak görünen göstergeler; hesaplanmaz (0 değildir)."]),
    ]


@router.get("/ozet.xlsx")
def export_ozet(year: Optional[int] = None, company_id: Optional[int] = None, request: Request = None,
                user: dict = Depends(get_current_user)):
    """Özet panosu → Excel (Tur 52b): ekrandaki her kart ayrı sayfa. İlk sayfa Göstergeler (ana), ek sayfalar Paranın
    yolu, Risk defteri, Aylık harcama. Boş değer "veri yok" (0 değil); yetki ve süzgeç ekran uçlarıyla aynı."""
    from app.routers import analytics as AN
    k = AN.get_kpis(year, company_id)
    b = k.get("basis") or {}
    lt, ot, sp = b.get("avg_lead_time") or {}, b.get("otif_pct") or {}, b.get("total_spend") or {}
    gosterge = EkranTablosu("Göstergeler", [("Gösterge", "text", 28, _g("ad")), ("Değer", "num", 18, _g("deger")),
                                            ("Birim", "text", 10, _g("birim")), ("Kayıt", "int", 12, _g("n")),
                                            ("Kayıt birimi", "text", 12, _g("nb"))], [
        {"ad": "Harcama", "deger": k.get("total_spend"), "birim": "TL", "n": sp.get("n"), "nb": "kalem"},
        {"ad": "Sipariş", "deger": k.get("order_count"), "birim": "adet", "n": b.get("item_count"), "nb": "kalem"},
        # Tur 60-A (DOGRULAMA-52B Ş4): ekranda tedarikçi sayısı Sipariş kartının alt satırıdır ("farklı tedarikçi"), kendi
        # dayanak sayacı yok → Kayıt sütunu "—" (bu ölçüde yok; veri yok DEĞİL), dayanak notu ekranla aynı
        {"ad": "Tedarikçi", "deger": k.get("supplier_count"), "birim": "adet", "n": _YOK, "nb": _YOK},
        {"ad": "Tam teslim (OTIF)", "deger": k.get("otif_pct"), "birim": "%", "n": ot.get("n"), "nb": "kalem"},
        {"ad": "Ortalama teslim süresi", "deger": k.get("avg_lead_time"), "birim": "gün", "n": lt.get("n"), "nb": "kalem"},
        {"ad": "Yoğunlaşma (HHI)", "deger": k.get("hhi"), "birim": "puan", "n": (b.get("hhi") or {}).get("supplier_groups"),
         "nb": "tedarikçi"},
    ], ["Para: " + str(sp.get("kur_kurali") or KUR_KURALI),
        f"Tedarikçi: ekranda Sipariş kartının alt satırı (bu siparişlerdeki farklı tedarikçi); “{_YOK}” = ayrı dayanağı yok."])
    _not(gosterge.notlar, sp.get("missing_rate"), _kur_yok_notu("Harcama", sp.get("missing_rate")))
    _not(gosterge.notlar, (b.get("date_range") or {}).get("min"),
         f"Tarih aralığı: {(b.get('date_range') or {}).get('min')} – {(b.get('date_range') or {}).get('max')}")
    akis = AN.sankey(Response(), year, company_id=company_id)
    yol = EkranTablosu("Paranın yolu", [("Firma", "text", 28, _g("company")), ("Kategori", "text", 28, _g("category")),
                                        ("Tedarikçi", "text", 32, _g("supplier")), ("Harcama (TL)", "money", 18, _g("value"))],
                       _azalan(akis, _g("value")), ["İlk 10 tedarikçi ve 8 kategori ayrı; kalanı “Diğer” satırlarında."])
    r = AN.risk_analysis(year, company_id, limit=_TUM, offset=0)
    risk = EkranTablosu("Risk defteri", [("Bölüm", "text", 20, _g("bolum")), ("Ürün / sipariş", "text", 36, _g("kayit")),
                                         ("Tedarikçi", "text", 32, _g("tedarikci")), ("Açık gün", "int", 10, _g("gun")),
                                         ("Kalem", "int", 10, _g("kalem")), ("Tutar (TL)", "money", 18, _g("tutar"))],
                        [_ozet_risk_satiri(an, ad, x) for an, ad in _OZET_RISK_BOLUM for x in r.get(an) or []],
                        ["Ekran her bölümün ilk satırlarını gösterir; Excel listelerin tamamını verir.",
                         f"“{_YOK}” = bu bölümde o ölçü yok (veri yok değil)."])
    t = AN.monthly_trend(Response(), year, company_id)
    onceki = {}
    if year is not None:
        onceki = {str(x.get("month"))[5:]: x.get("total_spend") for x in AN.monthly_trend(Response(), year - 1, company_id)}
    ay_sutun = [("Ay", "text", 10, _g("month")), ("Harcama (TL)", "money", 18, _g("total_spend")),
                ("Sipariş", "int", 10, _g("order_count")), ("Kalem", "int", 10, _g("item_count"))]
    if year is not None:
        ay_sutun.append(("Önceki yıl aynı ay (TL)", "money", 20, lambda x: onceki.get(str(x.get("month"))[5:])))
    aylik = EkranTablosu("Aylık harcama", ay_sutun, t,
                         ["Dönem tarihi boş kalem aylara girmez."] + (["Önceki yıl sütunu: aynı ay, geçen yıl."] if year else []))
    from app.routers import analiz_ekranlari as AE
    ek = AE._calistir(AE.ozet_ek, *secimde_suzgecsiz(year, company_id))     # ekran ucu /api/analiz/ozet-ek ile aynı
    return ekran_tablosu_xlsx(request, user, ekran="ozet", baslik="Özet", tablo=gosterge,
                              suzgec={"yıl": year, "firma_id": company_id},
                              ek_tablolar=[yol, risk, aylik, *_ozet_ek_tablolari(ek)],
                              kisa_baslik=True)  # Tur 65-A: kısa başlık + Açıklamalar


# ── Tur 60-A: Nakliye · Veri kapsamı · Yönetici Göstergeleri panoları (pano Excel = her kart ayrı sayfa) ─────────────
def _degisim_pct(simdi, once):
    """NakliyePage `degisimPct` ile aynı: iki taraftan biri yoksa ya da önceki 0 ise None (veri yok)."""
    if simdi is None or once is None or once == 0:
        return None
    return round((simdi - once) / once * 100, 1)


def _yukleme_adi(tip, etiket=None):
    from app.services.analytics.nakliye import KIME_AIT
    return "bilinmiyor" if tip == "bilinmiyor" else (KIME_AIT.get(tip) or etiket or tip)


def _teklif_ozeti(t) -> Optional[str]:
    """NakliyePage `teklifOzeti` ile aynı: en sık bilinen tip · n / bilinen teklif; bilinen yoksa None."""
    if not t:
        return None
    bilinen = [(k, v or 0) for k, v in t.items() if k != "bilinmiyor"]
    toplam = sum(v for _, v in bilinen)
    if not toplam:
        return None
    tip, n = sorted(bilinen, key=lambda x: -x[1])[0]
    return f"{_yukleme_adi(tip)} · {n} / {toplam}"


def _pay_listesi(rows):
    """NakliyePage `Liste`: satırın nakliyesi / listenin nakliye toplamı × 100 (kursuz satır paya girmez)."""
    toplam = sum(r.get("nakliye_try") or 0 for r in rows)
    return [{**r, "pay": round(r["nakliye_try"] / toplam * 100, 1) if toplam and r.get("nakliye_try") is not None else None}
            for r in rows]


def _nakliye_tedarikci_satirlari(a: dict) -> List[dict]:
    """NakliyePage `tedarikciSatirlari` (masaüstü): tedarikçiler + Diğer + Toplam; olası / bağlanamayan Toplam'ın ALTINDA
    (paya girmez); en altta tüm nakliye kalemleri."""
    b = a.get("baglanti") or {}
    m = a.get("malin_yuzdesi")
    t = a.get("toplam") or {}
    gun = a.get("pencere_gun")
    out = [{"ad": r.get("tedarikci"), "kesin": r.get("siparis_kesin"), "olasi": r.get("siparis_olasi"),
            "baglanamayan": r.get("siparis_baglanamayan"), "mal": r.get("mal_try"), "nakliye": r.get("nakliye_kesin_try"),
            "oran": r.get("oran_pct"), "not": _YOK if r.get("nakliye_kesin_try") is not None or not r.get("nakliye_kalem")
            else "kesin yok"} for r in a.get("tedarikci") or []]
    # DOGRULAMA-60A Ş3: satırın türünde OLMAYAN ölçü "—" (uygulanmaz); "veri yok" yalnız gerçek eksik değer
    ny = dict.fromkeys(("kesin", "olasi", "baglanamayan", "mal", "oran"), _YOK)
    d = a.get("tedarikci_diger") or {}
    if d.get("tedarikci"):
        out.append({**ny, "ad": f"Diğer {d['tedarikci']} tedarikçi", "mal": d.get("mal_try"), "nakliye": d.get("nakliye_try"),
                    "oran": d.get("oran_pct"), "not": "listede yok — Raporlar’da tamamı"})
    if m:
        out.append({**ny, "ad": f"Toplam · {m.get('tedarikci')} tedarikçi", "kesin": (b.get("kesin") or {}).get("siparis"),
                    "mal": m.get("mal_try"), "nakliye": m.get("nakliye_try"), "oran": m.get("oran_pct"), "not": "toplam"})
    olasi, bag = b.get("olasi") or {}, b.get("baglanamayan") or {}
    if olasi.get("siparis"):
        out.append({**ny, "ad": "Olası · toplama girmez", "olasi": olasi["siparis"], "nakliye": olasi.get("nakliye_try"),
                    "not": f"yalnız nakliye siparişi · ± {gun if gun is not None else 'N'} gün · paya girmez"})
    if bag.get("siparis"):
        out.append({**ny, "ad": "Bağlanamayan · yalnız nakliye siparişleri", "baglanamayan": bag["siparis"],
                    "nakliye": bag.get("nakliye_try"),
                    "not": f"± {gun if gun is not None else 'N'} gün içinde mal siparişi yok · paya girmez"})
    if t and (olasi.get("siparis") or bag.get("siparis")):
        out.append({**ny, "ad": "Tüm nakliye kalemleri", "nakliye": t.get("nakliye_try"),
                    "not": f"{t.get('siparis_nakliyeli')} sipariş · paya girmez"})
    return out


def _nakliye_tablolari(a: dict, onceki: Optional[dict], year) -> Tuple[EkranTablosu, List[EkranTablosu]]:
    if not a.get("kural_tanimli"):
        return EkranTablosu("Nakliye özeti", _KART_SUTUN, [_olcu("Hesaplanmadı", a.get("neden") or BOS_HUCRE,
                                                                 "kural tanımlı değil")],
                            ["Nakliye kalemi tanımı yok (Ayarlar › Nakliye ve ticari şartlar) — 0 TL değildir."]), []
    t = a.get("toplam") or {}
    b = a.get("baglanti") or {}
    m = a.get("malin_yuzdesi") or {}
    ao = a.get("ayri_odenen") or {}
    once_nak = ((onceki or {}).get("toplam") or {}).get("nakliye_try")
    ozet = [_olcu("Nakliye", t.get("nakliye_try"), "TL"), _olcu("Harcamanın payı", t.get("harcama_payi_pct"), "%"),
            _olcu("Malın yüzdesi", m.get("oran_pct"), "%"),
            _olcu("Ayrı ödediğimiz", (ao.get("nakliyeli") or {}).get("tedarikci"), "tedarikçi"),
            _olcu("Ayrı kalem yok", (ao.get("nakliyesiz") or {}).get("tedarikci"), "tedarikçi"),
            _olcu("Nakliyeli sipariş", t.get("siparis_nakliyeli"), "sipariş")]
    for ad, k in (("Karışık (kesin bağ)", "kesin"), ("Olası", "olasi"), ("Bağlanamayan", "baglanamayan")):
        x = b.get(k) or {}
        ozet += [_olcu(f"{ad} sipariş", x.get("siparis"), "sipariş"), _olcu(f"{ad} nakliye", x.get("nakliye_try"), "TL")]
    if year is not None:
        ozet += [_olcu(f"{year - 1} nakliye", once_nak, "TL"),
                 _olcu(f"{year - 1}’e göre", _degisim_pct(t.get("nakliye_try"), once_nak), "%")]
    ozet.append(_olcu("Kur yok", t.get("kur_yok"), "kalem"))
    ana = EkranTablosu("Nakliye özeti", _KART_SUTUN, ozet,
                       [x for x in (a.get("kural"), a.get("baglanti_kurali"), m.get("kural")) if x]
                       + ([] if year is not None else ["Önceki yıl karşılaştırması yıl seçilince."]))
    ted = EkranTablosu("Tedarikçi başına", [
        ("Tedarikçi", "text", 34, _g("ad")), ("Karışık sipariş", "int", 12, _g("kesin")),
        ("Olası sipariş", "int", 12, _g("olasi")), ("Bağlanamayan sipariş", "int", 14, _g("baglanamayan")),
        ("Mal (TL)", "money", 16, _g("mal")), ("Nakliye · kesin (TL)", "money", 18, _g("nakliye")),
        ("Malın %’si", "num", 10, _g("oran")), ("Not", "text", 40, _g("not"))], _nakliye_tedarikci_satirlari(a),
        ([ao["kural"]] if ao.get("kural") else [])
        + [f"“{_YOK}” = bu satırda o ölçü yok (Diğer / Toplam / Olası / Bağlanamayan / Tüm satırları); veri yok değil."])
    ns = a.get("ayri_nakliyesiz_tedarikci") or {}
    nakliyesiz = EkranTablosu("Ayrı kalem yok", [
        ("Tedarikçi", "text", 34, _g("tedarikci")), ("Harcama (TL)", "money", 16, _g("mal_try")),
        ("Teklifte", "text", 26, lambda r: _teklif_ozeti(r.get("teklif_yukleme")))], ns.get("ilk") or [],
        ["Ayrı nakliye kalemi görünmeyen tedarikçiler, en büyük harcama önce — nakliye dahil olabilir, bilinmiyor.",
         "Ekran ilk 5 satırı gösterir; Excel sunucunun verdiği listenin tamamını verir"
         + (f" ({len(ns.get('ilk') or [])} / {ns['sayi']} tedarikçi)." if ns.get("sayi") is not None else ".")])
    aylik = EkranTablosu("Aylık nakliye", [("Ay", "text", 10, _g("ay")), ("Nakliye (TL)", "money", 18, _g("nakliye_try"))],
                         a.get("egilim") or [])
    pay_sutun = [("Nakliye (TL)", "money", 18, _g("nakliye_try")), ("Pay %", "num", 10, _g("pay"))]
    firma = EkranTablosu("Firma", [("Firma", "text", 30, _g("firma"))] + pay_sutun,
                         _pay_listesi([r for r in a.get("firma") or [] if (r.get("nakliye_kalem") or 0) > 0]))
    kategori = EkranTablosu("Kategori", [("Kategori", "text", 30, _g("kategori"))] + pay_sutun,
                            _pay_listesi(a.get("kategori") or []),
                            ["Siparişin en büyük mal kategorisi; yalnız nakliye siparişi “kategori yok” satırında."])
    ty = a.get("teklif_yukleme") or {}
    if ty.get("kapsam_disi"):
        teklif_satir, teklif_not = [{"tip": "Hesaplanmadı", "teklif": BOS_HUCRE, "pay": None}], [
            "Teklifler veri yetkinizin dışında — dağılım 0 değil, görünmüyor."]
    elif ty.get("veri_yok") or not ty:
        teklif_satir, teklif_not = [], ["Tekliflerde Yükleme Tipi yok (teklif dökümüne sütun eklenince açılır)."]
    else:
        teklif_satir = [{"tip": _yukleme_adi(d.get("yukleme_tipi"), d.get("etiket")), "teklif": d.get("teklif"),
                         "pay": d.get("pay_pct")} for d in ty.get("dagilim") or []]
        teklif_not = [ty["kural"]] if ty.get("kural") else []
    teklif = EkranTablosu("Tekliflerde yükleme tipi", [("Yükleme tipi", "text", 26, _g("tip")),
                                                       ("Teklif", "int", 10, _g("teklif")), ("Pay %", "num", 10, _g("pay"))],
                          teklif_satir, teklif_not)
    sy = a.get("siparis_yukleme") or {}
    if sy.get("veri_yok") or not sy:
        sip_satir, sip_not = [], [f"Siparişlerde Yükleme Tipi yok: {sy.get('neden') or 'sipariş dökümüne sütun eklenince açılır'}."]
    else:
        sip_satir = [{"tip": _yukleme_adi(d.get("yukleme_tipi"), d.get("kime_ait")), "siparis": d.get("siparis"),
                      "tutar": d.get("tutar_try"), "pay": d.get("pay_pct")} for d in sy.get("dagilim") or []]
        sip_not = [sy["kural"]] if sy.get("kural") else []
    siparis = EkranTablosu("Siparişlerde yükleme tipi", [("Yükleme tipi", "text", 26, _g("tip")),
                                                         ("Sipariş", "int", 10, _g("siparis")),
                                                         ("Tutar (TL)", "money", 16, _g("tutar")),
                                                         ("Pay %", "num", 10, _g("pay"))], sip_satir, sip_not)
    return ana, [ted, nakliyesiz, aylik, firma, kategori, teklif, siparis]


@router.get("/nakliye.xlsx")
def export_nakliye(year: Optional[int] = None, company_id: Optional[int] = None, request: Request = None,
                   user: dict = Depends(get_current_user)):
    """Analizler › Nakliye panosu → Excel (Tur 60-A): ekrandaki her kart ayrı sayfa. Veri ekranın ucu
    `/api/analytics/nakliye` ile AYNI fonksiyon (kapsam: firma yetkisi + yıl/firma + alan süzgeci); boş "veri yok"."""
    from app.routers import analytics as AN
    a = AN.nakliye(year, company_id)
    onceki = AN.nakliye(year - 1, company_id) if year is not None else None
    ana, ek = _nakliye_tablolari(a, onceki, year)
    return ekran_tablosu_xlsx(request, user, ekran="nakliye", baslik="Nakliye ve ticari şartlar", tablo=ana,
                              suzgec={"yıl": year, "firma_id": company_id}, ek_tablolar=ek,
                              kisa_baslik=True)  # Tur 65-A: kısa başlık + Açıklamalar


_KAPSAM_DURUM = {"acik": "açık", "kismi": "kısmi", "kapali": "kapalı", "kapsam_disi": "veri yetkinizin dışında"}


def _darbogaz(a: dict) -> Optional[dict]:
    """kapsam.tsx `blockingField`: kapalı ilk alan; yoksa en düşük yüzdeli kısmi alan."""
    req = a.get("requires") or []
    kapali = next((r for r in req if r.get("status") == "kapali"), None)
    if kapali:
        return kapali
    kismi = sorted((r for r in req if r.get("status") == "kismi"), key=lambda r: r.get("pct") or 0)
    return kismi[0] if kismi else None


def _siradaki_adimlar(analizler: List[dict]) -> List[dict]:
    """VeriKapsamiPage `nextSteps`: kapalı/kısmi analizlerin darboğaz eylemi birleşir; açacağı ve iyileştireceği SAYILIR."""
    m: dict = {}
    for a in analizler:
        if a.get("status") in ("acik", "kapsam_disi"):
            continue
        f = _darbogaz(a)
        eylem = (f or {}).get("action") or a.get("action")
        if not eylem:
            continue
        s = m.setdefault(eylem, {"eylem": eylem, "alan": (f or {}).get("label") or "", "acar": [], "iyilestirir": []})
        (s["acar"] if a.get("status") == "kapali" else s["iyilestirir"]).append(a.get("title") or a.get("key"))
    return sorted(m.values(), key=lambda s: (-len(s["acar"]), -len(s["iyilestirir"])))


def _kapsam_alan(f: dict) -> dict:
    return {**f, "durum": "kapsam dışı" if f.get("kapsam_disi") else _KAPSAM_DURUM.get(f.get("status"), f.get("status"))}


@router.get("/veri-kapsami.xlsx")
def export_veri_kapsami(year: Optional[int] = None, company_id: Optional[int] = None, request: Request = None,
                        user: dict = Depends(get_current_user)):
    """Analizler › Veri kapsamı → Excel (Tur 60-A): Özet · Sıradaki adımlar · Alanlar ve kapsamı · Analizler (her
    durum bölümü). Veri ekranın ucu `/api/capabilities` ile AYNI fonksiyon; boş yüzde "veri yok" (0 değil)."""
    from app.routers.capabilities import get_capabilities
    c = get_capabilities(year, company_id)
    analizler = c.get("analyses") or []
    s = c.get("summary") or {}
    b = c.get("basis") or {}
    ozet = EkranTablosu("Özet", _KART_SUTUN, [
        _olcu("Analiz", len(analizler), "adet"), _olcu("Açık (tam)", s.get("acik"), "analiz"),
        _olcu("Kısmi", s.get("kismi"), "analiz"), _olcu("Kapalı", s.get("kapali"), "analiz"),
        _olcu("Veri yetkinizin dışında", s.get("kapsam_disi"), "analiz")]
        + [_olcu(f"{(x or {}).get('label') or k} kaydı", BOS_HUCRE if (x or {}).get("kapsam_disi") else (x or {}).get("total"),
                 "veri yetkinizin dışında" if (x or {}).get("kapsam_disi") else "kayıt")
           for k, x in (b.get("bases") or {}).items()],
        ["Açık: gereken her alan eşiğin üstünde dolu · Kısmi: eksik kısım hesaba girmez · Kapalı: analiz çizilmez."])
    adim = EkranTablosu("Sıradaki adımlar", [
        ("Eylem", "text", 50, _g("eylem")), ("Alan", "text", 24, _g("alan")),
        ("Açılan analiz", "int", 12, lambda x: len(x["acar"])), ("Açılacaklar", "text", 50, lambda x: ", ".join(x["acar"])),
        ("Daha dolu olacaklar", "text", 50, lambda x: ", ".join(x["iyilestirir"]))], _siradaki_adimlar(analizler),
        ["Kapalı ya da kısmi analizlerin darboğaz alanından; veri yetkisi dışındaki analiz içeri aktarmayla açılmaz."])
    alanlar = sorted([*(b.get("standard_fields") or []), *(c.get("fields") or [])],
                     key=lambda f: -(f.get("pct") if f.get("pct") is not None else -1))
    alan = EkranTablosu("Alanlar ve kapsamı", [
        ("Alan", "text", 30, _g("label")), ("Kaynak", "text", 14, _g("source")), ("Dolu", "int", 10, _g("filled")),
        ("Toplam", "int", 10, _g("total")), ("Doluluk %", "num", 10, _g("pct")), ("Durum", "text", 18, _g("durum"))],
        [_kapsam_alan(f) for f in alanlar])
    sutun = [("Analiz", "text", 34, _g("title")), ("Durum", "text", 20, lambda a: _KAPSAM_DURUM.get(a.get("status"))),
             ("Darboğaz alan", "text", 24, lambda a: (_darbogaz(a) or {}).get("label")),
             ("Doluluk %", "num", 10, lambda a: (_darbogaz(a) or {}).get("pct")),
             ("Eşik %", "num", 10, _g("threshold_pct")),
             ("Gereken alanlar", "text", 40, lambda a: ", ".join(r.get("label") or r.get("field") or ""
                                                                   for r in a.get("requires") or [])),
             ("Eylem", "text", 50, lambda a: (_darbogaz(a) or {}).get("action") or a.get("action")
              or ((a.get("kapsam_disi") or {}).get("neden") if a.get("status") == "kapsam_disi" else None))]
    bolumler = [EkranTablosu(ad, sutun, [a for a in analizler if a.get("status") == st], [not_])
                for ad, st, not_ in (("Açılmayı bekleyen", "kapali", "bir dosya veya bir sütun uzakta"),
                                     ("Veri yetkinizin dışında", "kapsam_disi",
                                      "sütun kuralı bu kayıtları size göstermiyor; kapalı değil, yükleme gerekmez"),
                                     ("Kısmi", "kismi", "eksik kısım hesaba girmez, yüzdesi yazılır"),
                                     ("Açık", "acik", "bu veriyle tam çalışıyor"))]
    return ekran_tablosu_xlsx(request, user, ekran="veri-kapsami", baslik="Veri kapsamı", tablo=ozet,
                              suzgec={"yıl": year, "firma_id": company_id}, ek_tablolar=[adim, alan, *bolumler],
                              kisa_baslik=True)  # Tur 65-A: kısa başlık + Açıklamalar


_YG_DURUM = {"hesaplandi": "hesaplandı", "veri_yok": "veri yok", "kilitli": "kilitli", "kapsam_disi": "veri yetkinizin dışında"}


def _yg_gosterge(ad, x: dict, deger, birim, year=None) -> dict:
    """DOGRULAMA-60A Ş3: yıl seçili değilken Önceki yıl / Fark karşılaştırması YOKTUR → "—"; yıl seçiliyken önceki yıl
    verisi yoksa "veri yok" (gerçek eksik). Hesaplanan göstergede neden yok → "—"."""
    o, f = x.get("onceki_yil") or {}, x.get("fark") or {}
    yilsiz = not year
    return {"ad": ad, "durum": _YG_DURUM.get(x.get("status"), x.get("status")), "deger": deger, "birim": birim,
            "onceki": _YOK if yilsiz else o.get("deger"), "fark": _YOK if yilsiz else f.get("deger"),
            "neden": x.get("reason") or (_YOK if x.get("status") == "hesaplandi" else None)}


def _yg_alicilar(r: dict) -> Optional[str]:
    if "alicilar" in r:
        return ", ".join(a.get("ad") or "" for a in r.get("alicilar") or []) or None
    return r.get("alici")


def _yonetici_tablolari(bl: dict, kd: dict, so: dict, ad_gizli: bool,
                        year=None) -> Tuple[EkranTablosu, List[EkranTablosu]]:
    gosterge = EkranTablosu("Göstergeler", [
        ("Gösterge", "text", 30, _g("ad")), ("Durum", "text", 14, _g("durum")), ("Değer", "num", 16, _g("deger")),
        ("Birim", "text", 10, _g("birim")), ("Önceki yıl", "num", 14, _g("onceki")), ("Fark", "num", 12, _g("fark")),
        ("Neden", "text", 50, _g("neden"))], [
        _yg_gosterge("Sipariş birleştirme fırsatı", bl, bl.get("grup"), "grup", year),
        _yg_gosterge("Kural dışı harcama", kd, kd.get("pay_pct"), "%", year),
        _yg_gosterge("Seri onay", so, so.get("seri"), "seri", year)],
        [bl.get("fark_kurali") or FARK_KURALI_YOK, f"Fark: artış kötüleşmedir; “{_YOK}” = yıl seçili değil (karşılaştırma yok); veri yok = önceki yıl verisi yok."])
    alici = [] if ad_gizli else [("Alıcı", "text", 28, _yg_alicilar)]
    birlestirme = EkranTablosu("Sipariş birleştirme", [
        ("Firma", "text", 24, _g("company_name")), ("Tedarikçi", "text", 30, _g("supplier_name")),
        ("Başlangıç", "date", 12, _g("baslangic")), ("Bitiş", "date", 12, _g("bitis")),
        ("Sipariş", "int", 10, _g("siparis")), ("Toplam (TL)", "money", 16, _g("toplam_try")),
        ("Kur yok sipariş", "int", 12, _g("kur_yok_siparis")),
        ("Siparişler", "text", 40, lambda r: ", ".join(str(s.get("order_no")) for s in r.get("siparisler") or []))]
        + alici, bl.get("rows") or [],
        [x for x in ((bl.get("basis") or {}).get("kural"), None if bl.get("status") == "hesaplandi" else bl.get("reason")) if x])
    kd_parca = [_olcu(ad, (kd.get(k) or {}).get("tutar_try"), "TL") for k, ad in
                (("teklifsiz", "Teklifsiz"), ("onaysiz", "Onaysız"), ("ikisi_yok", "İkisi de yok"),
                 ("toplam", "Toplam"), ("baglanamaz", "Teklif bağı sınanamadı (sayılmaz)"),
                 ("olasi", "Olası teklif (sayılmaz)"))] + [_olcu("Harcama payı", kd.get("pay_pct"), "%")]
    kural_disi_ozet = EkranTablosu("Kural dışı özet", _KART_SUTUN,
                                   kd_parca if kd.get("status") == "hesaplandi" else _hesaplanmadi(
                                       {"neden": kd.get("reason"), "durum": kd.get("status")}),
                                   [x for x in ((kd.get("basis") or {}).get("kural"),) if x])
    kural_disi = EkranTablosu("Kural dışı harcama", [
        ("Sipariş", "text", 16, _g("order_no")), ("Tarih", "date", 12, _g("tarih")),
        ("Firma", "text", 24, _g("company_name")), ("Tedarikçi", "text", 30, _g("supplier_name")),
        ("Tür", "text", 14, lambda r: {"teklifsiz": "teklifsiz", "onaysiz": "onaysız", "ikisi_yok": "ikisi de yok",
                                        "karma": "karma"}.get(r.get("tur"), r.get("tur"))),
        ("Kalem", "int", 8, _g("kalem")), ("Tutar (TL)", "money", 16, _g("tutar_try"))] + alici, kd.get("rows") or [])
    seri = EkranTablosu("Seri onay", [
        ("Onaylayan", "text", 26, _g("onaylayan")), ("Firma", "text", 24, _g("company_name")),
        ("Başlangıç", "text", 16, _g("baslangic")), ("Bitiş", "text", 16, _g("bitis")), ("Onay", "int", 8, _g("onay")),
        ("Toplam (TL)", "money", 16, _g("toplam_try")), ("Kur yok sipariş", "int", 12, _g("kur_yok_siparis")),
        ("Siparişler", "text", 40, lambda r: ", ".join(str(s.get("order_no")) for s in r.get("siparisler") or []))],
        so.get("rows") or [],
        [x for x in ((so.get("basis") or {}).get("kural"), None if so.get("status") == "hesaplandi" else so.get("reason")) if x])
    return gosterge, [birlestirme, kural_disi_ozet, kural_disi, seri]


FARK_KURALI_YOK = "fark = seçili yıl − önceki yıl"


@router.get("/yonetici.xlsx")
def export_yonetici(request: Request, year: Optional[int] = None, company_id: Optional[int] = None,
                    user: dict = Depends(get_current_user)):
    """Yönetici Göstergeleri panosu → Excel (Tur 60-A): Göstergeler · Sipariş birleştirme · Kural dışı · Seri onay.
    Kapı: ekran `yonetici` (GİZLİ) VE export.excel — izin yoksa 403 ekran_kapali (ESLEME). Veri kartların uçlarıyla
    AYNI fonksiyon (`yonetici._kart`: kişi izni + satınalmacı adı gizleme dahil); ad gizli rolde Alıcı sütunu yok."""
    from app.database import satinalmaci_gizli
    from app.routers import yonetici as Y
    Y._denetle(request, user, "excel", year, company_id, kart="pano")
    bl = Y._kart(Y.birlestirme_hesapla, "birlestirme", user, year, company_id)
    kd = Y._kart(Y.kural_disi_hesapla, "kural-disi", user, year, company_id)
    so = Y._kart(Y.seri_onay_hesapla, "seri-onay", user, year, company_id)
    ana, ek = _yonetici_tablolari(bl, kd, so, satinalmaci_gizli(), year)
    return ekran_tablosu_xlsx(request, user, ekran="yonetici", baslik="Yönetici Göstergeleri", tablo=ana,
                              suzgec={"yıl": year, "firma_id": company_id}, ek_tablolar=ek,
                              kisa_baslik=True)  # Tur 65-A: kısa başlık + Açıklamalar


# ── Tur 60-A2: Yönetici › Pazarlık hazırlık kartı · Kategori yöneticisi paneli (varlık seçimli; her kart ayrı sayfa) ──
def _endeks_son(s: Optional[dict]) -> Optional[float]:
    """Sepet endeksinin son ay değeri — sunucunun kendi `son` alanı (analiz_ekranlari.sepet_endeksi); YALNIZ
    durum hesaplandı iken. DOGRULAMA-60A2 B1: hesaplanamamış ("yetersiz") endeks HİÇBİR yerde 100 yazılmaz → None."""
    s = s or {}
    return s.get("son") if s.get("durum") == "hesaplandi" else None


def _endeks_notu(ad: str, s: Optional[dict]) -> Optional[str]:
    d = (s or {}).get("durum")
    if d == "hesaplandi":
        return None
    return f"{ad} endeksi hesaplanmadı: {'yetersiz veri' if d == 'yetersiz' else 'veri yok'} (değer yazılmadı, 100 değildir)."


def _endeks_seri(s: Optional[dict]) -> list:
    """Hesaplanmamış seri ekranda çizilmez → ay değerleri boş (veri yok)."""
    s = s or {}
    return list(s.get("degerler") or []) if s.get("durum") == "hesaplandi" else []


def _pazarlik_tablolari(p: dict) -> Tuple[EkranTablosu, List[EkranTablosu]]:
    ad = (p.get("tedarikci") or {}).get("ad") or f"#{(p.get('tedarikci') or {}).get('id')}"
    fe = p.get("fiyat_endeksi") or {}
    t, g = fe.get("tedarikci") or {}, fe.get("grup") or {}
    t_seri, g_seri = _endeks_seri(t), _endeks_seri(g)
    e = p.get("ekler") or {}
    otif = ((p.get("teslim") or {}).get("scores") or {}).get("delivery")
    cz = p.get("cuzdan_payi") or {}
    cz_satir = cz.get("satirlar") or [] if cz.get("durum") == "hesaplandi" else []
    cz_buyuk = sorted(cz_satir, key=lambda r: -(r.get("harcama_try") or 0))[0] if cz_satir else {}
    son = e.get("son_siparis") or {}
    vade = e.get("vade")
    kd = e.get("kardes") or {}
    ozet = [_olcu("Tedarikçi", ad, "—"), _olcu("Harcama", (p.get("hacim") or {}).get("toplam_try"), "TL"),
            _olcu("Cüzdan payı", cz_buyuk.get("pay_pct"), f"% · {cz_buyuk['grup']}" if cz_buyuk.get("grup") else "%"),
            _olcu("Fiyat endeksi (son ay)", _endeks_son(t), "ilk ay = 100"),
            _olcu("Diğerleri endeksi (son ay)", _endeks_son(g), "ilk ay = 100"),
            _olcu("Fiyat değişimi", t.get("degisim_pct") if t.get("durum") == "hesaplandi" else None, "%"),
            _olcu("OTIF", otif, "%"), _olcu("Teslim süresi", e.get("teslim_suresi_gun"), "gün"),
            _olcu("Açık gecikmiş", e.get("acik_gecikmis_siparis"), "sipariş"),
            _olcu("Son sipariş", son.get("tarih"), son.get("order_no") if son else _YOK), _olcu("Segment", e.get("segment"), "—"),
            _olcu("Kardeşte daha ucuz ürün", kd.get("daha_ucuz_urun"), "ürün")]
    if vade:     # ekran: Vade YALNIZ veri varsa (sütun boşsa şeritte hiç yok)
        ozet.append(_olcu("Vade", vade.get("en_sik"), f"{vade.get('siparis')} / {vade.get('siparis_toplam')} sipariş"))
    ana = EkranTablosu("Pazarlık özeti", _KART_SUTUN, ozet,
                       [x for x in ((e.get("basis") or {}).get("vade"),) if x])
    aylar = fe.get("aylar") or []
    endeks = EkranTablosu("Fiyat endeksi", [
        ("Ay", "text", 10, _g("ay")), ("Tedarikçi", "num", 12, _g("t")), ("Diğerleri", "num", 12, _g("g"))],
        [{"ay": a, "t": t_seri[i] if i < len(t_seri) else None, "g": g_seri[i] if i < len(g_seri) else None}
         for i, a in enumerate(aylar)],
        ["İlk ay = 100 · TL tutar ağırlıklı sepet; boş ay: yetersiz ürün çifti (köprülenmez)."]
        + [n for n in (_endeks_notu("Tedarikçi", t), _endeks_notu("Diğerleri", g)) if n])
    hacim = EkranTablosu("Hacim", [("Ay", "text", 10, _g("month")), ("Harcama (TL)", "money", 18, _g("total_spend"))],
                         (p.get("hacim") or {}).get("aylik") or [], ["24 ay · TL."])
    teslim = EkranTablosu("Teslim", _KART_SUTUN, [
        _olcu("OTIF", otif, "%"), _olcu("Teslim süresi", e.get("teslim_suresi_gun"), "gün"),
        _olcu("Açık gecikmiş sipariş", e.get("acik_gecikmis_siparis"), "sipariş")],
        [x for x in ((e.get("basis") or {}).get(k) for k in ("teslim_suresi", "acik_gecikmis")) if isinstance(x, str)])
    cuzdan = EkranTablosu("Cüzdan payı", [
        ("Grup", "text", 30, _g("grup")), ("Pay %", "num", 10, _g("pay_pct")), ("Harcama (TL)", "money", 18, _g("harcama_try"))],
        cz_satir if cz.get("durum") == "hesaplandi" else [
            {"grup": "Hesaplanmadı", "pay_pct": None, "harcama_try": None, "neden": cz.get("neden")}],
        [x for x in (cz.get("kural"), None if cz.get("durum") == "hesaplandi" else cz.get("neden")) if x])
    kardes = EkranTablosu("Kardeş firma fiyatları", [
        ("Ürün", "text", 34, _g("product_name")), ("Firma", "text", 24, _g("firma")),
        ("Son birim fiyat", "fiyat", 14, _g("son_fiyat")), ("Para birimi", "text", 10, _g("currency")),
        ("Son tarih", "date", 12, _g("son_tarih")), ("Kardeş firma", "text", 24, _g("kardes_firma")),
        ("Kardeş tedarikçi", "text", 30, _g("kardes_tedarikci")), ("Birim fiyat", "fiyat", 14, _g("kardes_birim_fiyat")),
        ("Kardeş tarih", "date", 12, _g("kardes_tarih")), ("Fark %", "num", 10, _g("fark_pct")),
        ("Daha ucuz", "text", 10, lambda r: "evet" if r.get("daha_ucuz") else "hayır")], kd.get("rows") or [],
        [x for x in (kd.get("kural"), None if kd.get("rows") else kd.get("neden"),
                     "Ekran ilk 10 satırı gösterir; Excel tamamını verir.") if x])
    return ana, [endeks, hacim, teslim, cuzdan, kardes]


@router.get("/yonetici/pazarlik/{supplier_id}.xlsx")
def export_yonetici_pazarlik(supplier_id: int, request: Request, year: Optional[int] = None,
                             company_id: Optional[int] = None, user: dict = Depends(get_current_user)):
    """Yönetici › Pazarlık hazırlık kartı → Excel (Tur 60-A2): her kart ayrı sayfa. Kapı: ekran `yonetici` (GİZLİ) VE
    export.excel (ESLEME). Veri ekranın ucu `/api/yonetici/pazarlik/{id}` ile AYNI fonksiyon (`pazarlik_karti`:
    görünmeyen tedarikçi = olmayanla aynı 404); kartta satınalmacı adı yok. Boş "veri yok" (0 değil)."""
    from app.routers import yonetici as Y
    Y._denetle(request, user, "excel", year, company_id, kart="pazarlik", supplier_id=supplier_id)
    ana, ek = _pazarlik_tablolari(Y.pazarlik_karti(supplier_id, year, company_id))
    return ekran_tablosu_xlsx(request, user, ekran="yonetici-pazarlik", baslik="Pazarlık hazırlık kartı", tablo=ana,
                              suzgec={"yıl": year, "firma_id": company_id, "tedarikçi_id": supplier_id}, ek_tablolar=ek,
                              kisa_baslik=True)  # Tur 65-A: kısa başlık + Açıklamalar


def _kategori_tablolari(k: dict) -> Tuple[EkranTablosu, List[EkranTablosu]]:
    h, t, hhi = k.get("harcama") or {}, k.get("tedarikci") or {}, k.get("hhi") or {}
    liste = t.get("liste") or []
    ilk3 = liste[:3]
    ilk3_pay = round(sum(x["pay_pct"] for x in ilk3), 1) if ilk3 and all(
        x.get("pay_pct") is not None for x in ilk3) else None          # ekran: ilk 3'ün hepsi paylıysa
    eg = k.get("fiyat_egilimi") or {}
    en = eg.get("endeks")
    en = en if isinstance(en, dict) else {}
    endeks = _endeks_seri(en)          # B1: hesaplanmamış seri yazılmaz (ilk ayın 100'ü "değişim yok" demek olurdu)
    ts, kc = k.get("tasarruf") or {}, k.get("kacan_tasarruf") or {}
    tasarruf_tl = (ts.get("try") or {}).get("tutar")
    yogun = hhi.get("yogun")
    ozet = [_olcu("Kategori", (k.get("kategori") or {}).get("ad"), "—"),
            _olcu("Alt kategori", (k.get("kategori") or {}).get("alt_kategori_sayisi"), "dahil"),
            _olcu("Harcama", h.get("tutar_try"), "TL"), _olcu("Kalem", h.get("kalem"), "kalem"),
            _olcu("Kur yok", h.get("kur_yok_kalem"), "kalem"), _olcu("Tedarikçi", t.get("sayi"), "tedarikçi"),
            _olcu("İlk 3", ilk3_pay, "%"),
            _olcu("Yoğunlaşma (HHI)", hhi.get("deger"),
                  _YOK if yogun is None else ("eşik üstü" if yogun else "eşik altı")),
            _olcu("HHI eşiği", hhi.get("esik"), "Ayarlar › Eşikler"),
            _olcu("Fiyat endeksi (son ay)", _endeks_son(en), "ilk ay = 100"),
            _olcu("Tasarruf", tasarruf_tl, "TL")]
    ana = EkranTablosu("Kategori özeti", _KART_SUTUN, ozet,
                       [x for x in (None if k.get("status") == "hesaplandi" else f"veri yok — {k.get('reason') or ''}".rstrip(" —"),
                                    (k.get("basis") or {}).get("kural")) if x])
    pay = EkranTablosu("Tedarikçi payı", [
        ("Tedarikçi", "text", 34, _g("supplier_name")), ("Harcama (TL)", "money", 18, _g("tutar_try")),
        ("Pay %", "num", 10, _g("pay_pct"))], liste[:6],
        ["Ekran ilk 6 tedarikçiyi gösterir; tamamı “Tedarikçiler” sayfasında.",
         "HHI = Σ (tedarikçi payı %)² · 0–10.000; eşik Ayarlar › Eşikler."])
    aylar = eg.get("aylar") or []
    fiyat = EkranTablosu("Fiyat endeksi", [("Ay", "text", 10, _g("ay")), ("Endeks", "num", 12, _g("e"))],
                         [{"ay": a, "e": endeks[i] if i < len(endeks) else None} for i, a in enumerate(aylar)],
                         [x for x in ("İlk ay = 100.", _endeks_notu("Kategori", en), eg.get("kural")) if x])
    kacan_ok = kc.get("durum") == "hesaplandi"
    tasarruf = EkranTablosu("Tasarruf", _KART_SUTUN, [
        _olcu("Teklifle sağlanan", tasarruf_tl, "TL"),
        _olcu("Kaçan · en düşük seçilmedi", kc.get("tutar_try") if kacan_ok else None,
              "TL" if kacan_ok else (kc.get("neden") or kc.get("durum"))),
        _olcu("Kaçan kalem", kc.get("kalem") if kacan_ok else None, "kalem"),
        _olcu("Kaçan ürün", kc.get("urun") if kacan_ok else None, "ürün")],
        [x for x in (ts.get("kural"), ts.get("neden"), f"Kaçan: {kc['kural']}" if kc.get("kural") else None) if x])
    a24 = k.get("aylik_24") or {}
    aylik = EkranTablosu("Aylık harcama", [
        ("Ay", "text", 10, _g("ay")), ("Harcama (TL)", "money", 18, _g("tutar_try")), ("Kalem", "int", 10, _g("kalem")),
        ("Kur yok kalem", "int", 12, _g("kur_yok_kalem"))], a24.get("aylar") or [],
        [x for x in (a24.get("kural"),) if x])
    tedarikciler = EkranTablosu("Tedarikçiler", [
        ("Tedarikçi", "text", 34, _g("supplier_name")), ("Harcama (TL)", "money", 18, _g("tutar_try")),
        ("Pay %", "num", 10, _g("pay_pct")), ("Tek kaynak ürün", "int", 14, _g("tek_kaynak_urun")),
        ("OTIF %", "num", 10, _g("otif_pct")), ("OTIF kalem", "int", 12, _g("otif_kalem"))], liste,
        [x for x in (t.get("tek_kaynak_kurali"), t.get("otif_kurali")) if x])
    return ana, [pay, fiyat, tasarruf, aylik, tedarikciler]


@router.get("/yonetici/kategori/{category_id}.xlsx")
def export_yonetici_kategori(category_id: int, request: Request, year: Optional[int] = None,
                             company_id: Optional[int] = None, user: dict = Depends(get_current_user)):
    """Yönetici › Kategori yöneticisi paneli → Excel (Tur 60-A2): her kart ayrı sayfa. Kapı: ekran `yonetici` (GİZLİ)
    VE export.excel (ESLEME). Veri ekranın ucu `/api/yonetici/kategori/{id}` ile AYNI fonksiyon (`kategori_paneli`);
    panelde satınalmacı adı yok. Boş "veri yok" (0 değil)."""
    from app.routers import yonetici as Y
    Y._denetle(request, user, "excel", year, company_id, kart="kategori", category_id=category_id)
    conn = get_db()
    try:
        k = Y.kategori_paneli(conn, category_id, year, company_id)
    finally:
        conn.close()
    ana, ek = _kategori_tablolari(k)
    return ekran_tablosu_xlsx(request, user, ekran="yonetici-kategori", baslik="Kategori yöneticisi paneli", tablo=ana,
                              suzgec={"yıl": year, "firma_id": company_id, "kategori_id": category_id}, ek_tablolar=ek,
                              kisa_baslik=True)  # Tur 65-A: kısa başlık + Açıklamalar


# Ekran Excel uçları → sekmeleri (sekmesiz pano: boş). Detektörler bu kayıttan gezer.
EKRAN_EXCEL_UCLARI = {
    "/api/export/ozet.xlsx": (),         # Tur 52b P2: Özet panosu, her kart ayrı sayfa
    "/api/export/risk.xlsx": RISK_SEKMELERI,
    "/api/export/uyum.xlsx": (),
    "/api/export/performans.xlsx": (),
    "/api/export/mali-isler.xlsx": (),
    "/api/export/harcama.xlsx": (),      # 19A2
    "/api/export/fiyat.xlsx": (),
    "/api/export/portfoy.xlsx": (),
    "/api/export/kesfet.xlsx": (),
    "/api/export/nakliye.xlsx": (),      # Tur 60-A: Analizler › Nakliye panosu
    "/api/export/veri-kapsami.xlsx": (), # Tur 60-A: Analizler › Veri kapsamı
    "/api/export/yonetici.xlsx": (),     # Tur 60-A: Yönetici Göstergeleri (gizli ekran)
    "/api/export/yonetici/pazarlik/{supplier_id}.xlsx": (),   # Tur 60-A2: Yönetici › Pazarlık hazırlık kartı
    "/api/export/yonetici/kategori/{category_id}.xlsx": (),   # Tur 60-A2: Yönetici › Kategori yöneticisi paneli
}
