"""
Ortak metrik tanımları — kırmızı çizgi 1 "pano yalan söylemez" (Tur 4 M1, KAPI emri Madde 1).

KUR ÇEVRİMİ (tek kural — `spend_sql`): TL/TRY (para birimi boşsa TL sayılır, mevcut kural) tutar olduğu
gibi; diğer para birimleri tutar × KALEMİN kuru (T17C: kur satır düzeyinde — `kalem_pb_sql` / `kalem_kur_sql`). Kur boş ya da ≤1,0 ise (T30A: ters kur dahil; içe aktarma kur yokken 1,0
yazar — importer) "KUR YOK": satır tutara GİRMEZ (NULL), `missing_rate` olarak sayılır. Eski
`COALESCE(exchange_rate, 1.0)` kalkanı döviz tutarını TL gibi toplardı (sessiz yalan).

VERİ TARİHİ: "bugün" yerine verideki en son sipariş dönem tarihi (`ref_date`; sipariş tarihi, yoksa onay tarihi — T24A). Gerekçe: veri Excel
dökümüdür; `now()` ile yaş hesaplamak döküm eskidikçe her siparişi yaşlandırır.

Eşikler `settings` tablosundan okunur (anahtar yoksa varsayılan) — PUT /api/settings/{anahtar}
{"value": ...} ile değişir; kullanılan değer her yanıtın basis'inde yazılır.
"""
import json
import math
import re
from functools import lru_cache
from typing import Dict, Optional

from app.filters import aktif_alanlar, aktif_secim, kalem_suzgec_sql, po_filter

# ─── T27A: PARA BİRİMİ TANIMA — tek yapılandırma listesi, tek normalleştirme (Python ↔ SQL birebir) ─────────────
# Para birimi karşılaştırması TEK kural (denetim M1b S5 → T27A): değer kırpılır, Türkçe küçük harf + ASCII büyütülür;
# nokta ve boşluk atılmış ANAHTAR aşağıdaki eş anlamlı listesinde varsa o koda iner (TL varyantları → 'TL', '$'/
# 'DOLAR' → 'USD' …). Boş / NULL → 'TL' (kural: 'para birimi boşsa TL'). Listede olmayan değer OLDUĞU GİBİ (büyük
# harf) DÖVİZ sayılır — sessiz TL kabul YOK; kur yoksa 'kur yok' olur. Kur çevrimi (spend_sql), kur yok sayacı
# (rate_missing_sql), gruplama (para_birimi_sql / para_birimi), süzgeçler ve içe aktarma (importer) bunu kullanır.
# Liste YAPILANDIRMADIR (ERP/şirket adı yok): yeni yazım buraya eklenir, kod değişmez.
YEREL_PB = "TL"
PARA_BIRIMI_ESANLAMLARI = {
    "TL":  ("TL", "TRY", "TRL", "YTL", "₺", "T.L.", "TÜRK LİRASI", "TURK LIRASI", "TÜRK LİRA", "YENİ TÜRK LİRASI"),
    "USD": ("USD", "$", "US$", "US DOLLAR", "DOLAR", "ABD DOLARI", "AMERİKAN DOLARI"),
    "EUR": ("EUR", "€", "EURO", "AVRO"),
    "GBP": ("GBP", "£", "STERLİN", "İNGİLİZ STERLİNİ", "POUND"),
    "CHF": ("CHF", "İSVİÇRE FRANGI"),
    "JPY": ("JPY", "¥", "YEN"),
}
# Türkçe küçük harfler (SQLite UPPER yalnız ASCII büyütür — iki taraf AYNI tabloyu uygular; İ/ı/i → I)
_PB_HARF = (("ı", "I"), ("i", "I"), ("İ", "I"), ("ü", "Ü"), ("ş", "Ş"), ("ğ", "Ğ"), ("ç", "Ç"), ("ö", "Ö"))


def _pb_buyuk(s: str) -> str:
    for a, b in _PB_HARF:
        s = s.replace(a, b)
    return "".join(ch.upper() if "a" <= ch <= "z" else ch for ch in s)


def _pb_anahtar(s: str) -> str:
    return _pb_buyuk(s).replace(".", "").replace(" ", "")


_PB_KANONIK = {_pb_anahtar(v): kod for kod, vs in PARA_BIRIMI_ESANLAMLARI.items() for v in vs}
_PB_HIZLI = {a: kod for kod, vs in PARA_BIRIMI_ESANLAMLARI.items() for a in vs if _pb_anahtar(a) == a}
_ISO_KOD = re.compile(r"[A-Z]{3}")


def pb_kod_sql(expr: str) -> str:
    """`para_birimi`nin BİREBİR SQL eşi — ham para birimi ifadesi → kanonik kod ('TL', 'USD', bilinmeyen: büyük harf)."""
    u = f"TRIM(COALESCE({expr},''))"
    for a, b in _PB_HARF:
        u = f"REPLACE({u},'{a}','{b}')"
    u = f"UPPER({u})"
    k = f"REPLACE(REPLACE({u},'.',''),' ','')"
    whens = " ".join(f"WHEN '{a}' THEN '{kod}'" for a, kod in _PB_KANONIK.items())
    yavas = f"(CASE WHEN {u} = '' THEN '{YEREL_PB}' ELSE (CASE {k} {whens} ELSE {u} END) END)"
    # Hız (ölçüldü: gerçek 21,6 bin kalemde 11 ms → 158 ms): değer zaten temiz yazımsa (içe aktarma kırpıp büyütür)
    # REPLACE zinciri hiç çalışmaz — sonuç aynı (temiz yazımın anahtarı kendisidir), yalnız yol kısalır.
    hizli = " ".join(f"WHEN '{a}' THEN '{kod}'" for a, kod in _PB_HIZLI.items())
    return f"(CASE {expr} {hizli} ELSE {yavas} END)"


PB_NORMAL_SQL = pb_kod_sql("{po}.currency")
LOCAL_SQL = f"({PB_NORMAL_SQL} = '{YEREL_PB}')"
KUR_KURALI = ("TL (TL/TRY/₺ … yazımları) tutar olduğu gibi; diğer para birimi tutar × kalemin (satırın) kendi kuru. "
              "Döviz kuru boş ya da ≤1,0 ise 'kur yok / geçersiz' (≤1,0: ters yazılmış olabilir) — tutara GİRMEZ, "
              "missing_rate'te sayılır, hariç kalan tutar para birimi cinsinden kur_yok_tutar'da (kardeş satırın kuru "
              "kullanılmaz; TL karşılığı tahmin edilmez).")
# T30A (karar 3, 2026-10-02): döviz satırında kur ≤ KUR_ALT_SINIR GEÇERSİZ — 'kur yok' ile AYNI dayanakta,
# toplama GİRMEZ (27-A'da 0,87 gibi ters kurlu satır toplama o kurla giriyordu). Eski kural (boş/≤0/1,0) bunun alt
# kümesidir. TOPLAM kuralı bu basit eşiktir (sorguya medyan girmez); medyandan KUR_SUPHE_KAT kat sapma yalnız içe
# aktarma SAĞLAMASINDA uyarıdır. Python eşi: kur_gecerli / kur_durumu (tek yer).
KUR_ALT_SINIR = 1.0
KUR_SUPHE_KAT = 5.0


def fiyat_yuvarla(v):
    """Tur 90-C (KAPI): JSON'daki birim fiyat yuvarlaması — en az 6 ondalık; daha küçük değerde 6 anlamlı basamak
    (0,0000321 3,2e-05'e düşmez). Kayan nokta gürültüsü (130,00000000001) yine temizlenir. None/0 olduğu gibi döner."""
    if v is None or v == 0 or not math.isfinite(v):
        return v
    return round(v, max(6, 5 - math.floor(math.log10(abs(v)))))


def kur_gecerli(kur) -> bool:
    """`kur_gecerli_sql`in BİREBİR Python eşi: döviz satırının kuru TL toplamına girer mi (kur > KUR_ALT_SINIR)."""
    return kur is not None and kur > KUR_ALT_SINIR


def kur_durumu(para_birimi_degeri, kur, medyan=None) -> str:
    """Satır kurunun durumu — 'gecerli' | 'yok' | 'supheli' (T30A, TEK yardımcı; sabit para birimi/ERP yok).
    Yerel (TL) satır her zaman 'gecerli' (kur kullanılmaz; kur=1 normal). Döviz: kur boş/≤0/1,0 → 'yok';
    0 < kur < KUR_ALT_SINIR → 'supheli' (toplama girmez); kur > sınır ama `medyan` verildiyse medyanın
    1/KUR_SUPHE_KAT'ından küçük ya da KUR_SUPHE_KAT katından büyük → 'supheli' (yalnız sağlama uyarısı — toplama
    girer; toplam kuralı `kur_gecerli`)."""
    if yerel_mi(para_birimi_degeri):
        return "gecerli"
    if kur is None or kur <= 0 or kur == 1.0:
        return "yok"
    if not kur_gecerli(kur):
        return "supheli"
    if medyan and (kur < medyan / KUR_SUPHE_KAT or kur > medyan * KUR_SUPHE_KAT):
        return "supheli"
    return "gecerli"


# ─── T17C: satır düzeyi para birimi / kur — TEK yardımcı ─────────────────────────────────────────────────────────────
# Kur ve para birimi order_items'ta (satır) saklanır. Kalemin para birimi NULL ise (göç öncesi / içe aktarma dışı
# yazılmış satır) sipariş değerleri geçerlidir; doluysa kalemin KENDİ kuru esastır — boş kur boş kalır, siparişin
# (son satırın) kuruyla DOLDURULMAZ. oi=None: kalemsiz (sipariş düzeyi) ifade — yalnız başlık/eski düzen için.
def kalem_pb_sql(po: str = "po", oi: Optional[str] = "oi") -> str:
    """Ham (normalleştirilmemiş) para birimi ifadesi."""
    return f"{po}.currency" if not oi else f"COALESCE({oi}.currency, {po}.currency)"


def kalem_kur_sql(po: str = "po", oi: Optional[str] = "oi") -> str:
    """Ham kur ifadesi (geçerlilik denetimi yok; `kur_gecerli_sql` ile sınanır)."""
    return (f"{po}.exchange_rate" if not oi
            else f"(CASE WHEN {oi}.currency IS NULL THEN {po}.exchange_rate ELSE {oi}.exchange_rate END)")


def _pb_normal(po: str, oi: Optional[str]) -> str:
    return pb_kod_sql(kalem_pb_sql(po, oi))


def _yerel(po: str, oi: Optional[str]) -> str:
    return f"({_pb_normal(po, oi)} = '{YEREL_PB}')"


def kur_gecerli_sql(po: str = "po", oi: Optional[str] = "oi") -> str:
    """Döviz kuru geçerli mi: kur > KUR_ALT_SINIR (NULL → hayır). T30A: eski koşul (>0 ve 1,0 değil) 0 < kur < 1 ters
    kurlu satırı geçerli sayıyordu; yeni eşik onu da 'kur yok / geçersiz' dayanağına alır. Python eşi `kur_gecerli`."""
    k = kalem_kur_sql(po, oi)
    return f"COALESCE({k} > {KUR_ALT_SINIR!r}, 0)"

AYARLAR = {
    # anahtar: (varsayılan, açıklama)
    "analiz_tek_kaynak_esik_tl": (50000.0, "tek kaynak riski: pencere içi harcama alt sınırı (TL, kur çevrimli)"),
    "analiz_tek_kaynak_min_siparis": (2, "tek kaynak riski: pencere içi en az sipariş sayısı"),
    "analiz_tek_kaynak_pencere_ay": (12, "tek kaynak riski: veri tarihinden geriye pencere (ay)"),
    "analiz_gecikme_esik_gun": (90, "gecikmiş sipariş: sipariş tarihinden (yoksa onaydan) bu yana gün (veri tarihine göre)"),
    "analiz_gec_fatura_esik_gun": (30, "geç fatura: stok girişinden bu yana gün (veri tarihine göre)"),
    "analiz_tasarruf_pencere_gun": (365, "tasarruf bulucu: talep bağı yoksa siparişin dönem tarihinden önceki teklif penceresi (gün)"),
    # Tur 42 L1 (karar 2026-10-07): talebinde teklif olmayan kalem → bu kadar gün önceki en yeni talebin teklif seti
    "onceki_teklif_gun": (30, "önceki teklif referansı: talebinde teklif olmayan kalemde siparişin dönem tarihinden önceki pencere (gün)"),
    # Tur 47 (karar 2026-10-09): miktar toleransı TEK eşik — tam teslim, fazla/eksik teslim, fatura miktar farkı.
    # Tarihli eşik YOK: değişince tüm raporlar yeni eşikle hesaplanır; değişiklik kaydı audit_log'da.
    "miktar_toleransi_yuzde": (20.0, "miktar toleransı (%): |gelen − sipariş| / sipariş bu oranı aşmazsa tam teslim; aşarsa fazla/eksik teslim"),
    # Tur 47 açık sipariş takibi: termini önümüzdeki bu kadar gün içinde olan açık kalem "termini yaklaşan"
    "termin_yaklasan_gun": (14, "açık sipariş takibi: termini veri tarihinden itibaren bu kadar gün içinde olan açık kalem 'termini yaklaşan'"),
    # Tur 74 (karar 2026-10-22): gecikme veri tarihine göre kalır; veri tarihi bugünden bu kadar günden ESKİYSE Özet ve
    # Açık siparişler üstünde "veri eski, yeni rapor yükleyin" şeridi (0 = kapalı)
    "veri_eski_gun": (7, "veri tazeliği: veri tarihi (son sipariş dönem tarihi) bugünden bu kadar günden eskiyse uyarı şeridi (0 = kapalı)"),
    "uyum_onaysiz_esik_tl": (500000.0, "süreç ve uyum: onay kaydı boş sipariş listesinin tutar alt sınırı (TL, kur çevrimli)"),
    # Tur 36-B (Mesaj 25 K8): sipariş Özet zaman çizelgesi — talep → sipariş olağanın (aynı tedarikçi + kategori medyanı)
    # bu katını AŞARSA dikkat
    "surec_olagan_esik_kat": (1.5, "süreç: talep → sipariş süresi olağanın (aynı tedarikçi + kategori medyanı) bu katını aşarsa dikkat"),
    "uyum_onay_hizi_min_siparis": (5, "süreç ve uyum: onay hızı sıralamasına girmek için onaylayanın en az sipariş sayısı"),
    # Tur 5 E2a — Tedarikçi portföyü (X5: eşik Ayarlar'dan)
    "analiz_hhi_yogun_esik": (2500.0, "tedarikçi portföyü: HHI bu değerin üstünde 'yoğun' (0–10.000)"),
    "analiz_kazanim_min_talep": (10, "tedarikçi portföyü: kazanım oranı en az bu kadar talebe teklif veren tedarikçide gösterilir"),
    "analiz_kazanim_esik_pct": (20.0, "tedarikçi portföyü: kazanım oranı bu yüzdenin altındaysa dikkat"),
    # Tur 7 M9 — Risk yapısal türleri (X5: eşik Ayarlar'dan; ekran eşiği yazar)
    "risk_kilit_kisi_pay_pct": (90.0, "risk · kilit kişi: firma × kategoride siparişlerin bu yüzdesinden fazlası tek kişide"),
    "risk_kilit_kisi_min_siparis": (10, "risk · kilit kişi: firma × kategoride en az sipariş sayısı"),
    "risk_oynak_cv_pct": (15.0, "risk · oynak tek kaynak: birim fiyat değişim katsayısı bu yüzdenin üstünde"),
    "risk_oynak_min_alim": (3, "risk · oynak tek kaynak: oynaklık için en az alım (10× şüpheli hariç)"),
    # Tur 36-E — Yönetici Göstergeleri (Mesaj 26: eşik Ayarlar'dan, (i)'de gösterilir)
    "yonetici_birlestirme_pencere_gun": (7, "birleştirme fırsatı: aynı firma + tedarikçi siparişleri bu gün sayılık "
                                            "takvim penceresinde gruplanır (7 = Pazartesi başlangıçlı hafta, 1 = aynı gün)"),
    "yonetici_seri_onay_dakika": (1, "seri onay: aynı onaylayanın onayları bu kadar dakikalık pencerede sayılır "
                                     "(dakika çözünürlüğü; 1 = aynı dakika)"),
    "yonetici_seri_onay_min_onay": (5, "seri onay: pencerede en az bu kadar sipariş onayı varsa seri sayılır"),
    # Veri girişi (karar 2026-10-04): fatura birim fiyatı ↔ sipariş birim fiyatı; nakliye kalemi penceresi
    "fatura_birim_fiyat_esik_pct": (1.0, "fatura birim fiyat farkı: fatura birim fiyatı sipariş birim fiyatından bu "
                                         "yüzdeden FAZLA saparsa fark sayılır"),
    # Tur 89 (karar 2026-11-12, "bu analizde sıfır hata"): Canias fatura br satırın KENDİ miktar/birimine göre yazılır;
    # oran bu bandın dışındaysa karşılaştırma anlamsız (1 × toplam, dönemlik hizmet, koli/kg) → birim/tutar uyumsuz
    "fatura_fark_bandi": (2.0, "fatura fiyat farkı güvenilir bandı (kat): fatura br ÷ sipariş br (TL faturada ÷ kur) "
                               "1/kat ile kat arasındaysa (sınırlar dahil) fiyat farkı sayılır; dışı birim/tutar uyumsuz "
                               "— toplama girmez, ayrı sayılır (en az 1,1, en çok 100 kat; boş → varsayılan)"),
    # Tur 90-B (karar 2026-11-16, "döviz farklarını fark sayıyor"): fatura günü kuru BİLİNMEYEN TL faturalı dövizli kalem
    # fiyat farkına girmez ("kur farkı olabilir"); yalnız oran kalem kuruyla bu yüzde içindeyse karşılaştırılır
    "fatura_kur_tolerans_pct": (3.0, "fatura günü kuru bilinmeyen TL faturalı dövizli kalem: fatura br ÷ (sipariş br × "
                                     "kalem kuru) 1'den en çok bu yüzde saparsa kalem kuruyla karşılaştırılır; aşarsa "
                                     "'kur farkı olabilir' — fiyat farkına girmez, ayrı sayılır (0–25; boş → varsayılan)"),
    "nakliye_pencere_gun": (15, "ayrı nakliye: siparişle aynı tedarikçiden, sipariş tarihinden ± bu kadar gün içindeki "
                                "nakliye kalemi o siparişin ayrı nakliyesi sayılır (aynı siparişteki nakliye kalemi her zaman)"),
}
# Onay sınırı (bölünmüş sipariş) AYARLAR'da DEĞİL: varsayılanı yoktur — `onay_siniri` (genel) ve `onay_siniri:<firma>`
# ayarlanmamışsa kart kilitli kalır (app/services/analytics/uyum.py onay_sinirlari).


def hhi_degeri(tutarlar) -> Optional[float]:
    """HHI = Σ (pay %)² (0–10.000) — pozitif tutarlar üzerinden; toplam ≤ 0 → None (veri yok, 0 DEĞİL).
    Tedarikçi portföyü (kategori kök grubu) ve firma yoğunlaşması AYNI fonksiyonu kullanır."""
    xs = [float(v) for v in tutarlar if v is not None and v > 0]
    top = sum(xs)
    return sum((v / top * 100) ** 2 for v in xs) if top > 0 else None


IPTAL_DEGERI = "iptal"


def iptal_disi(oi: str = "oi") -> str:
    """İPTAL KALEM tek tanımı (T13D) — kalem takma adıyla. IPTAL_DISI = iptal_disi("oi")."""
    return f"({oi}.line_status IS NULL OR {oi}.line_status != '{IPTAL_DEGERI}')"


def siparis_iptal_degil_sql(po: str = "po") -> str:
    """Sipariş düzeyi iptal kuralı (Tur 41 D) — `siparis_sayisi_sql` ile AYNI küme: iptal dışı en az bir kalemi olan
    ya da hiç kalemi olmayan (başlık) sipariş. Tamamı iptal sipariş tarih/üyelik/veri tarihi kaynağı olmaz."""
    return (f"(EXISTS (SELECT 1 FROM order_items oi_ip WHERE oi_ip.order_id = {po}.id AND {iptal_disi('oi_ip')}) "
            f"OR NOT EXISTS (SELECT 1 FROM order_items oi_ip WHERE oi_ip.order_id = {po}.id))")


