"""Panodan yapıştırma bağlayıcısı (docs/VERI-GIRIS-YOLLARI.md madde 1).

Excel hücreleri panoya SEKMEYLE AYRILMIŞ metin olarak koyar:
  - satır ayracı CRLF (LF / CR de kabul), hücre ayracı TAB
  - sekme / satır sonu / çift tırnak içeren hücre çift tırnakla sarılır, içteki tırnak ikilenir
  - sonda boş satır olabilir (atılır); boş hücre "" → None (Excel dosyasındaki boş hücreyle aynı)

Tür çıkarımı (`sayilari_cevir=True`, tam kayıt yolu): Excel panoya BİÇİMLİ metin koyar; dosya yoluyla aynı
sonucun çıkması için tip geri kazanılır — yalnız ÇİFT ANLAMSIZ biçimlerde:
  - "1.234,56" / "12,5"      → float (Türkçe ondalık virgül)
  - "4500001" / "-7"          → int (başında sıfır YOK, ≤15 hane; "00123" metin kalır — kod korunur)
  - "05.01.2026[ 13:45[:10]]" → datetime (Excel TR tarih biçimi)
  - "1.234" (yalnız binlik nokta) ÇİFT ANLAMLIDIR: binlik mi (1234), ondalık mı (1,234), kod mu ("1.234")?
    Aynı sütunda virgüllü ondalık varsa binlik sayılır; yoksa METİN kalır ve `uyarilar`a yazılır.
    Kullanıcı `binlik_nokta_sutunlari` ile binlik, `ondalik_nokta_sutunlari` ile ondalık saydırabilir.
  - Tür kararı KIRPILMIŞ değerde verilir (boşluk, NBSP, ₺/TL/TRY): " 1.234 " de çift anlamlıdır.
  - Kapanmayan / bozuk tırnak: uygulamada KaynakHatasi(422, satır N); önizlemede (onizleme=True) uyarı.
Zenginleştirme yolu `sayilari_cevir=False` kullanır: anahtar/kod hücresine dokunulmaz.

Parametreler: ilk_satir_baslik (True/False/None=sezgi) · basliklar (kullanıcının verdiği sütun adları)
· atla · binlik_nokta_sutunlari (sütun indeksleri).
"""
import copy
import csv
import datetime
import io
import re
from typing import Any, Dict, List, Optional, Tuple

from app.services.sources.base import BELIRSIZ_BINLIK, Kaynak, KaynakHatasi, Okuma, baslik_metni, sayi_kirp

BOM = "\ufeff"                        # UTF-8 bayt sırası işareti
MAX_METIN = 20 * 1024 * 1024        # 20 MB — panodan gelen metin için makul tavan

_TR_DEC = re.compile(r"^-?(?:[1-9]\d{0,2}(?:\.\d{3})+|0|[1-9]\d*),\d+$")
_INT = re.compile(r"^-?(?:0|[1-9]\d{0,14})$")
_THOUS = BELIRSIZ_BINLIK            # tek tanım: sources.base
_DATE = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})(?: (\d{1,2}):(\d{2})(?::(\d{2}))?)?$")


def ayristir(metin: str) -> List[List[Optional[str]]]:
    """Pano metni → hücre matrisi (metin; boş hücre None). Satır uzunlukları en genişe tamamlanır.
    Tırnak hatasında gevşek okumaya düşer — hatayı görmek için `ayristir_hata`."""
    return ayristir_hata(metin)[0]


