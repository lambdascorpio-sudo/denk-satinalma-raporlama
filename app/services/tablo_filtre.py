"""Tablo filtresi (Mesaj 30) — sütun kataloğu + `tf` motoru. TEK MODÜL, TEK KURAL.

Sözleşme (EMIR-denk-dashboard-tablo-filtre.md "Ortak sözleşme"):
  - Katalog `GET /api/tablolar/{tablo}/sutunlar`: standart alanlar + field_registry serbest alanları (`alan:<anahtar>`,
    dosyadaki başlık adıyla) + hesaplananlar. Sütun anahtarı = liste yanıtındaki satır alanının adı (arayüz değeri
    `satir[anahtar]`'dan okur). Koda sabit kısa liste DEĞİL: serbest alanlar kayıttan, türleri veriden çıkarılır.
  - `tf=<anahtar>:<op>:<değer>` (tekrarlı, alanlar arası VE). Değer listesi `|` ile, kaçış `?f=` ile AYNI
    (filters._degerleri_ayir); boş değer = "(boş)" kovası; para sütununda `(kur yok)` kovası.
  - Koşulun anlamı YALNIZ `uyar()`'da yazılıdır. SQL ile süzülen tablolar onu `tf_kosul()` SQLite işleviyle
    (database.get_db'de kayıtlı — tek kayıt noktası), Python'da süzülen tablolar (ürünler, teklifler) doğrudan çağırır:
    iki yol aynı fonksiyonu koşturur, kopya kural yoktur.
Yetki: katalog ve değerler gölge görünümlü bağlantıdan okunur (firma + sütun kuralı); yetkisiz değer listede de yoktur.
"""
import json
import math
import re
from dataclasses import dataclass, replace
from datetime import date, timedelta
from functools import lru_cache
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from app.database import satinalmaci_gizli
from app.filters import ALAN_ONEK, _ANAHTAR_RE, _degerleri_ayir, _metin, bosluk_kirp, deger_kacir
from app.services.arama import katla
from app.services.kisaltmalar import katalog_kisa
from app.services.tesis import boyut_acik

TABLOLAR = ("siparisler", "kalemler", "tedarikciler", "urunler", "teklifler", "talepler", "tasarruf", "denetim")
# Yönetici tabloları (Z4): katalog / değer listesi yalnız yöneticiye (require_admin); değilse 404 — yetki = yokluk.
YONETICI_TABLOLARI = ("denetim",)
# Göreli tarih referansı BUGÜN olan tablolar: ERP verisi değil, sistem olayı (veri tarihi anlamsız).
BUGUNE_GORE = ("denetim",)
# Tablo → ekran kapısı (yetki_profili.EKRANLAR). Talepler kendi anahtarıyla (Tur 47-O; m30 karar 12 ezildi).
TABLO_EKRANI = {"siparisler": "siparisler", "kalemler": "siparisler", "talepler": "talepler",
                "tedarikciler": "tedarikciler", "urunler": "urunler", "teklifler": "teklifler",
                "tasarruf": "teklifler", "denetim": "ayarlar"}
GRUPLAR: Tuple[Tuple[str, str], ...] = (
    ("siparis", "Sipariş"), ("tedarikci", "Tedarikçi"), ("malzeme", "Malzeme"), ("tutar", "Tutar ve kur"),
    ("teslim", "Teslim"), ("fatura", "Fatura"), ("onay", "Onay ve süreç"), ("bag", "Talep / teklif bağı"),
    ("nakliye", "Nakliye ve ticari şartlar"), ("organizasyon", "Organizasyon"), ("hesaplanan", "Hesaplanan"),
    ("diger", "Diğer içeri aktarılan alanlar"), ("olay", "Olay"))
GRUP_ADI = dict(GRUPLAR)
TURLER = ("metin", "sayi", "para", "tarih", "durum", "evet_hayir")
TERMIN_SUTUNU = "promised_date"     # Tur 46-D: "termini geçmiş" yalnız bu sütunda (kalem satırı)
GORELI = ("bu_ay", "son_30", "bu_ceyrek", "bu_yil", "gecen_yil", "termin_gecmis")
_METIN_OP = ("in", "nin", "icerir", "baslar", "esit", "esit_degil", "bos", "dolu")
_SAYI_OP = ("in", "nin", "esit", "esit_degil", "gt", "ge", "lt", "le", "arasinda", "bos", "dolu")
TUR_OPLARI = {"metin": _METIN_OP, "durum": _METIN_OP, "evet_hayir": ("in", "nin", "esit", "bos", "dolu"),
              "sayi": _SAYI_OP, "para": _SAYI_OP, "tarih": _SAYI_OP + GORELI}
OPLAR = tuple(dict.fromkeys(o for v in TUR_OPLARI.values() for o in v))
KUR_YOK = "(kur yok)"
TF_EN_COK = 30
TF_UZUNLUK = 8000
DEGER_EN_COK = 200
ESIKLER = (10_000, 100_000, 1_000_000, 10_000_000)
EVET_HAYIR_AD = {"1": "Evet", "0": "Hayır"}
_SUTUN_RE = re.compile(r"(alan:)?[a-z0-9_]{1,64}")
MIN_GERCEK_TARIH = "1990-01-01"     # database.MIN_REAL_DATE ile aynı (yer tutucu tarih "veri yok")

KURAL_PARA = ("tutar TL karşılığı (kur çevrimli; TL tutar olduğu gibi, döviz tutar × satırın kuru); kuru olmayan "
              "satır hiçbir tutar koşuluna girmez, '(kur yok)' kovasıyla ayrıca seçilir")
TESIS_SUTUNU = "tesis"     # Tur 77: etiket (`<firma> / <tesis>`); kapı kapalıyken katalogda yok (`katalog`)
KURAL_TESIS = ("tesis etiketi: firma kodu / tesis kodu, ad varsa ad; çıplak kod iki firmada iki ayrı tesistir. "
               "Birden çok tesisli başlık 'Karışık', atanmamış boş")
KURAL_TARIH = ("göreli tarih (bu ay, son 30 gün, bu çeyrek, bu yıl, geçen yıl, termini geçmiş) VERİ TARİHİNE göre: "
               "görünür verideki en son sipariş dönem tarihi (son içeri aktarma); yer tutucu tarih (1990 öncesi) boş sayılır")
KURAL_METIN = "metin karşılaştırma Türkçe karakter ve büyük/küçük harf duyarsız (arama katlaması)"


@dataclass(frozen=True)
class Sutun:
    anahtar: str
    ad: str
    grup: str
    tur: str
    varsayilan: bool = False
    siralanir: bool = False
    kural: Optional[str] = None
    kaynak_baslik: Optional[str] = None
    kur_yok: Optional[str] = None           # para: satırın "kur yok" bayrağını taşıyan alan (>0 = kur yok)
    filtrelenir: bool = True
    etiketler: Optional[Tuple[Tuple[str, str], ...]] = None   # değer → okunur ad (durum kodları)
    kaynakta: bool = True                   # False: değer satır kümesinde yok, sayfa satırına sonradan eklenir
    suzgec: Optional[str] = None            # Süzgeç'te (?f=) karşılığı olan alan adı — "tüm sayfaya uygula" terfisi
    # Tur 62-A6 EK: değer kümesi `etiketler` ile KAPALI — başka değer süzgeçte hata (sessiz boş küme yok)
    kapali: bool = False
    # Tur 62-A6 EK: sütunun ESKİ değerleri → yeni değerler (adres/yer imi/kayıtlı görünüm geriye uyumu; eski anlam birebir)
    eski_degerler: Optional[Tuple[Tuple[str, Tuple[str, ...]], ...]] = None

    @property
    def kisa(self) -> str:
        """Tur 63-E EK-2: tablo / Excel başlığı (≤ KISA_EN_COK; sözlük kisaltmalar.KATALOG_KISA). `ad` tam ad kalır."""
        return katalog_kisa(self.ad)

    def json(self, veri_yok: bool) -> dict:
        out = {"anahtar": self.anahtar, "ad": self.ad, "kisa": self.kisa, "grup": self.grup, "tur": self.tur,
               "varsayilan_gorunur": self.varsayilan, "filtrelenir": self.filtrelenir and not veri_yok,
               "siralanir": self.siralanir, "veri_yok": veri_yok, "suzgec_anahtari": self.suzgec}
        if self.kaynak_baslik:
            out["kaynak_baslik"] = self.kaynak_baslik
        if self.anahtar == TERMIN_SUTUNU and self.tur == "tarih":
            out["termin"] = True      # Tur 46-D: "termini geçmiş" yalnız burada (gecikmiş açık kalem)
        kural = self.kural or (KURAL_PARA if self.tur == "para" else KURAL_TARIH if self.tur == "tarih" else None)
        if kural:
            out["kural"] = kural
        return out


def _s(anahtar, ad, grup, tur, v=False, sira=False, **k) -> Sutun:
    return Sutun(anahtar, ad, grup, tur, v, sira, **k)


