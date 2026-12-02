"""Hazır raporlar (Mesaj 28 — Raporlar 1/3, sunucu): soru kütüphanesi + rapor çalıştırma + Excel.

TEK KURAL — KOPYA SQL YOK: hazır raporun HER sayısı, tablosu ve grafiği mevcut bir ekran ucunun (router işlevi) yanıtından
okunur. Rapor kendi hesabını yapmaz; ekran ucu aynı kapsamla (yıl, firma, `?f=` alan süzgeci — sipariş tipi dahil) ve
aynı istek bağlamıyla (firma/sütun yetkisi bağımlılıklarca kurulmuş) çağrılır. Böylece "rapor = ekran" yapı gereği
tutar; `tests/test_hazir_raporlar.py` her sayıyı HTTP üzerinden karşılık gelen ekran ucuyla ayrıca karşılaştırır
(sayının `kaynak` alanı: uç + alan yolu).

Yetki = YOKLUK (Mesaj 28 karar 2): raporun kaynak uçlarından birinin ekran koşulu (yetki_profili.ESLEME) ya da
gerekli izni (`ekip.kisi`, `yonetici`) profilde yoksa rapor katalogda YOK; konusu boşalırsa konu da yok. Doğrudan istek
ekran kapısının kendi yanıtını alır (403 ekran_kapali / kişi izni 403).
Evrensel sütunlar: gereken veri sütunu hiç yüklenmemişse rapor listede KALIR, `kilit` "şu sütunu yükle" der;
çalıştırılırsa sayılar null + neden (0 değil).
Hazır raporlar KODDA tanımlıdır (KAPI: yalnız Yönetici değiştirir — bu turda düzenleme yok)."""
import json
import math
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from fastapi import HTTPException, Request, Response
from fastapi.encoders import jsonable_encoder

from app import yetki_profili as YP
from app.auth import EkranKapali
from app.filters import alan_suzgec_ozeti
from app.services import tesis as tesis_svc
from app.services.analytics.metrikler import (TANIM_FATURA_FIYAT_SINIFI, TANIM_FATURA_KDV,   # Tur 48-L
                                           TANIM_FATURA_PB)

KISI = "ekip.kisi"
YONETICI = "yonetici"
KISI_IZNI_YOK = "Kişi bazlı veriyi görme izniniz yok"   # ekip.KISI_IZNI_YOK / rapor_motoru ile aynı metin
# Tur 51-A (karar: "devamını göstermemek saçmalık"): rapor tablosu kaynağından TÜM satırlarıyla alınır (eski 50 sınırı
# kalktı); ekran sunucudan sayfalı (raporlar.sayfala), Excel ve zamanlanmış gönderim tümünü yazar. Sütun toplamı, KPI ve
# grafik tümünden. Kaynak ucun kendi iç tavanı varsa tablo `kesildi` ile dürüstçe söyler (Tur 60-D: sipariş alışkanlığı
# 5.000 ve teklif özeti ilk 10 tavanları hazır raporda kalktı — kaynak tümünü verir).
TABLO_TUMU = 10 ** 9
VERI_YOK = "veri yok"
# Tur 43 (KAPI): vade 0 gün = PEŞİN (icgoru.vade_gun "PEŞİN" → 0). Ekranda ve Excel'de 0 yerine "Peşin" yazılır (Excel'de
# metin hücre; vade sütunu toplam formülüne girmez). Ortalama hesabı DEĞİŞMEZ (peşin = 0 gün); boş = veri yok aynen.
VADE_PESIN = "Peşin"


def vade_hucresi(v):
    """Vade değeri → hücre: 0 → "Peşin" (metin), None → None (veri yok), diğer → sayı olduğu gibi. TEK sunucu biçimleyici
    (hazır rapor + rapor oluşturucu Excel'i); web eşi raporlar/veri.ts fmtVade."""
    if isinstance(v, (int, float)) and not isinstance(v, bool) and v == 0:
        return VADE_PESIN
    return v

KONULAR: Tuple[Tuple[str, str], ...] = (
    ("harcama", "Harcama ve tedarikçi"), ("urun", "Ürün ve fiyat"), ("aliskanlik", "Sipariş alışkanlığı"),
    ("teklif", "Teklif ve tasarruf"), ("nakliye", "Nakliye ve ticari şartlar"), ("ekip", "Ekip"),
    ("talep", "Talep → sipariş"), ("onay", "Onay akışı"),
    ("acik", "Açık siparişler"), ("teslim", "Teslim ve karne"),
    ("bulgu", "Bulgular, risk ve uyum"), ("fatura", "Fatura ve ödeme"), ("yonetici", "Yönetici Göstergeleri"),
)


# ─── Yol okuma ─────────────────────────────────────────────────────────────────────────────────────────────────────

class Y(tuple):
    """Yanıt içinde alan yolu (anahtar / dizin). `Y("basis", "n")`."""
    def __new__(cls, *parca):
        return super().__new__(cls, parca)

    def metin(self) -> str:
        return ".".join(str(p) for p in self)


def al(ham, yol):
    """Yanıttan değer: Y yolu ya da işlev (ham → değer). Eksik yol → None (0 değil)."""
    if yol is None:
        return None
    if callable(yol) and not isinstance(yol, Y):
        try:
            return yol(ham)
        except (KeyError, IndexError, TypeError, ValueError, ZeroDivisionError):
            return None
    v = ham
    for p in yol:
        if isinstance(v, dict):
            v = v.get(p)
        elif isinstance(v, list) and isinstance(p, int):
            v = v[p] if -len(v) <= p < len(v) else None
        else:
            return None
        if v is None:
            return None
    return v


