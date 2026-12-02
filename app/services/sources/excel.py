"""Excel / CSV dosya bağlayıcısı (ilk bağlayıcı; eski `importer._read_file` buraya taşındı)."""
import codecs
import csv
import datetime as _dt
import html
import io
import logging
import os
import posixpath
import re
import zipfile
import zlib
from typing import Any, Dict, List, Optional, Tuple

from app.services.sources.base import Kaynak, KaynakHatasi

try:
    import openpyxl
    HAS_OPENPYXL = True
except ImportError:  # pragma: no cover
    HAS_OPENPYXL = False

# Tur 94-G B2: zip bombası kalkanı — Excel kabı açılmadan önce merkez dizinde beyan edilen boyutlara bakılır
ZIP_ACIK_TAVAN = 1024 ** 3                  # tüm üyelerin açılmış toplamı
ZIP_ORAN_TAVAN = 200                        # üye başına açılmış / sıkıştırılmış
ZIP_ORAN_ESIK = 1024 * 1024                 # bundan küçük üyede oran bakılmaz (küçük üye bellek patlatamaz)
ZIP_BOMBA_METNI = "Dosya bozuk ya da çok büyük (açılınca sınırı aşıyor) — Excel'de açıp yeniden kaydedin"


def _zip_asiri(z: zipfile.ZipFile) -> bool:
    toplam = 0
    for i in z.infolist():
        toplam += i.file_size
        if toplam > ZIP_ACIK_TAVAN:
            return True
        if i.file_size > ZIP_ORAN_ESIK and i.file_size > ZIP_ORAN_TAVAN * max(i.compress_size, 1):
            return True
    return False


# Tur 94-G H4: açılabilen zip kabında üye okunurken bozukluk (yalan boyut başlığı → CRC, bozuk deflate, kesik akış).
# Kap hiç açılamıyorsa (zip değil / kesik dosya) bu sınıf DEĞİL: o durumun metni "Dosya okunamadı" kalır (Tur 18E3).
ZIP_UYE_HATALARI = (zipfile.BadZipFile, zlib.error, EOFError)


def _zip_durumu(kaynak) -> Optional[bool]:
    """None = zip kabı açılamıyor; True = sınırı aşıyor (bomba); False = açılabilir, sınır içinde."""
    try:
        z = zipfile.ZipFile(io.BytesIO(kaynak) if isinstance(kaynak, (bytes, bytearray)) else kaynak)
    except Exception:
        return None
    with z:
        return _zip_asiri(z)


def zip_bombasi_mi(kaynak) -> bool:
    """`kaynak` bayt ya da dosya yolu. Zip değilse False (OLE2 .xls / bozuk dosyanın nedenini asıl okuma söyler)."""
    return _zip_durumu(kaynak) is True


class ExcelKaynak(Kaynak):
    """xlsx/xls/csv dosyası. Parametre: `sayfa` (Excel sayfa adı; verilmezse etkin sayfa — eski davranış).
    CSV: `csv_oku` — kodlama utf-8 (BOM'lu/BOM'suz), UTF-16 BOM'lu, ANSI görünümlü dosyada Türkçe Windows cp1254 (`csv_metni`), ayraç virgül / noktalı virgül /
    sekme sezgisi (19C ek: Türkçe Excel'in "CSV" çıktısı noktalı virgüllüdür). Virgüllü dosyada eski davranış aynen."""

    def __init__(self, yol: str, suffix: Optional[str] = None, ad: Optional[str] = None):
        self.yol = yol
        self.suffix = (suffix or os.path.splitext(yol)[1]).lower()
        self.ad = ad or os.path.basename(yol)
        self.tur = "csv" if self.suffix == ".csv" else "excel"

    def _excel_mi(self) -> bool:
        return self.suffix in (".xlsx", ".xls")

    def _wb(self):
        if not HAS_OPENPYXL:
            raise RuntimeError("openpyxl kurulu değil: pip install openpyxl")
        durum = _zip_durumu(self.yol)
        if durum:                                    # 94-G B2: açmadan önce (yükleme uçları ayrıca denetler)
            raise KaynakHatasi(ZIP_BOMBA_METNI)
        try:
            return openpyxl.load_workbook(self.yol, read_only=True, data_only=True)
        except ZIP_UYE_HATALARI:
            if durum is None:                        # kap açılamıyor: bugünkü "Dosya okunamadı" yolu
                raise
            raise KaynakHatasi(ZIP_BOMBA_METNI)      # 94-G H4: üye bozuk

    def sayfalar(self) -> List[str]:
        """Çok sayfalı Excel: sayfa adları (sırasıyla). CSV: boş liste."""
        if not self._excel_mi():
            return []
        wb = self._wb()
        try:
            return list(wb.sheetnames)
        finally:
            wb.close()

    def etkin_sayfa(self) -> Optional[str]:
        if not self._excel_mi():
            return None
        wb = self._wb()
        try:
            return wb.active.title if wb.active is not None else None
        finally:
            wb.close()

    def _ham(self, parametreler: Dict[str, Any]) -> List[List[Any]]:
        if self._excel_mi():
            wb = self._wb()
            try:
                sayfa = parametreler.get("sayfa")
                if sayfa:
                    if sayfa not in wb.sheetnames:
                        raise KaynakHatasi(f"Sayfa bulunamadı: {sayfa}")
                    ws = wb[sayfa]
                else:
                    ws = wb.active
                try:
                    return [list(row) for row in ws.iter_rows(values_only=True)]
                except ZIP_UYE_HATALARI:             # 94-G H4: sayfa üyesi bozuk (kap açıldı)
                    raise KaynakHatasi(ZIP_BOMBA_METNI)
            finally:
                wb.close()
        return csv_oku_dosya(self.yol)


