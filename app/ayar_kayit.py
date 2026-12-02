"""Hesap kuralları kayıt defteri (Tur 53 P0b · Mesaj 38 "Ayarlar yeniden", PLAN-M38 §3-K).

Tek liste: Ayarlar › Hesap kuralları ekranının her satırı (33 kural, 6 konu) burada tanımlıdır. Kayıt DEĞER ve VARSAYILAN
tutmaz — varsayılan ve açıklama kaynak modülden TÜRETİLİR (metrikler.AYARLAR, services/ekip/ayar.VARSAYILAN/ACIKLAMA,
tasarruf.TEKLIF_EVRAK_VARSAYILAN); burada yalnız ekran bilgisi (konu, ad, birim, tür, sınır, kullanan ekranlar) ve
yazım hedefi (hangi depo, hangi anahtar) vardır.

Kapsama detektörü: tests/test_t53_ayar_kayit.py — metrikler.AYARLAR'a ya da ekip VARSAYILAN'a eklenen ve buraya
yazılmayan anahtar kırmızı test olur (`eksik_anahtarlar()`).

Varsayılanı olmayan kural (onay_siniri: ayarlanmamışsa kart kilitli, metrikler.py AYARLAR sonu) → varsayılan None
("varsayılan bilinmiyor"; Varsayılana dön kapalı).
`kullanan` elle bildirilir (PLAN §4 R2): detektör anahtarın kayıtta olduğunu garanti eder, ekran listesinin doğruluğunu
DEĞİL."""
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from app.services.analytics import metrikler as M
from app.services.analytics import nakliye as NK
from app.services.analytics import tasarruf as TS
from app.services.analytics import uyum as UY
from app.services.ekip import ayar as EKIP

DEPO_SETTINGS = "settings"        # settings tablosunda kendi anahtarı (PUT /api/settings/{key})
DEPO_EKIP = "ekip_ayar"           # settings `ekip_ayar` JSON'unun içindeki anahtar (POST /api/ekip/ayar)

# Konu sırası = ekran sırası (Tümü istemcide)
KONULAR: Tuple[Tuple[str, str], ...] = (
    ("teslim", "Teslim"), ("fiyat", "Fiyat"), ("teklif", "Teklif"),
    ("risk", "Risk"), ("ekip", "Ekip"), ("nakliye", "Nakliye"),
)
KONU_ADI = dict(KONULAR)

# Tür: tamsayi · sayi · kod_listesi (evrak tipi kodları) · kural_listesi (nakliye kalemi kuralları)
TURLER = ("tamsayi", "sayi", "kod_listesi", "kural_listesi")


@dataclass(frozen=True)
class Kural:
    anahtar: str                              # kural kimliği; tek anahtarlı kuralda ayar anahtarının kendisi
    konu: str
    ad: str
    birim: Optional[str]
    tur: str
    min: Optional[float]
    maks: Optional[float]
    kullanan: Tuple[str, ...]
    yazim: Tuple[Tuple[str, str], ...]        # ((depo, ayar anahtarı), …) — birleşik kuralda birden çok
    firma_istisnasi: bool = False             # yalnız onay_siniri (`onay_siniri:<firma>`, PLAN §0)


def _s(k, konu, ad, birim, tur, mn, mx, kullanan) -> Kural:
    return Kural(k, konu, ad, birim, tur, mn, mx, tuple(kullanan), ((DEPO_SETTINGS, k),))


def _e(k, konu, ad, birim, tur, mn, mx, kullanan) -> Kural:
    return Kural(k, konu, ad, birim, tur, mn, mx, tuple(kullanan), ((DEPO_EKIP, k),))


