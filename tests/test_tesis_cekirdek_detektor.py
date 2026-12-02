"""Tur 77 P1b: tesis çekirdek sürekli detektörü (firma detektörünün ikizi; tasarım "Omurga").

Firma kırılımı olan yeni uç, sözlük, rapor ya da Excel tesis taşımıyorsa KIRAR. Liste sabit değil, koddan okunur.
- `TESIS_ISTISNA[anahtar] = gerekçe`: bilerek tesis taşımaz. JSON'da anahtar tam yoldur: `yanki:<uç>@<yol>`.
- `BEKLEYEN[anahtar] = paket`: bugünkü eksik, paketi kapatınca satırı siler. Kalıp artık ihlal olmayan satır da KIRMIZI.
  **Teslim kapısı: `BEKLEYEN` boş.**
İlk döküm / yeniden doldurma: `TESIS_DETEKTOR_DOKUM=<dosya>` ihlalleri dosyaya ekler.
"""
import ast
import io
import json
import os
import re
import sqlite3
from pathlib import Path

import openpyxl
import pytest

from tests.test_firma_yetki_detektor import A, B, RAPOR_TANIMLARI, _gez, ortam  # noqa: F401 (ortam: fixture)

KOK = Path(__file__).resolve().parent.parent
PAKETLER = {"P2", "P3", "P4", "P5", "P6", "P7", "P8"}
ON_EKLER = ("json:", "excel:", "sozluk:", "rapor:", "qr:", "web:", "etiket:", "yanki:")
# Firma/tesis anahtarı sözlükle değil kalıpla bulunur (küçük harfe çevrilmiş anahtarda geçen). `compan`: `companies` da girsin.
FIRMA_KALIPLARI = ("firma", "compan", "sirket", "şirket")
TESIS_KALIBI = "tesis"
FIRMA_DEGERLI_ANAHTARLAR = ("kirilim", "boyut", "dim", "dim2")     # değeri "firma" olan satır firma kırılımı taşır: {kirilim: firma, ad, anahtar}
FIRMA_LISTE_ANAHTARI = "firmalar"                          # liste değeri firma taşır (yetki listesi); sayı (`firmalar: 3`) taşımaz
# Kalıba uyar, kayıt satırındaki firma kimliği değildir.
FIRMA_YANLIS_POZITIF = {
    "company_count": "sayaç: tedarikçinin çalıştığı firma sayısı",
    "firma_medyan": "ölçü: firma medyanı (sayı)",
    "firma_karisik": "neden sayacı: birden çok firmalı miktar",
    "sinirsiz_firma": "sayaç: onay sınırı olmayan firma sayısı",
    "tesis_firma_bos": "içe aktarma uyarı sayacı",
}
# Kalıba uyar ama satırı tesise bağlamaz: bunlarla firma satırı "tesis taşıyor" sayılmaz.
TESIS_YANLIS_POZITIF = {
    "tesis_count": "sayaç", "tesis_without_items": "sayaç", "kalan_tesis": "sayaç", "yeni_tesis": "sayaç",
    "tesis_boyutu": "kapı ayarı", "tesis_durumu": "kapı durumu", "tesis_kapsama": "kapsama oranı", "tesis_kaynak": "içe aktarma kaynağı",
    "tesis_esleme": "içe aktarma eşlemesi", "tesis_korunamadi": "uyarı sayacı", "tesis_kolonu_bos": "uyarı sayacı",
    "tesis_kodu_sifir": "uyarı sayacı", "tesis_kodu_gecersiz": "uyarı sayacı", "tesis_kodu_bos": "uyarı sayacı",
    "tesis_firma_bos": "uyarı sayacı", "tesis_aciklama_kodsuz": "uyarı sayacı", "tesis_kalem_eslesmedi": "uyarı sayacı",
}

# İstisna TAM YOLDUR: `yanki:<uç>@<yol>` (`[]` liste öğesi). Düğüm adı ya da uç düzeyinde örtme yok: aynı düğüme, aynı dict'e, aynı
# uca eklenen yeni anahtar yeni yoldur ve kırmızıdır. Yalnız bugün gezintide görülen yollar; görülmeyen satır bayattır, kırmızıdır.

