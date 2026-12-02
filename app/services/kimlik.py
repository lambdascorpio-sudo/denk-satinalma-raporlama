"""Kayıt kimliği karşılaştırma anahtarları — TEK KAYNAK (Tur 13 T13A).

İçe aktarma (importer) ve analiz (tasarruf, rapor motoru) "bu iki değer aynı kayıt mı" sorusunu YALNIZ buradaki iki
işlevle cevaplar. Anahtar yalnız KARŞILAŞTIRMADA kullanılır; veritabanına yazılan ve ekranda görünen değer HAM kalır.

- `numara_anahtari`: sipariş / talep / teklif (RFQ) / dahili sipariş (istek) no, malzeme kodu, cari kod, VKN, firma kodu.
- `ad_anahtari`: tedarikçi / ürün adı.

Bulanık (benzerlik) eşleşme YOKTUR: iki farklı yazımın aynı şey olduğu kararı insanındır (Mesaj 12). Burada yalnız
kesin yazım varyantları (boşluk, büyük/küçük harf, noktalama, şirket eki kısaltması, Excel sayı artığı)
tek biçime indirilir."""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from typing import Any, Optional

_BOSLUK = re.compile(r"\s+")
_RAKAM = re.compile(r"[0-9]+")
_NOKTALAMA = re.compile(r"[\W_]+")      # harf/rakam dışı her şey (Türkçe harfler HARF sayılır)
# Tur 35-B: birleşik noktalı i ("i̇" = i + U+0307; Python "İ".lower() bunu üretir). NFKC birleştirmez; nokta zaten
# harfin parçası olduğundan atılır (İ ile aynı harf). Ölçüm 2026-10-03: canlı + demo kopyada U+0307 içeren hücre 0 → göç yok.
_NOKTALI_I = re.compile("(?<=[iİ])\u0307")


def _metin(v: Any) -> str:
    if isinstance(v, float) and v.is_integer():
        return str(int(v))            # GERÇEK Excel sayı hücresi 123.0 → "123" (yalnız float; metin olduğu gibi)
    return str(v)


def _buyuk(s: str) -> str:
    """Türkçe-doğru büyük harf: i → İ, ı → I (Python'un upper()'ı i → I yapar)."""
    return s.replace("i", "İ").replace("ı", "I").upper()


def numara_anahtari(v: Any, bastaki_sifir: bool = True) -> Optional[str]:
    """Önbellekli kapı (T17D hız): saf fonksiyon; hashlenemeyen girdi doğrudan hesaplanır."""
    try:
        return _numara_anahtari_onb(v, bastaki_sifir)
    except TypeError:
        return _numara_anahtari(v, bastaki_sifir)


@lru_cache(maxsize=65536, typed=True)
def _numara_anahtari_onb(v: Any, bastaki_sifir: bool) -> Optional[str]:
    return _numara_anahtari(v, bastaki_sifir)


def _numara_anahtari(v: Any, bastaki_sifir: bool = True) -> Optional[str]:
    """Numara/kod karşılaştırma anahtarı. Boş → None.
    NFKC · tüm boşluklar silinir · Türkçe-doğru büyük harf (i→İ, ı→I) · yalnız rakamsa baştaki sıfırlar yok sayılır
    ("00123" == "123"; "000" → "0").
    Excel sayı artığı (T13F ş1, KAPI): YALNIZ değer float ve tam sayıysa ("123.0" float → "123"). METİN "10.000" /
    "1.00" / "123.0" OLDUĞU GİBİ kalır — binlik ayraç olabilir, "10.000" ≠ "10".
    `bastaki_sifir=False`: baştaki sıfır ANLAMLI sayılır."""
    if v is None:
        return None
    s = _BOSLUK.sub("", unicodedata.normalize("NFKC", _metin(v)))
    if not s:
        return None
    s = _buyuk(s)
    if bastaki_sifir and _RAKAM.fullmatch(s):
        s = s.lstrip("0") or "0"
    return s


# ─── Vergi no (VKN / TCKN) — kimlik sayılır mı? TEK KAYNAK (KPI denetimi H1, 2026-10-04) ─────────────────────────
# Canias dökümünde "1111111111" altında 46 ayrı tedarikçi tek tedarikçiye birleşti (yer tutucu vergi no). Kural: vergi
# no YALNIZ geçerliyse kimliktir; geçersizse tedarikçi cari kod → ad ile ayrılır. Ham değer silinmez (teklifte
# quotes.supplier_vkn, kalite raporu örneği); yalnız kimlikte ve tedarikçi kaydının (UNIQUE) vkn alanında kullanılmaz.
# Sağlama algoritmaları: Gelir İdaresi (VKN, 10 hane) · NVİ (TCKN, 11 hane; ilk hane 0 olamaz).

