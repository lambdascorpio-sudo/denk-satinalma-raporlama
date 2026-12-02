"""Tur 32-C — UÇ × EKRAN MATRİSİ detektörü (DENETIM-32A bulgu 2: ekran kapısı veri sınırı değildi).

Her GET veri ucu × her TEK ekranlı profil (+ ekransız profil): beklenen açık/kapalı durumu KODDAN DEĞİL, aşağıdaki
AYRI beklenti listesinden (BEKLENEN) okunur. Liste web/src taraması ile yazıldı (Tur 32-C): bir uç YALNIZ onu
gerçekten çağıran ekranlara açıktır; kayıt çekmecesi zinciri (sipariş/tedarikçi/ürün/kalem/firma/karşılaştır) onu
açabilen ekranların birleşimine (CEKMECE). KPI, trend, risk, uyum, karne listesi çekmece kümesine GİRMEZ.
Eşlemeye yeni uç eklenince ya da bir ucun ekranı değişince bu liste de bilerek güncellenmelidir (yoksa KIRMIZI).
Ayrıca arayüzün UC_EKRANLARI tablosu (web/src/auth/yetki.tsx) sunucuyla aynı mı denetlenir. Veriler uydurma."""
import os
import re

import pytest
from fastapi.routing import APIRoute

from app import yetki_profili as YP
from tests import test_firma_yetki_detektor as D
from tests.test_t32a_yetki_profilleri import _istemci, _kullanici, _profil

ORTAK = "ORTAK"
# Kayıt çekmecesi açan ekranlar (Raporlar çekmece açmaz; Ekip kişi çekmecesi › İşler › sipariş çekmecesi açar)
CEKMECE = frozenset({"ozet", "bulgular", "risk", "siparisler", "acik_siparisler", "talepler", "tedarikciler", "urunler",
                     "teklifler", "analizler", "ekip"})   # Tur 47-L: Açık siparişler · 47-O: Talepler (talep çekmecesi)
TEK_EKRANLAR = ("ozet", "bulgular", "risk", "siparisler", "acik_siparisler", "talepler", "tedarikciler", "urunler", "teklifler", "analizler", "ekip",
                "raporlar", "yonetici")


def XL(ekranlar):
    """Excel ucu: ekran VE export.excel (matristeki her profilde export.excel açık)."""
    return frozenset(ekranlar)