_YANKI_YOLLARI = (
    ("$.basis.alan_suzgeci.suzgec.süzgeç: Firma kodu", "alan süzgeci yankısı (süzgeç etiketi), kayıt satırı değil",
     ("/api/quotes/comparisons", "/api/quotes/summary", "/api/suppliers/{supplier_id}/teklifler",)),
    ("$.basis.alan_suzgeci.süzgeç: Firma kodu", "alan süzgeci yankısı (süzgeç etiketi), kayıt satırı değil",
     ("/api/analiz/fiyat", "/api/analiz/nakit", "/api/analiz/ozet-ek", "/api/analiz/portfoy",
      "/api/analiz/risk-turleri", "/api/suppliers/{supplier_id}/fiyat-endeksi",
      "/api/suppliers/{supplier_id}/zenginlik")),
    ("$.basis.bases.cari.filter.company_id", "taban dayanağının süzgeç yankısı, kayıt satırı değil",
     ("/api/capabilities", "/api/capabilities/katalog",)),
    ("$.basis.bases.kalem.filter.company_id", "taban dayanağının süzgeç yankısı, kayıt satırı değil",
     ("/api/capabilities", "/api/capabilities/katalog",)),
    ("$.basis.bases.siparis.filter.company_id", "taban dayanağının süzgeç yankısı, kayıt satırı değil",
     ("/api/capabilities", "/api/capabilities/katalog",)),
    ("$.basis.bases.talep.filter.company_id", "taban dayanağının süzgeç yankısı, kayıt satırı değil",
     ("/api/capabilities", "/api/capabilities/katalog",)),
    ("$.basis.bases.teklif.filter.company_id", "taban dayanağının süzgeç yankısı, kayıt satırı değil",
     ("/api/capabilities", "/api/capabilities/katalog",)),
    ("$.basis.company_id", "isteğin firma/dönem kapsam yankısı, kayıt satırı değil",
     ("/api/products/{product_id}/teklifler",)),
    ("$.basis.donem.company_id", "isteğin firma/dönem kapsam yankısı, kayıt satırı değil",
     ("/api/karsilastir/tedarikci", "/api/karsilastir/urun", "/api/secim/analiz",)),
    ("$.basis.firma", "dayanak sayacı (kaç firma), kayıt satırı değil",
     ("/api/analytics/uyum",)),
    ("$.basis.kapsam.company_id", "isteğin firma/dönem kapsam yankısı, kayıt satırı değil",
     ("/api/analytics/product/{product_id}", "/api/icgoru/siparis/{order_id}",
      "/api/icgoru/tedarikci/{supplier_id}", "/api/icgoru/urun/{product_id}", "/api/suppliers/{supplier_id}")),
    ("$.basis.period.company_id", "isteğin firma/dönem kapsam yankısı, kayıt satırı değil",
     ("/api/analiz/fiyat", "/api/analiz/nakit", "/api/analiz/ozet-ek", "/api/analiz/portfoy",
      "/api/analiz/risk-turleri", "/api/analytics/approval-process", "/api/analytics/breakdown",
      "/api/analytics/kpis", "/api/analytics/lead-time", "/api/analytics/lead-time-karne",
      "/api/analytics/payments", "/api/analytics/risk", "/api/analytics/risky-suppliers",
      "/api/analytics/tesisler", "/api/analytics/uyum", "/api/analytics/veri-tazeligi", "/api/capabilities",
      "/api/capabilities/katalog", "/api/filters/count", "/api/filters/fields", "/api/filters/values",
      "/api/orders/stats/overview", "/api/products/", "/api/suppliers/{supplier_id}/fiyat-endeksi",
      "/api/suppliers/{supplier_id}/teklifler", "/api/suppliers/{supplier_id}/zenginlik",
      "/api/users/satinalmaci-adlari", "/api/yonetici/birlestirme", "/api/yonetici/kategori/{category_id}",
      "/api/yonetici/kural-disi", "/api/yonetici/pazarlik/{supplier_id}", "/api/yonetici/secenekler",
      "/api/yonetici/seri-onay")),
    ("$.basis.suzgec.company_id", "isteğin firma/dönem kapsam yankısı, kayıt satırı değil",
     ("/api/suppliers/",)),
    ("$.basis.zenginlik.alan_suzgeci.süzgeç: Firma kodu", "alan süzgeci yankısı (süzgeç etiketi), kayıt satırı değil",
     ("/api/yonetici/pazarlik/{supplier_id}",)),
    ("$.basis.zenginlik.period.company_id", "isteğin firma/dönem kapsam yankısı, kayıt satırı değil",
     ("/api/yonetici/pazarlik/{supplier_id}",)),
    ("$.boyutlar[].dim", "boyut kataloğu satırı; tesis boyutunun sunulması sozluk: satırlarında denetlenir (P8)",
     ("/api/raporlar/katalog",)),
    ("$.breakdown_dims[].dim", "boyut kataloğu satırı; tesis boyutu STANDARD_DIMS'te denetlenir (sozluk:STANDARD_DIMS)",
     ("/api/capabilities",)),
    ("$.dayanak.suzgec.firma", "kullanıcının rapor tanımının yankısı; tesis boyutunun sunulması sozluk:TABANLAR (P8)",
     ("/api/raporlar/calistir",)),
    ("$.dayanak.suzgec.süzgeç: Firma kodu", "alan süzgeci yankısı (süzgeç etiketi), kayıt satırı değil",
     ("/api/raporlar/calistir",)),
    ("$.dim.dim", "seçili boyutun yankısı; tesis boyutu aynı uçta sunulur (test_kirilim_etiketi_firma_kodlu)",
     ("/api/analytics/breakdown",)),
    ("$.firmalar", "veri yönetimi ekranının firma seçici listesi; yükleme ve sıfırlama birimi firmadır, tesis değil",
     ("/api/settings/veri/durum",)),
    ("$.fiyat_endeksi.basis.alan_suzgeci.süzgeç: Firma kodu", "alan süzgeci yankısı (süzgeç etiketi), kayıt satırı değil",
     ("/api/yonetici/pazarlik/{supplier_id}",)),
    ("$.fiyat_endeksi.basis.period.company_id", "isteğin firma/dönem kapsam yankısı, kayıt satırı değil",
     ("/api/yonetici/pazarlik/{supplier_id}",)),
    ("$.gruplar[].dim", "kullanıcının rapor tanımının yankısı; tesis boyutunun sunulması sozluk:TABANLAR (P8)",
     ("/api/raporlar/calistir",)),
    ("$.hacim.basis.kapsam.company_id", "isteğin firma/dönem kapsam yankısı, kayıt satırı değil",
     ("/api/yonetici/pazarlik/{supplier_id}",)),
    ("$.kapsam.company_id", "isteğin firma/dönem kapsam yankısı, kayıt satırı değil",
     ("/api/bulgular/", "/api/bulgular/gecmis",)),
    ("$.kapsam.firma", "isteğin firma/dönem kapsam yankısı, kayıt satırı değil",
     ("/api/raporlar/hazir/{hazir_id}",)),
    ("$.kurallar[].firma_istisnasi", "ayar: kuralın firma bazlı eşik istisnası; kayıt satırı değil, tesis eşiği yok",
     ("/api/ayarlar/kurallar",)),
    ("$.labels.firma_kodu", "ayarlar görünen ad sözlüğü (alan adı → etiket), kayıt satırı değil",
     ("/api/settings/sozluk",)),
    ("$.ledger.fields.company_code", "içe aktarma alan kataloğu (sütun adı), kayıt satırı değil; cari şablonunda tesis anlamı yok",
     ("/api/import/data-types",)),
    ("$.ozet.firma", "özet sayacı (kaç firma), kayıt satırı değil",
     ("/api/analiz/portfoy",)),
    ("$.rapor.kapsam.firma", "isteğin firma/dönem kapsam yankısı, kayıt satırı değil",
     ("/api/raporlar/alici-gorunumu",)),
    ("$.satirlar[].boyut", "kullanıcının rapor tanımının yankısı; tesis boyutunun sunulması sozluk:TABANLAR (P8)",
     ("/api/raporlar/calistir",)),
    ("$.satirlar[].hucreler.firma", "kullanıcının rapor tanımının yankısı; tesis boyutunun sunulması sozluk:TABANLAR (P8)",
     ("/api/raporlar/calistir",)),
    ("$.surec.basis.medyan_firma_id", "süreç medyanının referans firması (dayanak), kayıt satırı değil",
     ("/api/orders/{order_id}/process",)),
    ("$.talep.boyutlar[].dim", "boyut kataloğu satırı; tesis boyutunun sunulması sozluk: satırlarında denetlenir (P8)",
     ("/api/raporlar/katalog",)),
    ("$.tanim.suzgec.firma", "kullanıcının rapor tanımının yankısı; tesis boyutunun sunulması sozluk:TABANLAR (P8)",
     ("/api/raporlar/calistir",)),
    ("$.teklif.boyutlar[].dim", "boyut kataloğu satırı; tesis boyutunun sunulması sozluk: satırlarında denetlenir (P8)",
     ("/api/raporlar/katalog",)),
)
TESIS_ISTISNA = {
    **{f"yanki:{uc}@{yol}": gerekce for yol, gerekce, uclar in _YANKI_YOLLARI for uc in uclar},
    "excel:/api/import/template/{data_type}":
        "Açıklama sayfası sütun anlatır, cari şablonu firma düzeyinde; sipariş/talep/teklif şablonlarının dört kolonu "
        "test_t11a'da sınanır",
    # karar 2026-11-05: önceki teklif ekrandaki tesis süzgecinden bağımsız aranır, yetki gölge görünümde kalır
    "qr:app/services/analytics/onceki_durum.py:durum_dizini":
        "önceki teklif referansı firma ve tesis fark etmeksizin aranır (kullanıcı S1=A); kullanıcı yetkisi gölge görünümde uygulanır",
    "qr:app/services/analytics/icgoru.py:__init__":
        "firma bazlı kalem→teklif BAĞ dizini (_Teklifler), önbellek anahtarı (company_id, pencere) süzgeçsiz; süzülürse başka "
        "tesis teklifiyle bağlı kalem 'teklifsiz' görünür. Tesis süzgeci dizini tüketen tarafta uygulanır.",
    "qr:app/services/analytics/icgoru.py:_u_teklif_bandi":
        "ürün teklif bandı bilerek tüm görünür tekliflerden; yanıt kapsam_uygulandi=false ve NOT_TEKLIF_BANDI 'tesis süzgecinden "
        "bağımsız, tüm tekliflerden' der (KAPI kararı). Tesis yetkisi gölge görünümde uygulanır.",
}

