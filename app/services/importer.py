"""
Evrensel import motoru — herhangi bir Excel/CSV dosyasını
sütun eşleme (mapping) ile veritabanına yazar.

Desteklenen veri türleri (data_type):
  orders       — Siparişler (tek tür; ayrım gerekiyorsa Sipariş Tipi sütunundan — T16B)
  requisitions — Talepler (TLD)
  quotes       — Teklifler (TD)
  ledger       — Borç/Alacak (BAD)
"""
import contextlib
import datetime
import json
import os
import re
import sqlite3
from collections import defaultdict
from typing import Any, Dict, Iterable, List, Optional, Tuple

from app.database import get_db, reconcile_field_registry
from app.services.kimlik import (SIPARIS_TIP_AYRACI, ad_anahtari, kimlik_vkn, numara_anahtari, siparis_anahtari,
                                 tipli_anahtar_mi, vkn_gecerli_mi)
from app.services.analytics import metrikler as _M
from app.services import tesis as tesis_cekirdek
from app.services import grup_vkn as grup_vkn_svc
from app.services.sources import ExcelKaynak, Kaynak
from app.services.sources.base import BELIRSIZ_BINLIK, KaynakHatasi, sayi_kirp

# ─── Veri türü tanımları ──────────────────────────────────────────────────────

# Tur 13 (KAPI sözleşmesi iç kayıt §1): ERP dökümünde her satır bir kalemdir; bu alanlar
# order_items'ın KENDİ sütunlarına yazılır (eskiden termin_tarihi extra'ya düşüyordu). Alan anahtarı → sütun:
# termin_tarihi → promised_date · fatura_tutari → invoice_amount (kalemin para birimiyle; TL çevrimi analizde) ·
# fatura_no → invoice_no (ham) · siparis_durumu → line_status (normalize: acik/kapandi/iptal) · kapanma_tarihi → closed_date.
# Veri girişi (karar 2026-10-04, şema onaylı): fatura_birim_fiyati → invoice_unit_price (kalemin para birimiyle).
# Sipariş Yükleme Tipi (2026-10-04, şema onaylı): yukleme_tipi → yukleme_tipi (normalize, YUKLEME_TIPLERI).
T13_KALEM_ALANLARI: Dict[str, Dict] = {
    "termin_tarihi":  {"label": "Söz Verilen Teslim Tarihi", "required": False},
    "fatura_tutari":  {"label": "Fatura Tutarı",             "required": False},
    "fatura_birim_fiyati": {"label": "Fatura Birim Fiyatı",   "required": False},
    # Tur 48-L (kullanıcı → ERP ekibi): fatura birim fiyatının para birimi (kanonik kod, sipariş PB'siyle AYNI normalleştirici
    # metrikler.para_birimi) ve KDV durumu (1 = fatura br KDV dahil, 0 = hariç). Tanınmayan → NULL + ham extra + unknown_status
    "fatura_para_birimi": {"label": "Fatura Para Birimi",     "required": False},
    "fatura_kdv_dahil": {"label": "Fatura KDV Dahil (1/0)",   "required": False},
    # Tur 48-T: fatura KDV oranı (yüzde 0–100) — KDV dahil fatura br bu GERÇEK oranla arındırılır (tahmin yok)
    "fatura_kdv_orani": {"label": "Fatura KDV Oranı (%)",     "required": False},
    # Sipariş Yükleme Tipi (karar 2026-10-04, şema onaylı): kalemin KENDİ sütunu order_items.yukleme_tipi — teklifle
    # AYNI takma ad listesi ve AYNI normalleştirici (yukleme_tipi_normalle); tanınmayan → NULL + ham extra + unknown_status
    "yukleme_tipi":   {"label": "Yükleme Tipi (nakliye dahil/hariç)", "required": False},
    "fatura_no":      {"label": "Fatura No",                 "required": False},
    "siparis_durumu": {"label": "Sipariş Durumu",            "required": False},
    "kapanma_tarihi": {"label": "Kapanma/İptal Tarihi",      "required": False},
}

# T16B (KAPI, karar 2026-09-29): "Satınalma / Satınalma dışı (SA/SD)" sipariş ayrımı kalktı — tek tür "orders".
# Eski API/kayıt değerleri geriye uyumlu: kayıtlı eşleme, yükleme geçmişi, eski istemci bu takma adla `orders`a düşer.
VERI_TURU_TAKMA: Dict[str, str] = {"orders_sa": "orders", "orders_sd": "orders"}


def veri_turu(data_type: Optional[str]) -> Optional[str]:
    """Eski veri türü adını (orders_sa / orders_sd) güncel ada çevirir; diğerleri aynen döner."""
    return VERI_TURU_TAKMA.get(data_type, data_type) if data_type else data_type


# T31C: eski ALAN adı → güncel alan (veri türü başına). Kayıtlı eşleme profili (import_templates.mapping), öğrenilmiş
# başlık (ogrenilen_basliklar.alan) ve eski istemci bu adı taşıyabilir: OKURKEN çevrilir (kayıt yeniden yazılmaz,
# geri alma gerekmez). Sipariş "satinalmaci" (T31A öncesi tanınan serbest alan) → şema alanı `buyer`.
ALAN_TAKMA: Dict[str, Dict[str, str]] = {"orders": {"satinalmaci": "buyer"}}


def guncel_alan(data_type: Optional[str], alan: str) -> str:
    return ALAN_TAKMA.get(veri_turu(data_type) or "", {}).get(alan, alan)


