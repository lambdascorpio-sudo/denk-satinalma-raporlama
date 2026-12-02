"""
Tasarruf bulucu — "en ucuz teklifle alınsaydı" (Tur 4 M1b madde 6). Uç: GET /api/quotes/savings.

EŞLEŞME (sipariş kalemi → teklif):
- Ürün: teklif ürünleri içe aktarmada ayrı `products` satırıdır, KODU `name` alanındadır (`code` boş — Tur 2 B
  bulgusu). Teklif ürün anahtarı = code (doluysa) yoksa name; sipariş ürün anahtarı = code. İki anahtar
  boşlukları silinip büyük harfe çevrilerek karşılaştırılır ("ab 12" = "AB12"). Teklifin product_id'si
  doğrudan sipariş ürünüyse o da eşleşmedir.
- BELİRSİZ: normalleşmiş teklif anahtarı birden çok sipariş ürününe uyuyorsa (ör. "AB12" ve "ab 12" iki ayrı
  ürün) o teklif hiçbir ürüne bağlanmaz; bu anahtara uyan kalemler hesaba girmez, `ambiguous_product` sayılır.
- Aynı FİRMA (teklif firması = siparişin firması). Başka firmanın teklifi hiçbir kaleme bağlanmaz.
- Aday teklif seti: siparişin dahili talep no'su ile aynı talep no'lu teklifler varsa YALNIZ onlar ("talep");
  yoksa siparişin dönem tarihinden önceki N gün içindeki teklifler ("pencere", N = ayar analiz_tasarruf_pencere_gun).
- Aynı para birimi (kur çevrilmez); ölçü birimi ikisinde de doluysa aynı olmalı; fiyatı >0 olmalı.
HESAP (kalem başına): en ucuz = RAKİP aday tekliflerin en düşük fiyatı (Tur 81-B, `rakip_teklifler`: sipariş
tedarikçisinden farklı tedarikçi; tedarikçinin kendi teklifi rakip değildir). actual = birim fiyat × miktar;
cheapest = en ucuz × miktar; saving = max(0, actual − cheapest). Sipariş zaten en ucuzdan ucuzsa saving 0
(negatif tasarruf yazılmaz; `already_at_or_below_min` sayılır). Rakip teklif yoksa kıyas yok: saving, min_quote_* ve
kalem cheapest_amount None (`basis.rakipsiz_kalem` sayılır). Birim fiyat / en ucuz oranı ≥10 ya da ≤0,1
ise olası fiyat birimi farkı: hesaba girmez (`scale_suspect`).
PARA BİRİMİ BAŞINA AYRI: tutarlar asla toplanmaz ve kur çevrilmez.
"""
import copy
import json
import statistics
from collections import defaultdict
from datetime import date, timedelta
from functools import lru_cache
from typing import Optional

from app.auth import kapsam_disi_durumu
from app.database import KALEM_BAG_NOTU
from app.filters import _BOSLUK_SQL, BOSLUK, kalem_suzgec_sql, po_filter
from app.services import tesis as tesis_svc
from app.services.analytics import metrikler as M
from app.services.kimlik import numara_anahtari

# ─── "TASARRUF" ADI — TEK TANIM (Tur 17 H7) ────────────────────────────────────────────────────────────────────
# Pano "tasarruf" kelimesini YALNIZ bu tanıma verir: TASARRUF FIRSATI = kalem başına (birim fiyat − rakip en ucuz aday teklif)
# × miktar, negatifse 0 (hiçbir zaman eksi değil). Ekran tutarı: kalemin para biriminden siparişin kuruyla TL'ye
# (spend_sql kuralı; kur yok hariç + sayılır) — tasarruf bulucu ve Bulgular AYNI sayıyı (`toplam_try`) gösterir;
# para birimi başına ayrıntı (`totals_by_currency`) yanında kalır. İptal kalem alınmadı: fırsatı yoktur.
# Başka kavramlar başka adla: "Medyan teklife göre fark" (Özet; eksi olabilir; RF: taban ortalamadan medyana) ve "Seçilen teklifin en ucuzdan farkı"
# (Teklifler grup özeti, grup düzeyi) — ikisi de tasarruf DEĞİLDİR.
TASARRUF_ADI = "Tasarruf fırsatı"
ORTALAMA_TEKLIF_FARKI_ADI = "Medyan teklife göre fark"      # ad (tanımlayıcı) eski; değer RF tanımı
TASARRUF_TL_KURALI = ("tasarruf fırsatı = kalem başına (birim fiyat − rakip en ucuz aday teklif) × miktar, negatifse 0 · TL "
                      "tutarı kalemin para biriminden siparişin kuruyla (kur yok kalem hariç, sayılır) · iptal kalem hariç")

SCALE_SUSPECT_RATIO = 10.0      # quotes.SCALE_SUSPECT_RATIO ile aynı eşik; kıyas icgoru._supheli (>10, tam 10× temiz)

NEDENLER = {
    "no_product": "kalemin ürünü yok",
    "no_quote_for_product": "bu ürün için (aynı firmada) teklif yok",
    "ambiguous_product": "teklif ürün kodu birden çok sipariş ürününe uyuyor (belirsiz eşleşme)",
    "no_quote_in_window": "talep bağı yok ve onaydan önceki pencerede teklif yok",
    "window_only": ("talep bağı yok; aynı ürünün yalnız onaydan önceki pencerede teklifi var — olası teklif, teklifli "
                    "sayılmaz; tasarrufa yalnız peş peşe alım kuralıyla girer"),
    "other_currency": "aday teklifler başka para biriminde, TL'ye çevrilemedi",
    "quote_rate_missing": (f"aday teklifler başka para biriminde ve teklif kuru yok (±{M.TEKLIF_KUR_GUN} gün içinde aynı "
                           "firmada o para biriminde sipariş yok ya da kalemin kuru yok) — kıyaslanmadı"),
    "unit_mismatch": "aday tekliflerin ölçü birimi kalemle farklı ya da bilinmiyor",
    "unit_unknown": "kalemin ölçü birimi bilinmiyor — teklifle kıyaslanmaz",
    "no_price_or_qty": "kalemin birim fiyatı ya da miktarı yok/≤0",
    "scale_suspect": "kalemin TÜM aday teklifleri birim fiyattan 10×'tan fazla farklı (olası fiyat birimi farkı)",
}


# ─── TEKLİF ANALİZİ EVRAK TİPİ KAPSAMI (Tur 45-E, karar 2026-10-08: "sadece PO001 evrakları için teklif analizi") ──────
# Sipariş ↔ teklif kıyaslayan TÜM analizler yalnız bu sipariş tiplerindeki (purchase_orders.order_type) kalemlerle yapılır.
# Liste Ayarlar'dan (settings `teklif_analizi_evrak_tipleri`, JSON kod listesi); anahtar yoksa varsayılan, `[]` = tüm
# tipler (eski davranış). Süzgeçteki evrak_tipi seçimi bununla KESİŞİR (po_filter VE bu koşul). Dışarıda kalan kalem
# SAYILIR ("kapsam dışı evrak tipi: N kalem"); kapsamda hiç kalem kalmadıysa sonuç "veri yok" — 0 değil.
TEKLIF_EVRAK_AYARI = "teklif_analizi_evrak_tipleri"
TEKLIF_EVRAK_VARSAYILAN = ("PO001",)        # yalnız VARSAYILAN değer; iş kuralı ayardan okunur


def _evrak_kodu(v) -> str:
    return str(v).strip(BOSLUK).upper()      # SQL ile AYNI küme: UPPER(TRIM(order_type, BOSLUK)) — sekme/NBSP dahil (45-E2 S4)


_EVRAK_DOLU_SQL = f"NULLIF(TRIM(COALESCE(order_type, ''), {_BOSLUK_SQL}), '') IS NOT NULL"
SIPARIS_TIPI_YOK = "Sipariş tipi sütunu yüklenmemiş — teklif analizi için gerekli"


class _EvrakKodlari(list):
    """Kod listesi + `sutun_yok`: siparişler var ama HİÇBİRİNDE sipariş tipi yok (sütun yüklenmemiş, 45-E2 S5)."""
    sutun_yok = False


def teklif_evrak_tipleri(conn) -> Optional[list]:
    """Teklif analizine giren sipariş tipi kodları (büyük harf, sıralı); None = kısıt yok (ayar `[]`). Ayar JSON liste
    ya da virgülle ayrılmış metin olabilir; anahtar yoksa/boşsa varsayılan."""
    row = conn.execute("SELECT value FROM settings WHERE key=?", (TEKLIF_EVRAK_AYARI,)).fetchone()
    ham = row[0] if row is not None else None
    if ham is None or str(ham).strip() == "":
        kodlar = list(TEKLIF_EVRAK_VARSAYILAN)
    else:
        try:
            v = json.loads(ham)
        except (TypeError, ValueError):
            v = str(ham).split(",")
        if isinstance(v, str):
            v = v.split(",")
        if not isinstance(v, list):
            v = list(TEKLIF_EVRAK_VARSAYILAN)
        kodlar = [x for x in v if x is not None]
    kodlar = _EvrakKodlari(sorted({_evrak_kodu(x) for x in kodlar if _evrak_kodu(x)}))
    if not kodlar:
        return None
    kodlar.sutun_yok = (conn.execute("SELECT 1 FROM purchase_orders LIMIT 1").fetchone() is not None
                        and conn.execute(f"SELECT 1 FROM purchase_orders WHERE {_EVRAK_DOLU_SQL} LIMIT 1").fetchone() is None)
    return kodlar


def teklif_evrak_kurali(kodlar) -> Optional[str]:
    if not kodlar:
        return None
    return f"teklif analizi yalnız {', '.join(kodlar)} evrak tipinde (Ayarlar)"


def teklif_evrak_veri_yok(kodlar) -> str:
    if getattr(kodlar, "sutun_yok", False):      # evrensel sütun ilkesi: kural değil EKSİK SÜTUN söylenir
        return SIPARIS_TIPI_YOK
    return f"veri yok — teklif analizi yalnız {', '.join(kodlar)} evraklarında (Ayarlar)"


def teklif_evrak_sql(kodlar, po: str = "po") -> tuple:
    """(" AND …", parametreler) — kodlar None ise koşul yok. Kod karşılaştırması boşluk kırpılmış, büyük harf."""
    if not kodlar:
        return "", []
    return (f" AND UPPER(TRIM(COALESCE({po}.order_type, ''), {_BOSLUK_SQL})) IN ({','.join('?' * len(kodlar))})", list(kodlar))


def teklif_evrak_icinde(kodlar, order_type) -> bool:
    return not kodlar or (order_type is not None and _evrak_kodu(order_type) in kodlar)


def teklif_evrak_disi_siparisler(conn, kodlar) -> frozenset:
    """Kapsam dışı evrak tipindeki sipariş kimlikleri (kısıt yoksa boş) — Python tarafında kalem süzen analizler için
    (uyum teklif sınıfı, ürün teklif alma oranı, kalem içgörüsü, ürün teklif geçmişi). Firma yetkisi gölge görünümden."""
    if not kodlar:
        return frozenset()
    ef, ep = teklif_evrak_sql(kodlar)
    return frozenset(r[0] for r in conn.execute(f"SELECT po.id FROM purchase_orders po WHERE NOT (1=1 {ef})", ep))


def teklif_evrak_ozeti(kodlar, dislanan: int, kapsamda: int) -> Optional[dict]:
    """Yanıt dayanağına giren kapsam bloğu (kısıt yoksa None): kural, dışarıda kalan kalem, veri yok metni."""
    if not kodlar:
        return None
    return {"evrak_tipleri": list(kodlar), "settings_key": TEKLIF_EVRAK_AYARI, "kural": teklif_evrak_kurali(kodlar),
            "kapsam_disi_kalem": dislanan, "not": f"kapsam dışı evrak tipi: {dislanan} kalem",
            "veri_yok": teklif_evrak_veri_yok(kodlar) if (kapsamda == 0 and dislanan > 0) else None}


@lru_cache(maxsize=65536, typed=True)   # saf: date değişmez; T17D hız (teklif tarihi kalem başına yeniden okunuyordu)
def _tarih(v) -> Optional[date]:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def _olcek_suphesi(birim_fiyat, teklif_fiyati) -> bool:
    """10× kıyası TEK yerde (icgoru._supheli; icgoru bu modülü içe aktardığı için geç içe aktarma)."""
    from app.services.analytics import icgoru as I
    return I._supheli(teklif_fiyati, birim_fiyat)


def anahtar(v) -> Optional[str]:
    """Ürün kodu / teklif ürün anahtarı karşılaştırması — içe aktarmayla AYNI kural (T13A, `kimlik.numara_anahtari`:
    boşluklar yok sayılır, Türkçe-doğru büyük harf, "123.0" → "123", yalnız rakamsa baştaki sıfır yok sayılır).
    Ürün kodunun saklı anahtar sütunu YOK (T13K §6 yalnız numaralar) → ürün kodu burada hesaplanır; numara bağları
    (talep no) saklı anahtar sütunundan okunur (`teklif_talep_anahtar_sql`)."""
    return numara_anahtari(v)


