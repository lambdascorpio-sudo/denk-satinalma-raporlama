"""Kapsamlı arama (Tur 33-A) — TEK YARDIMCI: sorgu ayrıştırıcı + arama katlaması + tür bazlı arama.

Kullananlar: `GET /api/ara` (Ara ekranı, Ctrl K) ve liste ekranlarının arama kutuları (Siparişler, Tedarikçiler,
Ürünler, Teklifler — `?search=`). Hepsi AYNI katlama ve AYNI virgüllü çoklu terim kuralıyla eşleşir.

Katlama (`katla`) yalnız ARAMA içindir: kimlik anahtarları (`kimlik.ad_anahtari` / `numara_anahtari`) DEĞİŞMEZ —
"ÇAM LTD" ile "CAM LTD" kayıt kimliğinde iki ayrı tedarikçidir (T13F #8); aramada ikisi de "cam" ile bulunur.

Yetki: arama YETKİYİ AŞMAZ. Veri bağlantının gölge görünümlerinden okunur (firma + sütun kuralı, database.get_db) —
ikinci süzme yolu yok. Her sonuç türü kendi EKRAN koşuluna bağlıdır (TUR_EKRANLARI); koşulu sağlanmayan tür hiç
aranmaz, grubu ve sayısı yanıtta YOKTUR. Kişi sonucu ayrıca `ekip.kisi` ister.
"""
from __future__ import annotations

import json
import math
import re
import unicodedata
from functools import lru_cache
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Sequence, Tuple

from fastapi import HTTPException

from app import ayar_kayit as AK
from app.services import tesis as tesis_svc
from app.services.kimlik import numara_anahtari

# ── Etiketler — TEK yapılandırma listesi (tür → eşanlamlar; Türkçe + ASCII + İngilizce) ──────────────────────────────
# Eşanlamlar katlanarak karşılaştırılır: "Tedarikçi" = "tedarikci" = "TEDARİKÇİ". "firma" tedarikçi DEĞİLDİR (şirket).
ETIKETLER: Tuple[Tuple[str, str, Tuple[str, ...]], ...] = (
    ("tedarikci", "Tedarikçi", ("tedarikçi", "ted", "supplier", "vendor")),
    ("urun", "Ürün", ("ürün", "malzeme", "stok", "product", "item", "kod")),
    ("siparis", "Sipariş", ("sipariş", "po", "order")),
    ("talep", "Talep", ("talep", "req", "requisition")),
    ("teklif", "Teklif", ("teklif", "rfq", "quote")),
    ("firma", "Firma", ("firma", "şirket", "company")),
    ("tesis", "Tesis", ("tesis", "fabrika", "plant")),
    ("kisi", "Kişi", ("kişi", "satınalmacı", "onaycı", "talepçi", "buyer", "approver", "person")),
    ("grup", "Ürün grubu", ("grup", "kategori", "category", "group")),
    ("ekran", "Ekran", ("ekran", "sayfa", "analiz", "rapor", "report", "page", "screen")),
)
TURLER: Tuple[str, ...] = tuple(t for t, _a, _e in ETIKETLER)
TUR_ADI: Dict[str, str] = {t: a for t, a, _e in ETIKETLER}
# Kişi etiketi rolü de söyleyebilir (onaycı: x → yalnız onaycı rolünde)
KISI_ROLU = {"satinalmaci": "satinalmaci", "buyer": "satinalmaci", "onayci": "onayci", "approver": "onayci",
             "talepci": "talepci"}

# Tür → sonucu açabilmek için gereken ekran koşulu (yetki_profili.kosul_saglanir biçimi: her grup VEYA kümesi).
# Kayıt çekmecesi açan türler çekmece zincirine (CEKMECE_EKRANLARI) bağlıdır — ESLEME'deki çekmece uçlarıyla aynı.
# "ekran" türünde koşul satır başına (katalogdaki ekran anahtarı) uygulanır.
def tur_kosullari() -> Dict[str, Any]:
    from app.yetki_profili import CEKMECE_EKRANLARI
    c = (tuple(CEKMECE_EKRANLARI),)
    return {"tedarikci": c, "urun": c, "siparis": c, "firma": c, "tesis": c, "talep": (("siparisler",),),
            "teklif": (("teklifler",),), "grup": (("urunler",),), "kisi": (("ekip.kisi",),), "ekran": ()}


EN_AZ = 2                 # Ara ekranı: katlanmış terimin en az harf/rakam sayısı (daha kısası yok sayılır, işaretlenir).
#                           Liste aramaları (?search=) tek karakterle de süzer (33-A öncesi davranış, Tur 33-B).
AZAMI_TERIM = 20          # virgüllü terim üst sınırı — fazlası 422 (SQLite "Expression tree is too large" 500'ü yerine)
AZAMI_UZUNLUK = 500       # sorgu metni üst sınırı — /api/ara `q` ve liste uçlarının `search` parametresiyle aynı


class AramaSiniri(HTTPException):
    """Sorgu sınırı aşıldı → 422 (liste uçları, Excel ve /api/ara aynı kural)."""

    def __init__(self, detay: str):
        super().__init__(status_code=422, detail=detay)
VARSAYILAN_ADET, AZAMI_ADET = 8, 50

# ── Katlama ─────────────────────────────────────────────────────────────────────────────────────────────────────────
_OZEL = {"ı": "i", "İ": "i", "I": "i", "ß": "ss", "æ": "ae", "Æ": "ae", "ø": "o", "Ø": "o", "đ": "d", "Đ": "d",
         "ł": "l", "Ł": "l", "œ": "oe", "Œ": "oe", "þ": "th", "ð": "d"}


@lru_cache(maxsize=1 << 17)
def _harf(c: str) -> str:
    """Tek karakterin katlanmış biçimi: '' (harf/rakam değil) ya da küçük ASCII'ye inmiş harf/rakam(lar)."""
    if c in _OZEL:
        return _OZEL[c]
    s = "".join(x for x in unicodedata.normalize("NFKD", c) if not unicodedata.combining(x)).lower()
    return "".join(x for x in s if x.isalnum())


@lru_cache(maxsize=1 << 16)
def _bitisik(v: str) -> Tuple[str, Tuple[int, ...]]:
    """(harf/rakam dışı her şeyi atılmış katlanmış metin, her katlanmış karakterin özgün metindeki konumu)."""
    out: List[str] = []
    harita: List[int] = []
    for i, c in enumerate(unicodedata.normalize("NFC", v)):
        f = _harf(c)
        for x in f:
            out.append(x)
            harita.append(i)
    return "".join(out), tuple(harita)


def katla(v: Any) -> str:
    """Arama katlaması (görünen biçim): büyük/küçük ve Türkçe/aksanlı harf farkı yok sayılır ('Çamkıya' =
    'camkiya' = 'ÇAMKIYA' = 'camkıya'), noktalama boşluğa, çoklu boşluk teke iner."""
    if v is None:
        return ""
    s = unicodedata.normalize("NFC", str(v))
    # Tek başına kalan birleşen işaret (NFC'de birleşmeyen "i̇" = i + U+0307) harfin parçasıdır: atılır, boşluğa dönmez
    return " ".join("".join(_harf(c) or ("" if unicodedata.combining(c) else " ") for c in s).split())


def bitisik(v: Any) -> str:
    """Karşılaştırma biçimi: katlama + boşluk/noktalama tamamen atılır ('PO-0012' = 'po 0012' = 'po0012')."""
    return _bitisik(str(v))[0] if v is not None else ""


# ── Ayrıştırıcı ─────────────────────────────────────────────────────────────────────────────────────────────────────
_ETIKET_HARITA: Dict[str, str] = {}
for _t, _a, _es in ETIKETLER:
    for _w in (_t, _a) + _es:
        _ETIKET_HARITA[bitisik(_w)] = _t
# Tur 65-A: noktalı virgül her zaman, virgül YALNIZ iki rakamın arasında değilse ayırır — "1250,5" tek terimdir (Türkçe
# ondalık), "elma, armut" / "elma,armut" iki terim. İstemci eşi: web/src/ui/TabloArama.tsx `aramaTerimleri` (AYNI desen).
_AYRAC = re.compile(r";|(?<!\d),|,(?!\d)")
_ETIKETLI = re.compile(r"^\s*([^:\d][^:]{0,29}?)\s*:(.*)$", re.S)


def etiket_turu(etiket: str) -> Optional[str]:
    return _ETIKET_HARITA.get(bitisik(etiket))