KURALLAR: Tuple[Kural, ...] = (
    # ── Teslim ──
    _s("analiz_gecikme_esik_gun", "teslim", "Gecikme sınırı", "gün", "tamsayi", 0, None,
       ["Risk", "Siparişler", "Açık siparişler"]),
    _s("analiz_gec_fatura_esik_gun", "teslim", "Geç fatura sınırı", "gün", "tamsayi", 0, None,
       ["Risk", "Açık siparişler"]),
    _s("miktar_toleransi_yuzde", "teslim", "Miktar toleransı", "%", "sayi", 0, 100,
       ["Siparişler", "Açık siparişler", "Analizler › Performans"]),
    _s("termin_yaklasan_gun", "teslim", "Termini yaklaşan", "gün", "tamsayi", 0, None, ["Açık siparişler"]),
    _s("veri_eski_gun", "teslim", "Veri eskime uyarısı", "gün", "tamsayi", 0, None, ["Özet", "Açık siparişler"]),
    _s("surec_olagan_esik_kat", "teslim", "Süreç olağan katı", "kat", "sayi", 0, None, ["Siparişler"]),
    # ── Fiyat ──
    _s("fatura_birim_fiyat_esik_pct", "fiyat", "Fatura birim fiyat farkı", "%", "sayi", 0, 100,
       ["Açık siparişler", "Siparişler"]),
    # Tur 89: fatura br ÷ sipariş br güvenilir bandı K (1/K–K); PUT 1,1 ≤ K ≤ 100 (settings_._fark_bandi_degeri)
    _s("fatura_fark_bandi", "fiyat", "Fatura fiyat farkı bandı", "kat", "sayi", 1.1, 100,
       ["Açık siparişler", "Siparişler"]),
    # Tur 90-B: fatura günü kuru bilinmeyen TL faturalı dövizli kalemde kalem kuruyla oran toleransı; PUT 0–25
    # (settings_._kur_tolerans_degeri)
    _s("fatura_kur_tolerans_pct", "fiyat", "Fatura kur toleransı", "%", "sayi", 0, 25,
       ["Açık siparişler", "Siparişler"]),
    _s("risk_oynak_cv_pct", "fiyat", "Oynak fiyat (değişim katsayısı)", "%", "sayi", 0, None, ["Risk"]),
    _s("risk_oynak_min_alim", "fiyat", "Oynak fiyat en az alım", "adet", "tamsayi", 0, None, ["Risk"]),
    # ── Teklif ──
    _s("analiz_tasarruf_pencere_gun", "teklif", "Tasarruf teklif penceresi", "gün", "tamsayi", 0, None,
       ["Teklifler", "Analizler › Fiyat"]),
    _s("onceki_teklif_gun", "teklif", "Önceki teklif penceresi", "gün", "tamsayi", 0, None, ["Teklifler"]),
    _s(TS.TEKLIF_EVRAK_AYARI, "teklif", "Teklif analizi evrak tipleri", None, "kod_listesi", None, None,
       ["Teklifler", "Siparişler"]),
    _s("analiz_kazanim_min_talep", "teklif", "Kazanım oranı en az talep", "talep", "tamsayi", 0, None,
       ["Analizler › Tedarikçi portföyü"]),
    _s("analiz_kazanim_esik_pct", "teklif", "Kazanım oranı sınırı", "%", "sayi", 0, 100,
       ["Analizler › Tedarikçi portföyü"]),
    # ── Risk ──
    _s("analiz_tek_kaynak_esik_tl", "risk", "Tek kaynak harcama sınırı", "TL", "sayi", 0, None, ["Risk", "Özet"]),
    _s("analiz_tek_kaynak_min_siparis", "risk", "Tek kaynak en az sipariş", "sipariş", "tamsayi", 0, None,
       ["Risk", "Özet"]),
    _s("analiz_tek_kaynak_pencere_ay", "risk", "Tek kaynak penceresi", "ay", "tamsayi", 0, None, ["Risk", "Özet"]),
    _s("analiz_hhi_yogun_esik", "risk", "Yoğunlaşma (HHI) sınırı", "puan", "sayi", 0, 10000,
       ["Analizler › Tedarikçi portföyü"]),
    _s("risk_kilit_kisi_pay_pct", "risk", "Kilit kişi payı", "%", "sayi", 0, 100, ["Risk"]),
    _s("risk_kilit_kisi_min_siparis", "risk", "Kilit kişi en az sipariş", "sipariş", "tamsayi", 0, None, ["Risk"]),
    _s("uyum_onaysiz_esik_tl", "risk", "Onaysız sipariş tutarı", "TL", "sayi", 0, None,
       ["Analizler › Süreç ve uyum"]),
    # ── Ekip ──
    Kural(UY.ONAY_SINIRI, "ekip", "Onay sınırı", "TL", "sayi", 0, None,
          ("Analizler › Süreç ve uyum", "Risk"), ((DEPO_SETTINGS, UY.ONAY_SINIRI),), firma_istisnasi=True),
    _s("uyum_onay_hizi_min_siparis", "ekip", "Onay hızı en az sipariş", "sipariş", "tamsayi", 0, None,
       ["Analizler › Süreç ve uyum"]),
    _e("az_veri_esik", "ekip", "Az veri sınırı", "kayıt", "tamsayi", 0, None, ["Ekip"]),
    _e("ekip_esik", "ekip", "Ekip medyanı en az kişi", "kişi", "tamsayi", 1, None, ["Ekip"]),
    _e("portfoy_fark_pct", "ekip", "Portföy farkı", "%", "sayi", 0, 100, ["Ekip"]),
    # Seri onay: iki anahtar TEK satır (PLAN §3, R6) — yazım ikisine aynı değer; farklıysa ekran uyarır
    Kural("seri_onay_adet", "ekip", "Seri onay adedi", "onay", "tamsayi", 1, None,
          ("Ekip", "Yönetici Göstergeleri"),
          ((DEPO_EKIP, "toplu_onay_adet"), (DEPO_SETTINGS, "yonetici_seri_onay_min_onay"))),
    _s("yonetici_seri_onay_dakika", "ekip", "Seri onay penceresi", "dakika", "tamsayi", 0, None,
       ["Yönetici Göstergeleri"]),
    _e("yavas_gun", "ekip", "Uzun onay bekleme", "gün", "tamsayi", 0, None, ["Ekip"]),
    _e("yavas_tutar_mn_tl", "ekip", "Uzun bekleyen tutar sınırı", "Mn TL", "sayi", 0, None, ["Ekip"]),
    _e("mukerrer_gun", "ekip", "Mükerrer talep penceresi", "gün", "tamsayi", 0, None, ["Ekip"]),
    _s("yonetici_birlestirme_pencere_gun", "ekip", "Birleştirme penceresi", "gün", "tamsayi", 0, None,
       ["Yönetici Göstergeleri"]),
    # ── Nakliye ──
    _s(NK.PENCERE_AYAR, "nakliye", "Ayrı nakliye penceresi", "gün", "tamsayi", 0, None,
       ["Analizler › Nakliye", "Siparişler"]),
    _s(NK.AYAR, "nakliye", "Nakliye kalemi kuralı", None, "kural_listesi", None, None,
       ["Analizler › Nakliye", "Siparişler"]),
)
KURAL = {k.anahtar: k for k in KURALLAR}