# Hazır rapor başına karar (tasarım E): eklenir = tanımı tesis taşır (P8) · anlamsiz = kırılım yok, süzgeç ve yetkiye uyar.
_ANLAMSIZ = ("tek-kaynak", "yeni-tedarikci", "uzun-suredir", "en-cok-urun", "fiyat-artis", "nakliye-ayri-odenen", "onayci",
             "karne", "bulgular", "acik-riskler", "donem-ozeti-kisi", "acik-tedarikci", "acik-satinalmaci")
_EKLENIR = ("aylik-harcama", "kategori-tedarikci", "kategori-degisim", "doviz", "firma-harcama", "satinalmaci", "vade",
            "fatura-farki", "acik-firma", "birlestirme", "tedarikci-harcama", "urun-aralik", "farkli-fiyat", "parcali-alim",
            "kacan-tasarruf", "tasarruf", "teklifsiz-siparis", "nakliye-tedarikci", "en-ucuz-toplam", "sart-farki",
            "talepci", "donmeyen-talep", "talep-siparis-gun", "onay-bekleyen", "onayi-eksik", "otif", "teslim-durumu",
            "teslim-durumu-ay", "teslim-sozu", "geciken-acik", "faturasiz", "fatura-fiyat-sapmasi", "acik-gecikme",
            "acik-yaklasan", "kural-disi", "donem-ozeti", "siparis-aliskanligi", "siparis-aliskanligi-tedarikci",
            "acik-tesis", "tesis-harcama")