# ─── TEK teklif bağı / teklifsiz tanımı (Tur 5 E2b KAPI kararı 1) ─────────────────────────────────
# Tasarruf bulucu, sipariş/firma içgörüsü (icgoru.py) ve Süreç ve uyum bantları (uyum.py) "teklif alındı mı"
# sorusunu YALNIZ bu kuralla cevaplar. Ürün eşleşmesi (aynı firma, teklif ürün anahtarı = sipariş ürün kodu ya da
# aynı product_id; belirsiz anahtar bağlanmaz) çağıranın teklif dizinindedir; aday seçimi burada.
TEKLIFSIZ_NEDENLER = ("no_quote_for_product", "no_quote_in_window")     # teklif bağı YOK → teklifsiz
BAGLANAMAZ_NEDENLER = ("no_product", "ambiguous_product")              # bağ sınanamadı → ne teklifli ne teklifsiz
# Denetim denk-siparis-kimlik B2 (KAPI 2026-10-04): pencere eşleşmesi (talep bağı yok, aynı ürünün pencerede HERHANGİ bir
# teklifi — tedarikçi fark etmez) "teklifli" DEĞİLDİR; ayrı durum "olası teklif". Teklifli = yalnız dahili talep bağı.
OLASI_NEDENLER = ("window_only",)                                      # yalnız pencere → olası teklif (ne teklifli ne teklifsiz)
OLASI_TEKLIF_ADI = "olası teklif"
TEKLIF_BAGI_KURALI = ("teklif bağı: aynı firma + aynı ürün (teklif ürün anahtarı = sipariş ürün kodu, boşluk / "
                      "büyük-küçük harf / baştaki sıfır farkı yok sayılır; ya da aynı ürün kimliği) + aynı dahili "
                      "talep no = teklifli. Talep bağı yoksa onaydan önceki pencerede (Ayarlar: "
                      "analiz_tasarruf_pencere_gun) aynı ürünün teklifi 'olası teklif' sayılır — teklifli DEĞİL, "
                      "tasarrufa girmez. Ürünü olmayan ya da belirsiz eşleşen kalem 'bağlanamadı' sayılır (teklifsiz "
                      "DEĞİL)")


# T16B (KAPI, karar 2026-09-29): "Satınalma / Satınalma dışı" ayrımı kalktı — teklif↔sipariş bağı TÜM siparişlere
# aynı kuralla kurulur (eski T11B "yalnız SA" koşulu yok). Sipariş ayrımı gerekiyorsa Sipariş Tipi (`order_type`) ile.
# Tek kaynak: teklif bağlayan her sorgu bağ sütununu bu yardımcılardan okur.
# T37D (karar 2026-10-03, şema onaylı): bağ KALEM düzeyinde — Canias bir siparişte kalem başına farklı "Dahili
# Sipariş No" verebilir; başlık (`purchase_orders.internal_req_*`) tek değer tuttuğu
# için diğer kalemlerin teklif grubu kopuk görünüyordu. Kural:
#   kalemin `internal_req_no` sütunu NULL DEĞİLSE kalemin kendi değeri (boş metin = dosyada boş → bağ YOK);
#   NULL ise (göç öncesi yükleme / sütun eşlenmemiş / ham SQL) siparişin başlık değeri — bugünkü davranış birebir.
# Başlık `purchase_orders.internal_req_no/_key` geriye uyum ve sipariş KİMLİĞİ (match_key=internal_req_no) için kalır;
# anlamı: kalemlerin en sık dolu dahili no'su (T24A başlık birleştirme). Teklif bağı onu doğrudan OKUMAZ.


def teklif_talep_no_sql(alias: str = "po", kalem: str = "oi") -> str:
    """Teklif bağında kullanılan dahili talep no (kalemin kendi değeri; yoksa siparişinki — T37D)."""
    return (f"(CASE WHEN {kalem}.internal_req_no IS NOT NULL THEN {kalem}.internal_req_no "
            f"ELSE {alias}.internal_req_no END)")


def teklif_talep_anahtar_sql(alias: str = "po", kalem: str = "oi") -> str:
    """Teklif bağında kullanılan talep no ANAHTARI (T15A saklı sütun; T37D kalem düzeyi, koşul `teklif_talep_no_sql`
    ile AYNI — ham sütun belirler, böylece no ile anahtar asla farklı kaynaktan gelmez)."""
    return (f"(CASE WHEN {kalem}.internal_req_no IS NOT NULL THEN {kalem}.internal_req_key "
            f"ELSE {alias}.internal_req_key END)")


def siparis_teklif_bagi_sql(q: str = "q", po: str = "po") -> str:
    """Sipariş DÜZEYİ bağ koşulu: siparişin HERHANGİ bir kalemi teklifin talep anahtarını taşıyor; kalemsiz siparişte
    (yalnız başlık) başlık değeri — kalem kuralının düşüşüyle aynı. Firma koşulu (`q.company_id = po.company_id`)
    çağıranındır — talep no firmaya özgüdür (Tur 6; firma kalkınca yanlış bağ +41)."""
    return (f"(EXISTS (SELECT 1 FROM order_items _tk WHERE _tk.order_id = {po}.id "
            f"AND {teklif_talep_anahtar_sql(po, '_tk')} = {q}.internal_req_key) "
            f"OR ({po}.internal_req_key = {q}.internal_req_key "
            f"AND NOT EXISTS (SELECT 1 FROM order_items _tk WHERE _tk.order_id = {po}.id)))")


def kalem_bag_notu(conn, flt: str = "", fp=()) -> dict:
    """T37D yönetici notu (sessiz bozulma yok): kendi dahili no'su olmayan (NULL) ama siparişinde dahili no bulunan
    kalem sayısı — canlı sayım; dökümü yeniden yükleyince 0'a iner. Gölge görünüm (firma yetkisi) üzerinden okur.
    T37I: `flt`/`fp` = çağıranın süzgeç kapsamı (po_filter `po` + kalem süzgeci `oi`; `AND …` biçiminde) — not,
    ekranın hesapladığı kalemlerden fazlasını saymaz (pano yalan söylemez)."""
    n = conn.execute("SELECT COUNT(*) FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                     f"WHERE oi.internal_req_no IS NULL AND po.internal_req_key IS NOT NULL {flt}",
                     list(fp)).fetchone()[0]
    return {"siparis_degerine_dusen_kalem": n, "not": KALEM_BAG_NOTU if n else None}


def teklif_bagi(cands, req_key, donem_tarihi, pencere):
    """Kalemin ürününe bağlanan teklifler (`cands`) içinden aday seti → (seçilen, yol).
    Aynı dahili talep no'lu aday varsa YALNIZ onlar ('talep'); yoksa dönem tarihinden (sipariş tarihi, yoksa
    onay tarihi) önceki `pencere` gün içindeki adaylar ('pencere'); dönem tarihi yoksa ya da pencerede teklif yoksa seçilen boştur.
    `req_key` ve adayların `internal_req_key`i SAKLI anahtar (T13K sütunu; "00123" = "123") — burada hesap yok."""
    talep = [q for q in cands if req_key and q["internal_req_key"] == req_key]
    if talep:
        return talep, "talep"
    son = _tarih(donem_tarihi)
    if not son:
        return [], "pencere"
    bas = son - timedelta(days=int(pencere))
    return [q for q in cands if _tarih(q["quote_date"]) and bas <= _tarih(q["quote_date"]) <= son], "pencere"


# ─── Tur 42 L1 (karar 2026-10-07): ÖNCEKİ TEKLİF REFERANSI + "ek sipariş olası" ──────────────────────────────────────
# Fazla gelen ürünün kabulü için ek sipariş açılır, talebinde teklif yoktur; aynı kaleme kısa süre önce teklif alınmıştır.
# Kural (TEK yer — `onceki_teklif_seti`; teklif_bagi_nedeni bunu talep/pencereden ÖNCE sorar):
#   kalemin talebinde (dahili talep anahtarı + ürün + ölçü birimi + para birimi) teklif YOKSA → aynı ürün + birim + para
#   birimindeki tekliflerden dönem tarihinden önceki `onceki_teklif_gun` (Ayarlar, varsayılan 30) gün içinde (iki uç dahil)
#   EN YENİ teklifin (tarih, sonra kimlik) talebinin teklif seti. Teklifin talep anahtarı yoksa o tarihteki aynı RFQ'nun
#   (RFQ no yoksa aynı gün, talepsiz) teklifleri — talepler birleştirilmez.
#   Set "önceki" yoluyla tasarruf / diğer teklif ortalaması / vade hesabına GİRER; teklifli (talep bağı) SAYILMAZ:
#   Süreç ve uyum / içgörü teklif sınıfı değişmez (teklif_durumu: olası). Pencere (olası teklif) bundan SONRA çalışır.
#   Aynı tedarikçi önceki talepten de sipariş almışsa (iptal dışı kalem, kalem düzeyi talep no) → "ek sipariş olası".
ONCEKI_TEKLIF_ADI = "Önceki teklif"
ONCEKI_TEKLIF_KURALI = ("önceki teklif referansı: kalemin talebinde aynı ürün + ölçü birimi + para biriminde teklif yoksa, "
                        "dönem tarihinden önceki N gün (Ayarlar: onceki_teklif_gun) içindeki EN YENİ talebin teklif seti "
                        "(talep no yoksa aynı RFQ / aynı gün) referans alınır; tasarruf, diğer teklif ortalaması ve vadeye "
                        "girer, talep bağından ayrı sayılır. Aynı tedarikçi o talepten de sipariş almışsa 'ek sipariş olası'")
EK_SIPARIS_ADI = "Ek sipariş olası"
# Tur 81 (karar 2026-11-05): PEŞ PEŞE ALIM REFERANSI. Kalemin normal akışı (talep bağı, önceki teklif) kıyas üretmediyse ve
# kalem peş peşe alımsa (onceki_durum._pes_pese) tasarruf o önceki siparişin teklif setinden hesaplanır: fiyat o rekabetin
# sonucudur. Set seçimi onceki_durum.pes_pese_seti; hesap aşağıdaki TEK yoldan (aday_degerlendir, kazanan, diğer teklif).
# TEK karar `TeklifBaglayici.pes_pese`: tasarruf hesabı, teklif sınıfı (`sinif_bagi`, `yol='pes_pese'`, sınıf "olasi": talep
# bağı sayılmaz, teklifsiz de sayılmaz), kalem/sipariş içgörüsü ve ürün teklif geçmişi aynı cevabı okur. Kendi talebinde
# teklifi olan kalemin talep bağı yerinde kalır (sınıf "teklifli"), hesabı peş peşe setinden gelir.
PES_PESE_ADI = "Peş peşe alım"
PES_PESE_KURALI = ("peş peşe alım referansı: kıyası çıkmayan ve kendi talebinde çok tedarikçili teklif seti olmayan kalemde, "
                   "aynı ürün + firma + tedarikçi + birim + para biriminde fiyatı ±%0,5 önceki sipariş (Ayarlar: "
                   "analiz_tasarruf_pencere_gun penceresinde, iptal dışı) varsa o siparişin talep teklif seti; o talepte uyan "
                   "teklif yoksa o sipariş tarihine kadar pencere içindeki en yeni uygun set referans alınır. Setin tarihi "
                   "pencere içinde olmalı, kalemden sonra olamaz. Kalemin tedarikçisi sette teklif vermiş olmalı ve birim, para "
                   "birimi, 10× süzgecinden sonra en az bir başka tedarikçinin teklifi kalmalı. Tasarrufa girer, talep "
                   "bağından ayrı sayılır")
PES_PESE_ARANMAZ = ("no_product", "ambiguous_product")     # ürün kesin değil: önceki alım da kesin bağlanamaz


def onceki_teklif_seti(cands, req_key, donem_tarihi, gun, uyar) -> list:
    """TEK önceki teklif kuralı (yukarıdaki blok). `cands` = kalemin ürününe bağlanan teklifler (aynı firma); `uyar(q)` =
    teklif kalemle aynı ölçü birimi + para biriminde mi (çağıranın TEK birim kuralı). Talepte uyan teklif varsa,
    dönem tarihi yoksa ya da pencerede uyan teklif yoksa [] (kural çalışmaz)."""
    son = _tarih(donem_tarihi)
    if not son or gun is None:
        return []
    uyan = [q for q in cands if uyar(q)]
    if req_key and any(q["internal_req_key"] == req_key for q in uyan):
        return []
    bas = son - timedelta(days=int(gun))
    once = [q for q in uyan if _tarih(q["quote_date"]) and bas <= _tarih(q["quote_date"]) <= son]
    if not once:
        return []
    en = max(once, key=lambda q: (_tarih(q["quote_date"]), q["id"]))
    if en["internal_req_key"]:
        return [q for q in once if q["internal_req_key"] == en["internal_req_key"]]
    rfq = (en.get("rfq_no") or "").strip()
    return [q for q in once if not q["internal_req_key"] and (
        (q.get("rfq_no") or "").strip() == rfq if rfq else
        (not (q.get("rfq_no") or "").strip() and _tarih(q["quote_date"]) == _tarih(en["quote_date"])))]


def onceki_bilgisi(secilen, donem_tarihi) -> dict:
    """Önceki teklif setinin satır bilgisi: teklif tarihi (setin en yenisi), talep no, kaç gün önce."""
    t = max(_tarih(q["quote_date"]) for q in secilen)
    talep = next((q.get("internal_req_no") for q in secilen if q.get("internal_req_no")), None)
    return {"tarih": t.isoformat(), "talep_no": talep, "talep_key": secilen[0]["internal_req_key"],
            "rfq_no": None if talep else next((q.get("rfq_no") for q in secilen if q.get("rfq_no")), None),
            "gun": (_tarih(donem_tarihi) - t).days}