def _sayi_mi(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and not (isinstance(v, float) and math.isnan(v))


def _say(kosul):
    """Liste içinde koşulu sağlayan öğe sayısı (yanıtın kendi satırlarından; yeni hesap değil sayım)."""
    def f(liste):
        return None if not isinstance(liste, list) else sum(1 for x in liste if kosul(x))
    return f


def _topla(anahtar_yolu: Sequence):
    """Yanıt satırlarındaki değerlerin toplamı; hiçbiri sayı değilse None (veri yok)."""
    def f(liste):
        if not isinstance(liste, list):
            return None
        xs = [al(x, Y(*anahtar_yolu)) for x in liste]
        xs = [x for x in xs if _sayi_mi(x)]
        return round(sum(xs), 2) if xs else None
    return f


def _uzunluk(liste):
    return len(liste) if isinstance(liste, list) else None


# ─── Kaynaklar: ekran uçları (router işlevleri) ──────────────────────────────────────────────────────────────────

@dataclass
class Baglam:
    yil: Optional[int]
    firma: Optional[int]
    f: List[str]
    request: Optional[Request]
    user: dict
    acik: frozenset
    aralik: Optional[Tuple[str, str]] = None   # Tur 40: dönem tarih aralığı (bas, bit) — filters.aralik_coz doğrulamış


@dataclass
class Kaynak:
    uc: str                                   # rota yolu ("/api/analytics/kpis") — ESLEME anahtarı "GET <uc>"
    cagir: Callable[[Baglam, Dict], Any]      # (bağlam, sorgu parametreleri) → yanıt
    ek: Dict[str, Any] = field(default_factory=dict)     # yıl/firma dışındaki sabit sorgu parametreleri
    yil_kaydir: int = 0                       # geçen yıl karşılaştırması: yıl − 1 (yıl yoksa çağrılmaz)
    uygulanmaz: Optional[Callable[[Any, Baglam], List[str]]] = None   # uygulanmayan süzgeç notları
    veri_yok: Optional[Callable[[Any], Optional[str]]] = None        # ekranın kendi "veri yok" durumu → neden
    aralikli: bool = False                    # Tur 40: ekran ucu `bas`/`bit` tarih aralığını alır (yıl yerine)
    # Tur 40: parametreleri bağlamdan kuran işlev (rapor motoru tanımı gibi yıl/firma'yı İÇİNDE taşıyan uç); None dönerse
    # kaynak çağrılmaz ve sayılar `yok_neden` ile null (0 değil)
    kur: Optional[Callable[[Baglam], Optional[Dict[str, Any]]]] = None
    yok_neden: Optional[str] = None

    def parametreler(self, b: Baglam) -> Optional[Dict[str, Any]]:
        if self.kur is not None:
            return self.kur(b)
        if self.yil_kaydir and b.yil is None:
            return None
        p = {"year": (b.yil + self.yil_kaydir) if b.yil is not None else None, "company_id": b.firma}
        p.update(self.ek)
        if self.aralikli and b.aralik:
            p["bas"], p["bit"] = b.aralik
        return p

    def kosul(self):
        return YP.ESLEME.get(f"GET {self.uc}")


def _r():
    from app.routers import analiz_ekranlari, analytics, bulgular, ekip, quotes, suppliers, yonetici
    return analytics, suppliers, quotes, ekip, analiz_ekranlari, bulgular, yonetici


def _kpis(b, p):
    return _r()[0].get_kpis(year=p["year"], company_id=p["company_id"])


def _aylik(b, p):
    return _r()[0].monthly_trend(Response(), year=p["year"], company_id=p["company_id"])


def _tedarikciler(b, p):
    return _r()[1].list_suppliers(search=None, is_group_co=None, sort_by=p["sort_by"], sort_dir=p["sort_dir"],
                                  page=1, page_size=TABLO_TUMU, sekme=None, year=p["year"],
                                  company_id=p["company_id"], ozet=False)


def _portfoy(b, p):
    return _r()[4].analiz_portfoy(year=p["year"], company_id=p["company_id"])


def _risk(b, p):
    return _r()[0].risk_analysis(year=p["year"], company_id=p["company_id"], limit=TABLO_TUMU, offset=0)


def _teklif_ozeti(b, p):
    # Tur 60-D (BORC B4): tablo eskiden ucun `top=10` kesimini alıyordu (sessiz kesme) — artık TÜM ürünler (top=None)
    return _r()[2].teklif_ozeti_hesapla(p["year"], p["company_id"], None, p["tasarruf"])


def _uyum(b, p):
    return _r()[0].surec_uyum(year=p["year"], company_id=p["company_id"])


def _ekip(b, p):
    return _r()[3].ekip_ozeti(rol=p["rol"], year=p["year"], company_id=p["company_id"], user=b.user)


def _onay_zinciri(b, p):
    return _r()[3].onay_zinciri(year=p["year"], company_id=p["company_id"], _=b.user)


def _onay_sureci(b, p):
    return _r()[0].approval_process(year=p["year"], company_id=p["company_id"])


def _sure_karnesi(b, p):
    return _r()[0].lead_time_karne(year=p["year"], company_id=p["company_id"])


def _ozet_ek(b, p):
    return _r()[4].analiz_ozet_ek(year=p["year"], company_id=p["company_id"])


def _gecikmis(b, p):
    return _r()[4].analiz_gecikmis_kalem(year=p["year"], company_id=p["company_id"], supplier_id=None,
                                         firma_id=None, limit=TABLO_TUMU, offset=0)


def _karne(b, p):
    return _r()[0].supplier_scorecard_all(Response(), year=p["year"], company_id=p["company_id"])


def _bulgular(b, p):
    return _r()[5].bulgular(year=p["year"], company_id=p["company_id"], user=b.user)


def _firma_gostergeleri(b, p):
    return _r()[4].analiz_firma_gostergeleri(year=p["year"], company_id=p["company_id"])


def _nakit(b, p):
    return _r()[4].analiz_nakit(year=p["year"], company_id=p["company_id"])


def _kural_disi(b, p):
    return _r()[6].yonetici_kural_disi(b.request, year=p["year"], company_id=p["company_id"], user=b.user)


def _kural_disi_aylari(ham):
    """Tur 77: aylık satıra o ayın kural dışı kalemlerinin tesisleri (sipariş satırlarının `tesis_kirilimi`si aya toplanır;
    Σ tutar_try = ayın tutarı). Sipariş iki tesiste olabilir, sayısı kırılmaz. Kapı kapalıyken kırılım boş, alan oluşmaz."""
    kova: Dict[str, Dict[Any, Dict[str, Any]]] = {}
    for s in (ham or {}).get("rows") or []:
        for k in s.get("tesis_kirilimi") or []:
            v = kova.setdefault((s.get("tarih") or "")[:7], {}).setdefault(k["tesis_id"], {**k, "tutar_try": 0.0, "kalem": 0})
            v["tutar_try"] = round(v["tutar_try"] + (k["tutar_try"] or 0), 2)
            v["kalem"] += k["kalem"]
    return [{**a, **({"tesis_kirilimi": tesis_svc.kirilim_sirala(kova[a["ay"]].values())} if a["ay"] in kova else {})}
            for a in (ham or {}).get("aylik") or []]


def _birlestirme(b, p):
    return _r()[6].yonetici_birlestirme(b.request, year=p["year"], company_id=p["company_id"], user=b.user)


def _nakliye(b, p):
    return _r()[0].nakliye(year=p["year"], company_id=p["company_id"])


def _nakliye_ayrisan(b, p):
    return _r()[0].nakliye(year=p["year"], company_id=p["company_id"], ayrisan=p["ayrisan"])


def _ayrisan_veri_yok(ham) -> Optional[str]:
    """Tekliflerde Yükleme Tipi yok / teklifler kapsam dışı: sayılar null + ekranın nedeni (0 değil)."""
    a = ham.get("ayrisan") if isinstance(ham, dict) else None
    return (a.get("neden") or VERI_YOK) if isinstance(a, dict) and a.get("veri_yok") else None


TEKLIF_FARK_SAYFA = 500       # quotes.list_comparisons iç tavanı (page_size en çok 500) — tümü sayfa sayfa toplanır


def _teklif_fark(b, p):
    def sayfa(n):
        return _r()[2].list_comparisons(year=p["year"], company_id=p["company_id"], search=None, sort_by=p["sort_by"],
                                        sort_dir=p["sort_dir"], page=n, page_size=TEKLIF_FARK_SAYFA,
                                        status=p["status"], currency=None)
    ilk = sayfa(1)
    toplam = ilk.get("total") if isinstance(ilk, dict) else None
    if not isinstance(toplam, int) or toplam <= TEKLIF_FARK_SAYFA:
        return ilk
    data, n = list(ilk.get("data") or []), 1
    while len(data) < toplam:
        n += 1
        ek = sayfa(n).get("data") or []
        if not ek:
            break
        data += ek
    return {**ilk, "data": data, "page_size": len(data)}


def _tam_liste_sayimi(kosul):
    """Teklif grubu listesinde koşulu sağlayan grup sayısı — yalnız liste TAMSA (sayfa toplamı kesmediyse); kesikse None
    (kesik listeden sayı üretilmez, 'veri yok')."""
    def f(ham):
        xs = ham.get("data") if isinstance(ham, dict) else None
        if not isinstance(xs, list) or ham.get("total") is None or ham["total"] > len(xs):
            return None
        return sum(1 for x in xs if kosul(x))
    return f


_sartli_grup = _tam_liste_sayimi(lambda g: bool(g.get("sart_farki")))
_bilinen_grup = _tam_liste_sayimi(lambda g: g.get("toplam_maliyet_farki") is not None)


def _ekip_suzgec_notu(ham, b):
    return [ham.get("suzgec_notu") or "Alan süzgeci bu hesapta uygulanmadı"] \
        if isinstance(ham, dict) and ham.get("suzgec_uygulanmadi") else []


def _ekip_veri_yok(ham) -> Optional[str]:
    """Ekip ekranı alanı boşken boş durum gösterir (0 kişi DEĞİL): rapor da sayıyı null + ekranın nedeniyle verir."""
    if isinstance(ham, dict) and ham.get("veri_var") is False:
        return al(ham, Y("bos_durum", "neden")) or VERI_YOK
    return None


# ─── Tur 40: ürün ve fiyat raporlarının kaynakları ───────────────────────────────────────────────────────────────

def _urunler(b, p):
    """Ürünler listesi ucu (Tur 39 U2 `bas`/`bit` dahil) — her parametre açık (doğrudan çağrıda Query varsayılanı yok)."""
    from app.routers import products
    return products.list_products(year=p["year"], company_id=p["company_id"], sekme=None, search=None, supplier_id=None,
                                  currency=None, sort_by=p["sort_by"], sort_dir=p["sort_dir"], page=1,
                                  page_size=TABLO_TUMU, tf=None, siralama=None, bas=p.get("bas"), bit=p.get("bit"))


def _fiyat(b, p):
    return _r()[4].analiz_fiyat(year=p["year"], company_id=p["company_id"])


# Tur 43 T2: Fiyat ekranı yanıtı + satır başına teklif sütunları (fiyat-artis / farkli-fiyat). Anahtar = ürün + ölçü
# birimi (TEK birim kuralı) + para birimi: alım ortalaması (miktar ağırlıklı, iptal dışı, fiyat/miktar > 0) ve aynı anahtardaki
# görünür teklifler (rapor_motoru.teklif_fiyat_kumesi — teklif tabanıyla AYNI kullanılabilir teklif kuralı; seçili yılın
# teklif tarihi, yıl yoksa tümü). Kur çevrilmez. Teklif yoksa "teklif yok" (0 değil); teklif ekranı kapalı / sütun kuralı
# gizliyorsa metin. Fiyat yanıtı önbellekten gelebilir: DEĞİŞTİRİLMEZ, satırlar kopyalanır.
TEKLIF_YOK = "teklif yok"
TEKLIF_IZNI_YOK = "teklif izni yok"
TEKLIF_GIZLI = "teklif verisi yetkinizle görünmüyor"
ANAHTAR_KARISIK = "birden çok birim/para birimi"
BIRIM_BILINMIYOR = "birim bilinmiyor"
TEKLIF_SUTUN_NOTU = ("Teklif sütunları: aynı ürün + birim + para birimindeki görünür teklifler (teklif tarihi seçili "
                     "yılda; yıl yoksa tümü), kendi para biriminde, kur çevrilmez; fiyatı/miktarı boş ve 10× şüpheli teklif "
                     "girmez. “Alım − en düşük teklif” = dönemin miktar ağırlıklı ortalama alım birim fiyatı − en düşük "
                     "teklif (eksi = en düşük tekliften ucuza alındı). Teklif yoksa “teklif yok” yazar, 0 değil. Alım ortalaması "
                     "yalnız Ayarlar'daki teklif evrakı tiplerinden (varsayılan PO001); kapsamda alım yoksa “veri yok”.")
_TEKLIF_ALANLARI = ("teklif_en_dusuk", "teklif_ort", "alim_teklif_farki")


def _alim_fiyatlari(conn, yil, firma, evrak=None) -> Dict[tuple, float]:
    """`evrak` verilirse yalnız teklif analizi kapsamındaki evrak tipleri (45-E2 B3: tasarruf.teklif_evrak_sql)."""
    from app.filters import po_filter
    from app.services.analytics import metrikler as M
    from app.services.analytics.tasarruf import teklif_evrak_sql
    flt, prm = po_filter(yil, firma, kalem="oi")   # Tur 37-H: kalem süzgeci yalnız eşleşen kalem (Fiyat ekranıyla aynı)
    ef, ep = teklif_evrak_sql(evrak)
    return {(r["urun"], r["birim"], r["pb"]): r["ort"] for r in conn.execute(f"""
        SELECT oi.product_id AS urun, {M.birim_sql()} AS birim, {M.para_birimi_sql()} AS pb,
               SUM(oi.unit_price * oi.quantity) / SUM(oi.quantity) AS ort
        FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
        WHERE {M.IPTAL_DISI} AND oi.unit_price > 0 AND oi.quantity > 0 AND oi.product_id IS NOT NULL {flt} {ef}
        GROUP BY 1, 2, 3""", list(prm) + ep)}


def _teklif_hucreleri(anahtar, alim, teklifler, durum, evrak_veri_yok=None) -> Dict[str, Any]:
    """(ürün, birim, para birimi) → alım ort. + en düşük / ortalama teklif + alım − en düşük teklif. `alim` yalnız
    teklif evrakı kapsamındaki alımlar; anahtarın alımı yalnız kapsam dışıysa fark `evrak_veri_yok` metni (0 değil)."""
    from app.services import rapor_motoru as RM
    from app.services.analytics.metrikler import fiyat_yuvarla as fy
    a = alim.get(anahtar)
    out = {"alim_fiyat": fy(a)}
    if durum:
        return {**out, **{k: durum for k in _TEKLIF_ALANLARI}}
    o = RM.teklif_fiyat_ozeti(teklifler.get(anahtar, []))
    if not o["n"] or o["en_dusuk"] is None:
        return {**out, **{k: TEKLIF_YOK for k in _TEKLIF_ALANLARI}}
    return {**out, "teklif_en_dusuk": fy(o["en_dusuk"]), "teklif_ort": fy(o["ort"]),
            "alim_teklif_farki": fy(a - o["en_dusuk"]) if a is not None else evrak_veri_yok}


def _fiyat_teklifli(b, p):
    from app.auth import kapsam_disi_durumu
    from app.database import get_db
    from app.services import rapor_motoru as RM
    ham = _fiyat(b, p)
    if not isinstance(ham, dict):
        return ham
    conn = get_db()
    try:
        from app.services.analytics.tasarruf import teklif_evrak_tipleri, teklif_evrak_veri_yok
        evrak = teklif_evrak_tipleri(conn)            # 45-E2 B3: alım tarafı yalnız teklif evrakı kapsamında
        tum = _alim_fiyatlari(conn, p["year"], p["company_id"])
        alim = _alim_fiyatlari(conn, p["year"], p["company_id"], evrak) if evrak else tum
        evrak_yok = teklif_evrak_veri_yok(evrak) if evrak else None
        durum = (TEKLIF_IZNI_YOK if not RM.taban_acik("teklif", b.acik)
                 else TEKLIF_GIZLI if kapsam_disi_durumu("teklif") else None)
        teklifler: Dict[tuple, List] = {}
        if durum is None:
            for q in RM.teklif_fiyat_kumesi(conn, p["company_id"], p["year"], None):
                if q["kullanilir"] and q["birim"]:
                    teklifler.setdefault((q["urun"], q["birim"], q["pb"]), []).append(q)
    finally:
        conn.close()
    out = dict(ham)
    isi = ham.get("isi_haritasi")
    if isinstance(isi, dict) and isinstance(isi.get("satirlar"), list):
        satirlar = []
        for x in isi["satirlar"]:
            if not x.get("unit"):
                ek = {"alim_fiyat": None, **{k: BIRIM_BILINMIYOR for k in _TEKLIF_ALANLARI}}
            else:
                an = (x.get("product_id"), x["unit"], x.get("currency"))
                ek = _teklif_hucreleri(an, alim, teklifler, durum, evrak_yok if an in tum else None)
            satirlar.append({**x, **ek})
        out["isi_haritasi"] = {**isi, "satirlar": satirlar}
    kons = ham.get("konsolidasyon")
    if isinstance(kons, dict) and isinstance(kons.get("satirlar"), list):
        satirlar = []
        for x in kons["satirlar"]:
            anahtarlar = [k for k in tum if k[0] == x.get("product_id")]     # anahtar tüm alımlardan; fark kapsamdan
            if len(anahtarlar) != 1:
                ek = {"birim": None, "para_birimi": None, "alim_fiyat": None,
                      **{k: ANAHTAR_KARISIK if anahtarlar else VERI_YOK for k in _TEKLIF_ALANLARI}}
            else:
                k = anahtarlar[0]
                ek = {"birim": k[1] or None, "para_birimi": k[2],
                      **_teklif_hucreleri(k, alim, teklifler, durum, evrak_yok)}
                if not k[1]:            # S43 (KAPI 5): birimsiz alım teklifle kıyaslanmaz — ısı haritasıyla aynı metin
                    ek.update({x: BIRIM_BILINMIYOR for x in _TEKLIF_ALANLARI})
            satirlar.append({**x, **ek})
        out["konsolidasyon"] = {**kons, "satirlar": satirlar}
    return out


def _kategori_harcama(b, p):
    return _r()[0].category_spend(Response(), year=p["year"], company_id=p["company_id"])


def _tesis_harcama(b, p):
    """Tesis başına harcama: `firma-harcama` kaynağının satır içi kırılımı toplanır (aynı küme, Σ tesis = firma-harcama toplamı;
    karışık sipariş kalem düzeyinde bölünmüş gelir, atanmamış kendi kovasında). Tutarı bilinmeyen kova None kalır, 0 değil."""
    kovalar: Dict[Tuple, Dict[str, Any]] = {}
    for s in _kategori_harcama(b, p) or []:
        for k in s.get("tesis_kirilimi") or []:
            v = kovalar.setdefault((k["tesis_id"], k["tesis"]), {"harcama": None, "kategori": 0})
            v["kategori"] += 1
            if k.get("total_spend") is not None:
                v["harcama"] = (v["harcama"] or 0.0) + k["total_spend"]
    bilinen = [v["harcama"] for v in kovalar.values() if v["harcama"] is not None]
    toplam = sum(bilinen) if bilinen else None
    satirlar = [{"ad": ad, "tesis_id": tid, "harcama": None if v["harcama"] is None else round(v["harcama"], 2),
                 "kategori": v["kategori"],
                 "pay_pct": round(v["harcama"] / toplam * 100, 1) if (v["harcama"] is not None and toplam) else None}
                for (tid, ad), v in kovalar.items()]
    satirlar.sort(key=lambda s: (s["harcama"] is None, -(s["harcama"] or 0), s["ad"]))
    atanmamis = next((s["harcama"] for s in satirlar if s["tesis_id"] is None), None)
    # Satır yoksa tesis sayısı "veri yok"tur, 0 değil (rapor kaydı tanımsız: 0 kalırsa boş dönem "dolu" sayılır, P._bos_mu).
    return {"satirlar": satirlar, "tesis": sum(1 for s in satirlar if s["tesis_id"] is not None) if satirlar else None,
            "toplam": None if toplam is None else round(toplam, 2), "atanmamis_try": atanmamis}


def _motor(b, p):
    """Rapor motoru ("Kendin kur" — GET /api/raporlar/calistir) ile AYNI yol: denetle (biçim + ekran kapısı + firma/alan
    süzgeci) → calistir; isteğin yetkisiyle (gölge görünümlü bağlantı)."""
    from app.database import get_db
    from app.services import rapor_motoru as RM
    conn = get_db()
    try:
        return RM.calistir(conn, RM.denetle(conn, json.loads(p["tanim"]), b.acik), b.acik)
    finally:
        conn.close()


def _tanim(t: Dict) -> Dict[str, Any]:
    return {"tanim": json.dumps(t, ensure_ascii=False, separators=(",", ":"))}


def _suzgec(b: Baglam, yil=True) -> Dict:
    return {"firma": b.firma, "yil": (b.yil if (yil and not b.aralik) else None), "f": list(b.f)}


def _donem(b: Baglam) -> Optional[Dict[str, str]]:
    """Seçili dönem: tarih aralığı, yoksa seçili yılın tamamı, yoksa None."""
    if b.aralik:
        return {"bas": b.aralik[0], "bit": b.aralik[1]}
    if b.yil is not None:
        return {"bas": f"{b.yil}-01-01", "bit": f"{b.yil}-12-31"}
    return None


def _onceki_donem(d: Dict[str, str], yil: bool) -> Dict[str, str]:
    """Bir önceki dönem: yıl seçiliyse önceki yılın tamamı; aralıksa hemen önceki EŞİT uzunlukta aralık."""
    bas, bit = date.fromisoformat(d["bas"]), date.fromisoformat(d["bit"])
    if yil:
        return {"bas": f"{bas.year - 1}-01-01", "bit": f"{bas.year - 1}-12-31"}
    o_bit = bas - timedelta(days=1)
    return {"bas": (o_bit - (bit - bas)).isoformat(), "bit": o_bit.isoformat()}


def _kur_doviz(b: Baglam) -> Dict[str, Any]:
    return _tanim({"taban": "firma", "olculer": ["harcama"], "suzgec": _suzgec(b),
                   "donem": {"bas": b.aralik[0], "bit": b.aralik[1]} if b.aralik else None, "limit": 1})


def _kur_kategori(b: Baglam) -> Optional[Dict[str, Any]]:
    d = _donem(b)
    if d is None:
        return None
    # donem YOK: motor dönem süzgecini Ç1/Ç2 aralığıyla VE'ler (Ç1 boşalırdı); yalnız karşılaştırma okunur
    return _tanim({"taban": "firma", "gruplar": ["kategori"], "olculer": ["harcama"], "suzgec": _suzgec(b, yil=False),
                   "karsilastirma": {"c1": _onceki_donem(d, not b.aralik), "c2": d, "olcu": "harcama"}, "limit": 1})


VERI_BASI = "1900-01-01"   # "önceki dönem" = verinin başından seçili dönemin bir gün öncesine (tarih süzgeci değil, sınır)


def _kur_yeni(b: Baglam) -> Optional[Dict[str, Any]]:
    d = _donem(b)
    if d is None:
        return None
    once = {"bas": VERI_BASI, "bit": (date.fromisoformat(d["bas"]) - timedelta(days=1)).isoformat()}
    return _tanim({"taban": "tedarikci", "olculer": ["harcama"], "suzgec": _suzgec(b, yil=False),
                   "karsilastirma": {"c1": once, "c2": d, "olcu": "harcama"}, "limit": 1})


DONEM_SECIN = "yıl ya da tarih aralığı seçilmedi — iki dönemi karşılaştırmak için birini seçin"


def _tek_kaynak_notu(ham, b):
    if not b.f:
        return []
    n = al(ham, Y("basis", "single_source_products", "alan_suzgeci"))
    return [f"Tek kaynak kümesi: alan süzgeci {n}" if n else "Tek kaynak kümesinde alan süzgeci uygulanmaz"]


KAYNAKLAR: Dict[str, Kaynak] = {
    "kpis": Kaynak("/api/analytics/kpis", _kpis),
    "kpis_onceki": Kaynak("/api/analytics/kpis", _kpis, yil_kaydir=-1),
    "aylik": Kaynak("/api/analytics/monthly-trend", _aylik),
    "tedarikciler": Kaynak("/api/suppliers/", _tedarikciler,
                           {"sort_by": "total_spend", "sort_dir": "desc"}),
    "portfoy": Kaynak("/api/analiz/portfoy", _portfoy),
    "risk": Kaynak("/api/analytics/risk", _risk, uygulanmaz=_tek_kaynak_notu),
    "teklif_ozeti": Kaynak("/api/quotes/summary", _teklif_ozeti, {"tasarruf": True}),
    "uyum": Kaynak("/api/analytics/uyum", _uyum),
    "ekip_satinalmaci": Kaynak("/api/ekip/ozet", _ekip, {"rol": "satinalmaci"}, uygulanmaz=_ekip_suzgec_notu,
                          veri_yok=_ekip_veri_yok),
    "ekip_onayci": Kaynak("/api/ekip/ozet", _ekip, {"rol": "onayci"}, uygulanmaz=_ekip_suzgec_notu,
                          veri_yok=_ekip_veri_yok),
    "ekip_talepci": Kaynak("/api/ekip/ozet", _ekip, {"rol": "talepci"}, uygulanmaz=_ekip_suzgec_notu,
                          veri_yok=_ekip_veri_yok),
    "onay_zinciri": Kaynak("/api/ekip/onay-zinciri", _onay_zinciri, veri_yok=_ekip_veri_yok),
    "onay_sureci": Kaynak("/api/analytics/approval-process", _onay_sureci),
    "sure_karnesi": Kaynak("/api/analytics/lead-time-karne", _sure_karnesi),
    "ozet_ek": Kaynak("/api/analiz/ozet-ek", _ozet_ek),
    "gecikmis": Kaynak("/api/analiz/gecikmis-kalem", _gecikmis),
    "karne": Kaynak("/api/analytics/supplier-scorecard", _karne),
    "bulgular": Kaynak("/api/bulgular/", _bulgular),
    "firma_gostergeleri": Kaynak("/api/analiz/firma-gostergeleri", _firma_gostergeleri),
    "nakit": Kaynak("/api/analiz/nakit", _nakit),
    "kural_disi": Kaynak("/api/yonetici/kural-disi", _kural_disi),
    "birlestirme": Kaynak("/api/yonetici/birlestirme", _birlestirme),
    "nakliye": Kaynak("/api/analytics/nakliye", _nakliye),
    "nakliye_ayrisan": Kaynak("/api/analytics/nakliye", _nakliye_ayrisan, {"ayrisan": True},
                              veri_yok=_ayrisan_veri_yok),
    # Tur 40 — ürün ve fiyat
    "urunler": Kaynak("/api/products/", _urunler,
                      {"sort_by": "total_spend", "sort_dir": "desc"},
                      aralikli=True),
    "urunler_eski": Kaynak("/api/products/", _urunler,
                           {"sort_by": "last_order_date", "sort_dir": "asc"},
                           aralikli=True),
    "tedarikciler_eski": Kaynak("/api/suppliers/", _tedarikciler,
                                {"sort_by": "last_order_date", "sort_dir": "asc"}),
    "fiyat": Kaynak("/api/analiz/fiyat", _fiyat),
    "fiyat_teklif": Kaynak("/api/analiz/fiyat", _fiyat_teklifli),    # Tur 43 T2: + teklif sütunları
    "kategori_harcama": Kaynak("/api/analytics/category-spend", _kategori_harcama),
    "tesis_harcama": Kaynak("/api/analytics/category-spend", _tesis_harcama),
    "motor_doviz": Kaynak("/api/raporlar/calistir", _motor, kur=_kur_doviz),
    "motor_kategori": Kaynak("/api/raporlar/calistir", _motor, kur=_kur_kategori, yok_neden=DONEM_SECIN),
    "motor_yeni": Kaynak("/api/raporlar/calistir", _motor, kur=_kur_yeni, yok_neden=DONEM_SECIN),
    "teklif_fark": Kaynak("/api/quotes/comparisons", _teklif_fark,
                          {"status": "fark_var", "sort_by": "overpaid", "sort_dir": "desc"}),
}


# ─── Rapor tanımı ────────────────────────────────────────────────────────────────────────────────────────────────

@dataclass
class Sayi:
    anahtar: str
    ad: str
    kaynak: str
    yol: Any                       # Y yolu ya da işlev (kaynağın yanıtı → değer)
    birim: str
    kural: Any                     # metin ya da Y yolu (kaynağın kendi kural metni)
    n: Any = None                  # Y yolu / işlev → kayıt sayısı
    neden: Any = None              # değer None ise kaynağın kendi nedeni (Y yolu)
    her_zaman: bool = False        # kaynağın "veri yok" durumunda da geçerli sayı (ör. alanın doluluk oranı %0)
    bos_saymaz: bool = False       # değer veriden değil ayardan gelir: rapor yalnız bununla "dolu" sayılmaz (P._bos_mu)
    alt: Any = None                # Tur 88-P: değer varken alt satır metni (Y yolu / işlev → metin; ör. oranın tabanı)


# Tur 45 (karar 2026-10-08: "sütun isimlerindeki uzatmalar tabloyu yana uzatıyor"): başlık EN ÇOK 2 kısa kelime,
# sütunun verisinden geniş değil. Tanımdaki uzun metin (birim, kural, parantezli not) `aciklama` olur — ekranda başlığın
# ipucu, toplam kuralı (raporlar.toplam_isaretle) onu da okur. Yeni sütun doğrudan kısa başlıkla yazılır.
KISA_BASLIK: Dict[str, str] = {
    "Ortalama teklif birim fiyatı": "Ort. tklf",     # T63-E: motorla aynı kısa (kisaltmalar.py)
    "Ort. alım birim fiyatı": "Ort. alım",
    "En düşük teklif birim fiyatı": "En düşük tklf",   # T63-E: motorla aynı kısa (kisaltmalar.py)
    "Alım − en düşük teklif": "Fark",
    "Önceki teklife bağlı kalem": "Önceki teklif",
    "Önceki dönem tam teslim %": "Önceki tam %",
    "Önceki dönem (TL)": "Önceki TL",
    "Tüm nakliye (TL)": "Nakliye TL",
    "Tutar (kendi para biriminde)": "Tutar",
    "Toplam tutar (TL)": "Tutar TL",
    "Toplam maliyet farkı (bilinen)": "Maliyet farkı",
    "Teslim süresi (gün)": "Teslim gün",
    "Teklifte nakliye hariç": "Nakliye hariç",
    "Teklifte nakliye dahil": "Nakliye dahil",
    "Teklifsiz (TL)": "Teklifsiz TL",
    "Tedarikçi / ürün / ürün grubu": "Kırılım",
    "Tedarikçi (ayrı kalem yok)": "Tedarikçi",
    "Talep → sipariş (gün)": "Talep→sipariş",
    "Söz verilen süre ort. (gün)": "Söz süre",
    "Son dönem tam teslim %": "Son tam %",
    "Sipariş tutarı (TL)": "Tutar TL",
    "Sipariş başına miktar · medyan": "Medyan miktar",
    "Sipariş başına miktar · en çok": "Azami miktar",
    "Sipariş başına miktar · en az": "Asgari miktar",
    "Sipariş (pencerelerde)": "Pencere sip.",
    "Sipariş (dönemde, tümü)": "Dönem sip.",
    "Sipariş (işlem)": "Sipariş",
    "Seçili dönem (TL)": "Bu dönem TL",
    "Sağlanan (satırın para biriminde)": "Sağlanan",
    "Sapma ort. (gün, artı = geç)": "Ort. sapma",
    "Sapma medyan (gün)": "Medyan sapma",
    "Pencerede en çok sipariş": "Azami sip.",
    "Ortalamaya göre tasarruf (TL)": "Tasarruf TL",
    "Ortalama (gün)": "Ort. gün",
    "Ort. birim fiyat (miktar ağırlıklı)": "Ort. fiyat",
    "Onun toplam maliyeti (TL)": "Maliyet TL",
    "Olası teklif bağlı kalem": "Olası",
    "Olası nakliye (TL, toplama girmez)": "Olası nak. TL",
    "Malın %'si (kesin)": "Mal %",
    "Kuyruk (gün, medyan)": "Kuyruk gün",
    "Kural dışı (TL)": "Kural dışı TL",
    "Kesin nakliye (TL)": "Kesin nak. TL",
    "Gerçekleşen süre ort. (gün)": "Gerçek süre",
    "Fazla ödenen (TL)": "Fazla TL",
    "En ucuzdan alınsaydı fark (TL)": "Ucuz fark TL",
    "En ucuz toplam maliyet (TL)": "Ucuz maliyet TL",
    "Dönem harcaması (TL)": "Harcama TL",
    "Diğer teklif ort. vade (gün)": "Diğer vade",
    "Diğer teklif ort. birim fiyat": "Diğer ort.",
    "Bizim vade (gün)": "Vade",
    "Bağlanamayan nakliye (TL)": "Bağsız nak. TL",
    "Açık tutar (TL)": "Açık TL",
    "Ek sipariş olası kalem": "Ek sipariş",
    "Kıyaslanan kalem": "Kıyas",
    "Para birimi": "PB",
    "En büyük pay %": "Azami pay %",
    "Kur yok kalem": "Kur yok",
    "İlk alım ayı": "İlk alım",
    "En ucuz fiyat": "Ucuz fiyat",
    "En ucuz toplam": "Ucuz toplam",
    "Eksik (TL)": "Eksik TL",
    "En geç (gün)": "En geç",
    "Fark (TL)": "Fark TL",
    "Fazla (TL)": "Fazla TL",
    "Gecikme (gün)": "Gecikme gün",
    "Harcama (TL)": "Harcama TL",
    "Mal (TL)": "Mal TL",
    "Medyan (gün)": "Medyan gün",
    "Talep → sipariş medyan (gün)": "Medyan gün",
    "Net fark (TL)": "Net fark TL",
    "Tutar (TL)": "Tutar TL",
    "Gerçek onay adımı": "Onay adımı",
    "Geç teslim kalem": "Geç kalem",
    "Yer tutucu adım": "Boş adım",
    "Siparişe dönüş %": "Dönüş %",
    "Tedarikçi sayısı": "Ted. sayısı",     # T63-E: motorla aynı kısa (kisaltmalar.py)
    "Son birim fiyat": "Son fiyat",
}


@dataclass
class Sutun:
    anahtar: str
    baslik: str
    tur: str                       # text | int | num | fiyat (birim fiyat, Tur 90-C) | kur (2–4 ondalık, Tur 90-D) | money | pct | date | vade (0 = Peşin)
    yol: Any                       # satır içinde Y yolu
    etiket: Optional[str] = None   # sunucu kodu → ekranların Türkçe etiketi (ETIKETLER anahtarı; kopya sözlük yok)
    # S43 (KAPI 2): sayım (int) sütunu YALNIZ bu açık işaretle Toplam'a girer — varsayılan toplanmaz. Sipariş sayımı
    # yalnız satırlar siparişleri paylaştırıyorsa (tedarikçi / kişi / firma / ay / bant); ürün / kategori kırılımında
    # bir sipariş birden çok satırda sayılır → işaretlenmez. Kalem sayısı her kırılımda toplanır.
    toplanir: bool = False
    # Tur 43: tutar (money) sütunu varsayılan toplanır; satırlar aynı tutarı paylaşabiliyorsa (bulgu aileleri, risk türleri)
    # açıkça kapatılır — Toplam satırında ve Excel'de toplanmaz
    toplanmaz: bool = False
    aciklama: Optional[str] = None  # başlığın ipucu (uzun tanım); verilmezse KISA_BASLIK'tan
    # Tur 46-C (Mesaj 35 karar 6): sütun grubu başlığı (Tur 47-N: "Tüm alım" · "Kıyas" · "Kapsam"); grupsuz rapor
    # None — ekranda grup satırı çizilmez
    grup: Optional[str] = None
    # Tur 46-C (KAPI, BITTI açık soru 2): ekranda AYRI sütun değil, bu anahtardaki sütunun hücresinde ("5 · olası 1",
    # yalnız 0 değilse). Excel ve veri aynı kalır (sütun yanıtta ve .xlsx'te ayrı)
    icinde: Optional[str] = None
    # Tur 46-C (karar 2): dikkat değeri — bu sütunun değeri aynı satırdaki `dikkat_ust` sütunundan büyükse uyarı rengi
    dikkat_ust: Optional[str] = None
    # Tur 47-N (KAPI, Mazot): ipucundaki "{n}" = tablodaki satırlarda bu sayım sütununun toplamı (kaç kalemden
    # hesaplandığı ipucunda görünür; satır yoksa 0)
    aciklama_n: Optional[str] = None
    # Tur 48-B (Mesaj 37): ekran sütun türü (SUTUN_TURLERI) — hizalama/genişlik/kesme/filtre arayüzü bundan; `tur`
    # (veri biçimi: text/int/money…) DEĞİŞMEZ. Verilmezse _sutun_turu türetir
    sutun_turu: Optional[str] = None
    # Tur 48-B (KAPI karar 3): ≤2 kısa kelimelik başlık (TL / % kelime sayılmaz); tam ad `aciklama`da (ipucu).
    # Verilmezse kısaltılmış başlık
    kisa_ad: Optional[str] = None
    # Tur 77: ayar kapısına bağlı sütun; kapı kapalıyken yanıtta, Excel'de ve Kendin kur kopya notunda yoktur
    kapili: bool = False

    def __post_init__(self):
        kisa = KISA_BASLIK.get(self.baslik)
        if kisa is not None:
            self.aciklama = self.aciklama or self.baslik
            self.baslik = kisa
        self.kisa_ad = self.kisa_ad or self.baslik
        self.sutun_turu = self.sutun_turu or _sutun_turu(self)


# Tur 48-B (Mesaj 37, SOZLESME-48A "Sütun türü"): ekran türleri — istemcide web/src/ui eşlemesi
SUTUN_TURLERI = ("metin", "kod", "sayi", "tutar", "tarih", "durum", "not")
# Grubu olan raporda başlığı OLMAYAN grup (Mesaj 37: "Başlığı olmayan grup (Ürün, Not) yalnız ayraç alır"). None =
# sunucu grup vermedi (istemci karar 6: Not'tan önceki başlıksız son gruba koyar); "" = bilerek başlıksız, yerinde kalır.
# Eski istemci ikisini aynı çizer (grup adı boş → başlık yok)
BASLIKSIZ = ""
_VERI_EKRAN_TURU = {"text": "metin", "int": "sayi", "num": "sayi", "fiyat": "sayi", "kur": "sayi", "pct": "sayi", "vade": "sayi", "money": "tutar",
                    "date": "tarih"}
# Metin sütunlarında anahtara göre ekran türü: kısa kod (birim, para birimi, belge no) · sabit küme etiketi · serbest not
_METIN_EKRAN_TURU = {"kod": "kod", "birim": "kod", "para_birimi": "kod", "pb": "kod", "talep": "kod", "siparis": "kod",
                     "segment": "durum", "abc": "durum", "bulgu": "durum", "tur": "durum", "bant": "durum",
                     "ucuz_fiyat_yt": "durum",
                     "neden": "not", "miktar_notu": "not", "ozet": "not"}
# Sayı sütununda kendi para birimindeki tutar (Excel/biçim `num` kalır: TL değil, kur çevrilmez)
_SAYI_TUTAR = {"tutar"}


FIYAT_EN_COK_ONDALIK = 6


def fiyat_basamagi(v: float) -> int:
    """Tur 90-C (KAPI): birim fiyatın ondalık sayısı — |x| ≥ 1 → 2 · 0 < |x| < 1 → en az 3 anlamlı basamak, en çok 6 ·
    0 → 0. Ekran eşi web/src/ui/format.ts anlamliBasamak (aynı kural; küçük fiyat 0 görünmez)."""
    a = abs(v)
    if a == 0 or not math.isfinite(a):
        return 0
    if a >= 1:
        return 2
    return min(FIYAT_EN_COK_ONDALIK, math.ceil(-math.log10(a)) + 2)


def fiyat_metni(v: float) -> str:
    """Birim fiyatın Türkçe yazımı (ekranın fmtAnlamli ile aynı): 0,000321 → "0,000321" · 0,2345 → "0,235" · 4,1 → "4,10"."""
    if v == 0:
        return "0"
    if abs(v) < 0.5 * 10 ** -FIYAT_EN_COK_ONDALIK:
        return "< 0,000001" if v > 0 else "> -0,000001"
    # ondalık yazımdan yukarı yuvarlama (0,2345 → "0,235"; ikili kayan nokta 0,23449… değil) — ekranın Intl'i de dizeyle aynı
    d = fiyat_basamagi(v)
    x = Decimal(repr(float(v))).quantize(Decimal(1).scaleb(-d), rounding=ROUND_HALF_UP)
    return f"{x:,.{d}f}".replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def _sutun_turu(c: "Sutun") -> str:
    if c.tur == "text":
        return _METIN_EKRAN_TURU.get(c.anahtar, "metin")
    if c.tur == "num" and c.anahtar in _SAYI_TUTAR:
        return "tutar"
    return _VERI_EKRAN_TURU.get(c.tur, "metin")


def _aciklama(c, satirlar) -> Optional[str]:
    if c.aciklama_n is None or c.aciklama is None:
        return c.aciklama
    n = sum(v for v in (x.get(c.aciklama_n) for x in (satirlar or [])) if isinstance(v, (int, float)))
    return c.aciklama.replace("{n}", _bin(n))


def _tesis_hucresi(x):
    """Tesis hücresi, tek okuyan: satırın kendi `tesis`i, yoksa `tesis_kirilimi` özeti. Satırda tesis anlamı yoksa None
    (sahte değer yok). Etiket `etiket_sozlugu`nden gelir: kısıtlı kullanıcıda görünmeyen tesis kırılıma zaten girmez."""
    if "tesis" in x:
        return x["tesis"] or tesis_svc.ATANMAMIS_ETIKET
    adlar = [k["tesis"] for k in x.get("tesis_kirilimi") or [] if isinstance(k, dict) and k.get("tesis")]
    return " · ".join(adlar) or None


# Tur 77: hazır raporların tek Tesis sütunu. Kapı süzmesi `calistir`da, veri satırın `tesis` / `tesis_kirilimi` alanından.
TESIS_SUTUNU = Sutun("tesis", "Tesis", "text", _tesis_hucresi, kapili=True,
                     aciklama="Satırın tesisi; birden çok tesisi varsa hepsi")


def tablo_sutunlari(t, satirlar=None, sutunlar=None) -> List[Dict[str, Any]]:
    """Rapor tablosu sütunları → yanıt sözlüğü (anahtar · başlık · tür · `toplanir` tanım işareti). Toplam kuralının
    geri kalanı (para birimi / birim ayracı) raporlar.toplam_isaretle'de. `satirlar` (tablo satırları, sütun anahtarlı)
    ipucundaki "{n}" sayısını doldurur (aciklama_n)."""
    return [{"anahtar": c.anahtar, "baslik": c.baslik, "tur": c.tur, "toplanir": c.toplanir, "toplanmaz": c.toplanmaz,
             "aciklama": _aciklama(c, satirlar), "grup": c.grup, "icinde": c.icinde, "dikkat_ust": c.dikkat_ust,
             "sutun_turu": c.sutun_turu, "kisa_ad": c.kisa_ad}
            for c in (t.sutunlar if sutunlar is None else sutunlar)]


@dataclass
class Tablo:
    kaynak: str
    liste: Any                     # yanıt içinde liste (Y yolu ya da işlev)
    sutunlar: List[Sutun]
    toplam: Dict[str, Any] = field(default_factory=dict)    # sütun anahtarı → Y yolu (yanıttaki genel toplam)
    tum_sayi: Any = None           # tablonun tamamının satır sayısı (sayfalı uçta kesildiğini söylemek için)
    kayit: Optional[Tuple[str, Any]] = None   # satır → çekmece: (varlık türü, kaynak satırındaki kimlik yolu)
    kayit_sutun: Optional[str] = None         # Varlık bağlantısı olan hücre (yoksa ilk sütun)
    kayit_ek: Dict[str, Any] = field(default_factory=dict)   # kimliğe eşlik eden sabit (kişi: rol)
    # Tur 46-C (karar 2): kaynağın sıraladığı sütun (azalan) — ekranda kalın + "↓". Sabit anahtar ya da işlev
    # (ham → anahtar; denetim B1: dönem özetinde seçilen İlk N ölçütüne bağlı)
    sirali: Any = None


@dataclass
class Grafik:
    tur: str                       # cubuk | cizgi
    etiket: str                    # tablo sütun anahtarı
    deger: str                     # tablo sütun anahtarı
    en_cok: int = 12


@dataclass
class Rapor:
    id: str
    konu: str
    soru: str
    aciklama: str
    ekranlar: Tuple[str, ...]                 # raporun ana ekranı (gerekli_ekranlar bundan + kaynak koşullarından)
    sayilar: List[Sayi]
    tablo: Optional[Tablo]
    cevap: Callable[[Dict[str, Any]], str]
    sutunlar: Tuple[str, ...] = ()            # capabilities.FIELDS anahtarı ya da "satinalmaci"
    izinler: Tuple[str, ...] = ()
    grafik: Optional[Grafik] = None
    kayit: Any = None                         # (kaynak, yol) — dayanak "kaç kayıttan"
    kur_yok: Any = None                       # (kaynak, yol)
    motor: Optional[Dict] = None              # "Kendin kur" köprüsü: rapor_motoru tanımı
    notlar: Tuple[str, ...] = ()              # dayanakta sabit kapsam notu (ör. para birimi başına)
    satir_acilmaz: Optional[str] = None       # tablo satırı varlık değilse BİLİNÇLİ gerekçe (kimlik yok)
    motor_yok: Optional[str] = None           # "Kendin kur" yoksa gerekçe: motor aynı sayıyı veremez
    # Tur 41 P: raporun parametreleri (ad, değer) — ekranda/Excel Dayanak sayfasında yazılır; (conn, bağlam) → liste
    parametreler: Optional[Callable[[Any, "Baglam"], List[Tuple[str, str]]]] = None
    # Tur 46-C ek iş: parametre çubuğunun VERİDEN seçenekleri (kaynak, yol) — ör. dönem özeti sıralama birimleri
    secenekler: Any = None
    # Dayanakta SAYILAN kör noktalar (denetim T41 ş2): (ad, (kaynak, yol), açıklama) → "ad: n kalem — açıklama"
    # dayanak notu olarak ekranda ve Excel'in Dayanak sayfasında. Değer yoksa "veri yok" (0 uydurulmaz).
    dayanak_sayaclari: Tuple[Tuple[str, Any, str], ...] = ()
    # Kaynağın kendi ürettiği dayanak notu (metin; boşsa yazılmaz): ((kaynak, yol), ...) — ör. düşük güvenli tasarruf (M42)
    dinamik_notlar: Tuple[Tuple[str, Any], ...] = ()
    # Tur 77: ayar kapısı. motor_varyant = Kendin kur'un tesis tabanlı ya da tesis gruplu (talep) eşi · ikiz = aynı sorunun kapılı ikizi ·
    # kapili = rapor tümüyle kapıya bağlı. Kapı kapalıyken üçü de yanıtta ve katalogda yoktur.
    motor_varyant: Optional[Dict] = None
    ikiz: Optional[str] = None
    kapili: bool = False
    # Tur 77: varyantın ölçüsü hazır rapordan farklıysa adını söyleyen not; kapıya bağlı, kapalıyken yanıtta yok
    motor_varyant_notu: Optional[str] = None
    # Tur 87: cevap cümlesine giren, sayı kutusu olarak GÖSTERİLMEYEN değerler: ((ad, kaynak, yol), ...). Kaynak boş /
    # kilitliyse ya da değer sayı değilse None (cümle o parçayı yazmaz, uydurmaz)
    cevap_ek: Tuple[Tuple[str, str, Any], ...] = ()

    def kaynaklar(self) -> List[str]:
        ks = [s.kaynak for s in self.sayilar] + ([self.tablo.kaynak] if self.tablo else [])
        for x in (self.kayit, self.kur_yok, *(d[1] for d in self.dayanak_sayaclari)):
            if x:
                ks.append(x[0])
        return list(dict.fromkeys(ks))

    def aralikli(self) -> bool:
        """Tur 40: rapor tarih aralığı (bas–bit) alır mı — YALNIZ tüm kaynak uçları aralığı uyguluyorsa (biri
        uygulamıyorsa aralık sessizce yarım uygulanmaz; rapor aralıksız çalışır ve bunu söyler)."""
        return all(KAYNAKLAR[k].aralikli or KAYNAKLAR[k].kur is not None for k in self.kaynaklar())


def _sayac_notu(ad: str, n, aciklama: str) -> str:
    return f"{ad}: {_bin(n)} kalem — {aciklama}" if n is not None else f"{ad}: veri yok"


# ─── Biçim (cevap cümlesi) ─────────────────────────────────────────────────────────────────────────────────────────

def _bin(n: float) -> str:
    return f"{n:,.0f}".replace(",", ".")


def tl(v) -> str:
    return f"{_bin(v)} TL" if _sayi_mi(v) else VERI_YOK


def adet(v) -> str:
    return _bin(v) if _sayi_mi(v) else VERI_YOK


def yuzde(v) -> str:
    return ("%" + f"{v:.1f}".replace(".", ",")) if _sayi_mi(v) else VERI_YOK


def gun(v) -> str:
    return (f"{v:.1f}".replace(".", ",").replace(",0", "") + " gün") if _sayi_mi(v) else VERI_YOK


def tarih_tr(v) -> str:
    """Tur 94-E X2: cevap cümlesinde ISO tarih (yyyy-aa-gg[ ss:dd]) → gg.aa.yyyy; tarih değilse olduğu gibi."""
    s = str(v or "").strip()
    if not s:
        return VERI_YOK
    return _tr_tarih(s) if len(s) >= 10 and s[4] == "-" and s[7] == "-" and s[:4].isdigit() else s


def ay_tr(v) -> str:
    """Tur 94-E X2: cevap cümlesinde ISO ay (yyyy-aa) → aa.yyyy; ay değilse olduğu gibi."""
    s = str(v or "").strip()
    if not s:
        return VERI_YOK
    return f"{s[5:7]}.{s[:4]}" if len(s) == 7 and s[4] == "-" and s[:4].isdigit() else s


_KUR = Y("basis", "kur_kurali")
_KPI_KUR = Y("basis", "total_spend", "kur_kurali")


def _risk_turleri(ham):
    t = (ham or {}).get("totals") or {}
    adlar = (("single_source_products", "Tek kaynak ürün"), ("late_invoice_suppliers", "Faturası gelmemiş (tedarikçi)"),
             ("old_pending_orders", "Eski bekleyen sipariş"), ("gecikmis_kalem", "Gecikmiş açık kalem"))
    return [{"tur": ad, "sayi": (t.get(k) or {}).get("count"), "tutar_try": (t.get(k) or {}).get("amount")}
            for k, ad in adlar]


def _tasarruf_satirlari(ham):
    g = (ham or {}).get("gerceklesen_tasarruf") or {}
    rows = [g["try"]] if isinstance(g.get("try"), dict) else []
    return rows + [x for x in (g.get("doviz") or []) if isinstance(x, dict)]


def _tasarruf_cevabi(v) -> str:
    """RF: eksi 'sağlanan' "−X sağladık" diye okunmaz — medyan teklifin üstünde sipariş verildi demektir."""
    s = v.get("saglanan_tl")
    kacan = f"en ucuzu seçmediğimiz için {tl(v.get('kacan_tl'))} kaçtı."
    if isinstance(s, (int, float)) and s < 0:
        return f"TL tarafında medyan teklifin {tl(-s)} üstünde sipariş verdik; {kacan}"
    if not _sayi_mi(s):
        return f"Teklifle sağlanan (TL): {VERI_YOK}; {kacan}"
    return f"Teklifle TL tarafında medyan teklife göre {tl(s)} sağladık; {kacan}"


def _firma_fatura(ham):
    out = []
    for s in (ham or {}).get("satirlar") or []:
        ff = al(s, Y("nakit", "fatura_farki")) or {}
        out.append({"firma_id": s.get("company_id"), "firma": s.get("company_name"), "fark_try": ff.get("deger"), "fazla_try": ff.get("fazla_try"),
                    "eksik_try": ff.get("eksik_try"), "fazla_kalem": ff.get("fazla_kalem"),
                    "eksik_kalem": ff.get("eksik_kalem"), "karsilastirilan": ff.get("karsilastirilan"),
                    "kur_yok": ff.get("kur_yok"), "fiyatsiz_faturali": ff.get("fiyatsiz_faturali"),
                    "faturasiz": ff.get("faturasiz"), "supheli": ff.get("supheli"),
                    # Tur 48-L: fatura PB dökümden / KDV dahil kalem sayısı + çapraz kuru olmayan (toplama girmez)
                    "fatura_kur_yok": ff.get("fatura_kur_yok"), "pb_dokumden": ff.get("pb_dokumden"),
                    "kdv_dahil": ff.get("kdv_dahil"),
                    # Tur 48-T: KDV dahil ama gerçek oran yok / tutarsız — fark doğrulanamaz, toplama girmez
                    "kdv_belirsiz": ff.get("kdv_belirsiz"), "kdv_tutarsiz": ff.get("kdv_tutarsiz"),
                    # Tur 90-B: kur farkı olabilir (fatura günü kuru yok) + fatura günü kuruyla ayrılan kur farkı TL
                    "fatura_kur_farki": ff.get("fatura_kur_farki"), "kur_farki_try": ff.get("kur_farki_try"),
                    # Tur 77: fatura farkı kalem düzeyinde: yalnız karşılaştırılan kalemi olan tesis
                    "tesis_kirilimi": [k for k in s.get("tesis_kirilimi") or []
                                       if al(k, Y("nakit", "fatura_farki", "karsilastirilan"))]})
    return out


def _en_yuksek_ay(ham):
    xs = [x for x in (ham or []) if _sayi_mi(x.get("total_spend"))]
    return max(xs, key=lambda x: x["total_spend"]) if xs else None


# ─── Tur 40 yardımcıları: yanıtın KENDİ satırlarından seçim/sayım (yeni sorgu yok) ────────────────────────────────

def _son_degisim(satir):
    """Isı haritası satırı: ilk alım ayına göre EN SON hesaplanan % değişim (boş/şüpheli ay atlanır)."""
    xs = [x for x in (satir.get("degisim_pct") or []) if _sayi_mi(x)]
    return xs[-1] if xs else None


KONSOLIDASYON_NEDENI = {"kalem_yok": "en az iki tedarikçiden alınan ürün yok",
                        "kur_yok": "fiyat farkı var ama kur ya da miktar yok — TL etkisi hesaplanamadı"}


def _kons_neden(ham):
    return KONSOLIDASYON_NEDENI.get(al(ham, Y("konsolidasyon", "neden")))


def _kons_diger(ham):
    k = (ham or {}).get("konsolidasyon")
    return None if not isinstance(k, dict) else ((k.get("diger") or {}).get("urun") or 0)


def _firma_toplamlari(liste):
    """Kategori harcaması satırları (firma × kategori) → firma başına toplam (aynı satırların toplamı)."""
    if not isinstance(liste, list):
        return None
    t: Dict[str, float] = {}
    for x in liste:
        if _sayi_mi(x.get("total_spend")):
            t[x.get("company_name") or "(firma yok)"] = t.get(x.get("company_name") or "(firma yok)", 0.0) + x["total_spend"]
    return t


def _en_cok_firma(liste):
    t = _firma_toplamlari(liste)
    return max(t.items(), key=lambda kv: (kv[1], kv[0])) if t else None


def _doviz_satirlari(ham):
    return [x for x in (ham or {}).get("para_birimleri") or [] if x.get("para_birimi") != "TL"]


def _doviz_tl(ham):
    xs = [x["tl"] for x in _doviz_satirlari(ham) if _sayi_mi(x.get("tl"))]
    return round(sum(xs), 2) if xs else (0 if not _doviz_satirlari(ham) and (ham or {}).get("para_birimleri") else None)


def _doviz_pay(ham):
    d, t = _doviz_tl(ham), al(ham, Y("toplam", "degerler", "harcama"))
    return round(d / t * 100, 2) if (_sayi_mi(d) and _sayi_mi(t) and t) else None


def _k_satirlar(ham):
    return al(ham, Y("karsilastirma", "satirlar"))


ONCESI_YOK = "seçili dönemden önce görünür veride kayıt yok — 'ilk kez' ayrımı yapılamaz"


def _yeni_tedarikciler(ham):
    """Karşılaştırma satırları (taban = tedarikçi): önceki dönemde (verinin başından) satırı YOK, seçili dönemde VAR →
    ilk kez. Varlık kalem sayısından (harcama kur yok yüzünden boş olabilir — "kaydı yok" sayılmaz). Önceki dönemde hiç
    kayıt yoksa ayrım yapılamaz → None."""
    k = (ham or {}).get("karsilastirma") if isinstance(ham, dict) else None
    if not isinstance(k, dict) or not al(k, Y("toplam", "kalem_c1")):
        return None
    out = []
    for x in k.get("satirlar") or []:
        if not x.get("kalem_c1") and x.get("kalem_c2"):      # F40: iptal dışı kalem sayısı (0 = kaydı yok)
            out.append({"supplier_id": x["anahtar"], "tedarikci": x["etiket"], "kalem": x["kalem_c2"],
                        "harcama": x.get("c2")})
    out.sort(key=lambda r: (r["harcama"] is None, -(r["harcama"] or 0), str(r["tedarikci"])))
    return out


def _yeni_neden(ham):
    return ONCESI_YOK if isinstance(ham, dict) and isinstance(ham.get("karsilastirma"), dict) and         not al(ham, Y("karsilastirma", "toplam", "kalem_c1")) else None


RAPORLAR: List[Rapor] = [
    # ── Harcama ve tedarikçi ──
    Rapor(
        "tedarikci-harcama", "harcama", "Hangi tedarikçiye ne kadar sipariş verdik?",
        "Tedarikçi başına harcama; firmaya, kategoriye ya da aya göre kır.", ("tedarikciler",),
        sayilar=[
            Sayi("harcama", "Toplam sipariş tutarı", "tedarikciler", Y("basis", "grand_total_try"), "TL", _KUR,
                 n=None),
            Sayi("tedarikci", "Tedarikçi", "tedarikciler", Y("total"), "tedarikçi",
                 "görünür veride siparişi olan tedarikçi (süzgeçli)"),
            Sayi("siparis", "Sipariş", "kpis", Y("order_count"), "sipariş",
                 Y("basis", "iptal", "kural"), n=Y("basis", "order_count")),
            Sayi("en_buyuk_pay", "En büyük tedarikçinin payı", "tedarikciler", Y("data", 0, "spend_share_pct"), "%",
                 Y("basis", "spend_share_denominator")),
            Sayi("hhi", "Yoğunlaşma (HHI)", "kpis", Y("hhi"), "puan",
                 "tedarikçi paylarının kareleri toplamı (0–10.000)", n=Y("basis", "hhi", "supplier_groups")),
            Sayi("kur_yok", "Kur yok kalem", "kpis", Y("basis", "total_spend", "missing_rate"), "kalem", _KPI_KUR),
        ],
        tablo=Tablo("tedarikciler", Y("data"), [
            Sutun("tedarikci", "Tedarikçi", "text", Y("name")),
            Sutun("siparis", "Sipariş", "int", Y("order_count"), toplanir=True),
            Sutun("harcama", "Sipariş tutarı (TL)", "money", Y("total_spend")),
            Sutun("pay", "Pay %", "pct", Y("spend_share_pct")),
            Sutun("segment", "Segment", "text", Y("segment"), etiket="segment"),
        ], toplam={"harcama": Y("basis", "grand_total_try")}, tum_sayi=Y("total")),
        grafik=Grafik("cubuk", "tedarikci", "harcama", 10),
        cevap=lambda v: (f"{adet(v['tedarikci'])} tedarikçiye toplam {tl(v['harcama'])} sipariş verdik; "
                         f"en büyük tedarikçinin payı {yuzde(v['en_buyuk_pay'])}."),
        sutunlar=("siparis.tedarikci", "kalem.tutar"),
        kayit=("kpis", Y("basis", "item_count")), kur_yok=("kpis", Y("basis", "total_spend", "missing_rate")),
        motor={"taban": "tedarikci", "olculer": ["harcama", "siparis_sayisi", "kalem_sayisi"]},
        motor_varyant={"taban": "tesis", "olculer": ["harcama", "siparis_sayisi", "kalem_sayisi"], "gruplar": ["tedarikci"]},
        notlar=("Tutar sipariş tutarıdır (ödeme kaydı değil).",),
    ),
    Rapor(
        "aylik-harcama", "harcama", "Harcamamız aydan aya nasıl değişti?",
        "24 ay, her firma ayrı çizgi; geçen yılla fark.", ("ozet",),
        sayilar=[
            Sayi("harcama", "Dönem harcaması", "kpis", Y("total_spend"), "TL", _KPI_KUR,
                 n=Y("basis", "total_spend", "n")),
            Sayi("gecen_yil", "Geçen yıl harcaması", "kpis_onceki", Y("total_spend"), "TL", _KPI_KUR,
                 n=Y("basis", "total_spend", "n")),
            Sayi("en_yuksek_ay", "En yüksek ay", "aylik", lambda h: _en_yuksek_ay(h)["month"], "ay",
                 "dönem harcaması en büyük ay (dönem tarihi: sipariş tarihi, yoksa onay tarihi)"),
            Sayi("en_yuksek_tutar", "En yüksek ayın harcaması", "aylik", lambda h: _en_yuksek_ay(h)["total_spend"],
                 "TL", "o ayın kur çevrimli harcaması"),
            Sayi("siparis", "Sipariş", "kpis", Y("order_count"), "sipariş", Y("basis", "iptal", "kural")),
            Sayi("kur_yok", "Kur yok kalem", "kpis", Y("basis", "total_spend", "missing_rate"), "kalem", _KPI_KUR),
        ],
        tablo=Tablo("aylik", lambda h: h if isinstance(h, list) else [], [
            Sutun("ay", "Ay", "text", Y("month")),
            Sutun("harcama", "Harcama (TL)", "money", Y("total_spend")),
            Sutun("siparis", "Sipariş", "int", Y("order_count"), toplanir=True),
            Sutun("kalem", "Kalem", "int", Y("item_count"), toplanir=True),
            Sutun("iptal", "İptal kalem", "int", Y("iptal_items"), toplanir=True),
        ]),
        grafik=Grafik("cizgi", "ay", "harcama", 24),
        cevap=lambda v: (f"Dönemde {tl(v['harcama'])} harcadık (geçen yıl {tl(v['gecen_yil'])}); "
                         f"en yüksek ay {ay_tr(v['en_yuksek_ay'])}."),
        sutunlar=("kalem.tutar", "siparis.onay_tarihi"),
        kayit=("kpis", Y("basis", "item_count")), kur_yok=("kpis", Y("basis", "total_spend", "missing_rate")),
        motor={"taban": "firma", "olculer": ["harcama", "siparis_sayisi"], "gruplar": ["ay"]},
        motor_varyant={"taban": "tesis", "olculer": ["harcama", "siparis_sayisi"], "gruplar": ["ay"]},
    ),
    Rapor(
        "kategori-tedarikci", "harcama", "Hangi kategoride kaç tedarikçiyle çalışıyoruz?",
        "Kategori başına tedarikçi sayısı ve ilk üçün payı.", ("analizler",),
        sayilar=[
            Sayi("grup", "Kategori grubu", "portfoy", lambda h: _uzunluk(al(h, Y("hhi", "satirlar"))), "grup",
                 Y("hhi", "kural")),
            Sayi("tedarikci", "Tedarikçi", "portfoy", Y("ozet", "tedarikci"), "tedarikçi", Y("segmentler", "kural")),
            Sayi("yogun", "Yoğun grup (eşik üstü)", "portfoy",
                 lambda h: _say(lambda x: bool(x.get("yogun")))(al(h, Y("hhi", "satirlar"))), "grup",
                 Y("hhi", "kural")),
            Sayi("esik", "Yoğunluk eşiği (HHI)", "portfoy", Y("hhi", "esik"), "puan", "Ayarlar'dan", bos_saymaz=True),
            Sayi("kategorisiz", "Kategorisiz kalem", "portfoy", Y("hhi", "kategorisiz_kalem"), "kalem",
                 "kategorisi boş kalem hesaba girmez"),
            Sayi("kur_yok", "Kur yok kalem", "portfoy", Y("hhi", "kur_yok"), "kalem", Y("hhi", "kural")),
        ],
        tablo=Tablo("portfoy", Y("hhi", "satirlar"), [
            Sutun("grup", "Kategori grubu", "text", Y("grup")),
            Sutun("tedarikci", "Tedarikçi", "int", Y("tedarikci")),
            Sutun("en_buyuk_pay", "En büyük pay %", "pct", Y("en_buyuk_pay_pct")),
            Sutun("hhi", "HHI", "int", Y("hhi")),
            Sutun("harcama", "Harcama (TL)", "money", Y("harcama_try")),
        ]),
        grafik=Grafik("cubuk", "grup", "tedarikci", 12),
        cevap=lambda v: (f"{adet(v['grup'])} kategori grubunda toplam {adet(v['tedarikci'])} tedarikçiyle "
                         f"çalışıyoruz; {adet(v['yogun'])} grup yoğun."),
        sutunlar=("kalem.kategori", "siparis.tedarikci"),
        kur_yok=("portfoy", Y("hhi", "kur_yok")),
        motor={"taban": "firma", "olculer": ["tedarikci_sayisi", "harcama"], "gruplar": ["kategori"]},
        motor_varyant={"taban": "tesis", "olculer": ["tedarikci_sayisi", "harcama"], "gruplar": ["kategori"]},
    ),
    Rapor(
        "tek-kaynak", "harcama", "Hangi ürünleri tek kaynaktan alıyoruz?",
        "Son 12 ayda tek tedarikçiden alınan ürünler ve harcaması.", ("risk",),
        sayilar=[
            Sayi("urun", "Tek kaynak ürün", "risk", Y("totals", "single_source_products", "count"), "ürün",
                 Y("basis", "single_source_products", "tanim")),
            Sayi("tutar", "Harcaması", "risk", Y("totals", "single_source_products", "amount"), "TL", _KUR),
            Sayi("pencere", "Pencere", "risk", Y("basis", "single_source_products", "window_months"), "ay",
                 "veri tarihine göre son N ay (Ayarlar)", bos_saymaz=True),
            Sayi("esik", "Harcama eşiği", "risk", Y("basis", "single_source_products", "threshold_try"), "TL",
                 "Ayarlar'dan", bos_saymaz=True),
            Sayi("coklu", "Çok kaynaklı ürün (hariç)", "risk",
                 Y("basis", "single_source_products", "excluded_multi_supplier"), "ürün",
                 Y("basis", "single_source_products", "tanim")),
        ],
        tablo=Tablo("risk", Y("single_source_products"), [
            Sutun("urun", "Ürün", "text", Y("product_name")),
            Sutun("kod", "Ürün kodu", "text", Y("product_code")),
            Sutun("tedarikci", "Tedarikçi", "text", Y("supplier_name")),
            Sutun("siparis", "Sipariş", "int", Y("order_count")),
            Sutun("harcama", "Harcama (TL)", "money", Y("total_spend")),
        ], toplam={"harcama": Y("totals", "single_source_products", "amount")},
            tum_sayi=Y("totals", "single_source_products", "count")),
        grafik=Grafik("cubuk", "urun", "harcama", 10),
        cevap=lambda v: f"{adet(v['urun'])} ürünü tek kaynaktan alıyoruz; harcaması {tl(v['tutar'])}.",
        sutunlar=("kalem.urun", "siparis.tedarikci"),
        kayit=("risk", Y("basis", "single_source_products", "products_in_window")),
    ),
    # ── Tur 40: harcama — kategori değişimi, firma × kategori, döviz, ilk kez çalışılan tedarikçi ──
    Rapor(
        "kategori-degisim", "harcama", "Hangi kategoride harcama arttı ya da azaldı?",
        "Kategori başına iki dönem harcaması ve farkı; seçili yıl önceki yılla, tarih aralığı önceki eşit aralıkla.",
        ("ozet", "urunler"),
        sayilar=[
            Sayi("onceki", "Önceki dönem harcaması", "motor_kategori", Y("karsilastirma", "toplam", "c1"), "TL",
                 Y("dayanak", "kur_kurali"), n=Y("karsilastirma", "toplam", "n_c1"), neden=Y("karsilastirma", "kilit")),
            Sayi("simdi", "Seçili dönem harcaması", "motor_kategori", Y("karsilastirma", "toplam", "c2"), "TL",
                 Y("dayanak", "kur_kurali"), n=Y("karsilastirma", "toplam", "n_c2"), neden=Y("karsilastirma", "kilit")),
            Sayi("fark", "Fark", "motor_kategori", Y("karsilastirma", "toplam", "fark"), "TL",
                 "seçili dönem − önceki dönem (kur çevrimli)", neden=Y("karsilastirma", "kilit")),
            Sayi("degisim", "Değişim", "motor_kategori", Y("karsilastirma", "toplam", "degisim_pct"), "%",
                 "fark ÷ önceki dönem", neden=Y("karsilastirma", "kilit")),
            Sayi("artan", "Harcaması artan kategori", "motor_kategori",
                 lambda h: _say(lambda x: _sayi_mi(x.get("fark")) and x["fark"] > 0)(_k_satirlar(h)), "kategori",
                 "iki dönemde de harcaması bilinen ve artan kategori", neden=Y("karsilastirma", "kilit")),
            Sayi("azalan", "Harcaması azalan kategori", "motor_kategori",
                 lambda h: _say(lambda x: _sayi_mi(x.get("fark")) and x["fark"] < 0)(_k_satirlar(h)), "kategori",
                 "iki dönemde de harcaması bilinen ve azalan kategori; tek dönemde olan kategorinin farkı yok",
                 neden=Y("karsilastirma", "kilit")),
        ],
        tablo=Tablo("motor_kategori", Y("karsilastirma", "satirlar"), [
            Sutun("kategori", "Kategori", "text", Y("etiket")),
            Sutun("onceki", "Önceki dönem (TL)", "money", Y("c1")),
            Sutun("simdi", "Seçili dönem (TL)", "money", Y("c2")),
            Sutun("fark", "Fark (TL)", "money", Y("fark")),
            Sutun("degisim", "Değişim %", "pct", Y("degisim_pct")),
        ]),
        grafik=Grafik("cubuk", "kategori", "fark", 12),
        cevap=lambda v: (f"Harcama önceki dönemde {tl(v['onceki'])}, seçili dönemde {tl(v['simdi'])}; "
                         f"{adet(v['artan'])} kategoride arttı, {adet(v['azalan'])} kategoride azaldı."),
        sutunlar=("kalem.kategori", "kalem.tutar"),
        kayit=("motor_kategori", Y("karsilastirma", "toplam", "kalem_c2")),
        kur_yok=("motor_kategori", Y("karsilastirma", "toplam", "kur_yok_c2")),
        motor={"taban": "firma", "olculer": ["harcama"], "gruplar": ["kategori"]},
        motor_varyant={"taban": "tesis", "olculer": ["harcama"], "gruplar": ["kategori"]},
        notlar=("İki dönem: tarih aralığı seçiliyse aralık ile hemen önceki eşit uzunlukta aralık; yoksa seçili yıl ile "
                "bir önceki yıl. Yıl da aralık da yoksa karşılaştırma yapılmaz.",
                "Bir dönemde hiç kalem yoksa fark çizilmez (veri yok, 0 değil). Kategorisi boş kalem ayrı satırda.",
                "Kur yok kalemi TL toplamına girmez, sayılır (seçili dönem)."),
    ),
    Rapor(
        "firma-harcama", "harcama", "Hangi firmamız ne kadar harcıyor, neye?",
        "Firma × kategori harcaması; yalnız yetkili olduğunuz firmalar.", ("ozet",),
        sayilar=[
            Sayi("firma", "Firma", "kategori_harcama", lambda h: len(_firma_toplamlari(h) or {}) or None, "firma",
                 "harcaması olan, görmeye yetkili olduğunuz firma"),
            Sayi("harcama", "Toplam harcama", "kategori_harcama", _topla(("total_spend",)), "TL",
                 "firma × kategori satırlarının toplamı (kur çevrimli; harcaması 0 ya da bilinmeyen satır listelenmez)"),
            Sayi("en_cok", "En çok harcayan firma", "kategori_harcama", lambda h: _en_cok_firma(h)[0], "firma",
                 "kategorileri toplamı en büyük firma"),
            Sayi("en_cok_tutar", "Onun harcaması", "kategori_harcama", lambda h: round(_en_cok_firma(h)[1], 2), "TL",
                 "o firmanın kategori satırlarının toplamı"),
            Sayi("satir", "Firma × kategori satırı", "kategori_harcama", _uzunluk, "satır",
                 "harcaması pozitif firma × kategori grubu"),
            Sayi("kur_yok", "Kur yok kalem", "kpis", Y("basis", "total_spend", "missing_rate"), "kalem", _KPI_KUR),
        ],
        tablo=Tablo("kategori_harcama", lambda h: h if isinstance(h, list) else [], [
            Sutun("firma", "Firma", "text", Y("company_name")),
            TESIS_SUTUNU,
            Sutun("kategori", "Kategori", "text", Y("category")),
            Sutun("harcama", "Harcama (TL)", "money", Y("total_spend")),
            Sutun("siparis", "Sipariş", "int", Y("order_count")),
        ]),
        cevap=lambda v: (f"{adet(v['firma'])} firma toplam {tl(v['harcama'])} harcadı; en çok harcayan "
                         f"{v['en_cok'] or VERI_YOK} ({tl(v['en_cok_tutar'])})."),
        sutunlar=("kalem.tutar", "kalem.kategori"),
        kur_yok=("kpis", Y("basis", "total_spend", "missing_rate")),
        motor={"taban": "firma", "olculer": ["harcama", "siparis_sayisi"], "gruplar": ["kategori"]},
        ikiz="tesis-harcama",
        notlar=("Yalnız görmeye yetkili olduğunuz firmalar listelenir (firma yetkisi).",
                "Kategorisi boş kalem “Diğer” satırındadır; harcaması 0 ya da kur yok yüzünden bilinmeyen grup listelenmez."),
    ),
    Rapor(
        "tesis-harcama", "harcama", "Hangi tesisimiz ne kadar harcıyor?",
        "Tesis başına harcama, firma harcaması raporuyla aynı küme; yalnız yetkili olduğunuz tesisler.", ("ozet",),
        sayilar=[
            Sayi("tesis", "Tesis", "tesis_harcama", Y("tesis"), "tesis",
                 "harcaması olan, görmeye yetkili olduğunuz tesis; atanmamış kova sayılmaz"),
            Sayi("harcama", "Toplam harcama", "tesis_harcama", Y("toplam"), "TL",
                 "tesis satırlarının toplamı, atanmamış dahil; firma harcaması raporunun toplamına eşittir"),
            Sayi("en_cok", "En çok harcayan", "tesis_harcama", Y("satirlar", 0, "ad"), "tesis",
                 "harcaması en büyük satır"),
            Sayi("en_cok_tutar", "Onun harcaması", "tesis_harcama", Y("satirlar", 0, "harcama"), "TL",
                 "o satırın toplamı"),
            Sayi("atanmamis", "Tesisi atanmamış harcama", "tesis_harcama", Y("atanmamis_try"), "TL",
                 "kalemi tesise atanmamış harcama; atanmamış kalem yoksa veri yok"),
            Sayi("kur_yok", "Kur yok kalem", "kpis", Y("basis", "total_spend", "missing_rate"), "kalem", _KPI_KUR),
        ],
        tablo=Tablo("tesis_harcama", Y("satirlar"), [
            Sutun("ad", "Tesis", "text", Y("ad")),
            Sutun("harcama", "Harcama (TL)", "money", Y("harcama")),
            Sutun("pay", "Pay %", "pct", Y("pay_pct")),
            Sutun("kategori", "Kategori", "int", Y("kategori")),
        ], toplam={"harcama": Y("toplam")}, kayit=("tesis", Y("tesis_id"))),   # atanmamış kovanın kimliği yok: satır bağlantısız
        grafik=Grafik("cubuk", "ad", "harcama", 12),
        cevap=lambda v: (f"{adet(v['tesis'])} tesis için toplam {tl(v['harcama'])} harcama var; en çok harcayan "
                         f"{v['en_cok'] or VERI_YOK} ({tl(v['en_cok_tutar'])})."),
        sutunlar=("kalem.tutar",),
        kur_yok=("kpis", Y("basis", "total_spend", "missing_rate")),
        kapili=True,
        notlar=("Karışık sipariş kalem düzeyinde bölünür; hiçbir tutar iki kez sayılmaz.",
                "Kalemi tesise atanmamış harcama “Tesis atanmamış” satırındadır.",
                "Harcaması 0 ya da kur yok yüzünden bilinmeyen firma × kategori grubu firma harcaması raporundaki gibi girmez."),
    ),
    Rapor(
        "doviz", "harcama", "Döviz cinsinden ne kadar alıyoruz, kur bize ne kadara mal oldu?",
        "Para birimi başına kendi tutarı ve siparişin kuruyla TL karşılığı; kuru olmayan kalem ayrı sayılır.", ("ozet",),
        sayilar=[
            Sayi("doviz_tl", "Döviz harcamasının TL karşılığı", "motor_doviz", _doviz_tl, "TL",
                 Y("dayanak", "kur_kurali")),
            Sayi("pay", "Dövizin payı", "motor_doviz", _doviz_pay, "%", "döviz TL karşılığı ÷ toplam TL harcama"),
            Sayi("para_birimi", "Döviz cinsi", "motor_doviz", lambda h: len(_doviz_satirlari(h)), "para birimi",
                 "TL dışındaki para birimi"),
            Sayi("toplam", "Toplam harcama", "motor_doviz", Y("toplam", "degerler", "harcama"), "TL",
                 Y("dayanak", "kur_kurali"), n=Y("toplam", "n", "harcama")),
            Sayi("kalem", "Kalem", "motor_doviz", Y("toplam", "kalem"), "kalem", "iptal dışı kalem"),
            Sayi("kur_yok", "Kur yok kalem", "motor_doviz", Y("toplam", "kur_yok"), "kalem", Y("dayanak", "kur_kurali")),
        ],
        tablo=Tablo("motor_doviz", Y("para_birimleri"), [
            Sutun("para_birimi", "Para birimi", "text", Y("para_birimi")),
            Sutun("tutar", "Tutar (kendi para biriminde)", "num", Y("tutar")),
            Sutun("tl", "TL karşılığı", "money", Y("tl")),
            Sutun("kalem", "Kalem", "int", Y("kalem"), toplanir=True),
            Sutun("kur_yok", "Kur yok kalem", "int", Y("kur_yok"), toplanir=True),
        ]),
        grafik=Grafik("cubuk", "para_birimi", "tl", 10),
        cevap=lambda v: (f"Harcamanın {tl(v['doviz_tl'])} kadarı ({yuzde(v['pay'])}) dövizle; "
                         f"{adet(v['kur_yok'])} kalemin kuru yok, TL toplamına girmedi."),
        sutunlar=("kalem.tutar",),
        kayit=("motor_doviz", Y("toplam", "kalem")), kur_yok=("motor_doviz", Y("toplam", "kur_yok")),
        motor={"taban": "firma", "olculer": ["harcama"], "gruplar": ["para_birimi"]},
        motor_varyant={"taban": "tesis", "olculer": ["harcama"], "gruplar": ["para_birimi"]},
        notlar=("TL karşılığı siparişin kendi kuruyla; kuru olmayan döviz kalemi TL toplamına girmez, “Kur yok” "
                "sayılır — tahmini kur kullanılmaz.",
                "Kur farkı (sipariş kuru ile ödeme günü kuru arasındaki fark) hesaplanmaz: ödeme günü kuru verisi yok."),
    ),
    Rapor(
        "yeni-tedarikci", "harcama", "Bu dönemde ilk kez çalıştığımız tedarikçiler hangileri, ne kadar harcadık?",
        "Seçili dönemden önce hiç siparişi olmayan tedarikçiler ve dönemdeki harcaması.", ("tedarikciler",),
        sayilar=[
            Sayi("yeni", "İlk kez çalışılan tedarikçi", "motor_yeni", lambda h: _uzunluk(_yeni_tedarikciler(h)),
                 "tedarikçi", "seçili dönemde kalemi var, önceki dönemde (verinin başından) hiç kalemi yok",
                 neden=_yeni_neden),
            Sayi("harcama", "Onlara harcama", "motor_yeni", lambda h: _topla(("harcama",))(_yeni_tedarikciler(h)),
                 "TL", Y("dayanak", "kur_kurali"), neden=_yeni_neden),
            Sayi("donem_tedarikci", "Dönemde çalışılan tedarikçi", "motor_yeni",
                 lambda h: _say(lambda x: bool(x.get("kalem_c2")))(_k_satirlar(h)), "tedarikçi",
                 "seçili dönemde kalemi olan tedarikçi"),
            Sayi("donem_harcama", "Dönem harcaması", "motor_yeni", Y("karsilastirma", "toplam", "c2"), "TL",
                 Y("dayanak", "kur_kurali"), n=Y("karsilastirma", "toplam", "n_c2"), neden=Y("karsilastirma", "kilit")),
            Sayi("kur_yok", "Kur yok kalem (dönem)", "motor_yeni", Y("karsilastirma", "toplam", "kur_yok_c2"), "kalem",
                 Y("dayanak", "kur_kurali")),
        ],
        tablo=Tablo("motor_yeni", _yeni_tedarikciler, [
            Sutun("tedarikci", "Tedarikçi", "text", Y("tedarikci")),
            Sutun("harcama", "Dönem harcaması (TL)", "money", Y("harcama")),
            Sutun("kalem", "Kalem", "int", Y("kalem"), toplanir=True),
        ]),
        grafik=Grafik("cubuk", "tedarikci", "harcama", 10),
        cevap=lambda v: (f"Bu dönemde {adet(v['yeni'])} tedarikçiyle ilk kez çalıştık; onlara {tl(v['harcama'])} "
                         f"harcadık (dönemde toplam {adet(v['donem_tedarikci'])} tedarikçi)."),
        sutunlar=("siparis.tedarikci",),
        kayit=("motor_yeni", Y("karsilastirma", "toplam", "kalem_c2")),
        kur_yok=("motor_yeni", Y("karsilastirma", "toplam", "kur_yok_c2")),
        notlar=("İlk kez = seçili dönemden ÖNCE görünür veride (firma yetkiniz ve süzgeçle) hiç kalemi olmayan tedarikçi; "
                "verinin başlangıcından önceki alımlar bilinmez.",
                "Dönem: tarih aralığı, yoksa seçili yılın tamamı; ikisi de yoksa rapor çalışmaz."),
    ),
    # ── Tur 40: Ürün ve fiyat ──
    Rapor(
        "urun-aralik", "urun", "Bu tarih aralığında hangi ürünleri, kaç adet, kaça aldık?",
        "Ürün başına miktar, harcama ve son birim fiyat; tarih aralığı yıl yerine geçer.", ("urunler",),
        sayilar=[
            Sayi("urun", "Ürün", "urunler", Y("total"), "ürün", Y("basis", "period", "donem_kurali"),
                 n=Y("basis", "sayilar", "items")),
            Sayi("harcama", "Toplam harcama (ürünsüz kalem dahil)", "urunler", Y("basis", "spend_total_try"), "TL",
                 Y("basis", "kur_kurali")),
            Sayi("siparis", "Sipariş", "urunler", Y("basis", "sayilar", "orders"), "sipariş",
                 "ürünü olan kalemi bulunan sipariş"),
            Sayi("urunsuz", "Ürünü boş kalem", "urunler", Y("basis", "sayilar", "items_no_product"), "kalem",
                 "ürün listesine girmez, sayılır"),
            Sayi("kur_yok", "Kur yok kalem", "urunler", Y("basis", "sayilar", "missing_rate_items"), "kalem",
                 Y("basis", "kur_kurali")),
        ],
        tablo=Tablo("urunler", Y("data"), [
            Sutun("urun", "Ürün", "text", Y("name")),
            Sutun("kod", "Ürün kodu", "text", Y("code")),
            Sutun("miktar", "Miktar", "num", Y("quantity")),
            Sutun("birim", "Birim", "text", Y("quantity_unit")),
            Sutun("miktar_notu", "Miktar notu", "text", Y("quantity_reason"), etiket="miktar_neden"),
            Sutun("harcama", "Harcama (TL)", "money", Y("total_spend")),
            Sutun("son_fiyat", "Son birim fiyat", "fiyat", Y("last_unit_price")),
            Sutun("para_birimi", "Para birimi", "text", Y("currency")),
            Sutun("siparis", "Sipariş", "int", Y("order_count")),
        ], tum_sayi=Y("total")),
        grafik=Grafik("cubuk", "urun", "harcama", 10),
        cevap=lambda v: (f"{adet(v['urun'])} ürün için {adet(v['siparis'])} sipariş verdik; dönemin toplam harcaması "
                         f"{tl(v['harcama'])}."),
        sutunlar=("kalem.urun", "kalem.birim_fiyat"),
        kayit=("urunler", Y("basis", "sayilar", "items")), kur_yok=("urunler", Y("basis", "sayilar", "missing_rate_items")),
        # Tur 63-H EK-H3: motor karşılığı — satır kümesi, sıra, miktar/birim, harcama, sipariş hazırla birebir
        # (tests/test_t63f_hazir_esdeger.py); son birim fiyat + para birimi kopyada yok (MOTOR_EKSIK)
        motor={"taban": "urun", "olculer": ["miktar", "harcama", "siparis_sayisi"],
               "siralama": {"alan": "olcu:harcama", "yon": "azalan"}},
        # Tur 77: ürün boyutu motorda yok, tesis tabanı ürünle kırılamaz; ürün tabanı tesise göre kırılır (ürün × tesis)
        motor_varyant={"taban": "urun", "olculer": ["miktar", "harcama", "siparis_sayisi"], "gruplar": ["tesis"],
                       "siralama": {"alan": "olcu:harcama", "yon": "azalan"}},
        notlar=("Miktar yalnız tek birimde toplanır; birim karışık, bilinmiyor ya da miktar boşsa boş kalır ve "
                "nedeni “Miktar notu”nda yazar.",
                "Son birim fiyat ürünün en son alımının kendi para birimindedir (kur çevrilmez).",
                "Tarih aralığı seçilirse yıl yerine geçer (dönem tarihi: sipariş tarihi, yoksa onay tarihi; uçlar dahil)."),
    ),
    Rapor(
        "fiyat-artis", "urun", "Hangi ürünün birim fiyatı arttı, ne kadar?",
        "Önceki alıma göre pahalı alınan kalemler ve TL etkisi; ürün başına ilk alım ayına göre son değişim.",
        ("urunler",),
        sayilar=[
            Sayi("pahali", "Önceki alıma göre pahalı kalem", "fiyat_teklif", Y("onceki_alim", "kalem"), "kalem",
                 Y("onceki_alim", "kural"), n=Y("onceki_alim", "karsilastirilan")),
            Sayi("etki", "TL etkisi", "fiyat_teklif", Y("onceki_alim", "etki_try"), "TL", Y("onceki_alim", "kural")),
            Sayi("karsilastirilan", "Karşılaştırılan kalem", "fiyat_teklif", Y("onceki_alim", "karsilastirilan"), "kalem",
                 Y("basis", "karsilastirma_kurali_metni")),
            Sayi("birim_yok", "Birimi bilinmeyen kalem", "fiyat_teklif", Y("basis", "birim_bilinmeyen_kalem"), "kalem",
                 Y("basis", "karsilastirma_kurali_metni")),
            Sayi("supheli", "Karşılaştırmadan çıkarılan (10× şüpheli)", "fiyat_teklif", Y("suphe", "kalem"), "kalem",
                 Y("suphe", "kural")),
            Sayi("kur_yok", "Kur yok kalem", "fiyat_teklif", Y("onceki_alim", "kur_yok"), "kalem", Y("onceki_alim", "kural")),
        ],
        tablo=Tablo("fiyat_teklif", Y("isi_haritasi", "satirlar"), [
            Sutun("urun", "Ürün", "text", Y("product_name")),
            Sutun("para_birimi", "Para birimi", "text", Y("currency")),
            Sutun("birim", "Birim", "text", Y("unit")),
            Sutun("baz_ay", "İlk alım ayı", "text", Y("baz_ay")),
            Sutun("degisim", "Son değişim %", "pct", _son_degisim),
            Sutun("harcama", "Harcama (TL)", "money", Y("spend_try")),
            Sutun("alim_fiyat", "Ort. alım birim fiyatı", "fiyat", Y("alim_fiyat")),
            Sutun("teklif_en_dusuk", "En düşük teklif birim fiyatı", "fiyat", Y("teklif_en_dusuk")),
            Sutun("teklif_ort", "Ortalama teklif birim fiyatı", "fiyat", Y("teklif_ort")),
            Sutun("alim_teklif_farki", "Alım − en düşük teklif", "fiyat", Y("alim_teklif_farki")),
        ]),
        grafik=Grafik("cubuk", "urun", "degisim", 12),
        cevap=lambda v: (f"{adet(v['pahali'])} kalemde önceki alıma göre daha pahalı aldık; TL etkisi {tl(v['etki'])} "
                         f"({adet(v['karsilastirilan'])} kalem karşılaştırıldı)."),
        sutunlar=("kalem.urun", "kalem.birim_fiyat"),
        kayit=("fiyat_teklif", Y("basis", "fiyatli_kalem")), kur_yok=("fiyat_teklif", Y("onceki_alim", "kur_yok")),
        notlar=("Karşılaştırma aynı ürün kodu + aynı para birimi + aynı birimde yapılır; para birimi ya da birimi farklı "
                "alım karşılaştırılmaz. Birimi bilinmeyen kalem ayrıca sayılır.",
                "Sayılar: aynı firmada aynı ürünün bir ÖNCEKİ alımına göre. Tablo: harcamaya göre ilk 12 ürün (en az 3 "
                "farklı ay alınan), ilk alım ayının fiyatına göre en son değişim — Fiyat ekranının ısı haritasıyla aynı.",
                TEKLIF_SUTUN_NOTU),
    ),
    Rapor(
        "en-cok-urun", "urun", "En çok harcama yaptığımız 50 ürün hangileri, kimden alıyoruz?",
        "Harcamaya göre ilk 50 ürün; payı, ABC sınıfı ve kaç tedarikçiden alındığı. Satır ürün kartını açar.",
        ("urunler",),
        sayilar=[
            Sayi("urun", "Ürün (tümü)", "urunler", Y("total"), "ürün", Y("basis", "period", "donem_kurali"),
                 n=Y("basis", "sayilar", "items")),
            Sayi("liste_harcama", "Listedeki ürünlerin harcaması", "urunler", lambda h: _topla(("total_spend",))(h["data"]),
                 "TL", Y("basis", "kur_kurali")),
            Sayi("liste_pay", "Listedeki ürünlerin payı", "urunler", lambda h: _topla(("share_pct",))(h["data"]), "%",
                 Y("basis", "share_denominator")),
            Sayi("tek_kaynak", "Listede tek kaynak ürün", "urunler",
                 lambda h: _say(lambda x: bool(x.get("single_source")))(h["data"]), "ürün",
                 Y("basis", "tek_kaynak", "tanim")),
            Sayi("kur_yok", "Kur yok kalem", "urunler", Y("basis", "sayilar", "missing_rate_items"), "kalem",
                 Y("basis", "kur_kurali")),
        ],
        tablo=Tablo("urunler", Y("data"), [
            Sutun("urun", "Ürün", "text", Y("name")),
            Sutun("kod", "Ürün kodu", "text", Y("code")),
            Sutun("kategori", "Kategori", "text", Y("category_name")),
            Sutun("harcama", "Harcama (TL)", "money", Y("total_spend")),
            Sutun("pay", "Pay %", "pct", Y("share_pct")),
            Sutun("abc", "ABC", "text", Y("abc_class")),
            Sutun("tedarikci", "Tedarikçi sayısı", "int", Y("supplier_count")),
            Sutun("siparis", "Sipariş", "int", Y("order_count")),
        ], tum_sayi=Y("total")),
        grafik=Grafik("cubuk", "urun", "harcama", 10),
        cevap=lambda v: (f"En çok harcadığımız ürünler toplam harcamanın {yuzde(v['liste_pay'])} kadarı "
                         f"({tl(v['liste_harcama'])}); {adet(v['tek_kaynak'])} tanesi tek kaynaktan."),
        sutunlar=("kalem.urun", "kalem.tutar"),
        kayit=("urunler", Y("basis", "sayilar", "items")), kur_yok=("urunler", Y("basis", "sayilar", "missing_rate_items")),
        # Tur 63-H EK-H3: motor karşılığı — satır kümesi, sıra, harcama, tedarikçi ve sipariş sayısı hazırla birebir
        # (tests/test_t63f_hazir_esdeger.py); kategori, pay % ve ABC kopyada yok (MOTOR_EKSIK)
        motor={"taban": "urun", "olculer": ["harcama", "tedarikci_sayisi", "siparis_sayisi"]},
        notlar=("“Kimden”: satırdaki tedarikçi sayısı; ürün adı ürün kartını açar, tedarikçiler orada fiyatlarıyla.",
                "Pay paydası süzgeçteki TÜM kur çevrimli harcamadır (ürünü boş kalem dahil) — Ürünler ekranıyla aynı."),
    ),
    Rapor(
        "farkli-fiyat", "urun", "Aynı ürünü farklı tedarikçiden farklı fiyata mı alıyoruz?",
        "Birden çok tedarikçiden alınan ürünler; hep en ucuzdan alınsaydı fark (üst sınır).", ("urunler",),
        sayilar=[
            Sayi("coklu", "Birden çok tedarikçiden alınan ürün", "fiyat_teklif", Y("konsolidasyon", "anahtar"), "ürün",
                 Y("konsolidasyon", "kural")),
            Sayi("urun", "Pahalıdan da alınan ürün", "fiyat_teklif", Y("konsolidasyon", "urun"), "ürün",
                 Y("konsolidasyon", "kural"), n=Y("konsolidasyon", "kalem")),
            Sayi("fark", "En ucuzdan alınsaydı fark", "fiyat_teklif", Y("konsolidasyon", "toplam_try"), "TL",
                 Y("konsolidasyon", "kural"), n=Y("konsolidasyon", "kalem"), neden=_kons_neden),
            Sayi("diger", "Tabloda gösterilmeyen ürün", "fiyat_teklif", _kons_diger, "ürün",
                 "tablo Fiyat ekranı gibi en büyük farklı ilk ürünleri gösterir; kalanı burada sayılır"),
            Sayi("supheli", "Farktan çıkarılan (10× şüpheli)", "fiyat_teklif", Y("konsolidasyon", "suphe_disi"), "kalem",
                 Y("suphe", "kural")),
            Sayi("kur_yok", "Kur yok kalem", "fiyat_teklif", Y("konsolidasyon", "kur_yok"), "kalem", Y("konsolidasyon", "kural")),
        ],
        tablo=Tablo("fiyat_teklif", Y("konsolidasyon", "satirlar"), [
            Sutun("urun", "Ürün", "text", Y("product_name")),
            TESIS_SUTUNU,
            Sutun("fark", "En ucuzdan alınsaydı fark (TL)", "money", Y("etki_try")),
            Sutun("birim", "Birim", "text", Y("birim")),
            Sutun("para_birimi", "Para birimi", "text", Y("para_birimi")),
            Sutun("alim_fiyat", "Ort. alım birim fiyatı", "fiyat", Y("alim_fiyat")),
            Sutun("teklif_en_dusuk", "En düşük teklif birim fiyatı", "fiyat", Y("teklif_en_dusuk")),
            Sutun("teklif_ort", "Ortalama teklif birim fiyatı", "fiyat", Y("teklif_ort")),
            Sutun("alim_teklif_farki", "Alım − en düşük teklif", "fiyat", Y("alim_teklif_farki")),
        ]),
        grafik=Grafik("cubuk", "urun", "fark", 10),
        cevap=lambda v: (f"{adet(v['coklu'])} ürünü birden çok tedarikçiden alıyoruz; {adet(v['urun'])} üründe pahalı "
                         f"olandan da aldık — hep en ucuzdan alınsaydı fark {tl(v['fark'])} (üst sınır)."),
        sutunlar=("kalem.urun", "kalem.birim_fiyat", "siparis.tedarikci"),
        kayit=("fiyat_teklif", Y("basis", "fiyatli_kalem")), kur_yok=("fiyat_teklif", Y("konsolidasyon", "kur_yok")),
        notlar=("Aynı ürün kodu + para birimi + birimde en az iki tedarikçi; teslim süresi, vade, kalite hesaba girmez.",
                TEKLIF_SUTUN_NOTU),
    ),
    Rapor(
        "uzun-suredir", "urun", "Uzun süredir alınmayan ürünler ve tedarikçiler hangileri?",
        "Son alımı en eski ürünler; en eski tedarikçi. Süre veri tarihine göre okunur, bugüne göre değil.", ("urunler",),
        sayilar=[
            Sayi("urun", "Ürün", "urunler_eski", Y("total"), "ürün", Y("basis", "period", "donem_kurali")),
            Sayi("urun_ad", "En uzun süredir alınmayan ürün", "urunler_eski", Y("data", 0, "name"), "ürün",
                 "son alım tarihi en eski ürün"),
            Sayi("urun_tarih", "Onun son alımı", "urunler_eski", Y("data", 0, "last_order_date"), "tarih",
                 "dönem tarihi (sipariş tarihi, yoksa onay tarihi)"),
            Sayi("tedarikci", "Tedarikçi", "tedarikciler_eski", Y("total"), "tedarikçi",
                 "görünür veride siparişi olan tedarikçi (süzgeçli)"),
            Sayi("ted_ad", "En uzun süredir sipariş verilmeyen tedarikçi", "tedarikciler_eski", Y("data", 0, "name"),
                 "tedarikçi", "son siparişi en eski tedarikçi"),
            Sayi("ted_tarih", "Onun son siparişi", "tedarikciler_eski", Y("data", 0, "last_order_date"), "tarih",
                 "dönem tarihi (sipariş tarihi, yoksa onay tarihi)"),
        ],
        tablo=Tablo("urunler_eski", Y("data"), [
            Sutun("urun", "Ürün", "text", Y("name")),
            Sutun("kod", "Ürün kodu", "text", Y("code")),
            Sutun("son_alim", "Son alım", "date", Y("last_order_date")),
            Sutun("siparis", "Sipariş", "int", Y("order_count")),
            Sutun("harcama", "Harcama (TL)", "money", Y("total_spend")),
            Sutun("tedarikci", "Tedarikçi sayısı", "int", Y("supplier_count")),
        ], tum_sayi=Y("total")),
        cevap=lambda v: (f"En uzun süredir alınmayan ürün {v['urun_ad'] or VERI_YOK} (son alım "
                         f"{tarih_tr(v['urun_tarih'])}); tedarikçide {v['ted_ad'] or VERI_YOK} (son sipariş "
                         f"{tarih_tr(v['ted_tarih'])})."),
        sutunlar=("kalem.urun",),
        kayit=("urunler_eski", Y("basis", "sayilar", "items")),
        kur_yok=("urunler_eski", Y("basis", "sayilar", "missing_rate_items")),
        notlar=("Süre veri tarihine göre okunur (bugüne göre değil): tablodaki “Son N gün” filtresi verideki en son "
                "tarihe göre çalışır.",
                "Yıl seçiliyse son alım o yılın içindendir; tüm geçmiş için yıl süzgecini kaldırın."),
    ),
    # ── Teklif ve tasarruf ──
    Rapor(
        "kacan-tasarruf", "teklif", "En ucuz teklifi nerede seçmedik, bize kaça mal oldu?",
        "Kazanan ile rakiplerin en düşük teklifi farkı × miktar. Gerekçe alanı gelmiyor.", ("teklifler",),
        sayilar=[
            # RF: TL karşılığı (teklif kuruyla; kur yok grup toplam dışı) — para birimi kırılımı aşağıda KALIR.
            # Kart tavanı 6: "Rekabetli grup" sayısı düştü (tabloda/ekranda var; rekabetsiz + seçilmeyen kalır)
            Sayi("fazla_try", "Fazla ödenen (TL karşılığı)", "teklif_ozeti", Y("overpaid_try", "tutar"), "TL",
                 Y("overpaid_try", "kural"), n=Y("overpaid_try", "grup"), neden=Y("overpaid_try", "neden")),
            Sayi("fazla_tl", "Fazla ödenen (TL teklifler)", "teklif_ozeti", Y("overpaid_by_currency", "TL"), "TL",
                 "(kazanan − rakiplerin en düşük teklifi) × miktar; kendi teklifleri rakip sayılmaz; para birimi başına, "
                 "kur çevrilmez"),
            Sayi("fazla_grup", "En ucuzu seçilmeyen grup", "teklif_ozeti", Y("groups_overpaid_positive"), "grup",
                 Y("basis", "rules", "group_key")),
            Sayi("rekabetsiz", "Tek teklifli grup", "teklif_ozeti", Y("groups_no_competition"), "grup",
                 "tek teklif — karşılaştırma yok"),
            Sayi("fazla_usd", "Fazla ödenen (USD)", "teklif_ozeti", Y("overpaid_by_currency", "USD"), "USD",
                 "kur çevrilmez"),
            Sayi("fazla_eur", "Fazla ödenen (EUR)", "teklif_ozeti", Y("overpaid_by_currency", "EUR"), "EUR",
                 "kur çevrilmez"),
        ],
        tablo=Tablo("teklif_ozeti", Y("top_overpaid_products", "TL"), tum_sayi=Y("top_overpaid_total", "TL"), sutunlar=[
            Sutun("kod", "Ürün kodu", "text", Y("product_code")),
            Sutun("urun", "Ürün", "text", Y("product_name")),
            TESIS_SUTUNU,
            Sutun("fazla", "Fazla ödenen (TL)", "money", Y("overpaid")),
            Sutun("grup", "Grup", "int", Y("groups")),
        ]),
        grafik=Grafik("cubuk", "urun", "fazla", 10),
        cevap=lambda v: (f"{adet(v['fazla_grup'])} teklif grubunda en ucuzu seçilmedi; fark TL karşılığı "
                         f"{tl(v['fazla_try'])}."),
        sutunlar=("teklif.fiyat", "teklif.talep_no"),
        kayit=("teklif_ozeti", Y("basis", "quotes_used")), kur_yok=("teklif_ozeti", Y("overpaid_try", "kur_yok_grup")),
        notlar=("TL karşılığı kazanan teklifin kendi kuruyla; teklif kuru boş grup toplam dışı (kur yok). "
                "Para birimi kırılımı ayrıca: TL, USD, EUR kendi biriminde.",),
    ),
    Rapor(
        "tasarruf", "teklif", "Teklifle ne kadar tasarruf ettik?",
        "Medyan teklif ile seçilen teklif farkı; sağlanan ve kaçan yan yana.", ("teklifler",),
        sayilar=[
            Sayi("saglanan_tl", "Sağlanan (TL)", "teklif_ozeti", Y("gerceklesen_tasarruf", "try", "tutar"), "TL",
                 Y("gerceklesen_tasarruf", "kural"), n=Y("gerceklesen_tasarruf", "try", "kalem"),
                 neden=Y("gerceklesen_tasarruf", "neden")),
            Sayi("kacan_tl", "Kaçan (TL)", "teklif_ozeti", Y("overpaid_by_currency", "TL"), "TL",
                 "(kazanan − rakiplerin en düşük teklifi) × miktar; kendi teklifleri rakip sayılmaz"),
            Sayi("eslesen", "Eşleşen kalem", "teklif_ozeti", Y("gerceklesen_tasarruf", "eslesen_kalem"), "kalem",
                 Y("gerceklesen_tasarruf", "kural")),
            Sayi("urun", "Ürün (TL)", "teklif_ozeti", Y("gerceklesen_tasarruf", "try", "urun"), "ürün",
                 Y("gerceklesen_tasarruf", "kural")),
        ],
        tablo=Tablo("teklif_ozeti", _tasarruf_satirlari, [
            Sutun("para_birimi", "Para birimi", "text", Y("currency")),
            TESIS_SUTUNU,
            Sutun("tutar", "Sağlanan (satırın para biriminde)", "num", Y("tutar")),   # U43: "money" = TL etiketi basar; satır dövizli olabilir
            Sutun("kalem", "Kalem", "int", Y("kalem"), toplanir=True),
            Sutun("urun", "Ürün", "int", Y("urun")),
        ]),
        cevap=lambda v: _tasarruf_cevabi(v),
        sutunlar=("teklif.fiyat", "teklif.talep_no"),
        kayit=("teklif_ozeti", Y("gerceklesen_tasarruf", "eslesen_kalem")),
        notlar=("Para birimi başına; kur çevrilmez. Eksi değer = medyan teklifin üstünde sipariş verildi.",),
    ),
    Rapor(
        "teklifsiz-siparis", "teklif", "Hangi siparişler teklifsiz verildi?",
        "Teklife bağlanmayan siparişler; 25.000 TL eşiği Ayarlar’dan.", ("analizler",),
        sayilar=[
            Sayi("teklifsiz_tl", "Teklifsiz tutar", "uyum", Y("bantlar", "toplam", "teklifsiz_try"), "TL",
                 Y("bantlar", "basis", "text")),
            Sayi("pay", "Teklifsiz pay", "uyum", Y("bantlar", "toplam", "teklifsiz_pct"), "%",
                 Y("bantlar", "basis", "text")),
            Sayi("siparis", "Sipariş", "uyum", Y("bantlar", "toplam", "siparis"), "sipariş",
                 Y("bantlar", "basis", "text")),
            Sayi("teklifli", "Teklifli sipariş", "uyum", Y("bantlar", "toplam", "teklifli_siparis"), "sipariş",
                 Y("bantlar", "basis", "text")),
            Sayi("olasi", "Olası teklifli sipariş", "uyum", Y("bantlar", "toplam", "olasi_siparis"), "sipariş",
                 "talep bağı yok, yalnız onaydan önceki pencerede aynı ürünün teklifi — teklifli sayılmaz"),
            Sayi("baglanamaz", "Bağlanamayan tutar", "uyum", Y("bantlar", "toplam", "baglanamaz_try"), "TL",
                 "ürünü olmayan ya da belirsiz eşleşen kalem — teklifsiz sayılmaz"),
        ],
        tablo=Tablo("uyum", Y("bantlar", "rows"), [
            Sutun("bant", "Tutar bandı", "text", Y("label")),
            TESIS_SUTUNU,
            Sutun("siparis", "Sipariş", "int", Y("siparis"), toplanir=True),
            Sutun("harcama", "Harcama (TL)", "money", Y("harcama_try")),
            Sutun("teklifsiz", "Teklifsiz (TL)", "money", Y("teklifsiz_try")),
            Sutun("pay", "Teklifsiz %", "pct", Y("teklifsiz_pct")),
        ], toplam={"siparis": Y("bantlar", "toplam", "siparis"), "harcama": Y("bantlar", "toplam", "harcama_try"),
                   "teklifsiz": Y("bantlar", "toplam", "teklifsiz_try")}),
        grafik=Grafik("cubuk", "bant", "teklifsiz", 10),
        cevap=lambda v: (f"{adet(v['siparis'])} siparişin {tl(v['teklifsiz_tl'])} tutarı teklifsiz verildi "
                         f"({yuzde(v['pay'])})."),
        sutunlar=("teklif.fiyat", "kalem.tutar"),
        kayit=("uyum", Y("bantlar", "toplam", "siparis")),
    ),
    # ── Nakliye ve ticari şartlar (Mesaj 29, m29b) — her sayı Analizler › Nakliye ucundan / teklif grupları ucundan ──
    Rapor(
        "nakliye-tedarikci", "nakliye", "Nakliyeye ne kadar ödüyoruz, hangi tedarikçide malın yüzde kaçı?",
        "Nakliye kalemleri; tedarikçi, firma ve kategori başına, malın yüzdesiyle.", ("analizler",),
        sayilar=[
            Sayi("nakliye", "Nakliye", "nakliye", Y("toplam", "nakliye_try"), "TL", Y("kural"),
                 n=Y("toplam", "nakliye_kalem"), neden=Y("neden")),
            Sayi("harcama_payi", "Harcamanın payı", "nakliye", Y("toplam", "harcama_payi_pct"), "%",
                 "nakliye TL / (nakliye + mal) TL × 100", n=Y("basis", "kalem"), neden=Y("neden")),
            Sayi("kesin_oran", "Malın yüzdesi (kesin bağ)", "nakliye", Y("malin_yuzdesi", "oran_pct"), "%",
                 Y("malin_yuzdesi", "kural"), n=Y("baglanti", "kesin", "siparis"), neden=Y("neden")),
            Sayi("siparis", "Nakliyeli sipariş", "nakliye", Y("toplam", "siparis_nakliyeli"), "sipariş", Y("kural"),
                 neden=Y("neden")),
            Sayi("olasi", "Olası bağ (toplama girmez)", "nakliye", Y("baglanti", "olasi", "siparis"), "sipariş",
                 Y("baglanti_kurali"), neden=Y("neden")),
            Sayi("kur_yok", "Kur yok kalem", "nakliye", Y("basis", "kur_yok"), "kalem", Y("basis", "kur_kurali"),
                 neden=Y("neden")),
        ],
        tablo=Tablo("nakliye", Y("tedarikci"), [
            Sutun("tedarikci", "Tedarikçi", "text", Y("tedarikci")),
            TESIS_SUTUNU,
            Sutun("mal", "Mal (TL)", "money", Y("mal_try")),
            Sutun("kesin_nakliye", "Kesin nakliye (TL)", "money", Y("nakliye_kesin_try")),
            Sutun("oran", "Malın %'si (kesin)", "pct", Y("oran_pct")),
            Sutun("olasi_nakliye", "Olası nakliye (TL, toplama girmez)", "money", Y("nakliye_olasi_try")),
            Sutun("baglanamayan", "Bağlanamayan nakliye (TL)", "money", Y("nakliye_baglanamayan_try")),
            Sutun("nakliye", "Tüm nakliye (TL)", "money", Y("nakliye_try")),
            Sutun("kesin", "Kesin sipariş", "int", Y("siparis_kesin"), toplanir=True),
            Sutun("olasi", "Olası sipariş", "int", Y("siparis_olasi"), toplanir=True),
        ], toplam={"mal": Y("malin_yuzdesi", "mal_try"), "kesin_nakliye": Y("malin_yuzdesi", "nakliye_try"),
                   "olasi_nakliye": Y("malin_yuzdesi", "olasi_try"),
                   "baglanamayan": Y("malin_yuzdesi", "baglanamayan_try"), "nakliye": Y("toplam", "nakliye_try")},
            tum_sayi=Y("tedarikci_sayisi")),
        grafik=Grafik("cubuk", "tedarikci", "nakliye", 10),
        cevap=lambda v: (f"Nakliyeye {tl(v['nakliye'])} ödedik, harcamanın {yuzde(v['harcama_payi'])}; kesin bağlı "
                         f"nakliye, ayrı ödediğimiz tedarikçilerde malın {yuzde(v['kesin_oran'])}. {adet(v['olasi'])} sipariş yalnız olası bağlı "
                         f"(toplama girmez)."),
        sutunlar=("kalem.tutar",),
        kayit=("nakliye", Y("basis", "kalem")), kur_yok=("nakliye", Y("basis", "kur_yok")),
        notlar=("Nakliye kalemi Ayarlar › Nakliye ve ticari şartlar kuralıyla belirlenir; kural yoksa rapor veri yok der.",),
    ),
    Rapor(
        "en-ucuz-toplam", "nakliye", "Hangi tekliflerde en ucuz fiyat toplam maliyette en ucuz değildi?",
        "Fiyat + siparişteki nakliye kalemi; nakliye hariç, kargo ve kendi aracımızda bedel bilinmiyorsa ayrı.",
        ("analizler",),
        sayilar=[
            Sayi("ayrisan", "En ucuz fiyat toplamda en ucuz değil", "nakliye_ayrisan", Y("ayrisan", "ayrisiyor"),
                 "sipariş", Y("ayrisan", "kural"), n=Y("ayrisan", "incelenen"), neden=Y("ayrisan", "neden")),
            Sayi("karsilastirilamaz", "Karşılaştırılamaz (bedel bilinmiyor)", "nakliye_ayrisan",
                 Y("ayrisan", "karsilastirilamaz"), "sipariş", Y("ayrisan", "kural"), n=Y("ayrisan", "incelenen"),
                 neden=Y("ayrisan", "neden")),
            Sayi("ayni", "En ucuz fiyat toplamda da en ucuz", "nakliye_ayrisan", Y("ayrisan", "ayni"), "sipariş",
                 Y("ayrisan", "kural"), n=Y("ayrisan", "incelenen"), neden=Y("ayrisan", "neden")),
            Sayi("incelenen", "İncelenen sipariş", "nakliye_ayrisan", Y("ayrisan", "incelenen"), "sipariş",
                 Y("ayrisan", "kural"), neden=Y("ayrisan", "neden")),
        ],
        tablo=Tablo("nakliye_ayrisan", Y("ayrisan", "satirlar"), [
            Sutun("siparis", "Sipariş", "text", Y("order_no")),
            TESIS_SUTUNU,
            Sutun("secilen", "Seçilen", "text", Y("secilen_tedarikci")),
            Sutun("ucuz_fiyat", "En ucuz fiyat", "text", Y("en_ucuz_fiyat_tedarikci")),
            Sutun("ucuz_fiyat_yt", "Yükleme tipi", "text", Y("en_ucuz_fiyat_yukleme_tipi")),
            Sutun("ucuz_fiyat_toplam", "Onun toplam maliyeti (TL)", "money", Y("en_ucuz_fiyat_toplam_maliyet")),
            Sutun("ucuz_toplam", "En ucuz toplam", "text", Y("en_ucuz_toplam_tedarikci")),
            Sutun("ucuz_toplam_tl", "En ucuz toplam maliyet (TL)", "money", Y("en_ucuz_toplam_maliyet")),
            Sutun("fark", "Fark (TL)", "money", Y("fark_try")),
        ], tum_sayi=Y("ayrisan", "ayrisiyor")),
        grafik=Grafik("cubuk", "siparis", "fark", 10),
        cevap=lambda v: (f"{adet(v['incelenen'])} siparişin {adet(v['ayrisan'])} tanesinde en ucuz fiyat toplam "
                         f"maliyette en ucuz değildi; {adet(v['karsilastirilamaz'])} siparişte nakliye bedeli "
                         f"bilinmediği için karşılaştırılamadı."),
        sutunlar=("teklif.fiyat",),
        kayit=("nakliye_ayrisan", Y("ayrisan", "incelenen")),
    ),
    Rapor(
        "sart-farki", "nakliye", "En ucuzu seçmediğimiz yerde fark ticari şarttan mı?",
        "Fiyat farkı ve bilinen toplam maliyet farkı yan yana; yükleme tipi, ödeme koşulu, teslim günü.", ("teklifler",),
        sayilar=[
            Sayi("grup", "En ucuzu seçilmeyen grup", "teklif_fark", Y("total"), "grup",
                 Y("basis", "status_filters", "fark_var")),
            Sayi("sartli", "Ticari şartı farklı / bilinmeyen", "teklif_fark", _sartli_grup, "grup",
                 "grup notu 'fark ticari şarttan olabilir' (yükleme tipi, ödeme koşulu, teslim günü) · liste tam "
                 "değilse veri yok"),
            Sayi("bilinen", "Toplam maliyet farkı bilinen", "teklif_fark", _bilinen_grup, "grup",
                 "iki teklif de nakliye dahil (fiyat = toplam maliyet) · liste tam değilse veri yok"),
        ],
        tablo=Tablo("teklif_fark", Y("data"), [
            Sutun("urun", "Ürün", "text", Y("product_name")),
            Sutun("talep", "Talep no", "text", Y("internal_req_no")),
            TESIS_SUTUNU,
            Sutun("fiyat_farki", "Fiyat farkı", "num", Y("fiyat_farki")),   # Tur 90-D: TUTAR (fark × miktar), birim fiyat değil
            Sutun("toplam_farki", "Toplam maliyet farkı (bilinen)", "num", Y("toplam_maliyet_farki")),
            Sutun("pb", "Para birimi", "text", Y("currency")),
            Sutun("sart", "Ticari şart", "text", Y("sart_farki")),
        ], tum_sayi=Y("total")),
        cevap=lambda v: (f"En ucuzun seçilmediği {adet(v['grup'])} grubun {adet(v['sartli'])} tanesinde ticari şart "
                         f"farklı ya da bilinmiyor; toplam maliyet farkı {adet(v['bilinen'])} grupta biliniyor."),
        sutunlar=("teklif.fiyat", "teklif.talep_no"),
        kayit=("teklif_fark", Y("basis", "quotes_total")),
        notlar=("Farklar teklifin kendi para biriminde; para birimleri toplanmaz.",),
    ),
    Rapor(
        "nakliye-ayri-odenen", "nakliye", "Hangi tedarikçide ayrı nakliye ödüyoruz, hangisinde ödemiyoruz?",
        "Ayrı nakliye kalemi olan ve olmayan tedarikçiler; olmayanda “dahil olabilir, bilinmiyor”.", ("analizler",),
        sayilar=[
            Sayi("nakliyeli", "Ayrı nakliye ödediğimiz", "nakliye", Y("ayri_odenen", "nakliyeli", "tedarikci"),
                 "tedarikçi", Y("ayri_odenen", "kural"), neden=Y("neden")),
            Sayi("nakliyeli_pay", "Onların mal payı", "nakliye", Y("ayri_odenen", "nakliyeli", "pay_pct"), "%",
                 Y("ayri_odenen", "kural"), neden=Y("neden")),
            Sayi("nakliyesiz", "Ayrı kalem yok", "nakliye", Y("ayri_odenen", "nakliyesiz", "tedarikci"), "tedarikçi",
                 Y("ayri_odenen", "nakliyesiz", "not"), neden=Y("neden")),
            Sayi("nakliyesiz_pay", "Onların mal payı", "nakliye", Y("ayri_odenen", "nakliyesiz", "pay_pct"), "%",
                 Y("ayri_odenen", "kural"), neden=Y("neden")),
        ],
        tablo=Tablo("nakliye", Y("ayri_nakliyesiz_tedarikci", "ilk"), [
            Sutun("tedarikci", "Tedarikçi (ayrı kalem yok)", "text", Y("tedarikci")),
            Sutun("mal", "Harcama (TL)", "money", Y("mal_try")),
            Sutun("dahil", "Teklifte nakliye dahil", "int", Y("teklif_yukleme", "nakliye_dahil"), toplanir=True),
            Sutun("haric", "Teklifte nakliye hariç", "int", Y("teklif_yukleme", "nakliye_haric"), toplanir=True),
        ], tum_sayi=Y("ayri_nakliyesiz_tedarikci", "sayi")),
        grafik=Grafik("cubuk", "tedarikci", "mal", 10),
        cevap=lambda v: (f"{adet(v['nakliyeli'])} tedarikçide ayrı nakliye ödüyoruz (mal payı "
                         f"{yuzde(v['nakliyeli_pay'])}); {adet(v['nakliyesiz'])} tedarikçide ayrı kalem yok — "
                         f"nakliye dahil olabilir, bilinmiyor."),
        sutunlar=("kalem.tutar",),
        kayit=("nakliye", Y("basis", "kalem")), kur_yok=("nakliye", Y("basis", "kur_yok")),
    ),
    # ── Ekip (kişi bazlı: ekip.kisi) ──
    Rapor(
        "satinalmaci", "ekip", "Kim ne kadar alıyor, ne kadar hızlı?",
        "Satınalmacı başına harcama, sipariş ve talepten siparişe gün.", ("ekip",),
        sayilar=[
            Sayi("kisi", "Satınalmacı", "ekip_satinalmaci", Y("ekip", "kisi_sayisi"), "kişi",
                 Y("ekip", "hacim_tanimi"), neden=Y("bos_durum", "neden")),
            Sayi("siparis", "Sipariş", "ekip_satinalmaci", Y("ekip", "hacim_adet"), "sipariş",
                 Y("ekip", "hacim_tanimi"), neden=Y("bos_durum", "neden")),
            Sayi("tutar", "Tutar", "ekip_satinalmaci", Y("ekip", "hacim_tutar_tl"), "TL",
                 Y("ekip", "hacim_tanimi"), neden=Y("bos_durum", "neden")),
            Sayi("dongu", "Talepten siparişe (medyan)", "ekip_satinalmaci", Y("ekip", "medyanlar", "dongu_gun"),
                 "gün", Y("kpi_tanimlari", 0, "tanim"), neden=Y("bos_durum", "neden")),
            Sayi("kapsam", "Satınalmacısı dolu sipariş", "ekip_satinalmaci", Y("kapsam", "oran_pct"), "%",
                 "satınalmacı alanı dolu sipariş payı", her_zaman=True),
        ],
        tablo=Tablo("ekip_satinalmaci", Y("kisiler"), [
            Sutun("kisi", "Satınalmacı", "text", Y("ad")),
            Sutun("siparis", "Sipariş", "int", Y("hacim_adet"), toplanir=True),
            Sutun("tutar", "Tutar (TL)", "money", Y("hacim_tutar_tl")),
            Sutun("dongu", "Talep → sipariş (gün)", "num", Y("kpi", "dongu_gun")),
        ]),
        grafik=Grafik("cubuk", "kisi", "tutar", 12),
        cevap=lambda v: (f"{adet(v['kisi'])} satınalmacı {adet(v['siparis'])} siparişte {tl(v['tutar'])} aldı; "
                         f"talepten siparişe medyan {gun(v['dongu'])}."),
        sutunlar=("satinalmaci",), izinler=(KISI,),
        kayit=("ekip_satinalmaci", Y("kapsam", "toplam")),
        motor={"taban": "firma", "olculer": ["harcama", "siparis_sayisi"], "gruplar": ["alan:satinalmaci"]},
        motor_varyant={"taban": "tesis", "olculer": ["harcama", "siparis_sayisi"], "gruplar": ["alan:satinalmaci"]},
    ),
    Rapor(
        "onayci", "ekip", "Kim ne kadar hızlı onaylıyor?",
        "Onaylayan başına bekleme süresi ve bekleyen onay sayısı.", ("ekip",),
        sayilar=[
            Sayi("kisi", "Onaycı", "ekip_onayci", Y("ekip", "kisi_sayisi"), "kişi", Y("ekip", "hacim_tanimi"),
                 neden=Y("bos_durum", "neden")),
            Sayi("onay", "Onaylanan kademe", "ekip_onayci", Y("ekip", "hacim_adet"), "kademe",
                 Y("ekip", "hacim_tanimi"), neden=Y("bos_durum", "neden")),
            Sayi("tutar", "Onaylanan tutar", "ekip_onayci", Y("ekip", "hacim_tutar_tl"), "TL",
                 Y("ekip", "hacim_tanimi"), neden=Y("bos_durum", "neden")),
            Sayi("kuyruk", "Kuyruk süresi (medyan)", "ekip_onayci", Y("ekip", "medyanlar", "kuyruk_medyan_gun"),
                 "gün", Y("kpi_tanimlari", 0, "tanim"), neden=Y("bos_durum", "neden")),
            Sayi("bekleyen", "Bekleyen kademe", "ekip_onayci", Y("kapsam", "bekleyen_kademe"), "kademe",
                 "onaylanmamış kademesi olan sipariş"),
        ],
        tablo=Tablo("ekip_onayci", Y("kisiler"), [
            Sutun("kisi", "Onaycı", "text", Y("ad")),
            Sutun("onay", "Onay", "int", Y("hacim_adet"), toplanir=True),
            Sutun("tutar", "Tutar (TL)", "money", Y("hacim_tutar_tl")),
            Sutun("kuyruk", "Kuyruk (gün, medyan)", "num", Y("kpi", "kuyruk_medyan_gun")),
        ]),
        grafik=Grafik("cubuk", "kisi", "kuyruk", 12),
        cevap=lambda v: (f"{adet(v['kisi'])} onaycı {adet(v['onay'])} kademe onayladı; kuyruk medyanı "
                         f"{gun(v['kuyruk'])}, bekleyen {adet(v['bekleyen'])} kademe."),
        sutunlar=("siparis.onay_bilgisi",), izinler=(KISI,),
        kayit=("ekip_onayci", Y("kapsam", "dolu")),
    ),
    Rapor(
        "talepci", "ekip", "Talepleri kim açıyor, ne kadarı siparişe dönüyor?",
        "Talepçi başına talep sayısı ve siparişe dönüş oranı.", ("ekip",),
        sayilar=[
            Sayi("kisi", "Talepçi", "ekip_talepci", Y("ekip", "kisi_sayisi"), "kişi", Y("ekip", "hacim_tanimi"),
                 neden=Y("bos_durum", "neden")),
            Sayi("talep", "Talep", "ekip_talepci", Y("ekip", "hacim_adet"), "talep", Y("ekip", "hacim_tanimi"),
                 neden=Y("bos_durum", "neden")),
            Sayi("donusum", "Siparişe dönüş (medyan)", "ekip_talepci", Y("ekip", "medyanlar", "donusum_pct"), "%",
                 lambda h: next((k["tanim"] for k in h["kpi_tanimlari"] if k["anahtar"] == "donusum_pct"), None),
                 neden=Y("bos_durum", "neden")),
            Sayi("kapsam", "Talep eden dolu", "ekip_talepci", Y("kapsam", "oran_pct"), "%",
                 "talep eden alanı dolu talep payı", her_zaman=True),
        ],
        tablo=Tablo("ekip_talepci", Y("kisiler"), [
            Sutun("kisi", "Talepçi", "text", Y("ad")),
            Sutun("talep", "Talep", "int", Y("hacim_adet"), toplanir=True),
            Sutun("donusum", "Siparişe dönüş %", "pct", Y("kpi", "donusum_pct")),
        ]),
        grafik=Grafik("cubuk", "kisi", "talep", 12),
        cevap=lambda v: (f"{adet(v['kisi'])} kişi {adet(v['talep'])} talep açtı; siparişe dönüş medyanı "
                         f"{yuzde(v['donusum'])}."),
        sutunlar=("siparis.talep_eden",), izinler=(KISI,),
        kayit=("ekip_talepci", Y("kapsam", "toplam")),
        motor_varyant={"taban": "talep", "olculer": ["talep_sayisi", "donusum_orani"], "gruplar": ["tesis", "talep_eden"]},
    ),
    # ── Talep → sipariş ──
    Rapor(
        "donmeyen-talep", "talep", "Hangi talepler siparişe dönmedi?",
        "Talep sayısı ve siparişe dönüş medyanı; satır listesi Talepler ekranında.", ("ekip",),
        sayilar=[
            Sayi("talep", "Talep", "ekip_talepci", Y("ekip", "hacim_adet"), "talep", Y("ekip", "hacim_tanimi"),
                 neden=Y("bos_durum", "neden")),
            Sayi("donusum", "Siparişe dönüş (talepçi medyanı)", "ekip_talepci", Y("ekip", "medyanlar", "donusum_pct"),
                 "%", lambda h: next((k["tanim"] for k in h["kpi_tanimlari"] if k["anahtar"] == "donusum_pct"), None),
                 neden=Y("bos_durum", "neden")),
            Sayi("olasi_tekrar", "Olası tekrarlı ad", "ekip_talepci", Y("olasi_tekrar"), "ad",
                 "aynı kişi olabilecek, farklı yazılmış talep eden adı önerisi; talep sayısı değildir"),
            Sayi("kapsam", "Talep satırı", "ekip_talepci", Y("kapsam", "toplam"), "talep",
                 "talep dökümündeki satır (süzgeçli)"),
        ],
        tablo=None,
        cevap=lambda v: (f"{adet(v['talep'])} talebin siparişe dönüş medyanı {yuzde(v['donusum'])}; "
                         f"talep tek tek listesi Talepler ekranında."),
        sutunlar=("talep.satir",),
        kayit=("ekip_talepci", Y("kapsam", "toplam")),
        notlar=("Taleplerin satır listesi Talepler ekranındadır; bu rapor toplamları "
                "Ekip › Talepçi hesabından verir.",),
        motor_varyant={"taban": "talep", "olculer": ["talep_kalem_sayisi", "talep_sayisi"], "gruplar": ["tesis", "durum"]},
    ),
    Rapor(
        "talep-siparis-gun", "talep", "Talepten siparişe kaç gün geçiyor?",
        "Tedarikçi başına medyan gün; en yavaş on tedarikçi.", ("analizler",),
        sayilar=[
            Sayi("medyan", "Medyan", "sure_karnesi", Y("phases", "req_to_order", "median"), "gün",
                 "talep tarihi → sipariş tarihi; 0–365 gün geçerli", n=Y("basis", "req_to_order", "n")),
            Sayi("p90", "P90", "sure_karnesi", Y("phases", "req_to_order", "p90"), "gün",
                 "taleplerin %90'ı bu sürede siparişe döner", n=Y("basis", "req_to_order", "n")),
            Sayi("ortalama", "Ortalama", "sure_karnesi", Y("phases", "req_to_order", "avg"), "gün",
                 "talep tarihi → sipariş tarihi", n=Y("basis", "req_to_order", "n")),
            Sayi("kalem", "Hesaba giren kalem", "sure_karnesi", Y("phases", "req_to_order", "count"), "kalem",
                 "talep tarihi dolu, süresi 0–365 gün"),
            Sayi("tarihsiz", "Talep tarihi yok", "sure_karnesi", Y("basis", "req_to_order", "missing_date"),
                 "kalem", "hesaba girmez, sayılır"),
        ],
        tablo=Tablo("sure_karnesi", Y("slowest_suppliers_req_to_order"), [
            Sutun("tedarikci", "Tedarikçi", "text", Y("supplier")),
            Sutun("medyan", "Talep → sipariş medyan (gün)", "num", Y("median")),
            Sutun("kalem", "Kalem", "int", Y("count"), toplanir=True),
        ]),
        grafik=Grafik("cubuk", "tedarikci", "medyan", 10),
        cevap=lambda v: (f"Talepten siparişe medyan {gun(v['medyan'])}; taleplerin %90'ı {gun(v['p90'])} içinde "
                         f"siparişe dönüyor."),
        sutunlar=("siparis.talep_tarihi",),
        kayit=("sure_karnesi", Y("basis", "req_to_order", "n")),
        motor_varyant={"taban": "talep", "olculer": ["bekleme_gun", "talep_kalem_sayisi"], "gruplar": ["tesis", "durum"]},
        motor_varyant_notu=("Tesis kırılımının ölçüsü ortalama bekleme (gün): talep tarihi → ilk siparişin dönem tarihi, bekleyen "
                            "talep veri tarihine kadar. Bu raporun sayıları medyandır (talep tarihi → sipariş tarihi); ikisi "
                            "birebir karşılaştırılmaz."),
    ),
    # ── Onay akışı ──
    Rapor(
        "onay-bekleyen", "onay", "Hangi siparişler hangi onay aşamasında bekliyor?",
        "Aşama başına bekleyen sipariş ve en eski bekleyen.", ("ekip",),
        sayilar=[
            Sayi("bekleyen", "Bekleyen kademe", "onay_zinciri", Y("bekleyen_kademe"), "sipariş", Y("tanim")),
            Sayi("uzun", "Uzun bekleyen açık sipariş", "onay_zinciri", Y("uzun_bekleyen_acik", "siparis"), "sipariş",
                 Y("tanim")),
            Sayi("uzun_tutar", "Uzun bekleyenin tutarı", "onay_zinciri", Y("uzun_bekleyen_acik", "tutar_tl"), "TL",
                 Y("tanim")),
            Sayi("zincirli", "Onay zinciri olan sipariş", "onay_zinciri", Y("zincirli_siparis"), "sipariş", Y("tanim")),
            Sayi("en_uzun", "En uzun kademe", "onay_zinciri", Y("en_uzun_kademe"), "kademe", Y("tanim")),
            Sayi("uctan_uca", "Uçtan uca (medyan)", "onay_zinciri", Y("uctan_uca_medyan_gun"), "gün", Y("tanim"),
                 n=Y("uctan_uca_n")),
        ],
        tablo=Tablo("onay_zinciri", Y("kademeler"), [
            Sutun("kademe", "Kademe", "int", Y("kademe")),
            TESIS_SUTUNU,
            Sutun("onay", "Onay", "int", Y("onay")),
            Sutun("medyan", "Medyan (gün)", "num", Y("medyan_gun")),
            Sutun("ortalama", "Ortalama (gün)", "num", Y("ortalama_gun")),
            Sutun("n", "Süresi ölçülen", "int", Y("n")),
        ]),
        grafik=Grafik("cubuk", "kademe", "onay", 10),
        cevap=lambda v: (f"{adet(v['bekleyen'])} sipariş onay kademesinde bekliyor; {adet(v['uzun'])} tanesi "
                         f"uzun süredir açık ({tl(v['uzun_tutar'])})."),
        sutunlar=("siparis.onay_bilgisi",),
        kayit=("onay_zinciri", Y("zincirli_siparis")),
    ),
    Rapor(
        "onayi-eksik", "onay", "Onayı eksik siparişler hangileri?",
        "Onaylayan alanı boş siparişler, tutar sırasıyla.", ("analizler",),
        sayilar=[
            Sayi("eksik", "Onay bilgisi boş sipariş", "onay_sureci", Y("basis", "excluded_no_approval_info"),
                 "sipariş", "onay bilgisi alanı boş sipariş"),
            Sayi("yer_tutucu", "Yer tutucu onaylı sipariş", "onay_sureci", Y("yer_tutucu", "siparis"), "sipariş",
                 Y("basis", "placeholder_rule")),
            Sayi("onayli", "Onay kaydı olan sipariş", "onay_sureci", Y("total_orders_with_approval"), "sipariş",
                 Y("basis", "placeholder_rule")),
            Sayi("kapsam", "Kapsamdaki sipariş", "onay_sureci", Y("basis", "orders_in_filter"), "sipariş",
                 "süzgeçli sipariş"),
            Sayi("ilk_onay", "Talepten ilk onaya (ort.)", "onay_sureci", Y("req_to_first_avg"), "gün",
                 "talep tarihi → ilk onay; 0–365 gün", n=Y("basis", "req_to_first", "n")),
        ],
        tablo=Tablo("onay_sureci", Y("yer_tutucu", "rows"), [
            Sutun("siparis", "Sipariş", "text", Y("order_no")),
            TESIS_SUTUNU,
            Sutun("gercek", "Gerçek onay adımı", "int", Y("gercek_adim")),
            Sutun("yer_tutucu", "Yer tutucu adım", "int", Y("yer_tutucu_adim")),
        ], tum_sayi=Y("yer_tutucu", "siparis")),
        cevap=lambda v: (f"{adet(v['eksik'])} siparişin onay bilgisi boş, {adet(v['yer_tutucu'])} siparişte yer "
                         f"tutucu onay var ({adet(v['kapsam'])} siparişten)."),
        sutunlar=("siparis.onay_bilgisi",),
        kayit=("onay_sureci", Y("basis", "orders_in_filter")),
    ),
    # ── Teslim ve karne ──
    Rapor(
        "otif", "teslim", "Tedarikçiler zamanında ve tam teslim ediyor mu?",
        "Tedarikçi başına OTIF ve teslim süresi; kategori medyanıyla.", ("analizler",),
        sayilar=[
            Sayi("zamaninda", "Zamanında ve tam teslim", "ozet_ek", Y("teslim", "zamaninda", "pct"), "%",
                 Y("teslim", "zamaninda", "kural"), n=Y("teslim", "zamaninda", "degerlendirilen_kalem")),
            Sayi("tam", "Tam teslim", "ozet_ek", Y("teslim", "tam_teslim", "pct"), "%",
                 Y("teslim", "tam_teslim", "kural"), n=Y("teslim", "tam_teslim", "bilinen_kalem")),
            Sayi("tedarikci", "Karnesi olan tedarikçi", "karne", _uzunluk, "tedarikçi",
                 "dönemde kalemi olan tedarikçi"),
            Sayi("guvenilirlik", "Termin güvenilirliği", "ozet_ek", Y("teslim", "zamaninda", "guvenilirlik_pct"), "%",
                 Y("teslim", "zamaninda", "kural")),
        ],
        tablo=Tablo("karne", lambda h: h if isinstance(h, list) else [], [
            Sutun("tedarikci", "Tedarikçi", "text", Y("supplier_name")),
            Sutun("otif", "Tam teslim %", "pct", Y("otif_pct")),
            Sutun("otif_n", "Kalem", "int", Y("otif_n"), toplanir=True),
            Sutun("teslim_gun", "Teslim süresi (gün)", "num", Y("avg_delivery_days")),
            Sutun("harcama", "Harcama (TL)", "money", Y("total_spend")),
        ]),
        grafik=Grafik("cubuk", "tedarikci", "otif", 12),
        cevap=lambda v: (f"Kalemlerin {yuzde(v['zamaninda'])} kadarı zamanında ve tam geldi; termine bakmadan tam "
                         f"teslim {yuzde(v['tam'])}."),
        sutunlar=("kalem.teslim_durumu",),
        kayit=("ozet_ek", Y("teslim", "zamaninda", "degerlendirilen_kalem")),
        motor={"taban": "tedarikci", "olculer": ["otif", "teslim_suresi"]},
        motor_varyant={"taban": "tesis", "olculer": ["otif", "teslim_suresi"], "gruplar": ["tedarikci"]},
    ),
    Rapor(
        "geciken-acik", "teslim", "Geciken açık satırlar hangileri?",
        "Teslim tarihi geçmiş, gelmemiş kalemler ve gecikme günü.", ("risk",),
        sayilar=[
            Sayi("kalem", "Gecikmiş açık kalem", "gecikmis", Y("sayi"), "kalem", Y("kural"),
                 n=Y("terminli_acik"), neden=Y("neden")),
            Sayi("tutar", "Açık tutar", "gecikmis", Y("acik_tutar_try"), "TL", Y("kural"), neden=Y("neden")),
            Sayi("ort", "Ortalama gecikme", "gecikmis", Y("ort_gecikme"), "gün", Y("kural"), neden=Y("neden")),
            Sayi("en_uzun", "En uzun gecikme", "gecikmis", Y("en_uzun_gecikme"), "gün", Y("kural"), neden=Y("neden")),
            Sayi("kur_yok", "Kur yok kalem", "gecikmis", Y("kur_yok"), "kalem", "tutara girmez, sayılır"),
            Sayi("tutar_yok", "Tutarı boş kalem", "gecikmis", Y("tutar_yok"), "kalem", "tutara girmez, sayılır"),
        ],
        tablo=Tablo("gecikmis", Y("satirlar"), [
            Sutun("siparis", "Sipariş", "text", Y("order_no")),
            TESIS_SUTUNU,
            Sutun("tedarikci", "Tedarikçi", "text", Y("supplier_name")),
            Sutun("urun", "Ürün", "text", Y("product_name")),
            Sutun("termin", "Termin", "date", Y("promised_date")),
            Sutun("gecikme", "Gecikme (gün)", "int", Y("gecikme_gun")),
            Sutun("tutar", "Açık tutar (TL)", "money", Y("acik_tutar_try")),
        ], toplam={"tutar": Y("acik_tutar_try")}, tum_sayi=Y("sayi")),
        cevap=lambda v: (f"{adet(v['kalem'])} kalemin teslimi gecikti ({tl(v['tutar'])}); ortalama gecikme "
                         f"{gun(v['ort'])}."),
        sutunlar=("kalem.soz_teslim_tarihi",),
        kayit=("gecikmis", Y("terminli_acik")), kur_yok=("gecikmis", Y("kur_yok")),
    ),
    Rapor(
        "karne", "teslim", "Tedarikçilerimizin karnesi nasıl?",
        "Fiyat, teslim ve cüzdan payı tek tabloda; iki dönem yan yana.", ("tedarikciler",),
        sayilar=[
            Sayi("tedarikci", "Tedarikçi", "karne", _uzunluk, "tedarikçi", "dönemde kalemi olan tedarikçi"),
            Sayi("puanli", "Puanı hesaplanan", "karne", _say(lambda x: _sayi_mi(x.get("total_score"))), "tedarikçi",
                 "en az bir boyutu ölçülebilen tedarikçi"),
            Sayi("uygun", "Değerlendirmeye uygun", "karne", _say(lambda x: bool(x.get("eligible"))), "tedarikçi",
                 "yeterli kalemi olan tedarikçi"),
        ],
        tablo=Tablo("karne", lambda h: h if isinstance(h, list) else [], [
            Sutun("tedarikci", "Tedarikçi", "text", Y("supplier_name")),
            Sutun("puan", "Toplam puan", "int", Y("total_score")),
            Sutun("otif", "Tam teslim %", "pct", Y("otif_pct")),
            Sutun("fiyat", "Fiyat istikrarı", "int", Y("price_stability")),
            Sutun("hiz", "Hız puanı", "int", Y("speed_score")),
            Sutun("son_otif", "Son dönem tam teslim %", "pct", Y("recent_otif")),
            Sutun("onceki_otif", "Önceki dönem tam teslim %", "pct", Y("older_otif")),
            Sutun("harcama", "Harcama (TL)", "money", Y("total_spend")),
        ]),
        grafik=Grafik("cubuk", "tedarikci", "puan", 12),
        cevap=lambda v: (f"{adet(v['tedarikci'])} tedarikçinin {adet(v['puanli'])} tanesinin karnesi "
                         f"hesaplanabildi."),
        sutunlar=("kalem.teslim_durumu", "siparis.tedarikci"),
        kayit=("karne", _topla(("total_items",))),
        motor={"taban": "tedarikci", "olculer": ["harcama", "otif", "teslim_suresi"]},
    ),
    # ── Bulgular, risk ve uyum ──
    Rapor(
        "bulgular", "bulgu", "Geçen dönemden bu yana hangi bulgular yeni?",
        "Yeni, kapanan ve süren bulgular; tutarıyla.", ("bulgular",),
        sayilar=[
            Sayi("bulgu", "Bulgu", "bulgular", Y("sayac", "bulgu"), "bulgu", Y("basis", "sira")),
            Sayi("acik", "Açık", "bulgular", Y("sayac", "acik"), "bulgu", "kapatılmamış bulgu"),
            Sayi("kapatilan", "Kapatılan", "bulgular", Y("sayac", "kapatilan"), "bulgu", "bu uygulamada kapatılan"),
            Sayi("isaretli", "İşaretli", "bulgular", Y("sayac", "isaretli"), "bulgu", "takibe alınan"),
        ],
        tablo=Tablo("bulgular", Y("items"), [
            Sutun("bulgu", "Bulgu", "text", Y("baslik")),
            Sutun("alan", "Alan", "text", Y("alan")),
            Sutun("tutar", "Tutar (TL)", "money", Y("tutar_try"), toplanmaz=True),   # bulgu aileleri aynı kalemi paylaşır
            Sutun("kur_yok", "Kur yok", "int", Y("kur_yok")),
            Sutun("ozet", "Özet", "text", Y("alt")),
        ]),
        grafik=Grafik("cubuk", "bulgu", "tutar", 10),
        cevap=lambda v: f"{adet(v['bulgu'])} bulgu var; {adet(v['acik'])} açık, {adet(v['kapatilan'])} kapatıldı.",
        notlar=("Tutar aileleri (fırsat, kontrol dışı, maruz kalan, açık tutar) toplanmaz.",),
    ),
    Rapor(
        "acik-riskler", "bulgu", "Açık riskler hangileri, kimde?",
        "Risk türü, tutar ve sorumlu; en eskiden başlar.", ("risk",),
        sayilar=[
            Sayi("tek_kaynak", "Tek kaynak ürün", "risk", Y("totals", "single_source_products", "count"), "ürün",
                 Y("basis", "single_source_products", "tanim")),
            Sayi("faturasiz", "Faturası gelmemiş tedarikçi", "risk", Y("totals", "late_invoice_suppliers", "count"),
                 "tedarikçi", "teslim alındı, faturası gelmedi"),
            Sayi("eski_bekleyen", "Eski bekleyen sipariş", "risk", Y("totals", "old_pending_orders", "count"),
                 "sipariş", "uzun süredir teslimi beklenen sipariş"),
            Sayi("gecikmis", "Gecikmiş açık kalem", "risk", Y("totals", "gecikmis_kalem", "count"), "kalem",
                 Y("totals", "gecikmis_kalem", "kural")),
        ],
        tablo=Tablo("risk", _risk_turleri, [
            Sutun("tur", "Risk türü", "text", Y("tur")),
            Sutun("sayi", "Sayı", "int", Y("sayi")),
            Sutun("tutar", "Tutar (TL)", "money", Y("tutar_try"), toplanmaz=True),   # risk türleri farklı birimde
        ]),
        grafik=Grafik("cubuk", "tur", "tutar", 4),
        cevap=lambda v: (f"{adet(v['tek_kaynak'])} tek kaynak ürün, {adet(v['eski_bekleyen'])} eski bekleyen sipariş "
                         f"ve {adet(v['gecikmis'])} gecikmiş açık kalem var."),
        notlar=("Risk türleri farklı birimlerdedir; tutarları toplanmaz.",),
    ),
    # ── Fatura ve ödeme ──
    Rapor(
        "faturasiz", "fatura", "Teslim aldık, faturası gelmedi mi?",
        "Teslim edilmiş ama faturası eşleşmemiş kalemler.", ("risk",),
        sayilar=[
            Sayi("kalem", "Faturası gelmemiş kalem", "risk", Y("totals", "late_invoice_suppliers", "item_count"),
                 "kalem", "teslim alındı, faturası gelmedi"),
            Sayi("tutar", "Tutarı", "risk", Y("totals", "late_invoice_suppliers", "amount"), "TL", _KUR),
            Sayi("tedarikci", "Tedarikçi", "risk", Y("totals", "late_invoice_suppliers", "count"), "tedarikçi",
                 "faturası gelmemiş kalemi olan tedarikçi"),
            Sayi("siparis", "Sipariş", "risk", Y("basis", "late_invoice_suppliers", "order_count"), "sipariş",
                 "faturası gelmemiş kalemi olan sipariş"),
        ],
        tablo=Tablo("risk", Y("late_invoice_suppliers"), [
            Sutun("tedarikci", "Tedarikçi", "text", Y("supplier_name")),
            TESIS_SUTUNU,
            Sutun("kalem", "Kalem", "int", Y("count"), toplanir=True),
            Sutun("siparis", "Sipariş", "int", Y("order_count"), toplanir=True),
            Sutun("tutar", "Tutar (TL)", "money", Y("total_amount")),
        ], toplam={"tutar": Y("totals", "late_invoice_suppliers", "amount")},
            tum_sayi=Y("totals", "late_invoice_suppliers", "count")),
        grafik=Grafik("cubuk", "tedarikci", "tutar", 10),
        cevap=lambda v: (f"{adet(v['kalem'])} kalemin faturası gelmedi ({tl(v['tutar'])}, "
                         f"{adet(v['tedarikci'])} tedarikçi)."),
        sutunlar=("kalem.fatura_durumu",),
        kayit=("risk", Y("basis", "late_invoice_suppliers", "item_count")),
    ),
    Rapor(
        "fatura-farki", "fatura", "Fatura siparişle tutmuyor mu?",
        "Fatura ile sipariş arasında fiyat ya da miktar farkı.", ("analizler",),
        sayilar=[
            Sayi("fark", "Net fark (fazla − eksik)", "firma_gostergeleri", lambda h: _topla(("fark_try",))(
                _firma_fatura(h)), "TL", Y("kurallar", "fatura_farki")),
            Sayi("fazla", "Fazla faturalanan", "firma_gostergeleri", lambda h: _topla(("fazla_try",))(
                _firma_fatura(h)), "TL", Y("kurallar", "fatura_farki")),
            Sayi("eksik", "Eksik faturalanan", "firma_gostergeleri", lambda h: _topla(("eksik_try",))(
                _firma_fatura(h)), "TL", Y("kurallar", "fatura_farki")),
            Sayi("karsilastirilan", "Karşılaştırılan kalem", "firma_gostergeleri", lambda h: _topla(
                ("karsilastirilan",))(_firma_fatura(h)), "kalem", Y("kurallar", "fatura_farki")),
            # Tur 47 B: fatura durumu Kısmen/OK ama fatura birim fiyatı 0 — tutarı bilinmez, ayrı uyarı
            Sayi("fiyatsiz", "Fiyatsız faturalı", "firma_gostergeleri", lambda h: _topla(
                ("fiyatsiz_faturali",))(_firma_fatura(h)), "kalem", Y("kurallar", "fatura_farki")),
            # Tur 47 E / Tur 89: fatura br ÷ sipariş br fark bandı (fatura_fark_bandi) dışında — birim/tutar uyumsuz, TL toplamına girmez, ayrı sayılır
            Sayi("supheli", "Birim/tutar uyumsuz", "firma_gostergeleri", lambda h: _topla(
                ("supheli",))(_firma_fatura(h)), "kalem", Y("kurallar", "fatura_farki")),
        ],
        tablo=Tablo("firma_gostergeleri", _firma_fatura, [
            Sutun("firma", "Firma", "text", Y("firma")),
            TESIS_SUTUNU,
            Sutun("fark", "Net fark (TL)", "money", Y("fark_try")),
            Sutun("fazla", "Fazla (TL)", "money", Y("fazla_try")),
            Sutun("eksik", "Eksik (TL)", "money", Y("eksik_try")),
            Sutun("fazla_kalem", "Fazla kalem", "int", Y("fazla_kalem"), toplanir=True),
            Sutun("eksik_kalem", "Eksik kalem", "int", Y("eksik_kalem"), toplanir=True),
            # Tur 48-L: firma satırı kalem toplamıdır → "Fatura PB" / "KDV" burada kalem SAYISI (kaç kalemde dökümden)
            Sutun("pb_dokumden", "Fatura PB", "int", Y("pb_dokumden"), toplanir=True,
                  aciklama="Fatura para birimi dökümden gelen kalem sayısı (kalanında tahmin) · " + TANIM_FATURA_PB),
            Sutun("kdv_dahil", "KDV", "int", Y("kdv_dahil"), toplanir=True,
                  aciklama="Fatura birim fiyatı KDV dahil kalem sayısı · " + TANIM_FATURA_KDV),
        ]),
        grafik=Grafik("cubuk", "firma", "fark", 12),
        cevap=lambda v: (f"Faturalar siparişten {tl(v['fazla'])} fazla, {tl(v['eksik'])} eksik; net fark "
                         f"{tl(v['fark'])}."),
        sutunlar=("kalem.fatura_birim_fiyati",),     # Tur 47 B: fatura tutarı = fatura br × gelen (tutar sütunu yok)
        kayit=("firma_gostergeleri", lambda h: _topla(("karsilastirilan",))(_firma_fatura(h))),
        kur_yok=("firma_gostergeleri", lambda h: _topla(("kur_yok",))(_firma_fatura(h))),
        # Tur 48-L: fatura PB dökümden ama kalemle çapraz kur yok — TL toplamına girmez, ayrı sayılır (sayı tavanı 6 → dayanak)
        dayanak_sayaclari=(("Fatura PB kur yok", ("firma_gostergeleri", lambda h: _topla(("fatura_kur_yok",))(
            _firma_fatura(h))), "fatura para birimi dökümden ama kalemle çapraz kur yok — TL toplamına girmez"),
            # Tur 48-T (SARI-1): KDV dahil ama gerçek oran yok / tutarsız — tahmin yapılmaz, fark doğrulanamaz
            ("KDV oranı yok", ("firma_gostergeleri", lambda h: _topla(("kdv_belirsiz",))(_firma_fatura(h))),
             "fatura KDV dahil ama KDV oranı dökümde yok — fark doğrulanamaz, TL toplamına girmez"),
            ("KDV oranı tutarsız", ("firma_gostergeleri", lambda h: _topla(("kdv_tutarsiz",))(_firma_fatura(h))),
             "dökümdeki KDV tutarından çıkan oran %20/%10/%1'e uymuyor — fark doğrulanamaz, TL toplamına girmez"),
            # Tur 90-B: TL fatura, fatura günü kuru yok — kur farkı fiyat farkı sayılmaz
            ("Kur farkı olabilir", ("firma_gostergeleri", lambda h: _topla(("fatura_kur_farki",))(_firma_fatura(h))),
             "TL faturalı dövizli kalem, fatura günü kuru yok, kalem kuruyla oran toleransı aşıyor — kur farkı "
             "olabilir, fiyat farkına ve TL toplamına girmez")),
        notlar=("Firma satırları Özet › firma göstergelerindeki fatura farkıdır; toplam firma satırlarının toplamı.",
                "Birim/tutar uyumsuz kalem (fatura br ÷ sipariş br güvenilir bandın — Ayarlar: fatura_fark_bandi, varsayılan 0,5–2 — dışında) TL toplamlarına girmez, ayrı sayılır.",),
    ),
    Rapor(
        "vade", "fatura", "Ödeme vadelerimiz ne durumda?",
        "Tedarikçi başına vade, peşin ödemeler ve döviz.", ("analizler",),
        sayilar=[
            Sayi("pesin", "Peşin ödeme payı", "nakit", Y("pesin_kart", "grup_pesin_pct"), "%",
                 Y("pesin_kart", "kural")),
            Sayi("kart", "Kartla ödeme payı", "nakit", Y("pesin_kart", "grup_kart_pct"), "%",
                 Y("pesin_kart", "kural")),
            Sayi("tedarikci", "Vadesi okunan tedarikçi", "nakit", Y("vade", "tedarikci"), "tedarikçi",
                 Y("vade", "kural")),
            Sayi("farkli", "Firmaya göre farklı vadeli", "nakit", Y("vade", "farkli_vadeli"), "tedarikçi",
                 Y("vade", "kural")),
            Sayi("etki", "Vade farkının etkisi", "nakit", Y("vade", "etki_try"), "TL", Y("vade", "kural")),
            Sayi("okunamayan", "Vadesi okunamayan kalem", "nakit", Y("pesin_kart", "vade_okunamayan_kalem"), "kalem",
                 "aralık gibi biçimler hesaba girmez"),
        ],
        tablo=Tablo("nakit", Y("pesin_kart", "satirlar"), [
            Sutun("firma", "Firma", "text", Y("company")),
            TESIS_SUTUNU,
            Sutun("harcama", "Harcama (TL)", "money", Y("harcama_try")),
            Sutun("pesin", "Peşin %", "pct", Y("pesin_pct")),
            Sutun("kart", "Kart %", "pct", Y("kart_pct")),
        ]),
        grafik=Grafik("cubuk", "firma", "pesin", 12),
        cevap=lambda v: (f"Harcamanın {yuzde(v['pesin'])} kadarı peşin, {yuzde(v['kart'])} kadarı kartla; "
                         f"{adet(v['farkli'])} tedarikçide firmaya göre vade farklı."),
        sutunlar=("siparis.odeme_kosulu",),
        kur_yok=("nakit", Y("pesin_kart", "kur_yok")),
        motor={"taban": "firma", "olculer": ["harcama"], "gruplar": ["odeme_yontemi"]},
    ),
    # ── Yönetici Göstergeleri (gizli ekran) ──
    Rapor(
        "kural-disi", "yonetici", "Kural dışı ne kadar harcadık?",
        "Teklifsiz ve onaysız harcama; 2023 ile.", ("yonetici",),
        sayilar=[
            Sayi("toplam", "Kural dışı harcama", "kural_disi", Y("toplam", "tutar_try"), "TL", Y("basis", "text"),
                 n=Y("toplam", "kalem"), neden=Y("reason")),
            Sayi("pay", "Harcamadaki payı", "kural_disi", Y("pay_pct"), "%", Y("basis", "text"), neden=Y("reason")),
            Sayi("teklifsiz", "Teklifsiz", "kural_disi", Y("teklifsiz", "tutar_try"), "TL", Y("basis", "text"),
                 n=Y("teklifsiz", "kalem"), neden=Y("reason")),
            Sayi("onaysiz", "Onaysız", "kural_disi", Y("onaysiz", "tutar_try"), "TL", Y("basis", "text"),
                 n=Y("onaysiz", "kalem"), neden=Y("reason")),
            Sayi("ikisi_yok", "İkisi de yok", "kural_disi", Y("ikisi_yok", "tutar_try"), "TL", Y("basis", "text"),
                 n=Y("ikisi_yok", "kalem"), neden=Y("reason")),
            Sayi("siparis", "Sipariş", "kural_disi", Y("toplam", "siparis"), "sipariş", Y("basis", "text"),
                 neden=Y("reason")),
        ],
        tablo=Tablo("kural_disi", _kural_disi_aylari, [
            Sutun("ay", "Ay", "text", Y("ay")),
            TESIS_SUTUNU,
            Sutun("tutar", "Kural dışı (TL)", "money", Y("tutar_try")),
            Sutun("siparis", "Sipariş", "int", Y("siparis"), toplanir=True),
        ], toplam={"tutar": Y("toplam", "tutar_try"), "siparis": Y("toplam", "siparis")}),
        grafik=Grafik("cizgi", "ay", "tutar", 24),
        cevap=lambda v: (f"Kural dışı {tl(v['toplam'])} harcadık ({yuzde(v['pay'])}); teklifsiz "
                         f"{tl(v['teklifsiz'])}, onaysız {tl(v['onaysiz'])}."),
        sutunlar=("siparis.onay_bilgisi",), izinler=(YONETICI,),
        kayit=("kural_disi", Y("toplam", "kalem")),
    ),
    Rapor(
        "birlestirme", "yonetici", "Hangi siparişler tek siparişte birleşebilirdi?",
        "Aynı hafta aynı tedarikçiye verilen ayrı siparişler.", ("yonetici",),
        sayilar=[
            Sayi("grup", "Birleşebilecek grup", "birlestirme", Y("grup"), "grup", Y("basis", "text"),
                 neden=Y("reason")),
            Sayi("siparis", "Sipariş", "birlestirme", Y("siparis"), "sipariş", Y("basis", "text"), neden=Y("reason")),
            Sayi("tutar", "Tutarı", "birlestirme", Y("toplam_try"), "TL", Y("basis", "text"), neden=Y("reason")),
            Sayi("pencere", "Pencere", "birlestirme", Y("pencere_gun"), "gün", "Ayarlar'dan", bos_saymaz=True),
        ],
        tablo=Tablo("birlestirme", Y("rows"), [
            Sutun("firma", "Firma", "text", Y("company_name")),
            TESIS_SUTUNU,
            Sutun("tedarikci", "Tedarikçi", "text", Y("supplier_name")),
            Sutun("baslangic", "Başlangıç", "date", Y("baslangic")),
            Sutun("bitis", "Bitiş", "date", Y("bitis")),
            Sutun("siparis", "Sipariş", "int", Y("siparis"), toplanir=True),
            Sutun("tutar", "Tutar (TL)", "money", Y("toplam_try")),
        ], toplam={"siparis": Y("siparis"), "tutar": Y("toplam_try")}, tum_sayi=Y("grup")),
        grafik=Grafik("cubuk", "tedarikci", "tutar", 10),
        cevap=lambda v: (f"{adet(v['siparis'])} sipariş {adet(v['grup'])} grupta birleşebilirdi "
                         f"({tl(v['tutar'])})."),
        sutunlar=("siparis.tedarikci",), izinler=(YONETICI,),
        kayit=("birlestirme", Y("siparis")),
    ),
]


# ─── Tur 41 A: Dönem satınalma özeti (kullanıcının Q3 / PO001 raporu) ───────────────────────────────────────────────
# Kaynak TEK uç: GET /api/quotes/donem-ozeti (app.services.analytics.donem_ozeti). Parametreler: dönem (yıl ya da
# bas–bit), evrak tipi (alan süzgeci `f=evrak_tipi:PO001`), ilk N (`n`, varsayılan 8) ve hizmet sayılacak ürün grupları
# (`hizmet`, tekrarlanabilir kimlik) — son ikisi isteğin sorgu parametresinden (rapor ucu imzası değişmez). Kişi kırılımı ayrı rapor: kişi izni
# (ekip.kisi) yokken ürün özeti görünür kalsın (yetki = yokluk raporun tamamını gizlerdi).
from app.services.analytics import donem_ozeti as _DO     # noqa: E402  (dosya sonu eki; döngüsel içe aktarma yok)


def _donem_ozeti(b, p):
    n, hizmet = _donem_ozeti_secenekleri(b)
    sira, birim, pb = _donem_sirasi(b)
    return _r()[2].donem_ozeti(year=p["year"], company_id=p["company_id"], bas=p.get("bas"), bit=p.get("bit"),
                               n=n, hizmet=hizmet, sira=sira, birim=birim, para_birimi=pb, user=b.user)


def _donem_sirasi(b: Baglam) -> Tuple[str, Optional[str], Optional[str]]:
    """Tur 46-C ek iş: İlk N sıralama ölçütü (`sira`) + miktar/fiyat için `birim`, fiyat için `para_birimi` — isteğin sorgu
    parametresinden; yok/boş → harcama (eski adres aynen). Bilinmeyen ölçüt 400 (sessizce harcamaya düşmez)."""
    sira = _istek_parametresi(b, "sira") or _DO.VARSAYILAN_SIRA
    if sira not in _DO.SIRALAR:
        raise HTTPException(400, f"sira: {', '.join(_DO.SIRALAR)} olmalı")
    birim = (_istek_parametresi(b, "birim") or "").strip()[:20] or None
    pb = (_istek_parametresi(b, "para_birimi") or "").strip()[:10] or None
    return sira, (birim if sira in ("miktar", "fiyat") else None), (pb if sira == "fiyat" else None)


def _istek_parametresi(b: Baglam, ad: str) -> Optional[str]:
    return b.request.query_params.get(ad) if b.request is not None else None


def _donem_ozeti_secenekleri(b: Baglam) -> Tuple[int, Optional[List[int]]]:
    """İlk N ve hizmet ürün grupları isteğin sorgu parametresinden (yoksa uç varsayılanı: 8, seçim yok)."""
    ham = _istek_parametresi(b, "n")
    try:
        n = int(ham) if ham not in (None, "") else _DO.VARSAYILAN_N
    except ValueError:
        raise HTTPException(400, "n: tamsayı olmalı")
    if not 1 <= n <= _DO.EN_COK_N:
        raise HTTPException(400, f"n: 1–{_DO.EN_COK_N} arası olmalı")
    ham_h = b.request.query_params.getlist("hizmet") if b.request is not None else []
    try:
        hizmet = [int(x) for x in ham_h if x != ""] or None
    except ValueError:
        raise HTTPException(400, "hizmet: ürün grubu kimliği tamsayı olmalı")
    return n, hizmet


def _do_veri_yok(ham) -> Optional[str]:
    """Tur 45-E: kapsamın tüm kalemleri teklif analizi dışındaki evrak tipindeyse "veri yok — … (Ayarlar)" (0 değil)."""
    return ham.get("teklif_veri_yok") if isinstance(ham, dict) else None


KAYNAKLAR["donem_ozeti"] = Kaynak("/api/quotes/donem-ozeti", _donem_ozeti, aralikli=True, veri_yok=_do_veri_yok)


def _do_ortak_parametreler(conn, b: Baglam) -> List[Tuple[str, str]]:
    """Tur 41 P: dönem + evrak tipi (iki dönem özeti raporunun ORTAK parametreleri) — kapsamdan okunur, uydurulmaz."""
    from app.filters import f_ayristir
    donem = (f"{_tr_tarih(b.aralik[0])}–{_tr_tarih(b.aralik[1])}" if b.aralik
             else (f"Yıl {b.yil}" if b.yil is not None else "Tüm yıllar"))
    evrak = [v for alan, vals in f_ayristir(list(b.f)) if alan == "evrak_tipi" for v in vals]
    return [("Dönem", donem), ("Evrak tipi", ", ".join(v or "(boş)" for v in evrak) if evrak else "tümü")]


def _do_parametreler(conn, b: Baglam) -> List[Tuple[str, str]]:
    """Dönem özeti: ortak + ilk N + hizmet sayılacak ürün grupları (adlarıyla; seçilmediyse 'seçilmedi')."""
    n, hizmet = _donem_ozeti_secenekleri(b)
    if hizmet:
        adlar = {r[0]: r[1] for r in conn.execute(
            f"SELECT id, name FROM product_categories WHERE id IN ({','.join('?' * len(hizmet))})", hizmet)}
        hz = ", ".join(sorted(adlar.get(i, f"#{i}") for i in set(hizmet))) + " (alt grupları dahil)"
    else:
        hz = "seçilmedi"
    from app.services.analytics.tasarruf import teklif_evrak_tipleri
    teklif = teklif_evrak_tipleri(conn)      # Tur 45-E: teklif tarafı Ayarlar'daki evrak tipleriyle kesişir
    sira, birim, pb = _donem_sirasi(b)
    sira_metni = _DO.SIRALAR[sira] + (f" · birim {birim or 'en sık'}" if sira in ("miktar", "fiyat") else "") +         (f" · para birimi {pb or 'en sık'}" if sira == "fiyat" else "")
    return _do_ortak_parametreler(conn, b) + [("İlk N ürün", str(n)), ("Sıralama", sira_metni),
                                              ("Hizmet sayılacak ürün grupları", hz),
                                              ("Teklif evrakı", f"{', '.join(teklif)} (Ayarlar)" if teklif
                                               else "tümü (Ayarlar)")]


def _do_pb(ham):
    """Ortalamaya göre tasarruf, para birimi başına (toplanmaz) — 'TL −50,00 · EUR 10,00' (ilk ürünler)."""
    xs = al(ham, Y("tasarruf_ilk_n", "para_birimleri"))
    if not isinstance(xs, list) or not xs:
        return None
    return " · ".join(f"{x['para_birimi']} " + f"{x['tutar']:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
                      for x in xs)


def _do_ayrim(ham):
    m = (ham or {}).get("malzeme_hizmet") if isinstance(ham, dict) else None
    if not isinstance(m, dict) or m.get("veri_yok"):
        return None
    return " · ".join(f"{s['deger']} {yuzde(s['pay_pct'])} ({adet(s['kalem'])} kalem)" for s in m.get("satirlar") or [])


def _do_kiyas_parantezi(v) -> str:
    """Tur 87 (karar: "10 listeleniyor 8 kıyaslanmış, hata mı"): ürün ve kalem sayısı ayrı — tabloda listelenen ürün,
    kıyası olan ürün, kıyaslanan kalem. Ürün sayısı yanıtta yoksa yazılmaz (uydurulmaz), yalnız kalem kalır."""
    kalem = f"{adet(v.get('teklifli'))} kalemde kıyas"
    urun, liste = v.get("kiyas_urun"), v.get("liste_urun")
    if not _sayi_mi(urun):
        return f"({kalem})"
    if not _sayi_mi(liste):
        return f"({adet(urun)} üründe, {kalem})"
    return f"({adet(liste)} ürün listelendi; {adet(urun)} üründe, {kalem})"


def _do_cevap(v) -> str:
    t = v.get("tasarruf_tl")
    if not _sayi_mi(t):
        return f"İlk ürünlerde diğer tekliflerin ortalamasına göre tasarruf: {VERI_YOK}."
    if t < 0:
        return (f"İlk ürünlerde diğer teklif verenlerin ortalamasından {tl(-t)} PAHALI aldık "
                f"{_do_kiyas_parantezi(v)}.")
    return (f"İlk ürünlerde diğer teklif verenlerin ortalamasına göre {tl(t)} tasarruf ettik "
            f"{_do_kiyas_parantezi(v)}.")


_DO_ORAN_KURALI = ("Tasarruf oranı = ortalamaya göre tasarruf (TL) ÷ aynı kalemlerin diğer tekliflerin ortalamasıyla TL "
                   "tutarı (diğer ort. birim fiyat × miktar × kur); düşük güvenli ve kuru olmayan kalem pay ve paydaya "
                   "girmez; payda yoksa veri yok")


def _do_oran_alt(ham):
    """Oran kutusunun alt satırı: tabanı söyler (kıyaslı alımın diğer-teklif TL tutarı ve kalem sayısı)."""
    taban, kalem = al(ham, Y("tasarruf_ilk_n", "oran_taban_tl")), al(ham, Y("tasarruf_ilk_n", "oran_kalem"))
    if not _sayi_mi(taban):
        return None
    return f"taban: {tl(taban)} diğer-teklif tutarı · {adet(kalem)} kalem"


def _do_liste_urun(ham):
    """Tabloda listelenen ürün sayısı (ilk N'in kapsamdaki karşılığı; ürün azsa N'den az)."""
    xs = ham.get("urunler")
    return len(xs) if isinstance(xs, list) else None


_DO_KURAL = Y("dayanak", "kural")


def _do_teklifli_notu(ham):
    """Üst cümledeki kıyas sayısı ilk ürünlerin; dönemin tamamındaki sayı kaybolmasın diye dayanak notu (≤6 sayı kuralı).
    Kapsamda kalem yoksa not da yok: '0 kalemde' analiz yapılmış gibi okunur (0 ≠ veri yok)."""
    n = al(ham, Y("dayanak", "diger_teklifli_kalem"))
    if not _sayi_mi(n) or not al(ham, Y("dayanak", "kalem")):
        return None
    return f"Kıyas sayısı yalnız ilk ürünlerin kalemleridir; dönemin tamamında {adet(n)} kalemde diğer teklif var."


# denetim B1: İlk N ölçütü → tabloda sıralanan sütun ("↓" ve kalınlık bu sütunda; sabit "harcama" yalan söylüyordu)
_DO_SIRA_SUTUNU = {"harcama": "harcama", "siparis": "siparis", "miktar": "miktar", "fiyat": "ort_fiyat"}


def _do_sirali(ham):
    return _DO_SIRA_SUTUNU.get(((ham or {}).get("siralama") or {}).get("sira") or "harcama")
RAPORLAR += [
    Rapor(
        "donem-ozeti", "teklif", "Dönem satınalma özeti: en çok aldığımız ürünlerde diğer tekliflere göre neredeyiz?",
        # Tur 87: sayı ve ölçüt parametreden (İlk N, Sıralama) — sabit "ilk 8 / harcamaya göre" seçim değişince yalan kalıyordu
        "Seçilen sıralamaya göre (varsayılan harcama) seçilen sayıda ilk ürün: adet, ortalama birim fiyat, seçilen hariç "
        "diğer tekliflerin ortalaması, ortalamaya göre tasarruf ve vade. Yalnız teklif evrakı siparişleri (Ayarlar; "
        "varsayılan PO001).", ("teklifler",),
        sayilar=[
            # Tur 88-P (tasarım): 1. kutu ORAN; tutar cevap cümlesinde (cevap_ek "tasarruf_tl") — ≤6 sayı kuralı
            Sayi("tasarruf_oran", "Tasarruf oranı (kıyaslanan kalemlerin diğer-teklif tutarına göre, ilk ürünler)",
                 "donem_ozeti", Y("tasarruf_ilk_n", "oran_pct"), "%", _DO_ORAN_KURALI, n=Y("tasarruf_ilk_n", "oran_kalem"),
                 alt=_do_oran_alt),
            Sayi("tasarruf_pb", "Ortalamaya göre tasarruf (para birimi başına, ilk ürünler)", "donem_ozeti", _do_pb,
                 "", "para birimi başına kendi tutarı; para birimleri toplanmaz, kur çevrilmez",
                 n=Y("tasarruf_ilk_n", "kalem")),
            # Tur 83: kıyas sayısı tutarla AYNI kapsamdan (ilk ürünler); dönemin tamamındaki sayı dayanak notunda
            Sayi("teklifli", "Diğer teklifle kıyaslanan kalem (ilk ürünler)", "donem_ozeti",
                 Y("tasarruf_ilk_n", "kalem"), "kalem", _DO_KURAL, n=Y("tasarruf_ilk_n", "kalem")),
            Sayi("olasi", "Olası teklif bağlı kalem (dönemin tamamı, hesaba girmez)", "donem_ozeti",
                 Y("dayanak", "olasi_bag_kalem"), "kalem", Y("dayanak", "olasi_bag_notu"), n=Y("dayanak", "kalem")),
            Sayi("malzeme_hizmet", "Malzeme / hizmet (ilk ürünler, TL payı)", "donem_ozeti", _do_ayrim, "",
                 Y("malzeme_hizmet", "kural"), neden=Y("malzeme_hizmet", "neden")),
            Sayi("grupsuz", "Ürün grubu boş ya da '*' kalem payı (dönemin tamamı)", "donem_ozeti", Y("dayanak", "grupsuz_pct"),
                 "%", "ürün grubu boş ya da '*' olan kalem malzeme/hizmet ayrımına girmez ('Grubu yok')",
                 n=Y("dayanak", "kalem")),
        ],
        tablo=Tablo("donem_ozeti", Y("urunler"), [
            # Tur 48-B (Mesaj 37): Ürün + Ürün kodu başlıksız ilk grup, Not başlıksız son grup (grupsuz sütun yok)
            Sutun("urun", "Ürün", "text", Y("product_name"), grup=BASLIKSIZ),
            Sutun("kod", "Ürün kodu", "text", Y("product_code"), grup=BASLIKSIZ),
            replace(TESIS_SUTUNU, grup=BASLIKSIZ),     # bu tabloda grupsuz sütun yok (Tur 48-B)
            # Tur 47-N (KAPI, Mazot — iç kayıt): "Tüm alım" = ürünün dönemdeki TÜM kalemleri
            # (rakip teklifi olmayanlar dahil); kıyas DEĞİL. "Kıyas" = yalnız rakip teklifi olan kalemler: Bizim · Diğer ·
            # Tasarruf ve iki vade AYNI kalem kümesinden, fiyatlar aynı miktar ağırlığıyla → Tasarruf = (Diğer − Bizim) ×
            # kıyaslanan miktar. Tek "diğer ortalama" vardır (eski "Diğer teklifler" grubu kalktı)
            Sutun("miktar", "Adet", "num", Y("miktar"), grup="Tüm alım"),
            Sutun("birim", "Birim", "text", Y("birim"), grup="Tüm alım"),
            Sutun("para_birimi", "Para birimi", "text", Y("para_birimi"), grup="Tüm alım"),
            Sutun("ort_fiyat", "Ort. birim fiyat (miktar ağırlıklı)", "fiyat", Y("ort_birim_fiyat"), grup="Tüm alım",
                  aciklama="Ort. birim fiyat (miktar ağırlıklı) · dönemdeki tüm alımlar, rakip teklifi olmayanlar "
                           "dahil · {n} kalem", aciklama_n="kalem"),
            Sutun("bizim_vade", "Bizim vade (gün)", "vade", Y("bizim_vade"), grup="Tüm alım",
                  aciklama="Ort. vade (gün) · dönemdeki tüm alımlar, rakip teklifi olmayanlar dahil · {n} kalem",
                  aciklama_n="kalem"),
            Sutun("kiyas_fiyat", "Bizim", "fiyat", Y("teklifli_birim_fiyat"), grup="Kıyas",
                  aciklama="Bizim birim fiyat (kıyas) · yalnız rakip teklifi olan {n} kalem — miktar ağırlıklı; "
                           "Diğer ile aynı kalemler, aynı ağırlık", aciklama_n="teklifli", dikkat_ust="diger_fiyat"),
            Sutun("diger_fiyat", "Diğer", "fiyat", Y("diger_fiyat"), grup="Kıyas",
                  aciklama="Diğer teklif ort. birim fiyat · yalnız rakip teklifi olan {n} kalem — seçilen hariç, "
                           "bizim miktarla ağırlıklı; başka para birimli teklif TL karşılığıyla satırın para birimine "
                           "çevrilir (orijinali ekte)", aciklama_n="teklifli"),
            # Tur 91-B: TL karşılığıyla çevrilen Diğer teklifin orijinal fiyatı/para birimi — ekranda Diğer hücresinin eki,
            # Excel'de ayrı sütun; çevrim yoksa boş
            Sutun("diger_orijinal", "Diğer orijinal", "text", Y("diger_ham_metni"), grup="Kıyas", icinde="diger_fiyat",
                  aciklama="Diğer teklifin orijinal fiyatı ve para birimi · TL karşılığıyla çevrildiyse"),
            Sutun("tasarruf", "Ortalamaya göre tasarruf (TL)", "money", Y("ort_tasarruf_try"), grup="Kıyas",
                  aciklama="Ortalamaya göre tasarruf (TL) · yalnız rakip teklifi olan {n} kalem",
                  aciklama_n="teklifli"),
            Sutun("kiyas_vade", "Bizim vade", "vade", Y("kiyas_vade"), grup="Kıyas",
                  aciklama="Bizim vade (gün, kıyas) · yalnız rakip teklifi olan kalemler, iki vadesi de okunan"),
            Sutun("teklif_vade", "Diğer vade", "vade", Y("teklif_vade"), grup="Kıyas",
                  aciklama="Diğer teklif ort. vade (gün) · yalnız rakip teklifi olan kalemler, iki vadesi de "
                           "okunan"),
            Sutun("teklifli", "Kıyaslanan kalem", "int", Y("teklifli_kalem"), toplanir=True, grup="Kıyas"),
            Sutun("harcama", "Harcama (TL)", "money", Y("harcama_try"), grup="Kapsam"),
            # denetim B1: "Sipariş" ölçütünde sıralanan değer ekranda görünsün. S43: ürün kırılımında bir sipariş
            # birden çok satırda sayılır → toplanmaz
            Sutun("siparis", "Sipariş", "int", Y("siparis"), grup="Kapsam",
                  aciklama="ürünün geçtiği sipariş sayısı — bir sipariş birden çok ürün satırında sayılır, toplanmaz"),
            Sutun("kalem", "Kalem", "int", Y("kalem"), toplanir=True, grup="Kapsam"),
            Sutun("olasi", "Olası teklif bağlı kalem", "int", Y("olasi_kalem"), toplanir=True, grup="Kapsam",
                  icinde="kalem"),
            Sutun("onceki", "Önceki teklife bağlı kalem", "int", Y("onceki_kalem"), toplanir=True, grup="Kapsam",
                  icinde="kalem"),
            Sutun("ek_siparis", "Ek sipariş olası kalem", "int", Y("ek_siparis_kalem"), toplanir=True, grup="Kapsam",
                  icinde="kalem"),
            Sutun("neden", "Not", "text", Y("neden"), grup=BASLIKSIZ),
        ],
            # Tur 88-E: yönetici özeti "Harcama" kutusu sayfadaki satırlardan değil listenin TÜMÜnden (sayfalı yanıtta da).
            # "harcama_bos" sütun değil: harcaması bilinmeyen listelenen ürün sayısı (ekran/Excel yalnız sütun anahtarını okur)
            toplam={"harcama": Y("harcama_ilk_n_try"), "harcama_bos": Y("harcama_ilk_n_bos")},
            tum_sayi=Y("urun_sayisi"), sirali=_do_sirali),
        grafik=Grafik("cubuk", "urun", "tasarruf", 12),
        cevap=_do_cevap,
        # Tur 87: cevap cümlesinde ürün sayıları (sayı kutusu değil: ≤6 sayı kuralı)
        cevap_ek=(("tasarruf_tl", "donem_ozeti", Y("tasarruf_ilk_n", "tl")),
                  ("kiyas_urun", "donem_ozeti", Y("tasarruf_ilk_n", "urun")),
                  ("liste_urun", "donem_ozeti", _do_liste_urun)),
        sutunlar=("teklif.fiyat", "teklif.talep_no"),
        kayit=("donem_ozeti", Y("dayanak", "kalem")), kur_yok=("donem_ozeti", Y("dayanak", "kur_yok")),
        parametreler=_do_parametreler,
        # Tur 42 M42 (KAPI 3): tek ortak kalemli parmak izi → başlık toplamına girmez; ayrı satır (TL + kalem + gerekçe).
        # Sayı değil dayanak satırı: hazır rapor ≤6 sayı kuralı (test_hazir_raporlar)
        dinamik_notlar=(("donem_ozeti", Y("tasarruf_ilk_n", "dusuk_guven", "metin")),
                        ("donem_ozeti", Y("dayanak", "siralama_notu")),
                        ("donem_ozeti", Y("dayanak", "onceki_durum_notu")),
                        ("donem_ozeti", _do_teklifli_notu)),
        secenekler=("donem_ozeti", Y("siralama")),
        dayanak_sayaclari=(
            ("Seçilen tedarikçinin teklifi bulunamayan kalem", ("donem_ozeti", Y("dayanak", "secilen_teklifi_yok")),
             "siparişte tedarikçi yok ve fiyat örtüşmesiyle de bulunamadı; diğer teklif ortalaması ve tasarruf "
             "hesaplanmaz"),
            # Tur 42 KAPI: kazanan talebin teklif verenleri arasında (kimlik / VKN / ad benzerliği) yoksa
            ("Kazananın teklif vermediği kalem", ("donem_ozeti", Y("dayanak", "kazanan_teklif_vermemis")),
             "kazanan tedarikçi talebe teklif vermemiş; sipariş fiyatına %1 içindeki teklif hariç talebin teklifleri diğer sayıldı, ortalama ve tasarruf "
             "hesaplandı"),
            ("Kazananın teklifi fiyat parmak iziyle bulunan kalem (güven yüksek)",
             ("donem_ozeti", Y("dayanak", "kazanan_parmak_izi_yuksek")),
             "kazanan farklı kayıtla teklif vermiş: aynı talepte ≥2 ortak kalemin hepsinde sipariş fiyatına ±%0,5"),
            ("Kazananın teklifi fiyat parmak iziyle bulunan kalem (güven düşük)",
             ("donem_ozeti", Y("dayanak", "kazanan_parmak_izi_dusuk")),
             "tek ortak kalemde sipariş fiyatına ±%0,5 tutan tek firma kazananın teklifi sayıldı (Not sütununda ad); "
             "fiyat tek kalemde tutuyor — pazarlıkla eşitlenmiş olabilir: tasarrufu başlık toplamına girmez, "
             "'Düşük güvenli tasarruf' ayrı"),
            ("Kazananın adı bir teklif verenle benzeyen kalem", ("donem_ozeti", Y("dayanak", "kazanan_ad_benzer")),
             "kazananın teklifi farklı adla kayıtlı olabilir (Not sütununda ad); ortalama ve tasarruf hesaplanmaz"),
            # Tur 42 L1: talebinde teklif yok → önceki N gündeki en yeni talebin teklif seti (ayrı sayılır, hesaba girer)
            ("Önceki teklif referansıyla hesaplanan kalem", ("donem_ozeti", Y("dayanak", "onceki_teklif_kalem")),
             "kalemin talebinde teklif yok; aynı ürün + birim + para biriminde siparişten önceki N gün (Ayarlar) içindeki "
             "en yeni talebin teklifleri referans alındı (Not sütununda tarih ve talep)"),
            ("Ek sipariş olası kalem", ("donem_ozeti", Y("dayanak", "ek_siparis_olasi_kalem")),
             "önceki teklifin talebinden aynı tedarikçiye sipariş verilmiş; kalem teklifsiz ek sipariş olabilir "
             "(Bulgular: Teklifsiz ek sipariş)"),
            ("Seçilen belirsiz kalem", ("donem_ozeti", Y("dayanak", "secilen_belirsiz")),
             "sipariş fiyatı birden çok tedarikçinin teklifiyle örtüşüyor; ortalama ve tasarruf hesaplanmaz"),
            ("Birimi bilinmeyen kalem", ("donem_ozeti", Y("dayanak", "diger_birim_yok")),
             "sipariş biriminin boş olduğu kalemde diğer teklif ortalaması hesaplanmaz"),
        ),
        notlar=("Eksi tasarruf = diğer teklif verenlerin ortalamasından pahalı alındı; olduğu gibi gösterilir.",
                "Olası teklif (talep bağı yok, yalnız tarih penceresi) hesaba girmez, ayrı sayılır.",
                "Talebinde teklif olmayan kalemde önceki N gündeki en yeni talebin teklifleri referans alınır "
                "(önceki teklif; hesaba girer, ayrı sayılır).",
                "Farklı birim / para birimi toplanmaz: o üründe adet ve birim fiyat boş kalır (Not sütunu)."),
    ),
    Rapor(
        "donem-ozeti-kisi", "ekip", "Dönem satınalma özeti: satınalmacı başına tutar ve işlem sayısı?",
        "Satınalmacı başına TL tutar, sipariş (işlem) ve kalem sayısı; iptal hariç. Evrak tipini Süzgeç'ten seçin.",
        ("teklifler",),
        sayilar=[
            Sayi("kisi", "Satınalmacı", "donem_ozeti", Y("kisiler", "kisi"), "kişi", Y("kisiler", "kural")),
            Sayi("satinalmacisiz", "Satınalmacısı boş sipariş", "donem_ozeti",
                 Y("kisiler", "satinalmacisiz_siparis"), "sipariş", Y("kisiler", "kural")),
        ],
        tablo=Tablo("donem_ozeti", Y("kisiler", "satirlar"), [
            Sutun("kisi", "Satınalmacı", "text", Y("ad")),
            Sutun("tutar", "Toplam tutar (TL)", "money", Y("harcama_try")),
            Sutun("siparis", "Sipariş (işlem)", "int", Y("siparis"), toplanir=True),
            Sutun("kalem", "Kalem", "int", Y("kalem"), toplanir=True),
            Sutun("kur_yok", "Kur yok kalem", "int", Y("kur_yok"), toplanir=True),
        ]),
        grafik=Grafik("cubuk", "kisi", "tutar", 12),
        cevap=lambda v: f"{adet(v['kisi'])} satınalmacı; satınalmacısı boş sipariş {adet(v['satinalmacisiz'])}.",
        sutunlar=("satinalmaci",), izinler=(KISI,),
        kayit=("donem_ozeti", Y("dayanak", "kalem")), kur_yok=("donem_ozeti", Y("dayanak", "kur_yok")),
        parametreler=_do_ortak_parametreler,
    ),
]

# ─── Tur 42 K1: söz verilen / gerçekleşen teslim süresi + parçalı alım ─────────────────────────────────────────────
from app.services.analytics import parcali_alim as _PA      # noqa: E402  (dosya sonu eki)
from app.services.analytics import teslim_sozu as _TS       # noqa: E402


def _kirilim(b: Baglam) -> str:
    k = _istek_parametresi(b, "kirilim") or _TS.VARSAYILAN_KIRILIM
    if k not in _TS.KIRILIMLAR:
        raise HTTPException(400, "kirilim: tedarikci, urun ya da kategori olmalı")
    return k


def _parcali_esik(b: Baglam) -> Tuple[int, int]:
    def _tam(ad, varsayilan):
        ham = _istek_parametresi(b, ad)
        try:
            return int(ham) if ham not in (None, "") else varsayilan
        except ValueError:
            raise HTTPException(400, f"{ad}: tamsayı olmalı")
    try:
        return _PA.esik_dogrula(_tam("gun", _PA.VARSAYILAN_GUN), _tam("en_az", _PA.VARSAYILAN_EN_AZ))
    except ValueError as e:
        raise HTTPException(400, str(e))


def _teslim_sozu(b, p):
    return _r()[0].teslim_sozu(year=p["year"], company_id=p["company_id"], bas=p.get("bas"), bit=p.get("bit"),
                               kirilim=_kirilim(b))


def _parcali_alim(b, p):
    gun_, en_az = _parcali_esik(b)
    return _r()[0].parcali_alim(year=p["year"], company_id=p["company_id"], bas=p.get("bas"), bit=p.get("bit"),
                                gun=gun_, en_az=en_az, product_id=None)


KAYNAKLAR["teslim_sozu"] = Kaynak("/api/analytics/teslim-sozu", _teslim_sozu, aralikli=True)
KAYNAKLAR["parcali_alim"] = Kaynak("/api/analytics/parcali-alim", _parcali_alim, aralikli=True)


def _ts_parametreler(conn, b: Baglam) -> List[Tuple[str, str]]:
    return _do_ortak_parametreler(conn, b) + [("Kırılım", _TS.KIRILIMLAR[_kirilim(b)])]


def _pa_parametreler(conn, b: Baglam) -> List[Tuple[str, str]]:
    gun_, en_az = _parcali_esik(b)
    return _do_ortak_parametreler(conn, b) + [("Pencere (gün)", str(gun_)), ("Pencerede en az sipariş", str(en_az)),
                                              ("Tanım", _PA.tanim_metni(gun_, en_az))]


def _ts_cevap(v) -> str:
    s, g = v.get("sapma_ort"), v.get("gec_pct")
    if not _sayi_mi(s):
        return f"Söz verilen ile gerçekleşen teslim süresi: {VERI_YOK} (kıyaslanabilir kalem yok)."
    yon = "geç" if s > 0 else "erken" if s < 0 else "tam zamanında"
    return (f"Ortalama söz verilen {gun(v.get('soz_ort'))}, gerçekleşen {gun(v.get('gercek_ort'))}; ortalama "
            f"{gun(abs(s))} {yon} ({adet(v.get('kalem'))} kalem, geç teslim {yuzde(g)}).")


def _pa_cevap(v) -> str:
    n = v.get("grup")
    if not _sayi_mi(n):
        return f"Parçalı alım: {VERI_YOK}."
    if n == 0:
        return "Tanıma uyan parçalı alım yok."
    return (f"{adet(n)} ürün × tedarikçide parçalı alım var: bu gruplarda {adet(v.get('siparis'))} sipariş, "
            f"{tl(v.get('harcama'))}.")


_TS_KURAL = Y("dayanak", "kural")
_PA_KURAL = Y("dayanak", "kural")
RAPORLAR += [
    Rapor(
        "teslim-sozu", "teslim", "Söz verilen ile gerçekleşen teslim süresi ürün, kategori ya da tedarikçi bazında nasıl?",
        "Söz verilen süre (termin − onay) ile gerçekleşen süre (stok giriş − onay) yan yana; sapma artı = geç. "
        "Kırılım: tedarikçi, ürün ya da ürün grubu. İptal kalem hariç.", ("analizler",),
        sayilar=[
            Sayi("kalem", "Kıyaslanan kalem", "teslim_sozu", Y("ozet", "kalem"), "kalem", _TS_KURAL,
                 n=Y("dayanak", "toplam_kalem")),
            Sayi("soz_ort", "Ortalama söz verilen süre", "teslim_sozu", Y("ozet", "soz_ort"), "gün", _TS_KURAL,
                 n=Y("ozet", "kalem")),
            Sayi("gercek_ort", "Ortalama gerçekleşen süre", "teslim_sozu", Y("ozet", "gercek_ort"), "gün", _TS_KURAL,
                 n=Y("ozet", "kalem")),
            Sayi("sapma_ort", "Ortalama sapma (artı = geç)", "teslim_sozu", Y("ozet", "sapma_ort"), "gün", _TS_KURAL,
                 n=Y("ozet", "kalem")),
            Sayi("gec_pct", "Söz verilen tarihten geç teslim", "teslim_sozu", Y("ozet", "gec_pct"), "%", _TS_KURAL,
                 n=Y("ozet", "kalem")),
            Sayi("acik_gecmis", "Söz tarihi geçmiş açık kalem (veri tarihine göre)", "teslim_sozu",
                 Y("ozet", "acik_gecmis"), "kalem", Y("dayanak", "acik_kurali"), n=Y("dayanak", "acik_kalem")),
        ],
        tablo=Tablo("teslim_sozu", Y("satirlar"), [
            Sutun("ad", "Tedarikçi / ürün / ürün grubu", "text", Y("ad")),
            Sutun("kod", "Ürün kodu", "text", Y("kod")),
            TESIS_SUTUNU,
            Sutun("kalem", "Kıyaslanan kalem", "int", Y("kalem"), toplanir=True),
            Sutun("soz_ort", "Söz verilen süre ort. (gün)", "num", Y("soz_ort")),
            Sutun("gercek_ort", "Gerçekleşen süre ort. (gün)", "num", Y("gercek_ort")),
            Sutun("sapma_ort", "Sapma ort. (gün, artı = geç)", "num", Y("sapma_ort")),
            Sutun("sapma_medyan", "Sapma medyan (gün)", "num", Y("sapma_medyan")),
            Sutun("gec_kalem", "Geç teslim kalem", "int", Y("gec_kalem"), toplanir=True),
            Sutun("gec_pct", "Geç teslim %", "pct", Y("gec_pct")),
            Sutun("en_gec", "En geç (gün)", "int", Y("en_gec")),
        ]),
        grafik=Grafik("cubuk", "ad", "sapma_ort", 12),
        cevap=_ts_cevap,
        sutunlar=("kalem.soz_teslim_tarihi", "kalem.stok_giris_tarihi", "siparis.onay_tarihi"),
        kayit=("teslim_sozu", Y("ozet", "kalem")),
        parametreler=_ts_parametreler,
        dayanak_sayaclari=(
            ("Söz verilen teslim tarihi boş kalem", ("teslim_sozu", Y("dayanak", "soz_yok_kalem")),
             "termin yok; kıyasa girmez"),
            ("Açık kalem (stok girişi yok ya da kısmi)", ("teslim_sozu", Y("dayanak", "acik_kalem")),
             "teslim tamamlanmadı; süre ortalamasına girmez"),
            # Tur 47 A: onay tarihi yoksa sipariş tarihi başlangıç olur (kıyasa GİRER); yalnız ikisi de yoksa girmez
            ("Onay tarihi yok — sipariş tarihi kullanılan kalem", ("teslim_sozu", Y("dayanak", "onay_yok_kalem")),
             "başlangıç sipariş tarihi; kıyasa girer"),
            ("Başlangıç tarihi olmayan kalem", ("teslim_sozu", Y("dayanak", "tarih_yok_kalem")),
             "onay da sipariş tarihi de yok; kıyasa girmez"),
            ("Termin onaydan önce kalem", ("teslim_sozu", Y("dayanak", "termin_onaydan_once_kalem")),
             "kıyasa girer; söz verilen süre negatif yazılmaz, ortalamasına girmez"),
            ("Kısmi teslimle kapanmış, stok girişi olmayan kalem",
             ("teslim_sozu", Y("dayanak", "kapanmis_teslimsiz_kalem")), "açık da teslim de değil; kıyasa girmez"),
            ("Tutarsız tarihli kalem", ("teslim_sozu", Y("dayanak", "tutarsiz_kalem")),
             "gerçekleşen süre negatif ya da söz verilen/gerçekleşen süre 365 günden uzun; hesaba girmez"),
            ("Tedarikçisi / ürünü boş kalem", ("teslim_sozu", Y("dayanak", "kirilimsiz_kalem")),
             "genel ortalamada var, kırılım tablosunda satırı yok"),
        ),
        notlar=("Sapma = stok giriş − söz verilen teslim tarihi; artı geç, eksi erken teslim demektir.",),
    ),
    Rapor(
        "parcali-alim", "urun", "Aynı ürünü kısa aralıklarla küçük siparişlerle mi alıyoruz?",
        "Aynı tedarikçiden aynı ürün, kısa pencerede birden çok sipariş (varsayılan 7 gün içinde en az 2; pencere ve "
        "sayı değiştirilebilir). Sipariş başına miktar dağılımı birim bazında; farklı birim toplanmaz. İptal hariç.",
        ("analizler",),
        sayilar=[
            Sayi("grup", "Parçalı alım görülen ürün × tedarikçi", "parcali_alim", Y("ozet", "isaretli_grup"), "grup",
                 _PA_KURAL, n=Y("ozet", "grup")),
            Sayi("urun", "Ürün", "parcali_alim", Y("ozet", "isaretli_urun"), "ürün", _PA_KURAL),
            Sayi("siparis", "Pencerelere düşen sipariş", "parcali_alim", Y("ozet", "isaretli_siparis"), "sipariş",
                 _PA_KURAL),
            Sayi("harcama", "Pencerelere düşen siparişlerin harcaması (TL)", "parcali_alim", Y("ozet", "isaretli_harcama_try"), "TL",
                 Y("dayanak", "kur_kurali")),
        ],
        tablo=Tablo("parcali_alim", Y("satirlar"), [
            Sutun("urun", "Ürün", "text", Y("product_name")),
            Sutun("kod", "Ürün kodu", "text", Y("product_code")),
            Sutun("tedarikci", "Tedarikçi", "text", Y("supplier_name")),
            TESIS_SUTUNU,
            Sutun("birim", "Birim", "text", Y("birim")),
            Sutun("siparis", "Sipariş (pencerelerde)", "int", Y("siparis")),
            Sutun("donem_siparis", "Sipariş (dönemde, tümü)", "int", Y("donem_siparis")),
            Sutun("pencere", "Pencerede en çok sipariş", "int", Y("pencere_siparis")),
            Sutun("pencere_bas", "Pencere başı", "date", Y("pencere_bas")),
            Sutun("pencere_bit", "Pencere sonu", "date", Y("pencere_bit")),
            Sutun("miktar_en_az", "Sipariş başına miktar · en az", "num", Y("miktar_en_az")),
            Sutun("miktar_medyan", "Sipariş başına miktar · medyan", "num", Y("miktar_medyan")),
            Sutun("miktar_en_cok", "Sipariş başına miktar · en çok", "num", Y("miktar_en_cok")),
            Sutun("miktar_toplam", "Toplam miktar", "num", Y("miktar_toplam")),
            Sutun("harcama", "Harcama (TL)", "money", Y("harcama_try")),
            Sutun("neden", "Not", "text", Y("neden")),
        ]),
        grafik=Grafik("cubuk", "urun", "pencere", 12),
        cevap=_pa_cevap,
        sutunlar=("kalem.urun", "siparis.tedarikci"),
        kayit=("parcali_alim", Y("dayanak", "kalem")), kur_yok=("parcali_alim", Y("ozet", "kur_yok")),
        parametreler=_pa_parametreler,
        dayanak_sayaclari=(
            ("Ürünü boş kalem", ("parcali_alim", Y("dayanak", "urunsuz_kalem")), "ürün × tedarikçi grubuna girmez"),
            ("Tedarikçisi boş kalem", ("parcali_alim", Y("dayanak", "tedarikcisiz_kalem")),
             "ürün × tedarikçi grubuna girmez"),
            ("Dönem tarihi boş kalem", ("parcali_alim", Y("dayanak", "tarihsiz_kalem")), "pencereye yerleştirilemez"),
        ),
        notlar=("Aynı ürünün farklı birimdeki alımları ayrı satırdır; birlikte sayılmaz ve toplanmaz.",
                "Birimi bilinmeyen grupta miktar gösterilmez (Not sütunu)."),
    ),
]


# ─── Tur 48-R: açık siparişler · teslim durumu · fatura fiyat sapması · sipariş alışkanlığı ─────────────────────────
# karar: "sipariş alışkanlığı, teslim durumları, açık siparişler, fatura sapmaları gibi raporları da çekebilmeliyiz".
# Kaynaklar yine ekran uçları: Açık siparişler (özet / kırılım / liste), Analizler (teslim-durumu) ve Raporlar
# (siparis-aliskanligi — hazır rapor kaynağı; tanım app/services/analytics/siparis_aliskanligi.py).

def _acik_r():
    from app.routers import acik_siparisler
    return acik_siparisler


def _acik_ozeti(b, p):
    return _acik_r().acik_siparisler_ozeti(year=p["year"], company_id=p["company_id"])


def _acik_kirilimi(b, p):
    return _acik_r().acik_siparisler_kirilimi(kirilim=p["kirilim"], year=p["year"], company_id=p["company_id"],
                                              user=b.user)


def _acik_tedarikci_kirilimi(b, p):
    """Tedarikçi kırılımı + satırın gecikmiş kalemlerinin tesisi (Tur 77, `acik-gecikme`): rapor gecikmiş kuyruğu okur."""
    from app.database import get_db
    r = _acik_r()
    out = _acik_kirilimi(b, p)
    conn = get_db()
    try:
        r.A.gecikmis_tesis_ekle(conn, p["year"], p["company_id"], out["satirlar"])
    finally:
        conn.close()
    return out


def _acik_fatura_pb(r):
    """Tur 48-L: fatura PB hücresi — dökümden aynen, tahmin '(tahmin)' ekli (açık siparişler Excel'iyle aynı yardımcı)."""
    from app.services.analytics import acik_siparis as _A
    return _A.fatura_pb_metni(r)


def _acik_kdv(r):
    from app.services.analytics import acik_siparis as _A
    return _A.kdv_metni(r)


def _acik_listesi(b, p):
    """Açık siparişler kuyruk listesi — ekran ucuyla (acik_siparisler_listesi) AYNI hesap (`A.liste`, tablo filtresi
    yok), TÜM satırlar. Ekran ucunun eklediği `ham` (Sütunlar menüsünün kalem alanları, `ham_ekle`) rapor sütunlarında
    kullanılmaz; tüm satırda pahalı olduğu için (Tur 51-A ölçümü: binlerce satırda saniyeler) burada eklenmez."""
    from app.database import get_db
    r = _acik_r()
    kuyruk = r._kuyruk(p["kuyruk"])
    conn = get_db()
    try:
        ids, _, kk = r._tf_kalemleri(conn, None, p["year"], p["company_id"], kuyruk, p.get("alt"))
        out = r.A.liste(conn, p["year"], p["company_id"], kuyruk, p.get("alt"), None, False, None, TABLO_TUMU, 0,
                        item_ids=ids, kuyruk_tf=kk)
        tesis_svc.kalem_satirlarina_ekle(conn, out.get("satirlar") or [])    # Tur 77: kalem kendi tesisini taşır (`ham` yok)
        return out
    finally:
        conn.close()


def _teslim_durumu(b, p):
    return _r()[0].teslim_durumu(year=p["year"], company_id=p["company_id"], bas=p.get("bas"), bit=p.get("bit"))


def _aliskanlik(b, p):
    return _r()[0].siparis_aliskanligi(year=p["year"], company_id=p["company_id"], bas=p.get("bas"), bit=p.get("bit"),
                                       kirilim=p["kirilim"], limit=None)
    # Tur 60-D (BORC B4): eskiden ucun iç tavanı (EN_COK_SATIR 5.000) → aşan grupta tablo `kesildi` derdi. Hesap zaten
    # tüm gruplardan; tablo artık TÜM satırları alır (ekran sunucudan sayfalı, Excel/zamanlanmış gönderim tümü).


KAYNAKLAR.update({
    "acik_ozet": Kaynak("/api/acik-siparisler/", _acik_ozeti),
    "acik_firma": Kaynak("/api/acik-siparisler/kirilim", _acik_kirilimi, {"kirilim": "firma"}),
    "acik_tesis": Kaynak("/api/acik-siparisler/kirilim", _acik_kirilimi, {"kirilim": "tesis"}),
    "acik_satinalmaci": Kaynak("/api/acik-siparisler/kirilim", _acik_kirilimi, {"kirilim": "satinalmaci"}),
    "acik_tedarikci": Kaynak("/api/acik-siparisler/kirilim", _acik_tedarikci_kirilimi, {"kirilim": "tedarikci"}),
    "acik_yaklasan": Kaynak("/api/acik-siparisler/liste", _acik_listesi,
                            {"kuyruk": "gelecek", "alt": "yaklasan"}),
    "fatura_fiyat": Kaynak("/api/acik-siparisler/liste", _acik_listesi,
                           {"kuyruk": "fatura", "alt": "fiyat"}),
    "teslim_durumu": Kaynak("/api/analytics/teslim-durumu", _teslim_durumu, aralikli=True),
    "aliskanlik_urun": Kaynak("/api/analytics/siparis-aliskanligi", _aliskanlik,
                              {"kirilim": "urun"}, aralikli=True),
    "aliskanlik_tedarikci": Kaynak("/api/analytics/siparis-aliskanligi", _aliskanlik,
                                   {"kirilim": "urun_tedarikci"}, aralikli=True),
})

_AK = ("kuyruklar",)
_ACIK_TANIM = Y("tanim")
_ACIK_SAYILARI = [
    Sayi("gecikmis", "Gecikmiş açık kalem", "acik_ozet", Y(*_AK, "gecikmis", "sayi"), "kalem", _ACIK_TANIM,
         neden=Y(*_AK, "gecikmis", "neden")),
    Sayi("gecikmis_try", "Gecikmiş açık tutar", "acik_ozet", Y(*_AK, "gecikmis", "tutar_try"), "TL", _ACIK_TANIM,
         neden=Y(*_AK, "gecikmis", "neden")),
    Sayi("gelecek", "Termini yaklaşan kalem", "acik_ozet", Y(*_AK, "gelecek", "sayi"), "kalem", _ACIK_TANIM,
         neden=Y(*_AK, "gelecek", "neden")),
    Sayi("faturasiz", "Fatura bekleyen kalem (teslim alındı)", "acik_ozet",
         Y(*_AK, "fatura", "alt", "faturasiz", "sayi"), "kalem", "teslim alındı, faturası gelmedi",
         neden=Y(*_AK, "fatura", "alt", "faturasiz", "neden")),
    Sayi("fiyat", "Fiyat farklı faturalı kalem", "acik_ozet", Y(*_AK, "fatura", "alt", "fiyat", "sayi"), "kalem",
         "fatura br fiyatı sipariş br fiyatından eşik dışı ('şüpheli' sınıf girmez)",
         neden=Y(*_AK, "fatura", "alt", "fiyat", "neden")),
    Sayi("baglanti", "Yanlış bağlanma şüpheli kalem", "acik_ozet", Y(*_AK, "baglanti", "ayrik_kalem"), "kalem",
         "kalem bazlı yanlış bağlanma kuralları (c–f) — ayrık kalem", neden=Y(*_AK, "baglanti", "neden")),
]


def _acik_cevap(v) -> str:
    return (f"{adet(v['gecikmis'])} açık kalem gecikmiş ({tl(v['gecikmis_try'])}), {adet(v['gelecek'])} kalemin "
            f"termini yaklaşıyor; {adet(v['faturasiz'])} kalem fatura bekliyor, {adet(v['fiyat'])} kalemde fatura "
            f"fiyatı farklı.")


def _acik_tablosu(kaynak: str, ad_baslik: str) -> Tablo:
    t = ("toplam",)
    return Tablo(kaynak, Y("satirlar"), [
        Sutun("ad", ad_baslik, "text", Y("ad")),
        Sutun("gecikmis", "Gecikmiş", "int", Y("gecikmis_kalem"), toplanir=True),
        Sutun("gecikmis_try", "Gecikmiş TL", "money", Y("gecikmis_try")),
        Sutun("gelecek", "Yaklaşan", "int", Y("gelecek_kalem"), toplanir=True),
        Sutun("gelecek_try", "Yaklaşan TL", "money", Y("gelecek_try")),
        # Tur 48-U: pencere dışı ileri terminler ve termini boş açık kalemler de kırılımda (hiçbir açık kalem düşmez)
        Sutun("ileri", "İleri termin", "int", Y("gelecek_tumu_kalem"), toplanir=True,
              aciklama="Termini veri tarihinde ya da sonrasında açık kalem, pencere sınırı yok (Yaklaşan bunun parçası)"),
        Sutun("termin_yok", "Termin yok", "int", Y("termin_yok_kalem"), toplanir=True,
              aciklama="Termini boş açık kalem — gecikme / yaklaşan hesabına girmez"),
        Sutun("faturasiz", "Faturasız", "int", Y("faturasiz_kalem"), toplanir=True,
              aciklama="Fatura bekleyen kalem (teslim alındı, faturası gelmedi)"),
        Sutun("faturasiz_try", "Faturasız TL", "money", Y("faturasiz_try")),
        Sutun("fiyat", "Fiyat farkı", "int", Y("fiyat_kalem"), toplanir=True,
              aciklama="Fatura br fiyatı sipariş br fiyatından eşik dışı kalem ('şüpheli' sınıf girmez)"),
        Sutun("fiyat_try", "Fark TL", "money", Y("fiyat_net_try"),
              aciklama="Fiyat farkının net TL tutarı (fazla − eksik)"),
        Sutun("baglanti", "Bağlanma", "int", Y("baglanti_kalem"), toplanir=True,
              aciklama="Yanlış bağlanma şüpheli kalem (kalem bazlı kurallar c–f)"),
    ], toplam={"gecikmis_try": Y(*t, "gecikmis_try"), "gelecek_try": Y(*t, "gelecek_try"),
               "faturasiz_try": Y(*t, "faturasiz_try"), "fiyat_try": Y(*t, "fiyat_net_try")},
        tum_sayi=Y(*t, "grup"))


_ACIK_NOTLARI = ("Kırılım satırlarının toplamı Açık siparişler ekranının kuyruk sayaçlarına eşittir.",
                 "Yanlış bağlanma kırılımı kalem bazlı kuralların (c–f) ayrık kalemidir; aynı fatura no / aynı irsaliye "
                 "no kuralları (a, b) numara bazlıdır, kırılıma girmez.",
                 "Hesaplanamayan kuyrukta (termin ya da fatura sütunu yok) hücreler boştur — 0 değil.")
_ACIK_ACIKLAMA = ("Gecikmiş, termini yaklaşan, fatura bekleyen, fiyat farklı ve yanlış bağlanma şüpheli kalemler; "
                  "{} başına kalem ve TL. Açık siparişler ekranının kuyruklarıyla aynı hesap.")


def _acik_raporu(rid, soru, kaynak, kirilim_adi, ad_baslik, **ek) -> Rapor:
    return Rapor(
        rid, "acik", soru, _ACIK_ACIKLAMA.format(kirilim_adi), ("acik_siparisler",),
        sayilar=list(_ACIK_SAYILARI), tablo=_acik_tablosu(kaynak, ad_baslik),
        grafik=Grafik("cubuk", "ad", "gecikmis_try", 12), cevap=_acik_cevap,
        kayit=("acik_ozet", Y("acik", "toplam_kalem")), kur_yok=("acik_ozet", Y(*_AK, "gecikmis", "kur_yok")),
        notlar=_ACIK_NOTLARI,
        dinamik_notlar=((kaynak, Y("dayanak", "kural")), ("acik_ozet", Y("acik", "onay_yok_uyari"))), **ek)


def _gecikmis_satirlari(ham):
    return [x for x in (ham or {}).get("satirlar") or [] if x.get("gecikmis_kalem")]


def _termine(r):
    g = r.get("gecikme_gun")
    return -g if _sayi_mi(g) else None      # Açık siparişler Excel'i ile aynı: termine = −(veri tarihi − termin)


FIYAT_SINIFI_ADI = {"ayni": "Aynı PB", "tl": "TL fatura", "normal": "Farklı", "supheli": "Birim/tutar uyumsuz", "kur_yok": "Kur yok",
                    "kdv_belirsiz": "KDV oranı yok", "kdv_tutarsiz": "KDV oranı tutarsız",   # Tur 48-T
                    "kur_farki": "Kur farkı olabilir"}   # Tur 90-B: TL fatura, fatura günü kuru yok


def _ta_cevap(v) -> str:
    s = v.get("tam_pct")
    if not _sayi_mi(s):
        return f"Teslim durumu: {VERI_YOK} (teslimi tamamlanan kalem yok)."
    return (f"Teslimi tamamlanan kalemlerin {yuzde(s)} kadarı tam geldi; {adet(v.get('eksik'))} kalem eksik, "
            f"{adet(v.get('fazla'))} kalem fazla teslim edildi, {adet(v.get('gelmedi'))} kalem hiç gelmedi.")


_TD_KURAL = Y("dayanak", "kural")
_TD_SAYILARI = [
    Sayi("tam_pct", "Tam teslim", "teslim_durumu", Y("ozet", "tam_pct"), "%", _TD_KURAL, n=Y("ozet", "tamamlanan")),
    Sayi("tam", "Tam teslim kalem", "teslim_durumu", Y("ozet", "tam"), "kalem", _TD_KURAL),
    Sayi("eksik", "Eksik teslim kalem", "teslim_durumu", Y("ozet", "eksik"), "kalem", _TD_KURAL),
    Sayi("fazla", "Fazla teslim kalem", "teslim_durumu", Y("ozet", "fazla"), "kalem", _TD_KURAL),
    Sayi("gelmedi", "Teslim edilmedi (hiç gelmedi)", "teslim_durumu", Y("ozet", "teslim_edilmedi"), "kalem",
         Y("dayanak", "tanim_acik")),
    Sayi("suruyor", "Teslim sürüyor (kısmen geldi)", "teslim_durumu", Y("ozet", "suruyor"), "kalem",
         Y("dayanak", "tanim_acik")),
]


def _td_sutunlari(ilk: Sutun) -> List[Sutun]:
    return [ilk, TESIS_SUTUNU,
            Sutun("kalem", "Kalem", "int", Y("kalem"), toplanir=True),
            Sutun("tam", "Tam", "int", Y("tam"), toplanir=True),
            Sutun("eksik", "Eksik", "int", Y("eksik"), toplanir=True),
            Sutun("fazla", "Fazla", "int", Y("fazla"), toplanir=True),
            Sutun("gelmedi", "Gelmedi", "int", Y("teslim_edilmedi"), toplanir=True,
                  aciklama="Teslim edilmedi — açık kalem, hiç gelmedi"),
            Sutun("suruyor", "Sürüyor", "int", Y("suruyor"), toplanir=True,
                  aciklama="Teslim sürüyor — açık kalem, kısmen geldi (tam/eksik sayılmaz)"),
            Sutun("kismen_miktarsiz", "Miktarsız", "int", Y("kismen_miktar_yok"), toplanir=True,
                  aciklama="Kısmen (miktar yok) — durumu 'Kısmen', gelen miktar boş; hiç gelmedi sayılmaz"),
            Sutun("siniflanmaz", "Sınıfsız", "int", Y("siniflanmaz"), toplanir=True,
                  aciklama="Sınıflanamayan — sipariş miktarı ≤0 ya da miktar ve teslim durumu boş"),
            Sutun("tam_pct", "Tam %", "pct", Y("tam_pct"),
                  aciklama="Tam ÷ (tam + eksik + fazla); teslimi tamamlanan kalem yoksa veri yok")]


_TD_SAYACLARI = (("İptal kalem", ("teslim_durumu", Y("dayanak", "iptal_kalem")), "hesaba girmez"),
                 # Tur 48-S (Ş4): sayı kartı tavanı 6 → miktarsız sınıf tabloda sütun + dayanakta sayaç
                 ("Kısmen (miktar yok) kalem", ("teslim_durumu", Y("ozet", "kismen_miktar_yok")),
                  "durumu 'Kısmen', gelen miktar boş — hiç gelmedi sayılmaz"))
_TD_DINAMIK = (("teslim_durumu", Y("dayanak", "tolerans_metni")),)
_AL_KURAL = Y("dayanak", "kural")


def _al_cevap(v) -> str:
    n = v.get("grup")
    if not _sayi_mi(n) or not n:
        return f"Sipariş alışkanlığı: {VERI_YOK}."
    return (f"{adet(n)} satırın {adet(v.get('yeterli'))} tanesinde düzenli sipariş aralığı hesaplanabildi; medyan "
            f"aralık {gun(v.get('aralik'))}. {adet(v.get('az'))} satırda 3 sipariş gününden az veri var.")


def _al_sayilari(kaynak: str, grup_birimi: str) -> List[Sayi]:
    return [
        Sayi("grup", "Satır (" + grup_birimi + ")", kaynak, Y("ozet", "grup"), "satır", _AL_KURAL),
        Sayi("yeterli", "Aralığı hesaplanan", kaynak, Y("ozet", "veri_yeterli_grup"), "satır", _AL_KURAL),
        Sayi("az", "Az veri (3 sipariş gününden az)", kaynak, Y("ozet", "az_veri_grup"), "satır", _AL_KURAL),
        Sayi("siparis", "Sipariş", kaynak, Y("ozet", "siparis"), "sipariş", _AL_KURAL, n=Y("dayanak", "kalem")),
        Sayi("aralik", "Medyan sipariş aralığı (satırların medyanı)", kaynak, Y("ozet", "aralik_medyan_gun"), "gün",
             _AL_KURAL, n=Y("ozet", "veri_yeterli_grup")),
    ]


def _al_sutunlari(tedarikcili: bool) -> List[Sutun]:
    s = [Sutun("urun", "Ürün", "text", Y("product_name")), Sutun("kod", "Ürün kodu", "text", Y("product_code"))]
    if tedarikcili:
        s.append(Sutun("tedarikci", "Tedarikçi", "text", Y("supplier_name")))
    return s + [
        Sutun("birim", "Birim", "text", Y("birim")),
        Sutun("siparis", "Sipariş", "int", Y("siparis")),
        TESIS_SUTUNU,
        Sutun("aralik", "Aralık gün", "num", Y("aralik_medyan_gun"),
              aciklama="Ardışık sipariş günleri farkının medyanı (gün); 3 sipariş gününden az ise veri yok"),
        Sutun("miktar_ort", "Ort. miktar", "num", Y("miktar_ort"), aciklama="Sipariş başına ortalama miktar"),
        Sutun("miktar_medyan", "Medyan miktar", "num", Y("miktar_medyan"), aciklama="Sipariş başına medyan miktar"),
        Sutun("son", "Son sipariş", "date", Y("son_siparis")),
        Sutun("beklenen", "Beklenen", "date", Y("beklenen_sonraki"),
              aciklama="Beklenen sonraki sipariş = son sipariş + medyan aralık"),
        Sutun("gun", "Sık gün", "text", Y("en_sik_gun"), aciklama="En sık sipariş verilen haftanın günü"),
        Sutun("ay", "Sık ay", "text", Y("en_sik_ay"), aciklama="En sık sipariş verilen ay"),
        Sutun("neden", "Not", "text", Y("neden")),
    ]


_AL_SAYACLARI = lambda k: (  # noqa: E731
    ("Ürünü boş kalem", (k, Y("dayanak", "urunsuz_kalem")), "gruba girmez"),
    ("Dönem tarihi boş kalem", (k, Y("dayanak", "tarihsiz_kalem")), "sipariş günü yok; gruba girmez"),
)
_AL_NOTLARI = ("Aynı ürünün farklı birimdeki siparişleri ayrı satırdır; birlikte sayılmaz.",
               "Az veri “veri yok” yazar, 0 değil: 3 sipariş gününden az satırda aralık, beklenen sonraki ve en sık "
               "gün/ay boştur.")

RAPORLAR += [
    # ── Açık siparişler ──
    _acik_raporu("acik-tedarikci", "Açık siparişlerde hangi tedarikçide ne bekliyor?", "acik_tedarikci",
                 "tedarikçi", "Tedarikçi"),
    _acik_raporu("acik-firma", "Açık siparişler firmalarımıza göre nasıl dağılıyor?", "acik_firma", "firma", "Firma",
                 ikiz="acik-tesis"),
    _acik_raporu("acik-tesis", "Açık siparişler tesislerimize göre nasıl dağılıyor?", "acik_tesis", "tesis", "Tesis",
                 kapili=True),
    _acik_raporu("acik-satinalmaci", "Açık siparişler hangi satınalmacıda bekliyor?", "acik_satinalmaci",
                 "satınalmacı", "Satınalmacı", izinler=(KISI,),
                 sutunlar=("satinalmaci",)),   # Tur 48-S (Ş3): satınalmacı hiç yüklenmemişse "şu sütunu yükle"
    Rapor(
        "acik-gecikme", "acik", "Gecikmiş açık kalemler hangi tedarikçide, kaç gün gecikmiş?",
        "Tedarikçi başına gecikmiş açık kalem, gecikme gün dağılımı (1–7, 8–30, 31–90, 90 gün üstü) ve açık tutar; "
        "gecikme veri tarihine göre.", ("acik_siparisler",),
        sayilar=[
            _ACIK_SAYILARI[0], _ACIK_SAYILARI[1],
            Sayi("tedarikci", "Gecikmesi olan tedarikçi", "acik_ozet", Y(*_AK, "gecikmis", "tedarikci"), "tedarikçi",
                 _ACIK_TANIM, neden=Y(*_AK, "gecikmis", "neden")),
            Sayi("ort", "Ortalama gecikme", "acik_tedarikci", Y("toplam", "ort_gecikme"), "gün",
                 Y("dayanak", "gecikme_bantlari"), n=Y("toplam", "gecikmis_kalem"), neden=Y("durumlar", "gecikmis")),
            Sayi("en_uzun", "En uzun gecikme", "acik_tedarikci", Y("toplam", "en_uzun_gecikme"), "gün",
                 Y("dayanak", "gecikme_bantlari"), neden=Y("durumlar", "gecikmis")),
            Sayi("doksan", "90 günden uzun gecikmiş kalem", "acik_tedarikci", Y("toplam", "g_90_ustu"), "kalem",
                 Y("dayanak", "gecikme_bantlari"), neden=Y("durumlar", "gecikmis")),
        ],
        tablo=Tablo("acik_tedarikci", _gecikmis_satirlari, [
            Sutun("tedarikci", "Tedarikçi", "text", Y("ad")),
            TESIS_SUTUNU,
            Sutun("kalem", "Kalem", "int", Y("gecikmis_kalem"), toplanir=True),
            Sutun("g_1_7", "1–7 gün", "int", Y("g_1_7"), toplanir=True),
            Sutun("g_8_30", "8–30 gün", "int", Y("g_8_30"), toplanir=True),
            Sutun("g_31_90", "31–90 gün", "int", Y("g_31_90"), toplanir=True),
            Sutun("g_90", "90+ gün", "int", Y("g_90_ustu"), toplanir=True, aciklama="90 günden uzun gecikmiş kalem"),
            Sutun("ort", "Ort. gün", "num", Y("ort_gecikme"), aciklama="Ortalama gecikme (gün)"),
            Sutun("en_uzun", "En uzun", "int", Y("en_uzun_gecikme"), aciklama="En uzun gecikme (gün)"),
            Sutun("tutar", "Açık TL", "money", Y("gecikmis_try"), aciklama="Gecikmiş açık kısmın TL tutarı"),
        ], toplam={"tutar": Y("toplam", "gecikmis_try")}, tum_sayi=Y("toplam", "gecikmis_grup")),
        grafik=Grafik("cubuk", "tedarikci", "tutar", 12),
        cevap=lambda v: (f"{adet(v['gecikmis'])} açık kalem gecikmiş ({tl(v['gecikmis_try'])}, {adet(v['tedarikci'])} "
                         f"tedarikçi); ortalama gecikme {gun(v['ort'])}, {adet(v['doksan'])} kalem 90 günü aştı."),
        sutunlar=("kalem.soz_teslim_tarihi",),
        kayit=("acik_tedarikci", Y("toplam", "gecikmis_kalem")),
        kur_yok=("acik_ozet", Y(*_AK, "gecikmis", "kur_yok")),
        notlar=("Gecikme = veri tarihi − termin (gün); veri tarihi seçili firmanın en son sipariş tarihidir, bugün değil.",),
    ),
    Rapor(
        "acik-yaklasan", "acik", "Termini yaklaşan açık kalemler hangileri?",
        "Termini veri tarihinden itibaren Ayarlar’daki gün içinde dolan açık kalemler; kalan miktar ve tutar.",
        ("acik_siparisler",),
        sayilar=[
            _ACIK_SAYILARI[2],
            Sayi("tutar", "Kalan tutar", "acik_ozet", Y(*_AK, "gelecek", "tutar_try"), "TL", _ACIK_TANIM,
                 neden=Y(*_AK, "gelecek", "neden")),
            Sayi("tedarikci", "Tedarikçi", "acik_ozet", Y(*_AK, "gelecek", "tedarikci"), "tedarikçi", _ACIK_TANIM,
                 neden=Y(*_AK, "gelecek", "neden")),
            Sayi("pencere", "Yaklaşan penceresi", "acik_ozet", Y("yaklasan_gun"), "gün",
                 "Ayarlar: termin_yaklasan_gun", bos_saymaz=True),
            Sayi("kur_yok", "Kur yok kalem", "acik_ozet", Y(*_AK, "gelecek", "kur_yok"), "kalem",
                 "tutara girmez, sayılır"),
        ],
        tablo=Tablo("acik_yaklasan", Y("satirlar"), [
            Sutun("siparis", "Sipariş", "text", Y("order_no")),
            Sutun("tedarikci", "Tedarikçi", "text", Y("supplier_name")),
            Sutun("urun", "Ürün", "text", Y("product_name")),
            Sutun("termin", "Termin", "date", Y("promised_date")),
            TESIS_SUTUNU,
            Sutun("termine", "Termine gün", "int", _termine, aciklama="Termine kalan gün (veri tarihine göre)"),
            Sutun("kalan", "Kalan", "num", Y("kalan"), aciklama="Kalan miktar (sipariş − gelen)"),
            Sutun("birim", "Birim", "text", Y("unit")),
            Sutun("tutar", "Kalan TL", "money", Y("tutar_try"), aciklama="Açık kısmın TL tutarı"),
        ], toplam={"tutar": Y("tutar_try")}, tum_sayi=Y("toplam")),
        cevap=lambda v: (f"Önümüzdeki {adet(v['pencere'])} günde {adet(v['gelecek'])} açık kalemin termini doluyor "
                         f"({tl(v['tutar'])}, {adet(v['tedarikci'])} tedarikçi)."),
        sutunlar=("kalem.soz_teslim_tarihi",),
        kayit=("acik_ozet", Y(*_AK, "gelecek", "sayi")), kur_yok=("acik_ozet", Y(*_AK, "gelecek", "kur_yok")),
        notlar=("Pencere veri tarihinden başlar (seçili firmanın en son sipariş tarihi), bugünden değil.",
                "Pencereden sonraki terminler ve termini boş açık kalemler bu rapora girmez: Açık siparişler › Gelmesi "
                "gereken › Tümü / Termin yok sekmelerinde."),
    ),
    # ── Teslim durumları ──
    Rapor(
        "teslim-durumu", "teslim", "Hangi tedarikçi tam, eksik ya da fazla teslim ediyor?",
        "Tedarikçi başına tam, eksik, fazla teslim ve hiç gelmeyen kalem; tolerans Ayarlar’dan. İptal kalem hariç.",
        ("analizler",),
        sayilar=list(_TD_SAYILARI),
        tablo=Tablo("teslim_durumu", Y("tedarikci"), _td_sutunlari(Sutun("tedarikci", "Tedarikçi", "text",
                                                                           Y("supplier_name")))),
        grafik=Grafik("cubuk", "tedarikci", "tam_pct", 12),
        cevap=_ta_cevap, sutunlar=("kalem.stok_giris_tarihi",),
        kayit=("teslim_durumu", Y("ozet", "kalem")), dayanak_sayaclari=_TD_SAYACLARI, dinamik_notlar=_TD_DINAMIK,
        notlar=("Açık kalem tam/eksik sayılmaz: hiç gelmediyse “Gelmedi”, kısmen geldiyse “Sürüyor”.",),
    ),
    Rapor(
        "teslim-durumu-ay", "teslim", "Teslim durumu aydan aya nasıl değişti?",
        "Sipariş ayına göre tam, eksik, fazla teslim ve hiç gelmeyen kalem; tolerans Ayarlar’dan. İptal kalem hariç.",
        ("analizler",),
        sayilar=list(_TD_SAYILARI),
        tablo=Tablo("teslim_durumu", Y("aylik"), _td_sutunlari(Sutun("ay", "Ay", "text", Y("ay")))),
        grafik=Grafik("cizgi", "ay", "tam_pct", 24),
        cevap=_ta_cevap, sutunlar=("kalem.stok_giris_tarihi",),
        kayit=("teslim_durumu", Y("ozet", "kalem")), dayanak_sayaclari=_TD_SAYACLARI, dinamik_notlar=_TD_DINAMIK,
        notlar=("Ay = siparişin dönem tarihinin ayı (sipariş tarihi, yoksa onay tarihi); teslim ayı değil.",),
    ),
    # ── Fatura sapmaları ──
    Rapor(
        "fatura-fiyat-sapmasi", "fatura", "Hangi kalemlerde fatura fiyatı siparişten farklı?",
        "Fatura birim fiyatı sipariş birim fiyatından eşik dışı kalemler: fatura no, tarihler, kur ve TL farkı. "
        "Birim/tutar uyumsuz (şüpheli) kalem toplama girmez, ayrı sayılır.", ("acik_siparisler",),
        sayilar=[
            Sayi("kalem", "Fiyat farklı kalem", "acik_ozet", Y(*_AK, "fatura", "alt", "fiyat", "sayi"), "kalem",
                 Y("dayanak", "kural"), neden=Y(*_AK, "fatura", "alt", "fiyat", "neden")),
            Sayi("net", "Net fark (fazla − eksik)", "acik_ozet", Y(*_AK, "fatura", "alt", "fiyat", "tutar_try"), "TL",
                 "fark = (fatura br − sipariş br) × gelen, kalem kuruyla TL",
                 neden=Y(*_AK, "fatura", "alt", "fiyat", "neden")),
            Sayi("fazla", "Fazla faturalanan", "acik_ozet", Y(*_AK, "fatura", "alt", "fiyat", "fazla_try"), "TL",
                 "fark artı olan kalemlerin toplamı", neden=Y(*_AK, "fatura", "alt", "fiyat", "neden")),
            Sayi("eksik", "Eksik faturalanan", "acik_ozet", Y(*_AK, "fatura", "alt", "fiyat", "eksik_try"), "TL",
                 "fark eksi olan kalemlerin toplamı", neden=Y(*_AK, "fatura", "alt", "fiyat", "neden")),
            Sayi("tedarikci", "Tedarikçi", "fatura_fiyat", Y("tedarikci"), "tedarikçi",
                 "fiyat farklı kalemi olan tedarikçi", neden=Y("neden")),
            Sayi("supheli", "Birim/tutar uyumsuz (şüpheli)", "acik_ozet",
                 Y(*_AK, "baglanti", "kurallar", "f", "sayi"), "kalem", Y(*_AK, "baglanti", "kurallar", "f", "tanim"),
                 neden=Y(*_AK, "baglanti", "kurallar", "f", "neden")),
        ],
        tablo=Tablo("fatura_fiyat", Y("satirlar"), [
            Sutun("siparis", "Sipariş no", "text", Y("order_no")),
            Sutun("siparis_tarihi", "Sipariş tarihi", "date", Y("order_date")),
            Sutun("fatura_no", "Fatura no", "text", Y("invoice_no"), sutun_turu="kod"),
            Sutun("fatura_tarihi", "Fatura tarihi", "date", Y("invoice_date")),
            Sutun("tedarikci", "Tedarikçi", "text", Y("supplier_name")),
            TESIS_SUTUNU,
            Sutun("urun", "Ürün", "text", Y("product_name")),
            Sutun("siparis_br", "Sipariş br", "fiyat", Y("unit_price"), aciklama="Sipariş birim fiyatı (kalemin para biriminde)"),
            Sutun("fatura_br", "Fatura br", "fiyat", Y("invoice_unit_price"), aciklama="Fatura birim fiyatı"),
            Sutun("pb", "PB", "text", Y("pb"), aciklama="Kalemin para birimi"),
            # Tur 48-L: fatura PB (dökümden; yoksa '(tahmin)' ekli) + KDV durumu (dahilse düşülen oran)
            Sutun("fatura_pb", "Fatura PB", "text", _acik_fatura_pb, aciklama=TANIM_FATURA_PB),
            Sutun("kdv", "KDV", "text", _acik_kdv, aciklama=TANIM_FATURA_KDV),
            Sutun("kur", "Kur", "kur", Y("kur"), aciklama="Kalem kuru (TL için 1; yoksa boş)"),
            Sutun("sinif", "Fiyat sınıfı", "text", Y("fiyat_sinifi"), etiket="fiyat_sinifi", sutun_turu="durum",
                  aciklama="Aynı PB: fatura ile sipariş aynı para biriminde · TL fatura: dövizli kaleme TL fatura · "
                           "Farklı: fark bandı içinde (Ayarlar: fatura_fark_bandi, varsayılan 0,5–2 kat) · "
                           "Kur farkı olabilir: TL fatura, fatura günü kuru yok — fiyat farkına girmez"),
            Sutun("fark", "Fark TL", "money", Y("tutar_try"),
                  aciklama="(fatura br − sipariş br) × gelen, kalem kuruyla TL · TL faturada fatura br − sipariş br × "
                           "fatura günü kuru (fatura günü kuru yoksa ve kalem kuruyla oran tolerans içindeyse 0 — kur "
                           "farkı olabilir)"),
            # Tur 90-B: TL faturada karşılaştırmada kullanılan fatura günü kuru + ayrılan kur farkı (fiyat farkına
            # girmez) — fiyat farkından (Fark TL) SONRA: asıl sonuç önce, kur ayrıştırması ardından. Kısa ad ≤2 kelime
            # (Tur 45/48-B), tam ad "Fatura günü kuru" ipucunun başında.
            Sutun("fatura_kuru", "Fatura kuru", "kur", Y("fatura_kuru"),
                  aciklama="Fatura günü kuru — TL faturada karşılaştırmada kullanılan kur: aynı firmada fatura günü "
                           "tarihli, aynı para birimli siparişlerin kalem kuru (en çok %2 ayrışıyorsa ortalaması); "
                           "yoksa boş"),
            Sutun("kur_farki", "Kur farkı TL", "money", Y("kur_farki_try"),
                  aciklama="sipariş br × (fatura günü kuru − kalem kuru) × gelen — fiyat farkına girmez"),
        ], toplam={"fark": Y("tutar_try")}, tum_sayi=Y("toplam")),
        cevap=lambda v: (f"{adet(v['kalem'])} kalemde fatura fiyatı siparişten farklı: {tl(v['fazla'])} fazla, "
                         f"{tl(v['eksik'])} eksik, net {tl(v['net'])}; {adet(v['supheli'])} kalem birim/tutar uyumsuz "
                         f"(toplama girmez)."),
        sutunlar=("kalem.fatura_birim_fiyati",),
        kayit=("acik_ozet", Y(*_AK, "fatura", "alt", "fiyat", "sayi")),
        dayanak_sayaclari=(("Tutarı hesaplanamayan kalem", ("fatura_fiyat", Y("tutar_yok")),
                            "gelen miktar ya da kur yok; TL toplamına girmez"),
                           # Tur 48-L: fatura PB dökümden ama kalemle çapraz kur yok (sayı tavanı 6 → dayanak)
                           ("Fatura PB kur yok", ("acik_ozet", Y(*_AK, "fatura", "alt", "fiyat", "fatura_kur_yok")),
                            "fatura para birimi dökümden ama kalemle çapraz kur yok — listeye ve TL toplamına girmez"),
                           # Tur 48-T: listede görünür (ipucunda aday sapmalar) ama sapma sayısına ve TL toplamına girmez
                           ("KDV oranı yok", ("acik_ozet", Y(*_AK, "fatura", "alt", "fiyat", "kdv_belirsiz")),
                            "fatura KDV dahil ama KDV oranı dökümde yok — fark doğrulanamaz, sapma sayısına ve TL "
                            "toplamına girmez"),
                           ("KDV oranı tutarsız", ("acik_ozet", Y(*_AK, "fatura", "alt", "fiyat", "kdv_tutarsiz")),
                            "dökümdeki KDV tutarından çıkan oran %20/%10/%1'e uymuyor — fark doğrulanamaz, sapma "
                            "sayısına ve TL toplamına girmez"),
                           # Tur 89: birim/tutar uyumsuzun alt kümesi (kural f satırlarında neden yazılı)
                           ("Faturaya satır toplamı yazılmış", ("acik_ozet", Y(*_AK, "fatura", "alt", "fiyat",
                                                                               "satir_toplami")),
                            "birim/tutar uyumsuz kalemlerden fatura br'si sipariş br × miktar (1 × toplam) olanlar — "
                            "fiyat farkı değil, sapma sayısına ve TL toplamına girmez"),
                           # Tur 90-B: TL fatura, fatura günü kuru yok — listede görünür, sapma sayısına ve toplama girmez
                           ("Kur farkı olabilir", ("acik_ozet", Y(*_AK, "fatura", "alt", "fiyat", "fatura_kur_farki")),
                            "TL faturalı dövizli kalem, fatura günü kuru yok, kalem kuruyla oran toleransı aşıyor — "
                            "kur farkı fiyat farkı sayılmaz; listede görünür, sapma sayısına ve TL toplamına girmez"),
                           ("Ayrılan kur farkı (kalem)", ("acik_ozet", Y(*_AK, "fatura", "alt", "fiyat",
                                                                         "kur_farki_kalem")),
                            "fatura günü kuru bilinen TL faturalı kalem — kur farkı fiyat farkından ayrıldı")),
        dinamik_notlar=(("fatura_fiyat", Y("dayanak", "kural")),),
        notlar=("Birim/tutar uyumsuz (şüpheli: fatura br ÷ sipariş br güvenilir bandın — Ayarlar: fatura_fark_bandi, varsayılan 0,5–2 — dışında) kalem listeye ve TL "
                "toplamına girmez; ayrı sayılır (Açık siparişler › Yanlış bağlanma › kural f).",
                "Fatura no kalemin fatura no alanından aynen okunur."),
    ),
    # ── Sipariş alışkanlığı ──
    Rapor(
        "siparis-aliskanligi", "aliskanlik", "Hangi ürünü ne sıklıkla, ne kadar sipariş ediyoruz?",
        "Ürün başına sipariş sayısı, medyan sipariş aralığı, sipariş başına miktar, son ve beklenen sonraki sipariş, "
        "en sık gün ve ay. 3 sipariş gününden az üründe aralık “veri yok”.", ("raporlar",),
        sayilar=_al_sayilari("aliskanlik_urun", "ürün × birim"),
        tablo=Tablo("aliskanlik_urun", Y("satirlar"), _al_sutunlari(False), tum_sayi=Y("toplam_satir")),
        grafik=Grafik("cubuk", "urun", "siparis", 12),
        cevap=_al_cevap, sutunlar=("kalem.urun",),
        kayit=("aliskanlik_urun", Y("dayanak", "kalem")),
        dayanak_sayaclari=_AL_SAYACLARI("aliskanlik_urun"), notlar=_AL_NOTLARI,
    ),
    Rapor(
        "siparis-aliskanligi-tedarikci", "aliskanlik", "Hangi ürünü hangi tedarikçiden ne sıklıkla sipariş ediyoruz?",
        "Ürün × tedarikçi başına sipariş sayısı, medyan sipariş aralığı, sipariş başına miktar, son ve beklenen "
        "sonraki sipariş, en sık gün ve ay. 3 sipariş gününden az satırda aralık “veri yok”.", ("raporlar",),
        sayilar=_al_sayilari("aliskanlik_tedarikci", "ürün × tedarikçi × birim"),
        tablo=Tablo("aliskanlik_tedarikci", Y("satirlar"), _al_sutunlari(True), tum_sayi=Y("toplam_satir")),
        grafik=Grafik("cubuk", "urun", "siparis", 12),
        cevap=_al_cevap, sutunlar=("kalem.urun", "siparis.tedarikci"),
        kayit=("aliskanlik_tedarikci", Y("dayanak", "kalem")),
        dayanak_sayaclari=_AL_SAYACLARI("aliskanlik_tedarikci") + (
            ("Tedarikçisi boş kalem", ("aliskanlik_tedarikci", Y("dayanak", "tedarikcisiz_kalem")), "gruba girmez"),),
        notlar=_AL_NOTLARI,
    ),
]

RAPOR = {r.id: r for r in RAPORLAR}

# ─── Satır → çekmece (R2B) — 24 raporun HER biri burada: kimlik ya da bilinçli "satır açılmaz" ────────────────────
# Kimlik kaynak ekran ucunun satırında ZATEN olan alandır (yeni sorgu yok). (tür, kimlik yolu, bağlantı sütunu, ek)
SATIR_KAYDI: Dict[str, Tuple[str, Y, str, Dict[str, Any]]] = {
    "tedarikci-harcama": ("tedarikci", Y("id"), "tedarikci", {}),
    "tek-kaynak": ("urun", Y("product_id"), "urun", {}),
    "satinalmaci": ("kisi", Y("kisi_id"), "kisi", {"rol": "satinalmaci"}),
    "onayci": ("kisi", Y("kisi_id"), "kisi", {"rol": "onayci"}),
    "talepci": ("kisi", Y("kisi_id"), "kisi", {"rol": "talepci"}),
    "onayi-eksik": ("siparis", Y("order_id"), "siparis", {}),
    "otif": ("tedarikci", Y("supplier_id"), "tedarikci", {}),
    "geciken-acik": ("kalem", Y("item_id"), "siparis", {}),
    "karne": ("tedarikci", Y("supplier_id"), "tedarikci", {}),
    "bulgular": ("bulgu", Y("kural"), "bulgu", {}),
    "faturasiz": ("tedarikci", Y("supplier_id"), "tedarikci", {}),
    "fatura-farki": ("firma", Y("firma_id"), "firma", {}),
    "vade": ("firma", Y("company_id"), "firma", {}),
    "birlestirme": ("tedarikci", Y("supplier_id"), "tedarikci", {}),
    "nakliye-tedarikci": ("tedarikci", Y("supplier_id"), "tedarikci", {}),
    "nakliye-ayri-odenen": ("tedarikci", Y("supplier_id"), "tedarikci", {}),
    "sart-farki": ("teklif_grubu", Y("key"), "urun", {}),
    "en-ucuz-toplam": ("siparis", Y("order_id"), "siparis", {}),
    # Tur 40
    "yeni-tedarikci": ("tedarikci", Y("supplier_id"), "tedarikci", {}),
    "urun-aralik": ("urun", Y("product_id"), "urun", {}),
    "en-cok-urun": ("urun", Y("product_id"), "urun", {}),
    "uzun-suredir": ("urun", Y("product_id"), "urun", {}),
    "fiyat-artis": ("urun", Y("product_id"), "urun", {}),
    "farkli-fiyat": ("urun", Y("product_id"), "urun", {}),
}
SATIR_ACILMAZ: Dict[str, str] = {
    "aylik-harcama": "satır bir aydır — varlık değil",
    "kategori-tedarikci": "satır bir kategori grubudur — kategori çekmecesi yok",
    "kacan-tasarruf": "kaynak satırında (Teklifler › en çok fazla ödenen ürün) ürün kimliği yok, yalnız kod",
    "tasarruf": "satır bir para birimidir — varlık değil",
    "teklifsiz-siparis": "satır bir tutar bandıdır — varlık değil",
    "donmeyen-talep": "tablo yok (toplam raporu; talep satırları Talepler ekranında)",
    "talep-siparis-gun": "kaynak satırında (Süre karnesi › en yavaş tedarikçi) tedarikçi kimliği yok, yalnız ad",
    "onay-bekleyen": "satır bir onay kademesidir — varlık değil",
    "acik-riskler": "satır bir risk türüdür — varlık değil",
    "kural-disi": "satır bir aydır — varlık değil",
    "kategori-degisim": "satır bir kategoridir — kategori çekmecesi yok",
    "firma-harcama": "kaynak satırında (Analizler › kategori harcaması) firma kimliği yok, yalnız ad",
    "doviz": "satır bir para birimidir — varlık değil",
}
# "Bu raporu düzenle" (Kendin kur): motorun taban/ölçü/boyutuyla raporun sayısını BİREBİR veren tanım yoksa gerekçe.
# Motor ölçüleri: harcama, sipariş/kalem/tedarikçi sayısı, tam teslim %, teslim süresi, önceki alım %, en ucuz farkı,
# kazanım; teklif tabanı: teklif sayısı/tedarikçi/tutar. Süzgeç (tek kaynak, teklifsiz, onaysız, faturasız) motorda yok.
MOTOR_YOK: Dict[str, str] = {
    "tek-kaynak": "tek kaynak kümesi (pencere + eşik + çok kaynaklı hariç) motorda süzgeç olarak yok",
    "kacan-tasarruf": "kazanan − en düşük teklif × miktar ölçüsü motorda yok (teklif tabanı yalnız sayı/tutar)",
    "tasarruf": "teklife göre sağlanan tasarruf ölçüsü motorda yok",
    "teklifsiz-siparis": "teklif bağı (teklifsiz) ve tutar bandı motorda yok",
    "onayci": "onay kademesi sayısı ve kuyruk süresi ölçüsü motorda yok",
    "talepci": "talepçi kişi eşlemesi (Ekip) ve kişi başına dönüş medyanı motorda yok — motor ham talep eden alanıyla kırar",
    "donmeyen-talep": "talepçi medyanı ve olası tekrarlı ad (Ekip hesabı) motorda yok — talep tabanı kalem sayısı ve dönüş verir",
    "talep-siparis-gun": "talep → sipariş tarihi süresi (medyan, P90) motorda yok — talep tabanı ilk siparişe ortalama bekleme verir",
    "onay-bekleyen": "onay kademesi tabanı ve bekleme ölçüsü motorda yok",
    "onayi-eksik": "onay bilgisi boş / yer tutucu süzgeci motorda yok",
    "geciken-acik": "gecikme günü, açık tutar ve termin süzgeci motorda yok",
    "bulgular": "bulgu tabanı motorda yok",
    "acik-riskler": "risk türü tabanı motorda yok",
    "faturasiz": "teslim alınmış faturasız kalem süzgeci motorda yok",
    "fatura-farki": "fatura − sipariş farkı ölçüsü motorda yok",
    "kural-disi": "teklifsiz / onaysız kalem süzgeci motorda yok",
    "birlestirme": "aynı hafta + aynı tedarikçi penceresi motorda yok",
    "nakliye-tedarikci": "nakliye kalemi kuralı (Ayarlar) ve kesin/olası bağ motorda yok",
    "nakliye-ayri-odenen": "nakliye kalemi kuralı (Ayarlar) ve ayrı nakliye süzgeci motorda yok",
    "sart-farki": "ticari şart farkı ve toplam maliyet farkı ölçüsü motorda yok",
    "en-ucuz-toplam": "toplam maliyet (fiyat + siparişteki kesin nakliye) ve en ucuz toplam kararı motorda yok",
    "yeni-tedarikci": "önceki dönemde kaydı olmayan (ilk kez) süzgeci motorda yok",
    "fiyat-artis": "önceki alıma göre % ölçüsü motorda kilitli (sonraki tur)",
    "farkli-fiyat": "en ucuz tedarikçi farkı ölçüsü motorda kilitli (sonraki tur)",
    "uzun-suredir": "son alım tarihi ölçüsü motorda yok",
}
# Tur 41 A
SATIR_KAYDI["donem-ozeti"] = ("urun", Y("product_id"), "urun", {})
SATIR_KAYDI["donem-ozeti-kisi"] = ("kisi", Y("kisi_id"), "kisi", {"rol": "satinalmaci"})
MOTOR_YOK["donem-ozeti"] = ("ilk N ürün sıralaması, miktar ağırlıklı ortalama ve malzeme/hizmet payı motorda yok "
                            "(diğer teklif ortalaması / ortalamaya göre tasarruf / vade kalem tabanında ölçü olarak var)")
MOTOR_YOK["donem-ozeti-kisi"] = "satınalmacı kişi eşlemesi (Ekip) motorda yok — motor ham satınalmacı alanıyla kırar"
# Tur 42 K1 — teslim-sozu: kırılıma göre tedarikçi/ürün çekmecesi; ürün grubu satırı açılmaz (kayit_tur None)
SATIR_KAYDI["teslim-sozu"] = ("*", Y("id"), "ad", {})
SATIR_KAYDI["parcali-alim"] = ("urun", Y("product_id"), "urun", {})
# Tur 48-R
SATIR_KAYDI.update({
    "acik-tedarikci": ("tedarikci", Y("anahtar"), "ad", {}), "acik-firma": ("firma", Y("anahtar"), "ad", {}),
    "acik-gecikme": ("tedarikci", Y("anahtar"), "tedarikci", {}), "acik-yaklasan": ("kalem", Y("item_id"), "siparis", {}),
    "teslim-durumu": ("tedarikci", Y("supplier_id"), "tedarikci", {}),
    "fatura-fiyat-sapmasi": ("kalem", Y("item_id"), "siparis", {}),
    "siparis-aliskanligi": ("urun", Y("product_id"), "urun", {}),
    "siparis-aliskanligi-tedarikci": ("urun", Y("product_id"), "urun", {}),
})
SATIR_ACILMAZ.update({
    "acik-tesis": "satır tesis toplamıdır, tesisin ayrı çekmecesi yok",
    "acik-satinalmaci": "satır ham satınalmacı alanıdır — Ekip kişi kimliği değil (kişi eşlemesi uygulanmaz)",
    "teslim-durumu-ay": "satır bir aydır — varlık değil",
})
MOTOR_YOK.update({
    "acik-tedarikci": "açık sipariş kuyrukları (termin / fatura sapması / yanlış bağlanma) motorda yok",
    "acik-firma": "açık sipariş kuyrukları (termin / fatura sapması / yanlış bağlanma) motorda yok",
    "acik-tesis": "açık sipariş kuyrukları (termin / fatura sapması / yanlış bağlanma) motorda yok",
    "tesis-harcama": "firma × kategori grubu pozitif harcama eşiği motorda yok; tesis tabanlı motor toplamı bu eşiği uygulamaz",
    "acik-satinalmaci": "açık sipariş kuyrukları (termin / fatura sapması / yanlış bağlanma) motorda yok",
    "acik-gecikme": "gecikme günü ve gün bandı ölçüsü motorda yok",
    "acik-yaklasan": "termin penceresi (veri tarihinden N gün) süzgeci motorda yok",
    "teslim-durumu": "tam / eksik / fazla / gelmedi teslim sınıfı ölçüsü motorda yok",
    "teslim-durumu-ay": "tam / eksik / fazla / gelmedi teslim sınıfı ölçüsü motorda yok",
    "fatura-fiyat-sapmasi": "fatura fiyat sınıfı ve fiyat farkı TL ölçüsü motorda yok",
    "siparis-aliskanligi": "sipariş aralığı (medyan), beklenen sonraki sipariş ve en sık gün/ay ölçüsü motorda yok",
    "siparis-aliskanligi-tedarikci": "sipariş aralığı (medyan), beklenen sonraki sipariş ve en sık gün/ay ölçüsü motorda yok",
})
MOTOR_YOK["teslim-sozu"] = "söz verilen süre (termin − onay) ve söz tarihine göre sapma ölçüsü motorda yok"
MOTOR_YOK["parcali-alim"] = "ürün × tedarikçi × birim kayan pencere (X gün içinde N+ sipariş) motorda yok"
# Tur 63-H EK-H3 / EK-H4: motor karşılığı olan hazır raporda kopyaya (Raporlarım) GEÇMEYEN sütunlar — çıkarma diyaloğu
# söyler (kopya sessizce eksik sütunlu olmaz). EK-H4: elle yazılmış rapor listesi DEĞİL — hazır tablo sütunları ile motor
# tanımının çıktı sütunlarının (taban sütunları + gruplar + ölçüler) FARKI; yeni motorlu raporda kendiliğinden çalışır.
# Eşleme genel sözlükle (rapora özel değil): aynı anahtar · sayım sütunu X ↔ ölçü X_sayisi · KOPYA_KARSILIK.
KOPYA_KARSILIK: Dict[str, Tuple[str, ...]] = {
    "kod": ("urun_kodu",),                       # ürün kodu taban sütunu
    "birim": ("miktar",), "miktar_notu": ("miktar",),   # miktar ölçüsü birimini ve boş kalma nedenini taşır
    "teslim_gun": ("teslim_suresi",), "otif_n": ("otif",),   # OTİF ölçüsünün kaç kalemden olduğu (n)
}


def _motor_cikti_anahtarlari(m: Dict) -> set:
    from app.services import rapor_motoru as RM
    taban = RM.TABANLAR.get(m.get("taban")) or {}
    gruplar = {str(g).split(":", 1)[-1] for g in (m.get("gruplar") or [])} | set(m.get("gruplar") or [])
    return {c[0] for c in taban.get("cols", [])} | gruplar | set(m.get("olculer") or [])


def kopya_eksik_sutunlar(r: "Rapor") -> List[str]:
    """Motorlu hazır raporun kopyasına geçmeyen tablo sütunlarının BAŞLIKLARI (ekrandaki ad). Kopya yalnız satır
    çıkarılan tabanda doğar (HT.TABAN_DUZEYI); motor yoksa ya da firma tabanlıysa (kopya yok) []."""
    from app.services import haric_tutma as HT
    if not r.motor or not r.tablo or r.motor.get("taban") not in HT.TABAN_DUZEYI:
        return []
    var = _motor_cikti_anahtarlari(r.motor)
    olculer = set(r.motor.get("olculer") or [])

    def karsilanir(c) -> bool:
        if c.anahtar in var or any(k in var for k in KOPYA_KARSILIK.get(c.anahtar, ())):
            return True
        return c.tur == "int" and f"{c.anahtar}_sayisi" in olculer
    return [c.baslik for c in r.tablo.sutunlar if not c.kapili and not karsilanir(c)]


def kopya_notu(r: "Rapor") -> Optional[str]:
    eksik = kopya_eksik_sutunlar(r)
    if not eksik:
        return None
    ad = eksik[0] if len(eksik) == 1 else f"{', '.join(eksik[:-1])} ve {eksik[-1]}"
    return f"{ad} {'sütunu' if len(eksik) == 1 else 'sütunları'} kopyada yok (motorda karşılığı yok)"


MOTOR_EKSIK: Dict[str, str] = {r.id: n for r in RAPORLAR if (n := kopya_notu(r))}
# Tur 63-H EK-H3: kalıcı hariç tutma kuralının (etki alanı: fiyat ve tasarruf hesapları) GERÇEKTEN uygulandığı kaynak
# uçlar — Fiyat analizi (analiz_ekranlari._kural_suz) ve dönem özeti (tasarruf bulucunun kalem kümesi). Ürünler listesi,
# risk, alışkanlık, açık sipariş, parçalı alım vb. kuralı uygulamaz: o raporlarda "kalıcı kural" bu raporun sayısını
# değiştirmez (boş vaat yok). Davranışla kanıtlı: tests/test_t63f_hazir_esdeger.py (kural kur → değişir ⇔ burada).
KURAL_ETKILI_KAYNAKLAR = frozenset({"fiyat", "fiyat_teklif", "donem_ozeti"})


def kalici_kural_etkili(r: "Rapor") -> bool:
    return any(k in KURAL_ETKILI_KAYNAKLAR for k in r.kaynaklar())


for _rp in RAPORLAR:
    if _rp.id in SATIR_KAYDI and _rp.tablo is not None:
        _tur, _yol, _sutun, _ek = SATIR_KAYDI[_rp.id]
        _rp.tablo.kayit, _rp.tablo.kayit_sutun, _rp.tablo.kayit_ek = (_tur, _yol), _sutun, dict(_ek)
    _rp.satir_acilmaz = SATIR_ACILMAZ.get(_rp.id)
    _rp.motor_yok = MOTOR_YOK.get(_rp.id)

KAYIT_TURLERI = ("tedarikci", "urun", "siparis", "kalem", "firma", "tesis", "kisi", "talep", "teklif_grubu", "bulgu")


def _etiketler() -> Dict[str, Dict[str, str]]:
    """Sunucu kodu → ekranlardaki Türkçe etiket. TEK kaynak: Portföy/Excel'in segment adları (export.SEGMENT_ADI =
    web PortfoyPage.SEGMENT_ADI); burada yeni sözlük yazılmaz."""
    from app.routers.export import SEGMENT_ADI
    from app.routers.products import MIKTAR_NEDENI
    return {"segment": SEGMENT_ADI, "miktar_neden": MIKTAR_NEDENI, "fiyat_sinifi": FIYAT_SINIFI_ADI}


def satir_kaydi(t: "Tablo", satir: Dict, acik) -> Optional[Dict]:
    """Tablo satırının varlık kimliği (kaynak ekran ucunun satırındaki kimlik) — yoksa None. Kişi kimliği yalnız
    `ekip.kisi` izniyle (Ekip ekranının kişi kuralı)."""
    if t.kayit is None:
        return None
    tur, yol = t.kayit
    if tur == "*":                 # Tur 42 K1: tür satırda (kırılıma göre değişen tablo)
        tur = satir.get("kayit_tur") if isinstance(satir, dict) else None
        if not tur:
            return None
    kimlik = al(satir, yol)
    if kimlik is None or kimlik == "" or isinstance(kimlik, bool):
        return None
    if tur == "kisi" and KISI not in acik:
        return None
    return {"tur": tur, "id": kimlik, **t.kayit_ek}


# ─── Yetki: yokluk ───────────────────────────────────────────────────────────────────────────────────────────────

def _izin_var(izin: str, acik) -> bool:
    return izin in acik


def satinalmaci_kapali(acik) -> bool:
    """Tur 53-P5: okuyanda satınalmacı adı anahtarı yok YA DA isteğin bağlamı adı gizliyor."""
    from app.database import satinalmaci_gizli
    return not YP.satinalmaci_gorur(acik) or satinalmaci_gizli()


SATINALMACI_YOK = "Satınalmacı adı profilinize açık değil"


def gorunur(r: Rapor, acik) -> bool:
    """Rapor bu profile var mı: izinler + ana ekran + her kaynak ucun ekran koşulu. Tur 53-P5: satınalmacı sütunlu
    rapor (sutunlar ∋ satinalmaci) ad anahtarı kapalıyken YOK (katalogda yok, doğrudan istek 403)."""
    if not all(_izin_var(i, acik) for i in r.izinler):
        return False
    if "satinalmaci" in r.sutunlar and satinalmaci_kapali(acik):
        return False
    if not all(e in acik for e in r.ekranlar):
        return False
    return all(KAYNAKLAR[k].kosul() is not None and YP.kosul_saglanir(KAYNAKLAR[k].kosul(), acik)
               for k in r.kaynaklar())


def gerekli_ekranlar(r: Rapor) -> List[str]:
    """Raporu açmaya YETEN ekran kümesi: ana ekran(lar) + kaynak koşullarından ana ekranla karşılanmayanların ilki."""
    out = list(r.ekranlar)
    for k in r.kaynaklar():
        kosul = KAYNAKLAR[k].kosul()
        if kosul in (None, YP.ORTAK, YP.YONETICI):
            continue
        for grup in kosul:
            if not any(e in out for e in grup):
                out.append(grup[0])
    return out


def kapi(r: Rapor, acik) -> None:
    """Doğrudan istek: kişi izni yoksa 403 (kişi metni), ekran kapalıysa ekran kapısının kendi yanıtı."""
    if KISI in r.izinler and KISI not in acik:
        raise HTTPException(403, KISI_IZNI_YOK)
    if "satinalmaci" in r.sutunlar and satinalmaci_kapali(acik):
        raise HTTPException(403, SATINALMACI_YOK)
    if not gorunur(r, acik):
        raise EkranKapali(gerekli_ekranlar(r))


# ─── Evrensel sütunlar: kilit ────────────────────────────────────────────────────────────────────────────────────

SATINALMACI_ETIKETI = "Satınalmacı"


def _sutun_durumlari(conn) -> Dict[str, Dict]:
    from app.services import capabilities as cap_svc
    std, _ = cap_svc._measure_standard(conn, None, None)
    return std


KAPSAMDA_VERI_YOK = "Bu kapsamda veri yok"


def _eksik_sutunlar(conn, r: Rapor, std: Dict[str, Dict]) -> List[str]:
    from app.services import capabilities as cap_svc
    from app.services.ekip.hesap import BUYER_SQL
    eksik = []
    for s in r.sutunlar:
        if s == "satinalmaci":
            if not conn.execute(f"SELECT 1 FROM purchase_orders po WHERE {BUYER_SQL} IS NOT NULL LIMIT 1").fetchone():
                eksik.append(SATINALMACI_ETIKETI)
            continue
        alan = cap_svc._gereken_alanlar(std, [s], 0.0)[0]
        if alan["status"] == "kapali":
            eksik.append(alan["label"])
    return eksik


TESIS_KAPALI = "Tesis boyutu kapalı: bu rapor açılınca görünür."


def kapida_kapali(conn, r: Rapor) -> bool:
    """Tümüyle kapıya bağlı rapor (`kapili`) ve tesis boyutu kapalı: katalogda yok, doğrudan istekte kilit (kaynak çağrılmaz)."""
    return r.kapili and not tesis_svc.boyut_acik(conn)


def _kapi_ekleri(r: Rapor, boyut: bool) -> Dict[str, Any]:
    """Kapı açıkken yanıta giren ek anahtarlar; kapalıyken yanıt bugünküyle birebir (anahtar da yok)."""
    if not boyut:
        return {}
    return {k: v for k, v in (("motor_varyant", r.motor_varyant), ("motor_varyant_notu", r.motor_varyant_notu),
                              ("ikiz", r.ikiz)) if v}


def kilit(conn, r: Rapor, std: Dict[str, Dict]) -> Optional[str]:
    """Gereken sütun hiç yüklenmemişse "şu sütunu yükle" (rapor listede kalır); yoksa None.
    Ölçüm isteğin kapsamında yapılır (conn kapsamlı görünümlerle açılır). Kapsam (firma / veri yetkisi / "onun gözüyle"
    kesişimi) satırları boşaltınca sütun kapsamda boş görünür ama YÜKLÜDÜR: "şu sütunu yükle" yanıltıcı olur → sütun
    kilidi yalnız kapsamsız veritabanında da yoksa; yalnız kapsamda yoksa "Bu kapsamda veri yok" (kaynak çağrılmaz)."""
    from app.database import aktif_izinli, gecici_kapsam, get_db, siparis_kisitli
    if kapida_kapali(conn, r):
        return TESIS_KAPALI
    eksik = _eksik_sutunlar(conn, r, std)
    if not eksik:
        return None
    if aktif_izinli() is not None or siparis_kisitli():        # Tur 53-P6: "yalnız kendi" de kapsam
        # Tur 77: tesis=None BİLEREK (firma gibi kapsamsız ölçüm): yalnız "sütun yüklü mü"; satır/değer dönmez, çıktı sütun adı
        with gecici_kapsam(None, (), siparis_kendi=None, tesis=None):
            tum = get_db()
            try:
                eksik = _eksik_sutunlar(tum, r, _sutun_durumlari(tum))
            finally:
                tum.close()
        if not eksik:
            return KAPSAMDA_VERI_YOK
    return "Şu sütunu yükle: " + ", ".join(eksik)


# ─── Katalog ─────────────────────────────────────────────────────────────────────────────────────────────────────

def katalog_satiri(r: Rapor, kilit_metni: Optional[str]) -> Dict:
    return {"id": r.id, "konu": r.konu, "soru": r.soru, "aciklama": r.aciklama,
            "gerekli_ekranlar": gerekli_ekranlar(r), "gerekli_izinler": list(r.izinler),
            "gerekli_sutunlar": list(r.sutunlar), "kilit": kilit_metni,
            "motor_tanimi": r.motor, "aralik": r.aralikli()}


def katalog(conn, acik) -> List[Dict]:
    """9 konu × hazır raporlar — yalnız görünenler; boşalan konu listede YOK."""
    std = _sutun_durumlari(conn)
    boyut = tesis_svc.boyut_acik(conn)
    out = []
    for anahtar, ad in KONULAR:
        rs = [{**katalog_satiri(r, kilit(conn, r, std)), **_kapi_ekleri(r, boyut)} for r in RAPORLAR
              if r.konu == anahtar and gorunur(r, acik) and (boyut or not r.kapili)]
        if rs:
            out.append({"anahtar": anahtar, "ad": ad, "raporlar": rs})
    return out


# ─── Çalıştırma ──────────────────────────────────────────────────────────────────────────────────────────────────

_JSON_YALIN = frozenset({str, int, float, bool, type(None)})


def _kodla(v):
    """jsonable_encoder'ın birebir eşi, yalın JSON ağacı için hızlı yol (Tur 68-B: urun-aralik ılık 3,6 sn'nin ~2,4'ü
    jsonable_encoder'dı). TAM tür eşleşmesiyle (alt sınıf değil) yalnız dict / list / tuple / str / int / float / bool /
    None burada kodlanır — jsonable_encoder bunlarda da aynısını yapar (yalın değer aynen; dict: "_sa" ile başlayan str
    anahtar atlanır, anahtar ve değer kodlanır; list/tuple → list). Başka HER tür (Enum, datetime, Decimal, dataclass,
    pydantic, set, alt sınıflar …) olduğu yerde jsonable_encoder'a düşer. Sonuç kaynaktan bağımsız yeni bir ağaçtır."""
    t = type(v)
    if t in _JSON_YALIN:
        return v
    if t is dict:
        d = {}
        for k, x in v.items():
            if type(k) is not str:
                if isinstance(k, str) and k.startswith("_sa"):
                    continue
                if type(k) not in _JSON_YALIN:
                    k = jsonable_encoder(k)
            elif k.startswith("_sa"):
                continue
            d[k] = x if type(x) in _JSON_YALIN else _kodla(x)
        return d
    if t is list or t is tuple:
        return [x if type(x) in _JSON_YALIN else _kodla(x) for x in v]
    return jsonable_encoder(v)


def _json(v):
    if isinstance(v, Response):
        try:
            return json.loads(bytes(v.body))
        except (TypeError, ValueError):
            return None
    return _kodla(v)


def _kural(ham, kural) -> Optional[str]:
    if isinstance(kural, Y) or callable(kural):
        v = al(ham, kural)
        return v if isinstance(v, str) else None
    return kural


def _firma_metni(conn, firma: Optional[int]) -> Optional[str]:
    if firma is None:
        return None
    r = conn.execute("SELECT code, name FROM companies WHERE id = ?", (firma,)).fetchone()
    if r is None:
        return None
    kod, ad = r["code"], r["name"]
    return f"{kod} — {ad}" if kod and ad and kod != ad else (kod or ad)


ARALIK_UYGULANMAZ = "Tarih aralığı bu raporda uygulanmaz — ekran ucu aralık almıyor; yıl süzgeci geçerli"


def _tr_tarih(v: str) -> str:
    return f"{v[8:10]}.{v[5:7]}.{v[0:4]}"


def kapsam_notu(conn, b: Baglam, aralikli: bool = False) -> str:
    donem = (f"Dönem {_tr_tarih(b.aralik[0])}–{_tr_tarih(b.aralik[1])}" + (f" ({b.yil} yılı yerine)" if b.yil else "")
             if (b.aralik and aralikli) else None)
    parca = [donem or (f"Yıl {b.yil}" if b.yil is not None else "Tüm yıllar"),
             f"Firma {_firma_metni(conn, b.firma) or b.firma}" if b.firma is not None else "Tüm firmalar"]
    parca += [f"{k}: {v}" for k, v in alan_suzgec_ozeti().items()]
    return " · ".join(parca)


def _takvim_ceyregi_mi(bas: str, bit: str) -> bool:
    try:
        d0, d1 = date.fromisoformat(bas[:10]), date.fromisoformat(bit[:10])
    except ValueError:
        return False
    if d0.day != 1 or d0.month not in (1, 4, 7, 10) or d1.year != d0.year:
        return False
    son = date(d0.year + 1, 1, 1) if d0.month == 10 else date(d0.year, d0.month + 3, 1)
    return d1 == son - timedelta(days=1)


def veri_tarihi_notu(conn, firma: Optional[int], aralik) -> Optional[str]:
    """Tur 42 M42 (KAPI 7): seçili tarih aralığı (kayan çeyrek dahil) veri tarihinin İLERİSİNDEYSE boş/eksik tablo sessiz
    gösterilmez — "veri tarihi GG.AA.YYYY — bu çeyrekte veri yok/eksik". Veri tarihi: metrikler.ref_date_firma (firma
    süzgecine uyar, yıl/alan süzgecine uymaz). Aralık veri tarihinde ya da gerisinde bitiyorsa None."""
    if not aralik:
        return None
    from app.services.analytics import metrikler as M
    ref = M.ref_date_firma(conn, firma)
    bas, bit = aralik[0], aralik[1]
    if ref is not None and ref >= bit:
        return None
    yer = "bu çeyrekte" if _takvim_ceyregi_mi(bas, bit) else "bu dönemde"
    donem = f"{_tr_tarih(bas)}–{_tr_tarih(bit)}"
    if ref is None:
        return f"Veri tarihi yok — {yer} ({donem}) veri yok"
    if ref < bas:
        return f"Veri tarihi {_tr_tarih(ref)} — {yer} ({donem}) veri yok: veri dönem başlamadan bitiyor"
    return f"Veri tarihi {_tr_tarih(ref)} — {yer} ({donem}) veri eksik: dönem {_tr_tarih(bit)}'de bitiyor"


def calistir(conn, r: Rapor, b: Baglam, kilit_metni: Optional[str] = None) -> Dict:
    """Rapor → {soru, cevap, sayilar, tablo, grafik, dayanak, motor_tanimi, kilit}. Kilitliyse kaynak çağrılmaz:
    sayılar null + neden (0 değil)."""
    boyut = tesis_svc.boyut_acik(conn)
    yanit: Dict[str, Any] = {}
    bos: Dict[str, str] = {}                 # kaynağın kendi "veri yok" durumu (ekran boş durum gösteriyor)
    uygulanmayan: List[str] = [ARALIK_UYGULANMAZ] if (b.aralik and not r.aralikli()) else []
    if not kilit_metni:
        for k in r.kaynaklar():
            kay = KAYNAKLAR[k]
            p = kay.parametreler(b)
            if p is None:
                yanit[k] = None
                continue
            yanit[k] = _json(kay.cagir(b, p))
            if kay.veri_yok and kay.veri_yok(yanit[k]):
                bos[k] = kay.veri_yok(yanit[k])
            if kay.uygulanmaz:
                uygulanmayan += [x for x in kay.uygulanmaz(yanit[k], b) if x not in uygulanmayan]

    # M42: tarih aralığı veri tarihinin ilerisindeyse (kayan çeyrek) not — boş/eksik tablo sessiz gösterilmez
    vt_notu = veri_tarihi_notu(conn, b.firma, b.aralik) if (b.aralik and r.aralikli() and not kilit_metni) else None
    sayilar, degerler, veri_yok = [], {}, []
    for s in r.sayilar:
        kay = KAYNAKLAR[s.kaynak]
        ham = yanit.get(s.kaynak)
        deger = None if ham is None else al(ham, s.yol)
        if isinstance(deger, bool) or not (deger is None or _sayi_mi(deger) or isinstance(deger, str)):
            deger = None
        if s.kaynak in bos and not s.her_zaman:
            deger = None
        neden = None
        if deger is None:
            if kilit_metni:
                neden = kilit_metni
            elif s.kaynak in bos and not s.her_zaman:
                neden = bos[s.kaynak]
            elif ham is None and kay.kur is not None:
                neden = kay.yok_neden or VERI_YOK
            elif ham is None and kay.yil_kaydir:
                neden = "yıl seçilmedi — geçen yılla karşılaştırma için yıl seçin"
            else:
                kn = al(ham, s.neden) if s.neden is not None and ham is not None else None
                neden = kn if isinstance(kn, str) and kn else VERI_YOK
            veri_yok.append({"anahtar": s.anahtar, "ad": s.ad, "neden": neden})
        n = al(ham, s.n) if (s.n is not None and ham is not None) else None
        alt = al(ham, s.alt) if (s.alt is not None and ham is not None and deger is not None) else None
        sayilar.append({"anahtar": s.anahtar, "ad": s.ad, "deger": deger, "birim": s.birim,
                        "kural": _kural(ham, s.kural) if ham is not None else
                        (s.kural if isinstance(s.kural, str) else None),
                        "n": n if _sayi_mi(n) else None, "neden": neden,
                        "kaynak": {"uc": kay.uc, "parametreler": {k: v for k, v in (kay.parametreler(b) or {}).items()
                                                                  if k not in ("year", "company_id")},
                                   "alan": s.yol.metin() if isinstance(s.yol, Y) else None},
                        **({"bos_saymaz": True} if s.bos_saymaz else {}),
                        **({"alt": alt} if isinstance(alt, str) and alt else {})})
        degerler[s.anahtar] = deger
    for ek_ad, ek_kaynak, ek_yol in r.cevap_ek:
        ek_ham = yanit.get(ek_kaynak)
        ek_deger = None if (ek_ham is None or ek_kaynak in bos or kilit_metni) else al(ek_ham, ek_yol)
        degerler.setdefault(ek_ad, ek_deger if _sayi_mi(ek_deger) else None)

    tablo = None
    if r.tablo is not None:
        t = r.tablo
        sutunlar_ = [c for c in t.sutunlar if boyut or not c.kapili]
        ham = yanit.get(t.kaynak)
        liste = al(ham, t.liste) if ham is not None else None
        liste = [x for x in liste if isinstance(x, dict)] if isinstance(liste, list) else []
        etiketler = _etiketler()

        def _hucre(c, x):
            v = al(x, c.yol)
            return etiketler[c.etiket].get(v, v) if (c.etiket and isinstance(v, str)) else v

        satirlar = [{**{c.anahtar: _hucre(c, x) for c in sutunlar_}, "kayit": satir_kaydi(t, x, b.acik)}
                    for x in liste]
        toplam = {k: al(ham, y) for k, y in t.toplam.items()} if (t.toplam and ham is not None) else None
        tum = al(ham, t.tum_sayi) if (t.tum_sayi is not None and ham is not None) else len(liste)
        tablo = {"sutunlar": tablo_sutunlari(t, satirlar, sutunlar_),
                 "satirlar": satirlar, "toplam": toplam,
                 "kayit_sutun": (t.kayit_sutun or t.sutunlar[0].anahtar) if t.kayit else None,
                 "sirali_sutun": t.sirali if (t.sirali is None or isinstance(t.sirali, str))
                 else (al(ham, t.sirali) if ham is not None else None),
                 "satir_sayisi": tum if _sayi_mi(tum) else len(liste),
                 "kesildi": bool(_sayi_mi(tum) and tum > len(satirlar))}
        if not liste and not kilit_metni:
            veri_yok.append({"anahtar": "tablo", "ad": "Tablo", "neden": vt_notu or VERI_YOK})

    grafik = None
    if r.grafik is not None and tablo is not None:
        g = r.grafik
        seri = [{"etiket": s.get(g.etiket), "deger": s.get(g.deger)} for s in tablo["satirlar"][:g.en_cok]]
        deger_turu = next((c["tur"] for c in tablo["sutunlar"] if c["anahtar"] == g.deger), None)
        grafik = {"tur": g.tur, "seri": seri, "deger_turu": deger_turu}   # grafik etiketi tabloyla aynı biçimde

    def _dayanak(x):
        if not x or kilit_metni:
            return None
        ham = yanit.get(x[0])
        v = al(ham, x[1]) if ham is not None else None
        return v if _sayi_mi(v) else None

    return {
        "id": r.id, "konu": r.konu, "soru": r.soru, "aciklama": r.aciklama,
        "cevap": kilit_metni or r.cevap(degerler),
        "sayilar": sayilar, "tablo": tablo, "grafik": grafik,
        "dayanak": {"kayit": _dayanak(r.kayit), "kur_yok": _dayanak(r.kur_yok), "veri_yok": veri_yok,
                    "kapsam_notu": kapsam_notu(conn, b, r.aralikli()),
                    "veri_tarihi_notu": vt_notu,
                    "notlar": ([vt_notu] if vt_notu else []) + list(r.notlar) + [_sayac_notu(ad, _dayanak(x), aciklama)
                                                for ad, x, aciklama in r.dayanak_sayaclari]
                    + [m for m in (al(yanit.get(k), y) if (yanit.get(k) is not None and not kilit_metni) else None
                                   for k, y in r.dinamik_notlar) if isinstance(m, str) and m],
                    "uygulanmayan_suzgecler": uygulanmayan},
        "kapsam": {"yil": b.yil, "firma": b.firma, "f": list(b.f),
                   "bas": b.aralik[0] if (b.aralik and r.aralikli()) else None,
                   "bit": b.aralik[1] if (b.aralik and r.aralikli()) else None},
        "aralik": r.aralikli(),
        "motor_tanimi": r.motor, "kilit": kilit_metni, **_kapi_ekleri(r, boyut),
        "parametreler": [{"ad": a, "deger": d} for a, d in (r.parametreler(conn, b) if r.parametreler else [])],
        "secenekler": (al(yanit.get(r.secenekler[0]), r.secenekler[1])
                       if r.secenekler and yanit.get(r.secenekler[0]) is not None and not kilit_metni else None),
    }