def ayristir_hata(metin: str) -> Tuple[List[List[Optional[str]]], Optional[Dict[str, Any]]]:
    """(hücre matrisi, tırnak hatası|None). Önce KATI ayrıştırma; kapanmayan / bozuk tırnakta hata satırı
    (1 tabanlı, yapıştırmadaki fiziksel satır) döner; gevşek okuma yalnız ÖNİZLEME içindir."""
    if metin is None:
        return [], None
    if len(metin) > MAX_METIN:
        raise KaynakHatasi("Yapıştırılan metin çok büyük (20 MB üstü) — dosya olarak yükleyin", durum=413)
    if metin.startswith(BOM):
        metin = metin[1:]
    metin = metin.replace("\r\n", "\n").replace("\r", "\n")
    hata = None
    okuyucu = csv.reader(io.StringIO(metin), delimiter="\t", quotechar='"', doublequote=True, strict=True)
    rows, son = [], 0
    try:
        for r in okuyucu:
            rows.append(list(r))
            son = okuyucu.line_num
    except csv.Error as e:
        hata = {"tur": "tirnak", "satir": son + 1,
                "neden": f"tırnak kapanmamış ya da bozuk, satır {son + 1} ({e})"}
        rows = [list(r) for r in csv.reader(io.StringIO(metin), delimiter="\t", quotechar='"',
                                            doublequote=True, strict=False)]
    while rows and all(c == "" for c in rows[-1]):          # sondaki boş satır(lar)
        rows.pop()
    if not rows:
        return [], hata
    width = max(len(r) for r in rows)
    return [[(c if c != "" else None) for c in r] + [None] * (width - len(r)) for r in rows], hata


def _tarih(s: str) -> Optional[datetime.datetime]:
    m = _DATE.match(s)
    if not m:
        return None
    d, mo, y, hh, mm, ss = m.groups()
    try:
        return datetime.datetime(int(y), int(mo), int(d), int(hh or 0), int(mm or 0), int(ss or 0))
    except ValueError:
        return None


def hucre_turu(s: Optional[str]) -> str:
    """'bos' | 'ondalik' | 'tam' | 'binlik' (çift anlamlı) | 'tarih' | 'metin'.
    Karar KIRPILMIŞ değerde (boşluk, NBSP, ₺/TL/TRY öneki-soneki atılmış) verilir."""
    if s is None:
        return "bos"
    k = sayi_kirp(s)
    if _TR_DEC.match(k):
        return "ondalik"
    if _INT.match(k):
        return "tam"
    if _THOUS.match(k):
        return "binlik"
    if _tarih(s.strip()) is not None:
        return "tarih"
    return "metin"


def _cevir(s: str, tur: str, binlik: bool) -> Any:
    k = sayi_kirp(s)
    if tur == "ondalik":
        return float(k.replace(".", "").replace(",", "."))
    if tur == "tam":
        return int(k)
    if tur == "binlik" and binlik:
        return int(k.replace(".", ""))
    if tur == "tarih":
        return _tarih(s.strip())
    return s                                     # metin ve belirsiz binlik: ORİJİNAL hücre