# Henüz tesis taşımayan "eklenir" raporları: rapor bitince buradan çıkar, kararı `_EKLENIR`de kalır. Boş = P8 rapor kapısı.
_RAPOR_BEKLEYEN = ()
TESIS_RAPOR_KARARI = {**{r: "eklenir" for r in _EKLENIR}, **{r: "anlamsiz" for r in _ANLAMSIZ}}

BEKLEYEN = {f"rapor:{r}": "P8" for r in _RAPOR_BEKLEYEN}


def _dokum(on_ek, ihlal):
    yol = os.environ.get("TESIS_DETEKTOR_DOKUM")
    if yol:
        with open(yol, "a", encoding="utf-8") as f:
            f.writelines(f"{k}\n" for k in sorted(ihlal))


def _karsilastir(on_ekler, ihlal):
    """Yeni ihlal ve bayat BEKLEYEN/ISTISNA satırı kırmızı. Tek karşılaştırma noktası."""
    _dokum(on_ekler, ihlal)
    kayitli_bek = {k for k in BEKLEYEN if k.startswith(on_ekler)}
    kayitli_ist = {k for k in TESIS_ISTISNA if k.startswith(on_ekler)}
    yeni = set(ihlal) - kayitli_bek - kayitli_ist
    bayat = (kayitli_bek | kayitli_ist) - set(ihlal)
    assert not yeni, "tesis tasimayan yeni yer (ekle ya da gerekceyle TESIS_ISTISNA): " + str(sorted(yeni))
    assert not bayat, "artik ihlal olmayan BEKLEYEN/ISTISNA satiri, sil: " + str(sorted(bayat))


# ── JSON + Excel: gezgin her GET ucunu gezer ─────────────────────────────────

EXCEL_BASLIK_ARAMA_SATIRI = 30
EXCEL_DAYANAK_SAYFASI = "Dayanak"     # bilinçli istisna: "Firma | A01" süzgeç yankısı (etiket + değer), başlık satırı değil; veri sonraki sayfada
EXCEL_FIRMA_BASLIKLARI = {"firma", "firma kodu", "firma adı", "firma adi", "şirket", "sirket"}
EXCEL_TESIS_ADLARI = {"tesis", "tesis adı", "tesis adi"}


def _dict_yollari(x, yol="$"):
    """Yanıtın HER derinliğindeki dict'ler: (yol, dict). Liste indisi yola girmez (`$.rows[]`)."""
    if isinstance(x, dict):
        yield yol, x
        for k, v in x.items():
            yield from _dict_yollari(v, f"{yol}.{k}")
    elif isinstance(x, list):
        for v in x:
            yield from _dict_yollari(v, f"{yol}[]")


def _kucuk(x) -> str:
    return str(x).replace("İ", "i").lower()


def _firma_anahtari_mi(k, v) -> bool:
    ad = _kucuk(k)
    if ad in FIRMA_YANLIS_POZITIF or (ad == FIRMA_LISTE_ANAHTARI and not isinstance(v, list)):
        return False
    return any(kalip in ad for kalip in FIRMA_KALIPLARI) or (ad in FIRMA_DEGERLI_ANAHTARLAR and _kucuk(v) == "firma")


def _tesis_tasir(s) -> bool:
    return any(TESIS_KALIBI in _kucuk(k) and _kucuk(k) not in TESIS_YANLIS_POZITIF for k in s)


def json_siniflandir(govde, uc=None):
    """(ihlal yolları, kullanılan `yanki:` satırları, firma taşıyan tüm dict yolları): her derinlikte, tekil yanıt dahil.
    Yol anahtara kadar iner (`$.basis.period.company_id`): istisnalı bir dict'e eklenen YENİ anahtar da yeni yoldur."""
    ihlal, yanki, firmali = set(), set(), set()
    for yol, s in _dict_yollari(govde):
        anahtarlar = [k for k, v in s.items() if _firma_anahtari_mi(k, v)]
        if not anahtarlar:
            continue
        firmali.add(yol)
        if _tesis_tasir(s):
            continue
        for k in anahtarlar:
            satir = f"yanki:{uc}@{yol}.{k}"
            if satir in TESIS_ISTISNA:
                yanki.add(satir)
            else:
                ihlal.add(f"{yol}.{k}")
    return ihlal, yanki, firmali


def json_ihlali(govde, uc=None) -> bool:
    return bool(json_siniflandir(govde, uc)[0])


def etiket_ihlali(govde) -> bool:
    """Satırda tesis etiketi var ama firma kodu yok: tek başına tesis kodu göstermek yasak."""
    sabit = {"Tesis atanmamış", "Karışık"}     # etiket değil kova adı
    return any(isinstance(s.get("tesis"), str) and " / " not in s["tesis"] and s["tesis"] not in sabit
               for _, s in _dict_yollari(govde))


