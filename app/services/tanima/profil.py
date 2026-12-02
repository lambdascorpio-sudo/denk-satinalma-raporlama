"""K4 — sütun profili (yapay zekâ / model YOK; kurallı, açıklanabilir).

Her sütun için: tür dağılımı (tarih / sayı / metin), doluluk, tekillik oranı, desen (yalnız rakam + hane sayısı),
değer sözlükleri (para birimi, ölçü birimi, teslim / fatura durumu), VKN (10 hane) ve TCKN (11 hane) SAĞLAMA
algoritmaları, sayı aralığı, tamsayı oranı, tarih aralığı.

Sayı ve tarih OKUMASI içe aktarmanın kendi kuralıdır (importer._float / importer._date) — kopyalanmaz: tanıma bir
değeri "sayı" sayıyorsa içe aktarma da onu aynı sayıya çevirir. Çift anlamlı binlik ("1.234") sayı DEĞİLDİR (None).

Büyük dosyada profil ≤ORNEK_TAVAN satırlık TABAKALI örnekten çıkar (dosya eşit dilimlere bölünür, her dilimden bir
satır): dosyanın başı, ortası ve sonu eşit temsil edilir. Satır hizası korunur — kısıtlar (K5) aynı örnekte çalışır."""
from __future__ import annotations

import datetime
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from app.services.importer import _DATE_FORMATS, MIN_REAL_DATE, _date, _float, _norm_words
from app.services.kimlik import _EK_YAZIM, ad_anahtari, tckn_sagla, vkn_sagla

ORNEK_TAVAN = 2000

# ─── Değer sözlükleri (VERİ TANIMI; normalize: importer._norm_words) ─────────
PARA_BIRIMLERI = {"try", "tl", "trl", "ytl", "usd", "eur", "euro", "gbp", "chf", "jpy", "rub", "cny", "sar", "aed",
                  "dkk", "sek", "nok", "cad", "aud", "us"}
PARA_SEMBOLLERI = {"$", "€", "₺", "£", "US$"}
TL_KODLARI = {"try", "tl", "trl", "ytl", "₺"}
OLCU_BIRIMLERI = {"ad", "adet", "adt", "pcs", "pc", "ea", "each", "st", "kg", "kgm", "gr", "g", "ton", "tn", "lt",
                  "ltr", "l", "ml", "m", "mt", "mtr", "metre", "m2", "m3", "cm", "mm", "km", "pk", "pkt", "paket",
                  "koli", "kutu", "box", "set", "takim", "tk", "cift", "pair", "rulo", "roll", "top", "saat", "hr",
                  "h", "gun", "day", "ay", "torba", "bidon", "varil", "palet", "dz", "duzine", "sa", "hizmet"}
# Durum sözcükleri: teslim ve fatura durumu AYRI sınıftır; genel sözcükler (açık/kapalı/iptal) ikisine de uyar
# ama sınıfı TEK BAŞINA belirlemez.
TESLIM_SOZCUKLERI = {"teslim edildi", "teslim alindi", "kismi teslim", "kismen teslim", "kismi teslim edildi",
                     "teslim bekleniyor", "bekleniyor", "sevk edildi", "yolda", "teslim edilmedi", "delivered",
                     "partially delivered", "not delivered", "in transit", "gr done", "tam teslim"}
FATURA_SOZCUKLERI = {"faturalandi", "faturalanmadi", "fatura bekleniyor", "fatura kesildi", "kismi faturalandi",
                     "kismen faturalandi", "faturasiz", "fatura edildi", "invoiced", "not invoiced",
                     "partially invoiced", "fatura geldi", "fatura gelmedi"}
GENEL_DURUM = {"acik", "kapali", "iptal", "beklemede", "tamamlandi", "onaylandi", "reddedildi", "open", "closed",
               "cancelled", "canceled", "pending", "completed", "done", "evet", "hayir"}