# ─── SAYIM — TEK YARDIMCI (Tur 17 H2; Tur 15B IPTAL_DISI kuralı) ─────────────────────────────────────────────
# Sipariş / kalem SAYISI iptal kalem dışıdır: kalemi yalnız iptal olan sipariş sayılmaz; kalemsiz sipariş başlığı
# (LEFT JOIN, oi NULL) sayılır. Kırılım toplamı = Özet. Sayım yapan her uç bu ifadeleri (ya da Python eşi `sayim`)
# kullanır; tests/test_tur17b_metrik_tanimlari.py kırılım toplamını Özet'le karşılaştırır.
def siparis_sayisi_sql(po: str = "po", oi: str = "oi") -> str:
    return f"COUNT(DISTINCT CASE WHEN {iptal_disi(oi)} THEN {po}.id END)"


def kalem_sayisi_sql(oi: str = "oi") -> str:
    return f"COALESCE(SUM(CASE WHEN {oi}.id IS NOT NULL AND {iptal_disi(oi)} THEN 1 ELSE 0 END), 0)"


def tedarikci_sayisi_sql(po: str = "po", oi: str = "oi") -> str:
    """Ürün TEDARİKÇİ SAYISI — TEK tanım (Tur 90-D): iptal kalem dışı (IPTAL_DISI), boş tedarikçi sayılmaz. Ürünler satırı
    (Python eşi: iptal dışı kalemlerin tedarikçi kümesi), Pareto/Kraljic ve şirket geneli kapsam sayımı
    (kapsam_tedarikci_sayilari) aynı kural — süzgeçli ve süzgeçsiz sayı aynı kümeden."""
    return f"COUNT(DISTINCT CASE WHEN {iptal_disi(oi)} THEN {po}.supplier_id END)"


def sayim(kalemler, siparis_anahtari: str = "order_id") -> tuple:
    """`siparis_sayisi_sql` / `kalem_sayisi_sql`in Python eşi → (sipariş, kalem); iptal kalem sayılmaz."""
    xs = [k for k in kalemler if k.get("line_status") != IPTAL_DEGERI]
    return len({k[siparis_anahtari] for k in xs}), len(xs)


def kur_yok_kalem(k) -> bool:
    """`rate_missing_sql`in Python eşi (Tur 15B) — yüklenmiş kalem sözlüğü (`kur` = spend_sql("1.0"): yerel 1,0, geçerli
    kur, yoksa None; `line_status`). İPTAL kalem kur yok SAYILMAZ (DENETIM-14H-B 3b). Fiyat analizlerinin kur sayaçları
    `x["kur"] is None` yerine bunu kullanır."""
    return k.get("kur") is None and k.get("line_status") != IPTAL_DEGERI


_KALEM_TUTARI = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)\.amount_(?:excl|incl)_tax")


_KENDILIGINDEN = "?"   # spend_sql: kalem takma adı tutar ifadesinden (yoksa 'oi'); oi=None → kalemsiz (sipariş düzeyi)


def spend_sql(amount: str = "oi.amount_excl_tax", po: str = "po", oi: Optional[str] = _KENDILIGINDEN,
              _iptal: str = "NULL") -> str:
    """Kur çevrimli (TL) tutar ifadesi; kur yoksa NULL.
    T13D2 (KAPI 2026-09-29): İPTAL kalem harcama DEĞİLDİR. Tur 41 D (kırmızı çizgi 1): tutarı NULL — 0 değil; 0 iken
    kur yok/tutar boş kümeye eklenen iptal kalem toplamı "veri yok" yerine 0 gösteriyordu. "Kur yok"/"tutar boş"
    SAYIMI bu ifadeden yapılmaz (rate_missing_sql + IPTAL_DISI); toplam = SUM → iptal hiçbir toplama girmez.
    Kalem takma adı tutar ifadesinden alınır ('oi2.amount_excl_tax' → oi2); kalem tutarı olmayan ifadede (kur çarpanı
    '1.0') uygulanmaz. Sipariş/kalem SAYILARI bu ifadeden etkilenmez; sayım yapan uç kendi IPTAL_DISI koşulunu koyar."""
    m = _KALEM_TUTARI.fullmatch(amount.strip())
    iptal = f"WHEN NOT {iptal_disi(m.group(1))} THEN {_iptal} " if m else ""
    # T17C: kalem takma adı = açık `oi` > tutar ifadesindeki takma ad > 'oi' (kur çarpanı '1.0' çağrıları); oi=None →
    # kalemsiz ifade (yalnız sipariş başlığı: eski düzen / birim testleri)
    ka = (m.group(1) if m else "oi") if oi == _KENDILIGINDEN else oi
    k = kalem_kur_sql(po, ka)
    return (f"(CASE {iptal}WHEN {_yerel(po, ka)} THEN {amount} "
            f"WHEN {kur_gecerli_sql(po, ka)} THEN {amount} * {k} END)")


def kalem_tl_sql(amount: str = "oi.amount_excl_tax", po: str = "po", oi: Optional[str] = _KENDILIGINDEN) -> str:
    """SATIR düzeyi kalem TL'si — Python'a kalem listesi yükleyen sorgular için (icgoru/uyum/nakliye/çekmece). İptal
    kalem 0 (T13D2 eski anlamı): bu katmanda `tl is None` = "kur yok / tutar boş" sayacıdır; iptal oraya düşmez.
    TOPLAMA (SUM) GİRMEZ — SQL toplamı spend_sql ile (iptal NULL); Python toplamı iptali ayrıca dışlar (_tl_topla)."""
    return spend_sql(amount, po, oi, _iptal="0")


def harcama_toplam_sql(amount: str = "oi.amount_excl_tax", po: str = "po") -> str:
    """Kur çevrimli TOPLAM — "veri yok" güvenli (Tur 17 düşük madde). spend_sql iptal kalemi NULL sayar (toplama
    girmez; satır düzeyinde 0 isteyen kalem_tl_sql'dir). Düz SUM yine de iptal dışı TL tutarı bilinmeyen kümede (ör.
    yalnız iptal + kur yok kalem) güvenli değildir: iptal dışı en az bir kalemin TL tutarı biliniyorsa SUM, yoksa NULL
    (veri yok) — 0 değil."""
    m = _KALEM_TUTARI.fullmatch(amount.strip())
    sp = spend_sql(amount, po)
    if not m:
        return f"SUM({sp})"
    return (f"(CASE WHEN SUM(CASE WHEN {iptal_disi(m.group(1))} AND {sp} IS NOT NULL THEN 1 ELSE 0 END) > 0 "
            f"THEN SUM({sp}) END)")


def tr_sayi(v, ondalik: int = 0) -> str:
    """Türkçe sayı biçimi (tanım/basis metinleri için): binlik '.', ondalık ',' — 50000 → '50.000',
    1234.5 (ondalik=2) → '1.234,50'. None → '—'."""
    if v is None:
        return "—"
    s = f"{float(v):,.{int(ondalik)}f}"
    return s.replace(",", "_").replace(".", ",").replace("_", ".")


def para_birimi_sql(po: str = "po", oi: Optional[str] = "oi") -> str:
    """Normalleştirilmiş para birimi: kur kuralıyla AYNI yerel tanım (TL/TRY/boş → 'TL'), diğerleri büyük harf.
    Para birimi başına ayrı hesaplarda (fiyat ortalaması, tasarruf) grup anahtarıdır. T17C: kalem düzeyi (`oi`);
    kendi `currency` sütunu olan tablo (teklif `q`) ya da sipariş başlığı için oi=None."""
    return _pb_normal(po, oi)          # T27A: kanonik kod doğrudan (yerel → 'TL')


def yerel_degil_sql(po: str = "po", oi: Optional[str] = "oi") -> str:
    """Döviz satırı mı (yerel tanımın tersi — aynı normalleştirme; T17C kalem düzeyi)."""
    return f"(NOT {_yerel(po, oi)})"


@lru_cache(maxsize=4096, typed=True)   # saf fonksiyon: aynı girdi aynı çıktı (T17D hız)
def para_birimi(v) -> str:
    """para_birimi_sql'in BİREBİR Python eşi (teklif para birimi de bununla normalleşir; sipariş ile
    teklif aynı kuralla karşılaştırılır)."""
    u = _pb_buyuk(str(v).strip()) if v is not None else ""
    if not u:
        return YEREL_PB
    return _PB_KANONIK.get(_pb_anahtar(u), u)


def yerel_mi(v) -> bool:
    """Para birimi yerel (TL) mi — `_yerel` SQL ifadesinin Python eşi (içe aktarma da bunu kullanır)."""
    return para_birimi(v) == YEREL_PB


def para_birimi_taninir(v) -> bool:
    """Değer tanınıyor mu: boş (TL kuralı), eş anlamlı listesinde ya da ISO biçimli 3 harfli kod. Tanınmayan değer
    yine DÖVİZ sayılır (sessiz TL değil); içe aktarma sağlaması onu uyarı olarak gösterir."""
    k = para_birimi(v)
    return k in PARA_BIRIMI_ESANLAMLARI or bool(_ISO_KOD.fullmatch(k))


def kur_yok_tutar(conn, kapsam_sql: str, params=(), amount: str = "oi.amount_excl_tax") -> list:
    """Kur yok yüzünden TL toplamına GİRMEYEN tutar — para birimi kırılımıyla, KENDİ para biriminde (T27A, TEK hesap:
    Özet / Mali işler / Excel dayanakları bunu çağırır). `kapsam_sql`: `FROM … WHERE …` (po, oi takma adlı; kur yok
    koşulunu İÇERMEZ). TL karşılığı VERİLMEZ (kur bilinmiyor; tahmin yazılmaz). Tutarı boş kalem `kalem`de sayılır,
    tutara girmez; kümede kalem yoksa boş liste."""
    rows = conn.execute(f"""
        SELECT {para_birimi_sql()} AS pb, SUM({amount}) AS tutar, COUNT(*) AS kalem
        {kapsam_sql} AND oi.id IS NOT NULL AND {rate_missing_sql()}
        GROUP BY pb ORDER BY pb
    """, list(params)).fetchall()
    return [{"para_birimi": r[0], "tutar": None if r[1] is None else round(r[1], 2), "kalem": r[2]} for r in rows]


def kur_yok_metni(kalemler: list) -> str:
    """'2.061,22 USD · 5 EUR' — kur_yok_tutar'ın metin hâli (Excel/basis notları); boşsa ''."""
    return " · ".join(f"{tr_sayi(x['tutar'], 2) if x['tutar'] is not None else 'tutar yok'} {x['para_birimi']}"
                      for x in kalemler)


_HARF = "A-Za-zÇĞİÖŞÜçğıöşü"
_HARF_E_DISI = "A-DF-Za-df-zÇĞİÖŞÜçğıöşü"
BIRIM_KURALI = ("ölçü birimi: boşluk kırpılmış, büyük harf; harf içermeyen değer (ör. sayı) ve bilimsel gösterimli "
                "sayı (rakam + yalnız e/E harfi, ör. '1e-09') birim sayılmaz → bilinmiyor (''). Gerekçe: gerçek "
                "veride içe aktarma birim fiyatını birim sütununa yazmış")


# Tur 42 (K2): BİRİM EŞLEME — yöneticinin Ayarlar'da kurduğu eş birim grupları ("ADET = AD"). Kayıt kod sözlüğü
# tablosunda (`code_dictionary`, alan BIRIM_ESLEME_ALANI; code = normalleşmiş birim, label = kanonik birim) — YENİ tablo
# yok; geri dönüşte korunur (backup.PRESERVED_TABLES). Koda sabit birim sözlüğü YOK (evrensel sütun): eşleme yoksa
# kural bugünküyle BİREBİR. Zincir kurulmaz (kanonik başka birime bağlanmaz — settings_ doğrular), tek adım çözülür.
BIRIM_ESLEME_ALANI = "~birim_esleme"
BIRIM_ESLEME_KURALI = ("yöneticinin tanımladığı eş birimler (Ayarlar · Birim eşleme) kanonik birime çevrilir "
                       "(ör. ADET → AD); eşleme yoksa birim olduğu gibi")


def birim_ham_sql(oi: str = "oi") -> str:
    """Eşleme ÖNCESİ ölçü birimi (BIRIM_KURALI). Birimdir ⇔ harf var VE (e/E dışı harf var YA DA rakam yok).
    Yalnız Birim eşleme ekranı (veride geçen birimler) kullanır; HESAPLAR birim_sql'i kullanır."""
    u = f"TRIM(COALESCE({oi}.unit, ''))"
    return (f"(CASE WHEN {u} GLOB '*[{_HARF}]*' AND ({u} GLOB '*[{_HARF_E_DISI}]*' OR NOT {u} GLOB '*[0-9]*') "
            f"THEN UPPER({u}) ELSE '' END)")


def birim_sql(oi: str = "oi") -> str:
    """Ölçü birimi grup anahtarı — TEK birim kuralı: BIRIM_KURALI + BIRIM_ESLEME_KURALI (eş birim → kanonik).
    Python eşi birim(v, birim_eslemesi(conn))."""
    h = birim_ham_sql(oi)
    return (f"COALESCE((SELECT be.label FROM main.code_dictionary be WHERE be.field = '{BIRIM_ESLEME_ALANI}' "
            f"AND be.code = {h}), {h})")


def birim_eslemesi(conn) -> Dict[str, str]:
    """{normalleşmiş birim: kanonik birim} — birim_sql'in okuduğu kayıtların AYNISI (Python hesapları için)."""
    return {r[0]: r[1] for r in conn.execute(
        "SELECT code, label FROM main.code_dictionary WHERE field = ?", (BIRIM_ESLEME_ALANI,))}


# Tur 41 (denetim bulgu 4 + şüphe 1): TEK birim kuralı — miktar/birim fiyat/teklif ortalaması aynı ölçü biriminde.
# Birimi bilinmeyen ('' — BIRIM_KURALI) kalem varsa "birim_yok"; birden çok birim "birim_karisik". Motor
# (rapor_motoru._olcu_birimleri_ekle), dönem özeti ürün satırı ve diğer teklif ortalaması (tasarruf) aynı yardımcıyı
# kullanır; anahtar metne rapor_motoru.MIKTAR_NEDENLERI ile çevrilir.
def birim_nedeni(bos_var: bool, farkli: int) -> Optional[str]:
    """Birim kümesinin durumu: boş birim varsa "birim_yok", birden çok birim "birim_karisik", tek birim None."""
    return "birim_yok" if bos_var else "birim_karisik" if farkli > 1 else None


def birimler_nedeni(birimler) -> Optional[str]:
    """`birim()` ile normalleşmiş birim dizisinden birim_nedeni (boş küme: None — kalem yokluğu ayrıca söylenir)."""
    bs = list(birimler)
    return birim_nedeni(any(not b for b in bs), len({b for b in bs if b}))


def teklif_birimi_uyar(siparis_birimi: str, teklif_birimi, esleme: Optional[Dict[str, str]] = None) -> bool:
    """Teklif, siparişle kıyaslanabilir mi: ikisinin de birimi bilinir VE aynı (eşleme sonrası). Birimi boş teklif
    birimli siparişle, birimi boş sipariş hiçbir teklifle eşleşmez (çağıran "birim_yok" sayar). `siparis_birimi`
    çağıranın birim(…, esleme) sonucudur."""
    return bool(siparis_birimi) and birim(teklif_birimi, esleme) == siparis_birimi


def birim(v, esleme: Optional[Dict[str, str]] = None) -> str:
    """birim_sql'in BİREBİR Python eşi. `esleme` = birim_eslemesi(conn) (verilmezse eşleme öncesi birim)."""
    h = _birim_ham(v)
    return esleme.get(h, h) if (esleme and h) else h


@lru_cache(maxsize=4096, typed=True)   # saf fonksiyon: aynı girdi aynı çıktı (T17D hız)
def _birim_ham(v) -> str:
    """birim_ham_sql'in BİREBİR Python eşi (SQLite UPPER yalnız ASCII harfi büyütür; burada da öyle)."""
    s = "" if v is None else str(v).strip()
    if not re.search(f"[{_HARF}]", s):
        return ""
    if not re.search(f"[{_HARF_E_DISI}]", s) and re.search("[0-9]", s):
        return ""                                   # bilimsel gösterimli sayı: 1e-09, 1E+03
    return "".join(ch.upper() if "a" <= ch <= "z" else ch for ch in s)


def rate_missing_sql(po: str = "po", oi: Optional[str] = "oi") -> str:
    """Satır 'kur yok' mu (döviz + kur boş ya da ≤1,0 — T30A: ters/şüpheli kur da burada). İPTAL kalem kur yok SAYILMAZ (spend_sql onu 0 sayar; DENETIM-14H-B
    3b) — TEK tanım: karşılaştır, toplu analiz, ürün listesi, veri düzeltme bu ifadeyi (ya da Python eşi
    icgoru._tl_topla'yı) kullanır. `oi` kalem takma adı; LEFT JOIN'de kalemsiz satırda (NULL) koşul değişmez.
    oi=None: kalemsiz SİPARİŞ düzeyi kur geçerliliği (ör. teklif kuru) — iptal koşulu eklenmez."""
    iptal = f" AND {iptal_disi(oi)}" if oi else ""
    return f"(NOT {_yerel(po, oi)} AND NOT {kur_gecerli_sql(po, oi)}{iptal})"


def ayar(conn, key: str):
    """settings değerini (sayı) okur; yoksa/bozuksa varsayılan. Dönüş türü varsayılanın türü."""
    default = AYARLAR[key][0]
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    if row is None or row[0] in (None, ""):
        return default
    try:
        f = float(str(row[0]).strip().strip('"'))
        if not math.isfinite(f):
            return default
        v = type(default)(f)
    except (TypeError, ValueError, OverflowError):
        return default
    return v if v >= 0 else default


def miktar_toleransi(conn) -> float:
    """Tur 47: miktar toleransı ORAN olarak (0,20 = %20). TEK okuma yeri — tam teslim, fazla/eksik teslim ve fatura miktar
    farkı bunu kullanır; rapor dayanağı `tolerans_metni` ile eşiği yazar."""
    return float(ayar(conn, "miktar_toleransi_yuzde")) / 100.0


def tolerans_metni(conn) -> str:
    return f"miktar toleransı %{tr_sayi(ayar(conn, 'miktar_toleransi_yuzde'), 0)}"


def ref_date(conn, flt: str = "", params=()) -> Optional[str]:
    """Veri tarihi: süzgeçteki en son sipariş DÖNEM tarihi (sipariş tarihi, yoksa onay tarihi; YYYY-MM-DD). Veri yoksa None."""
    # Tur 41 D: tamamı iptal sipariş de veri tarihini belirler (verinin tazeliği) — iptalsiz kural KAPI kararında
    # (RAPOR-D: T17B/T17I fikstürleri iptal-yalnız siparişin veri tarihi olmasına dayanıyor; detektör VERI_TARIHI)
    r = conn.execute(f"SELECT MAX(po.donem_tarihi) FROM purchase_orders po "
                     f"WHERE po.donem_tarihi IS NOT NULL {flt}", list(params)).fetchone()
    return r[0][:10] if r and r[0] else None


def ref_date_firma(conn, company_id: Optional[int] = None) -> Optional[str]:
    """Yaş hesaplarının veri tarihi: FİRMA süzgecine uyar, YIL süzgecine uymaz. Böylece aynı firmaya
    bakan yönetici (company_id seçerek) ile o firmaya kısıtlı izleyici AYNI tarihi ve AYNI gecikme
    sayısını görür (Tur 4 M1a denetimi B1). Yıl süzgeci uygulanmaz: geçmiş yılın açık siparişi bugünkü
    veri tarihine göre yaşlanır."""
    # alan süzgeci (?f=) de UYGULANMAZ: veri tarihi verinin özelliğidir, süzgeçli altkümenin değil
    flt, params = po_filter(None, company_id, alanlar=())
    return ref_date(conn, flt, params)


REF_KURALI = ("seçili firmada (seçilmediyse görünür tüm veride) en son sipariş dönem tarihi (sipariş tarihi, yoksa "
              "onay tarihi); yıl süzgeci "
              "uygulanmaz")


