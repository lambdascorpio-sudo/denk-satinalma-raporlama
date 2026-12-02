"""Yetki profilleri (Tur 32-A · Mesaj 22 sunucu yarısı) — TEK DOĞRULUK KAYNAĞI.

Kullanıcıya TEK profil (`users.profile_id`). Profil üç şeyi taşır:
  1) Veri kapsamı: firma (`tum_firmalar` + access_profile_companies) ve değer kuralları (access_profile_rules —
     user_field_rules ile AYNI anlam: alan başına değerler VEYA, alanlar VE; sipariş tipi = `evrak_tipi` alanı,
     sütunu purchase_orders.order_type). Kapsam MEVCUT mekanizmaya verilir (auth.firma_kapsami → database._IZINLI /
     _SUTUN gölge görünümler + po_filter) — ikinci süzme yolu YOK.
  2) Ekranlar: access_profile_screens(screen_key, enabled) — katalog (EKRANLAR) + özel anahtarlar (OZEL_ANAHTARLAR).
     Satırı olmayan anahtar KAPALI (katalog büyüyünce eski profil kendiliğinden genişlemez). İstisna: bölünen ekran
     (DEVRALAN_EKRANLAR) satırı yoksa kaynak ekranın değerini alır — genişleme değil, var olan yetkinin aynısı.
  3) Yönetici mi: yalnız yerleşik Yönetici profili (`builtin='yonetici'`); users.role bununla EŞ tutulur
     (Yönetici ⇔ 'admin'), require_admin rolü okur.

`builtin` değerleri: 'yonetici' | 'izleyici' (yerleşik, düzenlenmez/silinmez, kopyalanır) · 'ozel' (tek kullanıcıya
özel kapsam: Mesaj 22 "Özel kapsam"; kullanıcı ayrılınca silinir; "Profil olarak kaydet" ile adlı profile döner) ·
NULL (adlı profil).

Firma kümesinde `tum_firmalar=0` + satır yok = HİÇBİR firma (fail-closed). "Satır yoksa tüm firmalar" kuralı
KULLANILMAZ: geri dönüşte kimliği kayan firmanın satırı silinince (backup) yetki sessizce TÜM firmalara genişlerdi.
"""
import hashlib
import json
import logging
import os
from datetime import datetime
from typing import Any, Dict, FrozenSet, List, Optional, Tuple

_log = logging.getLogger("denk.yetki")

# ── Ekran kataloğu (Mesaj 22: 12 ekran + Diğer) ──────────────────────────────────────────────────────────────────────
# (anahtar, ad, grup). Yeni ekran eklenince buraya + ESLEME'ye girer; eski profillerde KAPALI başlar
# (var olan ekrandan BÖLÜNEN ekran hariç: DEVRALAN_EKRANLAR).
EKRANLAR: Tuple[Tuple[str, str, str], ...] = (
    ("ozet", "Özet", "İzle"), ("bulgular", "Bulgular", "İzle"), ("risk", "Risk", "İzle"),
    ("siparisler", "Siparişler", "Kayıtlar"),
    # Tur 47-L (karar 2026-10-12: "bazı izleyicilere gözükmemesini istiyorum"): Açık siparişler kendi anahtarıyla;
    # profil düzenleyicisinde Siparişler'in hemen altında. Eski profilde değeri Siparişler'den devralınır (DEVRALAN_EKRANLAR)
    ("acik_siparisler", "Açık siparişler", "Kayıtlar"),
    # Tur 47-O (KAPI kararı; karar 2026-10-12 "tüm sayfalar kullanıcı bazlı" Mesaj 30 karar 12'yi ezer): Talepler kendi
    # anahtarıyla; düzenleyicide Siparişler grubunda. Eski profilde değeri Siparişler'den devralınır (DEVRALAN_EKRANLAR)
    ("talepler", "Talepler", "Kayıtlar"),
    ("tedarikciler", "Tedarikçiler", "Kayıtlar"),
    ("urunler", "Ürünler", "Kayıtlar"), ("teklifler", "Teklifler", "Kayıtlar"),
    ("analizler", "Analizler", "Analiz"), ("ekip", "Ekip", "Analiz"), ("raporlar", "Raporlar", "Analiz"),
    ("iceri_aktar", "İçeri aktar", "Yönetim"),
    # Tur 53-P6 (kullanıcı S1=B): Kod sözlüğü · Birim eşleme · Kişi eşleme · Kategoriler — yönetici dışına verilebilir
    ("tanimlar", "Tanımlar", "Yönetim"),
    ("ayarlar", "Ayarlar", "Yönetim"),
    # Tur 36-E (Mesaj 26): ekibin davranışını ölçen yönetici KPI'ları — yalnız Yönetici ve ekranı açılan profil görür
    ("yonetici", "Yönetici Göstergeleri", "Yönetim"),
)
# Tur 47-L: sonradan bölünen ekran → kaynağı. Profilde yeni anahtarın SATIRI HİÇ YOKSA (bölünmeden önce kaydedilmiş
# profil) değeri kaynak ekranın değeridir — bugün açık olan kapanmaz, kapalı olan açılmaz. Satır varsa (profil bir kez
# kaydedildi: ekranlari_yaz her anahtara 0/1 yazar) satır geçerlidir. Şema/veri yazımı yok; yalnız okumada uygulanır.
DEVRALAN_EKRANLAR: Dict[str, str] = {"acik_siparisler": "siparisler", "talepler": "siparisler"}  # 47-O: talepler
# (anahtar, ad, bağlı ekran | None). Bağlı ekran kapalıyken özel anahtar da kapalıdır (Ekip kapalı → kişi kapalı).
OZEL_ANAHTARLAR: Tuple[Tuple[str, str, Optional[str]], ...] = (
    ("ekip.kisi", "Kişi bazlı veriyi görebilir", "ekip"),
    ("export.excel", "Excel'e aktarma", None),
    # Tur 50-C (karar 2026-10-13): rapor yazma izinleri — düzenleyicide "Diğer" grubunda Excel'in yanında
    ("rapor.paylas", "Paylaşabilir", None),
    ("rapor.zamanla", "Zamanlayabilir", None),
    ("rapor.kur", "Rapor kurabilir", None),
    # Tur 53-P5 (Mesaj 38 §9): kapalıysa SUNUCU satınalmacı adını hiçbir yanıtta göndermez (alan hiç yok, "gizli" notu
    # yok). Bağlı ekran yok: Ekip'ten bağımsız (İzleyici adı görür; Ekip kişi verisi ayrıca `ekip.kisi` ister)
    ("kisi.satinalmaci_adi", "Satınalmacı adlarını görür", None),
)
# Özel anahtarın tek satırlık açıklaması (GET /api/auth/ekranlar `ozel_anahtarlar[].aciklama`; düzenleyici ipucu)
OZEL_ACIKLAMA: Dict[str, str] = {
    "rapor.paylas": "Raporu kişi ve rollerle paylaşır",
    "rapor.zamanla": "Raporu düzenli gönderime bağlar, şimdi gönderir",
    "rapor.kur": "Oluşturucuyla yeni rapor kurar, kaydeder, kopyalar, düzenler",
    "kisi.satinalmaci_adi": "Kapalıysa satınalmacı adı hiçbir listede, raporda ve Excel'de yer almaz",
}
# Tur 50-C: GERİYE UYUM — profilde SATIRI HİÇ OLMAYAN bu anahtarlar AÇIK sayılır (izin eklenmeden önce kaydedilmiş profil
# bugünkü davranışını korur). "Satırı olmayan anahtar KAPALI" kuralının tek istisnası; satır varsa (profil bir kez bu
# sürümle kaydedildi: ekranlari_yaz her anahtara 0/1 yazar) satır geçerlidir. Şema/veri yazımı yok; yalnız okumada.
VARSAYILAN_ACIK_OZEL = frozenset({"rapor.paylas", "rapor.zamanla", "rapor.kur",
                                  "kisi.satinalmaci_adi"})   # Tur 53-P5: satırı yok = bugünkü davranış (ad görünür)
# Tur 53-P5: satınalmacı adı anahtarı. Kapalı profilde gölge görünüm (database) adı NULL'lar, uçlar alanı yanıttan çıkarır
SATINALMACI_ADI = "kisi.satinalmaci_adi"


# Tur 53-P6 (kullanıcı S2=B): rolde "Siparişler: tümü / yalnız kendi". Saklama: access_profile_screens'te bu anahtarın
# satırı (enabled=1 = yalnız kendi; satır yok = TÜMÜ = bugünkü davranış). Şema yok. İzin kümesine (TUM_ANAHTARLAR /
# `acik`) GİRMEZ: kısıtlayan bir ayardır — Yönetici'nin TUM_ANAHTARLAR'ı onu "almamalı", kesişim (onun gözüyle)
# izinler gibi kesiştirip DÜŞÜRMEMELİ, jenerik izin kutusu olarak çizilmemeli. "Kendi" = kullanıcıya bağlı ERP
# satınalmacı adları (users.satinalmaci_adlari); uygulama sunucuda gölge görünümle (database.siparis_kapsami_ayarla)
SIPARIS_KENDI = "kapsam.siparis_kendi"
SIPARIS_KAPSAMLARI = ("tumu", "kendi")
ERP_ADI_BAGLI_DEGIL = ("ERP satınalmacı adı bağlı değil — rolünüz yalnız kendi siparişlerinizi gösterir; "
                       "yöneticiniz Kullanıcılar ekranında ERP satınalmacı adınızı bağlamalı")


def satinalmaci_gorur(acik) -> bool:
    """Etkin yetkinin açık anahtar kümesi satınalmacı adını içeriyor mu (Yönetici: TUM_ANAHTARLAR → her zaman)."""
    return SATINALMACI_ADI in acik