CSV_AYRACLAR = (",", ";", "\t")
_AYRAC_ORNEK = 50
_AYRAC_TERCIH = {";": 2, "\t": 1, ",": 0}


# Geçerli utf-8 çok baytlı dizi (RFC 3629; aşırı uzun / vekil / 10FFFF üstü hariç)
_UTF8_COK_BAYT = re.compile(
    rb"[\xc2-\xdf][\x80-\xbf]|\xe0[\xa0-\xbf][\x80-\xbf]|[\xe1-\xec\xee\xef][\x80-\xbf]{2}|\xed[\x80-\x9f][\x80-\xbf]"
    rb"|\xf0[\x90-\xbf][\x80-\xbf]{2}|[\xf1-\xf3][\x80-\xbf]{3}|\xf4[\x80-\x8f][\x80-\xbf]{2}")


def csv_metni(icerik: bytes) -> str:
    """CSV baytları → metin. UTF-16 BOM'lu (Excel "Unicode Metin") → utf-16. Yoksa utf-8 (BOM düşer). utf-8 çözülemezse
    Türkçe Windows kod sayfasına (cp1254, Excel'in ANSI CSV'si) YALNIZ dosya ANSI gibi görünürken düşülür: BOM'u ya da
    geçerli utf-8 çok baytlı dizisi olan dosya bozuk/karışık utf-8'dir → okuma hatası (19E B2: karışık kodlamada tüm dosya
    cp1254 çözülüp mojibake sessizce yazılıyordu). cp1254 katı: tanımsız bayt da okuma hatasıdır ('?' ile sessiz değil)."""
    if icerik.startswith((b"\xff\xfe", b"\xfe\xff")):
        return icerik.decode("utf-16")
    try:
        return icerik.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        _ansi_degilse_hata(icerik, e)
        return icerik.decode("cp1254")


def _ansi_degilse_hata(icerik: bytes, e: UnicodeDecodeError) -> None:
    """DENETIM-19E O1: ANSI'de büyük Türkçe harf + ’ ” ° gibi bayt çifti tesadüfen geçerli utf-8 dizisi olur
    ("“GÜVENÇ”"). Karar çoğunlukla: geçerli dizi sayısı, hiçbir diziye girmeyen yüksek bayttan fazlaysa dosya
    utf-8'dir (içinde bozuk bayt var) → hata; değilse ANSI (ş/ı/ğ = FE/FD/F0 asla geçerli utf-8 başı değildir)."""
    dizi, ortusen = 0, 0
    for m in _UTF8_COK_BAYT.finditer(icerik):
        dizi += 1
        ortusen += m.end() - m.start()
    yetim = sum(1 for b in icerik if b >= 0x80) - ortusen
    if icerik.startswith(b"\xef\xbb\xbf") or dizi > yetim:
        raise UnicodeDecodeError(e.encoding, e.object, e.start, e.end,
                                 "bozuk utf-8 (karışık kodlama: utf-8 içinde çözülemeyen bayt)") from None


_PARCA = 1 << 20