# ── Katalog (standart + hesaplanan) — anahtar = liste satırındaki alan adı ──────────────────────────────────────────
# Denetim kaydı sonucu (settings_.DENETIM_SONUCLARI ile aynı kodlar; ad web denetimEylemleri.DENETIM_SONUC_ADI ile aynı)
DENETIM_SONUCU = (("basarili", "başarılı"), ("basarisiz", "başarısız"), ("tamamlanmadi", "tamamlanmadı"))
# Tur 62-A6 EK: sütun eskiden evet/hayır (ham ok bayrağı): 1 = ok=1, 0 = ok=0 (başarısız + sonucu yazılmamış)
DENETIM_SONUCU_ESKI = (("1", ("basarili",)), ("0", ("basarisiz", "tamamlanmadi")))
# Tur 62-A9 (DOGRULAMA-62A2 Ş-a): evet/hayır döneminde sunucu (normal(), 268201c) elle yazılmış değeri de okuyordu:
# sayı ≠ 0 ya da evet/e/true/var → "1"; sayı 0 → "0". Olumsuz kelimeler (hayır/h/false/yok) → "0". Eskiden başka her
# metin de "0"a düşüyordu; anlamı belirsiz o metinler yeni sonuç sütununda tanınmayan sayılır (400 kalır).
# web denetimEylemleri.ts ESKI_EVET / ESKI_HAYIR ile AYNI (vitest karşılaştırır).
ESKI_EVET = ("evet", "e", "true", "var")
ESKI_HAYIR = ("hayir", "h", "false", "yok")
KALEM_DURUMU = (("acik", "Açık"), ("kapandi", "Kapandı"), ("iptal", "İptal"))
TALEP_DURUMU = (("siparise_dondu", "Siparişe döndü"), ("bekliyor", "Bekliyor"),
                ("siparise_dondu_yetki_disi", "Siparişe döndü · yetki dışı sipariş"))   # Tur 49-Z (KAPI kararı b)
KDV_DURUMU = (("dahil", "Dahil"), ("haric", "Hariç"))       # Tur 48-L: order_items.invoice_vat_included 1 / 0
KURAL_GECIKME = ("gecikme (gün) = açık kalemde veri tarihi − termin (yalnız termin geçmişse; termini gelmemiş açık kalem "
                 "boş) · teslim edilmiş kalemde stok girişi − termin, erken teslim 0 · negatif yazılmaz · termini boş ya "
                 "da iptal kalem veri yok · açık kalem: stok girişi boş ya da 'Kısmen', kapanmamış")
KURAL_FATURA_FARKI = "fatura farkı = fatura tutarı − kalem tutarı (KDV hariç, kalem para biriminde); biri boşsa veri yok"
KURAL_NAKLIYE = "nakliye kalemi = Ayarlar › Nakliye kuralına uyan ürün (kural yoksa hiçbir kalem)"
KURAL_SON_ALIM = "son alıma göre % — içgörü motorundan (sayfa satırında); bu turda filtrelenmez"