def onceki_notu(o: dict) -> str:
    """Satır notu: "Önceki teklif: GG.AA.YYYY, talep X — N gün önce"."""
    y, a, g = o["tarih"].split("-")
    kim = f"talep {o['talep_no']}" if o.get("talep_no") else (f"RFQ {o['rfq_no']}" if o.get("rfq_no") else "talep no yok")
    return f"{ONCEKI_TEKLIF_ADI}: {g}.{a}.{y}, {kim} — {o['gun']} gün önce"


def teklif_bagi_nedeni(cands, req_key, donem_tarihi, pencere, onceki=None) -> tuple:
    """TEK teklif bağı kararı (tasarruf bulucu + içgörü `_Teklifler.bag` + uyum aynı yerden) → (neden, seçilen, yol).
    neden None = teklifli (talep bağı) · 'window_only' = yalnız pencere → olası teklif · 'no_quote_in_window' = teklifsiz.
    `onceki` = (gün, uyar) verilirse önceki teklif kuralı talep/pencereden ÖNCE sorulur → (None, set, 'onceki')
    (Tur 42 L1; çağıran yalnız tasarruf hesabı — teklif sınıfı için teklif_durumu(neden, yol) 'olasi' der)."""
    if onceki is not None:
        o = onceki_teklif_seti(cands, req_key, donem_tarihi, *onceki)
        if o:
            return None, o, "onceki"
    secilen, yol = teklif_bagi(cands, req_key, donem_tarihi, pencere)
    if not secilen:
        return "no_quote_in_window", [], yol
    return (None if yol == "talep" else "window_only"), secilen, yol


def teklif_durumu(neden, yol=None) -> str:
    """Bağ nedeni (None = bağlı) → 'teklifli' | 'olasi' | 'teklifsiz' | 'baglanamaz'. Para birimi/birim/ölçek gibi SONRAKİ
    fiyat kıyası nedenleri teklifin VAR olduğunu değiştirmez → 'teklifli'. Pencere eşleşmesi → 'olasi' (B2).
    Önceki teklif (`yol='onceki'`, Tur 42 L1) ve peş peşe alım (`yol='pes_pese'`, Tur 81) yolu talep bağı değildir → 'olasi'
    (teklifli = yalnız talep bağı)."""
    if yol in ("onceki", "pes_pese"):
        return "olasi"
    if neden in TEKLIFSIZ_NEDENLER:
        return "teklifsiz"
    if neden in BAGLANAMAZ_NEDENLER:
        return "baglanamaz"
    if neden in OLASI_NEDENLER:
        return "olasi"
    return "teklifli"


def tasarruf(conn, year: Optional[int] = None, company_id: Optional[int] = None,
             currency: Optional[str] = None, product_id: Optional[int] = None, aralik=None) -> dict:
    """Önbellekli (T17D hız): Özet, Ürünler, Teklifler (özet + bulucu), Bulgular aynı hesabı istek başına yeniden
    yapıyordu. Anahtar: veri sürümü + yetki + süzgeç + para birimi/ürün; sonuç kopya döner.
    `aralik` (Tur 39 U2, Ürünler tarih aralığı): (bas, bit) — yıl yerine dönem aralığı (filters.po_filter); anahtarda."""
    from app.services.analytics import icgoru as I
    ek = (currency, product_id) if aralik is None else (currency, product_id, ("aralik",) + tuple(aralik))
    return I.onbellekli("tasarruf", I.suzgec_anahtari(year, company_id, *ek),
                        lambda: _tasarruf_hesapla(conn, year, company_id, currency, product_id, aralik))