# Uç kapısı reddinde gövde `detail`i: eksik koşul grubu YALNIZ bu izinlerden oluşuyorsa "ekran kapalı" yerine izin nedeni
IZIN_NEDENI: Dict[str, str] = {
    "rapor.paylas": "Rolünüz paylaşmaya izin vermiyor",
    "rapor.zamanla": "Rolünüz zamanlamaya izin vermiyor",
    "rapor.kur": "Rolünüz rapor kurmaya izin vermiyor",
}
EKRAN_ANAHTARLARI = tuple(k for k, _a, _g in EKRANLAR)
OZEL_ANAHTAR_KUMESI = tuple(k for k, _a, _b in OZEL_ANAHTARLAR)
TUM_ANAHTARLAR = EKRAN_ANAHTARLARI + OZEL_ANAHTAR_KUMESI
# Uçları require_admin olan ekranlar: Yönetici dışında açılamaz (profil ne derse desin)
# Tur 53-P6 (kullanıcı S1=B): `iceri_aktar` artık verilebilir (YONETIM_DEVREDILIR); Ayarlar'ın geri kalanı yönetici
YALNIZ_YONETICI = frozenset({"ayarlar"})
# Tur 53-P6: yönetici dışına VERİLEBİLEN yönetim izinleri. Satırı yok = KAPALI (VARSAYILAN_ACIK_OZEL'de DEĞİL: bugünkü
# roller değişmez); İzleyici şablonu almaz (VERI_EKRANLARI dışı). Etkin olması TAM VERİ KAPSAMI ister (tam_kapsam):
# içe aktarma ve tanımlar TÜM firmaların ortak verisini yazar — firma/kural/"kendi" kapsamlı ya da satınalmacı adını
# görmeyen rolde açık işaretli olsa da kapalı sayılır (profil düzenleyici 400 verir; okumada da düşer — fail-closed)
YONETIM_DEVREDILIR = frozenset({"iceri_aktar", "tanimlar"})
TAM_KAPSAM_GEREKLI = ("İçeri aktar ve Tanımlar yalnız tüm veri kapsamlı rolde açılır (tüm firmalar, veri kuralı yok, "
                      "siparişler: tümü, satınalmacı adlarını görür)")
# Varsayılan GİZLİ ekranlar (Tur 36-E): Yönetici dışındaki HİÇBİR profilde varsayılan açık değildir (İzleyici, yeni
# kullanıcı, göç) ve kapalı olduğu oturumun ekran kataloğunda (menü / profil kataloğu) hiç yer almaz. Yönetici profili
# başka bir profile açabilir (YALNIZ_YONETICI'den farkı bu).
GIZLI_EKRANLAR = frozenset({"yonetici"})
# Veri ekranları (Ayarlar / İçeri aktar / gizli ekranlar dışı): izleyicinin göç öncesi ekranları
VERI_EKRANLARI = tuple(k for k in EKRAN_ANAHTARLARI
                       if k not in YALNIZ_YONETICI and k not in YONETIM_DEVREDILIR and k not in GIZLI_EKRANLAR)
# Kayıt çekmecesi açan ekranlar (Tur 32-C, web/src taraması): sipariş / tedarikçi / ürün / kalem / firma / karşılaştır
# çekmeceleri birbirine bağlı tek zincirdir (sipariş → tedarikçi/kalem/firma, kalem → ürün …) ve bu ekranların hepsinden
# açılır — Ekip de (kişi çekmecesi › İşler › sipariş). Raporlar çekmece açmaz. Çekmecenin DETAY uçları bu kümeye bağlıdır;
# toplam/liste uçları (KPI, trend, risk, uyum, karne listesi) kendi ekranlarına.
# Tur 47-L: Açık siparişler sipariş / kalem / tedarikçi çekmecesi açar (AcikSiparislerPage) → zincire girer.
# Tur 47-O: Talepler talep çekmecesi açar (TaleplerPage) → talep › sipariş/kalem zinciri.
CEKMECE_EKRANLARI = ("ozet", "bulgular", "risk", "siparisler", "acik_siparisler", "talepler", "tedarikciler", "urunler",
                     "teklifler", "analizler", "ekip")
# Göç öncesi izleyicinin gördüğü ekranlar (Ayarlar ve İçeri aktar yönetici korumalıydı); ekip.kisi ayardan gelir
IZLEYICI_EKRANLARI = frozenset(VERI_EKRANLARI) | {"export.excel"} | VARSAYILAN_ACIK_OZEL   # Tur 50-C: rapor izinleri açık

YONETICI_ADI, IZLEYICI_ADI = "Yönetici", "İzleyici"
OZEL_EK = " için özel"
SIPARIS_TIPI_ALANI = "evrak_tipi"         # filters.STANDART_ALANLAR: "Sipariş tipi" = purchase_orders.order_type

# ── Uç → ekran eşleme (TEK TABLO; detektör: tests/test_t32a_yetki_profilleri.py) ────────────────────────────────────
# Değer: ORTAK (oturum yeter) · YONETICI (uç require_admin taşır) · koşul grupları: her grup (VEYA kümesi) sağlanmalı.
ORTAK, YONETICI = "ortak", "yonetici"
_C = (CEKMECE_EKRANLARI,)                  # kayıt çekmecesi zinciri ucu
_X = ("export.excel",)
_PAYLAS, _ZAMANLA, _KUR = ("rapor.paylas",), ("rapor.zamanla",), ("rapor.kur",)
_OAR = (("ozet", "analizler", "risk"),)


def _e(*ekranlar):
    return (tuple(ekranlar),)


def _x(*ekranlar):
    return (tuple(ekranlar), _X)


def _r(*izin_gruplari):
    """Tur 50-C: Raporlar ekranı VE rapor yazma izni (grup = VEYA kümesi)."""
    return (("raporlar",),) + tuple(izin_gruplari)