# Kaynak modülde açıklaması olmayan anahtarlar (yalnız metin; değer/varsayılan değil)
_EK_ACIKLAMA = {
    UY.ONAY_SINIRI: "bölünmüş sipariş: aynı gün aynı tedarikçiye bu tutarın altında parçalanan siparişler; "
                    "firma başına istisna tanımlanabilir. Ayarlanmamışsa kart kilitli kalır",
    TS.TEKLIF_EVRAK_AYARI: "teklif analizine giren sipariş tipi kodları; boş liste = tüm tipler",
    NK.AYAR: "nakliye kalemi tanımı (kod, ad ya da malzeme grubu); tanım yoksa hiçbir kalem nakliye sayılmaz",
    # Birleşik kural (Tur 53 P1): iki kaynağın tek tek açıklaması kuralın yarısını anlatır → kural kimliğine özel metin
    "seri_onay_adet": "aynı onaylayanın seri onay penceresinde en az bu kadar onayı seri (toplu) onay sayılır; Ekip "
                      "ekranı ve Yönetici Göstergeleri aynı sayıyı kullanır",
}


# ── Türetilen bilgiler ─────────────────────────────────────────────────────────────────────────────────────────────

def anahtar_varsayilani(depo: str, k: str) -> Any:
    """Ayar anahtarının kaynaktaki varsayılanı; varsayılanı olmayan → None."""
    if depo == DEPO_EKIP:
        return EKIP.VARSAYILAN[k]
    if k in M.AYARLAR:
        return M.AYARLAR[k][0]
    if k == TS.TEKLIF_EVRAK_AYARI:
        return list(TS.TEKLIF_EVRAK_VARSAYILAN)
    if k == NK.AYAR:
        return []                       # nakliye.kurallar: ayar yok → [] (tanım yok)
    return None                         # onay_siniri: varsayılan YOK (metrikler.py AYARLAR sonu)


def varsayilan(kural: Kural) -> Any:
    """Kuralın varsayılanı; birleşik kuralda anahtarların varsayılanları farklıysa None (bilinmiyor)."""
    vs = [anahtar_varsayilani(d, k) for d, k in kural.yazim]
    return vs[0] if all(v == vs[0] for v in vs) else None


def aciklama(kural: Kural) -> Optional[str]:
    if kural.anahtar in _EK_ACIKLAMA:
        return _EK_ACIKLAMA[kural.anahtar]
    for depo, k in kural.yazim:
        if depo == DEPO_EKIP and k in EKIP.ACIKLAMA:
            return EKIP.ACIKLAMA[k]
        if k in M.AYARLAR:
            return M.AYARLAR[k][1]
        if k in _EK_ACIKLAMA:
            return _EK_ACIKLAMA[k]
    return None


def kapsanan_anahtarlar() -> Dict[str, set]:
    """depo → kayıttaki ayar anahtarları."""
    out: Dict[str, set] = {DEPO_SETTINGS: set(), DEPO_EKIP: set()}
    for kural in KURALLAR:
        for depo, k in kural.yazim:
            out[depo].add(k)
    return out


def beklenen_anahtarlar() -> Dict[str, set]:
    """Kaynaklardan (kopya değil) okunan, kayıtta OLMASI GEREKEN ayar anahtarları."""
    return {DEPO_SETTINGS: set(M.AYARLAR) | {UY.ONAY_SINIRI, TS.TEKLIF_EVRAK_AYARI, NK.AYAR, NK.PENCERE_AYAR},
            DEPO_EKIP: set(EKIP.VARSAYILAN)}


def eksik_anahtarlar() -> List[str]:
    """Kaynakta olup kayıtta olmayan anahtarlar — boş değilse kapsama detektörü kırmızı."""
    var, gerek = kapsanan_anahtarlar(), beklenen_anahtarlar()
    return sorted(f"{d}:{k}" for d in gerek for k in gerek[d] - var[d])


def konu_anahtar_kelimeleri(konu: str) -> str:
    """Ctrl K: konunun kural adları (arama.py kural konu satırları)."""
    return " ".join(k.ad.lower() for k in KURALLAR if k.konu == konu)