# ─── Sipariş kalemi durumları (risk ucu + sipariş süzgeçleri AYNI metni kullanır) ───────────────
# İPTAL KALEM — TEK TANIM (T13D, şema sözleşmesi §4): line_status 'iptal' olan kalem açık kalem, gecikme, faturası
# gelmemiş ve Risk sayaçlarına GİRMEZ. line_status boşsa (sütun yüklenmemiş) bugünkü davranış aynen sürer.
# Python eşi: icgoru.iptal_kalem. Bu metni kullanmayan açık/faturasız sayacı tests/test_t13d_* yakalar.
IPTAL_DISI = iptal_disi("oi")
TANIM_IPTAL_SAYIM = ("sipariş / kalem sayısı iptal kalem dışıdır; iptal kalem ve yalnız iptal kalemli sipariş ayrı "
                     "sayılır (durum boşsa iptal değil)")
TANIM_IPTAL = "sipariş durumu 'iptal' olan kalem açık/gecikmiş/faturasız sayılmaz (durum boşsa eski kural)"

# KAPANMIŞ KALEM (Tur 17 K4): line_status 'kapandi' olan kalem — kısmi teslimle kapanmış olsa bile — AÇIK DEĞİLDİR:
# teslim beklemez; açık taahhüt, gecikmiş, 90 gün üstü, dövizli taahhüt ve tedarikçi gecikme gününe girmez.
# Python eşi: kapanmis_mi (icgoru.kapanmis_kalem ve _bekleyen bunu okur).
# Tur 80-B (kullanıcı K1=A): line_status BOŞ kalem, gelen miktar sipariş miktarına ulaştıysa (aşan dahil) kapalı sayılır.
# Satır durumu doluysa dosya kazanır ('acik' + miktar tam = açık). Veri yoksa kapalı denmez: gelen boş/0 ya da sipariş
# miktarı boş/≤0 ise kalem eskisi gibi açık kalır (Pano yalan söylemez). Kayan nokta payı göreli 1e-9 (tam teslim kuralı).
KAPANDI_DEGERI = "kapandi"


def durum_bos_miktar_tamam_sql(oi: str = "oi") -> str:
    """Kalem durumu boş ve gelen ≥ sipariş mi. Her zaman 0/1 döner (NULL değil): `NOT` ile güvenle kullanılır."""
    return (f"(TRIM(COALESCE({oi}.line_status, '')) = '' "
            f"AND typeof({oi}.quantity) IN ('integer', 'real') AND typeof({oi}.received_qty) IN ('integer', 'real') "
            f"AND {oi}.quantity > 0 AND {oi}.received_qty > 0 "
            f"AND {oi}.received_qty >= {oi}.quantity - 1e-9 * {oi}.quantity)")


def durum_bos_miktar_tamam(k) -> bool:
    """durum_bos_miktar_tamam_sql'in Python eşi. Miktar anahtarı yoksa boş miktarla aynı: kural uygulanmaz, kalem açık
    kalır (K1=A). Üretim kaynakları (icgoru._KALEM_SQL, teslim_sozu) iki sütunu da seçer; yeni kaynak da seçmeli."""
    if str(k.get("line_status") or "").strip(" ") != "":
        return False
    s, g = k.get("quantity"), k.get("received_qty")
    if not (isinstance(s, (int, float)) and isinstance(g, (int, float))):
        return False
    return s > 0 and g > 0 and g >= s - 1e-9 * s


def kapanmamis(oi: str = "oi") -> str:
    return (f"(({oi}.line_status IS NULL OR {oi}.line_status != '{KAPANDI_DEGERI}') "
            f"AND NOT {durum_bos_miktar_tamam_sql(oi)})")


def kapanmis_mi(k) -> bool:
    """kapanmamis'ın Python tersi: dosyada 'kapandi' ya da durum boş + miktar tamam."""
    return k.get("line_status") == KAPANDI_DEGERI or durum_bos_miktar_tamam(k)


# ─── Tur 47 A: AÇIK KALEM — TEK tanım (SÖZLEŞME "A↔B bağımlılığı"; kullanıcı tanımı 3) ─────────────────────────────
# Teslim tarihi = stok giriş tarihi; boşsa mal gelmemiştir. Açık = iptal dışı, kapanmamış ve (stok girişi boş VEYA teslim
# durumu 'Kısmen' — kalanı hâlâ bekleniyor). 'OK'/'Fazla' + stok girişi dolu = teslim edildi. Tam teslim/tolerans
# (Ajan B) bu tanıma GİRMEZ. Eski tanım (teslim durumu dolu ve 'OK'/'Fazla' değil) teslim_sozu.py'nin "stok girişi boş"
# tanımıyla çelişiyordu; ikisi burada birleşti. Python eşi: icgoru._bekleyen. BEKLEYEN_KALEM = ACIK_KALEM (eski ad, aynı metin).
def _teslim_bekliyor_sql(oi: str = "oi") -> str:
    return f"(({oi}.stock_entry_date IS NULL OR TRIM({oi}.stock_entry_date) = '') OR {oi}.delivery_status = 'Kısmen')"


def acik_kalem_sql(oi: str = "oi") -> str:
    return f"({_teslim_bekliyor_sql(oi)} AND {iptal_disi(oi)} AND {kapanmamis(oi)})"


def kapali_sayilan_sql(oi: str = "oi") -> str:
    """Tur 80-B dayanak sayacı: K1=A kuralının açıktan ÇIKARDIĞI kalem (zaten teslim edilmiş kalem sayılmaz)."""
    return f"({_teslim_bekliyor_sql(oi)} AND {durum_bos_miktar_tamam_sql(oi)})"


def durum_bos_tamam_metni(n) -> Optional[str]:
    return f"durum boş, miktar tamam: {n} kalem kapalı sayıldı" if n else None


ACIK_KALEM = acik_kalem_sql("oi")
BEKLEYEN_KALEM = ACIK_KALEM
TANIM_BEKLEYEN = ("açık (teslim bekleyen) kalem: stok giriş tarihi boş ya da teslim durumu 'Kısmen' (kalanı bekleniyor) · "
                  "'OK'/'Fazla' ve stok girişi dolu = teslim edildi · sipariş durumu 'iptal' ya da 'kapandi' (kısmi "
                  "teslimle kapanmış) kalem açık sayılmaz · sipariş durumu boşsa gelen miktarı sipariş miktarına "
                  "ulaşan kalem kapalı sayılır (gelen ya da sipariş miktarı yoksa açık kalır)")
TANIM_ACIK = TANIM_BEKLEYEN


def kalan_miktar_sql(oi: str = "oi") -> str:
    """Açık kalemin kalan miktarı = sipariş miktarı − gelen miktar, en az 0 (boş miktar 0 sayılır)."""
    return f"MAX(COALESCE({oi}.quantity, 0) - COALESCE({oi}.received_qty, 0), 0)"


# ─── Tur 47 A: TERMİN BAŞLANGICI — tarih kuralı TEK yer (SÖZLEŞME kural 1 ve 5; kullanıcı tanımı 2 ve 6) ───────────
# Süre ölçülerinin (onay → stok girişi, onay → termin, onay → kapanma) başlangıcı = sipariş onay tarihi; onay tarihi
# yoksa sipariş (açılış) tarihi. Yedek kullanılan kalem SAYILIR ve dayanakta yazılır — sessiz dışlama yok. Termini
# başlangıçtan önce olan kalem dışlanmaz; söz verilen süresi negatif yazılmaz, "tutarsız" sayılır.
TANIM_TERMIN_BASLANGIC = ("termin başlangıcı = sipariş onay tarihi; onay tarihi yoksa sipariş tarihi (yedek kullanılan "
                          "kalem dayanakta sayılır) · termin bu tarihten önceyse söz verilen süre negatif sayılmaz, "
                          "'termin onaydan önce' olarak ayrı sayılır")


def _dolu_sql(expr: str) -> str:
    return f"({expr} IS NOT NULL AND TRIM({expr}) != '')"


def termin_baslangic_sql(po: str = "po") -> str:
    """Termin başlangıcı (tarih ifadesi): COALESCE(onay, sipariş tarihi); ikisi de boşsa NULL."""
    return f"COALESCE(NULLIF(TRIM({po}.approval_date), ''), NULLIF(TRIM({po}.order_date), ''))"


def onay_yok_sql(po: str = "po") -> str:
    """Onay tarihi yok, sipariş tarihi VAR → başlangıç olarak sipariş tarihi kullanıldı (yedek)."""
    return f"(NOT {_dolu_sql(po + '.approval_date')} AND {_dolu_sql(po + '.order_date')})"


ONAY_YOK_SQL = onay_yok_sql("po")


def termin_onaydan_once_sql(po: str = "po", oi: str = "oi") -> str:
    """Termin (söz verilen teslim tarihi) termin başlangıcından önce — söz verilen süre negatif (tutarsız)."""
    return (f"(date(substr({oi}.promised_date, 1, 10)) < date(substr({termin_baslangic_sql(po)}, 1, 10)))")


def _bos(v) -> bool:
    return v is None or str(v).strip() == ""


def termin_baslangic(approval_date, order_date) -> Optional[str]:
    """termin_baslangic_sql'in Python eşi."""
    for v in (approval_date, order_date):
        if not _bos(v):
            return str(v).strip()
    return None


def onay_yok(k) -> bool:
    """onay_yok_sql'in Python eşi (k: approval_date + order_date anahtarlı satır)."""
    return _bos(k["approval_date"]) and not _bos(k["order_date"])


def termin_onaydan_once(k) -> bool:
    """termin_onaydan_once_sql'in Python eşi (k: approval_date, order_date, promised_date)."""
    t, b = k["promised_date"], termin_baslangic(k["approval_date"], k["order_date"])
    return not _bos(t) and b is not None and str(t)[:10] < b[:10]


# Tur 47 G (T5): "Talep → sipariş" süresi TEK tanım — talep tarihi → SİPARİŞ tarihi (onay ayrı faz; onay → stok fazının
# başlangıcı). Çağıranlar: analytics (lead-time, süreç fazları), karne/sipariş karnesi (avg_req_to_order_days).
TANIM_TALEP_SIPARIS = "talep → sipariş = sipariş tarihi − talep tarihi (onay ayrı; onay → stok fazının başlangıcı)"


def talep_siparis_gun_sql(talep: str, po: str = "po") -> str:
    """Talep → sipariş (gün, ondalıklı) = sipariş tarihi − talep tarihi. `talep`: talep tarihi ifadesi
    (filters.talep_tarihi_sql)."""
    return f"(julianday({po}.order_date) - julianday({talep}))"


def onay_yok_metni(n) -> Optional[str]:
    return f"onay tarihi yok — sipariş tarihi kullanıldı ({n} kalem)" if n else None


def termin_onaydan_once_metni(n) -> Optional[str]:
    return (f"termin onaydan önce {n} kalem — söz verilen süre negatif sayılmaz, tutarsız sayılır" if n else None)


def sure_sayaclari_sql(kosul: str = "1=1", po: str = "po", oi: Optional[str] = "oi") -> str:
    """Süre raporunun dayanak sayaçları (SELECT sütunları): onay_yok_kalem, termin_onaydan_once_kalem.
    `kosul`: süreye giren kalem kümesi (ör. bitiş tarihi dolu). oi=None → sipariş düzeyi (termin sayacı 0)."""
    oy = f"COALESCE(SUM(CASE WHEN ({kosul}) AND {onay_yok_sql(po)} THEN 1 ELSE 0 END), 0)"
    to = (f"COALESCE(SUM(CASE WHEN ({kosul}) AND {termin_onaydan_once_sql(po, oi)} THEN 1 ELSE 0 END), 0)"
          if oi else "0")
    return f"{oy} AS onay_yok_kalem, {to} AS termin_onaydan_once_kalem"


def sure_dayanagi(onay_yok_kalem, termin_onaydan_once_kalem) -> dict:
    """Her süre raporunun dayanağına AYNI biçimde eklenen alanlar (kural 1 + 5)."""
    return {"termin_baslangic_kurali": TANIM_TERMIN_BASLANGIC,
            "onay_yok_kalem": onay_yok_kalem or 0, "onay_yok_uyari": onay_yok_metni(onay_yok_kalem),
            "termin_onaydan_once_kalem": termin_onaydan_once_kalem or 0,
            "termin_onaydan_once_uyari": termin_onaydan_once_metni(termin_onaydan_once_kalem)}


def termin_gecmis_sql(oi: str = "oi") -> str:
    """Tur 46-D: "termini geçmiş" = gecikmiş AÇIK kalem — TEK tanım (Süzgeç `soz_teslim~termin_gecmis`, tablo filtresi
    `promised_date:termin_gecmis`, Risk › Gecikmiş açık kalem): ACIK_KALEM (Tur 47 A) + termin (geçerli tarih) < veri
    tarihi. `{oi}` satırında stock_entry_date · delivery_status · line_status · quantity · received_qty · promised_date sütunları olmalı; veri
    tarihi tek `?` parametresi."""
    return f"({acik_kalem_sql(oi)} AND date(substr({oi}.promised_date, 1, 10)) < ?)"
# FATURASIZ_KALEM / TANIM_FATURASIZ: TEK tanım "Tur 47 B" bölümünde (= FATURASIZ_TESLIM; fatura br 0/boş koşullu).
# Kısmen teslim de "teslim alındı" sayılır: gelen kısmın faturası yoksa faturasızdır (denetim S2).


def gecikmis_kosul(po: str = "po") -> str:
    """Parametreler: (veri tarihi, eşik gün). Kalem koşulu BEKLEYEN_KALEM ile birlikte kullanılır."""
    return (f"({po}.donem_tarihi IS NOT NULL AND "
            f"CAST(julianday(?) - julianday({po}.donem_tarihi) AS INTEGER) > ?)")


def tanim_gecikmis(esik) -> str:
    # Tur 47 G: metin hesapla (BEKLEYEN_KALEM = ACIK_KALEM) aynı tanımı söyler — TANIM_ACIK tek kaynak
    return (f"en az bir açık kalemi olan, dönem tarihinden (sipariş tarihi, yoksa onay tarihi) bu yana veri tarihine "
            f"göre {esik} günden fazla geçmiş sipariş · {TANIM_ACIK}")



def faturasiz_ozet(conn, kapsam_sql: str, params) -> dict:
    """Faturası gelmemiş tutar — TEK HESAP (T12C; Risk 'Geç faturalama' toplamı ve Siparişler KPI özeti bunu çağırır).
    `kapsam_sql`: `FROM ... WHERE ...` (oi = order_items, po = purchase_orders takma adlı; faturasız koşulu İÇERMEZ —
    burada eklenir). Kalem tanımı FATURASIZ_KALEM; tutar kur çevrimli TL (spend_sql), kursuz kalem tutara girmez,
    `kur_yok_kalem` ile sayılır. Kalem yoksa ya da hepsi kursuzsa tutar None — asla 0."""
    fk = FATURASIZ_KALEM
    r = conn.execute(f"""
        SELECT SUM(CASE WHEN {fk} THEN 1 ELSE 0 END)                        AS kalem,
               SUM(CASE WHEN {fk} THEN {spend_sql()} END)                   AS tutar,
               SUM(CASE WHEN {fk} AND {rate_missing_sql()} THEN 1 ELSE 0 END) AS kur_yok
        {kapsam_sql}
    """, list(params)).fetchone()
    kalem = r[0] or 0
    return {"kalem": kalem, "tutar_try": None if kalem == 0 or r[1] is None else round(r[1], 2),
            "kur_yok_kalem": r[2] or 0}


# ─── Tek kaynak riski ───────────────────────────────────────────────────────────────────────────

TEK_KAYNAK_SUZGECLI = ("uygulanır — süzgeç yalnız listeyi daraltır: süzgece uyan alımı olan tek kaynak ürünler listelenir; "
                       "tek kaynak niteliği (tedarikçi sayısı, sipariş sayısı, harcama eşiği) HİÇBİR alan süzgeci "
                       "(evrak tipi, ödeme koşulu, satınalmacı, talep eden, tedarikçi…) uygulanmadan firma/yıl kapsamından "
                       "(yetkiniz dahilinde) — süzgeç öbür tedarikçiyi gizleyip sahte tek kaynak üretmez; satırın "
                       "sipariş/tutarı süzgece uyan kısım, kapsam_* alanları şirket genelinin değeri; tutar ve ürün sayısı "
                       "süzülmüş harcamayı aşmaz · veri tarihi ve pencere firma/yıl kapsamından")

# Tur 90 KAPI kararı (90-A2'nin genişletilmesi; kullanıcı "pano yalan söylemez"): bir ürünün kaç tedarikçiden alındığı,
# tek kaynak, yoğunlaşma ve kilit kişi ŞİRKET GENELİNE ait özelliklerdir. HİÇBİR alan süzgeci (evrak tipi, ödeme koşulu,
# satınalmacı = "Benim verilerim", talep eden, tedarikçi, serbest sütunlar…) bu hesabı daraltmaz; yalnız LİSTEYİ daraltır.
# Aksi halde sahte tek kaynak çıkar (örnek: PO001 süzgecinde P1 tek kaynak görünürdü, oysa şirket P1'i Y'den de alıyor).
# Hesap firma/yıl (ya da tarih aralığı) + yetki kapsamından yapılır; yetki dışı veri hiçbir hesaba girmez (po_filter
# yetkiyi her çağrıda uygular). Tur 83-G kararı KPI TOPLAMLARI (harcama, sipariş sayısı…) için geçerli kalır: onlar
# süzgeçle daralır.
TEDARIKCI_SAYISI_DAYANAGI = "tedarikçi sayısı şirket genelinden (yetkiniz dahilinde); süzgeç yalnız listeyi daraltır"
KAPSAM_HESAP_KURALI = (TEDARIKCI_SAYISI_DAYANAGI + " — ürünün/kategorinin şirket genelindeki özelliği (tedarikçi sayısı, "
                       "tek kaynak, yoğunlaşma, kilit kişi) hiçbir alan süzgeci (evrak tipi, ödeme koşulu, satınalmacı, "
                       "talep eden, tedarikçi…) uygulanmadan firma/yıl kapsamından hesaplanır")


def hesap_liste_alanlari():
    """(hesap alanları, liste alanları) — TEK TANIM (KAPSAM_HESAP_KURALI, Tur 90): şirket geneli özellik analizlerinde
    (tek kaynak, ürün tedarikçi sayısı, yoğunlaşma, kilit kişi) isteğin TÜM alan süzgeçleri yalnız listeyi daraltır;
    hesap alanı yoktur. Seçim varken alan süzgeci uygulanmaz (po_filter ile aynı) → ((), ())."""
    if aktif_secim() is not None:
        return (), ()
    return (), tuple(aktif_alanlar())


def liste_suzgeci_var() -> bool:
    """Hesaptan ayrılması gereken (yalnız liste) süzgeç var mı — Tur 90: herhangi bir alan süzgeci (seçim yokken)."""
    h, l = hesap_liste_alanlari()
    return len(h) != len(l)


def kapsam_tedarikci_sayilari(conn, year, company_id, pids, aralik=None) -> Optional[dict]:
    """Ürün → tedarikçi sayısı (COUNT DISTINCT, boş tedarikçi sayılmaz) firma/yıl (ya da aralık) + yetki kapsamından;
    HİÇBİR alan süzgeci uygulanmadan (KAPSAM_HESAP_KURALI, Tur 90). Alan süzgeci yoksa None: çağıran kendi (aynı)
    sayımını kullanır — süzgeçsiz sonuç birebir eskisi. Ürünler/Pareto/Kraljic satırı ve ürün çekmecesi bunu kullanır."""
    if not liste_suzgeci_var():
        return None
    hesap, _ = hesap_liste_alanlari()
    flt, fp = po_filter(year, company_id, alanlar=hesap, kalem="oi", aralik=aralik)
    ids = sorted({p for p in pids if p is not None})
    out = {}
    for i in range(0, len(ids), 900):
        part = ids[i:i + 900]
        for r in conn.execute(f"""
            SELECT oi.product_id, {tedarikci_sayisi_sql()}
            FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
            WHERE oi.product_id IN ({','.join('?' * len(part))}) {flt}
            GROUP BY oi.product_id""", list(part) + list(fp)):
            out[r[0]] = r[1]
    return out