def guncel_esleme(data_type: Optional[str], mapping: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Eşlemedeki eski alan adlarını güncel ada çevirir; güncel ad zaten DOLU eşlenmişse eski ad düşer (güncel kazanır)."""
    takma = ALAN_TAKMA.get(veri_turu(data_type) or "")
    if not takma or not isinstance(mapping, dict) or not any(k in takma for k in mapping):
        return mapping
    out = {k: v for k, v in mapping.items() if k not in takma}
    for eski, yeni in takma.items():
        if eski in mapping and out.get(yeni) is None:
            out[yeni] = mapping[eski]
    return out


DATA_TYPES: Dict[str, Dict] = {
    "orders": {
        "label": "Siparişler",
        # T16B: purchase_orders.source artık anlam taşımaz; yeni yazımlarda sabit iç değer (sütun geri alma
        # güvenliği için silinmedi). Sipariş ayrımı Sipariş Tipi (order_type) sütunundan yapılır.
        "source": "SA",
        "fields": {
            "order_no":             {"label": "Sipariş No",          "required": True},
            "company_code":         {"label": "Firma Kodu",          "required": True},
            "company_name":         {"label": "Firma Açıklaması",    "required": False},
            "supplier_name":        {"label": "Tedarikçi Adı",       "required": True},
            "supplier_code":        {"label": "Tedarikçi Kodu",      "required": False},
            "supplier_vkn":         {"label": "VKN/TCKN",            "required": False},
            "product_code":         {"label": "Malzeme Kodu",        "required": False},
            "product_name":         {"label": "Malzeme/Hizmet Adı",  "required": True},
            "request_date":         {"label": "Talep Tarihi",        "required": False},
            # T24A: siparişin açıldığı/oluşturulduğu belge tarihi — onay tarihinden AYRI alan (karar 2026-10-02)
            "order_date":           {"label": "Sipariş Tarihi",      "required": False},
            "approval_date":        {"label": "Sipariş Onay Tarihi", "required": False},
            "order_type":           {"label": "Sipariş Tipi",        "required": False},
            "quantity":             {"label": "Miktar",              "required": False},
            "unit":                 {"label": "Birim",               "required": False},
            "unit_price":           {"label": "Birim Fiyat",         "required": False},
            "currency":             {"label": "Para Birimi",         "required": False},
            "exchange_rate":        {"label": "Kur",                 "required": False},
            "amount_excl_tax":      {"label": "Tutar (KDV Hariç)",   "required": False},
            "amount_incl_tax":      {"label": "Tutar (KDV Dahil)",   "required": False},
            "payment_method":       {"label": "Ödeme Şekli",         "required": False},
            "payment_terms":        {"label": "Ödeme Koşulu",        "required": False},
            "delivery_status":      {"label": "Teslim Durumu",       "required": False},
            "invoice_status":       {"label": "Fatura Durumu",       "required": False},
            "received_qty":         {"label": "Gelen Miktar",        "required": False},
            "stock_entry_date":     {"label": "Stok Giriş Tarihi",   "required": False},
            "waybill_no":           {"label": "İrsaliye No",         "required": False},
            "invoice_date":         {"label": "Fatura Tarihi",       "required": False},
            "req_no":               {"label": "Talep No",            "required": False},
            "rfq_no":               {"label": "Teklif No",           "required": False},
            "requestor":            {"label": "Talepçi Adı",         "required": False},
            # T31A: siparişin satınalma sorumlusu (Mesaj 21 Ekip) — şema sütunu purchase_orders.buyer
            "buyer":                {"label": "Satınalmacı",         "required": False},
            "approval_info":        {"label": "Onay Bilgileri",      "required": False},
            "internal_req_no":      {"label": "Dahili Sipariş No",   "required": False},
            "approval_to_order_days": {"label": "Çevirme Gün Sayısı", "required": False},
            **T13_KALEM_ALANLARI,
        },
    },
    "requisitions": {
        "label": "Talepler (TLD)",
        "fields": {
            "req_no":       {"label": "Talep No",       "required": True},
            "company_code": {"label": "Firma Kodu",     "required": True},
            "product_name": {"label": "Malzeme Adı",   "required": False},
            "product_code": {"label": "Malzeme Kodu",  "required": False},
            "quantity":     {"label": "Miktar",         "required": False},
            "unit":         {"label": "Birim",          "required": False},
            "currency":     {"label": "Para Birimi",    "required": False},
            "request_date": {"label": "Tarih",          "required": False},
            "requestor":    {"label": "Oluşturan",      "required": False},
            "dept":         {"label": "Departman",      "required": False},
            "req_type":     {"label": "İstek Tipi",     "required": False},
            "notes":        {"label": "Notlar",         "required": False},
        },
    },
    "quotes": {
        "label": "Teklifler (TD)",
        "fields": {
            "internal_req_no": {"label": "Dahili Sipariş No", "required": True},
            "rfq_no":          {"label": "RFQ / Teklif İsteği No", "required": False},
            "company_code":    {"label": "Firma Kodu",     "required": True},
            "supplier_name":   {"label": "Tedarikçi Adı", "required": True},
            "product_name":    {"label": "Malzeme Adı",   "required": False},
            "price":           {"label": "Fiyat",          "required": False},
            "quantity":        {"label": "Miktar",         "required": False},
            "unit":            {"label": "Birim",          "required": False},
            "currency":        {"label": "Para Birimi",    "required": False},
            # T30A: teklif satırının kendi kuru (quotes.exchange_rate); geçerlilik metrikler.kur_durumu
            "exchange_rate":   {"label": "Kur",            "required": False},
            "quote_date":      {"label": "Teklif Tarihi",  "required": False},
            "notes":           {"label": "Notlar",         "required": False},
            # Tur 13 (sözleşme §2): ürün bağı önce kod, tedarikçi bağı önce VKN (kimlik.py) — sütun quotes'ta
            "product_code":    {"label": "Malzeme Kodu",   "required": False},
            "supplier_vkn":    {"label": "Tedarikçi VKN",  "required": False},
            # Tur 82: tedarikçi (cari) kodu — YALNIZ OKUNUR (geçerli VKN → firma + kod eşlemesi → ad); teklif hattı
            # eşleme/supplier_code yazmaz (aday cari), quotes'a sütun eklenmez
            "supplier_code":   {"label": "Tedarikçi Kodu", "required": False},
            # Veri girişi (karar 2026-10-04, şema onaylı): teklifin TİCARİ ŞARTLARI — quotes'un kendi sütunları.
            # yukleme_tipi normalize (YUKLEME_TIPLERI; tanınmayan → NULL + ham extra'da + unknown_status) ·
            # teslim_gunu sayı ("0" = bilinmiyor → NULL + sayaç) · gecerlilik_tarihi tarih · odeme_kosulu metin.
            "yukleme_tipi":    {"label": "Yükleme Tipi (nakliye dahil/hariç)", "required": False},
            "odeme_kosulu":    {"label": "Ödeme Koşulu",   "required": False},
            "teslim_gunu":     {"label": "Teslim Günü",    "required": False},
            "gecerlilik_tarihi": {"label": "Teklif Geçerlilik Tarihi", "required": False},
        },
    },
    "ledger": {
        "label": "Borç / Alacak (BAD)",
        "fields": {
            "company_code": {"label": "Firma Kodu",    "required": True},
            "cari_code":    {"label": "Cari Kod",      "required": True},
            "supplier_name":{"label": "Cari Adı",      "required": True},
            "supplier_vkn": {"label": "VKN/TCKN",      "required": False},
            "debt":         {"label": "Borç",           "required": False},
            "credit":       {"label": "Alacak",         "required": False},
            "balance":      {"label": "Bakiye",         "required": False},
            "currency":     {"label": "Para Birimi",    "required": False},
            "debt_tl":      {"label": "Borç TL",        "required": False},
            "credit_tl":    {"label": "Alacak TL",      "required": False},
            "balance_tl":   {"label": "Bakiye TL",      "required": False},
        },
    },
}

# ─── Tanınan isteğe bağlı alanlar (Temel ilke 1: evrensel sütunlar) ──────────
# Şemaya SÜTUN olarak eklenmez: ilgili varlığın `extra` JSON'una bu kanonik anahtarla yazılır ve
# field_registry'de source='taninan' olarak kaydedilir. Liste VERİ TANIMIDIR (hangi sütun hangi
# varlığa ait), iş kuralı değil; değerleri hiçbir hesap koda sabitlemez.
RECOGNIZED_FIELDS: Dict[str, Dict[str, str]] = {
    # ürün düzeyi
    "malzeme_grubu":  {"label": "Malzeme Grubu",   "entity": "products",        "kind": "text"},
    "alt_grup":       {"label": "Alt Grup",        "entity": "products",        "kind": "text"},
    "marka":          {"label": "Marka",           "entity": "products",        "kind": "text"},
    # kalem düzeyi
    "masraf_merkezi": {"label": "Masraf Merkezi",  "entity": "order_items",     "kind": "text"},
    "proje":          {"label": "Proje",           "entity": "order_items",     "kind": "text"},
    "depo":           {"label": "Depo",            "entity": "order_items",     "kind": "text"},
    # sipariş düzeyi
    "departman":      {"label": "Departman",       "entity": "purchase_orders", "kind": "text"},
    "satinalmaci":    {"label": "Satınalmacı",     "entity": "purchase_orders", "kind": "text"},
}
_PRODUCT_LEVEL = [k for k, v in RECOGNIZED_FIELDS.items() if v["entity"] == "products"]
_RECOGNIZED_BY_TYPE = {
    # T31A: sipariş düzeyi "satinalmaci" tanınan alanı yerini şema alanı `buyer`a bıraktı (aynı başlık iki alana
    # önerilmesin); tanım eski yüklemelerin extra'sındaki anahtarın etiketi için RECOGNIZED_FIELDS'ta kalır.
    "orders":       [k for k in RECOGNIZED_FIELDS if k != "satinalmaci"],
    "quotes":       _PRODUCT_LEVEL,
    "requisitions": _PRODUCT_LEVEL,
}
# Tur 77 (tesis çekirdeği): şema alanı (`buyer` emsali), RECOGNIZED_FIELDS'e GİRMEZ (" adı"/" kodu" ekleri "Tesis Adı"yı
# tesis_kodu'na da önerirdi). Firma açıklaması yeni alan değil, `company_name`dir: talep ve teklif dosyasında da ona bağlanır.
for _dt in ("orders", "quotes", "requisitions"):
    DATA_TYPES[_dt]["fields"]["tesis_kodu"] = {"label": "Tesis Kodu", "required": False}
    DATA_TYPES[_dt]["fields"]["tesis_aciklamasi"] = {"label": "Tesis Açıklaması", "required": False}
for _dt in ("quotes", "requisitions"):
    DATA_TYPES[_dt]["fields"]["company_name"] = {"label": "Firma Açıklaması", "required": False}
for _dt, _keys in _RECOGNIZED_BY_TYPE.items():
    for _k in _keys:
        DATA_TYPES[_dt]["fields"][_k] = {"label": RECOGNIZED_FIELDS[_k]["label"], "required": False,
                                         "extra": RECOGNIZED_FIELDS[_k]["entity"]}

# ─── Hedef alanın KAYNAĞI (T25A · Mesaj 19 EK) ───────────────────────────────
# Geri uyumlu ek anahtar; içe aktarma/eşleme davranışını DEĞİŞTİRMEZ — yalnız eşleme ekranı alanları gruplar ve
# "N kaldı" sayacını yalnız `dosya` grubundan sayar. `dosya`: bu raporda beklenir · `baska_rapor`: başka bir
# raporda gelir (`baska_rapor_turu`; dosyada varsa dosyadaki kullanılır) · `hesaplanir`: başka alanlardan
# hesaplanır (hazır sütun yedek). `kaynak_notu`: alanın yanında gösterilen kısa etiket (istemci metin üretmez).
# Listede olmayan her alan `dosya`dır (sonradan eklenen alan da kendiliğinden).
_TALEP_NOTU = "Talep dökümü yüklüyse oradan gelir (dosyada varsa dosyadaki kullanılır)"
ALAN_KAYNAGI: Dict[str, Dict[str, Dict[str, str]]] = {
    "orders": {
        "request_date": {"kaynak": "baska_rapor", "baska_rapor_turu": "requisitions", "kaynak_notu": _TALEP_NOTU},
        "requestor":    {"kaynak": "baska_rapor", "baska_rapor_turu": "requisitions", "kaynak_notu": _TALEP_NOTU},
        "approval_to_order_days": {"kaynak": "hesaplanir",
                                   "kaynak_notu": "Tarihlerden hesaplanır; hazır sütun varsa yedek"},
    },
}
for _dt, _spec in DATA_TYPES.items():
    for _k, _f in _spec["fields"].items():
        _f.update(ALAN_KAYNAGI.get(_dt, {}).get(_k) or {"kaynak": "dosya"})

# Eşlenmeyen sütunların yazılacağı varlık: her Excel satırı = bir kalem / bir teklif.
# Talep ve Borç/Alacak (Tur 11 T11D): kendi tablolarının `extra`'sına — beş veri türünün hepsinde serbest alan saklanır.
FREE_ENTITY_BY_TYPE = {"orders": "order_items", "quotes": "quotes",
                       "requisitions": "requisitions", "ledger": "ledger_balances"}

# Satırın kimliğini belirleyen eşleme alanları: yeniden eşlemede DEĞİŞEMEZ (değişirse eski satır bulunamaz, yenisi
# eklenirdi — aynı kayıt iki kez sayılır). Sipariş: firma + sipariş no (match_key=internal_req_no ise o da) + sipariş
# tipi (T29A: eşlenmiş ve doluysa kimliğe girer — eşlenmesi/kaldırılması kimliği değiştirir).
# Teklif: birleştirme anahtarı (_import_quote_row) — talep no, firma, RFQ, tedarikçi, ürün.
ANAHTAR_ALANLARI = {
    "orders":       ("company_code", "order_no", "internal_req_no", "order_type"),   # T29A: tip kimliğe girer
    "requisitions": ("company_code", "req_no"),
    "quotes":       ("company_code", "internal_req_no", "rfq_no", "supplier_name", "product_name", "supplier_vkn",
                     "product_code", "supplier_code"),   # Tur 82: kod tedarikçi kimliğine girer (VKN ile aynı gerekçe)
    "ledger":       ("company_code", "cari_code"),
}

# ─── Auto-suggest (sütun adı benzerliği) ─────────────────────────────────────

# Tur 14D: 14A derlem eksikleri eklendi (Logo "KDV Dahil Tutar"/"Vergi No"/"Cari Hesap Ünvanı", Canias "STOK ADI"/
# "BELGE TARİHİ", SAP İngilizce "Purchasing Doc."/"Vendor"/"Material"/"Short Text"/"Net Price"/"Doc. Date"). SAP
# "Delivery Date" BİLEREK yok: söz verilen mi gerçekleşen teslim mi belirsiz (termin_tarihi notu) — K8 öğrenir.
_ALIASES: Dict[str, List[str]] = {
    "order_no":         ["sipariş no", "sip.no", "sip no", "order no", "order_no", "po number",
                         "sas no", "sas_no", "purchasing doc", "purchasing document", "purchase order no"],
    "company_code":     ["firma kodu", "company code", "şirket kodu"],
    "company_name":     ["firma adı", "company name", "şirket adı", "firma açıklaması"],
    "tesis_kodu":       ["tesis kodu", "tesis"],                 # Tur 77: şube/işyeri/plant serbest alan, elle eşlenir
    "tesis_aciklamasi": ["tesis açıklaması", "tesis adı"],       # Tur 77
    # "tedarikçi": eski alt-dize kuralı tek sözcüklük "Tedarikçi" başlığını "tedarikçi adı"ndan yakalıyordu;
    # kural sözcük düzeyine inince aynı davranış açık takma adla korunur (Tur 4 eşleme düzeltmesi)
    "supplier_name":    ["tedarikçi adı", "supplier name", "cari adı", "firma", "tedarikçi",
                         "cari hesap ünvanı", "cari ünvanı", "cari ünvan", "vendor name"],
    "supplier_code":    ["tedarikçi kodu", "supplier code", "cari kod", "cari hesap kodu", "vendor", "vendor code",
                         "vendor no"],
    # "tedarikçi vkn" / "ürün kodu": uygulamanın kendi dışa aktarım başlıkları (export.py) kendi içe aktarımında
    # doğru alana gitsin — gidiş-dönüş detektörü tests/test_esleme_detektor.py (Tur 4 denetim B2)
    "supplier_vkn":     ["vkn", "tckn", "vkn/tc", "vergi kimlik", "tedarikçi vkn", "vergi no", "vergi kimlik no",
                         "vergi numarası", "tax number", "tax no"],
    "product_name":     ["malzeme adı", "malzeme", "hizmet", "ürün", "product", "açıklama",
                         "malzeme/hizmet açıklaması", "ürün adı", "stok adı", "short text", "material description",
                         "item description"],
    "product_code":     ["malzeme kodu", "product code", "stok kodu", "malzeme/hizmet kodu", "ürün kodu", "material", "material no",
                         "material code", "item code"],
    # T24A: "Sipariş Tarihi" / "Belge Tarihi" / "Order Date" artık AYRI alan (order_date — siparişin açıldığı belge
    # tarihi); onay tarihi yalnız ONAY sözcüklü başlıklardan önerilir. Sözcük kuralı ikisini ayırır: "Sipariş Onay
    # Tarihi"nin artan sözcüğü 'onay' onay alanının sözcüğüdür → sipariş tarihine önerilmez (ve tersi).
    "approval_date":    ["sipariş onay tarihi", "onay tarihi", "approval date"],
    "order_date":       ["sipariş tarihi", "sipariş oluşturma tarihi", "sipariş açılış tarihi", "belge tarihi",
                         "order date", "po date", "doc date", "document date", "order creation date",
                         "purchase order date",
                         # veri girişi: Canias kısaltması "Sipariş Trh." (Canias döküm başlığı; nokta → boşluk)
                         "sipariş trh", "sip trh", "sip tarihi"],
    "request_date":     ["talep tarihi", "açılma tarihi", "request date"],
    "quantity":         ["miktar", "quantity", "qty", "sipariş miktarı"],
    "unit":             ["birim", "unit", "miktar cinsi", "ölçü birimi", "order unit"],
    # "son birim fiyat": uygulamanın kendi ürün dışa aktarım başlığı (gidiş-dönüş detektörü) — 'son' sözcüğü teklif
    # "Teklif Son Tarihi" (gecerlilik_tarihi) takma adına girince kısmi eşleşmeden düştü; açık takma adla korunur
    "unit_price":       ["birim fiyat", "unit price", "fiyat", "sipariş birim fiyat", "net price", "son birim fiyat"],
    "currency":         ["para birimi", "currency", "p.br", "döviz"],
    # T30A: "rate" yalnız TAM başlıkta (YALNIZ_TAM_TAKMA_AD) — "Tax Rate"/"Discount Rate" kura önerilmez
    "exchange_rate":    ["kurlar", "kur", "exchange rate", "döviz kuru", "doviz kur", "kur bilgisi", "rate",
                         "currency rate", "fx rate", "kur değeri"],
    "amount_excl_tax":  ["kdv hariç", "excl tax", "tutar kdv hariç", "net tutar", "kdv hariç tutar", "net value",
                         "net amount"],
    "amount_incl_tax":  ["kdv dahil", "incl tax", "brüt tutar", "kdv dahil tutar", "tutar kdv dahil", "gross value",
                         "gross amount"],
    "payment_method":   ["ödeme şekli", "payment method"],
    "payment_terms":    ["ödeme koşulu", "ödeme vadesi", "vade"],
    "delivery_status":  ["teslim durumu", "delivery status"],
    "invoice_status":   ["fatura durumu", "invoice status"],
    "received_qty":     ["gelen miktar", "received qty", "teslim alınan"],
    # T24A devam (R1): yalın "Stok Girişi" / "Stok Giriş" (tarih sözcüğü yok) — giriş TARİHİ sütunudur (tür kalkanı
    # örnek değerlerin çoğu tarih değilse öneriyi zaten keser; "Stok Giriş Miktarı" 'miktar' yabancı sözcük → önerilmez)
    "stock_entry_date": ["stok giriş tarihi", "stok tarihi", "stock date", "stok girişi", "stok giriş"],
    "waybill_no":       ["irsaliye", "waybill", "irsaliye numarası"],
    "invoice_date":     ["fatura tarihi", "invoice date"],
    "req_no":           ["talep no", "request no", "istek no"],
    "rfq_no":           ["teklif no", "rfq", "rfq no", "teklif numarası", "teklif isteği"],
    "requestor":        ["talepçi", "oluşturan", "requestor", "talep eden"],
    "approval_info":    ["onay bilgileri", "approver", "onaylayan"],
    "internal_req_no":  ["dahili sipariş no", "dahili sip. no", "dahili sip no", "dahili siparis no", "dahili istek no", "internal req", "dahili no"],
    "approval_to_order_days": ["çevirme gün", "lead time gün"],
    "cari_code":        ["cari kod", "account code"],
    "debt":             ["borç", "debt"],
    "credit":           ["alacak", "credit"],
    "balance":          ["bakiye", "balance"],
    "debt_tl":          ["borç tl", "debt tl"],
    "credit_tl":        ["alacak tl", "credit tl"],
    "balance_tl":       ["bakiye tl", "balance tl"],
    "dept":             ["departman", "department", "satınalma"],
    "req_type":         ["istek tipi", "request type", "tip"],
    "notes":            ["notlar", "açıklama", "notes", "not"],
    "price":            ["fiyat", "price", "teklif fiyatı", "birim fiyat"],   # teklif fiyatı birim fiyattır
    "quote_date":       ["teklif tarihi", "quote date"],
    # Tur 13 kalem alanları — yaygın Türkçe ERP başlıkları (VERİ TANIMI; öneri listesi, kullanıcı değiştirebilir).
    # Yalın "Teslim Tarihi" BİLEREK yok: ERP'de gerçekleşen teslim de olabilir (söz verilen tarih değil).
    "termin_tarihi":    ["termin tarihi", "termin", "söz verilen teslim tarihi", "teslim tarihi söz",
                         "taahhüt edilen teslim tarihi", "istenen teslim tarihi", "planlanan teslim tarihi",
                         "beklenen teslim tarihi", "sözleşme teslim tarihi", "due date", "promised date",
                         "requested delivery date", "need date", "required date"],
    # "toplam"/"total" BİLEREK yok: "Toplam Miktar" gibi başlıkların kısmi eşleşmesini (miktar) bozar
    "fatura_tutari":    ["fatura tutarı", "faturalanan tutar", "fatura bedeli", "fatura net tutarı",
                         "invoice amount", "invoiced amount"],
    # veri girişi: kalemin FATURADAKİ birim fiyatı (Canias "Fatura Br.Fiyat") — sipariş birim fiyatıyla karşılaştırılır
    "fatura_birim_fiyati": ["fatura birim fiyatı", "fatura birim fiyat", "fatura br fiyat", "fatura br fiyatı",
                            "fatura b fiyat", "fat birim fiyat", "fat birim fiyatı", "fat br fiyat",
                            "faturalanan birim fiyat", "invoice unit price", "invoiced unit price"],
    # Tur 48-L: "Fatura Döviz"/"Fatura PB" — yalın "döviz"/"para birimi" sipariş PB'sinindir (currency); "fatura" sözcüğü
    # başka alanların sözlüğünde olduğundan sipariş PB'sine KISMI öneri yapılmaz, buraya TAM eşleşir
    "fatura_para_birimi": ["fatura para birimi", "fatura pb", "fatura döviz", "fatura döviz cinsi", "fatura döviz kodu",
                           "fatura para birimi kodu", "fatura currency", "invoice currency"],
    # Yalın "KDV Dahil" BİLEREK yok: amount_incl_tax'ın takma adıdır ("Tutar (KDV dahil)" — takma ad iki alana yazılamaz,
    # tests/test_esleme_detektor.py). ERP ekibine önerilen başlık: "Fatura KDV Dahil".
    # Tur 48-T (DOGRULAMA-48L SARI-2): yalın "Fatura KDV" / "KDV Durumu" BİLEREK yok — Canias'ta "KDV" sütunu TUTAR taşır;
    # tutar 0 → Hariç, 1 → Dahil diye sessizce okunurdu. KDV durumu yalnız bu üç başlıkla.
    "fatura_kdv_dahil": ["fatura kdv dahil", "fatura kdv durumu", "kdv dahil mi"],
    "fatura_kdv_orani": ["fatura kdv oranı", "fatura kdv oran", "fatura kdv yüzdesi", "fatura kdv %", "invoice vat rate"],
    # veri girişi — teklif ticari şartları (gerçek başlıklar: Yükleme Tipi · Ödeme Koşulu · Teslim Günü · Teklif Son
    # Tarihi). Yalın "Teslim Şekli" BİLEREK yok: incoterm (EXW/CIF) ayrı kavramdır, nakliye dahil/hariç bayrağı değil.
    "yukleme_tipi":     ["yükleme tipi", "yükleme şekli", "nakliye tipi", "nakliye şekli", "nakliye durumu",
                         "sevk tipi", "sevk şekli", "loading type", "freight type", "freight terms"],
    "odeme_kosulu":     ["ödeme koşulu", "ödeme koşulları", "ödeme şartı", "ödeme şartları", "ödeme vadesi", "vade",
                         "payment terms", "payment term"],
    "teslim_gunu":      ["teslim günü", "teslim gün", "teslim süresi", "teslimat süresi", "termin günü",
                         "termin süresi", "delivery days", "delivery time", "lead time", "lead time days"],
    "gecerlilik_tarihi": ["teklif son tarihi", "teklif geçerlilik tarihi", "geçerlilik tarihi", "son geçerlilik tarihi",
                          "teklif geçerlilik", "opsiyon tarihi", "valid until", "validity date", "quote valid until",
                          "quote expiry date", "expiry date"],
    "fatura_no":        ["fatura no", "fatura numarası", "fatura belge no", "fatura seri no", "invoice no",
                         "invoice number"],
    "siparis_durumu":   ["sipariş durumu", "satır durumu", "kalem durumu", "sipariş statüsü", "durum", "statü",
                         "order status", "line status", "status"],
    "kapanma_tarihi":   ["kapanma tarihi", "kapanış tarihi", "kapatma tarihi", "kapanma iptal tarihi",
                         "iptal tarihi", "tamamlanma tarihi", "closing date", "close date", "closed date",
                         "cancel date", "cancellation date"],
}


# Quotes tipinde internal_req_no = "Dahili Sipariş No" — orders'takiyle aynı aliases
_ALIASES_BY_TYPE: Dict[str, Dict[str, List[str]]] = {
    "quotes": {
        "internal_req_no": ["dahili sipariş no", "dahili sip. no", "dahili sip no",
                            "dahili istek no", "dahili no", "internal req no"],
        "rfq_no": ["rfq no", "rfq", "teklif no", "teklif isteği", "teklif numarası"],
    },
}


# Tanınan alanların yaygın Türkçe/İngilizce başlık varyantları — VERİ TANIMI (öneri listesi),
# iş kuralı değil. Kullanıcı öneriyi her zaman değiştirebilir.
_RECOGNIZED_ALIASES: Dict[str, List[str]] = {
    "malzeme_grubu":  ["malzeme grubu", "malzeme grup", "mal grubu", "mal grup", "mal grp", "malzeme grp",
                       "malzeme gr", "mlz gr",   # T24A devam (R1): "Mlz.Gr" / "Mlz Gr" (yalın "gr" gram olabilir)
                       "stok grubu", "ürün grubu", "material group", "matl group", "product group",
                       "item group", "commodity group"],
    "alt_grup":       ["alt grup", "alt grubu", "malzeme alt grubu", "mal alt grubu", "alt kategori",
                       "sub group", "subgroup", "material subgroup", "sub category", "subcategory"],
    "marka":          ["marka", "marka adı", "brand", "brand name", "üretici", "manufacturer"],
    "masraf_merkezi": ["masraf merkezi", "masraf yeri", "maliyet merkezi", "maliyet yeri",
                       "masraf merkezi kodu", "cost center", "cost centre", "cost center code",
                       "mal merkezi"],   # veri girişi: Canias kısaltması "Mal.Merkezi" (Canias döküm başlığı)
    "proje":          ["proje", "proje kodu", "proje no", "proje adı", "project", "project code",
                       "project no", "wbs"],
    "depo":           ["depo", "depo kodu", "depo adı", "ambar", "warehouse", "storage location",
                       "stok yeri"],
    "departman":      ["departman", "departman adı", "bölüm", "talep eden departman", "department",
                       "dept"],
    "satinalmaci":    ["satınalmacı", "satın almacı", "satınalma sorumlusu", "satınalma uzmanı",
                       "alıcı", "buyer", "purchaser", "purchasing agent"],
}
# T31A: şema alanı `buyer` mevcut "satinalmaci" takma adlarını AYNEN kullanır (tek liste)
_ALIASES["buyer"] = _RECOGNIZED_ALIASES["satinalmaci"]


def _norm_words(s: Any) -> str:
    """Kelime bazlı normalize: Türkçe katlama + noktalama → boşluk ('Mal. Grubu' → 'mal grubu')."""
    s = str(s if s is not None else "").replace("İ", "i").replace("I", "ı").lower()
    s = (s.replace("̇", "").replace("ı", "i").replace("ğ", "g").replace("ü", "u")
          .replace("ş", "s").replace("ç", "c").replace("ö", "o").replace("â", "a").replace("î", "i")
          .replace("û", "u"))
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


# Tanınan alan başlığı = takma ad + (isteğe bağlı) bu eklerden biri. "İçerir" eşleşmesi YOK:
# "Depo Giriş Tarihi", "Proje Durumu", "Marka Tescil No" tanınan alana önerilmez.
_RECOGNIZED_SUFFIXES = ("", " kodu", " kod", " no", " adi", " ad")
# Tarih alanları: önerilen sütunun ilk dolu değerlerinin çoğu tarih değilse öneri yapılmaz.
DATE_FIELDS = {"request_date", "approval_date", "order_date", "stock_entry_date", "invoice_date", "quote_date", "termin_tarihi",
               "kapanma_tarihi", "gecerlilik_tarihi"} | {
    k for k, v in RECOGNIZED_FIELDS.items() if v["kind"] == "date"}
_DATE_FORMATS = ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%Y/%m/%d")
SAMPLE_VALUES = 20
# Tür kalkanı (Tur 4): sayısal alana çoğunluğu sayı olmayan sütun, kod/metin alanına çoğunluğu SAYI olan
# sütun önerilmez. Gerekçe: "Birim Fiyat" sütunu `unit` alanına eşlenince tüm kalemlerin ölçü birimi sessizce
# fiyat sayısı oldu. Liste VERİ TANIMIDIR (alanın değer türü), iş kuralı değil.
NUMERIC_FIELDS = {"quantity", "unit_price", "exchange_rate", "amount_excl_tax", "amount_incl_tax",
                  "received_qty", "approval_to_order_days", "debt", "credit", "balance", "debt_tl",
                  "credit_tl", "balance_tl", "price", "fatura_tutari", "fatura_birim_fiyati", "teslim_gunu"}
CODE_FIELDS = {"unit", "currency"}
_SAYI_DESEN = re.compile(r"^[-+]?(?=[\d.,]*\d)[\d.,]+$")


def _looks_date(v: Any) -> bool:
    if isinstance(v, (datetime.date, datetime.datetime)):
        return True
    s = str(v).strip()
    for fmt in _DATE_FORMATS:
        try:
            datetime.datetime.strptime(s, fmt)
            return True
        except ValueError:
            continue
    return False


def _looks_number(v: Any) -> bool:
    if isinstance(v, bool):
        return False
    if isinstance(v, (int, float)):
        return True
    if _looks_date(v):                     # "12.03.2024" sayı desenine de uyar; tarih önce gelir (Tur 4 denetim)
        return False
    s = sayi_kirp(v).replace(" ", "").replace("\xa0", "")
    return bool(_SAYI_DESEN.match(s))


def column_samples(data_rows: List[List[Any]], n: int = SAMPLE_VALUES) -> Dict[int, List[Any]]:
    """Sütun başına ilk n dolu değer (tür uyuşmazlığı kalkanı için)."""
    out: Dict[int, List[Any]] = {}
    for row in data_rows:
        for i, v in enumerate(row):
            if v is None or (isinstance(v, str) and not v.strip()):
                continue
            lst = out.setdefault(i, [])
            if len(lst) < n:
                lst.append(v)
    return out


def _recognized_match(word_header: str, alias: str) -> bool:
    aw = _norm_words(alias)
    return any(word_header == aw + suf for suf in _RECOGNIZED_SUFFIXES)


# ─── Öneri motoru (Tur 4 düzeltmesi) ──────────────────────────────────────────
# Hata sınıfı: KISA takma adın daha uzun ve BAŞKA anlamlı başlığın alt-dizesi olarak eşleşmesi
# ("birim" ⊂ "Birim Fiyat" → ölçü birimine fiyat yazıldı; "miktar" ⊂ "Depo Stok Miktarı" → sipariş miktarı).
# Kural: karşılaştırma SÖZCÜK düzeyinde, karakter alt-dizesi YOK. Kademe:
#   TAM   — başlığın sözcükleri takma adınkilerle birebir (sıra ve iyelik eki serbest: "Birim Fiyatı")
#   KISMI — takma adın tüm sözcükleri başlıkta var, ARTAN sözcüklerin hiçbiri başka bir alanın takma ad
#           sözlüğünde değil ("Depo Stok Miktarı": 'depo','stok' başka alanların sözcüğü → öneri YOK) ve başlık
#           başka bir alanın takma adıyla birebir değil ("Firma Adı" tedarikçi adına gitmez)
# Bir başlık TEK alana gider; çakışmada en özgül kazanır: kademe > takma ad sözcük sayısı > alan sırası.
# Bir alana EŞİT özgüllükte iki farklı sütun aday ise öneri yapılmaz (tur='belirsiz_baslik'); takma ad sırası
# sonucu belirlemez. Şüphede öneri yapılmaz: boş öneri görünürdür (kullanıcı eşler), yanlış öneri sessizdir.
# Detektör: tests/test_esleme_detektor.py — takma ad tablosunu gezer; yeni takma ad kendiliğinden kapsanır.

_IYELIK = ("i", "u", "si", "su", "ni", "nu")     # normalize sonrası (ı→i, ü→u): "birimi", "kodu", "vadesi"
TAM, KISMI = 2, 1
# BELİRSİZ takma ad (KAPI kararı B, Tur 4 denetim B1): tabloda KALIR (sözlükte ve pano başlık sezgisinde görünür) ama
# bu takma adla gelen aday HİÇBİR alana önerilmez; `suspect_mappings`e tur='belirsiz_baslik' yazılır.
# "firma": projede "Firma" grup şirketidir (Firma Kodu/Adı, export.py sipariş dökümü "Firma" + "Tedarikçi");
# tek başına tedarikçi adına önerilince tedarikçi adı sessizce grup firması adı oluyordu.
BELIRSIZ_TAKMA_AD = {"firma"}
# YALNIZ TAM takma ad (Tur 13): tek başına çok genel sözcük — başlık birebir "Durum"/"Status" ise önerilir, başka
# sözcükle birlikte geçtiğinde ("Fazla Ödenen Durumu", "Onay Statüsü") KISMI öneri YAPILMAZ.
YALNIZ_TAM_TAKMA_AD = {"durum", "statu", "status", "rate",
                       "tesis"}   # Tur 77: "Tesis Adı", "Tesis Sorumlusu" tesis koduna önerilmez
# KPI H2 (2026-10-04): varlığın ÇIPLAK adı ("Tedarikçi") ile aynı varlığın ad sütunu ("Tedarikçi Adı") AYNI dökümde
# varsa çıplak başlık varlığın KODUDUR (Canias: "Tedarikçi" = cari kod; SAP: "Vendor" + "Vendor Name" aynı kalıp).
# Takma ad iki alana yazılamaz (tests/test_esleme_detektor.py) → ad alanı bağlandıktan SONRA kod alanına önerilir,
# `kismi_eslesme` bayrağıyla (insan doğrular). Yalnız "Tedarikçi" varsa ad kalır.
CIPLAK_AD_KOD = {"supplier_name": "supplier_code"}


def _kok_esit(a: str, b: str) -> bool:
    """Sözcük eşitliği, Türkçe iyelik eki serbest: 'birim'='birimi', 'fiyat'='fiyatı', 'kur'='kuru'."""
    if a == b:
        return True
    kisa, uzun = (a, b) if len(a) < len(b) else (b, a)
    return len(kisa) >= 2 and uzun.startswith(kisa) and uzun[len(kisa):] in _IYELIK


def _sozcukler(s: Any) -> List[str]:
    return _norm_words(s).split()


def _artan(alias_w: List[str], header_w: List[str]) -> Optional[List[str]]:
    """Takma adın her sözcüğü başlığın AYRI bir sözcüğüne denk geliyorsa başlığın artan sözcükleri; yoksa None."""
    kalan = list(header_w)
    for a in alias_w:
        j = next((j for j, h in enumerate(kalan) if _kok_esit(a, h)), None)
        if j is None:
            return None
        kalan.pop(j)
    return kalan


def alan_takma_adlari(field: str, data_type: str) -> List[str]:
    """Alanın bu veri türündeki takma adları (öncelik sırasıyla) + alan etiketi (listede yoksa, sonda)."""
    if field in RECOGNIZED_FIELDS:
        return list(_RECOGNIZED_ALIASES.get(field, []))
    lst = list(_ALIASES_BY_TYPE.get(data_type, {}).get(field) or _ALIASES.get(field, [field]))
    etiket = DATA_TYPES.get(data_type, {}).get("fields", {}).get(field, {}).get("label")
    if etiket and _norm_words(etiket) not in {_norm_words(a) for a in lst}:
        lst.append(etiket)
    return lst


def _sozluk() -> Dict[str, List[List[str]]]:
    """Alan → takma ad ifadeleri (sözcük listeleri), TÜM veri türlerinden (takma adlar + etiketler). Önbelleksiz:
    tablo değişirse (test, mutasyon) hemen görülür; maliyet çağrı başına birkaç yüz kısa dize."""
    s: Dict[str, List[List[str]]] = {}
    for dt, spec in DATA_TYPES.items():
        for f in spec["fields"]:
            for a in alan_takma_adlari(f, dt):
                s.setdefault(f, []).append(_sozcukler(a))
    for f, lst in list(_ALIASES.items()) + list(_RECOGNIZED_ALIASES.items()):
        for a in lst:
            s.setdefault(f, []).append(_sozcukler(a))
    return s


def _yabanci(sozcuk: str, field: str, sozluk: Dict[str, List[List[str]]]) -> bool:
    """Sözcük bu alanın değil de BAŞKA bir alanın takma ad sözlüğündeyse yabancıdır."""
    if any(_kok_esit(sozcuk, w) for ifade in sozluk.get(field, ()) for w in ifade):
        return False
    return any(_kok_esit(sozcuk, w) for f, ifadeler in sozluk.items() if f != field
               for ifade in ifadeler for w in ifade)


def _baska_alanin_basligi(header_w: List[str], field: str, sozluk: Dict[str, List[List[str]]]) -> bool:
    """Başlık, BAŞKA bir alanın takma adıyla birebir mi? ("Firma Adı" firma adıdır; o alan bu veri türünde yoksa
    bile tedarikçi adına kısmi öneri OLMAZ.)"""
    return any(len(ifade) == len(header_w) and _artan(ifade, header_w) == []
               for f, ifadeler in sozluk.items() if f != field for ifade in ifadeler)


def baslik_eslesmesi(header: Any, alias: str, field: str,
                     sozluk: Optional[Dict[str, List[List[str]]]] = None) -> Optional[int]:
    """Başlık↔takma ad kademesi: TAM | KISMI | None (eşleşme yok, artan sözcük başka alanın ya da başlık
    başka bir alanın takma adıyla birebir)."""
    return _kademe(_sozcukler(header), _sozcukler(alias), field, _sozluk() if sozluk is None else sozluk)


def _kademe(hw: List[str], aw: List[str], field: str, sozluk: Dict[str, List[List[str]]]) -> Optional[int]:
    if not hw or not aw:
        return None
    artan = _artan(aw, hw)
    if artan is None:
        return None
    if not artan:
        return TAM
    if any(_yabanci(w, field, sozluk) for w in artan) or _baska_alanin_basligi(hw, field, sozluk):
        return None
    return KISMI


def _tur_celiskisi(field: str, vals: List[Any]) -> Optional[str]:
    if not vals:
        return None
    n = len(vals)
    if field in DATE_FIELDS and sum(1 for v in vals if _looks_date(v)) * 2 <= n:
        return "örnek değerlerin çoğu tarih değil"
    if field in NUMERIC_FIELDS and sum(1 for v in vals if _looks_number(v)) * 2 <= n:
        return "örnek değerlerin çoğu sayı değil"
    if field in CODE_FIELDS and sum(1 for v in vals if _looks_number(v)) * 2 > n:
        return "örnek değerlerin çoğu SAYI; bu alan kod/metin bekler (ör. birim fiyat ölçü birimi değildir)"
    return None


def suggest_mapping_detay(headers: List[str], data_type: str,
                          samples: Optional[Dict[int, List[Any]]] = None
                          ) -> Tuple[Dict[str, Optional[int]], Dict[str, Dict[str, Any]]]:
    """(öneri, şüpheliler). Öneri: alan → sütun | None. Şüpheliler: alan → {tur, sutun, baslik, onerildi, neden}
      tur='kismi_eslesme'  öneri YAPILDI ama başlık takma adla birebir değil (artan sözcük var)
      tur='tur_celiskisi'  başlık uydu ama örnek değerler alanın türüyle çelişti → öneri YAPILMADI
      tur='belirsiz_baslik' başlık yalnız BELIRSIZ_TAKMA_AD ile uydu (ör. "Firma") ya da iki sütun eşit derecede
                            uygun → öneri YAPILMADI
    1. tur: tanınan isteğe bağlı alanlar — başlık takma adla TAM (izinli ek: kodu/kod/no/adı/ad).
    2. tur: şema alanları — kademeli sözcük kuralı (yukarıda); 1. turun aldığı sütun tekrar önerilmez."""
    data_type = veri_turu(data_type)            # T16B: eski orders_sa / orders_sd → orders
    fields = DATA_TYPES.get(data_type, {}).get("fields", {})
    result: Dict[str, Optional[int]] = {f: None for f in fields}
    supheli: Dict[str, Dict[str, Any]] = {}
    words = [_norm_words(h) for h in headers]
    hws = [w.split() for w in words]

    def celiski(field, idx):
        return None if samples is None else _tur_celiskisi(field, samples.get(idx, []))

    claimed = set()
    for field in fields:                                   # 1. tur: tanınan alanlar (tam ifade)
        if field not in RECOGNIZED_FIELDS:
            continue
        for alias in alan_takma_adlari(field, data_type):
            hit = next((i for i, w in enumerate(words)
                        if w and i not in claimed and _recognized_match(w, alias)
                        and celiski(field, i) is None), None)
            if hit is not None:
                result[field] = hit
                claimed.add(hit)
                break

    sozluk = _sozluk()
    adaylar = []                                           # (öncelik anahtarı, alan, sütun, kademe)
    reddedilen: Dict[str, Tuple[int, str, str]] = {}      # alan → (sütun, tur, neden): önerilmeyen aday
    for fo, field in enumerate(fields):                    # 2. tur: şema alanları
        if field in RECOGNIZED_FIELDS:
            continue
        for ar, alias in enumerate(alan_takma_adlari(field, data_type)):
            aws = _sozcukler(alias)
            aw = len(aws)
            belirsiz = " ".join(aws) in BELIRSIZ_TAKMA_AD
            for i in range(len(headers)):
                if not words[i] or i in claimed:
                    continue
                kademe = _kademe(hws[i], aws, field, sozluk)
                if kademe is None or (kademe == KISMI and " ".join(aws) in YALNIZ_TAM_TAKMA_AD):
                    continue
                if belirsiz:
                    reddedilen.setdefault(field, (i, "belirsiz_baslik",
                                                  f"'{headers[i]}' birden çok anlama gelir; sütunu elle eşleyin"))
                    continue
                neden = celiski(field, i)
                if neden:
                    reddedilen.setdefault(field, (i, "tur_celiskisi", neden))
                    continue
                adaylar.append(((kademe, aw, -fo, -ar, -i), field, i, kademe))
    adaylar.sort(key=lambda a: a[0], reverse=True)
    esit_belirsiz = set()
    for anahtar, field, i, kademe in adaylar:
        if result[field] is not None or field in esit_belirsiz or i in claimed:
            continue
        # Aynı alana EŞİT özgüllükte (kademe + sözcük sayısı) başka bir boş sütun da aday → seçim takma ad
        # sırasına kalırdı (denetim B1/B2: "Firma" + "Tedarikçi"). Öneri yok, bayrak var.
        rakip = next((j for k2, f2, j, _ in adaylar
                      if f2 == field and j != i and j not in claimed and k2[:2] == anahtar[:2]), None)
        if rakip is not None:
            esit_belirsiz.add(field)
            reddedilen[field] = (i, "belirsiz_baslik",
                                 f"'{headers[i]}' ve '{headers[rakip]}' eşit derecede uygun; sütunu elle seçin")
            continue
        result[field] = i
        claimed.add(i)
        if kademe == KISMI:
            supheli[field] = {"tur": "kismi_eslesme", "sutun": i, "baslik": headers[i], "onerildi": True,
                              "neden": "başlık takma adla birebir değil; eşlemeyi doğrulayın"}
    for ad_alan, kod_alan in CIPLAK_AD_KOD.items():          # KPI H2: çıplak ad başlığı + ayrı ad sütunu → kod
        ad_sutun = result.get(ad_alan)
        if kod_alan not in result or result[kod_alan] is not None or ad_sutun is None or len(hws[ad_sutun]) < 2:
            continue
        tek = {" ".join(_sozcukler(a)) for a in alan_takma_adlari(ad_alan, data_type)
               if len(_sozcukler(a)) == 1} - BELIRSIZ_TAKMA_AD
        i = next((i for i in range(len(headers)) if i not in claimed and words[i] in tek
                  and celiski(kod_alan, i) is None), None)
        if i is not None:
            result[kod_alan] = i
            claimed.add(i)
            supheli[kod_alan] = {"tur": "kismi_eslesme", "sutun": i, "baslik": headers[i], "onerildi": True,
                                 "neden": f"'{headers[ad_sutun]}' ad sütunu ayrı olduğu için '{headers[i]}' kod "
                                          "sayıldı; eşlemeyi doğrulayın"}
    for field, (i, tur, neden) in reddedilen.items():
        if result[field] is None and i not in claimed:
            supheli[field] = {"tur": tur, "sutun": i, "baslik": headers[i], "onerildi": False, "neden": neden}
    return result, supheli


def suggest_mapping(headers: List[str], data_type: str,
                    samples: Optional[Dict[int, List[Any]]] = None) -> Dict[str, Optional[int]]:
    """Başlık satırına bakarak en olası alan eşleşmesini tahmin eder (kural: `suggest_mapping_detay`).
    samples verilirse tür kalkanı: tarih/sayı/kod alanına türü çelişen sütun önerilmez."""
    return suggest_mapping_detay(headers, data_type, samples)[0]


# ─── Kaynaktan okuma (app/services/sources) ─────────────────────────────────
# Dosya okuma `sources.ExcelKaynak`'a taşındı; motor dosya yolu değil KAYNAK nesnesi alır (Temel ilke 3).

def _read_file(path: str, suffix: str) -> List[List[Any]]:
    """Geriye uyum: dosyadaki tüm satırlar (başlık dahil)."""
    return ExcelKaynak(path, suffix)._ham({})


def _kaynak(kaynak_or_path, suffix: Optional[str] = None) -> Kaynak:
    if isinstance(kaynak_or_path, Kaynak):
        return kaynak_or_path
    return ExcelKaynak(kaynak_or_path, suffix)


class _OnbellekliKaynak(Kaynak):
    """Tur 14D: bir kez okunmuş ham satırlar üzerinden AYNI kesim kuralı (Kaynak.oku) — dosya iki kez okunmaz."""

    def __init__(self, ic: Kaynak, ham: List[List[Any]]):
        self.tur, self.ad, self._h = ic.tur, ic.ad, ham

    def _ham(self, parametreler: Dict[str, Any]) -> List[List[Any]]:
        return self._h


def preview_with_samples(kaynak, parametreler: Optional[Dict[str, Any]] = None, *, ayrinti: bool = False,
                         otomatik_baslik: bool = False, baslik_satiri_elle: Optional[int] = None,
                         baslik_yok: Optional[bool] = None):
    """(önizleme, sütun örnekleri) — örnekler yanıta girmez, yalnız eşleme önerisinin tür kalkanı içindir.
    Geriye uyum: `preview_with_samples(path, suffix)` da çalışır.
    ayrinti=True (Tur 14D): üçüncü öğe {satirlar (tüm veri satırları — tanıma için, dosya İKİNCİ KEZ okunmaz),
    dosya (K1 önerisi: başlık satırı / iki satırlı başlık / ayıklanan satırlar / kontrol toplamı; yalnız ham satır
    veren kaynaklarda), parametreler (okumada kullanılan)}.
    otomatik_baslik=True: K1 önerisi okumaya UYGULANIR (başlık satırı, iki satırlı başlık, toplam/alt bilgi ayıklama)
    ve `dosya.uygulandi` true olur; uygulamada aynı parametreler geri gönderilmelidir. False: bugünkü kesim.
    baslik_yok (Tur 16D): True = dosyada başlık satırı yok (1. satır kayıt, sütunlar 'Sütun 1…N'), False = başlıklı;
    None = otomatik_baslik açıkken K1 `baslik_var` False (emin) ise başlıksız okunur, emin değilse bugünkü kesim +
    `dosya.baslik_var` None (arayüz sorar)."""
    if isinstance(parametreler, str):                 # eski imza: (path, suffix)
        kaynak, parametreler = _kaynak(kaynak, parametreler), None
    k = _kaynak(kaynak)
    p = dict(parametreler or {})
    dz = None
    if ayrinti and type(k).oku is Kaynak.oku:          # yapıştır (pano) kendi başlık sezgisini taşır
        from app.services.tanima.dosya import dosya_zekasi
        ham = k._ham(p)
        k = _OnbellekliKaynak(k, ham)
        if ham:
            # Tur 15C: baslik_satiri_elle = kullanıcının seçtiği başlık satırı ("Başlık satırını değiştir");
            # öneri o satıra göre yeniden hesaplanır ve okumaya uygulanır (seçim açık, sessiz değil: dz.elle).
            # Tur 15H ş: dosyada olmayan satır seçimi sessizce otomatiğe düşmez — neden söylenir (uçta 400)
            if baslik_satiri_elle is not None and baslik_satiri_elle >= len(ham):
                raise KaynakHatasi(f"Seçilen başlık satırı ({baslik_satiri_elle + 1}) dosyada yok: dosya {len(ham)} "
                                   "satır. Listeden var olan bir satır seçin.")
            elle = baslik_satiri_elle if baslik_satiri_elle is not None and 0 <= baslik_satiri_elle < len(ham) else None
            from app.services.tanima.dosya import baslik_tespiti
            basliksiz = (bool(baslik_yok) if baslik_yok is not None
                         else elle is None and bool(otomatik_baslik) and baslik_tespiti(ham)["baslik_var"] is False)
            dz = dosya_zekasi(ham, zorla=None if basliksiz else elle, basliksiz=basliksiz)
            dz["uygulandi"] = bool(otomatik_baslik) or elle is not None or baslik_yok is not None
            dz["baslik_secildi"] = baslik_yok is not None or elle is not None     # kullanıcı yanıtladı (16D soru)
            dz["parametreler"] = {"baslik_satiri": dz["baslik_satiri"],
                                  "baslik_satir_sayisi": max(1, dz["baslik_satir_sayisi"]),
                                  "ayikla": [a["satir"] for a in dz["ayiklanan"] if a["tur"] != "bos"]}
            if basliksiz:
                dz["parametreler"]["baslik_yok"] = True
            if dz["uygulandi"]:
                p.update(dz["parametreler"])
    okuma = k.oku(p)
    headers, satirlar = okuma
    if okuma.bos:
        bos = ({"headers": [], "preview_rows": [], "total_rows": 0, "uyarilar": okuma.uyarilar}, {})
        return bos + ({"satirlar": [], "dosya": dz, "parametreler": p},) if ayrinti else bos
    data = list(satirlar)
    preview = []
    for row in data[:5]:
        preview.append([str(v) if v is not None else "" for v in row])
    out = ({"headers": headers, "preview_rows": preview, "total_rows": len(data),
            "uyarilar": okuma.uyarilar},
           column_samples(data))
    return out + ({"satirlar": data, "dosya": dz, "parametreler": p},) if ayrinti else out


def preview_file(path: str, suffix: str) -> Dict:
    return preview_with_samples(ExcelKaynak(path, suffix))[0]


def bilinen_baslik(h: Any) -> bool:
    """Başlık, bilinen bir alan adı / takma adıyla birebir (kelime normalize) aynı mı? (pano başlık sezgisi)"""
    w = _norm_words(h)
    if not w:
        return False
    if _BILINEN is None:
        _bilinen_kur()
    return w in _BILINEN


_BILINEN: Optional[set] = None


def _bilinen_kur():
    global _BILINEN
    s = set()
    for lst in list(_ALIASES.values()) + list(_RECOGNIZED_ALIASES.values()):
        s.update(_norm_words(a) for a in lst)
    for dt in DATA_TYPES.values():
        s.update(_norm_words(f["label"]) for f in dt["fields"].values())
    from app.services.zenginlestirme import tum_takma_adlar      # döngüsel içe aktarmayı önler
    s.update(_norm_words(a) for a in tum_takma_adlar())
    s.discard("")
    _BILINEN = s


# ─── Veri kalitesi sayacı ─────────────────────────────────────────────────────
# Global/mutable durum yok: her apply_mapping çağrısı kendi QualityTracker'ını
# yaratır ve parametre olarak satır fonksiyonlarına geçirir.

QUALITY_CATEGORIES = (
    "placeholder_date", "unparsed_date", "future_date",
    "unparsed_number", "negative_amount",
    "ambiguous_number",   # "1.234" (virgülsüz binlik desen): binlik mi ondalık mı belirsiz → değer YAZILMAZ
    "unknown_status",     # Tur 13/17: tanınmayan sipariş / teslim / fatura durumu → NULL, ham değer kalemin extra'sında kalır
    "numara_cakismasi",   # Tur 13: numara yalnız anahtarla (yazım farkı) eşleşti ama tedarikçi farklı/doğrulanamadı → satır YAZILMADI
    "yazim_farkiyla_eslesen",   # T13F ş2: numara / firma kodu birebir değil kimlik anahtarıyla eşleşti (engel değil, görünürlük)
    "gecersiz_vkn",       # KPI H1: yer tutucu / sağlaması tutmayan vergi no → kimlik sayılmadı, tedarikçi cari kod/ad ile ayrıldı
    "tam_mukerrer",       # KPI H3: bütün sütunları önceki bir satırla aynı satır — UYARI, satır silinmez/atlanmaz
    "kdv_orani_yok",      # Tur 48-T: KDV dahil ama KDV oranı/tutarı yok — fatura farkı doğrulanamaz (satır yazılır)
) + (_TESIS_KALITE := (   # Tur 77: boşken yanıtta GİZLİ (to_dict); tesissiz yüklemenin yanıtı ve kaydı birebir kalır
    "tesis_kodu_bos",         # Tesis Kodu eşlenmiş, o hücre boş (başka satırlar dolu): kalem atanmamış
    "tesis_kolonu_bos",       # Tesis Kodu eşlenmiş, hiç geçerli kod yok (örnek: gerekçe + satır sayısı): kolon yok sayıldı.
                              # "korundu" yalnız ölçüm doğrularsa örneğe yazılır (`SiparisTesisOlcumu`), kayıp `tesis_korunamadi`da
    "tesis_firma_bos",        # Tesis Kodu eşlenmiş, bir firmanın hiç geçerli kodu yok: kolon o firma için yok sayıldı (ölçüm aynı)
    "tesis_kodu_gecersiz",    # kod noktalama ya da anahtarı boş: atanmamış
    "tesis_kodu_sifir",       # kod `0`/`00`/`000`: tesis AÇILDI, kaynakta "tesis yok" olabilir (firma başına satır sayısı)
    "tesis_aciklama_kodsuz",  # açıklama dolu, kod boş: tesis AÇILMADI, atanmamış
    "tesis_korunamadi",       # eski tesis geri gelmedi, atanmamış: talep/teklif satırı ya da sipariş kalemi (ölçülmüş sayı)
    "tesis_kalem_eslesmedi",  # kolon yok, aynı ürünün eski kalemleri farklı tesiste: konumla eşlenmedi, kalem atanmamış
    "aciklama_celiskili",     # aynı firma/tesis için dosyada iki farklı açıklama: hiçbiri yazılmadı
    "aciklama_degisti",       # dosyadaki tek değer öncekinden farklı: güncellendi (bilgi)
))

FUTURE_DATE_HORIZON_DAYS = 365


class QualityTracker:
    """Alan bazında veri kalitesi sayaçları + ilk 5 örnek (kategori başına)."""

    def __init__(self):
        self._counts: Dict[str, Dict[str, int]] = {c: {} for c in QUALITY_CATEGORIES}
        self._examples: Dict[str, List[Dict]] = {c: [] for c in QUALITY_CATEGORIES}

    def record(self, category: str, field: str, row_no: Optional[int], value: Any) -> None:
        if category not in self._counts:
            return
        self._counts[category][field] = self._counts[category].get(field, 0) + 1
        examples = self._examples[category]
        if len(examples) < 5:
            examples.append({"row": row_no, "field": field, "value": value})

    def record_adet(self, category: str, field: str, adet: int, value: Any) -> None:
        """Varlık başına toplu sayım: sayaç `adet` kadar artar, tek örnek yazılır. Örnek tavanı yok: varlık sayısı sınırlı
        ve hiçbir varlık raporda gizli kalmamalı (`record`ın ilk 5 satırı tek firmayla dolabilir)."""
        self._counts[category][field] = self._counts[category].get(field, 0) + adet
        self._examples[category].append({"row": None, "field": field, "value": value})

    def ornek_ekle(self, category: str, field: str, value: Any) -> None:
        """Sayacı artırmadan örnek: kategori kaydedildikten sonra ölçülen bilgi (kaç kalemin tesisi korundu)."""
        if self._counts[category]:
            self._examples[category].append({"row": None, "field": field, "value": value})

    def to_dict(self) -> Dict[str, Dict]:
        return {
            c: {"fields": dict(self._counts[c]), "examples": list(self._examples[c])}
            for c in QUALITY_CATEGORIES if c not in _TESIS_KALITE or self._counts[c]
        }


# ─── Yardımcı dönüşümler ──────────────────────────────────────────────────────

def satir_ozeti(r: List[Any]) -> Optional[int]:
    """Satırın içerik özeti (süreç içi 64 bit hash). Boş satır (ayıklanan / boşaltılan) None. Tur 21A paket mükerrer
    taraması (import_paket) ve KPI H3 tam mükerrer uyarısı AYNI özeti kullanır."""
    t: List[Any] = []
    for v in r:
        if v is None:
            t.append("")
        elif isinstance(v, str):
            t.append(v.strip())
        elif isinstance(v, float) and v.is_integer():
            t.append(int(v))
        else:
            t.append(v)
    while t and t[-1] == "":
        t.pop()
    return hash(tuple(t)) if t else None


def tam_mukerrer_tara(data_rows: List, mapping: Dict[str, Optional[int]], quality: Optional["QualityTracker"] = None,
                      ilk_veri_satiri: int = 2) -> Dict[str, Any]:
    """KPI H3: dosyada bütün sütunlarıyla önceki bir satırın AYNISI olan satırlar (ilk görülen sayılmaz). Yalnız UYARI:
    satır silinmez/atlanmaz (kaynak raporun kalemi gerçekten iki kez taşıyıp taşımadığı insan kararı). `tutar`:
    KDV hariç tutar sütunu eşlenmişse para birimine göre toplam (kur çevrimi yok — ham tutar); eşlenmemişse None."""
    ia, ic = mapping.get("amount_excl_tax"), mapping.get("currency")
    gorulen: Dict[int, int] = {}
    n = 0
    tutar: Optional[Dict[str, float]] = {} if ia is not None else None
    for i, row in enumerate(data_rows):
        oz = satir_ozeti(row)
        if oz is None:
            continue
        if oz not in gorulen:
            gorulen[oz] = i + ilk_veri_satiri
            continue
        n += 1
        pb = (_str(row, ic) or "TRY").strip().upper()          # sipariş satırının para birimi kuralıyla aynı
        t = _float(row, ia) if ia is not None else None
        if tutar is not None and t is not None:
            tutar[pb] = tutar.get(pb, 0.0) + t
        if quality is not None:
            quality.record("tam_mukerrer", "satir", i + ilk_veri_satiri,
                           f"= satır {gorulen[oz]}" + (f" · {t:g} {pb}" if t is not None else ""))
    return {"satir": n, "tutar": tutar}

def _val(row: List, idx: Optional[int], default=None) -> Any:
    if idx is None or idx >= len(row):
        return default
    v = row[idx]
    return v if v is not None else default


def _str(row: List, idx: Optional[int]) -> Optional[str]:
    v = _val(row, idx)
    if isinstance(v, float) and v.is_integer():
        return str(int(v))      # T13F ş1: GERÇEK Excel sayı hücresi 123.0 → "123" (metin "123.0"/"10.000" dokunulmaz)
    return str(v).strip() if v is not None else None


def _float(row: List, idx: Optional[int], *, field: Optional[str] = None,
           row_no: Optional[int] = None, quality: Optional[QualityTracker] = None) -> Optional[float]:
    v = _val(row, idx)
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    # Kırpma tek kural (sources.base.sayi_kirp): dolgu, NBSP, ₺/TL/TRY öneki-soneki; sonra iç boşluklar
    s = sayi_kirp(v).replace(" ", "").replace("\xa0", "").replace(" ", "")
    if not s:
        return None
    if BELIRSIZ_BINLIK.match(s):
        # Kırmızı çizgi 1: "1.234" sessizce 1,234 (ya da 1234) okunmaz — sayılır, değer boş kalır
        if quality is not None and field:
            quality.record("ambiguous_number", field, row_no, str(v).strip()[:80])
        return None
    # Türkçe format: "1.300,00" → son virgül son noktadan sonraysa virgül ondalık ayraç
    last_comma = s.rfind(",")
    last_dot   = s.rfind(".")
    if last_comma > last_dot:
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(",", "")
    try:
        return float(s)
    except (ValueError, TypeError):
        if quality is not None and field:
            quality.record("unparsed_number", field, row_no, str(v).strip()[:80])
        return None


def _neg_check(quality: Optional[QualityTracker], field: Optional[str],
               row_no: Optional[int], value: Optional[float]) -> Optional[float]:
    """Tutar/miktar alanları için negatif değeri sayaca yazar (değeri değiştirmez)."""
    if quality is not None and field and value is not None and value < 0:
        quality.record("negative_amount", field, row_no, value)
    return value


# ERP boş tarih alanlarını 01.01.1975 gibi yer tutucu tarihle dışa veriyor.
# Bu eşikten eski tarih gerçek değil "boş" demektir; aksi halde süre
# hesapları (lead time vb.) binlerce gün eksi çıkar.
MIN_REAL_DATE = "1990-01-01"


def _date(row: List, idx: Optional[int], *, field: Optional[str] = None,
          row_no: Optional[int] = None, quality: Optional[QualityTracker] = None) -> Optional[str]:
    v = _val(row, idx)
    if v is None:
        return None
    out = None
    raw_str = None
    if isinstance(v, (datetime.date, datetime.datetime)):
        out = v.strftime("%Y-%m-%d")
    else:
        raw_str = str(v).strip()
        for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%Y/%m/%d"):
            try:
                out = datetime.datetime.strptime(raw_str, fmt).strftime("%Y-%m-%d")
                break
            except ValueError:
                continue

    if out is None:
        # Çözülemeyen metin tarih sütununa yazılmaz (julianday NULL döner, sessiz bozulur).
        # Yalnız gerçekten dolu ama okunamayan metni "unparsed_date" say; boş hücre değil.
        if raw_str and quality is not None and field:
            quality.record("unparsed_date", field, row_no, raw_str[:80])
        return None

    if out < MIN_REAL_DATE:
        if quality is not None and field:
            quality.record("placeholder_date", field, row_no, raw_str or out)
        return None

    if quality is not None and field:
        horizon = (datetime.date.today() + datetime.timedelta(days=FUTURE_DATE_HORIZON_DAYS)).isoformat()
        if out > horizon:
            quality.record("future_date", field, row_no, out)

    return out


# ─── Sipariş kalemi durumu (Tur 13, sözleşme §1) ──────────────────────────────
# ERP satır durumu → 'acik' | 'kapandi' | 'iptal'. Karşılaştırma `_norm_words` ile (Türkçe katlama, noktalama → boşluk):
# "Kapandı" = "KAPANDI" = "kapandi". Liste VERİ TANIMIDIR; tanınmayan değer TAHMİN EDİLMEZ → NULL + ham değer kalemin
# extra'sında (`siparis_durumu`) + kalite sayacı `unknown_status`. "Kısmen teslim" gibi ara durum AÇIK sayılır (kalem
# kapanmadı). "Onaylandı / reddedildi" BİLEREK yok: onay akışı durumudur, kalemin açık/kapalı olduğunu söylemez.
_DURUM_ESLERI = {
    "acik": ("acik", "open", "opened", "aktif", "active", "bekliyor", "beklemede", "pending", "devam ediyor",
             "devam", "islemde", "in progress", "kismi", "kismen", "kismen teslim", "kismi teslim", "partial",
             "partially delivered", "acik siparis"),
    "kapandi": ("kapali", "kapandi", "kapatildi", "kapanmis", "tamamlandi", "tamam", "bitti", "teslim edildi",
                "tamamen teslim", "closed", "close", "completed", "complete", "done", "finished", "delivered",
                "kapali siparis"),
    "iptal": ("iptal", "iptal edildi", "iptal edilmis", "iptal oldu", "cancelled", "canceled", "cancel",
              "void", "voided", "silindi", "deleted"),
}
_DURUM_SOZLUK = {_norm_words(v): k for k, vs in _DURUM_ESLERI.items() for v in vs}


def durum_normalle(v: Any) -> Optional[str]:
    """Ham durum → 'acik'/'kapandi'/'iptal'; boş → None; tanınmayan → None (çağıran sayar)."""
    return _DURUM_SOZLUK.get(_norm_words(v)) if v is not None and str(v).strip() else None


def _durum(row: List, idx: Optional[int], item_extra: Dict[str, Any], quality: Optional["QualityTracker"],
           row_no: Optional[int]) -> Optional[str]:
    ham = _str(row, idx)
    if not ham:
        return None
    d = durum_normalle(ham)
    if d is None:
        item_extra["siparis_durumu"] = ham[:200]          # ham değer kaybolmaz (sessiz kayıp yok)
        if quality is not None:
            quality.record("unknown_status", "siparis_durumu", row_no, ham[:80])
    return d


# ─── Teslim / fatura durumu (Tur 17 H6, RAPOR-DEMO P9) ──────────────────────────
# Analizler (metrikler.BEKLEYEN_KALEM, FATURASIZ_KALEM, otif_sql, termin_sinifi) yalnız 'OK' | 'Kısmen' | 'Hiç' | 'Fazla'
# değerlerini tanır. ERP dökümündeki "Teslim Edildi / Kısmi Teslim / Faturalandı…" İÇE AKTARMADA bu dört değere çevrilir
# (sipariş durumu _DURUM_ESLERI deseni: `_norm_words` karşılaştırması, liste VERİ TANIMIDIR). Tanınmayan değer TAHMİN
# EDİLMEZ → NULL ("durum boş": analizlerde paydaya girmez, sayısı söylenir) + ham değer kalemin extra'sında + kalite
# sayacı `unknown_status` (alan: delivery_status / invoice_status). Sessiz düşme yok.
_TESLIM_ESLERI = {
    "OK": ("ok", "tamam", "tam", "tam teslim", "teslim edildi", "teslim alindi", "tamamen teslim",
           "tamamen teslim edildi", "tamamlandi", "gr done", "delivered", "fully delivered", "completed", "complete",
           "done"),
    "Kısmen": ("kismen", "kismi", "kismi teslim", "kismen teslim", "kismi teslim edildi", "kismen teslim edildi",
               "eksik teslim", "partial", "partially delivered", "partly delivered"),
    "Hiç": ("hic", "teslim edilmedi", "teslim edilmemis", "teslim alinmadi", "teslim bekleniyor", "teslim bekliyor",
            "bekleniyor", "bekliyor", "beklemede", "sevk edildi", "yolda", "in transit", "acik", "open",
            "not delivered", "undelivered", "pending"),
    "Fazla": ("fazla", "fazla teslim", "fazla teslim edildi", "over delivered", "overdelivered", "over delivery"),
}
_FATURA_ESLERI = {
    "OK": ("ok", "tamam", "faturalandi", "faturalanmis", "tamamen faturalandi", "fatura kesildi", "fatura edildi",
           "fatura geldi", "fatura alindi", "faturali", "invoiced", "fully invoiced", "billed"),
    "Kısmen": ("kismen", "kismi", "kismi faturalandi", "kismen faturalandi", "kismi fatura", "eksik fatura",
               "partially invoiced", "partial"),
    "Hiç": ("hic", "faturalanmadi", "faturalanmamis", "fatura gelmedi", "fatura yok", "faturasiz",
            "fatura bekleniyor", "fatura bekliyor", "not invoiced", "uninvoiced", "pending"),
    "Fazla": ("fazla", "fazla faturalandi", "fazla fatura", "over invoiced"),
}
# Veri girişi (karar 2026-10-04): teklif Yükleme Tipi → nakliye_dahil | nakliye_haric | kendi_aracimiz | kargo.
# Eşanlam listesi VERİ TANIMIDIR (tek yer); tanınmayan değer NULL + ham değer teklifin extra'sında + unknown_status
# sayacı (sessiz düşme yok). "Kargo Karşı Ödemeli" de 'kargo' sınıfıdır.
YUKLEME_TIPLERI = ("nakliye_dahil", "nakliye_haric", "kendi_aracimiz", "kargo", "kargo_karsi_odemeli")
_YUKLEME_TIPI_ESLERI = {
    "nakliye_dahil": ("nakliye dahil", "nakliye dahildir", "navlun dahil", "nakliye fiyata dahil",
                      "freight included", "delivery included", "including freight", "incl freight"),
    "nakliye_haric": ("nakliye haric", "nakliye haricdir", "navlun haric", "nakliye alici", "nakliye aliciya ait",
                      "freight excluded", "excluding freight", "excl freight"),
    "kendi_aracimiz": ("kendi aracimiz", "kendi aracimizla", "kendi araci", "kendi aracimiz ile", "kendi nakliyemiz",
                       "own vehicle", "own transport"),
    "kargo": ("kargo", "kargo dahil", "kargo ile", "kargo haric", "courier"),
    # denetim şüphesi: karşı ödemeli = kargo bedelini ALICI öder → "kargo"dan AYRI değer (şart farkı notunda ayrışır)
    "kargo_karsi_odemeli": ("kargo karsi odemeli", "kargo karsi odeme", "kargo alici odemeli"),
}
_YUKLEME_TIPI_SOZLUK = {_norm_words(v): k for k, vs in _YUKLEME_TIPI_ESLERI.items() for v in vs}
_TESLIM_SOZLUK = {_norm_words(v): k for k, vs in _TESLIM_ESLERI.items() for v in vs}
_FATURA_SOZLUK = {_norm_words(v): k for k, vs in _FATURA_ESLERI.items() for v in vs}


def teslim_normalle(v: Any) -> Optional[str]:
    """Ham teslim durumu → 'OK'/'Kısmen'/'Hiç'/'Fazla'; boş ya da tanınmayan → None."""
    return _TESLIM_SOZLUK.get(_norm_words(v)) if v is not None and str(v).strip() else None


def yukleme_tipi_normalle(v: Any) -> Optional[str]:
    """Ham Yükleme Tipi → YUKLEME_TIPLERI'nden biri; boş ya da tanınmayan → None."""
    return _YUKLEME_TIPI_SOZLUK.get(_norm_words(v)) if v is not None and str(v).strip() else None


def teslim_gunu_degeri(v: Optional[float]) -> Tuple[Optional[float], bool]:
    """Teslim Günü sayısı → (değer, bilinmiyor_mu). ERP dökümlerinde "0" = bilinmiyor → NULL (0 gün DEĞİL)."""
    if v is None:
        return None, False
    if v == 0:
        return None, True
    return (int(v) if float(v).is_integer() else v), False


def fatura_pb_normalle(v: Any) -> Optional[str]:
    """Tur 48-L: ham fatura para birimi → KANONİK kod (sipariş PB'siyle AYNI tek yardımcı metrikler.para_birimi:
    TL/TRY/₺ → 'TL', '$' → 'USD' …). Boş ya da tanınmayan (eş anlamlı listesinde yok ve ISO 3 harf değil) → None."""
    if v is None or not str(v).strip():
        return None
    return _M.para_birimi(v) if _M.para_birimi_taninir(v) else None


# Tur 48-L: KDV durumu (1 = fatura birim fiyatı KDV dahil, 0 = hariç). Sayı 1/0 (Excel 1.0 dahil) da kabul.
# Tur 48-T (SARI-2): değer kümesi DAR — yalnız 0/1/Evet/Hayır/E/H/Dahil/Hariç/True/False; 18, 20, 0,2 gibi sayı (oran ya da
# tutar) → NULL + uyarı (unknown_status), sessizce Dahil/Hariç okunmaz.
_KDV_EVET = {"1", "evet", "e", "dahil", "true"}
_KDV_HAYIR = {"0", "hayir", "h", "haric", "false"}


def kdv_dahil_normalle(v: Any) -> Optional[int]:
    """Ham KDV durumu → 1 / 0; boş ya da tanınmayan → None (çağıran uyarı yazar — sessiz bozulma yok)."""
    if v is None or isinstance(v, bool):
        return None if v is None else int(v)
    if isinstance(v, (int, float)):
        return int(v) if v in (0, 1) else None
    ham = str(v).strip()
    if re.fullmatch(r"[01](?:[.,]0+)?", ham):
        return int(ham[0])
    w = _norm_words(ham)
    if not w:
        return None
    return 1 if w in _KDV_EVET else 0 if w in _KDV_HAYIR else None


def kdv_orani_normalle(v: Any) -> Optional[float]:
    """Tur 48-T: ham fatura KDV oranı → yüzde (0–100; "%20", "20", "18,5" → 20.0 / 18.5). Boş, sayı değil, aralık dışı ya da
    0 ile 1 arası (0,2: kesir mi yüzde mi belirsiz) → None (çağıran uyarı yazar — sessiz bozulma yok)."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        x = float(v)
    else:
        ham = str(v).strip().replace("%", "").replace(" ", "").replace(",", ".")
        if not re.fullmatch(r"\d+(?:\.\d+)?", ham):
            return None
        x = float(ham)
    if x != x or x < 0 or x > 100 or 0 < x < 1:
        return None
    return x


def fatura_normalle(v: Any) -> Optional[str]:
    """Ham fatura durumu → 'OK'/'Kısmen'/'Hiç'/'Fazla'; boş ya da tanınmayan → None."""
    return _FATURA_SOZLUK.get(_norm_words(v)) if v is not None and str(v).strip() else None


def _durum_esle(row: List, idx: Optional[int], normalle, alan: str, item_extra: Dict[str, Any],
                quality: Optional["QualityTracker"], row_no: Optional[int]) -> Optional[str]:
    ham = _str(row, idx)
    if not ham:
        return None
    d = normalle(ham)
    if d is None:
        item_extra[alan] = ham[:200]                      # ham değer kaybolmaz
        if quality is not None:
            quality.record("unknown_status", alan, row_no, ham[:80])
    return d


# ─── Serbest / tanınan alanlar (extra JSON) ──────────────────────────────────

SRC_SERBEST = "serbest"
SRC_TANINAN = "taninan"


def field_key(label: Any, idx: int) -> str:
    """Orijinal başlıktan kararlı anahtar: 'Proje Kodu' → 'proje_kodu'; boş başlık → 'sutun_<n>'."""
    k = _norm_words(label).replace(" ", "_")
    if not k:
        return f"sutun_{idx + 1}"
    # Uzun başlık kısaltılır; kararlılık ve teklik için tam metnin kısa özeti eklenir (KAPI, 3000 karakterlik anahtar önlemi)
    if len(k) > FREE_KEY_MAX:
        import hashlib
        k = k[:FREE_KEY_MAX - 9].rstrip("_") + "_" + hashlib.sha1(k.encode("utf-8")).hexdigest()[:8]
    return k


FREE_KEY_MAX = 60


def _extra_value(v: Any) -> Any:
    """Hücre değerini JSON'a sadık biçimde çevirir; boş hücre → None (anahtar hiç yazılmaz)."""
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, datetime.datetime):
        if v.time() == datetime.time(0, 0):
            return v.date().isoformat()
        return v.isoformat(sep=" ", timespec="seconds")
    if isinstance(v, (datetime.date, datetime.time)):
        return v.isoformat()
    if isinstance(v, (int, float)):
        return v
    s = str(v).strip()
    return s or None


