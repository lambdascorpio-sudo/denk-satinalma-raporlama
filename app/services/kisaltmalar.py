"""Tur 63-E — KISA BAŞLIK SÖZLÜĞÜ (tek kaynak; web eşi web/src/lib/kisaltmalar.ts, pytest birebirliği korur).

karar 2026-10-18: "raporda sütun başlıkları o kadar geniş ki PDF Excel hepsi çok kötü… kısa başlık, üzerine gelince
info… BUNU HER TABLODA YAPMAN LAZIM". Kural: her ölçü/sütun tanımı üç alan taşır —
  kisa      ekranda / Excel'de / PDF'te başlık (≤ KISA_EN_COK karakter, ≤2 kısa kelime ya da yerleşik kısaltma)
  ad        tam ad (ipucu başlığı; Excel "Açıklamalar" sayfası)
  aciklama  birim, kur, dahil/hariç kuralları — başlığa DEĞİL ipucuna
Aynı kavram her yerde aynı kısaltma: kısaltma yalnız KELIMELER'den alınır.

Eşik gerekçesi (KISA_EN_COK = 15): kullanıcının kendi örneklerinin en uzunu "Diğer tklf ort." 15 karakter; tipik para hücresi
"12.345.678 TL" 13 karakter + sıralama oku ≈ 15. Daha uzun başlık, sütunun verisinden geniş olur (tabloyu yana uzatır).
"""
import re
from typing import Dict, Optional

KISA_EN_COK = 15

# Kavram → kısaltma (küçük harfle eşleşir; başlık başındaysa büyük harfle yazılır). Yeni kısaltma YALNIZ buraya eklenir.
KELIMELER: Dict[str, str] = {
    "ortalama": "ort.",
    "sipariş": "sip.",
    "teklif": "tklf",
    "tedarikçi": "ted.",
    "miktar": "mkt.",
    "numarası": "no",
    "tarihi": "tar.",
    "yüzde": "%",
}

# Neden metni hücrede yazılmaz: hücre yalnız bunu gösterir, neden ipucunda (ve Excel notunda).
VERI_YOK = "veri yok"
_PARANTEZ = re.compile(r"^(?P<ad>[^()]+?)\s*\((?P<ek>.+)\)\s*$")


def baslik(kisa: str, ad: str, aciklama: Optional[str] = None) -> Dict[str, Optional[str]]:
    """Açık tanım — `kisa` eşiği aşarsa tanım yazılırken hata (detektör pytest'te de)."""
    if len(kisa) > KISA_EN_COK:
        raise ValueError(f"kısa başlık {KISA_EN_COK} karakteri aşıyor: {kisa!r}")
    return {"kisa": kisa, "ad": ad, "aciklama": aciklama or None}


def _kisalt(ad: str) -> str:
    """Kelime kelime sözlükten kısaltır (yalnız eşik aşılınca); yine sığmazsa sığan en uzun baş kelimeler."""
    if len(ad) <= KISA_EN_COK:
        return ad
    sozcukler = []
    for i, w in enumerate(ad.split()):
        k = KELIMELER.get(w.lower(), w)
        if i == 0 and k and k[0].islower() and w[0].isupper():
            k = k[0].upper() + k[1:]
        sozcukler.append(k)
    s = " ".join(sozcukler)
    if len(s) <= KISA_EN_COK:
        return s
    bas = sozcukler[0]
    for w in sozcukler[1:]:
        if len(bas) + 1 + len(w) > KISA_EN_COK:
            break
        bas = f"{bas} {w}"
    return bas if len(bas) <= KISA_EN_COK else bas[:KISA_EN_COK - 1].rstrip() + "."


def baslik_bol(title: str) -> Dict[str, Optional[str]]:
    """Serbest başlık (taban sütunu, boyut, serbest alan etiketi) → kisa/ad/aciklama. Parantez içi açıklamaya gider:
    "Ay (teklif tarihi)" → kisa "Ay", aciklama "teklif tarihi". Açık tanımı olan ölçüler bunu KULLANMAZ."""
    t = (title or "").strip()
    m = _PARANTEZ.match(t)
    ad, ek = (m.group("ad").strip(), m.group("ek").strip()) if m else (t, None)
    return {"kisa": _kisalt(ad), "ad": ad, "aciklama": ek}