def tek_kaynak(conn, year: Optional[int] = None, company_id: Optional[int] = None, aralik=None,
               suzgecli: bool = False) -> dict:
    """Tek kaynak riski taşıyan ürünler + dayanak.

    Tanım: veri tarihinden (süzgeçteki en son dönem tarihi) geriye N ay penceresinde ≥M sipariş VE bu
    siparişlerin HEPSİ tek (bilinen) tedarikçiden VE pencere harcaması (TL, kur çevrimli) ≥ eşik.
    Tedarikçisi boş kalemi olan ürün tek kaynak sayılmaz (bilinmeyen tedarikçi ikinci kaynak olabilir),
    sayılır. Harcaması kur yok yüzünden bilinemeyen ürün eşiği geçmiş sayılmaz, sayılır.
    `suzgecli` (Tur 83-G; Tur 90 KAPSAM_HESAP_KURALI): isteğin alan süzgeci (`?f=`, sipariş + kalem düzeyi) YALNIZ
    LİSTEYİ daraltır (süzgece uyan alımı olan ürünler) — tek kaynak niteliği (tedarikçi sayısı, sipariş sayısı, harcama
    eşiği) HİÇBİR alan süzgeci olmadan hesaplanır; aksi halde evrak tipi / satınalmacı… süzgeci öbür tedarikçiyi
    gizleyip sahte tek kaynak üretir. Listelenen satırın sipariş/kalem/tutarı süzgece uyan kısımdır (KPI/rozet süzülmüş
    toplamı aşmaz); firma/yıl değeri `kapsam_order_count` / `kapsam_total_spend`. Seçim (`?secim=`) varken alan süzgeci
    uygulanmaz (po_filter ile aynı). Veri tarihi/pencere firma/yıl kapsamından (süzgeç pencereyi kaydırmaz).
    False: alan süzgeçsiz (ürün çekmecesi, seçim)."""
    esik = ayar(conn, "analiz_tek_kaynak_esik_tl")
    min_sip = ayar(conn, "analiz_tek_kaynak_min_siparis")
    ay = ayar(conn, "analiz_tek_kaynak_pencere_ay")
    # suzgecli=False: alan süzgeci (?f=) UYGULANMAZ (KAPI B1) — küme firma/yıl + yetkiyle hesaplanır
    # Tur 39 U2: `aralik` (bas, bit) verilirse yıl yerine geçer — veri tarihi aralığın son dönem tarihi, pencere aralıkla kesişir
    y_filter, y_params = po_filter(year, company_id, alanlar=(), aralik=aralik)
    ref = ref_date(conn, y_filter, y_params)

    def _kume(al):
        f_, p_ = po_filter(year, company_id, alanlar=al, aralik=aralik)
        kf, kp = kalem_suzgec_sql("oi", alanlar=al, secim=None)
        return f_ + kf, list(p_) + list(kp)
    hesap, alanlar = hesap_liste_alanlari() if suzgecli else ((), ())
    # HESAP kümesi (Tur 90 KAPSAM_HESAP_KURALI): firma/yıl + yetki; hesap_liste_alanlari tek tanım — alan süzgeci HESABA
    # girmez (hesap alanı boş; genel yapı korunur)
    if hesap:
        y_filter, y_params = _kume(hesap)
    # LİSTE kümesi: hesap kümesi + liste süzgeçleri (tedarikçi dahil — tek tedarikçili üründe süzgece uyan tedarikçi o
    # tedarikçidir, eski "izinli tedarikçi" önlemiyle aynı sonuç)
    l_filter, l_params = _kume(alanlar) if len(alanlar) != len(hesap) else (y_filter, list(y_params))
    basis = {
        "tanim": (f"son {ay} ay (veri tarihine göre) içinde ≥{min_sip} sipariş, tek tedarikçi ve "
                  f"harcama ≥ {tr_sayi(esik)} TL (kur çevrimli); iptal kalem hariç · {TEDARIKCI_SAYISI_DAYANAGI}"),
        "reference_date": ref, "window_months": ay, "min_orders": min_sip, "threshold_try": esik,
        "settings_keys": ["analiz_tek_kaynak_esik_tl", "analiz_tek_kaynak_min_siparis",
                          "analiz_tek_kaynak_pencere_ay"],
        "kur_kurali": KUR_KURALI,
        "alan_suzgeci": (TEK_KAYNAK_SUZGECLI if alanlar else
                         "uygulanmaz — küme firma/yıl kapsamında (süzgeç öbür tedarikçileri gizleyip tek kaynak üretmesin)"
                         if not suzgecli else "süzgeç yok — küme firma/yıl kapsamında"),
    }
    if ref is None:
        basis.update({"no_data": True, "window_start": None, "products_in_window": 0, "count": 0})
        return {"rows": [], "basis": basis, "window": None}
    start = conn.execute("SELECT date(?, ?)", (ref, f"-{int(ay)} months")).fetchone()[0]
    sp = spend_sql()
    frm = f"""
        FROM order_items oi
        JOIN purchase_orders po ON po.id = oi.order_id
        WHERE po.donem_tarihi > ? AND po.donem_tarihi <= ? AND {IPTAL_DISI} {y_filter}
    """
    fp = [start, ref] + list(y_params)
    l_frm = f"""
        FROM order_items oi
        JOIN purchase_orders po ON po.id = oi.order_id
        WHERE po.donem_tarihi > ? AND po.donem_tarihi <= ? AND {IPTAL_DISI} {l_filter}
    """
    l_fp = [start, ref] + list(l_params)
    sel = f"""
        SELECT oi.product_id AS pid, COUNT(DISTINCT po.id) AS oc, COUNT(DISTINCT po.supplier_id) AS sc,
               MIN(po.supplier_id) AS sid, SUM({sp}) AS spend, COUNT(oi.id) AS items,
               SUM(CASE WHEN po.supplier_id IS NULL THEN 1 ELSE 0 END) AS no_sup,
               SUM(CASE WHEN {rate_missing_sql()} THEN 1 ELSE 0 END) AS no_rate,
               MAX(po.donem_tarihi) AS last_date
        __FRM__ AND oi.product_id IS NOT NULL
        GROUP BY oi.product_id
    """
    rows = conn.execute(sel.replace("__FRM__", frm), fp).fetchall()                 # HESAP: firma/yıl kapsamı
    liste = ({r["pid"]: r for r in conn.execute(sel.replace("__FRM__", l_frm), l_fp)} if alanlar
             else {r["pid"]: r for r in rows})                          # LİSTE: süzgece uyan alımlar
    c = {"excluded_under_min_orders": 0, "excluded_multi_supplier": 0, "excluded_unknown_supplier": 0,
         "excluded_spend_unknown_no_rate": 0, "excluded_below_threshold": 0,
         "qualified_with_partial_missing_rate": 0}
    hits = []
    for r in rows:
        if r["pid"] not in liste:          # süzgece uyan alımı yok — listelenmez, dayanak sayacına da girmez
            continue
        if r["oc"] < min_sip:
            c["excluded_under_min_orders"] += 1
        elif r["sc"] > 1:
            c["excluded_multi_supplier"] += 1
        elif r["no_sup"] or r["sc"] == 0:
            c["excluded_unknown_supplier"] += 1
        elif r["spend"] is None:
            c["excluded_spend_unknown_no_rate"] += 1
        elif r["spend"] < esik:
            c["excluded_below_threshold"] += 1
        else:
            c["qualified_with_partial_missing_rate"] += bool(r["no_rate"])
            hits.append(r)
    names = {}
    if hits:
        ids = [r["pid"] for r in hits]
        for chunk in range(0, len(ids), 900):
            part = ids[chunk:chunk + 900]
            for p in conn.execute(f"SELECT id, name, code FROM products WHERE id IN "
                                  f"({','.join('?' * len(part))})", part):
                names[p["id"]] = p
        sids = sorted({r["sid"] for r in hits})
        snames = {s["id"]: s["name"] for s in conn.execute(
            f"SELECT id, name FROM suppliers WHERE id IN ({','.join('?' * len(sids))})", sids)}
    out = [{
        "product_id": r["pid"],
        "product_name": names[r["pid"]]["name"] if r["pid"] in names else None,
        "product_code": names[r["pid"]]["code"] if r["pid"] in names else None,
        "supplier_id": r["sid"],
        "supplier_name": snames.get(r["sid"]),
        # satır değerleri süzgece uyan kısım (KPI/rozet süzülmüş toplamı aşmaz); nitelik firma/yıl kapsamından
        "order_count": liste[r["pid"]]["oc"],
        "item_count": liste[r["pid"]]["items"],
        "total_spend": liste[r["pid"]]["spend"],
        "missing_rate_items": liste[r["pid"]]["no_rate"],
        "last_order_date": liste[r["pid"]]["last_date"],
        "kapsam_order_count": r["oc"],
        "kapsam_total_spend": r["spend"],
    } for r in hits]
    # süzgece uyan kısmın tutarı kur yok yüzünden bilinmiyorsa (None) sona düşer — 0 sayılmaz
    out.sort(key=lambda x: (x["total_spend"] is None, -(x["total_spend"] or 0), x["product_id"]))
    items_no_product = conn.execute(f"SELECT COUNT(oi.id) {l_frm} AND oi.product_id IS NULL", l_fp).fetchone()[0]
    legacy = conn.execute(f"""
        SELECT COUNT(*) FROM (SELECT COUNT(DISTINCT po.supplier_id) AS sc
            FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id WHERE 1=1 {l_filter}
            GROUP BY oi.product_id) WHERE sc = 1
    """, l_params).fetchone()[0]
    basis.update({"window_start": start, "products_in_window": len(liste), "count": len(out),
                  "items_no_product": items_no_product, **c,
                  # önce/sonra karşılaştırması: eski tanım (süzgeçte tek tedarikçili her ürün)
                  "legacy_definition_count": legacy})
    return {"rows": out, "basis": basis, "window": (start, ref)}


# ─── Kümülatif sınıflama (TEK YARDIMCI: tedarikçi segmenti, Pareto ABC, ürün ABC, ürün kartı ABC) ──────────
# Kural "ÖNCESİ kümülatif" (Tur 5 E2a son tur, KAPI): öğe, KENDİ payı eklenmeden ÖNCEKİ kümülatif paya göre
# sınıflanır; eşiği geçiren öğe hâlâ o sınıftadır. Böylece ilk (en büyük) öğe her zaman en üst sınıftadır — payı
# %94 olan tek baskın ürün/tedarikçi "B/C/rutin" düşmez. Payı eklenmiş kümülatifle sınıflamak bu hatayı üretir;
# `tests/test_kumulatif_detektor.py` app/ altında bu yardımcı dışındaki kümülatif birikimi KIRMIZI sayar.
SEGMENT_ESIKLERI = ((50.0, "strategic"), (80.0, "important"), (95.0, "transactional"))
SEGMENT_KALAN = "routine"
ABC_ESIKLERI = ((80.0, "A"), (95.0, "B"))
ABC_KALAN = "C"
KUMULATIF_KURALI = "öğenin payı eklenmeden ÖNCEKİ kümülatif pay (en büyük öğe her zaman en üst sınıf)"
ABC_KURALI = ("harcamaya göre azalan sırada, ürünün payı eklenmeden ÖNCEKİ kümülatif pay: <%80 A, <%95 B, kalan C "
              "(en büyük ürün her zaman A)")
SEGMENT_KURALI = ("harcamaya göre azalan sırada, tedarikçinin payı eklenmeden ÖNCEKİ kümülatif pay: <%50 stratejik, "
                  "<%80 önemli, <%95 işlemsel, kalan rutin (en büyük tedarikçi her zaman stratejik; yalnız harcaması "
                  "> 0 ve bilinen tedarikçiler; kur çevrimli, kur yok kalem hariç)")


def kumulatif_sinif(onceki_pct: float, esikler, kalan: str) -> str:
    """`onceki_pct`: bu öğeden ÖNCEKİ öğelerin kümülatif payı (%). `esikler`: artan ((üst sınır, sınıf), …);
    ilk `onceki_pct < üst sınır` olan sınıf, hiçbiri değilse `kalan`."""
    for ust, ad in esikler:
        if onceki_pct < ust:
            return ad
    return kalan


def kumulatif_sinifla(tutarlar, toplam, esikler, kalan: str):
    """Azalan sıradaki `tutarlar` (None → 0) için [(sınıf, önceki kümülatif %, sonraki kümülatif %)].
    Toplam None / ≤ 0 → None ("veri yok": pay ve sınıf hesaplanamaz; 0'a bölme yok)."""
    if toplam is None or not toplam > 0:
        return None
    out, kum = [], 0.0
    for t in tutarlar:
        onceki = kum / toplam * 100
        kum += t or 0
        out.append((kumulatif_sinif(onceki, esikler, kalan), onceki, kum / toplam * 100))
    return out


def segment_adi(onceki_pct: float) -> str:
    """`onceki_pct`: bu tedarikçiden ÖNCEKİ tedarikçilerin kümülatif payı (%)."""
    return kumulatif_sinif(onceki_pct, SEGMENT_ESIKLERI, SEGMENT_KALAN)


def abc_sinifi(onceki_pct: float) -> str:
    """`onceki_pct`: bu üründen ÖNCEKİ ürünlerin kümülatif payı (%)."""
    return kumulatif_sinif(onceki_pct, ABC_ESIKLERI, ABC_KALAN)


def tedarikci_segmentleri(conn, flt: str = "", params=()):
    """(sid → {spend, share_pct, segment}, kur çevrimli genel toplam). Genel toplam tedarikçisi boş
    kalemleri de içerir (pay paydası = tüm harcama). Segment = SEGMENT_KURALI (önceki kümülatif pay).
    Genel toplam None / ≤ 0 (ör. +100 / −100 iade) → ({}, None): segment "veri yok", çökme yok."""
    sp = spend_sql()
    rows = conn.execute(f"""
        SELECT po.supplier_id AS sid, SUM({sp}) AS spend
        FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id
        WHERE 1=1 {flt} GROUP BY po.supplier_id
    """, list(params)).fetchall()
    total = sum(r["spend"] for r in rows if r["spend"] is not None)
    if not total > 0:
        return {}, None
    ranked = sorted((r for r in rows if r["sid"] is not None and r["spend"] and r["spend"] > 0),
                    key=lambda r: (-r["spend"], r["sid"]))
    siniflar = kumulatif_sinifla((r["spend"] for r in ranked), total, SEGMENT_ESIKLERI, SEGMENT_KALAN)
    return {r["sid"]: {"spend": r["spend"], "share_pct": round(r["spend"] / total * 100, 4), "segment": s[0]}
            for r, s in zip(ranked, siniflar)}, total


# ─── Fiyat ortalaması / sapması (Tur 4 M1b madde 7) ──────────────────────────────────────────────
# Ortalama ANAHTARI: ürün + para birimi + ölçü birimi. Para birimleri (TL ve EUR fiyatı) ve ölçü birimleri
# (KG ve AD fiyatı) aynı ortalamaya karışmaz. Birim fiyatı ≤0/boş kalem ortalamaya girmez.
# Sapma yalnız ortalama ≥ FIYAT_MIN_KALEM kalemden hesaplanmışsa verilir (tek kalemin sapması 0 değil "veri yok").
FIYAT_MIN_KALEM = 2
# FİYAT DEĞİŞİMİ NÖTR BANDI — TEK SABİT (Ürünler sapması, sipariş kalemi son alım değişimi, kalem içgörüsü "önceki alıma
# göre", Fiyat ekranı ve Bulgular "son alıma göre pahalı"): |değişim| ≤ %2 SINIR DAHİL nötr (mesaj8 r3 K7, KAPI Tur 6).
SAPMA_NOTR_PCT = 2.0
FIYAT_ORT_KURALI = ("ürün + para birimi + ölçü birimi başına birim fiyat ortalaması (birim fiyatı >0 kalemler, "
                    f"kalemin kendisi dahil); ortalama <{FIYAT_MIN_KALEM} kalemden ise sapma verilmez (null); "
                    + BIRIM_KURALI)


def fiyat_ort_sql(flt: str = "", ek: str = "") -> str:
    """Fiyat ortalaması sorgusu (TEK metin — sipariş süreç ucu ve kalem ucu bunu kullanır). Sütunlar:
    pid, cur, unit_key, avg_p, min_p, n. `flt` po_filter çıktısı (yetki dahil)."""
    return f"""
        SELECT oi.product_id AS pid, {para_birimi_sql()} AS cur, {birim_sql()} AS unit_key,
               AVG(oi.unit_price) AS avg_p, MIN(oi.unit_price) AS min_p, COUNT(*) AS n
        FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
        WHERE oi.unit_price > 0 AND oi.product_id IS NOT NULL {flt} {ek}
        GROUP BY 1, 2, 3"""


def fiyat_ortalamalari(conn, flt: str = "", params=(), product_ids=None) -> dict:
    """{(product_id, para birimi, birim): {avg, min, n}} — süzgeç (po_filter çıktısı) kapsamında."""
    ek, ep = "", []
    if product_ids is not None:
        ek = " AND oi.product_id IN (SELECT value FROM json_each(?))"
        ep = [json.dumps(sorted({int(p) for p in product_ids}))]
    out = {}
    for r in conn.execute(fiyat_ort_sql(flt, ek), list(params) + ep):
        out[(r["pid"], r["cur"], r["unit_key"])] = {"avg": r["avg_p"], "min": r["min_p"], "n": r["n"]}
    return out


def sapma_pct(unit_price, ort) -> Optional[float]:
    if not ort or ort["n"] < FIYAT_MIN_KALEM or not ort["avg"] or unit_price is None or unit_price <= 0:
        return None
    return round((unit_price - ort["avg"]) / ort["avg"] * 100, 4)


# ─── Tur 47 B: tolerans ve fatura ────────────────────────────────────────────────────────────────
# karar 2026-10-09 (DEVIR "kullanıcının tanımları" 4-5; SOZLESME kural 3-4):
#   TAM TESLİM — TEK kural: |gelen − sipariş| / sipariş ≤ miktar toleransı (Ayarlar, varsayılan %20). Aşarsa gelen > sipariş
#   ise FAZLA, değilse EKSİK teslim. Sipariş miktarı boş/≤0 kalem sınıflanmaz (sayılır). OTIF (icgoru.termin_sinifi), "Tam
#   teslim %" (filters.otif_sql) ve karne AYNI ifadeyi kullanır. Tarihli eşik YOK: eşik değişince tüm raporlar yeni eşikle.
#   FATURA — Canias yalnız fatura birim fiyatı verir; fatura miktarı = mal kabulde gelen miktar (received_qty):
#   fatura tutarı = fatura br × gelen · fiyat farkı = (fatura br − sipariş br) × gelen (kalem para biriminde; TL'ye kalemin
#   kendi kuruyla, kursuz ayrı sayılır) · fatura br 0/boş + fatura durumu 'Hiç' = faturasız (tutara 0 girer) · 0/boş +
#   'Kısmen'/'OK' = FİYATSIZ FATURALI (tutarsız kayıt, ayrı uyarı, hesaba girmez).
_TOL_ANAHTAR = "miktar_toleransi_yuzde"


def tolerans_sql() -> str:
    """SQL'de miktar toleransı ORAN olarak (0,20) — `miktar_toleransi(conn)`'un SQL eşi (bağlantısız SQL üreticileri için:
    filters.otif_sql, karne). Yalnız rakam ve tek nokta içeren değer okunur, başka her şey varsayılan — Python `ayar`'ın
    okuduğu değerle aynı (Ayarlar ucu bu anahtarı kanonik sayı olarak yazar; test_t47b denkliği sınar)."""
    v = "TRIM(TRIM(value), '\"')"
    d = float(AYARLAR[_TOL_ANAHTAR][0])
    return (f"(COALESCE((SELECT CASE WHEN {v} GLOB '*[0-9]*' AND {v} NOT GLOB '*[^0-9.]*' AND {v} NOT GLOB '*.*.*' "
            f"THEN CAST({v} AS REAL) END FROM settings WHERE key = '{_TOL_ANAHTAR}'), {d!r}) / 100.0)")


def _tol_ifade(tol_param) -> str:
    """tol_param: None → ayardan (tolerans_sql) · sayı → oran (0,20) · metin → hazır SQL ifadesi."""
    if tol_param is None:
        return tolerans_sql()
    if isinstance(tol_param, (int, float)):
        return repr(float(tol_param))
    return str(tol_param)


# Miktar BİLİNMİYORSA (sipariş ya da gelen miktar boş — sütun yüklenmemiş/hücre boş) uydurulmaz: teslim durumu esastır
# ('OK' = tam, 'Fazla' = fazla, başka dolu durum = eksik, durum boş = sınıflanmaz — eski "Tam teslim %" ile aynı: yalnız
# 'OK' tamdı). Canias dökümünde iki miktar da dolu gelir — bu yol yalnız eksik sütunlu yüklemede çalışır.


def miktar_sifirdan_buyuk_degil_sql(oi: str = "oi") -> str:
    """Sipariş miktarı BİLİNEN ve ≤ 0 — tam teslim sınıflanmaz (paydada değil, sayılır)."""
    return f"({oi}.quantity IS NOT NULL AND {oi}.quantity <= 0)"