def _dumps(d: Optional[Dict]) -> Optional[str]:
    return json.dumps(d, ensure_ascii=False, sort_keys=True) if d else None


def _loads(s: Optional[str]) -> Dict:
    if not s:
        return {}
    try:
        d = json.loads(s)
    except (TypeError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


# Hiyerarşik çiftler: üst anahtar bir satırda geldiyse alt anahtar o satırın değeriyle BİRLİKTE yazılır;
# satırda alt yoksa eski alt SİLİNİR (yoksa yeni gruba dosyada olmayan eski alt grup yapışır).
HIERARCHY_PAIRS = {"malzeme_grubu": "alt_grup"}


def _merge_extra(old: Optional[str], new: Dict) -> Optional[str]:
    """Var olan extra'nın üstüne yazar; yeni dosyada olmayan (boş) anahtarlar KORUNUR (başka içe
    aktarmanın verisi). İstisna: HIERARCHY_PAIRS — üst geldiyse alt birlikte yazılır/silinir."""
    if not new:
        return old
    d = _loads(old)
    for parent, child in HIERARCHY_PAIRS.items():
        if parent in new and child not in new:
            d.pop(child, None)
    d.update(new)
    return _dumps(d)


class ExtraPlan:
    """Bir içe aktarmanın extra planı: hangi sütun hangi varlığa hangi anahtarla yazılır + sayaçlar."""

    def __init__(self):
        # entity → [(key, idx, kind, label, source)]
        self.cols: Dict[str, List[Tuple[str, int, str, str, str]]] = {}
        self.counts: Dict[str, int] = {}
        self.meta: Dict[str, Dict[str, str]] = {}           # key → {label, entity, source}
        self.dropped: List[Dict[str, Any]] = []              # saklanmayan dolu sütunlar
        self.empty_unmapped = 0
        self._product_cache: Dict[int, Optional[str]] = {}

    def add(self, entity, key, idx, kind, label, source):
        self.cols.setdefault(entity, []).append((key, idx, kind, label, source))
        self.meta[key] = {"label": label, "entity": entity, "source": source}

    def values(self, row, entity, quality=None, row_no=None) -> Dict[str, Any]:
        out = {}
        for key, idx, kind, _label, _src in self.cols.get(entity, ()):
            if kind == "date":
                v = _date(row, idx, field=key, row_no=row_no, quality=quality)
            elif kind == "text":
                v = _extra_value(_val(row, idx))
                if isinstance(v, float) and v.is_integer():
                    v = int(v)                              # 1200.0 → "1200" (kod/ad alanı)
                v = str(v) if v is not None else None
            else:
                v = _extra_value(_val(row, idx))
            if v is not None:
                out[key] = v
        return out

    def count(self, *dicts):
        for d in dicts:
            for k in d or ():
                self.counts[k] = self.counts.get(k, 0) + 1

    def merge_product(self, conn, pid: Optional[int], new: Dict) -> bool:
        if not pid or not new:
            return False
        if pid not in self._product_cache:
            r = conn.execute("SELECT extra FROM products WHERE id=?", (pid,)).fetchone()
            self._product_cache[pid] = r[0] if r else None
        old = self._product_cache[pid]
        merged = _merge_extra(old, new)
        if merged != old:
            conn.execute("UPDATE products SET extra=? WHERE id=?", (merged, pid))
            self._product_cache[pid] = merged
        return True

    def free_fields(self) -> List[Dict[str, Any]]:
        return [{"key": k, "label": m["label"], "entity": m["entity"], "source": m["source"],
                 "rows": self.counts.get(k, 0)}
                for k, m in self.meta.items() if self.counts.get(k, 0) > 0]


def _to_idx(v) -> Optional[int]:
    if v is None or isinstance(v, bool):
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _resolve_free_keys(conn, entity: str, cols: List[Tuple[int, str]]) -> List[Tuple[int, str, str]]:
    """Eşlenmeyen sütunlara kararlı anahtar verir. Aynı varlıkta aynı başlık (normalize) daha önce
    kaydedildiyse AYNI anahtar; başka varlığın/tanınan alanın anahtarıyla çakışırsa `_2`, `_3`…"""
    reg = {r[0]: (r[1], r[2], r[3]) for r in conn.execute(
        "SELECT key, label, entity, source FROM field_registry")}
    used = set()
    out = []
    for idx, label in cols:
        base = field_key(label, idx)
        n = 1
        while True:
            cand = base if n == 1 else f"{base}_{n}"
            n += 1
            if cand in used or cand in RECOGNIZED_FIELDS:
                continue
            if cand in reg:
                r_label, r_entity, r_source = reg[cand]
                same = (r_entity == entity and r_source == SRC_SERBEST
                        and field_key(r_label, idx) == base)
                if not same:
                    continue
            break
        used.add(cand)
        out.append((idx, cand, label))
    return out


def _build_extra_plan(conn, data_type: str, mapping: Dict, headers: List[Any],
                      data_rows: List[List[Any]], store_unmapped: bool,
                      tam_adlar: Optional[Dict[str, str]] = None) -> ExtraPlan:
    """Tur 65-B: `tam_adlar` (kısa başlık → tam ad, Denk'in kendi dışa aktardığı Excel'in "Açıklamalar" sayfasından)
    YALNIZ serbest alanın adına uygulanır — eşleme, tanınan alan ve atılan sütunun adı değişmez. None → eski davranış."""
    plan = ExtraPlan()
    fields = DATA_TYPES[data_type]["fields"]
    for key in _RECOGNIZED_BY_TYPE.get(data_type, ()):
        idx = _to_idx(mapping.get(key))
        if idx is not None:
            spec = RECOGNIZED_FIELDS[key]
            plan.add(spec["entity"], key, idx, spec["kind"], spec["label"], SRC_TANINAN)

    mapped = {_to_idx(v) for k, v in mapping.items() if k in fields} - {None}
    ncols = max([len(headers)] + [len(r) for r in data_rows]) if (headers or data_rows) else 0
    filled = []
    for idx in range(ncols):
        if idx in mapped:
            continue
        rows_with_value = sum(1 for r in data_rows if _extra_value(_val(r, idx)) is not None)
        raw = headers[idx] if idx < len(headers) else None
        label = str(raw).strip() if raw is not None and str(raw).strip() else None
        if rows_with_value == 0:
            plan.empty_unmapped += 1                      # tamamen boş sütun yazılmaz
            continue
        if label is None or not _norm_words(label):     # boş ya da harf/rakamsız başlık
            # Başlıksız sütun serbest alan OLMAZ: 'sutun_<n>' anahtarı farklı dosyalarda ilgisiz veriyi
            # aynı alanda birleştirirdi. Atılmaz — yanıtta nedeniyle bildirilir.
            plan.dropped.append({"label": label or f"Sütun {idx + 1}", "column": idx + 1,
                                 "rows": rows_with_value, "reason": "başlıksız"})
            continue
        tam = tam_adlar.get(label) if tam_adlar else None
        # tam ad da başlık koşulunu taşımalı (harf/rakamsız tam ad başlıksız sütun korumasını aşmasın)
        filled.append((idx, tam if tam and _norm_words(tam) else label, rows_with_value))

    entity = FREE_ENTITY_BY_TYPE.get(data_type)
    if filled and entity and store_unmapped:
        for idx, key, label in _resolve_free_keys(conn, entity, [(i, lb) for i, lb, _n in filled]):
            plan.add(entity, key, idx, "raw", label, SRC_SERBEST)
    else:
        reason = ("store_unmapped=false" if entity else
                  "bu veri türünde serbest alan saklanamıyor")
        plan.dropped += [{"label": lb, "column": i + 1, "rows": n, "reason": reason}
                         for i, lb, n in filled]
    return plan


def _write_registry(conn, plan: ExtraPlan) -> None:
    now = datetime.datetime.now().replace(microsecond=0).isoformat(sep=" ")
    for f in plan.free_fields():
        conn.execute(
            "INSERT INTO field_registry(key, label, entity, source, first_seen, last_seen) "
            "VALUES(?,?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET last_seen=excluded.last_seen",
            (f["key"], f["label"], f["entity"], f["source"], now, now))


# ─── Upsert yardımcıları ──────────────────────────────────────────────────────

def _baglanabilir(*degerler: Optional[str]) -> None:
    """SQL'e bağlanamayan metin (eşsiz vekil karakter, ör. U+D800) SQLite'ta UnicodeEncodeError verir; önbellekli
    arama SQL'e gitmediği için aynı hatayı AYNI SIRAYLA burada üretir (satır hatası sessizce yutulmaz)."""
    for d in degerler:
        if d is not None:
            d.encode("utf-8")


class DokumAraligi:
    """Tur 80-A (madde 5): bir dökümün firma başına en eski / en yeni tarihi. Yer tutucu ve okunamayan tarih `_date`ten None gelir,
    aralığa girmez. Tarihsiz döküm (cari) kayıt yazmaz: NULL = doğrulanamadı, 0 ya da bugün değil."""

    def __init__(self):
        self.firmalar: Dict[int, List[Any]] = {}

    def ekle(self, company_id: Any, tarih: Optional[str]) -> None:
        if company_id is None or not tarih:
            return
        a = self.firmalar.get(company_id)
        if a is None:
            self.firmalar[company_id] = [tarih, tarih, 1]
            return
        a[0], a[1], a[2] = min(a[0], tarih), max(a[1], tarih), a[2] + 1

    def json_metni(self) -> Optional[str]:
        if not self.firmalar:
            return None
        return json.dumps([{"company_id": k, "en_eski": v[0], "en_yeni": v[1], "satir": v[2]}
                           for k, v in sorted(self.firmalar.items())], ensure_ascii=False)

    def yaz(self, conn, run_id: int) -> None:
        metin = self.json_metni()
        if metin is not None:
            conn.execute("UPDATE import_runs SET dokum_araliklari = ? WHERE id = ?", (metin, run_id))


def _aralik_isle(kimlik: Any, company_id: Any, tarih: Optional[str]) -> None:
    a = getattr(kimlik, "dokum_araligi", None)
    if a is not None:
        a.ekle(company_id, tarih)


class KimlikOnbellegi:
    """Tek içe aktarma işlemi (transaction) boyunca firma / tedarikçi / ürün arama tabloları (Tur 4 M5).

    Neden: `products.code`, `products.name`, `suppliers.name` üzerinde indeks YOK (şema değişikliği kapsam dışı);
    satır başı `WHERE code=?` tüm tabloyu tarıyordu (50.000 satırda ~35 sn). Tablolar işlem içinde BİR KEZ okunur,
    işlemin eklediği her kayıt anında sözlüğe işlenir.

    T13A: karşılaştırma ham metinle DEĞİL kimlik anahtarıyla (`app/services/kimlik.py`: kod/VKN/firma kodu/numara
    `numara_anahtari`, ad `ad_anahtari`) yapılır; saklanan değer ham kalır. Aynı anahtara düşen birden çok mevcut
    kayıtta en küçük id seçilir ve anahtar ÇİFT sayılır (`yazim_farki_cift`); birleştirme yapılmaz. Önbelleksiz
    çağrı da bu sınıftan geçer (tek kural). `numara()`: sipariş/talep/teklif/cari numarası firma içinde aynı kuralla
    mevcut yazıma çözülür. İçe aktarma bu tablolarda yalnız EKLER
    (silme/ad-kod güncellemesi yok; replace modu yalnız sipariş/kalem/talep/teklif/cari siler) → sözlük bayatlamaz.
    T12C: tedarikçinin BOŞ VKN'si doldurulabilir (`tedarikci_doldur`); ad hiç değişmez.
    T12F: bu yüklemede DOLDURULAN VKN `_ted_vkn`e İŞLENMEZ — kimlik eşleşmesi yalnız yükleme öncesi VKN'ler ve bu
    yüklemede açılan tedarikçilerle yapılır (doldurma ile eşleşme aynı dosyada birbirini beslemez). `vkn_cakisan`:
    dosya ön taramasında birden çok FARKLI tedarikçi adıyla gelen VKN'ler — bunlarla doldurma yapılmaz, yeni açılan
    tedarikçiye yazılmaz (çatışma sayılır); yükleme öncesi DB'de kayıtlıysa eşleşme değişmez."""

    def __init__(self, conn):
        self.conn = conn
        self._firma: Optional[AnahtarliSozluk] = None
        self._ted_vkn: Optional[AnahtarliSozluk] = None
        self._ted_ad: Optional[AnahtarliSozluk] = None
        # KPI H2 / Tur 82: tedarikçi (cari) kodu FİRMA KAPSAMLI — (firma kimliği, kod anahtarı) → tedarikçi
        # (`tedarikci_firma_kodlari`; Canias'ta aynı kod başka firmada başka şirkettir). Geçerli VKN'den sonra.
        self._firma_kod: Optional[Dict[Tuple[int, str], int]] = None
        self._firma_kod_tablo = False       # tablo yoksa (yalnız SCHEMA ile kurulmuş eski/sınama DB'si) kodla bağ yok
        self._ted_firma_kodlari: Dict[Tuple[int, int], set] = {}   # ters dizin: (firma, tedarikçi) → kod anahtarları
        self._urun_kod: Optional[AnahtarliSozluk] = None
        self._urun_ad_kod: Optional[AnahtarliSozluk] = None
        self._numara: Dict[Tuple, AnahtarliSozluk] = {}
        # Tur 15B: birleşme takma adları (varlik, ("ad"|"kod", anahtar)) → kalan kimlikleri; bu yüklemede takma adla
        # bağlanan satır sayısı (yanıtta `takma_adla_eslesen`, tür başına)
        self._takma: Optional[Dict[Tuple, set]] = None
        self.takma_adla_eslesen: Dict[str, int] = {"tedarikci": 0, "urun": 0}
        # T12C: normal içe aktarmada mevcut tedarikçinin boş VKN/kodu dolduruldu mu, dolu değerle çatıştı mı
        self.tedarikci_doldurulan = 0
        # Tur 82: aday cari kod önekleri — ayar yükleme BAŞINDA bir kez okunur (yanıt bağlantı kapandıktan sonra da
        # önekleri verir) · aday kodlu satırlar (satır no; numarasız çağrı sayaçta)
        self._aday_onekleri: Optional[Tuple[str, ...]] = aday_onekleri_oku(conn)
        self._aday_satirlar: set = set()
        self._aday_satirsiz = 0
        # Tur 82 (D5a): eşlemeyi yazan yükleme — `tedarikci_firma_kodlari.import_run_id` (geri almada o yüklemenin
        # eşlemesi silinir). Önbelleği açan içe aktarma gerçek yükleme kimliğini verir; kuru koşu / kayıtsız çağrı None.
        self.run_id: Optional[int] = None
        self._ted_catisma: set = set()      # (tedarikçi id, alan, dosyadaki değer) — satır başı değil tekil sayılır
        self._ted_firma_kod: Dict[Tuple[Any, int], str] = {}   # (firma, tedarikçi) → bu yüklemedeki ilk cari kod anahtarı
        self.vkn_cakisan: set = set()       # T12F: dosyada birden çok farklı tedarikçi adıyla gelen VKN (ön tarama)
        # T17C (K5): VKN anahtarı → dosyadaki EN SIK ad yazımı (eşitse ilk görülen). Yeni tedarikçi bu adla açılır; satır
        # sırası kimliği/adı değiştirmez. VKN her zaman önce: aynı VKN'nin tüm yazımları tek tedarikçi.
        self.vkn_ad: Dict[str, str] = {}
        # T17C (K5): yükleme öncesi bilinmeyen VKN → dosyada o VKN'yle gelen adların eşleştiği MEVCUT VKN'siz tedarikçi
        # (en çok satırla eşleşen, eşitse en küçük kimlik). Aynı VKN'nin tüm yazımları bu kayda bağlanır; satır sırası
        # sonucu değiştirmez (T12F kararlılık ilkesi korunur).
        self.vkn_sahip: Dict[str, int] = {}
        # Tur 77: firma başına tesis sözlüğü (kimlik firma + anahtar; çıplak kodla eşleşme yok), yükleme sonunda bir kez
        # yazılacak açıklamalar. `ad_panel`e ASLA yazılmaz.
        self._tesis: Dict[int, "AnahtarliSozluk"] = {}
        self.yeni_tesis = 0
        self.yeni_firma: set = set()
        self.firma_aciklama = tesis_cekirdek.aciklama_toplayici()
        self.firma_ad_guncelle = False   # mevcut firma adı: yalnız kolon başlığı `firma açıklaması` ise (`_firma_basligi_mi`)
        self.firma_ad_takma = False      # yeni firma adı tek değer kuralı: başlık firma adı takma adlarından biriyse
        self.tesis_sifir: Dict[int, int] = {}   # company_id → `0` kodlu satır sayısı (`tesis_kodu_sifir`)
        self.tesis_bos_firmalar: set = set()  # dosyada tüm Tesis Kodu hücreleri boş olan mevcut firmalar (`_tesis_bos_firmalar`)
        self.tesis_etiket_kol: Optional[int] = None   # kod eşli birleştirmede "Tesis" (etiket) sütunu (`_karisik_ozet_satiri`)
        self.tesis_aciklama = tesis_cekirdek.aciklama_toplayici()
        # T17C (K6): kodsuz teklif satırı → aynı firma + dahili no içinde aynı adlı kodlu ürün. Dosya ön taraması
        # ((firma, dahili no, ad) anahtarı → {kod anahtarı: ham kod}) + DB'deki mevcut teklifler (firma, dahili no başına).
        self.teklif_kodlari: Dict[Tuple, Dict[str, str]] = {}
        self._db_teklif_kodlari: Dict[Tuple, Dict[str, Dict[str, str]]] = {}
        self.teklif_kod_tamamlanan = 0     # kodsuz satır tek kodlu ürüne bağlandı
        self.teklif_kodsuz_belirsiz = 0    # aynı adla birden çok farklı kod → bağlanmadı (ayrı grup kalır)
        # T13F ş2: anahtarla (birebir değil) eşleşen numara / firma kodu → kalite `yazim_farkiyla_eslesen` (tür başına)
        self.kalite: Optional["QualityTracker"] = None
        self.satir_no: Optional[int] = None

    def ted_vkn_uyumlu(self, sid: int, vkey: Optional[str]) -> bool:
        """T17C (K5): ad eşleşmesiyle bulunan tedarikçi, satırın VKN'siyle çelişmiyor mu (kaydın VKN'si boş ya da aynı).
        Birebir ad eşleşmesi FARKLI dolu VKN'yi ezmez — başka VKN = başka şirket."""
        if vkey is None:
            return True
        r = self.conn.execute("SELECT vkn FROM suppliers WHERE id=?", (sid,)).fetchone()
        v = numara_anahtari(kimlik_vkn(r[0])) if r is not None else None      # KPI H1: yer tutucu VKN çelişki değil
        return v is None or v == vkey

    def teklif_kodu(self, firma: Any, req: Any, urun: Any, kod: Any, say: bool = True) -> Any:
        """T17C (K6): teklif satırının ürün kimliği için kod. Kod doluysa kendisi. Kodsuzsa aynı firma + dahili no
        içinde AYNI ADLI (ad_anahtari) kodlu ürünün kodu: önce teklifler (dosya + DB), onlarda yoksa siparişler (DB).
        Tek farklı kod varsa o; birden çoksa BAĞLANMAZ (belirsiz, sayılır); hiç yoksa kodsuz kalır. Saklanan teklif
        satırının ham kodu değişmez."""
        if kod is not None and str(kod).strip():
            return kod
        ak = ad_anahtari(urun)
        if ak is None or not req or not firma:
            return kod
        rk = numara_anahtari(req)
        adaylar = dict(self.teklif_kodlari.get((numara_anahtari(str(firma).strip().upper()), rk, ak), {}))
        cid = self.firma_bak(firma)
        if cid is not None and rk is not None:
            d = self._db_teklif_kodlari.get((cid, rk))
            if d is None:     # yükleme öncesi DB durumu (ön taramada okunur, yazımda aynısı kullanılır)
                from app.services.analytics.tasarruf import teklif_talep_anahtar_sql   # T37D kalem bağı; yerel: modül döngüsü
                d = self._db_teklif_kodlari[(cid, rk)] = {"q": defaultdict(dict), "s": defaultdict(dict)}
                for tur, sql in (("q", "SELECT p.name, p.code FROM quotes q JOIN products p ON p.id = q.product_id "
                                       "WHERE q.company_id=? AND q.internal_req_key=? AND p.code IS NOT NULL"),
                                 ("s", "SELECT p.name, p.code FROM purchase_orders po "
                                       "JOIN order_items oi ON oi.order_id = po.id JOIN products p ON p.id = oi.product_id "
                                       f"WHERE po.company_id=? AND {teklif_talep_anahtar_sql()}=? "
                                       "AND p.code IS NOT NULL")):
                    for ad, kd in self.conn.execute(sql, (cid, rk)):
                        a2, k2 = ad_anahtari(ad), numara_anahtari(kd)
                        if a2 is not None and k2 is not None:
                            d[tur][a2].setdefault(k2, str(kd).strip())
            for k2, ham in d["q"].get(ak, {}).items():
                adaylar.setdefault(k2, ham)
            # Kademe 2: teklif grubunda kodlu kardeş yoksa aynı firma + dahili no'lu SİPARİŞ kalemleri (teklif ↔ sipariş
            # bağı da bu anahtarla kurulur; bağlanmazsa grup yanlışlıkla "siparişsiz" görünür). Teklif kardeşi varsa
            # sipariş bakılmaz (siparişte aynı adlı başka kodlu ürün, teklif grubunun kararını bozmaz).
            if not adaylar:
                adaylar = dict(d["s"].get(ak, {}))
        if len(adaylar) == 1:
            if say:
                self.teklif_kod_tamamlanan += 1
            return next(iter(adaylar.values()))
        if len(adaylar) > 1 and say:
            self.teklif_kodsuz_belirsiz += 1
        return kod

    def yazim_farki(self, tur: str, ham: Any, bulunan: Any) -> None:
        """T13F ş2: `ham` mevcut kayda YALNIZ kimlik anahtarıyla (yazım farkıyla) bağlandı — sayılır + örneklenir.
        Engel değil: satır yazılır (sipariş no'da tedarikçi koruması ayrıca `_numara_cakismasi`)."""
        if self.kalite is not None:
            self.kalite.record("yazim_farkiyla_eslesen", tur, self.satir_no, f"{ham} = {bulunan}")

    def _sozlukler(self) -> List["AnahtarliSozluk"]:
        return [d for d in (self._firma, self._ted_vkn, self._ted_ad, self._urun_kod, self._urun_ad_kod,
                            *self._numara.values()) if d is not None]

    def yazim_farki_cift(self) -> int:
        """T13A: bu yüklemede rastlanan, yazım farkıyla ÇİFT kayıtlı anahtar sayısı (aynı anahtara düşen birden çok
        mevcut kayıt — en küçük kimlikli olan seçildi, diğerleri birleştirilmedi)."""
        return sum(len(d.rastlanan) for d in self._sozlukler())

    def tesis_bak(self, company_id: int, kod: Any) -> Tuple[Optional[int], str]:
        """Tur 77: bu firmanın tesisi (yoksa açılır). Yazım farkı ("1" = "01") mevcut sayaca işlenir."""
        sozluk = self._tesis.get(company_id)
        if sozluk is None:
            sozluk = self._tesis[company_id] = AnahtarliSozluk(numara_anahtari)
            for i, k in self.conn.execute("SELECT id, tesis_kodu FROM main.tesisler WHERE company_id=? ORDER BY id",
                                          (company_id,)):
                sozluk.yukle(k, i)
        tid, durum = tesis_cekirdek.tesis_bak(self.conn, sozluk, company_id, kod)
        if durum == "yeni":
            self.yeni_tesis += 1
        elif durum == "yazim_farki":
            r = self.conn.execute("SELECT tesis_kodu FROM main.tesisler WHERE id=?", (tid,)).fetchone()
            self.yazim_farki("tesis_kodu", kod, r[0] if r else tid)
        return tid, durum

    def firma(self) -> "AnahtarliSozluk":
        if self._firma is None:
            self._firma = AnahtarliSozluk(numara_anahtari)
            for i, code in self.conn.execute("SELECT id, code FROM companies ORDER BY id"):
                self._firma.yukle(code, i)
        return self._firma

    def tedarikci(self) -> Tuple["AnahtarliSozluk", "AnahtarliSozluk"]:
        if self._ted_ad is None:
            self._ted_vkn, self._ted_ad = AnahtarliSozluk(numara_anahtari), AnahtarliSozluk(ad_anahtari)
            for i, name, vkn in self.conn.execute("SELECT id, name, vkn FROM suppliers ORDER BY id"):
                self._ted_ad.yukle(name, i)
                if vkn_gecerli_mi(vkn):          # KPI H1: yer tutucu / sağlamasız VKN kimlik değil
                    self._ted_vkn.yukle(vkn, i)
        return self._ted_vkn, self._ted_ad

    def firma_kodlari(self) -> Dict[Tuple[int, str], int]:
        """Tur 82: (firma kimliği, kod anahtarı) → tedarikçi — `tedarikci_firma_kodlari` bir kez okunur, bu yüklemede
        yazılan eşleme anında işlenir (`tedarikci_kodu_esle`). `suppliers.supplier_code` kimlik DEĞİL, gösterimdir."""
        if self._firma_kod is None:
            self._firma_kod = {}
            self._firma_kod_tablo = self.conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='tedarikci_firma_kodlari'").fetchone() is not None
            if self._firma_kod_tablo:
                for c, k, s in self.conn.execute("SELECT company_id, kod_anahtari, supplier_id FROM tedarikci_firma_kodlari"):
                    self._firma_kod[(c, k)] = s
                    self._ted_firma_kodlari.setdefault((c, s), set()).add(k)
        return self._firma_kod

    def tedarikci_firma_kodlari(self, firma: Optional[int], sid: Optional[int]) -> set:
        """Tur 82: tedarikçinin bu firmadaki kod anahtarları (ters dizin; eşleme yazımıyla güncel)."""
        self.firma_kodlari()
        return self._ted_firma_kodlari.get((firma, sid), set())

    def tedarikci_kod_bak(self, firma: Optional[int], kod: Any) -> Optional[int]:
        """KPI H2 / Tur 82: tedarikçi (cari) kodu → kayıt, YALNIZ AYNI FİRMADA o kodla daha önce görülmüş tedarikçi
        (sipariş, teklif ve cari hattı bu işlevden geçer). Firma bilinmiyorsa (yeni firma / firmasız çağrı) kodla bağ yok.
        Kimlik sırası: geçerli VKN → firma + cari kod → ad. Aday önekli kodla ARANMAZ (`tedarikci_kodu`)."""
        k = tedarikci_kod_anahtari(self.tedarikci_kodu(kod))
        if firma is None or k is None:
            return None
        return self.firma_kodlari().get((firma, k))

    def aday_onekleri(self) -> Tuple[str, ...]:
        """Tur 82: aday cari kod önekleri (anahtar biçiminde) — ayar bu yüklemede BİR kez okunur (`aday_onekleri_oku`)."""
        if self._aday_onekleri is None:
            self._aday_onekleri = aday_onekleri_oku(self.conn)
        return self._aday_onekleri

    def tedarikci_kodu(self, kod: Any, say: bool = False) -> Optional[str]:
        """Tur 82 — tedarikçi (cari) kodunun kimlik olarak KABUL kapısı (TEK karar yeri: arama `tedarikci_kod_bak`,
        eşleme `tedarikci_kodu_esle`, `suppliers.supplier_code` yazımı `_get_or_create_supplier` / `tedarikci_doldur` /
        yeniden eşleme, eski teklif kimliği). Dönen: kırpılmış ham kod; boş ya da ADAY önekli (`settings.
        aday_cari_onekleri`) kod → None (kod yokmuş gibi). `say=True` (satır başı tek çağrı, `_get_or_create_supplier`):
        aday kodlu satır `aday_cari_kod` sayacına girer (satır numarasıyla tekil)."""
        if kod is None or not str(kod).strip():
            return None
        s = str(kod).strip()
        k = numara_anahtari(s)
        if k is None or not any(k.startswith(o) for o in self.aday_onekleri()):
            return s
        if say:
            if self.satir_no is None:
                self._aday_satirsiz += 1
            else:
                self._aday_satirlar.add(self.satir_no)
        return None

    def aday_cari_kod(self) -> int:
        """Tur 82: aday önekli tedarikçi kodu taşıyan satır sayısı (yanıtta `aday_cari_kod`)."""
        return len(self._aday_satirlar) + self._aday_satirsiz

    def urun(self) -> Tuple["AnahtarliSozluk", "AnahtarliSozluk"]:
        if self._urun_kod is None:
            self._urun_kod, self._urun_ad_kod = AnahtarliSozluk(numara_anahtari), AnahtarliSozluk(_urun_ad_kod_anahtari)
            for i, name, code in self.conn.execute("SELECT id, name, code FROM products ORDER BY id"):
                if code is not None:
                    self._urun_kod.yukle(code, i)
                self._urun_ad_kod.yukle((name, code), i)
        return self._urun_kod, self._urun_ad_kod

    def takma_ad(self, varlik: str, ad: Optional[str], kod: Optional[str] = None,
                 vkn: Optional[str] = None, say: bool = True) -> Optional[int]:
        """Tur 15B: birebir ve anahtar eşleşmesi bulamayan yazım → birleşme takma adı (Veri düzeltme birleştirmesi,
        `birlesme_takma_adlari`). Arama anahtarı: ürün KODLUYSA yalnız kod anahtarı, kodsuzsa ad anahtarı (kod önceliği
        `_get_or_create_product` ile aynı); tedarikçide ad anahtarı. Aynı anahtar birden çok farklı kayda bağlıysa
        BELİRSİZ → None (sessiz seçim yok, yeni kayıt açılır). Tedarikçide VKN önce gelir: satırın VKN'si kalanın DOLU
        VKN'sinden farklıysa takma ad kullanılmaz (takma ad VKN'yi ezmez). Kalan artık yoksa None."""
        if self._takma is None:
            self._takma = defaultdict(set)
            if self.conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='birlesme_takma_adlari'"
                                 ).fetchone():
                for v, a, k, kid in self.conn.execute(
                        "SELECT varlik, ad_anahtari, kod_anahtari, kalan_id FROM birlesme_takma_adlari"):
                    self._takma[(v, ("kod", k) if v == "urun" and k is not None else ("ad", a))].add(kid)
        k = numara_anahtari(kod) if varlik == "urun" else None
        anahtar = ("kod", k) if k is not None else ("ad", ad_anahtari(ad))
        if anahtar[1] is None:
            return None
        ids = self._takma.get((varlik, anahtar))
        if not ids or len(ids) != 1:
            return None
        kid = next(iter(ids))
        tablo = "suppliers" if varlik == "tedarikci" else "products"
        r = self.conn.execute(f"SELECT {'vkn' if varlik == 'tedarikci' else 'id'} FROM {tablo} WHERE id=?",
                              (kid,)).fetchone()
        if r is None:
            return None
        if varlik == "tedarikci" and kimlik_vkn(vkn) is not None and kimlik_vkn(r[0]) is not None \
                and numara_anahtari(r[0]) != numara_anahtari(vkn):          # KPI H1: yalnız geçerli VKN'ler
            return None
        if say:
            self.takma_adla_eslesen[varlik] += 1
        return kid

    def _numara_sozlugu(self, tablo: str, alan: str, company_id: Optional[int],
                        source: Optional[str]) -> "AnahtarliSozluk":
        anahtar = (tablo, alan, company_id, source)
        d = self._numara.get(anahtar)
        if d is None:
            fn = _NUMARA_ALANLARI[(tablo, alan)]           # KeyError: SQL'e yalnız sabit adlar girer
            d = self._numara[anahtar] = AnahtarliSozluk(fn)
            if company_id is None:                       # henüz açılmamış firma: mevcut numarası yok
                return d
            kosul, prm = "company_id=?", [company_id]
            if source is not None:
                kosul += " AND source=?"
                prm.append(source)
            for deger, _ in self.conn.execute(
                    f"SELECT {alan}, MIN(id) AS mid FROM {tablo} WHERE {kosul} AND {alan} IS NOT NULL "
                    f"GROUP BY {alan} ORDER BY mid", prm):
                d.yukle(deger, deger)
        return d

    def numara(self, tablo: str, alan: str, company_id: Optional[int], ham: Optional[str],
               source: Optional[str] = None) -> Optional[str]:
        """T13A: dosyadaki ham numara → aynı FİRMADA (sipariş: + aynı kaynakta) mevcut yazım. Önce BİREBİR (bugünkü
        davranış), yoksa kimlik anahtarı eşit mevcut yazım; o da yoksa ham değerin kendisi (sonraki satırlar için
        kaydedilir). SQL aramaları dönen değerle `=` yapılır: yeni kayıt dosyadaki yazımla saklanır, mevcut kayda
        bağlanan satır mevcut yazımı kullanır. Numara başka firmada eşleşmez. Aynı anahtarda birden çok mevcut yazım
        varsa en küçük kimlikli kaydınki seçilir (çift sayılır)."""
        if ham is None or numara_anahtari(ham) is None:
            return ham
        d = self._numara_sozlugu(tablo, alan, company_id, source)
        if ham in d:
            bulunan = d[ham]
            if ham not in d.birebir:
                self.yazim_farki(alan, ham, bulunan)
            return bulunan
        d.setdefault(ham, ham)
        return ham

    # ─── Ön tarama (teklif grubu): YALNIZ bakar — kayıt açmaz, sayaç işlemez ──────
    def firma_bak(self, code: Optional[str]):
        if not code:
            return None
        return self.firma().bak(str(code).strip().upper())

    def teklif_grubu_bak(self, rfq, req, firma, tedarikci, urun, vkn=None, kod=None, ted_kod=None) -> Tuple:
        """Teklif satırının grup kimliği, satır yazılmadan (dosya ön taramasında): her öğe mevcut kayda çözülürse
        ("id", değer), çözülmezse ("k", kimlik anahtarı) — yeni kayıtlar yazılırken aynı anahtarlı yazımlar tek kayda
        düştüğü için bu, döngüdeki çözümle BİREBİR aynı gruplamayı verir (birebir-önce + anahtar kuralı ortak)."""
        cid = self.firma_bak(firma)

        def nb(alan, v):
            if v is None or numara_anahtari(v) is None:
                return ("k", None)
            x = self._numara_sozlugu("quotes", alan, cid, None).bak(v) if cid is not None else None
            return ("id", x) if x is not None else ("k", _NUMARA_ALANLARI[("quotes", alan)](v))

        by_vkn, by_ad = self.tedarikci()
        by_kod, by_ad_kod = self.urun()
        # Tur 13: satır yazımıyla aynı sıra — tedarikçi önce VKN sonra ad; ürün önce kod, (ad, kod), kodsuz ad
        vkn = kimlik_vkn(vkn)                                           # KPI H1: yer tutucu VKN kimlik değil
        kod = self.teklif_kodu(firma, req, urun, kod, say=False)          # T17C (K6): satır yazımıyla aynı kod
        kod = str(kod).strip() if kod and str(kod).strip() else None
        sid = by_vkn.bak(vkn) if vkn else None
        vkey = numara_anahtari(vkn) if vkn else None
        if sid is None and vkey is not None:
            sid = self.vkn_sahip.get(vkey)                              # T17C (K5): satır yazımıyla aynı sahip
        if sid is None and tedarikci_kod_anahtari(ted_kod) is not None:  # Tur 82: satır yazımıyla aynı sıra — VKN →
            s3 = self.tedarikci_kod_bak(cid, ted_kod)                     # firma + cari kod (yalnız okunur) → ad
            if s3 is not None and self.ted_vkn_uyumlu(s3, vkey):
                sid = s3
        if sid is None and tedarikci:
            s2 = by_ad.bak(tedarikci)
            if s2 is not None and self.ted_vkn_uyumlu(s2, vkey):      # T17C (K5): ad farklı dolu VKN'yi ezmez
                sid = s2
        if sid is None and tedarikci:        # Tur 15B: satır yazımıyla aynı sıra — takma ad en son (sayılmaz)
            sid = self.takma_ad("tedarikci", str(tedarikci).strip(), vkn=vkn, say=False)
        # Tur 82: teklif hattı kodu YALNIZ OKUR (eşleme yazmaz) → çözülmeyen kod grup anahtarına GİRMEZ: satır yazımı
        # yeni tedarikçiyi koda göre açmaz, adla açar — aynı ad + farklı (eşlemesiz) kod = tek tedarikçi, tek grup
        ted = ("id", sid) if sid is not None else (("v", vkey) if vkey else ("k", ad_anahtari(tedarikci)))
        pid = by_kod.bak(kod) if kod and numara_anahtari(kod) is not None else None
        if pid is None and urun:
            pid = (by_ad_kod.bak((urun, kod)) if kod else None) or by_ad_kod.bak((urun, None))
        if pid is None and urun:
            pid = self.takma_ad("urun", str(urun).strip(), kod, say=False)
        return (nb("rfq_no", rfq), nb("internal_req_no", req),
                ("id", cid) if cid is not None else ("k", numara_anahtari(firma)),
                ted,
                ("id", pid) if pid is not None else (("kod", numara_anahtari(kod)) if kod else ("k", ad_anahtari(urun))))