def ayristir(q: Optional[str]) -> List[Dict[str, Any]]:
    """Sorgu → terimler. Virgül ve noktalı virgül ayırır (iki rakam arasındaki virgül ondalıktır, ayırmaz — `_AYRAC`);
    her terim isteğe bağlı `etiket:` öneki taşır.
    Bilinmeyen önek ("ABC Ltd: Şube") etiket DEĞİLDİR: terimin TAMAMI etiketsiz aranır (Tur 33-B).
    Boş değerli etiket terim sayılmaz (`bos`). Sınır: en çok AZAMI_UZUNLUK karakter ve AZAMI_TERIM terim (aşan 422).
    Terim: {ham, etiket (tür | None), etiket_ham, deger, katli, bit, numara, kisa, rol}.
    `numara` yalnız terim TAMAMEN rakamsa dolar (baştaki sıfırsız biçim; kural alan_skoru'nda)."""
    q = q or ""
    if len(q) > AZAMI_UZUNLUK:
        raise AramaSiniri(f"Arama en çok {AZAMI_UZUNLUK} karakter olabilir.")
    parcalar = [p.strip() for p in _AYRAC.split(q) if p.strip()]
    if len(parcalar) > AZAMI_TERIM:
        raise AramaSiniri(f"En çok {AZAMI_TERIM} arama terimi yazılabilir ({len(parcalar)} yazıldı).")
    terimler: List[Dict[str, Any]] = []
    for ham in parcalar:
        tur, etiket_ham, deger = None, None, ham
        m = _ETIKETLI.match(ham)
        if m and etiket_turu(m.group(1).strip()) is not None:
            etiket_ham, deger = m.group(1).strip(), m.group(2).strip()
            tur = etiket_turu(etiket_ham)
        bit = bitisik(deger)
        rol = KISI_ROLU.get(bitisik(etiket_ham or "")) if tur == "kisi" else None
        terimler.append({"ham": ham, "etiket": tur, "etiket_ham": etiket_ham, "deger": deger, "katli": katla(deger),
                         "bit": bit, "numara": (bit.lstrip("0") or "0") if bit.isdigit() else None,
                         "kisa": 0 < len(bit) < EN_AZ, "bos": not bit, "rol": rol})
    return terimler