def tam_teslim_sql(oi: str = "oi", tol_param=None) -> str:
    """Kalem TAM teslim mi: |gelen − sipariş| ≤ sipariş × tolerans (sipariş > 0; kayan nokta payı göreli 1e-9 — tam sınır
    tamdır). Miktarlardan biri boşsa teslim durumu 'OK'. Python eşi `miktar_sinifi(...) == 'tam'`."""
    t = _tol_ifade(tol_param)
    return (f"(CASE WHEN {oi}.quantity IS NULL OR {oi}.received_qty IS NULL "
            f"THEN COALESCE({oi}.delivery_status = 'OK', 0) "
            f"ELSE ({oi}.quantity > 0 AND ABS({oi}.received_qty - {oi}.quantity) "
            f"<= {oi}.quantity * {t} + 1e-9 * {oi}.quantity) END)")


def miktar_sapma_sql(oi: str = "oi", tol_param=None) -> str:
    """Miktar sınıfı: 'tam' | 'fazla' | 'eksik' (tolerans dışı) | NULL (sipariş ≤ 0, ya da miktar ve durum bilinmiyor)."""
    t = _tol_ifade(tol_param)
    return (f"(CASE WHEN {miktar_sifirdan_buyuk_degil_sql(oi)} THEN NULL "
            f"WHEN {oi}.quantity IS NULL OR {oi}.received_qty IS NULL THEN "
            f"(CASE WHEN {oi}.delivery_status = 'OK' THEN 'tam' WHEN {oi}.delivery_status = 'Fazla' THEN 'fazla' "
            f"WHEN TRIM(COALESCE({oi}.delivery_status, '')) != '' THEN 'eksik' END) "
            f"WHEN ABS({oi}.received_qty - {oi}.quantity) <= {oi}.quantity * {t} + 1e-9 * {oi}.quantity THEN 'tam' "
            f"WHEN {oi}.received_qty > {oi}.quantity THEN 'fazla' ELSE 'eksik' END)")


def miktar_sinifi(siparis, gelen, tol: float, durum=None) -> Optional[str]:
    """`miktar_sapma_sql`'in Python eşi: 'tam' | 'fazla' | 'eksik' | None. `durum` = teslim durumu (miktar boşsa esas)."""
    if siparis is not None and siparis <= 0:
        return None
    if siparis is None or gelen is None:
        if durum in ("OK", "Fazla"):
            return "tam" if durum == "OK" else "fazla"
        return "eksik" if durum is not None and str(durum).strip() != "" else None
    if abs(gelen - siparis) <= siparis * tol + 1e-9 * siparis:
        return "tam"
    return "fazla" if gelen > siparis else "eksik"


def tam_teslim_kurali(conn) -> str:
    return (f"tam teslim: |gelen − sipariş miktarı| ÷ sipariş miktarı ≤ {tolerans_metni(conn)} · aşarsa fazla/eksik "
            "teslim (tolerans dışı) · sipariş miktarı ≤0 kalem sınıflanmaz (sayılır) · miktar boşsa teslim durumu esas")


# Fatura fiyat sınıfı (KAPI kuralı, Tur 47 E — SOZLESME "Fatura fiyat sınıfı"; bağlayıcı). r = fatura br / sipariş br
# (ikisi de > 0; değilse sınıf yok). FATURA PARA BİRİMİ DÖKÜMDE YOKSA (invoice_currency boş — eski döküm) TAHMİN, sıra önemli:
#   0,8 ≤ r ≤ 1,25                              → 'ayni'    (aynı para birimi; fark = (fbr − sbr) × gelen, kalem kuruyla TL)
#   kalem dövizli (kur geçerli) ve 0,8 ≤ r / kur ≤ 1,25 → 'tl' (fatura TL yazılmış kabul; fark TL = (fbr − sbr × kur) × gelen)
#   satır toplamı yazılmış (aşağıda)             → 'supheli' (birim/tutar uyumsuz, neden "satır toplamı")
#   1/K ≤ r ≤ K (K = Ayarlar fatura_fark_bandi, varsayılan 2; sınırlar dahil) → 'normal' (fark = (fbr − sbr) × gelen)
#   kalan                                        → 'supheli' ("birim/tutar uyumsuz") — TL toplamına GİRMEZ, ayrı sayılır
# Tur 89 (karar 2026-11-12): eski 'normal' 0,1–10 bandı kaldırıldı — Canias fatura br satırın KENDİ miktar/birimine göre
# yazılır (1 × toplam, dönemlik hizmet, koli/kg); ×5, ×6,5, ×0,48 gibi oranlar fiyat farkı DEĞİL, karşılaştırılamaz kalemdir.
# Satır toplamı: sipariş miktarı > 1 ve x = net fatura br ÷ ref (ref: karşılaştırılan sipariş br, fatura PB'sinde) sipariş
# miktarına, gelen miktara ya da KDV hariç satır tutarı ÷ sipariş br'ye ±%0,5 içinde eşit; 'ayni' bandında aranmaz.
# Tur 48-L (karar: ERP dökümüne "Fatura PB" + "KDV dahil 0/1" geliyor): fatura PB DÖKÜMDEN (invoice_currency, kanonik kod —
# importer para_birimi ile yazar) ise TAHMİN YAPILMAZ ("mod"):
#   fatura PB = kalem PB                          → 'ayni' modu: r bantta 'ayni', satır toplamı / K bandı dışı 'supheli',
#                                                   kalan 'normal'
#   fatura PB = TL, kalem dövizli, kalem kuru geçerli → 'tl' modu: r ÷ kur 0,8–1,25 'tl', satır toplamı 'supheli',
#                                                   K bandında 'tl', kalan 'supheli'
#   diğer (TL fatura + kursuz döviz kalem · dövizli fatura + başka PB'li kalem) → 'kur_yok': çapraz kur verisi yok —
#   şüpheli DEĞİL, toplama GİRMEZ, ayrı sayılır.
# KDV (invoice_vat_included = 1 → fatura br KDV DAHİL) — Tur 48-T (DOGRULAMA-48L SARI-1, KAPI kararı): oran TAHMİN EDİLMEZ.
# Gerçek oran sırasıyla: (1) dökümdeki 'Fatura KDV Oranı' (invoice_vat_rate, yüzde) — doğrudan kullanılır · (2) kalemin
# KDV tutarından: standart alan (Tutar KDV dahil − KDV hariç) ÷ KDV hariç, yoksa serbest alan extra.kdv (Canias "KDV" sütunu =
# kalem KDV TUTARI) ÷ KDV hariç. (2)'de oran %20/%10/%1'den birine ±0,5 puan içindeyse o adayla arındırılır, değilse sınıf
# 'kdv_tutarsiz' · hiçbiri yoksa 'kdv_belirsiz'. İki sınıf da fiyat farkı toplamına GİRMEZ, sapma da uyum da sayılmaz,
# AYRI sayılır (FATURA_KDV_BELIRSIZ_SQL / FATURA_KDV_TUTARSIZ_SQL). Böylece gerçek +%9 artış %20'ye "yutulmaz".
# Fatura br ÷ (1 + oran) NET fiyattır; sınıf ve fark NET fiyatla. invoice_vat_included 0 / NULL → fatura br aynen (bugünkü
# davranış birebir).
FATURA_FIYAT_BANDI = (0.8, 1.25)
FATURA_FARK_BANDI_AYARI = "fatura_fark_bandi"
FATURA_FARK_BANDI_VARSAYILAN = AYARLAR[FATURA_FARK_BANDI_AYARI][0]
FATURA_FARK_BANDI_UST = 1e6                  # bozuk/sonsuz ayar değeri bandı açmasın
SATIR_TOPLAMI_PAY = 0.005                    # satır toplamı eşitliği: ±%0,5
SATIR_TOPLAMI_NEDENI = "Faturaya satır toplamı yazılmış (1 × toplam)"
_BANT_DEGER = "CAST(TRIM(TRIM(value), '\"') AS REAL)"
# Fark bandı K — settings'ten (ayar() ile aynı okuma: boşluk ve tırnak atılır); 1'den küçük / bozuk / yok → varsayılan.
# SQL ve Python AYNI değeri kullanır: Python sınıflayıcı K'yı kalemin `fatura_bant` alanından okur (yükleyen sorgu bu
# ifadeyi seçer: icgoru._KALEM_SQL, orders, export) — iki ayrı okuma yok.
FATURA_BANDI_SQL = (f"(SELECT COALESCE(MAX(CASE WHEN {_BANT_DEGER} BETWEEN 1 AND {FATURA_FARK_BANDI_UST!r} "
                    f"THEN {_BANT_DEGER} END), {FATURA_FARK_BANDI_VARSAYILAN!r}) FROM settings "
                    f"WHERE key = '{FATURA_FARK_BANDI_AYARI}')")
# Tur 90-B (karar 2026-11-16: "sipariş 4 €, fatura 200 ₺; fark varmış gibi algılanıyor"): TL faturalı dövizli kalemde
# fark kalem kuruyla (sipariş günü) değil FATURA GÜNÜ kuruyla ölçülür; aradaki kur hareketi fiyat farkı DEĞİLDİR.
# Kur tablosu YOK (şema değişmez): fatura günü kuru kalemlerin KENDİ kurlarından türetilir — aynı firmada, dönem tarihi
# (sipariş tarihi) kalemin fatura tarihine eşit, aynı para birimli, kuru geçerli kalemlerin kuru. O günün kurları
# birbirinden en çok %2 ayrışıyorsa ortalaması, ayrışıyorsa ya da o gün kayıt yoksa BİLİNMİYOR (NULL — yakın gün tahmini yok).
#   fatura günü kuru (fk) biliniyor → r = fatura br ÷ (sipariş br × fk); 0,8–1,25 ya da K bandı 'tl' (fark TL = (fatura br
#     − sipariş br × fk) × gelen), satır toplamı / bant dışı 'supheli'. Kur farkı = sipariş br × (fk − kalem kuru) × gelen
#     (TL) AYRI sayılır, fiyat farkına GİRMEZ (`kur_farki_tl_sql`).
#   fk bilinmiyor → r = fatura br ÷ (sipariş br × kalem kuru); |r − 1| ≤ tolerans (Ayarlar fatura_kur_tolerans_pct,
#     varsayılan %3) 'tl' AMA fiyat farkı 0 ("aynı, kur toleransı içinde" — KAPI 2026-11-16: o küçük fark da kur farkı
#     olabilir; kalem kuruyla hesaplanmış fark fiyat farkı diye gösterilmez) · 0,8–1,25 ya da K bandı 'kur_farki' ("kur
#     farkı olabilir — fatura günü kuru yok": toplama girmez, listelenir, ayrı sayılır) · satır toplamı / bant dışı 'supheli'.
FATURA_KUR_TOL_AYARI = "fatura_kur_tolerans_pct"
FATURA_KUR_TOL_VARSAYILAN = AYARLAR[FATURA_KUR_TOL_AYARI][0]
FATURA_KUR_TOL_UST = 25.0
FATURA_GUNU_KUR_UYUM = 1.02                  # aynı günün kurları en çok %2 ayrışabilir (alış/satış, banka farkı)
FATURA_KUR_TOL_SQL = (f"(SELECT COALESCE(MAX(CASE WHEN {_BANT_DEGER} BETWEEN 0 AND {FATURA_KUR_TOL_UST!r} "
                      f"THEN {_BANT_DEGER} END), {FATURA_KUR_TOL_VARSAYILAN!r}) FROM settings "
                      f"WHERE key = '{FATURA_KUR_TOL_AYARI}')")
KUR_FARKI_ADI = "Kur farkı olabilir — fatura günü kuru yok"
FATURA_GUNU_KURU_KAYNAGI = "aynı firmada fatura günü tarihli, aynı para birimli siparişlerin kalem kuru"
KUR_TOLERANS_ADI = "Aynı, kur toleransı içinde"
TANIM_FATURA_GUNU_KURU = ("fatura günü kuru: kur tablosu yok — " + FATURA_GUNU_KURU_KAYNAGI + " (o günün kurları en çok "
                          "%2 ayrışıyorsa ortalaması; ayrışıyorsa ya da o gün sipariş yoksa bilinmiyor) · TL faturalı "
                          "dövizli kalemde fark fatura günü kuruyla: fiyat farkı = fatura br − sipariş br × fatura günü "
                          "kuru; kur farkı = sipariş br × (fatura günü kuru − kalem kuru), ayrı sayılır, fiyat farkına "
                          "girmez · fatura günü kuru yoksa kalem kuruyla oran ±%tolerans (Ayarlar: "
                          "fatura_kur_tolerans_pct, varsayılan %3) içindeyse aynı sayılır (fiyat farkı 0 — o küçük fark da "
                          "kur farkı olabilir), değilse 'kur farkı olabilir' "
                          "(toplama girmez, listelenir, ayrı sayılır)")


def fatura_gunu_kuru_sql(po: str = "po", oi: str = "oi") -> str:
    """Tur 90-B: kalemin fatura günü kuru (yukarıdaki kural) ya da NULL. Yalnız dövizli, fatura tarihli, fatura br > 0 ve
    fatura PB'si boş (tahmin) ya da TL olan kalemde aranır (diğerlerinde kullanılmaz — NULL). Python sınıflayıcı bunu
    kalemin `fatura_kuru` alanından okur (yükleyen sorgu bu ifadeyi seçer) — iki ayrı türetme yok."""
    return _fatura_gunu_kuru_alt_sql("AVG(x)", po, oi)


def fatura_gunu_kuru_adet_sql(po: str = "po", oi: str = "oi") -> str:
    """Tur 90-B: fatura günü kurunun KAYNAĞI — kurun türetildiği sipariş sayısı (fk bilinmiyorsa NULL). Yalnız gösterim
    (çekmece/liste kur notu: "aynı gün 3 siparişin kurundan"); sınıflama kullanmaz. `fatura_gunu_kuru_sql` ile aynı küme."""
    return _fatura_gunu_kuru_alt_sql("COUNT(DISTINCT o)", po, oi)


# Tur 90-B hız: fatura günü kuru kümesi (firma, gün, PB) → kur / kaynak sipariş sayısı İLİŞKİSİZ, gruplanmış küme.
# Eski biçim (kalem başına ilişkili tarama) planlayıcıda idx_orders_company ile firmanın TÜM siparişlerini tarıyordu.
# Küme `WITH fkk AS MATERIALIZED` ile deyim başına BİR kez kurulur; kalem yalnız (firma, gün, PB) ile arar. MATERIALIZED
# şart: engelsiz planlayıcı bazı deyimlerde (aylık plan) kümeyi her aramada baştan kuran eş-yordama (co-routine) çeviriyordu.
# Yalnız dövizli satırlar (TL kalem fk aramaz). GROUP BY firma NULL'ları bir arada toplar = eski `company_id IS`; kural aynı.
def _fatura_gunu_kuru_kumesi_sql(deger: str) -> str:
    return (f"SELECT fc, ft, fpb, (CASE WHEN MAX(x) <= MIN(x) * {FATURA_GUNU_KUR_UYUM!r} THEN {deger} END) AS d FROM "
            f"(SELECT p2.company_id AS fc, p2.donem_tarihi AS ft, {_pb_normal('p2', 'i2')} AS fpb, "
            f"{kalem_kur_sql('p2', 'i2')} AS x, p2.id AS o FROM purchase_orders p2 "
            f"JOIN order_items i2 ON i2.order_id = p2.id "
            f"WHERE {kur_gecerli_sql('p2', 'i2')} AND {iptal_disi('i2')} AND p2.donem_tarihi IS NOT NULL "
            f"AND {_pb_normal('p2', 'i2')} != '{YEREL_PB}') GROUP BY fc, ft, fpb")


def _fatura_gunu_kuru_kosulu_sql(po: str, oi: str) -> str:
    """fk yalnız dövizli, fatura tarihli, fatura br > 0, fatura PB'si boş ya da TL kalemde aranır."""
    fpb = f"NULLIF(TRIM(COALESCE({oi}.invoice_currency, '')), '')"
    return (f"{_pb_normal(po, oi)} != '{YEREL_PB}' AND {oi}.invoice_date IS NOT NULL "
            f"AND COALESCE({oi}.invoice_unit_price > 0, 0) AND ({fpb} IS NULL OR {fpb} = '{YEREL_PB}')")


def _fatura_gunu_kuru_baglanti_sql(t: str, po: str, oi: str) -> str:
    """Küme satırı `t` ile kalemin (fatura günü, firma, PB) eşleşmesi (küme bu üçlüde tekil — en çok bir satır)."""
    return f"{t}.ft = {oi}.invoice_date AND {t}.fc IS {po}.company_id AND {t}.fpb = {_pb_normal(po, oi)}"


def _fatura_gunu_kuru_alt_sql(deger: str, po: str, oi: str) -> str:
    return (f"(CASE WHEN {_fatura_gunu_kuru_kosulu_sql(po, oi)} THEN "
            f"(WITH fkk AS MATERIALIZED ({_fatura_gunu_kuru_kumesi_sql(deger)}) SELECT fkk.d FROM fkk "
            f"WHERE {_fatura_gunu_kuru_baglanti_sql('fkk', po, oi)}) END)")


# ─── Tur 91-B/91-D: TEKLİF KURU — TEK tanım (karar 2026-11-25: "TL karşılıklarını karşılaştırıp teklifin orijinal para
# birimini de göstermek varken hesaplanamadı demek??"). Teklif ↔ sipariş ve teklif ↔ teklif kıyası farklı para biriminde TL
# karşılığı üzerinden yapılır. HİÇBİR EKRAN KENDİ KUR SEÇİMİNİ YAPMAZ: hepsi `teklif_tl_kuru` / `teklif_cevir` / `kiyas_kuru`.
# KIYAS TARİHİ (KAPI S1, 2026-11-25 — "o gün bu tekliften alsaydık kaça gelirdi?"): teklif ↔ sipariş kıyasında SİPARİŞ
# TARİHİ; teklif ↔ teklif kıyasında grubun kıyas siparişi varsa onun tarihi, yoksa teklifin tarihi.
# Teklif para biriminin TL kuru, sırayla: (a) kalem ile aynı para birimi → çevrim yok (nesne AYNEN, davranış birebir eski) ·
# TL teklif → 1 · (b) kıyas günündeki SİPARİŞ kuru: aynı firmada aynı para birimli siparişlerin kalem kuru — fatura günü kuru
# KÜMESİYLE AYNI (iptal dışı, kur geçerli, o günün kurları en çok %2 ayrışıyorsa ortalaması); aynı gün, yoksa en yakın gün
# (en çok ±TEKLIF_KUR_GUN; eşitlikte önceki gün) · (c) teklifin KENDİ kuru (`quotes.exchange_rate`, teklif tarihindeki kur) —
# yalnız `kur_durumu` "gecerli" VE kur sapma denetiminden geçerse (K1: aynı firma + para biriminin sipariş kurları medyanından,
# sipariş kuru yoksa teklif kurları medyanından KUR_SUPHE_KAT kat sapmıyorsa) · (d) kur yok: kıyas yok (0 değil, ayrı sayılır).
# Sipariş tarafı: kalemin kendi kuru; dövizli kalemin kuru yoksa (S2) kalemin para birimi için aynı (b) kuralı; o da yoksa
# kur yok. Çevrili kopyada kaynak `kur_kaynak` ('tl' | 'siparis' | 'teklif'), kıyas tarihinin esası `kur_esas`.
TEKLIF_KUR_GUN = 7
TEKLIF_KURU_KAYNAGI = "aynı firmada aynı para birimli siparişlerin kalem kuru"
TANIM_TEKLIF_KURU = ("teklif kıyası farklı para biriminde TL karşılığıyla, kıyas tarihi SİPARİŞ TARİHİ (siparişsiz teklif "
                     "grubunda teklifin tarihi): TL teklif kur 1; dövizli teklif önce kıyas günündeki sipariş kuru ("
                     + TEKLIF_KURU_KAYNAGI + ", o günün kurları en çok %2 ayrışıyorsa ortalaması; aynı gün yoksa en "
                     f"yakın gün, en çok ±{TEKLIF_KUR_GUN} gün, eşitlikte önceki gün), yoksa teklifin kendi kuru (teklif "
                     f"tarihindeki kur; geçerliyse ve aynı para biriminin kur medyanından {KUR_SUPHE_KAT:g} kat sapmıyorsa); "
                     "sipariş tarafı kalemin kendi kuru, kalemin kuru yoksa aynı kuralla sipariş günü kuru; kur yoksa "
                     "kıyaslanmaz (veri yok, ayrı sayılır). Aynı para biriminde çevrim yapılmaz")