# Tur 63-E EK-2 — liste kataloğu (tablo_filtre.STANDART: Siparişler, Kalemler, Ürünler, Teklifler, Talepler…) tam ad → kısa
# başlık. Anahtar TAM ADDIR: aynı ad hangi tabloda geçerse geçsin aynı kısayı alır. Tam ad katalogda `ad` olarak kalır
# (sütun seçici, filtre çipi, Dayanak okunuşu, ipucu); tablo/Excel başlığı `kisa`. Eşiği aşan her standart ad BURADA
# kayıtlı olmalı (pytest test_t63e_basliklar) — otomatik kesme yalnız dosyadan gelen serbest alan başlıklarına.
KATALOG_KISA: Dict[str, str] = {
    "Tedarikçi kodu (cari)": "Ted. kodu",
    "Malzeme / hizmet adı": "Malzeme",
    "Tutar (KDV hariç)": "Tutar",
    "Tutar (KDV dahil)": "KDV dahil tutar",
    "Teslim tarihi (termin)": "Termin",
    "Fatura birim fiyatı": "Fatura fiyatı",
    "Fatura para birimi": "Fatura PB",
    "Sipariş onay tarihi": "Onay tarihi",
    "Dahili sipariş no": "Dahili sip. no",
    "Talepten siparişe (gün)": "Talep→sipariş",
    "Son alıma göre %": "Son alıma %",
    "Gelen miktar (toplam)": "Gelen miktar",
    "Teslim durumları": "Teslim durumu",
    "Teslim tamam kalem": "Teslim tamam",
    "Fatura durumları": "Fatura durumu",
    "Teslim alınmış faturasız kalem": "Faturasız kalem",
    "Kuru olmayan kalem": "Kursuz kalem",
    "Güncel bakiye TL": "Güncel bakiye",
    "Tedarikçi sayısı": "Ted. sayısı",
    "Para birimi sayısı": "PB sayısı",
    "Ad sayısı (aynı kod)": "Ad sayısı",
    "Teklif alma oranı %": "Teklif alma %",
    "Önceki teklif referanslı kalem": "Önceki teklif",
    "Olası teklifli kalem": "Olası teklifli",
    "Son alım miktarı": "Son alım mkt.",
    "Karışık para birimi": "Karışık PB",
    "Seçilen en ucuz mu": "En ucuz mu",
    "Fazla ödeme durumu": "Fazla ödeme",
    "Bağlı sipariş sayısı": "Bağlı sip.",
    "İlk sipariş tarihi": "İlk sip. tar.",
    "Tasarruflu kalem": "Tasarruflu",
    "Gerçekleşen tutar": "Gerçekleşen",
    "Rakip en ucuzla tutar": "Rakiple tutar",   # Tur 81 Tasarruf: eski "En ucuz teklifle tutar" (rakip kuralı)
    "Rakip en ucuz teklif": "Rakip en ucuz",
    "Seçilen tedarikçi": "Seçilen ted.",  # Tur 75-T Teklifler: kazanan teklifin tedarikçisi
}
# Tur 94-E X1: eşiğe sığan ama değerinden çok geniş başlık (değer 2-5 karakter: "TRY", "PO001") — sütunu 120 px'e
# açıyordu. Yalnız liste kataloğu (katalog_kisa); tam ad yanıtın `ad`ında, ipucunda kalır. KATALOG_KISA eşik üstü kalır.
DAR_DEGER_KISA: Dict[str, str] = {
    "Para birimi": "PB",
    "Sipariş tipi": "Tip",
}


def katalog_kisa(ad: str) -> str:
    """Liste kataloğu sütununun başlığı: dar değerli sütunun kısası (DAR_DEGER_KISA); eşiğe sığıyorsa adın kendisi; değilse
    sözlükteki kısa; o da yoksa (dosyadan gelen serbest alan başlığı) `baslik_bol` kısaltması. Web eşi kisaltmalar.ts
    `kisaBaslik` (sunucu `kisa`sı yoksa)."""
    ad = (ad or "").strip()
    if ad in DAR_DEGER_KISA:
        return DAR_DEGER_KISA[ad]
    if len(ad) <= KISA_EN_COK:
        return ad
    return KATALOG_KISA.get(ad) or baslik_bol(ad)["kisa"]