ESLEME: Dict[str, object] = {
    # kimlik / profil
    "POST /api/auth/login": ORTAK, "POST /api/auth/change-password": ORTAK, "POST /api/auth/logout": ORTAK,
    "GET /api/auth/me": ORTAK, "GET /api/auth/ekranlar": ORTAK, "POST /api/auth/profil-onizle/cik": ORTAK,
    # Tur 94-C: ilk açılış kurulumu oturumsuz (yalnız yerel istek, tamamsa 409 — kurulum.py) · örnek veri require_admin
    "GET /api/auth/kurulum": ORTAK, "POST /api/auth/kurulum": ORTAK,
    "POST /api/auth/ornek-veri": YONETICI, "DELETE /api/auth/ornek-veri": YONETICI,
    "GET /api/surum": ORTAK,                            # Tur 94-B: sürüm ucu, veri taşımaz
    "GET /api/auth/veri-yetkisi/alanlar": YONETICI,
    "GET /api/auth/users": YONETICI, "POST /api/auth/users": YONETICI,   # Tur 37-C: eski /firmalar ve /veri-yetkisi/onizleme kaldırıldı
    "PUT /api/auth/users/{uid}": YONETICI, "DELETE /api/auth/users/{uid}": YONETICI,
    "PUT /api/auth/users/{uid}/profil": YONETICI, "POST /api/auth/users/{uid}/ozel-kapsam/profil-yap": YONETICI,
    "GET /api/users/satinalmaci-adlari": YONETICI,      # Tur 46-A: kullanıcı düzenleyicisinin ad listesi (require_admin)
    "GET /api/auth/profiller": YONETICI, "POST /api/auth/profiller": YONETICI,
    "GET /api/auth/profiller/{pid}": YONETICI, "PUT /api/auth/profiller/{pid}": YONETICI,
    "DELETE /api/auth/profiller/{pid}": YONETICI, "POST /api/auth/profiller/{pid}/kopyala": YONETICI,
    "POST /api/auth/profiller/kapsam-onizleme": YONETICI, "POST /api/auth/profil-onizle": YONETICI,
    "POST /api/auth/kullanici-onizle": YONETICI,      # Tur 60-B: kişi önizlemesi ("Gözüyle bak" kişiden)
    # siparişler
    # (Tur 32-C: arayüzde çağıranı olmayan uç en dar ekrana — types/list, three-way-match → Siparişler)
    "GET /api/orders/": _e("siparisler", "risk"), "GET /api/orders/types/list": _e("siparisler"),
    "GET /api/orders/items": _e("siparisler"), "GET /api/orders/{order_id}": _C,
    "GET /api/orders/{order_id}/process": _C, "GET /api/orders/{order_id}/teklif-karsilastirma": _C,
    "GET /api/orders/{order_id}/onay-akisi": _C,   # T31D: sipariş çekmecesi › Süreç › Onay akışı
    # T36B: sipariş çekmecesi › Tedarikçi geçmişi (sayfalı) · talep çekmecesi (sipariş/kalem/arama talep no’sundan)
    "GET /api/orders/{order_id}/tedarikci-gecmisi": _C, "GET /api/talepler/{req_id}": _C,
    # Mesaj 30 / Tur 47-O: Talepler listesi + Excel — kendi ekran anahtarı (yalnız TaleplerPage çağırır; web YOL_EKRAN aynı)
    "GET /api/talepler/": _e("talepler"), "GET /api/export/talepler.xlsx": _x("talepler"),
    # Mesaj 30: tablo kataloğu / değer listesi / varsayılan görünüm — Kayıtlar ekranlarından biri; TABLONUN kendi ekranı
    # uçta ayrıca denetlenir (tablo_filtre.TABLO_EKRANI; kapalıysa 404 — yetki = yokluk)
    **{f"GET /api/tablolar/{{tablo}}/{p}": _e("siparisler", "talepler", "tedarikciler", "urunler", "teklifler")
       for p in ("sutunlar", "degerler", "varsayilan-gorunum")},
    "PUT /api/tablolar/{tablo}/profil-varsayilan": YONETICI,
    "GET /api/orders/export/csv": _x("siparisler"), "GET /api/orders/stats/overview": _e("siparisler"),
    # tedarikçiler
    "GET /api/suppliers/": _e("tedarikciler", "risk"), "GET /api/suppliers/{supplier_id}": _C,
    "GET /api/suppliers/{supplier_id}/scorecard": _C, "GET /api/suppliers/{supplier_id}/teklifler": _C,
    "GET /api/suppliers/{supplier_id}/quotes": _C,    # Tur 79-B: çekmece › Teklifler satırları (kardeş `/teklifler` ile aynı sınıf)
    "GET /api/suppliers/{supplier_id}/fiyat-endeksi": _C, "GET /api/suppliers/{supplier_id}/zenginlik": _C,
    "GET /api/suppliers/{supplier_id}/urunler": _C,   # Tur 35-D: çekmece › Ürünler sayfalı (üst uçla aynı sınıf)
    # analitik (Özet / Analizler / Risk). KPI, trend ve karne listesi kabuk süzgecinde / tedarikçi çekmecesinde de
    # istenir; arayüz onları yalnız bu ekranlardan biri açıkken ister (web/src/auth/yetki.tsx UC_EKRANLARI — aynı küme)
    "GET /api/analytics/companies": ORTAK, "GET /api/analytics/tesisler": ORTAK, "GET /api/analytics/kpis": _e("ozet", "analizler"),
    "GET /api/analytics/monthly-trend": _e("ozet", "analizler"),
    "GET /api/analytics/veri-tazeligi": _e("ozet", "acik_siparisler"),   # Tur 74: veri eski şeridi (Özet + Açık siparişler)
    "GET /api/analytics/nakliye": _e("ozet", "analizler"),   # veri girişi: nakliye analizi (Mesaj 29 §2.4)
    "GET /api/analytics/pareto": _e("ozet", "analizler"), "GET /api/analytics/kraljic": _e("ozet", "analizler"),
    "GET /api/analytics/supplier-scorecard": _e("tedarikciler", "analizler"), "GET /api/analytics/supplier-spend": _OAR,
    "GET /api/analytics/sankey": _e("ozet", "analizler"), "GET /api/analytics/lead-time": _OAR,
    "GET /api/analytics/three-way-match/{order_id}": _e("siparisler"),
    "GET /api/analytics/risk": _e("ozet", "risk", "analizler"),     # Risk + Özet kartı + Analizler; kabuk sayacı Risk
    "GET /api/analytics/supplier-segments": _OAR, "GET /api/analytics/payments": _OAR,
    "GET /api/analytics/activity-feed": _OAR, "GET /api/analytics/firm-discipline": _OAR,
    "GET /api/analytics/requestor-activity": _OAR, "GET /api/analytics/approval-process": _OAR,
    "GET /api/analytics/uyum": _e("ozet", "risk", "analizler"), "GET /api/analytics/risky-suppliers": _OAR,
    "GET /api/analytics/lead-time-karne": _OAR, "GET /api/analytics/stock-delay": _OAR,
    "GET /api/analytics/teslim-sozu": _OAR, "GET /api/analytics/parcali-alim": _OAR,   # Tur 42 K1 hazır rapor kaynakları
    "GET /api/analytics/teslim-durumu": _OAR,              # Tur 48-R hazır rapor kaynağı (teslim-sozu ile aynı kapı)
    # Tur 48-S (KAPI, DOGRULAMA-48R B1): ürün + tedarikçi adı döndürür → parcali-alim ile aynı kapı (_OAR); yalnız Raporlar
    # açık profil bu uçtan 403 ve alışkanlık raporlarını görmez (rapor_motoru.BOYUT_EKRANI ilkesi: boyut kendi ekranını ister)
    "GET /api/analytics/siparis-aliskanligi": _OAR,
    "GET /api/analytics/category-spend": _OAR, "GET /api/analytics/product/{product_id}": _C,
    "GET /api/analytics/product/{product_id}/siparisler": _C,   # Tur 35-D: ürün çekmecesi › Siparişler sayfalı
    "GET /api/analytics/breakdown": _OAR,
    # içeri aktar — Tur 53-P6: uçlar require_admin yerine auth.iceri_aktar_yetkisi (rolde `iceri_aktar` + tam kapsam)
    **{f"{m} /api/import{p}": _e("iceri_aktar") for m, p in (
        ("POST", "/preview"), ("DELETE", "/yukleme/{belirtec}"), ("POST", "/apply"), ("POST", "/paste/preview"),
        ("POST", "/paste/apply"), ("POST", "/enrich/preview"), ("POST", "/enrich/apply"), ("GET", "/runs"),
        ("GET", "/runs/{run_id}"), ("GET", "/runs/{run_id}/yeniler"), ("POST", "/runs/{run_id}/yeniden-esle"), ("GET", "/data-types"),
        ("GET", "/template/{data_type}"), ("GET", "/ogrenilen"), ("DELETE", "/ogrenilen/{kayit_id}"),
        ("POST", "/paket"), ("POST", "/paket/{paket}/dosya"), ("GET", "/paket/{paket}"),
        ("DELETE", "/paket/{paket}/dosya/{dosya_id}"), ("DELETE", "/paket/{paket}/kaynak/{kaynak_id}"),
        ("DELETE", "/paket/{paket}"), ("POST", "/paket/{paket}/uygula"), ("GET", "/paket-kayit/{kimlik}"),
        ("POST", "/paket-kayit/{kimlik}/geri-al"))},
    # ayarlar (uçlar require_admin) — sözlük adları sipariş çekmecesinde, "veri sıfırlandı" durumu Özet'te de okunur
    # ayarlar (uçlar require_admin) — sözlük adları sipariş çekmecesinde, "veri sıfırlandı" durumu Özet'te de okunur.
    # Tur 53-P6: Sistem (yayın, denetim) · Hesap kuralları (GET /, PUT /{key}) · Yedekler · veri durumu (tehlikeli
    # işlemler ekranı: yedek, ilk yönetici) · nakliye kuralı YÖNETİCİDE KALIR
    **{f"{m} /api/settings{p}": _e("ayarlar") for m, p in (
        ("GET", "/yayin"), ("PUT", "/yayin"), ("GET", "/denetim"),
        ("GET", "/"), ("PUT", "/{key}"), ("GET", "/veri/durum"), ("GET", "/backups"),
        ("DELETE", "/backups"), ("DELETE", "/backups/{name:path}"), ("POST", "/backups"),
        ("POST", "/backups/{name:path}/restore"),
        ("GET", "/nakliye/oneri"), ("PUT", "/nakliye/kural"), ("POST", "/nakliye/onizle"))},   # veri girişi: nakliye kalemi tanımı (Ayarlar)
    # Tur 53-P6 (S1=B): İçeri aktar izni — kayıtlı eşlemeler (sihirbaz), Veri düzeltme › anahtar çakışması, Yüklemeler ›
    # yalnız SON yüklemeyi geri al (veri/sayim + veri/uygula YALNIZ islem=geri_al; diğer işlemler uçta require_admin)
    **{f"{m} /api/settings{p}": _e("iceri_aktar") for m, p in (
        ("GET", "/templates"), ("POST", "/templates"), ("DELETE", "/templates/{template_id}"),
        ("GET", "/anahtar-cakisma"), ("POST", "/veri/sayim"), ("POST", "/veri/uygula"), ("GET", "/veri/ilerleme"))},
    # Tur 53-P6 (S1=B): Tanımlar izni — Kod sözlüğü yazma, Birim eşleme (Tur 42)
    **{f"{m} /api/settings{p}": _e("tanimlar") for m, p in (
        ("POST", "/sozluk"), ("POST", "/sozluk/sil"),
        ("GET", "/birim-esleme"), ("POST", "/birim-esleme"), ("POST", "/birim-esleme/sil"),
        ("GET", "/tesisler"), ("PUT", "/tesisler/{tesis_id}"))},    # Tur 77: tesis panel adı, firma adıyla aynı kapı
    "GET /api/settings/sozluk": _C, "GET /api/settings/veri/sifirlama": _e("ozet"),
    # Tur 80-A: grup VKN listesi; uç ayrıca require_admin, Tanımlar izniyle devredilmez
    "GET /api/settings/grup-vkn": _e("ayarlar"), "POST /api/settings/grup-vkn": _e("ayarlar"),
    "DELETE /api/settings/grup-vkn/{vkn}": _e("ayarlar"),
    "GET /api/categories/": _e("tanimlar"),  # arayüzde yalnız Ayarlar › Kategoriler okur (32-C) — Tur 53-P6: Tanımlar
    "GET /api/categories/kategorisiz": _e("tanimlar"),   # Tur 53 P0b: Kategoriler › kategorisiz ürünler (sayfalı)
    "GET /api/ayarlar/kurallar": _e("ayarlar"), "GET /api/ayarlar/bekleyen": _e("ayarlar"),   # Tur 53 P0b (Mesaj 38)
    # Tur 63-F (Mesaj 41 H): Ayarlar › Hesap kuralları › Hariç tutma — kalıcı kural listele/ekle/etki/geri al (require_admin)
    "GET /api/ayarlar/haric-tutma": YONETICI, "POST /api/ayarlar/haric-tutma": YONETICI,
    "GET /api/ayarlar/haric-tutma/{kural_id}/etki": YONETICI,
    "POST /api/ayarlar/haric-tutma/{kural_id}/geri-al": YONETICI,
    "POST /api/ayarlar/haric-tutma/onizleme": YONETICI,   # Tur 65-B: Ekle önizlemesi (yazmaz; require_admin)
    **{f"{m} /api/categories{p}": _e("tanimlar") for m, p in (
        ("POST", "/suggest"), ("POST", "/apply"), ("PUT", "/products/{product_id}"),
        ("PUT", "/products"), ("POST", "/"), ("DELETE", "/{category_id}"), ("PUT", "/{category_id}"))},
    # Tur 53-P6 (S1=B): Veri düzeltme İçeri aktar izniyle (uçlar auth.iceri_aktar_yetkisi)
    **{f"{m} /api/veri-duzeltme{p}": _e("iceri_aktar") for m, p in (
        ("GET", "/ozet"), ("GET", "/elle"), ("GET", "/elle/grup"), ("POST", "/elle/karar"), ("POST", "/geri-al"),
        ("GET", "/kayit"), ("GET", "/benzer"), ("POST", "/benzer/onizleme"), ("POST", "/benzer/birlestir"),
        ("POST", "/benzer/ayri"), ("DELETE", "/benzer/ayri/{ayri_id}"))},
    # teklifler
    "GET /api/quotes/comparisons": _e("teklifler"), "GET /api/quotes/savings": _e("teklifler"),
    "GET /api/quotes/comparisons/{key}": _e("teklifler"), "GET /api/quotes/summary": _e("teklifler"),
    "GET /api/quotes/donem-ozeti": _e("teklifler"),   # Tur 41 A dönem özeti (kişi kırılımı uçta ekip.kisi)
    # Excel'e aktarma: ekran VE export.excel
    "GET /api/export/orders.xlsx": _x("siparisler"), "GET /api/export/order-items.xlsx": _x("siparisler"),
    "GET /api/export/suppliers.xlsx": _x("tedarikciler"), "GET /api/export/quotes.xlsx": _x("teklifler"),
    "GET /api/export/savings.xlsx": _x("teklifler"), "GET /api/export/products.xlsx": _x("urunler"),
    "GET /api/export/risk.xlsx": _x("risk"), "GET /api/export/teklif-karsilastirma/{order_id}.xlsx": (CEKMECE_EKRANLARI, _X),
    # Tur 43 T1 ürün teklif geçmişi Excel'i — S43: Teklifler ekran izni (raporlardaki teklif sütunlarıyla aynı)
    "GET /api/export/products/{product_id}/teklifler.xlsx": _x("teklifler"),
    "GET /api/export/uyum.xlsx": _x("risk", "analizler"), "GET /api/export/performans.xlsx": _x("analizler"),
    "GET /api/export/mali-isler.xlsx": _x("analizler"), "GET /api/export/harcama.xlsx": _x("analizler"),
    "GET /api/export/fiyat.xlsx": _x("analizler", "urunler"), "GET /api/export/portfoy.xlsx": _x("analizler"),
    "GET /api/export/kesfet.xlsx": _x("analizler"),
    "GET /api/export/ozet.xlsx": _x("ozet"),   # Tur 52b P2: Özet panosu Excel'i (her kart ayrı sayfa)
    # Tur 60-A: pano Excel'leri (her kart ayrı sayfa) — Nakliye ve Veri kapsamı Analizler altında; Yönetici gizli ekran
    "GET /api/export/nakliye.xlsx": _x("analizler"), "GET /api/export/veri-kapsami.xlsx": _x("analizler"),
    "GET /api/export/yonetici.xlsx": _x("yonetici"),
    # Tur 60-A2: Yönetici › Pazarlık kartı / Kategori paneli Excel'i — ekran uçlarıyla aynı gizli ekran + Excel izni
    "GET /api/export/yonetici/pazarlik/{supplier_id}.xlsx": _x("yonetici"),
    "GET /api/export/yonetici/kategori/{category_id}.xlsx": _x("yonetici"),
    # ortak altyapı (süzgeç, görünüm, kayıtlı liste, yetenek kataloğu)
    # kapsamlı arama (Tur 33-A): uç her profilde açık; SONUÇLAR tür bazında ekran kapısıyla süzülür (services/arama.py)
    "GET /api/ara": ORTAK,
    "GET /api/capabilities": ORTAK, "GET /api/capabilities/katalog": ORTAK,
    "GET /api/filters/fields": ORTAK, "GET /api/filters/values": ORTAK, "GET /api/filters/count": ORTAK,
    "GET /api/views": ORTAK, "POST /api/views": ORTAK, "PUT /api/views/{view_id}": ORTAK,
    "DELETE /api/views/{view_id}": ORTAK,
    "GET /api/listeler/": ORTAK, "POST /api/listeler/": ORTAK, "GET /api/listeler/{liste_id}": ORTAK,
    "DELETE /api/listeler/{liste_id}": ORTAK, "PUT /api/listeler/{liste_id}": ORTAK,
    "POST /api/listeler/{liste_id}/cikar": ORTAK,
    # ürünler
    "GET /api/products/": _e("urunler"), "GET /api/products/{product_id}/fiyat-gecmisi": _C,
    "GET /api/products/{product_id}/teklifler": _e("teklifler"),   # Tur 43 T1 çekmece; S43: Teklifler ekran izni
    # çekmece içgörüleri, karşılaştır (seçim / kayıtlı liste — kabuktan da açılır), toplu analiz (Analizler)
    **{f"GET /api/icgoru{p}": _C for p in (
        "/kalem/{item_id}", "/siparis/{order_id}", "/urun/{product_id}", "/tedarikci/{supplier_id}",
        "/firma/{company_id}", "/kalem/{item_id}/fiyat-dagilimi", "/firma/{company_id}/profil")},
    **{f"GET /api/karsilastir/{p}": _C for p in ("urun", "tedarikci", "kalem", "teklif")},
    "GET /api/karsilastir/tesis": _e("analizler"), "GET /api/karsilastir/tesis.xlsx": _x("analizler"),
    "GET /api/secim/analiz": _e("analizler"),
    # analizler ekranları
    "GET /api/analiz/fiyat": _e("analizler", "urunler"), "GET /api/analiz/portfoy": _e("analizler"),
    "GET /api/analiz/nakit": _e("analizler"), "GET /api/analiz/risk-turleri": _e("risk"),
    "GET /api/analiz/ozet-ek": _e("ozet", "analizler"), "GET /api/analiz/gecikmis-kalem": _e("risk"),
    "GET /api/analiz/firma-gostergeleri": _e("ozet", "analizler"),
    # Tur 47-F (Mesaj 36) / 47-L: Açık siparişler kendi ekran anahtarıyla açılır (web YOL_EKRAN aynı)
    "GET /api/acik-siparisler/": _e("acik_siparisler"), "GET /api/acik-siparisler/liste": _e("acik_siparisler"),
    "GET /api/acik-siparisler/excel": _x("acik_siparisler"),
    "GET /api/acik-siparisler/kirilim": _e("acik_siparisler"),   # Tur 48-R hazır rapor kaynağı (kuyruk kırılımı)
    # Tur 48-E: sayfanın kendi kalem kataloğu / değer listesi (satır kümesi yalnız kuyruğun kalemleri — Siparişler'e bağlı
    # /api/tablolar/kalemler/* yerine; o uçların eşlemesi DEĞİŞMEDİ)
    "GET /api/acik-siparisler/tablo/sutunlar": _e("acik_siparisler"),
    "GET /api/acik-siparisler/tablo/degerler": _e("acik_siparisler"),
    # raporlar
    "GET /api/raporlar/katalog": _e("raporlar"), "GET /api/raporlar/calistir": _e("raporlar"),
    "GET /api/raporlar/excel": _x("raporlar"), "GET /api/raporlar": _e("raporlar"),
    # Tur 50-C: kaydet / kopyala (Benzerini kur, Kopyasını kaydet) / düzenle = rapor.kur. Oluşturucunun serbest tanım
    # çalıştırması (calistir/excel `tanim`, rapor_id YOK) da rapor.kur ister — uçta (routers.raporlar._kur_kapisi); kayıtlı
    # raporu AÇMAK (rapor_id) okumadır, açık kalır. Silme (yalnız kendi raporu) izin istemez.
    "POST /api/raporlar": _r(_KUR), "PUT /api/raporlar/{rapor_id}": _r(_KUR),
    "DELETE /api/raporlar/{rapor_id}": _e("raporlar"),
    # Mesaj 28 (Raporlar 1/3): hazır rapor çalıştırma + Excel. Raporun KAYNAK uçlarının ekran koşulu ve gerekli izni
    # (ekip.kisi, yonetici) uçta ayrıca denetlenir (hazir_raporlar.kapi) — burada yalnız Raporlar ekranı.
    "GET /api/raporlar/hazir/{hazir_id}": _e("raporlar"), "GET /api/raporlar/hazir/{hazir_id}.xlsx": _x("raporlar"),
    # Tur 63-F (Mesaj 41): rapordan satır çıkarma. Ekran kapısı Raporlar; YAZMA yetkisi uçta (routers.raporlar.
    # _cikarma_engeli): yönetici her raporda · rapor.kur + sahibi kendi raporunda · rapor.kur yoksa 403 + neden. Not
    # gizle/göster sahip ya da yönetici. Kalıcı kural (kapsam=kural) yalnız yönetici — uçta.
    "POST /api/raporlar/{rapor_id}/haric/onizleme": _e("raporlar"), "POST /api/raporlar/{rapor_id}/haric": _e("raporlar"),
    "POST /api/raporlar/{rapor_id}/haric/{haric_id}/geri-al": _e("raporlar"),
    "PUT /api/raporlar/{rapor_id}/haric/not": _e("raporlar"),
    "POST /api/raporlar/hazir/{hazir_id}/haric/onizleme": _e("raporlar"),
    "POST /api/raporlar/hazir/{hazir_id}/haric": _e("raporlar"),
    # Raporlar 3/3: paylaşım · alıcı gözüyle · zamanlama · Gelen raporlar (sahiplik/yetki kesişimi uçta — rapor_paylasim)
    # Tur 50-C: alıcı listesi yalnız paylaşan/zamanlayan oturuma (Paylaş ve Zamanla pencereleri çağırır). Tur 60-B
    # (DOGRULAMA-50 Ş2): alıcı satırı / "onun gözüyle" de aynı kapıda (önce yalnız Raporlar ekranıydı)
    "GET /api/raporlar/alicilar": _r(_PAYLAS + _ZAMANLA), "GET /api/raporlar/alici-gorunumu": _r(_PAYLAS + _ZAMANLA),
    "GET /api/raporlar/{rapor_id}/paylasim": _e("raporlar"), "PUT /api/raporlar/{rapor_id}/paylasim": _r(_PAYLAS),
    # zamanlama ekle / değiştir (şimdi gönder bu iki ucun `simdi_gonder` bayrağıdır) = rapor.zamanla; silme izin istemez
    "GET /api/raporlar/zamanlamalar": _e("raporlar"), "POST /api/raporlar/zamanlamalar": _r(_ZAMANLA),
    "GET /api/raporlar/zamanlamalar/onizle": _r(_ZAMANLA),
    "PUT /api/raporlar/zamanlamalar/{zamanlama_id}": _r(_ZAMANLA),
    "DELETE /api/raporlar/zamanlamalar/{zamanlama_id}": _e("raporlar"),
    "GET /api/raporlar/gelen": _e("raporlar"), "GET /api/raporlar/gelen/sayi": _e("raporlar"),
    "GET /api/raporlar/gelen/{gelen_id}": _e("raporlar"), "POST /api/raporlar/gelen/{gelen_id}/okundu": _e("raporlar"),
    "GET /api/raporlar/gelen/{gelen_id}/dosya": _x("raporlar"),
    # Tur 83-E: kullanıcı bazlı gönderilenler — liste Raporlar ekranıyla (başkasının listesi uçta yalnız Yönetici, 403);
    # gönderim görüntüsü require_admin
    "GET /api/raporlar/gonderilenler": _e("raporlar"), "GET /api/raporlar/gonderilenler/kayit/{gelen_id}": YONETICI,
    # bulgular
    "GET /api/bulgular/": _e("bulgular"), "GET /api/bulgular/gecmis": _e("bulgular"),
    "GET /api/bulgular/kanit": _e("bulgular"),  # Tur 36-D: Bulgu çekmecesi Kayıtlar sekmesi (sayfalı kanıt)
    "GET /api/bulgular/excel": _x("bulgular"), "POST /api/bulgular/eylem": _e("bulgular"),
    # ekip (kişi ucu ayrıca ekip.kisi — uçta, kapalıysa 403 / özet kişi listesi boş)
    "GET /api/ekip/ozet": _e("ekip"), "GET /api/ekip/kisi/{kisi_id}": _e("ekip"),
    "GET /api/ekip/onay-zinciri": _e("ekip"), "GET /api/ekip/ayar": _e("ekip", "ayarlar"),
    "POST /api/ekip/ayar": _e("ayarlar"),
    # Tur 53-P6 (S1=B): Kişi eşleme Tanımlar izniyle (uçlar auth.tanimlar_yetkisi); ekip eşikleri (ayar) yönetici
    "GET /api/ekip/kisi-esleme": _e("tanimlar"),
    "POST /api/ekip/kisi-esleme": _e("tanimlar"), "POST /api/ekip/kisi-esleme/kod": _e("tanimlar"),
    "POST /api/ekip/kisi-esleme/{grup_id}/geri-al": _e("tanimlar"),
    # Yönetici Göstergeleri (Tur 36-E) — YALNIZ kendi ekranı; çekmece zincirine girmez (arayüz turu karar verecek)
    **{f"GET /api/yonetici{p}": _e("yonetici") for p in (
        "/birlestirme", "/kural-disi", "/seri-onay", "/pazarlik/{supplier_id}", "/kategori/{category_id}",
        "/secenekler")},
}