class TeklifKurlari(dict):
    """`teklif_kurlari` dönüşü: (firma, PB) → [(gün, kur, kaynak sipariş sayısı)] artan gün + `teklif_medyan`
    ((firma, PB) → geçerli teklif kurlarının medyanı; sipariş kuru olmayan para biriminde K1 sapma denetiminin yedeği).
    Düz sözlük de kabul edilir (o zaman teklif kuru medyanı yok)."""

    def __init__(self, *a, teklif_medyan=None, **kw):
        super().__init__(*a, **kw)
        self.teklif_medyan = teklif_medyan or {}
        self.medyan_onbellek: Dict[tuple, Optional[float]] = {}


def teklif_kurlari(conn) -> dict:
    """TeklifKurlari (yukarıda). Sipariş kurları fatura günü kuruyla AYNI SQL'den (`_fatura_gunu_kuru_kumesi_sql`): iki ayrı
    türetme yok. Teklif kuru medyanı geçerli (kur > alt sınır) teklif kurlarından. Gölge görünüm (yetki) üzerinden okunur.
    İstek başına BİR kez okunur (çağıran saklar)."""
    out: Dict[tuple, list] = {}
    for fc, ft, fpb, kur, n in conn.execute(
            f"SELECT a.fc, a.ft, a.fpb, a.d, b.d FROM ({_fatura_gunu_kuru_kumesi_sql('AVG(x)')}) a "
            f"JOIN ({_fatura_gunu_kuru_kumesi_sql('COUNT(DISTINCT o)')}) b "
            f"ON a.fc IS b.fc AND a.ft = b.ft AND a.fpb = b.fpb WHERE a.d IS NOT NULL"):
        g = _gun(ft)
        if g:
            out.setdefault((fc, fpb), []).append((g, float(kur), n))
    for v in out.values():
        v.sort()
    tq: Dict[tuple, list] = {}
    for fc, cur, kur in conn.execute("SELECT company_id, currency, exchange_rate FROM quotes WHERE exchange_rate > ?",
                                     (KUR_ALT_SINIR,)):
        pb = para_birimi(cur)
        if pb and pb != YEREL_PB:
            tq.setdefault((fc, pb), []).append(float(kur))
    import statistics
    return TeklifKurlari(out, teklif_medyan={k: statistics.median(v) for k, v in tq.items()})


def _gun(v):
    from datetime import date as _date
    if not v:
        return None
    try:
        return _date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def teklif_kuru(kurlar, company_id, pb, tarih) -> Optional[dict]:
    """`pb`nin `tarih` günündeki SİPARİŞ kuru (yukarıdaki (b) kuralı) → {"kur", "gun" (kıyas günü − kur günü: + önce,
    − sonra), "adet"} ya da None. TL: 1."""
    if pb == YEREL_PB:
        return {"kur": 1.0, "gun": 0, "adet": None}
    g = _gun(tarih)
    satirlar = (kurlar or {}).get((company_id, pb))
    if not g or not satirlar:
        return None
    import bisect
    i = bisect.bisect_left(satirlar, (g,))
    aday = [satirlar[j] for j in (i - 1, i) if 0 <= j < len(satirlar)]
    en = min(aday, key=lambda s: (abs((g - s[0]).days), 0 if s[0] <= g else 1), default=None)
    if en is None or abs((g - en[0]).days) > TEKLIF_KUR_GUN:
        return None
    return {"kur": en[1], "gun": (g - en[0]).days, "adet": en[2]}


def kur_medyani(kurlar, company_id, pb) -> Optional[float]:
    """K1 sapma denetiminin medyanı (TEK yer): aynı firma + para biriminin sipariş kurları (gün kurları) medyanı; sipariş
    kuru yoksa aynı firma + para biriminin geçerli teklif kurları medyanı; ikisi de yoksa None (sapma denetlenemez)."""
    if not kurlar or not pb or pb == YEREL_PB:
        return None
    onb = getattr(kurlar, "medyan_onbellek", None)
    k = (company_id, pb)
    if onb is not None and k in onb:
        return onb[k]
    import statistics
    xs = [s[1] for s in kurlar.get(k, ())]
    m = statistics.median(xs) if xs else getattr(kurlar, "teklif_medyan", {}).get(k)
    if onb is not None:
        onb[k] = m
    return m


def _ham_kur(q):
    v = q.get("exchange_rate")
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


def teklif_kur_durumu(q, kurlar=None) -> str:
    """Teklifin KENDİ kurunun durumu — 'gecerli' | 'yok' | 'supheli' (K1 TEK denetim: `kur_durumu` + `kur_medyani` sapması).
    Sipariş çekmecesinin "teklif kuru" sütunu da bunu okur."""
    pb = para_birimi(q.get("currency"))
    return kur_durumu(q.get("currency"), _ham_kur(q), kur_medyani(kurlar, q.get("company_id"), pb))


def teklif_kendi_kuru(q, kurlar=None) -> Optional[float]:
    """Teklif satırının KENDİ kuru (`quotes.exchange_rate`) — yalnız `teklif_kur_durumu` "gecerli" ise; değilse None."""
    v = _ham_kur(q)
    return v if v is not None and teklif_kur_durumu(q, kurlar) == "gecerli" else None


def teklif_tl_kuru(q, kurlar, kiyas_tarihi=None) -> Optional[dict]:
    """Teklifin TL kuru — KUR ÖNCELİĞİ TEK TANIM (yukarıdaki blok). `kiyas_tarihi`: teklif ↔ sipariş kıyasında SİPARİŞ
    tarihi (teklif ↔ teklifte grubun kıyas siparişinin tarihi); yoksa teklifin tarihi. → {"kur", "kaynak": 'tl' | 'siparis'
    | 'teklif', "gun", "esas": 'siparis' | 'teklif' (kıyas tarihi neye göre), "supheli_kur": teklifin şüpheli kendi kuru
    (sipariş kuru kullanıldığında not için) ya da None} ya da None (kur yok)."""
    qpb = para_birimi(q.get("currency"))
    if qpb == YEREL_PB:
        return {"kur": 1.0, "kaynak": "tl", "gun": 0, "esas": None, "supheli_kur": None}
    tarih, esas = (kiyas_tarihi, "siparis") if _gun(kiyas_tarihi) else (q.get("quote_date"), "teklif")
    durum = teklif_kur_durumu(q, kurlar)
    tk = teklif_kuru(kurlar, q.get("company_id"), qpb, tarih)
    if tk is not None:
        return {"kur": tk["kur"], "kaynak": "siparis", "gun": tk["gun"], "esas": esas,
                "supheli_kur": _ham_kur(q) if durum == "supheli" else None}
    if durum == "gecerli" and _ham_kur(q) is not None:
        return {"kur": _ham_kur(q), "kaynak": "teklif", "gun": 0, "esas": esas, "supheli_kur": None}
    return None


def _kur_gunu_metni(g) -> str:
    return "" if not g else f", en yakın sipariş {abs(g)} gün {'önce' if g > 0 else 'sonra'}"


def teklif_kur_kaynagi_metni(kaynak, esas=None, gun=0, supheli_kur=None) -> Optional[str]:
    """Kullanılan kurun kaynağı: "sipariş günü kuru" / "teklif tarihindeki sipariş kuru" / "teklif tarihindeki kur";
    teklifin kendi kuru şüpheliyse "; teklif kuru şüpheli (4,50), sipariş kuru kullanıldı"."""
    if kaynak == "teklif":
        return "teklif tarihindeki kur"
    if kaynak != "siparis":
        return None
    ne = ("sipariş günü kuru" if esas == "siparis" else "teklif tarihindeki sipariş kuru") + _kur_gunu_metni(gun)
    if supheli_kur is not None:
        ne += f"; teklif kuru şüpheli ({kur_metni(supheli_kur)}), sipariş kuru kullanıldı"
    return ne


def teklif_kur_metni(c) -> Optional[str]:
    """Çevrili teklifin kur notu: "teklif 4,10 USD · kur 34,50 (sipariş günü kuru)" / "(teklif tarihindeki kur)" /
    "(sipariş günü kuru, en yakın sipariş 3 gün önce)" / "(…; teklif kuru şüpheli (4,50), sipariş kuru kullanıldı)"."""
    if not c or not c.get("ham_pb"):
        return None
    ne = teklif_kur_kaynagi_metni(c.get("kur_kaynak"), c.get("kur_esas"), c.get("kur_gun") or 0, c.get("kur_supheli"))
    kur = "" if c["ham_pb"] == YEREL_PB else f" · kur {kur_metni(c['teklif_kuru'])}" + (f" ({ne})" if ne else "")
    if c.get("kalem_kuru_kaynak") == "siparis":
        kur += f" · kalem kuru yok, sipariş günü kuru {kur_metni(c['kalem_kuru'])}"
    return f"teklif {tr_sayi(c['ham_fiyat'], 2)} {c['ham_pb']}{kur}"


def teklif_kur_yok_metni(pb) -> str:
    return (f"kur yok ({pb}: ±{TEKLIF_KUR_GUN} gün içinde aynı firmada {pb} sipariş yok, teklif kuru boş/geçersiz/"
            "şüpheli)")


def kalem_tl_kuru(kalem_kur, cur, company_id, kurlar, kiyas_tarihi) -> Optional[dict]:
    """Sipariş tarafının (kalem) TL kuru: TL 1 · kalemin kendi geçerli kuru · (S2) kalemin kuru yoksa kalemin para birimi
    için sipariş günü kuru (`teklif_kuru`, aynı (b) kuralı) · yoksa None. → {"kur", "kaynak": 'tl' | 'kalem' | 'siparis'}."""
    if cur == YEREL_PB:
        return {"kur": 1.0, "kaynak": "tl"}
    if kur_gecerli(kalem_kur):
        return {"kur": float(kalem_kur), "kaynak": "kalem"}
    tk = teklif_kuru(kurlar, company_id, cur, kiyas_tarihi)
    return None if tk is None else {"kur": tk["kur"], "kaynak": "siparis"}


def teklif_cevir(q: dict, cur, kalem_kur, kurlar, kiyas_tarihi=None) -> tuple:
    """Teklifi kalemin para birimine (`cur`, normalleşmiş) TL karşılığı üzerinden çevirir → (teklif, durum). `kiyas_tarihi`
    = SİPARİŞ tarihi (S1; verilmezse teklifin tarihi). durum: 'ayni' (aynı PB: nesne AYNEN döner) · 'cevrildi' (kopya: price
    = fiyat × teklif kuru ÷ kalem kuru; ham_fiyat, ham_pb, teklif_kuru, kur_kaynak, kur_esas, kur_gun, kur_supheli,
    kalem_kuru, kalem_kuru_kaynak, fiyat_tl eklenir) · 'kur_yok' (teklifin TL kuru yok) · 'kalem_kur_yok' (kalemin kuru yok,
    sipariş günü kuru da yok) · 'cevrimsiz' (çağıran kur dizini vermedi ya da fiyat/PB yok: eski davranış, kıyas yok)."""
    qpb = para_birimi(q.get("currency"))
    if qpb == cur:
        return q, "ayni"
    if kurlar is None or not qpb or not cur or q.get("price") is None or not q["price"] > 0:
        return q, "cevrimsiz"
    kk = kalem_tl_kuru(kalem_kur, cur, q.get("company_id"), kurlar, kiyas_tarihi)
    if kk is None:
        return q, "kalem_kur_yok"
    tk = teklif_tl_kuru(q, kurlar, kiyas_tarihi)
    if tk is None:
        return q, "kur_yok"
    return {**q, "price": q["price"] * tk["kur"] / kk["kur"], "currency": cur, "ham_fiyat": q["price"], "ham_pb": qpb,
            "teklif_kuru": tk["kur"], "kur_kaynak": tk["kaynak"], "kur_esas": tk["esas"], "kur_gun": tk["gun"],
            "kur_supheli": tk["supheli_kur"], "kalem_kuru": kk["kur"], "kalem_kuru_kaynak": kk["kaynak"],
            "fiyat_tl": q["price"] * tk["kur"]}, "cevrildi"


def teklifleri_cevir(qs, cur, kalem_kur, kurlar, kiyas_tarihi=None) -> tuple:
    """`teklif_cevir` listeye → (aynı/çevrili teklifler, kuru bulunamayan teklifler). Çevrilemeyen teklif ilk listeye girmez."""
    tamam, kur_yok = [], []
    for q in qs:
        x, d = teklif_cevir(q, cur, kalem_kur, kurlar, kiyas_tarihi)
        if d in ("ayni", "cevrildi"):
            tamam.append(x)
        elif d in ("kur_yok", "kalem_kur_yok"):
            kur_yok.append(q)
    return tamam, kur_yok


def kiyas_kuru(kurlar, pb, q, teklifler=(), kiyas_tarihi=None) -> Optional[float]:
    """Siparişsiz (ya da bölünmüş) teklif grubunda (teklif ↔ teklif) kıyas para biriminin (`pb`) TL kuru. Kıyas günü:
    grubun kıyas siparişi varsa onun tarihi (`kiyas_tarihi`), yoksa `q` teklifinin tarihi. Aynı öncelik: o günün sipariş
    kuru (`teklif_kuru`) → grupta `pb` cinsinden, K1 denetiminden geçen KENDİ kuru olan teklif (kıyas gününe en yakın, en çok
    ±TEKLIF_KUR_GUN gün, eşitlikte önceki) → None. TL: 1."""
    if pb == YEREL_PB:
        return 1.0
    tarih = kiyas_tarihi if _gun(kiyas_tarihi) else q.get("quote_date")
    t = teklif_kuru(kurlar, q.get("company_id"), pb, tarih)
    if t:
        return t["kur"]
    g = _gun(tarih)
    if g:
        aday = [(_gun(t.get("quote_date")), teklif_kendi_kuru(t, kurlar)) for t in teklifler
                if para_birimi(t.get("currency")) == pb]
        aday = [(d, k) for d, k in aday if d and k is not None and abs((g - d).days) <= TEKLIF_KUR_GUN]
        if aday:
            return min(aday, key=lambda s: (abs((g - s[0]).days), 0 if s[0] <= g else 1))[1]
    return None


FATURA_KDV_ADAYLARI = (20, 10, 1, 0)         # yüzde, büyükten küçüğe (karar: %20, %10, %1; KAPI: %0 muaf/ihracat geçerli oran)
KDV_ORAN_TOLERANS = 0.5                      # puan: KDV tutarından çıkan oran adaya bu kadar yakınsa o aday (KAPI 48-T)
FATURA_KDV_SINIFLARI = ("kdv_belirsiz", "kdv_tutarsiz")
TANIM_FATURA_FIYAT_SINIFI = ("fatura fiyat sınıfı: r = fatura br ÷ sipariş br · 0,8–1,25 aynı para birimi · dövizli kalemde "
                             "r ÷ kur 0,8–1,25 ise fatura TL yazılmış kabul (fark TL = fatura br − sipariş br × fatura "
                             "günü kuru; aşağıda) · "
                             "fark yalnız güvenilir bantta sayılır: r (TL faturada r ÷ kur) 1/K ile K arası, sınırlar "
                             "dahil (K = Ayarlar: fatura_fark_bandi, varsayılan 2 → 0,5–2) · bant dışı birim/tutar "
                             "uyumsuz (fatura satırın kendi miktar/birimine göre yazılmış olabilir — toplama girmez, fatura "
                             "tutarı yok, ayrı sayılır) · sipariş miktarı > 1 ve fatura br ≈ sipariş br × sipariş miktarı / "
                             "× gelen / KDV hariç satır tutarı (±%0,5) ise 'faturaya satır toplamı yazılmış' (uyumsuz, "
                             "ayrı sayılır) · "
                             "fatura para birimi dökümde varsa tahmin yapılmaz: aynı PB doğrudan oran, TL fatura + dövizli "
                             "kalem kalem kuruyla, diğer çiftler 'kur yok' (toplama girmez, ayrı sayılır) · KDV dahil fatura "
                             "br gerçek oranla arındırılır (dökümdeki KDV oranı ya da kalemin KDV tutarı ÷ KDV hariç tutar); "
                             "oran yoksa ya da %20/%10/%1'e uymuyorsa fark doğrulanamaz (toplama girmez, ayrı sayılır) · "
                             + TANIM_FATURA_GUNU_KURU)
TANIM_FATURA_PB = ("fatura para birimi: dökümde 'Fatura PB' sütunu doluysa dökümden; boşsa tahmin — fatura br ÷ sipariş br "
                   "oranı kurla tutuyorsa TL, değilse kalemin para birimi; fatura fiyatı yoksa boş")
TANIM_FATURA_KDV = ("KDV: dökümdeki 'KDV dahil' (1 = fatura br KDV dahil, 0 = hariç); dahilse GERÇEK oran düşülür — dökümdeki "
                    "'Fatura KDV Oranı' ya da kalemin KDV tutarı ÷ KDV hariç tutar (%20/%10/%1 ±0,5 puan); oran yoksa "
                    "'oran yok', uymuyorsa 'oran tutarsız' — fark doğrulanamaz, toplama girmez, ayrı sayılır; "
                    "tahmin yapılmaz; boş = bilinmiyor")


def kdv_tutari_sql(oi: str = "oi") -> str:
    """Kalemin KDV TUTARI serbest alandan (extra.kdv — Canias "KDV" sütunu; yalnız sayı tipli JSON değer), yoksa NULL."""
    return (f"(CASE WHEN json_valid({oi}.extra) AND json_type({oi}.extra, '$.kdv') IN ('integer', 'real') "
            f"THEN json_extract({oi}.extra, '$.kdv') END)")


def _kdv_aday_sql(x: str) -> str:
    t = " ".join(f"WHEN ABS({x} - {a}) <= {KDV_ORAN_TOLERANS!r} THEN {a}" for a in FATURA_KDV_ADAYLARI)
    return f"(CASE {t} END)"