# Şirket eki (Tur 16E): `kimlik.ad_anahtari` ek sözlüğünün tek biçimleri + holding. Yalnız adın SON 3 sözcüğünde aranır
# (ürün adı gövdesinde geçen "AS"/"SAN" gibi parçalar ek sayılmaz).
SIRKET_EKLERI = frozenset(_EK_YAZIM) | {"HOLDİNG", "HOLDING"}
# Kod deseni: harf VE rakam içeren, boşluksuz, 2–30 karakter (P0001 · MLZ-10137 · 01ABC-SAT-216). Harfsiz uzun rakam
# dizisi (≥5 hane, 4500010007) ayrı sayılır: `uzun_numara`.
_KOD_DESENI = re.compile(r"^(?=.*[^\W\d_])(?=.*\d)[\w.\-/]{2,30}$")
_KISA_KOD = re.compile(r"^(?=.*\d)\w{1,6}$")


def sirket_eki_var(v: Any) -> bool:
    a = ad_anahtari(v)
    return bool(a) and any(t in SIRKET_EKLERI for t in a.split()[-3:])


def ornek_satirlar(rows: List[List[Any]], tavan: int = ORNEK_TAVAN) -> List[List[Any]]:
    """Tamamen boş satırlar atılır; ≤tavan satır olduğu gibi, fazlası tabakalı örnek (her dilimin ortası)."""
    dolu = [r for r in rows if any(not _bos(v) for v in r)]
    n = len(dolu)
    if n <= tavan:
        return dolu
    return [dolu[((2 * i + 1) * n) // (2 * tavan)] for i in range(tavan)]


def _bos(v: Any) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def sayi(v: Any) -> Optional[float]:
    if isinstance(v, bool) or isinstance(v, (datetime.date, datetime.datetime)):
        return None
    try:
        return _float([v], 0)
    except Exception:                                    # okunamayan değer sayı değildir
        return None


def tarih(v: Any) -> Optional[str]:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return None                                      # Excel seri sayısı tarih sayılmaz (çift anlamlı)
    if isinstance(v, str):
        # 16F hız: `_date` biçimlerinin (gg.aa.yyyy, yyyy-aa-gg, gg/aa/yyyy, aa/gg/yyyy, yyyy/aa/gg) hepsi rakamla başlar,
        # en çok 10 karakterdir ve yalnız rakam + . - / (ve %d'nin ' 5' biçimi için boşluk) içerir. Bu kalıba uymayan
        # metin hiçbir biçimle çözülemez — strptime denemesine hiç girmez (sonuç AYNI: None).
        s = v.strip()
        if not s or len(s) > 10 or not s[0].isdigit() or any(not (c.isdigit() or c in ".-/ ") for c in s):
            return None
    try:
        return _date([v], 0)
    except Exception:
        return None


def yer_tutucu_tarih(v: Any) -> bool:
    """T24A: ERP'nin boş tarih yer tutucusu (01.01.1975 gibi, importer.MIN_REAL_DATE öncesi) — içe aktarmada BOŞ olur ama
    sütun yine bir TARİH sütunudur. Tür kapısı bunu metin sanınca onay tarihi çoğunlukla 1975 olan Canias sütunu onay
    alanına hiç aday olamıyordu."""
    if isinstance(v, (datetime.date, datetime.datetime)):
        return v.strftime("%Y-%m-%d") < MIN_REAL_DATE
    if isinstance(v, str):
        s = v.strip()
        if not s or len(s) > 10 or not s[0].isdigit() or any(not (c.isdigit() or c in ".-/ ") for c in s):
            return False                                 # tarih() ile aynı hızlı ret (metin strptime'a girmez)
        for fmt in _DATE_FORMATS:
            try:
                return datetime.datetime.strptime(s, fmt).strftime("%Y-%m-%d") < MIN_REAL_DATE
            except ValueError:
                continue
    return False


def rakam_metni(v: Any) -> Optional[str]:
    """Yalnız rakamdan oluşan değerin rakam dizisi; Excel sayı artığı 123.0 → '123'. Değilse None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        return str(int(v)) if v.is_integer() and v >= 0 else None
    s = str(v).strip().replace(" ", "")
    if s.endswith(".0") and s[:-2].isdigit():
        s = s[:-2]
    return s if s.isdigit() else None


# ─── VKN / TCKN sağlama (Gelir İdaresi / NVİ algoritmaları) ──────────────────

# Tek kaynak: app/services/kimlik.py (KPI denetimi H1) — tanıma ve içe aktarma aynı sağlamayı kullanır
vkn_gecerli = vkn_sagla
tckn_gecerli = tckn_sagla


def vergi_no_gecerli(v: Any) -> Optional[str]:
    """'vkn' | 'tckn' | None. Excel'in sayıya çevirip baştaki sıfırı düşürdüğü 9 haneli VKN 10 haneye tamamlanır
    (yalnız hücre SAYI ise — metinde 9 hane gerçekten 9 hanedir)."""
    s = rakam_metni(v)
    if s is None:
        return None
    if len(s) == 9 and isinstance(v, (int, float)):
        s = s.zfill(10)
    if vkn_gecerli(s):
        return "vkn"
    if tckn_gecerli(s):
        return "tckn"
    return None


def _sozluk_sinifi(v: Any) -> Optional[str]:
    ham = str(v).strip()
    if ham in PARA_SEMBOLLERI:
        return "para"
    w = _norm_words(ham)
    if not w:
        return None
    if w in PARA_BIRIMLERI:
        return "para"
    if w in OLCU_BIRIMLERI:
        return "birim"
    if w in TESLIM_SOZCUKLERI:
        return "teslim"
    if w in FATURA_SOZCUKLERI:
        return "fatura"
    if w in GENEL_DURUM:
        return "durum"
    return None


@dataclass
class SutunProfili:
    sutun: int
    baslik: str
    n: int                                   # örnekteki satır sayısı
    dolu: int = 0
    tarih_say: int = 0
    yer_tutucu_say: int = 0                  # T24A: yer tutucu tarih (1975) — tarih sütunudur, metin sayılmaz
    sayi_say: int = 0
    metin_say: int = 0
    tamsayi_say: int = 0
    negatif_say: int = 0
    bir_say: int = 0                         # değeri tam 1 olan sayı
    tekil: int = 0
    rakam_uzunluk: Counter = field(default_factory=Counter)
    sozluk: Counter = field(default_factory=Counter)      # para | birim | teslim | fatura | durum
    vergi: Counter = field(default_factory=Counter)       # vkn | tckn
    en_kucuk: Optional[float] = None
    en_buyuk: Optional[float] = None
    ilk_tarih: Optional[str] = None
    son_tarih: Optional[str] = None
    sayilar: List[Optional[float]] = field(default_factory=list)   # satır hizalı
    tarihler: List[Optional[str]] = field(default_factory=list)    # satır hizalı (ISO)
    anahtarlar: List[Optional[str]] = field(default_factory=list)  # satır hizalı karşılaştırma metni
    ornekler: List[str] = field(default_factory=list)              # ilk ≤3 farklı dolu değer (arayüz)
    # Tur 16E — başlıksız dökümde içerik sezgileri (sayaçlar dolu değer üzerinden)
    sirket_eki: int = 0                      # metin, son 3 sözcükte şirket eki (LTD/ŞTİ/A.Ş./SAN./TİC./HOLDİNG…)
    cok_kelime: int = 0                      # metin, ≥2 sözcük
    kod_desen: int = 0                       # harf+rakam, boşluksuz kod
    uzun_numara: int = 0                     # yalnız rakam, ≥5 hane
    kisa_kod: int = 0                        # ≤6 karakter, harf/rakam, en az bir rakam (firma kodu biçimi)

    def oran(self, say: int) -> float:
        return say / self.dolu if self.dolu else 0.0

    @property
    def doluluk(self) -> float:
        return self.dolu / self.n if self.n else 0.0

    @property
    def tekillik(self) -> float:
        return self.tekil / self.dolu if self.dolu else 0.0

    @property
    def tamsayi_orani(self) -> float:
        return self.tamsayi_say / self.sayi_say if self.sayi_say else 0.0

    def sozluk_orani(self, sinif: str) -> float:
        return self.oran(self.sozluk[sinif])

    def vergi_orani(self) -> float:
        return self.oran(self.vergi["vkn"] + self.vergi["tckn"])

    def baskin_hane(self) -> Optional[int]:
        return self.rakam_uzunluk.most_common(1)[0][0] if self.rakam_uzunluk else None


def sutun_profili(i: int, baslik: Any, rows: List[List[Any]]) -> SutunProfili:
    p = SutunProfili(sutun=i, baslik=str(baslik if baslik is not None else ""), n=len(rows))
    goruldu = set()
    for r in rows:
        v = r[i] if i < len(r) else None
        if _bos(v):
            p.sayilar.append(None)
            p.tarihler.append(None)
            p.anahtarlar.append(None)
            continue
        p.dolu += 1
        anahtar = str(v).strip().upper()
        p.anahtarlar.append(anahtar)
        if len(p.ornekler) < 3 and anahtar not in goruldu:
            p.ornekler.append(str(v).strip()[:40])
        goruldu.add(anahtar)
        t = tarih(v)
        x = None if t is not None else sayi(v)
        p.tarihler.append(t)
        p.sayilar.append(x)
        if t is not None:
            p.tarih_say += 1
            p.ilk_tarih = t if p.ilk_tarih is None or t < p.ilk_tarih else p.ilk_tarih
            p.son_tarih = t if p.son_tarih is None or t > p.son_tarih else p.son_tarih
        elif x is None and yer_tutucu_tarih(v):
            p.yer_tutucu_say += 1
        elif x is not None:
            p.sayi_say += 1
            p.tamsayi_say += x.is_integer()
            p.negatif_say += x < 0
            p.bir_say += x == 1
            p.en_kucuk = x if p.en_kucuk is None else min(p.en_kucuk, x)
            p.en_buyuk = x if p.en_buyuk is None else max(p.en_buyuk, x)
        else:
            p.metin_say += 1
        rk = rakam_metni(v)
        if rk is not None:
            p.rakam_uzunluk[len(rk.zfill(10)) if (len(rk) == 9 and isinstance(v, (int, float))) else len(rk)] += 1
            vt = vergi_no_gecerli(v)
            if vt:
                p.vergi[vt] += 1
        if t is None and x is None:
            s = _sozluk_sinifi(v)
            if s:
                p.sozluk[s] += 1
            ham = str(v).strip()
            p.cok_kelime += len(ham.split()) >= 2
            p.kod_desen += bool(_KOD_DESENI.match(ham))
            p.sirket_eki += sirket_eki_var(ham)
        kk = rk if rk is not None else (str(v).strip() if t is None else "")
        p.kisa_kod += bool(kk and _KISA_KOD.match(kk))
        p.uzun_numara += rk is not None and len(rk) >= 5
    p.tekil = len(goruldu)
    return p


def sira_no_mu(p: SutunProfili, bitisik: bool) -> bool:
    """Kalem sıra no (1, 2, 3 … sipariş içinde ardışık, yeni siparişte 1'e döner). Miktar / sipariş no / firma kodu
    SANILMASIN diye ayrı tanınır. `bitisik`: örnek satırlar dosyadaki sırayla ardışık mı (≤ ORNEK_TAVAN satır).
    Ardışıksa: satırların ≥%95'inde değer 1 ya da bir öncekinin +1'i (ve en az %10'unda +1). Tabakalı örnekte
    (ardışıklık yok): 1'den başlayan tamsayılar, değer sıklığı büyüdükçe azalmaz, sayı(1) ≥ 2 × sayı(en büyük)."""
    if p.dolu < 5 or p.oran(p.sayi_say) < 0.98 or p.tamsayi_say != p.sayi_say or p.en_kucuk != 1             or not p.en_buyuk or p.en_buyuk > 999 or p.tekil < 2:
        return False
    if bitisik:
        onceki, uyan, artan, n = None, 0, 0, 0
        for x in p.sayilar:
            if x is None:
                continue
            n += 1
            art = onceki is not None and x == onceki + 1
            uyan += x == 1 or art
            artan += art
            onceki = x
        return uyan >= 0.95 * n and artan >= 0.1 * n
    say = Counter(int(x) for x in p.sayilar if x is not None)
    degerler = sorted(say)
    if degerler != list(range(1, degerler[-1] + 1)):
        return False
    return all(say[k + 1] <= 1.1 * say[k] for k in degerler[:-1]) and say[1] >= 2 * say[degerler[-1]]


def profil_cikar(headers: List[Any], rows: List[List[Any]]) -> List[SutunProfili]:
    """Tüm sütunların profili. `rows` önceden `ornek_satirlar` ile örneklenmiş olmalıdır (hiza için)."""
    genislik = max([len(headers)] + [len(r) for r in rows[:50]]) if rows else len(headers)
    hs = list(headers) + [""] * (genislik - len(headers))
    return [sutun_profili(i, hs[i], rows) for i in range(genislik)]


def sayi_metni(n: int) -> str:
    """Türkçe binlik: 1204 → '1.204'."""
    return f"{n:,}".replace(",", ".")