def kosul_saglanir(deger, acik: FrozenSet[str]) -> bool:
    """ESLEME değeri + açık anahtar kümesi → izinli mi. ORTAK her zaman; YONETICI burada True (require_admin uçta)."""
    if deger in (ORTAK, YONETICI):
        return True
    return all(any(k in acik for k in grup) for grup in deger)


def gereken_ekranlar(deger) -> List[str]:
    if deger in (ORTAK, YONETICI):
        return []
    return sorted({k for grup in deger for k in grup})


def red_nedeni(deger, acik: FrozenSet[str]) -> Optional[str]:
    """Tur 50-C: reddin nedeni izin mi? Sağlanmayan İLK grup yalnız IZIN_NEDENI anahtarlarındansa nedeni (VEYA grubunda
    "paylaşmaya ve zamanlamaya"); ekran eksikse None (çağıran "ekran kapalı" der)."""
    if deger in (ORTAK, YONETICI):
        return None
    for grup in deger:
        if any(k in acik for k in grup):
            continue
        if not all(k in IZIN_NEDENI for k in grup):
            return None
        if len(grup) == 1:
            return IZIN_NEDENI[grup[0]]
        return "Rolünüz " + " ve ".join(IZIN_NEDENI[k].split(" ")[1] for k in grup) + " izin vermiyor"
    return None