STANDART: Dict[str, Tuple[Sutun, ...]] = {
    "kalemler": (
        _s("order_no", "Sipariş No", "siparis", "metin", True),
        _s("order_type", "Sipariş tipi", "siparis", "durum", True, suzgec="evrak_tipi"),
        _s("donem_tarihi", "Tarih", "siparis", "tarih", True, True,
           kural="dönem tarihi = sipariş tarihi, yoksa onay tarihi; " + KURAL_TARIH),
        _s("order_date", "Sipariş tarihi", "siparis", "tarih"),
        _s("line_status", "Sipariş durumu", "siparis", "durum", etiketler=KALEM_DURUMU),
        _s("supplier_name", "Tedarikçi", "tedarikci", "metin", True, True),
        _s("supplier_code", "Tedarikçi kodu (cari)", "tedarikci", "metin"),
        _s("supplier_vkn", "VKN / TCKN", "tedarikci", "metin"),
        _s("product_code", "Malzeme kodu", "malzeme", "metin", True, True),
        _s("product_name", "Malzeme / hizmet adı", "malzeme", "metin", True, True),
        _s("category_name", "Kategori", "malzeme", "durum"),
        _s("quantity", "Miktar", "malzeme", "sayi", True, True),
        _s("unit", "Birim", "malzeme", "durum", True, suzgec="birim"),
        _s("unit_price", "Birim fiyat", "tutar", "sayi", True, True),
        _s("currency", "Para birimi", "tutar", "durum", True), _s("exchange_rate", "Kur", "tutar", "sayi"),
        _s("amount_excl_tax", "Tutar (KDV hariç)", "tutar", "sayi", True, True),
        _s("amount_incl_tax", "Tutar (KDV dahil)", "tutar", "sayi"),
        _s("promised_date", "Teslim tarihi (termin)", "teslim", "tarih", True, True),
        _s("delivery_status", "Teslim durumu", "teslim", "durum", True, suzgec="teslim_durumu"),
        _s("received_qty", "Gelen miktar", "teslim", "sayi"),
        _s("stock_entry_date", "Stok girişi", "teslim", "tarih"),
        _s("waybill_no", "İrsaliye no", "teslim", "metin"), _s("closed_date", "Kapanış tarihi", "teslim", "tarih"),
        _s("invoice_status", "Fatura durumu", "fatura", "durum", True, suzgec="fatura_durumu"),
        _s("invoice_date", "Fatura tarihi", "fatura", "tarih"), _s("invoice_no", "Fatura no", "fatura", "metin"),
        _s("invoice_unit_price", "Fatura birim fiyatı", "fatura", "sayi"),
        # Tur 48-L: dökümdeki fatura para birimi (kanonik kod; boş = dökümde yok) ve KDV durumu
        _s("invoice_currency", "Fatura para birimi", "fatura", "durum",
           kural="dökümdeki 'Fatura PB' sütunu (TL/TRY → TL); boş = dökümde yok (fiyat sınıfı tahmin eder)"),
        _s("fatura_kdv", "Fatura KDV", "fatura", "durum", etiketler=KDV_DURUMU,
           kural="dökümdeki 'KDV dahil' (1 = fatura birim fiyatı KDV dahil, 0 = hariç); boş = bilinmiyor"),
        _s("invoice_amount", "Fatura tutarı", "fatura", "sayi"),
        _s("approval_date", "Sipariş onay tarihi", "onay", "tarih"),
        _s("approval_info", "Onay bilgileri", "onay", "metin"),
        _s("req_no", "Talep no", "bag", "metin"), _s("rfq_no", "Teklif no", "bag", "metin"),
        _s("internal_req_no", "Dahili sipariş no", "bag", "metin"),
        _s("request_date", "Talep tarihi", "bag", "tarih"),
        _s("payment_method", "Ödeme şekli", "nakliye", "durum", suzgec="odeme_yontemi"),
        _s("payment_terms", "Ödeme koşulu", "nakliye", "durum", suzgec="odeme_kosulu"),
        _s("yukleme_tipi", "Yükleme tipi", "nakliye", "durum"),
        _s("company_code", "Firma kodu", "organizasyon", "durum", True, suzgec="firma_kodu"),
        _s("company_name", "Firma", "organizasyon", "durum"),
        _s(TESIS_SUTUNU, "Tesis", "organizasyon", "durum", True, True, kural=KURAL_TESIS),
        _s("buyer", "Satınalmacı", "organizasyon", "metin"),
        _s("requestor", "Talep eden", "organizasyon", "metin", suzgec="talep_eden"),
        _s("amount_try", "TL karşılığı", "hesaplanan", "para", True, True, kur_yok="missing_rate"),
        _s("price_deviation_pct", "Fiyat sapması %", "hesaplanan", "sayi", True, True,
           kural="(birim fiyat − ürün + para birimi + birim ortalaması) ÷ ortalama × 100"),
        _s("gecikme_gun", "Gecikme (gün)", "hesaplanan", "sayi", sira=True, kural=KURAL_GECIKME),
        _s("fatura_farki", "Fatura farkı", "hesaplanan", "sayi", sira=True, kural=KURAL_FATURA_FARKI),
        _s("talepten_siparise_gun", "Talepten siparişe (gün)", "hesaplanan", "sayi", sira=True),
        _s("nakliye_kalemi", "Nakliye kalemi", "hesaplanan", "evet_hayir", kural=KURAL_NAKLIYE),
        _s("son_alima_gore_pct", "Son alıma göre %", "hesaplanan", "sayi", filtrelenir=False, kural=KURAL_SON_ALIM,
           kaynakta=False),
    ),
    "siparisler": (
        _s("order_no", "Sipariş No", "siparis", "metin", True, True),
        _s("order_type", "Sipariş tipi", "siparis", "durum", True, True, suzgec="evrak_tipi"),
        _s("donem_tarihi", "Tarih", "siparis", "tarih", True, True,
           kural="dönem tarihi = sipariş tarihi, yoksa onay tarihi; " + KURAL_TARIH),
        _s("order_date", "Sipariş tarihi", "siparis", "tarih"),
        _s("item_count", "Kalem sayısı", "siparis", "sayi", True),
        _s("supplier_name", "Tedarikçi", "tedarikci", "metin", True, True),
        _s("supplier_code", "Tedarikçi kodu (cari)", "tedarikci", "metin"),
        _s("supplier_vkn", "VKN / TCKN", "tedarikci", "metin"),
        _s("currency", "Para birimi", "tutar", "durum", True, suzgec="para_birimi"),
        _s("exchange_rate", "Kur", "tutar", "sayi"),
        _s("total_excl_tax", "Tutar (KDV hariç)", "tutar", "sayi", True, True),
        _s("total_incl_tax", "Tutar (KDV dahil)", "tutar", "sayi"),
        _s("total_received", "Gelen miktar (toplam)", "teslim", "sayi"),
        _s("delivery_statuses", "Teslim durumları", "teslim", "durum", True),
        _s("delivered_items", "Teslim tamam kalem", "teslim", "sayi"),
        _s("invoice_statuses", "Fatura durumları", "fatura", "durum", True),
        _s("invoiced_items", "Faturalı kalem", "fatura", "sayi"),
        _s("delivered_uninvoiced_items", "Teslim alınmış faturasız kalem", "fatura", "sayi"),
        _s("approval_date", "Sipariş onay tarihi", "onay", "tarih"),
        _s("approval_info", "Onay bilgileri", "onay", "metin"),
        _s("request_date", "Talep tarihi", "bag", "tarih"),
        _s("internal_req_no", "Dahili sipariş no", "bag", "metin"), _s("rfq_no", "Teklif no", "bag", "metin"),
        _s("payment_method", "Ödeme şekli", "nakliye", "durum", suzgec="odeme_yontemi"),
        _s("payment_terms", "Ödeme koşulu", "nakliye", "durum", suzgec="odeme_kosulu"),
        _s("company_code", "Firma kodu", "organizasyon", "durum", True, True, suzgec="firma_kodu"),
        _s("company_name", "Firma", "organizasyon", "durum"),
        _s(TESIS_SUTUNU, "Tesis", "organizasyon", "durum", True, True, kural=KURAL_TESIS),
        _s("buyer", "Satınalmacı", "organizasyon", "metin"),
        _s("requestor", "Talep eden", "organizasyon", "metin", suzgec="talep_eden"),
        _s("total_try", "TL karşılığı", "hesaplanan", "para", True, kur_yok="missing_rate_items",
           kural="siparişin kalemlerinin TL karşılığı toplamı; kalemlerinden biri kursuzsa sipariş '(kur yok)' kovasındadır "
                 "ve hiçbir tutar koşuluna girmez"),
        _s("missing_rate_items", "Kuru olmayan kalem", "hesaplanan", "sayi"),
        _s("talepten_siparise_gun", "Talepten siparişe (gün)", "hesaplanan", "sayi"),
    ),
    "tedarikciler": (
        _s("name", "Tedarikçi", "tedarikci", "metin", True, True),
        _s("supplier_code", "Tedarikçi kodu (cari)", "tedarikci", "metin", True),
        _s("vkn", "VKN / TCKN", "tedarikci", "metin", True), _s("country", "Ülke", "tedarikci", "durum"),
        _s("is_group_co", "Grup şirketi", "tedarikci", "evet_hayir"),
        _s("order_count", "Sipariş", "siparis", "sayi", True, True),
        _s("last_order_date", "Son sipariş", "siparis", "tarih", True, True),
        _s("total_spend", "Harcama TL", "tutar", "para", True, True, kur_yok="missing_rate_items",
           kural="tedarikçinin süzgeçteki kalemlerinin TL karşılığı; kursuz kalemi olan tedarikçi '(kur yok)' kovasında"),
        _s("missing_rate_items", "Kuru olmayan kalem", "tutar", "sayi"),
        _s("current_balance_tl", "Güncel bakiye TL", "tutar", "sayi", True, True),
    ),
    "urunler": (
        _s("code", "Ürün kodu", "malzeme", "metin", True, True), _s("name", "Ürün adı", "malzeme", "metin", True, True),
        _s("category_name", "Kategori", "malzeme", "durum", True),
        _s("total_spend", "Harcama TL", "tutar", "para", True, True, kur_yok="missing_rate_items",
           kural="ürünün dönem + firma kapsamındaki TL harcaması; kursuz kalemi olan ürün '(kur yok)' kovasında"),
        _s("missing_rate_items", "Kuru olmayan kalem", "tutar", "sayi"),
        _s("share_pct", "Pay %", "tutar", "sayi", True), _s("abc_class", "ABC", "hesaplanan", "durum", True),
        _s("cumulative_pct", "Kümülatif pay %", "hesaplanan", "sayi"),
        _s("supplier_count", "Tedarikçi sayısı", "tedarikci", "sayi", True, True),
        _s("last_unit_price", "Son birim fiyat", "tutar", "sayi", True),
        _s("currency", "Para birimi", "tutar", "durum", True),
        _s("currency_count", "Para birimi sayısı", "tutar", "sayi"),
        _s("deviation_pct", "Sapma %", "hesaplanan", "sayi", True, True),
        _s("deviation_state", "Sapma durumu", "hesaplanan", "durum"),
        _s("order_count", "Sipariş", "siparis", "sayi", True, True), _s("item_count", "Kalem", "siparis", "sayi"),
        _s("last_order_date", "Son alım", "siparis", "tarih", True, True),
        # Tur 41 B: miktar — farklı ölçü birimi toplanmaz (birim karışık / bilinmiyor → boş + neden)
        # sıralanmaz: farklı birimlerin miktarı tek eksende sıralanmaz (son birim fiyatla aynı kural)
        _s("quantity", "Toplam miktar", "siparis", "sayi", True,
           kural="iptal dışı kalemlerin miktar toplamı; yalnız tüm kalemler aynı ölçü biriminde ve miktarı dolu ise — "
                 "birim karışık/bilinmiyor ise boş"),
        _s("quantity_unit", "Miktar birimi", "siparis", "durum", True),
        _s("last_quantity", "Son alım miktarı", "siparis", "sayi", True,
           kural="en son iptal dışı kalemin kendi miktarı (kendi ölçü biriminde; toplanmaz)"),
        _s("single_source", "Tek kaynak", "hesaplanan", "evet_hayir", True),
        _s("below_threshold", "Eşik altı", "hesaplanan", "evet_hayir"),
        _s("name_count", "Ad sayısı (aynı kod)", "diger", "sayi"),
        # Tur 43 T1: teklif alma oranı (products.TEKLIF_ALMA_KURALI) — boş = sınanabilir kalem yok (0 DEĞİL)
        _s("teklif_alma_orani", "Teklif alma oranı %", "hesaplanan", "sayi", False, True,
           kural="teklifli kalem ÷ (iptal dışı kalem − bağlanamayan) × 100; teklifli = dahili talep no'sunda teklif var. "
                 "Önceki teklif referansı ve olası (pencere) ayrı sayılır, teklifli değildir; sınanamıyorsa boş"),
        _s("teklif_kalem", "Teklifli kalem", "hesaplanan", "sayi"),
        _s("teklif_onceki_kalem", "Önceki teklif referanslı kalem", "hesaplanan", "sayi"),
        _s("teklif_olasi_kalem", "Olası teklifli kalem", "hesaplanan", "sayi"),
    ),
    "teklifler": (
        _s("company_code", "Firma", "organizasyon", "durum", True),
        _s(TESIS_SUTUNU, "Tesis", "organizasyon", "durum", True, True, kural=KURAL_TESIS),
        _s("internal_req_no", "Dahili sipariş no", "bag", "metin", True),
        _s("product_code", "Malzeme kodu", "malzeme", "metin", True, True),
        _s("product_name", "Malzeme adı", "malzeme", "metin", True),
        _s("currency", "Para birimi", "tutar", "durum", True),
        _s("quote_count", "Teklif sayısı", "siparis", "sayi", True, True),
        _s("supplier_count", "Tedarikçi sayısı", "tedarikci", "sayi", True, True),
        _s("teklif_verenler", "Teklif verenler", "tedarikci", "metin", True, True,
           kural="gruba teklif veren tedarikçiler; en iyi fiyatı ucuzdan pahalıya"),
        _s("secilen_tedarikci", "Seçilen tedarikçi", "tedarikci", "metin", True, True,
           kural="kazanan teklifin tedarikçisi; teklif eşleşmediyse siparişin tek tedarikçisi"),
        _s("competition", "Rekabet var", "hesaplanan", "evet_hayir"),
        _s("min_price", "En düşük fiyat", "tutar", "sayi", True, True),
        _s("median_price", "Medyan fiyat", "tutar", "sayi"), _s("max_price", "En yüksek fiyat", "tutar", "sayi"),
        _s("spread_pct", "Fark %", "hesaplanan", "sayi", True, True),
        _s("scale_suspect", "Ölçek şüphesi", "hesaplanan", "evet_hayir"),
        _s("mixed_currency", "Karışık para birimi", "tutar", "evet_hayir"),
        _s("first_quote_date", "İlk teklif", "siparis", "tarih"),
        _s("last_quote_date", "Son teklif", "siparis", "tarih", True, True),
        _s("link_status", "Sipariş bağı", "bag", "durum", True),
        _s("winner_is_cheapest", "Seçilen en ucuz mu", "hesaplanan", "evet_hayir", True,
           kural="seçilen teklif rakiplerin en ucuzundan pahalı değil; kazananın kendi teklifleri rakip sayılmaz"),
        _s("overpaid_status", "Fazla ödeme durumu", "hesaplanan", "durum"),
    ),
    "talepler": (
        _s("talep_no", "Talep No", "bag", "metin", True, True),
        _s("talep_tarihi", "Tarih", "bag", "tarih", True, True),
        _s("company_code", "Firma", "organizasyon", "durum", True, True),
        _s("company_name", "Firma adı", "organizasyon", "durum"),
        _s(TESIS_SUTUNU, "Tesis", "organizasyon", "durum", True, True, kural=KURAL_TESIS),
        _s("product_code", "Malzeme kodu", "malzeme", "metin", True, True),
        _s("product_name", "Malzeme", "malzeme", "metin", True, True),
        _s("quantity", "Miktar", "malzeme", "sayi", True, True), _s("unit", "Birim", "malzeme", "durum", True),
        _s("talep_eden", "Talepçi", "organizasyon", "metin", True, True,
           kural="dökümdeki ad (kişi eşlemesi yapılmamışsa olduğu gibi)"),
        _s("talep_tipi", "İstek tipi", "bag", "durum", sira=True),
        _s("departman", "Departman", "organizasyon", "durum", sira=True),
        _s("durum", "Durum", "hesaplanan", "durum", True, True, etiketler=TALEP_DURUMU,
           kural="Siparişe döndü = aynı firmada bu talep no'suna bağlı sipariş kalemi var (talep no bağı); yoksa "
                 "Bekliyor. Dökümde iptal bilgisi yok: iptal edilen talep 'Bekliyor' görünür. Bağlı sipariş veri "
                 "yetkinizin dışındaysa 'Siparişe döndü · yetki dışı sipariş' (sipariş ayrıntısı gösterilmez)"),
        _s("siparis_no", "Sipariş", "bag", "metin", True, True,
           kural="bağlı siparişlerin ilki (dönem tarihi en erken); bağlı sipariş yoksa yok"),
        _s("siparis_sayisi", "Bağlı sipariş sayısı", "bag", "sayi", sira=True),
        _s("ilk_siparis_tarihi", "İlk sipariş tarihi", "bag", "tarih", sira=True),
        _s("bekleme_gun", "Bekleme · gün", "hesaplanan", "sayi", True, True,
           kural="Siparişe döndüyse talep tarihi → ilk siparişin dönem tarihi; bekliyorsa talep tarihi → veri tarihi "
                 "(görünür verideki en son sipariş dönem tarihi); tarih yoksa / tutarsızsa (negatif) veri yok"),
        _s("notlar", "Not", "diger", "metin"),
    ),
    # Teklifler › Tasarruf fırsatı (satır = ürün × para birimi; app.services.analytics.tasarruf). Tutarlar ürünün
    # kendi para biriminde — kur çevrilmez, bu yüzden tür `sayi` (para = TL karşılığı demektir).
    "tasarruf": (
        _s("product_code", "Ürün kodu", "malzeme", "metin", True, True),
        _s("product_name", "Ürün adı", "malzeme", "metin", True, True),
        _s("currency", "Para birimi", "tutar", "durum", True, True),
        _s("items", "Kalem", "siparis", "sayi", True, True),
        _s("items_with_saving", "Tasarruflu kalem", "siparis", "sayi", True, True),
        _s("orders", "Sipariş", "siparis", "sayi", sira=True),
        _s("quantity", "Miktar", "malzeme", "sayi", True, True),
        _s("actual_amount", "Gerçekleşen tutar", "tutar", "sayi", sira=True,
           kural="kalemlerin gerçekleşen tutarı, ürünün para biriminde (kur çevrilmez)"),
        _s("cheapest_amount", "Rakip en ucuzla tutar", "tutar", "sayi", sira=True,
           kural="aynı kalemler rakiplerin en ucuz eşleşen teklifiyle alınsaydı, ürünün para biriminde; rakipsiz kalem kendi tutarıyla"),
        _s("min_quote_price", "Rakip en ucuz teklif", "tutar", "sayi", True, True,
           kural="sipariş tedarikçisinden farklı tedarikçilerin en düşük teklifi; rakip yoksa boş"),
        _s("saving", "Tasarruf", "hesaplanan", "sayi", True, True,
           kural="gerçekleşen − rakip en ucuzla tutar; rakip yoksa boş (hesaplanmadı, 0 değil); ürünün para biriminde, para birimleri toplanmaz"),
    ),
    # Ayarlar › Denetim kaydı (Z4, yönetici tablosu). Kaynak: settings_.denetim_kaynagi (audit_log; ts UTC saklanır).
    "denetim": (
        _s("zaman", "Zaman", "olay", "tarih", True,
           kural="olay zamanı YEREL saatle (kayıt UTC saklanır); göreli tarih (bu ay, son 30 gün…) BUGÜNE göre — "
                 "denetim kaydı ERP verisi değil, sistem olayıdır"),
        _s("username", "Kullanıcı", "olay", "metin", True),
        _s("action", "Eylem", "olay", "durum", True),
        _s("target", "Hedef", "olay", "metin", True),
        _s("ip", "IP", "olay", "metin", True),
        # Tur 62-A5 EK: değer = settings_.denetim_sonuc_sql (ekranda gösterilen sonuç, üst "Sonuç" süzgeciyle aynı)
        _s("ok", "Sonuç", "olay", "durum", True, etiketler=DENETIM_SONUCU, kapali=True, eski_degerler=DENETIM_SONUCU_ESKI,
           kural="tamamlanmadı = sonucu henüz yazılmamış kayıt (işlem sürüyor ya da yarım kaldı); başarısız sayılmaz"),
        _s("detail", "Ayrıntı", "olay", "metin", True,
           kural="ayrıntı kayıttaki HAM JSON metnine göre süzülür (ekrandaki görünüşle birebir olmayabilir)"),
    ),
}
# Tablonun toplam satırındaki para sütunu (tablo_ozet.toplam_try); None = tabloda TL tutarı yok
TOPLAM_SUTUNU = {"kalemler": "amount_try", "siparisler": "total_try", "tedarikciler": "total_spend",
                 "urunler": "total_spend", "teklifler": None, "talepler": None, "tasarruf": None, "denetim": None}