# Uç → onu açan ekranlar. ORTAK = oturum yeter. Yönetim (require_admin) uçları matrise girmez.
BEKLENEN = {
    "GET /api/auth/me": ORTAK,
    "GET /api/auth/ekranlar": ORTAK,
    "GET /api/auth/kurulum": ORTAK,            # Tur 94-C: ilk açılış kurulumu, oturumsuz
    "GET /api/surum": ORTAK,                   # Tur 94-B: sürüm ucu, veri taşımaz
    "GET /api/orders/": {'risk', 'siparisler'},
    "GET /api/orders/types/list": {'siparisler'},
    "GET /api/orders/items": {'siparisler'},
    "GET /api/orders/{order_id}": CEKMECE,
    "GET /api/orders/{order_id}/process": CEKMECE,
    "GET /api/orders/{order_id}/teklif-karsilastirma": CEKMECE,
    "GET /api/orders/{order_id}/onay-akisi": CEKMECE,
    "GET /api/orders/{order_id}/tedarikci-gecmisi": CEKMECE,   # T36B: sipariş çekmecesi › Tedarikçi geçmişi
    "GET /api/talepler/{req_id}": CEKMECE,                     # T36B: talep çekmecesi (çekmece zinciri)
    # Mesaj 30: Talepler listesi + Excel (Kayıtlar › Talepler) · tablo kataloğu / değer listesi / varsayılan görünüm
    # (Kayıtlar ekranlarından biri; tablonun kendi ekranı uçta ayrıca — kapalıysa 404)
    # Tur 47-O: Talepler kendi ekran anahtarı (yalnız TaleplerPage çağırır)
    "GET /api/talepler/": {'talepler'}, "GET /api/export/talepler.xlsx": XL({'talepler'}),
    "GET /api/tablolar/{tablo}/sutunlar": {'siparisler', 'talepler', 'tedarikciler', 'urunler', 'teklifler'},
    "GET /api/tablolar/{tablo}/degerler": {'siparisler', 'talepler', 'tedarikciler', 'urunler', 'teklifler'},
    "GET /api/tablolar/{tablo}/varsayilan-gorunum": {'siparisler', 'talepler', 'tedarikciler', 'urunler', 'teklifler'},
    "GET /api/orders/export/csv": XL({'siparisler'}),
    "GET /api/orders/stats/overview": {'siparisler'},
    # Tur 47-F (Mesaj 36): Açık siparişler — Siparişler ekranıyla açılır (yetki_profili.py _UC_EKRAN, web YOL_EKRAN)
    "GET /api/acik-siparisler/": {'acik_siparisler'},          # Tur 47-L: kendi ekran anahtarı
    "GET /api/acik-siparisler/liste": {'acik_siparisler'},
    "GET /api/acik-siparisler/excel": XL({'acik_siparisler'}),
    "GET /api/acik-siparisler/kirilim": {'acik_siparisler'},   # Tur 48-R hazır rapor kaynağı (kuyruk kırılımı)
    "GET /api/acik-siparisler/tablo/sutunlar": {'acik_siparisler'},   # Tur 48-E: sayfanın kendi kalem kataloğu
    "GET /api/acik-siparisler/tablo/degerler": {'acik_siparisler'},
    "GET /api/suppliers/": {'risk', 'tedarikciler'},
    "GET /api/suppliers/{supplier_id}": CEKMECE,
    "GET /api/suppliers/{supplier_id}/scorecard": CEKMECE,
    "GET /api/suppliers/{supplier_id}/teklifler": CEKMECE,
    "GET /api/suppliers/{supplier_id}/quotes": CEKMECE,
    "GET /api/suppliers/{supplier_id}/fiyat-endeksi": CEKMECE,
    "GET /api/suppliers/{supplier_id}/zenginlik": CEKMECE,
    "GET /api/suppliers/{supplier_id}/urunler": CEKMECE,   # Tur 35-D: çekmece › Ürünler sayfalı
    "GET /api/analytics/companies": ORTAK,
    "GET /api/analytics/tesisler": ORTAK,   # Tur 77: tesis listesi (firma listesi emsali)
    "GET /api/analytics/kpis": {'analizler', 'ozet'},
    "GET /api/analytics/monthly-trend": {'analizler', 'ozet'},
    "GET /api/analytics/veri-tazeligi": {'ozet', 'acik_siparisler'},   # Tur 74 veri eski şeridi
    "GET /api/analytics/nakliye": {'analizler', 'ozet'},
    "GET /api/analytics/pareto": {'analizler', 'ozet'},
    "GET /api/analytics/kraljic": {'analizler', 'ozet'},
    "GET /api/analytics/supplier-scorecard": {'analizler', 'tedarikciler'},
    "GET /api/analytics/supplier-spend": {'analizler', 'ozet', 'risk'},
    "GET /api/analytics/sankey": {'analizler', 'ozet'},
    "GET /api/analytics/lead-time": {'analizler', 'ozet', 'risk'},
    "GET /api/analytics/three-way-match/{order_id}": {'siparisler'},
    "GET /api/analytics/risk": {'analizler', 'ozet', 'risk'},
    "GET /api/analytics/supplier-segments": {'analizler', 'ozet', 'risk'},
    "GET /api/analytics/payments": {'analizler', 'ozet', 'risk'},
    "GET /api/analytics/activity-feed": {'analizler', 'ozet', 'risk'},
    "GET /api/analytics/firm-discipline": {'analizler', 'ozet', 'risk'},
    "GET /api/analytics/requestor-activity": {'analizler', 'ozet', 'risk'},
    "GET /api/analytics/approval-process": {'analizler', 'ozet', 'risk'},
    "GET /api/analytics/uyum": {'analizler', 'ozet', 'risk'},
    "GET /api/analytics/risky-suppliers": {'analizler', 'ozet', 'risk'},
    "GET /api/analytics/lead-time-karne": {'analizler', 'ozet', 'risk'},
    "GET /api/analytics/teslim-sozu": {'analizler', 'ozet', 'risk'},   # Tur 42 K1 (yetki_profili.py:133)
    "GET /api/analytics/parcali-alim": {'analizler', 'ozet', 'risk'},   # Tur 42 K1
    "GET /api/analytics/teslim-durumu": {'analizler', 'ozet', 'risk'},   # Tur 48-R hazır rapor kaynağı
    # Tur 48-S (KAPI B1): ürün + tedarikçi adı döndürür → parcali-alim ile aynı kapı; yalnız Raporlar yetmez
    "GET /api/analytics/siparis-aliskanligi": {'analizler', 'ozet', 'risk'},
    "GET /api/analytics/stock-delay": {'analizler', 'ozet', 'risk'},
    "GET /api/analytics/category-spend": {'analizler', 'ozet', 'risk'},
    "GET /api/analytics/product/{product_id}": CEKMECE,
    "GET /api/analytics/product/{product_id}/siparisler": CEKMECE,   # Tur 35-D: ürün › Siparişler sayfalı
    "GET /api/analytics/breakdown": {'analizler', 'ozet', 'risk'},
    "GET /api/import/runs": {'iceri_aktar'},
    "GET /api/import/runs/{run_id}": {'iceri_aktar'},
    "GET /api/import/runs/{run_id}/yeniler": {'iceri_aktar'},   # Tur 36-D2: Yükleme çekmecesi Yeni / Yeni tedarikçiler
    "GET /api/import/data-types": {'iceri_aktar'},
    "GET /api/import/template/{data_type}": {'iceri_aktar'},
    "GET /api/import/ogrenilen": {'iceri_aktar'},
    "GET /api/import/paket/{paket}": {'iceri_aktar'},
    "GET /api/import/paket-kayit/{kimlik}": {'iceri_aktar'},
    "GET /api/settings/yayin": {'ayarlar'},
    "GET /api/settings/denetim": {'ayarlar'},
    "GET /api/settings/": {'ayarlar'},
    "GET /api/settings/templates": {'ayarlar'},
    "GET /api/settings/veri/durum": {'ayarlar'},
    "GET /api/settings/veri/ilerleme": {'ayarlar'},
    "GET /api/settings/anahtar-cakisma": {'ayarlar'},
    "GET /api/settings/backups": {'ayarlar'},
    "GET /api/settings/sozluk": CEKMECE,
    "GET /api/settings/nakliye/oneri": {'ayarlar'},
    "GET /api/settings/grup-vkn": {'ayarlar'},       # Tur 80-A: Ayarlar › Tanımlar › Grup VKN (uç ayrıca require_admin)
    "GET /api/settings/birim-esleme": {'ayarlar'},   # Tur 42: Ayarlar › Birim eşleme (uç ayrıca require_admin)
    "GET /api/settings/tesisler": {'ayarlar'},       # Tur 78: Ayarlar › Tanımlar › Tesisler, Tanımlar kapısı
    "GET /api/settings/veri/sifirlama": {'ozet'},
    "GET /api/categories/": {'ayarlar'},
    "GET /api/categories/kategorisiz": {'ayarlar'},   # Tur 53 P0b
    "GET /api/ayarlar/kurallar": {'ayarlar'},         # Tur 53 P0b (Mesaj 38)
    "GET /api/ayarlar/bekleyen": {'ayarlar'},
    "GET /api/veri-duzeltme/ozet": {'ayarlar'},
    "GET /api/veri-duzeltme/elle": {'ayarlar'},
    "GET /api/veri-duzeltme/elle/grup": {'ayarlar'},
    "GET /api/veri-duzeltme/kayit": {'ayarlar'},
    "GET /api/veri-duzeltme/benzer": {'ayarlar'},
    "GET /api/quotes/comparisons": {'teklifler'},
    "GET /api/quotes/savings": {'teklifler'},
    "GET /api/quotes/comparisons/{key}": {'teklifler'},
    "GET /api/quotes/summary": {'teklifler'},
    "GET /api/quotes/donem-ozeti": {'teklifler'},   # Tur 41 A — Dönem satınalma özeti (yetki_profili.py:167)
    "GET /api/export/orders.xlsx": XL({'siparisler'}),
    "GET /api/export/order-items.xlsx": XL({'siparisler'}),
    "GET /api/export/suppliers.xlsx": XL({'tedarikciler'}),
    "GET /api/export/quotes.xlsx": XL({'teklifler'}),
    "GET /api/export/savings.xlsx": XL({'teklifler'}),
    "GET /api/export/products.xlsx": XL({'urunler'}),
    "GET /api/export/ozet.xlsx": XL({'ozet'}),        # Tur 52b P2: Özet panosu Excel (her kart ayrı sayfa)
    # Tur 60-A: pano Excel'leri — Nakliye / Veri kapsamı sayfaları Analizler altında; Yönetici gizli ekranı
    "GET /api/export/nakliye.xlsx": XL({'analizler'}), "GET /api/export/veri-kapsami.xlsx": XL({'analizler'}),
    "GET /api/export/yonetici.xlsx": XL({'yonetici'}),
    # Tur 60-A2: Yönetici › Pazarlık kartı / Kategori paneli Excel'i — gizli ekran + Excel izni
    "GET /api/export/yonetici/pazarlik/{supplier_id}.xlsx": XL({'yonetici'}),
    "GET /api/export/yonetici/kategori/{category_id}.xlsx": XL({'yonetici'}),
    "GET /api/export/risk.xlsx": XL({'risk'}),
    "GET /api/export/teklif-karsilastirma/{order_id}.xlsx": XL(CEKMECE),
    "GET /api/export/products/{product_id}/teklifler.xlsx": XL({'teklifler'}),   # S43: Teklifler ekran izni
    "GET /api/export/uyum.xlsx": XL({'analizler', 'risk'}),
    "GET /api/export/performans.xlsx": XL({'analizler'}),
    "GET /api/export/mali-isler.xlsx": XL({'analizler'}),
    "GET /api/export/harcama.xlsx": XL({'analizler'}),
    "GET /api/export/fiyat.xlsx": XL({'analizler', 'urunler'}),
    "GET /api/export/portfoy.xlsx": XL({'analizler'}),
    "GET /api/export/kesfet.xlsx": XL({'analizler'}),
    "GET /api/ara": ORTAK,              # Tur 33-A: sonuçlar tür bazında ekran kapısıyla süzülür
    "GET /api/capabilities": ORTAK,
    "GET /api/capabilities/katalog": ORTAK,
    "GET /api/filters/fields": ORTAK,
    "GET /api/filters/values": ORTAK,
    "GET /api/filters/count": ORTAK,
    "GET /api/views": ORTAK,
    "GET /api/listeler/": ORTAK,
    "GET /api/listeler/{liste_id}": ORTAK,
    "GET /api/products/": {'urunler'},
    "GET /api/products/{product_id}/fiyat-gecmisi": CEKMECE,
    "GET /api/products/{product_id}/teklifler": {'teklifler'},                   # S43: Teklifler ekran izni
    "GET /api/icgoru/kalem/{item_id}": CEKMECE,
    "GET /api/icgoru/siparis/{order_id}": CEKMECE,
    "GET /api/icgoru/urun/{product_id}": CEKMECE,
    "GET /api/icgoru/tedarikci/{supplier_id}": CEKMECE,
    "GET /api/icgoru/firma/{company_id}": CEKMECE,
    "GET /api/icgoru/kalem/{item_id}/fiyat-dagilimi": CEKMECE,
    "GET /api/icgoru/firma/{company_id}/profil": CEKMECE,
    "GET /api/karsilastir/urun": CEKMECE,
    "GET /api/karsilastir/tedarikci": CEKMECE,
    "GET /api/karsilastir/kalem": CEKMECE,
    "GET /api/karsilastir/teklif": CEKMECE,
    "GET /api/karsilastir/tesis": {'analizler'},
    "GET /api/karsilastir/tesis.xlsx": XL({'analizler'}),
    "GET /api/secim/analiz": {'analizler'},
    "GET /api/analiz/fiyat": {'analizler', 'urunler'},
    "GET /api/analiz/portfoy": {'analizler'},
    "GET /api/analiz/nakit": {'analizler'},
    "GET /api/analiz/risk-turleri": {'risk'},
    "GET /api/analiz/ozet-ek": {'analizler', 'ozet'},
    "GET /api/analiz/gecikmis-kalem": {'risk'},
    "GET /api/analiz/firma-gostergeleri": {'analizler', 'ozet'},
    "GET /api/raporlar/katalog": {'raporlar'},
    # Rapor düzeltme madde 5: rapor TABANI ayrıca kendi ekranını ister (varsayılan taban firma → Özet). Tek ekranlı
    # profilde iki koşul birden sağlanamaz → hepsinde KAPALI; iki ekranlı açılış test_tabanli_rapor_ucu_iki_ekranla_acik.
    "GET /api/raporlar/calistir": frozenset(),
    "GET /api/raporlar/excel": XL(frozenset()),
    "GET /api/raporlar": {'raporlar'},
    # Mesaj 28: hazır rapor uçları Raporlar ekranıyla açılır; raporun kaynak ekranları uçta ayrıca (bilinmeyen kimlik 404)
    "GET /api/raporlar/hazir/{hazir_id}": {'raporlar'},
    "GET /api/raporlar/hazir/{hazir_id}.xlsx": XL({'raporlar'}),
    # Raporlar 3/3: paylaşım · alıcı gözüyle · zamanlama · Gelen raporlar — hepsi Raporlar ekranıyla; dosya Excel izniyle
    "GET /api/raporlar/alicilar": {'raporlar'}, "GET /api/raporlar/alici-gorunumu": {'raporlar'},
    "GET /api/raporlar/{rapor_id}/paylasim": {'raporlar'}, "GET /api/raporlar/zamanlamalar": {'raporlar'},
    "GET /api/raporlar/zamanlamalar/onizle": {'raporlar'},
    "GET /api/raporlar/gelen": {'raporlar'}, "GET /api/raporlar/gelen/sayi": {'raporlar'},
    "GET /api/raporlar/gonderilenler": {'raporlar'},      # Tur 83-E (görüntü ucu YONETICI, listeye girmez)
    "GET /api/raporlar/gelen/{gelen_id}": {'raporlar'}, "GET /api/raporlar/gelen/{gelen_id}/dosya": XL({'raporlar'}),
    "GET /api/bulgular/": {'bulgular'},
    "GET /api/bulgular/gecmis": {'bulgular'},
    "GET /api/bulgular/kanit": {'bulgular'},   # Tur 36-D: Bulgu çekmecesi Kayıtlar (sayfalı kanıt)
    "GET /api/bulgular/excel": XL({'bulgular'}),
    "GET /api/ekip/ozet": {'ekip'},
    "GET /api/ekip/kisi/{kisi_id}": {'ekip'},
    "GET /api/ekip/onay-zinciri": {'ekip'},
    "GET /api/ekip/ayar": {'ayarlar', 'ekip'},
    "GET /api/ekip/kisi-esleme": {'ayarlar'},
    # Tur 36-E: Yönetici Göstergeleri — YALNIZ kendi ekranı (çekmece zincirine girmez)
    "GET /api/yonetici/birlestirme": {'yonetici'},
    "GET /api/yonetici/kural-disi": {'yonetici'},
    "GET /api/yonetici/seri-onay": {'yonetici'},
    "GET /api/yonetici/pazarlik/{supplier_id}": {'yonetici'},
    "GET /api/yonetici/kategori/{category_id}": {'yonetici'},
    "GET /api/yonetici/secenekler": {'yonetici'},
}


