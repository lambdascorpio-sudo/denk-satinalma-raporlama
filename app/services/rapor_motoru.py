"""
Rapor motoru (Tur 5 D3b) — tanım JSON → BEYAZ LİSTE doğrulaması → parametreli SQL.

GÜVENLİK (KAPI kararı "Rapor motoru"): SQL metnine yalnız bu dosyadaki ve kaynağı olan beyaz listelerdeki sabit
ifadeler girer — boyut `capabilities.STANDARD_DIMS` (+ görünen serbest alan: JSON yolu PARAMETRE), ölçü
`analytics._BD_MEASURES`, süzgeç `filters.STANDART_ALANLAR` (po_filter üzerinden), taban/sıralama bu dosyadaki
sözlükler. Kullanıcının verdiği HİÇBİR ad SQL'e girmez: ad sözlükte anahtar olarak aranır, bulunmazsa 400.
Değerler (yıl, firma, tarih, süzgeç değeri) `?` parametresidir. Sıralama ölçünün ADINA değil listedeki SIRASINA
(v0, v1…) çevrilir.

YETKİ: firma yetkisi + sütun kuralı iki kilitle — po_filter (isteğin izinli firmaları + sütun kuralı) ve
bağlantı düzeyindeki gölge görünümler (database.get_db). Paylaşılan rapor ÇALIŞTIRANIN (alıcının) yetkisiyle
çalışır: tanım yetki taşımaz.

PANO YALAN SÖYLEMEZ: boş değer "(boş)" satırına düşer; ölçü değeri yoksa None ("veri yok"), 0 değil. TL toplamı
kur çevrimli (metrikler.spend_sql); kur yok kalem TL toplamından HARİÇ ve sayılır; para birimi başına kendi
tutar toplamları ayrıca verilir. Her yanıtta dayanak (kaç kalem/sipariş, hariç tutulanlar).

TEKLİF TABANI (Tur 5 G3): ayrı beyaz liste (TEKLIF_BOYUTLAR, TEKLIF_OLCULER); sütun kuralı varken teklif kaydı
görünmez → yanıt `kapsam_disi` durumu taşır, sayılar None (0 DEĞİL — auth.kapsam_disi tek kaynak).
Kilitli (sonraki tur): Python'da hesaplanan ölçüler (önceki alıma %, en ucuz farkı, kazanım).
"""
import json
import re
from dataclasses import replace
from datetime import date
from typing import Callable, Dict, List, Optional, Tuple

from fastapi import HTTPException

from app.filters import (_BOSLUK_SQL, tesis_satir_suzgec_sql, alan_suzgec_ozeti, alan_suzgecleri_coz, f_ayristir, kimlik_alani_mi,
                         otif_missing_sql, po_filter, F_UZUNLUK, LEAD_MAX_DAYS, SUZGEC_EN_COK, lead_negative_sql)
from app.routers.analytics import (_BD_FROM, _BD_MEASURES, _LEAD, _NON_LOCAL, _SPEND, _bd_dim, _cnt)
from app.services.analytics.metrikler import IPTAL_DISI
from app.services import capabilities as cap_svc
from app.auth import EkranKapali, kapsam_disi_durumu, tesis_suzgeci_denetle
from app.database import aktif_sutun
from app.services.analytics import icgoru as I
from app.services.analytics.metrikler import (KUR_KURALI, para_birimi_sql, rate_missing_sql)
from app.services.analytics.metrikler import birim_nedeni, birim_sql     # Tur 41 B: miktar ölçüleri (BIRIM_KURALI)
from app.services.ekip.hesap import BUYER_SQL, ROLLER
from app import yetki_profili as YP
from app.services import tesis as tesis_svc
from app.services import kisaltmalar as KS          # Tur 63-E: kısa başlık sözlüğü (tek kaynak)

# ─── Beyaz listeler ──────────────────────────────────────────────────────────
# Taban = "her satır bir …". key: satır anahtarı; cols: (anahtar, başlık, SQL ifadesi, tür) — tür Excel/ekran için.
TABANLAR: Dict[str, Dict] = {
    "kalem": {"title": "Kalem", "key": "oi.id", "iptal_disi": True, "cols": [
        ("siparis_no", "Sipariş no", "po.order_no", "text"),
        ("tarih", "Onay tarihi", "po.approval_date", "date"),
        ("urun", "Ürün", "p.name", "text"),
        ("tedarikci", "Tedarikçi", "s.name", "text"),
        ("tutar", "Tutar (kendi para biriminde)", "oi.amount_excl_tax", "money"),
        ("para_birimi", "Para birimi", para_birimi_sql("po"), "text"),
    ]},
    "siparis": {"title": "Sipariş", "key": "po.id", "iptal_disi": True, "cols": [
        ("siparis_no", "Sipariş no", "po.order_no", "text"),
        ("tarih", "Onay tarihi", "po.approval_date", "date"),
        ("tedarikci", "Tedarikçi", "s.name", "text"),
        ("firma", "Firma", "c.name", "text"),
        ("para_birimi", "Para birimi", para_birimi_sql("po", None), "text"),     # T17C: sipariş başlığı
    ]},
    "urun": {"title": "Ürün", "key": "oi.product_id", "iptal_disi": True, "cols": [     # Tur 41 D (B2 deseni)
        ("urun_kodu", "Ürün kodu", "p.code", "text"),
        ("urun", "Ürün", "p.name", "text"),
    ]},
    "tedarikci": {"title": "Tedarikçi", "key": "po.supplier_id", "iptal_disi": True, "cols": [
        ("tedarikci", "Tedarikçi", "s.name", "text"),
    ]},
    "firma": {"title": "Firma", "key": "po.company_id", "iptal_disi": True, "cols": [   # Tur 41 D
        ("firma", "Firma", "c.name", "text"),
    ]},
    # Tur 77 P8: kimlik tesisin kendisi; atanmamış kalem firma başına ayrı satır (negatif firma kimliği, emsal TALEP_TABANI).
    "tesis": {"title": "Tesis", "key": "COALESCE(oi.tesis_id, -po.company_id)", "iptal_disi": True, "cols": [
        ("firma", "Firma", "c.name", "text"),
        ("tesis", "Tesis", f"COALESCE({tesis_svc.tesis_etiket_alt_sql('oi.tesis_id')}, '{tesis_svc.ATANMAMIS_ETIKET}')", "text"),
    ]},
}
KILITLI_TABANLAR: Dict[str, str] = {}
# Rapor düzeltme B2: "her satır bir sipariş/kalem" tabanında tamamı iptal sipariş ve iptal kalem SATIR OLARAK
# listelenmez — ekran listeleri ve KPI ile aynı IPTAL_DISI kuralı (satır sayısı = sipariş/kalem sayacı). Tur 40 F40:
# tedarikçi tabanı da — yalnız iptal kalemli / kalemsiz siparişi olan tedarikçi o dönemde "çalışılan" değildir
# (karşılaştırmada "önceden çalışılan" da sayılmaz → hazır rapor "ilk kez çalışılan tedarikçi"). Tur 41 D: ürün tabanı
# ve firma tabanı da (yalnız iptal kalemli ürün/firma/kategori satırı olmaz — Ürünler listesiyle aynı).

# ─── Ekran kapısı (rapor düzeltme madde 5) ──────────────────────────────────────────────────────────────────────────
# Rapor TABANI, karşılık gelen ekran profilde açık değilse kullanılamaz: kapalı taban katalogda YOK (gizli değil yok),
# doğrudan istek ekran kapısının kendi yanıtı (403 ekran_kapali + gereken ekran). Firma ekranı yok → Özet.
TABAN_EKRANI: Dict[str, str] = {"kalem": "siparisler", "siparis": "siparisler", "urun": "urunler",
                                "tedarikci": "tedarikciler", "firma": "ozet", "tesis": "ozet", "teklif": "teklifler",
                                # Tur 41: talep listesi Siparişler ekranının sekmesidir (yetki_profili "GET /api/talepler/")
                                "talep": "siparisler"}
_EKRAN_ADI = {k: a for k, a, _g in YP.EKRANLAR}
# Kişi izni (Ş1): kişi adı taşıyan boyut yalnız `ekip.kisi` ile. Kişi alanları Ekip modülünün rollerinden (satınalmacı,
# talepçi, onaycı) ve onların kaynak sütunlarından; serbest alan anahtarı bunlardan biriyse kişi boyutudur.
KISI_ANAHTARI = "ekip.kisi"
KISI_IZNI_YOK = "Kişi bazlı veriyi görme izniniz yok"     # ekip.KISI_IZNI_YOK ile aynı metin
KISI_ALANLARI = frozenset(ROLLER) | {"buyer", "requestor", "talep_eden", "approval_info"}
SATINALMACI_BOYUTU = "satinalmaci"


def taban_acik(taban: str, acik) -> bool:
    return TABAN_EKRANI.get(taban) in acik


def taban_kapisi(taban: str, acik) -> None:
    if not taban_acik(taban, acik):
        raise EkranKapali([TABAN_EKRANI.get(taban, taban)])


def taban_kapali_notu(taban: str) -> str:
    ad = _EKRAN_ADI.get(TABAN_EKRANI.get(taban, ""), taban)
    return f"Bu rapor {ad} verisini kullanıyor; {ad} ekranı profilinize açık değil — rapor açılamaz"


def _alan_anahtari(dim: str) -> str:
    return dim[len(cap_svc.FIELD_PREFIX):] if dim.startswith(cap_svc.FIELD_PREFIX) else dim


def kisi_boyutu_mu(dim: str) -> bool:
    return dim not in cap_svc.STANDARD_DIMS and _alan_anahtari(dim) in KISI_ALANLARI


# Tur 53-P5: satınalmacı adı boyutu (standart `f:satinalmaci` + serbest `buyer`/`satinalmaci`) profilde
# `kisi.satinalmaci_adi` kapalıysa YOK: katalogda yok, "görünmeyen" listesinde de yok, gruplama 403.
SATINALMACI_ALANLARI = frozenset({SATINALMACI_BOYUTU, "buyer"})
SATINALMACI_YOK = "Satınalmacı adı profilinize açık değil"


def satinalmaci_boyutu_mu(dim: str) -> bool:
    return dim not in cap_svc.STANDARD_DIMS and _alan_anahtari(dim) in SATINALMACI_ALANLARI


def satinalmaci_kapali(acik) -> bool:
    """Okuyanın açık anahtarlarında ad yok YA DA isteğin bağlamı adı gizliyor (ikisi de kapatır, hiçbiri açmaz)."""
    from app.database import satinalmaci_gizli
    return not YP.satinalmaci_gorur(acik) or satinalmaci_gizli()


# Rapor 1/3 EK (KAPI 2026-10-04): ekran kapısı yalnız TABANA bakıyordu — Tedarikçiler kapalı profil firma tabanında
# tedarikçi BOYUTUYLA tedarikçi kırılımını görebiliyordu. Boyut da kendi ekranına bağlı: tedarikçi → Tedarikçiler,
# kategori (ürün grubu) → Ürünler; serbest alan varlığına göre (ürün → Ürünler, sipariş/kalem → Siparişler).
# Firma, ay, para birimi, sipariş tipi, ödeme şekli kayıt ekranı değildir (firma listesi her oturuma açık) — kapısız.
BOYUT_EKRANI: Dict[str, str] = {"tedarikci": "tedarikciler", "kategori": "urunler"}
VARLIK_EKRANI: Dict[str, str] = {"products": "urunler", "purchase_orders": "siparisler", "order_items": "siparisler"}


def boyut_ekrani(dim: str, entity: Optional[str]) -> Optional[str]:
    """Boyutun bağlı olduğu ekran (yoksa None). Kişi boyutu ayrıca ekip.kisi ister (kisi_boyutu_mu)."""
    if entity is None:
        return BOYUT_EKRANI.get(dim)
    return VARLIK_EKRANI.get(entity)

# ─── Teklif tabanı (Tur 5 G3) — "her satır bir teklif" ──────────────────────────────────────────────
# Sipariş tabanlarından AYRI beyaz liste: teklif boyutu/ölçüsü sipariş tabanında, sipariş boyutu/ölçüsü teklif
# tabanında 400 (tip karışıklığı). Para birimi TEK kuralla (metrikler.para_birimi_sql: TL/TRY/boş → 'TL').
# Tutar = fiyat × miktar (ikisi de > 0 değilse "tutar boş" — hariç ve sayılır, 0 sayılmaz).
# KUR (rapor düzeltme madde 4 — ekranla AYNI hesap): Tur 91-B/91-D kur önceliği TEK tanımdan (M.teklif_tl_kuru — sipariş
# çekmecesi teklif karşılaştırması ve Teklifler ekranıyla aynı). Kıyas tarihi (S1/S3): teklifin bağlı siparişinin tarihi
# (aynı firma + talep anahtarı + ürün; birden çoksa en geç), bağlı sipariş yoksa teklifin tarihi. TL teklif 1 · o günün
# sipariş kuru (aynı firma + para birimi, aynı gün, yoksa ±7 gün en yakın) · teklifin KENDİ kuru (geçerli ve K1 sapma
# denetiminden geçerse) · yoksa "kur yok": TL toplamına GİRMEZ, sayılır. Python sonucu bağlantıya özel geçici tabloya
# yazılır (`_teklif_kur_tablosu_doldur`); SQL kur kuralı TÜRETMEZ (kopya kur SQL'i yok).
TEKLIF_KUR_KURALI = ("kur: kıyas günündeki sipariş kuru (aynı firmanın aynı para birimli siparişleri, aynı gün, yoksa en çok "
                     "±7 gün en yakın gün; kıyas günü = teklifin bağlı siparişinin tarihi, bağlı sipariş yoksa teklif "
                     "tarihi); yoksa teklifin kendi kuru (teklif tarihindeki kur, geçerliyse ve kur medyanından 5 kat "
                     "sapmıyorsa) — Teklifler ekranı ve sipariş çekmecesi teklif karşılaştırmasıyla aynı kur önceliği. "
                     "TL/TRY teklif tutarı (fiyat × miktar) olduğu gibi; dövizli teklifte iki kur da yoksa 'kur yok' — TL "
                     "toplamına girmez, sayılır.")
# 10× ŞÜPHE (KAPI takip kararı 1 + şüphe kuralı kararı): içgörü motorunun TEK yardımcısı icgoru.suphe_siniflari —
# aynı ürün + para birimindeki GÖRÜNÜR (yetki + firma süzgeci) tekliflerin birim fiyatı. ≥3 pozitif fiyatlı teklif:
# medyana göre 10× dışı = şüpheli. <3 pozitif fiyatlı teklif ve en yüksek/en düşük 10×'u aşar: hangisi yanlış
# bilinemez → grubun TÜM teklifleri "belirsiz". Şüpheli ve belirsiz teklif teklif sayısına girer, TRY ve para birimi
# TUTAR toplamlarına GİRMEZ, dayanakta AYRI sayaçlarla sayılır.
TEKLIF_SUPHE_KURALI = (f"birim fiyat, aynı ürün + para birimindeki görünür (yetki + firma süzgeci) tekliflerin "
                       f"medyanının {I.SUPHE_ORAN:g}×'unu aşarsa (ya da 1/{I.SUPHE_ORAN:g}'unun altındaysa) birim/kayıt "
                       f"şüphesi; grupta {I.BELIRSIZ_MIN_N}'ten az pozitif fiyatlı teklif varken en yüksek/en düşük "
                       f"{I.SUPHE_ORAN:g}×'u aşarsa hangisinin "
                       f"yanlış olduğu bilinemez — grubun tüm teklifleri 10× belirsiz (az örnek). İkisi de teklif "
                       f"sayılır, TRY ve para birimi tutar toplamına girmez")
_Q_PB = para_birimi_sql("q", None)          # teklifin kendi para birimi (kalem yok)
_Q_TUTAR = "(CASE WHEN q.price > 0 AND q.quantity > 0 THEN q.price * q.quantity END)"
_Q_SUPHE = "(qs.value IS NOT NULL)"          # şüpheli teklif kimlikleri tek JSON parametresiyle (json_each)
_Q_BELIRSIZ = "(qb.value IS NOT NULL)"       # 10× belirsiz (az örnek) teklif kimlikleri — ikinci JSON parametresi
_Q_HARIC = f"({_Q_SUPHE} OR {_Q_BELIRSIZ})"   # tutar toplamından hariç (şüpheli ∪ belirsiz; kümeler ayrık)
# Hariç nedenleri AYRIK (sırayla): tutar boş → 10× şüphe/belirsiz → kur yok (`_teklif_ic_sorgu`). Tutarı boş dövizli teklif
# "kur yok"a GİRMEZ (KAPI g5 B1: eskiden iki kez sayılıyordu; dayanak sayaçlarının toplamı hariç tutulandan büyüktü).
_Q_TALEP = "NULLIF(TRIM(q.internal_req_no), '')"      # görüntü (ham yazım)
_Q_TALEP_K = "q.internal_req_key"                       # gruplama: saklı anahtar (T15A; eskiden TRIM)
_Q_URUN = "COALESCE(NULLIF(TRIM(p.code), '') || ' · ' || p.name, p.name)"
_Q_FROM = f"""
    FROM quotes q
    LEFT JOIN companies c ON c.id = q.company_id
    LEFT JOIN suppliers s ON s.id = q.supplier_id
    LEFT JOIN products p ON p.id = q.product_id
    LEFT JOIN (SELECT DISTINCT CAST(value AS INTEGER) AS value FROM json_each(?)) qs ON qs.value = q.id
    LEFT JOIN (SELECT DISTINCT CAST(value AS INTEGER) AS value FROM json_each(?)) qb ON qb.value = q.id
    WHERE 1=1 {{flt}}
"""
TEKLIF_TABANI = {"title": "Teklif", "key": "q.id", "cols": [
    ("talep_no", "Talep no", _Q_TALEP, "text"),
    ("tarih", "Teklif tarihi", "q.quote_date", "date"),
    ("firma", "Firma", "c.name", "text"),
    ("tedarikci", "Tedarikçi", "s.name", "text"),
    ("urun", "Ürün", _Q_URUN, "text"),
    ("fiyat", "Birim fiyat", "q.price", "money"),
    ("miktar", "Miktar", "q.quantity", "num"),
    ("tutar", "Tutar (kendi para biriminde)", _Q_TUTAR, "money"),
    ("para_birimi", "Para birimi", _Q_PB, "text"),
]}
# Talep numarası firmaya özgüdür (quotes.py GRUP ANAHTARI): anahtar firma + talep no, etiket firma kodu · talep no.
TEKLIF_BOYUTLAR: Dict[str, Dict[str, str]] = {
    "firma":       {"title": "Firma", "key": "q.company_id", "label": "c.name"},
    "tesis":       {"title": "Tesis", "key": "q.tesis_id",
                    "label": f"COALESCE({tesis_svc.tesis_etiket_alt_sql('q.tesis_id')}, '{tesis_svc.ATANMAMIS_ETIKET}')"},
    "tedarikci":   {"title": "Tedarikçi", "key": "q.supplier_id", "label": "s.name"},
    "urun":        {"title": "Ürün", "key": "q.product_id", "label": _Q_URUN},
    "para_birimi": {"title": "Para birimi", "key": _Q_PB, "label": _Q_PB},
    "ay":          {"title": "Ay (teklif tarihi)", "key": "strftime('%Y-%m', q.quote_date)",
                    "label": "strftime('%Y-%m', q.quote_date)"},
    "talep_no":    {"title": "Talep no (firma içinde)",
                    "key": f"(CASE WHEN {_Q_TALEP_K} IS NULL THEN NULL ELSE q.company_id || '|' || {_Q_TALEP_K} END)",
                    "label": f"(CASE WHEN {_Q_TALEP_K} IS NULL THEN NULL ELSE "
                             f"COALESCE(NULLIF(TRIM(c.code), ''), c.name, '?') || ' · ' || {_Q_TALEP} END)"},
}
# İç sorgu sütunları (sipariş tabanıyla AYNI adlar — ortak toplama/para birimi kodu): iid = teklif, spend = TL tutar
TEKLIF_OLCULER: Dict[str, Dict] = {
    "teklif_sayisi":           {"title": "Teklif sayısı", "sql": "COUNT({a}.iid)", "n": "COUNT({a}.iid)",
                                "additive": True, "bicim": "sayi"},
    "teklif_tedarikci_sayisi": {"title": "Teklif veren tedarikçi sayısı", "sql": "COUNT(DISTINCT {a}.sid)",
                                "n": "COUNT({a}.sid)", "additive": False, "bicim": "sayi"},
    "teklif_tutari":           {"title": "Teklif tutarı (TRY, kur çevrimli)", "sql": "SUM({a}.spend)",
                                "n": "COUNT({a}.spend)", "additive": True, "bicim": "para"},
}
TEKLIF_VARSAYILAN_OLCU = "teklif_sayisi"
# Tur 43 T2: TEKLİF BİRİM FİYATI (teklif tabanı). Kullanılabilir teklif = fiyat > 0, miktar > 0, ürünü dolu, 10× şüpheli ya
# da belirsiz DEĞİL (teklif_supheli — tutar toplamıyla aynı kural). Fiyat kendi para biriminde (kur çevrilmez); satır/grup
# birden çok ürün, ölçü birimi (eşleme sonrası, TEK birim kuralı) ya da para birimi karıştırıyorsa ya da birimi boş teklif
# varsa değer YOK (neden `olcu_birimleri`). Medyan saf SQL (sıralı json_group_array; özel SQL işlevi YOK — tek kayıt
# noktası database.get_db). Teklif veren tedarikçi sayısı bu tabanda zaten var (teklif_tedarikci_sayisi) — tekrar yok.
_TF_AK = "({a}.qup > 0 AND {a}.qmq > 0 AND {a}.qpid IS NOT NULL AND {a}.supheli = 0 AND {a}.belirsiz = 0)"
_TF_N = f"COUNT(CASE WHEN {_TF_AK} THEN 1 END)"
_TF_ENGEL = (f"({_TF_N} = 0 OR COUNT(DISTINCT CASE WHEN {_TF_AK} THEN {{a}}.qpid END) > 1 "
             f"OR COUNT(CASE WHEN {_TF_AK} AND {{a}}.qub = '' THEN 1 END) > 0 "
             f"OR COUNT(DISTINCT CASE WHEN {_TF_AK} THEN {{a}}.qub END) > 1 "
             f"OR COUNT(DISTINCT CASE WHEN {_TF_AK} THEN {{a}}.pb END) > 1)")