# Firma özeti sayfası: satırda tesis yok, sütun açılmaz. Anahtar `excel:<yol>#<sayfa>`, gerekçe zorunlu, bayat satır kırmızı.
EXCEL_SAYFA_ISTISNA = {
    "excel:/api/export/performans.xlsx#Firmaya göre tam teslim": "firma başına tek özet satırı; tesis kırılımı bu sayfada yok",
    "excel:/api/export/kesfet.xlsx#Kırılım": "firma ekseninde kırılım satırı firma özetidir; tesis ayrı boyut olarak seçilir",
    # Tek rota çok çıktı üretir: istisna raporu/tabanı adıyla tutar (`_excel_kimlik`), aynı rotanın öbür çıktısını örtmez.
    "excel:/api/raporlar/hazir/{hazir_id}.xlsx@acik-firma#Rapor": "firma başına kuyruk özeti; tesis karşılığı kapılı ikiz rapor acik-tesis",
    "excel:/api/raporlar/excel@firma#Rapor": "firma tabanı: her satır firma özetidir, satırın tek tesisi yok; tesis kırılımı `taban: tesis`",
    "excel:/api/raporlar/excel@firma#Ara toplamlar": "firma tabanının ara toplam sayfası: `Rapor` ile aynı sütunlar (`export._build`), satırın tek tesisi yok",
    "excel:/api/raporlar/hazir/{hazir_id}.xlsx@firma-harcama#Veri yok": "`Sayı | Neden` listesi; sayının adı Firma, sütun başlığı değil",
}


def _excel_kimlik(path, deger, q) -> str:
    if path == "/api/raporlar/hazir/{hazir_id}.xlsx":
        return f"{path}@{deger}"
    if path == "/api/raporlar/excel" and "rapor_id" not in q:      # tanımsız istek varsayılan tanımı çalıştırır (firma tabanı)
        from app.routers.raporlar import VARSAYILAN
        tanim = json.loads(q["tanim"]) if q.get("tanim") else VARSAYILAN
        return f"{path}@{tanim.get('taban')}"
    return path


def excel_ihlali(icerik: bytes) -> bool:
    return bool(excel_ihlal_sayfalari(icerik))


def excel_ihlal_sayfalari(icerik: bytes) -> set:
    ihlal = set()
    wb = openpyxl.load_workbook(io.BytesIO(icerik), read_only=True)
    for ws in wb.worksheets:
        if ws.title == EXCEL_DAYANAK_SAYFASI:
            continue
        for satir in ws.iter_rows(min_row=1, max_row=EXCEL_BASLIK_ARAMA_SATIRI, values_only=True):
            hucreler = {_kucuk(v).strip() for v in satir if v is not None}
            if hucreler & EXCEL_FIRMA_BASLIKLARI and not ("tesis kodu" in hucreler and hucreler & EXCEL_TESIS_ADLARI):
                ihlal.add(ws.title)
    return ihlal


def _tesis_ekle(db_path):
    """Gezginin seed'ine tesis: kapı açık, A ve B'de aynı `01`; yanıttaki etiket de denetlensin."""
    c = sqlite3.connect(db_path)
    c.executemany("INSERT INTO tesisler(id, company_id, tesis_kodu, tesis_anahtari) VALUES(?, ?, '01', '01')",
                  ((100, A), (200, B)))
    c.execute("UPDATE order_items SET tesis_id = 100 WHERE order_id IN (SELECT id FROM purchase_orders WHERE company_id = ?)",
              (A,))
    c.execute("UPDATE order_items SET promised_date = '2020-01-15'")   # gecikmiş kalem satırı oluşsun (boş liste geçti sayılmaz)
    c.execute("UPDATE settings SET value = 'acik' WHERE key = 'tesis_boyutu'")
    c.commit()
    c.close()


# Boş dönen uç geçti sayılmasın: bu uçlar gezintide belirtilen yolda firma taşıyan gerçek satır döndürmeli.
VERI_KANITI = {
    "/api/analiz/gecikmis-kalem": "$.satirlar[]",
    "/api/ara": "$.gruplar[].sonuclar[]",
    "/api/karsilastir/tesis": "$.sutunlar[]",
    "/api/orders/{order_id}": "$.order",
    "/api/talepler/{req_id}": "$.talep",
    "/api/analytics/product/{product_id}": "$.recent_orders[]",
    "/api/analytics/product/{product_id}/siparisler": "$.data[]",
    "/api/products/{product_id}/teklifler": "$.data[]",
    "/api/products/{product_id}/fiyat-gecmisi": "$.seriler[]",
    "/api/icgoru/kalem/{item_id}/fiyat-dagilimi": "$.noktalar[]",
    "/api/icgoru/firma/{company_id}/profil": "$",
    "/api/ekip/kisi/{kisi_id}": "$.isler.satirlar[]",
    "/api/suppliers/{supplier_id}": "$.company_breakdown[]",
    "/api/auth/me": "$",
    "/api/auth/profiller": "$.profiller[]",
    "/api/auth/profiller/{pid}": "$",
    "/api/auth/users": "$[]",
}
ACIK_KIRILIM = "/api/acik-siparisler/kirilim"


def _acik_kirilim_ihlali(admin) -> set:
    """Kırılım satırı `ad`/`anahtar` taşır, firma anahtarı yok; anahtar taraması görmez. Firma kırılımı veri döndürüp tesis
    kırılımı sunulmuyorsa ihlal."""
    firma = admin.get(ACIK_KIRILIM, params={"kirilim": "firma"})
    assert firma.status_code == 200 and firma.json()["satirlar"], "firma kirilimi veri dondurmuyor"
    return set() if admin.get(ACIK_KIRILIM, params={"kirilim": "tesis"}).status_code == 200 else {f"json:{ACIK_KIRILIM}"}