# SQL: tüm fatura ifadeleri TEK ilişkili alt sorgu üzerinden (her ara değer bir kez yazılır — ifade metni şişmez). Ara
# adlar: f (fatura br) · b (sipariş br) · g (gelen) · s (kalem PB kanonik) · kur (kalem kuru ham) · kv (kur geçerli 0/1) ·
# fp (fatura PB dökümden, boş → NULL) · v (KDV dahil 0/1/NULL) · vr (dökümdeki KDV oranı %) · ex / ic (KDV hariç / dahil
# tutar) · kt (KDV tutarı, extra) · m (mod) · ref (karşılaştırılan sipariş br, fatura PB'sinde) · ko (kaynak oran %, ham) ·
# kd (KDV durumu: 'belirsiz' | 'tutarsiz' | NULL) · o (düşülen oran %) · fn (net fatura br, fatura PB'sinde) · c (sınıf) ·
# fbr (net fatura br, KALEMİN para biriminde; 'kur_yok' / KDV doğrulanamaz → NULL) · Tur 89: q (sipariş miktarı) ·
# kb (fark bandı K, Ayarlar) · x (net fatura br ÷ ref — yalnız satır toplamı için; ekrandaki "oran ×…" fatura_orani_sql) · st (satır toplamı yazılmış 0/1) ·
# Tur 90-B: fk (fatura günü kuru, `fatura_gunu_kuru_sql`; bilinmiyorsa NULL) · ktol (kur toleransı %, Ayarlar).
def fatura_ifadesi_sql(ifade: str, po: str = "po", oi: str = "oi") -> str:
    """`ifade` (yukarıdaki ara adlarla yazılmış SQL) → kalem başına tek değer döndüren ilişkili alt sorgu."""
    lo, hi = FATURA_FIYAT_BANDI
    p = SATIR_TOPLAMI_PAY
    l0 = (f"SELECT {oi}.invoice_unit_price AS f, {oi}.unit_price AS b, {oi}.received_qty AS g, {_pb_normal(po, oi)} AS s, "
          f"{kalem_kur_sql(po, oi)} AS kur, {kur_gecerli_sql(po, oi)} AS kv, "
          f"NULLIF(TRIM(COALESCE({oi}.invoice_currency, '')), '') AS fp, {oi}.invoice_vat_included AS v, "
          f"{oi}.invoice_vat_rate AS vr, {oi}.amount_excl_tax AS ex, {oi}.amount_incl_tax AS ic, {kdv_tutari_sql(oi)} AS kt, "
          f"{oi}.quantity AS q, {FATURA_BANDI_SQL} AS kb, {fatura_gunu_kuru_sql(po, oi)} AS fk, "
          f"{FATURA_KUR_TOL_SQL} AS ktol")
    l1 = (f"SELECT *, (CASE WHEN fp IS NULL THEN NULL WHEN fp = s THEN 'ayni' WHEN fp = '{YEREL_PB}' AND kv THEN 'tl' "
          f"ELSE 'kur_yok' END) AS m FROM ({l0})")
    l2 = (f"SELECT *, (CASE m WHEN 'tl' THEN b * kur WHEN 'ayni' THEN b ELSE (CASE WHEN m IS NULL AND s != '{YEREL_PB}' "
          f"AND kv AND MAX(f * 1.0 / (b * kur), (b * kur) / (f * 1.0)) < MAX(f * 1.0 / b, b / (f * 1.0)) "
          f"THEN b * kur ELSE b END) END) AS ref FROM ({l1})")
    l3 = (f"SELECT *, (CASE WHEN v IS NOT 1 THEN NULL WHEN vr IS NOT NULL THEN vr WHEN ex > 0 AND ic > 0 "
          f"THEN (ic - ex) * 100.0 / ex WHEN ex > 0 AND kt IS NOT NULL THEN kt * 100.0 / ex END) AS ko FROM ({l2})")
    l3b = (f"SELECT *, (CASE WHEN v IS NOT 1 THEN NULL WHEN ko IS NULL THEN 'belirsiz' "
           f"WHEN vr IS NULL AND {_kdv_aday_sql('ko')} IS NULL THEN 'tutarsiz' END) AS kd, "
           f"(CASE WHEN v IS NOT 1 OR ko IS NULL THEN NULL WHEN vr IS NOT NULL THEN vr ELSE {_kdv_aday_sql('ko')} END) "
           f"AS ks FROM ({l3})")
    l3c = (f"SELECT *, (CASE WHEN ks IS NULL OR NOT (COALESCE(f > 0, 0) AND COALESCE(b > 0, 0)) OR m IS 'kur_yok' "
           f"THEN NULL WHEN ks = CAST(ks AS INTEGER) THEN CAST(ks AS INTEGER) ELSE ks END) AS o FROM ({l3b})")
    l4 = f"SELECT *, (CASE WHEN o IS NULL THEN f ELSE f / (1 + o / 100.0) END) AS fn FROM ({l3c})"
    # Tur 89: x = fn ÷ ref; satır toplamı = q > 1 ve x ≈ q / g / (ex ÷ b) (±%0,5) — Python eşi `_satir_toplami`
    l4b = (f"SELECT *, fn * 1.0 / ref AS x, (CASE WHEN q > 1 AND (ABS(fn * 1.0 / ref - q) <= {p!r} * q "
           f"OR (g > 0 AND ABS(fn * 1.0 / ref - g) <= {p!r} * g) "
           f"OR (ex > 0 AND ABS(fn * 1.0 / ref - ex * 1.0 / b) <= {p!r} * ex / b)) THEN 1 ELSE 0 END) AS st FROM ({l4})")
    # Tur 90-B: TL faturalı dövizli kalem — fatura günü kuru (fk) biliniyorsa oran onunla (rf), bilinmiyorsa kalem kuruyla
    # (rk): tolerans içi 'tl', 0,8–1,25 / K bandı 'kur_farki' (kur farkı olabilir). Python eşi `_tl_sinifi`.
    rk, rf = "fn * 1.0 / b / kur", "fn * 1.0 / b / fk"
    rt = "fn * 1.0 / b / COALESCE(fk, kur)"          # fk varsa rf, yoksa rk — tek oran, ifade bir kez yazılır
    tl_c = (f"(CASE WHEN {rt} BETWEEN {lo!r} AND {hi!r} THEN (CASE WHEN fk IS NOT NULL "
            f"OR ABS({rt} - 1) <= ktol / 100.0 + 1e-9 THEN 'tl' ELSE 'kur_farki' END) WHEN st = 1 THEN 'supheli' "
            f"WHEN {rt} BETWEEN 1.0 / kb AND kb THEN (CASE WHEN fk IS NOT NULL THEN 'tl' ELSE 'kur_farki' END) "
            f"ELSE 'supheli' END)")
    # m 'tl' (fatura PB dökümden TL) → tl_c 'ayni' denetiminden ÖNCE; m NULL (tahmin) → 'ayni' değilse ve oran kurla
    # (rk ya da fk varken rf) 0,8–1,25'teyse tl_c — iki dal tek WHEN'de (tl_c bir kez yazılır; sıra ve sonuç aynı)
    l5 = (f"SELECT *, (CASE WHEN NOT (COALESCE(f > 0, 0) AND COALESCE(b > 0, 0)) THEN NULL "
          f"WHEN m IS 'kur_yok' THEN 'kur_yok' "
          f"WHEN kd IS 'belirsiz' THEN 'kdv_belirsiz' WHEN kd IS 'tutarsiz' THEN 'kdv_tutarsiz' "
          f"WHEN m IS 'tl' OR (m IS NULL AND NOT (fn * 1.0 / b BETWEEN {lo!r} AND {hi!r}) AND s != '{YEREL_PB}' AND kv "
          f"AND ({rk} BETWEEN {lo!r} AND {hi!r} OR (fk IS NOT NULL AND {rf} BETWEEN {lo!r} AND {hi!r}))) THEN {tl_c} "
          f"WHEN fn * 1.0 / b BETWEEN {lo!r} AND {hi!r} THEN 'ayni' "
          f"WHEN st = 1 THEN 'supheli' "
          f"WHEN fn * 1.0 / b BETWEEN 1.0 / kb AND kb THEN 'normal' ELSE 'supheli' END) AS c FROM fa")
    l6 = (f"SELECT *, (CASE WHEN c = 'tl' THEN fn / COALESCE(fk, kur) "
          f"WHEN c IN ('kur_yok', 'kur_farki', 'kdv_belirsiz', 'kdv_tutarsiz') THEN NULL "
          f"ELSE fn END) AS fbr FROM ({l5})")
    # Tur 90-B hız: l0–l4b tek düzleştirme engelinin (MATERIALIZED, kalem başına bir satır) arkasında. Engelsiz SQLite her
    # ara adı (fn, st, fk…) başvurulduğu her yere ifade olarak kopyalar — sınıf ifadesi fn'i ~10 kez açıp bayt kodu ×3
    # büyüdü (ölçüm 2026-11-16). Engelle fn/st/fk kalem başına BİR kez hesaplanır, l5–l6 sütun okur. Değerler aynı.
    return f"(WITH fa AS MATERIALIZED ({l4b}) SELECT {ifade} FROM ({l6}))"


def fatura_fiyat_sinifi_sql(po: str = "po", oi: str = "oi") -> str:
    """Kalemin fatura fiyat sınıfı: 'ayni' | 'tl' | 'supheli' (birim/tutar uyumsuz) | 'normal' (fark bandı içi) |
    'kur_yok' (yalnız fatura PB dökümden) | 'kur_farki' (Tur 90-B: TL fatura, fatura günü kuru yok, kur farkı olabilir) |
    'kdv_belirsiz' / 'kdv_tutarsiz' (KDV dahil, gerçek oran yok / uymuyor) | NULL (iki birim fiyattan biri boş/≤0).
    Python eşi `fatura_fiyat_sinifi(k)` (test_t47e / test_t48l denkliği sınar)."""
    return fatura_ifadesi_sql("c", po, oi)


def fatura_orani_sql(po: str = "po", oi: str = "oi") -> str:
    """Tur 89: bant kararındaki oran — uyumsuz nedenindeki "oran ×…": TL fatura (döküm modu 'tl' ya da tahmin 'tl' sınıfı)
    net fatura br ÷ (sipariş br × kur), diğer her durumda net fatura br ÷ sipariş br (bant da bununla sınanır; satır toplamı
    ara adı `x` ile karıştırılmaz — x tahmin modunda yakın yoruma göre ref'e bölünür, bant oranı değildir). Python eşi
    `fatura_orani`."""
    return fatura_ifadesi_sql("(CASE WHEN NOT (COALESCE(f > 0, 0) AND COALESCE(b > 0, 0)) THEN NULL "
                              "WHEN m IS 'tl' OR c IN ('tl', 'kur_farki') THEN fn * 1.0 / b / COALESCE(fk, kur) "
                              "ELSE fn * 1.0 / b END)", po, oi)


def fatura_satir_toplami_sql(po: str = "po", oi: str = "oi") -> str:
    """Tur 89: 1 = birim/tutar uyumsuz VE faturaya satır toplamı yazılmış · 0 = değil. Python eşi `fatura_satir_toplami`."""
    return fatura_ifadesi_sql("(CASE WHEN c = 'supheli' AND st = 1 THEN 1 ELSE 0 END)", po, oi)


def fatura_br_kalem_pb_sql(po: str = "po", oi: str = "oi") -> str:
    """Net (KDV'den arındırılmış) fatura br KALEMİN para biriminde: 'tl' → ÷ kur · 'kur_yok' / KDV doğrulanamaz → NULL."""
    return fatura_ifadesi_sql("fbr", po, oi)


def fatura_kdv_orani_sql(po: str = "po", oi: str = "oi") -> str:
    """KDV dahil kalemde düşülen GERÇEK oran (yüzde: dökümden ya da KDV tutarından %20 | %10 | %1); KDV dahil değil /
    oran bilinmiyor / tutarsız / kur yok → NULL."""
    return fatura_ifadesi_sql("o", po, oi)


def fatura_kdv_durumu_sql(po: str = "po", oi: str = "oi") -> str:
    """KDV dahil kalemde oranın durumu: 'belirsiz' (oran / KDV tutarı yok) · 'tutarsiz' (KDV tutarından çıkan oran adaylara
    uymuyor) · NULL (oran biliniyor ya da KDV dahil değil)."""
    return fatura_ifadesi_sql("kd", po, oi)


def fatura_pb_sql(po: str = "po", oi: str = "oi") -> str:
    """Fatura para birimi: dökümden (fp) varsa o; yoksa tahmin ('tl' / 'kur_farki' sınıfı → TL, diğer kalem PB) · Tur 90-B:
    sınıfsız kalemde (sipariş br boş/≤0) fatura br > 0 ise kalem PB, fatura br yoksa NULL (TANIM_FATURA_PB "fatura fiyatı
    yoksa boş") — Python `fatura_para_birimi` ile birebir (eskiden Python kalem PB, SQL NULL dönüyordu)."""
    return fatura_ifadesi_sql(f"(CASE WHEN fp IS NOT NULL THEN fp WHEN c IS NULL THEN (CASE WHEN COALESCE(f > 0, 0) "
                              f"THEN s END) WHEN c IN ('tl', 'kur_farki') "
                              f"THEN '{YEREL_PB}' ELSE s END)", po, oi)


def fatura_pb_dokumden_sql(oi: str = "oi") -> str:
    """1 = fatura PB dökümden (gerçek) · 0 = tahmin."""
    return f"(NULLIF(TRIM(COALESCE({oi}.invoice_currency, '')), '') IS NOT NULL)"


def kdv_metni_sql(po: str = "po", oi: str = "oi") -> str:
    """Ekran/Excel metni: 'Dahil (%20 düşüldü)' · 'Dahil (oran yok)' · 'Dahil (oran tutarsız)' · 'Dahil' (fiyat ya da kur
    yok) · 'Hariç' · NULL."""
    return fatura_ifadesi_sql("(CASE v WHEN 1 THEN (CASE WHEN o IS NOT NULL THEN 'Dahil (%' || REPLACE(o, '.', ',') || "
                              "' düşüldü)' WHEN kd = 'belirsiz' THEN 'Dahil (oran yok)' WHEN kd = 'tutarsiz' "
                              "THEN 'Dahil (oran tutarsız)' ELSE 'Dahil' END) WHEN 0 THEN 'Hariç' END)", po, oi)


# Birim/tutar uyumsuz (şüpheli) kalem koşulu — po, oi takma adlı; iptal kalem hariç. Fatura farkı TL toplamına girmez.
SUPHELI_FIYAT_SQL = f"({fatura_fiyat_sinifi_sql()} = 'supheli' AND {IPTAL_DISI})"
# Tur 89: uyumsuzun alt kümesi — faturaya satır toplamı yazılmış (1 × toplam); ayrı sayaç
FATURA_SATIR_TOPLAMI_SQL = f"({fatura_satir_toplami_sql()} = 1 AND {IPTAL_DISI})"
# Tur 48-L: fatura PB dökümden ama çapraz kur yok — toplama girmez, ayrı sayılır (şüpheli DEĞİL)
FATURA_KUR_YOK_SQL = f"({fatura_fiyat_sinifi_sql()} = 'kur_yok' AND {IPTAL_DISI})"
# Tur 90-B: TL fatura, fatura günü kuru yok, kalem kuruyla oran tolerans dışı — kur farkı olabilir; toplama girmez, ayrı sayılır
FATURA_KUR_FARKI_SQL = f"({fatura_fiyat_sinifi_sql()} = 'kur_farki' AND {IPTAL_DISI})"
# Tur 48-T: KDV dahil, gerçek oran yok / tutarsız — fark doğrulanamaz, toplama girmez, ayrı sayılır
FATURA_KDV_BELIRSIZ_SQL = f"({fatura_fiyat_sinifi_sql()} = 'kdv_belirsiz' AND {IPTAL_DISI})"
FATURA_KDV_TUTARSIZ_SQL = f"({fatura_fiyat_sinifi_sql()} = 'kdv_tutarsiz' AND {IPTAL_DISI})"


def _fp(k) -> Optional[str]:
    v = k.get("invoice_currency")
    v = v.strip() if isinstance(v, str) else v
    return v or None


def fatura_pb_modu(k) -> Optional[str]:
    """SQL ara adı `m`'nin Python eşi: 'ayni' | 'tl' | 'kur_yok' | None (fatura PB dökümde yok → tahmin)."""
    fp = _fp(k)
    if fp is None:
        return None
    if fp == para_birimi(k.get("cur")):
        return "ayni"
    if fp == YEREL_PB and kur_gecerli(k.get("kur")):
        return "tl"
    return "kur_yok"