def csv_kodlamasi(icerik: bytes) -> str:
    """`csv_metni` ile AYNI karar, metni bellekte kurmadan (Tur 20-D bellek): utf-8 parça parça doğrulanır, çıktı atılır.
    Dönen: dosyanın açılacağı kodlama adı; bozuk/karışık kodlamada aynı UnicodeDecodeError."""
    if icerik.startswith((b"\xff\xfe", b"\xfe\xff")):
        return "utf-16"
    d = codecs.getincrementaldecoder("utf-8-sig")()
    try:
        for i in range(0, len(icerik), _PARCA):
            d.decode(icerik[i:i + _PARCA])
        d.decode(b"", final=True)
        return "utf-8-sig"
    except UnicodeDecodeError:
        try:                                     # hata nesnesi `csv_metni` ile birebir olsun (tüm içerik üzerinde)
            icerik.decode("utf-8-sig")
        except UnicodeDecodeError as e:
            _ansi_degilse_hata(icerik, e)
        return "cp1254"


def _onek_satirlari(metin: str, n: int) -> List[str]:
    """`metin.splitlines()`in ilk n DOLU satırı — tüm metni bölmeden (Tur 20-D bellek; B7: 34 MB dosyada tüm satır
    listesi kuruluyordu). Önek ikiye katlanarak büyür; önek metnin sonu değilse son (yarım olabilecek) satır sayılmaz."""
    boy = 1 << 16
    while True:
        parca = metin[:boy]
        tam = len(parca) >= len(metin)
        satirlar = parca.splitlines()
        if not tam:
            satirlar = satirlar[:-1]
        dolu = [s for s in satirlar if s.strip()]
        if tam or len(dolu) >= n:
            return dolu[:n]
        boy *= 2


def csv_ayraci(metin: str) -> str:
    """Ayraç sezgisi — ilk dolu satırlarda (en çok 50) her aday ayraçla okunur: başlık satırı ≥2 sütun vermeli.
    Satırların en az yarısını başlıkla AYNI sütun sayısında bölen aday "tutarlı"dır; tutarlılar arasında başlığı çok
    sütuna bölen kazanır, sonra tutarlılık oranı, eşitlikte virgül (eski varsayılan). Türkçe ondalık virgül ("10,50")
    noktalı virgüllü dosyada virgülü tutarsız yapar — sezgi bu yüzden sütun tutarlılığına bakar. 19E B5: oran önce
    gelince tek eksik alanlı satır, başlığı virgülle 2'ye bölünen ';' dosyasında virgülü seçtiriyordu."""
    ornek = _onek_satirlari(metin, _AYRAC_ORNEK)
    if not ornek:
        return ","
    en, en_puan = ",", None
    for d in CSV_AYRACLAR:
        uz = [len(r) for r in csv.reader(io.StringIO("\n".join(ornek)), delimiter=d)]
        if not uz or uz[0] < 2:
            continue
        veri = uz[1:]                       # DENETIM-19E O2: başlık kendi oranına girmez (başlık + 1 satırda her aday %50'yi geçiyordu)
        oran = sum(1 for u in veri if u == uz[0]) / len(veri) if veri else 1.0
        # İki aday da tutarlıysa dosya iki türlü de bölünebiliyor demektir ("Kod;Not (renk, beden)"): tercih ';' → sekme
        # → ',' (Türkçe Excel ';' yazar; virgüllü dosyada ';' başlığı ≥2'ye bölüp satırların çoğunda aynı sayıda nadiren geçer).
        puan = (oran >= 0.5, _AYRAC_TERCIH[d], uz[0], oran)
        if en_puan is None or puan > en_puan:
            en, en_puan = d, puan
    return en


def csv_oku(icerik: bytes) -> List[List[Any]]:
    """TEK CSV okuyucusu (önizleme, paket, uygulama hepsi `ExcelKaynak._ham` üzerinden buraya gelir)."""
    metin = csv_metni(icerik)
    return [list(row) for row in csv.reader(_satirlar(metin), delimiter=csv_ayraci(metin))]


_SATIR_SONU = re.compile(r"\r\n|\r|\n")


def _satirlar(metin: str):
    """`io.StringIO(metin, newline=None)` satırlarıyla birebir (\\r\\n ve \\r → \\n), metnin kopyasını kurmadan
    (Tur 20-D bellek: StringIO tüm metni karakter başına 4 baytlık iç tampona kopyalıyordu)."""
    i = 0
    for m in _SATIR_SONU.finditer(metin):
        yield metin[i:m.start()] + "\n"
        i = m.end()
    if i < len(metin):
        yield metin[i:]