def _siparis_no_anahtari(v: Any) -> Optional[str]:
    # Tur 13 (KAPI, T13A sapma 1 geri alındı): sipariş no da diğer numaralar gibi baştaki sıfırı yok sayar — Excel sayı
    # hücresi "0000000020"yi 20 yapar; aynı ERP siparişi iki biçimde gelebilir. Farklı siparişin üzerine yazmayı
    # `_numara_cakismasi` önler (yalnız anahtarla eşleşmede tedarikçi olumlu doğrulanmazsa satır reddedilir).
    return numara_anahtari(v)


def _numara_cakismasi(conn, existing, ad: Optional[str], vkn: Optional[str]) -> Optional[str]:
    """YALNIZ anahtarla (birebir değil) bulunan mevcut sipariş için: tedarikçi OLUMLU doğrulanmalı (T13F 1a, KAPI —
    fail-closed). İki tarafta da VKN varsa VKN anahtarı, yoksa iki tarafta da ad varsa ad anahtarı eşit olmalı.
    Dönen: None = aynı tedarikçi doğrulandı (satır yazılır) · "tedarikçi farklı" · "tedarikçi doğrulanamadı" (dosyada
    tedarikçi yok/boş/eşlenmemiş ya da mevcut siparişin tedarikçisi NULL) — ikisinde de satır YAZILMAZ."""
    if existing is None:
        return None
    r = conn.execute("SELECT s.name, s.vkn FROM purchase_orders po LEFT JOIN suppliers s ON s.id = po.supplier_id "
                     "WHERE po.id=?", (existing["id"],)).fetchone()
    m_ad, m_vkn = (r["name"], r["vkn"]) if r is not None else (None, None)
    d_vkn, e_vkn = numara_anahtari(kimlik_vkn(vkn)), numara_anahtari(kimlik_vkn(m_vkn))     # KPI H1: geçerli VKN
    if d_vkn and e_vkn:
        return None if d_vkn == e_vkn else "tedarikçi farklı"
    d_ad, e_ad = ad_anahtari(ad), ad_anahtari(m_ad)
    if d_ad and e_ad:
        return None if d_ad == e_ad else "tedarikçi farklı"
    return "tedarikçi doğrulanamadı"


# T13A: numara çözümü yapılan (tablo, alan) → anahtar işlevi. SQL'e yalnız bu sabit adlar girer
_NUMARA_ALANLARI = {("purchase_orders", "order_no"): _siparis_no_anahtari,
                    ("purchase_orders", "internal_req_no"): numara_anahtari,
                    ("requisitions", "req_no"): numara_anahtari,
                    ("quotes", "internal_req_no"): numara_anahtari,
                    ("quotes", "rfq_no"): numara_anahtari,
                    ("ledger_balances", "cari_code"): numara_anahtari}


def _anahtar_ihlali(e: Exception) -> bool:
    """T13K: hata kalıcı numara anahtarının veritabanı tekilliğinden mi (UNIQUE(firma[, kaynak], order/req/cari_key))?"""
    m = str(e)
    return "UNIQUE" in m and any(f".{k}" in m for k in ("order_key", "req_key", "cari_key"))


# T13K öncesi tekillik (ham numara) — ihlal metni bu kısıtla bildirilir (eski davranış, aynı hata metni)
_HAM_UNIQUE = {"purchase_orders": ("order_no", "company_id", "source"), "requisitions": ("req_no", "company_id"),
               "ledger_balances": ("cari_code", "company_id")}


def _anahtar_hatasi(conn, e: Exception, tablo: str, esit: Dict[str, Any], haric_id, kosul: Optional[str] = None
                    ) -> None:
    """IntegrityError'ı sınıflar. Kimlik anahtarı tekilliği DEĞİLSE yeniden fırlatır. Ham numara BİREBİR başka kayıtta
    da varsa ihlal T13K öncesi UNIQUE(ham numara) ihlalidir (SQLite hangi dizini önce bildirirse bildirsin) → satır
    hatası olarak kalır, eski metinle. Dönerse: yalnız anahtar çakışması → çağıran satırı reddeder + sayar."""
    if not _anahtar_ihlali(e):
        raise e
    q = " AND ".join(f"{k}=?" for k in esit)
    if tablo == "purchase_orders":
        q += f" AND {TIPSIZ_SIPARIS_SQL if kosul is None else kosul}"
    if conn.execute(f"SELECT 1 FROM {tablo} WHERE {q} AND id IS NOT ? LIMIT 1",
                    [*esit.values(), haric_id]).fetchone() is not None:
        raise sqlite3.IntegrityError("UNIQUE constraint failed: " +
                                     ", ".join(f"{tablo}.{c}" for c in _HAM_UNIQUE[tablo])) from e


def _anahtar_reddi(quality, alan: str, row_no, ham, anahtar) -> str:
    """T13K: tekillik ihlali sessizce yutulmaz — satır YAZILMAZ ve numara çakışması olarak sayılır/örneklenir."""
    if quality is not None:
        quality.record("numara_cakismasi", alan, row_no,
                       f"{ham} = anahtar {anahtar} bu firmada başka kayıtta (veritabanı tekilliği)")
    return "skip"


# Güncellemede kimlik anahtarı yalnız BOŞ ve çakışma işaretsiz satıra yazılır (ham numara güncellemede değişmez;
# işaretli satırın anahtarı başka kayıttadır — yazılsa tekillik ihlali olurdu).
# T29A: tipsiz (eski) biçimli sipariş kaydı — anahtarı boş (çakışma işaretli eski kayıt) ya da ayraç taşımıyor
TIPSIZ_SIPARIS_SQL = f"(order_key IS NULL OR instr(order_key, '{SIPARIS_TIP_AYRACI}') = 0)"


def siparis_tip_anahtari(row: List, mapping: Dict[str, Optional[int]]) -> Optional[str]:
    """Satırın sipariş tipi anahtarı — tip EŞLENMEMİŞ ya da boşsa None (kimlik eski (firma, no) biçiminde kalır)."""
    idx = mapping.get("order_type")
    if idx is None:
        return None
    return numara_anahtari(_str(row, idx), bastaki_sifir=False)


def anahtar_tipi(anahtar: Any) -> Optional[str]:
    """Saklı sipariş anahtarındaki tip anahtarı (tipsiz biçimde None)."""
    return anahtar.split(SIPARIS_TIP_AYRACI, 1)[1] if tipli_anahtar_mi(anahtar) else None


class SiparisKimlikBicimiReddi(KaynakHatasi):
    """T29A: dosya ile veritabanı aynı sipariş numarasını farklı kimlik biçiminde (tipli / tipsiz) taşıyor — yazılırsa
    aynı kalemler iki siparişte sayılır. Önizleme ve uygulama reddedilir, hiçbir şey yazılmaz."""


def siparis_kimlik_bicimi_kontrol(conn, kimlik, data_rows, mapping: Dict[str, Optional[int]],
                                  match_key: str = "order_no") -> None:
    """T29A eski veri güvenliği (kural b): (firma, numara) başına dosyadaki biçimler {tipli, tipsiz} ile veritabanındaki
    biçimler karşılaştırılır. ÇİFT SAYIM riski = veritabanında tipsiz kayıt var, dosya o numarayı YALNIZ tipli getiriyor
    (eski katlanmış sipariş dokunulmadan kalır, tipli kopyası açılır) ya da tersi. Dosya aynı numarayı iki biçimde de
    getiriyorsa iki kayıt da bu yüklemede yenilenir → risk yok. Eski kayıt biçim göçüyle tipliye ÇEVRİLMEZ: katlanmış
    siparişin kalemleri hangi belgeye ait bilinemez (kalem tip taşımaz) → garanti verilemez."""
    no_alan, db_no = (("internal_req_no", "internal_req_no") if match_key == "internal_req_no"
                      else ("order_no", "order_no"))
    if mapping.get(no_alan) is None or mapping.get("company_code") is None:
        return
    dosya: Dict[Tuple[int, str], List[Any]] = {}
    for row in data_rows:
        no = numara_anahtari(_str(row, mapping.get(no_alan)))
        cid = kimlik.firma_bak(_str(row, mapping.get("company_code"))) if no is not None else None
        if cid is None:
            continue
        f = dosya.setdefault((cid, no), [False, False, _str(row, mapping.get("company_code")), _str(row, mapping[no_alan])])
        f[0 if siparis_tip_anahtari(row, mapping) is None else 1] = True
    if not dosya:
        return
    db: Dict[Tuple[int, str], List[bool]] = {}
    firmalar = sorted({c for c, _ in dosya})
    for i in range(0, len(firmalar), 500):
        parca = firmalar[i:i + 500]
        for cid, no, anahtar in conn.execute(
                f"SELECT company_id, {db_no}, order_key FROM purchase_orders WHERE source=? AND company_id IN "
                f"({', '.join('?' * len(parca))})", [DATA_TYPES["orders"]["source"], *parca]):
            k = (cid, numara_anahtari(no))
            if k in dosya:
                db.setdefault(k, [False, False])[1 if tipli_anahtar_mi(anahtar) else 0] = True
    eski, tipli = [], []
    for k, (d_tipsiz, d_tipli) in db.items():
        f_tipsiz, f_tipli, firma, no = dosya[k]
        if d_tipsiz and not d_tipli and f_tipli and not f_tipsiz:   # DB'de iki biçim de varsa kayıtlar yeni kodla açılmıştır → ret yok
            eski.append(f"{firma} / {no}")
        elif d_tipli and not d_tipsiz and f_tipsiz and not f_tipli:
            tipli.append(f"{firma} / {no}")
    if eski:
        raise SiparisKimlikBicimiReddi(
            f"Mevcut siparişler eski kimlik biçimiyle kayıtlı (firma + sipariş no; sipariş tipi kimliğe girmeden). Bu "
            f"dosyadaki {len(eski)} sipariş numarası sipariş tipiyle ayrı belgeler olarak yazılırsa aynı kalemler iki "
            f"kez sayılır (örnek: {', '.join(sorted(eski)[:3])}). Önce 'Veriyi komple sil' (kullanıcılar/ayarlar "
            f"korunur) ve yeniden yükleyin. Hiçbir şey yazılmadı.")
    if tipli:
        raise SiparisKimlikBicimiReddi(
            f"Mevcut siparişler Sipariş Tipi ile ayrı belgeler olarak kayıtlı; bu dosyadaki {len(tipli)} sipariş "
            f"numarası tipsiz geliyor (Sipariş Tipi sütunu eşlenmemiş ya da boş) — yazılırsa aynı kalemler iki kez "
            f"sayılır (örnek: {', '.join(sorted(tipli)[:3])}). Sipariş Tipi sütununu eşleyin ya da önce 'Veriyi komple "
            f"sil' (kullanıcılar/ayarlar korunur) ve yeniden yükleyin. Hiçbir şey yazılmadı.")


class TipsizSiparisCakismasi(KaynakHatasi):
    """Denetim siparis-kimlik B6 (KAPI 2026-10-04): Sipariş Tipi eşlenmemiş (ya da boş) satırlarda kimlik firma + no'ya
    düşer; aynı firma + no farklı tedarikçi / tarih taşıyorsa bunlar AYRI belgelerdir ve birleştirilirse siparişler
    sessizce katlanır. Önizleme ve uygulama reddedilir, hiçbir şey yazılmaz."""


def tipsiz_siparis_cakisma_kontrol(kimlik, data_rows, mapping: Dict[str, Optional[int]]) -> None:
    """Tipsiz satırlar (firma, numara anahtarı) başına gruplanır; grupta birden çok tedarikçi (ad anahtarı) ya da birden
    çok dolu sipariş tarihi (yoksa onay tarihi; ayrıştırılmış gün) varsa engelleyici ret. Tipli satırlar kimliğe tip taşır → kontrol dışı."""
    if mapping.get("order_no") is None or mapping.get("company_code") is None:
        return
    tarih_alani = "order_date" if mapping.get("order_date") is not None else "approval_date"
    grup: Dict[Tuple[int, str], List[Any]] = {}
    for row in data_rows:
        if siparis_tip_anahtari(row, mapping) is not None:
            continue
        no = numara_anahtari(_str(row, mapping.get("order_no")))
        kod = (_str(row, mapping.get("company_code")) or "").strip().upper()
        if no is None or not kod:
            continue
        cid = kimlik.firma_bak(kod) or ("kod", kod)        # yeni firma (henüz yazılmadı): kod metniyle gruplanır
        g = grup.setdefault((cid, no), [set(), set(), _str(row, mapping.get("company_code")),
                                        _str(row, mapping.get("order_no"))])
        # Karşılaştırma NORMALLEŞTİRİLMİŞ değerle (taze göz denetimi): tedarikçi = ad_anahtari (Türkçe büyük harf, noktalama,
        # boşluk sadeleştirme — içe aktarmanın tedarikçi eşleme anahtarı); tarih = _date ile ayrıştırılmış gün
        # ("05.01.2026" = "5.01.2026" = tarih hücresi). Okunamayan / yer tutucu tarih yok sayılır (çelişki kanıtı değil).
        ted = ad_anahtari(_str(row, mapping.get("supplier_name")))
        if ted:
            g[0].add(ted)
        t = _date(row, mapping.get(tarih_alani))
        if t:
            g[1].add(t)
    cakisan = {k: max(len(g[0]), len(g[1])) for k, g in grup.items() if len(g[0]) > 1 or len(g[1]) > 1}
    if not cakisan:
        return
    en_cok = max(cakisan.values())
    ornek = ", ".join(sorted(f"{grup[k][2]} / {grup[k][3]}" for k in cakisan)[:3])
    raise TipsizSiparisCakismasi(
        f"Sipariş Tipi sütununu eşleyin: aynı numara {en_cok} farklı siparişte (aynı firma + sipariş no, farklı "
        f"tedarikçi ya da tarih; {len(cakisan)} numara, örnek: {ornek}). Sipariş Tipi olmadan bu siparişler tek "
        f"siparişe katlanır. Hiçbir şey yazılmadı.")


def _anahtar_guncelle_sql(sutun: str) -> str:
    return f"{sutun} = CASE WHEN {sutun} IS NULL AND anahtar_cakisma = 0 THEN ? ELSE {sutun} END"


def _urun_ad_kod_anahtari(t: Tuple[str, Optional[str]]) -> Tuple[Optional[str], Optional[str]]:
    return (ad_anahtari(t[0]), numara_anahtari(t[1]))


class AnahtarliSozluk(dict):
    """T13A: ham değerle sorulan sözlük — önce BİREBİR (ham değer, bugünkü davranış: mevcut yazıma bağlı kayıt aynı
    kayıtta kalır), yoksa kimlik anahtarı `fn(ham)` (kimlik.py). `in` / `[]` / `setdefault` ham değer alır.
    `yukle`: veritabanından okunan kayıt (en küçük kimlik önce gelir) — anahtar zaten doluysa ilki kalır ve anahtar
    ÇİFT işaretlenir; `[]` birebir bulamayıp çift anahtara düşünce `rastlanan`a eklenir (yazım farkıyla çift sayacı).
    `bak`: aynı çözüm, sayaç işlemeden (ön tarama)."""

    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.birebir: Dict[Any, Any] = {}
        self.cift: set = set()
        self.rastlanan: set = set()

    def yukle(self, ham, deger) -> None:
        self.birebir.setdefault(ham, deger)
        k = self.fn(ham)
        if k is None:
            return
        if dict.__contains__(self, k):
            if dict.__getitem__(self, k) != deger:
                self.cift.add(k)
            return
        dict.__setitem__(self, k, deger)

    def __contains__(self, ham) -> bool:
        return ham in self.birebir or dict.__contains__(self, self.fn(ham))

    def __getitem__(self, ham):
        if ham in self.birebir:
            return self.birebir[ham]
        k = self.fn(ham)
        if k in self.cift:
            self.rastlanan.add(k)
        return dict.__getitem__(self, k)

    def bak(self, ham):
        if ham in self.birebir:
            return self.birebir[ham]
        return dict.get(self, self.fn(ham))

    def get(self, ham, default=None):
        return self[ham] if ham in self else default

    def setdefault(self, ham, deger=None):
        v = self.birebir.setdefault(ham, deger)
        k = self.fn(ham)
        if k is None:
            return v
        return dict.setdefault(self, k, deger)


def _get_or_create_company(conn, code: Optional[str], name: Optional[str],
                           onbellek: Optional[KimlikOnbellegi] = None) -> Optional[int]:
    if not code:
        return None
    code = str(code).strip().upper()
    if onbellek is None:        # T13A: tek arama kuralı (kimlik anahtarı) — önbelleksiz çağrı da aynı yoldan
        onbellek = KimlikOnbellegi(conn)
    firmalar = onbellek.firma()
    _baglanabilir(code)
    if code in firmalar:
        cid = firmalar[code]
        if code not in firmalar.birebir:      # T13F ş2: firma kodu yazım farkıyla ("01" = "1") eşleşti
            r = conn.execute("SELECT code FROM companies WHERE id=?", (cid,)).fetchone()
            onbellek.yazim_farki("company_code", code, r[0] if r else cid)
        # Tur 77: mevcut firma adı yükleme sonunda bir kez (tek değer kuralı); bu yüklemede açılan firma takma adla da toplanır
        if onbellek.firma_ad_guncelle or (onbellek.firma_ad_takma and cid in onbellek.yeni_firma):
            onbellek.firma_aciklama.ekle(cid, name)
        return cid
    ad = name if tesis_cekirdek.gecerli_aciklama(name) else None   # `-`, `0`, `N/A` firma adı olmaz, kod adıyla açılır
    cid = conn.execute("INSERT INTO main.companies(code, name) VALUES(?, ?)", (code, ad or code)).lastrowid   # T38: companies = ad görünümü
    firmalar.setdefault(code, cid)
    onbellek.yeni_firma.add(cid)
    if onbellek.firma_ad_takma:
        onbellek.firma_aciklama.ekle(cid, name)
    return cid


def tedarikci_kod_anahtari(kod: Any) -> Optional[str]:
    """Tur 82: tedarikçi (cari) kodunun kimlik anahtarı (`numara_anahtari`; boş / bağlanamayan → None)."""
    if kod is None or not str(kod).strip():
        return None
    return numara_anahtari(str(kod).strip())


# Tur 82 (karar): Canias'ta ADAY cari kodu (teklif verip kazanamamış, cari hesabı açılmamış tedarikçi) "A" ile, gerçek
# cari kodu "C" ile başlar. Önek koda sabitlenmez: `settings.aday_cari_onekleri` (virgüllü, boşluk atılır, büyük/küçük
# harf duyarsız — kimlik anahtarıyla karşılaştırılır). Satır YOKSA varsayılan "A" (diğer kurulum elle ayar istemez);
# boş değer = kural kapalı. Okuyan TEK yer: `aday_onekleri_oku` (yükleme başında bir kez, `KimlikOnbellegi`).
ADAY_ONEK_AYARI = "aday_cari_onekleri"
ADAY_ONEK_VARSAYILAN = "A"


def aday_onekleri_coz(deger: Optional[str]) -> Tuple[str, ...]:
    """Ayar değeri → önek anahtarları (`numara_anahtari`; boş parça atılır). None = ayar yok → varsayılan."""
    if deger is None:
        deger = ADAY_ONEK_VARSAYILAN
    out: List[str] = []
    for p in str(deger).split(","):
        k = numara_anahtari(p.strip()) if p.strip() else None
        if k is not None and k not in out:
            out.append(k)
    return tuple(out)


def aday_onekleri_oku(conn) -> Tuple[str, ...]:
    """`settings.aday_cari_onekleri` (tesis_boyutu deseni: satır yoksa fabrika ayarı). Tablo yoksa varsayılan."""
    try:
        r = conn.execute("SELECT value FROM settings WHERE key = ?", (ADAY_ONEK_AYARI,)).fetchone()
    except sqlite3.OperationalError:
        r = None
    return aday_onekleri_coz(None if r is None else r[0])


def tedarikci_kodu_esle(conn, onbellek: Optional[KimlikOnbellegi], firma: Optional[int], sid: Optional[int],
                        kod: Any) -> Optional[int]:
    """Tur 82 — firma kapsamlı cari kod eşlemesinin TEK yazım yeri (sipariş, teklif, cari hattı ve yeniden eşleme):
    satır `sid`'e bağlandıktan sonra (firma, kod anahtarı) → `sid` yazılır. Dönen: kodun bu firmadaki SAHİBİ — yazıldıysa
    ya da zaten aynıysa `sid`; aynı firmada aynı kod BAŞKA tedarikçideyse o tedarikçi (eşleme ezilmez; çağıran çatışma
    sayar). Bir tedarikçinin bir firmada birden çok kodu olabilir (TL/USD ayrı cari hesap); bir kodun bir firmada tek
    tedarikçisi olur. Firma / kod / tedarikçi yoksa ya da tablo yoksa (yalnız SCHEMA ile kurulmuş DB) None.
    Aday önekli kod (`KimlikOnbellegi.tedarikci_kodu`) eşlemeye YAZILMAZ → None.
    Yeni eşleme satırı yazan yüklemenin kimliğini taşır (`onbellek.run_id`, D5a): yükleme geri alınınca silinir."""
    if firma is None or sid is None or tedarikci_kod_anahtari(kod) is None:
        return None
    if onbellek is None:
        onbellek = KimlikOnbellegi(conn)
    k = tedarikci_kod_anahtari(onbellek.tedarikci_kodu(kod))
    if k is None:
        return None
    d = onbellek.firma_kodlari()
    if not onbellek._firma_kod_tablo:
        return None
    sahip = d.get((firma, k))
    if sahip is None:
        conn.execute("INSERT OR IGNORE INTO tedarikci_firma_kodlari(company_id, kod_anahtari, supplier_id, import_run_id) "
                     "VALUES(?,?,?,?)", (firma, k, sid, onbellek.run_id))
        d[(firma, k)] = sahip = sid
        onbellek._ted_firma_kodlari.setdefault((firma, sid), set()).add(k)
    return sahip


def _get_or_create_supplier(conn, name: Optional[str], code: Optional[str] = None,
                             vkn: Optional[str] = None,
                             onbellek: Optional[KimlikOnbellegi] = None,
                             firma: Optional[int] = None, kod_yaz: bool = True) -> Optional[int]:
    """Kimlik sırası: geçerli VKN → firma + tedarikçi (cari) kodu → ad → birleşme takma adı → yeni kayıt.
    Tur 82 `kod_yaz=False` (teklif hattı, karar: ADAY cari): kod YALNIZ OKUNUR — eşlemede varsa bağlar; yeni tedarikçi
    koda göre açılmaz, koduyla açılmaz, (firma, kod) eşlemesi yazılmaz. Eşleme yalnız sipariş ve cari hattından yazılır.
    Tur 82 aday cari (üç hat bu işlevden geçer): aday önekli kod kimlik değildir — kod yokmuş gibi VKN → ad; satır sayılır
    (yanıtta `aday_cari_kod`). Ham değer satırın kendi alanında kalır."""
    if not name:
        return None
    name = str(name).strip()
    if onbellek is None:        # T13A: tek arama kuralı (kimlik anahtarı) — önbelleksiz çağrı da aynı yoldan
        onbellek = KimlikOnbellegi(conn)
    code = onbellek.tedarikci_kodu(code, say=True)
    # T13A: önce VKN anahtarı (numara_anahtari), sonra ad anahtarı (ad_anahtari) — saklanan değer ham
    # KPI H1: yalnız GEÇERLİ vergi no kimliktir (`kimlik.vkn_gecerli_mi`); yer tutucu / sağlamasız değer sayılır ve
    # boş VKN gibi davranılır. Kimlik sırası: geçerli VKN → tedarikçi (cari) kodu → ad → birleşme takma adı.
    by_vkn, by_ad = onbellek.tedarikci()
    vkey = None
    if vkn and str(vkn).strip() and not vkn_gecerli_mi(vkn):
        _baglanabilir(str(vkn).strip())      # bağlanamayan metin eskisi gibi satır hatası (sessizce kimliksiz olmaz)
        if onbellek.kalite is not None:
            onbellek.kalite.record("gecersiz_vkn", "supplier_vkn", onbellek.satir_no, str(vkn).strip())
        vkn = None
    if vkn:
        vkn = str(vkn).strip()
        _baglanabilir(vkn)
        if vkn in by_vkn:
            return by_vkn[vkn]
        vkey = numara_anahtari(vkn)
        if vkey in onbellek.vkn_sahip:       # VKN önce: aynı VKN'li yazımlar ön taramada seçilen mevcut kayda
            return onbellek.vkn_sahip[vkey]
    code = str(code).strip() if code is not None and str(code).strip() else None
    if code is not None and numara_anahtari(code) is not None:
        _baglanabilir(code)
        # Tur 82: kod YALNIZ aynı firmada o kodla görülmüş tedarikçiye bağlar (firma verilmezse kodla bağ yok)
        sid = onbellek.tedarikci_kod_bak(firma, code)
        if sid is not None and onbellek.ted_vkn_uyumlu(sid, vkey):   # cari kod farklı geçerli VKN'yi ezmez
            return sid
        if sid is not None:              # gerçek belirsizlik: aynı firmada aynı cari kod, farklı geçerli VKN → çatışma
            onbellek._ted_catisma.add(("kod", firma, tedarikci_kod_anahtari(code)))
    _baglanabilir(name)
    # T17C (K5): VKN HER ZAMAN önce — ad eşleşmesi (birebir de olsa) FARKLI dolu VKN'li kayda bağlamaz; o zaman yeni
    # tedarikçi açılır. VKN'si boş kayıt ad ile bulunur (boş VKN'si `tedarikci_doldur` ile dolar).
    if name in by_ad and onbellek.ted_vkn_uyumlu(by_ad[name], vkey):
        return by_ad[name]
    sid = onbellek.takma_ad("tedarikci", name, vkn=vkn)    # Tur 15B: birleşen yazım kalana bağlanır (VKN önce)
    if sid is not None:
        return sid
    # T17C (K5): dosyada aynı VKN birden çok adla geliyorsa (eskiden T12F "çatışma": VKN yazılmaz, her yazım AYRI
    # VKN'siz tedarikçi açardı) tedarikçi VKN ile açılır, ad = dosyadaki en sık yazım (satır sırasından bağımsız).
    ad = onbellek.vkn_ad.get(vkey, name) if vkey else name
    sid = conn.execute("INSERT INTO suppliers(name, supplier_code, vkn) VALUES(?,?,?)",
                       (ad, code if kod_yaz else None, vkn or None)).lastrowid
    by_ad.setdefault(ad, sid)
    if vkn:
        by_vkn.setdefault(vkn, sid)
    if kod_yaz and code is not None and numara_anahtari(code) is not None:   # aynı dosyada aynı firma + kodlu sonraki satır
        tedarikci_kodu_esle(conn, onbellek, firma, sid, code)
    return sid


_TEDARIKCI_DOLDURULUR = ("vkn", "supplier_code")