# ── Etkin yetki ──────────────────────────────────────────────────────────────────────────────────────────────────────

class Etkin:
    """Bir kullanıcının (ya da önizlenen profilin) etkin yetkisi. firmalar: None = tüm firmalar."""
    __slots__ = ("profil_id", "profil_adi", "tur", "yonetici", "firmalar", "kurallar", "acik", "onizleme",
                 "siparis_kendi", "kendi_adlari", "onizleme_kullanici", "tesisler")

    def __init__(self, profil_id, profil_adi, tur, yonetici, firmalar, kurallar, acik, onizleme=False,
                 siparis_kendi=False, kendi_adlari=None, tesisler=None):
        self.profil_id, self.profil_adi, self.tur = profil_id, profil_adi, tur
        self.yonetici = yonetici
        self.firmalar: Optional[FrozenSet[int]] = firmalar
        self.kurallar = kurallar
        self.acik: FrozenSet[str] = acik
        self.onizleme = onizleme
        # Tur 53-P6: "yalnız kendi siparişleri" + kullanıcının normalleşmiş ERP satınalmacı adları (profil önizlemesinde
        # kullanıcı yok → boş küme = "ad bağlı değil"). Yönetici her zaman False.
        self.siparis_kendi: bool = bool(siparis_kendi) and not yonetici
        self.kendi_adlari: FrozenSet[str] = frozenset(kendi_adlari or ()) if self.siparis_kendi else frozenset()
        # Tur 60-B: kişi önizlemesinde önizlenen kullanıcı (profil önizlemesinde ve gerçek oturumda None)
        self.onizleme_kullanici: Optional[int] = None
        # Tur 77: None = kısıtsız; database.TesisKapsami = yalnız bu tesisler (tesis_kapsami_derle). Yönetici her zaman None.
        self.tesisler = None if yonetici else tesisler

    def siparis_adlari(self) -> Optional[FrozenSet[str]]:
        """Sipariş kapsamı: None = tümü; küme = yalnız bu satınalmacı adlarının siparişleri (boş = ad bağlı değil)."""
        return self.kendi_adlari if self.siparis_kendi else None

    @property
    def ekranlar(self) -> List[str]:
        return [k for k in EKRAN_ANAHTARLARI if k in self.acik]

    @property
    def ozel_anahtarlar(self) -> List[str]:
        return [k for k in OZEL_ANAHTAR_KUMESI if k in self.acik]

    def surum(self) -> str:
        """kapsam_surumu: etkin yetkinin kararlı özeti — değişince arayüz "Yetkiniz güncellendi" der."""
        ham = json.dumps([self.profil_id, self.yonetici, None if self.firmalar is None else sorted(self.firmalar),
                          [[a, list(d)] for a, d in self.kurallar], sorted(self.acik), self.onizleme]
                         # Tur 53-P6: yalnız "kendi" seçiliyken eklenir — tümü profilin sürümü birebir eskisi
                         + ([["kendi", sorted(self.kendi_adlari)]] if self.siparis_kendi else [])
                         # Tur 60-B: kişi önizlemesi ayrı kip (profil önizlemesinin sürümü birebir eskisi)
                         + ([["kisi", self.onizleme_kullanici]] if self.onizleme_kullanici is not None else [])
                         # Tur 77: yalnız tesis kısıtlıyken eklenir — kısıtsız profilin sürümü birebir eskisi
                         + ([["tesis", sorted(self.tesisler.ids), sorted(self.tesisler.atanmamis_firmalar)]]
                            if self.tesisler is not None else []),
                         ensure_ascii=True, separators=(",", ":"))
        return hashlib.sha1(ham.encode()).hexdigest()[:12]


def _tur(builtin) -> str:
    return {"yonetici": "yerlesik", "izleyici": "yerlesik", "ozel": "ozel"}.get(builtin or "", "normal")


def profil_satiri(conn, pid):
    if pid is None:
        return None
    return conn.execute("SELECT id, name, description, builtin, tum_firmalar, tum_tesisler, created_at "
                        "FROM main.access_profiles WHERE id=?", (pid,)).fetchone()