def csv_oku_dosya(yol: str) -> List[List[Any]]:
    """Dosyadan CSV (Tur 20-D bellek, DENETIM-19C B7): kodlama baytlardan bir kez karar verilir (`csv_metni` ile aynı
    kural), baytlar bırakılır; dosya metin kipinde (evrensel satır sonu = StringIO(newline=None)) AKIŞLA okunur —
    tüm metin, satır listesi ya da StringIO kopyası bellekte kurulmaz. Sonuç `csv_oku(dosya baytları)` ile birebir."""
    with open(yol, "rb") as f:
        icerik = f.read()
    kod = csv_kodlamasi(icerik)
    del icerik
    with open(yol, encoding=kod, newline=None) as f:
        onek = f.read(1 << 16)
        while True:                              # ayraç sezgisi: ilk 50 dolu satıra yetecek önek (splitlines ile aynı)
            dolu = [s for s in onek.splitlines()[:-1] if s.strip()]
            parca = f.read(len(onek)) if len(dolu) < _AYRAC_ORNEK else ""
            if not parca:
                break
            onek += parca
        ayrac = csv_ayraci(onek)
        del onek
        f.seek(0)
        return [list(row) for row in csv.reader(f, delimiter=ayrac)]


# ─── T17G: önizleme için hızlı .xlsx okuyucu (python-calamine) ───────────────────────────────────────────────────────
# YALNIZ önizleme kullanır; uygulama (importer) openpyxl'de kalır. Sözleşme: çıktı `ExcelKaynak._ham` (openpyxl
# read_only + values_only) ile BİREBİR aynı liste-listesi — aynı satır sayısı, aynı satır uzunlukları, aynı değer ve
# tür. calamine'in farklı verdiği her şey ya normalleştirilir ya da dosya openpyxl'e düşer (HizliOkumaYok + günlük):
#   - boş hücre: calamine "" → None · tarih: gece yarısı calamine date → datetime (openpyxl her zaman datetime)
#   - sayı: calamine her sayıyı float verir; openpyxl XML metninde '.'/'e' yoksa int → |v| < 1e15 tam float → int.
#     Metinde '5.0' / '5.' / üslü / 16+ haneli sayı varsa (int↔float ayrımı kaybolur) → openpyxl.
#   - satır yapısı: <dimension> varsa openpyxl her satırı max sütuna tamamlar ve max satırda keser; yoksa satır = son
#     <c> öğesine kadar → değersiz (<c/>, değersiz formül) hücre varsa → openpyxl, yoksa sondaki None'lar kırpılır.
#     Son <row> öğesi değerli son satırdan ilerideyse openpyxl boş satır da verir → kuyruk taramasıyla aynı sayıda.
#   - openpyxl'in ayrı yorumladığı türler: hata hücresi (t="e"), ISO tarih (t="d"), boş metin, _xHHHH_ kaçışı, CR,
#     1904 takvimi, süre biçimi, özel tarih biçiminde kural farkı ihtimali → openpyxl.
_log = logging.getLogger(__name__)

try:
    import python_calamine as _pc
    HAS_CALAMINE = True
except Exception:  # pragma: no cover — kurulum yoksa önizleme openpyxl ile (kayıtlı düşüş)
    _pc = None
    HAS_CALAMINE = False

DUSUS: Dict[str, int] = {}          # neden → sayı (openpyxl'e düşüş kaydı; günlüğe de yazılır)
_TAM_SINIR = 1e15


class HizliOkumaYok(Exception):
    """Hızlı okuyucu bu dosyada openpyxl ile birebir aynı sonucu garanti edemiyor — çağıran openpyxl'e düşer."""


def dusus_kaydet(neden: str, ad: str = "") -> None:
    DUSUS[neden] = DUSUS.get(neden, 0) + 1
    _log.warning("Önizleme hızlı okuyucu kullanılmadı, openpyxl'e düşüldü (%s): %s", neden, ad)