def _tasarruf_hesapla(conn, year, company_id, currency, product_id, aralik=None) -> dict:
    pencere = M.ayar(conn, "analiz_tasarruf_pencere_gun")
    onceki_gun = M.ayar(conn, "onceki_teklif_gun")         # Tur 42 L1: önceki teklif referansı penceresi (gün)
    kd = kapsam_disi_durumu("teklif")
    if kd is not None:   # sütun kuralı teklifleri gizliyor: "tasarruf yok / 0" iddia edilmez (Tur 5 F B1/B2)
        return {"rows": [], "items": [], "totals_by_currency": None, "toplam_try": None, "kapsam_disi": kd,
                "basis": {"kapsam_disi": kd, "tanim": kd["neden"], "window_days": pencere, "quotes_in_scope": None}}
    flt, fp = po_filter(year, company_id, aralik=aralik)
    # Tur 37-F (37-B sınıfı): kalem düzeyi süzgeç (kategori, birim, teslim/fatura durumu) yalnız EŞLEŞEN kalemleri alır;
    # po_filter onu sipariş seçimine çevirir (siparişin TÜM kalemleri) — kalem hesabında kalem koşulu eklenir
    kf, kp = kalem_suzgec_sql()
    flt, fp = flt + kf, list(fp) + kp
    # Tur 45-E: teklif analizi yalnız Ayarlar'daki evrak tiplerinde — süzgeçle KESİŞİR; dışarıda kalan kalem sayılır
    evrak = teklif_evrak_tipleri(conn)
    ef, ep = teklif_evrak_sql(evrak)
    evrak_disi = conn.execute(f"SELECT COUNT(*) FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                              f"WHERE {M.IPTAL_DISI} {flt} AND NOT (1=1 {ef})", list(fp) + ep).fetchone()[0] if evrak else 0
    flt, fp = flt + ef, list(fp) + ep
    # Tur 63-F (Mesaj 41 G): kalıcı hariç tutma kuralı — ürün/kalem tasarruf hesabına girmeden süzülür (veri değişmez);
    # kural yoksa sorgu metni birebir eski. Kaç kalemin kural gereği çıktığı basis.kalici_kural'da (kapsam satırı).
    from app.services import haric_tutma as HT
    kurallar = HT.etkin_kurallar(conn)
    kural_kapsam = None
    if kurallar:
        # kural başına kaç kalem — AYNI kalem kapsamlı süzgeçle (flt yukarıda kalem_suzgec_sql taşır), tek sorgu
        kos = [HT._kosul(k["duzey"], [k["hedef_id"]], k["firma_id"]) for k in kurallar]
        secim = ", ".join(f"COALESCE(SUM(CASE WHEN {s} THEN 1 ELSE 0 END), 0)" for s, _ in kos)
        say = conn.execute(f"SELECT {secim} FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                           f"WHERE {M.IPTAL_DISI} {flt}", [p for _, ps in kos for p in ps] + list(fp)).fetchone()
        kf2, kp2 = HT.disla_sql(HT.kural_kosullari(kurallar))
        flt, fp = flt + kf2, list(fp) + kp2
        kural_kapsam = {k["id"]: int(n) for k, n in zip(kurallar, say)}
    not_kapsam = (flt, list(fp))          # T37I: kalem bağ notu aynı kalem kapsamını sayar
    items = [dict(r) for r in conn.execute(f"""
        SELECT oi.id AS item_id, po.id AS order_id, po.order_no, po.company_id, po.supplier_id,
               s.name AS supplier_name, s.vkn AS supplier_vkn, po.approval_date, po.donem_tarihi,
               {teklif_talep_no_sql()} AS internal_req_no,
               {teklif_talep_anahtar_sql()} AS internal_req_key,
               {M.para_birimi_sql()} AS currency, oi.product_id, p.code AS product_code, p.name AS product_name,
               oi.quantity, oi.unit, oi.unit_price, {M.spend_sql("1.0")} AS kur
        FROM order_items oi
        JOIN purchase_orders po ON po.id = oi.order_id
        LEFT JOIN products p ON p.id = oi.product_id
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        WHERE {M.IPTAL_DISI} {flt}
    """, fp)]
    firmalar = sorted({i["company_id"] for i in items if i["company_id"] is not None})
    quotes = []
    if firmalar:
        # Yalnız kalemlerin firmalarındaki teklifler (teklif firması = sipariş firması); firma yetkisi ayrıca
        # gölge görünümle (quotes) uygulanır
        qf, qp = po_filter(None, None, alias="q")
        quotes = [dict(r) for r in conn.execute(f"""
            SELECT q.id, q.company_id, q.internal_req_no, q.internal_req_key, q.product_id, q.supplier_id,
                   q.rfq_no, s.name AS supplier_name, s.vkn AS supplier_vkn,
                   COALESCE(NULLIF(TRIM(qp.code), ''), qp.name) AS qkey, q.price, q.unit, q.currency, q.exchange_rate, q.quote_date,
                   q.yukleme_tipi, q.odeme_kosulu, q.teslim_gunu, q.gecerlilik_tarihi
            FROM quotes q
            LEFT JOIN products qp ON qp.id = q.product_id
            LEFT JOIN suppliers s ON s.id = q.supplier_id
            WHERE q.company_id IN (SELECT value FROM json_each(?)) {qf}
        """, [json.dumps(firmalar)] + qp)]

    # Sipariş ürün kodu haritası FİRMA BAŞINA: (firma, normalleşmiş kod) → o firmanın sipariş ettiği ürünler
    # (yıl süzgeci yok; firma süzgeci + yetki var). Böylece yönetici company_id=A ile A izleyicisi aynı
    # belirsizlik kararını görür; başka firmanın ürünü bir anahtarı belirsizleştirmez.
    kod_haritasi = defaultdict(set)
    siparis_urunleri = set()
    ff, fparams = po_filter(None, company_id)
    for r in conn.execute(f"""
        SELECT DISTINCT po.company_id AS cid, p.id AS pid, p.code AS code
        FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id JOIN products p ON p.id = oi.product_id
        WHERE 1=1 {ff}
    """, fparams):
        siparis_urunleri.add((r["cid"], r["pid"]))
        k = anahtar(r["code"])
        if k:
            kod_haritasi[(r["cid"], k)].add(r["pid"])

    # Teklif → sipariş ürünü (ya da belirsiz)
    by_pid = defaultdict(list)          # (firma, ürün) → teklifler
    amb_keys = set()                    # belirsiz normalleşmiş anahtarlar (teklifi olan)
    amb_quotes = 0
    for q in quotes:
        if (q["company_id"], q["product_id"]) in siparis_urunleri:
            by_pid[(q["company_id"], q["product_id"])].append(q)
            continue
        k = anahtar(q["qkey"])
        adaylar = kod_haritasi.get((q["company_id"], k), set()) if k else set()
        if len(adaylar) == 1:
            by_pid[(q["company_id"], next(iter(adaylar)))].append(q)
        elif len(adaylar) > 1:
            amb_keys.add((q["company_id"], k))
            amb_quotes += 1

    sayac = {k: 0 for k in NEDENLER}
    olcek_teklif = 0
    yontem = {"talep": 0, "pencere": 0, "onceki": 0}
    already = 0
    urunler = {}
    kalemler = []
    kalem_nedeni = {}
    es = M.birim_eslemesi(conn)             # Tur 42: TEK birim kuralı (eş birimler kanonik birime)
    # Tur 43 T1: TEK TEKLİF YOLU — bağ (önceki teklif → talep → pencere), aday süzgeci ve kazanan (kimlik → VKN → fiyat
    # parmak izi → ad → teklif vermemiş) TeklifBaglayici'da; içgörü, fiyat geçmişi ve ürün teklif geçmişi AYNI sınıfı
    # kullanır. Parmak izinin kalem kümesi siparişin iptal dışı TÜM kalemleri (kalem/alan süzgecinden bağımsız — M42).
    bl = TeklifBaglayici(by_pid, amb_keys, pencere, onceki_gun, es).baglan(conn)
    bl.yukle(conn, {i["order_id"] for i in items})
    bag = bl.bag
    ek_harita = _ek_siparis_haritasi(conn, firmalar)
    kalem_onceki = {}
    pes_sayi = 0
    rakipsiz = 0                         # Tur 81-B: aday teklifleri yalnız kendi tedarikçisinden olan kalem

    for it in items:
        if product_id and it["product_id"] != product_id:
            continue
        if currency and it["currency"] != M.para_birimi(currency):
            continue
        neden = None
        if it["product_id"] is None:
            neden = "no_product"
        elif (it["company_id"], anahtar(it["product_code"])) in amb_keys:
            neden = "ambiguous_product"
        cands = by_pid.get((it["company_id"], it["product_id"]), []) if neden is None else []
        if neden is None and not cands:
            neden = "no_quote_for_product"
        secilen, yol, hesap = [], None, None
        if neden is None:
            neden, secilen, yol = bag(it)
            if yol == "onceki":
                kalem_onceki[it["item_id"]] = onceki_kaydi(it, secilen, ek_harita)
        if neden is None:
            neden, hesap, n_olcek = bl.kiyasla(it, secilen, yol)
            olcek_teklif += n_olcek
        pes_kaydi = None
        # Tur 81: normal akış kıyas ürettiyse buraya hiç girilmez (kalem birebir eski); talep bağı sayımı değişmez
        if hesap is None or hesap["diger"]["diger_fiyat"] is None:
            pes = bl.pes_pese(it)
            if pes:
                hesap, pes_kaydi = pes["hesap"], pes["kayit"]
                olcek_teklif += pes["olcek"]
                kalem_onceki.pop(it["item_id"], None)     # hesapta kullanılmayan önceki set sayılmaz, Not'a yazılmaz
                neden, yol = None, "pes_pese"
        if neden is not None:
            sayac[neden] += 1
            kalem_nedeni[it["item_id"]] = neden          # Tur 41 A: dönem özeti kalem başına bağ durumu (olası/teklifsiz)
            continue
        if pes_kaydi:
            pes_sayi += 1
        else:
            yontem[yol] += 1
        ayni, secq = hesap["ayni"], hesap["secq"]
        # Tur 81-B (karar): en ucuz yalnız RAKİPLERDEN; tedarikçinin kendi başka teklifi fırsat doğurmaz. candidate_quotes,
        # mean/median tüm adaylardan (gerçek teklif verisi). Rakip yoksa kıyas yok: saving ve min_quote_* None (0 yazılmaz).
        # Kimlik/VKN ile kazanan yoksa olası kazanan (ad benzerliği, %1 fiyat) da rakip değildir (kazanan_rakipleri: TEK kural).
        enucuz = min(kazanan_rakipleri(ayni, it, hesap["kazanan"]), key=lambda q: (q["price"], q["id"]), default=None)
        e_q = enucuz or {}
        actual = it["unit_price"] * it["quantity"]
        cheapest = enucuz["price"] * it["quantity"] if enucuz else None
        saving = max(0.0, actual - cheapest) if enucuz else None       # rakipsiz: fırsat hesaplanmadı, 0 yazılmaz
        if enucuz:
            already += actual <= cheapest
        else:
            rakipsiz += 1
        kalem = {**{k: it[k] for k in ("item_id", "order_id", "order_no", "approval_date", "supplier_id",
                                        "supplier_name", "product_id", "product_code", "product_name", "currency",
                                        "quantity", "unit", "unit_price", "kur")},
                 "link": yol, "onceki": kalem_onceki.get(it["item_id"]), "pes_pese": pes_kaydi,
                 "candidate_quotes": len(ayni), "min_quote_price": e_q.get("price"),
                 "min_quote_id": e_q.get("id"), "min_quote_supplier_id": e_q.get("supplier_id"),
                 "min_quote_supplier_name": e_q.get("supplier_name"), "min_quote_date": e_q.get("quote_date"),
                 # Tur 7 M10 gerçekleşen tasarruf tabanı: aynı aday (aynı para birimi/birim, 10× dışı) tekliflerin ortalaması
                 "mean_quote_price": sum(q["price"] for q in ayni) / len(ayni),
                 # RF: tasarım tanımı (m26 kategori paneli / göstergeler) "medyan teklif − seçilen teklif" — gerçekleşen
                 # tasarruf tabanı medyan (ortalama tek pahalı teklifle şişip "sağlanan"ı abartıyordu)
                 "median_quote_price": statistics.median(q["price"] for q in ayni),
                 "actual_amount": round(actual, 2), "cheapest_amount": round(cheapest, 2) if enucuz else None,
                 "saving": round(saving, 2) if enucuz else None,
                 "min_quote_ticari": _ticari(enucuz), "secilen_quote_id": secq["id"] if secq else None,
                 "secilen_ticari": _ticari(secq),
                 # Tur 91-B: en ucuz rakip başka para biriminden TL karşılığıyla çevrildiyse orijinali + kur notu (ek)
                 "min_quote_ham_fiyat": e_q.get("ham_fiyat"), "min_quote_ham_pb": e_q.get("ham_pb"),
                 "min_quote_kur_notu": M.teklif_kur_metni(e_q),
                 "tl_cevrili_aday": sum(1 for q in ayni if q.get("ham_pb")), **hesap["diger"]}
        kalemler.append(kalem)
        u = urunler.setdefault((it["currency"], it["product_id"]), {
            "product_id": it["product_id"], "product_code": it["product_code"], "product_name": it["product_name"],
            "currency": it["currency"], "items": 0, "orders": set(), "quantity": 0.0, "actual_amount": 0.0,
            "cheapest_amount": 0.0, "saving": None, "items_with_saving": 0, "min_quote_price": None})
        u["items"] += 1
        u["orders"].add(it["order_id"])
        # Tur 41 B: miktar BİRİM BAZINDA (5 KG + 3 AD toplanmaz); tek birimde toplam, değilse null + neden (aşağıda)
        mb = u.setdefault("quantity_by_unit", {})
        mb[M.birim(it["unit"], es)] = mb.get(M.birim(it["unit"], es), 0.0) + it["quantity"]
        u["actual_amount"] += actual
        u["cheapest_amount"] += cheapest if enucuz else actual     # rakipsiz kalem toplamda kendi tutarıyla: alternatif yok
        if enucuz:                 # rakipsiz kalem toplama girmez; hepsi rakipsizse ürün satırı None kalır (0 değil)
            u["saving"] = (u["saving"] or 0.0) + saving
            u["items_with_saving"] += saving > 0
        u["min_quote_price"] = min((x for x in (u["min_quote_price"], e_q.get("price")) if x is not None), default=None)

    toplam = {}
    for u in urunler.values():
        u["orders"] = len(u["orders"])
        mb = u.pop("quantity_by_unit")
        tek = len(mb) == 1 and "" not in mb
        u["quantity"] = round(next(iter(mb.values())), 6) if tek else None
        u["unit"] = next(iter(mb)) if tek else None
        u["quantity_reason"] = None if tek else ("birim_yok" if "" in mb else "birim_karisik")
        u["quantity_by_unit"] = {(k or None): round(v, 6) for k, v in sorted(mb.items())} if not tek else None
        for k in ("actual_amount", "cheapest_amount"):
            u[k] = round(u[k], 2)
        if u["saving"] is not None:
            u["saving"] = round(u["saving"], 2)
        t = toplam.setdefault(u["currency"], {"products": 0, "items": 0, "actual_amount": 0.0,
                                              "cheapest_amount": 0.0, "saving": None, "items_with_saving": 0})
        t["products"] += 1
        t["items"] += u["items"]
        t["items_with_saving"] += u["items_with_saving"]
        for k in ("actual_amount", "cheapest_amount"):
            t[k] = round(t[k] + u[k], 2)
        if u["saving"] is not None:           # bu para biriminde hiç rakipli kalem yoksa toplam da None: 0 gibi görünmez
            t["saving"] = round((t["saving"] or 0.0) + u["saving"], 2)
        if u["min_quote_price"] is None:      # Tur 81-B: hiçbir kaleminde rakip yok; "en ucuzla tutar" uydurulmaz
            u["cheapest_amount"] = None
    satirlar = sorted(urunler.values(), key=lambda u: (u["currency"], u["saving"] is None, -(u["saving"] or 0.0), u["product_id"]))
    # matched_by = eşleşme YOLLARI (toplamı items_matched; API anlamı korunur). Pencere artık eşleşme yolu değil → 0;
    # yalnız pencereli kalem "olası teklif": ayrı alan basis.olasi_teklif.kalem (= excluded.window_only)
    esleyen = sum(yontem.values()) + pes_sayi
    basis = {
        "ad": TASARRUF_ADI,
        "tanim": ("kalem başına (birim fiyat − aynı firma, aynı ürün, aynı para birimi ve ölçü biriminde rakiplerin en "
                  f"ucuz teklifi) × miktar; negatifse 0; rakip teklif yoksa hesaplanmaz (0 yazılmaz). {RAKIP_KURALI}. "
                  "Aday teklif: aynı dahili talep no'lu teklifler. Talepte teklif yoksa "
                  f"önceki {tr(onceki_gun)} gündeki en yeni talebin teklif seti (önceki teklif referansı, ayrı sayılır). "
                  f"Hiçbiri yoksa onaydan önceki {tr(pencere)} gündeki teklif yalnız olası tekliftir — hesaba girmez "
                  "(excluded.window_only)"),
        "window_days": pencere,
        "settings_key": "analiz_tasarruf_pencere_gun",
        "urun_eslesme": ("teklif ürün anahtarı (code, boşsa name) = sipariş ürün kodu; boşluk, büyük-küçük harf ve "
                         "baştaki sıfır farkı yok sayılır; ya da aynı product_id. Anahtar aynı firmanın sipariş ettiği birden çok ürüne uyarsa "
                         "belirsiz — hesaba girmez"),
        "para_birimi": ("para birimi başına ayrı; tutarlar toplanmaz. Tur 91-B: başka para birimindeki teklif TL "
                        "karşılığı üzerinden kalemin para birimine çevrilip kıyaslanır (" + M.TANIM_TEKLIF_KURU + "); "
                        "çevrili kıyas tl_cevrili_kalem olarak ayrı sayılır; kuru bulunamayan kalem 'quote_rate_missing', "
                        "kalemin kuru yoksa 'other_currency' sayılır (talep bağı varsa pencereye düşülmez)"),
        "tl_cevrili_kalem": sum(1 for k in kalemler if k["tl_cevrili_aday"]),
        "scale_suspect_rule": ("kalemin birim fiyatına göre 10×'tan fazla pahalı ya da ucuz teklif dışlanır; "
                               "scale_suspect_quotes = dışlanan (kalem, teklif) çifti sayısı · kalan aday tekliflerin "
                               "en yükseği en düşüğünün 10×'undan fazlaysa kalem scale_suspect sayılır ve dışlanır"),
        "scale_suspect_ratio": SCALE_SUSPECT_RATIO,
        "items_total": esleyen + sum(sayac.values()),
        "items_matched": esleyen,
        # Tur 81: 'pes_pese' anahtarı yalnız hesaplanan kalem varsa (toplam = items_matched); yoksa yanıt birebir eski
        "matched_by": {**yontem, **({"pes_pese": pes_sayi} if pes_sayi else {})},
        "matched_by_not": ("eşleşme yolu başına kalem (toplam = items_matched); 'pencere' yolu artık eşleşme sayılmaz "
                           "(her zaman 0) — yalnız pencereli kalem olasi_teklif.kalem"),
        # Tur 42 L1: önceki teklif referansı (talep bağından AYRI; hesaba girer) + ek sipariş olası
        "onceki_teklif": {"kalem": len(kalem_onceki), "hesapli": yontem["onceki"],
                          "ek_siparis": sum(1 for o in kalem_onceki.values() if o["ek_siparis"]),
                          "gun": onceki_gun, "settings_key": "onceki_teklif_gun", "ad": ONCEKI_TEKLIF_ADI,
                          "kural": ONCEKI_TEKLIF_KURALI},
        "pes_pese": {"kalem": pes_sayi, "ad": PES_PESE_ADI, "kural": PES_PESE_KURALI},   # Tur 81: talep bağından AYRI, hesaba girer
        "olasi_teklif": {"kalem": sayac["window_only"], "ad": OLASI_TEKLIF_ADI,
                         "not": "talep bağı yok, yalnız pencere eşleşmesi — teklifli sayılmaz, tasarruf hesabına girmez"},
        "kalem_bagi": kalem_bag_notu(conn, *not_kapsam),     # T37D: göç öncesi kalemler başlık değerine düşer (yönetici notu)
        "items_with_saving": sum(1 for k in kalemler if (k["saving"] or 0) > 0),
        "already_at_or_below_min": already,
        "rakipsiz_kalem": rakipsiz,       # Tur 81-B: rakip teklifi olmayan kalem (saving None: kıyas yok, 0 fırsat değil)
        "excluded": sayac,
        "excluded_reasons": NEDENLER,
        "scale_suspect_quotes": olcek_teklif,
        "ambiguous_quote_keys": len(amb_keys),
        "ambiguous_quotes": amb_quotes,
        "quotes_in_scope": len(quotes),
        "sort": "para birimi, sonra tasarruf azalan (para birimleri tek eksende sıralanmaz)",
        # Tur 45-E: evrak tipi kapsamı (kısıt yoksa None) — kural metni + "kapsam dışı evrak tipi: N kalem" + veri yok
        "evrak_kapsami": teklif_evrak_ozeti(evrak, evrak_disi, len(items)),
    }
    if pes_sayi:
        basis["tanim"] = f"{basis['tanim']} · {PES_PESE_KURALI}"
    if evrak:
        basis["tanim"] = f"{basis['tanim']} · {teklif_evrak_kurali(evrak)} · kapsam dışı evrak tipi: {evrak_disi} kalem"
    kk = HT.kapsam_bilgisi(kurallar, kural_kapsam, len(items), conn) if kural_kapsam is not None else None
    if kk is not None:     # Tur 63-F: "2 ürün kural gereği hariç (i)" + KPI kaynağı "N kalemden" · F3 Ş1: etkisizse alan yok
        basis["kalici_kural"] = kk
    veri_yok = basis["evrak_kapsami"]["veri_yok"] if evrak else None
    ttry = toplam_try(kalemler)
    if evrak:      # ekran tutarının dayanağı da kapsamı söyler (tutar zaten None: kapsamda kalem yoksa 0 yazılmaz)
        ttry.update(kural=f"{ttry['kural']} · {teklif_evrak_kurali(evrak)} · kapsam dışı evrak tipi: {evrak_disi} kalem",
                    veri_yok=veri_yok)
    return {"rows": satirlar, "items": kalemler, "totals_by_currency": toplam, "toplam_try": ttry,
            "basis": basis, "kalem_nedeni": kalem_nedeni, "kalem_onceki": kalem_onceki,
            # Tur 45-E: kapsamda kalem yok, yalnız kapsam dışı evrak tipi var → tutarlar 0 değil "veri yok"
            "veri_yok": veri_yok}


def _ek_siparis_haritasi(conn, firmalar) -> dict:
    """(firma, talep anahtarı) → {tedarikçi: {sipariş no}} — iptal dışı kalemler, kalem düzeyi talep no (T37D). Alan
    süzgeci uygulanmaz (önceki sipariş ekranın süzgecinde olmayabilir); firma yetkisi uygulanır."""
    if not firmalar:
        return {}
    ff, fp = po_filter(None, None, alanlar=())
    h = defaultdict(lambda: defaultdict(set))
    for r in conn.execute(f"""
        SELECT po.company_id AS cid, {teklif_talep_anahtar_sql()} AS k, po.supplier_id AS s, po.order_no AS no
        FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
        WHERE {M.IPTAL_DISI} AND po.supplier_id IS NOT NULL AND po.company_id IN (SELECT value FROM json_each(?)) {ff}
    """, [json.dumps(firmalar)] + list(fp)):
        if r["k"]:
            h[(r["cid"], r["k"])][r["s"]].add(r["no"])
    return h


def onceki_kaydi(it: dict, secilen: list, ek_harita: dict) -> dict:
    """Önceki teklife bağlanan kalemin kaydı (satır notu, Dayanak sayacı, Bulgular "Teklifsiz ek sipariş")."""
    o = onceki_bilgisi(secilen, it["donem_tarihi"])
    sip = (ek_harita.get((it["company_id"], o["talep_key"]), {}).get(it["supplier_id"], set())
           if o["talep_key"] and it["supplier_id"] is not None else set())
    up, qty = it.get("unit_price"), it.get("quantity")
    tutar = up * qty if up is not None and qty is not None else None
    return {**o, "ek_siparis": bool(sip), "onceki_siparis": sorted(x for x in sip if x)[:5],
            "teklif_sayisi": len(secilen), "not": onceki_notu(o),
            "item_id": it["item_id"], "order_id": it["order_id"], "order_no": it["order_no"],
            "product_id": it["product_id"], "product_name": it["product_name"], "supplier_id": it["supplier_id"],
            "supplier_name": it["supplier_name"], "currency": it["currency"], "tutar": tutar,
            "tutar_try": tutar * it["kur"] if tutar is not None and it.get("kur") is not None else None}


def _talep_kalemleri(conn, siparisler) -> list:
    """Parmak izinin kalem kümesi: verilen siparişlerin iptal dışı TÜM kalemleri (kalem/alan süzgeci UYGULANMAZ; firma
    yetkisi gölge görünümden). Alanlar parmak izinin okuduğu kadar (fiyat_parmak_izi + talep bağlı teklif araması)."""
    if not siparisler:
        return []
    return [dict(r) for r in conn.execute(f"""
        SELECT po.id AS order_id, po.company_id, oi.product_id, oi.unit, oi.unit_price,
               {teklif_talep_anahtar_sql()} AS internal_req_key, {M.para_birimi_sql()} AS currency
        FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
        WHERE {M.IPTAL_DISI} AND po.id IN (SELECT value FROM json_each(?))
    """, [json.dumps(sorted(siparisler))])]


def _ticari(q):
    from app.services.analytics import nakliye as N
    return N.ticari_sartlar(q)


def _ters_tarih(v) -> str:
    """min() içinde 'en yeni önce' sırası için tarih anahtarı (boş tarih en sonda)."""
    return "".join(chr(0x10FFFF - ord(ch)) for ch in v) if v else chr(0x10FFFF)


TOPLAM_MALIYET_FARKI_KURALI = (
    "toplam maliyet farkı (bilinen, TL) = fiyat farkı (TL) yalnız iki teklifin nakliye bedeli aynı biçimde biliniyorsa: "
    "ikisi de nakliye dahilse fiyat farkına eşittir · rakip en ucuz nakliye "
    "dahil, seçilen nakliye hariçse siparişin ayrı nakliye bedeli eklenir — YALNIZ sipariş tek mal kalemliyse (bedel "
    "kaleme bölünmez, uydurulmaz) · kaybeden teklifin nakliye bedeli tahmin edilmez · diğer durumlarda bilinmiyor")


def toplam_maliyet_farki(conn, k: dict, onbellek: dict) -> dict:
    """m29a (Mesaj 29 §2.2, KAPI 3/5): "En ucuz teklif seçilmedi" kaleminin İKİNCİ sayısı + satır notu (tek hesap yeri).
    Dönüş: {"tutar_try": TL ya da None, "not": ticari şart notu (her zaman metin)}. Fiyat farkı (saving) DEĞİŞMEZ."""
    from app.services.analytics import nakliye as N
    tu, ts = k.get("min_quote_ticari") or {}, k.get("secilen_ticari")
    fark_tl = k["saving"] * k["kur"] if k["kur"] is not None and k["saving"] is not None else None
    if ts is None:
        return {"tutar_try": None, "not": "seçilen tedarikçinin teklifi kayıtta yok · ticari şart bilinmiyor"}
    ayni = k.get("secilen_quote_id") is not None and k["secilen_quote_id"] == k["min_quote_id"]
    sart = None if ayni else N.sart_farki(tu, ts)
    if sart is None:
        parca = [N.YUKLEME_ETIKETI.get(ts.get("yukleme_tipi"), ts.get("yukleme_tipi")), ts.get("odeme_kosulu")]
        sart = "şartlar aynı" + (": " + " · ".join(str(x) for x in parca if x) if any(parca) else "")
    yu, ys = tu.get("yukleme_tipi"), ts.get("yukleme_tipi")
    tutar = None
    if fark_tl is not None and (ayni or (yu == ys == "nakliye_dahil")):
        tutar = fark_tl
    elif fark_tl is not None and yu == "nakliye_dahil" and ys == "nakliye_haric":
        oid = k["order_id"]
        if oid not in onbellek:
            onbellek[oid] = N.siparis_nakliyesi(conn, oid)
        nak = onbellek[oid] or {}
        bedel = (nak.get("ayri_nakliye") or {}).get("tutar_try")
        if nak.get("kural_tanimli") and (nak.get("mal") or {}).get("kalem") == 1 and bedel is not None:
            tutar = fark_tl + bedel
            sart += f" · seçilenin nakliyesi siparişten {M.tr_sayi(bedel)} TL"
    return {"tutar_try": round(tutar, 2) if tutar is not None else None, "not": sart}


def toplam_try(kalemler) -> dict:
    """TASARRUF_ADI'nın ekran tutarı (TL) — tasarruf bulucu ve Bulgular bunu gösterir (tek hesap)."""
    pozitif = [k for k in kalemler if (k["saving"] or 0) > 0]
    tl = [k["saving"] * k["kur"] for k in pozitif if k["kur"] is not None]
    return {"ad": TASARRUF_ADI, "tutar": round(sum(tl), 2) if tl else None, "kalem": len(pozitif),
            "kur_yok": len(pozitif) - len(tl), "urun": len({k["product_id"] for k in pozitif}),
            "kural": TASARRUF_TL_KURALI}


def tr(v):
    return M.tr_sayi(v)


# ─── Tur 41 A: DİĞER teklifler (seçilen hariç) — "ortalamaya göre tasarruf" ─────────────────────────────────────────
# Kalemin aday teklifleri `ayni` (yukarıdaki kural: kesin talep bağı, aynı para birimi + ölçü birimi, 10× şüpheli teklif
# dışlanmış) içinden SEÇİLEN tedarikçinin teklifleri çıkarılır; kalan her tedarikçinin EN İYİ (en düşük, eşitlikte en
# yeni, sonra kimlik) teklifi bir kez sayılır (aynı tedarikçinin tekrar satırı ortalamayı şişirmez — quotes.py kuralı).
# Seçilen tedarikçi (Tur 42 KAPI kuralı, kazanan_durumu): talebin TÜM teklif verenleri içinde kimlikle, sonra VKN ile
# (baştaki sıfır farkı aynı kimlik) aranır. Bulunursa o tedarikçi hariç tutulur. Bulunamaz ve adı bir teklif verenle
# BENZİYORSA (ad_benzer_mi; iki tarafta da geçerli VKN varsa ad bakılmaz) → kazananın teklifi farklı adla kayıtlı
# olabilir: HESAPLANMAZ, not adla. Hiçbiriyle eşleşmiyorsa kazanan teklif VERMEMİŞTİR → %1 fiyat örtüşeni hariç talebin teklifleri "diğer"
# sayılır, hesaplanır ve sayılır. Kazanan bilinmiyorsa (siparişte tedarikçi yok) eski kural: sipariş fiyatıyla %1
# içinde örtüşen TEK tedarikçi; birden çoksa "belirsiz", hiçbiri "yok" — ikisinde de HESAPLANMAZ, sayılır.
ORTALAMA_TASARRUF_ADI = "Ortalamaya göre tasarruf"
ORTALAMA_TASARRUF_KURALI = (
    "ortalamaya göre tasarruf = (seçilen hariç diğer teklif verenlerin ortalama birim fiyatı − sipariş birim fiyatı) × "
    "miktar; eksi çıkabilir (diğerlerinden pahalı alındı) ve olduğu gibi gösterilir. Diğer teklif: kesin talep bağlı, "
    "aynı para birimi ve ölçü biriminde (birimi boş teklif girmez; sipariş birimi boşsa hesaplanmaz, sayılır), 10× "
    "şüphesi dışında; tedarikçi başına en düşük teklif bir kez. Seçilen tedarikçi talebin teklif verenleri içinde "
    "kimlik ya da VKN ile, sonra fiyat parmak iziyle (aynı talepteki tüm ortak kalemlerde sipariş fiyatına ±%0,5 tutan "
    "TEK firma; birden çok firma tutarsa belirsiz, hesaplanmaz) aranır; adı bir teklif verenle benziyorsa (VKN yok) "
    "hesaplanmaz ve not düşülür; hiçbiriyle "
    "eşleşmiyorsa kazanan teklif vermemiştir — talebin teklifleri diğer sayılır, sipariş fiyatına %1 içindeki teklif "
    "kazanan tarafıdır, diğer sayılmaz. Siparişte tedarikçi yoksa fiyat "
    "örtüşmesi (%1, tek tedarikçi) aranır, bulunamazsa hesaplanmaz. Pencere "
    "(olası teklif) eşleşmesi hesaba girmez, ayrı sayılır")
SECILEN_ESLESME = {"tedarikci": "seçilen tedarikçinin teklifi kimlikle bulundu",
                   "fiyat": "seçilen tedarikçinin teklifi fiyat örtüşmesiyle (%1, tek tedarikçi) bulundu",
                   "belirsiz": "sipariş fiyatı birden çok tedarikçinin teklifiyle örtüşüyor — seçilen belirsiz",
                   "yok": "seçilen tedarikçinin teklifi bulunamadı (kimlik ya da fiyat örtüşmesi yok)",
                   "vkn": "seçilen tedarikçinin teklifi VKN ile bulundu (farklı tedarikçi kaydı)",
                   "ad_benzer": "kazananın teklifi farklı adla kayıtlı olabilir — hesaplanmaz",
                   "teklif_vermemis": "kazanan tedarikçi bu talebe teklif vermemiş — talebin teklifleri diğer sayılır, "
                                      "sipariş fiyatına %1 içindeki teklif kazanan tarafıdır, diğer sayılmaz",
                   "parmak_izi": "kazananın teklifi farklı kayıtla, fiyat parmak iziyle bulundu (aynı talepteki tüm "
                                 "kalemlerde sipariş fiyatına ±%0,5)"}


def _vkn_anahtari(v) -> Optional[str]:
    """Geçerli VKN'nin karşılaştırma anahtarı (kimlik.kimlik_vkn; 9 hane = Excel'in düşürdüğü baştaki sıfır)."""
    from app.services.kimlik import kimlik_vkn
    k = kimlik_vkn(v)
    return k.zfill(10) if k and len(k) == 9 else k


RAKIP_KURALI = ("rakip = sipariş tedarikçisinden farklı tedarikçi (kimlik, yoksa VKN); tedarikçinin kendi teklifleri "
                "rakip sayılmaz; kimlik ya da VKN ile bulunamazsa adı benzeyen kayıt ve sipariş fiyatına %1 içinde teklif "
                "veren tedarikçi de kazanan tarafı sayılır; tedarikçisi boş teklif rakip değildir; kazanan hiç bilinmiyorsa "
                "tüm tedarikçili teklifler kıyasa girer")


def tedarikci_anahtari(q: dict):
    """Aynı VKN tek tedarikçidir: VKN varsa VKN, yoksa kimlik (ikisi de yoksa None)."""
    v = _vkn_anahtari(q.get("supplier_vkn"))
    return ("vkn", v) if v else ("kimlik", q["supplier_id"]) if q.get("supplier_id") is not None else None


def fiyat_ortusur(fiyat, teklif) -> bool:
    """Sipariş fiyatı ↔ teklif fiyatı %1 örtüşmesi (Teklifler'in fiyat kazananı ve kazanan tarafı: TEK kural)."""
    return fiyat is not None and teklif is not None and abs(fiyat - teklif) <= _FIYAT_TOLERANS * max(abs(teklif), 1e-9)


def rakip_teklifler(teklifler: list, kimlikler, vknler=(), olasi_adlar=(), birim_fiyat=None) -> list:
    """Tur 81-B (karar 2026-11-05) TEK TANIM: `teklifler` içinden kazanan/sipariş tedarikçisinin OLMAYANLAR. `kimlikler`:
    kazanan tarafının tedarikçi kimlikleri (sipariş kaydı + kazanan teklif kaydı), `vknler`: bilinen VKN'leri (kimliklerin
    bu listedeki VKN'leri ayrıca eklenir: aynı VKN'li başka kayıt aynı tedarikçidir). Bu listede kimlik/VKN ile teklif yoksa
    `olasi_adlar` (ad benzerliği) ve `birim_fiyat`a %1 içinde teklif veren tedarikçi de kazanan tarafıdır. Tedarikçisi boş
    teklif hiçbir durumda rakip değildir. Kazanan hiç bilinmiyorsa tedarikçili tüm teklifler."""
    ids = {s for s in kimlikler if s is not None}
    vkn = {k for k in map(_vkn_anahtari, vknler) if k}
    if not any(q.get("supplier_id") in ids or (vkn and _vkn_anahtari(q.get("supplier_vkn")) in vkn) for q in teklifler):
        adlar = set(olasi_adlar)
        ids |= {q["supplier_id"] for q in teklifler if q.get("supplier_id") is not None
                and (q.get("supplier_name") in adlar or fiyat_ortusur(birim_fiyat, q.get("price")))}
    vkn |= {k for k in (_vkn_anahtari(q.get("supplier_vkn")) for q in teklifler if q.get("supplier_id") in ids) if k}
    return [q for q in teklifler if q.get("supplier_id") is not None and q["supplier_id"] not in ids
            and not (vkn and _vkn_anahtari(q.get("supplier_vkn")) in vkn)]


def kazanan_rakipleri(adaylar: list, it: dict, kazanan, ek_kimlik=None) -> list:
    """Kalem hattının `rakip_teklifler` çağrısı (tasarruf, diğer teklif, kalem/sipariş içgörüsü, fiyat geçmişi AYNI): `kazanan`
    = kazanan_durumu sonucu. Kazanan kimlik, VKN ya da parmak iziyle kesinse olası kazanan aranmaz."""
    durum, x = kazanan if kazanan else (None, None)
    kesin = durum in ("tedarikci", "vkn", "parmak_izi")
    return rakip_teklifler(adaylar, (it.get("supplier_id"), kazanan_tedarikci(durum, x), ek_kimlik),
                           (it.get("supplier_vkn"), x.get("supplier_vkn") if durum in ("tedarikci", "vkn") else None),
                           x if durum == "ad_benzer" else (), None if kesin else it.get("unit_price"))


# Yasal ek / bağlaç sözcükleri (kimlik._EK_YAZIM kanonik biçimleri + KAPI örneğindeki ekler): ad benzerliğinde atılır
_AD_EKLERI = frozenset({"LTD", "STI", "AS", "SAN", "TIC", "INS", "PAZ", "ITH", "IHR", "MUH", "VE", "AND", "CO", "INC",
                        "GMBH", "DIS", "IC", "SIRK", "SIRKETI", "SIRKET", "ANONIM", "LIMITED", "SANAYI", "TICARET",
                        "ITHALAT", "IHRACAT", "LTDSTI"})


def _ad_cekirdegi(ad) -> list:
    """Adın çekirdek sözcükleri (sırayla): kimlik.ad_anahtari_gevsek (Türkçe harf / büyük-küçük / noktalama farkı yok
    sayılır, ek yazımları tek biçim) + yasal ekler ve tek harfli sözcükler atılır."""
    from app.services.kimlik import ad_anahtari_gevsek
    k = ad_anahtari_gevsek(ad)
    if not k:
        return []
    # Tur 42 M42: noktalı kısaltma ("G.Z.K." → noktalama sonrası "G N C") tek sözcük olur: ardışık tek harfler birleşir
    birlesik, harf = [], []
    for w in k.split() + [""]:
        if len(w) == 1:
            harf.append(w)
            continue
        if len(harf) > 1:
            birlesik.append("".join(harf))
        harf = []
        if w:
            birlesik.append(w)
    return [w for w in birlesik if len(w) > 1 and w not in _AD_EKLERI]


AD_TEK_CEKIRDEK_EN_AZ = 5     # tek çekirdek sözcüklü adda alt küme kuralı için en az harf (NOVA 4 harf → kural yok)


def ad_benzer_mi(a, b) -> bool:
    """İki tedarikçi adı aynı firma ADAYI mı (öneri düzeyi; Tur 42 KAPI kuralı — iç kayıt
    `benzer`): yasal ekler atılır; ilk çekirdek sözcük aynı VE (ikinci çekirdek sözcük aynı YA DA kısa adın sözcükleri
    uzunun içinde). Kısa ad TEK çekirdek sözcükse alt küme kuralı yalnız o sözcük ≥ AD_TEK_CEKIRDEK_EN_AZ harfse
    (M42: "NOVA Ltd" ≁ "NOVA Gıda"). Noktalı kısaltma birleşir ("G.Z.K. Ambalaj" ~ "GZK Ambalaj").
    "PUKÇAYTEN" ~ "Pukcayten Poşet A.Ş."; "ARTUYD AMBALAJ LTD" ~ "ARTUYD AMBALAJ AŞ"; "TED BEŞ" ≁ "TED DÖRT"."""
    x, y = _ad_cekirdegi(a), _ad_cekirdegi(b)
    if not x or not y or x[0] != y[0]:
        return False
    if x == y or (len(x) > 1 and len(y) > 1 and x[1] == y[1]):
        return True
    kisa, uzun = sorted((x, y), key=len)
    if len(kisa) == 1 and len(kisa[0]) < AD_TEK_CEKIRDEK_EN_AZ:
        return False
    return set(kisa) <= set(uzun)


FIYAT_IZI_TOLERANS = 0.005     # fiyat parmak izi: teklif fiyatı sipariş birim fiyatına ±%0,5


def fiyat_parmak_izi(kalemler: list, teklifler_bul, esleme=None) -> tuple:
    """Siparişin aynı talepteki kalemleri (`kalemler`: unit, unit_price, currency — para birimi normalleşmiş) için FİYAT
    PARMAK İZİ (Tur 42 KAPI): kıyaslanabilir teklifi olan (fiyat > 0, aynı para birimi, M.teklif_birimi_uyar) her kalem
    ortak kalemdir; tedarikçi TÜM ortak kalemlerde sipariş birim fiyatına ±%0,5 teklif vermişse tutar.
    → (tutan tedarikçi kimlikleri sıralı, ortak kalem sayısı). `teklifler_bul(kalem)` = kalemin talep bağlı teklifleri."""
    ortak, tutan = 0, None
    for k in kalemler:
        ub, up = M.birim(k.get("unit"), esleme), k.get("unit_price")
        if not ub or not up or up <= 0:
            continue
        qs = [q for q in teklifler_bul(k) if q.get("supplier_id") is not None and q.get("price") and q["price"] > 0
              and M.para_birimi(q.get("currency")) == k.get("currency") and M.teklif_birimi_uyar(ub, q.get("unit"), esleme)]
        if not qs:
            continue
        ortak += 1
        t = {q["supplier_id"] for q in qs if abs(q["price"] - up) <= FIYAT_IZI_TOLERANS * up + 1e-9}
        tutan = t if tutan is None else tutan & t
    return sorted(tutan or ()), ortak


def ad_benzer_adlari(ad, vkn, teklifler: list) -> list:
    """Sipariş tedarikçisinin adına benzeyen teklif veren adları (kazananın VKN'si varsa VKN'li kayıtla ad bakılmaz)."""
    return sorted({q["supplier_name"] for q in teklifler if q.get("supplier_name")
                   and not (vkn and _vkn_anahtari(q.get("supplier_vkn")))
                   and ad_benzer_mi(ad, q["supplier_name"])})


def kazanan_durumu(it: dict, tum: list, parmak_izi=None):
    """TEK yardımcı (Tur 42 KAPI): kazananın (sipariş tedarikçisi) teklifi talebin teklif verenleri (`tum`) içinde, sırayla:
    1) kimlik → ("tedarikci", teklif) · 2) VKN → ("vkn", teklif) · 3) fiyat parmak izi (`parmak_izi()` →
    fiyat_parmak_izi sonucu): tek firma → ("parmak_izi", (kimlik, ortak kalem)), birden çok → ("belirsiz", kimlikler) ·
    4) ad benzerliği → ("ad_benzer", [adlar]) · 5) ("teklif_vermemis", None). Kazanan bilinmiyorsa (None, None)."""
    if it.get("supplier_id") is None:
        return None, None
    q = next((q for q in tum if q["supplier_id"] == it["supplier_id"]), None)
    if q is not None:
        return "tedarikci", q
    v = _vkn_anahtari(it.get("supplier_vkn"))
    if v:
        q = next((q for q in tum if _vkn_anahtari(q.get("supplier_vkn")) == v), None)
        if q is not None:
            return "vkn", q
    if parmak_izi is not None:
        tutan, ortak = parmak_izi()
        if len(tutan) == 1:
            return "parmak_izi", (tutan[0], ortak)
        if len(tutan) > 1:
            return "belirsiz", tutan
    benzer = ad_benzer_adlari(it.get("supplier_name"), v, tum)
    if benzer:
        return "ad_benzer", benzer
    return "teklif_vermemis", None


def kazanan_tedarikci(durum, x):
    """kazanan_durumu sonucundan kazananın teklif veren kimliği (yoksa None)."""
    return (x["supplier_id"] if durum in ("tedarikci", "vkn") else x[0] if durum == "parmak_izi" else None)


# ─── Tur 43 T1: TEK TEKLİF YOLU ─────────────────────────────────────────────────────────────────────────────────────
# Aynı alım her ekranda AYNI aday setini ve AYNI kazananı gösterir: tasarruf bulucu, kalem/sipariş içgörüsü
# (icgoru._Teklifler), fiyat geçmişi teklif noktaları ve ürün teklif geçmişi (urun_teklif_gecmisi) bağı, aday süzgecini ve
# kazananı yalnız buradan alır. Teklif SINIFI (teklifli/olası/teklifsiz — Süreç ve uyum) `sinif_bagi`: önceki teklif
# kuralı sınıfı değiştirmez (teklifli = yalnız talep bağı; Tur 42 L1).
TEK_TEKLIF_YOLU = ("tek teklif yolu: bağ = önceki teklif referansı → aynı dahili talep no → teklif penceresi (olası, "
                   "hesaba girmez); aday = aynı para birimi + aynı ölçü birimi (TEK birim kuralı) + fiyat/miktar dolu + "
                   "10× şüphesiz, adaylar arası 10× yayılım yoksa; kazanan = kimlik → VKN → fiyat parmak izi → ad "
                   "benzerliği → teklif vermemiş; kıyas çıkmazsa peş peşe alım seti. Tasarruf, kalem içgörüsü, fiyat "
                   "geçmişi ve ürün teklif geçmişi aynı")


def aday_degerlendir(cur, ub, up, qty, secilen, esleme=None, kur=None, kurlar=None, tarih=None) -> tuple:
    """Bağlı teklif setinden (`secilen`) kalemle kıyaslanabilir adaylar → (neden, adaylar, dışlanan 10× teklif sayısı).
    neden None = hesaplanır. Sıra: para birimi → TEK birim kuralı (kalem birimi bilinmiyorsa kıyas yok;
    birimi boş/farklı teklif aday değil) → kalem fiyatı/miktarı → teklif düzeyinde 10× şüphe (kalem fiyatına göre) →
    kalan adaylar KENDİ ARALARINDA 10×'u aşarsa hangisinin yanlış olduğu bilinemez (T8B) → scale_suspect.
    Tur 91-B: `kurlar` (M.teklif_kurlari) verilirse başka para birimli teklif TL karşılığı üzerinden kalemin para birimine
    çevrilir (M.teklif_cevir: TEK kur kuralı; `kur` kalemin kuru, `tarih` teklif tarihi yoksa kalemin tarihi); aday çevrili
    KOPYADIR (ham_fiyat/ham_pb taşır). Aynı para birimli teklif aynen kalır. Kuru bulunamayan teklif aday olmaz: başka aday
    yoksa 'quote_rate_missing' (birimi de uymuyorsa 'unit_mismatch' — para birimi bahane edilmez)."""
    fiyatli = [q for q in secilen if q["price"] is not None and q["price"] > 0]
    ayni, kur_yok = M.teklifleri_cevir(fiyatli, cur, kur, kurlar, tarih)
    if not ayni:
        if kur_yok:
            if ub and not any(M.teklif_birimi_uyar(ub, q["unit"], esleme) for q in kur_yok):
                return "unit_mismatch", [], 0
            return "quote_rate_missing", [], 0
        return "other_currency", [], 0
    if not ub:
        return "unit_unknown", [], 0
    ayni = [q for q in ayni if M.teklif_birimi_uyar(ub, q["unit"], esleme)]
    if not ayni:
        return "unit_mismatch", [], 0
    if not (up and up > 0 and qty and qty > 0):
        return "no_price_or_qty", [], 0
    supheli = [_olcek_suphesi(up, q["price"]) for q in ayni]       # kıyas teklif başına BİR kez
    gecerli = [q for q, x in zip(ayni, supheli) if not x]
    if not gecerli or (len(gecerli) >= 2 and _olcek_suphesi(max(q["price"] for q in gecerli),
                                                          min(q["price"] for q in gecerli))):
        return "scale_suspect", [], sum(supheli)
    return None, gecerli, sum(supheli)


def set_kimligi(secilen):
    """Bağlı teklif setinin kimliği: talep anahtarı; yoksa (RFQ, gün)."""
    q = secilen[0]
    return q["internal_req_key"] or ("rfq", (q.get("rfq_no") or "").strip(), str(q["quote_date"])[:10])


class TeklifBaglayici:
    """TEK TEKLİF YOLU (yukarıdaki blok). `by_pid`: (firma, ürün) → teklifler (id, company_id, internal_req_key,
    internal_req_no, rfq_no, supplier_id, supplier_name, supplier_vkn, price, unit, currency, quote_date) · `amb`:
    belirsiz (firma, ürün anahtarı). Kalem sözlüğü: item_id, order_id, company_id, product_id, product_code, unit (ya da
    kanonik `ub`), unit_price, currency (normalleşmiş), internal_req_key, donem_tarihi, supplier_id, supplier_vkn,
    supplier_name. Bağlantı (conn) asıl nesnede saklanmaz: nesne önbellekte istekler arası yaşayabilir (icgoru._Teklifler);
    bağlantı ve peş peşe dizini isteğe özgü `baglan()` kopyasındadır (hesap önbellekleri paylaşılır)."""

    def __init__(self, by_pid, amb, pencere, onceki_gun, esleme):
        self.by_pid, self.amb, self.pencere, self.onceki_gun, self.es = by_pid, amb, pencere, onceki_gun, esleme
        self._bag, self._sinif, self._iz, self._sip, self._pes = {}, {}, {}, {}, {}
        self.conn, self._dizin, self._kurlar = None, [], []

    def baglan(self, conn):
        v = copy.copy(self)
        v.conn, v._dizin, v._kurlar = conn, [], []
        return v

    def kurlar(self):
        """Tur 91-B: teklif kuru dizini (M.teklif_kurlari) — bağlı kopyada istek başına bir kez; bağlantısızda None (çevrim yok)."""
        if self.conn is None:
            return None
        if not self._kurlar:
            self._kurlar.append(M.teklif_kurlari(self.conn))
        return self._kurlar[0]

    def ub(self, k):
        return k["ub"] if "ub" in k else M.birim(k.get("unit"), self.es)

    def _adaylar(self, k):
        if k["product_id"] is None:
            return "no_product", None
        if (k["company_id"], anahtar(k.get("product_code"))) in self.amb:
            return "ambiguous_product", None
        c = self.by_pid.get((k["company_id"], k["product_id"]), [])
        return (None, c) if c else ("no_quote_for_product", None)

    def sinif_bagi(self, k):
        """Teklif SINIFI bağı (önceki teklif kuralı YOK) → (neden, seçilen, yol); sınıf = teklif_durumu(neden). Talep bağı
        olmayan peş peşe kalem: ('window_only', kullanılan set, 'pes_pese') → "olasi" (TEK karar: `pes_pese`)."""
        i = k.get("item_id")
        if i is None or i not in self._sinif:       # kimliksiz kalem (ham çağrı) önbelleğe girmez
            neden, c = self._adaylar(k)
            r = (neden, [], None) if neden else teklif_bagi_nedeni(c, k["internal_req_key"], k["donem_tarihi"],
                                                                  self.pencere)
            if i is None:
                return r
            self._sinif[i] = r
        r = self._sinif[i]
        if r[0] is not None:
            p = self.pes_pese(k)
            if p:
                return "window_only", p["ref"]["set"]["teklifler"], "pes_pese"
        return r

    def bag(self, k):
        """Fiyat kıyasının bağı (önceki teklif kuralı talep/pencereden ÖNCE) → (neden, seçilen, yol)."""
        i = k.get("item_id")
        # Tur 91-D: önbellek anahtarı kalem + kur dizini var mı + kalemin kuru — `_bag` kopyalar arasında ORTAK; bağlantısız
        # kopyanın (kur dizini yok → başka para birimli teklif uymaz) ya da kursuz kalem sözlüğünün (parmak izi) sonucu bağlı
        # kopyanın çevrimli sonucunun yerine geçmesin
        ck = (i, self.conn is not None, k.get("kur"))
        if i is None or ck not in self._bag:          # kimliksiz kalem (ham çağrı) önbelleğe girmez
            neden, c = self._adaylar(k)
            if neden:
                r = (neden, [], None)
            else:
                ub, cur, es = self.ub(k), k["currency"], self.es

                def uyar(q):    # Tur 91-B: başka para birimli teklif TL'ye çevrilebiliyorsa uyar (M.teklif_cevir)
                    return (M.teklif_birimi_uyar(ub, q["unit"], es)
                            and M.teklif_cevir(q, cur, k.get("kur"), self.kurlar(), k.get("donem_tarihi"))[1]
                            in ("ayni", "cevrildi"))
                r = teklif_bagi_nedeni(c, k["internal_req_key"], k["donem_tarihi"], self.pencere,
                                       (self.onceki_gun, uyar))
            if i is None:
                return r
            self._bag[ck] = r
        return self._bag[ck]

    def kiyasla(self, it, secilen, yol):
        """TEK aday süzgeci (aday_degerlendir — kalem içgörüsü ile birebir): para birimi → TEK birim kuralı → fiyat/miktar →
        teklif düzeyinde 10× şüphe (dışlanan sayılır) → adaylar arası 10× yayılım; sonra kazanan (TEK yardımcı: kimlik → VKN
        → fiyat parmak izi → ad → teklif vermemiş) ve diğer teklif alanları → (neden, hesap, dışlanan 10× teklif). Bağlı
        kopya ister (`baglan`)."""
        neden, ayni, n_olcek = aday_degerlendir(it["currency"], self.ub(it), it["unit_price"], it["quantity"], secilen, self.es,
                                                it.get("kur"), self.kurlar(), it.get("donem_tarihi"))
        if neden is not None:
            return neden, None, n_olcek
        kazanan = self.kazanan(self.conn, it, secilen, yol)
        sk = kazanan_tedarikci(*kazanan)
        # m29a (Mesaj 29 §2.2): seçilen tedarikçinin aday teklifi — kalem fiyatına en yakın, eşitlikte en yeni, sonra id
        secq = min((q for q in ayni if sk is not None and q["supplier_id"] == sk),
                   key=lambda q: (abs(q["price"] - it["unit_price"]), _ters_tarih(q["quote_date"]), -q["id"]),
                   default=None)
        return None, {"ayni": ayni, "secq": secq, "kazanan": kazanan, "diger": diger_teklif_alanlari(
            it, ayni, secq, self.es, secilen, kazanan if kazanan[0] is not None else None)}, n_olcek

    def pes_pese(self, k):
        """TEK peş peşe kararı (Tur 81; tasarruf hesabı, teklif sınıfı, içgörü, ürün teklif geçmişi buradan okur) → None ya da
        {"ref" (pes_pese_seti), "hesap" (kiyasla), "olcek", "kayit" (Not'un kaynağı: sipariş ve set tarihi, seçilen + diğer
        tedarikçi sayısı, kaynak, talep_bagli)}. Normal akış kıyas üretiyorsa None. Bağlı kopya ve kalem kimliği ister; yoksa
        None. Kalem başına bir kez, dizin kopya başına bir kez okunur. `hesap` çağıranın `kur`u yoksa TL tutarsızdır."""
        i = k.get("item_id")
        if self.conn is None or i is None:
            return None
        if i not in self._pes:
            self._pes[i] = self._pes_pese_karari(k)
        return self._pes[i]

    def _pes_pese_karari(self, k):
        from app.services.analytics import onceki_durum as OD      # OD bu modülü içe aktarır: döngü olmasın diye burada
        neden, _ = self._adaylar(k)
        if neden in PES_PESE_ARANMAZ:
            return None
        if not self._dizin:
            self._dizin.append(OD.durum_dizini(self.conn))
        dizin = self._dizin[0]
        if not dizin:
            return None
        ad, vkn = dizin["kalem_kim"].get(k["item_id"], (None, None))
        tam = {**k, "supplier_name": k.get("supplier_name") or ad, "supplier_vkn": k.get("supplier_vkn") or vkn,
               "kur": k.get("kur")}
        ref = OD.pes_pese_seti(tam, dizin, self.pencere, self.es)
        if ref is None:
            return None
        neden, secilen, yol = (neden, [], None) if neden else self.bag(k)
        if neden is None:
            n, hesap, _ = self.kiyasla(tam, secilen, yol)
            if n is None and hesap["diger"]["diger_fiyat"] is not None:
                return None
        n, hesap, olcek = self.kiyasla(tam, ref["set"]["teklifler"], "pes_pese")
        if n is not None or hesap["diger"]["diger_fiyat"] is None:
            return None
        return {"ref": ref, "hesap": hesap, "olcek": olcek, "kayit": {
            "siparis_tarihi": ref["siparis_tarihi"], "set_tarihi": ref["set"]["tarih"].isoformat(),
            "teklif": 1 + hesap["diger"]["diger_tedarikci"], "kaynak": ref["kaynak"],
            "talep_bagli": neden is None and yol == "talep"}}

    def yukle(self, conn, siparisler) -> None:
        """Parmak izinin kalem kümesi: siparişlerin iptal dışı TÜM kalemleri (kalem/alan süzgeci UYGULANMAZ; firma
        yetkisi gölge görünümden). Yüklenmiş sipariş yeniden okunmaz."""
        eksik = sorted({s for s in siparisler if s is not None and s not in self._sip})
        if not eksik:
            return
        for s in eksik:
            self._sip[s] = []
        for r in conn.execute(f"""
            SELECT oi.id AS item_id, po.id AS order_id, po.company_id, oi.product_id, p.code AS product_code, oi.unit,
                   oi.unit_price, {teklif_talep_anahtar_sql()} AS internal_req_key, {M.para_birimi_sql()} AS currency,
                   po.donem_tarihi, {M.spend_sql("1.0")} AS kur
            FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
            LEFT JOIN products p ON p.id = oi.product_id
            WHERE {M.IPTAL_DISI} AND po.id IN (SELECT value FROM json_each(?))
        """, [json.dumps(eksik)]):
            self._sip[r["order_id"]].append(dict(r))

    def parmak(self, conn, k, yol, secilen) -> tuple:
        """Fiyat parmak izi: talep yolunda siparişin AYNI talepteki kalemleri; önceki teklif yolunda siparişin AYNI önceki
        sete bağlanan kalemleri (KAPI: kazanan sırası iki yolda aynı). Peş peşe yolunda parmak izine gelinmez: kazanan
        sette kimlik ya da VKN ile vardır (onceki_durum._kiyaslanan_set)."""
        self.yukle(conn, {k["order_id"]})
        kal = self._sip.get(k["order_id"], [])
        if yol == "onceki":
            kim = set_kimligi(secilen)
            a = ("onceki", k["order_id"], kim)
            if a not in self._iz:
                ort = [x for x in kal if self.bag(x)[2] == "onceki" and set_kimligi(self.bag(x)[1]) == kim]
                self._iz[a] = fiyat_parmak_izi(ort, lambda x: self.bag(x)[1], self.es)
            return self._iz[a]
        a = (k["order_id"], k["internal_req_key"])
        if a not in self._iz:
            ort = [x for x in kal if k["internal_req_key"] and x["internal_req_key"] == k["internal_req_key"]] or [k]
            self._iz[a] = fiyat_parmak_izi(
                ort, lambda x: [q for q in self.by_pid.get((x["company_id"], x["product_id"]), ())
                                if q["internal_req_key"] == x["internal_req_key"]], self.es)
        return self._iz[a]

    def kazanan(self, conn, k, secilen, yol):
        """kazanan_durumu (kimlik → VKN → fiyat parmak izi → ad → teklif vermemiş) bağlı setin TAMAMI üzerinde."""
        return kazanan_durumu(k, secilen, lambda: self.parmak(conn, k, yol, secilen))


# ─── Tur 43 T1: ÜRÜNÜN HAM TEKLİF GEÇMİŞİ (GET /api/products/{id}/teklifler) ──────────────────────────────────────────
URUN_TEKLIF_DURUMLARI = {"kazandi": "Kazandı", "kaybetti": "Kaybetti", "belirsiz": "Kazanan belirsiz",
                         "onceki_referans": "Önceki teklif referansı", "baglanamadi": "Bağlanamadı"}
URUN_TEKLIF_KURALI = ("ürünün TÜM teklifleri (alıma bağlanmamışlar dahil), teklif tarihi azalan. Durum TEK teklif yolundan "
                      "(tasarruf.TeklifBaglayici — tasarruf bulucu ve kalem içgörüsüyle aynı bağ ve kazanan): teklif bir "
                      "alımın TALEP bağındaysa kazanan (kimlik → VKN → fiyat parmak izi → ad) teklif verense 'Kazandı', "
                      "değilse 'Kaybetti' (kazanan teklif vermemişse de 'Kaybetti'); kazanan bilinemiyorsa (parmak izi "
                      "birden çok firmada / yalnız ad benzerliği) 'Kazanan belirsiz'; yalnız önceki teklif referansı "
                      "ya da peş peşe alım seti olarak kullanıldıysa 'Önceki teklif referansı'; hiçbir alıma bağlanmadıysa "
                      "'Bağlanamadı' (pencere "
                      "eşleşmesi bağ sayılmaz). Birden çok alıma bağlı teklifte öncelik bu sıradadır. Fiyat teklifin kendi "
                      "para birimi ve ölçü biriminde; kur çevrilmez, birimler karışmaz")
_DURUM_ONCELIK = ("kazandi", "kaybetti", "belirsiz", "onceki_referans", "baglanamadi")


def urun_teklif_gecmisi(conn, product_id: int, company_id=None, aralik=None) -> Optional[dict]:
    """Ürünün ham teklif geçmişi: tarih × tedarikçi × fiyat × birim × para birimi × miktar × talep no × vade × durum.
    Görünmeyen ürün → None (404). Sütun kuralı teklifleri gizliyorsa satır yok + `kapsam_disi` ("teklif yok" denmez).
    Teklif → ürün eşlemesi tasarruf/içgörü ile aynı (aynı ürün kimliği ya da firmada TEK ürüne uyan ürün kodu); ürün
    kimliği bu ürün olup kod eşlemesi belirsiz kalan teklif de listelenir (Bağlanamadı). Firma yetkisi gölge görünümden +
    `company_id` (po_filter); `aralik` (bas, bit) teklif tarihine uygulanır (uçlar dahil)."""
    from app.services.analytics import icgoru as I
    p = conn.execute("SELECT id, code, name FROM products WHERE id=?", (product_id,)).fetchone()
    if p is None:
        return None
    urun = {"id": p["id"], "kod": p["code"], "ad": p["name"]}
    basis = {"kural": URUN_TEKLIF_KURALI, "durumlar": URUN_TEKLIF_DURUMLARI, "tek_teklif_yolu": TEK_TEKLIF_YOLU,
             "vade_kurali": I.VADE_KURALI, "period": {"bas": aralik[0], "bit": aralik[1]} if aralik else None,
             "company_id": company_id}
    kd = kapsam_disi_durumu("teklif")
    if kd is not None:
        return {"urun": urun, "data": [], "total": None, "kapsam_disi": kd, "basis": {**basis, "kapsam_disi": kd}}
    qf, qp = po_filter(None, company_id, alias="q")   # Tur 77: `?f=tesis:` geçmişi de süzer; bağ dizini (`tq`) firma bazlı kalır
    firmalar = sorted(r[0] for r in conn.execute(
        f"SELECT DISTINCT q.company_id FROM quotes q WHERE q.company_id IS NOT NULL {qf}", qp))
    tq = {cid: I._teklifler(conn, cid) for cid in firmalar}
    # Ürüne bağlanan teklifler (TEK eşleme: _Teklifler.by_pid — tasarruf/içgörü ile aynı) + ürün kimliği bu ürün olanlar
    bagli_urun = sorted({q["id"] for cid in firmalar for q in tq[cid].by_pid.get(product_id, ())})
    secili = [dict(r) for r in conn.execute(f"""
        SELECT q.id, q.company_id, q.tesis_id, q.supplier_id, s.name AS supplier_name, q.price, q.unit, q.currency, q.quantity,
               q.quote_date, q.internal_req_no, q.rfq_no, q.odeme_kosulu, q.product_id
        FROM quotes q LEFT JOIN suppliers s ON s.id = q.supplier_id
        WHERE (q.product_id = ? OR q.id IN (SELECT value FROM json_each(?))) {qf}
    """, [product_id, json.dumps(bagli_urun)] + qp)]
    durum = {}
    siparis = defaultdict(set)
    V = I._veri(conn)
    evrak = teklif_evrak_tipleri(conn)            # Tur 45-E: kazandı/kaybetti yalnız kapsamdaki evrak tipinin alımından
    evrak_disi = teklif_evrak_disi_siparisler(conn, evrak)
    n_evrak_disi = 0
    for k in V.kalemler:
        if k["product_id"] != product_id or k["company_id"] not in tq or I.iptal_kalem(k):
            continue
        if k["order_id"] in evrak_disi:
            n_evrak_disi += 1
            continue
        T = tq[k["company_id"]]
        kd = T._kd(k)
        pes = T.bl.pes_pese(kd)
        if pes:          # Tur 81: hesapta kullanılan set referans; kendi talep bağı (tek teklif) yerinde kalır
            for q in pes["ref"]["set"]["teklifler"]:
                if q["id"] not in durum or _DURUM_ONCELIK.index("onceki_referans") < _DURUM_ONCELIK.index(durum[q["id"]]):
                    durum[q["id"]] = "onceki_referans"
        neden, secilen, yol = T.bl.bag(kd)
        if neden is not None or not secilen or (pes and yol != "talep"):
            continue
        if yol == "onceki":
            ds = {q["id"]: "onceki_referans" for q in secilen}
        else:
            kaz = T.kazanan(conn, k, {"secilen": secilen, "yol": yol})
            sk = kazanan_tedarikci(*kaz)
            if sk is not None:
                ds = {q["id"]: "kazandi" if q["supplier_id"] == sk else "kaybetti" for q in secilen}
            elif kaz[0] == "teklif_vermemis":
                ds = {q["id"]: "kaybetti" for q in secilen}
            else:
                ds = {q["id"]: "belirsiz" for q in secilen}
            for q in secilen:
                siparis[q["id"]].add(k["order_no"])
        for qid, d in ds.items():
            if qid not in durum or _DURUM_ONCELIK.index(d) < _DURUM_ONCELIK.index(durum[qid]):
                durum[qid] = d
    if aralik:
        secili = [r for r in secili if r["quote_date"] and aralik[0] <= str(r["quote_date"])[:10] <= aralik[1]]
    secili.sort(key=lambda r: (str(r["quote_date"] or ""), r["id"]), reverse=True)
    data = []
    for r in secili:
        d = durum.get(r["id"], "baglanamadi")
        data.append({"teklif_id": r["id"], "tarih": str(r["quote_date"])[:10] if r["quote_date"] else None,
                     "firma_id": r["company_id"], "tesis_id": r["tesis_id"],
                     "tedarikci_id": r["supplier_id"], "tedarikci": r["supplier_name"],
                     "fiyat": r["price"], "birim": r["unit"] or None, "para_birimi": M.para_birimi(r["currency"]) or None,
                     "miktar": r["quantity"], "talep_no": r["internal_req_no"], "rfq_no": r["rfq_no"],
                     "vade_gun": I.vade_gun(r["odeme_kosulu"]), "odeme_kosulu": r["odeme_kosulu"],
                     "durum": d, "durum_adi": URUN_TEKLIF_DURUMLARI[d],
                     "siparisler": sorted(x for x in siparis.get(r["id"], ()) if x)[:5]})
    tesis_svc.satir_etiketle(conn, data)
    sayac = {k: 0 for k in _DURUM_ONCELIK}
    for x in data:
        sayac[x["durum"]] += 1
    basis.update({"sayac": sayac, "toplam": len(data),
                  "para_birimleri": sorted({x["para_birimi"] for x in data if x["para_birimi"]}),
                  "birimsiz_teklif": sum(1 for x in data if not x["birim"]),
                  "fiyatsiz_teklif": sum(1 for x in data if not (x["fiyat"] and x["fiyat"] > 0)),
                  # Tur 45-E: durum bağı yalnız kapsamdaki evrak tiplerinin alımından (teklif listesi kısılmaz)
                  "evrak_kapsami": teklif_evrak_ozeti(evrak, n_evrak_disi, 1)})
    return {"urun": urun, "data": data, "total": len(data), "basis": basis}


_FIYAT_TOLERANS = 0.01      # quotes.PRICE_MATCH_TOL ile aynı (%1)


def diger_teklif_alanlari(it: dict, ayni: list, secq, esleme=None, tum=None, kazanan=None) -> dict:
    """Kalemin seçilen HARİÇ teklif özeti (Tur 41 A). "Diğer" = rakip (Tur 81-B, TEK kural `rakip_teklifler`: kazanan ya da
    sipariş tedarikçisinin kimliği/VKN'si dışı). Vade, teklifin Ödeme koşulundan TEK çeviriciyle (icgoru.vade_gun — sipariş
    vadesiyle aynı kural)."""
    from app.services.analytics import icgoru as I
    up = it["unit_price"]
    benzer_ad = None
    guven = parmak_ad = None
    if kazanan is not None:                      # çağıran (tasarruf) kazanan_durumu'nu zaten hesapladı
        durum, x = kazanan
    else:
        durum, x = (None, None) if secq is not None else kazanan_durumu(it, ayni if tum is None else tum)
    if durum is None and secq is not None:
        sid, eslesme = secq["supplier_id"], "tedarikci"
    elif durum in ("tedarikci", "vkn"):          # kazanan teklif vermiş (başka para birimi/birim ya da başka kayıt)
        sid, eslesme = x["supplier_id"], durum
    elif durum == "parmak_izi":                  # kazananın teklifi farklı kayıtla, fiyat parmak iziyle bulundu
        sid, eslesme = x[0], "parmak_izi"
        guven = "yuksek" if x[1] >= 2 else "dusuk"
        parmak_ad = next((q["supplier_name"] for q in (tum or ayni) if q["supplier_id"] == x[0]), None)
    elif durum == "belirsiz":                    # parmak izi birden çok firmada tutuyor
        sid, eslesme = None, "belirsiz"
    elif durum == "ad_benzer":
        sid, eslesme, benzer_ad = None, "ad_benzer", ", ".join(x)
    elif durum == "teklif_vermemis":             # talebin tüm teklifleri "diğer"
        sid, eslesme = None, "teklif_vermemis"
    else:                                        # kazanan bilinmiyor: fiyat örtüşmesi (quotes.py kazanan kuralı)
        hits = {q["supplier_id"] for q in ayni if q["supplier_id"] is not None and fiyat_ortusur(up, q["price"])}
        sid, eslesme = (next(iter(hits)), "fiyat") if len(hits) == 1 else (None, "belirsiz" if hits else "yok")
    bos = {"secilen_eslesme": eslesme, "diger_tedarikci": None, "diger_fiyat": None, "diger_vade": None,
           "diger_vade_n": 0, "diger_vade_okunamayan": 0, "ort_tasarruf": None, "ort_tasarruf_try": None,
           "diger_birim_yok": False, "secilen_benzer_ad": benzer_ad, "secilen_guven": guven,
           "secilen_parmak_tedarikci": parmak_ad, "diger_ham": None}
    if eslesme in ("belirsiz", "yok", "ad_benzer"):
        return bos
    # TEK birim kuralı (M.teklif_birimi_uyar): sipariş birimi bilinmiyorsa diğer teklif ortalaması "birim bilinmiyor →
    # veri yok" (sayılır); birimi boş ya da farklı birimli teklif diğerlerine girmez.
    ub = M.birim(it["unit"], esleme)
    if not ub:
        return {**bos, "diger_birim_yok": True}
    eniyi = {}
    for q in kazanan_rakipleri(ayni, it, (durum, x), sid):
        if not M.teklif_birimi_uyar(ub, q["unit"], esleme):
            continue
        o = eniyi.get(tedarikci_anahtari(q))       # aynı VKN'li iki kayıt tek tedarikçi: en iyi teklifi bir kez sayılır
        if o is None or (q["price"], _ters_tarih(q["quote_date"]), -q["id"]) < (o["price"], _ters_tarih(o["quote_date"]), -o["id"]):
            eniyi[tedarikci_anahtari(q)] = q
    if not eniyi:
        return {**bos, "diger_tedarikci": 0}
    fiyat = sum(q["price"] for q in eniyi.values()) / len(eniyi)
    vadeler = [I.vade_gun(q.get("odeme_kosulu")) for q in eniyi.values()]
    okunur = [v for v in vadeler if v is not None]
    fark = (fiyat - up) * it["quantity"]
    return {**bos, "diger_tedarikci": len(eniyi), "diger_fiyat": M.fiyat_yuvarla(fiyat),
            "diger_vade": round(sum(okunur) / len(okunur), 2) if okunur else None, "diger_vade_n": len(okunur),
            "diger_vade_okunamayan": len(vadeler) - len(okunur), "ort_tasarruf": round(fark, 2),
            "ort_tasarruf_try": round(fark * it["kur"], 2) if it["kur"] is not None else None,
            "diger_ham": diger_ham(eniyi.values())}


def diger_ham(qs) -> Optional[dict]:
    """Tur 91-B: diğer tekliflerden TL karşılığıyla çevrilenlerin özeti (ekranın küçük eki "(4,10 USD)") ya da None (hiçbiri
    çevrilmedi: yanıt birebir eski). Tek para birimi ve hepsi çevriliyse orijinal ortalama fiyat; değilse yalnız sayı/PB."""
    qs = list(qs)
    cev = [q for q in qs if q.get("ham_pb")]
    if not cev:
        return None
    pbler = sorted({q["ham_pb"] for q in cev})
    tek = len(pbler) == 1 and len(cev) == len(qs)
    return {"cevrilen": len(cev), "para_birimleri": pbler,
            "fiyat": M.fiyat_yuvarla(sum(q["ham_fiyat"] for q in cev) / len(cev)) if tek else None,
            "para_birimi": pbler[0] if tek else None,
            "notlar": [M.teklif_kur_metni(q) for q in cev]}