def test_json_ve_excel_firma_olan_tesis_tasir(ortam, db_path):  # noqa: F811
    admin, _ = ortam
    _tesis_ekle(db_path)
    ihlal, gezilen, firmali, kullanilan_sayfa = set(), 0, {}, set()
    for path, _ad, _url, q, r, _b, deger in _gez(admin):
        if r.status_code != 200:
            continue
        gezilen += 1
        ct = r.headers.get("content-type", "")
        if "spreadsheetml" in ct:
            anahtarlar = {f"excel:{_excel_kimlik(path, deger, q)}#{s}" for s in excel_ihlal_sayfalari(r.content)}
            kullanilan_sayfa |= anahtarlar & set(EXCEL_SAYFA_ISTISNA)
            if anahtarlar - set(EXCEL_SAYFA_ISTISNA):
                ihlal.add(f"excel:{path}")
        elif "json" in ct:
            govde = r.json()
            yollar, yanki, dolu = json_siniflandir(govde, path)
            firmali.setdefault(path, set()).update(dolu)
            ihlal |= yanki
            if yollar:
                ihlal.add(f"json:{path}")
                _dokum(("json:",), {f"{path} @ {y}" for y in yollar})
            if etiket_ihlali(govde):
                ihlal.add(f"etiket:{path}")
    assert gezilen > 200, f"gezgin az uc gezdi: {gezilen}"     # boş gezinti sahte yeşil olmasın
    eksik = {p: y for p, y in VERI_KANITI.items() if y not in firmali.get(p, ())}
    assert not eksik, f"uc gezintide firma tasiyan veri dondurmedi: {eksik}"
    ihlal |= _acik_kirilim_ihlali(admin)
    assert all(EXCEL_SAYFA_ISTISNA.values()), "sayfa istisnasi gerekcesiz"
    assert kullanilan_sayfa == set(EXCEL_SAYFA_ISTISNA), f"bayat sayfa istisnasi: {set(EXCEL_SAYFA_ISTISNA) - kullanilan_sayfa}"
    _karsilastir(("json:", "excel:", "etiket:", "yanki:"), ihlal)


@pytest.mark.parametrize("q", [{"dim": "tesis"}, {"dim": "firma", "dim2": "tesis"}])
def test_kirilim_etiketi_firma_kodlu(ortam, db_path, q):  # noqa: F811
    admin, _ = ortam
    _tesis_ekle(db_path)
    j = admin.get("/api/analytics/breakdown", params=q).json()
    satirlar = j["columns"] if "dim2" in q else j["rows"]
    etiketler = [s["label"] for s in satirlar if s["kind"] == "deger"]
    assert etiketler and all(" / " in e for e in etiketler), etiketler


# ── Merkez sözlükler ─────────────────────────────────────────────────────────

def test_merkez_sozlukler_firma_varsa_tesis_var():
    from app.services import rapor_motoru as rm, tablo_filtre as tf
    from app.services.analytics.acik_siparis import KIRILIMLAR
    from app.services.capabilities import KAPILI_DIMS, STANDARD_DIMS
    assert "tesis" in KAPILI_DIMS
    ihlal = set()
    for ad, sozluk in (("STANDARD_DIMS", STANDARD_DIMS), ("KIRILIMLAR", KIRILIMLAR), ("TABANLAR", rm.TABANLAR),
                       ("TEKLIF_BOYUTLAR", rm.TEKLIF_BOYUTLAR), ("TALEP_BOYUTLAR", rm.TALEP_BOYUTLAR)):
        assert "firma" in sozluk, ad                   # sözlük adı/biçimi değişirse detektör sessizce boşalmasın
        if "tesis" not in sozluk:
            ihlal.add(f"sozluk:{ad}")
    for tablo, sutunlar in tf.STANDART.items():
        adlar = {s.anahtar for s in sutunlar}
        if adlar & {"company_code", "company_name"} and not adlar & {"tesis", "tesis_id", "tesis_kodu"}:
            ihlal.add(f"sozluk:tablo_filtre:{tablo}")
    _karsilastir(("sozluk:",), ihlal)


# ── Hazır raporlar ───────────────────────────────────────────────────────────

def test_her_hazir_rapor_kararli_eklenir_tesis_tasir():
    from app.services.hazir_raporlar import RAPORLAR
    kimlikler = {r.id: r for r in RAPORLAR}
    assert set(kimlikler) == set(TESIS_RAPOR_KARARI), "hazir rapor karari eksik/fazla"
    _karsilastir(("rapor:",), {f"rapor:{k}" for k, karar in TESIS_RAPOR_KARARI.items()
                               if karar == "eklenir" and "tesis" not in repr(kimlikler[k]).lower()})


# ── Kaynak taraması ──────────────────────────────────────────────────────────

class _QrTarayici(ast.NodeVisitor):
    """`po_filter(..., alias="q"|"r", alanlar=())`: istek süzgecini almayan teklif/talep çağrısı."""

    def __init__(self):
        self.yigin, self.bulunan = [], set()

    def _islev(self, node):
        self.yigin.append(node.name)
        self.generic_visit(node)
        self.yigin.pop()

    visit_FunctionDef = visit_AsyncFunctionDef = _islev

    def visit_Call(self, node):
        if getattr(node.func, "id", getattr(node.func, "attr", "")) == "po_filter":
            kw = {k.arg: k.value for k in node.keywords}
            alias, alanlar = kw.get("alias"), kw.get("alanlar")
            if (isinstance(alias, ast.Constant) and alias.value in ("q", "r")
                    and isinstance(alanlar, ast.Tuple) and not alanlar.elts):
                self.bulunan.add(self.yigin[-1] if self.yigin else "<modul>")
        self.generic_visit(node)