_RE_SHEET = re.compile(r"<(?:\w+:)?sheet\b([^>]*?)/?>")
_RE_ATTR = re.compile(r'([\w:]+)\s*=\s*"([^"]*)"')
_RE_VIEW = re.compile(r"<(?:\w+:)?workbookView\b([^>]*)>")
_RE_REL = re.compile(r"<(?:\w+:)?Relationship\b([^>]*?)/?>")
_RE_DIM = re.compile(rb'<(?:\w+:)?dimension\b[^>]*\bref="([^"]*)"')
_RE_ROW = re.compile(rb"<(?:\w+:)?row\b([^>]*)>")
_RE_R = re.compile(rb'\br="(\d+)"')
_RE_NUMFMT = re.compile(r'<(?:\w+:)?numFmt\b[^>]*\bformatCode="([^"]*)"')
_RE_BOS_METIN = re.compile(rb"<(?:\w+:)?t(?:\s[^>]*)?(?:/>|>\s*</(?:\w+:)?t>)")      # paylaşılan metin (küçük dosya)
# openpyxl int/float ayrımını XML metninden yapar: tam sayı değerli ama noktalı ('5.0', '5.') ya da üslü ya da 16+ haneli
# metin → calamine'in float'ından ayırt edilemez → düşüş. '12.5' gibi gerçek ondalık serbest (iki okuyucuda da float).
_RE_SAYI = re.compile(rb"<v>(?:-?\d{16}|[^<]*[eE]|-?\d*\.0*<)")
_RE_BOS_HUCRE = re.compile(rb"<c\b[^>]*></c>")                   # <c r=".."></c>: değersiz hücre


def _kendinden_kapali(x: bytes, bas: int, bit: int, boyutlu: bool) -> None:
    """sheetData içindeki kendinden kapalı öğeler: <row/> serbest (boş satır, iki okuyucuda aynı); <c/> (değersiz hücre)
    ve <f/></c> (değersiz formül) yalnız <dimension> yoksa satır uzunluğunu değiştirir; <t/> boş metin; diğerleri → düşüş."""
    i = x.find(b"/>", bas, bit)
    while i >= 0:
        j = x.rfind(b"<", bas, i)
        ad = (x[j + 1:i].split(None, 1) or [b""])[0] if j >= 0 else b""
        if ad in (b"c", b"v") or (ad == b"f" and x.startswith(b"</c>", i + 2)):
            if not boyutlu:
                raise HizliOkumaYok("degersiz_hucre")
        elif ad not in (b"row", b"f"):
            raise HizliOkumaYok("kendinden_kapali:" + ad.decode("ascii", "replace")[:20])
        i = x.find(b"/>", i + 2, bit)


def _sutun_no(harf: str) -> int:
    n = 0
    for ch in harf:
        n = n * 26 + (ord(ch) - 64)
    return n


def _boyut(ref: bytes) -> Tuple[int, int]:
    """<dimension ref> → (max_satır, max_sütun) — openpyxl range_boundaries ile aynı son köşe."""
    son = ref.decode("ascii", "replace").split(":")[-1].replace("$", "").upper()
    m = re.fullmatch(r"([A-Z]+)(\d+)", son)
    if not m:
        raise HizliOkumaYok("boyut_cozulemedi")
    return int(m.group(2)), _sutun_no(m.group(1))


def _tarih_bicimi_farki(styles: str) -> bool:
    """Özel sayı biçimlerinde openpyxl'in tarih kararı ile harf tabanlı kararın ayrıştığı biçim var mı (calamine harf
    tabanlı karar verir) — ya da openpyxl'in süre (timedelta) saydığı biçim (calamine başka tür verebilir)."""
    from openpyxl.styles.numbers import is_date_format, is_timedelta_format
    for kod in _RE_NUMFMT.findall(styles):
        kod = html.unescape(kod)
        if is_timedelta_format(kod):
            return True
        sade = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]|[_*].', "", kod)
        if bool(re.search(r"[dmyhsDMYHS]", sade)) != bool(is_date_format(kod)):
            return True
    return False


_RE_XF_BICIM = re.compile(r'<(?:\w+:)?xf\b[^>]*\bnumFmtId="(\d+)"')
_RE_NUMFMT_ID = re.compile(r'<(?:\w+:)?numFmt\b[^>]*\bnumFmtId="(\d+)"')
# openpyxl'in yerleşik biçim tablosunda OLMAYAN yerel (ör. Doğu Asya tarih) biçim numaraları: calamine bunları tarih
# sayabilir, openpyxl saymaz → bu numarayı kullanan hücre biçimi varsa (özel tanımlanmamışsa) openpyxl'e düşülür
_YEREL_BICIM = set(range(23, 37)) | set(range(50, 164))


def _bicim_denetimi(styles: str) -> None:
    if _tarih_bicimi_farki(styles):
        raise HizliOkumaYok("bicim_farki")
    ozel = {int(i) for i in _RE_NUMFMT_ID.findall(styles)}
    if any(int(i) in _YEREL_BICIM and int(i) not in ozel for i in _RE_XF_BICIM.findall(styles)):
        raise HizliOkumaYok("yerel_bicim")