_TF_DIZI = f"json_group_array({{a}}.qup ORDER BY {{a}}.qup) FILTER (WHERE {_TF_AK})"
TEKLIF_FIYAT_OLCULER: Dict[str, Dict] = {
    "teklif_en_dusuk_fiyat": {"title": "En düşük teklif birim fiyatı",
                              "sql": f"(CASE WHEN {_TF_ENGEL} THEN NULL ELSE MIN(CASE WHEN {_TF_AK} THEN {{a}}.qup END) END)",
                              "n": _TF_N, "additive": False, "bicim": "birim_fiyat"},
    "teklif_ort_fiyat": {"title": "Ortalama teklif birim fiyatı",
                         "sql": f"(CASE WHEN {_TF_ENGEL} THEN NULL ELSE AVG(CASE WHEN {_TF_AK} THEN {{a}}.qup END) END)",
                         "n": _TF_N, "additive": False, "bicim": "birim_fiyat"},
    "teklif_medyan_fiyat": {"title": "Medyan teklif birim fiyatı",
                            "sql": (f"(CASE WHEN {_TF_ENGEL} THEN NULL ELSE (json_extract({_TF_DIZI}, '$[' || "
                                    f"(({_TF_N} - 1) / 2) || ']') + json_extract({_TF_DIZI}, '$[' || ({_TF_N} / 2) || ']'))"
                                    f" / 2.0 END)"),
                            "n": _TF_N, "additive": False, "bicim": "birim_fiyat"},
}
TEKLIF_OLCULER.update(TEKLIF_FIYAT_OLCULER)

# ─── Talep tabanı (Tur 41, Mesaj 31 karar 3) — her satır bir talep kalemi ────────────────────────────────────────────
# Kaynak talep listesiyle TEK (app.routers.talepler.talep_kaynagi): firma yetkisi (gölge görünüm + izinli küme), sütun
# kuralı varken hiçbir satır (burada açık `kapsam_disi`). Siparişe dönüş = aynı firmada talep no bağı olan sipariş kalemi
# (liste kuralı). Dökümde iptal bilgisi YOK → iptal kuralı uygulanmaz (liste kuralıyla aynı). Talepte fiyat yok: para
# sayısı, pivot, karşılaştırma ve alan süzgeci yok (sunucu 400). Talep eden kişi verisidir: boyut yalnız `ekip.kisi`.
# Tur 49-Z: kural dışı siparişe dönen talep ayrı etiket (Bekliyor DEĞİL; tablo_filtre.TALEP_DURUMU ile aynı ad)
_T_DURUM = ("(CASE WHEN x.durum = 'siparise_dondu' THEN 'Siparişe döndü' WHEN x.durum = 'siparise_dondu_yetki_disi' "
            "THEN 'Siparişe döndü · yetki dışı sipariş' ELSE 'Bekliyor' END)")
_T_URUN = "COALESCE(NULLIF(TRIM(x.product_code), '') || ' · ' || x.product_name, x.product_name, x.product_code)"
TALEP_TABANI = {"title": "Talep kalemi", "key": "COALESCE(x.kalem_id, -x.id)", "cols": [
    ("talep_no", "Talep no", "x.talep_no", "text"),
    ("tarih", "Talep tarihi", "x.talep_tarihi", "date"),
    ("firma", "Firma", "x.company_name", "text"),
    ("urun", "Ürün", _T_URUN, "text"),
    ("miktar", "Miktar", "x.quantity", "num"),
    ("birim", "Birim", "x.unit", "text"),
    ("durum", "Durum", _T_DURUM, "text"),
    ("siparis_no", "İlk sipariş", "x.siparis_no", "text"),
]}
TALEP_BOYUTLAR: Dict[str, Dict[str, str]] = {
    "firma":      {"title": "Firma", "key": "x.company_id", "label": "x.company_name"},
    "tesis":      {"title": "Tesis", "key": "x.tesis_id", "label": f"COALESCE(x.tesis, '{tesis_svc.ATANMAMIS_ETIKET}')"},
    "durum":      {"title": "Durum", "key": _T_DURUM, "label": _T_DURUM},
    "ay":         {"title": "Ay (talep tarihi)", "key": "strftime('%Y-%m', x.talep_tarihi)",
                   "label": "strftime('%Y-%m', x.talep_tarihi)"},
    "talep_tipi": {"title": "Talep tipi", "key": "x.talep_tipi", "label": "x.talep_tipi"},
    "departman":  {"title": "Departman", "key": "x.departman", "label": "x.departman"},
    "urun":       {"title": "Ürün", "key": _T_URUN, "label": _T_URUN},
    "talep_eden": {"title": "Talep eden", "key": "x.talep_eden", "label": "x.talep_eden", "kisi": "1"},
}
TALEP_OLCULER: Dict[str, Dict] = {
    "talep_kalem_sayisi": {"title": "Talep kalemi", "sql": "COUNT({a}.iid)", "n": "COUNT({a}.iid)",
                           "additive": True, "bicim": "sayi"},
    "talep_sayisi":       {"title": "Talep sayısı", "sql": "COUNT(DISTINCT {a}.rid)", "n": "COUNT({a}.rid)",
                           "additive": False, "bicim": "sayi"},
    "siparise_donen":     {"title": "Siparişe dönen kalem", "sql": "COUNT(CASE WHEN {a}.dondu = 1 THEN 1 END)",
                           "n": "COUNT({a}.iid)", "additive": True, "bicim": "sayi"},
    "donusum_orani":      {"title": "Siparişe dönüş %",
                           "sql": "(100.0 * COUNT(CASE WHEN {a}.dondu = 1 THEN 1 END) / NULLIF(COUNT({a}.iid), 0))",
                           "n": "COUNT({a}.iid)", "additive": False, "bicim": "yuzde"},
    "bekleme_gun":        {"title": "Ortalama bekleme (gün)", "sql": "AVG({a}.bekleme)", "n": "COUNT({a}.bekleme)",
                           "additive": False, "bicim": "gun"},
}
TALEP_VARSAYILAN_OLCU = "talep_kalem_sayisi"
TALEP_KURALI = ("Satır = talep kalemi. Siparişe döndü = aynı firmada bu talep no'suna bağlı en az bir sipariş kalemi var; "
                "yoksa Bekliyor (dökümde iptal bilgisi yok — iptal edilen talep Bekliyor görünür). Bekleme: talep tarihi → "
                "ilk siparişin dönem tarihi (bekliyorsa veri tarihi); tarih yoksa ya da tutarsızsa veri yok. Talepte fiyat "
                "yok: tutar yok.")


def taban_tanimi(taban: str) -> Dict:
    """Tabanın sütun tanımı (router tablo filtresi + Excel ortak)."""
    if taban == "teklif":
        return TEKLIF_TABANI
    if taban == "talep":
        return TALEP_TABANI
    return TABANLAR[taban]


KILITLI_OLCULER = {
    "onceki_alim_pct": "Önceki alıma göre % — sonraki tur (Python hesabı, toplu sürümü yok)",
    "en_ucuz_farki": "En ucuz tedarikçi farkı — sonraki tur",
    "kazanim": "Kazanım oranı — sonraki tur",
}
OLCU_BICIM = {"harcama": "para", "siparis_sayisi": "sayi", "kalem_sayisi": "sayi", "tedarikci_sayisi": "sayi",
              "otif": "yuzde", "teslim_suresi": "gun"}

# ─── Tur 41 B — miktar ölçüleri (EK; sipariş tabanları, kalem kalem) ────────────────────────────────────────────────
# FARKLI ÖLÇÜ BİRİMİ TOPLANMAZ (5 KG + 3 AD anlamsız): grupta birim bilinmeyen ya da birden çok birim varsa değer None
# ve satırın `olcu_birimleri[olcu].neden`'i (Ürünler listesi MIKTAR_KURALI ile aynı neden sırası). Ortalama birim fiyat
# ayrıca TEK para biriminde (kur çevrilmez). İptal kalem girmez (iid iptal dışı). Toplanmaz (additive False): ara toplam
# ve Toplam kendi GROUP BY'ıyla hesaplanır, satırlardan toplanmaz. Beyaz liste YEREL genişletme: Keşfet'in sözlüğü
# (analytics._BD_MEASURES) değişmez — iç sorgu sütunları (mq/mub/mup) yalnız bu dosyanın _ic_sorgu'sunda var.
_M_AK = "{a}.iid IS NOT NULL"
_M_ENGEL = (f"COUNT({{a}}.iid) = 0 OR COUNT(CASE WHEN {_M_AK} AND {{a}}.mub = '' THEN 1 END) > 0 "
            f"OR COUNT(DISTINCT CASE WHEN {_M_AK} THEN {{a}}.mub END) > 1")
_M_FIYATLI = f"({_M_AK} AND {{a}}.mq > 0 AND {{a}}.mup > 0)"
MIKTAR_OLCULER: Dict[str, Dict] = {
    "miktar": {"title": "Miktar (birim bazında; farklı birim toplanmaz)",
               "sql": (f"(CASE WHEN {_M_ENGEL} OR COUNT(CASE WHEN {_M_AK} AND NOT COALESCE({{a}}.mq, 0) > 0 THEN 1 END)"
                       f" > 0 THEN NULL ELSE SUM(CASE WHEN {_M_AK} THEN {{a}}.mq END) END)"),
               "n": f"COUNT(CASE WHEN {_M_AK} AND {{a}}.mq > 0 THEN 1 END)", "additive": False},
    "ort_birim_fiyat": {"title": "Ortalama birim fiyat (miktar ağırlıklı; tek birim ve para biriminde)",
                        "sql": (f"(CASE WHEN {_M_ENGEL} OR COUNT(DISTINCT CASE WHEN {_M_AK} THEN {{a}}.pb END) > 1 "
                                f"THEN NULL ELSE SUM(CASE WHEN {_M_FIYATLI} THEN {{a}}.mup * {{a}}.mq END) "
                                f"/ SUM(CASE WHEN {_M_FIYATLI} THEN {{a}}.mq END) END)"),
                        "n": f"COUNT(CASE WHEN {_M_FIYATLI} THEN 1 END)", "additive": False},
}
_BD_MEASURES = {**_BD_MEASURES, **MIKTAR_OLCULER}       # yerel kopya (analytics sözlüğü değişmez)
OLCU_BICIM.update({"miktar": "miktar", "ort_birim_fiyat": "birim_fiyat"})
MIKTAR_NEDENLERI = {"kalem_yok": "iptal dışı kalem yok", "birim_yok": "birimi bilinmeyen kalem var",
                    "birim_karisik": "birden çok birim — toplanmaz",
                    "miktar_yok": "miktarı boş ya da ≤ 0 kalem var",
                    "para_birimi_karisik": "birden çok para birimi — fiyat ortalanmaz (kur çevrilmez)",
                    "fiyat_miktar_yok": "fiyatı ve miktarı dolu kalem yok"}
_MIKTAR_IC = f"oi.quantity AS mq, {birim_sql()} AS mub, oi.unit_price AS mup"
MIKTAR_KISIT = "Miktar ölçüleri pivot ve Ç1/Ç2 karşılaştırmasında yok (birimi satır başına; farklı birimler fark almaz)"
YONLER = {"azalan": "DESC", "artan": "ASC"}
# Kayıtlı tanımda grafik seçimi (yalnız görünüm; motor ve SQL kullanmaz). null/yok = yalnız tablo.
GRAFIKLER = ("cubuk", "cizgi", "yigilmis", "isi")
# Tur 49-Q (karar: "en çok 4 sayı saçma, seçebildiğim kadar"): düz tablo ayırımı 2 → 4 (motor düzey sayısından
# bağımsız: her düzey kendi GROUP BY'ı); çapraz tablo ayrı alanlardır (pivot.satir + pivot.sutun = 2). Ölçü sınırı
# tabanın beyaz listesinin boyudur (aynı ölçü iki kez 400 → fiilen "hepsi"); modül sonunda genişleyen listelerden
# yeniden hesaplanır (KALEM_TEKLIF / KALEM_FIYAT ekleri). Eski 4'lük kayıtlı raporlar bu sınırın altındadır.
GRUP_EN_COK = 4
OLCU_EN_COK = max(len(_BD_MEASURES), len(TEKLIF_OLCULER), len(TALEP_OLCULER))
SATIR_EN_COK = 5000          # kullanıcının bilerek koyduğu satır sınırının üst değeri (tanım `limit`)
# Tur 51-A: tablo filtresi (tf) süzmesinin tavanı — eskiden SATIR_EN_COK (5.000; büyük dökümde aşılıyordu).
# Aşılırsa `tavan_asildi` işareti AYNEN kalır (sessiz kesilme yok).
FILTRE_SATIR_EN_COK = 100_000
PIVOT_SUTUN_EN_COK = 60
PIVOT_SATIR_EN_COK = 500
TANIM_EN_COK = 8000
YETKI_NOTU = "alıcının veri yetkisiyle: rapor çalıştıranın firma ve veri yetkisi uygulanır"
_TARIH_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _hata(mesaj: str):
    raise HTTPException(400, mesaj)


# ─── Doğrulama — TEK KATMAN (B1–B3, B7) ──────────────────────────────────────
# Tanımın HER alanı aşağıdaki tipli okuyuculardan birinden geçer; tip denetimi sözlük/küme aramasından ÖNCE
# yapılır (liste/nesne anahtarı "unhashable" → 500 olamaz). Tamsayı SQLite 64-bit sınırında, metin uzunluk
# tavanında; aşan her girdi 400. Yok (anahtar verilmemiş) = varsayılan; null YALNIZ normal biçimde null
# taşıyan isteğe bağlı alanlarda (suzgec.firma/yil, donem, karsilastirma, pivot, pivot.deger,
# karsilastirma.olcu, grafik) "yok" demektir — başka yerde null 400.
KIMLIK_EN_COK = 2 ** 63 - 1   # SQLite INTEGER üst sınırı; üstü sürücüde OverflowError verir
AD_EN_COK = 100               # boyut/ölçü/taban/yön adı ("alan:" + 64 karakterlik anahtar sığar)
_YOK = object()


def _metin(v, ad: str, en_cok: int = AD_EN_COK) -> str:
    if not isinstance(v, str):
        _hata(f"{ad} metin olmalı")
    if len(v) > en_cok:
        _hata(f"{ad} en çok {en_cok} karakter")
    return v


def _tamsayi(v, ad: str, alt: int, ust: int) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not alt <= v <= ust:
        _hata(f"{ad} {alt}–{ust} arası tamsayı olmalı")
    return v


def kimlik(v, ad: str = "kimlik") -> int:
    """Kayıt kimliği (rapor_id, firma): pozitif ve SQLite 64-bit sınırında; aksi 400."""
    return _tamsayi(v, ad, 1, KIMLIK_EN_COK)


def _nesne(v, ad: str, anahtarlar: set) -> Dict:
    if not isinstance(v, dict):
        _hata(f"{ad} nesne olmalı")
    if set(v) - anahtarlar:
        _hata(f"{ad}: yalnız {', '.join(sorted(anahtarlar))}")
    return v


def _liste(v, ad: str, en_cok: int, oge_en_cok: int = AD_EN_COK) -> List[str]:
    if not isinstance(v, list) or len(v) > en_cok:
        _hata(f"{ad} en çok {en_cok} ögeli liste olmalı")
    return [_metin(x, ad, oge_en_cok) for x in v]


def _al(d: Dict, anahtar: str, varsayilan=_YOK, bos_olur: bool = False):
    """Anahtar yoksa varsayılan; null yalnız `bos_olur` alanlarda (None döner), aksi 400."""
    if anahtar not in d:
        return None if varsayilan is _YOK else varsayilan
    v = d[anahtar]
    if v is None and not bos_olur:
        _hata(f"{anahtar} boş (null) olamaz")
    return v


def _tarih(v, ad: str) -> str:
    v = _metin(v, f"{ad} tarihi", 10)
    if not _TARIH_RE.fullmatch(v):
        _hata(f"{ad} tarihi YYYY-AA-GG olmalı")
    try:
        date.fromisoformat(v)
    except ValueError:
        _hata(f"{ad} tarihi geçersiz")
    return v


def _aralik(d, ad: str) -> Optional[Dict[str, str]]:
    if d is None:
        return None
    d = _nesne(d, ad, {"bas", "bit"})
    if not {"bas", "bit"} <= set(d):
        _hata(f"{ad}: bas ve bit gerekli")
    bas, bit = _tarih(d["bas"], ad), _tarih(d["bit"], ad)
    if bas > bit:
        _hata(f"{ad}: başlangıç bitişten sonra")
    return {"bas": bas, "bit": bit}


def _olcu(m, teklif: bool = False, talep: bool = False) -> str:
    """Ölçü adı TABANIN beyaz listesinde olmalı: teklif ölçüsü sipariş tabanında, sipariş ölçüsü teklif tabanında 400.
    Talep tabanı (Tur 41) yalnız TALEP_OLCULER; talep ölçüsü başka tabanda 400."""
    m = _metin(m, "ölçü adı")
    if m in KILITLI_OLCULER:
        _hata(f"Kilitli ölçü: {KILITLI_OLCULER[m]}")
    if talep:
        if m not in TALEP_OLCULER:
            _hata("Bu ölçü talep tabanında yok")
        return m
    if m in TALEP_OLCULER:
        _hata("Talep ölçüsü yalnız talep tabanında kullanılır")
    if teklif:
        if m in _BD_MEASURES:
            _hata("Sipariş ölçüsü teklif tabanında kullanılamaz")
        if m not in TEKLIF_OLCULER:
            _hata("Bilinmeyen ölçü")
    else:
        if m in TEKLIF_OLCULER:
            _hata("Teklif ölçüsü yalnız teklif tabanında kullanılır")
        if m not in _BD_MEASURES:
            _hata("Bilinmeyen ölçü")
    return m


def olcu_tanimi(key: str) -> Dict:
    """Ölçünün tanımı (iki beyaz liste ayrık anahtarlıdır)."""
    if key in TALEP_OLCULER:
        return TALEP_OLCULER[key]
    return TEKLIF_OLCULER[key] if key in TEKLIF_OLCULER else _BD_MEASURES[key]


def olcu_bicimi(key: str) -> str:
    if key in TALEP_OLCULER:
        return TALEP_OLCULER[key]["bicim"]
    return TEKLIF_OLCULER[key]["bicim"] if key in TEKLIF_OLCULER else OLCU_BICIM[key]


_ANAHTARLAR = {"taban", "gruplar", "olculer", "suzgec", "donem", "karsilastirma", "siralama", "pivot", "limit",
               "grafik"}