def _py_dosyalari():
    for yol in sorted((KOK / "app").rglob("*.py")):
        yield yol, yol.relative_to(KOK).as_posix()


def test_q_r_cagrilari_tesis_suzgecini_alir():
    ihlal = set()
    for yol, goreli in _py_dosyalari():
        t = _QrTarayici()
        t.visit(ast.parse(yol.read_text(encoding="utf-8")))
        ihlal |= {f"qr:{goreli}:{ad}" for ad in t.bulunan}
    _karsilastir(("qr:",), ihlal)


_ETIKET_RE = re.compile(r"tesis_kodu\s*\|\||\|\|\s*(\w+\.)?tesis_kodu")


def test_tesis_etiketi_yalniz_tek_yardimcidan():
    disarida = [goreli for yol, goreli in _py_dosyalari()
                if goreli != "app/services/tesis.py" and _ETIKET_RE.search(yol.read_text(encoding="utf-8"))]
    assert not disarida, f"tesis etiketi tesis_etiket_sql disinda uretiliyor: {disarida}"


def test_web_tesis_detektoru():
    dosya = KOK / "web" / "src" / "test" / "tesis-sutun-detektor.test.tsx"
    _karsilastir(("web:",), set() if dosya.exists() else {"web:tesis-sutun-detektor"})


# ── Defterin kendisi ─────────────────────────────────────────────────────────

def test_bekleyen_defteri_gecerli():
    assert not BEKLEYEN, "teslim kapisi: BEKLEYEN bos olmali"
    assert set(BEKLEYEN.values()) <= PAKETLER
    assert all(k.startswith(ON_EKLER) for k in {*BEKLEYEN, *TESIS_ISTISNA})
    assert not set(BEKLEYEN) & set(TESIS_ISTISNA)
    assert all(str(v).strip() for v in TESIS_ISTISNA.values())
    # düğüm adı ya da uç düzeyinde örtme geri gelmesin: JSON istisnası yalnız tam yol
    assert not [k for k in TESIS_ISTISNA if k.startswith("json:") or (k.startswith("yanki:") and "@$" not in k)]


@pytest.mark.parametrize("govde, ihlal", [
    ({"rows": [{"company_id": 1, "x": 1}]}, True),
    ({"a": {"b": [{"firma": "A"}]}}, True),
    ({"rows": [{"company_id": 1, "tesis_id": None}]}, False),
    ({"rows": [{"firma": "A", "tesis": "A01 / 01"}]}, False),
    ({"basis": {"company_id": 1}}, True),       # düğüm adı artık örtmez
    ([{"id": 1}], False),
    # derin ve tekil: firma anahtarı liste satırında değil
    ({"company_id": 1}, True),
    ({"order": {"company_code": "A01"}}, True),
    ({"talep": {"firma": "A"}}, True),
    ({"talep": {"firma": "A", "tesis_id": None}}, False),
    ({"gruplar": [{"sonuclar": [{"firma_kodu": "A01"}]}]}, True),
    ({"a": [{"b": {"c": {"firma_id": 1}}}]}, True),
    # firma yetki listesi: liste değer firma taşır, sayı taşımaz; `tesisler`/`tum_tesisler` karşılar
    ({"firmalar": [{"id": 1}]}, True),
    ({"firmalar": [{"id": 1}], "tum_tesisler": 1}, False),
    ({"firmalar": 3}, False),
    # yankı adla örtmez: uçsuz sınıflandırmada her yol ihlaldir (tam yol istisnası test_yanki_yalniz_tam_yolu_orter)
    ({"basis": {"period": {"company_id": 1}}}, True),
    ({"a": {"basis": {"kapsam": {"company_id": 1}}}}, True),
    ({"basis": {"tablo": [{"firma_id": 1}]}}, True),
    ({"kapsam": {"firma": "A"}, "rows": [{"firma": "A"}]}, True),
])
def test_json_siniflandirici(govde, ihlal):
    assert json_ihlali(govde) is ihlal


def _xlsx(*satirlar, sayfa=None):
    k = openpyxl.Workbook()
    if sayfa:
        k.active.title = sayfa
    for s in satirlar:
        k.active.append(s)
    b = io.BytesIO()
    k.save(b)
    return b.getvalue()


def test_excel_siniflandirici():
    assert excel_ihlali(_xlsx(["Firma Kodu", "Tutar"], ["A01", 1])) is True
    assert excel_ihlali(_xlsx(["Dayanak"], ["Firma", "Tesis Kodu", "Tesis"])) is False
    assert excel_ihlali(_xlsx(["Tedarikci", "Tutar"])) is False


# ── Öz sınama: detektörün körlüğü geri gelmesin (Tur 77 taze göz denetimi) ───

_DOLGU = [["Not"]] * 15       # başlık 16. satırda


@pytest.mark.parametrize("satirlar, ihlal", [
    ([["Firma Adı", "Tutar"]], True),
    ([["FİRMA ADI", "Tutar"]], True),
    ([["Şirket", "Tutar"]], True),
    ([*_DOLGU, ["Firma", "Tutar"]], True),                  # 16. satırdaki başlık
    ([["Not"]] * 29 + [["Firma Kodu"]], True),              # arama sınırı: 30. satır
    ([["Not"]] * 30 + [["Firma Kodu"]], False),
    ([["Firma Adı", "Tesis Kodu", "Tesis Adı"]], False),
    ([*_DOLGU, ["Firma", "Tesis Kodu", "Tesis"]], False),
    ([["Firma", "Tesis"]], True),                           # kodsuz tesis etiketi karşılamaz
])
def test_oz_sinama_excel_baslik(satirlar, ihlal):
    assert excel_ihlali(_xlsx(*satirlar)) is ihlal