def _normal(v):
    t = type(v)
    if t is str:
        return None if v == "" else v
    if t is float:
        return int(v) if (v.is_integer() and -_TAM_SINIR < v < _TAM_SINIR) else v
    if t is _dt.date:
        return _dt.datetime(v.year, v.month, v.day)
    return v


def _son_satir(x: bytes) -> int:
    """Sayfa XML'indeki son <row> öğesinin numarası (kuyruktan)."""
    satirlar = _RE_ROW.findall(x, max(0, len(x) - (1 << 18)))
    if not satirlar:
        return 0
    m = _RE_R.search(satirlar[-1])
    if not m:
        raise HizliOkumaYok("satir_numarasiz")
    return int(m.group(1))


# T35C (önizleme hızı): ERP dökümleri paylaşılan metin tablosunda boş metin (<si><t/></si>) ve satır sonu (\r\n) taşır;
# eskiden ikisi de dosyayı TAMAMEN openpyxl'e düşürüyordu (21 bin satırda okuma 2,4 sn; calamine 0,5 sn).
# - boş paylaşılan metin: openpyxl '' okur, calamine "" verir (→ None). Bu sıra numarasını gösteren t="s" hücreleri sayfa
#   XML'inden bulunur ve '' yazılır. Yalnız boşluktan oluşan metin (xml:space farkı ihtimali) → yine düşüş.
# - satır sonu: XML ayrıştırıcıları \r\n'yi \n'ye çevirir (iki okuyucu da; ölçüldü). Tek başına \r ya da &#13; (karakter
#   başvurusu korunur) → yine düşüş.
_RE_CR_TEK = re.compile(rb"\r(?!\n)|&#(?:13|x0*[dD]);")
_RE_SI = re.compile(rb"<(?:\w+:)?si(?:\s[^>/]*)?(?:/>|>.*?</(?:\w+:)?si>)", re.S)
_RE_ETIKET = re.compile(rb"<[^>]*>")
_RE_SI_BOS = re.compile(rb"<(?:\w+:)?si(?:\s[^>/]*)?/>")         # DENETIM-35C: t'siz boş paylaşılan metin (openpyxl '')
_RE_HUCRE_ADRES = re.compile(rb'\sr="([A-Z]{1,3})(\d+)"')


def _bos_paylasilan(ss: bytes) -> frozenset:
    """İçeriği TAM boş paylaşılan metinlerin sıra numaraları (0 tabanlı, <si> sırası)."""
    if not _RE_BOS_METIN.search(ss) and not _RE_SI_BOS.search(ss):
        return frozenset()
    bos = set()
    for i, m in enumerate(_RE_SI.finditer(ss)):
        metin = _RE_ETIKET.sub(b"", m.group(0))
        if metin == b"":
            bos.add(i)
        elif not metin.strip():
            raise HizliOkumaYok("paylasilan_metin")
    return frozenset(bos)


def _bos_metin_hucreleri(x: bytes, bas: int, bit: int, bos: frozenset) -> List[Tuple[int, int]]:
    """Boş paylaşılan metni gösteren hücrelerin (satır, sütun) konumları (0 tabanlı). Adressiz hücre → düşüş."""
    if x.find(b"<c>", bas, bit) >= 0:
        raise HizliOkumaYok("hucre_adressiz")
    out: List[Tuple[int, int]] = []
    for n in bos:
        hedef = b"<v>%d</v>" % n
        i = x.find(hedef, bas, bit)
        while i >= 0:
            c = x.rfind(b"<c ", bas, i)
            kapan = x.find(b">", c, i) if c >= 0 else -1
            if c < 0 or kapan < 0 or x.find(b"</c>", c, i) >= 0:
                raise HizliOkumaYok("bos_metin_konumu")
            etiket = x[c:kapan]
            if b' t="s"' in etiket:                   # sayı hücresi aynı <v> değerini taşıyabilir: yalnız metin hücresi
                m = _RE_HUCRE_ADRES.search(etiket)
                if not m:
                    raise HizliOkumaYok("hucre_adressiz")
                out.append((int(m.group(2)) - 1, _sutun_no(m.group(1).decode()) - 1))
            i = x.find(hedef, i + len(hedef), bit)
    return out