def _get_esleme():
    return {k for k, v in YP.ESLEME.items() if k.startswith("GET ") and v != YP.YONETICI}


def test_beklenti_listesi_eslemeyle_ayni_uc_kumesi():
    """Yeni GET ucu eklenince (ya da biri kalkınca) beklenti listesi bilinçli güncellenmeli."""
    assert set(BEKLENEN) == _get_esleme()


def test_ortak_veri_uclari_artik_tum_veri_ekranlarina_acik_degil():
    """Bulgu 2'nin özü: yalnız Ekip açık profil KPI/trend/risk/uyum/karne/teklif listesi uçlarını açmaz; sipariş
    çekmecesi zinciri (detay/süreç/onay akışı/teklif karşılaştırma) açar."""
    for k in ("GET /api/analytics/kpis", "GET /api/analytics/monthly-trend", "GET /api/analytics/risk",
              "GET /api/analytics/uyum", "GET /api/analytics/supplier-scorecard", "GET /api/quotes/comparisons",
              "GET /api/orders/"):
        assert "ekip" not in (BEKLENEN[k] if BEKLENEN[k] != ORTAK else {"ekip"}), k
    for k in ("GET /api/orders/{order_id}", "GET /api/orders/{order_id}/process", "GET /api/orders/{order_id}/onay-akisi",
              "GET /api/orders/{order_id}/teklif-karsilastirma"):
        assert "ekip" in BEKLENEN[k], k