def profil_kapsami(conn, pid: int, tum_firmalar: int):
    """(firmalar | None, kurallar normalleşmiş). Var olmayan firma satırı sayılmaz (JOIN)."""
    from app.database import sutun_kurallari_normalle
    firmalar = None if tum_firmalar else frozenset(r[0] for r in conn.execute(
        "SELECT pc.company_id FROM main.access_profile_companies pc JOIN main.companies c ON c.id = pc.company_id "
        "WHERE pc.profile_id=?", (pid,)))
    kural: Dict[str, list] = {}
    for r in conn.execute("SELECT field, value FROM main.access_profile_rules WHERE profile_id=?", (pid,)):
        kural.setdefault(r[0], []).append(r[1])
    return firmalar, sutun_kurallari_normalle(kural.items())


TESIS_KISITLI = object()      # tam_kapsam için: kaydedilmemiş gövdede "tesis kısıtlı" işareti (içerik gerekmez)


def tesis_kapsami_derle(conn, pid: int, tum_tesisler, firmalar):
    """Etkin tesis kapsamı (tasarım D): `tum_tesisler` → None, ek sorgu yok. Kısıtta ids = seçili tesisler ∪ `tum=1`
    firmaların tüm tesisleri (yeni tesis kendiliğinden gelir); atanmamis_firmalar = `atanmamis=1` ∪ `tum=1`; ikisi de
    izinli firmalarla kesişir (firma çıkarılınca satır etkisiz kalır). Satırı olmayan firmada hiçbir şey görünmez."""
    if tum_tesisler:
        return None
    from app.database import TesisKapsami
    izinli = (lambda f: True) if firmalar is None else (lambda f: f in firmalar)
    ids = {r[0] for r in conn.execute(
        "SELECT t.id, t.company_id FROM main.access_profile_tesisler pt JOIN main.tesisler t ON t.id = pt.tesis_id "
        "WHERE pt.profile_id=?", (pid,)) if izinli(r[1])}
    atanmamis = set()
    for r in conn.execute("SELECT company_id, tum, atanmamis FROM main.access_profile_tesis_firmalari WHERE profile_id=?",
                          (pid,)):
        if not izinli(r[0]):
            continue
        if r[1]:
            ids |= {t[0] for t in conn.execute("SELECT id FROM main.tesisler WHERE company_id=?", (r[0],))}
        if r[1] or r[2]:
            atanmamis.add(r[0])
    return TesisKapsami(frozenset(ids), frozenset(atanmamis))


def tesis_ayari_oku(conn, pid: int) -> Dict[str, Any]:
    """Profilin KAYITLI tesis ayarı (ekran ve PUT'ta korunacak değer; derlenmiş kapsam değil). Kısıtsızsa liste okunmaz."""
    r = conn.execute("SELECT tum_tesisler FROM main.access_profiles WHERE id=?", (pid,)).fetchone()
    if r is None or r[0]:
        return {"tum": True, "tesisler": [], "firmalar": []}
    tesisler = [{"id": t[0], "ad": t[2], "company_id": t[1]} for t in conn.execute(
        "SELECT t.id, t.company_id, COALESCE(NULLIF(TRIM(t.ad_panel), ''), NULLIF(TRIM(t.aciklama), ''), t.tesis_kodu) "
        "FROM main.access_profile_tesisler pt JOIN main.tesisler t ON t.id = pt.tesis_id WHERE pt.profile_id=? "
        "ORDER BY t.id", (pid,))]
    firmalar = [{"company_id": f[0], "tum": bool(f[1]), "atanmamis": bool(f[2])} for f in conn.execute(
        "SELECT company_id, tum, atanmamis FROM main.access_profile_tesis_firmalari WHERE profile_id=? ORDER BY company_id",
        (pid,))]
    return {"tum": False, "tesisler": tesisler, "firmalar": firmalar}


def tesis_kapsami_yaz(conn, pid: int, tum_tesisler: bool, tesisler=(), tesis_firmalari=()) -> None:
    """`tesisler`: tesis kimlikleri. `tesis_firmalari`: {company_id, tum, atanmamis}. Kısıtsızda satır tutulmaz."""
    conn.execute("UPDATE access_profiles SET tum_tesisler=? WHERE id=?", (1 if tum_tesisler else 0, pid))
    conn.execute("DELETE FROM access_profile_tesisler WHERE profile_id=?", (pid,))
    conn.execute("DELETE FROM access_profile_tesis_firmalari WHERE profile_id=?", (pid,))
    if tum_tesisler:
        return
    conn.executemany("INSERT OR IGNORE INTO access_profile_tesisler(profile_id, tesis_id) VALUES(?,?)",
                     [(pid, int(t)) for t in sorted(set(tesisler))])
    conn.executemany("INSERT OR REPLACE INTO access_profile_tesis_firmalari(profile_id, company_id, tum, atanmamis) "
                     "VALUES(?,?,?,?)", [(pid, int(f["company_id"]), 1 if f.get("tum") else 0, 1 if f.get("atanmamis") else 0)
                                         for f in tesis_firmalari])


def tesis_kapsami_kopyala(conn, kaynak_pid: int, hedef_pid: int) -> None:
    """Profil kopyası tesis kapsamını genişletmez: kaynağın kayıtlı ayarı aynen taşınır."""
    a = tesis_ayari_oku(conn, kaynak_pid)
    tesis_kapsami_yaz(conn, hedef_pid, a["tum"], [t["id"] for t in a["tesisler"]], a["firmalar"])


def profil_acik(conn, pid: int) -> FrozenSet[str]:
    satir = {r[0]: r[1] for r in conn.execute("SELECT screen_key, enabled FROM main.access_profile_screens "
                                              "WHERE profile_id=?", (pid,))}
    acik = {k for k, v in satir.items() if v == 1 and k in TUM_ANAHTARLAR}
    for yeni, kaynak in DEVRALAN_EKRANLAR.items():      # Tur 47-L: satırı hiç yazılmamış eski profil = kaynak ekran
        if yeni not in satir and kaynak in acik:
            acik.add(yeni)
    acik |= {k for k in VARSAYILAN_ACIK_OZEL if k not in satir}    # Tur 50-C: satırı yok = izin eklenmeden önceki profil
    return _tutarli(acik, yonetici=False)


def _tutarli(acik, yonetici: bool) -> FrozenSet[str]:
    """Yönetici dışında YALNIZ_YONETICI ekranları kapalı; bağlı ekranı kapalı özel anahtar kapalı."""
    acik = set(acik)
    if not yonetici:
        acik -= YALNIZ_YONETICI
    for k, _a, bagli in OZEL_ANAHTARLAR:
        if bagli and bagli not in acik:
            acik.discard(k)
    return frozenset(acik)


def profil_etkin(conn, pid, onizleme=False) -> Optional[Etkin]:
    p = profil_satiri(conn, pid)
    if p is None:
        return None
    if p["builtin"] == "yonetici":
        return Etkin(p["id"], p["name"], "yerlesik", True, None, (), frozenset(TUM_ANAHTARLAR), onizleme)
    firmalar, kurallar = profil_kapsami(conn, p["id"], p["tum_firmalar"])
    kendi = siparis_kendi_mi(conn, p["id"])
    acik = profil_acik(conn, p["id"])
    tesisler = tesis_kapsami_derle(conn, p["id"], p["tum_tesisler"], firmalar)
    if not tam_kapsam(firmalar, kurallar, kendi, acik, tesisler):        # Tur 53-P6: yetki devri yalnız tam kapsamda
        acik = acik - YONETIM_DEVREDILIR
    return Etkin(p["id"], p["name"], _tur(p["builtin"]), False, firmalar, kurallar, acik, onizleme,
                 siparis_kendi=kendi, tesisler=tesisler)


def tam_kapsam(firmalar, kurallar, siparis_kendi: bool, acik, tesisler=None) -> bool:
    """Tur 53-P6: içe aktarma / tanımlar devri için TAM veri kapsamı — tüm firmalar, tüm tesisler, sütun kuralı yok,
    siparişler tümü, satınalmacı adı açık. Bu işlemler ortak (tüm firmaların) veriyi okur ve yazar; kapsamlı rolde açılırsa
    kapsam dışı veriyi görür / değiştirirdi."""
    return firmalar is None and tesisler is None and not kurallar and not siparis_kendi and satinalmaci_gorur(acik)


def siparis_kendi_mi(conn, pid) -> bool:
    r = conn.execute("SELECT enabled FROM main.access_profile_screens WHERE profile_id=? AND screen_key=?",
                     (pid, SIPARIS_KENDI)).fetchone()
    return bool(r and r[0] == 1)


def siparis_kapsami_yaz(conn, pid: int, kendi: bool) -> None:
    """Tümü = satır YOK (eski profillerle aynı biçim); kendi = enabled 1."""
    conn.execute("DELETE FROM access_profile_screens WHERE profile_id=? AND screen_key=?", (pid, SIPARIS_KENDI))
    if kendi:
        conn.execute("INSERT INTO access_profile_screens(profile_id, screen_key, enabled) VALUES(?,?,1)",
                     (pid, SIPARIS_KENDI))


def kullanici_kendi_adlari(conn, uid: int) -> FrozenSet[str]:
    """Kullanıcıya bağlı ERP satınalmacı adları, süzgeçle AYNI normalleştirmeyle (filters.bosluk_kirp)."""
    from app.filters import bosluk_kirp
    from app.routers.auth import kullanici_satinalmaci_adlari      # döngüsel içe aktarmayı önler
    return frozenset(a for a in (bosluk_kirp(str(x)) for x in kullanici_satinalmaci_adlari(conn, uid)) if a)


HICBIR = Etkin(None, None, "yok", False, frozenset(), (), frozenset())