def test_oz_sinama_excel_dayanak_istisnasi_yalniz_dayanak_sayfasinda():
    yanki = ["Firma", "A01"]
    assert excel_ihlali(_xlsx(yanki, sayfa=EXCEL_DAYANAK_SAYFASI)) is False
    assert excel_ihlali(_xlsx(yanki, sayfa="Veri")) is True


@pytest.mark.parametrize("satir", [
    {"firma_ad": "A"}, {"sirket": "A"}, {"Şirket": "A"}, {"company_label": "A"}, {"FİRMA_ADI": "A"}, {"companies": [1]},
    {"kirilim": "firma", "ad": "A", "anahtar": "1"}, {"boyut": "firma", "ad": "A"}, {"dim": "firma", "ad": "A"}, {"dim2": "firma", "ad": "A"},
])
def test_oz_sinama_firma_satiri_kalipla_yakalanir(satir):
    assert json_ihlali({"rows": [satir]}) is True
    assert json_ihlali({"rows": [{**satir, "tesis_kodu": "01"}]}) is False


@pytest.mark.parametrize("satir, ihlal", [
    ({"kirilim": "tesis", "ad": "A"}, False),
    ({"dim": "tedarikci", "ad": "A"}, False),
    *[({k: 1}, False) for k in FIRMA_YANLIS_POZITIF],
    *[({"company_id": 1, k: 1}, True) for k in TESIS_YANLIS_POZITIF],     # sayaç satırı tesise bağlamaz
])
def test_oz_sinama_yanlis_pozitif_gerekceli(satir, ihlal):
    assert json_ihlali({"rows": [satir]}) is ihlal


def test_yanki_yalniz_tam_yolu_orter():
    kpis, yol = "/api/analytics/kpis", {"basis": {"period": {"company_id": 1}}}
    assert f"yanki:{kpis}@$.basis.period.company_id" in TESIS_ISTISNA
    assert json_siniflandir(yol, kpis)[:2] == (set(), {f"yanki:{kpis}@$.basis.period.company_id"})
    assert json_ihlali(yol, "/api/baska-uc") is True                                     # başka uç örtülmez
    assert json_siniflandir({"basis": {"kapsam": {"company_id": 1}}}, kpis)[0] == {"$.basis.kapsam.company_id"}   # aynı düğüm, yeni yol
    assert json_siniflandir({"basis": {"period": {"company_id": 1, "firma_ad": "A"}}}, kpis)[0] == {"$.basis.period.firma_ad"}   # aynı dict


def _detay_koy(rows):
    for s in rows:
        s["detail"] = {"firma": "Firma A"}
    assert rows, "bos satirla ozsinama gecmis sayilmaz"


# Taze göz denetiminin yeşil geçen mutasyonları: gerçek yanıta firma satırı eklenir, üretim koduna dokunulmaz.
FIRMA_MUTASYONLARI = [
    ("/api/analytics/kpis", {}, lambda g: g["basis"].update(en_buyuk_firma={"firma": "Firma A", "tutar": 1}),
     "$.basis.en_buyuk_firma.firma"),
    ("/api/capabilities", {}, lambda g: g.setdefault("labels", {}).update(company_name="Firma A"), "$.labels.company_name"),
    ("/api/analytics/tesisler", {}, lambda g: g.update(detail={"firma": "Firma A"}), "$.detail.firma"),
    ("/api/analytics/breakdown", {"dim": "tesis"}, lambda g: _detay_koy(g["rows"]), "$.rows[].detail.firma"),
    ("/api/settings/veri/durum", {}, lambda g: g.update(firma_harcama=[{"firma": "Firma A", "tutar": 1}]),
     "$.firma_harcama[].firma"),
    ("/api/raporlar/calistir", {"tanim": json.dumps(RAPOR_TANIMLARI[0])},
     lambda g: g.update(firma_harcama=[{"firma": "Firma A", "tutar": 1}]), "$.firma_harcama[].firma"),
]


def test_oz_sinama_gercek_yanita_eklenen_firma_satiri_ihlal(ortam, db_path):  # noqa: F811
    admin, _ = ortam
    _tesis_ekle(db_path)
    for uc, q, mutasyon, yol in FIRMA_MUTASYONLARI:
        r = admin.get(uc, params=q)
        assert r.status_code == 200, (uc, r.text[:200])
        govde = r.json()
        assert not json_siniflandir(govde, uc)[0], uc            # bugün temiz: mutasyonu bulan sınıflandırıcıdır
        assert f"json:{uc}" not in BEKLEYEN, uc                  # uç düzeyi defter satırı mutasyonu maskelemesin
        mutasyon(govde)
        assert yol in json_siniflandir(govde, uc)[0], uc


def test_etiket_siniflandirici():
    assert etiket_ihlali({"tesis_id": 1, "tesis": "01"}) is True
    assert etiket_ihlali({"order": {"tesis": "01"}}) is True
    assert etiket_ihlali({"rows": [{"tesis_id": 1, "tesis": "01"}]}) is True
    assert etiket_ihlali({"rows": [{"tesis_id": 1, "tesis": "A01 / 01"}]}) is False