def tedarikci_doldur(conn, sid: Optional[int], onbellek: Optional[KimlikOnbellegi], alanlar: Dict[str, Any],
                     firma: Any = None, ikinci_kod_catisma: bool = True) -> None:
    """T12C: normal içe aktarmada (yeniden eşleme DEĞİL — o `yeniden_esleme.tedarikci_yaz` ile değiştirir) mevcut
    tedarikçinin YALNIZ BOŞ (NULL/'') VKN / tedarikçi kodu dosyadaki değerle doldurulur. Dolu değer ÜZERİNE YAZILMAZ:
    farklıysa çatışma sayılır (yanıtta `tedarikci_catisma`, T11G ile aynı ad).
    T12F: dosyada birden çok farklı tedarikçi adıyla gelen VKN (`vkn_cakisan`) ile doldurma yapılmaz, çatışma sayılır;
    doldurulan VKN kimlik önbelleğine işlenmez → aynı yüklemedeki başka satırı bu tedarikçiye BAĞLAMAZ. Kimlik
    eşleşmesi (yükleme öncesi VKN önce, sonra ad) DEĞİŞMEZ — bu işlev yalnız eşleşmeden SONRA bulunan kayda dokunur.
    "VKN başka tedarikçide" dalı yok: yükleme öncesi her VKN önbellekte → satır o tedarikçiye bağlanır (doldurma
    denemesi olmaz); yüklemede yazılan VKN ise ön tarama gereği tek adla gelir. Beklenmeyen durumda `vkn UNIQUE`
    kısıtı satır hatası verir (sessiz değil).
    KPI denetimi (2026-10-04, çatışma gürültüsü): Canias'ta aynı şirket her firmada AYRI cari kodla gelir → kayıttaki
    koddan farklı cari kod (firma verildiyse) çatışma DEĞİL. Çatışma yalnız gerçek belirsizlikte: aynı yüklemede AYNI
    firmada aynı tedarikçiye iki farklı cari kod · aynı cari kod farklı geçerli VKN (`_get_or_create_supplier`) ·
    kayıttaki GEÇERLİ VKN'den farklı geçerli VKN. Kayıttaki yer tutucu VKN üzerine yazılmaz, çatışma da sayılmaz.
    Tur 82: kodun kimliği (firma, kod) eşlemesidir (`tedarikci_kodu_esle`; `supplier_code` yalnız gösterim, boşsa dolar).
    Aynı firmada aynı kod BAŞKA tedarikçiye eşliyse çatışma (eşleme ezilmez). Cari hattı `ikinci_kod_catisma=False`
    verir: aynı firmada aynı tedarikçinin TL/USD ayrı cari hesabı (ikinci kod) çatışma değildir, ikisi de eşlenir."""
    yeni = {k: str(v).strip() for k, v in alanlar.items()
            if k in _TEDARIKCI_DOLDURULUR and v is not None and str(v).strip()
            and (k != "vkn" or vkn_gecerli_mi(v))}       # KPI H1: yer tutucu VKN tedarikçiye (UNIQUE) yazılmaz
    if sid and "supplier_code" in yeni:                   # Tur 82: aday önekli kod supplier_code'a yazılmaz
        if (onbellek if onbellek is not None else KimlikOnbellegi(conn)).tedarikci_kodu(yeni["supplier_code"]) is None:
            del yeni["supplier_code"]
    if not sid or not yeni:
        return
    r = conn.execute("SELECT vkn, supplier_code FROM suppliers WHERE id=?", (sid,)).fetchone()
    if r is None:
        return
    for k, v in yeni.items():
        eski = r[k]
        firmali = k == "supplier_code" and firma is not None and onbellek is not None
        if firmali and numara_anahtari(v) is not None:
            ilk = onbellek._ted_firma_kod.setdefault((firma, sid), numara_anahtari(v))
            if ilk != numara_anahtari(v) and ikinci_kod_catisma:   # aynı yüklemede aynı firmada aynı tedarikçiye ikinci kod
                onbellek._ted_catisma.add((sid, k, v))
            sahip = tedarikci_kodu_esle(conn, onbellek, firma, sid, v)
            if sahip is not None and sahip != sid:   # aynı firmada bu kod başka tedarikçinin: ezilmez, çatışma
                onbellek._ted_catisma.add(("kod", firma, tedarikci_kod_anahtari(v)))
        if eski is not None and str(eski).strip():
            # T13A: yazım farkı ("0123" / "123") çatışma değil — kimlik anahtarıyla karşılaştırılır
            if k == "vkn" and kimlik_vkn(eski) is None:
                continue                             # kayıttaki yer tutucu VKN: kimlik değil, çatışma değil
            if not firmali and numara_anahtari(eski) != numara_anahtari(v) and onbellek is not None:
                onbellek._ted_catisma.add((sid, k, v))
            continue
        conn.execute(f"UPDATE suppliers SET {k}=? WHERE id=?", (v, sid))
        if onbellek is not None:
            onbellek.tedarikci_doldurulan += 1
            if k == "vkn":       # T17C (K5): VKN önce — aynı yüklemedeki aynı VKN'li başka yazım bu kayda bağlanır
                onbellek.tedarikci()[0].setdefault(v, sid)
            # KPI H2: aynı firma + cari kodlu sonraki satır bu kayda — Tur 82: eşleme yukarıda (tedarikci_kodu_esle)


def vkn_adlari(data_rows: List, mapping: Dict[str, Optional[int]]) -> Dict[str, str]:
    """T17C (K5) ön tarama: VKN anahtarı → dosyadaki en sık ad yazımı (ham; eşitse ilk görülen)."""
    iv, ia = mapping.get("supplier_vkn"), mapping.get("supplier_name")
    if iv is None or ia is None:
        return {}
    say: Dict[str, Dict[str, List[int]]] = {}
    for n, row in enumerate(data_rows):
        v, a = numara_anahtari(kimlik_vkn(_str(row, iv))), _str(row, ia)      # KPI H1: yalnız geçerli VKN
        if v and a and str(a).strip():
            d = say.setdefault(v, {})
            d.setdefault(str(a).strip(), [0, n])[0] += 1
    return {v: max(d.items(), key=lambda x: (x[1][0], -x[1][1]))[0] for v, d in say.items()}


def vkn_sahipleri(kimlik: "KimlikOnbellegi", data_rows: List, mapping: Dict[str, Optional[int]]) -> Dict[str, int]:
    """T17C (K5) ön tarama: yükleme öncesi DB'de OLMAYAN VKN → o VKN'li satırların adıyla bulunan, VKN'si boş (ya da
    aynı) mevcut tedarikçilerden en çok satır eşleşeni (eşitse en küçük kimlik). Yoksa anahtar yok (yeni kayıt açılır)."""
    iv, ia = mapping.get("supplier_vkn"), mapping.get("supplier_name")
    if iv is None or ia is None:
        return {}
    by_vkn, by_ad = kimlik.tedarikci()
    uyum: Dict[Tuple[int, str], bool] = {}
    say: Dict[str, Dict[int, int]] = {}
    for row in data_rows:
        v, a = kimlik_vkn(_str(row, iv)), _str(row, ia)                    # KPI H1: yalnız geçerli VKN
        vk = numara_anahtari(v)
        if not vk or not a or not str(a).strip() or str(v).strip() in by_vkn:
            continue
        sid = by_ad.bak(str(a).strip())
        if sid is None:
            continue
        if (sid, vk) not in uyum:
            uyum[(sid, vk)] = kimlik.ted_vkn_uyumlu(sid, vk)
        if uyum[(sid, vk)]:
            d = say.setdefault(vk, {})
            d[sid] = d.get(sid, 0) + 1
    return {vk: max(d.items(), key=lambda x: (x[1], -x[0]))[0] for vk, d in say.items()}


def teklif_kod_haritasi(data_rows: List, mapping: Dict[str, Optional[int]]) -> Dict[Tuple, Dict[str, str]]:
    """T17C (K6) ön tarama: (firma, dahili no, ürün adı) anahtarı → {kod anahtarı: ham kod} — yalnız KODLU satırlar."""
    ifi, ir, iu, ik = (mapping.get(k) for k in ("company_code", "internal_req_no", "product_name", "product_code"))
    if None in (ifi, ir, iu, ik):
        return {}
    out: Dict[Tuple, Dict[str, str]] = {}
    for row in data_rows:
        f, r, u, k = _str(row, ifi), _str(row, ir), _str(row, iu), _str(row, ik)
        if not (f and r and u and k) or numara_anahtari(k) is None or ad_anahtari(u) is None:
            continue
        out.setdefault((numara_anahtari(str(f).strip().upper()), numara_anahtari(r), ad_anahtari(u)), {}).setdefault(
            numara_anahtari(k), str(k).strip())
    return out


def vkn_cakisan(data_rows: List, mapping: Dict[str, Optional[int]]) -> set:
    """T12F ön tarama: dosyada birden çok FARKLI tedarikçi adıyla gelen VKN'ler (ad/VKN `_str` ile, satırdaki gibi)."""
    iv, ia = mapping.get("supplier_vkn"), mapping.get("supplier_name")
    if iv is None or ia is None:
        return set()
    adlar: Dict[str, set] = {}
    for row in data_rows:      # T13A: VKN ve ad kimlik anahtarıyla ("TED A" / "Ted A" aynı ad → çatışma değil)
        v, a = numara_anahtari(kimlik_vkn(_str(row, iv))), ad_anahtari(_str(row, ia))   # KPI H1: geçerli VKN
        if v and a:
            adlar.setdefault(v, set()).add(a)
    return {v for v, s in adlar.items() if len(s) > 1}


def _get_or_create_product(conn, name: Optional[str], code: Optional[str] = None,
                            onbellek: Optional[KimlikOnbellegi] = None) -> Optional[int]:
    if not name:
        return None
    name = str(name).strip()
    if onbellek is None:        # T13A: tek arama kuralı (kimlik anahtarı) — önbelleksiz çağrı da aynı yoldan
        onbellek = KimlikOnbellegi(conn)
    # T13A: önce kod anahtarı, sonra (ad anahtarı, kod anahtarı) — saklanan değer ham
    if code:
        code = str(code).strip()
    pid = urun_ara(onbellek, name, code)
    if pid is not None:
        return pid
    pid = conn.execute("INSERT INTO products(name, code) VALUES(?,?)", (name, code)).lastrowid
    urun_kaydet(onbellek, name, code, pid)
    return pid


def urun_ara(onbellek: "KimlikOnbellegi", name: str, code: Optional[str], say: bool = True) -> Optional[int]:
    """`_get_or_create_product`'ın ARAMA kısmı (yazmaz): önce kod anahtarı, sonra (ad, kod), sonra birleşme takma adı.
    Tur 31F: paket önizlemesi kalem kimliğini (ürün) aynı kuralla çözer — ikinci bir ürün eşleştirme kuralı yok."""
    by_kod, by_ad_kod = onbellek.urun()
    if code:
        _baglanabilir(code)
        if code in by_kod:
            return by_kod[code]
    _baglanabilir(name, code)
    if (name, code) in by_ad_kod:
        return by_ad_kod[(name, code)]
    return onbellek.takma_ad("urun", name, code, say=say)   # Tur 15B: birleşen yazım / kod kalana bağlanır


def urun_kaydet(onbellek: "KimlikOnbellegi", name: str, code: Optional[str], pid: int) -> None:
    """Açılan ürünü önbelleğe işler (aynı yüklemede sonraki satır aynı ürüne bağlanır)."""
    by_kod, by_ad_kod = onbellek.urun()
    if numara_anahtari(code) is not None:
        by_kod.setdefault(code, pid)
    by_ad_kod.setdefault((name, code), pid)


def _teklif_urunu(conn, name: Optional[str], code: Optional[str], onbellek: KimlikOnbellegi) -> Optional[int]:
    """Teklif satırının ürünü (Tur 13, sözleşme §2): önce kod anahtarı, sonra (ad, kod), sonra KODSUZ ad kaydı (eski
    teklif yüklemeleri ürünü yalnız adla açtı — kodlu dosya aynı ürünü ikinci kez açmasın). Başka kodlu aynı adlı ürüne
    BAĞLANMAZ (kod farklı = ürün farklı). Hiçbiri yoksa `_get_or_create_product` yeni kayıt açar."""
    if name and code and numara_anahtari(code) is not None:
        by_kod, by_ad_kod = onbellek.urun()
        if str(code).strip() not in by_kod and (str(name).strip(), str(code).strip()) not in by_ad_kod:
            pid = by_ad_kod.bak((str(name).strip(), None))
            if pid is not None:
                return pid
    return _get_or_create_product(conn, name, code, onbellek)


# ─── Ana import fonksiyonu ────────────────────────────────────────────────────

# Tur 17A H3 — "tümünü yaz" (replace) silme tabloları: tür → (ana tablo, kalem tablosu, kalem → ana bağı, birim).
REPLACE_TABLOLARI = {
    "orders": ("purchase_orders", "order_items", "order_id", "siparis"),
    "requisitions": ("requisitions", "requisition_items", "requisition_id", "talep"),
    "ledger": ("ledger_balances", None, None, "cari"),
}


def _dosya_firmalari(kimlik: KimlikOnbellegi, data_rows: List, mapping: Dict[str, Any]) -> List[int]:
    """Dosyadaki firma kodlarının MEVCUT firma kimlikleri (kimlik anahtarıyla: "01" = "1"). Firma kodu eşlenmemişse
    satırlar zaten yazılmaz (skip) → boş liste, hiçbir şey silinmez."""
    col = _to_idx((mapping or {}).get("company_code"))
    firmalar = kimlik.firma()
    ids = set()
    if col is not None:
        for row in data_rows:
            code = _str(row, col)
            if code and code.strip().upper() in firmalar:
                ids.add(firmalar[code.strip().upper()])
    return sorted(ids)


def _firma_kodlari(conn, ids) -> List[str]:
    if not ids:
        return []
    return [r[0] for r in conn.execute(
        f"SELECT code FROM companies WHERE id IN ({','.join('?' * len(ids))}) ORDER BY code", list(ids))]


def _replace_sil(conn, kimlik: KimlikOnbellegi, data_rows: List, mapping: Dict[str, Any], data_type: str
                 ) -> Dict[str, Any]:
    """Tur 17A H3 — replace kapsamı = DOSYADAKİ firma(lar) (eskiden süzgeçsiz: tüm firmalar). Sipariş/talep: başlık +
    kalem, cari: bakiye satırı. Dönüş: {birim, firmalar, kayit_silinen, kalem_silinen} — kuru çalıştırmada da aynı sayı
    (işlem geri alınır). Teklif ayrı: `TeklifReplaceKumesi` (grup düzeyinde, zaten daha dar)."""
    ana, kalem_t, bag, birim = REPLACE_TABLOLARI[data_type]
    kapsam = _dosya_firmalari(kimlik, data_rows, mapping)
    kayit = kalem = 0
    if kapsam:
        yer = ",".join("?" * len(kapsam))
        if kalem_t:
            kalem = conn.execute(f"DELETE FROM {kalem_t} WHERE {bag} IN (SELECT id FROM {ana} "
                                 f"WHERE company_id IN ({yer}))", kapsam).rowcount
        kayit = conn.execute(f"DELETE FROM {ana} WHERE company_id IN ({yer})", kapsam).rowcount
    return {"birim": birim, "firmalar": _firma_kodlari(conn, kapsam), "kayit_silinen": kayit,
            "kalem_silinen": kalem if kalem_t else None}


class TeklifReplaceKumesi(set):
    """Teklif replace'i: (talep no, firma) grubu ilk görüldüğünde hedefli silinir (eski kural, değişmedi — firma
    kapsamından DAR). 17A: silinen satır ve dokunulan firmalar sayılır → yanıtta `replace_kapsami`."""

    def __init__(self):
        super().__init__()
        self.silinen = 0
        self.firma_ids: set = set()
        self.kapsam_sonuc: Optional[Dict[str, Any]] = None

    def kapsam(self, conn) -> Dict[str, Any]:
        return {"birim": "teklif", "firmalar": _firma_kodlari(conn, sorted(self.firma_ids)),
                "kayit_silinen": self.silinen, "kalem_silinen": None}


class TesisGoruntusu:
    """Tur 77 (KAPI kararı): dosyada Tesis Kodu EŞLENMEMİŞSE talep ve teklif yüklemesi tesisi silmez. Talep kalemi sil-yaz
    yapar, talep değiştirme firmayı, teklif değiştirme grubu siler: yazımdan önce DOLU satırların anlık görüntüsü, yükleme
    sonunda UPDATE ile geri yazım (INSERT'ler değişmez). Eşleşmeyen satır atanmamış kalır + `tesis_korunamadi`. Yeniden
    eşlemede alınmaz (eşlemeden çıkarılan alan kasıtlı temizlenir). Teklif birleştirmesi `_TEKLIF_KORUNAN` ile taşır.
    Kolon eşliyse kapsam yalnız dosyada Tesis Kodu tamamen boş olan firmalardır (`KimlikOnbellegi.tesis_bos_firmalar`).
    Talep kaleminde kural siparişle aynı: `kalem_tesis_belirsiz` ise konumla eşleme yok, atanmamış + `tesis_kalem_eslesmedi`;
    sıra yalnız ürün EŞLENMEMİŞSE (`kalem_sira`), ürün eşlenmişken hücresi boş kalem sıradan tesis almaz."""

    def __init__(self):
        self.kalem_sira = True
        self.talep_baslik: Dict[Tuple[int, Any], Tuple] = {}
        self.talep_kalem: Dict[Tuple[int, Any], List[Tuple[Optional[int], Optional[int]]]] = {}
        self.teklif: Dict[Tuple[int, Any], List[Tuple]] = {}

    @classmethod
    def al(cls, conn, kimlik, data_rows, mapping, data_type, mode, yb) -> Optional["TesisGoruntusu"]:
        if yb is not None:
            return None
        if not (data_type == "requisitions" or (data_type == "quotes" and mode == "replace")):
            return None
        if not conn.execute("SELECT 1 FROM main.tesisler LIMIT 1").fetchone():   # tesissiz veride sıfır iş, sıfır davranış
            return None
        kapsam = (sorted(kimlik.tesis_bos_firmalar) if (mapping or {}).get("tesis_kodu") is not None
                  else _dosya_firmalari(kimlik, data_rows, mapping))
        if not kapsam:
            return None
        g, yer = cls(), ",".join("?" * len(kapsam))
        g.kalem_sira = all((mapping or {}).get(a) is None for a in ("product_code", "product_name"))
        if data_type == "requisitions":
            for r in conn.execute(
                    "SELECT b.company_id, b.req_key, b.tesis_id AS bt, b.tesis_durumu, b.tesis_kaynak, "
                    "k.product_id, k.tesis_id AS kt, k.id AS kid FROM main.requisitions b "
                    "LEFT JOIN main.requisition_items k ON k.requisition_id = b.id "
                    f"WHERE b.company_id IN ({yer}) AND b.req_key IS NOT NULL AND (b.tesis_durumu IS NOT NULL "
                    "OR b.tesis_kaynak IS NOT NULL OR b.tesis_id IS NOT NULL OR EXISTS (SELECT 1 FROM "
                    "main.requisition_items x WHERE x.requisition_id = b.id AND x.tesis_id IS NOT NULL)) "
                    "ORDER BY b.id, k.line_no", kapsam):
                a = (r["company_id"], r["req_key"])
                g.talep_baslik[a] = (r["bt"], r["tesis_durumu"], r["tesis_kaynak"])
                if r["kid"] is not None:
                    g.talep_kalem.setdefault(a, []).append((r["product_id"], r["kt"]))
        else:
            for r in conn.execute(      # atanmamış satır da alınır: eski NULL NULL kalır, grup kuralı onu da görür
                    "SELECT company_id, internal_req_key, supplier_id, product_id, price, currency, tesis_id, "
                    f"tesis_kaynak FROM main.quotes WHERE company_id IN ({yer}) ORDER BY id", kapsam):
                g.teklif.setdefault((r["company_id"], r["internal_req_key"]), []).append(tuple(r)[2:])
            g.teklif = {a: v for a, v in g.teklif.items() if any(e[4] is not None or e[5] is not None for e in v)}
        return g if g.talep_baslik or g.teklif else None

    def geri_yaz(self, conn, talep_kalemleri: "TalepKalemYenileme", seen_rfq: set, quality: "QualityTracker") -> None:
        for (cid, anahtar), baslik in self.talep_baslik.items():
            r = conn.execute("SELECT id FROM main.requisitions WHERE company_id=? AND req_key=?",
                             (cid, anahtar)).fetchone()
            if r is None or r["id"] not in talep_kalemleri.sira:      # bu dosyada yazılmayan talebe dokunulmaz
                continue
            conn.execute("UPDATE main.requisitions SET tesis_id=?, tesis_durumu=?, tesis_kaynak=? WHERE id=?",
                         (*baslik, r["id"]))
            eski = self.talep_kalem.get((cid, anahtar), [])
            urunler, kul = [p for p, _ in eski], set()
            tesisli = any(t is not None for _, t in eski)
            for k, s in enumerate(conn.execute("SELECT id, product_id FROM main.requisition_items WHERE requisition_id=? "
                                               "ORDER BY line_no", (r["id"],)).fetchall()):
                if kalem_tesis_belirsiz(eski, s["product_id"]):
                    quality.record("tesis_kalem_eslesmedi", "requisition_items", None, anahtar)
                    continue
                secim = kalem_esi(urunler, kul, k, s["product_id"], sira=self.kalem_sira)
                if secim is None:
                    if tesisli:
                        quality.record("tesis_korunamadi", "requisition_items", None, anahtar)
                    continue
                kul.add(secim)
                if eski[secim][1] is not None:
                    conn.execute("UPDATE main.requisition_items SET tesis_id=? WHERE id=?", (eski[secim][1], s["id"]))
        silinen = {(cid, numara_anahtari(no)) for no, cid in seen_rfq}
        for (cid, anahtar), eski in self.teklif.items():
            if (cid, anahtar) not in silinen:
                continue
            kalan = list(eski)
            for s in conn.execute("SELECT id, supplier_id, product_id, price, currency FROM main.quotes "
                                  "WHERE company_id=? AND internal_req_key=? AND tesis_id IS NULL ORDER BY id",
                                  (cid, anahtar)).fetchall():
                tam = next((e for e in kalan if e[:4] == tuple(s)[1:]), None)
                if tam is not None:     # tedarikçi + ürün + fiyat + para birimi: eski satır neyse o, NULL ise NULL
                    kalan.remove(tam)
                else:     # fiyat değişmiş: gruptaki TÜM eski satırlar aynı DOLU tesisteyse o; boş doluya uydurulmaz
                    grup = [e for e in eski if e[:2] == tuple(s)[1:3]]
                    if grup and all(e[4] is None for e in grup):      # eskiden de atanmamıştı: kayıp yok, uyarı yok
                        if all(e[5] == "dosya" for e in grup):         # boş hücre `dosya` işareti türetmeye açılmaz
                            conn.execute("UPDATE main.quotes SET tesis_kaynak='dosya' WHERE id=?", (s["id"],))
                        continue
                    if grup and all(e[4] is not None and e[4] == grup[0][4] for e in grup):
                        tam = grup[0]
                    else:
                        quality.record("tesis_korunamadi", "quotes", None, anahtar)
                        continue
                if tam[4] is not None or tam[5] is not None:
                    conn.execute("UPDATE main.quotes SET tesis_id=?, tesis_kaynak=? WHERE id=?",
                                 (tam[4], tam[5], s["id"]))


def _firma_basligi_mi(headers: List[Any], mapping: Dict[str, Any], data_type: str, mevcut_ad: bool = False) -> bool:
    """Tur 77: kolon başlığı firma adı takma adlarından biri mi? Mevcut firma adını YALNIZ `firma açıklaması` başlığı
    günceller (`mevcut_ad=True`, her veri türünde); `firma adı`, `şirket adı`, `company name` teklif dosyasında karşı taraf
    adı olabilir. Öbür başlık ve içerik sezgisi yalnız yeni açılan firmanın adını yazar. Tesis tarafında kural aynı değil."""
    kol = _to_idx((mapping or {}).get("company_name"))
    if kol is None or not 0 <= kol < len(headers):
        return False
    if mevcut_ad:
        return _norm_words(headers[kol]) == _norm_words("firma açıklaması")
    return _norm_words(headers[kol]) in {_norm_words(a) for a in alan_takma_adlari("company_name", data_type)}


def _tesis_bos_firmalar(kimlik: "KimlikOnbellegi", data_rows: List, mapping: Dict[str, Any]) -> Dict[int, str]:
    """Tur 77: Tesis Kodu eşli dosyada TÜM satırlarının kodu boş ya da yer tutucu (`gecerli_anahtar` None) olan MEVCUT
    firmalar (kimlik → dosyadaki kod). Dolu + boş karışık firma ve bu yüklemede açılacak firma dönmez."""
    kod_kol, firma_kol = _to_idx(mapping.get("tesis_kodu")), _to_idx(mapping.get("company_code"))
    if kod_kol is None or firma_kol is None:
        return {}
    firmalar = kimlik.firma()
    bos: Dict[int, str] = {}
    dolu: set = set()
    for row in data_rows:
        code = _str(row, firma_kol)
        code = code.strip().upper() if code else None
        if not code or code not in firmalar:
            continue
        cid = firmalar[code]
        if tesis_cekirdek.gecerli_anahtar(_str(row, kod_kol)):
            dolu.add(cid)
        else:
            bos.setdefault(cid, code)
    return {c: k for c, k in bos.items() if c not in dolu}


def _tesis_kolon_gerekcesi(data_rows: List, kol: Any) -> str:
    """Tesis Kodu sütununda neden geçerli kod yok: gerekçe ve satır sayısı (`tesis_kolonu_bos` örneği). Etiket biçimi "boş"
    denmez: hücre doludur, panel etiketi kod sanılmadığı için sayılmaz. Tamamen boş satır sayılmaz."""
    etiket = dolu = bos = 0
    for r in data_rows:
        if not any(c is not None and str(c).strip() != "" for c in r):
            continue
        h = _str(r, kol)
        if not h:
            bos += 1
        elif tesis_cekirdek.etiket_bicimi_mi(h):
            etiket += 1
        else:
            dolu += 1
    return " · ".join(p for p in (etiket and f"{etiket} satır tesis etiketi biçiminde (içinde “ / ” var), kod sayılmadı",
                                  dolu and f"{dolu} satır yer tutucu ya da geçersiz kod",
                                  bos and f"{bos} satır boş") if p)


class SiparisTesisOlcumu:
    """Tur 77 (KAPI): içe aktarmanın sipariş kalemlerindeki tesise ETKİSİ, ölçülür; uyarı niyetten değil sonuçtan yazılır.
    Yazımdan önce (firma, sipariş anahtarı) başına kalem tesisleri alınır, işlem sonunda aynı siparişler yeniden okunur.
    Kayıp: siparişte atanmamış kalem kaldıysa, eski dolu tesisi artık bulunmayan ya da boşa düşen kalem sayısı. Dosyada olmayan
    (değiştirmede silinen) sipariş, dosyanın kod değiştirmesi ve tek tesisli siparişin özet satırıyla tek kaleme inmesi tesis
    kaybı değildir. Tesissiz veride sıfır iş."""

    def __init__(self, conn, kapsam: List[int], match_key: str):
        self.kapsam = kapsam
        self.sutun = "internal_req_no" if match_key == "internal_req_no" else "order_key"
        self.once: Dict[Tuple[int, Any], Tuple[Any, List[Optional[int]]]] = {}
        if kapsam and conn.execute("SELECT 1 FROM main.tesisler LIMIT 1").fetchone():
            self.once = {k: v for k, v in self._oku(conn).items() if any(t is not None for t in v[1])}

    def _oku(self, conn, yalniz: Optional[set] = None) -> Dict[Tuple[int, Any], Tuple[Any, List[Optional[int]]]]:
        out: Dict[Tuple[int, Any], Tuple[Any, List[Optional[int]]]] = {}
        for r in conn.execute(
                f"SELECT po.company_id, po.{self.sutun}, COALESCE(po.order_no, po.internal_req_no), oi.tesis_id, po.id "
                "FROM main.order_items oi JOIN main.purchase_orders po ON po.id = oi.order_id "
                f"WHERE po.company_id IN ({','.join('?' * len(self.kapsam))}) AND po.{self.sutun} IS NOT NULL "
                "ORDER BY po.id, oi.id", self.kapsam):
            if yalniz is None or r[4] in yalniz:
                out.setdefault((r[0], r[1]), (r[2], []))[1].append(r[3])
        return out

    @staticmethod
    def _kayip(once: List[Optional[int]], sonra: List[Optional[int]]) -> int:
        if None not in sonra:
            return 0
        dolu = [t for t in once if t is not None]
        kalan = {t for t in sonra if t is not None}
        giden = sum(1 for t in dolu if t not in kalan)
        if len(sonra) > len(once):      # kalem arttı: boş kalem yeni kalem sayılır, yalnız kaybolan tesis kayıptır
            return giden
        # [01, 01] → [01, boş]: tesis siparişte duruyor ama bir kalem boşaldı
        return max(giden, min(len(dolu), max(0, sonra.count(None) - once.count(None))))

    def bildir(self, conn, quality: "QualityTracker", bos_firmalar: Iterable[int], dokunulan: set) -> None:
        """`dokunulan`: bu yüklemenin satırının değdiği siparişler; firmanın dosyada olmayan siparişi "korundu" sayısına girmez."""
        if not self.once:
            return
        sonra_hepsi = self._oku(conn, dokunulan)
        kayip: Dict[int, int] = {}
        korunan: Dict[int, int] = {}
        ornek: List[str] = []
        for (cid, k), (no, once) in self.once.items():
            sonra = sonra_hepsi.get((cid, k))
            if sonra is None:
                continue
            n = self._kayip(once, sonra[1])
            korunan[cid] = korunan.get(cid, 0) + min(sum(1 for t in once if t is not None),
                                                     sum(1 for t in sonra[1] if t is not None))
            if n:
                kayip[cid] = kayip.get(cid, 0) + n
                ornek.append(str(no if no is not None else k))
        toplam = sum(kayip.values())
        if toplam:
            quality.record_adet("tesis_korunamadi", "order_items", toplam,
                                f"{toplam} kalemin tesisi korunamadı · sipariş: {', '.join(ornek[:5])}")

        def metin(firmalar: Iterable[int]) -> Optional[str]:
            kor, kay = sum(korunan.get(c, 0) for c in firmalar), sum(kayip.get(c, 0) for c in firmalar)
            return f"{kor} kalemin tesisi korundu" + (f", {kay} kalemin korunamadı" if kay else "") if kor else None

        tum, bos = metin(self.kapsam), metin(sorted(bos_firmalar))
        if tum:
            quality.ornek_ekle("tesis_kolonu_bos", "tesis_kodu", tum)
        if bos:
            quality.ornek_ekle("tesis_firma_bos", "tesis_kodu", bos)


def _tesis_son_adimlar(conn, data_type, mapping, kimlik, quality, kalemler, talep_kalemleri, tesis_goruntu, seen_rfq, yb,
                       tesis_olcum: Optional[SiparisTesisOlcumu] = None) -> Optional[Dict[str, Any]]:
    """Tur 77: satır döngüsü bitince, aynı işlemde: koruma geri yazımı, başlık türetme, açıklama yazımı, düzey ölçümü.
    Tesis yoksa ve kolon eşlenmemişse başlıklara dokunulmaz. Dönen: `ek["tesis"]`, yalnız Tesis Kodu eşliyse.
    Yeniden eşleme firma adını değiştirmez (bugünkü davranış); tesis açıklaması eşlemeyle birlikte yazılır."""
    esli = (mapping or {}).get("tesis_kodu") is not None
    if tesis_goruntu is not None:
        tesis_goruntu.geri_yaz(conn, talep_kalemleri, seen_rfq, quality)
    if esli or conn.execute("SELECT 1 FROM main.tesisler LIMIT 1").fetchone():
        if data_type == "orders":
            tesis_cekirdek.basliklari_turet(conn, kalemler.gorulen)
        elif data_type == "requisitions":
            tesis_cekirdek.basliklari_turet(conn, talep_kalemleri.sira, "talep", temizle=yb is not None)
            if esli:
                tesis_cekirdek.talep_kolon_isaretle(conn, talep_kalemleri.sira, kimlik.tesis_bos_firmalar)
    for _cid, _adet in sorted(kimlik.tesis_sifir.items()):
        _r = conn.execute("SELECT code FROM main.companies WHERE id=?", (_cid,)).fetchone()
        quality.record_adet("tesis_kodu_sifir", "tesis_kodu", _adet, f"{_r[0] if _r else _cid}: {_adet} satır")
    tesis_cekirdek.aciklamalari_yaz(conn, kimlik.firma_aciklama if yb is None else None, kimlik.tesis_aciklama,
                                    kimlik.yeni_firma, quality)
    tesis_cekirdek.bagli_turet(conn)     # her yükleme sonunda: yalnız `dosya` olmayan talep ve teklif satırları
    if kalemler.tesis_eslesmedi:
        quality.record_adet("tesis_kalem_eslesmedi", "order_items", kalemler.tesis_eslesmedi,
                            kalemler.tesis_eslesmedi_ornek(conn))
    if tesis_olcum is not None:
        tesis_olcum.bildir(conn, quality, kimlik.tesis_bos_firmalar, kalemler.yeni | kalemler.guncellenen)
    if not esli:
        return None
    return {"yeni_tesis": kimlik.yeni_tesis, "kapsama": tesis_cekirdek.kapsama(conn),
            "duzey": tesis_cekirdek.duzey_olcumu(conn), "turetilmis": tesis_cekirdek.turetilmis_sayilari(conn)}