def _yol(path):
    degerler = {"order_id": D.PO_A1, "supplier_id": D.SUP_A, "product_id": D.URUN_A, "item_id": 1,
                "company_id": D.A, "kisi_id": "x", "liste_id": 1, "run_id": 1, "category_id": 1,
                "rapor_id": 1, "gelen_id": 1}
    return re.sub(r"\{([^}:]+)(?::[^}]*)?\}", lambda m: str(degerler.get(m.group(1), "x")), path)


def _ekran_kapali(r):
    return (r.status_code == 403 and "json" in (r.headers.get("content-type") or "")
            and r.json().get("ekran_kapali") is True)


@pytest.fixture
def matris_istemcileri(admin_client, db_path):
    D._seed(db_path)
    out = {}
    for ekran in TEK_EKRANLAR + ("",):
        # Tur 50-C: rapor yazma izinleri de her profilde açık (ekran matrisi; izin matrisi test_t50c_rapor_izinleri)
        ekranlar = [e for e in (ekran, "export.excel", "rapor.paylas", "rapor.zamanla", "rapor.kur") if e]
        pid = _profil(admin_client, f"Matris {ekran or 'yok'}", None, ekranlar=ekranlar)
        ad = f"m_{ekran or 'yok'}"
        _kullanici(admin_client, ad, pid)
        out[ekran] = _istemci(ad)
    return out