def dogrula(t) -> Dict:
    """Tanımı biçim + beyaz liste açısından doğrular ve normal biçimini döner (boyutlar ayrıca bağlantıda
    çözülür — `denetle`). Hata → 400; hiçbir girdi 500'e düşmez."""
    t = _nesne(t, "Tanım", _ANAHTARLAR)
    taban = _metin(_al(t, "taban", "firma"), "taban")
    if taban in KILITLI_TABANLAR:
        _hata(f"Kilitli taban: {KILITLI_TABANLAR[taban]}")
    teklif = taban == "teklif"
    talep = taban == "talep"
    if taban not in TABANLAR and not teklif and not talep:
        _hata("Bilinmeyen taban")
    gruplar = _liste(_al(t, "gruplar", []), "gruplar", GRUP_EN_COK)
    if len(set(gruplar)) != len(gruplar):
        _hata("Aynı boyutla iki kez gruplanamaz")
    if teklif and any(g not in TEKLIF_BOYUTLAR for g in gruplar):
        _hata("Bu boyut teklif tabanında yok")
    if talep and any(g not in TALEP_BOYUTLAR for g in gruplar):
        _hata("Bu boyut talep tabanında yok")
    varsayilan = TEKLIF_VARSAYILAN_OLCU if teklif else TALEP_VARSAYILAN_OLCU if talep else "harcama"
    olculer = _al(t, "olculer", [varsayilan])
    if not isinstance(olculer, list) or not 1 <= len(olculer) <= OLCU_EN_COK:
        _hata(f"olculer 1–{OLCU_EN_COK} ölçü")
    olculer = [_olcu(m, teklif, talep) for m in olculer]
    if len(set(olculer)) != len(olculer):
        _hata("Aynı ölçü iki kez")

    s = _nesne(_al(t, "suzgec", {}), "suzgec", {"firma", "yil", "f"})
    firma, yil = _al(s, "firma", bos_olur=True), _al(s, "yil", bos_olur=True)
    firma = None if firma is None else kimlik(firma, "suzgec.firma")
    yil = None if yil is None else _tamsayi(yil, "suzgec.yil", 2000, 2100)
    f = _liste(_al(s, "f", []), "suzgec.f", SUZGEC_EN_COK, F_UZUNLUK)
    try:
        f_ayristir(f)   # sözdizimi + uzunluk (filters'ın kendi kuralı); kayıt denetimi `denetle`de
    except ValueError as e:
        _hata(f"Süzgeç geçersiz: {e}")
    if teklif and any(not x.startswith("tesis:") for x in f):    # Tur 77: tek istisna tesis (teklif satırında var)
        _hata("Alan süzgeci sipariş alanıdır — teklif tabanında uygulanamaz")
    if talep and any(not x.startswith("tesis:") for x in f):     # Tur 77 P8: teklifle aynı istisna (talep satırında tesis var)
        _hata("Alan süzgeci sipariş alanıdır — talep tabanında uygulanamaz")

    donem = _aralik(_al(t, "donem", bos_olur=True), "donem")
    k = _al(t, "karsilastirma", bos_olur=True)
    karsilastirma = None
    if k is not None:
        k = _nesne(k, "karsilastirma", {"c1", "c2", "olcu"})
        olcu = _al(k, "olcu", bos_olur=True)
        karsilastirma = {"c1": _aralik(_al(k, "c1"), "Ç1"), "c2": _aralik(_al(k, "c2"), "Ç2"),
                         "olcu": _olcu(olculer[0] if olcu is None else olcu, teklif, talep)}
        if not karsilastirma["c1"] or not karsilastirma["c2"]:
            _hata("karsilastirma: Ç1 ve Ç2 aralığı gerekli")
        if teklif or talep:
            _hata(f"Karşılaştırma {'teklif' if teklif else 'talep'} tabanında yok")
        if karsilastirma["olcu"] in MIKTAR_OLCULER:          # Tur 41 B (EK)
            _hata(MIKTAR_KISIT)

    sr = _nesne(_al(t, "siralama", {}), "siralama", {"alan", "yon"})
    s_alan = _metin(_al(sr, "alan", f"olcu:{olculer[0]}"), "siralama.alan")
    s_yon = _metin(_al(sr, "yon", "azalan"), "siralama.yon")
    if s_yon not in YONLER:
        _hata("Bilinmeyen sıralama yönü")
    if s_alan != "etiket" and not (s_alan.startswith("olcu:") and s_alan[5:] in olculer):
        _hata("Bilinmeyen sıralama alanı (etiket ya da seçili ölçü)")

    p = _al(t, "pivot", bos_olur=True)
    pivot = None
    if p is not None:
        p = _nesne(p, "pivot", {"satir", "sutun", "deger"})
        p_satir, p_sutun = _metin(_al(p, "satir"), "pivot.satir"), _metin(_al(p, "sutun"), "pivot.sutun")
        if p_satir == p_sutun:
            _hata("pivot satır ve sütun aynı olamaz")
        deger = _al(p, "deger", bos_olur=True)
        if talep:
            _hata("Pivot talep tabanında yok")
        pivot = {"satir": p_satir, "sutun": p_sutun, "deger": _olcu(olculer[0] if deger is None else deger, teklif)}
        if teklif:
            _hata("Pivot teklif tabanında yok (sonraki tur)")
        if pivot["deger"] in MIKTAR_OLCULER:                 # Tur 41 B (EK)
            _hata(MIKTAR_KISIT)

    # Tur 51-A (karar: "devamını göstermemek saçmalık"): varsayılan satır sınırı YOK (None = tüm satırlar; ekran
    # sunucudan sayfalı). Kullanıcının BİLEREK koyduğu "en çok N satır" (1–SATIR_EN_COK) aynen uygulanır.
    ham_limit = _al(t, "limit", None, bos_olur=True)
    limit = None if ham_limit is None else _tamsayi(ham_limit, "limit", 1, SATIR_EN_COK)
    grafik = _al(t, "grafik", bos_olur=True)
    if grafik is not None and _metin(grafik, "grafik") not in GRAFIKLER:
        _hata("Bilinmeyen grafik türü")
    return {"taban": taban, "gruplar": gruplar, "olculer": olculer,
            "suzgec": {"firma": firma, "yil": yil, "f": f}, "donem": donem,
            "karsilastirma": karsilastirma, "siralama": {"alan": s_alan, "yon": s_yon}, "pivot": pivot,
            "limit": limit, "grafik": grafik}


def denetle(conn, ham, acik) -> Dict:
    """KAYDETME ve ÇALIŞTIRMA için ortak kapı (B7): biçim (`dogrula`) + ekran kapısı (taban → ekran, kişi boyutu →
    ekip.kisi) + bağlantı kapsamında çözüm — grup ve pivot boyutları, firma ve alan süzgeci. Buradan geçen tanım bu
    kullanıcı için çalışır (kaydedilen rapor kaydedende her zaman açılır). `conn` gölge görünümlü olmalı; `acik` =
    isteğin etkin yetkisinin açık ekran/özel anahtarları (yetki_profili.Etkin.acik — ZORUNLU, varsayılan yok)."""
    t = dogrula(ham)
    taban_kapisi(t["taban"], acik)
    boyutlari_coz(conn, t, acik)
    if t["taban"] == "teklif":
        _teklif_filtre(conn, t)
    elif t["taban"] == "talep":
        _talep_filtre(conn, t)
    else:
        _filtre(conn, t)
    return t


def _teklif_boyutu(dim: str) -> Dict:
    if dim not in TEKLIF_BOYUTLAR:
        _hata("Bu boyut teklif tabanında yok")
    d = TEKLIF_BOYUTLAR[dim]
    return {"dim": dim, "title": d["title"], "source": "standart", "entity": None, "key": d["key"],
            "label": d["label"], "params": []}


def _talep_boyutu(dim: str, acik) -> Dict:
    if dim not in TALEP_BOYUTLAR:
        _hata("Bu boyut talep tabanında yok")
    d = TALEP_BOYUTLAR[dim]
    if d.get("kisi") and KISI_ANAHTARI not in acik:
        raise HTTPException(403, KISI_IZNI_YOK)
    return {"dim": dim, "title": d["title"], "source": "standart", "entity": None, "key": d["key"],
            "label": d["label"], "params": []}


def _boyut(conn, dim: str, param: str, acik) -> Dict:
    """Sipariş tabanı boyutu: kişi boyutu önce `ekip.kisi` ister (yoksa 403, hiçbir sorgu koşmaz); satınalmacı
    boyutu Ekip ile AYNI kaynaktan (ekip.hesap.BUYER_SQL: purchase_orders.buyer, boşsa eski extra.satinalmaci).
    Diğerleri analytics._bd_dim (Keşfet ile ortak beyaz liste)."""
    if kisi_boyutu_mu(dim):
        if KISI_ANAHTARI not in acik:
            raise HTTPException(403, KISI_IZNI_YOK)
        if satinalmaci_boyutu_mu(dim) and satinalmaci_kapali(acik):
            raise HTTPException(403, SATINALMACI_YOK)
        if _alan_anahtari(dim) == SATINALMACI_BOYUTU:
            return {"dim": cap_svc.FIELD_PREFIX + SATINALMACI_BOYUTU, "title": "Satınalmacı", "source": "standart",
                    "entity": "purchase_orders", "key": BUYER_SQL, "label": BUYER_SQL, "params": []}
    d = _bd_dim(conn, dim, param)
    if d.get("bos_etiket"):              # Tur 77 P8: atanmamış kova "(boş)" değil, adıyla
        d = {**d, "label": f"COALESCE({d['label']}, '{d['bos_etiket']}')"}
    if not kisi_boyutu_mu(dim):          # kişi boyutu ekip.kisi ile açıldı (Ekip ekranına bağlı özel anahtar)
        ekran = boyut_ekrani(d["dim"], d["entity"])
        if ekran and ekran not in acik:
            raise EkranKapali([ekran])
    return d


def boyutlari_coz(conn, t: Dict, acik) -> Tuple[List[Dict], Optional[Tuple[Dict, Dict]]]:
    """Grup + pivot boyutları; bilinmeyen/görünmeyen ad → 400, izinsiz kişi boyutu → 403 (hiçbir veri sorgusu
    koşmadan)."""
    if not tesis_svc.boyut_acik(conn) and (t["taban"] == "tesis" or (t["taban"] in ("teklif", "talep") and "tesis" in t["gruplar"])):
        _hata("Tesis kırılımı kapalı: tesis ataması yapılmış kalem yok ya da tesis boyutu açılmamış")
    if t["taban"] == "teklif":           # pivot teklif tabanında yok (dogrula 400)
        return [_teklif_boyutu(d) for d in t["gruplar"]], None
    if t["taban"] == "talep":            # pivot talep tabanında yok (dogrula 400)
        return [_talep_boyutu(d, acik) for d in t["gruplar"]], None
    dims = [_boyut(conn, d, "gruplar", acik) for d in t["gruplar"]]
    pdims = ((_boyut(conn, t["pivot"]["satir"], "pivot.satir", acik),
              _boyut(conn, t["pivot"]["sutun"], "pivot.sutun", acik)) if t["pivot"] else None)
    return dims, pdims


def boyut_gorunur(conn, dim: str, taban, acik) -> bool:
    """Boyut bu bağlantının (okuyanın) kapsamında çözülebiliyor mu — paylaşılan raporda ayıklama için (B6).
    Teklif boyutları sabit beyaz listedir (serbest alan yok): adı listedeyse görünür. Kişi boyutu okuyanda
    `ekip.kisi` yoksa görünmez."""
    if taban == "teklif":
        return dim in TEKLIF_BOYUTLAR and (dim != "tesis" or tesis_svc.boyut_acik(conn))
    if taban == "talep":
        return (dim in TALEP_BOYUTLAR and (not TALEP_BOYUTLAR[dim].get("kisi") or KISI_ANAHTARI in acik)
                and (dim != "tesis" or tesis_svc.boyut_acik(conn)))
    try:
        _boyut(conn, dim, "boyut", acik)
    except HTTPException:
        return False
    return True


# ─── Katalog ─────────────────────────────────────────────────────────────────

def katalog(conn, acik) -> Dict:
    """Oluşturucunun seçenekleri — yalnız beyaz listedekiler (serbest alanlar isteğin görebildikleri). Ekranı kapalı
    taban ve `ekip.kisi` yokken kişi boyutu katalogda YOK (gizli değil yok)."""
    kisi = KISI_ANAHTARI in acik
    ad_kapali = satinalmaci_kapali(acik)           # Tur 53-P5
    tesis_acik = tesis_svc.boyut_acik(conn)        # Tur 77 P8: kapı kapalıyken tesis tabanı ve grubu sunulmaz
    boyutlar = [{"dim": k, "title": d["title"], "source": "standart"} for k, d in cap_svc.STANDARD_DIMS.items()
                if boyut_ekrani(k, None) in (None, *acik) and (k not in cap_svc.KAPILI_DIMS or tesis_acik)]
    for r in cap_svc.registry(conn):
        dim = cap_svc.FIELD_PREFIX + r["key"]
        kisi_mi = kisi_boyutu_mu(dim)
        if ad_kapali and satinalmaci_boyutu_mu(dim):
            continue
        if r["entity"] in cap_svc.BREAKABLE_ENTITIES and (kisi if kisi_mi else
                                                          boyut_ekrani(dim, r["entity"]) in (None, *acik)):
            boyutlar.append({"dim": dim, "title": r["label"], "source": r["source"]})
    satinalmaci = cap_svc.FIELD_PREFIX + SATINALMACI_BOYUTU
    if kisi and not ad_kapali and all(b["dim"] != satinalmaci for b in boyutlar) and conn.execute(
            f"SELECT 1 FROM purchase_orders po WHERE {BUYER_SQL} IS NOT NULL LIMIT 1").fetchone():
        boyutlar.append({"dim": satinalmaci, "title": "Satınalmacı", "source": "standart"})
    kd = kapsam_disi_durumu("teklif")
    teklif_tabani = {"key": "teklif", "title": TEKLIF_TABANI["title"], "kilitli": None}
    if kd:   # sütun kuralı teklifleri gizliyor: taban seçilebilir ama sonucu "kapsam dışı" (0 değil)
        teklif_tabani["kapsam_disi"] = kd
    teklif_acik = taban_acik("teklif", acik)
    talep_acik = taban_acik("talep", acik)
    talep_tabani = {"key": "talep", "title": TALEP_TABANI["title"], "kilitli": None}
    kd_talep = kapsam_disi_durumu("talep")
    if kd_talep:   # sütun kuralı talepleri gizliyor: seçilebilir, sonucu "kapsam dışı" (0 değil)
        talep_tabani["kapsam_disi"] = kd_talep
    return {
        "tabanlar": [{"key": k, "title": v["title"], "kilitli": None} for k, v in TABANLAR.items()
                     if taban_acik(k, acik) and (k != "tesis" or tesis_acik)] + ([teklif_tabani] if teklif_acik else [])
                    + ([talep_tabani] if talep_acik else []),
        # Tur 41: talep tabanının KENDİ beyaz listesi (kişi boyutu yalnız ekip.kisi); ekranı kapalıysa yok
        "talep": {"boyutlar": [{"dim": k, "title": v["title"], "source": "standart"}
                               for k, v in TALEP_BOYUTLAR.items()
                               if (not v.get("kisi") or kisi) and (k != "tesis" or tesis_acik)],
                  "olculer": [{"key": k, "title": v["title"], "additive": v["additive"], "bicim": v["bicim"],
                               "kilitli": None, **olcu_basligi(k)} for k, v in TALEP_OLCULER.items()],
                  "kural": TALEP_KURALI} if talep_acik else None,
        # Teklif tabanının KENDİ beyaz listesi (sipariş boyutları/ölçüleri bu tabanda 400); ekranı kapalıysa yok
        "teklif": {"boyutlar": [{"dim": k, "title": v["title"], "source": "standart"}
                                for k, v in TEKLIF_BOYUTLAR.items() if k != "tesis" or tesis_acik],
                   "olculer": [{"key": k, "title": v["title"], "additive": v["additive"], "bicim": v["bicim"],
                                "kilitli": None, **olcu_basligi(k)} for k, v in TEKLIF_OLCULER.items()],
                   "kur_kurali": TEKLIF_KUR_KURALI} if teklif_acik else None,
        "boyutlar": boyutlar,
        "olculer": [{"key": k, "title": v["title"], "additive": v["additive"], "bicim": OLCU_BICIM[k],
                     "kilitli": None, **olcu_basligi(k)} for k, v in _BD_MEASURES.items()]
                   + [{"key": k, "title": v.split(" — ")[0], "additive": False, "bicim": None, "kilitli": v,
                       **olcu_basligi(k)} for k, v in KILITLI_OLCULER.items()],
        "sinirlar": {"gruplar": GRUP_EN_COK, "olculer": OLCU_EN_COK, "satir": SATIR_EN_COK,
                     "pivot_sutun": PIVOT_SUTUN_EN_COK},
        "yetki_notu": YETKI_NOTU,
    }


# ─── Çalıştırma ──────────────────────────────────────────────────────────────

# Kayıt sayısı (n): harcamanın n'i TL toplamına GERÇEKTEN giren kalemlerdir (kur çevrimli tutarı olan); kur yok
# kalemler n'e girmez, `kur_yok` olarak AYRI sayılır. Kural TEK yerde: analytics._BD_MEASURES (Tur 5 g1).
def _m(key: str, a: str) -> Dict:
    return {k: (v.format(a=a) if isinstance(v, str) else v) for k, v in olcu_tanimi(key).items()}


def _filtre(conn, t: Dict, aralik: Optional[Dict] = None, kalem: Optional[str] = "oi") -> Tuple[str, List, list]:
    """Firma + yıl + alan süzgeci + tarih aralığı. İzinsiz/olmayan firma → 400 (varlığı ayrılmaz).
    `kalem` (Tur 37-H): kalem satırı takma adı — rapor KALEM sayar (_BD_FROM `oi`), kalem düzeyi süzgeç yalnız eşleşen
    kalemleri bırakır (po_filter kalem kapsamı; Özet/Pareto ile aynı küme). `None` = sipariş düzeyi (kalemsiz sayaç)."""
    s = t["suzgec"]
    if s["firma"] is not None and conn.execute("SELECT 1 FROM companies WHERE id = ?", (s["firma"],)).fetchone() is None:
        _hata("Firma bulunamadı ya da yetkiniz yok")
    try:
        alanlar = alan_suzgecleri_coz(conn, s["f"])
    except ValueError as e:
        _hata(f"Süzgeç geçersiz: {e}")
    try:
        tesis_suzgeci_denetle(conn, alanlar)    # Tur 77: tanımdaki tesis `?f=` kapısından geçmez; firma satırıyla aynı 400
    except HTTPException:
        _hata("Tesis bulunamadı ya da yetkiniz yok")
    flt, prm = po_filter(s["yil"], s["firma"], alanlar=alanlar, kalem=kalem)
    for ar in (t["donem"], aralik):
        if ar:
            flt += " AND date(po.donem_tarihi) BETWEEN ? AND ?"
            prm += [ar["bas"], ar["bit"]]
    return flt, prm, alanlar


def _teklif_alanlari(conn, t: Dict) -> Tuple:
    """Tur 77: teklif tabanında tanımın süzgecinden yalnız tesis geçer (alan süzgeçleri sipariş alanıdır, po_filter q'ya
    almaz); çözüm ve yetki kapısı `_filtre` ile aynı, özette de yalnız uygulanan görünür."""
    try:
        alanlar = alan_suzgecleri_coz(conn, t["suzgec"]["f"])
    except ValueError as e:
        _hata(f"Süzgeç geçersiz: {e}")
    try:
        tesis_suzgeci_denetle(conn, alanlar)
    except HTTPException:
        _hata("Tesis bulunamadı ya da yetkiniz yok")
    return tuple(a for a in alanlar if a.alan == "tesis")


def _teklif_filtre(conn, t: Dict) -> Tuple[str, List]:
    """Teklif süzgeci: firma + yıl (teklif tarihi) + dönem + FİRMA YETKİSİ ve SÜTUN KURALI (po_filter'ın `q` takma
    adı: izinli firma IN + yalnız teklif tablosunda karşılığı olan kurallar, Tur 49-Y2 karar C — gölge görünümlerle AYNI
    kural). İzinsiz/olmayan firma → 400."""
    s = t["suzgec"]
    if s["firma"] is not None and conn.execute("SELECT 1 FROM companies WHERE id = ?", (s["firma"],)).fetchone() is None:
        _hata("Firma bulunamadı ya da yetkiniz yok")
    flt, prm = po_filter(None, s["firma"], alias="q", alanlar=_teklif_alanlari(conn, t), kalem=None)     # teklif satırı kalem değil
    if s["yil"]:
        flt += " AND strftime('%Y', q.quote_date) = ?"
        prm.append(str(s["yil"]))
    if t["donem"]:
        flt += " AND date(q.quote_date) BETWEEN ? AND ?"
        prm += [t["donem"]["bas"], t["donem"]["bit"]]
    return flt, prm