# Serbest alanın varlığı → tabloda yer aldığı (her tabloda o satırın kendi varlığı)
SERBEST_VARLIK = {"kalemler": ("order_items", "purchase_orders", "products"), "siparisler": ("purchase_orders",),
                  "urunler": ("products",), "tedarikciler": (), "teklifler": (), "talepler": (),
                  "tasarruf": (), "denetim": ()}


def serbest_ifadesi(anahtar: str, alias: str) -> str:
    """Serbest alanın SQL değer ifadesi (filters.alan_ifadesi ile AYNI normalleştirme). Anahtar beyaz liste regex'iyle
    doğrulanır ve sabit olarak gömülür (SELECT listesinde parametre sırası bozulmasın)."""
    if not _ANAHTAR_RE.fullmatch(anahtar):
        raise ValueError("geçersiz alan")
    return _metin(f"json_extract(CASE WHEN json_valid({alias}.extra) THEN {alias}.extra END, '$.\"{anahtar}\"')")


def serbest_alanlar(conn, tablo: str) -> List[Tuple[str, str, str]]:
    """[(anahtar, başlık, varlık)] — field_registry'den (gölge görünüm: isteğin kapsamı), kayıt sırasıyla."""
    varliklar = SERBEST_VARLIK.get(tablo, ())
    if not varliklar:
        return []
    rows = conn.execute(f"SELECT key, label, entity FROM field_registry WHERE entity IN "
                        f"({','.join('?' * len(varliklar))}) ORDER BY rowid", list(varliklar)).fetchall()
    return [(r[0], r[1], r[2]) for r in rows if _ANAHTAR_RE.fullmatch(r[0] or "")]