class PanoKaynak(Kaynak):
    tur = "pano"

    def __init__(self, metin: str, ad: str = "pano", sayilari_cevir: bool = True):
        self.ad = ad
        self.sayilari_cevir = sayilari_cevir
        self._hucre, self.tirnak_hatasi = ayristir_hata(metin or "")
        # Performans (Tur 4 M5): hücre matrisi kurulduktan sonra DEĞİŞMEZ → tür matrisi, başlık sezgisi ve
        # çevrilmiş satırlar bir kez hesaplanır (önizleme/uygulama aynı kaynağı 2-3 kez okuyordu).
        self._tur_onbellek: Optional[List[List[str]]] = None
        self._sezgi_onbellek: Optional[Dict[str, Any]] = None
        self._cevrim_onbellek: Dict[Any, Tuple[List[List[Any]], List[Dict]]] = {}

    # ── ham hücreler ─────────────────────────────────────────────────────────
    def hucreler(self) -> List[List[Optional[str]]]:
        return self._hucre

    def _turler(self) -> List[List[str]]:
        """Hücre türleri (salt okunur paylaşılan matris). hucre_turu saf fonksiyon: aynı metin bir kez sınıflanır."""
        if self._tur_onbellek is None:
            memo: Dict[Optional[str], str] = {}
            out = []
            for r in self._hucre:
                tr = []
                for c in r:
                    t = memo.get(c)
                    if t is None:
                        t = memo[c] = hucre_turu(c)
                    tr.append(t)
                out.append(tr)
            self._tur_onbellek = out
        return self._tur_onbellek

    def _ham(self, parametreler: Dict[str, Any]) -> List[List[Any]]:
        rows, _ = self._cevrilmis(parametreler)
        return rows

    def _cevrilmis(self, p: Dict[str, Any], basla: int = 0) -> Tuple[List[List[Any]], List[Dict]]:
        """Tip çıkarımı uygulanmış satırlar + çift anlamlı sütun uyarıları. `basla`: veri başlangıcı
        (başlık satırı tür istatistiğine katılmaz)."""
        if not self.sayilari_cevir:
            return [list(r) for r in self._hucre], []
        zorla = {int(i) for i in (p.get("binlik_nokta_sutunlari") or ())}
        ondalik = {int(i) for i in (p.get("ondalik_nokta_sutunlari") or ())}   # kullanıcı: nokta ondalıktır
        anahtar = (basla, frozenset(zorla), frozenset(ondalik))
        if anahtar not in self._cevrim_onbellek:
            self._cevrim_onbellek[anahtar] = self._cevir_hepsi(basla, zorla, ondalik)
        rows, uyarilar = self._cevrim_onbellek[anahtar]
        # Önbellek paylaşılmaz: her çağıran kendi satır listelerini ve uyarı sözlüklerini alır
        return [list(r) for r in rows], copy.deepcopy(uyarilar)

    def _cevir_hepsi(self, basla: int, zorla: set, ondalik: set) -> Tuple[List[List[Any]], List[Dict]]:
        turler = self._turler()
        ncol = len(self._hucre[0]) if self._hucre else 0
        tr_ondalik = [any(turler[r][c] == "ondalik" for r in range(basla, len(turler))) for c in range(ncol)]
        uyari: Dict[int, Dict] = {}
        memo: Dict[Tuple[str, str, bool], Any] = {}      # _cevir saf fonksiyon: (metin, tür, binlik) → değer
        out = []
        for ri, r in enumerate(self._hucre):
            row = []
            for ci, s in enumerate(r):
                t = turler[ri][ci]
                if ri < basla:                     # başlık satırı metin kalır
                    row.append(s)
                    continue
                if t == "metin" or t == "bos":     # _cevir metni aynen döndürür; boş hücre None
                    row.append(s)
                    continue
                binlik = tr_ondalik[ci] or ci in zorla
                if t == "binlik" and not binlik and ci in ondalik and sayi_kirp(s).count(".") == 1:
                    row.append(float(sayi_kirp(s)))       # açık kullanıcı kararı: "1.234" = 1,234
                    continue
                if t == "binlik" and not binlik:
                    u = uyari.setdefault(ci, {"tur": "binlik", "sutun": ci, "sayi": 0, "ornekler": []})
                    u["sayi"] += 1
                    if len(u["ornekler"]) < 3:
                        u["ornekler"].append(s)
                k = (s, t, binlik)
                if k in memo:
                    v = memo[k]
                else:
                    v = memo[k] = _cevir(s, t, binlik)
                row.append(v)
            out.append(row)
        for u in uyari.values():
            u["neden"] = ("'1.234' biçimi binlik mi ondalık mı belirsiz; sütunda virgüllü ondalık yok. "
                          "Metin olarak okundu — sayıysa binlik_nokta_sutunlari ile belirtin")
        return out, sorted(uyari.values(), key=lambda u: u["sutun"])

    # ── başlık sezgisi ───────────────────────────────────────────────────────
    def baslik_sezgisi(self) -> Dict[str, Any]:
        """İlk satır başlık mı? {'ilk_satir_baslik': bool, 'kesin': bool, 'gerekce': str}"""
        if self._sezgi_onbellek is None:
            self._sezgi_onbellek = self._baslik_sezgisi()
        return dict(self._sezgi_onbellek)

    def _baslik_sezgisi(self) -> Dict[str, Any]:
        rows = self._hucre
        if not rows:
            return {"ilk_satir_baslik": False, "kesin": False, "gerekce": "boş yapıştırma"}
        turler = self._turler()
        ilk = turler[0]
        if any(t in ("ondalik", "tam", "binlik", "tarih") for t in ilk):
            return {"ilk_satir_baslik": False, "kesin": True, "gerekce": "ilk satırda sayı/tarih var"}
        from app.services.importer import bilinen_baslik          # döngüsel içe aktarmayı önler
        if any(c is not None and bilinen_baslik(c) for c in rows[0]):
            return {"ilk_satir_baslik": True, "kesin": True, "gerekce": "ilk satırda tanınan sütun adı var"}
        if len(rows) >= 2:
            for ci, t in enumerate(ilk):
                if t != "metin":
                    continue
                alt = [turler[r][ci] for r in range(1, len(rows)) if turler[r][ci] != "bos"]
                if alt and sum(1 for x in alt if x != "metin") * 2 > len(alt):
                    return {"ilk_satir_baslik": True, "kesin": True,
                            "gerekce": f"{ci + 1}. sütunda ilk satır metin, altı sayı/tarih"}
            dolu = [c for c in rows[0] if c is not None]
            if dolu and not any(re.search(r"\d", c) for c in dolu):
                for ci in range(len(rows[0])):
                    if rows[0][ci] is None:
                        continue
                    alt = [rows[r][ci] for r in range(1, len(rows)) if rows[r][ci] is not None]
                    if alt and any(re.search(r"\d", c) for c in alt):
                        return {"ilk_satir_baslik": True, "kesin": False,
                                "gerekce": "ilk satırda rakam yok, altında rakamlı değerler var"}
        return {"ilk_satir_baslik": False, "kesin": False,
                "gerekce": "başlık satırı tanınmadı — gerekiyorsa ilk_satir_baslik ile belirtin"}

    # ── okuma ────────────────────────────────────────────────────────────────
    def oku(self, parametreler: Optional[Dict[str, Any]] = None) -> Okuma:
        p = dict(parametreler or {})
        if self.tirnak_hatasi and not p.get("onizleme"):
            # Sessiz yutma yok: gevşek okuma satırları birleştirmiş olabilir → uygulama REDDEDİLİR
            raise KaynakHatasi(f"Yapıştırma okunamadı: {self.tirnak_hatasi['neden']} — hücredeki tırnağı "
                               "kapatın ya da kaldırıp yeniden yapıştırın", durum=422)
        if not self._hucre:
            return Okuma([], iter(()), bos=True, uyarilar=[self.tirnak_hatasi] if self.tirnak_hatasi else [])
        baslikli = p.get("ilk_satir_baslik")
        if baslikli is None:
            baslikli = self.baslik_sezgisi()["ilk_satir_baslik"]
        atla = int(p.get("atla", 0) or 0)
        ncol = len(self._hucre[0])
        rows, uyarilar = self._cevrilmis(p, basla=1 if baslikli else 0)
        verilen = p.get("basliklar")
        if baslikli:
            basliklar = [baslik_metni(h) for h in rows[0]]
            veri = rows[1 + atla:]
        else:
            basliklar = [""] * ncol          # başlıksız sütun serbest alan olmaz (importer kuralı)
            veri = rows[atla:]
        if verilen:
            basliklar = [baslik_metni(verilen[i]) if i < len(verilen) else basliklar[i] for i in range(ncol)]
        if self.tirnak_hatasi:
            uyarilar = [self.tirnak_hatasi] + uyarilar
        return Okuma(basliklar, iter(veri), uyarilar=uyarilar,
                     ilk_veri_satiri=(2 if baslikli else 1) + atla)