def apply_mapping(
    kaynak: Kaynak, data_type: str,
    mapping: Dict[str, Optional[int]],
    header_row: int = 0,
    skip_rows: int = 0,
    mode: str = "merge",
    fallback_rates: Optional[Dict[str, float]] = None,
    match_key: str = "order_no",
    dry_run: bool = False,
    store_unmapped: bool = True,
    kaynak_parametreleri: Optional[Dict[str, Any]] = None,
    run_kaydi: Optional[Dict[str, Any]] = None,
    yeniden_esleme: Any = None,
    yan: Optional[Dict[str, Any]] = None,
    serbest_tam_adlar: Optional[Dict[str, str]] = None,
) -> Dict:
    """kaynak: `app.services.sources.Kaynak` (Excel/CSV dosyası, pano, ileride SQL) — hepsi aynı hat.
    store_unmapped: eşlenmeyen dolu sütunlar ilgili varlığın `extra`'sına yazılır (varsayılan).
    dry_run: işlem sonunda ROLLBACK — field_registry dahil hiçbir veri tablosuna yazılmaz
    (kuru çalıştırmanın yükleme kaydı `import_runs` bu fonksiyonun DIŞINDA, çağıran tarafından yazılır).
    run_kaydi (Tur 11 T11D): gerçek uygulamada yükleme kaydı AYNI işlemde (transaction) açılır; kimliği yazılan
    her satıra damga olur (`import_run_id`) ve sonuçta `import_run_id` döner — veri ile kaydı birlikte ya yazılır
    ya düşer. Sonuç sayıları kayda çağıran tarafından işlenir (yukleme_kaydi_yaz(run_id=…)).
    yeniden_esleme: `app.services.yeniden_esleme.YenidenEsleme` — varsa satır yalnız bu yüklemenin damgasını
    taşıyorsa yazılır (sonraki yüklemenin satırına dokunulmaz), yeni satır eklenmez; fark/temizlik aynı işlemde.
    serbest_tam_adlar (Tur 65-B): kısa başlık → tam ad; yalnız eşlenmemiş sütunun serbest alan adına (_build_extra_plan)."""
    data_type = veri_turu(data_type)            # T16B: eski orders_sa / orders_sd → orders
    mapping = guncel_esleme(data_type, mapping)  # T31C: eski alan adı (satinalmaci) → buyer
    if run_kaydi and run_kaydi.get("data_type"):
        run_kaydi = dict(run_kaydi, data_type=veri_turu(run_kaydi["data_type"]))
    params = dict(kaynak_parametreleri or {})
    params.setdefault("baslik_satiri", header_row)
    params.setdefault("atla", skip_rows)
    okuma = kaynak.oku(params)
    headers, satirlar = okuma
    if yan is not None:                     # Tur 14D: çağıran (router) için yan bilgi — yanıt biçimi DEĞİŞMEZ
        yan["basliklar"] = list(headers)
    if okuma.bos:
        return {
            "ok": True, "inserted": 0, "updated": 0, "skipped": 0, "errors": [],
            "total_rows": 0, "quality": QualityTracker().to_dict(),
            "partial": False, "stopped_early": False, "dry_run": dry_run,
            "free_fields": [], "free_fields_dropped": [], "unmapped_empty_columns": 0,
            **(KalemYenileme().ozet() if data_type == "orders"
               else dict.fromkeys(KALEM_OZET_ANAHTARLARI)),
            **(TeklifYenileme().ozet() if data_type == "quotes" and mode == "merge" and yeniden_esleme is None
               else dict.fromkeys(TEKLIF_OZET_ANAHTARLARI)),
        }

    siparis_turu = data_type == "orders"
    data_rows = list(satirlar)
    ayiklanan = list(getattr(okuma, "ayiklanan", None) or [])
    if ayiklanan:
        # 14H #1: eşlenmiş kimlik alanı dolu satır ASLA ayıklanmaz — kayıttır, tabloya geri konur
        from app.services.tanima.dosya import kimlik_koru
        ayiklanan, data_rows, _geri = kimlik_koru(ayiklanan, data_rows, mapping, okuma.ilk_veri_satiri)
    if yan is not None and ayiklanan:
        # K1 kontrol toplamı: ayıklanan genel toplam satırı ↔ kayıtların toplamı (Önce dene dahil; kapı 14G)
        from app.services.tanima.dosya import kontrol_karsilastir
        yan["ayiklanan_satir"] = len(ayiklanan)
        yan["kontrol_toplami"] = kontrol_karsilastir(ayiklanan, data_rows, mapping)
    inserted = 0
    updated = 0
    skipped = 0
    errors  = []
    stopped_early = False
    quality = QualityTracker()
    # Tur 77: Tesis Kodu eşlenmiş ama TÜMÜ boş ya da yer tutucu → eşlenmemiş muamelesi (mevcut tesis silinmez), uyarı.
    tesis_kod_esli = (mapping or {}).get("tesis_kodu") is not None
    if tesis_kod_esli and not any(tesis_cekirdek.gecerli_anahtar(_str(r, mapping["tesis_kodu"])) for r in data_rows):
        quality.record("tesis_kolonu_bos", "tesis_kodu", None, _tesis_kolon_gerekcesi(data_rows, mapping["tesis_kodu"]))
        mapping = dict(mapping, tesis_kodu=None)
    tesis_ozet = None

    conn = get_db()
    conn.isolation_level = None          # autocommit kapalı, manuel transaction
    try:
        conn.execute("BEGIN")
        extras = _build_extra_plan(conn, data_type, mapping, headers, data_rows, store_unmapped,
                                   tam_adlar=serbest_tam_adlar)
        damga = None
        if run_kaydi is not None and not dry_run:
            damga = _run_ac(conn, run_kaydi)
        yb = yeniden_esleme
        if yb is not None:
            if damga is None:
                damga = YENIDEN_ESLEME_KURU_DAMGA
            yb.basla(conn, damga=damga, data_rows=data_rows, headers=headers, yeni_plan=extras)
            if mode == "replace":
                raise ValueError("yeniden eşleme yalnız birleştirme (merge) modunda çalışır")

        kimlik = KimlikOnbellegi(conn)   # firma/tedarikçi/ürün araması: satır başı tablo taraması yerine
        kimlik.run_id = damga if damga is not None and damga != YENIDEN_ESLEME_KURU_DAMGA else None   # Tur 82 D5a
        kimlik.dokum_araligi = DokumAraligi()   # Tur 80-A: dökümün firma başına tarih aralığı (madde 5)
        kimlik.firma_ad_takma = _firma_basligi_mi(headers, mapping, data_type)   # Tur 77
        kimlik.firma_ad_guncelle = _firma_basligi_mi(headers, mapping, data_type, mevcut_ad=True)
        # Tur 77: dosyada bir firmanın Tesis Kodu tamamen boşsa o firma eşlenmemiş muamelesi görür (mevcut tesisi korunur)
        if yb is None and (mapping or {}).get("tesis_kodu") is not None:
            for _cid, _kod in _tesis_bos_firmalar(kimlik, data_rows, mapping).items():
                kimlik.tesis_bos_firmalar.add(_cid)
                quality.record("tesis_firma_bos", "tesis_kodu", None, _kod)
        if siparis_turu and mode == "merge" and yb is None:
            siparis_kimlik_bicimi_kontrol(conn, kimlik, data_rows, mapping, match_key)    # T29A: yazmadan ÖNCE
        if siparis_turu and match_key == "order_no":
            tipsiz_siparis_cakisma_kontrol(kimlik, data_rows, mapping)     # B6: tipsiz kimlikte sessiz birleşme yok
        # replace modunda temizliği aynı transaction içinde yap
        replace_kapsami = None
        goruntu = None
        tesis_olcum = (SiparisTesisOlcumu(conn, _dosya_firmalari(kimlik, data_rows, mapping), match_key)
                       if siparis_turu else None)                   # Tur 77: yazımdan ve silmeden ÖNCE
        if siparis_turu and mode == "replace" and data_type in REPLACE_TABLOLARI:   # T31E: silmeden ÖNCE
            goruntu = KalemYenileme()
            goruntu.replace_goruntusu(conn, _dosya_firmalari(kimlik, data_rows, mapping), match_key)
        # Tur 77: Tesis Kodu eşlenmemiş talep/teklif yüklemesi tesisi silmez (talep kalemi sil-yaz, talep ve teklif değiştirme)
        tesis_goruntu = TesisGoruntusu.al(conn, kimlik, data_rows, mapping, data_type, mode, yb)
        if mode == "replace" and data_type in REPLACE_TABLOLARI:
            # Tur 17A H3: "tümünü yaz" yalnız DOSYADAKİ firma(lar)ın verisini siler (eskiden süzgeçsiz: tüm firmalar).
            # Silinen sayı + kapsam firmaları yanıtta (kuru çalıştırma dahil). Teklif: grup düzeyinde (aşağıda).
            replace_kapsami = _replace_sil(conn, kimlik, data_rows, mapping, data_type)

        _seen_rfq = TeklifReplaceKumesi()  # REPLACE modunda (talep no, firma) ilk görüldüğünde hedefli silmek için
        # sipariş kalemi: dosya tek doğruluk kaynağı (merge'de ikilenme yok). 17A K1: birleştirmede (yeniden eşleme
        # hariç — orada eşlemeden çıkarılan alan kasıtlı temizlenir) EŞLENMEMİŞ başlık/kalem sütunu korunur.
        koru = mode == "merge" and yb is None and siparis_turu
        kalemler = KalemYenileme(eslenmemis_sutunlar(mapping, KALEM_KAYNAK) if koru else ())
        # Tur 77 (KAPI): özet koruması birleştirmede ve yeniden eşlemede; kod hücrelerinin tamamı boş da olsa etiket sütunu
        # panel Excel'ini tanıtır (eşleme yukarıda düşmüş olabilir). Değiştirme (replace) dosyayı doğruluk kaynağı sayar.
        if siparis_turu and mode == "merge" and tesis_kod_esli:      # başlık: export.TESIS_SUTUNLARI etiket sütunu
            kimlik.tesis_etiket_kol = next((i for i, h in enumerate(headers) if str(h or "").strip() == "Tesis"), None)
        kalemler.replace_sira = "product_id" in eslenmemis_sutunlar(mapping, KALEM_KAYNAK)
        if goruntu is not None:
            kalemler.replace_onceki, kalemler.replace_sutun = goruntu.replace_onceki, goruntu.replace_sutun
            kalemler.replace_tesis = goruntu.replace_tesis
        elif koru and kimlik.tesis_bos_firmalar:    # Tur 77: birleştirmede boş firmanın tesisi aynı görüntüden geri gelir
            _tg = KalemYenileme()
            _tg.replace_goruntusu(conn, sorted(kimlik.tesis_bos_firmalar), match_key)
            kalemler.replace_tesis, kalemler.replace_sutun = _tg.replace_tesis, _tg.replace_sutun
        po_korunan = eslenmemis_sutunlar(mapping, PO_KAYNAK) if koru else ()
        talep_kalemleri = TalepKalemYenileme()   # Tur 13: talep kalemi — aynı kural
        # teklif grubu (T12A): birleştirmede dosyadaki grup DB'deki grubun yerine geçer (yeniden eşleme/replace hariç)
        kimlik.kalite = quality          # T13F ş2: yazım farkıyla eşleşme kalite raporuna
        tam_mukerrer = tam_mukerrer_tara(data_rows, mapping, quality, okuma.ilk_veri_satiri)   # KPI H3: yalnız uyarı
        kimlik.vkn_ad = vkn_adlari(data_rows, mapping)                  # T17C (K5)
        if yb is None:
            kimlik.vkn_sahip = vkn_sahipleri(kimlik, data_rows, mapping)  # T17C (K5)
        if data_type == "quotes":
            kimlik.teklif_kodlari = teklif_kod_haritasi(data_rows, mapping)   # T17C (K6) — ön taramadan ÖNCE
        teklifler = (TeklifYenileme(mapping, data_rows, okuma.ilk_veri_satiri, kimlik)
                     if data_type == "quotes" and mode == "merge" and yb is None else None)
        if yb is None:
            kimlik.vkn_cakisan = vkn_cakisan(data_rows, mapping)

        for i, row in enumerate(data_rows):
            # tamamen boş satırları atla
            if not any(c is not None and str(c).strip() != "" for c in row):
                skipped += 1
                continue
            # Kaynaktaki gerçek satır (1'den başlar): Excel'de başlık satırı + atlanan satırlar + 2
            row_no = i + okuma.ilk_veri_satiri
            kimlik.satir_no = row_no
            try:
                if data_type == "orders":
                    r = _import_order_row(conn, row, mapping, data_type, fallback_rates, match_key,
                                           quality=quality, row_no=row_no, extras=extras, kimlik=kimlik,
                                           kalemler=kalemler, damga=damga, yb=yb, po_korunan=po_korunan)
                elif data_type == "requisitions":
                    r = _import_req_row(conn, row, mapping, quality=quality, row_no=row_no,
                                        extras=extras, kimlik=kimlik, damga=damga, yb=yb,
                                        talep_kalemleri=talep_kalemleri)
                elif data_type == "quotes":
                    r = _import_quote_row(conn, row, mapping, mode=mode, seen_rfq=_seen_rfq,
                                           quality=quality, row_no=row_no, extras=extras, kimlik=kimlik,
                                           damga=damga, yb=yb, teklifler=teklifler)
                elif data_type == "ledger":
                    r = _import_ledger_row(conn, row, mapping, quality=quality, row_no=row_no,
                                           kimlik=kimlik, extras=extras, damga=damga, yb=yb)
                else:
                    continue

                if r == "inserted":
                    inserted += 1
                elif r == "updated":
                    updated += 1
                elif r == "skip":
                    skipped += 1

            except Exception as e:
                errors.append({"row": row_no, "error": str(e)})
                if len(errors) >= 50:
                    errors.append({"row": -1, "error": "50 hata sınırına ulaşıldı — import durduruldu"})
                    stopped_early = True
                    break

        _seen_rfq.kapsam_sonuc = _seen_rfq.kapsam(conn) if data_type == "quotes" and mode == "replace" else None
        tesis_ozet = _tesis_son_adimlar(conn, data_type, mapping, kimlik, quality, kalemler, talep_kalemleri,
                                        tesis_goruntu, _seen_rfq, yb, tesis_olcum)     # kuru çalıştırma dahil, işlem açıkken
        if siparis_turu:
            kalemler.kayip_hesapla(conn)       # T31E: işlem açıkken (kuru çalıştırma dahil)
        yeniden = yb.bitir(conn) if yb is not None else None
        if yeniden is not None and not dry_run and yeniden.get("degisiklik_yok"):
            # sıfır farklı gerçek yeniden eşleme uygulanmaz: işlem (açılan yükleme kaydı dahil) geri alınır
            raise YenidenEslemeDegisiklikYok("Yeni eşleme hiçbir değeri değiştirmiyor — uygulanmadı")
        if dry_run:
            conn.execute("ROLLBACK")
        else:
            if damga is not None and damga != YENIDEN_ESLEME_KURU_DAMGA:
                kimlik.dokum_araligi.yaz(conn, damga)
            grup_vkn_svc.isaretle(conn)      # Tur 80-A: yeni/güncellenen tedarikçi VKN'si grup listesindeyse işaretlenir
            _write_registry(conn, extras)
            if mode == "replace" or yb is not None:
                reconcile_field_registry(conn)     # silinen / temizlenen verinin anahtarı bayat kalmaz
            conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()

    ek = {}
    if siparis_turu:
        # Tur 17A: sipariş türünde eklenen/güncellenen SİPARİŞ sayısıdır (tekil). Eskiden satır başı sayılıyordu:
        # bu çalıştırmada açılan siparişin 2. satırı "güncellendi" oluyordu (boş DB'de 21.816 "güncellendi").
        # Kalem sayısı ayrı: items_inserted / items_deleted.
        inserted, updated = len(kalemler.yeni), len(kalemler.guncellenen)
        ek["sayac_birimi"] = "siparis"
    elif data_type == "requisitions":
        # 17I: talep türünde sayaç TEKİL talep (sipariş sayacıyla aynı sınıf); kalem sayısı ayrı alanlarda
        inserted, updated = talep_kalemleri.sayac()
        ek.update(sayac_birimi="talep", req_items_inserted=talep_kalemleri.eklenen,
                  req_items_deleted=talep_kalemleri.silinen)
    if data_type == "quotes" and mode == "replace":
        replace_kapsami = _seen_rfq.kapsam_sonuc
    # 17A H3: tümünü yaz kapsamı (merge'de None) — tüm türlerde
    ek["replace_kapsami"] = replace_kapsami
    if tesis_ozet is not None:           # Tur 77: yalnız Tesis Kodu eşliyse; tesissiz yüklemenin yanıtı birebir kalır
        ek["tesis"] = tesis_ozet
    if damga is not None and damga != YENIDEN_ESLEME_KURU_DAMGA:
        ek["import_run_id"] = damga
    if yeniden is not None:
        ek["yeniden_esleme"] = yeniden
    return {
        **ek,
        "ok": True,
        "inserted": inserted,
        "updated": updated,
        "skipped": skipped,
        "errors": errors,
        "total_rows": len(data_rows),
        "quality": quality.to_dict(),
        "partial": bool(errors),
        "stopped_early": stopped_early,
        "dry_run": dry_run,
        "free_fields": extras.free_fields(),
        "free_fields_dropped": extras.dropped,
        "unmapped_empty_columns": extras.empty_unmapped,
        # T12C: mevcut tedarikçinin boş VKN/kodu dolduruldu (alan sayısı) · dolu değerle çatışan (tedarikçi, alan,
        # değer) tekil sayısı — üzerine yazılmadı. Yeniden eşlemede ikisi de 0 (orada yeniden_esleme.tedarikci_catisma)
        "tedarikci_doldurulan": kimlik.tedarikci_doldurulan if kimlik is not None else 0,
        "tedarikci_catisma": len(kimlik._ted_catisma) if kimlik is not None else 0,
        # Tur 82: aday önekli tedarikçi (cari) kodu taşıyan satır — kod kimlik sayılmadı (VKN → ad); önekler ekran metni
        "aday_cari_kod": kimlik.aday_cari_kod() if kimlik is not None else 0,
        "aday_cari_onekleri": list(kimlik.aday_onekleri()) if kimlik is not None else [],
        # T17C (K6): kodsuz teklif satırı aynı firma + dahili no içindeki aynı adlı TEK kodlu ürüne bağlandı · aynı adla
        # birden çok kod olduğu için bağlanmadı (ayrı grup kaldı — insan kararı)
        "teklif_kod_tamamlanan": kimlik.teklif_kod_tamamlanan if kimlik is not None else 0,
        "teklif_kodsuz_belirsiz": kimlik.teklif_kodsuz_belirsiz if kimlik is not None else 0,
        # T13A: yazım farkıyla çift kayıt — aynı kimlik anahtarına düşen birden çok MEVCUT kayıt (firma/tedarikçi/ürün/
        # numara); en küçük kimlikli olan seçildi, birleştirme yapılmadı (karar insanın). Tekil anahtar sayısı.
        "yazim_farki_cift": kimlik.yazim_farki_cift() if kimlik is not None else 0,
        # Tur 15B: birebir/anahtar eşleşmesi yok, Veri düzeltme birleşme takma adıyla MEVCUT kayda bağlanan satır sayısı
        # (tür başına; yeni kayıt açılmadı)
        "takma_adla_eslesen": dict(kimlik.takma_adla_eslesen) if kimlik is not None else {"tedarikci": 0, "urun": 0},
        # KPI H3: bütün sütunlarıyla aynı satır sayısı + para birimine göre KDV hariç tutar (silinmedi, yazıldı)
        "tam_mukerrer": tam_mukerrer,
        # Tur 13: numara yalnız anahtarla eşleşti ama tedarikçi farklı → satır yazılmadı (örnekler kalite raporunda)
        "numara_cakismasi": sum(quality.to_dict()["numara_cakismasi"]["fields"].values()),
        # T13F ş2: numara / firma kodu birebir değil kimlik anahtarıyla eşleşti — tür başına satır sayısı (engel değil)
        "yazim_farkiyla_eslesen": quality.to_dict()["yazim_farkiyla_eslesen"]["fields"],
        # Sipariş türlerinde kalem yenileme özeti (önizleme = kuru çalıştırma dahil); diğer türlerde yok (None)
        **(kalemler.ozet() if siparis_turu else dict.fromkeys(KALEM_OZET_ANAHTARLARI)),
        # Teklif grubu yenileme özeti (yalnız teklif + birleştirme; replace / yeniden eşleme / diğer türler: None)
        **(teklifler.ozet() if teklifler is not None else dict.fromkeys(TEKLIF_OZET_ANAHTARLARI)),
    }


KALEM_OZET_ANAHTARLARI = ("items_replaced_orders", "items_deleted", "items_inserted", "items_alan_korunamadi",
                          "kalem_silinen_dosyada_yok", "kalem_azalan_siparis", "kalem_azalan_ornekler")   # +T31E

# Tur 17A K1 — sipariş başlığı / kalem sütunu → kaynağı olan eşleme alan(lar)ı. Sütunun TÜM kaynakları eşlenmemişse
# sütun "eşlenmemiş" sayılır ve birleştirmede (merge) mevcut değer KORUNUR. Türetilmiş anahtar (…_key) kaynağını izler.
# Kur: kur sütunu da para birimi de eşlenmemişse ikisi birlikte korunur (eşlenmemiş para biriminin "TRY" varsayılanı
# dolu bir döviz siparişini ezerdi); para birimi eşlenmişse kur bugünkü kuralla hesaplanır (kur kuralı değişmedi).
PO_KAYNAK: Dict[str, Tuple[str, ...]] = {
    "request_date": ("request_date",), "approval_date": ("approval_date",), "order_date": ("order_date",),
    "approval_to_order_days": ("approval_to_order_days",), "order_type": ("order_type",),
    "payment_terms": ("payment_terms",), "payment_method": ("payment_method",),
    "currency": ("currency",), "exchange_rate": ("exchange_rate", "currency"),
    "approval_info": ("approval_info",), "internal_req_no": ("internal_req_no",),
    "internal_req_key": ("internal_req_no",), "rfq_no": ("rfq_no",), "rfq_key": ("rfq_no",),
    "requestor": ("requestor",), "buyer": ("buyer",),
}
KALEM_KAYNAK: Dict[str, Tuple[str, ...]] = {
    "product_id": ("product_name",), "quantity": ("quantity",), "unit": ("unit",), "unit_price": ("unit_price",),
    "amount_excl_tax": ("amount_excl_tax",), "amount_incl_tax": ("amount_incl_tax",),
    "delivery_status": ("delivery_status",), "invoice_status": ("invoice_status",), "received_qty": ("received_qty",),
    "stock_entry_date": ("stock_entry_date",), "waybill_no": ("waybill_no",), "invoice_date": ("invoice_date",),
    "req_no": ("req_no",), "req_key": ("req_no",), "rfq_no": ("rfq_no",), "promised_date": ("termin_tarihi",),
    "invoice_amount": ("fatura_tutari",), "invoice_unit_price": ("fatura_birim_fiyati",), "yukleme_tipi": ("yukleme_tipi",),
    "invoice_no": ("fatura_no",), "invoice_key": ("fatura_no",),
    "invoice_currency": ("fatura_para_birimi",), "invoice_vat_included": ("fatura_kdv_dahil",),   # Tur 48-L
    "invoice_vat_rate": ("fatura_kdv_orani",),                                                     # Tur 48-T
    "line_status": ("siparis_durumu",), "closed_date": ("kapanma_tarihi",),
    "internal_req_no": ("internal_req_no",), "internal_req_key": ("internal_req_no",),     # T37D kalem dahili no
    "tesis_id": ("tesis_kodu",),     # Tur 77: kolon yokken birleştirme tesisi silmez (dosyadaki kolon doğruluk kaynağı)
    # 17I: kalem para birimi/kuru (T17C satır düzeyi) başlıktakiyle AYNI kuralla korunur — eskiden eşlenmemiş para
    # birimi "TRY" varsayılanı + boş kur dövizli kalemi ezerdi; okuma kalem para birimini esas aldığı için harcama
    # sessizce TL sayılırdı (K1 × K7). Eşleşmeyen yeni kalem bugünkü varsayılanı alır (items_alan_korunamadi).
    "currency": ("currency",), "exchange_rate": ("exchange_rate", "currency"),
}


def eslenmemis_sutunlar(mapping: Optional[Dict[str, Any]], kaynak: Dict[str, Tuple[str, ...]]) -> Tuple[str, ...]:
    """Kaynaklarının HİÇBİRİ eşlenmemiş tablo sütunları (K1: birleştirmede mevcut değer korunur)."""
    m = mapping or {}
    return tuple(k for k, alanlar in kaynak.items() if all(m.get(a) is None for a in alanlar))


def kalem_esi(eski: List[Optional[int]], kul: set, k: int, product_id: Optional[int], sira: bool) -> Optional[int]:
    """Sipariş kalemi eşleşme ANAHTARI (tek yer): yeni kalemin (sipariş içi k. sırada, ürünü `product_id`) karşılığı
    olan kullanılmamış eski kalemin indeksi — 1) aynı ürün (ilk kullanılmamış), 2) ürün yoksa ve `sira` ise aynı sıra.
    `KalemYenileme._eslestir` (alan taşıma; sıra yalnız ürün EŞLENMEMİŞSE + tek eski kalem yedeği) ve T31F kayıp
    ölçümü (`kalem_eslesmeyen`) bunu kullanır. Siparişte satır no (line_no) sütunu yok — anahtara girmez."""
    if product_id is not None:
        return next((j for j, p in enumerate(eski) if j not in kul and p == product_id), None)
    if sira and k < len(eski) and k not in kul:
        return k
    return None


def kalem_tesis_belirsiz(eski: List[Tuple[Optional[int], Optional[int]]], product_id: Optional[int]) -> bool:
    """Tur 77: kalemde satır kimliği yok. Aynı ürünün (ürün yoksa tüm siparişin) eski kalemleri (ürün, tesis) FARKLI tesisteyse
    (boş da farklı sayılır) sırayla eşleşme tesisi yanlış kaleme taşır: eşleme yapılmaz. Tesissiz veride daima False."""
    return len({t for p, t in eski if product_id is None or p == product_id}) > 1


def kalem_eslesmeyen(eski: List[Optional[int]], yeni: List[Optional[int]]) -> int:
    """T31F: eski kalemlerden (ürün listesi, kalem sırasıyla) yeni kalemlerin hiçbiriyle eşleşmeyenlerin sayısı =
    "dosyada yok" silinen kalem. Eşleşme `kalem_esi` (ürün kimliği, ürün yoksa sıra). Tek-eski-kalem yedeği BURADA
    YOK: o yalnız eşlenmemiş alanı taşımak içindir; ürünü farklı tek kalem ({A} → {C}) kayıptır."""
    kul: set = set()
    for k, p in enumerate(yeni):
        j = kalem_esi(eski, kul, k, p, sira=True)
        if j is not None:
            kul.add(j)
    return len(eski) - len(kul)


def kalem_ornek_adi(no: Any, order_key: Any, order_type: Any) -> Any:
    """T31F (DÜŞÜK-2): örnek sipariş adı — tipli siparişte "no · tip" (aynı numaranın iki tipi ayırt edilsin)."""
    t = anahtar_tipi(order_key)
    return no if t is None or no is None else f"{no} · {order_type or t}"


class KalemYenileme:
    """Sipariş kalemi yazma kuralı — TEK yardımcı (dosya, pano, ileride SQL: hepsi `apply_mapping` → buradan).
    Dosya, içindeki siparişlerin kalemleri için TEK DOĞRULUK KAYNAĞIDIR (Tur 6 importer-fix): bir çalıştırmada
    veritabanında ÖNCEDEN var olan bir sipariş İLK kez görüldüğünde eski kalemleri silinir; aynı çalıştırmadaki
    sonraki satırları eklenir (çok kalemli sipariş korunur). Dosyada olmayan siparişe DOKUNULMAZ. Bu çalıştırmada
    eklenen sipariş 'görülmüş' sayılır → sonraki satırda bulunduğunda kalemleri silinmez.
    Eski davranış (koşulsuz ekleme) birleştirme modunda aynı dökümü yeniden yükleyince kalemleri ikiliyordu.
    REPLACE: kalemler transaction başında zaten silinir; burada yalnız bu çalıştırmanın siparişleri görülür → etkisiz.
    Silme, satırın kalemi yazılmadan HEMEN önce yapılır: satır daha önce hata verirse eski kalem yerinde kalır.
    Tur 17A K1 — eşlenmemiş alan korunur (teklifteki T12F deseni): `korunan` (dosyada EŞLENMEMİŞ kalem sütunları)
    doluysa eski kalemler silinmeden önce okunur; yeni kalem eski kalemle eşleştirilir, eşlenmemiş sütun ve serbest
    alan (extra) eskiden taşınır. Eşleşme: 1) aynı ürün (ilk kullanılmamış), 2) ürün eşlenmemişse sipariş içi sıra,
    3) eski tek kalemse o (tesis hariç, Tur 77: yedek kalem kimliği değildir, yeni kalem tesis devralmaz).
    Kurulamazsa eşlenmemiş alan boş kalır → `items_alan_korunamadi` (sessiz değil).
    Eşlenmiş alan dosyadaki değeri alır (hücre boşsa boş — T12F kuralı, kasıtlı).
    Sayaç (Tur 17A): `yeni` bu çalıştırmada AÇILAN sipariş, `guncellenen` önceden var olup güncellenen sipariş."""

    def __init__(self, korunan: Tuple[str, ...] = ()):
        self.gorulen: set = set()
        self.baslik: Dict[int, Dict[str, Dict[Any, list]]] = {}   # T29A K2: sipariş → alan → değer → [sayı, sıra]
        self.acilan: set = set()        # bu çalıştırmada açılan sipariş (satırı hata verse de)
        self.yeni: set = set()          # bu çalıştırmada açılan ve en az bir satırı TAMAMLANAN sipariş
        self.guncellenen: set = set()   # önceden var olan, bu çalıştırmada güncellenen sipariş
        self.korunan = tuple(korunan)
        self.eski: Dict[int, List[Dict[str, Any]]] = {}   # sipariş → silinen eski kalemler (yalnız korunan varsa)
        self.kullanilan: Dict[int, set] = {}
        self.sira: Dict[int, int] = {}                    # sipariş → bu çalıştırmada yazılan kalem sayısı
        self.siparis = 0      # kalemleri dosyadakiyle değiştirilen mevcut sipariş sayısı
        self.silinen = 0      # silinen eski kalem
        self.eklenen = 0      # bu çalıştırmada yazılan kalem (tüm siparişler)
        self.korunamadi = 0   # eski kalemle eşleşme kurulamadı, eşlenmemiş alan boş yazıldı
        self.tesis_eslesmedi = 0   # Tur 77: `kalem_tesis_belirsiz`: konumla eşlenmedi, kalem atanmamış
        self.tesis_eslesmedi_siparis: set = set()
        # Tur 31E — kural değişmedi, yalnız ÖLÇÜLÜR: silinen eski kalemden dosyada KARŞILIĞI olmayan "dosyada yok"
        # silinen kalemdir (iki dosyaya bölünmüş sipariş, haftalık döküm). T31F: KİMLİK tabanlı — eşleşme `_eslestir`
        # ile aynı anahtar (`kalem_esi`: ürün kimliği, ürün yoksa sipariş içi sıra); eşit/fazla sayıda FARKLI kalem de
        # sayılır, aynı kalemler (sıra/içerik farklı) 0. Merge: silinen eski kalemlerin ürünü sipariş kimliğiyle;
        # replace: `_replace_sil` öncesi anlık görüntü (firma, anahtar) ile — sipariş silinip yeniden açılır.
        self.onceki: Dict[int, List[Optional[int]]] = {}  # sipariş → bu çalıştırmada silinen eski kalemlerin ürünü
        self.replace_onceki: Dict[Tuple[int, Any], List[Optional[int]]] = {}
        self.yazilan: Dict[int, List[Optional[int]]] = {}  # sipariş → bu çalıştırmada yazılan kalemlerin ürünü
        self.replace_sutun = "order_key"
        self.replace_sira = True   # Tur 77: ürün eşlenmişken ürün hücresi boş kalem sıradan tesis almaz
        # Tur 77: replace öncesi (firma, anahtar) → [(ürün, tesis)]; yalnız en az bir kalemi tesisli siparişler
        self.replace_tesis: Dict[Tuple[int, Any], List[Tuple[Optional[int], Optional[int]]]] = {}
        self._rt_anahtar: Dict[int, Optional[Tuple[int, Any]]] = {}
        self._rt_kul: Dict[int, set] = {}
        self.kayip: Dict[str, Any] = {"kalem_silinen_dosyada_yok": 0, "kalem_azalan_siparis": 0,
                                      "kalem_azalan_ornekler": []}

    def yeni_siparis(self, order_id: int) -> None:
        self.gorulen.add(order_id)
        self.acilan.add(order_id)

    def say(self, order_id: int) -> None:
        """Satır TAMAMLANINCA (kalem yazıldı) çağrılır — hata veren satır sayılmaz (eski satır sayacıyla aynı kural)."""
        (self.yeni if order_id in self.acilan else self.guncellenen).add(order_id)

    def _eslestir(self, order_id: int, product_id: Optional[int]) -> Tuple[Optional[Dict[str, Any]], bool]:
        """Dönen: (eski kalem, tek-eski-kalem yedeğiyle mi eşleşti)."""
        eski = self.eski.get(order_id) or []
        kul = self.kullanilan.setdefault(order_id, set())
        secim = kalem_esi([e["product_id"] for e in eski], kul, self.sira.get(order_id, 0), product_id,
                          sira="product_id" in self.korunan)
        yedek = secim is None and len(eski) == 1 and 0 not in kul
        if yedek:
            secim = 0
        if secim is None:
            return None, False
        kul.add(secim)
        return eski[secim], yedek

    def kalem_yaz(self, conn, order_id: int, keys: List[str], vals: List[Any]) -> None:
        if order_id not in self.gorulen:
            self.gorulen.add(order_id)
            self.siparis += 1
            if self.korunan:
                sut = ", ".join(dict.fromkeys(("product_id",) + self.korunan + ("extra",)))
                self.eski[order_id] = [dict(r) for r in conn.execute(
                    f"SELECT {sut} FROM order_items WHERE order_id=? ORDER BY id", (order_id,))]
                onceki = [e["product_id"] for e in self.eski[order_id]]
            else:                                         # T31F: kimlik tabanlı ölçüm için eski kalemin ürünü
                onceki = [r[0] for r in conn.execute(
                    "SELECT product_id FROM order_items WHERE order_id=? ORDER BY id", (order_id,))]
            n = conn.execute("DELETE FROM order_items WHERE order_id=?", (order_id,)).rowcount
            self.silinen += n
            if n:
                self.onceki[order_id] = onceki
        if self.korunan and self.eski.get(order_id):
            d = dict(zip(keys, vals))
            urun = d.get("product_id")
            e, yedek = self._eslestir(order_id, urun)
            tesis_korunan = "tesis_id" in self.korunan
            belirsiz = tesis_korunan and kalem_tesis_belirsiz(
                [(x["product_id"], x["tesis_id"]) for x in self.eski[order_id]], urun)
            if belirsiz:
                self._tesis_eslesmedi_say(order_id)
            # Tur 77: korunan YALNIZ tesis iken davranış bugünkü "korunan boş" ile aynı kalır: extra birleşmez, korunamadı
            # yalnız eski kalemde gerçekten tesis varken sayılır (tesissiz veride sıfır fark)
            yalniz_tesis = self.korunan == ("tesis_id",)
            if e is None:
                if not yalniz_tesis or (not belirsiz and any(x["tesis_id"] is not None for x in self.eski[order_id])):
                    self.korunamadi += 1
            else:
                if yedek and tesis_korunan and e["tesis_id"] is not None:
                    self.korunamadi += 1
                for c in self.korunan:
                    d[c] = e[c]
                if tesis_korunan and (belirsiz or yedek):
                    d["tesis_id"] = None      # Tur 77: yeni kalem ya da belirsiz eşleşme tesis devralmaz, atanmamış kalır
                if e.get("extra") and not yalniz_tesis:
                    d["extra"] = _merge_extra(e["extra"], _loads(d.get("extra")))
                keys, vals = list(d.keys()), list(d.values())
        if self.replace_tesis and "tesis_id" not in keys:
            keys, vals = self._replace_tesis_tasi(conn, order_id, keys, vals)
        self.sira[order_id] = self.sira.get(order_id, 0) + 1
        conn.execute(
            f"INSERT INTO order_items({', '.join(keys)}) VALUES({', '.join(['?']*len(keys))})", vals)
        self.eklenen += 1
        self.yazilan.setdefault(order_id, []).append(vals[keys.index("product_id")] if "product_id" in keys else None)

    def _tesis_eslesmedi_say(self, order_id: int) -> None:
        self.tesis_eslesmedi += 1
        self.tesis_eslesmedi_siparis.add(order_id)

    def tesis_eslesmedi_ornek(self, conn) -> str:
        """Uyarı örneği: konumla eşlenmeyen kalemli ilk beş siparişin numarası."""
        kimlik = sorted(self.tesis_eslesmedi_siparis)[:5]
        return ", ".join(str(r[0]) for r in conn.execute(
            f"SELECT COALESCE(order_no, internal_req_no) FROM main.purchase_orders WHERE id IN ({','.join('?' * len(kimlik))}) "
            "ORDER BY id", kimlik))

    def _replace_tesis_tasi(self, conn, order_id: int, keys: List[str], vals: List[Any]) -> Tuple[List[str], List[Any]]:
        """Tur 77: Tesis Kodu eşlenmemiş değiştirme (replace): sipariş silinip açıldı; tesis anlık görüntüden `kalem_esi`
        ile geri gelir (firma + kimlik anahtarı, sonra ürün; ürün eşlenmemişse sıra). Eşleşmeyen kalem atanmamış +
        `items_alan_korunamadi`; `kalem_tesis_belirsiz` ise atanmamış + `tesis_kalem_eslesmedi`."""
        if order_id not in self._rt_anahtar:
            r = conn.execute(f"SELECT company_id, {self.replace_sutun} AS k FROM purchase_orders WHERE id=?",
                             (order_id,)).fetchone()
            self._rt_anahtar[order_id] = (r["company_id"], r["k"]) if r is not None else None
        eski = self.replace_tesis.get(self._rt_anahtar[order_id])
        if not eski:
            return keys, vals
        kul = self._rt_kul.setdefault(order_id, set())
        urun = vals[keys.index("product_id")] if "product_id" in keys else None
        if kalem_tesis_belirsiz(eski, urun):
            self._tesis_eslesmedi_say(order_id)
            return keys, vals
        secim = kalem_esi([p for p, _ in eski], kul, self.sira.get(order_id, 0), urun, sira=self.replace_sira)
        if secim is None:
            self.korunamadi += 1
            return keys, vals
        kul.add(secim)
        return keys + ["tesis_id"], vals + [eski[secim][1]]

    def replace_goruntusu(self, conn, kapsam: List[int], match_key: str) -> None:
        """Tur 31E: replace silmeden ÖNCE kapsam firmalarındaki siparişlerin kalemleri (firma, kimlik anahtarı) —
        T31F: sayı değil kalemlerin ürünü (kimlik tabanlı ölçüm), kalem sırasıyla."""
        self.replace_sutun = "internal_req_no" if match_key == "internal_req_no" else "order_key"
        if not kapsam:
            return
        yer = ",".join("?" * len(kapsam))
        for r in conn.execute(
                f"SELECT po.company_id, po.{self.replace_sutun} AS k, oi.product_id AS p, oi.tesis_id AS t "
                f"FROM purchase_orders po "
                f"JOIN order_items oi ON oi.order_id = po.id WHERE po.company_id IN ({yer}) "
                f"AND po.{self.replace_sutun} IS NOT NULL ORDER BY po.id, oi.id", kapsam):
            self.replace_onceki.setdefault((r["company_id"], r["k"]), []).append(r["p"])
            self.replace_tesis.setdefault((r["company_id"], r["k"]), []).append((r["p"], r["t"]))
        self.replace_tesis = {a: v for a, v in self.replace_tesis.items() if any(t is not None for _, t in v)}

    def kayip_hesapla(self, conn) -> None:
        """Tur 31E: işlem kapanmadan (kuru çalıştırmada ROLLBACK'ten önce) dosyada olmayan silinen kalem.
        T31F: KİMLİK tabanlı — eski kalemlerden bu çalıştırmada yazılan hiçbir kalemle eşleşmeyenler (`kalem_esi`)."""
        azalan: List[Tuple[int, int]] = []
        for oid, eski in self.onceki.items():
            f = kalem_eslesmeyen(eski, self.yazilan.get(oid, []))
            if f:
                azalan.append((oid, f))
        if self.replace_onceki:
            kalan = dict(self.replace_onceki)
            for oid in sorted(self.acilan):
                r = conn.execute(f"SELECT company_id, {self.replace_sutun} AS k FROM purchase_orders WHERE id=?",
                                 (oid,)).fetchone()
                eski = kalan.pop((r["company_id"], r["k"]), []) if r is not None else []
                f = kalem_eslesmeyen(eski, self.yazilan.get(oid, []))
                if f:
                    azalan.append((oid, f))
        azalan.sort()
        ornek = []
        for oid, _ in azalan[:3]:
            r = conn.execute("SELECT order_no, internal_req_no, order_key, order_type FROM purchase_orders WHERE id=?",
                             (oid,)).fetchone()
            if r is not None:
                ornek.append(kalem_ornek_adi(r["order_no"] or r["internal_req_no"], r["order_key"], r["order_type"]))
        self.kayip = {"kalem_silinen_dosyada_yok": sum(f for _, f in azalan), "kalem_azalan_siparis": len(azalan),
                      "kalem_azalan_ornekler": ornek}

    def ozet(self) -> Dict[str, Any]:
        return {"items_replaced_orders": self.siparis, "items_deleted": self.silinen,
                "items_inserted": self.eklenen, "items_alan_korunamadi": self.korunamadi, **self.kayip}