def _talep_filtre(conn, t: Dict) -> Tuple[str, List]:
    """Talep süzgeci: kaynak (talep_kaynagi: yıl = talep tarihinin yılı, firma, FİRMA YETKİSİ + sütun kuralı) + dönem
    (talep tarihi, iki uç dahil; dönem varken yıl uygulanmaz). Dönüş: (FROM'a konacak alt sorgu + dış koşul,
    parametreler). İzinsiz/olmayan firma → 400 (varlığı ayrılmaz)."""
    from app.routers.talepler import talep_kaynagi     # döngüsel içe aktarmayı önler (router → servis)
    s = t["suzgec"]
    if s["firma"] is not None and conn.execute("SELECT 1 FROM companies WHERE id = ?", (s["firma"],)).fetchone() is None:
        _hata("Firma bulunamadı ya da yetkiniz yok")
    src, prm = talep_kaynagi(conn, None if t["donem"] else s["yil"], s["firma"])
    dis, tesis_prm = tesis_satir_suzgec_sql(_teklif_alanlari(conn, t), "x.tesis_id")     # satır kalem başına: uyan kalem kalır
    prm = prm + tesis_prm
    if t["donem"]:
        dis += " AND x.talep_tarihi BETWEEN ? AND ?"
        prm = prm + [t["donem"]["bas"], t["donem"]["bit"]]
    return f"{src} x WHERE 1=1{dis}", prm


def _talep_ic_sorgu(dims: List[Dict], kaynak: str) -> str:
    """Her talep kalemi bir satır; sütun adları sipariş iç sorgusuyla aynı (iid, oid, sid, spend, amt, pb, no_rate —
    talepte para yok: NULL / 0) + rid (talep), dondu, bekleme."""
    sel = [f"{TALEP_TABANI['key']} AS bk"]
    sel += [f"{expr} AS c{i}" for i, (_, _, expr, _) in enumerate(TALEP_TABANI["cols"])]
    sel += [f"{d['key']} AS g{i}k, {d['label']} AS g{i}l" for i, d in enumerate(dims)]
    sel.append(f"""{TALEP_TABANI['key']} AS iid, NULL AS oid, NULL AS sid, NULL AS spend, NULL AS amt, NULL AS ham,
                   NULL AS pb, 0 AS non_local, 0 AS no_rate, x.id AS rid,
                   CASE WHEN x.durum IN ('siparise_dondu', 'siparise_dondu_yetki_disi') THEN 1 ELSE 0 END AS dondu, x.bekleme_gun AS bekleme,
                   CASE WHEN x.talep_tarihi IS NULL THEN 1 ELSE 0 END AS tarihsiz""")
    return f"SELECT {', '.join(sel)} FROM {kaynak}"


def _talep_dayanak(conn, inner: str, prm: List) -> Dict:
    r = conn.execute(f"""
        SELECT COUNT(t.iid) AS talep_kalem, COUNT(DISTINCT t.rid) AS talep, {_cnt('t.dondu = 1')} AS siparise_donen,
               {_cnt('t.tarihsiz = 1')} AS talep_tarihi_yok, {_cnt('t.bekleme IS NULL')} AS bekleme_veri_yok
        FROM ({inner}) t""", prm).fetchone()
    d = dict(r)
    d["kalem"] = d["talep_kalem"]       # ortak alan: tabanın kayıt sayısı (talep tabanında kayıt = talep kalemi)
    d["siparis"] = None                 # talep tabanında sipariş sayılmaz (0 değil)
    d["kur_yok"] = 0
    d["tutar_bos"] = None               # talepte fiyat yok: tutar sayacı yok (0 değil)
    d["talep_kurali"] = TALEP_KURALI
    return d


def teklif_supheli(conn, firma: Optional[int] = None) -> Tuple[List[int], List[int]]:
    """(10× şüpheli, 10× belirsiz) teklif kimlikleri — ayrık. Grup = ürün + para birimi. REFERANS KÜME = görünen küme:
    bağlantının yetki kapsamı (gölge görünüm) + FİRMA süzgeci (KAPI g5 k4: yönetici + firma süzgeci ile o firmaya
    kısıtlı kullanıcı AYNI kümeyle sınıflar → aynı TRY ve şüpheli sayısı; eskiden yönetici tüm firmaların medyanını
    kullanıyordu). Yıl/dönem süzgeci kümeye GİRMEZ (yıl seçimi bir teklifi şüpheli yapıp çıkarmasın). Sınıflama
    icgoru.suphe_siniflari (içgörü motoruyla TEK yardımcı). Tutarı olmayan (fiyat/miktar ≤0) ve ürünsüz teklif sınanmaz
    (zaten tutar boş / grup yok)."""
    grup: Dict[tuple, List] = {}
    for r in conn.execute(f"SELECT q.id, q.product_id, {_Q_PB} AS pb, q.price FROM quotes q "
                          "WHERE q.price > 0 AND q.quantity > 0 AND q.product_id IS NOT NULL"
                          + (" AND q.company_id = ?" if firma is not None else ""),
                          () if firma is None else (firma,)):
        grup.setdefault((r["product_id"], r["pb"]), []).append((r["id"], r["price"]))
    sup, bel = [], []
    for xs in grup.values():
        for (i, _), s in zip(xs, I.suphe_siniflari([p for _, p in xs])):
            if s == "supheli":
                sup.append(i)
            elif s == "belirsiz":
                bel.append(i)
    return sorted(sup), sorted(bel)


# Tur 91-B: dövizli teklifin TL kuru (M.teklif_tl_kuru sonucu) — bağlantıya özel GEÇİCİ tablo (kalıcı şema değil; _TK_TABLO
# ile aynı desen). Satırı olmayan ya da kuru NULL dövizli teklif "kur yok".
_TQK_TABLO = "temp._t91_teklif_kur"


def _teklif_kur_tablosu_doldur(conn) -> None:
    """Görünür dövizli tekliflerin TL kuru TEK kur önceliğiyle (M.teklif_tl_kuru), kıyas tarihi teklifin bağlı siparişinin
    tarihi (Teklifler ekranıyla aynı: firma + talep anahtarı + ürün, en geç sipariş günü; bağlı sipariş yoksa teklif tarihi)."""
    from app.services.analytics import metrikler as Mt
    from app.services.analytics.tasarruf import teklif_talep_anahtar_sql
    conn.execute("CREATE TEMP TABLE IF NOT EXISTS _t91_teklif_kur (k INTEGER PRIMARY KEY, kur REAL)")
    conn.execute(f"DELETE FROM {_TQK_TABLO}")
    rows = [dict(r) for r in conn.execute(
        f"SELECT q.id AS id, q.currency AS currency, q.exchange_rate AS exchange_rate, q.quote_date AS quote_date, "
        f"q.company_id AS company_id, q.internal_req_key AS rk, q.product_id AS pid FROM quotes q WHERE {_Q_PB} != 'TL'")]
    kurlar = Mt.teklif_kurlari(conn) if rows else None
    bag = {}
    if rows:
        ta = teklif_talep_anahtar_sql()
        bag = {(c, k, p): t for c, k, p, t in conn.execute(
            f"SELECT po.company_id, {ta}, oi.product_id, MAX(po.donem_tarihi) FROM order_items oi "
            f"JOIN purchase_orders po ON po.id = oi.order_id WHERE {ta} IS NOT NULL GROUP BY 1, 2, 3")}
    out = []
    for r in rows:
        tk = Mt.teklif_tl_kuru(r, kurlar, bag.get((r["company_id"], r["rk"], r["pid"])) if r["rk"] else None)
        out.append([r["id"], tk["kur"] if tk else None])
    conn.execute(f"INSERT INTO {_TQK_TABLO}(k, kur) SELECT json_extract(value, '$[0]'), json_extract(value, '$[1]') "
                 f"FROM json_each(?)", [json.dumps(out, separators=(",", ":"))])


def _teklif_ic_sorgu(conn, dims: List[Dict], flt: str, supheli: Tuple[List[int], List[int]]) -> Tuple[str, List]:
    """Her teklif bir satır; sütun adları sipariş iç sorgusuyla aynı (iid, sid, spend, amt, pb, no_rate).
    amt/spend şüpheli ve belirsiz teklifte NULL (toplamlara girmez); ham = gerçek tutar (hücre + tutar boş sayacı).
    `supheli` = teklif_supheli çıktısı (şüpheli kimlikler, belirsiz kimlikler). Tur 91-B: spend/no_rate dövizli teklifte
    geçici kur tablosundan (M.teklif_tl_kuru — ekranla TEK kur önceliği); hariç nedenleri AYRIK kalır (tutar boş → 10× →
    kur yok)."""
    _teklif_kur_tablosu_doldur(conn)
    sel = [f"{TEKLIF_TABANI['key']} AS bk"]
    sel += [f"{expr} AS c{i}" for i, (_, _, expr, _) in enumerate(TEKLIF_TABANI["cols"])]
    sel += [f"{d['key']} AS g{i}k, {d['label']} AS g{i}l" for i, d in enumerate(dims)]
    sel.append(f"""q.id AS iid, NULL AS oid, q.supplier_id AS sid,
                   CASE WHEN {_Q_HARIC} THEN NULL ELSE {_Q_TUTAR} END AS amt, {_Q_TUTAR} AS ham,
                   CASE WHEN {_Q_SUPHE} THEN 1 ELSE 0 END AS supheli,
                   CASE WHEN {_Q_BELIRSIZ} THEN 1 ELSE 0 END AS belirsiz,
                   {_Q_PB} AS pb, CASE WHEN {_Q_PB} != 'TL' THEN 1 ELSE 0 END AS non_local,
                   CASE WHEN {_Q_TALEP_K} IS NULL THEN 1 ELSE 0 END AS talepsiz,
                   q.price AS qup, q.quantity AS qmq, q.product_id AS qpid, {birim_sql('q')} AS qub""")
    ic = f"SELECT {', '.join(sel)} {_Q_FROM.format(flt=flt)}"
    return (f"""SELECT z.*,
                       CASE WHEN z.supheli = 1 OR z.belirsiz = 1 THEN NULL WHEN z.pb = 'TL' THEN z.ham
                            ELSE z.ham * tqk.kur END AS spend,
                       CASE WHEN z.ham IS NOT NULL AND z.supheli = 0 AND z.belirsiz = 0 AND z.pb != 'TL'
                            AND tqk.kur IS NULL THEN 1 ELSE 0 END AS no_rate
                FROM ({ic}) z LEFT JOIN {_TQK_TABLO} tqk ON tqk.k = z.iid""",
            [json.dumps(supheli[0]), json.dumps(supheli[1])])


def _teklif_dayanak(conn, inner: str, prm: List) -> Dict:
    r = conn.execute(f"""
        SELECT COUNT(t.iid) AS teklif, {_cnt('t.ham IS NULL')} AS tutar_bos, {_cnt('t.non_local = 1')} AS doviz_teklif,
               {_cnt('t.supheli = 1')} AS supheli_teklif, {_cnt('t.belirsiz = 1')} AS belirsiz_teklif,
               {_cnt('t.no_rate = 1')} AS kur_yok, {_cnt('t.sid IS NULL')} AS tedarikcisiz,
               {_cnt('t.talepsiz = 1')} AS talep_nosuz
        FROM ({inner}) t""", prm).fetchone()
    d = dict(r)
    d["kalem"] = d["teklif"]            # ortak alan: tabanın kayıt sayısı (teklif tabanında kayıt = teklif)
    d["siparis"] = None                 # teklif tabanında sipariş sayılmaz (0 değil)
    d["gorunur_teklif"] = conn.execute("SELECT COUNT(*) FROM quotes").fetchone()[0]
    d["supheli_tutar"] = {r["pb"]: r["tutar"] for r in conn.execute(
        f"SELECT t.pb AS pb, SUM(t.ham) AS tutar FROM ({inner}) t WHERE t.supheli = 1 GROUP BY t.pb ORDER BY t.pb", prm)}
    d["belirsiz_tutar"] = {r["pb"]: r["tutar"] for r in conn.execute(
        f"SELECT t.pb AS pb, SUM(t.ham) AS tutar FROM ({inner}) t WHERE t.belirsiz = 1 GROUP BY t.pb ORDER BY t.pb", prm)}
    d["suphe_kurali"] = TEKLIF_SUPHE_KURALI
    return d


def _teklif_para_birimleri(conn, inner: str, prm: List) -> List[Dict]:
    """Para birimi başına teklif tutarı (şüpheli ve belirsiz HARİÇ) + TL + kur yok; tutar boş, 10× şüphe ve 10× belirsiz
    AYRI sayılır."""
    return [dict(r) for r in conn.execute(f"""
        SELECT t.pb AS para_birimi, SUM(t.amt) AS tutar, SUM(t.spend) AS tl, COUNT(t.iid) AS kalem,
               {_cnt('t.ham IS NULL')} AS tutar_bos, {_cnt('t.no_rate = 1')} AS kur_yok,
               {_cnt('t.supheli = 1')} AS supheli, SUM(CASE WHEN t.supheli = 1 THEN t.ham END) AS supheli_tutar,
               {_cnt('t.belirsiz = 1')} AS belirsiz, SUM(CASE WHEN t.belirsiz = 1 THEN t.ham END) AS belirsiz_tutar
        FROM ({inner}) t GROUP BY t.pb ORDER BY SUM(t.spend) IS NULL, SUM(t.spend) DESC, t.pb""", prm)]


def _ic_sorgu(dims: List[Dict], taban: Dict, flt: str) -> Tuple[str, List]:
    """Her kalem bir satır: taban anahtarı + etiket sütunları + boyut anahtarları + ölçü hammaddesi."""
    sel, prm = [f"{taban['key']} AS bk"], []
    for i, (_, _, expr, _) in enumerate(taban["cols"]):
        sel.append(f"{expr} AS c{i}")
    for i, d in enumerate(dims):
        sel.append(f"{d['key']} AS g{i}k, {d['label']} AS g{i}l")
        prm += d["params"]
    # Tur 17 H2: sipariş/kalem sayısı iptal dışı (kırılım ile aynı iç sorgu kuralı); OTIF iptali paydadan çıkarır
    sel.append(f"""CASE WHEN {IPTAL_DISI} THEN oi.id END AS iid, CASE WHEN {IPTAL_DISI} THEN po.id END AS oid,
                   po.supplier_id AS sid, {_SPEND} AS spend, oi.line_status AS line_status,
                   oi.amount_excl_tax AS amt, {para_birimi_sql('po')} AS pb,
                   CASE WHEN {_NON_LOCAL} THEN 1 ELSE 0 END AS non_local,
                   CASE WHEN {rate_missing_sql()} THEN 1 ELSE 0 END AS no_rate,
                   oi.id AS id, oi.delivery_status AS delivery_status, {_LEAD} AS lead,
                   oi.quantity AS quantity, oi.received_qty AS received_qty""")   # Tur 47 B: tam teslim toleransı
    sel.append(_MIKTAR_IC)                  # Tur 41 B: miktar ölçülerinin hammaddesi (EK)
    return f"SELECT {', '.join(sel)} {_BD_FROM.format(flt=flt)}", prm


def _degerler(olculer: List[str], a: str = "t") -> str:
    return ", ".join([f"{_m(k, a)['sql']} AS v{i}, {_m(k, a)['n']} AS n{i}" for i, k in enumerate(olculer)]
                     + [f"{_cnt(f'{a}.no_rate = 1')} AS ky"])


def _sp(r) -> Dict:
    """Teklif tabanında satırın 10× şüpheli ve 10× belirsiz teklif sayısı (sipariş tabanında alan yok)."""
    return {"supheli": r["sp"], "belirsiz": r["bl"]} if "sp" in r.keys() else {}


def _satir_degerleri(r, olculer) -> Dict:
    return {k: r[f"v{i}"] for i, k in enumerate(olculer)}


def _satir_n(r, olculer) -> Dict:
    return {k: r[f"n{i}"] for i, k in enumerate(olculer)}


def _etiket(v) -> str:
    return "(boş)" if v is None else str(v)


def _para_birimleri(conn, inner: str, prm: List) -> List[Dict]:
    """Para birimi başına KENDİ tutar toplamı + TL karşılığı + kur yok sayısı (TL toplamından hariç)."""
    return [dict(r) for r in conn.execute(f"""
        SELECT t.pb AS para_birimi, SUM(CASE WHEN t.iid IS NOT NULL THEN t.amt END) AS tutar,  -- F40: iptal kalem dışı
               SUM(t.spend) AS tl, COUNT(t.iid) AS kalem,
               {_cnt('t.iid IS NOT NULL AND t.amt IS NULL')} AS tutar_bos, {_cnt('t.no_rate = 1')} AS kur_yok
        FROM ({inner}) t GROUP BY t.pb HAVING COUNT(t.iid) > 0   -- Tur 41 D: yalnız iptal kalemli para birimi satır değil
        ORDER BY SUM(t.spend) IS NULL, SUM(t.spend) DESC, t.pb""", prm)]


def _dayanak(conn, inner: str, prm: List, flt: str, fprm: List) -> Dict:
    r = conn.execute(f"""
        SELECT COUNT(t.iid) AS kalem, COUNT(DISTINCT t.oid) AS siparis,
               -- Ş4/Ş5: tutar boş ve döviz kalem sayaçları iptal kalemi saymaz (KPI missing_amount / non_try ile aynı)
               {_cnt('t.iid IS NOT NULL AND t.amt IS NULL')} AS tutar_bos,
               {_cnt('t.iid IS NOT NULL AND t.non_local = 1')} AS doviz_kalem,
               {_cnt('t.no_rate = 1')} AS kur_yok, {_cnt('t.sid IS NULL')} AS tedarikcisiz,
               {otif_missing_sql(alias='t')} AS teslim_durumu_yok,
               {_cnt('t.lead IS NULL')} AS teslim_tarihi_yok, {_cnt(lead_negative_sql('t.lead'))} AS teslim_negatif,
               {_cnt(f't.lead > {LEAD_MAX_DAYS}')} AS teslim_365_ustu
        FROM ({inner}) t""", prm).fetchone()
    kalemsiz = conn.execute(f"""SELECT COUNT(*) FROM purchase_orders po WHERE NOT EXISTS
        (SELECT 1 FROM order_items oi WHERE oi.order_id = po.id) {flt}""", fprm).fetchone()[0]
    return {**dict(r), "kalemsiz_siparis": kalemsiz}


def _yetki_disi_suzgec(alanlar) -> int:
    """Ş6: sütun bazlı veri yetkisinin (aktif_sutun) KISITLADIĞI alandaki süzgecin hiçbir değeri izinli değilse o
    süzgeç kayıt getiremez — sonuç "0 kalem" değil "yetki dışı"dır. Bu tür süzgeç sayısı (değer listesi sızmaz:
    kullanıcının kendi seçimi ve kendi kuralı)."""
    kural = {a: {str(v).strip() for v in d} for a, d in aktif_sutun()}
    n = 0
    for s in alanlar:
        izinli = kural.get(s.alan)
        if izinli is not None and not ({str(v).strip() for v in s.degerler} & izinli):
            n += 1
    return n


def yetki_disi_notu(n: int) -> str:
    return (f"{n} süzgeç veri yetkinizin dışında — bu süzgeçle kayıt gelmez; boş sonuç \"kayıt yok\" değil, yetki "
            f"dışı")