def _sayi_metni_hucreleri(x: bytes, bas: int, bit: int) -> List[Tuple[int, int, Any]]:
    """T35C: int↔float ayrımı calamine'de kaybolan sayı hücreleri ('5.0', '5.', üslü, 16+ haneli) → (satır, sütun,
    openpyxl değeri). openpyxl `_cast_number`: metinde '.'/'e'/'E' varsa float(metin), yoksa int(metin) — aynısı burada.
    Yalnız sayı hücresi (t yok ya da t="n"); metin türlü hücre (t="str" vb.) calamine'de zaten metin."""
    out: List[Tuple[int, int, Any]] = []
    for m in _RE_SAYI.finditer(x, bas, bit):
        c = x.rfind(b"<c ", bas, m.start())
        kapan = x.find(b">", c, m.start()) if c >= 0 else -1
        son = x.find(b"</v>", m.start(), bit)
        if c < 0 or kapan < 0 or son < 0 or x.find(b"</c>", c, m.start()) >= 0:
            raise HizliOkumaYok("sayi_metni")
        etiket = x[c:kapan]
        if b' t="' in etiket and b' t="n"' not in etiket:
            continue
        a = _RE_HUCRE_ADRES.search(etiket)
        if not a:
            raise HizliOkumaYok("hucre_adressiz")
        metin = x[m.start() + 3:son].decode("ascii", "replace")
        try:
            deger = float(metin) if ("." in metin or "e" in metin or "E" in metin) else int(metin)
        except ValueError:
            raise HizliOkumaYok("sayi_metni")
        out.append((int(a.group(2)) - 1, _sutun_no(a.group(1).decode()) - 1, deger))
    return out


def _uye_oku(z: zipfile.ZipFile, ad: str) -> bytes:
    """94-G H4: üye okunurken zip bozukluğu (CRC / deflate / kesik) 500 değil KaynakHatasi (400 metni)."""
    try:
        return z.read(ad)
    except ZIP_UYE_HATALARI:
        raise KaynakHatasi(ZIP_BOMBA_METNI)