def kullanici_etkin(conn, uid: int, onizleme_pid=None, onizleme_uid=None) -> Etkin:
    """TEK GİRİŞ: kullanıcının etkin yetkisi. Önizlemede önizlenen profil (salt okunur). profile_id NULL = göç öncesi
    kayıt (ör. init_db'den sonra eklenen) → aynı göç kuralıyla profil atanır. Kopuk profil: yönetici rolü → Yönetici;
    izleyici → HİÇBİR şey (fail-closed). Bilinmeyen rol izleyici gibi.
    Tur 60-B: kişi önizlemesi (`onizleme_uid`) → önizlenen KULLANICININ etkin yetkisi (profil + kapsam + "yalnız kendi"
    ERP adları + ad gizleme), önizleme bayrağıyla; her istekte DB'den (kişinin rolü değişirse bir sonraki istekte)."""
    if onizleme_uid is not None:
        e = kullanici_etkin(conn, int(onizleme_uid))
        k = Etkin(e.profil_id, e.profil_adi, e.tur, e.yonetici, e.firmalar, e.kurallar, e.acik, True,
                  siparis_kendi=e.siparis_kendi, kendi_adlari=e.kendi_adlari,
                  tesisler=e.tesisler)      # HICBIR paylaşılan nesne: kopya
        k.onizleme_kullanici = int(onizleme_uid)
        return k
    if onizleme_pid is not None:
        e = profil_etkin(conn, onizleme_pid, onizleme=True)
        return e if e is not None else HICBIR
    row = conn.execute("SELECT id, username, role, profile_id FROM main.users WHERE id=?", (uid,)).fetchone()
    if row is None:
        return HICBIR
    pid = row["profile_id"]
    if pid is None:
        pid = kullanici_goc(conn, uid)
    e = profil_etkin(conn, pid)
    if e is None:
        if row["role"] == "admin":
            e = profil_etkin(conn, yerlesik_id(conn, "yonetici"))
        return e or HICBIR
    # Rol ↔ profil eşliği kodla korunur; bozulmuşsa DAR olan kazanır (yönetici rolü Yönetici profili olmadan geçmez)
    if e.yonetici and row["role"] != "admin":
        return HICBIR
    if e.siparis_kendi:                     # Tur 53-P6: "yalnız kendi" = bu kullanıcının bağlı ERP adları
        e.kendi_adlari = kullanici_kendi_adlari(conn, uid)
    return e


# ── Yerleşik profiller ve göç ────────────────────────────────────────────────────────────────────────────────────────

SEMA_SQL = (
    "CREATE TABLE IF NOT EXISTS access_profiles ("
    " id           INTEGER PRIMARY KEY,"
    " name         TEXT    NOT NULL UNIQUE,"
    " description  TEXT,"
    " builtin      TEXT    CHECK (builtin IS NULL OR builtin IN ('yonetici', 'izleyici', 'ozel')),"
    " tum_firmalar INTEGER NOT NULL DEFAULT 1,"
    " tum_tesisler INTEGER NOT NULL DEFAULT 1,"      # Tur 77: bugünkü herkes = kısıtsız; davranış P2 (eski kurulum: database.goc_tesis)
    " created_at   TEXT    DEFAULT (datetime('now')))",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_access_profiles_yerlesik ON access_profiles(builtin) "
    "WHERE builtin IN ('yonetici', 'izleyici')",
    "CREATE TABLE IF NOT EXISTS access_profile_companies ("
    " profile_id INTEGER NOT NULL REFERENCES access_profiles(id) ON DELETE CASCADE,"
    " company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,"
    " PRIMARY KEY(profile_id, company_id))",
    "CREATE TABLE IF NOT EXISTS access_profile_rules ("
    " profile_id INTEGER NOT NULL REFERENCES access_profiles(id) ON DELETE CASCADE,"
    " field      TEXT    NOT NULL,"
    " value      TEXT    NOT NULL,"
    " PRIMARY KEY(profile_id, field, value))",
    "CREATE TABLE IF NOT EXISTS access_profile_screens ("
    " profile_id INTEGER NOT NULL REFERENCES access_profiles(id) ON DELETE CASCADE,"
    " screen_key TEXT    NOT NULL,"
    " enabled    INTEGER NOT NULL CHECK (enabled IN (0, 1)),"
    " PRIMARY KEY(profile_id, screen_key))",
    # Tur 77 (tesis yetkisi): okuma tesis_kapsami_derle, yazma tesis_kapsami_yaz
    "CREATE TABLE IF NOT EXISTS access_profile_tesisler ("
    " profile_id INTEGER NOT NULL REFERENCES access_profiles(id) ON DELETE CASCADE,"
    " tesis_id   INTEGER NOT NULL REFERENCES tesisler(id) ON DELETE CASCADE,"
    " PRIMARY KEY(profile_id, tesis_id))",
    "CREATE TABLE IF NOT EXISTS access_profile_tesis_firmalari ("
    " profile_id INTEGER NOT NULL REFERENCES access_profiles(id) ON DELETE CASCADE,"
    " company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,"
    " tum        INTEGER NOT NULL DEFAULT 0 CHECK (tum IN (0, 1)),"
    " atanmamis  INTEGER NOT NULL DEFAULT 0 CHECK (atanmamis IN (0, 1)),"
    " PRIMARY KEY(profile_id, company_id))",
)
GOC_YEDEK_ETIKETI = "goc-t32a"
PROFIL_TABLOLARI = ("access_profiles", "access_profile_companies", "access_profile_rules", "access_profile_screens",
                    "access_profile_tesisler", "access_profile_tesis_firmalari")


def yerlesik_id(conn, tur: str) -> Optional[int]:
    r = conn.execute("SELECT id FROM main.access_profiles WHERE builtin=?", (tur,)).fetchone()
    return r[0] if r else None


def _ekip_kisi_izleyiciye_acik(conn) -> bool:
    """Göç anı: 31-A ayarı `ekip_ayar.kisi_izinli_roller` (varsayılan yalnız admin) izleyiciyi içeriyor muydu."""
    try:
        r = conn.execute("SELECT value FROM settings WHERE key='ekip_ayar'").fetchone()
    except Exception:
        return False
    try:
        roller = (json.loads(r[0]) or {}).get("kisi_izinli_roller") if r and r[0] else None
    except (ValueError, AttributeError):
        roller = None
    return isinstance(roller, list) and "viewer" in roller


def kopya_ekranlari(acik, yonetici: bool = False) -> set:
    """Türetilen (kopya) profilin ekranları: yönetim ekranları (YALNIZ_YONETICI) ve gizli ekranlar (GIZLI_EKRANLAR)
    taşınmaz — gizli ekran yalnız profil gövdesinde AÇIKÇA açılırsa gelir (Tur 36-E2, DENETIM-36E #1).
    Tur 53-P6: verilebilir yönetim izinleri (YONETIM_DEVREDILIR) kaynakta açıksa taşınır; Yönetici kopyasında
    taşınmaz (Yönetici her şeyi örtük görür — kopyası yönetim yetkisi DEVRALMAZ, açıkça verilir)."""
    return set(acik) - YALNIZ_YONETICI - GIZLI_EKRANLAR - (YONETIM_DEVREDILIR if yonetici else frozenset())


def ekranlari_yaz(conn, pid: int, acik) -> None:
    # Tur 53-P6: sipariş kapsamı satırı (SIPARIS_KENDI) ekran değildir — siparis_kapsami_yaz yönetir, burada korunur
    conn.execute("DELETE FROM access_profile_screens WHERE profile_id=? AND screen_key<>?", (pid, SIPARIS_KENDI))
    conn.executemany("INSERT INTO access_profile_screens(profile_id, screen_key, enabled) VALUES(?,?,?)",
                     [(pid, k, 1 if k in acik else 0) for k in TUM_ANAHTARLAR])


def kapsami_yaz(conn, pid: int, tum_firmalar: bool, firmalar, kurallar) -> None:
    conn.execute("UPDATE access_profiles SET tum_firmalar=? WHERE id=?", (1 if tum_firmalar else 0, pid))
    conn.execute("DELETE FROM access_profile_companies WHERE profile_id=?", (pid,))
    if not tum_firmalar:
        conn.executemany("INSERT OR IGNORE INTO access_profile_companies(profile_id, company_id) VALUES(?,?)",
                         [(pid, int(f)) for f in sorted(set(firmalar or ()))])
    conn.execute("DELETE FROM access_profile_rules WHERE profile_id=?", (pid,))
    conn.executemany("INSERT OR IGNORE INTO access_profile_rules(profile_id, field, value) VALUES(?,?,?)",
                     [(pid, a, v) for a, d in (kurallar or ()) for v in d])


def yerlesikleri_kur(conn) -> None:
    """Yönetici + İzleyici yoksa kurar (idempotent). İzleyici = göç öncesi izleyici ekranları; kişi bazlı Ekip izni
    31-A ayarından (kisi_izinli_roller ∋ viewer) bir kez alınır."""
    if yerlesik_id(conn, "yonetici") is None:
        cur = conn.execute("INSERT INTO access_profiles(name, description, builtin, tum_firmalar) VALUES(?,?,?,1)",
                           (_bos_ad(conn, YONETICI_ADI), "Tüm veri, tüm ekranlar, yönetim", "yonetici"))
        ekranlari_yaz(conn, cur.lastrowid, TUM_ANAHTARLAR)
    if yerlesik_id(conn, "izleyici") is None:
        cur = conn.execute("INSERT INTO access_profiles(name, description, builtin, tum_firmalar) VALUES(?,?,?,1)",
                           (_bos_ad(conn, IZLEYICI_ADI), "Tüm firmalar; yönetim ekranları kapalı", "izleyici"))
        acik = set(IZLEYICI_EKRANLARI) | ({"ekip.kisi"} if _ekip_kisi_izleyiciye_acik(conn) else set())
        ekranlari_yaz(conn, cur.lastrowid, acik)