def gecerli(terimler: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Ara ekranının terimleri: boş ve EN_AZ'dan kısa terim yok sayılır (yanıtta `yok_sayildi`)."""
    return [t for t in terimler if not t["kisa"] and not t["bos"]]


def liste_gecerli(terimler: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Liste aramalarının (?search=, Excel) terimleri: yalnız boş / yalnız noktalama terim yok sayılır — tek karakter
    de süzer (33-A öncesi davranış)."""
    return [t for t in terimler if not t["bos"]]


# ── Eşleşme ─────────────────────────────────────────────────────────────────────────────────────────────────────────
TAM, BAS, ICERIR = 3, 2, 1


_RAKAM = re.compile(r"\d+")


def _rakam_parcalari(katli: str) -> FrozenSet[str]:
    """Alanın rakam parçaları (katlanmış metindeki rakam dizileri), baştaki sıfırsız: 'PO-0120-A' → {'120'}."""
    return frozenset(r.lstrip("0") or "0" for r in _RAKAM.findall(katli))


_ISO_TARIH = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ]|$)")


def bicimler(deger: Any) -> Tuple[str, ...]:
    """Tur 64-A: hücrenin ekranda görünebilen yazımları — arama kullanıcının gördüğü biçimle de bulsun.
    Sayı: ham ("1250.5") + Türkçe biçim ("1.250,50"; tam sayıysa "1.250") — katlamada noktalama düştüğünden "1250",
    "1.250", "1250,5" hepsi eşleşir. ISO tarih ("2026-03-12…"): ham + "12.03.2026". Diğerleri olduğu gibi."""
    if isinstance(deger, bool):
        return (str(deger),)
    if isinstance(deger, (int, float)):
        if isinstance(deger, float) and not math.isfinite(deger):
            return ()
        out = [str(deger), f"{deger:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")]
        if float(deger).is_integer():
            out.append(f"{int(deger):,}".replace(",", "."))
        return tuple(out)
    s = str(deger)
    m = _ISO_TARIH.match(s)
    if m:
        return (s, f"{m.group(3)}.{m.group(2)}.{m.group(1)}")
    return (s,)


def alan_skoru(bit: str, numara: Optional[str], deger: Any) -> int:
    """Tek alan × tek terim (bkz. `_alan_skoru`). Tur 64-A: sayı ve ISO tarih alanı görünen Türkçe yazımlarıyla da
    karşılaştırılır (`bicimler`) — tutar "1.250,50", tarih "12.03.2026" ile bulunur."""
    if deger is None or not bit:
        return 0
    if isinstance(deger, (int, float)) or (isinstance(deger, str) and _ISO_TARIH.match(deger)):
        # sayı / tarih alanı (tutar, adet, kur, tarih): yalnız yazım eşleşmesi — baştaki sıfır eşitliği (KOD kuralı) bunlara
        # uygulanmaz ("0001" kalem sayısı 1'i ya da "…-03-01" tarihini bulmaz; t33a test_liste_bastaki_sifir_fazla_eslesmez)
        return max((_alan_skoru(bit, None, b) for b in bicimler(deger)), default=0)
    return _alan_skoru(bit, numara, deger)


def _alan_skoru(bit: str, numara: Optional[str], deger: Any) -> int:
    """Tek alan × tek terim: 3 tam · 2 başlangıç (alanın ya da bir sözcüğünün başı) · 1 içerir · 0 yok.
    Baştaki sıfır (Tur 33-B daraltması): YALNIZ terim tamamen rakamsa ve YALNIZ alanın tamamı ya da bir rakam parçasıyla
    SAYI OLARAK EŞİTLİKTE yok sayılır ('0120' = '120' = 'K-00120'). Önek / içerir eşleşmesi yazıldığı gibidir
    ('0120' → '01205' önek): '007' 'K-77'yi, '0001' 'SA-1001'i, '0120' '1205'i BULMAZ."""
    if deger is None or not bit:
        return 0
    s = str(deger)
    f = _bitisik(s)[0]
    if not f:
        return 0
    if f == bit:
        return TAM
    k = katla(s)
    na = numara_anahtari(s) if numara is not None else None
    return _skor_ic(bit, numara, f, k.split(), na if na and na.isdigit() else None,
                    _rakam_parcalari(k) if numara is not None else frozenset())


def _skor_ic(bit, numara, f, sozcuk, na, rakamlar) -> int:
    """`alan_skoru` ile dizin eşi `_skor_h`'in ORTAK kuralı (f ≠ bit durumunda)."""
    if numara is not None and na == numara:
        return TAM
    if f.startswith(bit) or any(w.startswith(bit) for w in sozcuk):
        return BAS
    if bit in f or (numara is not None and numara in rakamlar):
        return ICERIR
    return 0


def skor(bit: str, numara: Optional[str], *alanlar) -> int:
    return max((alan_skoru(bit, numara, a) for a in alanlar), default=0)


def sql_skor(bit, numara, *alanlar):
    """SQL işlevi `ara_skor(bit, numara, alan…)`. KAYDI YALNIZ database.get_db yapar (tek kayıt noktası; detektör
    tests/test_t13k_numara_anahtari.py izinli özel işlevleri yalnız oradan okur)."""
    try:
        return skor(bit or "", numara or None, *alanlar)
    except Exception:         # SQLite işlevi istisna fırlatırsa sorgu düşer; arama asla 500 vermemeli
        return 0


def metin_eslesir(terimler: Sequence[Dict[str, Any]], *alanlar) -> bool:
    """Python tarafı liste araması (Ürünler / Teklifler): her terim (tek karakter dahil) alanlardan birinde (VE)."""
    return all(skor(t["bit"], t["numara"], *alanlar) > 0 for t in liste_gecerli(terimler))


def satir_degerleri(r: Dict[str, Any], anahtarlar: Optional[Iterable[str]] = None) -> List[Any]:
    """Tur 64-A: Python'da süzülen listelerde satırın aranan değerleri — düz (metin/sayı) alanlar; iç kimlikler (`id`,
    `*_id`) ve iç içe yapılar hariç. `anahtarlar` verilirse YALNIZ onlar (+ serbest alanlar `alan:…`) — tablonun görünen
    sütunları; iç neden kodları (ör. `not_comparable`) aranmaz."""
    izin = set(anahtarlar) if anahtarlar is not None else None
    return [v for k, v in r.items() if v is not None and not isinstance(v, bool) and isinstance(v, (str, int, float))
            and k != "id" and not k.endswith("_id")
            and (izin is None or k in izin or k.startswith("alan:"))]


def sql_kosulu(search: Optional[str], alanlar: Sequence[str]) -> Tuple[str, list]:
    """Liste uçlarının (`?search=`) SQL koşulu: virgüllü her terim alanlardan birinde (VE); etiket öneki yok sayılır
    (liste zaten tek türdür). Terim yoksa ('', [])."""
    parcalar, params = [], []
    for t in liste_gecerli(ayristir(search)):
        parcalar.append(f"ara_skor(?, ?, {', '.join(alanlar)}) > 0")
        params += [t["bit"], t["numara"]]
    return (" AND ".join(parcalar), params)


def vurgu(metin: Any, terimler: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Başlığın parçaları [{metin, vurgu}] — eşleşen bölümler işaretli (HTML YOK; arayüz <mark> ile çizer)."""
    s = unicodedata.normalize("NFC", "" if metin is None else str(metin))
    if not s:
        return []
    f, harita = _bitisik(s)
    isaret = [False] * len(s)

    def isaretle(i, n):
        for k in range(harita[i], harita[i + n - 1] + 1):
            isaret[k] = True
    for t in terimler:
        igne = t["bit"]
        if igne:
            i = f.find(igne)
            while i >= 0:
                isaretle(i, len(igne))
                i = f.find(igne, i + 1)
        if t.get("numara"):            # baştaki sıfırsız eşitlik: yalnız sayı olarak eşit rakam parçası işaretlenir
            for m in _RAKAM.finditer(f):
                if (m.group().lstrip("0") or "0") == t["numara"]:
                    isaretle(m.start(), len(m.group()))
    out: List[Dict[str, Any]] = []
    for c, v in zip(s, isaret):
        if out and out[-1]["vurgu"] == v:
            out[-1]["metin"] += c
        else:
            out.append({"metin": c, "vurgu": v})
    return out


# ── Tür ilişkileri: hangi etiket bu türü nasıl daraltır ─────────────────────────────────────────────────────────────
# OWN: etiketsiz ya da kendi etiketi → kendi alanları. ILISKI: başka türün etiketi → ilişkili kayıt (ör. sipariş ×
# tedarikçi: siparişin tedarikçisi). İlişkisi olmayan etiket bu türü DIŞARIDA bırakır (tedarikçi: x → ekran aranmaz).
ILISKI: Dict[str, FrozenSet[str]] = {
    "tedarikci": frozenset({"urun", "firma", "grup"}),
    "urun": frozenset({"tedarikci", "firma", "grup"}),
    "siparis": frozenset({"tedarikci", "urun", "firma", "kisi", "talep", "teklif", "grup"}),
    "talep": frozenset({"urun", "firma", "kisi", "grup"}),
    "teklif": frozenset({"tedarikci", "urun", "firma", "talep", "grup"}),
    "firma": frozenset(), "tesis": frozenset(), "kisi": frozenset(), "grup": frozenset(), "ekran": frozenset(),
}


def tur_terimleri(tur: str, terimler: Sequence[Dict[str, Any]]) -> Optional[Tuple[list, list]]:
    """(kendi terimleri, ilişki terimleri) ya da None (bu tür aranmaz)."""
    kendi, iliski = [], []
    for t in terimler:
        e = t["etiket"]
        if e is None or e == tur:
            kendi.append(t)
        elif e in ILISKI[tur]:
            iliski.append(t)
        else:
            return None
    if not kendi and not iliski:
        return None
    return kendi, iliski


# ── Ekran / analiz / ayar kataloğu (Ara'nın "ekran" türü) ───────────────────────────────────────────────────────────
# Adlar ve yollar arayüzün menü kataloglarıyla AYNI (web/src/nav.ts NAV · pages/AnalizlerPage.tsx ANALIZ_SEKMELERI ·
# pages/AyarlarPage.tsx bölümleri · YONETIM_NAV); eşitlik tests/test_t33a_arama.py'de denetlenir (sapma = kırmızı).
# (anahtar, ad, üst, yol, gereken ekran, anahtar kelimeler)
# Tur 53 P0b (Mesaj 38): eski Ayarlar `?bolum=` anahtarı → yeni rota (PLAN-M38 §1 "Yeni rota" sütunu). Ctrl K satırları
# bu tablodan; test eski menünün her anahtarının burada olduğunu denetler (tests/test_t33a_arama.py).
AYAR_ROTALARI: Dict[str, str] = {
    "kullanicilar": "/ayarlar/erisim/kullanicilar", "yetki-profilleri": "/ayarlar/erisim/roller",
    "veri-yetkisi": "/ayarlar/erisim/roller",
    "sozluk": "/ayarlar/tanim/sozluk", "kisi-esleme": "/ayarlar/tanim/kisi", "kategoriler": "/ayarlar/tanim/kategori",
    "birim-esleme": "/ayarlar/tanim/birim",
    "tesisler": "/ayarlar/tanim/tesisler",
    "nakliye": "/ayarlar/kurallar/nakliye", "esikler": "/ayarlar/kurallar/tumu",
    "surec-esikleri": "/ayarlar/kurallar/tumu", "ekip-esikleri": "/ayarlar/kurallar/ekip",
    "yedekler": "/ayarlar/veri/yedekler", "veri-duzeltme": "/ayarlar/veri/duzeltme",
    "ogrenilen": "/ayarlar/veri/basliklar", "veri-yonetimi": "/ayarlar/veri/yuklemeler",
    "yayin": "/ayarlar/sistem/yayin", "denetim": "/ayarlar/sistem/denetim", "veri-yol-haritasi": "/ayarlar/sistem/yol",
}

EKRAN_KATALOGU: Tuple[Tuple[str, str, str, str, str, str], ...] = (
    ("ozet", "Özet", "İzle", "/ozet", "ozet", "pano dashboard genel bakış kpi harcama özeti tasarruf"),
    # Tur 47-F/H/L: Açık siparişler — kendi ekran anahtarı 'acik_siparisler' (app/yetki_profili.py acik-siparisler uçları)
    ("acik-siparisler", "Açık siparişler", "İzle", "/acik-siparisler", "acik_siparisler",
     "açık sipariş bekleyen gelmesi gereken gecikmiş termin fatura sapması yanlış bağlanma"),
    ("bulgular", "Bulgular", "İzle", "/bulgular", "bulgular", "bulgu uyarı anomali finding dikkat"),
    ("risk", "Risk", "İzle", "/risk", "risk", "risk gecikme geciken teslim tek kaynak riskli tedarikçi"),
    ("talepler", "Talepler", "Kayıtlar", "/talepler", "talepler", "talep istek requisition talepçi bekleyen"),
    ("siparisler", "Siparişler", "Kayıtlar", "/siparisler", "siparisler", "sipariş po order kalem"),
    ("tedarikciler", "Tedarikçiler", "Kayıtlar", "/tedarikciler", "tedarikciler", "tedarikçi supplier vendor karne"),
    ("urunler", "Ürünler", "Kayıtlar", "/urunler", "urunler", "ürün malzeme stok product fiyat"),
    ("teklifler", "Teklifler", "Kayıtlar", "/teklifler", "teklifler",
     "teklif rfq quote teklif karşılaştırma tasarruf savings fazla ödeme"),
    ("analizler", "Analizler", "Analiz", "/analizler", "analizler", "analiz analysis"),
    ("ekip", "Ekip", "Analiz", "/ekip", "ekip", "ekip satınalmacı talepçi onaycı onay süresi kişi performans"),
    ("raporlar", "Raporlar", "Analiz", "/raporlar", "raporlar", "rapor report excel kayıtlı rapor"),
    # Tur 37-L: gizli ekran (YP.GIZLI_EKRANLAR) — `_ekran` satırı yalnız ekran AÇIKSA döner (e in acik); yetkisiz
    # kullanıcının aramasında ne ad ne yol görünür.
    ("yonetici", "Yönetici Göstergeleri", "Yönetici", "/yonetici", "yonetici",
     "yönetici gösterge kpi birleştirme fırsatı kural dışı harcama seri onay pazarlık kartı kategori paneli"),
    ("harcama", "Harcama", "Analizler", "/analizler/harcama", "analizler",
     "harcama spend pareto abc kategori harcaması sankey dağılım"),
    ("fiyat", "Fiyat", "Analizler", "/analizler/fiyat", "analizler",
     "fiyat price fiyat değişimi enflasyon birim fiyat fiyat endeksi"),
    ("nakit-vade", "Nakit ve vade", "Analizler", "/analizler/nakit-vade", "analizler",
     "nakit vade ödeme payment cari bakiye mali işler"),
    ("nakliye", "Nakliye", "Analizler", "/analizler/nakliye", "analizler",
     "nakliye navlun kargo yükleme tipi nakliye dahil hariç ticari şart"),
    ("tedarikci-portfoyu", "Tedarikçi portföyü", "Analizler", "/analizler/tedarikci-portfoyu", "analizler",
     "portföy kraljic segment bağımlılık abc yoğunlaşma"),
    ("performans", "Performans", "Analizler", "/analizler/performans", "analizler",
     "performans teslim süresi lead time otif zamanında teslim karne scorecard gecikme"),
    ("surec-uyum", "Süreç ve uyum", "Analizler", "/analizler/surec-uyum", "analizler",
     "süreç uyum onay süresi onaysız compliance maverick üç yönlü eşleşme"),
    ("kesfet", "Keşfet", "Analizler", "/analizler/kesfet", "analizler", "keşfet kırılım pivot explore"),
    ("veri-kapsami", "Veri kapsamı", "Analizler", "/analizler/veri-kapsami", "analizler",
     "veri kapsamı eksik sütun coverage"),
    ("genis-analizler", "Geniş analizler", "Analizler", "/analizler/genis-analizler", "analizler",
     "geniş analizler olgunluk"),
    # Sekme tesis kapısına bağlı (AnalizlerPage TESIS_SEKMESI); kapı kapalıyken _ekran sunmaz
    ("tesis-karsilastirma", "Tesis karşılaştırma", "Analizler", "/analizler/tesis-karsilastirma", "analizler",
     "tesis karşılaştırma fabrika kıyas"),
    ("iceri-aktar", "İçeri Aktar", "Yönetim", "/iceri-aktar", "iceri_aktar", "içe aktarma import yükle excel dosya"),
    ("ayarlar", "Ayarlar", "Yönetim", "/ayarlar", "ayarlar", "ayar settings"),
    # Tur 53 P0b (Mesaj 38): Ayarlar bölümleri YENİ rotalarda (/ayarlar/<grup>/<bolum>, PLAN-M38 §1 "Yeni rota");
    # eski `?bolum=` adresleri istemcide yönlendirilir. Analiz/Süreç/Ekip eşikleri → Hesap kuralları (konu satırları aşağıda)
    ("ayar:kullanicilar", "Kullanıcılar", "Ayarlar › Erişim", AYAR_ROTALARI["kullanicilar"], "ayarlar",
     "kullanıcı user şifre"),
    ("ayar:yetki-profilleri", "Roller", "Ayarlar › Erişim", AYAR_ROTALARI["yetki-profilleri"], "ayarlar",
     "rol yetki profil izin permission"),
    ("ayar:sozluk", "Kod sözlüğü", "Ayarlar › Tanımlar", AYAR_ROTALARI["sozluk"], "ayarlar", "sözlük kod adı"),
    ("ayar:kisi-esleme", "Kişi eşleme", "Ayarlar › Tanımlar", AYAR_ROTALARI["kisi-esleme"], "ayarlar",
     "kişi eşleme birleştir"),
    ("ayar:kategoriler", "Kategoriler", "Ayarlar › Tanımlar", AYAR_ROTALARI["kategoriler"], "ayarlar",
     "kategori grup kategorisiz"),
    ("ayar:tesisler", "Tesisler", "Ayarlar › Tanımlar", AYAR_ROTALARI["tesisler"], "ayarlar", "tesis kodu fabrika tanım"),
    ("ayar:birim-esleme", "Birim eşleme", "Ayarlar › Tanımlar", AYAR_ROTALARI["birim-esleme"], "ayarlar",
     "birim ölçü birimi unit eşleme adet kg"),
    ("ayar:veri-duzeltme", "Veri düzeltme", "Ayarlar › Veri bakımı", AYAR_ROTALARI["veri-duzeltme"], "ayarlar",
     "veri düzeltme birleştirme benzer"),
    ("ayar:veri-yonetimi", "Yüklemeler", "Ayarlar › Veri bakımı", AYAR_ROTALARI["veri-yonetimi"], "ayarlar",
     "yükleme geri al veri yönetimi sıfırlama silme"),
    ("ayar:yedekler", "Yedekler", "Ayarlar › Veri bakımı", AYAR_ROTALARI["yedekler"], "ayarlar",
     "yedek backup geri yükle"),
    ("ayar:ogrenilen", "Öğrenilen başlıklar", "Ayarlar › Veri bakımı", AYAR_ROTALARI["ogrenilen"], "ayarlar",
     "başlık sütun eşleme"),
    ("ayar:yayin", "Yayın", "Ayarlar › Sistem", AYAR_ROTALARI["yayin"], "ayarlar", "yayın profili ağ erişim"),
    ("ayar:denetim", "Denetim kaydı", "Ayarlar › Sistem", AYAR_ROTALARI["denetim"], "ayarlar",
     "denetim audit log kayıt"),
    ("ayar:veri-yol-haritasi", "Veri yol haritası", "Ayarlar › Sistem", AYAR_ROTALARI["veri-yol-haritasi"], "ayarlar",
     "yol haritası olgunluk"),
    # Tur 63 (Mesaj 41): kalıcı hariç tutma kuralları — bölüm yalnız yöneticiye açılır (kayit.ts izin), arama satırı
    # diğer Ayarlar satırlarıyla aynı ekran iznine bağlı
    ("ayar:haric", "Hariç tutma", "Ayarlar › Hesap kuralları", "/ayarlar/kurallar/haric", "ayarlar",
     "hariç tut kalıcı kural rapordan çıkar satır çıkarma yıllık anlaşma depozito hesaptan çıkar"),
    ("ayar:esikler", "Hesap kuralları", "Ayarlar", AYAR_ROTALARI["esikler"], "ayarlar",
     "kural eşik threshold analiz eşikleri süreç eşikleri"),
    *((f"kural:{_k}", f"{_ad} kuralları", "Ayarlar › Hesap kuralları", f"/ayarlar/kurallar/{_k}", "ayarlar",
       f"kural eşik {_ad.lower()} {AK.konu_anahtar_kelimeleri(_k)}"
       + (" nakliye kalemi bağlama pencere BT sütun listesi navlun kargo" if _k == "nakliye" else "")
       + (" ekip eşikleri süreç onay süresi" if _k == "ekip" else ""))
      for _k, _ad in AK.KONULAR),
)


# ── Arama motoru ────────────────────────────────────────────────────────────────────────────────────────────────────
# Hız (Tur 33-A ölçümü: SQL içi Python işleviyle 11 bin sipariş × alan araması ~1,1 sn): eşleşme bellek içi DİZİNDE yapılır.
# Dizin isteğin GÖLGE GÖRÜNÜMLERİNDEN (firma + sütun kuralı) kurulur ve içgörü önbelleğinde (icgoru.onbellekli) veri
# sürümü + yetki kapsamı anahtarıyla tutulur → bir kullanıcının dizini başka kapsamın kaydını hiç içermez. Dönem/firma/alan
# süzgeci (po_filter) son adımda SQL ile uygulanır. Şema değişikliği YOK.

_Hazir = Tuple[str, Tuple[str, ...], Optional[str], FrozenSet[str]]
_ALAN_ONB: Dict[str, _Hazir] = {}


def _hazir(v: Any) -> Optional[_Hazir]:
    """Alanın önceden katlanmış hâli: (bitişik, sözcükler, numara anahtarı, baştaki sıfırsız rakam parçaları)."""
    if v is None:
        return None
    s = str(v)
    h = _ALAN_ONB.get(s)
    if h is None:
        f = _bitisik(s)[0]
        if not f:
            h = ("", (), None, frozenset())
        else:
            na = numara_anahtari(s)
            k = katla(s)
            h = (f, tuple(k.split()), na if na and na.isdigit() else None, _rakam_parcalari(k))
        if len(_ALAN_ONB) > 400_000:
            _ALAN_ONB.clear()
        _ALAN_ONB[s] = h
    return h


def _skor_h(t: Dict[str, Any], alanlar: Sequence) -> int:
    """`alan_skoru`nun hazır alanlarla eşi (aynı kural: _skor_ic)."""
    bit, numara, en = t["bit"], t["numara"], 0
    for h in alanlar:
        if not h or not h[0]:
            continue
        f, sozcuk, na, rakamlar = h
        sk = TAM if f == bit else _skor_ic(bit, numara, f, sozcuk, na, rakamlar)
        if sk == TAM:
            return TAM
        en = max(en, sk)
    return en


def _tesis_dizini(conn, H) -> Dict[int, dict]:
    """Aranabilir tesisler (Tur 77). Kapı kapalıyken boş; kısıtlı kullanıcıda kapsam dışı tesis AÇIKÇA dışarıda (firma görünümü
    tesise süzmeyebilir). Kimlik firma + tesistir: çıplak kod iki firmanın tesisini iki ayrı satır getirir. Etiket `tesis_etiket_sql`."""
    if not tesis_svc.boyut_acik(conn):
        return {}
    from app.database import aktif_tesis
    kapsam = aktif_tesis()
    out: Dict[int, dict] = {}
    for r in conn.execute(f"SELECT t.id, t.company_id, t.tesis_kodu, t.name, c.code, c.name, {tesis_svc.tesis_etiket_sql('t', 'c')} "
                          "FROM tesisler t JOIN companies c ON c.id = t.company_id"):
        if kapsam is None or r[0] in kapsam.ids:
            out[r[0]] = {"id": r[0], "cid": r[1], "firma_kodu": r[4], "firma": r[5], "etiket": r[6],
                         "h": (H(r[2]), H(r[3]), H(r[6]))}
    return out


def _dizin_kur(conn) -> Dict[str, Any]:
    H = _hazir
    d: Dict[str, Any] = {}
    # tedarikçi (gölge görünüm: kapsamda siparişi/teklifi/carisi olan)
    d["ted"] = {r[0]: {"id": r[0], "name": r[1], "code": r[2], "vkn": r[3], "n": r[4],
                       "h": (H(r[1]), H(r[2]), H(r[3]))} for r in conn.execute(
        "SELECT s.id, s.name, s.supplier_code, s.vkn, (SELECT COUNT(*) FROM purchase_orders po WHERE po.supplier_id = s.id) "
        "FROM suppliers s")}
    kat = {r[0]: r[1] for r in conn.execute("SELECT id, name FROM product_categories")}
    gorunur = {r[0] for r in conn.execute(
        "SELECT product_id FROM order_items WHERE product_id IS NOT NULL UNION SELECT product_id FROM quotes "
        "WHERE product_id IS NOT NULL UNION SELECT product_id FROM requisitions WHERE product_id IS NOT NULL")}
    kalem_n: Dict[int, int] = {r[0]: r[1] for r in conn.execute(
        "SELECT product_id, COUNT(*) FROM order_items WHERE product_id IS NOT NULL GROUP BY product_id")}
    d["urun"] = {}
    for r in conn.execute("SELECT id, code, name, category_id FROM products"):
        if r[0] not in gorunur:
            continue
        g = kat.get(r[3])
        d["urun"][r[0]] = {"id": r[0], "code": r[1], "name": r[2], "grup": g, "kat": r[3], "n": kalem_n.get(r[0], 0),
                           "h": (H(r[1]), H(r[2]), H(g))}
    kat_n: Dict[int, int] = {}
    for u in d["urun"].values():
        if u["kat"] is not None:
            kat_n[u["kat"]] = kat_n.get(u["kat"], 0) + 1
    d["kat"] = {k: {"id": k, "name": kat[k], "n": n, "h": (H(kat[k]),)} for k, n in kat_n.items() if k in kat}
    d["firma"] = {r[0]: {"id": r[0], "code": r[1], "name": r[2], "h": (H(r[1]), H(r[2]))}
                  for r in conn.execute("SELECT id, code, name FROM companies")}
    d["tesis"] = _tesis_dizini(conn, H)
    # siparişler + kalem ilişkileri
    po: Dict[int, dict] = {}
    from app.filters import kod_adi            # Tur 38: sipariş tipi Kod sözlüğü adıyla da bulunur (kod da)
    tip_adi = kod_adi(conn, "evrak_tipi")
    for r in conn.execute("SELECT po.id, po.order_no, po.order_type, po.internal_req_no, po.rfq_no, po.supplier_id, "
                          "po.company_id, po.donem_tarihi, po.requestor, po.buyer, po.approval_info, po.tesis_id, po.tesis_durumu "
                          "FROM purchase_orders po"):
        sup = d["ted"].get(r[5])
        po[r[0]] = {"id": r[0], "order_no": r[1], "order_type": r[2], "ireq": r[3], "rfq": r[4], "sid": r[5],
                    "cid": r[6], "tesis_id": r[11], "tesis_durumu": r[12], "tarih": r[7], "sup": sup["name"] if sup else None,
                    "h": (H(r[1]), H(r[2]), H(r[3]), H(r[4]), H(tip_adi(r[2]) if tip_adi(r[2]) != r[2] else None)), "hs": sup["h"][0] if sup else None,
                    "hk": (H(r[8]), H(r[9]), H(r[10])), "kalem_req": [], "kalem_rfq": []}
    urun_po: Dict[int, set] = {}
    for oid, pid, rq, rf in conn.execute("SELECT order_id, product_id, req_no, rfq_no FROM order_items"):
        o = po.get(oid)
        if o is None:
            continue
        if pid is not None:
            urun_po.setdefault(pid, set()).add(oid)
        if rq:
            o["kalem_req"].append(H(rq))
        if rf:
            o["kalem_rfq"].append(H(rf))
    d["po"], d["urun_po"] = po, urun_po
    d["req"] = {}
    for r in conn.execute("SELECT r.id, r.req_no, r.requestor, r.request_date, r.product_id, r.company_id, p.code, p.name "
                          "FROM requisitions r LEFT JOIN products p ON p.id = r.product_id"):
        d["req"][r[0]] = {"id": r[0], "req_no": r[1], "requestor": r[2], "tarih": r[3], "pid": r[4], "cid": r[5],
                          "name": r[7], "h": (H(r[1]), H(r[2]), H(r[6]), H(r[7])), "hk": (H(r[2]),)}
    tek: Dict[Tuple[str, str], dict] = {}
    for r in conn.execute("SELECT q.id, q.rfq_no, q.internal_req_no, q.supplier_id, q.product_id, q.company_id, "
                          "q.quote_date, s.name, p.code, p.name FROM quotes q LEFT JOIN suppliers s ON s.id = q.supplier_id "
                          "LEFT JOIN products p ON p.id = q.product_id"):
        k = (r[1] or "", r[2] or "")
        g = tek.setdefault(k, {"id": r[0], "rfq": r[1], "ireq": r[2], "sids": set(), "pids": set(), "cids": set(),
                               "tarih": None, "urun": None, "h": [H(r[1]), H(r[2])], "hn": (H(r[1]), H(r[2]))})
        g["id"] = min(g["id"], r[0])
        g["sids"].add(r[3]); g["pids"].add(r[4]); g["cids"].add(r[5])
        if r[6] and (g["tarih"] is None or r[6] > g["tarih"]):
            g["tarih"] = r[6]
        if r[9] and (g["urun"] is None or r[9] < g["urun"]):
            g["urun"] = r[9]
        g["h"] += [H(r[7]), H(r[8]), H(r[9])]
    d["tek"] = list(tek.values())
    # ilişki haritaları (tedarikçi ↔ ürün ↔ firma) — kapsamdaki siparişlerden
    sup_urun: Dict[int, set] = {}
    urun_sup: Dict[int, set] = {}
    sup_firma: Dict[int, set] = {}
    urun_firma: Dict[int, set] = {}
    for pid, oids in urun_po.items():
        for oid in oids:
            o = po[oid]
            if o["sid"] is not None:
                sup_urun.setdefault(o["sid"], set()).add(pid)
                urun_sup.setdefault(pid, set()).add(o["sid"])
            urun_firma.setdefault(pid, set()).add(o["cid"])
    for o in po.values():
        if o["sid"] is not None:
            sup_firma.setdefault(o["sid"], set()).add(o["cid"])
    d.update(sup_urun=sup_urun, urun_sup=urun_sup, sup_firma=sup_firma, urun_firma=urun_firma)
    return d


def dizin(conn) -> Dict[str, Any]:
    """İsteğin kapsamındaki arama dizini (önbellekli; anahtar: veri sürümü + firma/sütun yetkisi). PAYLAŞILIR: değiştirilmez."""
    from app.services.analytics import icgoru as I
    return I.onbellekli("ara_dizin", None, lambda: _dizin_kur(conn), kopya=lambda v: v)


# Tur 37-B: ısıtma kullanıcı KAPSAMLARINI da kurar (firma kısıtlı kullanıcının ilk araması soğuktu). Bellek tavanı:
# tam kapsam + en çok ISIT_KAPSAM_EN_COK farklı (firma, sütun) kapsamı — son oturum açanlar önce. Önbellek LRU tavanı
# (icgoru.ONBELLEK_TAVAN) ayrıca geçerli; ısıtma onu aşmaz, yalnız sırayla doldurur.
ISIT_KAPSAM_EN_COK = 6


def kullanici_kapsamlari(conn, en_cok: int) -> List[Tuple[Optional[FrozenSet[int]], tuple, Any]]:
    """Etkin kullanıcıların farklı (izinli firmalar, sütun kuralları) kapsamları — tam kapsam (None, (), None) ve boş firma
    kümesi (hiçbir veri) hariç; son oturumu en yeni olan önce, en çok `en_cok`. Profili atanmamış kullanıcı
    atlanır (göç yazımı ısıtmada yapılmaz; ilk isteğinde kendi kurar). Kapsam yetki_profili.kullanici_etkin'den —
    isteğin firma_kapsami'nın kullandığı TEK kaynak; anahtar normalleştirmesi database.gecici_kapsam ile aynı."""
    from app import yetki_profili
    from app.database import sutun_kurallari_normalle
    out, gorulen = [], {(None, (), None)}                                  # tam kapsam (Tur 77: tesis üçüncü parça)
    for r in conn.execute(
            "SELECT u.id FROM main.users u LEFT JOIN main.sessions s ON s.user_id = u.id "
            "WHERE u.is_active = 1 AND u.profile_id IS NOT NULL "
            "GROUP BY u.id ORDER BY MAX(s.created_at) IS NULL, MAX(s.created_at) DESC, u.id").fetchall():
        if len(out) >= en_cok:
            break
        e = yetki_profili.kullanici_etkin(conn, r[0])
        izinli = None if e.firmalar is None else frozenset(int(i) for i in e.firmalar)
        k = (izinli, sutun_kurallari_normalle(e.kurallar), e.tesisler)      # Tur 77: tesis kapsamı da ayrı dizin
        if k in gorulen or (izinli is not None and not izinli):
            continue
        gorulen.add(k)
        out.append(k)
    return out


def dizin_isit() -> None:
    """Tur 35-C ısıtma GİRİŞ NOKTASI: dizini önceden kurar (içe aktarma / silme / geri dönüş sonrası ilk arama soğuk
    beklemesin — 33-A ölçümü 1,6 sn). Çağıranın kapsamında `dizin()` ile AYNI anahtar; arama mantığına dokunmaz.
    Arka plan ısıtması (import_.analiz_isit_baslat) iş parçacığında koşar → tam kapsam (yönetici).
    Tur 37-B: ardından mevcut kullanıcıların farklı kapsamları (kullanici_kapsamlari) — her biri KENDİ gölge
    görünümlü bağlantısıyla (database.gecici_kapsam) kurulur, anahtarı o kapsamın isteğiyle aynıdır → kapsamlar
    karışmaz. Veri sürümü değişirse durur (yeni ısıtma tetiklenir)."""
    from app.database import gecici_kapsam, get_db
    from app.services.analytics import icgoru as I
    surum = I.veri_surumu()
    conn = get_db()
    try:
        dizin(conn)
        kapsamlar = kullanici_kapsamlari(conn, ISIT_KAPSAM_EN_COK) if ISIT_KAPSAM_EN_COK > 0 else []
    finally:
        conn.close()
    for izinli, sutun, tesis in kapsamlar:
        if I.veri_surumu() != surum:
            return
        with gecici_kapsam(izinli, sutun, tesis=tesis):     # Tur 77: kullanıcının kendi tesis kapsamı (arka plan: kapsam yok)
            c = get_db()
            try:
                dizin(c)
            finally:
                c.close()


def _eslesen(kayitlar: Iterable[dict], t, alan="h") -> set:
    return {k["id"] for k in kayitlar if _skor_h(t, k[alan]) > 0}


class _Baglam:
    """Bir aramanın ortak durumu: bağlantı + dizin + terim başına ilişkili kimlik kümeleri."""

    def __init__(self, conn):
        self.conn = conn
        self.d = dizin(conn)
        self._onb: Dict[Tuple[str, str], set] = {}

    def ids(self, tur: str, t: Dict[str, Any]) -> set:
        k = (tur, t["bit"] + "|" + (t["numara"] or ""))
        if k not in self._onb:
            d = self.d
            if tur == "tedarikci":
                v = _eslesen(d["ted"].values(), t)
            elif tur == "urun":
                v = _eslesen(d["urun"].values(), t)
            elif tur == "firma":
                v = _eslesen(d["firma"].values(), t)
            elif tur == "tesis":
                v = _eslesen(d["tesis"].values(), t)
            elif tur == "kategori":
                v = _eslesen(d["kat"].values(), t)
            elif tur == "grup":
                ks = self.ids("kategori", t)
                v = {u["id"] for u in d["urun"].values() if u["kat"] in ks}
            else:
                raise KeyError(tur)
            self._onb[k] = v
        return self._onb[k]

    def urun_siparisleri(self, pids: set) -> set:
        out: set = set()
        for p in pids:
            out |= self.d["urun_po"].get(p, set())
        return out


def _sirala(satirlar: List[dict], kendi: list, alanlar, ikincil) -> List[dict]:
    """Sıralama: tam > başlangıç > içerir (kendi terimlerinin EN ZAYIFI), tür içinde ikincil (hacim / son tarih)."""
    skorlu = [(min([_skor_h(t, alanlar(s)) or ICERIR for t in kendi] or [ICERIR]), s) for s in satirlar]
    skorlu.sort(key=lambda x: (-x[0], ikincil(x[1])))
    return [s for _sk, s in skorlu]


def _ters_tarih(v) -> str:
    """Son tarih önce: tarih metnini ters sıralanabilir anahtara çevirir (boş en sonda)."""
    if not v:
        return "~"
    return "".join(chr(0x7E - ord(c)) if 0x20 <= ord(c) < 0x7E else c for c in str(v))


def _alt(*parcalar) -> Optional[str]:
    return " · ".join(str(x) for x in parcalar if x) or None


def _kesisim(kume: Optional[set], yeni: set) -> set:
    return set(yeni) if kume is None else kume & yeni


def _tedarikci(b: _Baglam, kendi, iliski, suz) -> List[dict]:
    d, ids = b.d, None
    for t in kendi:
        ids = _kesisim(ids, b.ids("tedarikci", t))
    for t in iliski:
        e = t["etiket"]
        if e in ("urun", "grup"):
            ps = b.ids(e, t)
            ids = _kesisim(ids, {s for p in ps for s in d["urun_sup"].get(p, ())})
        elif e == "firma":
            fs = b.ids(e, t)
            ids = _kesisim(ids, {s for s, f in d["sup_firma"].items() if f & fs})
    rows = [d["ted"][i] for i in (ids or ()) if i in d["ted"]]
    rows = _sirala(rows, kendi, lambda s: s["h"], lambda s: (-s["n"], s["name"] or ""))
    return [{"kimlik": s["id"], "baslik": s["name"],
             "alt": _alt(s["code"] and f"Kod {s['code']}", s["vkn"] and f"VKN {s['vkn']}", f"{s['n']} sipariş"),
             "hedef": {"cekmece": {"kind": "tedarikci", "id": s["id"]}}} for s in rows]


def _urun(b: _Baglam, kendi, iliski, suz) -> List[dict]:
    d, ids = b.d, None
    for t in kendi:
        ids = _kesisim(ids, b.ids("urun", t))
    for t in iliski:
        e = t["etiket"]
        if e == "tedarikci":
            ss = b.ids(e, t)
            ids = _kesisim(ids, {p for s in ss for p in d["sup_urun"].get(s, ())})
        elif e == "firma":
            fs = b.ids(e, t)
            ids = _kesisim(ids, {p for p, f in d["urun_firma"].items() if f & fs})
        elif e == "grup":
            ids = _kesisim(ids, b.ids("grup", t))
    rows = [d["urun"][i] for i in (ids or ()) if i in d["urun"]]
    rows = _sirala(rows, kendi, lambda s: s["h"], lambda s: (-s["n"], s["name"] or ""))
    return [{"kimlik": s["id"], "baslik": s["name"], "alt": _alt(s["code"] and f"Kod {s['code']}", s["grup"],
                                                                 f"{s['n']} kalem"),
             "hedef": {"cekmece": {"kind": "urun", "id": s["id"]}}} for s in rows]


def siparis_kimlikleri(b: _Baglam, t, etiketli: bool = False) -> set:
    """Terimle eşleşen sipariş kimlikleri: no / tip / talep no / teklif no; etiketsizse tedarikçi adı ve kalem ürünü de."""
    po = b.d["po"]
    if etiketli:
        return {o["id"] for o in po.values() if _skor_h(t, o["h"]) > 0}
    out = {o["id"] for o in po.values() if _skor_h(t, o["h"]) > 0 or (o["hs"] and _skor_h(t, (o["hs"],)) > 0)}
    return out | b.urun_siparisleri(b.ids("urun", t))


_ROL_SIRASI = {"talepci": 0, "satinalmaci": 1, "onayci": 2}      # sipariş "hk" = (requestor, buyer, approval_info)


def _rol_alanlari(hk: tuple, rol: Optional[str]) -> tuple:
    return hk if rol is None else (hk[_ROL_SIRASI[rol]],)


def _siparis(b: _Baglam, kendi, iliski, suz) -> List[dict]:
    d, ids = b.d, None
    po = d["po"]
    for t in kendi:
        ids = _kesisim(ids, siparis_kimlikleri(b, t, etiketli=t["etiket"] == "siparis"))
    for t in iliski:
        e = t["etiket"]
        if e == "tedarikci":
            ss = b.ids(e, t)
            ids = _kesisim(ids, {o["id"] for o in po.values() if o["sid"] in ss})
        elif e in ("urun", "grup"):
            ids = _kesisim(ids, b.urun_siparisleri(b.ids(e, t)))
        elif e == "firma":
            fs = b.ids(e, t)
            ids = _kesisim(ids, {o["id"] for o in po.values() if o["cid"] in fs})
        elif e == "kisi":           # rol etiketi (onaycı:/satınalmacı:/talepçi:) yalnız o rolün alanında arar
            ids = _kesisim(ids, {o["id"] for o in po.values() if _skor_h(t, _rol_alanlari(o["hk"], t["rol"])) > 0})
        elif e == "talep":
            ids = _kesisim(ids, {o["id"] for o in po.values()
                                 if _skor_h(t, (o["h"][2],)) > 0 or _skor_h(t, o["kalem_req"]) > 0})
        elif e == "teklif":
            ids = _kesisim(ids, {o["id"] for o in po.values()
                                 if _skor_h(t, (o["h"][3],)) > 0 or _skor_h(t, o["kalem_rfq"]) > 0})
    ids = ids or set()
    from app.filters import po_filter
    flt, fp = po_filter(suz.get("year"), suz.get("company_id"))       # dönem / firma / alan süzgeci (ortak)
    if ids and flt.strip():
        ids = {r[0] for r in b.conn.execute(
            f"SELECT po.id FROM purchase_orders po WHERE po.id IN (SELECT value FROM json_each(?)) {flt}",
            [json.dumps(sorted(ids))] + list(fp))}
    rows = [po[i] for i in ids if i in po]
    rows = _sirala(rows, kendi, lambda s: s["h"] + ((s["hs"],) if s["hs"] else ()),
                   lambda s: (_ters_tarih(s["tarih"]), s["order_no"] or ""))
    # Sipariş kimliği = firma + sipariş tipi + no (denetim siparis-kimlik B4/B5): aynı no+tip+tedarikçi farklı firmada
    # ayırt edilebilsin diye alt satır firma kodunu taşır; alanlar ayrıca döner (ekran üçlü gösterim).
    def _firma_kodu(s):
        f = d["firma"].get(s["cid"])
        return f["code"] if f else None
    return tesis_svc.satir_etiketle(b.conn, [
        {"kimlik": s["id"], "baslik": s["order_no"],
         "alt": _alt(_firma_kodu(s), s["order_type"], s["sup"], s["tarih"] and str(s["tarih"])[:10]),
         "firma_kodu": _firma_kodu(s), "tesis_id": s["tesis_id"], "tesis_durumu": s["tesis_durumu"], "siparis_tipi": s["order_type"],
         "hedef": {"cekmece": {"kind": "siparis", "id": s["id"]}}} for s in rows])


def _talep(b: _Baglam, kendi, iliski, suz) -> List[dict]:
    d = b.d
    rows = list(d["req"].values())
    for t in kendi:
        rows = [r for r in rows if _skor_h(t, r["h"]) > 0]
    for t in iliski:
        e = t["etiket"]
        if e in ("urun", "grup"):
            ps = b.ids(e, t)
            rows = [r for r in rows if r["pid"] in ps]
        elif e == "firma":
            fs = b.ids(e, t)
            rows = [r for r in rows if r["cid"] in fs]
        elif e == "kisi":           # talepte yalnız talepçi rolü var: onaycı/satınalmacı etiketi talep bulmaz
            rows = [r for r in rows if t["rol"] in (None, "talepci") and _skor_h(t, r["hk"]) > 0]
    if suz.get("company_id"):
        rows = [r for r in rows if r["cid"] == int(suz["company_id"])]
    rows = _sirala(rows, kendi, lambda s: s["h"], lambda s: (_ters_tarih(s["tarih"]), s["req_no"] or ""))
    return [{"kimlik": s["id"], "baslik": s["req_no"], "alt": _alt(s["requestor"], s["name"],
                                                                   s["tarih"] and str(s["tarih"])[:10]),
             # Tur 36-B: talep sonucu talep çekmecesini açar (rota yedek: çekmece türünü bilmeyen istemci)
             "hedef": {"cekmece": {"kind": "talep", "id": s["id"]},
                       "rota": "/siparisler", "sorgu": {"ara": s["req_no"]}}} for s in rows]


def _teklif(b: _Baglam, kendi, iliski, suz) -> List[dict]:
    rows = list(b.d["tek"])
    for t in kendi:
        alan = "hn" if t["etiket"] == "teklif" else "h"
        rows = [g for g in rows if _skor_h(t, g[alan]) > 0]
    for t in iliski:
        e = t["etiket"]
        if e == "tedarikci":
            ss = b.ids(e, t)
            rows = [g for g in rows if g["sids"] & ss]
        elif e in ("urun", "grup"):
            ps = b.ids(e, t)
            rows = [g for g in rows if g["pids"] & ps]
        elif e == "firma":
            fs = b.ids(e, t)
            rows = [g for g in rows if g["cids"] & fs]
        elif e == "talep":
            rows = [g for g in rows if _skor_h(t, (g["hn"][1],)) > 0]
    if suz.get("company_id"):
        rows = [g for g in rows if int(suz["company_id"]) in g["cids"]]
    rows = _sirala(rows, kendi, lambda s: s["hn"], lambda s: (_ters_tarih(s["tarih"]), s["rfq"] or ""))
    out = []
    for s in rows:
        no = s["rfq"] or s["ireq"]
        liste_no = s["ireq"] or s["rfq"]       # Teklifler listesi dahili (talep) no ile arar
        out.append({"kimlik": s["id"], "baslik": no or "Numarasız teklif",
                    "alt": _alt(s["rfq"] and s["ireq"] and f"Talep {s['ireq']}", s["urun"],
                                f"{len(s['sids'] - {None})} tedarikçi", s["tarih"] and str(s["tarih"])[:10]),
                    "hedef": {"rota": "/teklifler", "sorgu": {"ara": liste_no} if liste_no else {}}})
    return out


def _firma(b: _Baglam, kendi, iliski, suz) -> List[dict]:
    ids = None
    for t in kendi:
        ids = _kesisim(ids, b.ids("firma", t))
    rows = [b.d["firma"][i] for i in (ids or ())]
    rows = _sirala(rows, kendi, lambda s: s["h"], lambda s: s["name"] or "")
    return [{"kimlik": s["id"], "baslik": s["name"], "alt": _alt(s["code"] and f"Kod {s['code']}"),
             "hedef": {"cekmece": {"kind": "firma", "id": s["id"]}}} for s in rows]


def _tesis(b: _Baglam, kendi, iliski, suz) -> List[dict]:
    ids = None
    for t in kendi:
        ids = _kesisim(ids, b.ids("tesis", t))
    rows = [b.d["tesis"][i] for i in (ids or ())]
    rows = _sirala(rows, kendi, lambda s: s["h"], lambda s: s["etiket"])
    # Tur 78: sonuç tesis çekmecesini açar. Kapı ve yetki `_tesis_dizini`nde: kapsam dışı tesis dizine hiç girmez
    return [{"kimlik": s["id"], "baslik": s["etiket"], "alt": s["firma"], "firma_kodu": s["firma_kodu"],
             "tesis_id": s["id"], "tesis": s["etiket"], "hedef": {"cekmece": {"kind": "tesis", "id": s["id"]}}} for s in rows]


def _grup(b: _Baglam, kendi, iliski, suz) -> List[dict]:
    ids = None
    for t in kendi:
        ids = _kesisim(ids, b.ids("kategori", t))
    rows = [b.d["kat"][i] for i in (ids or ())]
    rows = _sirala(rows, kendi, lambda s: s["h"], lambda s: (-s["n"], s["name"] or ""))
    return [{"kimlik": s["id"], "baslik": s["name"], "alt": f"{s['n']} ürün",
             "hedef": {"rota": "/urunler", "sorgu": {"ara": s["name"]}}} for s in rows]


def _kisi_listesi(conn, year, company_id) -> List[dict]:
    from app.services.ekip import hesap as H
    from app.services.ekip.kisi import kisi_kimligi
    v = H.Veri(conn, year, company_id)
    kisiler: Dict[str, dict] = {}
    for rol in H.ROLLER:
        for a, p in v.kisiler[rol].items():
            k = kisiler.setdefault(a, {"anahtar": a, "kid": kisi_kimligi(a), "ad": H.Veri.gorunen_ad(p), "yazim": set(),
                                       "roller": {}})
            k["yazim"].update(p["yazimlar"])
            k["roller"][rol] = len(p["kayitlar"])
    for k in kisiler.values():
        k["h"] = tuple(_hazir(x) for x in [k["ad"], *sorted(k["yazim"])])
    return list(kisiler.values())


def _kisi(b: _Baglam, kendi, iliski, suz) -> List[dict]:
    from app.services.analytics import icgoru as I
    from app.services.ekip import hesap as H
    y, c = suz.get("year"), suz.get("company_id")
    liste = I.onbellekli("ara_kisiler", (y, c), lambda: _kisi_listesi(b.conn, y, c), kopya=lambda v: v)
    roller = {t["rol"] for t in kendi if t.get("rol")}
    rows = [k for k in liste if (not roller or roller & set(k["roller"]))
            and all(_skor_h(t, k["h"]) > 0 for t in kendi)]
    rows = _sirala(rows, kendi, lambda s: s["h"], lambda s: (-sum(s["roller"].values()), s["ad"]))
    out = []
    for s in rows:
        rl = {r: n for r, n in s["roller"].items() if not roller or r in roller}
        ilk = max(rl, key=lambda r: rl[r])
        out.append({"kimlik": s["kid"], "baslik": s["ad"],
                    "alt": _alt(*(f"{H.ROL_ETIKET[r]} · {n} kayıt" for r, n in rl.items())),
                    "hedef": {"rota": "/ekip", "sorgu": {"rol": ilk, "kisi": s["kid"]}}})
    return out


def _ekran(b: _Baglam, kendi, iliski, suz) -> List[dict]:
    acik, kullanici = suz["acik"], suz.get("kullanici_id")
    kapali = () if tesis_svc.boyut_acik(b.conn) else ("tesis-karsilastirma",)
    rows = [{"anahtar": k, "ad": a, "ust": u, "yol": y, "kw": kw} for k, a, u, y, e, kw in EKRAN_KATALOGU
            if e in acik and k not in kapali]
    if "raporlar" in acik and kullanici is not None:
        for r in b.conn.execute("SELECT id, name FROM main.saved_reports WHERE user_id = ? OR shared = 1 ORDER BY name",
                                (kullanici,)):
            rows.append({"anahtar": f"rapor:{r['id']}", "ad": r["name"], "ust": "Kayıtlı rapor", "yol": "/raporlar",
                         "kw": "rapor report kayıtlı"})
    for s in rows:
        s["h"] = tuple(_hazir(x) for x in (s["ad"], s["ust"], s["kw"], *s["kw"].split()))
    rows = [s for s in rows if all(_skor_h(t, s["h"]) > 0 for t in kendi)]
    rows = _sirala(rows, kendi, lambda s: (s["h"][0],), lambda s: s["ad"])
    out = []
    for s in rows:
        yol, _, sorgu = s["yol"].partition("?")
        out.append({"kimlik": s["anahtar"], "baslik": s["ad"], "alt": s["ust"],
                    "hedef": {"rota": yol, "sorgu": dict(x.split("=", 1) for x in sorgu.split("&") if x)}})
    return out


ARAYICI = {"tedarikci": _tedarikci, "urun": _urun, "siparis": _siparis, "talep": _talep, "teklif": _teklif,
           "firma": _firma, "tesis": _tesis, "kisi": _kisi, "grup": _grup, "ekran": _ekran}
# Grubun "tümünü gör" hedefi: aynı aramayla liste ekranı (ekranı kapalıysa yok)
TUMU = {"tedarikci": ("/tedarikciler", "tedarikciler"), "urun": ("/urunler", "urunler"),
        "siparis": ("/siparisler", "siparisler"), "teklif": ("/teklifler", "teklifler"),
        "talep": ("/siparisler", "siparisler")}


def siparis_liste_kosulu(search: Optional[str], kalem: bool = False, genel=None,
                         genel_alanlar: Sequence[str] = ()) -> Tuple[str, list]:
    """Siparişler listesi / kalem görünümü / Excel aramasının SQL koşulu — Ara ile AYNI katlama ve dizin.
    Her terim (VE): sipariş no / talep no / teklif no / tedarikçi adı, ya da kalemin ürünü (kod/ad).
    Liste (`kalem=False`): siparişin herhangi bir kalemi; kalem görünümü: o kalemin ürünü (kod / ad / ürün grubu adı —
    Ara'nın ürün eşleşmesiyle aynı). Tek karakter de süzer. Terim yoksa ('', []).
    Tur 64-A (liste araması = görünen her sütun): `genel(conn)` → [(sipariş id, satırın değerleri)] verilirse terim o
    değerlerden birinde geçen siparişi de bulur (tutar/tarih Türkçe yazımıyla — `alan_skoru`); `genel_alanlar` (kalem
    görünümü) SQL ifadeleri satır başına `ara_skor` ile aynı kuralla aranır. İkisi de VEYA ile eklenir."""
    terimler = liste_gecerli(ayristir(search))
    if not terimler:
        return "", []
    from app.database import get_db
    conn = get_db()          # isteğin gölge görünümleri (firma + sütun kuralı) — dizin kapsamla aynı
    try:
        b = _Baglam(conn)
        parcalar, params = [], []
        po = b.d["po"]
        satirlar = genel(conn) if genel is not None else ()
        for t in terimler:
            # sipariş tipi (h[1]) ve Tur 38 tip ADI (h[4]) liste aramasına girmez ("0001" PO001'e eşleşmez)
            kendi = {o["id"] for o in po.values() if _skor_h(t, o["h"][:1] + o["h"][2:4]) > 0
                     or (o["hs"] and _skor_h(t, (o["hs"],)) > 0)}
            # genel sütunlarda yalnız yazım eşleşmesi (baştaki sıfır eşitliği kimlik alanlarına özgü — Ara dizini yukarıda)
            kendi |= {i for i, degerler in satirlar if any(alan_skoru(t["bit"], None, v) > 0 for v in degerler)}
            urun = b.ids("urun", t)
            if kalem:
                ek = f" OR ara_skor(?, ?, {', '.join(genel_alanlar)}) > 0" if genel_alanlar else ""
                parcalar.append(f"(po.id IN {_IDS} OR oi.product_id IN {_IDS}{ek})")
                params += [json.dumps(sorted(kendi)), json.dumps(sorted(urun))]
                if genel_alanlar:
                    params += [t["bit"], None]
            else:
                parcalar.append(f"po.id IN {_IDS}")
                params.append(json.dumps(sorted(kendi | b.urun_siparisleri(urun))))
        return " AND ".join(parcalar), params
    finally:
        conn.close()


_IDS = "(SELECT value FROM json_each(?))"


def tur_acik_mi(tur: str, acik: FrozenSet[str]) -> bool:
    return all(any(k in acik for k in grup) for grup in tur_kosullari()[tur])


def oneriler(q: str) -> List[Dict[str, Any]]:
    """Etiket yazılırken tamamlama: son terim (henüz ':' yoksa) bir etiket yazımının başlangıcıysa o etiketler."""
    son = _AYRAC.split(q or "")[-1].strip()
    b = bitisik(son)
    if ":" in son or not b:
        return []
    out = []
    for tur, ad, es in ETIKETLER:
        w = next((w for w in (ad,) + es if bitisik(w).startswith(b)), None)
        if w is not None:
            out.append({"tur": tur, "ad": ad, "yazim": w})
    return out


def ara(conn, q: Optional[str], acik: FrozenSet[str], *, tur: Optional[str] = None, limit: int = VARSAYILAN_ADET,
        year=None, company_id=None, kullanici_id=None) -> Dict[str, Any]:
    """Kapsamlı arama. Dönen gruplar YALNIZ açık türlerdir (kapalı türün grubu da sayısı da yok)."""
    terimler = ayristir(q)
    gec = gecerli(terimler)
    limit = max(1, min(int(limit or VARSAYILAN_ADET), AZAMI_ADET))
    suz = {"year": year, "company_id": company_id, "acik": acik, "kullanici_id": kullanici_id}
    b = _Baglam(conn)
    gizli = () if tesis_svc.boyut_acik(conn) else ("tesis",)     # kapı kapalıyken tür yanıtta yok: yanıt eskisiyle aynı
    gruplar = []
    for t in (TURLER if gec else ()):
        if (tur is not None and t != tur) or not tur_acik_mi(t, acik):
            continue
        ayrim = tur_terimleri(t, gec)
        if ayrim is None:
            continue
        sonuc = ARAYICI[t](b, ayrim[0], ayrim[1], suz)
        if not sonuc:
            continue
        vurgulanan = [x for x in gec if x["etiket"] in (None, t)]
        for s in sonuc[:limit]:
            s["parcalar"] = vurgu(s["baslik"], vurgulanan)
        tumu = None
        if t in TUMU and TUMU[t][1] in acik and ayrim[0]:
            tumu = {"rota": TUMU[t][0], "sorgu": {"ara": ", ".join(x["deger"] for x in ayrim[0])}}
        gruplar.append({"tur": t, "ad": TUR_ADI[t], "toplam": len(sonuc), "sonuclar": sonuc[:limit], "tumu": tumu,
                        "suzgecli": t in ("siparis", "talep", "teklif", "kisi") and bool(year or company_id)})
    return {"q": q or "",
            "terimler": [{"ham": t["ham"], "etiket": t["etiket"], "etiket_ad": TUR_ADI.get(t["etiket"] or ""),
                          "etiket_ham": t["etiket_ham"], "deger": t["deger"], "katli": t["katli"],
                          "yok_sayildi": bool(t["kisa"] or t["bos"])} for t in terimler],
            "gruplar": gruplar, "oneriler": [o for o in oneriler(q or "") if o["tur"] not in gizli],
            "etiketler": [{"tur": t, "ad": a, "yazimlar": list(es)} for t, a, es in ETIKETLER if t not in gizli]}