def vkn_sagla(s: str) -> bool:
    """10 haneli Vergi Kimlik Numarası sağlaması."""
    if len(s) != 10 or not s.isdigit():
        return False
    d = [int(c) for c in s]
    toplam = 0
    for i in range(9):
        t = (d[i] + 9 - i) % 10                          # hane + (10 - sıra), sıra 1 tabanlı
        toplam += 9 if t == 9 else (t * 2 ** (9 - i)) % 9
    return (10 - toplam % 10) % 10 == d[9]


def tckn_sagla(s: str) -> bool:
    """11 haneli T.C. Kimlik Numarası sağlaması (ilk hane 0 olamaz; 10. ve 11. hane kontrol hanesi)."""
    if len(s) != 11 or not s.isdigit() or s[0] == "0":
        return False
    d = [int(c) for c in s]
    if ((d[0] + d[2] + d[4] + d[6] + d[8]) * 7 - (d[1] + d[3] + d[5] + d[7])) % 10 != d[9]:
        return False
    return sum(d[:10]) % 10 == d[10]


# Sağlamadan geçen ama yaygın kullanılan sahte numaralar: 11111111110 (bilinen test TCKN'si), 1234567890 dizi
BILINEN_YER_TUTUCU_VKN = frozenset({"11111111110", "1234567890", "12345678901"})


def vkn_gecerli_mi(v: Any) -> bool:
    """Vergi no tedarikçi KİMLİĞİ sayılır mı. Boş · rakam dışı karakter · tek rakamın tekrarı (9–11 hane, tümü 0
    dahil) · 10/11 hane dışı uzunluk · sağlaması tutmayan → False. 9 hane: Excel'in düşürdüğü baştaki sıfır
    (`numara_anahtari` da "0123…" = "123…" sayar) → 10 haneye tamamlanıp VKN sağlaması sınanır."""
    if v is None:
        return False
    s = _BOSLUK.sub("", unicodedata.normalize("NFKC", _metin(v)))
    if not s or not _RAKAM.fullmatch(s):
        return False
    if len(set(s)) == 1:                     # 1111111111 · 0000000000 · 22222222222 · 111111111 (yer tutucu)
        return False
    if s in BILINEN_YER_TUTUCU_VKN:         # sağlaması tutan bilinen sahte numaralar (KAPI 2026-10-04)
        return False
    if len(s) == 9:
        s = s.zfill(10)
    if len(s) == 10:
        return vkn_sagla(s)
    if len(s) == 11:
        return tckn_sagla(s)
    return False


def kimlik_vkn(v: Any) -> Optional[str]:
    """Kimlikte kullanılacak vergi no: geçerliyse kırpılmış ham değer, değilse None (boş VKN gibi)."""
    return str(_metin(v)).strip() if vkn_gecerli_mi(v) else None


# T29A (DENETIM-27 K1): sipariş kimliği = (firma, sipariş tipi, sipariş no) — tip EŞLENMİŞ ve DOLU ise. Saklı
# `purchase_orders.order_key` = "<no anahtarı><AYRAÇ><tip anahtarı>"; tip yoksa yalnız no anahtarı (eski biçim, tip alanı
# olmayan ERP bozulmaz). Ayraç BOŞLUKTUR: `numara_anahtari` tüm boşlukları sildiği için hiçbir tipsiz anahtar ayraç
# taşıyamaz → iki biçim çakışmaz ve saklı anahtarın biçimi (tipli mi) anahtarın kendisinden okunur (yeni sütun YOK).
SIPARIS_TIP_AYRACI = " "


def siparis_anahtari(no: Any, tip: Any = None) -> Optional[str]:
    """Sipariş kimlik anahtarı (TEK KAYNAK): no boş → None; tip boş → `numara_anahtari(no)` (eski biçim)."""
    k = numara_anahtari(no)
    if k is None:
        return None
    t = numara_anahtari(tip, bastaki_sifir=False)
    return k if t is None else f"{k}{SIPARIS_TIP_AYRACI}{t}"


def tipli_anahtar_mi(anahtar: Any) -> bool:
    """Saklı sipariş anahtarı tip içeriyor mu (biçim işareti: ayraç)."""
    return isinstance(anahtar, str) and SIPARIS_TIP_AYRACI in anahtar


# Şirket eki YAZIM varyantları → tek biçim. Ek SİLİNMEZ ("ABC LTD" ≠ "ABC AS"); yalnız aynı ekin farklı yazımı birleşir.
# Ek sözcüğünün Türkçe harfli ve ASCII yazımı AYNI ektir ("ŞTİ" = "STI", "AŞ" = "AS") — bu yalnız bilinen EK
# sözcüklerine uygulanır; ad gövdesindeki Türkçe harf KATLANMAZ (T13F #8).
_EK_YAZIM = {
    "LTD": ("LTD", "LİMİTED", "LİMİTET"),
    "STI": ("ŞTİ", "ŞİRKETİ", "ŞİRK"),
    "AS": ("AŞ", "ANONİM"),
    "SAN": ("SAN", "SANAYİ", "SANAYİİ"),
    "TIC": ("TİC", "TİCARET"),
    "INS": ("İNŞ", "İNŞAAT"),
    "PAZ": ("PAZ", "PAZARLAMA"),
    "ITH": ("İTH", "İTHALAT"),
    "IHR": ("İHR", "İHRACAT"),
    "MUH": ("MÜH", "MÜHENDİSLİK"),
}