def _bos_ad(conn, ad: str) -> str:
    aday, i = ad, 2
    while conn.execute("SELECT 1 FROM main.access_profiles WHERE name=?", (aday,)).fetchone():
        aday, i = f"{ad} ({i})", i + 1
    return aday


def ozel_profil_olustur(conn, username: str, tum_firmalar: bool, firmalar, kurallar, acik) -> int:
    cur = conn.execute("INSERT INTO access_profiles(name, description, builtin, tum_firmalar) VALUES(?,?,'ozel',?)",
                       (_bos_ad(conn, f"{username}{OZEL_EK}"), "Tek kullanıcıya özel kapsam", 1 if tum_firmalar else 0))
    pid = cur.lastrowid
    kapsami_yaz(conn, pid, tum_firmalar, firmalar, kurallar)
    ekranlari_yaz(conn, pid, acik)
    return pid


def eski_yetki(conn, uid: int):
    """Göç öncesi etkin kapsam (eski tablolar — YALNIZ göçte okunur): (yönetici mi, firmalar|None, kurallar)."""
    from app.database import sutun_kurallari_normalle
    row = conn.execute("SELECT role, all_companies FROM main.users WHERE id=?", (uid,)).fetchone()
    if row["role"] == "admin":
        return True, None, ()
    firmalar = None if row["all_companies"] else frozenset(r[0] for r in conn.execute(
        "SELECT uc.company_id FROM main.user_companies uc JOIN main.companies c ON c.id = uc.company_id "
        "WHERE uc.user_id=?", (uid,)))
    kural: Dict[str, list] = {}
    for r in conn.execute("SELECT field, value FROM main.user_field_rules WHERE user_id=?", (uid,)):
        kural.setdefault(r[0], []).append(r[1])
    return False, firmalar, sutun_kurallari_normalle(kural.items())


def _ata(conn, uid: int) -> int:
    """Tek kullanıcı göçü (profile_id NULL ya da kopuk): admin → Yönetici; izleyici + kuralsız + tüm firmalar →
    İzleyici; aksi → '<kullanıcı> için özel' (aynı firma + kural kümesi, İzleyici ekranları). Kopuk izleyici (profili
    silinmiş) eski tablolardan DİRİLMEZ → firmasız + ekransız özel profil (fail-closed)."""
    yerlesikleri_kur(conn)
    row = conn.execute("SELECT username, role, profile_id FROM main.users WHERE id=?", (uid,)).fetchone()
    if row["role"] == "admin":
        pid = yerlesik_id(conn, "yonetici")
    elif row["profile_id"] is not None:
        pid = ozel_profil_olustur(conn, row["username"], False, (), (), ())
    else:
        _y, firmalar, kurallar = eski_yetki(conn, uid)
        izleyici = yerlesik_id(conn, "izleyici")
        acik = profil_acik(conn, izleyici)
        if row["role"] != "viewer":
            # Bilinmeyen rol: veride izleyici gibiydi, ama kişi izni rol ADIYLA verilirdi (kisi_izinli_roller yalnız
            # admin/viewer) → kişi verisi kapalı kalır (genişlemez)
            acik = acik - {"ekip.kisi"}
        if firmalar is None and not kurallar and acik == profil_acik(conn, izleyici):
            pid = izleyici
        else:
            pid = ozel_profil_olustur(conn, row["username"], firmalar is None, firmalar or (), kurallar, acik)
    conn.execute("UPDATE users SET profile_id=? WHERE id=?", (pid, uid))
    return pid


def kullanici_goc(conn, uid: int) -> int:
    """İstek anında göç (init_db'den sonra ham SQL ile eklenmiş kullanıcı). Ayrı bağlantıda, tek işlemde; yarış
    güvenli (BEGIN IMMEDIATE + yeniden okuma)."""
    from app import database
    c = database.sqlite3.connect(database.DB_PATH, isolation_level=None, timeout=5)
    c.row_factory = database.sqlite3.Row
    try:
        c.execute("PRAGMA foreign_keys = ON")
        c.execute("BEGIN IMMEDIATE")
        try:
            r = c.execute("SELECT profile_id FROM users WHERE id=?", (uid,)).fetchone()
            if r is None:
                c.execute("ROLLBACK")
                return None
            if r[0] is not None and profil_satiri(c, r[0]) is not None:
                c.execute("COMMIT")
                return r[0]
            pid = _ata(c, uid)
            c.execute("COMMIT")
            return pid
        except BaseException:
            if c.in_transaction:
                c.execute("ROLLBACK")
            raise
    finally:
        c.close()


def goc_t32a(conn) -> int:
    """Şema (yeni tablolar, CREATE IF NOT EXISTS) + users.profile_id (ALTER ADD COLUMN, NULL = göç öncesi) +
    profilsiz/kopuk profilli kullanıcıların ataması. Atanacak kullanıcı varsa önce YEDEK ("goc-t32a", veri varsa),
    sonra SAVEPOINT içinde tek seferde; hata → geri sarılır, hiçbir kullanıcı yarım göçmez. İdempotent.
    Dönen: atanan kullanıcı sayısı."""
    from app import database
    eski_fabrika = conn.row_factory
    conn.row_factory = database.sqlite3.Row        # init_db bağlantısı ham; yardımcılar sütun adıyla okur
    try:
        return _goc_t32a(conn, database)
    finally:
        conn.row_factory = eski_fabrika


def _goc_t32a(conn, database) -> int:
    for sql in SEMA_SQL:
        conn.execute(sql)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(users)")}
    if "profile_id" not in cols:
        conn.execute("ALTER TABLE users ADD COLUMN profile_id INTEGER")
    yerlesikleri_kur(conn)
    bekleyen = [r[0] for r in conn.execute(
        "SELECT u.id FROM users u LEFT JOIN access_profiles p ON p.id = u.profile_id "
        "WHERE u.profile_id IS NULL OR p.id IS NULL ORDER BY u.id")]
    if not bekleyen:
        return 0
    conn.commit()
    eski = sum(conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
               for t in ("user_companies", "user_field_rules", "purchase_orders"))
    if eski and os.path.isfile(database.DB_PATH):
        from app.services import backup as _yedek          # döngüsel içe aktarma: yalnız göç anında
        # Tur 32-C: göç art arda hata verirse (her açılış yeniden dener) aynı gün TEK yedek — hata geri sarıldığı
        # için günün ilk göç yedeği hâlâ göç öncesi durumdur; her denemede yeni yedek birikmez.
        bugun = datetime.now().date().isoformat()
        if not any(b.get("reason") == GOC_YEDEK_ETIKETI and str(b.get("created_at", "")).startswith(bugun)
                   for b in _yedek.list_backups()):
            _yedek.create_backup(GOC_YEDEK_ETIKETI)
    conn.execute("SAVEPOINT goc_t32a")
    try:
        for uid in bekleyen:
            _ata(conn, uid)
        conn.execute("RELEASE goc_t32a")
    except BaseException:
        conn.execute("ROLLBACK TO goc_t32a")
        conn.execute("RELEASE goc_t32a")
        raise
    return len(bekleyen)


# ── Yönetim yardımcıları (routers.auth / routers.yetki_profilleri) ───────────────────────────────────────────────────

def kullanici_sayilari(conn) -> Dict[int, List[str]]:
    out: Dict[int, List[str]] = {}
    for r in conn.execute("SELECT profile_id, username FROM main.users WHERE profile_id IS NOT NULL ORDER BY username"):
        out.setdefault(r[0], []).append(r[1])
    return out


def yetimleri_sil(conn) -> int:
    """Kullanıcısı kalmayan ÖZEL profil silinir (özel kapsam tek kullanıcıya aittir). Adlı profiller kalır."""
    cur = conn.execute("DELETE FROM access_profiles WHERE builtin='ozel' AND id NOT IN "
                       "(SELECT profile_id FROM users WHERE profile_id IS NOT NULL)")
    return cur.rowcount


def ozel_profili_hazirla(conn, uid: int) -> int:
    """Eski tek-kullanıcı ucu (PUT /users/{id}/firmalar; /veri-yetkisi Tur 35-A kaldırıldı) profile yönlendirilir: kullanıcının
    profili zaten kendisine özelse o; değilse (yerleşik / adlı / paylaşılan) mevcut profilin KOPYASI '<kullanıcı> için
    özel' olarak açılır ve atanır — değişiklik yalnız bu kullanıcıyı etkiler. Çağıran işlem (transaction) içindedir."""
    row = conn.execute("SELECT id, username, profile_id FROM main.users WHERE id=?", (uid,)).fetchone()
    p = profil_satiri(conn, row["profile_id"])
    if p is not None and p["builtin"] == "ozel":
        return p["id"]
    kendi = False
    if p is None:
        firmalar, kurallar, acik, tum = (), (), profil_acik(conn, yerlesik_id(conn, "izleyici")), False
    else:
        f, kurallar = profil_kapsami(conn, p["id"], p["tum_firmalar"])
        tum, firmalar = f is None, f or ()
        acik = profil_acik(conn, p["id"])
        kendi = siparis_kendi_mi(conn, p["id"])          # Tur 53-P6: özel kopya sipariş kapsamını genişletmez
    pid = ozel_profil_olustur(conn, row["username"], tum, firmalar, kurallar, acik)
    siparis_kapsami_yaz(conn, pid, kendi)
    if p is not None:
        tesis_kapsami_kopyala(conn, p["id"], pid)        # Tur 77: özel kopya tesis kapsamını da genişletmez
    conn.execute("UPDATE users SET profile_id=? WHERE id=?", (pid, uid))
    return pid


def rol_icin(conn, pid: int) -> str:
    p = profil_satiri(conn, pid)
    return "admin" if p is not None and p["builtin"] == "yonetici" else "viewer"