def test_uc_ekran_matrisi_her_uc_her_tek_ekranli_profil(matris_istemcileri):
    from app.main import app
    yollar = {f"GET {r.path}" for r in app.routes if isinstance(r, APIRoute) and "GET" in r.methods}
    hatalar = []
    for anahtar, beklenen in BEKLENEN.items():
        assert anahtar in yollar, f"rota yok: {anahtar}"
        yol = _yol(anahtar[4:])
        for ekran, c in matris_istemcileri.items():
            acik = beklenen == ORTAK or ekran in beklenen
            r = c.get(yol)
            if r.status_code == 401:
                hatalar.append((anahtar, ekran, "401"))
            elif acik and _ekran_kapali(r):
                hatalar.append((anahtar, ekran or "yok", "beklenen AÇIK, ekran kapısı 403"))
            elif not acik and not _ekran_kapali(r):
                hatalar.append((anahtar, ekran or "yok", f"beklenen KAPALI (403 ekran_kapali), gelen {r.status_code}"))
    assert hatalar == []


def test_arayuz_uc_ekranlari_tablosu_sunucuyla_ayni():
    """web/src/auth/yetki.tsx UC_EKRANLARI (kabuk/çekmece isteklerini profile göre kapatan tablo) = sunucu eşlemesi."""
    yol = os.path.join(os.path.dirname(__file__), "..", "web", "src", "auth", "yetki.tsx")
    metin = open(yol, encoding="utf-8").read()
    blok = re.search(r"export const UC_EKRANLARI = \{(.*?)\} as const", metin, re.S)
    assert blok, "UC_EKRANLARI bulunamadı"
    tablo = {u: set(re.findall(r"'([a-z_]+)'", ekr)) for u, ekr in re.findall(r"'(/api/[^']+)':\s*\[([^\]]*)\]", blok.group(1))}
    assert tablo, "UC_EKRANLARI boş"
    for u, ekranlar in tablo.items():
        deger = YP.ESLEME[f"GET {u}"]
        assert deger not in (YP.ORTAK, YP.YONETICI) and len(deger) == 1, u
        assert set(deger[0]) == ekranlar, u
        assert BEKLENEN[f"GET {u}"] == ekranlar, u


def test_tabanli_rapor_ucu_iki_ekranla_acik(admin_client, db_path):
    """Rapor düzeltme madde 5: Raporlar + tabanın ekranı (varsayılan taban firma → Özet) açıkken çalıştırma ve Excel
    AÇIK; yalnız Raporlar açıkken ekran kapısı 403 (gereken: ozet). Uç → ekran eşlemesi (ESLEME) değişmedi."""
    D._seed(db_path)
    pid = _profil(admin_client, "Matris raporlar+ozet", None, ekranlar=["raporlar", "ozet", "export.excel", "rapor.kur"])
    _kullanici(admin_client, "m_rapor_ozet", pid)
    c = _istemci("m_rapor_ozet")
    for yol in ("/api/raporlar/calistir", "/api/raporlar/excel"):
        r = c.get(yol)
        assert r.status_code == 200, (yol, r.text)
    pid = _profil(admin_client, "Matris yalniz raporlar", None, ekranlar=["raporlar", "export.excel", "rapor.kur"])
    _kullanici(admin_client, "m_yalniz_rapor", pid)
    r = _istemci("m_yalniz_rapor").get("/api/raporlar/calistir")
    assert _ekran_kapali(r) and r.json()["gereken_ekranlar"] == ["ozet"]