def sayfa_baslangici(toplam: int, offset: int, limit: int) -> int:
    """Geçerli sayfa başlangıcı: toplamı aşan offset son sayfanın başına çekilir (Tur 50-A; raporlar router'ı da bunu
    kullanır)."""
    if toplam <= 0:
        return 0
    if offset >= toplam:
        return ((toplam - 1) // limit) * limit
    return max(0, offset)


def motor_sayfala(satirlar: list, offset: Optional[int], limit: Optional[int]):
    """Motor sonucu (grup + taban satırları) → sayfa. Sayfalama TABAN satırları üzerinden; sayfadaki satırların grup
    başlıkları (ara toplamları tüm grubun) sayfanın başında yeniden yazılır — grup yolu kopmaz."""
    if limit is None:
        return satirlar, None
    toplam = sum(1 for s in satirlar if s.get("tur") != "grup")
    bas = sayfa_baslangici(toplam, offset or 0, limit)
    out, yol, yazilan, i = [], [], set(), 0
    for s in satirlar:
        if s.get("tur") == "grup":
            yol = yol[:s.get("seviye", 0)] + [s]
            continue
        if bas <= i < bas + limit:
            for g in yol:
                if id(g) not in yazilan:
                    out.append(g)
                    yazilan.add(id(g))
            out.append(s)
        i += 1
    return out, {"offset": bas, "limit": limit, "satir": toplam}


def calistir(conn, t: Dict, acik, satir_suz: Optional[Callable[[List[Dict]], List[Dict]]] = None,
             sayfa: Optional[Tuple[int, int]] = None) -> Dict:
    """Doğrulanmış tanım (dogrula çıktısı) → sonuç. `conn` gölge görünümlü (isteğin yetkisiyle) olmalı; `acik` =
    etkin yetkinin açık anahtarları (ekran kapısı: taban → ekran, kişi boyutu → ekip.kisi).
    `satir_suz` (Z5, tablo filtresi): ekranda görünen taban satırları (satır sözlükleri) → kalanlar. Verilirse grup ara
    toplamları, Toplam, para birimi ve dayanak sayaçları YALNIZ kalan satırların kalemlerinden yeniden hesaplanır (oran
    / ortalama / farklı sayım satırlardan toplanmaz — kalemlerden); pivot ve karşılaştırma çizilmez (süzülmez)."""
    teklif = t["taban"] == "teklif"
    talep = t["taban"] == "talep"
    taban_kapisi(t["taban"], acik)
    taban = taban_tanimi(t["taban"])
    # grup + pivot boyutları SQL çalışmadan ÖNCE çözülür (bilinmeyen ad → 400, hiçbir sorgu koşmaz)
    dims, pdims = boyutlari_coz(conn, t, acik)
    olculer = t["olculer"]
    if teklif:
        flt, fprm = _teklif_filtre(conn, t)
        alanlar = _teklif_alanlari(conn, t)
        kd = kapsam_disi_durumu("teklif")
        if kd:   # sütun kuralı teklifleri gizliyor: sorgu KOŞMAZ, sayılar None + açık durum ("0 teklif" iddia edilmez)
            return _teklif_kapsam_disi(conn, t, taban, dims, kd)
        inner, iprm = _teklif_ic_sorgu(conn, dims, flt, teklif_supheli(conn, t["suzgec"]["firma"]))
    elif talep:
        kd = kapsam_disi_durumu("talep")
        if kd:   # sütun kuralı talepleri gizliyor: sorgu KOŞMAZ, sayılar None ("0 talep" iddia edilmez)
            return _teklif_kapsam_disi(conn, t, taban, dims, kd, birim="talep")
        kaynak, iprm = _talep_filtre(conn, t)
        alanlar = _teklif_alanlari(conn, t)      # Tur 77 P8: süzgeç özetinde tesis görünür
        flt, fprm = "", []
        inner = _talep_ic_sorgu(dims, kaynak)
    else:
        flt, fprm, alanlar = _filtre(conn, t)
        inner, iprm = _ic_sorgu(dims, taban, flt)
    prm = iprm + fprm
    vals = _degerler(olculer) + (f", {_cnt('t.supheli = 1')} AS sp, {_cnt('t.belirsiz = 1')} AS bl" if teklif else "")

    # sıralama: ölçünün SIRASI (v0…) ya da etiket — ad SQL'e girmez
    yon = YONLER[t["siralama"]["yon"]]
    if t["siralama"]["alan"] == "etiket":
        sirala = f"lab IS NULL, lab {yon}"
        s_idx = None
    else:
        s_idx = olculer.index(t["siralama"]["alan"][5:])
        sirala = f"v{s_idx} IS NULL, v{s_idx} {yon}"

    # Taban satırları (grup anahtarlarıyla); limit yalnız görünen satırı keser, toplamlar tümünden
    gk = "".join(f", t.g{i}k AS g{i}k, MAX(t.g{i}l) AS g{i}l" for i in range(len(dims)))
    gg = "".join(f", t.g{i}k" for i in range(len(dims)))
    cols = ", ".join(f"MAX(t.c{i}) AS c{i}" for i in range(len(taban["cols"])))
    # B2: sipariş/kalem tabanında iptal dışı kalemi olmayan satır (iptal kalem, tamamı iptal sipariş) listelenmez
    having = " HAVING COUNT(t.iid) > 0" if taban.get("iptal_disi") else ""
    satir_say = "COUNT(DISTINCT CASE WHEN t.iid IS NOT NULL THEN t.bk END)" if having else "COUNT(DISTINCT t.bk)"
    satir_sayisi = conn.execute(f"SELECT COUNT(*) FROM (SELECT 1 FROM ({inner}) t GROUP BY t.bk{gg}{having})",
                                prm).fetchone()[0]
    # Tur 51-A: `limit` None = tüm satırlar (varsayılan sınır yok); `sayfa` (offset, limit) verilirse yanıt YALNIZ o
    # sayfa. Grupsuz raporda sayfa SQL'de (LIMIT/OFFSET); gruplu raporda satırlar grup sırasına dizildiği için tümü
    # hesaplanır, sayfa `motor_sayfala` ile kesilir (grup başlıkları sayfa başında). Toplam / ara toplam / dayanak her
    # iki yolda TÜM satırlardan (aşağıdaki ayrı sorgular).
    ust = t.get("limit")
    erisilir = satir_sayisi if ust is None else min(satir_sayisi, ust)   # sınır içindeki (gösterilebilir) satır
    sql_limit, sql_offset = (-1 if ust is None else ust), 0
    sayfa_bilgi = None
    if satir_suz is not None:
        sql_limit = FILTRE_SATIR_EN_COK
    elif sayfa is not None and not dims:
        bas = sayfa_baslangici(erisilir, sayfa[0], sayfa[1])
        sql_limit, sql_offset = max(0, min(sayfa[1], erisilir - bas)), bas
        sayfa_bilgi = {"offset": bas, "limit": sayfa[1], "satir": erisilir}
    rows = conn.execute(f"""
        SELECT t.bk AS bk, {cols}, MAX(t.c0) AS lab{gk}, COUNT(t.iid) AS kalem, {vals}, json_array(t.bk{gg}) AS sk
        FROM ({inner}) t GROUP BY t.bk{gg}{having}
        ORDER BY {sirala}, t.bk LIMIT ? OFFSET ?""", prm + [sql_limit, sql_offset]).fetchall()

    def satir(r) -> Dict:
        return {"tur": "satir", "anahtar": r["bk"],
                "hucreler": {c[0]: r[f"c{i}"] for i, c in enumerate(taban["cols"])},
                "degerler": _satir_degerleri(r, olculer), "n": _satir_n(r, olculer), "kalem": r["kalem"],
                "kur_yok": r["ky"], **_sp(r)}

    tablo_filtresi = None
    if satir_suz is not None:
        # DENETIM-FILTRE B2: süzme limit'ten ÖNCE — TÜM satırlar (FILTRE_SATIR_EN_COK tavanıyla) süzülür, görünen = süzülenin
        # ilk `limit`'i; satır sayısı / kesilen / ara toplamlar süzülen TÜM satırlardan (limit ötesi eşleşme kaybolmaz).
        # Süzülen satırların anahtarı (taban + grup yolu) iç sorguyu daraltır → aşağıdaki TÜM toplamlar aynı kalem
        # kümesinden. Anahtar SQLite'ın kendi json_array metni (tür korunur).
        adaylar = [satir(r) for r in rows]
        kalan = {id(x) for x in satir_suz(adaylar)}
        tum_satir = satir_sayisi
        suzulen = [r for r, x in zip(rows, adaylar) if id(x) in kalan]
        inner = (f"SELECT * FROM ({inner}) z WHERE json_array(z.bk{gg.replace('t.', 'z.')}) "
                 f"IN (SELECT value FROM json_each(?))")
        prm = prm + [json.dumps([r["sk"] for r in suzulen])]
        satir_sayisi = len(suzulen)
        rows = suzulen if ust is None else suzulen[:ust]
        erisilir = len(rows)
        # Tavan sessiz kalmaz (KAPI): satır sayısı tavanı aşarsa süzme yalnız ilk FILTRE_SATIR_EN_COK satırdadır → işaret
        tablo_filtresi = {"satir": satir_sayisi, "tum_satir": tum_satir,
                          "tavan_asildi": tum_satir > FILTRE_SATIR_EN_COK, "tavan": FILTRE_SATIR_EN_COK}

    # Grup ara toplamları: her düzey kendi GROUP BY'ı (oran/ortalama doğru hesaplanır, satır toplanmaz)
    gruplar_duzey = []
    for lv in range(len(dims)):
        keys = ", ".join(f"t.g{i}k" for i in range(lv + 1))
        labs = ", ".join(f"t.g{i}k AS g{i}k, MAX(t.g{i}l) AS g{i}l" for i in range(lv + 1))
        gruplar_duzey.append({tuple(r[f"g{i}k"] for i in range(lv + 1)): r for r in conn.execute(f"""
            SELECT {labs}, COUNT(t.iid) AS kalem, {satir_say} AS satir, {vals}
            FROM ({inner}) t GROUP BY {keys}{having}""", prm)})

    toplam = conn.execute(f"SELECT COUNT(t.iid) AS kalem, COUNT(DISTINCT t.oid) AS siparis, {vals} "
                          f"FROM ({inner}) t", prm).fetchone()

    def grup_satiri(lv, key, r) -> Dict:
        return {"tur": "grup", "seviye": lv, "boyut": dims[lv]["dim"], "anahtar": key[-1],
                "etiket": _etiket(r[f"g{lv}l"] if r[f"g{lv}l"] is not None else key[-1]),
                "degerler": _satir_degerleri(r, olculer), "n": _satir_n(r, olculer),
                "kalem": r["kalem"], "satir": r["satir"], "kur_yok": r["ky"], **_sp(r)}

    def grup_sira(lv):
        """Grupları seçili ölçüye (ya da etikete) göre sırala — satırlarla AYNI kural; boş değer sonda."""
        def k(item):
            key, r = item
            if s_idx is None:
                lab = r[f"g{lv}l"]
                return (lab is None, str(lab).casefold() if lab is not None else "")
            v = r[f"v{s_idx}"]
            return (v is None, -(v or 0) if yon == "DESC" else (v or 0))
        return k

    liste: List[Dict] = []
    if not dims:
        liste = [satir(r) for r in rows]
    else:
        # satırları grup yoluna göre kovala (SQL sırası kova içinde korunur)
        kova: Dict[tuple, List] = {}
        for r in rows:
            kova.setdefault(tuple(r[f"g{i}k"] for i in range(len(dims))), []).append(r)

        # Tur 49-Q: alt gruplar üst yola göre BİR KEZ kovalanır (eskiden her üst grup için düzeyin tamamı taranıyordu —
        # 4 ayırımda kare büyüme, canlı kopyada 1 ölçüyle ~20 sn). Kova içi sıra = sözlük sırası (eskisiyle aynı).
        alt: List[Dict[tuple, List]] = []
        for duzey in gruplar_duzey:
            kv: Dict[tuple, List] = {}
            for k, r in duzey.items():
                kv.setdefault(k[:-1], []).append((k, r))
            alt.append(kv)

        def yaz(lv, onek):
            aday = alt[lv].get(onek, [])
            for key, r in sorted(aday, key=grup_sira(lv)):
                liste.append(grup_satiri(lv, key, r))
                if lv + 1 < len(dims):
                    yaz(lv + 1, key)
                else:
                    liste.extend(satir(x) for x in kova.get(key, []))
        yaz(0, ())
    if sayfa is not None and sayfa_bilgi is None:     # gruplu / süzülmüş: tüm (sınır içi) satırlar elde → sayfa kes
        liste, sayfa_bilgi = motor_sayfala(liste, sayfa[0], sayfa[1])

    olcu_bilgi = _olcu_bilgi(olculer)
    sonuc = {
        "tanim": t,
        "taban": {"key": t["taban"], "title": taban["title"]},
        "kayit_birimi": "teklif" if teklif else "talep" if talep else "kalem",
        "sutunlar": [{"key": c[0], "title": c[1], "tur": c[3], **KS.baslik_bol(c[1])} for c in taban["cols"]],
        "gruplar": [{"dim": d["dim"], "title": d["title"], **KS.baslik_bol(d["title"])} for d in dims],
        "olculer": olcu_bilgi,
        "satirlar": liste,
        "toplam": {"degerler": _satir_degerleri(toplam, olculer), "n": _satir_n(toplam, olculer),
                   "kalem": toplam["kalem"], "siparis": toplam["siparis"], "satir": satir_sayisi,
                   "kur_yok": toplam["ky"], **_sp(toplam)},
        "para_birimleri": [] if talep else (_teklif_para_birimleri if teklif else _para_birimleri)(conn, inner, prm),
        "pivot": pivot_calistir(conn, t, pdims, flt, fprm) if pdims and tablo_filtresi is None else None,
        "karsilastirma": karsilastir(conn, t, dims) if t["karsilastirma"] and tablo_filtresi is None else None,
    }
    if sayfa is not None:
        sonuc["sayfa"] = sayfa_bilgi
    yetki_disi = _yetki_disi_suzgec(alanlar)
    sonuc["yetki_uyarilari"] = [yetki_disi_notu(yetki_disi)] if yetki_disi else []
    if teklif:
        sonuc["toplam"]["siparis"] = None          # teklif tabanında sipariş sayılmaz (0 değil)
        dayanak = _teklif_dayanak(conn, inner, prm)
        if not dayanak["gorunur_teklif"]:
            # görünür kapsamda hiç teklif kaydı yok: dökümü yüklenmemiş olabilir → sayılar "veri yok", 0 değil
            sonuc["toplam"].update(degerler={k: None for k in olculer}, n={k: None for k in olculer})
            sonuc["veri_yok"] = TEKLIF_DOKUMU_YOK
    elif talep:
        sonuc["toplam"]["siparis"] = None          # talep tabanında sipariş sayılmaz (0 değil)
        dayanak = _talep_dayanak(conn, inner, prm)
    else:
        # kalemsiz sipariş sayacı sipariş düzeyinde (`oi` dış sorguda yok): aynı süzgeç, kalem kapsamı olmadan
        sflt, sprm, _ = _filtre(conn, t, kalem=None)
        dayanak = _dayanak(conn, inner, prm, sflt, sprm)
    sonuc["dayanak"] = {
        **dayanak,
        # Tur 51-A: gösterilen = sınır içindeki TÜM satırlar (ekran sayfa sayfa gezer); kesilen = yalnız kullanıcının
        # bilerek koyduğu satır sınırının dışında kalan (sayfa dışı satır "kesilmiş" sayılmaz)
        "satir": satir_sayisi, "gosterilen_satir": erisilir, "kesilen_satir": satir_sayisi - erisilir,
        "limit": t["limit"],
        "suzgec": _suzgec_ozeti(conn, t, alanlar),
        "yetki_disi_suzgec": yetki_disi,
        "kur_kurali": TEKLIF_KUR_KURALI if teklif else None if talep else KUR_KURALI,
        "toplanabilir": {k: olcu_tanimi(k)["additive"] for k in olculer},
        "bos_deger": "veri yok (0 değil)",
        "yetki": YETKI_NOTU,
        "tablo_filtresi": tablo_filtresi,
    }
    if not teklif and any(k in MIKTAR_OLCULER for k in olculer):        # Tur 41 B (EK)
        _olcu_birimleri_ekle(conn, sonuc, inner, prm, len(dims), [k for k in olculer if k in MIKTAR_OLCULER])
    if not talep and any(k in TEKLIF_FIYAT_TUM for k in olculer):          # Tur 43 T2 (EK): birim + neden etiketi
        _teklif_fiyat_etiketleri(conn, sonuc, inner, prm, len(dims), [k for k in olculer if k in TEKLIF_FIYAT_TUM],
                                 teklif)
    return sonuc


def _olcu_birimleri_ekle(conn, sonuc: Dict, inner: str, prm: List, ndim: int, olculer: List[str]) -> None:
    """Tur 41 B: miktar ölçülerinin satır/grup/Toplam başına birimi, para birimi ve boşsa nedeni —
    `olcu_birimleri[olcu] = {birim, para_birimi, neden}`. Değer SQL'de (MIKTAR_OLCULER); burada yalnız etiket.
    Aynı iç sorgu ve aynı gruplama (ara toplam, tablo filtresi daraltması dahil)."""
    d = ("COUNT(t.iid) AS ak, COUNT(CASE WHEN t.iid IS NOT NULL AND t.mub = '' THEN 1 END) AS bs, "
         "COUNT(DISTINCT CASE WHEN t.iid IS NOT NULL THEN t.mub END) AS bn, "
         "MAX(CASE WHEN t.iid IS NOT NULL THEN t.mub END) AS b, "
         "COUNT(CASE WHEN t.iid IS NOT NULL AND NOT COALESCE(t.mq, 0) > 0 THEN 1 END) AS ms, "
         "COUNT(DISTINCT CASE WHEN t.iid IS NOT NULL THEN t.pb END) AS pn, "
         "MAX(CASE WHEN t.iid IS NOT NULL THEN t.pb END) AS p, "
         "COUNT(CASE WHEN t.iid IS NOT NULL AND t.mq > 0 AND t.mup > 0 THEN 1 END) AS fm")

    def etiket(r) -> Dict:
        out = {}
        for k in olculer:
            neden = "kalem_yok" if not r["ak"] else birim_nedeni(bool(r["bs"]), r["bn"])   # TEK birim kuralı
            if neden is None and k == "miktar" and r["ms"]:
                neden = "miktar_yok"
            if neden is None and k == "ort_birim_fiyat":
                neden = "para_birimi_karisik" if r["pn"] > 1 else ("fiyat_miktar_yok" if not r["fm"] else None)
            out[k] = {"birim": r["b"] if neden is None else None,
                      "para_birimi": r["p"] if (neden is None and k == "ort_birim_fiyat") else None, "neden": neden}
        return out

    gk = [f"t.g{i}k" for i in range(ndim)]
    ek = "".join(", " + g for g in gk)
    satir = {tuple(r)[:ndim + 1]: etiket(r) for r in conn.execute(
        f"SELECT t.bk{ek}, {d} FROM ({inner}) t GROUP BY t.bk{ek}", prm)}
    duzey = [{tuple(r)[:lv + 1]: etiket(r) for r in conn.execute(
        f"SELECT {', '.join(gk[:lv + 1])}, {d} FROM ({inner}) t GROUP BY {', '.join(gk[:lv + 1])}", prm)}
        for lv in range(ndim)]
    yol: List = []
    for x in sonuc["satirlar"]:
        if x["tur"] == "grup":
            yol = yol[:x["seviye"]] + [x["anahtar"]]
            x["olcu_birimleri"] = duzey[x["seviye"]].get(tuple(yol))
        else:
            x["olcu_birimleri"] = satir.get((x["anahtar"], *yol))
    sonuc["toplam"]["olcu_birimleri"] = etiket(conn.execute(f"SELECT {d} FROM ({inner}) t", prm).fetchone())
    sonuc["dayanak"]["miktar_nedenleri"] = MIKTAR_NEDENLERI


def _olcu_bilgi(olculer: List[str]) -> List[Dict]:
    return [{"key": k, "title": olcu_tanimi(k)["title"], "additive": olcu_tanimi(k)["additive"],
             "bicim": olcu_bicimi(k), **olcu_basligi(k)} for k in olculer]


TEKLIF_DOKUMU_YOK = "görünür kapsamda teklif kaydı yok — teklif dökümü yüklenmemiş olabilir (0 teklif sayılmaz)"


def firma_etiketi(code, name, firma_id) -> str:
    """Firma süzgeci metni — web FilterBar.parseCompanies çip metniyle AYNI biçim: "KOD — Ad" (kod yoksa ad)."""
    ad = name or f"Firma #{firma_id}"
    return f"{code} — {ad}" if code else ad


def _suzgec_ozeti(conn, t: Dict, alanlar=()) -> Dict:
    """B4: dayanak/Excel süzgeç özeti kimlik değil AD taşır — firma çip metni; kimlik alanı (tedarikçi, kategori)
    süzgeç çubuğunun çip yardımcısıyla (filters._kimlik_adlari, aynı etiket sorgusu)."""
    from app.routers.filters import _kimlik_adlari      # döngüsel içe aktarmayı önler (router → servis)
    out = {}
    fid = t["suzgec"]["firma"]
    if fid:
        r = conn.execute("SELECT code, name FROM companies WHERE id = ?", (fid,)).fetchone()
        out["firma"] = firma_etiketi(r["code"], r["name"], fid) if r else f"Firma #{fid}"
    if t["suzgec"]["yil"]:
        out["yil"] = t["suzgec"]["yil"]
    if t["donem"]:
        g = lambda v: f"{v[8:10]}.{v[5:7]}.{v[0:4]}"      # noqa: E731 — Tur 39: GG.AA.YYYY (ISO doğrulanmış, _aralik)
        out["dönem"] = f"{g(t['donem']['bas'])}–{g(t['donem']['bit'])}"
    for s in alanlar:
        oz = alan_suzgec_ozeti([s], conn)     # Tur 77 P8: tesis etiketle, çıplak kimlikle değil (özetin kendisi çevirir)
        if s.alan != "tesis" and kimlik_alani_mi(s.alan) and s.degerler:
            kimlikler = [int(v) for v in s.degerler if str(v).isdigit()]
            adlar = _kimlik_adlari(conn, s.alan, kimlikler)
            oz = alan_suzgec_ozeti([replace(s, degerler=tuple(adlar.get(int(v), v) if str(v).isdigit() else v
                                                              for v in s.degerler))], conn)
        out.update(oz)
    return out


def _teklif_kapsam_disi(conn, t: Dict, taban: Dict, dims: List[Dict], kd: Dict, birim: str = "teklif") -> Dict:
    """Sütun kuralı altında teklif tabanı: hiçbir sayı yok (None) + açık `kapsam_disi` durumu. Boş satır listesi
    "teklif yok" demek DEĞİLDİR — ekran ve Excel bunu nedeniyle söyler."""
    bos = {k: None for k in t["olculer"]}
    return {
        "tanim": t, "taban": {"key": t["taban"], "title": taban["title"]}, "kayit_birimi": birim,
        "sutunlar": [{"key": c[0], "title": c[1], "tur": c[3], **KS.baslik_bol(c[1])} for c in taban["cols"]],
        "gruplar": [{"dim": d["dim"], "title": d["title"], **KS.baslik_bol(d["title"])} for d in dims],
        "olculer": _olcu_bilgi(t["olculer"]), "satirlar": [],
        "toplam": {"degerler": bos, "n": dict(bos), "kalem": None, "siparis": None, "satir": None, "kur_yok": None},
        "para_birimleri": None, "pivot": None, "karsilastirma": None, "kapsam_disi": kd,
        "dayanak": {"kapsam_disi": kd, "kalem": None, "siparis": None, "satir": None, "gosterilen_satir": 0,
                    "kesilen_satir": None, "limit": t.get("limit"), "suzgec": _suzgec_ozeti(conn, t),
                    "supheli_teklif": None, "belirsiz_teklif": None, "suphe_kurali": TEKLIF_SUPHE_KURALI,
                    "kur_kurali": TEKLIF_KUR_KURALI, "toplanabilir": {k: olcu_tanimi(k)["additive"] for k in t["olculer"]},
                    "bos_deger": "veri yok (0 değil)", "yetki": YETKI_NOTU},
    }


def pivot_calistir(conn, t: Dict, pdims, flt: str, fprm: List) -> Dict:
    """Satır × sütun × değer. Hücre, satır/sütun ve genel toplam AYRI GROUP BY'larla (oran/ortalama doğru);
    para birimi başına toplam + TL (kur yok hariç, sayılır)."""
    p = t["pivot"]
    d1, d2 = pdims
    inner, iprm = _ic_sorgu([d1, d2], TABANLAR["kalem"], flt)
    prm = iprm + fprm
    m = _m(p["deger"], "t")
    v = f"{m['sql']} AS v, {m['n']} AS n, COUNT(t.iid) AS kalem"
    sutunlar = conn.execute(f"""SELECT t.g1k AS k, MAX(t.g1l) AS l, {v} FROM ({inner}) t GROUP BY t.g1k
                               ORDER BY t.g1k IS NULL, t.g1k""", prm).fetchall()
    # Tur 42 (madde 2, Mesaj 31 "çapraz tablo kesildi"): PIVOT_SUTUN_EN_COK'u aşan sütun REDDEDİLMEZ — ilk N sütun
    # (anahtar sırası) gösterilir, kalanı `kesilen_sutun` ile söylenir; satır/sütun/genel toplamlar TÜMÜNDEN (kesilen
    # sütunlar dahil), sessiz kesilme yok.
    tum_sutun = len(sutunlar)
    sutunlar = sutunlar[:PIVOT_SUTUN_EN_COK]
    satirlar = conn.execute(f"""SELECT t.g0k AS k, MAX(t.g0l) AS l, {v} FROM ({inner}) t GROUP BY t.g0k
                               ORDER BY v IS NULL, v DESC, t.g0k""", prm).fetchall()
    hucre = {(r["a"], r["b"]): r for r in conn.execute(f"""
        SELECT t.g0k AS a, t.g1k AS b, {v} FROM ({inner}) t GROUP BY t.g0k, t.g1k""", prm)}
    genel = conn.execute(f"SELECT {v} FROM ({inner}) t", prm).fetchone()
    gorunen = satirlar[:PIVOT_SATIR_EN_COK]
    return {
        "satir": {"dim": d1["dim"], "title": d1["title"]},
        "sutun": {"dim": d2["dim"], "title": d2["title"]},
        "deger": {"key": p["deger"], "title": _BD_MEASURES[p["deger"]]["title"],
                  "additive": _BD_MEASURES[p["deger"]]["additive"], "bicim": OLCU_BICIM[p["deger"]]},
        "sutunlar": [{"anahtar": c["k"], "etiket": _etiket(c["l"] if c["l"] is not None else c["k"]),
                      "toplam": c["v"], "n": c["n"]} for c in sutunlar],
        "satirlar": [{"anahtar": r["k"], "etiket": _etiket(r["l"] if r["l"] is not None else r["k"]),
                      "toplam": r["v"], "n": r["n"],
                      "hucreler": [(lambda h: None if h is None else h["v"])(hucre.get((r["k"], c["k"])))
                                   for c in sutunlar]} for r in gorunen],
        "kesilen_satir": len(satirlar) - len(gorunen),
        # Tur 60-D (BORC B4): satır tavanı kalır (çapraz tablo Excel'e aktarılmaz; hücre sayısı satır × ≤60 sütun) —
        # ekran "ilk N / toplam M satır" der (sessiz kesme yok); toplamlar tümünden
        "satir_toplam": len(satirlar), "satir_siniri": PIVOT_SATIR_EN_COK,
        "kesilen_sutun": tum_sutun - len(sutunlar), "sutun_siniri": PIVOT_SUTUN_EN_COK,
        "toplam": genel["v"], "n": genel["n"], "kalem": genel["kalem"],
        "para_birimleri": _para_birimleri(conn, inner, prm),
    }


def karsilastir(conn, t: Dict, dims: List[Dict]) -> Dict:
    """Ç1 / Ç2 tarih aralığı karşılaştırması (yalnız rapor motorunda). Boyut: ilk grup (yoksa taban anahtarı).
    X1/X2: Ç1 ya da Ç2'de hiç kalem yoksa fark ÇİZİLMEZ (None) ve kilit nedeni döner; satırda bir taraf veri
    yoksa o satırın farkı None ("veri yok", 0 değil)."""
    k = t["karsilastirma"]
    m = _m(k["olcu"], "t")
    taban = TABANLAR[t["taban"]]
    # İç sorgu ana raporla TEK yerden (_ic_sorgu; eskiden kopya SELECT): boyut varsa ilk grup (g0k/g0l), yoksa taban
    # anahtarı + ilk taban sütunu (bk/c0). B2: sipariş/kalem tabanında iptal dışı kalemi olmayan satır listelenmez.
    if dims:
        gk, gl, baslik = "t.g0k", "t.g0l", dims[0]["title"]
    else:
        gk, gl, baslik = "t.bk", "t.c0", taban["title"]
    having = " HAVING COUNT(t.iid) > 0" if taban.get("iptal_disi") else ""
    taraf = {}
    for ad in ("c1", "c2"):
        # Tur 41 (Mesaj 31 karar 8): her dönem KENDİ aralığıyla — rapor dönemi (`donem`) karşılaştırmayla kesişmez
        # (sihirbaz "Bu dönem"i rapor dönemi yapar; önceki dönem onun dışındadır, kesişirse hep boş çıkardı)
        flt, fprm, _ = _filtre(conn, {**t, "donem": None}, k[ad])
        inner, iprm = _ic_sorgu(dims[:1], taban, flt)
        prm = iprm + fprm
        satirlar = {r["k"]: r for r in conn.execute(f"""SELECT {gk} AS k, MAX({gl}) AS l, {m['sql']} AS v,
            {m['n']} AS n, COUNT(t.iid) AS kalem FROM ({inner}) t GROUP BY {gk}{having}""", prm)}
        genel = conn.execute(f"SELECT {m['sql']} AS v, {m['n']} AS n, COUNT(t.iid) AS kalem, "
                             f"{_cnt('t.no_rate = 1')} AS kur_yok FROM ({inner}) t", prm).fetchone()
        taraf[ad] = (satirlar, genel)
    (s1, g1), (s2, g2) = taraf["c1"], taraf["c2"]
    kilit = None
    if not g1["kalem"] or not g2["kalem"]:
        kilit = f"{'Ç1' if not g1['kalem'] else 'Ç2'} döneminde veri yok — fark çizilmez"

    def fark(a, b):
        if kilit or a is None or b is None:
            return None, None
        return b - a, (None if a == 0 else (b - a) * 100.0 / abs(a))

    anahtarlar = list(dict.fromkeys(list(s1) + list(s2)))
    out = []
    for key in anahtarlar:
        r1, r2 = s1.get(key), s2.get(key)
        a, b = (r1["v"] if r1 else None), (r2["v"] if r2 else None)
        lab = (r1 or r2)["l"]
        f, pct = fark(a, b)
        out.append({"anahtar": key, "etiket": _etiket(lab if lab is not None else key), "c1": a, "c2": b,
                    "fark": f, "degisim_pct": pct,
                    # Tur 40: satırın dönemdeki kalem sayısı (None = o dönemde satırı yok) — ölçü değeri kur yok yüzünden
                    # boşken "o dönemde kaydı yok" ile karışmasın (hazır rapor "ilk kez çalışılan tedarikçi")
                    "kalem_c1": r1["kalem"] if r1 else None, "kalem_c2": r2["kalem"] if r2 else None})
    out.sort(key=lambda x: (x["c2"] is None and x["c1"] is None, -(x["c2"] or 0), -(x["c1"] or 0)))
    f, pct = fark(g1["v"], g2["v"])
    return {"boyut": baslik, "olcu": {"key": k["olcu"], "title": _BD_MEASURES[k["olcu"]]["title"],
                                      "bicim": OLCU_BICIM[k["olcu"]]},
            "c1": k["c1"], "c2": k["c2"], "kilit": kilit, "satirlar": out,
            "toplam": {"c1": g1["v"], "c2": g2["v"], "fark": f, "degisim_pct": pct,
                       "kalem_c1": g1["kalem"], "kalem_c2": g2["kalem"],
                       # dönem başına dayanak: ölçünün hesaplandığı kayıt + TL toplamından hariç kur yok kalem
                       "n_c1": g1["n"], "n_c2": g2["n"], "kur_yok_c1": g1["kur_yok"], "kur_yok_c2": g2["kur_yok"]},
            "toplanabilir": _BD_MEASURES[k["olcu"]]["additive"]}


# ─── Tur 41 A: TEKLİF ÖLÇÜLERİ (sipariş tabanları; kalem düzeyinde hesaplanır) — yalnız EK ─────────────────────────────
# Değerler kalem başına Python'da hesaplanır (tasarruf.diger_teklif_alanlari: seçilen HARİÇ diğer teklif ortalaması,
# ortalamaya göre tasarruf, diğer tekliflerin vadesi; sipariş vadesi icgoru.vade_gun) ve iç sorguya kalem kimliğiyle
# bağlantıya özel geçici tablodan bağlanır (değerler TEK JSON parametresiyle yüklenir; SQL'e değer gömülmez). Kalem
# değeri kapsamdan bağımsızdır (aday teklif seti firma + ürün + talep bağıyla belirlenir) — hangi kalemin toplanacağını
# motorun kendi süzgeci seçer. İptal kalem haritada YOK (değeri NULL): hiçbir ölçüye girmez. Pencere (olası teklif) eşleşmesi değer üretmez.
# Mevcut satırlar DEĞİŞMEZ (Tur 41 KAPI: A ve B aynı dosyaya paralel ek yapar): beyaz liste modül adı `_BD_MEASURES`
# genişletilir (analytics'in kendi sözlüğü ve Keşfet ucu değişmez); iç sorgu ve çalıştırma aşağıdaki sarmalayıcılarla.
import contextvars as _cv                         # noqa: E402
from app.services.analytics import tasarruf as _Ts   # noqa: E402
from app.services.analytics import donem_ozeti as _DO   # noqa: E402  (O42: düşük güven kuralı TEK yerden)

KALEM_TEKLIF_OLCULER: Dict[str, Dict] = {
    # tek ürün + ölçü birimi + para biriminde miktar ağırlıklı; satır/grup birden çok ürün/birim/para birimi karıştırıyorsa
    # boş (farklı birim/para birimi fiyatı ortalanmaz) — n kıyaslanan kalem
    "diger_teklif_fiyat": {"title": "Diğer teklif ort. birim fiyat (seçilen hariç; tek ürün/birim/para birimi)",
                           "sql": "(CASE WHEN COUNT(DISTINCT {a}.tk_grup) = 1 THEN SUM({a}.tk_diger * {a}.tk_miktar) "
                                  "/ SUM(CASE WHEN {a}.tk_diger IS NOT NULL THEN {a}.tk_miktar END) END)",
                           "n": "COUNT({a}.tk_diger)", "additive": False},
    # O42: düşük güvenli kalem (_DO.dusuk_guvenli — dönem özeti başlığıyla aynı kural) toplama girmez, ayrı ölçüde sayılır
    "ortalama_tasarruf": {"title": "Ortalamaya göre tasarruf (TRY, kur çevrimli; eksi = pahalı; düşük güvenli hariç)",
                          "sql": "SUM({a}.tk_tasarruf)", "n": "COUNT({a}.tk_tasarruf)", "additive": True},
    "ortalama_tasarruf_dusuk_guven": {"title": "Düşük güvenli tasarruf (TRY, kur çevrimli; toplam tasarrufa girmez)",
                                      "sql": "SUM({a}.tk_tasarruf_dg)", "n": "COUNT({a}.tk_tasarruf_dg)",
                                      "additive": True},
    "teklif_ort_vade": {"title": "Diğer teklif ort. vade (gün)", "sql": "AVG({a}.tk_vade)", "n": "COUNT({a}.tk_vade)",
                        "additive": False},
    "siparis_vadesi": {"title": "Sipariş vadesi (gün, kalem ortalaması)", "sql": "AVG({a}.sp_vade)",
                       "n": "COUNT({a}.sp_vade)", "additive": False},
}
_BD_MEASURES = {**_BD_MEASURES, **KALEM_TEKLIF_OLCULER}
OLCU_BICIM.update({"diger_teklif_fiyat": "sayi", "ortalama_tasarruf": "para", "teklif_ort_vade": "vade",
                   "siparis_vadesi": "vade", "ortalama_tasarruf_dusuk_guven": "para"})   # Tur 43: vade 0 = "Peşin"
TEKLIF_OLCU_KURALI = "diğer teklif / ortalamaya göre tasarruf: " + _Ts.ORTALAMA_TASARRUF_KURALI + " · vade: " + I.VADE_KURALI

_KALEM_TEKLIF = _cv.ContextVar("rapor_motoru_kalem_teklif", default=False)


def kalem_teklif_haritasi(conn) -> str:
    """Kalem kimliği → [diğer fiyat, miktar, ürün|birim|para birimi, tasarruf TL, diğer vade, sipariş vadesi,
    düşük güvenli tasarruf TL] (JSON). O42: tasarruf TL'si kalem düşük güvenliyse (_DO.dusuk_guvenli) 4. değil 7. yerde.
    Gölge görünümlü bağlantı (isteğin yetkisi); önbellek anahtarı veri sürümü + yetki (icgoru.onbellekli)."""
    from app.services.analytics import metrikler as Mt

    def hesap():
        tk = {k["item_id"]: k for k in _Ts.tasarruf(conn)["items"]}
        es = Mt.birim_eslemesi(conn)       # M42: grup anahtarı TEK birim kuralıyla (eş birimler kanonik birime)
        out = []
        for r in conn.execute(f"""SELECT oi.id AS id, po.payment_terms AS pt FROM order_items oi
                                  JOIN purchase_orders po ON po.id = oi.order_id WHERE {IPTAL_DISI}"""):
            k = tk.get(r["id"]) or {}
            d = k.get("diger_fiyat")
            grup = f"{k['product_id']}|{Mt.birim(k['unit'], es)}|{k['currency']}" if d is not None else None
            sv = I.vade_gun(r["pt"])
            ts = k.get("ort_tasarruf_try")
            if d is None and ts is None and k.get("diger_vade") is None and sv is None:
                continue
            dg = _DO.dusuk_guvenli(k)
            out.append([r["id"], d, k.get("quantity") if d is not None else None, grup, None if dg else ts,
                        k.get("diger_vade"), sv, ts if dg else None])
        return json.dumps(out, separators=(",", ":"))
    return I.onbellekli("motor_kalem_teklif", I.suzgec_anahtari(None, None), hesap, kopya=lambda x: x)


_ic_sorgu_ham = _ic_sorgu
# Bağlantıya özel GEÇİCİ (temp) tablo — kalıcı şema değil, bağlantı kapanınca yok olur; gölge görünümler gibi temp
# şemadadır. JSON'u iç sorguda doğrudan birleştirmek (json_each/CTE) indekssiz döngüye düştü: canlı kopyada 23 sn → bu
# yolla birincil anahtar araması.
_TK_TABLO = "temp._t42_kalem_teklif"


def _tk_tablo_doldur(conn, harita: str) -> None:
    # O42: tablo adı yeni (u sütunu) — aynı bağlantıda eski 7 sütunlu tablo kalmışsa IF NOT EXISTS onu kullanmasın
    conn.execute(f"CREATE TEMP TABLE IF NOT EXISTS _t42_kalem_teklif (k INTEGER PRIMARY KEY, d REAL, m REAL, g TEXT, "
                 f"t REAL, v REAL, s REAL, u REAL)")
    conn.execute(f"DELETE FROM {_TK_TABLO}")
    conn.execute(f"""INSERT INTO {_TK_TABLO}(k, d, m, g, t, v, s, u) SELECT json_extract(value, '$[0]'),
                     json_extract(value, '$[1]'), json_extract(value, '$[2]'), json_extract(value, '$[3]'),
                     json_extract(value, '$[4]'), json_extract(value, '$[5]'), json_extract(value, '$[6]'),
                     json_extract(value, '$[7]') FROM json_each(?)""", [harita])


def _ic_sorgu(dims: List[Dict], taban: Dict, flt: str) -> Tuple[str, List]:      # noqa: F811 (EK sarmalayıcı)
    """Teklif ölçüsü istenmişse iç sorguya kalem başına teklif değerleri (tk_*, sp_vade) eklenir (yeni parametre YOK —
    çağıranların `iprm + fprm` sırası aynı)."""
    inner, iprm = _ic_sorgu_ham(dims, taban, flt)
    if not _KALEM_TEKLIF.get():
        return inner, iprm
    return (f"""SELECT z.*, tk.d AS tk_diger, tk.m AS tk_miktar, tk.g AS tk_grup, tk.t AS tk_tasarruf,
                       tk.v AS tk_vade, tk.s AS sp_vade, tk.u AS tk_tasarruf_dg
                FROM ({inner}) z LEFT JOIN {_TK_TABLO} tk ON tk.k = z.id""", iprm)


_calistir_ham = calistir


def calistir(conn, t: Dict, acik, satir_suz: Optional[Callable[[List[Dict]], List[Dict]]] = None,  # noqa: F811
             sayfa: Optional[Tuple[int, int]] = None) -> Dict:
    """EK sarmalayıcı: tanım teklif ölçüsü (ölçü, pivot değeri ya da karşılaştırma ölçüsü) kullanıyorsa kalem haritası
    bu çağrı boyunca iç sorguya bağlanır; kullanmıyorsa hiçbir ek hesap/sorgu yok (eski yol birebir)."""
    kullanilan = set(t.get("olculer") or []) | {(t.get("pivot") or {}).get("deger"),
                                                 (t.get("karsilastirma") or {}).get("olcu")}
    if t.get("taban") == "teklif" or not (kullanilan & set(KALEM_TEKLIF_OLCULER)):
        return _calistir_ham(conn, t, acik, satir_suz, sayfa)
    _tk_tablo_doldur(conn, kalem_teklif_haritasi(conn))
    jeton = _KALEM_TEKLIF.set(True)
    try:
        out = _calistir_ham(conn, t, acik, satir_suz, sayfa)
    finally:
        _KALEM_TEKLIF.reset(jeton)
        conn.execute(f"DELETE FROM {_TK_TABLO}")
    out.setdefault("dayanak", {})["teklif_olcu_kurali"] = TEKLIF_OLCU_KURALI
    if kullanilan & {"ortalama_tasarruf", "ortalama_tasarruf_dusuk_guven"}:
        out["dayanak"]["dusuk_guven_notu"] = _DO.DUSUK_GUVEN_NOTU     # O42: dönem özeti Dayanak'ıyla aynı gerekçe
    return out


# ─── Tur 43 T2: TEKLİF BİRİM FİYATI — kalem tabanları (sipariş/kalem/ürün/tedarikçi/firma) + ortak yardımcılar (EK) ─────
# Kalemin teklif kümesi = kalemin FİRMASI + ÜRÜNÜNDEKİ, raporun döneminde (yıl ya da tarih aralığı → TEKLİF tarihi)
# görünür (yetki + sütun kuralı) teklifler; kullanılabilir teklif teklif tabanıyla AYNI kural (teklif_fiyat_kumesi).
# Değer (firma, ürün) çifti başına Python'da (teklif_fiyat_ozeti — hazır raporlar da bunu çağırır) hesaplanır ve iç sorguya
# bağlantıya özel GEÇİCİ tablodan bağlanır (kalıcı şema değil). Teklifler firmaya özgüdür: satır/grup birden çok çift
# (firma ya da ürün) taşıyorsa değer YOK + neden — aynı teklif iki kalemde iki kez sayılmaz (çift tektir). İptal kalem
# çifte katılmaz. Karşılaştırma (Ç1/Ç2) ve pivotta yok (dönem tanımın dönemidir). Teklif ekranı kapalıysa taban kapısı.
import statistics as _st                       # noqa: E402

TEKLIF_FIYAT_NEDENLERI = {
    "teklif_yok": "bu dönemde teklif yok",
    "teklif_birim_yok": "birimi bilinmeyen teklif var",
    "urun_karisik": "birden çok ürün — teklif fiyatı karşılaştırılmaz",
    "firma_karisik": "birden çok firma — teklifler firmaya özgüdür, birlikte verilmez",
    "teklif_verisi_yok": "görünür teklif kaydı yok — teklif dökümü yüklenmemiş olabilir",
    "teklif_gizli": "teklif kayıtları veri yetkinizle görünmüyor",
    "evrak_disi": "evrak tipi teklif analizine girmiyor (Ayarlar › Teklif evrakı)",   # 45-E2 S6
}
MIKTAR_NEDENLERI.update(TEKLIF_FIYAT_NEDENLERI)
TEKLIF_FIYAT_KURALI = ("teklif birim fiyatı: teklifin kendi fiyatı, kendi para biriminde (kur çevrilmez); yalnız tek ürün "
                       "+ tek birim (birim eşlemesi sonrası) + tek para biriminde verilir, karışırsa ya da birimi boş "
                       "teklif varsa veri yok + neden; fiyatı/miktarı boş ve 10× şüpheli/belirsiz teklif girmez. Sipariş "
                       "ve kalem raporlarında: kalemin firması + ürünündeki, seçili dönemdeki (teklif tarihi) teklifler; "
                       "satırda birden çok firma ya da ürün varsa verilmez.")

_KF_C = "CASE WHEN {a}.iid IS NOT NULL THEN {a}.tf_cift END"
_KF_TEK = "COUNT(DISTINCT " + _KF_C + ") = 1"


def _kf(sutun: str) -> str:
    return "(CASE WHEN " + _KF_TEK + " THEN MAX(CASE WHEN {a}.iid IS NOT NULL THEN {a}." + sutun + " END) END)"


KALEM_FIYAT_OLCULER: Dict[str, Dict] = {
    "kalem_teklif_en_dusuk": {"title": "En düşük teklif birim fiyatı", "sql": _kf("tf_mn"), "n": _kf("tf_n"),
                              "additive": False},
    "kalem_teklif_ort": {"title": "Ortalama teklif birim fiyatı", "sql": _kf("tf_ort"), "n": _kf("tf_n"),
                         "additive": False},
    "kalem_teklif_medyan": {"title": "Medyan teklif birim fiyatı", "sql": _kf("tf_med"), "n": _kf("tf_n"),
                            "additive": False},
    "kalem_teklif_veren": {"title": "Teklif veren tedarikçi sayısı", "sql": _kf("tf_ted"), "n": _kf("tf_n"),
                           "additive": False},
}
_BD_MEASURES = {**_BD_MEASURES, **KALEM_FIYAT_OLCULER}
OLCU_BICIM.update({"kalem_teklif_en_dusuk": "birim_fiyat", "kalem_teklif_ort": "birim_fiyat",
                   "kalem_teklif_medyan": "birim_fiyat", "kalem_teklif_veren": "sayi"})
TEKLIF_FIYAT_TUM = frozenset(TEKLIF_FIYAT_OLCULER) | frozenset(KALEM_FIYAT_OLCULER)
KALEM_FIYAT_KISIT = "Teklif fiyatı karşılaştırmada ve çapraz tabloda yok (dönem raporun dönemidir)"


def teklif_fiyat_kumesi(conn, firma: Optional[int], yil: Optional[int], donem: Optional[Dict],
                        alanlar=None) -> List[Dict]:
    """Görünür teklifler (gölge görünüm + po_filter `q`: firma yetkisi ve sütun kuralı) — firma + yıl + dönem (teklif
    tarihi). Her teklif: id, firma, ürün, tedarikçi, fiyat, birim (TEK birim kuralı, eşleme sonrası), para birimi,
    `kullanilir` (teklif tabanı ölçüleriyle aynı kural: fiyat/miktar > 0, ürün dolu, 10× şüpheli/belirsiz değil)."""
    flt, prm = po_filter(None, firma, alias="q", **({} if alanlar is None else {"alanlar": alanlar}))
    if yil:
        flt += " AND strftime('%Y', q.quote_date) = ?"
        prm.append(str(yil))
    if donem:
        flt += " AND date(q.quote_date) BETWEEN ? AND ?"
        prm += [donem["bas"], donem["bit"]]
    sup, bel = teklif_supheli(conn, firma)
    haric = set(sup) | set(bel)
    out = []
    for r in conn.execute(f"""SELECT q.id AS id, q.company_id AS firma, q.product_id AS urun, q.supplier_id AS tedarikci,
                                     q.price AS fiyat, q.quantity AS miktar, {birim_sql('q')} AS birim, {_Q_PB} AS pb
                              FROM quotes q WHERE 1=1 {flt}""", prm):
        x = dict(r)
        x["kullanilir"] = bool((x["fiyat"] or 0) > 0 and (x["miktar"] or 0) > 0 and x["urun"] is not None
                               and x["id"] not in haric)
        out.append(x)
    return out


def teklif_fiyat_ozeti(teklifler: List[Dict]) -> Dict:
    """Teklif kümesinin fiyat özeti: en düşük / ortalama (basit) / medyan, n (kullanılan teklif), tedarikçi (dönemde
    teklif veren — kümenin TÜM teklifleri), birim, para birimi, neden. Karışırsa değerler None + neden (0 değil)."""
    kul = [q for q in teklifler if q["kullanilir"]]
    ted = len({q["tedarikci"] for q in teklifler if q["tedarikci"] is not None})
    birimler = {q["birim"] for q in kul}
    pbler = {q["pb"] for q in kul}
    neden = ("teklif_yok" if not kul else "urun_karisik" if len({q["urun"] for q in kul}) > 1
             else "teklif_birim_yok" if "" in birimler else "birim_karisik" if len(birimler) > 1
             else "para_birimi_karisik" if len(pbler) > 1 else None)
    f = [q["fiyat"] for q in kul]
    tamam = neden is None
    return {"en_dusuk": min(f) if tamam else None, "ort": sum(f) / len(f) if tamam else None,
            "medyan": _st.median(f) if tamam else None, "n": len(kul), "tedarikci": ted,
            "birim": next(iter(birimler)) if tamam else None, "para_birimi": next(iter(pbler)) if tamam else None,
            "neden": neden}


_KALEM_FIYAT = _cv.ContextVar("rapor_motoru_kalem_fiyat", default=False)
_TF_TABLO = "temp._t43_teklif_fiyat"
# 45-E2 S6: kalem satırına teklif fiyatı yalnız Ayarlar'daki teklif evrakı tiplerinde bağlanır (tasarruf.teklif_evrak_*).
# Kodlar bu çağrı için geçici tabloda (iç sorguya yeni parametre girmez); tablo boş = kısıt yok ("[]").
_TE_TABLO = "temp._t45_teklif_evrak"
_TE_IC = (f"(NOT EXISTS (SELECT 1 FROM {_TE_TABLO}) OR UPPER(TRIM(COALESCE(fp.order_type, ''), {_BOSLUK_SQL})) "
          f"IN (SELECT kod FROM {_TE_TABLO}))")


def _tf_tablo_doldur(conn, t: Dict) -> None:
    """(firma, ürün) çifti başına teklif fiyat özeti → geçici tablo. Teklif verisi gizli/yoksa değerler None + neden."""
    kd = kapsam_disi_durumu("teklif")
    genel = "teklif_gizli" if kd else (None if conn.execute("SELECT 1 FROM quotes LIMIT 1").fetchone()
                                       else "teklif_verisi_yok")
    grup: Dict[tuple, List] = {}
    if genel is None:
        for q in teklif_fiyat_kumesi(conn, t["suzgec"]["firma"], t["suzgec"]["yil"], t["donem"], _teklif_alanlari(conn, t)):
            grup.setdefault((q["firma"], q["urun"]), []).append(q)
    satirlar = []
    for r in conn.execute("""SELECT DISTINCT po.company_id AS c, oi.product_id AS p FROM order_items oi
                             JOIN purchase_orders po ON po.id = oi.order_id WHERE oi.product_id IS NOT NULL"""):
        if genel:
            satirlar.append([r["c"], r["p"], None, None, None, None, None, None, None, genel])
            continue
        o = teklif_fiyat_ozeti(grup.get((r["c"], r["p"]), []))
        satirlar.append([r["c"], r["p"], o["en_dusuk"], o["ort"], o["medyan"], o["n"], o["tedarikci"], o["birim"],
                         o["para_birimi"], o["neden"]])
    conn.execute("CREATE TEMP TABLE IF NOT EXISTS _t45_teklif_evrak (kod TEXT PRIMARY KEY)")
    conn.execute(f"DELETE FROM {_TE_TABLO}")
    conn.executemany(f"INSERT INTO {_TE_TABLO}(kod) VALUES (?)", [(k,) for k in (_Ts.teklif_evrak_tipleri(conn) or [])])
    conn.execute("CREATE TEMP TABLE IF NOT EXISTS _t43_teklif_fiyat (c INTEGER, p INTEGER, mn REAL, ort REAL, "
                 "med REAL, n INTEGER, ted INTEGER, b TEXT, pb TEXT, nd TEXT, PRIMARY KEY (c, p))")
    conn.execute(f"DELETE FROM {_TF_TABLO}")
    conn.execute(f"""INSERT INTO {_TF_TABLO}(c, p, mn, ort, med, n, ted, b, pb, nd) SELECT json_extract(value, '$[0]'),
                     json_extract(value, '$[1]'), json_extract(value, '$[2]'), json_extract(value, '$[3]'),
                     json_extract(value, '$[4]'), json_extract(value, '$[5]'), json_extract(value, '$[6]'),
                     json_extract(value, '$[7]'), json_extract(value, '$[8]'), json_extract(value, '$[9]')
                     FROM json_each(?)""", [json.dumps(satirlar)])


_ic_sorgu_t41 = _ic_sorgu


def _ic_sorgu(dims: List[Dict], taban: Dict, flt: str) -> Tuple[str, List]:      # noqa: F811 (Tur 43 T2 EK sarmalayıcı)
    """Teklif fiyat ölçüsü istenmişse kalemin (firma, ürün) çiftinin teklif özeti (tf_*) bağlanır; yeni parametre YOK."""
    inner, iprm = _ic_sorgu_t41(dims, taban, flt)
    if not _KALEM_FIYAT.get():
        return inner, iprm
    return (f"""SELECT z.*, tf.mn AS tf_mn, tf.ort AS tf_ort, tf.med AS tf_med, tf.n AS tf_n, tf.ted AS tf_ted,
                       tf.b AS tf_birim, tf.pb AS tf_pb, tf.nd AS tf_neden, fo.product_id AS tf_urun,
                       CASE WHEN fo.product_id IS NOT NULL AND tf.c IS NOT NULL
                            THEN fp.company_id || '|' || fo.product_id END AS tf_cift,
                       CASE WHEN fo.product_id IS NOT NULL AND NOT {_TE_IC} THEN 1 END AS tf_evrak_disi
                FROM ({inner}) z LEFT JOIN order_items fo ON fo.id = z.id
                LEFT JOIN purchase_orders fp ON fp.id = fo.order_id
                LEFT JOIN {_TF_TABLO} tf ON tf.c = fp.company_id AND tf.p = fo.product_id AND {_TE_IC}""", iprm)


def _teklif_fiyat_etiketleri(conn, sonuc: Dict, inner: str, prm: List, ndim: int, olculer: List[str],
                             teklif: bool) -> None:
    """Teklif fiyat ölçülerinin satır/grup/Toplam başına birimi, para birimi ve boşsa nedeni (`olcu_birimleri`; miktar
    ölçüleriyle aynı sözleşme). Aynı iç sorgu (tablo filtresi daraltması dahil), aynı gruplama."""
    if teklif:
        ak = _TF_AK.format(a="t")
        d = (f"COUNT(CASE WHEN {ak} THEN 1 END) AS fn, COUNT(DISTINCT CASE WHEN {ak} THEN t.qpid END) AS un, "
             f"COUNT(CASE WHEN {ak} AND t.qub = '' THEN 1 END) AS bs, COUNT(DISTINCT CASE WHEN {ak} THEN t.qub END) AS bn,"
             f" MAX(CASE WHEN {ak} THEN t.qub END) AS b, COUNT(DISTINCT CASE WHEN {ak} THEN t.pb END) AS pn, "
             f"MAX(CASE WHEN {ak} THEN t.pb END) AS p")

        def neden(r):
            return ("teklif_yok" if not r["fn"] else "urun_karisik" if r["un"] > 1 else "teklif_birim_yok" if r["bs"]
                    else "birim_karisik" if r["bn"] > 1 else "para_birimi_karisik" if r["pn"] > 1 else None)
    else:
        a = "CASE WHEN t.iid IS NOT NULL THEN t.{} END"
        d = (f"COUNT(t.iid) AS ak, COUNT(DISTINCT {a.format('tf_cift')}) AS cn, "
             f"COUNT(DISTINCT {a.format('tf_urun')}) AS un, MAX({a.format('tf_neden')}) AS nd, "
             f"MAX({a.format('tf_birim')}) AS b, MAX({a.format('tf_pb')}) AS p, "
             f"COUNT({a.format('tf_evrak_disi')}) AS ed")

        def neden(r):
            return ("kalem_yok" if not r["ak"] else ("evrak_disi" if r["ed"] else "teklif_yok") if not r["cn"] else
                    ("urun_karisik" if r["un"] > 1 else "firma_karisik") if r["cn"] > 1 else r["nd"])

    def etiket(r) -> Dict:
        n = neden(r)
        return {k: {"birim": r["b"] if n is None else None, "para_birimi": r["p"] if n is None else None, "neden": n}
                for k in olculer if olcu_bicimi(k) == "birim_fiyat"}

    gk = [f"t.g{i}k" for i in range(ndim)]
    ek = "".join(", " + g for g in gk)
    satir = {tuple(r)[:ndim + 1]: etiket(r) for r in conn.execute(
        f"SELECT t.bk{ek}, {d} FROM ({inner}) t GROUP BY t.bk{ek}", prm)}
    duzey = [{tuple(r)[:lv + 1]: etiket(r) for r in conn.execute(
        f"SELECT {', '.join(gk[:lv + 1])}, {d} FROM ({inner}) t GROUP BY {', '.join(gk[:lv + 1])}", prm)}
        for lv in range(ndim)]
    yol: List = []
    for x in sonuc["satirlar"]:
        if x["tur"] == "grup":
            yol = yol[:x["seviye"]] + [x["anahtar"]]
            e = duzey[x["seviye"]].get(tuple(yol))
        else:
            e = satir.get((x["anahtar"], *yol))
        x["olcu_birimleri"] = {**(x.get("olcu_birimleri") or {}), **(e or {})}
    tp = sonuc["toplam"]
    tp["olcu_birimleri"] = {**(tp.get("olcu_birimleri") or {}),
                            **etiket(conn.execute(f"SELECT {d} FROM ({inner}) t", prm).fetchone())}
    sonuc["dayanak"]["miktar_nedenleri"] = MIKTAR_NEDENLERI
    sonuc["dayanak"]["teklif_fiyat_kurali"] = TEKLIF_FIYAT_KURALI


_dogrula_t42 = dogrula


def dogrula(t) -> Dict:                         # noqa: F811 (Tur 43 T2 EK sarmalayıcı)
    """Kalem tabanı teklif fiyatı karşılaştırma ve pivotta yok (MIKTAR_KISIT gibi)."""
    d = _dogrula_t42(t)
    if (d["karsilastirma"] and d["karsilastirma"]["olcu"] in KALEM_FIYAT_OLCULER) or \
            (d["pivot"] and d["pivot"]["deger"] in KALEM_FIYAT_OLCULER):
        _hata(KALEM_FIYAT_KISIT)
    return d


_denetle_t42 = denetle


def denetle(conn, ham, acik) -> Dict:           # noqa: F811 (Tur 43 T2 EK sarmalayıcı)
    """Kalem tabanında teklif fiyat ölçüsü = teklif verisi: teklif ekranı kapısı (taban kapısıyla AYNI yanıt)."""
    t = _denetle_t42(conn, ham, acik)
    if set(t["olculer"]) & set(KALEM_FIYAT_OLCULER):
        taban_kapisi("teklif", acik)
    return t


_katalog_t42 = katalog


def katalog(conn, acik) -> Dict:               # noqa: F811 (Tur 43 T2 EK sarmalayıcı)
    """Teklif ekranı kapalıysa kalem tabanı teklif fiyat ölçüleri katalogda YOK (gizli değil yok)."""
    k = _katalog_t42(conn, acik)
    if not taban_acik("teklif", acik):
        k["olculer"] = [o for o in k["olculer"] if o["key"] not in KALEM_FIYAT_OLCULER]
    k["gorunmeyen"] = _gorunmeyen(conn, acik, k)
    return k


def _ekran_kapali_nedeni(ekran: str) -> str:
    return f"{_EKRAN_ADI.get(ekran, ekran)} ekranı profilinize açık değil — yetkin yok"


def _gorunmeyen(conn, acik, k: Dict) -> List[Dict]:
    """Tur 49-Q (karar: "eklenemese de en azından görmek isterim"): bu kullanıcıya SEÇİLEMEYEN alanlar, nedeniyle.
    Seçilebilir listeler (boyutlar/olculer/teklif/talep) DEĞİŞMEZ — bu ayrı, salt bilgi listesidir; istek yine `denetle`
    kapısından geçer. `grup`: hangi tabanın seçicisinde görünür (siparis = sipariş/kalem/ürün/tedarikçi/firma,
    teklif, talep, hepsi). Yalnız KODDA SABİT adlar listelenir (standart boyut, teklif/talep beyaz listesi,
    Satınalmacı): içeri aktarılan dosyadan gelen serbest alan adı yetkisi olmayana gösterilmez (yetki = yokluk).
    Tabanlar arası fark (talep tabanında olmayan sipariş ölçüsü vb.) istemcide katalogdan çıkar — burada değil."""
    out: List[Dict] = []
    kisi = KISI_ANAHTARI in acik
    # Tur 77: kapı kapalıyken kapılı boyut bu listede de adıyla görünmez (yetki = yokluk; `katalog` seçicileriyle aynı kural)
    tesis_acik = tesis_svc.boyut_acik(conn)

    def _kapida(key: str) -> bool:
        return key in cap_svc.KAPILI_DIMS and not tesis_acik

    for dim, d in cap_svc.STANDARD_DIMS.items():
        ekran = boyut_ekrani(dim, None)
        if ekran and ekran not in acik and not _kapida(dim):
            out.append({"tur": "boyut", "key": dim, "title": d["title"], "grup": "siparis",
                        "neden": _ekran_kapali_nedeni(ekran)})
    satinalmaci = cap_svc.FIELD_PREFIX + SATINALMACI_BOYUTU
    if not satinalmaci_kapali(acik) and all(b["dim"] != satinalmaci for b in k["boyutlar"]):   # 53-P5: hiç yok
        out.append({"tur": "boyut", "key": satinalmaci, "title": "Satınalmacı", "grup": "siparis",
                    "neden": KISI_IZNI_YOK if not kisi else
                    "Bu veri yüklenmemiş: satınalmacı sütununu içeren sipariş dökümünü yükle"})
    for key, v in TALEP_BOYUTLAR.items():
        if v.get("kisi") and not kisi and taban_acik("talep", acik) and not _kapida(key):
            out.append({"tur": "boyut", "key": key, "title": v["title"], "grup": "talep", "neden": KISI_IZNI_YOK})
    # Teklif ekranı kapalı: teklif tabanı ve teklif verisinden hesaplanan kalem ölçüleri seçilemez (adları sabit)
    if not taban_acik("teklif", acik):
        neden = _ekran_kapali_nedeni(TABAN_EKRANI["teklif"])
        out += [{"tur": "olcu", "key": key, "title": v["title"], "grup": "siparis", "neden": neden}
                for key, v in KALEM_FIYAT_OLCULER.items()]
        out += [{"tur": "olcu", "key": key, "title": v["title"], "grup": "hepsi", "neden": neden}
                for key, v in TEKLIF_OLCULER.items()]
        out += [{"tur": "boyut", "key": key, "title": v["title"], "grup": "hepsi", "neden": neden}
                for key, v in TEKLIF_BOYUTLAR.items() if not _kapida(key)]
    if not taban_acik("talep", acik):
        neden = _ekran_kapali_nedeni(TABAN_EKRANI["talep"])
        out += [{"tur": "olcu", "key": key, "title": v["title"], "grup": "hepsi", "neden": neden}
                for key, v in TALEP_OLCULER.items()]
        out += [{"tur": "boyut", "key": key, "title": v["title"], "grup": "hepsi", "neden": neden}
                for key, v in TALEP_BOYUTLAR.items() if not _kapida(key)]
    return out


_calistir_t42 = calistir


def calistir(conn, t: Dict, acik, satir_suz: Optional[Callable[[List[Dict]], List[Dict]]] = None,  # noqa: F811
             sayfa: Optional[Tuple[int, int]] = None) -> Dict:
    """Tur 43 T2 EK sarmalayıcı: kalem tabanı teklif fiyat ölçüsü kullanılıyorsa çift tablosu bu çağrı için doldurulur
    ve iç sorguya bağlanır; kullanılmıyorsa eski yol birebir."""
    if t.get("taban") in ("teklif", "talep") or not (set(t.get("olculer") or []) & set(KALEM_FIYAT_OLCULER)):
        return _calistir_t42(conn, t, acik, satir_suz, sayfa)
    taban_kapisi("teklif", acik)
    _tf_tablo_doldur(conn, t)
    jeton = _KALEM_FIYAT.set(True)
    try:
        return _calistir_t42(conn, t, acik, satir_suz, sayfa)
    finally:
        _KALEM_FIYAT.reset(jeton)
        conn.execute(f"DELETE FROM {_TF_TABLO}")
        conn.execute(f"DELETE FROM {_TE_TABLO}")


# Tur 49-Q: modül boyunca genişleyen ölçü listeleri (KALEM_TEKLIF_OLCULER, KALEM_FIYAT_OLCULER) dahil — sınır = en uzun
# beyaz liste (dogrula çağrı anında okur).
OLCU_EN_COK = max(len(_BD_MEASURES), len(TEKLIF_OLCULER), len(TALEP_OLCULER))


# ─── Tur 63-E: KISA BAŞLIK (karar 2026-10-18: "kısa başlık, üzerine gelince info… BUNU HER TABLODA") ──────────────────
# Her ölçünün üç alanı: kisa (ekran/Excel/PDF başlığı, ≤ KS.KISA_EN_COK) · ad (tam ad) · aciklama (birim, kur, dahil/hariç).
# `title` geriye uyum için KALIR (notlar, dayanak metni, kilit nedeni). Yeni ölçü buraya da yazılır — pytest
# (test_t63e_basliklar) beyaz listelerdeki her ölçünün kaydı olduğunu ve kısanın eşiği aşmadığını zorlar.
_B = KS.baslik
OLCU_BASLIK: Dict[str, Dict] = {
    # sipariş tabanları (analytics._BD_MEASURES)
    "harcama": _B("Harcama", "Harcama", "TRY, kur çevrimli; kuru olmayan kalem toplama girmez, ayrıca sayılır"),
    "siparis_sayisi": _B("Sipariş sayısı", "Sipariş sayısı", "iptal dışı kalemi olan sipariş"),
    "kalem_sayisi": _B("Kalem sayısı", "Kalem sayısı", "iptal dışı kalem"),
    "tedarikci_sayisi": _B("Ted. sayısı", "Tedarikçi sayısı", "iptal dışı kalemi olan farklı tedarikçi"),
    "otif": _B("Tam teslim %", "Tam teslim oranı", "yüzde; teslim verisi olan kalemlerden"),
    "teslim_suresi": _B("Ort. teslim", "Ortalama teslim süresi", "gün, sipariş onayı → stok girişi"),
    # Tur 41 B miktar ölçüleri
    "miktar": _B("Miktar", "Miktar", "birim bazında; farklı birim toplanmaz"),
    "ort_birim_fiyat": _B("Ort. fiyat", "Ortalama birim fiyat",
                          "miktar ağırlıklı; tek birim ve tek para biriminde (kur çevrilmez)"),
    # kalem → teklif ölçüleri
    "diger_teklif_fiyat": _B("Diğer tklf ort.", "Diğer teklif ortalama birim fiyatı",
                             "seçilen teklif hariç; tek ürün, birim ve para biriminde (kur çevrilmez)"),
    "ortalama_tasarruf": _B("Ort. tasarruf", "Ortalamaya göre tasarruf",
                            "TRY, kur çevrimli; eksi = pahalı; düşük güvenli kalem hariç (ayrı sütunda)"),
    "ortalama_tasarruf_dusuk_guven": _B("Düşük güvenli", "Düşük güvenli tasarruf",
                                        "TRY, kur çevrimli; toplam tasarrufa girmez"),
    "teklif_ort_vade": _B("Diğer tklf vade", "Diğer teklif ortalama vade", "gün; seçilen teklif hariç; 0 = Peşin"),
    "siparis_vadesi": _B("Sip. vadesi", "Sipariş vadesi", "gün, kalem ortalaması; 0 = Peşin"),
    "kalem_teklif_en_dusuk": _B("En düşük tklf", "En düşük teklif birim fiyatı", TEKLIF_FIYAT_KURALI),
    "kalem_teklif_ort": _B("Ort. tklf", "Ortalama teklif birim fiyatı", TEKLIF_FIYAT_KURALI),
    "kalem_teklif_medyan": _B("Medyan tklf", "Medyan teklif birim fiyatı", TEKLIF_FIYAT_KURALI),
    "kalem_teklif_veren": _B("Tklf veren ted.", "Teklif veren tedarikçi sayısı",
                             "kalemin firması + ürünündeki, seçili dönemdeki teklifler"),
    # teklif tabanı
    "teklif_sayisi": _B("Teklif sayısı", "Teklif sayısı", None),
    "teklif_tedarikci_sayisi": _B("Tklf veren ted.", "Teklif veren tedarikçi sayısı", "farklı tedarikçi"),
    "teklif_tutari": _B("Teklif tutarı", "Teklif tutarı",
                        "TRY, kur çevrimli; 10× şüpheli/belirsiz ve kuru olmayan teklif hariç (ayrıca sayılır)"),
    "teklif_en_dusuk_fiyat": _B("En düşük tklf", "En düşük teklif birim fiyatı", TEKLIF_FIYAT_KURALI),
    "teklif_ort_fiyat": _B("Ort. tklf", "Ortalama teklif birim fiyatı", TEKLIF_FIYAT_KURALI),
    "teklif_medyan_fiyat": _B("Medyan tklf", "Medyan teklif birim fiyatı", TEKLIF_FIYAT_KURALI),
    # talep tabanı
    "talep_kalem_sayisi": _B("Talep kalemi", "Talep kalemi sayısı", None),
    "talep_sayisi": _B("Talep sayısı", "Talep sayısı", "farklı talep no"),
    "siparise_donen": _B("Siparişe dönen", "Siparişe dönen kalem", "aynı firmada talep no bağı olan sipariş kalemi"),
    "donusum_orani": _B("Dönüş %", "Siparişe dönüş oranı", "yüzde; siparişe dönen kalem / talep kalemi"),
    "bekleme_gun": _B("Ort. bekleme", "Ortalama bekleme", "gün; talep tarihi → ilk siparişin dönem tarihi"),
    # kilitli (seçilemez; katalogda adıyla)
    "onceki_alim_pct": _B("Önceki alım %", "Önceki alıma göre %", None),
    "en_ucuz_farki": _B("En ucuz farkı", "En ucuz tedarikçi farkı", None),
    "kazanim": _B("Kazanım %", "Kazanım oranı", None),
}


def olcu_basligi(key: str) -> Dict:
    """Ölçünün kisa/ad/aciklama'sı; kaydı yoksa (yeni ölçü — pytest kırmızı olur) başlıktan türetilir, ekran kırılmaz."""
    if key in OLCU_BASLIK:
        return dict(OLCU_BASLIK[key])
    t = KILITLI_OLCULER[key].split(" — ")[0] if key in KILITLI_OLCULER else olcu_tanimi(key)["title"]
    return KS.baslik_bol(t)


def neden_metni(neden: Optional[str]) -> Optional[str]:
    """Neden KODU → Türkçe metin (tek sözlük MIKTAR_NEDENLERI); bilinmeyen kod "veri yok" — ham kod ASLA metin olmaz."""
    if not neden:
        return None
    return MIKTAR_NEDENLERI.get(neden, KS.VERI_YOK)
# ─── Tur 63-F (Mesaj 41): RAPORDAN SATIR ÇIKARMA — EK sarmalayıcılar ────────────────────────────────────────────────
# Tanımın isteğe bağlı `haric` alanı (yalnız bu rapor) + etkin kalıcı kurallar (hesap_haric_kurallari) kalem süzgecine
# `AND NOT (…)` olarak eklenir (_filtre): hesap yolunun TAMAMI (satırlar, grup ara toplamı, Toplam, para birimi,
# dayanak, pivot, Ç1/Ç2) aynı kalem kümesinden — veri silinmez. Çıkarma yoksa sorgu metni ve yanıt birebir eski (`haric`
# alanı yok). Çıkarma varsa yanıt `haric` şeffaflık bloğu taşır (önce → sonra, satır etkileri, rozet); tüm satırlar
# çıkarsa `veri_yok` + toplam değerleri None (0 değil). Teklif ve talep tabanı sipariş kalemi değildir: çıkarma yok.
from app.services import haric_tutma as HT     # noqa: E402

_HARIC_MOD = _cv.ContextVar("rapor_motoru_haric_mod", default="uygula")    # uygula | kapali | ters
_dogrula_t63 = dogrula


def dogrula(t) -> Dict:                         # noqa: F811 (Tur 63-F EK sarmalayıcı)
    """`haric` alanı ayrı doğrulanır (HT.tanim_haric_dogrula); yoksa normal biçim birebir eski (alan eklenmez)."""
    if not (isinstance(t, dict) and "haric" in t):
        return _dogrula_t63(t)
    t = dict(t)
    h = HT.tanim_haric_dogrula(t.pop("haric"))
    d = _dogrula_t63(t)
    if h is not None:
        if h["satirlar"] and d["taban"] not in HT.TABAN_DUZEYI:
            _hata("Bu tabanda satır çıkarılmaz (yalnız ürün, kalem, tedarikçi ve sipariş tabanı)")
        d["haric"] = h
    return d


def _rapor_haric(t: Dict) -> List[Dict]:
    return ((t.get("haric") or {}).get("satirlar") or []) if t.get("taban") in HT.TABAN_DUZEYI else []


# KAPI kararı 1 (Mesaj 41 BİTTİ): kalıcı kuralın etki alanı "Fiyat ve tasarruf hesapları" — kural YALNIZ fiyat / tasarruf
# / teklif ölçüsü kullanan raporda uygulanır (orada satır TAMAMEN çıkar: tutar, kalem, oran aynı kayıtlardan). Salt
# harcama / sayım raporu (Özet ile aynı harcama) DEĞİŞMEZ. Tek rapor çıkarması (tanım `haric`) her ölçüde uygulanır.
FIYAT_TASARRUF_OLCULERI = frozenset(KALEM_TEKLIF_OLCULER) | frozenset(KALEM_FIYAT_OLCULER) | {"ort_birim_fiyat"}


def kural_uygulanir(t: Dict) -> bool:
    kullanilan = set(t.get("olculer") or []) | {(t.get("pivot") or {}).get("deger"),
                                                 (t.get("karsilastirma") or {}).get("olcu")}
    return t.get("taban") in TABANLAR and bool(kullanilan & FIYAT_TASARRUF_OLCULERI)


def _kurallar(conn, t: Dict) -> List[Dict]:
    return HT.etkin_kurallar(conn) if kural_uygulanir(t) else []


def haric_kosullari(conn, t: Dict) -> List[Tuple[str, List]]:
    """Tanımın çıkarmaları + (fiyat/tasarruf raporunda) etkin kalıcı kurallar → kalem koşulları (teklif/talep yok)."""
    if t.get("taban") not in TABANLAR:
        return []
    return HT.rapor_kosullari(_rapor_haric(t)) + HT.kural_kosullari(_kurallar(conn, t))


_filtre_t63 = _filtre


def _filtre(conn, t: Dict, aralik: Optional[Dict] = None, kalem: Optional[str] = "oi") -> Tuple[str, List, list]:  # noqa: F811
    flt, prm, alanlar = _filtre_t63(conn, t, aralik, kalem)
    mod = _HARIC_MOD.get()
    if kalem is None or mod == "kapali":
        return flt, prm, alanlar
    kos = haric_kosullari(conn, t)
    if mod == "ters":       # yalnız ÇIKARILAN kalemler ("Çıkarılanları göster")
        if not kos:
            return flt + " AND 0", prm, alanlar
        return flt + " AND (" + " OR ".join(k for k, _ in kos) + ")", prm + [p for _, ps in kos for p in ps], alanlar
    ek, ep = HT.disla_sql(kos)
    return flt + ek, prm + ep, alanlar


def _yalin(t: Dict) -> Dict:
    """Toplam için en hafif tanım: grup / pivot / karşılaştırma yok, tek satır (toplamlar tümünden)."""
    return {**t, "gruplar": [], "pivot": None, "karsilastirma": None, "limit": 1,
            "siralama": {"alan": "etiket", "yon": "artan"}}


def _modda(mod: str, fn, *a, **k):
    jeton = _HARIC_MOD.set(mod)
    try:
        return fn(*a, **k)
    finally:
        _HARIC_MOD.reset(jeton)


def haric_ozeti(conn, t: Dict, acik, sonra_toplam: Optional[Dict] = None,
                ek_rapor: Optional[List[Dict]] = None) -> Optional[Dict]:
    """Şeffaflık bloğu (okuyandan bağımsız TAM hâli; okuyana göre kırpma routers.raporlar'da). Çıkarma ya da bu raporda
    etkisi olan kural yoksa None. `ek_rapor`: henüz kaydedilmemiş çıkarmalar (etki önizlemesi). `sonra_toplam`: çalışmış
    raporun toplamı (yoksa yeniden hesaplanır)."""
    if t.get("taban") not in TABANLAR:
        return None
    rapor = _rapor_haric(t) + list(ek_rapor or [])
    kurallar = _kurallar(conn, t)
    if not rapor and not kurallar:
        return None
    flt_o, fprm_o, _ = _modda("kapali", _filtre, conn, t)
    kos = [HT._kosul(s["duzey"], [s["hedef"]]) for s in rapor] + \
          [HT._kosul(k["duzey"], [k["hedef_id"]], k["firma_id"]) for k in kurallar]
    etkiler = HT.satir_etkileri(conn, flt_o, fprm_o, kos)
    # F4 (pano yalan söylemez): rapor süzgeci sonradan değişince kapsam dışına düşen SAKLI çıkarma bu çalıştırmada etkisizdir
    # — rozet / adet / rapor_adet YALNIZ etkili olanları sayar; etkisizler silinmez, `etkisiz` listesinde ayrı söylenir.
    etkili_r = [(s, e) for s, e in zip(rapor, etkiler[:len(rapor)]) if e["kalem"]]
    etkisiz = [dict(HT.satir_metni(s), etki=e, etkisiz=True, etkisiz_metni=HT.ETKISIZ_METNI)
               for s, e in zip(rapor, etkiler[:len(rapor)]) if not e["kalem"]]
    satirlar = [dict(HT.satir_metni(s), etki=e) for s, e in etkili_r]
    satirlar += [dict(HT.kural_satir_metni(k), etki=e) for k, e in zip(kurallar, etkiler[len(rapor):]) if e["kalem"]]
    if not satirlar and not etkisiz:
        return None
    uyari = HT.kayitsiz_uyarisi(conn, kurallar) if kurallar else None
    t_sonra = {**t, "haric": {**(t.get("haric") or {}), "satirlar": rapor}} if ek_rapor else t
    flt_s, fprm_s, _ = _filtre(conn, t_sonra)
    once, sonra = HT.ozet_sorgusu(conn, flt_o, fprm_o), HT.ozet_sorgusu(conn, flt_s, fprm_s)
    once_t = _modda("kapali", _calistir_t63, conn, _yalin(t), acik)["toplam"]
    if sonra_toplam is None:
        sonra_toplam = _calistir_t63(conn, _yalin(t_sonra), acik)["toplam"]
    tumu = bool(once["kalem"]) and not sonra["kalem"]
    olc = t["olculer"]
    once["olculer"] = dict(once_t["degerler"])
    sonra["olculer"] = {k: None for k in olc} if tumu else dict(sonra_toplam["degerler"])
    h = t.get("haric") or {}
    return {"adet": len(satirlar), "rozet": HT.rozet(len(satirlar)),
            "rapor_adet": len(etkili_r), "kural_adet": len(satirlar) - len(etkili_r),
            "etkisiz": etkisiz, "etkisiz_adet": len(etkisiz),
            "not_gizli": bool(h.get("not_gizli")), "not_gizleyen": h.get("not_gizleyen"), "not_zaman": h.get("not_zaman"),
            "kayit": {"kalem": sonra["kalem"], "siparis": sonra["siparis"]},
            "dayanak": HT.dayanak_metni(once, sonra),
            "kural_etki_alani": HT.ETKI_ALANI_METNI if kural_uygulanir(t) else None,
            "tumu_cikarildi": tumu, "veri_yok": HT.TUMU_CIKTI if tumu else None,
            "baslik_olcu": olc[0], "once": once, "sonra": sonra, "satirlar": satirlar,
            "kural": HT.KURAL_METNI, "agirlik_kurali": HT.AGIRLIK_KURALI,
            "kural_uyari": uyari,
            "kapsam_notu": "önce → sonra rapor kapsamında (tablo filtresi uygulanmadan)"
                           + (f" · {uyari['metin']}" if uyari else "")}


_calistir_t63 = calistir


def calistir(conn, t: Dict, acik, satir_suz: Optional[Callable[[List[Dict]], List[Dict]]] = None,  # noqa: F811
             sayfa: Optional[Tuple[int, int]] = None) -> Dict:
    """Tur 63-F EK sarmalayıcı: çıkarma/kural yoksa yanıt birebir eski. Varsa `haric` bloğu + tümü çıktıysa veri yok."""
    out = _calistir_t63(conn, t, acik, satir_suz, sayfa)
    if t.get("taban") not in TABANLAR or (not _rapor_haric(t) and not _kurallar(conn, t)):
        return out
    blok = haric_ozeti(conn, t, acik, sonra_toplam=out["toplam"] if satir_suz is None else None)
    if blok is None:
        # F2: kuralın hiç etkisi yok — hedefi bulunamadıysa yine de söylenir (sessiz etkisiz kalmaz)
        uyari = HT.kayitsiz_uyarisi(conn, _kurallar(conn, t)) if kural_uygulanir(t) else None
        if uyari:
            out["kural_uyari"] = uyari
        return out
    out["haric"] = blok
    if blok["tumu_cikarildi"]:
        out["veri_yok"] = HT.TUMU_CIKTI
        out["toplam"].update(degerler={k: None for k in t["olculer"]}, n={k: None for k in t["olculer"]})
    return out


def cikarilan_satirlar(conn, t: Dict, acik, en_cok: int = SATIR_EN_COK) -> Dict:
    """Çıkarılanları göster: yalnız ÇIKARILAN kalemlerden taban satırları (toplama GİRMEZ; ayrı liste). Satırın
    durumu: aynı düzeyde çıkarılmış (`satir`) ya da satırın bazı kalemleri çıkarılmış (`kismi`)."""
    if t.get("taban") not in HT.TABAN_DUZEYI:
        return {"satirlar": [], "satir": 0, "kesildi": False}
    r = _modda("ters", _calistir_t63, conn, {**t, "gruplar": [], "pivot": None, "karsilastirma": None, "limit": None},
               acik)
    duzey = HT.TABAN_DUZEYI[t["taban"]]
    rapor = {s["hedef"] for s in _rapor_haric(t) if s["duzey"] == duzey}
    kural = {k["hedef_id"] for k in _kurallar(conn, t) if k["duzey"] == duzey}
    tum = [s for s in (r.get("satirlar") or []) if s.get("tur") == "satir"]
    sat = []
    for s in tum[:en_cok]:
        a = s["anahtar"]
        d = ("satir", HT.KAPSAM_KURAL) if a in kural else ("satir", HT.KAPSAM_RAPOR) if a in rapor else ("kismi", None)
        sat.append({**s, "durum": {"tur": d[0], "kapsam": d[1],
                                   "metin": "çıkarıldı" if d[0] == "satir" else "kalemleri çıkarıldı"}})
    return {"satirlar": sat, "satir": len(tum), "kesildi": len(tum) > len(sat), "toplama_girmez": True,
            "kural": "çıkarılan kalemler — rapor toplamlarına girmez"}