def _tur_cikar(degerler: Iterable[Any]) -> str:
    """Serbest alanın türü VERİDEN: dolu değerlerin hepsi sayıysa sayi, hepsi ISO tarihse tarih, yoksa metin."""
    dolu = [bosluk_kirp(str(v)) for v in degerler if v is not None and bosluk_kirp(str(v))]
    if not dolu:
        return "metin"
    if all(_sayi(v) is not None for v in dolu):
        return "sayi"
    if all(re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", v) and _tarih(v) is not None for v in dolu):
        return "tarih"
    return "metin"


_VARLIK_TABLO = {"order_items": "order_items", "purchase_orders": "purchase_orders", "products": "products"}


def _serbest_turu(conn, key: str, varlik: str) -> str:
    rows = conn.execute(f"SELECT DISTINCT {serbest_ifadesi(key, 'x')} FROM {_VARLIK_TABLO[varlik]} x "
                        f"LIMIT 500").fetchall()
    return _tur_cikar(r[0] for r in rows)


SATINALMACI_SUTUNLARI = frozenset({"buyer"})      # Tur 53-P5: satınalmacı adı taşıyan standart sütun(lar)


def katalog(conn, tablo: str, tur_cikar=True) -> List[Sutun]:
    """Tablonun sütunları: standart + serbest (`alan:<anahtar>`). Serbest alanın türü VERİDEN çıkarılır
    (`tur_cikar`: True = hepsi, küme = yalnız bu anahtarlar, False = hiçbiri → metin)."""
    out = list(STANDART[tablo])
    if satinalmaci_gizli():         # Tur 53-P5: ad anahtarı kapalı → sütun HİÇ yok (liste/Excel/değer/süzgeç kataloğu)
        out = [s for s in out if s.anahtar not in SATINALMACI_SUTUNLARI]
    if TESIS_SUTUNU in {s.anahtar for s in out} and not boyut_acik(conn):   # Tur 77: kapı kapalıyken sütun tanımı yok
        out = [s for s in out if s.anahtar != TESIS_SUTUNU]
    for key, label, varlik in serbest_alanlar(conn, tablo):
        grup = "malzeme" if varlik == "products" else "diger"
        cikar = tur_cikar is True or (tur_cikar and ALAN_ONEK + key in tur_cikar)
        tur = _serbest_turu(conn, key, varlik) if cikar else "metin"
        out.append(Sutun(ALAN_ONEK + key, label, grup, tur, False, tablo in ("kalemler",), kaynak_baslik=label,
                         suzgec=ALAN_ONEK + key if tablo in ("kalemler", "siparisler") else None))
    return out


def katalog_sozluk(conn, tablo: str, tur_cikar=True) -> Dict[str, Sutun]:
    return {s.anahtar: s for s in katalog(conn, tablo, tur_cikar)}


def kullanilan(ham: Sequence[str], sutunlar: Optional[str] = None) -> set:
    """tf + Excel sütun listesinde geçen serbest alanlar (yalnız bunların türü veriden çıkarılır)."""
    out = set()
    for h in ham or ():
        try:
            out.add(tf_parcala(h)[0])
        except ValueError:
            pass
    out |= {a.strip() for a in (sutunlar or "").split(",") if a.strip()}
    return {a for a in out if a.startswith(ALAN_ONEK)}


def katalog_json(tablo: str, sutunlar: Sequence[Sutun], veri_yok: Iterable[str] = ()) -> dict:
    vy = set(veri_yok)
    gruplar = [g for g in GRUPLAR if any(s.grup == g[0] for s in sutunlar)]
    return {"tablo": tablo, "gruplar": [{"anahtar": a, "ad": ad} for a, ad in gruplar],
            "sutunlar": [s.json(s.anahtar in vy) for s in sutunlar]}


# ── Değer normalleştirme (TEK yer) ───────────────────────────────────────────────────────────────────────────────

def _sayi(v) -> Optional[float]:
    """Sayı ya da None. Sonsuz / NaN ("inf", "nan", "1e999") sayı DEĞİLDİR (DENETIM-A B2: JSON'a yazılamaz,
    karşılaştırması anlamsız) — değer listesinde sayı dışı, tf değerinde 400."""
    if v is None or isinstance(v, bool):
        return None if v is None else float(v)
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(v) else None
    s = bosluk_kirp(str(v))
    if not s:
        return None
    try:
        x = float(s)
        return x if math.isfinite(x) else None
    except ValueError:
        pass
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})*(,\d+)?|-?\d+,\d+", s):      # Türkçe yazım: 1.234,5
        try:
            return float(s.replace(".", "").replace(",", "."))
        except ValueError:
            return None
    return None


def _tarih(v) -> Optional[str]:
    if v is None:
        return None
    s = bosluk_kirp(str(v))[:10]
    try:
        d = date.fromisoformat(s)
    except ValueError:
        return None
    iso = d.isoformat()
    return iso if iso >= MIN_GERCEK_TARIH else None


def normal(tur: str, v) -> Any:
    """Değerin karşılaştırma biçimi; None = boş (veri yok)."""
    if v is None:
        return None
    if tur in ("sayi", "para"):
        return _sayi(v)
    if tur == "tarih":
        return _tarih(v)
    if tur == "evet_hayir":
        if isinstance(v, str):
            s = bosluk_kirp(v)
            if not s:
                return None
            n = _sayi(s)
            return "1" if (n if n is not None else katla(s) in ("evet", "e", "true", "var")) else "0"
        return "1" if v else "0"
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = bosluk_kirp(str(v))
    return s or None


def kova(tur: str, n) -> str:
    """Değer listesinin ve `in`/`nin` karşılaştırmasının ANAHTARI (aynı fonksiyon → liste = süzgeç sonucu)."""
    if n is None:
        return ""
    if isinstance(n, float):
        return str(int(n)) if n.is_integer() else repr(n)
    return str(n)


def uyar(op: str, tur: str, arg, v, kur_yok=None) -> bool:
    """TEK KOŞUL KURALI. `arg`: hazırlanmış argüman (hazirla). `kur_yok`: para sütununda satırın kur yok bayrağı."""
    if tur == "para" and kur_yok:
        if op == "in":
            return KUR_YOK in arg
        if op == "nin":
            return KUR_YOK not in arg
        return False                                    # kursuz satır hiçbir tutar koşuluna girmez
    n = normal(tur, v)
    if op == "bos":
        return n is None
    if op == "dolu":
        return n is not None
    if op == "in":
        return kova(tur, n) in arg
    if op == "nin":
        return kova(tur, n) not in arg
    if n is None:
        return op == "esit_degil"
    if tur in ("metin", "durum"):
        k = katla(n)
        if op == "icerir":
            return arg in k
        if op == "baslar":
            return k.startswith(arg)
        if op == "esit":
            return k == arg
        if op == "esit_degil":
            return k != arg
        return False
    if tur == "evet_hayir":
        return op == "esit" and n == arg
    if op == "esit":
        return n == arg
    if op == "esit_degil":
        return n != arg
    if op == "gt":
        return n > arg
    if op == "ge":
        return n >= arg
    if op == "lt":
        return n < arg
    if op == "le":
        return n <= arg
    if op == "arasinda":
        return arg[0] <= n <= arg[1]
    return False


@lru_cache(maxsize=512)
def _spec(s: str):
    op, tur, arg = json.loads(s)
    if op in ("in", "nin"):
        arg = frozenset(arg)
    elif op == "arasinda":
        arg = tuple(arg)
    return op, tur, arg


def tf_kosul(spec: str, v, kur_yok=None) -> int:
    """SQLite işlevi `tf_kosul(spec, değer, kur_yok)` — database.get_db'de kayıtlı. uyar()'ın SQL kapısı."""
    op, tur, arg = _spec(spec)
    return 1 if uyar(op, tur, arg, v, kur_yok) else 0


# ── Ayrıştırma ─────────────────────────────────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Kosul:
    sutun: Sutun
    op: str
    spec: str          # json [op, tur, arg] — UDF ve Python aynı argümanı okur
    ham: str           # özgün tf (Excel Filtre sayfası / görünüm)
    okunus: str        # "Tutar > 1.000.000"
    # Tur 46-D: "termini geçmiş" = gecikmiş AÇIK kalem (metrikler.termin_gecmis_sql; Süzgeç + Risk ile TEK tanım) —
    # tarih karşılaştırması tek başına teslim edilmiş/iptal kalemi de sayıyordu. Değer = veri tarihi (YYYY-AA-GG).
    termin_ref: Optional[str] = None

    @property
    def anahtar(self) -> str:
        return self.sutun.anahtar


def tf_parcala(ham: str) -> Tuple[str, str, str]:
    """Yalnız sözdizimi: (sütun, op, değer metni). Hatalı → ValueError (mesaja kullanıcı DEĞERİ yazılmaz)."""
    if not isinstance(ham, str) or len(ham) > TF_UZUNLUK:
        raise ValueError("tablo filtresi çok uzun")
    onek = ALAN_ONEK if ham.startswith(ALAN_ONEK) else ""
    parca = ham[len(onek):].split(":", 2)
    if len(parca) < 3:
        raise ValueError("tablo filtresi biçimi sütun:koşul:değer olmalı")
    sutun, op, deger = onek + parca[0], parca[1], parca[2]
    if not _SUTUN_RE.fullmatch(sutun):
        raise ValueError("geçersiz sütun adı")
    if op not in OPLAR:
        raise ValueError("bilinmeyen koşul")
    return sutun, op, deger


def tf_sozdizimi(ham: Sequence[str]) -> List[Tuple[str, str, str]]:
    if len(ham) > TF_EN_COK:
        raise ValueError(f"en çok {TF_EN_COK} tablo filtresi")
    return [tf_parcala(h) for h in ham]