def _katla(s: str) -> str:
    """ASCII katlama: İ/I önce Türkçe küçültülür, sonra aksan/Türkçe harf ASCII'ye indirilir, büyük harf.
    YALNIZ ek sözcüklerinde ve `ad_anahtari_gevsek`te kullanılır."""
    s = s.replace("İ", "i").replace("I", "ı").lower().replace("ı", "i")
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    return s.upper()


# Ek sözcüğü ASCII-katlanmış biçimiyle aranır ("ŞTİ" / "STI" / "Sti" → "STI"); gövde sözcüğü hiç katlanmaz
_EK = {_katla(w): kanon for kanon, yazimlar in _EK_YAZIM.items() for w in yazimlar}
_ANONIM = {"ANONIM"}
_SIRKETI = {"SIRKETI", "SIRK", "STI"}
_BITISIK = {"LTDSTI": ("LTD", "STI")}      # "LTD.ŞTİ" noktasız bitişik yazımı (katlanmış biçimle)


def ad_anahtari(v: Any) -> Optional[str]:
    """Önbellekli kapı (T17D hız): saf fonksiyon; hashlenemeyen girdi doğrudan hesaplanır. Kural: `_ad_anahtari`."""
    try:
        return _ad_anahtari_onb(v)
    except TypeError:
        return _ad_anahtari(v)


@lru_cache(maxsize=65536, typed=True)
def _ad_anahtari_onb(v: Any) -> Optional[str]:
    return _ad_anahtari(v)


def _ad_anahtari(v: Any) -> Optional[str]:
    """Ad karşılaştırma anahtarı. Boş → None.
    NFKC · Türkçe-doğru büyük harf (i→İ, ı→I; büyük/küçük yok sayılır) · noktalama → boşluk · çoklu boşluk tek ·
    şirket eki yazımları tek biçim (LTD./LİMİTED → LTD, ŞTİ./ŞİRKETİ → STI, A.Ş./AŞ/ANONİM ŞİRKETİ → AS, SAN./SANAYİ
    → SAN, TİC./TİCARET → TIC …) · iki ek arasındaki "VE"/"&" yok sayılır ("SAN. VE TİC." = "SAN. TİC.").
    T13F #8 (KAPI): Türkçe harfler ASCII'ye KATLANMAZ — "ÇAM LTD" ≠ "CAM LTD", "ŞEN" ≠ "SEN". Yalnız ASCII farkıyla
    ayrışan adlar için `ad_anahtari_gevsek` (içe aktarma ve birleştirme KULLANMAZ)."""
    if v is None:
        return None
    s = _buyuk(_NOKTALI_I.sub("", unicodedata.normalize("NFKC", _metin(v))))
    ham = _NOKTALAMA.sub(" ", s).split()
    if not ham:
        return None
    t: list = []
    for w in ham:
        t.extend(_BITISIK.get(_katla(w), (w,)))
    # "A Ş" / "A.Ş." noktalama sonrası iki tek harf → "AS"; "ANONİM ŞİRKETİ" → "AS"
    out: list = []
    i = 0
    while i < len(t):
        if t[i] == "A" and i + 1 < len(t) and _katla(t[i + 1]) == "S":
            out.append("AS")
            i += 2
            continue
        if _katla(t[i]) in _ANONIM and i + 1 < len(t) and _katla(t[i + 1]) in _SIRKETI:
            out.append("AS")
            i += 2
            continue
        out.append(_EK.get(_katla(t[i]), t[i]) if i > 0 else t[i])     # ilk kelime ad gövdesidir, ek sayılmaz
        i += 1
    # iki ek arasındaki bağlaç
    ekler = set(_EK_YAZIM)
    sonuc = [w for j, w in enumerate(out)
             if not (w in ("VE", "AND") and 0 < j < len(out) - 1 and out[j - 1] in ekler and out[j + 1] in ekler)]
    return " ".join(sonuc)


def ad_anahtari_gevsek(v: Any) -> Optional[str]:
    """`ad_anahtari` + ASCII katlama ("ÇAM LTD" = "CAM LTD", "ŞEN" = "SEN"). Yalnız ASCII farkıyla ayrışan adları
    ÖNERİ olarak göstermek içindir (ileride Veri düzeltme önerileri). İçe aktarma ve `birlestir` bunu KULLANMAZ:
    ASCII farkı farklı sözcük olabilir, birleştirme kararı insanındır."""
    a = ad_anahtari(v)
    return _katla(a) if a is not None else None