def hizli_oku(icerik: bytes, sayfa: Optional[str] = None):
    """(sayfalar, etkin, okunan sayfa adı, ham satırlar) — `openpyxl.load_workbook(read_only, data_only)` +
    `wb[sayfa].iter_rows(values_only=True)` ile birebir. Garanti edilemeyen dosyada HizliOkumaYok (çağıran düşer)."""
    if not HAS_CALAMINE:
        raise HizliOkumaYok("calamine_kurulu_degil")
    try:
        z = zipfile.ZipFile(io.BytesIO(icerik))
    except Exception:
        raise HizliOkumaYok("zip_degil")
    with z:
        if _zip_asiri(z):                             # 94-G B2: düşüş yolu (_wb) aynı kalkanla reddeder
            raise HizliOkumaYok("zip_siniri")
        adlar = set(z.namelist())
        if "xl/workbook.xml" not in adlar:
            raise HizliOkumaYok("workbook_yok")
        wbx = _uye_oku(z,"xl/workbook.xml").decode("utf-8", "replace")
        if re.search(r'date1904="(1|true)"', wbx):
            raise HizliOkumaYok("takvim_1904")
        rels = {}
        if "xl/_rels/workbook.xml.rels" in adlar:
            for a in _RE_REL.findall(_uye_oku(z,"xl/_rels/workbook.xml.rels").decode("utf-8", "replace")):
                d = dict(_RE_ATTR.findall(a))
                rels[d.get("Id")] = (html.unescape(d.get("Target", "")), d.get("Type", ""))
        sayfalar, yollar = [], {}
        govde = wbx[wbx.find("<sheets"):] if "<sheets" in wbx else wbx
        for a in _RE_SHEET.findall(govde):
            d = {k: html.unescape(v) for k, v in _RE_ATTR.findall(a)}
            rid = next((v for k, v in d.items() if k.endswith(":id")), None)
            if not rid or rid not in rels:
                raise HizliOkumaYok("sayfa_iliskisiz")
            hedef, tur = rels[rid]
            yol = hedef.lstrip("/") if hedef.startswith("/") else posixpath.normpath(posixpath.join("xl", hedef))
            if yol not in adlar or not tur.endswith("/worksheet"):
                raise HizliOkumaYok("sayfa_turu")
            sayfalar.append(d.get("name"))
            yollar[d.get("name")] = yol
        v = _RE_VIEW.search(wbx)
        aktif = int(dict(_RE_ATTR.findall(v.group(1))).get("activeTab", 0)) if v else 0
        etkin = sayfalar[aktif] if 0 <= aktif < len(sayfalar) else None
        hedef_ad = sayfa or etkin
        if not hedef_ad or hedef_ad not in yollar:
            raise HizliOkumaYok("sayfa_yok")
        if "xl/styles.xml" in adlar:
            _bicim_denetimi(_uye_oku(z,"xl/styles.xml").decode("utf-8", "replace"))
        bos_ss: frozenset = frozenset()
        if "xl/sharedStrings.xml" in adlar:
            ss = _uye_oku(z,"xl/sharedStrings.xml")
            if b"_x" in ss or b"rPh" in ss or _RE_CR_TEK.search(ss):
                raise HizliOkumaYok("paylasilan_metin")
            bos_ss = _bos_paylasilan(ss)              # T35C: boş paylaşılan metin artık düşürmez (hücresi '' yazılır)
        x = _uye_oku(z,yollar[hedef_ad])
        bas = x.find(b"sheetData")
        dm = _RE_DIM.search(x, 0, bas if bas >= 0 else len(x))
        bas = max(bas, 0)                             # denetimler yalnız sheetData içinde (kopya yok)
        bit = x.rfind(b"</sheetData>")
        bit = len(x) if bit < bas else bit
        # Hepsi bytes.find / sabit önekli arama (52 MB'de ~0,1 sn). Önekli (x:c) ya da girintili XML → düşüş: aşağıdaki
        # öneksiz, boşluksuz kalıplar orada eksik kalırdı.
        for isaret, neden in ((b":sheetData", "onekli_xml"), (b">\n", "girintili_xml"), (b"> <", "girintili_xml"),
                              (b'>\t', "girintili_xml"), (b't="e"', "hata_hucresi"), (b't="d"', "iso_tarih"),
                              (b"_x", "kacis"), (b"\r", "cr"), (b"rPh", "fonetik"), (b"></t>", "bos_metin")):
            if x.find(isaret, bas, bit) >= 0:
                raise HizliOkumaYok(neden)
        sayi_hucreleri = _sayi_metni_hucreleri(x, bas, bit)     # T35C: eskiden düşüş; artık openpyxl değeri yazılır
        boyut = _boyut(dm.group(1)) if dm else None
        _kendinden_kapali(x, bas, bit, boyut is not None)
        if boyut is None and (_RE_BOS_HUCRE.search(x, bas, bit) or x.find(b"</f></c>", bas, bit) >= 0):
            raise HizliOkumaYok("degersiz_hucre")
        son = _son_satir(x)
        bos_hucreler = _bos_metin_hucreleri(x, bas, bit, bos_ss) if bos_ss else ()
        del x
    try:
        cw = _pc.CalamineWorkbook.from_filelike(io.BytesIO(icerik))
        if list(cw.sheet_names) != sayfalar:
            raise HizliOkumaYok("sayfa_listesi")
        izgara = cw.get_sheet_by_name(hedef_ad).to_python(skip_empty_area=False)
    except HizliOkumaYok:
        raise
    except Exception as e:
        raise HizliOkumaYok(f"calamine_hatasi:{type(e).__name__}")
    if len(izgara) > max(son, 0):
        raise HizliOkumaYok("satir_sayisi")
    ham: List[List[Any]] = []
    if boyut is not None:
        max_satir, max_sutun = boyut
        for i in range(min(son, max_satir)):
            r = [_normal(v) for v in izgara[i][:max_sutun]] if i < len(izgara) else []
            if len(r) < max_sutun:
                r.extend([None] * (max_sutun - len(r)))
            ham.append(r)
    else:
        for i in range(son):
            r = [_normal(v) for v in izgara[i]] if i < len(izgara) else []
            while r and r[-1] is None:
                r.pop()
            ham.append(r)
    for ri, ci, deger in sayi_hucreleri:              # T35C: openpyxl'in XML metninden verdiği sayı (int/float ayrımı)
        mevcut = ham[ri][ci] if ri < len(ham) and ci < len(ham[ri]) else None
        if type(mevcut) not in (int, float) or abs(float(mevcut) - float(deger)) > abs(float(deger)) * 1e-9:
            raise HizliOkumaYok("sayi_metni")         # tarih biçimli ya da beklenmeyen hücre: openpyxl
        ham[ri][ci] = deger
    for ri, ci in bos_hucreler:                       # T35C: openpyxl boş paylaşılan metni '' okur (calamine "" → None)
        if ri >= len(ham) or ci >= len(ham[ri]) or ham[ri][ci] is not None:
            raise HizliOkumaYok("bos_metin_konumu")
        ham[ri][ci] = ""
    return sayfalar, etkin, hedef_ad, ham