def _goreli(op: str, ref: str) -> Tuple[str, Any]:
    d = date.fromisoformat(ref)
    if op == "termin_gecmis":
        return "lt", ref
    if op == "bu_ay":
        a = d.replace(day=1)
        b = (a.replace(year=a.year + 1, month=1) if a.month == 12 else a.replace(month=a.month + 1)) - timedelta(days=1)
    elif op == "son_30":
        a, b = d - timedelta(days=29), d
    elif op == "bu_ceyrek":
        a = d.replace(month=(d.month - 1) // 3 * 3 + 1, day=1)
        e = a.month + 3
        b = (a.replace(year=a.year + 1, month=e - 12) if e > 12 else a.replace(month=e)) - timedelta(days=1)
    elif op == "bu_yil":
        a, b = d.replace(month=1, day=1), d.replace(month=12, day=31)
    else:                                                  # gecen_yil
        a, b = date(d.year - 1, 1, 1), date(d.year - 1, 12, 31)
    return "arasinda", [a.isoformat(), b.isoformat()]


_OP_ADI = {"in": "=", "nin": "≠", "icerir": "içerir", "baslar": "ile başlar", "esit": "=", "esit_degil": "≠",
           "bos": "boş", "dolu": "boş değil", "gt": ">", "ge": "≥", "lt": "<", "le": "≤", "arasinda": "arasında",
           "bu_ay": "bu ay", "son_30": "son 30 gün", "bu_ceyrek": "bu çeyrek", "bu_yil": "bu yıl",
           "gecen_yil": "geçen yıl", "termin_gecmis": "termini geçmiş"}


def _tek(tur: str, deger: str):
    if tur in ("sayi", "para"):
        n = _sayi(deger)
        if n is None:
            raise ValueError("bu sütunun değeri sayı olmalı")
        return n
    if tur == "tarih":
        t = _tarih(deger)
        if t is None or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", bosluk_kirp(deger)):
            raise ValueError("bu sütunun değeri YYYY-AA-GG tarih olmalı")
        return t
    if tur == "evet_hayir":
        n = normal(tur, deger)
        if n is None:
            raise ValueError("evet/hayır değeri boş olamaz")
        return n
    k = katla(deger)
    if not k:
        raise ValueError("koşul değeri boş olamaz")
    return k


def _eski_evet_hayir(v: str) -> str:
    """Eski evet/hayır sütununun elle yazılmış değeri → "1" / "0"; tanınmayan değer aynen döner (Ş-a)."""
    s = bosluk_kirp(v)
    if not s:
        return s
    n = _sayi(s)
    if n is not None:
        return "1" if n else "0"
    k = katla(s)
    return "1" if k in ESKI_EVET else "0" if k in ESKI_HAYIR else s


def eski_tf_cevir(kat: Dict[str, Sutun], ham: str) -> str:
    """Tur 62-A6 EK: eski değer taşıyan tf (`Sutun.eski_degerler`) → aynı anlamın yeni değerleriyle tf. Sorgu (tf_coz) ve
    kayıtlı görünüm okuması (gorunum_tf_ayikla) AYNI çeviriyi kullanır. Eski tek değerli `esit` birden çok yeni değere
    açılırsa `in` olur. Çözülemeyen/ilgisiz tf aynen döner (doğrulama sonra)."""
    try:
        sutun, op, deger = tf_parcala(ham)
    except ValueError:
        return ham
    s = kat.get(sutun)
    if s is None or not s.eski_degerler or op not in DEGER_DENETIMLI:
        return ham
    eski = dict(s.eski_degerler)
    evet_hayir = set(eski) <= {"0", "1"}               # eski sütun evet/hayır idi: elle yazılan biçimler de (Ş-a)
    yeni: List[str] = []
    for v in _degerleri_ayir(deger):
        for x in eski.get(_eski_evet_hayir(v) if evet_hayir else bosluk_kirp(v), (v,)):
            if x not in yeni:
                yeni.append(x)
    if len(yeni) > 1 and op in ("esit", "esit_degil"):
        op = "in" if op == "esit" else "nin"
    return f"{sutun}:{op}:{'|'.join(yeni)}"


def kosul_kur(s: Sutun, op: str, deger: str, ref: Optional[str], ham: str) -> Kosul:
    if not s.filtrelenir:
        raise ValueError("bu sütun filtrelenmez")
    if op not in TUR_OPLARI[s.tur]:
        raise ValueError("bu koşul bu sütun türünde kullanılamaz")
    if s.kapali and s.etiketler and op in DEGER_DENETIMLI:
        izinli = dict(s.etiketler)
        if any(bosluk_kirp(v) and bosluk_kirp(v) not in izinli for v in _degerleri_ayir(deger)):
            raise ValueError("değer bu sütunun türüne uymuyor")
    okunus_deger, op0 = deger, op
    if op == "termin_gecmis" and s.anahtar != TERMIN_SUTUNU:
        raise ValueError("termini geçmiş yalnız termin (teslim tarihi) sütununda kullanılır")
    if op in GORELI:
        op, arg = _goreli(op, ref or date.today().isoformat())
        okunus_deger = ""
    elif op in ("bos", "dolu"):
        arg = None
    elif op in ("in", "nin"):
        vals = _degerleri_ayir(deger)
        if len(vals) > DEGER_EN_COK:
            raise ValueError(f"bir sütunda en çok {DEGER_EN_COK} değer")
        arg = []
        for v in vals:
            v = bosluk_kirp(v)
            if s.tur == "para" and v == KUR_YOK:
                k = KUR_YOK
            elif not v:
                k = ""
            else:
                n = normal(s.tur, v)
                if n is None:
                    raise ValueError("değer bu sütunun türüne uymuyor")
                k = kova(s.tur, n)
            if k not in arg:
                arg.append(k)
        okunus_deger = " veya ".join(x or "(boş)" for x in arg)
    elif op == "arasinda":
        vals = _degerleri_ayir(deger)
        if len(vals) != 2:
            raise ValueError("arasında koşulu iki değer ister (a|b)")
        a, b = _tek(s.tur, vals[0]), _tek(s.tur, vals[1])
        arg = [min(a, b), max(a, b)]
        okunus_deger = f"{arg[0]} – {arg[1]}"
    else:
        if op in ("gt", "ge", "lt", "le") and s.tur not in ("sayi", "para", "tarih"):
            raise ValueError("bu koşul bu sütun türünde kullanılamaz")
        arg = _tek(s.tur, deger)
    spec = json.dumps([op, s.tur, arg], ensure_ascii=False, separators=(",", ":"))
    okunus = " ".join(p for p in (s.ad, _OP_ADI.get(op0, op0), str(okunus_deger)) if p)
    return Kosul(s, op, spec, ham, okunus, arg if op0 == "termin_gecmis" else None)


def tf_coz(katalog_: Dict[str, Sutun], ham: Sequence[str], ref: Optional[str] = None) -> List[Kosul]:
    """tf parametreleri → Kosul listesi. Katalogda olmayan (yetkisiz ya da bilinmeyen) sütun → ValueError."""
    out = []
    for h in ham or ():
        h = eski_tf_cevir(katalog_, h)
        sutun, op, deger = tf_parcala(h)
        s = katalog_.get(sutun)
        if s is None:
            raise ValueError("bilinmeyen sütun")
        out.append(kosul_kur(s, op, deger, ref, h))
    if len(out) > TF_EN_COK:
        raise ValueError(f"en çok {TF_EN_COK} tablo filtresi")
    return out


def goreli_var(ham: Sequence[str]) -> bool:
    return any(tf_parcala(h)[1] in GORELI for h in ham or ())


# ── Uygulama ───────────────────────────────────────────────────────────────────────────────────────────────────────

def _q(ad: str) -> str:
    if not _SUTUN_RE.fullmatch(ad):
        raise ValueError("geçersiz sütun adı")
    return '"' + ad + '"'


def tf_sql(kosullar: Sequence[Kosul], alias: str = "t", haric: Optional[str] = None) -> Tuple[str, list]:
    """`AND tf_kosul(...)` eki — satır kümesinin sütun adları (`alias."anahtar"`) üzerinde."""
    sql, params = "", []
    for anahtar, grup in gruplu(kosullar).items():
        if anahtar == haric:
            continue
        parca = []
        for k in grup:
            if k.termin_ref is not None:          # Tur 46-D: gecikmiş açık kalem — Süzgeç/Risk ile aynı SQL
                from app.services.analytics.metrikler import termin_gecmis_sql
                parca.append(termin_gecmis_sql(alias))
                params.append(k.termin_ref)
                continue
            ky = f"{alias}.{_q(k.sutun.kur_yok)}" if k.sutun.kur_yok else "NULL"
            parca.append(f"tf_kosul(?, {alias}.{_q(k.anahtar)}, {ky})")
            params.append(k.spec)
        sql += " AND (" + " OR ".join(parca) + ")"
    return sql, params


def gruplu(kosullar: Sequence[Kosul]) -> Dict[str, List[Kosul]]:
    """KAPI kararı (Mesaj 30 sözleşme ek 4): aynı sütunun birden çok koşulu VEYA, farklı sütunlar VE."""
    out: Dict[str, List[Kosul]] = {}
    for k in kosullar:
        out.setdefault(k.anahtar, []).append(k)
    return out


def _termin_gecmis_py(r: dict, ref: str) -> bool:
    """metrikler.termin_gecmis_sql'in Python eşi (bekleyen = icgoru._bekleyen, ACIK_KALEM'in eşi — Tur 47 A)."""
    from app.services.analytics.icgoru import _bekleyen
    v = r.get(TERMIN_SUTUNU)
    try:
        t = date.fromisoformat(str(v).strip()[:10]).isoformat() if v is not None else None
    except ValueError:
        t = None                                  # SQL'de date(geçersiz) = NULL → koşul tutmaz
    return t is not None and t < ref and all(a in r for a in ("stock_entry_date", "delivery_status", "quantity", "received_qty")) and _bekleyen(r)


def satir_uyar(r: dict, kosullar: Sequence[Kosul], haric: Optional[str] = None) -> bool:
    for anahtar, grup in gruplu(kosullar).items():
        if anahtar == haric:
            continue
        if not any(_termin_gecmis_py(r, k.termin_ref) if k.termin_ref is not None else
                   uyar(*_spec(k.spec), r.get(k.anahtar), r.get(k.sutun.kur_yok) if k.sutun.kur_yok else None)
                   for k in grup):
            return False
    return True


def tf_python(rows: Sequence[dict], kosullar: Sequence[Kosul], haric: Optional[str] = None) -> List[dict]:
    if not kosullar:
        return list(rows)
    return [r for r in rows if satir_uyar(r, kosullar, haric)]


def okunus(kosullar: Sequence[Kosul]) -> List[Tuple[str, str, str]]:
    """Excel 'Filtre' sayfası: (sütun adı, koşul, ham tf)."""
    return [(k.sutun.ad, k.okunus, k.ham) for k in kosullar]


# ── Değer listesi + özet ───────────────────────────────────────────────────────────────────────────────────────────

def _ceyrek(xs: List[float], p: float) -> float:
    if len(xs) == 1:
        return xs[0]
    i = (len(xs) - 1) * p
    a = int(i)
    b = min(a + 1, len(xs) - 1)
    return round(xs[a] + (xs[b] - xs[a]) * (i - a), 4)


def deger_listesi(s: Sutun, ciftler: Iterable[Tuple[Any, Any]], ara: Optional[str] = None) -> dict:
    """(değer, kur_yok) çiftlerinden sözleşme biçimi. En sık önce, ≤200; sayı/para için aralık bilgisi."""
    sayac: Dict[str, int] = {}
    bos = kur_yok = 0
    sayilar: List[float] = []
    for v, ky in ciftler:
        if s.tur == "para" and ky:
            kur_yok += 1
            continue
        n = normal(s.tur, v)
        if n is None:
            bos += 1
            continue
        if s.tur in ("sayi", "para"):
            sayilar.append(n)
        k = kova(s.tur, n)
        sayac[k] = sayac.get(k, 0) + 1
    etiket = dict(s.etiketler or ()) if s.etiketler else (EVET_HAYIR_AD if s.tur == "evet_hayir" else {})
    ka = katla(ara) if ara else ""
    liste = [(k, n) for k, n in sayac.items() if not ka or ka in katla(k) or ka in katla(etiket.get(k, ""))]
    liste.sort(key=lambda t: (-t[1], t[0]))
    out = {"degerler": [{"deger": k, **({"ad": etiket[k]} if k in etiket else {}), "sayi": n}
                        for k, n in liste[:DEGER_EN_COK]],
           "bos": bos, "toplam_farkli": len(liste), "kesik": len(liste) > DEGER_EN_COK}
    if s.tur in ("sayi", "para"):
        xs = sorted(sayilar)
        out.update({"min": xs[0] if xs else None, "max": xs[-1] if xs else None,
                    "ceyrekler": [_ceyrek(xs, p) for p in (0.25, 0.5, 0.75)] if xs else [],
                    "esikler": list(ESIKLER), "esik_ustu": [sum(1 for x in xs if x >= e) for e in ESIKLER]})
    if s.tur == "para":
        out["kur_yok"] = kur_yok
    return out


def tablo_ozet(satir: int, toplam_satir: int, toplam: Optional[Tuple[Optional[float], int, int]],
               kural_ek: str = "") -> dict:
    """tablo_ozet {satir, toplam_satir, toplam_try|null, kural, n}. `toplam`: (TL toplamı, toplama giren satır,
    kur yok satır) ya da None (tabloda TL tutarı yok)."""
    if toplam is None:      # Tur 90-B: TL tutarı olmayan tabloda "kaç kayıttan" yok — None (eskiden 0: "0 kayıttan")
        tl, n, ky = None, None, 0
        kural = "satır = tablo filtresi uygulanmış; toplam satır = süzgeçteki tümü; bu tabloda TL tutarı yok"
    else:
        tl, n, ky = toplam
        kural = ("satır = tablo filtresi uygulanmış; toplam satır = süzgeçteki tümü; toplam = filtreli satırların TL "
                 f"karşılığı (kur çevrimli); kuru olmayan {ky} satır toplama girmedi")
    return {"satir": satir, "toplam_satir": toplam_satir,
            "toplam_try": None if tl is None or n == 0 else round(tl, 2),
            "kural": kural + (("; " + kural_ek) if kural_ek else ""), "n": n}


def para_toplami(ciftler: Iterable[Tuple[Any, Any]]) -> Tuple[Optional[float], int, int]:
    tl, n, ky = 0.0, 0, 0
    for v, k in ciftler:
        if k:
            ky += 1
            continue
        x = _sayi(v)
        if x is not None:
            tl += x
            n += 1
    return (tl if n else None), n, ky


def sutun_listesi(katalog_: Dict[str, Sutun], ham: Optional[str]) -> Optional[List[Sutun]]:
    """Excel `sutunlar=a,b,c` → Sutun listesi (sıra korunur). Bilinmeyen/yetkisiz → ValueError."""
    if ham is None or not ham.strip():
        return None
    out: List[Sutun] = []
    for a in ham.split(","):
        a = a.strip()
        if not a:
            continue
        if a not in katalog_:
            raise ValueError("bilinmeyen sütun")
        if all(x.anahtar != a for x in out):
            out.append(katalog_[a])
    if not out or len(out) > 300:
        raise ValueError("sütun listesi geçersiz")
    return out


def excel_turu(s: Sutun) -> str:
    return {"sayi": "auto", "para": "money", "tarih": "date"}.get(s.tur, "text")


def excel_degeri(s: Sutun, r: dict):
    v = r.get(s.anahtar)
    if s.tur == "para" and s.kur_yok and r.get(s.kur_yok):
        return KUR_YOK if v is None else v
    if s.etiketler and v is not None:
        return dict(s.etiketler).get(str(v), v)
    if s.tur == "evet_hayir" and v is not None:
        n = normal(s.tur, v)
        return EVET_HAYIR_AD.get(n, v) if n is not None else None
    if isinstance(v, (list, dict)):
        return json.dumps(v, ensure_ascii=False)
    return v


# Başkasının görünümü (paylaşılan / profil varsayılanı) OKUYANA dönerken — DENETIM-A B1: ayıklama DEĞER başına.
#   in / nin / esit (+ sayı/tarih esit_degil): okuyanın kapsamında görünmeyen DEĞER çıkar (görünür değer kalmazsa koşul
#     düşer); (boş) ve (kur yok) kovası veri değeri değildir, kalır.
#   metin/durum icerir / baslar / esit_degil: serbest metin — doğrulanamaz, METİN olarak dönmez: koşul düşer.
#   bos / dolu / göreli tarih: değer taşımaz, kalır. gt/ge/lt/le/arasinda: kullanıcının eşiği (veri değeri değil), kalır.
#   Katalogda olmayan sütun (okuyanın görmediği serbest alan): koşul düşer.
# `dusen` = çıkan değer + düşen koşul sayısı (neyin düştüğü sızmaz).
DEGER_DENETIMLI = ("in", "nin", "esit", "esit_degil")
_SERBEST_METIN = ("icerir", "baslar", "esit_degil")


def esit_anahtari(tur: str, n):
    """`esit`/`esit_degil` karşılaştırmasının anahtarı (uyar() ile aynı: metin katlanır, diğerleri normal değer)."""
    return katla(n) if tur in ("metin", "durum") else n


def deger_gerekir(kat: Dict[str, Sutun], ham: str) -> Optional[str]:
    """Bu koşul okuyanın görünür değer kümesini ister mi → sütun anahtarı (yoksa None)."""
    try:
        sutun, op, _ = tf_parcala(ham)
    except ValueError:
        return None
    s = kat.get(sutun)
    if s is None or op not in DEGER_DENETIMLI or (s.tur in ("metin", "durum") and op in _SERBEST_METIN):
        return None
    return sutun


def gorunum_tf_ayikla(kat: Dict[str, Sutun], kosul_ham: Sequence[str], gorunur) -> Tuple[List[str], int]:
    """`kat`: OKUYANIN kataloğu. `gorunur(anahtar) -> (kova kümesi, esit anahtarı kümesi)`: okuyanın kapsamındaki
    değerler. Dönüş (kalan tf, düşen sayısı)."""
    out: List[str] = []
    dusen = 0
    for h in kosul_ham:
        h = eski_tf_cevir(kat, h) if isinstance(h, str) else h
        try:
            sutun, op, deger = tf_parcala(h)
            s = kat.get(sutun)
            if s is None:
                raise ValueError("bilinmeyen sütun")
            kosul_kur(s, op, deger, None, h)               # tür/op/değer doğrulaması (geçersiz → düşer)
        except ValueError:
            dusen += 1
            continue
        if s.tur in ("metin", "durum") and op in _SERBEST_METIN:
            dusen += 1
            continue
        if op not in DEGER_DENETIMLI:
            out.append(h)
            continue
        kovalar, esitler = gorunur(sutun)
        if s.kapali and s.etiketler:
            # Tur 62-A6 EK: kapalı kod kümesi veriden gelmez (sabit sözlük) → kodun görünürlüğü kapsam bilgisi taşımaz;
            # eski tf'nin çevirisi (0 → basarisiz|tamamlanmadi) veride olmayan kod yüzünden "düştü" sayılmaz
            kovalar = set(kovalar) | {kova(s.tur, normal(s.tur, k)) for k, _ad in s.etiketler}
            esitler = set(esitler) | {esit_anahtari(s.tur, _tek(s.tur, k)) for k, _ad in s.etiketler}
        if op in ("in", "nin"):
            kalan = []
            for v in _degerleri_ayir(deger):
                v = bosluk_kirp(v)
                if not v or (s.tur == "para" and v == KUR_YOK) or kova(s.tur, normal(s.tur, v)) in kovalar:
                    kalan.append(v)
                else:
                    dusen += 1
            if kalan:
                out.append(f"{sutun}:{op}:" + "|".join(deger_kacir(v) for v in kalan))
            continue
        if esit_anahtari(s.tur, _tek(s.tur, deger)) in esitler:
            out.append(h)
        else:
            dusen += 1
    return out, dusen


def gorunur_degerler(kat: Dict[str, Sutun], anahtar: str, degerler: Iterable[Any]) -> Tuple[set, set]:
    """Sütunun ham değerlerinden (kova kümesi, esit anahtarı kümesi) — gorunum_tf_ayikla'nın `gorunur` biçimi."""
    s = kat[anahtar]
    kovalar, esitler = set(), set()
    for v in degerler:
        n = normal(s.tur, v)
        if n is None:
            continue
        kovalar.add(kova(s.tur, n))
        esitler.add(esit_anahtari(s.tur, n))
    return kovalar, esitler


__all__ = ["TABLOLAR", "YONETICI_TABLOLARI", "TABLO_EKRANI", "Sutun", "Kosul", "katalog", "katalog_sozluk", "katalog_json", "tf_coz",
           "tf_sql", "tf_python", "tf_kosul", "uyar", "deger_listesi", "tablo_ozet", "para_toplami", "serbest_ifadesi",
           "serbest_alanlar", "sutun_listesi", "okunus", "deger_kacir", "replace"]


# ── Uç yardımcıları ────────────────────────────────────────────────────────────────────────────────────────────────

def istek_kosullari(conn, tablo: str, tf: Optional[Sequence[str]], company_id=None,
                    sutunlar: Optional[str] = None) -> Tuple[Dict[str, Sutun], List[Kosul]]:
    """Uçların ortak girişi: katalog (isteğin kapsamıyla) + çözülmüş koşullar. Hatalı → 400 (değer yazılmaz)."""
    from fastapi import HTTPException
    from app.services.analytics import metrikler as M
    # uç fonksiyonu Python'dan doğrudan çağrılırsa (hazır raporlar) varsayılan Query nesnesi gelir → filtre yok
    tf = tf if isinstance(tf, (list, tuple)) else None
    sutunlar = sutunlar if isinstance(sutunlar, str) else None
    try:
        tf_sozdizimi(list(tf or []))
        kat = katalog_sozluk(conn, tablo, kullanilan(tf or [], sutunlar))
        if not goreli_var(tf or []):
            ref = None
        elif tablo in BUGUNE_GORE:
            ref = date.today().isoformat()
        else:
            ref = M.ref_date_firma(conn, company_id)
        return kat, tf_coz(kat, list(tf or []), ref)
    except ValueError as e:
        raise HTTPException(400, f"Tablo filtresi geçersiz: {e}")


def excel_sutunlari(kat: Dict[str, Sutun], sutunlar: Optional[str]) -> Optional[List[Sutun]]:
    from fastapi import HTTPException
    if not isinstance(sutunlar, str):
        return None
    try:
        return sutun_listesi(kat, sutunlar)
    except ValueError as e:
        raise HTTPException(400, f"Sütun listesi geçersiz: {e}")


def ozet_sorgusu(kaynak: str, tablo: str, kat: Dict[str, Sutun], alias: str = "t") -> str:
    """`kaynak` satır kümesi (FROM ifadesi, ör. "k" ya da "(SELECT …) t") üzerinde: n, tl, tn (toplama giren), ky."""
    ts = TOPLAM_SUTUNU.get(tablo)
    s = kat.get(ts) if ts else None
    if s is None:
        return f"SELECT COUNT(*) AS n, NULL AS tl, 0 AS tn, 0 AS ky FROM {kaynak}"
    v = f"{alias}.{_q(s.anahtar)}"
    ky = f"COALESCE({alias}.{_q(s.kur_yok)}, 0)" if s.kur_yok else "0"
    return f"SELECT {_ozet_ifadeleri(v, ky, '', '')} FROM {kaynak}"


def _ozet_ifadeleri(v: str, ky: str, over: str, onek: str) -> str:
    """tablo_ozet'in TEK formülü: n, tl (kursuz satır hariç TL toplamı), tn (toplama giren), ky (kursuz satır)."""
    return (f"COUNT(*){over} AS {onek}n, SUM(CASE WHEN {ky} = 0 THEN {v} END){over} AS {onek}tl, "
            f"COUNT(CASE WHEN {ky} = 0 AND {v} IS NOT NULL THEN 1 END){over} AS {onek}tn, "
            f"SUM(CASE WHEN {ky} > 0 THEN 1 ELSE 0 END){over} AS {onek}ky")


OZET_PENCERE_ONEK = "oz__"


def ozet_penceresi(tablo: str, kat: Dict[str, Sutun], deger_sql: str, kur_yok_sql: str) -> str:
    """Gruplu liste sorgusunun SELECT'ine eklenen pencere sütunları (`, … OVER () AS oz__n …`): tablo_ozet sayfa
    sorgusunun İÇİNDE, LIMIT'ten önceki tüm küme üzerinden (ikinci tam toplulaştırma yok). `deger_sql`/`kur_yok_sql`:
    satırın tutar ve kur-yok ifadeleri (toplulaştırılmış). Tabloda TL tutarı yoksa yalnız n."""
    if kat.get(TOPLAM_SUTUNU.get(tablo) or "") is None:
        return f", COUNT(*) OVER () AS {OZET_PENCERE_ONEK}n"
    return ", " + _ozet_ifadeleri(f"({deger_sql})", f"COALESCE(({kur_yok_sql}), 0)", " OVER ()", OZET_PENCERE_ONEK)


def ozet_penceresinden(rows: List[dict]) -> Optional[dict]:
    """Sayfa satırlarından pencere değerlerini ayırır (satırlardan siler). Sayfa boşsa None (ayrı sorgu gerekir)."""
    if not rows:
        return None
    r0 = rows[0]
    oz = {k: r0.get(OZET_PENCERE_ONEK + k) for k in ("n", "tl", "tn", "ky")}
    for r in rows:
        for k in [k for k in r if k.startswith(OZET_PENCERE_ONEK)]:
            del r[k]
    return oz


def ozet_satirdan(r, toplam_satir: int, tablo: str, kural_ek: str = "") -> dict:
    if TOPLAM_SUTUNU.get(tablo) is None:
        return tablo_ozet(r["n"], toplam_satir, None, kural_ek)
    return tablo_ozet(r["n"], toplam_satir, (r["tl"], r["tn"] or 0, r["ky"] or 0), kural_ek)


def ozet_python(rows: Sequence[dict], toplam_satir: int, tablo: str, kat: Dict[str, Sutun],
                kural_ek: str = "") -> dict:
    ts = TOPLAM_SUTUNU.get(tablo)
    s = kat.get(ts) if ts else None
    if s is None:
        return tablo_ozet(len(rows), toplam_satir, None, kural_ek)
    return tablo_ozet(len(rows), toplam_satir,
                      para_toplami((r.get(s.anahtar), r.get(s.kur_yok) if s.kur_yok else None) for r in rows),
                      kural_ek)


def siralama_coz(kat: Dict[str, Sutun], siralama: Optional[str], sort_by=None, sort_dir=None):
    """KAPI kararı (sözleşme ek 2): `siralama=<anahtar>:asc|desc` → (sort_by, sort_dir). Verilmezse eski parametreler.
    Sıralanmayan / bilinmeyen sütun → 400."""
    if not isinstance(siralama, str) or not siralama:
        return sort_by, sort_dir
    from fastapi import HTTPException
    m = re.fullmatch(r"((?:alan:)?[a-z0-9_]{1,64})(?::(asc|desc))?", siralama)
    if not m or not siralanir_mi(kat, m.group(1)):
        raise HTTPException(400, "siralama sıralanır bir tablo sütunu olmalı (sütun:asc|desc)")
    return m.group(1), m.group(2) or "desc"


def siralanir_mi(kat: Dict[str, Sutun], anahtar: Optional[str]) -> bool:
    s = kat.get(anahtar or "")
    return bool(s and s.siralanir)


def python_sirala(rows: Sequence[dict], kat: Dict[str, Sutun], anahtar: Optional[str],
                  yon: Optional[str]) -> List[dict]:
    """Python'da tutulan tabloyu katalog sütununa göre sıralar (değer `normal` ile — süzmeyle aynı okuma; metin Türkçe
    katlanır). Boş değer yönden bağımsız EN SONDA; eşitlikte gelen sıra korunur (kararlı). Bilinmeyen sütun → aynen."""
    s = kat.get(anahtar or "")
    if s is None:
        return list(rows)
    dolu, bos = [], []
    for r in rows:
        v = normal(s.tur, r.get(s.anahtar))
        (bos if v is None else dolu).append((katla(v) if isinstance(v, str) else v, r))
    dolu.sort(key=lambda x: x[0], reverse=(yon or "desc") == "desc")
    return [r for _, r in dolu] + [r for _, r in bos]


def filtre_sayfasi(kosullar: Sequence[Kosul]):
    """Excel 'Filtre' sayfası (ad, sütunlar, satırlar) — _build extra_sheets biçimi."""
    cols = [("Sütun", "text", 28), ("Koşul", "text", 60), ("Parametre (tf)", "text", 60)]
    rows = okunus(kosullar) or [("(tablo filtresi yok)", "tüm satırlar", "")]
    return ("Filtre", cols, rows)


def dayanak_ozeti(kosullar: Sequence[Kosul]) -> Dict[str, str]:
    return {f"tablo filtresi: {k.sutun.ad}": k.okunus for k in kosullar}