class TalepKalemYenileme:
    """Talep kalemi yazma kuralı (Tur 13, sözleşme §3) — KalemYenileme ile AYNI desen: talep bu çalıştırmada İLK kez
    görüldüğünde eski kalemleri silinir, dosyadaki her satır bir kalem olarak eklenir (satır sırası = line_no).
    Eskiden UNIQUE(req_no, firma) başlığı çok kalemli talebi tek satıra indiriyordu (son satır kalıyordu — sessiz kayıp).
    Dosyada olmayan talebe DOKUNULMAZ. Silme, satırın kalemi yazılmadan hemen önce (satır hata verirse eski kalem kalır)."""

    def __init__(self):
        self.sira: Dict[int, int] = {}     # talep kimliği → bu çalıştırmada yazılan son kalem no
        self.baslik: Dict[int, Dict[str, Dict[Any, list]]] = {}   # T29A K2: talep → alan → değer → [sayı, sıra]
        self.acilan: set = set()           # 17I: bu çalıştırmada AÇILAN talep (sayaç tekil talep, sipariş gibi)
        self.silinen = 0
        self.eklenen = 0

    def kalem_yaz(self, conn, requisition_id: int, data: Dict[str, Any], yeni: bool = False) -> None:
        if yeni:
            self.acilan.add(requisition_id)
        if requisition_id not in self.sira:
            self.silinen += conn.execute("DELETE FROM requisition_items WHERE requisition_id=?",
                                         (requisition_id,)).rowcount
            self.sira[requisition_id] = 0
        self.sira[requisition_id] += 1
        d = dict(data, requisition_id=requisition_id, line_no=self.sira[requisition_id])
        keys = list(d)
        conn.execute(f"INSERT INTO requisition_items({', '.join(keys)}) VALUES({', '.join('?' * len(keys))})",
                     [d[k] for k in keys])
        self.eklenen += 1

    def sayac(self) -> Tuple[int, int]:
        """(eklenen, güncellenen) TEKİL talep — 17I: eskiden satır başı sayılıyordu; bu çalıştırmada açılan talebin 2.
        satırı "güncellendi" oluyordu (boş DB'de 02 → 4.338 eklendi / 8.221 güncellendi)."""
        return len(self.acilan), len(set(self.sira) - self.acilan)


TEKLIF_OZET_ANAHTARLARI = ("quote_groups_replaced", "quotes_deleted", "quotes_inserted", "quotes_alan_korunamadi",
                           "teklif_yeniden_baglanan", "quotes_unchanged")
_TEKLIF_TICARI_SART = ("yukleme_tipi", "odeme_kosulu", "teslim_gunu", "gecerlilik_tarihi")   # veri girişi 2026-10-04
_TEKLIF_KORUNAN = ("quantity", "unit", "quote_date", "notes",   # dosyada eşlenmemişse eski satırdan korunur (T12F)
                   "exchange_rate",                               # T30A: teklif kuru da (eşlenmemiş kur NULL yazmaz)
                   ) + _TEKLIF_TICARI_SART + (                    # denetim B1: ticari şartlar da (sipariş fatura br. fiyatı gibi)
                   _TEKLIF_TESIS := ("tesis_id", "tesis_kaynak"))  # Tur 77: kaynağı tek alan: tesis_kodu


def _teklif_ham_anahtar(row, m, kimlik: Optional[KimlikOnbellegi] = None) -> Optional[Tuple]:
    """Teklif grubunun dosyadaki anahtarı — kimlik çözümüyle birebir (T13A: kimlik anahtarları; numaralar ve firma kodu
    `numara_anahtari`, tedarikçi/ürün adı `ad_anahtari`. Tedarikçi yalnız adla, ürün yalnız ad + kodsuz eşleşir → bu
    anahtar ↔ (firma, tedarikçi, ürün) kimliği 1:1; "Ted A" / "TED A." aynı gruba düşer)."""
    req, firma = _str(row, m.get("internal_req_no")), _str(row, m.get("company_code"))
    if not req or not firma:
        return None
    if kimlik is not None:   # mevcut kayda çözülen öğe kimliğiyle (birebir-önce kuralı), yeni öğe anahtarıyla
        return kimlik.teklif_grubu_bak(_str(row, m.get("rfq_no")), req, firma, _str(row, m.get("supplier_name")),
                                       _str(row, m.get("product_name")), _str(row, m.get("supplier_vkn")),
                                       _str(row, m.get("product_code")), _str(row, m.get("supplier_code")))
    return (numara_anahtari(_str(row, m.get("rfq_no"))), numara_anahtari(req), numara_anahtari(firma.upper()),
            ad_anahtari(_str(row, m.get("supplier_name"))), ad_anahtari(_str(row, m.get("product_name"))))


def _eski_teklif_kimlikleri(conn, kimlik: KimlikOnbellegi, sid: Optional[int], pid: Optional[int],
                            ad: Optional[str], urun: Optional[str], vkn: Optional[str],
                            kod: Optional[str], ted_kod: Optional[str] = None, firma: Optional[int] = None) -> Tuple:
    """T13F #4: teklif satırının tedarikçisi VKN ile / ürünü kodla bulunduğunda, ESKİ yüklemenin (kodsuz / VKN'siz,
    yalnız adla) aynı ad anahtarıyla açtığı tedarikçi / ürün kimliği. Dönen (sid, pid) çiftleri — mevcut çift hariç.
    Tedarikçi: ad anahtarıyla bulunan kayıt VKN'siz ya da VKN'si aynı olmalı (başka VKN = başka şirket, bağlanmaz).
    Ürün: yalnız KODSUZ aynı ad kaydı (başka kodlu aynı adlı ürün = farklı ürün, bağlanmaz).
    Tur 82: tedarikçi cari kodla bulunduysa (geçerli VKN yok) ad kaydı kodsuz ya da aynı kodlu, VKN'si de kodla bulunan
    kaydınkiyle çelişmiyorsa eski kimliktir (kodsuz eski yükleme yeniden yüklenince grup iki tedarikçiye bölünmez).
    Kod karşılaştırması FİRMA KAPSAMLI: ad kaydının BU firmada başka kodu varsa başka cari hesaptır (bağlanmaz); başka
    firmadaki kodu (Canias: firma başına ayrı cari kod) engel değildir."""
    by_vkn, by_ad = kimlik.tedarikci()
    by_kod, by_ad_kod = kimlik.urun()
    sids = [sid]
    vkn_var = kimlik_vkn(vkn) is not None                   # KPI H1: yalnız geçerli VKN
    kod_k = tedarikci_kod_anahtari(kimlik.tedarikci_kodu(ted_kod))     # Tur 82: aday önekli kod kimlik değil
    if ad and (vkn_var or kod_k is not None):
        s2 = by_ad.bak(str(ad).strip())
        if s2 is not None and s2 != sid:
            r = conn.execute("SELECT vkn FROM suppliers WHERE id=?", (s2,)).fetchone()
            v2 = numara_anahtari(kimlik_vkn(r[0])) if r is not None else None
            if r is not None and vkn_var:
                uygun = v2 is None or v2 == numara_anahtari(vkn)
            elif r is not None:                             # Tur 82: kodla bulunan kayıt (firma kapsamlı kod)
                baska_kod = kimlik.tedarikci_firma_kodlari(firma, s2) - {kod_k}
                r1 = conn.execute("SELECT vkn FROM suppliers WHERE id=?", (sid,)).fetchone()
                v1 = numara_anahtari(kimlik_vkn(r1[0])) if r1 is not None else None
                uygun = not baska_kod and (v2 is None or v2 == v1)
            else:
                uygun = False
            if uygun:
                sids.append(s2)
    pids = [pid]
    if urun and kod and numara_anahtari(kod) is not None:
        p2 = by_ad_kod.bak((str(urun).strip(), None))
        if p2 is not None and p2 != pid:
            pids.append(p2)
    return tuple((s, p) for s in sids for p in pids if (s, p) != (sid, pid))


class TeklifYenileme:
    """Teklif satırı yazma kuralı — birleştirme (merge) modu (T12A; KalemYenileme ile aynı kalıp).
    Grup anahtarı = eşleştirme anahtarı: firma + dahili sipariş no (+ rfq_no; yoksa NULL) + tedarikçi + ürün.
    Dosya, içindeki teklif GRUPLARI için tek doğruluk kaynağıdır: grubun DB'deki satırları dosyanın o gruptaki
    satırlarıyla değiştirilir (satır sayısı ve fiyatlar dosyadaki gibi; tam aynı satır iki kez gelirse iki satır kalır).
    Dosyada geçmeyen gruba DOKUNULMAZ.
    Eski davranış: fiyatsız anahtarla `fetchone()` → aynı anahtarlı birden çok teklif tek satıra iniyordu (sessiz kayıp).
    T12F — eşlenmemiş alan korunur: dosyada EŞLENMEMİŞ çekirdek alan (miktar, birim, tarih, not) ve serbest alan (extra)
    eski satırdan taşınır; eşlenmiş alan dosyadaki değeri alır (dosya boşsa boş — kasıtlı). Eski satır eşleşmesi grup
    ilk görüldüğünde dosyanın o gruptaki TÜM satırlarıyla (ön tarama) kurulur: 1) aynı fiyat + para birimi, 2) kalan
    satırlar grup içi sırayla (eski ve yeni satır sayısı eşitse), 3) tek satırlı grupta kalan ilk yeni satır. Eşleşme
    kurulamayan yeni satırda eşlenmemiş alan boş kalır → `quotes_alan_korunamadi` (sessiz değil).
    T12F — silme satır yazıldıktan SONRA: eski satırlar grubun ilk BAŞARILI satırı eklendikten sonra silinir; satır
    hata verirse (INSERT istisnası) grup yerinde kalır, sonraki satır grubu yeniden açar.
    Satır durumu eski sayaçlarla uyumlu: aynı fiyat+para birimli eski satırın yerine geçen = "skip", önceden var
    olan gruba yazılan diğer satır = "updated", yeni grup = "inserted"."""

    def __init__(self, mapping: Optional[Dict[str, Optional[int]]] = None, data_rows: Optional[List] = None,
                 ilk_satir: int = 0, kimlik: Optional[KimlikOnbellegi] = None):
        self.gorulen: set = set()
        self.eski_var: set = set()     # DB'de eski satırı olan gruplar
        self.atama: Dict[int, Tuple[Dict[str, Any], bool]] = {}   # satır no → (eski satır, aynı fiyat mı)
        m = mapping or {}
        self.korunan = tuple(k for k in _TEKLIF_KORUNAN if m.get("tesis_kodu" if k in _TEKLIF_TESIS else k) is None)
        # Tur 77: korunan yalnız tesis iken `quotes_alan_korunamadi` bugünkü gibi kalır (yalnız gerçekten tesisli grupta)
        self.cekirdek_korunan = any(k not in _TEKLIF_TESIS for k in self.korunan)
        self.tesisli_gruplar: set = set()
        self.dosya: Dict[Tuple, List[Tuple[int, Any, Any]]] = {}  # ham grup anahtarı → [(satır no, fiyat, para)]
        self.satir_ham: Dict[int, Tuple] = {}   # T13A: satır no → ön taramadaki grup anahtarı (yazımda aynısı kullanılır)
        for i, row in enumerate(data_rows or []):
            ham = _teklif_ham_anahtar(row, m, kimlik)
            if ham is not None:
                self.satir_ham[i + ilk_satir] = ham
                self.dosya.setdefault(ham, []).append(
                    (i + ilk_satir, _float(row, m.get("price")), _str(row, m.get("currency"))))
        self.grup = 0          # satırları dosyadakiyle değiştirilen mevcut grup sayısı
        self.silinen = 0       # silinen eski teklif satırı
        self.eklenen = 0       # bu çalıştırmada yazılan teklif satırı
        self.korunamadi = 0    # eski grupta eşleşme kurulamadı, eşlenmemiş alan boş yazıldı
        self.yeniden_baglanan = 0   # T13F #4: eski tedarikçi/ürün kimliğiyle kurulmuş olup bu gruba katılan eski grup
        self.aynen = 0         # Tur 47 E: aynı fiyat+para birimli eski satırın yerine YAZILAN satır ("skip" sayacında;
                               # gerçek atlama değil — önizleme ayırır). Çekirdek mantık değişmedi, yalnız sayaç.

    @staticmethod
    def _ata(eski: List[Dict[str, Any]], dosya: List[Tuple[int, Any, Any]]) -> Dict[int, Tuple[Dict[str, Any], bool]]:
        kalan = list(range(len(eski)))
        atama: Dict[int, Tuple[Dict[str, Any], bool]] = {}
        bekleyen = []
        for rn, p, c in dosya:
            for j in kalan:
                if eski[j]["price"] == p and eski[j]["currency"] == c:
                    atama[rn] = (eski[j], True)
                    kalan.remove(j)
                    break
            else:
                bekleyen.append(rn)
        if len(eski) == len(dosya):
            for rn, j in zip(bekleyen, kalan):
                atama[rn] = (eski[j], False)
        elif len(eski) == 1 and kalan and bekleyen:
            atama[bekleyen[0]] = (eski[kalan[0]], False)
        return atama

    @staticmethod
    def _grup_satirlari(conn, anahtar: Tuple) -> List[Dict[str, Any]]:
        rfq, req, cid, sid, pid = anahtar
        esit = "rfq_no=?" if rfq else "rfq_no IS NULL"
        prm = ((rfq,) if rfq else ()) + (req, cid, sid, pid)
        return [dict(r) for r in conn.execute(
            f"SELECT id, price, currency, {', '.join(_TEKLIF_KORUNAN)}, extra FROM quotes WHERE {esit} "
            "AND internal_req_no=? AND company_id=? AND supplier_id IS ? AND product_id IS ? ORDER BY id",
            prm).fetchall()]

    def yaz(self, conn, anahtar: Tuple, ham: Optional[Tuple], row_no: int, data: Dict[str, Any],
            quote_extra: Dict, eski_kimlikler: Tuple = ()) -> str:
        """`eski_kimlikler` (T13F #4): aynı firma + talep no (+ rfq) altında ESKİ tedarikçi/ürün kimliğiyle kurulmuş
        grubun (sid, pid) çiftleri — ürün kodla / tedarikçi VKN ile bulunduğunda, eski yüklemenin adla açtığı kodsuz
        ürün / VKN'siz tedarikçi kaydı. Bulunan eski grup da bu grubun parçası sayılır ve YENİLENİR (ikilenme yok);
        sayılır: `teklif_yeniden_baglanan`. Bu çalıştırmada zaten yazılmış grup (görülen) aranmaz."""
        ids = None
        atama = self.atama
        if anahtar not in self.gorulen:
            rows = self._grup_satirlari(conn, anahtar)
            rfq, req, cid = anahtar[:3]
            yeniden = 0
            for sid2, pid2 in eski_kimlikler:
                eski_anahtar = (rfq, req, cid, sid2, pid2)
                if eski_anahtar == anahtar or eski_anahtar in self.gorulen:
                    continue
                ek = self._grup_satirlari(conn, eski_anahtar)
                if ek:
                    rows += ek
                    yeniden += 1
            ids = [r["id"] for r in rows]
            if any(r["tesis_id"] is not None for r in rows):
                self.tesisli_gruplar.add(anahtar)
            atama = self._ata(rows, self.dosya.get(ham, [])) if rows else {}
        var = bool(ids) if ids is not None else anahtar in self.eski_var
        eski, ayni = atama.get(row_no, (None, False))
        tasinan = None
        tesissiz_satir = "tesis_id" not in data      # kolon eşlenmemiş ya da firmanın Tesis Kodu dosyada tamamen boş
        if eski is not None:
            tasinan = eski["extra"]
            for k in self.korunan:
                data[k] = eski[k]
            if tesissiz_satir:
                data.update((k, eski[k]) for k in _TEKLIF_TESIS)
        data["extra"] = _merge_extra(tasinan, quote_extra) if tasinan else _dumps(quote_extra)
        keys = list(data.keys())
        conn.execute(f"INSERT INTO quotes({', '.join(keys)}) VALUES({', '.join(['?'] * len(keys))})",
                     [data[k] for k in keys])
        if ids is not None:            # grubun ilk BAŞARILI satırı: eski satırlar şimdi silinir
            self.gorulen.add(anahtar)
            if ids:
                conn.execute(f"DELETE FROM quotes WHERE id IN ({','.join('?' * len(ids))})", ids)
                self.eski_var.add(anahtar)
                self.atama.update(atama)
                self.grup += 1
                self.silinen += len(ids)
                self.yeniden_baglanan += yeniden
        self.eklenen += 1
        if var and eski is None and (self.cekirdek_korunan or (tesissiz_satir and anahtar in self.tesisli_gruplar)):
            self.korunamadi += 1
        if ayni:
            self.aynen += 1
        return "skip" if ayni else ("updated" if var else "inserted")

    def ozet(self) -> Dict[str, int]:
        return {"quote_groups_replaced": self.grup, "quotes_deleted": self.silinen, "quotes_inserted": self.eklenen,
                "quotes_alan_korunamadi": self.korunamadi, "teklif_yeniden_baglanan": self.yeniden_baglanan,
                "quotes_unchanged": self.aynen}


# ─── T24A: çok kalemli siparişte başlık birleştirme (Canias dökümü, KAPI 2026-10-02) ───────────────────────
# Sipariş başlığı (purchase_orders) her kalem satırında yeniden yazılıyordu → SON kalemin değeri kalıyordu: 01.01.1975
# yer tutucusu (→ boş) önceki kalemlerin GERÇEK onay tarihini eziyordu (Excel'de dolu onay, DB'de boş).
# Kural — YALNIZ aynı yüklemede aynı siparişin sonraki kalemleri için (sonraki yükleme dosyadaki değeri yazar):
#   boş değer önceki DOLU değeri EZMEZ; birden çok farklı dolu değer → tarihte EN ERKEN, diğerlerinde EN SIK dolu
#   değer, eşitlikte sözlük sırasında ilk (T29A K2; tedarikçide ad). Tamamen satır sırasından bağımsızdır.
# Para birimi / kur başlığı BİLEREK dışarıda (T17C: kalemin kendi kuru var; kur işleri Tur 27).
BASLIK_EN_ERKEN = ("request_date", "approval_date", "order_date")
BASLIK_ILK_DOLU = ("supplier_id", "order_type", "payment_terms", "payment_method", "approval_info", "rfq_no",
                   "requestor", "internal_req_no", "approval_to_order_days", "buyer")
BASLIK_BIRLESTIRME_KURALI = ("aynı yüklemede çok kalemli sipariş: boş kalem değeri dolu başlık değerini ezmez; farklı "
                             "dolu değerlerden tarihte en erken, diğer alanlarda en sık dolu değer (eşitlikte sözlük "
                             "sırası) kalır")


# T27A: talep başlığı (requisitions) AYNI kuralla — Talep No başına çok satırlı dökümde son satır başlığı yeniden
# yazıyordu (boş/1975 dolu değeri ezerdi). Ürün/miktar/birim başlık sütunları geri uyum için son satırdır (kalem esas).
TALEP_BASLIK_EN_ERKEN = ("request_date",)
TALEP_BASLIK_ILK_DOLU = ("requestor", "dept", "req_type", "notes", "currency")


def _dolu(v: Any) -> bool:
    return v is not None and not (isinstance(v, str) and not v.strip())


def baslik_say(sayac: Dict[int, Dict[str, Dict[Any, list]]], kayit_id: int, veri: Dict[str, Any],
               alanlar: Tuple[str, ...], sira: Optional[Dict[str, Any]] = None) -> None:
    """T29A K2: bu yüklemede belgenin bir satırının DOLU başlık değerlerini sayar (birleştirmeden ÖNCE, gelen değer).
    `sira`: eşitlik bozucu sözlük anahtarı (ör. tedarikçi kimliği yerine tedarikçi ADI — kimlik numarası satır sırasına
    bağlıdır); verilmezse değerin metni. Aynı değerin farklı yazımlarından en küçüğü tutulur (sıradan bağımsız)."""
    d = sayac.setdefault(kayit_id, {})
    for f in alanlar:
        v = veri.get(f)
        if not _dolu(v):
            continue
        k = str((sira or {}).get(f, v))
        s = d.setdefault(f, {}).setdefault(v, [0, k])
        s[0] += 1
        s[1] = min(s[1], k)


def baslik_birlestir(conn, tablo: str, kayit_id: int, veri: Dict[str, Any], en_erken: Tuple[str, ...],
                     ilk_dolu: Tuple[str, ...], sayac: Optional[Dict[int, Dict[str, Dict[Any, list]]]] = None) -> None:
    """Aynı yüklemede aynı belgenin SONRAKİ satırı başlığı yazarken (BASLIK_BIRLESTIRME_KURALI, ortak yardımcı —
    sipariş T24A, talep T27A): boş değer (yer tutucu tarih `_date`'te zaten boş) önceki DOLU değeri ezmez; farklı dolu
    değerlerden `en_erken` alanlarda en erken; `ilk_dolu` alanlarda `sayac` (baslik_say) verilmişse EN SIK değer,
    eşitlikte sözlük sırasında ilk (T29A K2 — satır sırasından bağımsız), verilmemişse ilk yazılan kalır.
    `veri` yerinde güncellenir."""
    alanlar = en_erken + ilk_dolu
    eski = conn.execute(f"SELECT {', '.join(alanlar)} FROM {tablo} WHERE id=?", (kayit_id,)).fetchone()
    say = (sayac or {}).get(kayit_id, {})
    for i, f in enumerate(alanlar):
        o, y = eski[i], veri.get(f)
        if f in ilk_dolu and say.get(f):
            veri[f] = min(say[f].items(), key=lambda kv: (-kv[1][0], kv[1][1], str(kv[0])))[0]
            continue
        if o is None or (isinstance(o, str) and not o.strip()):
            continue
        if y is None or (isinstance(y, str) and not y.strip()):
            veri[f] = o
        elif f in en_erken:
            veri[f] = min(o, y)
        else:
            veri[f] = o


def _basligi_birlestir(conn, order_id: int, po_data: Dict[str, Any], sayac=None) -> None:
    baslik_birlestir(conn, "purchase_orders", order_id, po_data, BASLIK_EN_ERKEN, BASLIK_ILK_DOLU, sayac)
    po_data["rfq_key"] = numara_anahtari(po_data["rfq_no"])
    po_data["internal_req_key"] = numara_anahtari(po_data["internal_req_no"])


def _tesis_satiri(conn, row, m, company_id, kimlik, quality, row_no, kaynak: bool = False) -> Dict[str, Any]:
    """Tur 77 (tasarım C satır kuralları). Kimlik firma + anahtar; çıplak kod yok. Kodsuz açıklama tesis AÇMAZ. Dönen sözlük
    satır verisine katılır; `tesis_id` anahtarı YALNIZ kolon eşliyse gelir (eşlenmemişse INSERT bugünküyle aynı).
    Dosyada Tesis Kodu tamamen boş olan firmanın satırı eşlenmemiş sayılır: tesis koruma yolları (görüntü, geri yazım) işler."""
    kod_kol, ack_kol = m.get("tesis_kodu"), m.get("tesis_aciklamasi")
    if company_id in kimlik.tesis_bos_firmalar:
        kod_kol = None
    if kod_kol is None and ack_kol is None:
        return {}

    def say(kategori, alan, deger):
        if quality is not None:
            quality.record(kategori, alan, row_no, deger)

    kod, ack = _str(row, kod_kol), _str(row, ack_kol)
    if tesis_cekirdek.yer_tutucu_mu(kod):   # `N/A`, `YOK`...: boş muamelesi
        kod = None
    tid = None
    if kod:
        tid, durum = kimlik.tesis_bak(company_id, kod)
        if durum == "gecersiz":
            say("tesis_kodu_gecersiz", "tesis_kodu", kod[:80])
        elif tesis_cekirdek.sifir_kod_mu(kod):
            kimlik.tesis_sifir[company_id] = kimlik.tesis_sifir.get(company_id, 0) + 1
    else:
        if kod_kol is not None:
            say("tesis_kodu_bos", "tesis_kodu", None)
        if tesis_cekirdek.gecerli_aciklama(ack):
            say("tesis_aciklama_kodsuz", "tesis_aciklamasi", ack[:80])
    if tid is not None:
        kimlik.tesis_aciklama.ekle(tid, ack)
    if kod_kol is None:
        return {}
    # Kaynak `dosya`, hücre boş olsa da: kolon varsa dosya doğruluk kaynağıdır, bağlı siparişten türetilmez (tasarım C)
    return {"tesis_id": tid, "tesis_kaynak": "dosya"} if kaynak else {"tesis_id": tid}


def _karisik_ozet_satiri(conn, row, m, kimlik, kalemler, order_id: int) -> bool:
    """Tur 77 (KAPI): Denk'in kendi başlık dökümünde (orders.xlsx) karışık siparişin TEK özet satırı: Tesis Kodu boş, "Tesis"
    `Karışık`, veritabanında da sipariş karışık. Satır kalem bilgisi taşımaz, "kalem atanmamış" demek değildir: başlık
    güncellenir, kalemler ve tesisleri aynen kalır. Sütunun tüm kod hücreleri boşken ve yeniden eşlemede de çalışır.
    Etiket sütunu yoksa boş hücre yine atanmamıştır (tasarım C)."""
    kol = kimlik.tesis_etiket_kol
    if kol is None or order_id in kalemler.gorulen or not tesis_cekirdek.karisik_etiketi_mi(_str(row, kol)):
        return False
    if tesis_cekirdek.gecerli_anahtar(_str(row, m.get("tesis_kodu"))):
        return False
    r = conn.execute("SELECT tesis_durumu FROM main.purchase_orders WHERE id=?", (order_id,)).fetchone()
    return r is not None and r[0] == "karisik"


def _import_order_row(conn, row, mapping, data_type, fallback_rates=None, match_key="order_no",
                       quality=None, row_no=None, extras=None, kimlik=None, *, kalemler: KalemYenileme,
                       damga=None, yb=None, po_korunan: Tuple[str, ...] = ()):
    m = mapping
    order_no     = _str(row, m.get("order_no"))
    company_code = _str(row, m.get("company_code"))
    if not company_code:
        return "skip"

    if kimlik is None:
        kimlik = KimlikOnbellegi(conn)
    company_id  = _get_or_create_company(conn, company_code, _str(row, m.get("company_name")), kimlik)
    source = DATA_TYPES[data_type]["source"]
    internal_req_no = _str(row, m.get("internal_req_no"))
    # T13A: eşleşme numarası firma + kaynak içinde kimlik anahtarıyla mevcut yazıma çözülür ("00123" = "123")
    ham_no, ham_ic = order_no, internal_req_no
    order_no = kimlik.numara("purchase_orders", "order_no", company_id, order_no, source)
    if match_key == "internal_req_no":
        internal_req_no = kimlik.numara("purchase_orders", "internal_req_no", company_id, internal_req_no, source)
    # Tur 13 (T13A sapma 1 geri alındı): sipariş no da `numara_anahtari` ile eşleşir ("0000000020" = 20). Eşleşme
    # YALNIZ anahtarla bulunduysa (birebir değil) numara aynı ama sipariş farklı olabilir → tedarikçi koruması.
    ic_anahtar = match_key == "internal_req_no" and bool(internal_req_no)
    anahtarla = (internal_req_no != ham_ic) if ic_anahtar else (order_no != ham_no)
    # T29A (K1): sipariş kimliği = (firma, sipariş tipi, no) — tip EŞLENMİŞ ve DOLU ise; değilse eski (firma, no).
    # Saklı order_key biçimi kimliği taşır (kimlik.siparis_anahtari); tipsiz satır yalnız tipsiz biçimli kayda bağlanır.
    tip_k = siparis_tip_anahtari(row, m)
    siparis_k = siparis_anahtari(order_no, tip_k)

    def mevcut():
        if match_key == "internal_req_no" and internal_req_no:
            adaylar = conn.execute(
                "SELECT id, extra, import_run_id, order_key FROM purchase_orders WHERE internal_req_no=? AND "
                "company_id=? AND source=? ORDER BY id", (internal_req_no, company_id, source)).fetchall()
            return next((a for a in adaylar if anahtar_tipi(a["order_key"]) == tip_k), None)
        if not order_no:
            return None
        if tip_k is not None:
            return conn.execute(
                "SELECT id, extra, import_run_id FROM purchase_orders WHERE order_key=? AND company_id=? AND source=?",
                (siparis_k, company_id, source)).fetchone()
        return conn.execute(
            "SELECT id, extra, import_run_id FROM purchase_orders WHERE order_no=? AND company_id=? AND source=? AND "
            f"{TIPSIZ_SIPARIS_SQL} ORDER BY id LIMIT 1", (order_no, company_id, source)).fetchone()

    neden = _numara_cakismasi(conn, mevcut(), _str(row, m.get("supplier_name")),
                              _str(row, m.get("supplier_vkn"))) if anahtarla else None
    if neden:
        # Sessiz üzerine yazma yok: satır yazılmaz (tedarikçi/ürün de açılmaz), sayılır ve örneklenir
        if quality is not None:
            alan, ham, bulunan = (("internal_req_no", ham_ic, internal_req_no) if ic_anahtar
                                  else ("order_no", ham_no, order_no))
            quality.record("numara_cakismasi", alan, row_no, f"{ham} = {bulunan} ({neden})")
        return "skip"
    if yb is not None:
        # Yeniden eşleme: sahiplik tedarikçi/ürün oluşturulmadan ÖNCE sınanır (dokunulmayan satır iz bırakmaz)
        if not (match_key == "internal_req_no" and internal_req_no) and not order_no:
            return "skip"
        existing = mevcut()
        if not yb.yazilabilir("purchase_orders", existing):
            return "skip"
    supplier_id = _get_or_create_supplier(conn, _str(row, m.get("supplier_name")),
                                          _str(row, m.get("supplier_code")),
                                          _str(row, m.get("supplier_vkn")), kimlik, firma=company_id)
    if yb is not None:                   # T11G: tedarikçi düzeyi alan doldurulur/değiştirilir (temizlenmez)
        yb.tedarikci_yaz(conn, supplier_id, kimlik, {"vkn": _str(row, m.get("supplier_vkn")),
                                                     "supplier_code": _str(row, m.get("supplier_code"))},
                         firma=company_id)
    else:                                # T12C: normal yükleme yalnız BOŞ VKN/kodu doldurur (dolu = çatışma)
        tedarikci_doldur(conn, supplier_id, kimlik, {"vkn": _str(row, m.get("supplier_vkn")),
                                                     "supplier_code": _str(row, m.get("supplier_code"))},
                         firma=company_id)
    if yb is None:
        if not (match_key == "internal_req_no" and internal_req_no) and not order_no:
            return "skip"
        existing = mevcut()

    currency  = (_str(row, m.get("currency")) or "TRY").strip().upper()
    # T27A: yerel/döviz kararı ve yedek kur anahtarı TEK yardımcıdan (metrikler.para_birimi — sorgularla AYNI tanıma);
    # saklanan değer eskisi gibi ham (büyük harf) — okuma normalleştirir, yeniden yükleme değişiklik üretmez
    yerel = _M.yerel_mi(currency)
    yedek = (fallback_rates.get(_M.para_birimi(currency), fallback_rates.get(currency))
             if fallback_rates and not yerel else None)
    raw_rate  = satir_kuru(row, m, row_no, quality)
    if raw_rate:
        exchange_rate = raw_rate
    elif fallback_rates and not yerel:
        exchange_rate = float(yedek or 1.0)
    else:
        exchange_rate = 1.0
    # T17C (K7): SATIRIN kendi kuru — boşsa BOŞ (NULL) kalır; siparişin/kardeş satırın kuruyla doldurulmaz. Kullanıcının
    # verdiği yedek kur (fallback_rates) açık bir karar olduğu için yalnız döviz satırında uygulanır. TL satırı kur istemez.
    if raw_rate:
        kalem_kuru = raw_rate
    elif yedek:
        kalem_kuru = float(yedek)
    else:
        kalem_kuru = None

    po_data = {
        "order_no":               order_no,
        "company_id":             company_id,
        "supplier_id":            supplier_id,
        "request_date":           _date(row, m.get("request_date"),
                                         field="request_date", row_no=row_no, quality=quality),
        "approval_date":          _date(row, m.get("approval_date"),
                                         field="approval_date", row_no=row_no, quality=quality),
        # T24A: onay tarihiyle AYNI ayrıştırıcı/yer tutucu kuralı (_date: 1990 öncesi → boş + kalite sayacı)
        "order_date":             _date(row, m.get("order_date"),
                                         field="order_date", row_no=row_no, quality=quality),
        "approval_to_order_days": _float(row, m.get("approval_to_order_days"),
                                          field="approval_to_order_days", row_no=row_no, quality=quality),
        "order_type":             _str(row, m.get("order_type")) or None,
        "payment_terms":          _str(row, m.get("payment_terms")),
        "payment_method":         _str(row, m.get("payment_method")),
        "currency":               currency,
        "exchange_rate":          exchange_rate,
        "source":                 source,
        "approval_info":          _str(row, m.get("approval_info")),
        "internal_req_no":        internal_req_no,
        "rfq_no":                 _str(row, m.get("rfq_no")),
        "requestor":              _str(row, m.get("requestor")),
        "buyer":                  _str(row, m.get("buyer")) or None,     # T31A: boş metin → NULL (veri yok)
        "import_run_id":          damga,
    }
    # T13K: kalıcı numara anahtarları (tek kaynak kimlik.numara_anahtari), yazıldığı an
    _aralik_isle(kimlik, company_id, po_data.get("order_date") or po_data.get("approval_date"))   # donem_tarihi ile aynı kural
    po_data["order_key"] = siparis_k                         # T29A: tip dahil (tip yoksa = numara_anahtari)
    po_data["rfq_key"] = numara_anahtari(po_data["rfq_no"])
    po_data["internal_req_key"] = numara_anahtari(internal_req_no)

    extras = extras or ExtraPlan()
    po_extra = extras.values(row, "purchase_orders", quality, row_no)
    # T29A K2: eşitlik bozucu tedarikçi ADI (kimlik numarası satır sırasına bağlı)
    baslik_sira = {"supplier_id": ad_anahtari(_str(row, m.get("supplier_name"))) or ""}
    sonra_say = not (existing and existing["id"] in kalemler.gorulen)
    try:
        if existing:
            if existing["id"] in kalemler.gorulen:       # T24A: aynı yüklemede bu siparişin önceki kalemi yazıldı
                baslik_say(kalemler.baslik, existing["id"], po_data, BASLIK_ILK_DOLU, baslik_sira)
                _basligi_birlestir(conn, existing["id"], po_data, kalemler.baslik)
            po_data["extra"] = _merge_extra(existing["extra"], po_extra)
            # T13F 1a: eşlenmemiş/boş gelen tedarikçi mevcut siparişin DOLU tedarikçisini NULL'a çeviremez
            sabit = ("order_no", "company_id", "source", "order_key") + (
                ("supplier_id",) if supplier_id is None else ()) + tuple(po_korunan)   # 17A K1: eşlenmemiş korunur
            cols = [f"{k}=?" for k in po_data if k not in sabit] + [_anahtar_guncelle_sql("order_key")]
            vals = [po_data[k] for k in po_data if k not in sabit] + [po_data["order_key"]]
            conn.execute(f"UPDATE purchase_orders SET {', '.join(cols)} WHERE id=?",
                         vals + [existing["id"]])
            order_id = existing["id"]
            status = "updated"
        else:
            po_data["extra"] = _dumps(po_extra)
            keys = list(po_data.keys())
            vals = [po_data[k] for k in keys]
            conn.execute(
                f"INSERT INTO purchase_orders({', '.join(keys)}) VALUES({', '.join(['?']*len(keys))})",
                vals
            )
            order_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
            status = "inserted"
    except sqlite3.IntegrityError as e:
        # T29A: ham numara tekilliği yalnız TİPSİZ biçimde anlamlı (aynı numara başka tipte meşru ayrı belgedir)
        _anahtar_hatasi(conn, e, "purchase_orders", {"order_no": order_no, "company_id": company_id, "source": source},
                        existing["id"] if existing else None, kosul=None if tip_k is None else "0")
        return _anahtar_reddi(quality, "order_no", row_no, ham_no, po_data["order_key"])
    if status == "inserted":
        kalemler.yeni_siparis(order_id)
    if sonra_say:                                       # ilk satır: birleştirilmemiş gelen değer sayılır (T29A K2)
        baslik_say(kalemler.baslik, order_id, po_data, BASLIK_ILK_DOLU, baslik_sira)

    if status == "updated" and _karisik_ozet_satiri(conn, row, m, kimlik, kalemler, order_id):
        kalemler.say(order_id)
        extras.count(po_extra)
        return status

    product_id = _get_or_create_product(conn, _str(row, m.get("product_name")),
                                         _str(row, m.get("product_code")), kimlik)
    prod_extra = extras.values(row, "products", quality, row_no)
    extras.merge_product(conn, product_id, prod_extra)
    item_extra = extras.values(row, "order_items", quality, row_no)

    item_data = {
        "order_id":         order_id,
        "product_id":       product_id,
        "quantity":         _neg_check(quality, "quantity", row_no,
                                        _float(row, m.get("quantity"), field="quantity",
                                               row_no=row_no, quality=quality)),
        "unit":             _str(row, m.get("unit")),
        "unit_price":       _float(row, m.get("unit_price"), field="unit_price",
                                    row_no=row_no, quality=quality),
        "amount_excl_tax":  _neg_check(quality, "amount_excl_tax", row_no,
                                        _float(row, m.get("amount_excl_tax"), field="amount_excl_tax",
                                               row_no=row_no, quality=quality)),
        "amount_incl_tax":  _neg_check(quality, "amount_incl_tax", row_no,
                                        _float(row, m.get("amount_incl_tax"), field="amount_incl_tax",
                                               row_no=row_no, quality=quality)),
        "delivery_status":  _durum_esle(row, m.get("delivery_status"), teslim_normalle, "delivery_status",
                                        item_extra, quality, row_no),
        "invoice_status":   _durum_esle(row, m.get("invoice_status"), fatura_normalle, "invoice_status",
                                        item_extra, quality, row_no),
        "received_qty":     _float(row, m.get("received_qty"), field="received_qty",
                                    row_no=row_no, quality=quality),
        "stock_entry_date": _date(row, m.get("stock_entry_date"),
                                   field="stock_entry_date", row_no=row_no, quality=quality),
        "waybill_no":       _str(row, m.get("waybill_no")),
        "invoice_date":     _date(row, m.get("invoice_date"),
                                   field="invoice_date", row_no=row_no, quality=quality),
        "req_no":           _str(row, m.get("req_no")),
        "rfq_no":           _str(row, m.get("rfq_no")),
        "currency":         currency,            # T17C: satır düzeyi para birimi / kur (sipariş başlığı son satırı taşır)
        "exchange_rate":    kalem_kuru,
        "req_key":          numara_anahtari(_str(row, m.get("req_no"))),       # T13K bağlantı anahtarı
        # T37D: kalemin KENDİ dahili sipariş no'su (teklif bağı kalem düzeyinde; başlık yalnız en sık değeri tutar).
        # Sütun eşlenmişse boş hücre '' yazılır (= dosyada boş → bağ yok, başlığa düşmez); eşlenmemişse NULL
        # (okuma başlığa düşer, birleştirmede mevcut değer korunur — KALEM_KAYNAK).
        "internal_req_no":  ((_str(row, m.get("internal_req_no")) or "")
                             if m.get("internal_req_no") is not None else None),
        # Tur 13 kalem sütunları (sözleşme §1)
        "promised_date":    _date(row, m.get("termin_tarihi"), field="termin_tarihi", row_no=row_no, quality=quality),
        "invoice_amount":   _neg_check(quality, "fatura_tutari", row_no,
                                        _float(row, m.get("fatura_tutari"), field="fatura_tutari",
                                               row_no=row_no, quality=quality)),
        # veri girişi: faturadaki birim fiyat (kalemin para biriminde; sipariş birim fiyatıyla karşılaştırılır)
        "invoice_unit_price": _neg_check(quality, "fatura_birim_fiyati", row_no,
                                         _float(row, m.get("fatura_birim_fiyati"), field="fatura_birim_fiyati",
                                                row_no=row_no, quality=quality)),
        # Tur 48-L: fatura para birimi (kanonik kod) + KDV dahil (1/0) — tanınmayan NULL + ham extra'da + unknown_status
        "invoice_currency": _durum_esle(row, m.get("fatura_para_birimi"), fatura_pb_normalle, "invoice_currency",
                                        item_extra, quality, row_no),
        "invoice_vat_included": _durum_esle(row, m.get("fatura_kdv_dahil"), kdv_dahil_normalle, "invoice_vat_included",
                                            item_extra, quality, row_no),
        # Tur 48-T: fatura KDV oranı (yüzde) — tanınmayan NULL + ham extra'da + unknown_status
        "invoice_vat_rate": _durum_esle(row, m.get("fatura_kdv_orani"), kdv_orani_normalle, "invoice_vat_rate",
                                        item_extra, quality, row_no),
        # sipariş Yükleme Tipi: teklifle aynı normalleştirici; tanınmayan NULL + ham extra'da + unknown_status
        "yukleme_tipi":     _durum_esle(row, m.get("yukleme_tipi"), yukleme_tipi_normalle, "yukleme_tipi",
                                        item_extra, quality, row_no),
        "invoice_no":       _str(row, m.get("fatura_no")) or None,
        "line_status":      _durum(row, m.get("siparis_durumu"), item_extra, quality, row_no),
        "closed_date":      _date(row, m.get("kapanma_tarihi"), field="kapanma_tarihi", row_no=row_no,
                                   quality=quality),
    }
    item_data["invoice_key"] = numara_anahtari(item_data["invoice_no"])       # T13K bağlantı anahtarı
    # Tur 48-T (SARI-1 d): KDV dahil ama gerçek oran yok (ne 'Fatura KDV Oranı' ne KDV tutarı) → fark doğrulanamaz; satır
    # yazılır, içe aktarma uyarısında tek kategori olarak sayılır (metrikler.fatura_kdv_kaynagi — fiyat sınıfıyla AYNI kural)
    if quality is not None and item_data["invoice_vat_included"] == 1 and             _M.fatura_kdv_durumu({**item_data, "kdv_tutari": _M.kdv_tutari({"extra": item_extra})}) == "belirsiz":
        quality.record("kdv_orani_yok", "invoice_vat_included", row_no, _str(row, m.get("fatura_kdv_dahil"))[:80])
    item_data["internal_req_key"] = numara_anahtari(item_data["internal_req_no"])   # T37D (T13K_BAG)
    item_data["extra"] = _dumps(item_extra)
    item_data.update(_tesis_satiri(conn, row, m, company_id, kimlik, quality, row_no))   # Tur 77
    # Her satır = bir kalem. Mevcut siparişin eski kalemleri çalıştırmada ilk görülüşte silinir (KalemYenileme).
    keys = list(item_data.keys())
    kalemler.kalem_yaz(conn, order_id, keys, [item_data[k] for k in keys])
    kalemler.say(order_id)                      # 17A: tekil sipariş sayacı
    extras.count(po_extra, prod_extra if product_id else None, item_extra)
    return status