def _sayi(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def kdv_tutari(k) -> Optional[float]:
    """`kdv_tutari_sql`'in Python eşi: k['kdv_tutari'] (SQL'den gelmişse) ya da k['extra'] JSON'undaki sayı tipli 'kdv'."""
    if "kdv_tutari" in k:
        return k["kdv_tutari"]
    ex = k.get("extra")
    if isinstance(ex, str):
        try:
            ex = json.loads(ex)
        except ValueError:
            return None
    v = ex.get("kdv") if isinstance(ex, dict) else None
    return v if _sayi(v) else None


def _kdv_aday(ko) -> Optional[int]:
    return next((a for a in FATURA_KDV_ADAYLARI if abs(ko - a) <= KDV_ORAN_TOLERANS), None)


def fatura_kdv_kaynagi(k) -> tuple:
    """SQL ara adları (ko, kd)'nin Python eşi: (kaynak oran % ya da None, 'belirsiz' | 'tutarsiz' | None)."""
    if k.get("invoice_vat_included") != 1:
        return None, None
    vr = k.get("invoice_vat_rate")
    if vr is not None:
        return vr, None
    ex, ic, kt = k.get("amount_excl_tax"), k.get("amount_incl_tax"), kdv_tutari(k)
    if ex is not None and ex > 0 and ic is not None and ic > 0:
        ko = (ic - ex) * 100.0 / ex
    elif ex is not None and ex > 0 and kt is not None:
        ko = kt * 100.0 / ex
    else:
        return None, "belirsiz"
    return ko, (None if _kdv_aday(ko) is not None else "tutarsiz")


def fatura_kdv_durumu(k) -> Optional[str]:
    """`fatura_kdv_durumu_sql`'in Python eşi."""
    return fatura_kdv_kaynagi(k)[1]


def _fatura_ref(k) -> float:
    """SQL ara adı `ref`'in Python eşi (f, b > 0 varsayılır): karşılaştırılan sipariş br, fatura PB'sinde."""
    f, b, kur = k.get("invoice_unit_price"), k.get("unit_price"), k.get("kur")
    m = fatura_pb_modu(k)
    if m == "tl":
        return b * kur
    if m == "ayni":
        return b
    if (not yerel_mi(k.get("cur")) and kur_gecerli(kur)
            and max(f * 1.0 / (b * kur), (b * kur) / (f * 1.0)) < max(f * 1.0 / b, b / (f * 1.0))):
        return b * kur
    return b


def fatura_kdv_orani(k):
    """`fatura_kdv_orani_sql`'in Python eşi (yüzde; tam sayıysa int) ya da None."""
    f, b = k.get("invoice_unit_price"), k.get("unit_price")
    if k.get("invoice_vat_included") != 1 or f is None or b is None or not (f > 0 and b > 0):
        return None
    if fatura_pb_modu(k) == "kur_yok":
        return None
    ko, kd = fatura_kdv_kaynagi(k)
    if ko is None or kd is not None:
        return None
    vr = k.get("invoice_vat_rate")
    o = vr if vr is not None else _kdv_aday(ko)
    return int(o) if float(o).is_integer() else o


def fatura_br_net(k, oran=-1) -> Optional[float]:
    """KDV'den arındırılmış fatura br (fatura PB'sinde); KDV dahil değilse ham fatura br."""
    o = fatura_kdv_orani(k) if oran == -1 else oran
    f = k.get("invoice_unit_price")
    return f if o is None or f is None else f / (1 + o / 100.0)


def _oran_metni(o) -> str:
    return str(o).replace(".", ",")


def kdv_aday_ipucu(f, ref, durum: Optional[str], kaynak_oran=None) -> Optional[str]:
    """Tur 48-T: KDV doğrulanamayan satırın ipucu — her aday oranla arındırılınca görünecek sapma (ref'e göre). Tahmin
    DEĞİL: hangi adayın doğru olduğu bilinmez, hepsi yazılır."""
    if durum not in ("belirsiz", "tutarsiz") or f is None or ref is None or not (f > 0 and ref > 0):
        return None
    parca = []
    for a in FATURA_KDV_ADAYLARI:
        x = (f / (1 + a / 100.0) - ref) * 100.0 / ref
        isaret = "+" if x > 0.005 else "−" if x < -0.005 else ""
        parca.append(f"%{a} → {isaret}%{abs(x):.2f}".replace(".", ","))
    bas = ("KDV dahil fatura, oran dökümde yok" if durum == "belirsiz" else
           "KDV dahil fatura, dökümdeki KDV tutarından çıkan oran "
           + (f"%{kaynak_oran:.1f}".replace(".", ",") if kaynak_oran is not None else "") + " %20/%10/%1'e uymuyor")
    return f"{bas} — fark doğrulanamadı; adaylar: " + ", ".join(parca)


def fatura_fiyat_sinifi(k) -> Optional[str]:
    """`fatura_fiyat_sinifi_sql`'in BİREBİR Python eşi. k: invoice_unit_price · unit_price · cur (kalem para birimi) ·
    kur (spend_sql("1.0"): yerel 1,0, geçerli döviz kuru ya da None) · invoice_currency · invoice_vat_included ·
    invoice_vat_rate · amount_excl_tax · amount_incl_tax · kdv_tutari ya da extra (KDV alanları yoksa eski tahmin birebir) ·
    Tur 89: quantity · received_qty · fatura_bant (FATURA_BANDI_SQL; yoksa varsayılan K) · Tur 90-B: fatura_kuru
    (`fatura_gunu_kuru_sql`; yoksa bilinmiyor) · fatura_kur_tol (FATURA_KUR_TOL_SQL; yoksa varsayılan %)."""
    f, b = k.get("invoice_unit_price"), k.get("unit_price")
    if f is None or b is None or not (f > 0 and b > 0):
        return None
    m = fatura_pb_modu(k)
    if m == "kur_yok":
        return "kur_yok"
    kd = fatura_kdv_durumu(k)
    if kd is not None:
        return "kdv_" + kd
    fn = fatura_br_net(k)
    kur = k.get("kur")
    lo, hi = FATURA_FIYAT_BANDI
    kb = _bant(k)
    st = _satir_toplami(k, fn, _fatura_ref(k))
    if m == "tl":
        return _tl_sinifi(k, fn, b, kur, st, kb)
    r = fn * 1.0 / b
    if lo <= r <= hi:
        return "ayni"
    fk = fatura_gunu_kuru(k)
    if (m is None and not yerel_mi(k.get("cur")) and kur_gecerli(kur)
            and (lo <= r / kur <= hi or (fk is not None and lo <= fn * 1.0 / b / fk <= hi))):
        return _tl_sinifi(k, fn, b, kur, st, kb)
    if st:
        return "supheli"
    return "normal" if 1.0 / kb <= r <= kb else "supheli"


def fatura_gunu_kuru(k) -> Optional[float]:
    """Tur 90-B: kalemin fatura günü kuru — yükleyen sorgunun seçtiği `fatura_kuru` (`fatura_gunu_kuru_sql`); yoksa None."""
    v = k.get("fatura_kuru")
    return float(v) if _sayi(v) and v > 0 else None


def _kur_tol(k) -> float:
    """Tur 90-B: kur toleransı % — kalemin `fatura_kur_tol` alanı (FATURA_KUR_TOL_SQL); yoksa/bozuksa varsayılan."""
    v = k.get("fatura_kur_tol")
    return float(v) if _sayi(v) and 0 <= v <= FATURA_KUR_TOL_UST else float(FATURA_KUR_TOL_VARSAYILAN)


def fatura_kur_toleransi(conn) -> float:
    """Ayarlar'daki kur toleransı % — SQL ile AYNI okuma (FATURA_KUR_TOL_SQL)."""
    return float(conn.execute(f"SELECT {FATURA_KUR_TOL_SQL}").fetchone()[0])


def _tl_sinifi(k, fn, b, kur, st, kb) -> str:
    """SQL `tl_c`'nin Python eşi (Tur 90-B): TL faturalı dövizli kalemin sınıfı — fatura günü kuru biliniyorsa onunla
    ('tl' | 'supheli'), bilinmiyorsa kalem kuruyla ('tl' tolerans içi | 'kur_farki' | 'supheli')."""
    lo, hi = FATURA_FIYAT_BANDI
    fk = fatura_gunu_kuru(k)
    if fk is not None:
        rf = fn * 1.0 / b / fk
        if lo <= rf <= hi:
            return "tl"
        if st:
            return "supheli"
        return "tl" if 1.0 / kb <= rf <= kb else "supheli"
    rk = fn * 1.0 / b / kur
    if lo <= rk <= hi:
        return "tl" if abs(rk - 1) <= _kur_tol(k) / 100.0 + 1e-9 else "kur_farki"
    if st:
        return "supheli"
    return "kur_farki" if 1.0 / kb <= rk <= kb else "supheli"


def _karsilastirma_kuru(k, sinif) -> Optional[float]:
    """'tl' / 'kur_farki' sınıfında oranın bölündüğü kur: fatura günü kuru varsa o, yoksa kalem kuru."""
    fk = fatura_gunu_kuru(k) if sinif == "tl" else None
    return fk if fk is not None else k.get("kur")


def fark_kuru_carpani(k, sinif=-1) -> float:
    """Tur 90-B: fiyat farkını kalem PB'sinde ifade ederken çarpan — 'tl' + fatura günü kuru: fk ÷ kalem kuru (çağıran
    × kalem kuru ile TL'ye çevirince (fatura br − sipariş br × fk) × gelen olur); diğer her durumda 1."""
    s = fatura_fiyat_sinifi(k) if sinif == -1 else sinif
    fk = fatura_gunu_kuru(k) if s == "tl" else None
    return fk / k["kur"] if fk is not None else 1.0


def kur_farki_tl(k, sinif=-1) -> Optional[float]:
    """`kur_farki_tl_sql`'in Python eşi: 'tl' + fatura günü kuru → sipariş br × (fk − kalem kuru) × gelen (TL); değilse None."""
    s = fatura_fiyat_sinifi(k) if sinif == -1 else sinif
    fk = fatura_gunu_kuru(k) if s == "tl" else None
    g = k.get("received_qty")
    if fk is None or g is None:
        return None
    return k.get("unit_price") * (fk - k.get("kur")) * g


def kur_toleransi_ici(k, sinif=-1) -> bool:
    """Tur 90-B (KAPI 2026-11-16): 'tl' sınıfı ama fatura günü kuru YOK — kalem kuruyla oran tolerans içinde; fiyat farkı
    0 sayılır ("aynı, kur toleransı içinde"), fiyat farkı toplamına GİRMEZ. SQL eşi `fiyat_farki_sql` ('tl', fk NULL → 0)."""
    s = fatura_fiyat_sinifi(k) if sinif == -1 else sinif
    return s == "tl" and fatura_gunu_kuru(k) is None


def kur_metni(v) -> str:
    """Kur ekran biçimi: en çok 4, en az 2 ondalık (50 → '50,00', 49.8712 → '49,8712', 49.87 → '49,87')."""
    t = tr_sayi(v, 4)
    while t.endswith("0") and len(t) - t.find(",") > 3:
        t = t[:-1]
    return t


def fatura_gunu_kuru_kaynagi(fk, adet=None) -> str:
    """Kullanılan fatura günü kuru ve KAYNAĞI (tek metin): "fatura günü kuru 49,87 (aynı gün 3 siparişin kurundan)"."""
    kaynak = (f"aynı gün {tr_sayi(adet)} siparişin kurundan" if _sayi(adet) and adet > 0
              else "aynı gün tarihli siparişlerin kurundan")
    return f"fatura günü kuru {kur_metni(fk)} ({kaynak})"


def kur_farki_metni(k, sinif=-1) -> Optional[str]:
    """Tur 90-B: çekmece/dayanak metni — kullanılan kur ve kaynağı ('tl' + fk), 'kur farkı olabilir' nedeni ya da
    'tl' + fk yok: "aynı, kur toleransı içinde". Kaynak sayısı kalemin `fatura_kuru_siparis` alanından (varsa)."""
    s = fatura_fiyat_sinifi(k) if sinif == -1 else sinif
    tol = f"±%{_kat_metni(_kur_tol(k))}"
    if s == "kur_farki":
        return (f"{KUR_FARKI_ADI}: kalem kuruyla oran ×{_kat_metni(fatura_orani(k))} (tolerans {tol} dışında) — "
                f"fiyat farkına girmez")
    if kur_toleransi_ici(k, s):
        return (f"{KUR_TOLERANS_ADI}: kalem kuruyla oran ×{_kat_metni(fatura_orani(k))} (tolerans {tol}), fatura günü "
                f"kuru yok — fiyat farkı 0 sayılır")
    fk = fatura_gunu_kuru(k) if s == "tl" else None
    if fk is None:
        return None
    m = fatura_gunu_kuru_kaynagi(fk, k.get("fatura_kuru_siparis"))
    return m[0].upper() + m[1:] + f"; kalem kuru {kur_metni(k.get('kur'))}"


def _bant(k) -> float:
    """Fark bandı K: kalemin `fatura_bant` alanı (yükleyen sorgu FATURA_BANDI_SQL'i seçer); yoksa/bozuksa varsayılan."""
    v = k.get("fatura_bant")
    return float(v) if _sayi(v) and 1 <= v <= FATURA_FARK_BANDI_UST else float(FATURA_FARK_BANDI_VARSAYILAN)


def fatura_fark_bandi(conn) -> float:
    """Ayarlar'daki fark bandı K — SQL ile AYNI okuma (FATURA_BANDI_SQL)."""
    return float(conn.execute(f"SELECT {FATURA_BANDI_SQL}").fetchone()[0])


def _satir_toplami(k, fn, ref) -> bool:
    """SQL ara adı `st`'nin Python eşi: sipariş miktarı > 1 ve x = fn ÷ ref; x ≈ sipariş miktarı / gelen / (KDV hariç satır
    tutarı ÷ sipariş br), ±%0,5."""
    q, g, ex, b = k.get("quantity"), k.get("received_qty"), k.get("amount_excl_tax"), k.get("unit_price")
    if not (_sayi(q) and q > 1) or fn is None or not ref:
        return False
    x, p = fn * 1.0 / ref, SATIR_TOPLAMI_PAY
    return (abs(x - q) <= p * q or (_sayi(g) and g > 0 and abs(x - g) <= p * g)
            or (_sayi(ex) and ex > 0 and abs(x - ex * 1.0 / b) <= p * ex / b))


def fatura_orani(k) -> Optional[float]:
    """`fatura_orani_sql`'in Python eşi: bant kararındaki oran — TL fatura (mod ya da sınıf 'tl') net fatura br ÷ (sipariş br
    × kur), diğer net fatura br ÷ sipariş br (iki fiyattan biri boş/≤0 → None)."""
    f, b = k.get("invoice_unit_price"), k.get("unit_price")
    if f is None or b is None or not (f > 0 and b > 0):
        return None
    r = fatura_br_net(k) * 1.0 / b
    s = fatura_fiyat_sinifi(k)
    if fatura_pb_modu(k) == "tl" or s in ("tl", "kur_farki"):
        fk = fatura_gunu_kuru(k)                     # SQL: COALESCE(fk, kur) — fk yalnız TL bağlamında dolu
        return r / (fk if fk is not None else k.get("kur"))
    return r


def fatura_satir_toplami(k, sinif=-1) -> bool:
    """`fatura_satir_toplami_sql`'in Python eşi: birim/tutar uyumsuz VE satır toplamı yazılmış."""
    s = fatura_fiyat_sinifi(k) if sinif == -1 else sinif
    if s != "supheli":
        return False
    return _satir_toplami(k, fatura_br_net(k), _fatura_ref(k))


def _kat_metni(x) -> str:
    if x is None:
        return "?"
    # 100 ve üstü tam sayı; 0,1–100 en çok 2 ondalık, sondaki sıfırlar atılır (×5 · ×2,01 · ×0,24) — ×2,0 gibi bant
    # sınırına yuvarlanıp "bant içi" sanılan metin çıkmasın; 0,1 altı iki anlamlı basamak (×0,035 · ×0,00084), ×0 yazılmaz
    if x >= 100:
        s = f"{x:.0f}"
    elif x >= 0.1 or x <= 0:
        s = f"{x:.2f}".rstrip("0").rstrip(".")
    else:
        s = f"{x:.{1 - math.floor(math.log10(x))}f}".rstrip("0").rstrip(".")
    return s.replace(".", ",")


def uyumsuz_neden_metni(oran, satir_toplami) -> str:
    """Birim/tutar uyumsuz kalemin nedeni (tek metin yeri; SQL satırından da çağrılır: oran = x, satir_toplami = st)."""
    if satir_toplami:
        return SATIR_TOPLAMI_NEDENI
    return f"Fatura birimi ya da miktarı farklı olabilir (oran ×{_kat_metni(oran)})"


def fatura_uyumsuz_nedeni(k, sinif=-1) -> Optional[str]:
    """Birim/tutar uyumsuz kalemde neden metni; değilse None."""
    s = fatura_fiyat_sinifi(k) if sinif == -1 else sinif
    if s != "supheli":
        return None
    return uyumsuz_neden_metni(fatura_orani(k), fatura_satir_toplami(k, s))


def fatura_br_kalem_pb(k, sinif: Optional[str] = None) -> Optional[float]:
    """Net fatura birim fiyatı KALEMİN para biriminde: 'tl' sınıfında net fatura br ÷ kur (fatura TL), 'kur_yok' ve KDV
    doğrulanamaz sınıflar → None, değilse net fatura br (KDV dahil değilse ham fatura br — eski davranış)."""
    s = fatura_fiyat_sinifi(k) if sinif is None else sinif
    if s in ("kur_yok", "kur_farki") or s in FATURA_KDV_SINIFLARI:
        return None
    f = fatura_br_net(k)
    return f / _karsilastirma_kuru(k, s) if s == "tl" else f


def fatura_para_birimi(k, sinif: Optional[str] = None) -> Optional[str]:
    """Fatura br'nin para birimi: dökümden (invoice_currency) varsa o; yoksa tahmin ('tl' sınıfı → TL, değilse kalem PB)."""
    fp = _fp(k)
    if fp is not None:
        return fp
    s = fatura_fiyat_sinifi(k) if sinif is None else sinif
    if s is None:                    # Tur 90-B: sınıfsız — fatura br > 0 ise kalem PB, yoksa boş (SQL `fatura_pb_sql` eşi)
        f = k.get("invoice_unit_price")
        return k.get("cur") if _sayi(f) and f > 0 else None
    return YEREL_PB if s in ("tl", "kur_farki") else k.get("cur")


def kdv_metni(k, oran=-1, durum=-1) -> Optional[str]:
    """`kdv_metni_sql`'in Python eşi."""
    v = k.get("invoice_vat_included")
    if v == 1:
        o = fatura_kdv_orani(k) if oran == -1 else oran
        d = fatura_kdv_durumu(k) if durum == -1 else durum
        if o is not None:
            return f"Dahil (%{_oran_metni(o)} düşüldü)"
        return {"belirsiz": "Dahil (oran yok)", "tutarsiz": "Dahil (oran tutarsız)"}.get(d, "Dahil")
    return "Hariç" if v == 0 else None


def supheli_metni(n, satir_toplami=0) -> str:
    """Dayanak metni (tek yer): birim/tutar uyumsuz (şüpheli fiyat sınıfı) kalem sayısı; Tur 89: satır toplamı yazılmış
    alt küme ayrıca."""
    ek = f" · {tr_sayi(satir_toplami)} kalemde faturaya satır toplamı yazılmış" if satir_toplami else ""
    return f"birim/tutar uyumsuz {tr_sayi(n)} kalem (toplama girmez{ek})"


def faturali_sql(oi: str = "oi") -> str:
    return f"({oi}.invoice_unit_price > 0)"


# Fatura tutarı FATURA PARA BİRİMİNDE (fatura br × gelen; `fatura_pb_sql` / Python `fatura_para_birimi`): 'tl' ve
# 'kur_farki' sınıfında TL, fatura PB dökümdense o PB, diğerlerinde kalem PB'si — kalem PB'sine çevrilmez (Tur 90-B: eski
# "kalem para biriminde" yorumu 'tl' sınıfında yanlıştı; Python eşi `fatura_tutari` ile birebir, test_t90b sınar).
# Yalnız fatura birim fiyatı > 0 kalemde; değilse NULL (faturasız ya da fiyatsız).
# Tur 89: birim/tutar uyumsuz ('supheli') kalemde NULL — br × gelen anlamsız (1 × toplam × 10 = sahte milyon), 0 da DEĞİL.
FATURA_TUTARI_SQL = (f"(CASE WHEN oi.invoice_unit_price > 0 AND COALESCE({fatura_fiyat_sinifi_sql()}, '') != 'supheli' "
                     "THEN oi.invoice_unit_price * oi.received_qty END)")   # gelen boş → bilinmez


def fiyat_farki_sql(oi: str = "oi", po: str = "po") -> str:
    """(fatura br − sipariş br) × gelen — kalem para biriminde; iki birim fiyattan biri boş/≤0 ise NULL. Tur 47 E fiyat
    sınıfı: 'tl' → (fatura br ÷ kur − sipariş br) × gelen (kalem kuruyla TL'ye çevrilince = (fbr − sbr × kur) × gelen) ·
    'supheli' → NULL (birim/tutar uyumsuz — toplama girmez, `SUPHELI_FIYAT_SQL` ile ayrı sayılır) · Tur 48-L: 'kur_yok' →
    NULL (`FATURA_KUR_YOK_SQL`) · fatura br KDV dahilse NET fiyat (fn) kullanılır."""
    # Tur 90-B: 'tl' + fatura günü kuru (fk) → TL fark (fn − b × fk) × gelen, kalem PB'sine ÷ kalem kuru (çağıran × kur
    # ile TL'ye döner — kur farkı GİRMEZ, `kur_farki_tl_sql`)
    # KAPI 2026-11-16: fk yoksa (kalem kuruyla tolerans içi) fiyat farkı 0 — o küçük fark da kur farkı olabilir
    return fatura_ifadesi_sql("(CASE c WHEN 'tl' THEN (CASE WHEN fk IS NOT NULL THEN (fn - b * fk) / kur * g "
                              "ELSE 0.0 * g END) WHEN 'ayni' THEN (fn - b) * g "
                              "WHEN 'normal' THEN (fn - b) * g END)", po, oi)     # supheli/kur_yok/kur_farki/NULL → NULL


def kur_farki_tl_sql(oi: str = "oi", po: str = "po") -> str:
    """Tur 90-B: kur farkı TL = sipariş br × (fatura günü kuru − kalem kuru) × gelen — yalnız 'tl' sınıfında fatura günü
    kuru biliniyorsa; diğer her durumda NULL. Fiyat farkına GİRMEZ, ayrı toplanır. Python eşi `kur_farki_tl`."""
    return fatura_ifadesi_sql("(CASE WHEN c = 'tl' AND fk IS NOT NULL THEN b * (fk - kur) * g END)", po, oi)


def fatura_gunu_kuru_ifadesi_sql(po: str = "po", oi: str = "oi") -> str:
    """Tur 90-B: karşılaştırmada KULLANILAN fatura günü kuru — 'tl' sınıfında fk biliniyorsa fk, değilse NULL."""
    return fatura_ifadesi_sql("(CASE WHEN c = 'tl' THEN fk END)", po, oi)


# Faturasız teslim: teslim alındı (kısmen de olsa) + fatura durumu 'Hiç' + fatura birim fiyatı 0/boş · iptal hariç.
FATURASIZ_TESLIM = ("(oi.delivery_status IN ('OK', 'Kısmen', 'Fazla') AND oi.invoice_status = 'Hiç' AND "
                    "COALESCE(oi.invoice_unit_price, 0) <= 0 AND " + IPTAL_DISI + ")")
# Fiyatsız faturalı: fatura durumu 'Kısmen'/'OK' ama fatura birim fiyatı 0/boş — tutarsız kayıt, ayrı uyarı · iptal hariç.
FIYATSIZ_FATURALI = ("(oi.invoice_status IN ('Kısmen', 'OK') AND COALESCE(oi.invoice_unit_price, 0) <= 0 AND "
                     + IPTAL_DISI + ")")
TANIM_FIYATSIZ_FATURALI = ("fiyatsız faturalı: fatura durumu 'Kısmen'/'OK' ama fatura birim fiyatı 0 ya da boş — fatura "
                           "tutarı bilinmez, fatura farkına girmez, ayrı sayılır · iptal kalem hariç")
# FATURASIZ_KALEM — TEK tanım (Tur 47 E: eski çift tanım kaldırıldı): tüm çağıranlar (faturasiz_ozet, Risk, süzgeç) bunu okur.
FATURASIZ_KALEM = FATURASIZ_TESLIM
TANIM_FATURASIZ = ("teslim durumu 'OK', 'Kısmen' ya da 'Fazla', fatura durumu 'Hiç' ve fatura birim fiyatı 0/boş olan kalem "
                   "(teslim alındı — kısmen de olsa — fatura yok) · sipariş durumu 'iptal' kalem hariç")


def fatura_tutari_ham(k) -> Optional[float]:
    """Sınıfa bakmayan ham kural (kalem para biriminde): fatura br > 0 → br × gelen · br 0/boş + 'Hiç' → 0 (faturasız) ·
    br 0/boş + 'Kısmen'/'OK' (fiyatsız faturalı) ya da durum boş → None (bilinmez). Yalnız "faturalı mı / faturasız mı"
    ayrımı için (faturalanmamış tutar, üçlü eşleşme sırası); gösterilen/toplanan tutar `fatura_tutari`."""
    br = k.get("invoice_unit_price")
    if br is not None and br > 0:
        g = k.get("received_qty")
        return None if g is None else br * g          # gelen miktar boş → fatura tutarı bilinmez (uydurulmaz)
    return 0.0 if k.get("invoice_status") == "Hiç" else None


def fatura_tutari(k, sinif=-1) -> Optional[float]:
    """FATURA_TUTARI_SQL'in Python eşi: `fatura_tutari_ham`; Tur 89: birim/tutar uyumsuz ('supheli') kalemde None (veri
    yok — 0 değil). `sinif` verilmezse kalemden hesaplanır."""
    t = fatura_tutari_ham(k)
    if t is None or not (k.get("invoice_unit_price") or 0) > 0:
        return t
    s = fatura_fiyat_sinifi(k) if sinif == -1 else sinif
    return None if s == "supheli" else t


def fiyatsiz_faturali(k) -> bool:
    """FIYATSIZ_FATURALI'nın Python eşi (iptal denetimi çağıranda)."""
    br = k.get("invoice_unit_price")
    return k.get("invoice_status") in ("Kısmen", "OK") and (br is None or br <= 0)