def _import_req_row(conn, row, mapping, quality=None, row_no=None, extras=None, kimlik=None, damga=None, yb=None,
                    talep_kalemleri: Optional[TalepKalemYenileme] = None):
    m = mapping
    req_no      = _str(row, m.get("req_no"))
    company_code = _str(row, m.get("company_code"))
    if not req_no or not company_code:
        return "skip"
    if kimlik is None:
        kimlik = KimlikOnbellegi(conn)
    company_id = _get_or_create_company(conn, company_code, _str(row, m.get("company_name")), kimlik)   # Tur 77: Firma Açıklaması
    req_no = kimlik.numara("requisitions", "req_no", company_id, req_no)     # T13A: firma içinde anahtarla

    def mevcut():
        return conn.execute("SELECT id, extra, import_run_id FROM requisitions WHERE req_no=? AND company_id=?",
                            (req_no, company_id)).fetchone()

    if yb is not None:
        existing = mevcut()
        if not yb.yazilabilir("requisitions", existing):
            return "skip"
    product_id = _get_or_create_product(conn, _str(row, m.get("product_name")),
                                         _str(row, m.get("product_code")), kimlik)
    extras = extras or ExtraPlan()
    prod_extra = extras.values(row, "products", quality, row_no)
    if extras.merge_product(conn, product_id, prod_extra):
        extras.count(prod_extra)
    req_extra = extras.values(row, "requisitions", quality, row_no)
    if yb is None:
        existing = mevcut()
    data = {
        "req_no": req_no, "company_id": company_id, "product_id": product_id,
        "quantity": _neg_check(quality, "quantity", row_no,
                                _float(row, m.get("quantity"), field="quantity",
                                       row_no=row_no, quality=quality)),
        "unit": _str(row, m.get("unit")),
        "currency": _str(row, m.get("currency")),
        "request_date": _date(row, m.get("request_date"), field="request_date",
                               row_no=row_no, quality=quality),
        "requestor": _str(row, m.get("requestor")), "dept": _str(row, m.get("dept")),
        "req_type": _str(row, m.get("req_type")), "notes": _str(row, m.get("notes")),
        "import_run_id": damga,
        "req_key": numara_anahtari(req_no),              # T13K kalıcı numara anahtarı
    }
    _aralik_isle(kimlik, company_id, data.get("request_date"))
    extras.count(req_extra)
    # Tur 13: talep kalemi (ürün/miktar/birim). Başlığın eski ürün sütunları geri uyum için yazılmaya devam eder
    # (son satırın değeri) — okuyan kod kaleme geçti; kalem tek doğruluk kaynağıdır.
    kalem = {"product_code": _str(row, m.get("product_code")) or None,
             "product_name": _str(row, m.get("product_name")) or None,
             "product_id": product_id, "quantity": data["quantity"], "unit": data["unit"]}
    kalem.update(_tesis_satiri(conn, row, m, company_id, kimlik, quality, row_no))   # Tur 77: başlık sonda türer
    talep_kalemleri = talep_kalemleri or TalepKalemYenileme()
    if existing:
        if existing["id"] in talep_kalemleri.sira:       # T27A: aynı yüklemede bu talebin önceki satırı yazıldı
            baslik_say(talep_kalemleri.baslik, existing["id"], data, TALEP_BASLIK_ILK_DOLU)     # T29A K2
            baslik_birlestir(conn, "requisitions", existing["id"], data, TALEP_BASLIK_EN_ERKEN, TALEP_BASLIK_ILK_DOLU,
                             talep_kalemleri.baslik)
        else:
            baslik_say(talep_kalemleri.baslik, existing["id"], data, TALEP_BASLIK_ILK_DOLU)
        # Serbest alan sipariş başlığı gibi BİRLEŞTİRİLİR: bu dosyada boş olan anahtar başka yüklemenin verisidir
        data["extra"] = _merge_extra(existing["extra"], req_extra)
        sabit = ("req_no", "company_id", "req_key")
        cols = [f"{k}=?" for k in data if k not in sabit] + [_anahtar_guncelle_sql("req_key")]
        vals = [data[k] for k in data if k not in sabit] + [data["req_key"]]
        try:
            conn.execute(f"UPDATE requisitions SET {', '.join(cols)} WHERE id=?", vals + [existing["id"]])
        except sqlite3.IntegrityError as e:
            _anahtar_hatasi(conn, e, "requisitions", {"req_no": req_no, "company_id": company_id}, existing["id"])
            return _anahtar_reddi(quality, "req_no", row_no, req_no, data["req_key"])
        talep_kalemleri.kalem_yaz(conn, existing["id"], kalem)
        return "updated"
    data["extra"] = _dumps(req_extra)
    keys = list(data.keys())
    try:
        rid = conn.execute(f"INSERT INTO requisitions({', '.join(keys)}) VALUES({', '.join(['?']*len(keys))})",
                           [data[k] for k in keys]).lastrowid
    except sqlite3.IntegrityError as e:
        _anahtar_hatasi(conn, e, "requisitions", {"req_no": req_no, "company_id": company_id}, None)
        return _anahtar_reddi(quality, "req_no", row_no, req_no, data["req_key"])
    baslik_say(talep_kalemleri.baslik, rid, data, TALEP_BASLIK_ILK_DOLU)                    # T29A K2
    talep_kalemleri.kalem_yaz(conn, rid, kalem, yeni=True)
    return "inserted"


def satir_kuru(row, m, row_no=None, quality=None) -> Optional[float]:
    """Satırın kendi kur değeri — sipariş ve teklif AYNI ayrıştırmayı kullanır (T30A). Sayı değilse kalite raporuna
    yazılır; boş ya da ≤0 → None. 1,0 ve 1'in altındaki değer OLDUĞU GİBİ saklanır (okuma kuralı metrikler.kur_durumu:
    döviz satırında 'kur yok / şüpheli' — toplama girmez; TL satırında kur=1 normal)."""
    v = _float(row, m.get("exchange_rate"), field="exchange_rate", row_no=row_no, quality=quality)
    return v if v and v > 0 else None


def _import_quote_row(conn, row, mapping, mode="merge", seen_rfq=None, quality=None, row_no=None,
                      extras=None, kimlik=None, damga=None, yb=None, teklifler: Optional[TeklifYenileme] = None):
    m = mapping
    internal_req_no = _str(row, m.get("internal_req_no"))
    company_code    = _str(row, m.get("company_code"))
    if not internal_req_no or not company_code:
        return "skip"
    if kimlik is None:
        kimlik = KimlikOnbellegi(conn)
    company_id  = _get_or_create_company(conn, company_code, _str(row, m.get("company_name")), kimlik)   # Tur 77: Firma Açıklaması
    # T13A: grup numaraları firma içinde kimlik anahtarıyla mevcut yazıma çözülür (grup tek yazımla kalır)
    internal_req_no = kimlik.numara("quotes", "internal_req_no", company_id, internal_req_no)
    # Tur 13 (sözleşme §2): tedarikçi önce VKN, ürün önce kod anahtarıyla bağlanır (kimlik.py) — ad yazımı farklı olsa da
    vkn = _str(row, m.get("supplier_vkn")) or None
    kod = _str(row, m.get("product_code")) or None
    # Tur 82 — teklif hattı kodu YALNIZ OKUR (karar: ADAY cari = teklif verip kazanamamış, cari hesabı açılmamış;
    # teklifteki kodu boş ya da gerçek cari koduyla aynı anlamı taşımayan aday kodu olabilir): (firma, kod) eşlemesi
    # sipariş/cari hattından zaten VARSA o tedarikçiye bağlanır; yoksa VKN → ad. Eşleme YAZILMAZ, supplier_code
    # DOLDURULMAZ, yeni tedarikçi koduyla açılmaz. Geçerli VKN kod eşleşmesindeki tedarikçinin VKN'sinden farklıysa
    # VKN kazanır (kod kullanılmaz, çatışma sayılır — `_get_or_create_supplier`).
    ted_kod = _str(row, m.get("supplier_code")) or None
    supplier_id = _get_or_create_supplier(conn, _str(row, m.get("supplier_name")), ted_kod, vkn=vkn, onbellek=kimlik,
                                          firma=company_id, kod_yaz=False)
    if yb is not None:                   # T11G deseni: yeniden eşlemede tedarikçi VKN'si doldurulur/değiştirilir
        yb.tedarikci_yaz(conn, supplier_id, kimlik, {"vkn": vkn}, firma=company_id)
    else:                                # Tur 12 kuralı: yalnız BOŞ VKN doldurulur, dolu üzerine yazılmaz (çatışma)
        tedarikci_doldur(conn, supplier_id, kimlik, {"vkn": vkn}, firma=company_id)
    # T17C (K6): kodsuz satır aynı firma + dahili no içindeki aynı adlı tek kodlu ürüne bağlanır (ham kod saklanır)
    kod_kimlik = kimlik.teklif_kodu(company_code, _str(row, m.get("internal_req_no")), _str(row, m.get("product_name")),
                                    kod)
    product_id  = _teklif_urunu(conn, _str(row, m.get("product_name")), kod_kimlik, kimlik)
    extras = extras or ExtraPlan()
    prod_extra = extras.values(row, "products", quality, row_no)
    if extras.merge_product(conn, product_id, prod_extra):
        extras.count(prod_extra)
    quote_extra = extras.values(row, "quotes", quality, row_no)
    rfq_no = kimlik.numara("quotes", "rfq_no", company_id, _str(row, m.get("rfq_no")))
    # veri girişi — ticari şartlar: tanınmayan yükleme tipi NULL + ham değer extra'da + unknown_status (_durum_esle
    # kalıbı); Teslim Günü "0" = bilinmiyor → NULL + unknown_status sayacı
    yukleme_tipi = _durum_esle(row, m.get("yukleme_tipi"), yukleme_tipi_normalle, "yukleme_tipi", quote_extra,
                               quality, row_no)
    teslim_gunu, gun_bilinmiyor = teslim_gunu_degeri(
        _neg_check(quality, "teslim_gunu", row_no,
                   _float(row, m.get("teslim_gunu"), field="teslim_gunu", row_no=row_no, quality=quality)))
    if gun_bilinmiyor and quality is not None:
        quality.record("unknown_status", "teslim_gunu", row_no, "0")
    data = {
        "internal_req_no": internal_req_no,
        "rfq_no":    rfq_no,
        "company_id": company_id, "supplier_id": supplier_id, "product_id": product_id,
        "price":     _neg_check(quality, "price", row_no,
                                 _float(row, m.get("price"), field="price",
                                        row_no=row_no, quality=quality)),
        "quantity":  _neg_check(quality, "quantity", row_no,
                                 _float(row, m.get("quantity"), field="quantity",
                                        row_no=row_no, quality=quality)),
        "unit":      _str(row, m.get("unit")),
        "currency":  _str(row, m.get("currency")),
        "exchange_rate": satir_kuru(row, m, row_no, quality),        # T30A
        "quote_date":_date(row, m.get("quote_date"), field="quote_date",
                            row_no=row_no, quality=quality),
        "notes":     _str(row, m.get("notes")),
        "product_code": kod,
        "supplier_vkn": vkn,
        "yukleme_tipi": yukleme_tipi,
        "odeme_kosulu": _str(row, m.get("odeme_kosulu")) or None,
        "teslim_gunu": teslim_gunu,
        "gecerlilik_tarihi": _date(row, m.get("gecerlilik_tarihi"), field="gecerlilik_tarihi", row_no=row_no,
                                   quality=quality),
        "import_run_id": damga,
        # T13K bağlantı anahtarları (dizin; tekil değil)
        "rfq_key": numara_anahtari(rfq_no),
        "internal_req_key": numara_anahtari(internal_req_no),
    }

    _aralik_isle(kimlik, company_id, data.get("quote_date"))
    data.update(_tesis_satiri(conn, row, m, company_id, kimlik, quality, row_no, kaynak=True))   # Tur 77

    if yb is not None:
        # Yeniden eşleme (T11E B1): aynı fiyatsız anahtarı taşıyan birden çok teklif satırı olabilir (ERP dökümlerinde
        # sık görülür) — satır `fetchone()` ile BULUNMAZ. Grup bütünüyle bu yüklemenin (zincirinin) ise ve dosyanın
        # eski eşlemeyle ürettiği satırlarla birebir örtüşüyorsa grup silinir ve dosya satırları yeni eşlemeyle
        # yeniden yazılır; aksi halde (sonraki yüklemenin satırı var / örtüşmüyor / satır yok) gruba dokunulmaz.
        anahtar = (rfq_no, internal_req_no, company_id, supplier_id, product_id)
        tasinan = yb.teklif_grubu(conn, anahtar, row)
        if tasinan is None:
            return "skip"
        if not yb.teklif_tekil(anahtar):
            # grup dosyanın TÜM satırlarıyla örtüştü (T12A birleştirmesi tam aynı satırı da yazar): hepsi yazılır
            data["extra"] = _merge_extra(_dumps(tasinan), quote_extra)
            keys = list(data.keys())
            conn.execute(f"INSERT INTO quotes({', '.join(keys)}) VALUES({', '.join(['?'] * len(keys))})",
                         [data[k] for k in keys])
            extras.count(quote_extra)
            return "updated"
        esit ="rfq_no=?" if rfq_no else "rfq_no IS NULL"
        prm = ((rfq_no,) if rfq_no else ()) + (internal_req_no, company_id, supplier_id, product_id,
                                              data["price"], data["currency"])
        ayni = conn.execute(f"SELECT id, extra FROM quotes WHERE {esit} AND internal_req_no=? AND company_id=? "
                            "AND supplier_id IS ? AND product_id IS ? AND price IS ? AND currency IS ?",
                            prm).fetchone()
        if ayni:                         # bu yeniden yazımda zaten yazılmış tam kopya: yalnız serbest alan birleşir
            merged = _merge_extra(ayni["extra"], quote_extra)
            if merged != ayni["extra"]:
                conn.execute("UPDATE quotes SET extra=? WHERE id=?", (merged, ayni["id"]))
            extras.count(quote_extra)
            return "skip"
        data["extra"] = _merge_extra(_dumps(tasinan), quote_extra)
        keys = list(data.keys())
        conn.execute(f"INSERT INTO quotes({', '.join(keys)}) VALUES({', '.join(['?'] * len(keys))})",
                     [data[k] for k in keys])
        extras.count(quote_extra)
        return "updated"

    if teklifler is not None:
        # BİRLEŞTİRME (T12A/T12F): grubun eski satırları ilk başarılı dosya satırından sonra silinir (TeklifYenileme)
        anahtar = (rfq_no, internal_req_no, company_id, supplier_id, product_id)
        eski = _eski_teklif_kimlikleri(conn, kimlik, supplier_id, product_id, _str(row, m.get("supplier_name")),
                                       _str(row, m.get("product_name")), vkn, kod_kimlik, ted_kod=ted_kod,
                                       firma=company_id)
        durum = teklifler.yaz(conn, anahtar, teklifler.satir_ham.get(row_no), row_no, data, quote_extra, eski)
        extras.count(quote_extra)
        return durum

    # REPLACE: ilk görüldüğünde (internal_req_no, company_id) için mevcut satırları sil
    del_key = (internal_req_no, company_id)
    if mode == "replace" and seen_rfq is not None and del_key not in seen_rfq:
        n = conn.execute("DELETE FROM quotes WHERE internal_req_no=? AND company_id=?",
                         (internal_req_no, company_id)).rowcount
        seen_rfq.add(del_key)
        if isinstance(seen_rfq, TeklifReplaceKumesi):     # 17A: silinen sayı + firma kapsamı yanıtta
            seen_rfq.silinen += n
            seen_rfq.firma_ids.add(company_id)

    # Her iki modda da tam duplicate'i atla (aynı Excel'de tekrar eden satırlar)
    # Dedup anahtarı: rfq_no + internal_req_no + company + supplier + product + price + currency
    price_val = data["price"]
    currency_val = data["currency"]
    if rfq_no:
        existing_exact = conn.execute(
            "SELECT id FROM quotes WHERE rfq_no=? AND internal_req_no=? AND company_id=? "
            "AND supplier_id IS ? AND product_id IS ? AND price IS ? AND currency IS ?",
            (rfq_no, internal_req_no, company_id, supplier_id, product_id, price_val, currency_val)
        ).fetchone()
    else:
        existing_exact = conn.execute(
            "SELECT id FROM quotes WHERE rfq_no IS NULL AND internal_req_no=? AND company_id=? "
            "AND supplier_id IS ? AND product_id IS ? AND price IS ? AND currency IS ?",
            (internal_req_no, company_id, supplier_id, product_id, price_val, currency_val)
        ).fetchone()
    if existing_exact:
        # Satır zaten var ama yeni serbest sütun taşıyabilir: extra sessizce atılmaz, birleştirilir
        if quote_extra:
            old = conn.execute("SELECT extra FROM quotes WHERE id=?", (existing_exact["id"],)).fetchone()[0]
            merged = _merge_extra(old, quote_extra)
            if merged != old:
                conn.execute("UPDATE quotes SET extra=? WHERE id=?", (merged, existing_exact["id"]))
            extras.count(quote_extra)
        if damga is not None:
            # Aynı satırı yeniden gönderen sonraki yükleme onu sahiplenir: eski yüklemenin yeniden eşlemesi
            # bu satıra artık dokunmaz (tutucu yön — değer aynı olsa da sonraki yüklemenin satırıdır)
            conn.execute("UPDATE quotes SET import_run_id=? WHERE id=? AND import_run_id IS NOT ?",
                         (damga, existing_exact["id"], damga))
        return "skip"

    # MERGE: rfq_no + supplier + product kombinasyonu varsa güncelle
    if mode == "merge":
        if rfq_no:
            existing = conn.execute(
                "SELECT id FROM quotes WHERE rfq_no=? AND internal_req_no=? AND company_id=? "
                "AND supplier_id IS ? AND product_id IS ?",
                (rfq_no, internal_req_no, company_id, supplier_id, product_id)
            ).fetchone()
        else:
            existing = conn.execute(
                "SELECT id FROM quotes WHERE rfq_no IS NULL AND internal_req_no=? AND company_id=? "
                "AND supplier_id IS ? AND product_id IS ?",
                (internal_req_no, company_id, supplier_id, product_id)
            ).fetchone()
        if existing:
            skip_keys = {"internal_req_no", "rfq_no", "company_id", "supplier_id", "product_id"}
            skip_keys |= {k for k in _TEKLIF_TICARI_SART if m.get(k) is None}   # B1: eşlenmemiş ticari şart korunur
            cols = [f"{k}=?" for k in data if k not in skip_keys]
            vals = [data[k] for k in data if k not in skip_keys]
            if quote_extra:
                old = conn.execute("SELECT extra FROM quotes WHERE id=?", (existing["id"],)).fetchone()[0]
                cols.append("extra=?")
                vals.append(_merge_extra(old, quote_extra))
            conn.execute(f"UPDATE quotes SET {', '.join(cols)} WHERE id=?", vals + [existing["id"]])
            extras.count(quote_extra)
            return "updated"

    data["extra"] = _dumps(quote_extra)
    keys = list(data.keys())
    conn.execute(f"INSERT INTO quotes({', '.join(keys)}) VALUES({', '.join(['?']*len(keys))})",
                 [data[k] for k in keys])
    extras.count(quote_extra)
    return "inserted"


def _import_ledger_row(conn, row, mapping, quality=None, row_no=None, kimlik=None, extras=None, damga=None,
                       yb=None):
    m = mapping
    cari_code   = _str(row, m.get("cari_code"))
    company_code = _str(row, m.get("company_code"))
    supplier_name = _str(row, m.get("supplier_name"))
    if not cari_code or not company_code or not supplier_name:
        return "skip"
    if kimlik is None:
        kimlik = KimlikOnbellegi(conn)
    company_id  = _get_or_create_company(conn, company_code, None, kimlik)
    cari_code = kimlik.numara("ledger_balances", "cari_code", company_id, cari_code)   # T13A: firma içinde anahtarla

    def mevcut():
        return conn.execute("SELECT id, extra, import_run_id FROM ledger_balances WHERE cari_code=? AND company_id=?",
                            (cari_code, company_id)).fetchone()

    if yb is not None:
        existing = mevcut()
        if not yb.yazilabilir("ledger_balances", existing):
            return "skip"
    # Tur 82: cari kod = tedarikçi (cari) kodu (eş anlamlı "cari kod" supplier_code takma adı) — sipariş deseni
    supplier_id = _get_or_create_supplier(conn, supplier_name, cari_code,
                                           vkn=_str(row, m.get("supplier_vkn")), onbellek=kimlik, firma=company_id)
    if yb is not None:                   # T11G: tedarikçi düzeyi alan doldurulur/değiştirilir (temizlenmez)
        yb.tedarikci_yaz(conn, supplier_id, kimlik, {"vkn": _str(row, m.get("supplier_vkn")),
                                                     "supplier_code": cari_code}, firma=company_id)
    else:                                # T12C: normal yükleme yalnız BOŞ VKN/kodu doldurur (dolu = çatışma)
        tedarikci_doldur(conn, supplier_id, kimlik, {"vkn": _str(row, m.get("supplier_vkn")),
                                                     "supplier_code": cari_code}, firma=company_id,
                         ikinci_kod_catisma=False)   # Tur 82: TL/USD ayrı cari hesap = aynı tedarikçinin ikinci kodu
    if yb is None:
        existing = mevcut()
    extras = extras or ExtraPlan()
    led_extra = extras.values(row, "ledger_balances", quality, row_no)
    extras.count(led_extra)
    # Not: borç/alacak/bakiye muhasebede meşru şekilde negatif olabilir (alacaklı cari) —
    # negative_amount sayacına DAHİL EDİLMEZ, yalnız sayı çözümleme hatası izlenir.
    # Eşlenmemiş ya da boş sayısal alan NULL yazılır (veri yok), 0 DEĞİL — pano yalan söylemez (T11E B4;
    # eskiden `or 0` idi: kaldırılan borç sütunu ekranda "0 TL" görünüyordu). Mevcut satırlar değişmez.
    data = {
        "supplier_id": supplier_id, "company_id": company_id, "cari_code": cari_code,
        "debt":       _float(row, m.get("debt"), field="debt", row_no=row_no, quality=quality),
        "credit":     _float(row, m.get("credit"), field="credit", row_no=row_no, quality=quality),
        "balance":    _float(row, m.get("balance"), field="balance", row_no=row_no, quality=quality),
        "currency":   _str(row, m.get("currency")) or "TRY",
        "debt_tl":    _float(row, m.get("debt_tl"), field="debt_tl", row_no=row_no, quality=quality),
        "credit_tl":  _float(row, m.get("credit_tl"), field="credit_tl", row_no=row_no, quality=quality),
        "balance_tl": _float(row, m.get("balance_tl"), field="balance_tl", row_no=row_no, quality=quality),
        "period":     "latest",
        "import_run_id": damga,
        "cari_key":   numara_anahtari(cari_code),        # T13K kalıcı numara anahtarı
    }
    try:
        if existing:
            data["extra"] = _merge_extra(existing["extra"], led_extra)
            sabit = ("cari_code", "company_id", "cari_key")
            cols = [f"{k}=?" for k in data if k not in sabit] + [_anahtar_guncelle_sql("cari_key")]
            vals = [data[k] for k in data if k not in sabit] + [data["cari_key"]]
            conn.execute(f"UPDATE ledger_balances SET {', '.join(cols)} WHERE id=?", vals + [existing["id"]])
            return "updated"
        data["extra"] = _dumps(led_extra)
        keys = list(data.keys())
        conn.execute(f"INSERT INTO ledger_balances({', '.join(keys)}) VALUES({', '.join(['?']*len(keys))})",
                     [data[k] for k in keys])
        return "inserted"
    except sqlite3.IntegrityError as e:
        _anahtar_hatasi(conn, e, "ledger_balances", {"cari_code": cari_code, "company_id": company_id},
                        existing["id"] if existing else None)
        return _anahtar_reddi(quality, "cari_code", row_no, cari_code, data["cari_key"])


# ─── Yükleme kaydı (import_runs) ──────────────────────────────────────────────
# Önizleme HARİÇ her uygulama kaydedilir — kuru çalıştırma dahil (dry_run=1). Kayıt veri işleminden
# AYRI bağlantıda, işlemden SONRA yazılır: kuru çalıştırmanın ROLLBACK'i kaydı silmez, gerçek yazmanın
# kaydı düşerse veri geri alınmaz (hata yanıtta söylenir).

# Yeniden eşlemenin KURU çalıştırmasında satırlara basılan geçici damga (işlem ROLLBACK ile düşer; gerçek
# yükleme kimliği hiçbir zaman negatif olmaz).
YENIDEN_ESLEME_KURU_DAMGA = -1


class YenidenEslemeDegisiklikYok(Exception):
    """Gerçek yeniden eşleme hiçbir değeri değiştirmeyecek: uygulanmaz, yükleme geçmişine satır eklenmez."""


def _simdi() -> str:
    return datetime.datetime.now().replace(microsecond=0).isoformat(sep=" ")


def _json_ya_da_none(v: Any) -> Optional[str]:
    return json.dumps(v, ensure_ascii=False, sort_keys=True, default=str) if v is not None else None


def _run_ac(conn, k: Dict[str, Any]) -> int:
    """Gerçek uygulamanın yükleme kaydını VERİ İLE AYNI işlemde açar (sonuç sayıları sonra işlenir)."""
    cur = conn.execute(
        "INSERT INTO import_runs(ts, kaynak_tur, kaynak_ad, data_type, mode, dry_run, kullanici, esleme, "
        "onceki_run_id, kaynak_dosya) VALUES(?,?,?,?,?,0,?,?,?,?)",
        (_simdi(), k["kaynak_tur"], (k.get("kaynak_ad") or "")[:200] or None, k["data_type"], k.get("mode"),
         k.get("kullanici"), _json_ya_da_none(k.get("esleme")), k.get("onceki_run_id"), k.get("kaynak_dosya")))
    return cur.lastrowid


def yukleme_kaydi_yaz(*, kaynak_tur: str, kaynak_ad: Optional[str], data_type: str, mode: Optional[str],
                      dry_run: bool, satir: Optional[int] = None, eklenen: Optional[int] = None,
                      guncellenen: Optional[int] = None, atlanan: Optional[int] = None,
                      hata: Optional[int] = None, kalite: Any = None, yedek_ad: Optional[str] = None,
                      kullanici: Optional[str] = None, esleme: Optional[Dict] = None,
                      onceki_run_id: Optional[int] = None, kaynak_dosya: Optional[str] = None,
                      run_id: Optional[int] = None) -> Optional[int]:
    """run_id verilirse (apply_mapping işlem içinde açtı) o kaydın sonuç alanları güncellenir; yoksa yeni kayıt."""
    data_type = veri_turu(data_type)
    conn = get_db()
    try:
        if run_id is not None:
            conn.execute(
                "UPDATE import_runs SET satir=?, eklenen=?, guncellenen=?, atlanan=?, hata=?, kalite=?, yedek_ad=? "
                "WHERE id=?", (satir, eklenen, guncellenen, atlanan, hata, _json_ya_da_none(kalite), yedek_ad, run_id))
            conn.commit()
            return run_id
        # Tur 63-G: kuru çalıştırmanın kaydı iş verisi değildir (import_runs hiçbir önbellekli hesabın girdisi değil) →
        # veri sürümünü değiştirmez, analiz önbelleği boşalmaz. Gerçek uygulamanın kaydı olağan yoldan (sürüm değişir).
        from app.services.analytics.icgoru import veri_disi_yazim
        with veri_disi_yazim(conn) if dry_run else contextlib.nullcontext():
            cur = conn.execute(
                "INSERT INTO import_runs(ts, kaynak_tur, kaynak_ad, data_type, mode, dry_run, satir, eklenen, "
                "guncellenen, atlanan, hata, kalite, yedek_ad, kullanici, esleme, onceki_run_id, kaynak_dosya) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (_simdi(), kaynak_tur,
                 (kaynak_ad or "")[:200] or None, data_type, mode, 1 if dry_run else 0, satir, eklenen,
                 guncellenen, atlanan, hata, _json_ya_da_none(kalite),
                 yedek_ad, kullanici, _json_ya_da_none(esleme), onceki_run_id, kaynak_dosya))
            conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def yukleme_kaydi_sonuctan(result: Dict, *, kaynak: Kaynak, data_type: str, mode: str, dry_run: bool,
                           backup: Optional[Dict], kullanici: Optional[str], run_kaydi: Optional[Dict] = None
                           ) -> Optional[int]:
    """apply_mapping sonucundan yükleme kaydı. Gerçek uygulamada kayıt işlem içinde açıldıysa
    (result['import_run_id']) yalnız sonuç sayıları işlenir."""
    rk = run_kaydi or {}
    return yukleme_kaydi_yaz(
        kaynak_tur=rk.get("kaynak_tur", kaynak.tur), kaynak_ad=rk.get("kaynak_ad", kaynak.ad), data_type=data_type,
        mode=mode, dry_run=dry_run,
        satir=result.get("total_rows"), eklenen=result.get("inserted"), guncellenen=result.get("updated"),
        atlanan=result.get("skipped"), hata=len([e for e in result.get("errors", []) if e.get("row", 0) != -1]),
        kalite=result.get("quality"), yedek_ad=(backup or {}).get("name"), kullanici=kullanici,
        esleme=rk.get("esleme"), onceki_run_id=rk.get("onceki_run_id"),
        kaynak_dosya=None if dry_run else rk.get("kaynak_dosya"),
        run_id=None if dry_run else result.get("import_run_id"))


def yukleme_kayitlari(sayfa: int = 1, adet: int = 50, *, tur: Optional[str] = None, kullanici: Optional[str] = None,
                      baslangic: Optional[str] = None, bitis: Optional[str] = None) -> Dict:
    """Süzgeç (T11G): tur = data_type birebir · kullanici birebir · baslangic/bitis 'YYYY-MM-DD' (ikisi de dahil,
    kayıt zamanı `ts` UTC). `toplam` süzgeçten sonraki sayıdır."""
    sayfa = max(1, int(sayfa))
    adet = max(1, min(200, int(adet)))
    kosul, prm = [], []
    if tur:
        tur = veri_turu(tur)
        kosul.append("data_type=?"); prm.append(tur)
    if kullanici:
        kosul.append("kullanici=?"); prm.append(kullanici)
    if baslangic:
        kosul.append("ts>=?"); prm.append(baslangic)
    if bitis:
        kosul.append("ts<date(?, '+1 day')"); prm.append(bitis)
    where = (" WHERE " + " AND ".join(kosul)) if kosul else ""
    conn = get_db()
    try:
        toplam = conn.execute(f"SELECT COUNT(*) FROM import_runs{where}", prm).fetchone()[0]
        rows = conn.execute(f"SELECT * FROM import_runs{where} ORDER BY id DESC LIMIT ? OFFSET ?",
                            prm + [adet, (sayfa - 1) * adet]).fetchall()
    finally:
        conn.close()
    kayitlar = []
    for r in rows:
        d = dict(r)
        d["dry_run"] = bool(d["dry_run"])
        d.pop("dokum_araliklari", None)     # Tur 80-A: firma başına ham kayıt; geçmiş listesi firma kapsamı taşımaz
        for alan in ("kalite", "esleme"):
            try:
                d[alan] = json.loads(d[alan]) if d.get(alan) else None
            except ValueError:
                pass
        kayitlar.append(d)
    return {"toplam": toplam, "sayfa": sayfa, "adet": adet, "kayitlar": kayitlar,
            "suzgec": {"tur": tur, "kullanici": kullanici, "baslangic": baslangic, "bitis": bitis}}
