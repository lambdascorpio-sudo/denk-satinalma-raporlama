"""
İçgörü motoru (Tur 5 A) — kayıt düzeyi içgörüler: kalem, sipariş, ürün, tedarikçi, firma çekmeceleri.
Uçlar: GET /api/icgoru/{kalem|siparis|urun|tedarikci|firma}/{kimlik}. Şartname: VERI-POTANSIYELI §4,
tasarım mesaj6 icgoru-*.dc.html, mesaj-7 X2–X6.

SATIR SÖZLEŞMESİ (her içgörü): key · tone (iyi/kotu/dikkat/notr/bilgi — kötü: fazla ödeme / uyum ihlali · dikkat: fırsat / işaret) · sentence (Türkçe, sayılar Türkçe biçimli) ·
value + unit · impact_try (TL etkisi, BÜYÜKLÜK ≥0 — yön tone/value'da; yoksa null) · ratio (yoksa null) ·
basis {text, records, …} · coverage ({n, total, pct} ya da null) · status hesaplandi | hesaplanamaz (+reason) |
kilitli (+column) · action ({ekran, id} ya da null).

ORTAK KURALLAR (ihlal = ret):
- Fiyat kıyası AYNI ürün kodu (product_id) + AYNI para birimi (metrikler.para_birimi_sql) + aynı ölçü birimi anahtarı
  (metrikler.birim_sql) içinde; dönem tek (verinin tamamı) — X6.
- TL etkisi = fark × miktar × o siparişin kuru; kur kuralı metrikler.spend_sql ile (spend_sql("1.0") = kalemin
  TL çarpanı; döviz + kur yok → NULL → TL etkisi hesaplanmaz, oran yine verilir).
- Oran >10× ya da <1/10 → "birim/kayıt şüphesi": hesaplanamaz, farka/toplama katılmaz.
- Yaş hesabı veri tarihine göre (metrikler.ref_date_firma) — sistem saati KULLANILMAZ.
- Eşikler ayardan (metrikler.ayar); dönem dili "dönem (N ay)"; yıllık değer yalnız "yıllığa çevrilmiş" etiketiyle.
- Hesaplanamayan içgörü uydurulmaz (hesaplanamaz + neden); kaynak sütunu yoksa kilitli + sütun adı.
- FİRMA YETKİSİ: tüm sorgular nitelendirilmemiş tablo adıyla (gölge görünümler — database.get_db) ve po_filter (ALAN süzgeci UYGULANMAZ: kayıt içgörüsü liste süzgecinden bağımsız, önbellek anahtarı süzgeç taşımaz — Tur 5 KAPI)
  ile koşar; kısıtlı kullanıcının karşılaştırmaları (en ucuz tedarikçi, grup firması, medyanlar) yalnız görebildiği
  firmaların verisidir. Görünmeyen kayıt → None (uç 404).
- ÖNBELLEK (süreç içi): görünür kalem dizini, teklif eşleşme haritası ve tek kaynak sonucu; anahtar = (veri sürümü,
  izinli firma kümesi, sütun bazlı veri yetkisi kuralları — Tur 5 F). Veri sürümü = DB yolu + dosya kimliği + ayrı bir izleyici bağlantıda `PRAGMA data_version`
  (başka HERHANGİ bir bağlantının commit'i — içe aktarma, geri yükleme, veri silme, ayar — değeri değiştirir).
  İzinli küme ve sütun kuralları anahtarda olduğu için bir kullanıcının dizini başka yetki kümesine ASLA verilmez.
"""
import copy
import os
import re
import sqlite3
import statistics
import threading
from bisect import bisect_left
from collections import Counter, OrderedDict, defaultdict
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from decimal import Decimal
from functools import lru_cache
from typing import Optional

import app.database as _db
from app.auth import kapsam_disi_durumu
from app.database import (aktif_izinli, aktif_siparis_kendi, aktif_sutun, aktif_tesis, satinalmaci_gizli, siparis_kisitli,
                          tesis_kismi_kimlikler)
from app.filters import aktif_alanlar, po_filter, lead_ok, lead_negatif, talep_bag_join, talep_eden_sql, talep_tarihi_sql
from app.services import tesis as tesis_svc
from app.services.analytics import metrikler as M
from app.services.analytics import onceki_durum as OD
from app.services.analytics.tasarruf import (NEDENLER as TEKLIF_NEDENLERI, TEKLIF_BAGI_KURALI, anahtar as teklif_anahtari,
                                             kazanan_rakipleri,
                                              teklif_bagi_nedeni, teklif_durumu, teklif_talep_anahtar_sql,
                                              TeklifBaglayici, aday_degerlendir, kazanan_tedarikci,
                                              onceki_bilgisi, onceki_notu,
                                              teklif_talep_no_sql)

SUPHE_ORAN = 10.0          # >10× → birim/kayıt şüphesi
ANOMALI_KAT = 3.0          # ürün medyanının 3 katı dışı
MIN_ARA_GUN = 30           # fiyat eğilimi / artış hızı: ilk ve son alım arası en az
MIN_YILLIK_GUN = 90        # yıllığa çevirme yalnız bu aralıktan uzun eğilimde (kısa aralık üssü şişirir)
MIN_TESLIM_KALEM = 4       # kalem: tedarikçinin kendi medyanı için en az geçerli teslim
MIN_TESLIM_DAGILIM = 5     # tedarikçi: teslim dağılımı için en az geçerli teslim
KAZANIM_ESIK = 10          # "çok teklif, hiç kazanım" en az teklif (talep) sayısı
AY_GUN = 30.4375

TON_SIRA = {"kotu": 0, "dikkat": 1, "bilgi": 2, "notr": 3, "iyi": 4}
DURUM_SIRA = {"hesaplandi": 0, "hesaplanamaz": 1, "kilitli": 2}

KARSILASTIRMA_KURALI = "aynı dönem, aynı ürün kodu, aynı para birimi"
ETKI_KURALI = "TL etkisi = fark × miktar × o siparişin kuru (TL kur 1; dövizde kur yoksa TL etkisi hesaplanmaz)"
BELIRSIZ_MIN_N = 3         # grupta bundan az POZİTİF değer varken 10× fark "belirsiz" (hangisi yanlış bilinemez)
SUPHE_KURALI = ("oran 10×'u aşarsa (ya da 1/10'un altındaysa) birim/kayıt şüphesi: hesaplanamaz, farka katılmaz; "
                "grupta 3'ten az pozitif değer varken en yüksek/en düşük 10×'u aşarsa hangisinin yanlış olduğu "
                "bilinemez — "
                "grubun tüm değerleri 10× belirsiz (az örnek): ortalama/medyan/toplama katılmaz; tam 10× her yerde temiz")
SIRA_KURALI = ("önce hesaplanan içgörüler: TRY etkisi (impact_try) büyükten küçüğe, TRY etkisi olmayan oran/gün "
               "satırları sonra, olumlu (iyi) satırlar en sonda; ardından hesaplanamaz, en son kilitli")


# ─── Biçim yardımcıları ───────────────────────────────────────────────────────────────────────────

def _tarih(iso) -> str:
    return f"{iso[8:10]}.{iso[5:7]}.{iso[:4]}" if iso and len(str(iso)) >= 10 else "—"


def _fiyat(v) -> str:
    return M.tr_sayi(v, 2 if abs(v) >= 1 else 4)


def _yuzde(p, isaret: bool = True) -> str:
    s = "%" + M.tr_sayi(abs(p), 1)
    if not isaret:
        return s
    return ("+" if p > 0 else "−" if p < 0 else "") + s


def _gun_str(v) -> str:
    return M.tr_sayi(v, 1 if v != int(v) else 0)


def _sure_str(gun) -> str:
    """Kısa süre saatle: 1 günden az → 'N,N saat', değilse 'N,N gün'."""
    return f"{M.tr_sayi(gun * 24, 1)} saat" if gun < 1 else f"{M.tr_sayi(gun, 1)} gün"


def _ort(xs):
    """(birim fiyat ortalaması, yöntem notu). Miktarı bilinen kalemler MİKTAR AĞIRLIKLI (TL etkisi Σ(fiyat − ort)
    × miktar ile aynı yönü gösterir); miktarı olmayan kalem ortalamadan DIŞLANIR ve notta sayılır (sessiz düşüş yok).
    Hiçbir kalemde miktar yoksa basit ortalama — not bunu açıkça söyler."""
    if not xs:
        return None, "kalem yok"
    mk = [x for x in xs if x["quantity"] and x["quantity"] > 0]
    if mk:
        haric = len(xs) - len(mk)
        return (sum(x["unit_price"] * x["quantity"] for x in mk) / sum(x["quantity"] for x in mk),
                "miktar ağırlıklı ortalama" + (f" ({haric} kalem miktarsız, hariç)" if haric else ""))
    return sum(x["unit_price"] for x in xs) / len(xs), "basit ortalama (miktar yok)"


def suphe_siniflari(degerler) -> list:
    """10× GRUP ŞÜPHESİ — TEK KAYNAK (içgörü motoru, Fiyat ekranı, teklif kazanımı, rapor motoru teklif tutarı; KAPI Tur 5
    şüphe kuralı kararı + G4 tek eşik). Kural suphe_siniflamasi'nda; bu yalnız sınıflar (medyansız hâli)."""
    return suphe_siniflamasi(degerler)[0]


def suphe_siniflamasi(degerler, referans_disi=()) -> tuple:
    """(sınıflar, medyan) — 10× grup şüphesinin KENDİSİ. Eşik TEK: oran 10×'u AŞARSA (>10, _supheli); tam 10× her
    grupta temiz. Her değer için "temiz" | "supheli" | "belirsiz" (girdi sırasıyla):
    - Grupta ≥BELIRSIZ_MIN_N POZİTİF değer: pozitif değerlerin medyanına göre _supheli (>10× ya da <1/10) → "supheli".
    - Daha az pozitif değer ve en yüksek / en düşük 10×'u aşar: hangisinin yanlış olduğu BİLİNEMEZ (iki değerin medyanı
      ortalamadır; aşırı değer "temiz", doğru değer "şüpheli" çıkardı) → grubun TÜM pozitif değerleri "belirsiz".
    - Daha az pozitif değer ve oran ≤ 10×: şüphe yok. Boş/≤0 değer her durumda "supheli" (_supheli ile aynı).
    - Boş/≤0 değer 3-değer eşiğine SAYILMAZ ve medyana GİRMEZ (KAPI g5 k5): [0, 10, 200] iki pozitif değerdir →
      10 ve 200 belirsiz (eskiden 0 eşiği doldurup medyanı 10 yapıyor, 200'ü "şüpheli", 10'u "temiz" sayıyordu).
    Medyan = sınıflamada KULLANILAN referans (≥3 pozitif değer yoksa None): ekranda gösterilen medyan bu olmalı
    (KAPI g5 B4). Değeri bir GRUP MEDYANINA göre sınıflayan her yer bunu kullanır (tests/test_onx_detektor.py zorlar).
    `referans_disi` (girdiyle aynı sıra, Tur 79): işaretli değer medyana, 3-değer eşiğine ve belirsiz sınamasına GİRMEZ, başka
    kalemin sınıfını değiştirmez; kendi sınıfı medyan varsa ona göre, yoksa gerçek değerlerin MEDYANINA 10× dışındaysa "supheli",
    değilse temiz (grubu belirsiz yapmaz; gerçek değer yoksa kıyas yok). Sınıfı temiz olan iptal yine referans OLMAZ (_ayir)."""
    dis = list(referans_disi) or [False] * len(degerler)
    pozitif = [v for v, d in zip(degerler, dis) if not d and v is not None and v > 0]
    if len(pozitif) >= BELIRSIZ_MIN_N:
        med = _medyan(pozitif)
        return ["supheli" if _supheli(v, med) else "temiz" for v in degerler], med
    belirsiz = len(pozitif) >= 2 and _supheli(max(pozitif), min(pozitif))
    med = _medyan(pozitif) if pozitif else None
    return ["supheli" if v is None or v <= 0 or (d and med is not None and _supheli(v, med))
            else "belirsiz" if belirsiz and not d else "temiz" for v, d in zip(degerler, dis)], None


def kalem_siniflamasi(xs, alan="unit_price") -> tuple:
    """suphe_siniflamasi kayıt listesine: alım kaleminde iptal kalem referans olmaz (tek iptal tanımı iptal_kalem). İptal
    bir kalem medyanı kaydırıp gerçek alımı şüpheliye düşüremez (fark/ürün sayısı değişirdi). Teklif (`price`) iptal taşımaz."""
    return suphe_siniflamasi([x[alan] for x in xs], [alan == "unit_price" and iptal_kalem(x) for x in xs])


def _ayir(xs, alan="unit_price"):
    """suphe_siniflari'nı kayıtlara uygular: (temiz, şüpheli, belirsiz) kayıt listeleri — ayrık, sıra korunur. Temiz liste
    fiyat referansıdır: iptal kalem ona girmez (10× dışındaki iptal şüpheli sayacında kalır, içindeki hiçbir listede yok)."""
    temiz, supheli, belirsiz, _ = _ayir_medyanli(xs, alan)
    return ([x for x in temiz if not iptal_kalem(x)] if alan == "unit_price" else temiz), supheli, belirsiz


def _ayir_medyanli(xs, alan="unit_price"):
    """Sınıf listeleri + medyan: (temiz, şüpheli, belirsiz, medyan). Temiz liste 10× sınıfıdır, iptal kalemi İÇERİR: çağıran
    (_supheli_ayir) iptal sayacını ve kapsam denklemini ondan tutar; fiyat referansı isteyen _ayir kullanır."""
    sinif, med = kalem_siniflamasi(xs, alan)
    return tuple([x for x, s in zip(xs, sinif) if s == ad] for ad in ("temiz", "supheli", "belirsiz")) + (med,)


def _temizle(xs, alan="unit_price"):
    """10× kuralı ortalama/medyanda da geçerli: şüpheli VE belirsiz kayıt DIŞLANIR (suphe_siniflari).
    (kalan kayıtlar, dışlanan sayısı) — ayrı belirsiz sayacı gereken yer _ayir kullanır."""
    temiz, supheli, belirsiz = _ayir(xs, alan)
    return temiz, len(supheli) + len(belirsiz)


def _belirsiz_not(n, ne="kayıt") -> str:
    """Dayanak sayacı: "10× belirsiz (az örnek) N kayıt" (KAPI metni)."""
    return f" · 10× belirsiz (az örnek) {n} {ne}" if n else ""


def _tl_topla(xs):
    """Kur çevrimli toplam; kuru olmayan (döviz + kur boş ya da ≤1,0 — T30A) ya da tutarı boş kalem HARİÇ — 0 sayılmaz.
    (toplam ya da hiç bilinen yoksa None, kur yok sayısı, tutar boş sayısı)"""
    xs = [x for x in xs if not iptal_kalem(x)]        # Tur 41 D: iptal kalem toplama/sayaca girmez — 0 değil, yok
    bilinen = [x["tl"] for x in xs if x["tl"] is not None]
    kursuz = sum(1 for x in xs if x["tl"] is None and x["kur"] is None)
    return (sum(bilinen) if bilinen else None), kursuz, len(xs) - len(bilinen) - kursuz


def _eksik_not(kursuz, tutarsiz=0):
    parca = ([f"kur yok {kursuz} kalem"] if kursuz else []) + ([f"tutar boş {tutarsiz} kalem"] if tutarsiz else [])
    return f" ({', '.join(parca)} — tutara girmedi)" if parca else ""


def _tl(v) -> str:
    return M.tr_sayi(v, 0) + " TL"


def _gun(a, b) -> Optional[int]:
    """b − a (gün); tarih eksik/bozuksa None."""
    try:
        return (date.fromisoformat(str(b)[:10]) - date.fromisoformat(str(a)[:10])).days
    except (TypeError, ValueError):
        return None


# Tur 47 A: süre başlangıcı = termin başlangıcı (onay, yoksa sipariş tarihi) — metrikler.termin_baslangic (TEK kural).
# _KALEM_SQL satırında hazır `termin_baslangic` sütunu; kalem_sureleri bu ANAHTARLA çağrılır.
BASLANGIC = "termin_baslangic"


def _baslangic(k):
    return M.termin_baslangic(k["approval_date"], k["order_date"])


def sure_uyarilari(ks) -> list:
    """Süreye giren kalemler için dayanak uyarıları (kural 1 + 5) — boş liste = uyarı yok."""
    oy = sum(1 for k in ks if M.onay_yok(k))
    to = sum(1 for k in ks if M.termin_onaydan_once(k))
    return [m for m in (M.onay_yok_metni(oy), M.termin_onaydan_once_metni(to)) if m]


def _uyari_eki(ks) -> str:
    u = sure_uyarilari(ks)
    return (" · " + " · ".join(u)) if u else ""


def _medyan(xs):
    xs = [x for x in xs if x is not None]
    return statistics.median(xs) if xs else None


def _supheli(a, b) -> bool:
    """10× ORAN KIYASI — app/ altında 10× eşiğinin karşılaştırıldığı TEK yer (tests/test_onx_detektor.py). İki değer
    (ya da değer ↔ tek referans fiyat: önceki alım, en ucuz teklif) kıyası = suphe_siniflari'nin iki değerli hâli;
    grup medyanına göre sınıflama suphe_siniflari'dan geçer. Oran 10×'u aşarsa (ya da 1/10'un altındaysa) ya da değer
    boş/≤0 ise True; tam 10× temiz.
    Kıyas BÖLMEYLE değil ÇARPIMLA (KAPI g5 B3): a > 10·b ya da 10·a < b — iki yön aynı eşitsizlik, yöne bağlı değil.
    Çarpım ONDALIK (Decimal, değerin kısa gösterimi) üzerinden: ikili float'ta 10 × 0,09 = 0,8999… < 0,9 çıkar ve
    tam 10× kenarı "şüpheli" olurdu; ondalıkta 10 × 0,09 = 0,90 tam eşittir."""
    if not a or not b or a != a or b != b or a <= 0 or b <= 0:      # boş / NaN / ≤0
        return True
    a, b = _ondalik(a), _ondalik(b)
    return a > _ondalik(SUPHE_ORAN) * b or _ondalik(SUPHE_ORAN) * a < b


@lru_cache(maxsize=65536, typed=True)   # saf: Decimal değişmez; T17D hız (10× kıyası kalem×teklif başına)
def _ondalik(v) -> Decimal:
    """Sayının kısa ondalık gösterimi (0.09 → Decimal('0.09'); ikili float kalıntısı taşımaz)."""
    return Decimal(str(v))


def _etki(fark, miktar, kur) -> Optional[float]:
    if fark is None or miktar is None or kur is None:
        return None
    return fark * miktar * kur


def _kapsama(n, total):
    if not total:
        return None
    return {"n": n, "total": total, "pct": round(n / total * 100, 1)}


# ─── Satır kurucular ──────────────────────────────────────────────────────────────────────────────

def _satir(key, tone, sentence, *, value=None, unit=None, impact=None, ratio=None, basis="", records=None,
           coverage=None, action=None, etiket=None, **ek):
    return {"key": key, "tone": tone, "sentence": sentence,
            "value": None if value is None else round(value, 4), "unit": unit,
            "impact_try": None if impact is None else round(abs(impact), 2),
            "impact_label": None if impact is None else etiket,
            "ratio": None if ratio is None else round(ratio, 4),
            "basis": {"text": basis, "records": records, **ek}, "coverage": coverage,
            "status": "hesaplandi", "reason": None, "column": None, "action": action}


def _hesaplanamaz(key, baslik, neden, *, records=None, coverage=None, basis=""):
    r = _satir(key, "notr", baslik, basis=basis, records=records, coverage=coverage)
    r.update(status="hesaplanamaz", reason=neden)
    return r


def _kilitli(key, baslik, sutun):
    r = _satir(key, "notr", baslik, basis=f"'{sutun}' sütunu içe aktarılınca açılır")
    r.update(status="kilitli", column=sutun)
    return r


def _kapsam_disi(key, baslik, tur="teklif"):
    """Sütun kuralı ya da tesis kısıtı `tur` kayıtlarını gizliyorsa hesaplanamaz satırı (nedeni gerçek sebep, Tur 77), yoksa
    None (auth.kapsam_disi_durumu tek kaynak).
    Görünmeyen teklif/talep/cari'nin yokluğu "yok / 0 / %100" diye iddia edilmez (Tur 5 F denetim B1/B2)."""
    kd = kapsam_disi_durumu(tur)
    return None if kd is None else _hesaplanamaz(key, baslik, kd["neden"])


def _siparis_yok(kisitsiz: str, kurali: str) -> str:
    """Sipariş YOKLUĞU cümlesi: sütun kuralı varken görünmeyen sipariş "yok" diye iddia edilmez → `kurali` metni
    ("veri yetkinizde … (sütun kuralı)"). Kural yoksa `kisitsiz` metin AYNEN (Tur 5 F son tur, Ş1). Hesap değişmez."""
    return kurali if siparis_kisitli() else kisitsiz      # Tur 53-P6: "yalnız kendi" de sipariş yokluğunu iddia etmez


def _sirala(items):
    return sorted(items, key=lambda r: (DURUM_SIRA[r["status"]], r["tone"] == "iyi", r["impact_try"] is None,
                                        -(r["impact_try"] or 0), TON_SIRA.get(r["tone"], 9), r["key"]))


def _yanit(items, basis):
    items = _sirala(items)
    c = Counter(r["status"] for r in items)
    basis.update({"sort": SIRA_KURALI, "karsilastirma_kurali": KARSILASTIRMA_KURALI, "etki_kurali": ETKI_KURALI,
                  "suphe_kurali": SUPHE_KURALI, "kur_kurali": M.KUR_KURALI,
                  "counts": {"hesaplandi": c["hesaplandi"], "hesaplanamaz": c["hesaplanamaz"],
                             "kilitli": c["kilitli"], "toplam": len(items)}})
    return {"items": items, "basis": basis}


# ─── Veri (görünür kapsam) ────────────────────────────────────────────────────────────────────────

_KALEM_SQL = """
    SELECT oi.id, oi.order_id, oi.product_id, oi.quantity, oi.unit_price, oi.delivery_status, oi.invoice_status,
           oi.received_qty, oi.stock_entry_date, oi.invoice_date, oi.tesis_id, p.code AS pcode,
           po.order_no, po.company_id, po.supplier_id, po.approval_date, po.order_date, po.donem_tarihi, """ + talep_tarihi_sql(tj="tj") + """ AS request_date,
           po.payment_method, po.payment_terms, """ + teklif_talep_no_sql() + """ AS internal_req_no,
           """ + teklif_talep_anahtar_sql() + """ AS internal_req_key, po.approval_info,
           """ + talep_eden_sql(tj="tj") + """ AS requestor,
           oi.amount_excl_tax, oi.promised_date, oi.invoice_amount, oi.invoice_no, oi.invoice_key, oi.line_status,
           oi.closed_date, oi.invoice_unit_price, oi.invoice_currency, oi.invoice_vat_included,
           oi.invoice_vat_rate, oi.amount_incl_tax, """ + M.kdv_tutari_sql("oi") + """ AS kdv_tutari,
           """ + M.FATURA_BANDI_SQL + """ AS fatura_bant,
           """ + M.fatura_gunu_kuru_sql("po", "oi") + """ AS fatura_kuru, """ + M.FATURA_KUR_TOL_SQL + """ AS fatura_kur_tol,
           """ + M.termin_baslangic_sql() + """ AS termin_baslangic,
           {cur} AS cur, {ukey} AS ukey, {kur} AS kur, {tl} AS tl
    FROM order_items oi
    JOIN purchase_orders po ON po.id = oi.order_id
    LEFT JOIN products p ON p.id = oi.product_id""" + talep_bag_join() + """
    WHERE 1=1 {flt}"""   # internal_req_no yalnız teklif bağında okunur (T11B: SD → NULL)


def _fiyatli(k) -> bool:
    return bool(k["product_id"] is not None and k["unit_price"] and k["unit_price"] > 0 and k["donem_tarihi"])


def _sira(k):
    return (k["donem_tarihi"] or "", k["id"])


_KILIT = threading.Lock()
_IZLEYICI = {"yol": None, "conn": None}
_ONBELLEK: "OrderedDict" = OrderedDict()
ONBELLEK_TAVAN = 32
_YAPIMDA: dict = {}          # anahtar → yapım kilidi (tek yapım, T17D)
YAPIM_BEKLEME_SN = 120


_TAKMA: dict = {}            # ham data_version → etkin sürüm (T17G: veri dışı yazım önbelleği düşürmez)
_TASIMA_KILIT = threading.Lock()


def _izleyici_dv():
    """İzleyici bağlantının ham PRAGMA data_version'ı. _KILIT ALTINDA çağrılır. Bağlantı yenilenirse (DB yolu değişti)
    sayaç baştan başlar → eski takma adlar silinir."""
    yol = _db.DB_PATH
    if _IZLEYICI["yol"] != yol:
        if _IZLEYICI["conn"] is not None:
            _IZLEYICI["conn"].close()
        _IZLEYICI.update(yol=yol, conn=sqlite3.connect(yol, check_same_thread=False))
        _TAKMA.clear()
    return _IZLEYICI["conn"].execute("PRAGMA data_version").fetchone()[0]


def veri_surumu():
    """(DB yolu, dosya kimliği, etkin veri sürümü) — izleyici bağlantı süreç içinde açık tutulur; data_version
    yalnız BAŞKA bağlantıların commit'iyle değişir (izleyici hiç yazmaz). Etkin sürüm: veri_disi_yazim'ın kanıtla
    taşıdığı ham sürüm (yalnız oturum/denetim kaydı yazılmış hâl) önceki sürümle aynı sayılır (T17G)."""
    yol = _db.DB_PATH
    st = os.stat(yol)
    with _KILIT:
        dv = _izleyici_dv()
        dv = _TAKMA.get(dv, dv)
    return (yol, st.st_ino, dv)


def _baglanti_dv(conn):
    return conn.execute("PRAGMA data_version").fetchone()[0]


@contextmanager
def veri_disi_yazim(conn):
    """İş verisi OLMAYAN bilinen yazım (oturum aç/kapat, denetim kaydı) önbelleği düşürmesin (T17G, şema değişikliği
    yok). Blok içinde `conn` ile yazılıp commit edilir; blok DAVRANIŞI değişmez — yalnız sonra sürüm damgası taşınır.

    Kanıt kuralı (bayat sayı olamaz): izleyicinin data_version'ı arada KAÇ commit olursa olsun tek okumada yalnız +1
    artar (ölçüldü: iki bağlantının iki commit'i → +1). Bu yüzden "izleyici post == pre + 1" TEK BAŞINA başka
    bağlantının yazımını dışlamaz. İkinci tanık yazan bağlantının kendi data_version'ı: kendi commit'iyle DEĞİŞMEZ,
    başka bağlantının her commit'iyle değişir. Sıra: s_pre (yazan) → w_pre (izleyici) → yazım+commit → w_post
    (izleyici) → s_post (yazan). s_post == s_pre ⇒ s_pre ile s_post arasında (w_pre..w_post penceresini kapsar)
    başka bağlantının commit'i yok; w_post == w_pre + 1 ⇒ izleyici bu arada yalnız bu yazımı gördü. İkisi birden
    tutarsa w_post, w_pre'nin etkin sürümüne takılır; aksi hâlde hiçbir şey yapılmaz (normal geçersizleşme).
    Taşıma kilidi (_TASIMA_KILIT) eşzamanlı iki taşımayı sıraya koyar. Taşıma hatası yazımı ASLA düşürmez."""
    with _TASIMA_KILIT:
        tanik = None
        try:
            if not conn.in_transaction:            # açık işlem içindeki data_version anlık görüntüdür → tanık olmaz
                s_pre = _baglanti_dv(conn)
                with _KILIT:
                    tanik = (s_pre, _izleyici_dv(), _IZLEYICI["conn"])
        except Exception:
            tanik = None
        yield
        if tanik is None:
            return
        try:
            s_pre, w_pre, izl = tanik
            with _KILIT:
                w_post = _izleyici_dv()
                ayni_izleyici = _IZLEYICI["conn"] is izl
            if conn.in_transaction or _baglanti_dv(conn) != s_pre or w_post != w_pre + 1 or not ayni_izleyici:
                return
            with _KILIT:
                if _IZLEYICI["conn"] is not izl:
                    return
                _TAKMA[w_post] = _TAKMA.get(w_pre, w_pre)
                for k in [k for k in _TAKMA if k < w_pre]:      # izleyici geri gitmez: eski ham sürümler okunmaz
                    del _TAKMA[k]
        except Exception:
            pass


def _tesis_anahtari() -> tuple:
    """Tur 77: tesis kapsamı önbellek anahtarında. Kısıt yokken boş: anahtar değeri birebir eskisi."""
    t = aktif_tesis()
    return () if t is None else (t,)


def _onbellekten(tur, ek, kur):
    """Önbellekli nesne: anahtar (tür, veri sürümü, izinli küme, ek). Sürüm hesaplamadan ÖNCE okunur: yapım sırasında
    commit gelirse yeni istek yeni anahtarla yeniden kurar (eski veri yeni anahtarla saklanmaz)."""
    anahtar = (tur, veri_surumu(), aktif_izinli(), aktif_sutun(), ek,   # sütun yetkisi de anahtarda (Tur 5 F)
               satinalmaci_gizli(),                                       # Tur 53-P5: ad gizli kapsam ayrı önbellek
               aktif_siparis_kendi()) + _tesis_anahtari()                 # Tur 53-P6: "yalnız kendi" ayrı önbellek
    with _KILIT:
        v = _ONBELLEK.get(anahtar)
        if v is not None:
            _ONBELLEK.move_to_end(anahtar)
            return v
        yapim = _YAPIMDA.setdefault(anahtar, threading.RLock())
    # Tek yapım (T17D): sayfa açılışında aynı anahtarı isteyen eşzamanlı istekler aynı hesabı N kez yapmasın — ilki
    # kurar, diğerleri bekleyip onun sonucunu alır. Bekleme sınırlı: süre dolarsa istek kendisi kurar (kilitlenme yok).
    alindi = yapim.acquire(timeout=YAPIM_BEKLEME_SN)
    try:
        if alindi:
            with _KILIT:
                v = _ONBELLEK.get(anahtar)
                if v is not None:
                    _ONBELLEK.move_to_end(anahtar)
                    return v
        v = kur()
        with _KILIT:
            _ONBELLEK[anahtar] = v
            while len(_ONBELLEK) > ONBELLEK_TAVAN:
                _ONBELLEK.popitem(last=False)
        return v
    finally:
        if alindi:
            with _KILIT:
                if _YAPIMDA.get(anahtar) is yapim:
                    del _YAPIMDA[anahtar]
            yapim.release()


# ─── Büyük nesne önbelleği (Tur 36-D2, DENETIM-36D B2) ─────────────────────────────────────────────────────────────
# Ana önbellek girdi SAYISIYLA sınırlı (ONBELLEK_TAVAN); tek girdisi on MB'larca olabilecek nesneler (bulgu kanıtının TAM
# listesi) oraya girmez — burada toplam BAYT tavanıyla (LRU) tutulur. Düşen girdi isteğe bağlı yeniden hesaplanır; yanıt
# aynıdır, yalnız süre uzar. Tavanı tek başına aşan nesne saklanmaz. Anahtar ana önbellekle aynı biçim (veri sürümü +
# firma/sütun yetkisi + ek) → yetki kümesi karışmaz; onbellek_temizle ikisini birden boşaltır.
_BUYUK: "OrderedDict" = OrderedDict()          # anahtar → (bayt, nesne)
# Tur 91-E (hız): önceki durum dizini (onceki_durum.durum_dizini) 48 MiB tavanın %98,8'indeydi; Tur 91-B'nin kur alanları
# (teklif kuru, kalem kuru, kur dizini) onu 50,7 MB'a çıkarınca hiç saklanmadı → tasarruf + dönem özeti aynı istekte dizini
# 2-3 kez kurdu (dönem özeti 3,2 → 5,0 sn). Tavan dizin + pay için 64 MiB.
BUYUK_ONBELLEK_BAYT = 64 * 1024 * 1024


BOY_ORNEK = 64          # Tur 63-C: bundan uzun dizide öğe boyu örnekten kestirilir
BOY_ISINMA = 8          # örneğin ilk öğeleri paylaşılan nesneleri (ortak anahtar adları) bir kez sayar


def bellek_boyu(v, _gorulen=None) -> int:
    """Nesnenin (dict/list/tuple/skaler) yaklaşık bellek boyu, bayt — sys.getsizeof özyinelemeli, paylaşılan nesne bir kez.

    Tur 63-C (hız): BOY_ORNEK'ten uzun liste/demette her öğe gezilmez — eşit aralıklı BOY_ORNEK öğe tam ölçülür;
    ilk BOY_ISINMA'sı paylaşılan nesneleri (satırların ortak anahtar adları) bir kez sayar, kalanların ortalama EK boyu
    diğer öğelere çarpılır. Bulgu kanıtının tam listesi (60 bin satır) 1,1 milyon özyinelemeli çağrıyla ~1 sn
    sürüyordu; tavan kontrolü (BUYUK_ONBELLEK_BAYT) için kestirim yeterli. Kısa yapılar eskisi gibi TAM sayılır."""
    import sys
    if _gorulen is None:
        _gorulen = set()
    if id(v) in _gorulen:
        return 0
    _gorulen.add(id(v))
    n = sys.getsizeof(v)
    if isinstance(v, dict):
        n += sum(bellek_boyu(k, _gorulen) + bellek_boyu(x, _gorulen) for k, x in v.items())
    elif isinstance(v, (list, tuple)) and len(v) > BOY_ORNEK:
        adim = len(v) / BOY_ORNEK
        ornek = [v[int(i * adim)] for i in range(BOY_ORNEK)]
        n += sum(bellek_boyu(x, _gorulen) for x in ornek[:BOY_ISINMA])
        ek = sum(bellek_boyu(x, _gorulen) for x in ornek[BOY_ISINMA:])
        n += round(ek / (BOY_ORNEK - BOY_ISINMA) * (len(v) - BOY_ISINMA))
    elif isinstance(v, (list, tuple, set, frozenset)):
        n += sum(bellek_boyu(x, _gorulen) for x in v)
    return n


def buyuk_anahtar(tur, ek) -> tuple:
    """Hesaptan ÖNCE alınır (sürüm yarışı: yapım sırasında commit gelirse eski veri yeni anahtarla saklanmaz)."""
    return (tur, veri_surumu(), aktif_izinli(), aktif_sutun(), ek, satinalmaci_gizli(),   # Tur 53-P5
            aktif_siparis_kendi()) + _tesis_anahtari()                                      # Tur 53-P6


def buyuk_al(anahtar):
    with _KILIT:
        g = _BUYUK.get(anahtar)
        if g is None:
            return None
        _BUYUK.move_to_end(anahtar)
        return g[1]


def buyuk_koy(anahtar, v) -> None:
    bayt = bellek_boyu(v) + bellek_boyu(anahtar)      # Tur 60-D2: anahtar da bellekte durur (tavan ikisini sayar)
    with _KILIT:
        _BUYUK.pop(anahtar, None)
        if bayt > BUYUK_ONBELLEK_BAYT:
            return
        _BUYUK[anahtar] = (bayt, v)
        while sum(b for b, _ in _BUYUK.values()) > BUYUK_ONBELLEK_BAYT:
            _BUYUK.popitem(last=False)


def buyuk_onbellek_bayt() -> int:
    with _KILIT:
        return sum(b for b, _ in _BUYUK.values())


def suzgec_anahtari(year, company_id, *ek) -> tuple:
    """Önbellek anahtarı için isteğin TÜM süzgeci (T17D): po_filter'ın ürettiği SQL + parametreler — yıl, firma, firma
    yetkisi, sütun kuralı, alan süzgeci (?f=) ve seçim (?secim=) hepsi bu metne girer; aynı süzgeç aynı metni üretir.
    Kalem düzeyi süzgeç (Tur 37-H) de anahtarda: kalem alanının değerleri alan_suzgec_sql metninde/parametrelerinde zaten
    var; kalem kapsamı aynı alanlardan türer → ayrı ek gerekmez (`kalem=None`: anahtar SQL'de çalışmaz, yalnız metin)."""
    flt, fp = po_filter(year, company_id, kalem=None)
    return (year, company_id, flt, tuple(fp)) + ek


_DEGISMEZ = frozenset({str, int, float, bool, type(None), Decimal, date, datetime})


def hizli_kopya(v, memo=None):
    """copy.deepcopy'nin JSON-benzeri hesap sonuçları için hızlı eşi (T17D): dict/list özyinelemeli kopyalanır, değişmez
    skalerler paylaşılır, başka her tür deepcopy'ye düşer. Aynı nesneye iki yerden verilen başvuru (takma ad) deepcopy'deki
    gibi korunur (memo)."""
    if memo is None:
        memo = {}
    t = type(v)
    if t in _DEGISMEZ:
        return v
    c = memo.get(id(v))
    if c is not None:
        return c
    if t is dict:
        c = memo[id(v)] = {}
        for k, x in v.items():
            c[k] = x if type(x) in _DEGISMEZ else hizli_kopya(x, memo)
        return c
    if t is list:
        c = memo[id(v)] = []
        c.extend(x if type(x) in _DEGISMEZ else hizli_kopya(x, memo) for x in v)
        return c
    return copy.deepcopy(v, memo)


def onbellekli(tur, ek, kur, kopya=hizli_kopya):
    """Hesap sonucunu içgörü önbelleğinden KOPYA olarak verir (T17D hız): anahtar veri sürümü (her commit) + firma/sütun
    yetkisi + `ek` (suzgec_anahtari). Çağıran kopyayı değiştirebilir; önbellekteki asıl nesne değişmez."""
    return kopya(_onbellekten(tur, ek, kur))


def _satir_kopyasi(ks):
    return [dict(k) for k in ks]


def onbellek_temizle():
    with _KILIT:
        _ONBELLEK.clear()
        _BUYUK.clear()                      # Tur 36-D2: büyük nesne önbelleği (bulgu kanıtı tam listesi) de
        _TAKMA.clear()                      # T17G: taşınmış sürüm takma adları da (geri yükleme sonrası temiz başlangıç)


def _veri(conn):
    def kur():
        v = _Veri(conn)
        v.kapsama("onceki_alim")            # paylaşılan nesnede tembel hesap kalmasın
        return v
    return _onbellekten("veri", None, kur).baglan(conn)


def kapsam_var(year, company_id) -> bool:
    """Çekmece kapsamı verildi mi (Tur 23-A). Yoksa içgörü yanıtı AYNEN eskisi (geri uyum). Tur 37-K: alan süzgeci
    (`?f=`) tek başına da kapsamdır (tedarikçi/ürün çekmecesiyle aynı kural; dizin anahtarı suzgec_anahtari'nda f var)."""
    return bool(year or company_id or aktif_alanlar())


def _veri_kapsam(conn, year, company_id):
    """Kapsamın (yıl + firma + yetki + alan süzgeci; sayfaların ortak süzgeci po_filter) içgörü dizini — Tur 23-A.
    Kapsam yoksa tüm görünür veri dizini (_veri) — anahtar ayrı olduğu için eski önbellek etkilenmez."""
    if not kapsam_var(year, company_id):
        return _veri(conn)
    def kur():
        # Tur 37-H: kalem düzeyi süzgeç yalnız EŞLEŞEN kalemleri dizine alır (po_filter kalem kapsamı; _KALEM_SQL `oi`)
        v = _Veri(conn, po_filter(year, company_id, kalem="oi"))
        v.kapsama("onceki_alim")            # paylaşılan nesnede tembel hesap kalmasın (_veri ile aynı)
        return v
    return _onbellekten("veri_kapsam", suzgec_anahtari(year, company_id), kur).baglan(conn)


def kapsamla(yanit, year, company_id, disi: dict):
    """Kapsamlı yanıtın dürüst etiketi (Tur 23-A): her satıra `kapsam_uygulandi` (bool); uygulanmayana `kapsam_notu`
    (neden) · basis.kapsam = {year, company_id} · basis.kapsam_disi = [{key, not}]. `disi`: satır anahtarı → not
    (listede olmayan satırın sayısı kapsamın süzgecinden geçmiştir). Kapsam yoksa yanıta HİÇBİR alan eklenmez."""
    if not kapsam_var(year, company_id) or yanit is None:
        return yanit
    liste = []
    for r in yanit["items"]:
        notu = disi.get(r["key"], NOT_KILIT if r["status"] == "kilitli" else None)
        r["kapsam_uygulandi"] = notu is None
        if notu is not None:
            r["kapsam_notu"] = notu
            liste.append({"key": r["key"], "not": notu})
    yanit["basis"]["kapsam"] = {"year": year, "company_id": company_id, "kural": KAPSAM_KURALI}
    yanit["basis"]["kapsam_disi"] = liste
    return yanit


KAPSAM_KURALI = ("içgörü sayıları çekmecenin kapsamından (yıl + firma + alan süzgeci ?f=; sayfaların ortak süzgeci, firma yetkisi dahil) · "
                 "kapsamın uygulanmadığı satır kapsam_uygulandi=false ve kapsam_notu ile işaretlidir")
NOT_TEKLIF_BANDI = ("Tüm dönem: teklif geçmişi tesis süzgecinden bağımsız, tüm tekliflerden (görünür teklifler; yıl ve firma "
                    "kapsamı uygulanmaz)")
NOT_TEK_KAYNAK = ("Kendi penceresi: veri tarihinden geriye Ayarlar'daki ay sayısı (tek kaynak kuralı) — yıl ve firma "
                  "kapsamı uygulanmaz")
NOT_CARI_YIL = "Cari bakiye anlık durumdur (son dönem): firma kapsamı uygulanır, yıl uygulanmaz"
NOT_SON_ALIM = "Tüm dönem: son alım dönemden bağımsızdır (görünür verinin tamamındaki önceki alım)"
NOT_KILIT = "Sütun kilidi: sütunun yüklenip yüklenmediği tüm görünür veride sınanır (kapsamdan bağımsız)"


def _teklifler(conn, company_id):
    pencere = M.ayar(conn, "analiz_tasarruf_pencere_gun")
    return _onbellekten("teklif", (company_id, pencere), lambda: _Teklifler(conn, company_id)).baglan(conn)


TEKLIF_DOKUMU_YOK = "firmanın teklif dökümü yüklenmedi — teklif alınıp alınmadığı bilinemez (teklifsiz sayılmaz)"


def kalem_teklif_durumu(tq, k) -> str:
    """Kalemin teklif sınıfı (teklifli/olasi/teklifsiz/baglanamaz) — Uyum bantları ve firma içgörüsü AYNI fonksiyonu kullanır.
    Firmanın teklif dökümü hiç yoksa bağ sınanamaz: 'baglanamaz' (evrensel sütun ilkesi — teklifsiz DEĞİL)."""
    return teklif_durumu(tq.bag(k)[0]) if tq.satir else "baglanamaz"


def _tek_kaynak(conn):
    return _onbellekten("tek_kaynak", None, lambda: M.tek_kaynak(conn))


def donem_siniri(donem) -> tuple:
    """Seçili dönemin [başlangıç, bitiş) DÖNEM tarihi sınırı (metin karşılaştırma; po_filter'ın yıl süzgeciyle aynı: dönem
    tarihinin yılı — sipariş tarihi, yoksa onay tarihi). None → (None, None) = verinin tamamı.
    Tur 40 R2: `donem` (bas, bit) tarih aralığı da olabilir (filters.aralik_coz; uçlar dahil) → [bas, bit + 1 gün) —
    po_filter'ın `date(donem_tarihi) BETWEEN bas AND bit` koşuluyla aynı küme."""
    if donem is None:
        return None, None
    if isinstance(donem, tuple):
        return donem[0], (date.fromisoformat(donem[1]) + timedelta(days=1)).isoformat()
    y = int(donem)
    return f"{y:04d}-01-01", f"{y + 1:04d}-01-01"


class _Veri:
    """Görünür kapsamın tüm sipariş kalemleri (gölge görünüm + po_filter) ve dizinleri. Önbellekte paylaşılır:
    kalem sözlükleri SALT-OKUNUR kullanılır; isteğe özgü durum (bağlantı, ad önbelleği) baglan() kopyasındadır."""

    def baglan(self, conn):
        v = copy.copy(self)
        v.conn = conn
        v._adlar = {}
        return v

    def __init__(self, conn, suzgec=None):
        self.conn = conn
        # suzgec: (flt, fp) — Tur 23-A kapsamlı dizin (po_filter(year, company_id), sayfalarla AYNI ortak süzgeç);
        # None = görünür verinin tamamı (alan süzgeci yok; eski davranış)
        flt, fp = suzgec if suzgec is not None else po_filter(alanlar=())
        sql = _KALEM_SQL.format(cur=M.para_birimi_sql(), ukey=M.birim_sql(), kur=M.spend_sql("1.0"),
                                tl=M.kalem_tl_sql(), flt=flt)
        self.kalemler = [dict(r) for r in conn.execute(sql, fp)]
        self.by_id = {k["id"]: k for k in self.kalemler}
        # Tur 13 sütunları: görünür kapsamda dolu kalem sayısı — hiç yoksa analiz KİLİTLİ ("şu sütunu yükle"), 0 değil
        self.dolu = {c: sum(1 for k in self.kalemler if k[c] not in (None, "")) for c in T13_SUTUNLARI}
        self.siparis = defaultdict(list)
        self.fiyat = defaultdict(list)          # (ürün, para birimi, birim) → fiyatlı kalemler (tarih sırası)
        for k in self.kalemler:
            self.siparis[k["order_id"]].append(k)
            if _fiyatli(k):
                self.fiyat[self.anahtar(k)].append(k)
        for v in self.fiyat.values():
            v.sort(key=_sira)
        # 10× GRUP SINIFI (KAPI Tur 7 kararı 1): kalem id → (sınıf, sınıflama medyanı); grup = ürün + para birimi + ölçü
        # birimi, görünür TÜM firmalar, tüm dönem (_k_anomali ve ürün fiyat geçmişiyle AYNI grup; suphe_siniflamasi).
        self.sinif = {}
        for ks in self.fiyat.values():
            siniflar, med = kalem_siniflamasi(ks)
            for x, sn in zip(ks, siniflar):
                self.sinif[x["id"]] = (sn, med)
        # son önceki alım dizinleri (onceki_alim): (anahtar, firma) ve (ürün, firma) → (tarih sıralı kalemler, tarihleri).
        # Referans dizini YALNIZ TEMİZ alımlardan: 10× şüpheli/belirsiz alım önceki alım referansı OLMAZ (KAPI Tur 7);
        # `_firma_dizini_tum` yalnız "önceki temiz alım yok" teşhisi için.
        # __init__'te kurulur — nesne önbellekte iş parçacıkları arasında paylaşılır, tembel kurulum yarışır.
        self._firma_dizini = self._dizin(lambda x: (self.anahtar(x), x["company_id"]), self.temiz)
        self._firma_dizini_tum = self._dizin(lambda x: (self.anahtar(x), x["company_id"]))
        self._urun_dizini = self._dizin(lambda x: (x["product_id"], x["company_id"]))
        self._adlar = {}
        self._kapsama = None

    def temiz(self, x) -> bool:
        """Kalem 10× grup sınıflamasında temiz mi (şüpheli/belirsiz değil)."""
        return self.sinif.get(x["id"], ("temiz",))[0] == "temiz"

    def _dizin(self, anahtar, kosul=None):
        d = defaultdict(list)
        # İptal kalem hiçbir önceki alım dizinine girmez: referans olmaz, "önceki alım şüpheli" teşhisi de doğurmaz
        for x in sorted((x for ks in self.fiyat.values() for x in ks if not iptal_kalem(x)), key=_sira):
            if kosul is None or kosul(x):
                d[anahtar(x)].append(x)
        return {a: (ks, [x["donem_tarihi"] for x in ks]) for a, ks in d.items()}

    def son_onceki_gun(self, k, urun_geneli: bool = False, donem=None, supheli_dahil: bool = False) -> list:
        """Aynı firmada onay tarihi KESİN önce olan EN SON fiyatlı alım GÜNÜNÜN kalemleri (tarih + kimlik sırasıyla; yoksa
        []). Aynı günde birden çok alım olabilir (O1: onceki_alim o günün miktar ağırlıklı ortalamasını alır).
        urun_geneli: para birimi / ölçü birimi ayırmadan aynı ürün (yalnız "neden karşılaştırılamaz" teşhisi için).
        donem: None = verinin tamamı (dönemden bağımsız) · yıl = önceki alım da o yılın içinde olmalı (seçili dönem)."""
        a = (k["product_id"], k["company_id"]) if urun_geneli else (self.anahtar(k), k["company_id"])
        dizin = self._urun_dizini if urun_geneli else self._firma_dizini_tum if supheli_dahil else self._firma_dizini
        ks, ds = dizin.get(a, ((), ()))
        bas, son = donem_siniri(donem)
        i = bisect_left(ds, k["donem_tarihi"] if son is None else min(k["donem_tarihi"], son))
        if not i or (bas is not None and ds[i - 1] < bas):
            return []
        return list(ks[bisect_left(ds, ds[i - 1], 0, i):i])

    @staticmethod
    def anahtar(k):
        return (k["product_id"], k["cur"], k["ukey"])

    def onceki(self, k, firma_ici: bool = True):
        """Aynı anahtarda, (aynı firmada) onay tarihi KESİN önce olan alımlar (eskiden yeniye)."""
        return [x for x in self.fiyat.get(self.anahtar(k), [])
                if x["donem_tarihi"] < k["donem_tarihi"] and not iptal_kalem(x)
                and (not firma_ici or x["company_id"] == k["company_id"])]

    def ad(self, tablo, kimlik):
        if kimlik is None:
            return None
        if (tablo, kimlik) not in self._adlar:
            r = self.conn.execute(f"SELECT name FROM {tablo} WHERE id=?", (kimlik,)).fetchone()
            self._adlar[(tablo, kimlik)] = r[0] if r else None
        return self._adlar[(tablo, kimlik)]

    def donem(self):
        ds = [k["donem_tarihi"] for k in self.kalemler if k["donem_tarihi"]]
        if not ds:
            return {"baslangic": None, "bitis": None, "ay": None, "metin": "veri yok"}
        a, b = min(ds)[:10], max(ds)[:10]
        ay = max(1, round(_gun(a, b) / AY_GUN))
        return {"baslangic": a, "bitis": b, "ay": ay, "metin": f"dönem ({ay} ay): {_tarih(a)} – {_tarih(b)}"}

    def kapsama(self, ad):
        """Kalem içgörülerinin görünür veride hesaplanabildiği kalem oranı (payda: tüm görünür kalemler)."""
        if self._kapsama is None:
            n = Counter()
            gruplar = defaultdict(list)
            for key, ks in self.fiyat.items():
                gercek = [x for x in ks if not iptal_kalem(x)]     # iptal kalem kapsam sayılarına girmez
                sups = {x["supplier_id"] for x in gercek if x["supplier_id"] is not None}
                firms = {x["company_id"] for x in gercek}
                n["en_ucuz_tedarikci"] += len(gercek) if len(sups) >= 2 else 0
                n["grup_firmasi"] += len(gercek) if len(firms) >= 2 else 0
                n["anomali"] += len(gercek) if len(gercek) >= 3 else 0
                for x in gercek:
                    gruplar[(key, x["company_id"])].append(x)
            for ks in gruplar.values():
                for x in ks:
                    c = sum(1 for y in ks if y["donem_tarihi"] < x["donem_tarihi"])
                    n["onceki_alim"] += c >= 1
                    n["son_ort"] += c >= 3
            sup_lead = defaultdict(int)
            for k in self.kalemler:
                if lead_ok(_gun(_baslangic(k), k["stock_entry_date"])):
                    sup_lead[k["supplier_id"]] += 1
            n["teslim_suresi"] = sum(1 for k in self.kalemler
                                     if lead_ok(_gun(_baslangic(k), k["stock_entry_date"]))
                                     and k["supplier_id"] is not None
                                     and sup_lead[k["supplier_id"]] >= MIN_TESLIM_KALEM)
            self._kapsama = {a: _kapsama(v, len(self.kalemler)) for a, v in n.items()}
        return self._kapsama.get(ad)


# ─── Teklif eşleşmesi (tasarruf.py kuralının firma kapsamlı eşi — sonuçları testle eşdeğer) ─────────

class _Teklifler:
    """Firmanın teklif dizini + TEK TEKLİF YOLU (Tur 43 T1: tasarruf.TeklifBaglayici — tasarruf bulucu ile aynı bağ, aday
    süzgeci ve kazanan). Önbellekte istekler arası yaşar: bağlantı saklanmaz; peş peşe kararı için isteğe özgü bağlantı
    baglan() kopyasındadır (_Veri.baglan deseni), gereken başka yerde çağıran verir."""

    def baglan(self, conn):
        v = copy.copy(self)
        v.bl = self.bl.baglan(conn)
        return v

    def __init__(self, conn, company_id):
        self.pencere = M.ayar(conn, "analiz_tasarruf_pencere_gun")
        self.onceki_gun = M.ayar(conn, "onceki_teklif_gun")
        self.birim_esleme = M.birim_eslemesi(conn)      # Tur 42: kalem ukey (birim_sql) ile aynı eşleme — teklif birimi
        self.company_id = company_id
        ff, fp = po_filter(None, company_id, alanlar=())
        urunler, kod = set(), defaultdict(set)
        for r in conn.execute(f"""
            SELECT DISTINCT p.id AS pid, p.code AS code FROM order_items oi
            JOIN purchase_orders po ON po.id = oi.order_id JOIN products p ON p.id = oi.product_id
            WHERE 1=1 {ff}""", fp):
            urunler.add(r["pid"])
            k = teklif_anahtari(r["code"])
            if k:
                kod[k].add(r["pid"])
        qf, qp = po_filter(None, None, alias="q", alanlar=())
        self.by_pid = defaultdict(list)
        self.belirsiz = set()
        self.satir = 0              # firmanın teklif dökümü satır sayısı (0 = döküm yok → teklifsiz denmez)
        for q in conn.execute(f"""
            SELECT q.id, q.company_id, q.internal_req_no, q.internal_req_key, q.product_id, q.supplier_id, q.rfq_no,
                   s.name AS supplier_name, s.vkn AS supplier_vkn,
                   COALESCE(NULLIF(TRIM(qp.code), ''), qp.name) AS qkey, q.price, q.unit, q.currency, q.exchange_rate, q.quote_date
            FROM quotes q LEFT JOIN products qp ON qp.id = q.product_id LEFT JOIN suppliers s ON s.id = q.supplier_id
            WHERE q.company_id = ? {qf}""", [company_id] + qp):
            q = dict(q)
            self.satir += 1
            if q["product_id"] in urunler:
                self.by_pid[q["product_id"]].append(q)
                continue
            k = teklif_anahtari(q["qkey"])
            aday = kod.get(k, set()) if k else set()
            if len(aday) == 1:
                self.by_pid[next(iter(aday))].append(q)
            elif len(aday) > 1:
                self.belirsiz.add(k)
        self.bl = TeklifBaglayici({(company_id, pid): qs for pid, qs in self.by_pid.items()},
                                  {(company_id, k) for k in self.belirsiz}, self.pencere, self.onceki_gun,
                                  self.birim_esleme)
        self._ted = {}

    def _kd(self, k):
        """İçgörü kalemi → TeklifBaglayici kalem sözlüğü (birim kanonik `ukey`)."""
        return {"item_id": k.get("id"), "order_id": k.get("order_id"), "company_id": k.get("company_id", self.company_id),
                "product_id": k["product_id"], "product_code": k["pcode"], "ub": k["ukey"], "unit": k["ukey"],
                "unit_price": k["unit_price"], "quantity": k["quantity"], "currency": k["cur"],
                "internal_req_key": k["internal_req_key"], "donem_tarihi": k["donem_tarihi"],
                "supplier_id": k.get("supplier_id"), "kur": k.get("kur")}

    def bag(self, k):
        """Teklif SINIFI bağı (tasarruf.teklif_bagi — önceki teklif kuralı YOK): (neden, seçilen, yol); neden None =
        teklifli. Teklifli/teklifsiz/bağlanamadı sınıfı: tasarruf.teklif_durumu(neden). Tur 81: talep bağı olmayan peş peşe
        kalem olasıdır, set Not ile aynı (TeklifBaglayici.sinif_bagi)."""
        return self.bl.sinif_bagi(self._kd(k))

    def degerlendir(self, k):
        """(neden, ayrıntı) — tasarruf bulucu ile AYNI bağ (önceki teklif dahil) ve AYNI aday süzgeci. neden None ise
        ayrıntı: yol, adaylar (geçerli teklifler), olcek (dışlanan), secilen (bağlı setin tamamı — kazanan bunun içinde),
        onceki; peş peşe alımda pes_pese (Not'un kaydı, TEK karar: TeklifBaglayici.pes_pese)."""
        kd = self._kd(k)
        pes = self.bl.pes_pese(kd)
        if pes:
            return None, {"yol": "pes_pese", "adaylar": pes["hesap"]["ayni"], "olcek": pes["olcek"],
                          "secilen": pes["ref"]["set"]["teklifler"], "onceki": None, "pes_pese": pes["kayit"]}
        neden, secilen, yol = self.bl.bag(kd)
        if neden:
            return neden, None
        neden, gecerli, olcek = aday_degerlendir(k["cur"], k["ukey"], k["unit_price"], k["quantity"], secilen,
                                                 self.birim_esleme, k.get("kur"), self.bl.kurlar(), k["donem_tarihi"])
        if neden:
            return neden, None
        return None, {"yol": yol, "adaylar": gecerli, "olcek": olcek, "secilen": secilen,
                      "onceki": onceki_bilgisi(secilen, k["donem_tarihi"]) if yol == "onceki" else None}

    def kazanan(self, conn, k, d):
        """Kazanan (tasarruf.kazanan_durumu — kimlik → VKN → fiyat parmak izi → ad → teklif vermemiş), bağlı setin
        tamamında; tasarruf bulucunun secilen_eslesme'siyle aynı."""
        sid = k["supplier_id"]
        if sid is not None and sid not in self._ted:
            r = conn.execute("SELECT name, vkn FROM suppliers WHERE id=?", (sid,)).fetchone()
            self._ted[sid] = (r["name"], r["vkn"]) if r else (None, None)
        ad, vkn = self._ted.get(sid, (None, None))
        return self.bl.kazanan(conn, {**self._kd(k), "supplier_name": ad, "supplier_vkn": vkn}, d["secilen"], d["yol"])


def _teklif_ozeti(k, d, kazanan=None):
    """Kalemin teklif özeti: en ucuz, ortalama, seçilen (kazanan) tedarikçinin sırası, TL etkisi. `kazanan` =
    _Teklifler.kazanan sonucu (verilirse sıra kazananın teklif veren kimliğinden — VKN / parmak izi dahil).
    Tur 81-B: `en` tüm tekliflerin en ucuzu (gerçek veri); `rakip` kazanan tarafı dışındaki en ucuz (yoksa None), `fark` ve
    `etki` buna göre (tasarruf bulucu ile aynı kural: tasarruf.kazanan_rakipleri). Tedarikçisi boş teklif sıraya girmez."""
    tedarikci_min = {}
    for q in d["adaylar"]:
        s = q["supplier_id"]
        if s is not None and (s not in tedarikci_min or q["price"] < tedarikci_min[s]):
            tedarikci_min[s] = q["price"]
    en = min(d["adaylar"], key=lambda q: (q["price"], q["id"]))
    sira_list = sorted(tedarikci_min.values())
    sk = k["supplier_id"] if kazanan is None else kazanan_tedarikci(*kazanan)
    sira = (sira_list.index(tedarikci_min[sk]) + 1) if sk in tedarikci_min else None
    rakip = min(kazanan_rakipleri(d["adaylar"], k, kazanan), key=lambda q: (q["price"], q["id"]), default=None)
    fark = max(0.0, k["unit_price"] - rakip["price"]) if rakip else 0.0
    return {"en": en, "rakip": rakip, "ort": sum(q["price"] for q in d["adaylar"]) / len(d["adaylar"]),
            "n": len(d["adaylar"]), "tedarikci": len(tedarikci_min), "sira": sira, "fark": fark,
            "etki": _etki(fark, k["quantity"], k["kur"]), "kazanan_eslesme": kazanan[0] if kazanan else None,
            "kazanan_tedarikci": sk}


def teklif_bagi_metni(d) -> str:
    """Kalem satırının bağ açıklaması (talep / önceki teklif referansı / peş peşe alım)."""
    if d["yol"] == "pes_pese":
        return OD.pes_pese_metni(d["pes_pese"]) + " (talep bağı değil)"
    if d["yol"] == "onceki":
        return onceki_notu(d["onceki"]) + " (önceki teklif referansı — talep bağı değil)"
    return "aynı dahili talep no"


# ─── Vade / onay yardımcıları ─────────────────────────────────────────────────────────────────────

_VADE_RE = re.compile(r"^\s*(\d+)\s*G[ÜU]N\s*$")
VADE_KURALI = "vade: 'PEŞİN'/'NAKİT' = 0 gün, 'N GÜN' = N gün; başka biçim (ör. aralık) belirsiz, hesaba girmez"


# ÖDEME ALANLARI — TEK TANIM (Tur 17 K3; importer.py alan tanımı): payment_method = Ödeme ŞEKLİ (Havale/EFT, Kredi
# Kartı, Çek, DBS…) · payment_terms = Ödeme KOŞULU = vade (Peşin, 30 Gün…). Vade ve peşin YALNIZ koşuldan, kart YALNIZ
# şekilden okunur; ekranlar alanı doğrudan okumaz, bu iki yardımcıyı çağırır (detektör: tests/test_tur17b_*).
KART_KURALI = "ödeme şekli metninde 'KART' geçen sipariş (ör. Kredi Kartı)"


def kalem_vadesi(x) -> Optional[int]:
    """Siparişin vadesi (gün) — ödeme KOŞULUNDAN (payment_terms). Peşin = 0; okunamayan None."""
    return vade_gun(x["payment_terms"])


def kart_odeme(x) -> bool:
    """Ödeme ŞEKLİ (payment_method) kredi kartı mı."""
    return "KART" in str(x["payment_method"] or "").upper()


def vade_gun(v) -> Optional[int]:
    if v is None:
        return None
    u = str(v).strip().upper()
    if u in ("PEŞİN", "PESIN", "PEŞIN", "NAKİT", "NAKIT"):
        return 0
    m = _VADE_RE.match(u)
    return int(m.group(1)) if m else None


def _onay_adimlari(info):
    from app.routers.analytics import _parse_approvals
    adim = _parse_approvals(info or "")    # yer tutucu (≥2100) / adsız adım zaten gelmez (E2b takip 3)
    for a in adim:          # 1990 öncesi zaman damgası sayılmaz
        if a["ts"] is not None and not (1990 <= a["ts"].year < 2100):
            a["ts"] = None
    return sorted(adim, key=lambda a: a["stage"])


def _zincir_suresi(adim) -> Optional[float]:
    ts = [a["ts"] for a in adim if a["ts"]]
    if len(adim) < 2 or len(ts) < 2:
        return None
    return (max(ts) - min(ts)).total_seconds() / 86400


def iptal_kalem(k) -> bool:         # metrikler.IPTAL_DISI'nın Python eşi (TEK iptal tanımı)
    return k.get("line_status") == "iptal"


def kapanmis_kalem(k) -> bool:      # metrikler.kapanmamis'ın tersi (Tur 17 K4, Tur 80-B): tek tanım M.kapanmis_mi
    return M.kapanmis_mi(k)


def _bekleyen(k) -> bool:           # metrikler.ACIK_KALEM (= BEKLEYEN_KALEM, Tur 47 A) Python eşi
    """Açık kalem: stok girişi boş ya da teslim durumu 'Kısmen'; iptal ve kapanmış değil. Satırda stock_entry_date
    anahtarı OLMALI (yoksa KeyError — eksik sorgu sessizce "açık" saymasın). quantity/received_qty yoksa K1=A kuralı
    uygulanmaz (M.durum_bos_miktar_tamam); bu yüzden üretim sorgusu _KALEM_SQL iki sütunu da seçer."""
    st = k["stock_entry_date"]
    return ((st is None or str(st).strip() == "" or k["delivery_status"] == "Kısmen") and not iptal_kalem(k)
            and not kapanmis_kalem(k))


def _faturasiz(k) -> bool:          # metrikler.FATURASIZ_KALEM (= FATURASIZ_TESLIM, Tur 47 B) Python eşi
    br = k.get("invoice_unit_price")
    return (k["delivery_status"] in ("OK", "Kısmen", "Fazla") and k["invoice_status"] == "Hiç"
            and (br is None or br <= 0) and not iptal_kalem(k))


def _durum_bilinen(k) -> bool:
    return k["delivery_status"] is not None and k["delivery_status"].strip() != ""


# ═══ T13D — Tur 13 sütunlarıyla açılan analizler (termin · fatura · kapanma) ═════════════════════
# TEK TANIM yeri: kalem düzeyi sınıflama burada; kart (kalem/sipariş/tedarikçi), Bulgular ve testler bunları çağırır.
# Katalog anahtarları: gercek_otif, gecikme_gunu, kalem_gecikme, teslim_guvenilirligi (soz_teslim_tarihi) ·
# fatura_siparis_farki, faturalanmamis_tutar, mukerrer_fatura, uclu_eslesme_tutar (fatura_tutari_no) · kapanma_suresi.
T13_SUTUNLARI = ("promised_date", "invoice_amount", "invoice_no", "line_status", "closed_date", "invoice_unit_price")
TESLIM_TAM = ("OK", "Fazla")
TESLIM_ALINDI = ("OK", "Kısmen", "Fazla")
TUTAR_TOLERANS = 0.01          # kalem para biriminde: kuruş yuvarlaması fark sayılmaz …
TUTAR_TOLERANS_ORAN = 0.005    # … ya da tutarın binde 5'i (miktar × birim fiyat yuvarlaması) — hangisi büyükse
TOLERANS_KURALI = "fark kuruş (0,01) ya da tutarın binde 5'inden büyükse fark sayılır (hangisi büyükse)"
TERMIN_KURALI = ("termin = söz verilen teslim tarihi · teslim tarihi = stok giriş tarihi · zamanında: stok girişi ≤ termin · "
                 "tam: |gelen − sipariş miktarı| ÷ sipariş miktarı ≤ miktar toleransı (Ayarlar; aşan teslim edilmiş kalem "
                 "fazla/eksik teslim — değerlendirilir, tam sayılmaz) · teslim edilmemiş (ya da eksik) ve termini veri tarihinden önce kalan "
                 "kalem GECİKMİŞ AÇIK (gecikme = veri tarihi − termin) · kısmi teslimle KAPANMIŞ kalem açık değildir: eksik "
                 "teslim sayılır, gecikmesi stok girişi − termin · termini boş, teslim durumu boş, iptal kalem ve "
                 "teslimde stok giriş tarihi boş ve sipariş miktarı boş/≤0 kalem hesaba girmez (sayısı söylenir) · termini veri tarihinden sonra "
                 "olan açık kalem henüz değerlendirilmez")
OTIF_ADI = "Zamanında ve tam teslim"
OTIF_KURALI = ("ZAMANINDA VE TAM TESLİM (OTIF, TEK tanım — Özet, karne, içgörü, firma göstergeleri, karşılaştır): termine "
               "kadar (stok girişi ≤ termin) tam (miktar toleransı içinde; metrikler.tam_teslim_sql) teslim edilen kalem / değerlendirilen kalem (gecikmiş açık "
               "ve kısmi teslimle kapanan dahil; iptal ve termini boş kalem paydada değil). Termin sütunu yoksa bu ölçü "
               "hesaplanmaz; yerine 'Tam teslim' (termine bakmaz) gösterilir")
GUVENILIRLIK_KURALI = ("termine kadar teslimat başlamış (stok girişi ≤ termin; eksik de olsa) kalem / değerlendirilen kalem — "
                       "tamlık aranmaz, OTIF'ten farkı bu")
FATURA_FARKI_KURALI = ("Tur 47: fatura tutarı = fatura birim fiyatı × gelen miktar (fatura miktarı = mal kabulde gelen) · "
                       "fark = fiyat farkı + miktar farkı · fiyat farkı = (fatura br − sipariş br) × gelen, fark sipariş "
                       "br'nin eşik yüzdesini (Ayarlar: fatura_birim_fiyat_esik_pct) aşarsa · miktar farkı = (gelen − "
                       "sipariş) × sipariş br, yalnız miktar toleransı dışında ve teslimi süren (açık) kalemde değil · "
                       "kalemin para biriminde, TL'ye kalemin kendi kuruyla (kursuz ayrı sayılır) · fatura br 0/boş + "
                       "'Hiç' = faturasız, + 'Kısmen'/'OK' = fiyatsız faturalı — ikisi de karşılaştırılmaz, sayılır · "
                       + M.TANIM_FATURA_FIYAT_SINIFI)
FATURALANMAMIS_KURALI = ("Tur 47: teslim alınan (OK/Kısmen/Fazla) ve faturasız (fatura br 0/boş + fatura durumu 'Hiç') "
                         "kalemin teslim tutarı (gelen miktar × sipariş br) · faturalı kalemde fatura miktarı = gelen "
                         "miktar, kalan yok · fiyatsız faturalı (br 0 + 'Kısmen'/'OK') hesaba girmez, sayılır")
MUKERRER_KURALI = ("aynı tedarikçi + aynı fatura no anahtarı (baştaki sıfır, boşluk, büyük/küçük harf yok sayılır) FARKLI "
                   "siparişlerde · aynı faturanın aynı siparişin birden çok kalemini kapsaması mükerrer DEĞİL · tutar = "
                   "ilk sipariş (dönem tarihi sırası) dışındaki siparişlerdeki fatura tutarı (fatura br × gelen; fatura "
                   "TL yazılmış kalemde kurla çarpılmaz) · birim/tutar uyumsuz kalem tutara girmez, ayrı sayılır · "
                   "tedarikçisi boş kalem girmez")
UCLU_KURALI = ("sipariş kalem tutarı · teslim tutarı (gelen miktar × sipariş br) · fatura tutarı (fatura br × gelen) — "
               "teslim farkı: miktar toleransı dışı · fatura farkı: fatura br sipariş br'den eşik yüzdesinden fazla "
               "sapar (Ayarlar) · faturasız ve fiyatsız faturalı kalem karşılaştırılmaz")
KAPANMA_KURALI = ("kapanma süresi = kapanma tarihi − termin başlangıcı (onay tarihi, yoksa sipariş tarihi — yedek kullanılan "
                  "kalem sayılır) · yalnız kapanmış kalem (durumu 'kapandi' ya da durum boş + gelen miktar sipariş miktarına ulaşmış) · tarihi boş ya da kapanması başlangıçtan önce görünen "
                  "kalem hesaba girmez (sayısı söylenir)")


def _iso(v) -> Optional[date]:
    try:
        return date.fromisoformat(str(v)[:10]) if v not in (None, "") else None
    except ValueError:
        return None


def termin_sinifi(k, ref, tol: Optional[float] = None) -> tuple:
    """TEK termin sınıflaması → (sınıf, gün). Sınıflar: değerlendirilir → 'zamaninda_tam', 'gec_tam', 'eksik_gecikmis'
    (termine kadar kısmi teslim, kalanı gecikmiş), 'gecikmis_acik', 'zamaninda_sapma'/'gec_sapma' (Tur 47: teslim
    edildi ama miktar toleransı dışında — fazla/eksik) · değerlendirilmez → 'iptal', 'termin_yok', 'durum_yok',
    'tarih_yok' (teslimde stok girişi boş), 'bekliyor' (termini veri tarihinden sonra), 'miktar_yok' (sipariş miktarı
    boş/≤0). gün: geç teslimde stok girişi − termin, açıkta veri tarihi − termin; zamanında teslimde termin − stok girişi.
    Tur 47 B: `tol` (oran, metrikler.miktar_toleransi(conn)) verilirse TAM = metrikler.miktar_sinifi 'tam' (SOZLESME
    kural 3; OTIF/karne/firma göstergeleri/karşılaştır bunu verir). tol=None: eski durum kuralı ('OK'/'Fazla' = tam) —
    YALNIZ açık/gecikme sınıflaması isteyen çağıran için (Risk gecikmiş açık kalem; açık tanımı tamlığa bakmaz)."""
    if iptal_kalem(k):
        return "iptal", None
    termin = _iso(k.get("promised_date"))
    if termin is None:
        return "termin_yok", None
    if not _durum_bilinen(k):
        return "durum_yok", None
    giris = _iso(k.get("stock_entry_date"))
    r = _iso(ref)
    if tol is None:
        tam = k["delivery_status"] in TESLIM_TAM
    else:
        m = M.miktar_sinifi(k.get("quantity"), k.get("received_qty"), tol, k["delivery_status"])
        if m is None:
            return "miktar_yok", None
        tam = m == "tam"
    if tam and giris is not None:
        g = (giris - termin).days
        return ("gec_tam", g) if g > 0 else ("zamaninda_tam", -g)
    if k["delivery_status"] in TESLIM_TAM or M.durum_bos_miktar_tamam(k):
        # teslim edildi: stok girişi boşsa değerlendirilmez; varsa miktar toleransı dışında (fazla/eksik) teslim
        # Tur 80-B: durum boş + miktar tamam da teslim edildi; aşağıdaki "kısmi teslimle kapandı (eksik)" yoluna düşmez
        if giris is None:
            return "tarih_yok", None
        g = (giris - termin).days
        return ("gec_sapma", g) if g > 0 else ("zamaninda_sapma", -g)
    if kapanmis_kalem(k):
        # Tur 17 K4: kısmi teslimle KAPANMIŞ kalem açık değildir — "veri tarihi − termin" gecikmesi yazılmaz. Eksik teslim
        # olarak değerlendirilir (OTIF'i sağlamaz); gecikmesi stok girişine göre, tarihi yoksa değerlendirilmez.
        if giris is None:
            return "kapandi_tarihsiz", None
        g = (giris - termin).days
        return ("kapandi_eksik_gec", g) if g > 0 else ("kapandi_eksik", -g)
    if r is None or termin >= r:
        return "bekliyor", None
    g = (r - termin).days
    return ("eksik_gecikmis", g) if giris is not None and giris <= termin else ("gecikmis_acik", g)


DEGERLENDIRILEN = ("zamaninda_tam", "gec_tam", "eksik_gecikmis", "gecikmis_acik", "kapandi_eksik", "kapandi_eksik_gec",
                   "zamaninda_sapma", "gec_sapma")
GECIKEN = ("gec_tam", "eksik_gecikmis", "gecikmis_acik", "kapandi_eksik_gec", "gec_sapma")
ZAMANINDA_BASLAYAN = ("zamaninda_tam", "eksik_gecikmis", "kapandi_eksik", "zamaninda_sapma")


def termin_ozeti(ks, ref, tol: Optional[float] = None) -> dict:
    """OTIF · güvenilirlik · gecikme günü — kart ve testlerin TEK hesabı. Değerlendirilen yoksa oranlar None (0 değil).
    `tol`: miktar toleransı (oran; metrikler.miktar_toleransi(conn)) — OTIF'in "tam"ı (Tur 47 B). `miktar_sapma`:
    teslim edilmiş (ya da kapanmış) ama toleransın dışında kalan kalem — fazla / eksik ayrı."""
    sn, sapma = Counter(), Counter()
    gecikmeler = []
    for k in ks:
        s, g = termin_sinifi(k, ref, tol)
        sn[s] += 1
        if s in GECIKEN:
            gecikmeler.append(g)
        if tol is not None and s in ("zamaninda_sapma", "gec_sapma", "kapandi_eksik", "kapandi_eksik_gec"):
            sapma[M.miktar_sinifi(k.get("quantity"), k.get("received_qty"), tol, k["delivery_status"])] += 1
    n = sum(sn[s] for s in DEGERLENDIRILEN)
    zb = sum(sn[s] for s in ZAMANINDA_BASLAYAN)
    return {"degerlendirilen": n, "zamaninda_tam": sn["zamaninda_tam"],
            "zamaninda_baslayan": zb,
            "otif_pct": round(sn["zamaninda_tam"] * 100.0 / n, 2) if n else None,
            "guvenilirlik_pct": round(zb * 100.0 / n, 2) if n else None,
            "miktar_sapma": {"fazla": sapma["fazla"], "eksik": sapma["eksik"]},
            "gec_kalem": len(gecikmeler), "gecikmis_acik": sn["gecikmis_acik"] + sn["eksik_gecikmis"],
            "ort_gecikme": round(sum(gecikmeler) / len(gecikmeler), 1) if gecikmeler else None,
            "medyan_gecikme": _medyan(gecikmeler), "en_cok_gecikme": max(gecikmeler) if gecikmeler else None,
            "haric": {s: sn[s] for s in ("termin_yok", "durum_yok", "tarih_yok", "iptal", "bekliyor", "kapandi_tarihsiz",
                                         "miktar_yok") if sn[s]},
            "toplam": len(ks)}


def _haric_notu(h, satir_toplami=0) -> str:
    ad = {"termin_yok": "termini boş", "durum_yok": "teslim durumu boş", "tarih_yok": "stok giriş tarihi boş",
          "iptal": "iptal", "bekliyor": "termini gelmemiş açık", "kapandi_tarihsiz": "kapanmış, stok giriş tarihi boş", "tutar_yok": "tutarı boş", "fatura_yok": "fatura tutarı boş",
          "durum_kismi": "fatura durumu Kısmen/Hiç", "teslim_yok": "teslim tutarı bilinmiyor",
          "teslim_alinmadi": "teslim alınmamış", "tedarikci_yok": "tedarikçisi boş", "no_yok": "fatura no boş",
          "tarih_bozuk": "kapanışı onaydan önce", "kapanmadi": "kapanmamış",
          "kapanis_yok": "kapanma ya da onay tarihi boş", "miktar_yok": "sipariş miktarı boş/≤0",
          "faturasiz": "faturasız (fatura br 0, durum Hiç)", "fiyatsiz_faturali": "fiyatsız faturalı (fatura br 0, durum Kısmen/OK)",
          "birim_fiyat_yok": "sipariş birim fiyatı boş/≤0", "birim_para_birimi_farkli": "birim/para birimi farklı görünüyor",
          "teslim_suruyor": "teslimi süren (açık) kalem — miktar farkı aranmaz", "fatura_durumu_yok": "fatura durumu boş",
          "fatura_birim_fiyati_yok": "fatura birim fiyatı boş/0, fatura durumu boş", "gelen_yok": "gelen miktar boş",
          "fatura_kur_yok": "fatura PB dökümden, kur yok (çapraz kur verisi yok)",
          "fatura_kur_farki": "kur farkı olabilir — fatura günü kuru yok (toplama girmez)",
          "kdv_belirsiz": "KDV dahil, oran dökümde yok (fark doğrulanamaz)",
          "kdv_tutarsiz": "KDV dahil, oran tutarsız (fark doğrulanamaz)"}
    return " · ".join(M.supheli_metni(n, satir_toplami) if s == "supheli" else f"{ad.get(s, s)} {n}"
                      for s, n in h.items() if n)


def _tl_carp(v, k) -> Optional[float]:
    """Kalem para birimindeki tutarı kalemin kendi kuruyla TL'ye çevirir (kur = spend_sql("1.0"); kur yoksa None)."""
    return None if v is None or k["kur"] is None else v * k["kur"]


def fatura_para_birimi(k) -> Optional[str]:
    """Fatura tutarının/birim fiyatının yazıldığı para birimi (Tur 47 G): 'tl' fiyat sınıfında yerel (TL), değilse kalemin
    para birimi. Ekran etiketi bunu okur (fatura TL iken EUR/USD yazılmaz). Tur 48-L: dökümden geliyorsa o."""
    return M.fatura_para_birimi(k)


def fatura_tutari_tl(k) -> Optional[float]:
    """Fatura tutarının TL karşılığı — TEK kural (Tur 47 G): 'tl' fiyat sınıfında fatura br zaten TL yazılmış → fatura
    tutarı (fatura br × gelen) kurla ÇARPILMAZ; diğer sınıflarda kalemin kuruyla çarpılır (kur yoksa None). 'supheli'
    ayıklaması ÇAĞIRANDA (toplama girmez, ayrı sayılır)."""
    ft = M.fatura_tutari(k)
    if ft is not None and M.fatura_pb_modu(k) is not None:   # Tur 48-L: fatura PB dökümden — tahmin yok
        fpb = M.fatura_para_birimi(k)
        if fpb == M.YEREL_PB:
            return ft
        return _tl_carp(ft, k) if fpb == M.para_birimi(k.get("cur")) else None   # çapraz kur yok → bilinmez
    if ft is not None and M.fatura_fiyat_sinifi(k) in ("tl", "kur_farki"):   # Tur 90-B: kur_farki da TL faturadır
        return ft
    return _tl_carp(ft, k)


def _farkli(a, b) -> bool:
    return abs(a - b) > max(TUTAR_TOLERANS, TUTAR_TOLERANS_ORAN * max(abs(a), abs(b)))


def teslim_tutari(k) -> Optional[float]:
    """Teslim alınan kısmın tutarı (kalem para biriminde) = gelen miktar × sipariş br (Tur 47 B: fatura miktarı = gelen;
    OK/Fazla'da gelen boşsa kalem tutarı); teslim alınmadıysa / bilinmiyorsa None."""
    ds = k["delivery_status"]
    if ds not in TESLIM_ALINDI:
        return None
    if k["received_qty"] is not None and k["unit_price"] is not None:
        return k["received_qty"] * k["unit_price"]
    return k["amount_excl_tax"] if ds in TESLIM_TAM else None


def faturalanan_tutar(k) -> Optional[float]:
    """Tur 47 B: fatura tutarı = fatura br × gelen; faturasız 0; fiyatsız faturalı None. Tur 89: faturalanmamış hesabı
    yalnız faturalı / faturasız ayrımını okur → sınıfa bakmayan ham kural (birim/tutar uyumsuz kalem de FATURALIDIR)."""
    return M.fatura_tutari_ham(k)


FATURA_BIRIM_KURALI = ("birim fiyat farkı: fatura birim fiyatı − sipariş birim fiyatı (ikisi de kalemin para biriminde) · "
                       "fark sipariş birim fiyatının eşik yüzdesini AŞARSA fark sayılır (eşik Ayarlar: "
                       "fatura_birim_fiyat_esik_pct) · iptal kalem ve iki birim fiyattan biri boş ya da ≤0 olan kalem "
                       "karşılaştırılmaz · TL etkisi = fark × gelen miktar (fatura miktarı = mal kabulde gelen), kalemin kendi kuruyla · eşik YALNIZ yüzde (tutar "
                       "toleransı uygulanmaz) · " + M.TANIM_FATURA_FIYAT_SINIFI)
FATURA_BIRIM_PB_BANDI = M.FATURA_FIYAT_BANDI   # Tur 47 E: tek yer metrikler (fatura fiyat sınıfı)
FATURA_BIRIM_EKSIK = "Fatura Birim Fiyatı"   # sütun yoksa: 'şu sütunu yükle'


def birim_fiyat_farki(k, esik_pct: float, fat: Optional[float] = None) -> Optional[str]:
    """Tek kalem: 'fazla' | 'eksik' | None (eşik içinde). İki birim fiyat da > 0 olmalı (çağıran süzer).
    Denetim B5: yalnız KENDİ yüzde eşiği — tutar toleransı (_farkli: 0,01 + %0,5) birim fiyata uygulanmaz (küçük birim
    fiyatta oranı yutuyordu); kayan nokta payı göreli 1e-9 (tam sınır fark sayılmaz). `fat`: kalem para birimindeki fatura br
    (Tur 47 E 'tl' sınıfında fatura br ÷ kur — M.fatura_br_kalem_pb); verilmezse ham fatura br."""
    sip = k["unit_price"]
    fat = k["invoice_unit_price"] if fat is None else fat
    if abs(fat - sip) - sip * esik_pct / 100.0 <= 1e-9 * sip:
        return None
    return "fazla" if fat > sip else "eksik"


def birim_para_birimi_farkli(k) -> bool:
    """Fatura birim fiyatı TL yazılmış görünüyor (Tur 47 E: fatura fiyat sınıfı 'tl' — M.fatura_fiyat_sinifi). Artık
    dışlanmaz: fark TL = (fatura br − sipariş br × kur) × gelen."""
    return M.fatura_fiyat_sinifi(k) == "tl"


def _birim_fiyat_ozeti(ks, esik_pct: Optional[float]) -> dict:
    """fatura_farki_ozeti'nin birim fiyat sınıfı (aynı kalem kümesi, ayrı sayaç). Sütun hiç yüklenmemişse veri_yok."""
    esik = float(M.AYARLAR["fatura_birim_fiyat_esik_pct"][0] if esik_pct is None else esik_pct)
    if not any(k.get("invoice_unit_price") is not None for k in ks):
        return {"veri_yok": True, "eksik_sutun": FATURA_BIRIM_EKSIK, "esik_pct": esik, "kural": FATURA_BIRIM_KURALI,
                "karsilastirilan": 0, "farkli": 0, "farkli_kalemler": [], "fazla_kalem": 0, "eksik_kalem": 0,
                "fazla_try": None, "eksik_try": None, "kur_yok": 0, "haric": {}, "supheli": 0, "satir_toplami": 0,
                "tl_sinifi": 0,
                "fatura_kur_yok": 0, "fatura_kur_farki": 0, "kdv_belirsiz": 0, "kdv_tutarsiz": 0}
    h, fazla, eksik, farkli = Counter(), [], [], []
    n = tl_n = st_n = 0
    for k in ks:
        fat, sip = k.get("invoice_unit_price"), k["unit_price"]
        if iptal_kalem(k):
            h["iptal"] += 1
        elif fat is None or fat <= 0:
            h[_fiyatsiz_nedeni(k)] += 1
        elif sip is None or sip <= 0:
            h["birim_fiyat_yok"] += 1
        elif (c := M.fatura_fiyat_sinifi(k)) == "supheli":
            h["supheli"] += 1                            # Tur 47 E: birim/tutar uyumsuz — toplama girmez, ayrı sayılır
            st_n += M.fatura_satir_toplami(k, c)         # Tur 89: alt küme — faturaya satır toplamı yazılmış
        elif c == "kur_yok":
            h["fatura_kur_yok"] += 1                     # Tur 48-L: fatura PB dökümden, çapraz kur yok — ayrı sayılır
        elif c == "kur_farki":
            h["fatura_kur_farki"] += 1                   # Tur 90-B: fatura günü kuru yok, kur farkı olabilir — ayrı sayılır
        elif c in M.FATURA_KDV_SINIFLARI:
            h[c] += 1                                    # Tur 48-T: KDV dahil, gerçek oran yok/tutarsız — ayrı sayılır
        else:
            n += 1
            tl_n += c == "tl"
            fat = M.fatura_br_kalem_pb(k, c)             # 'tl': fatura TL → kalem PB'sine (÷ fatura günü kuru, yoksa kalem kuru)
            # Tur 90-B (KAPI): 'tl' + fatura günü kuru yok — tolerans içi, fark 0 (kur farkı olabilir)
            s = None if M.kur_toleransi_ici(k, c) else birim_fiyat_farki(k, esik, fat)
            if s:
                farkli.append(k)
                g = k.get("received_qty")                            # Tur 47 B: fatura miktarı = gelen miktar
                # Tur 90-B: fatura günü kuruyla — TL fark (fatura br − sipariş br × fk) × gelen; kur farkı girmez
                fark = (fat - sip) * g * M.fark_kuru_carpani(k, c) if g is not None else None
                tl = _tl_carp(fark, k) if fark is not None else None
                (fazla if s == "fazla" else eksik).append(tl)
    return {"veri_yok": False, "eksik_sutun": None, "esik_pct": esik, "kural": FATURA_BIRIM_KURALI,
            "karsilastirilan": n, "farkli": len(farkli), "farkli_kalemler": farkli,
            "fazla_kalem": len(fazla), "fazla_try": _topla([abs(x) for x in fazla if x is not None]),
            "eksik_kalem": len(eksik), "eksik_try": _topla([abs(x) for x in eksik if x is not None]),
            "kur_yok": sum(1 for x in fazla + eksik if x is None), "haric": dict(h),
            "supheli": h["supheli"], "satir_toplami": st_n, "tl_sinifi": tl_n, "fatura_kur_yok": h["fatura_kur_yok"],
            "fatura_kur_farki": h["fatura_kur_farki"],
            "kdv_belirsiz": h["kdv_belirsiz"], "kdv_tutarsiz": h["kdv_tutarsiz"]}


def _fiyatsiz_nedeni(k) -> str:
    """Fatura br 0/boş kalemin nedeni: 'fiyatsiz_faturali' (durum Kısmen/OK) · 'faturasiz' (durum 'Hiç') ·
    'fatura_birim_fiyati_yok' (fatura durumu boş/başka)."""
    if M.fiyatsiz_faturali(k):
        return "fiyatsiz_faturali"
    return "faturasiz" if k.get("invoice_status") == "Hiç" else "fatura_birim_fiyati_yok"


def _tol_oran(tol: Optional[float]) -> float:
    """Çağıran conn'dan `M.miktar_toleransi(conn)` verir; verilmezse (eski çağrı) Ayarlar varsayılanı."""
    return float(M.AYARLAR["miktar_toleransi_yuzde"][0]) / 100.0 if tol is None else float(tol)


def _iki_yon(xs) -> dict:
    fz = [x for x in xs if x[0] > 0]
    ek = [x for x in xs if x[0] < 0]
    return {"fazla_kalem": len(fz), "fazla_try": _topla([abs(t) for _, t in fz if t is not None]),
            "eksik_kalem": len(ek), "eksik_try": _topla([abs(t) for _, t in ek if t is not None]),
            "kur_yok": sum(1 for _, t in xs if t is None)}


def fatura_farki_kalemi(k, esik_pct: float, tol: float):
    """Tek kalem (Tur 47 B) → (sınıf, fiyat farkı, miktar farkı) — kalemin para biriminde. Sınıf: 'karsilastirildi' ya da
    değerlendirilmez nedeni ('iptal' · 'faturasiz' · 'fiyatsiz_faturali' · 'birim_fiyat_yok' · 'miktar_yok' ·
    'supheli' (Tur 47 E birim/tutar uyumsuz)). Fiyat farkı = (fatura br − sipariş br) × gelen (eşik dışındaysa; 'tl'
    sınıfında fatura br ÷ kur — TL'ye çevrilince (fbr − sbr × kur) × gelen) · miktar farkı = (gelen − sipariş) × sipariş br
    (tolerans dışındaysa ve teslim sürmüyorsa)."""
    br, sip, q = k.get("invoice_unit_price"), k["unit_price"], k["quantity"]
    if iptal_kalem(k):
        return "iptal", 0.0, 0.0
    if br is None or br <= 0:
        return _fiyatsiz_nedeni(k), 0.0, 0.0
    if sip is None or sip <= 0:
        return "birim_fiyat_yok", 0.0, 0.0
    if q is None or q <= 0:
        return "miktar_yok", 0.0, 0.0
    c = M.fatura_fiyat_sinifi(k)
    if c == "supheli":
        return "supheli", 0.0, 0.0                   # Tur 47 E: birim/tutar uyumsuz — TL toplamına girmez, ayrı sayılır
    if c == "kur_yok":
        return "fatura_kur_yok", 0.0, 0.0            # Tur 48-L: fatura PB dökümden, çapraz kur yok — ayrı sayılır
    if c == "kur_farki":
        return "fatura_kur_farki", 0.0, 0.0          # Tur 90-B: fatura günü kuru yok, kur farkı olabilir — ayrı sayılır
    if c in M.FATURA_KDV_SINIFLARI:
        return c, 0.0, 0.0                           # Tur 48-T: KDV oranı yok/tutarsız — sapma da uyum da sayılmaz
    gelen = k["received_qty"]
    if gelen is None:
        return "gelen_yok", 0.0, 0.0                 # fatura miktarı = gelen; bilinmiyorsa fatura tutarı uydurulmaz
    fat = M.fatura_br_kalem_pb(k, c)                 # 'tl': fatura TL yazılmış → ÷ fatura günü kuru (yoksa kalem kuru)
    # Tur 90-B: × fk ÷ kalem kuru → TL'ye çevrilince (fatura br − sipariş br × fatura günü kuru) × gelen; kur farkı girmez
    fiy = ((fat - sip) * gelen * M.fark_kuru_carpani(k, c)
           if not M.kur_toleransi_ici(k, c) and birim_fiyat_farki(k, esik_pct, fat) else 0.0)   # KAPI: tolerans içi 0
    mik = 0.0
    if not _bekleyen(k) and M.miktar_sinifi(q, gelen, tol) in ("fazla", "eksik"):
        mik = (gelen - q) * sip
    return "karsilastirildi", fiy, mik


def fatura_farki_ozeti(ks, birim_esik_pct: Optional[float] = None, tol: Optional[float] = None) -> dict:
    """fatura_siparis_farki (Tur 47 B yeniden kurulum — invoice_amount %0, Canias vermiyor): fatura tutarı = fatura br ×
    gelen; fark = fiyat farkı + miktar farkı (FATURA_FARKI_KURALI). Fazla ve eksik faturalanan AYRI toplanır (netleşmez);
    `fiyat_farki` / `miktar_farki` bileşenleri ayrıca verilir. `birim_fiyat`: birim fiyat sınıfı (aynı eşik). Faturasız ve
    fiyatsız faturalı kalem karşılaştırılmaz, `faturasiz` / `fiyatsiz_faturali` olarak sayılır."""
    esik = float(M.AYARLAR["fatura_birim_fiyat_esik_pct"][0] if birim_esik_pct is None else birim_esik_pct)
    tol = _tol_oran(tol)
    h, farkli, top, fiy_l, mik_l = Counter(), [], [], [], []
    n = st_n = 0
    fatura_tl, kur_farki = [], []
    for k in ks:
        s, fiy, mik = fatura_farki_kalemi(k, esik, tol)
        if s != "karsilastirildi":
            h[s] += 1
            st_n += s == "supheli" and M.fatura_satir_toplami(k, s)     # Tur 89: uyumsuzun alt kümesi, ayrı sayaç
            continue
        n += 1
        fatura_tl.append(fatura_tutari_tl(k))      # 'tl' sınıfında fatura zaten TL (kurla çarpılmaz)
        if (kf := M.kur_farki_tl(k)) is not None:  # Tur 90-B: fatura günü kuru − kalem kuru — ayrı, fiyat farkına girmez
            kur_farki.append(kf)
        if fiy:
            fiy_l.append((fiy, _tl_carp(fiy, k)))
        if mik:
            mik_l.append((mik, _tl_carp(mik, k)))
        t = fiy + mik
        if abs(t) > 1e-9:
            farkli.append(k)
            top.append((t, _tl_carp(t, k)))
    iy = _iki_yon(top)
    return {"karsilastirilan": n, "farkli": len(farkli), "farkli_kalemler": farkli, **iy,
            "haric": dict(h), "toplam": len(ks),
            "fiyat_farki": _iki_yon(fiy_l), "miktar_farki": _iki_yon(mik_l),
            "faturasiz": h["faturasiz"], "fiyatsiz_faturali": h["fiyatsiz_faturali"], "supheli": h["supheli"],
            "satir_toplami": st_n, "fatura_kur_yok": h["fatura_kur_yok"],
            "fatura_kur_farki": h["fatura_kur_farki"],                                # Tur 90-B
            "kur_farki_kalem": len(kur_farki), "kur_farki_try": _topla(kur_farki),   # Tur 90-B: fatura günü kuruyla
            "kdv_belirsiz": h["kdv_belirsiz"], "kdv_tutarsiz": h["kdv_tutarsiz"],      # Tur 48-T
            # Tur 48-L: dökümden gelen fatura PB / KDV dahil kalem sayısı (iptal hariç; rapor sütunu)
            "pb_dokumden": sum(1 for k in ks if not iptal_kalem(k) and M.fatura_pb_modu(k) is not None),
            "kdv_dahil": sum(1 for k in ks if not iptal_kalem(k) and k.get("invoice_vat_included") == 1),
            "fatura_tutari_try": _topla([x for x in fatura_tl if x is not None]),
            "esik_pct": esik, "tolerans_pct": round(tol * 100, 4),
            "birim_fiyat": _birim_fiyat_ozeti(ks, birim_esik_pct)}


def _topla(xs) -> Optional[float]:
    return round(sum(xs), 2) if xs else None


def faturalanmamis_ozeti(ks) -> dict:
    """faturalanmamis_tutar: teslim alınan − faturalanan (pozitif kalan). Fatura tutarı bilinmeyen kalem girmez."""
    h, kalanlar, kalemler = Counter(), [], []
    n = 0
    for k in ks:
        if iptal_kalem(k):
            h["iptal"] += 1
            continue
        if k["delivery_status"] not in TESLIM_ALINDI:
            h["teslim_alinmadi"] += 1
            continue
        t, f = teslim_tutari(k), faturalanan_tutar(k)
        if t is None:
            h["teslim_yok"] += 1
        elif f is None:
            h["fiyatsiz_faturali" if M.fiyatsiz_faturali(k) else "fatura_durumu_yok"] += 1
        else:
            n += 1
            # Tur 47 B: faturalı kalemde fatura miktarı = gelen → kalan yok; faturasız (f = 0) kalemin teslim tutarı kalır
            if f == 0 and t > 0 and _farkli(t, 0.0):
                kalemler.append(k)
                kalanlar.append(_tl_carp(t, k))
    return {"hesaplanan": n, "kalem": len(kalemler), "kalemler": kalemler,
            "tutar_try": _topla([x for x in kalanlar if x is not None]),
            "kur_yok": sum(1 for x in kalanlar if x is None), "haric": dict(h), "toplam": len(ks)}


def mukerrer_fatura_gruplari(ks) -> dict:
    """mukerrer_fatura: (tedarikçi, fatura no anahtarı) → FARKLI sipariş sayısı ≥ 2 olan gruplar. Anahtar SAKLI sütun
    `order_items.invoice_key` (T13K; içe aktarmada `kimlik.numara_anahtari` ile yazılır) — burada hesap yok (T15A)."""
    h, gruplar = Counter(), defaultdict(list)
    for k in ks:
        if iptal_kalem(k):
            h["iptal"] += 1
            continue
        a = k["invoice_key"]
        if a is None:
            h["no_yok"] += 1
        elif k["supplier_id"] is None:
            h["tedarikci_yok"] += 1
        else:
            gruplar[(k["supplier_id"], a)].append(k)
    out = []
    for (sid, a), xs in gruplar.items():
        siparisler = sorted({(x["donem_tarihi"] or "9999", x["order_id"]) for x in xs})
        if len(siparisler) < 2:
            continue
        ilk = siparisler[0][1]
        fazla = [x for x in xs if x["order_id"] != ilk]
        # Tur 47 G: 'supheli' (birim/tutar uyumsuz) kalem TL toplamına GİRMEZ, ayrı sayılır · 'tl' sınıfında fatura
        # tutarı zaten TL (kurla ikinci kez çarpılmaz) — fatura_tutari_tl tek kural
        sup = [x for x in fazla if M.fatura_fiyat_sinifi(x) == "supheli"]
        tl = [fatura_tutari_tl(x) for x in fazla if M.fatura_fiyat_sinifi(x) != "supheli"]
        out.append({"supplier_id": sid, "anahtar": a, "fatura_no": xs[0]["invoice_no"],
                    "siparis": [o for _, o in siparisler], "kalem": len(xs), "kalemler": xs,
                    "tutar_try": _topla([x for x in tl if x is not None]),
                    "tutar_bilinmeyen": sum(1 for x in tl if x is None), "supheli": len(sup)})
    out.sort(key=lambda g: (g["tutar_try"] is None, -(g["tutar_try"] or 0), g["anahtar"]))
    return {"gruplar": out, "incelenen": sum(len(v) for v in gruplar.values()), "fatura": len(gruplar),
            "haric": dict(h), "toplam": len(ks), "supheli": sum(g["supheli"] for g in out)}


def uclu_eslesme(k, tol: Optional[float] = None, esik_pct: Optional[float] = None) -> tuple:
    """(sınıf, TL fark): 'eslesti' | 'teslim_farki' (sipariş ≠ teslim: miktar toleransı dışı) | 'fatura_farki' (fatura br
    sipariş br'den eşik dışı: (fatura br − sipariş br) × gelen) | değerlendirilmez: 'iptal', 'tutar_yok', 'teslim_yok',
    'faturasiz', 'fiyatsiz_faturali', 'fatura_yok' (fatura durumu boş). Tur 47 B: fatura tutarı = fatura br × gelen."""
    if iptal_kalem(k):
        return "iptal", None
    if k["amount_excl_tax"] is None:
        return "tutar_yok", None
    t = teslim_tutari(k)
    if t is None:
        return "teslim_yok", None
    f = M.fatura_tutari_ham(k)                       # Tur 89: ham — uyumsuz kalem aşağıda kendi sınıfıyla ayrılır
    if f is None:
        return ("fiyatsiz_faturali" if M.fiyatsiz_faturali(k) else "fatura_yok"), None
    if not (k.get("invoice_unit_price") or 0) > 0:
        return "faturasiz", None
    c = M.fatura_fiyat_sinifi(k)
    if c == "supheli":
        return "supheli", None                       # Tur 47 E: birim/tutar uyumsuz — toplama girmez
    if c == "kur_yok":
        return "fatura_kur_yok", None                # Tur 48-L: fatura PB dökümden, çapraz kur yok — toplama girmez
    if c == "kur_farki":
        return "fatura_kur_farki", None              # Tur 90-B: fatura günü kuru yok, kur farkı olabilir — toplama girmez
    if c in M.FATURA_KDV_SINIFLARI:
        return c, None                               # Tur 48-T: KDV oranı yok/tutarsız — toplama girmez
    if M.fatura_kdv_orani(k) is not None:
        f = M.fatura_br_kalem_pb(k, c) * k["received_qty"]   # Tur 48-L: KDV dahil → NET fatura br × gelen
    elif c == "tl":
        f = f / k["kur"]                             # fatura TL yazılmış → kalem para birimine (TL farkı = fbr×gelen − teslim TL)
    if c == "tl" and (fk := M.fatura_gunu_kuru(k)) is not None and k["received_qty"] is not None:
        # Tur 90-B: fatura günü kuruyla — kur farkı (sipariş br × (fk − kalem kuru) × gelen) NET fatura tutarından düşülür;
        # kalem PB'sinde (÷ kalem kuru): TL'ye çevrilince fark = (net fatura br − sipariş br × fk) × gelen
        f = (M.fatura_br_net(k) - k["unit_price"] * (fk - k["kur"])) * k["received_qty"] / k["kur"]
    esik = float(M.AYARLAR["fatura_birim_fiyat_esik_pct"][0] if esik_pct is None else esik_pct)
    if (k["unit_price"] is not None and k["unit_price"] > 0 and not M.kur_toleransi_ici(k, c)
            and birim_fiyat_farki(k, esik, M.fatura_br_kalem_pb(k, c))):
        return "fatura_farki", _tl_carp(f - t, k)
    # Tur 47 G: teslimi süren (açık — stok girişi boş ya da 'Kısmen') kalemde teslim farkı ARANMAZ (fatura_farki_kalemi
    # miktar farkıyla aynı kural: kalan hâlâ bekleniyor, eksik teslim değil)
    if not _bekleyen(k) and M.miktar_sinifi(k["quantity"], k["received_qty"], _tol_oran(tol),
                                            k["delivery_status"]) in ("fazla", "eksik"):
        return "teslim_farki", _tl_carp(t - k["amount_excl_tax"], k)
    return "eslesti", 0.0


def uclu_ozeti(ks, tol: Optional[float] = None, esik_pct: Optional[float] = None) -> dict:
    sn, farklar = Counter(), []
    for k in ks:
        s, f = uclu_eslesme(k, tol, esik_pct)
        sn[s] += 1
        if s in ("fatura_farki", "teslim_farki"):
            farklar.append(f)
    n = sn["eslesti"] + sn["fatura_farki"] + sn["teslim_farki"]
    return {"karsilastirilan": n, "eslesti": sn["eslesti"], "fatura_farki": sn["fatura_farki"],
            "teslim_farki": sn["teslim_farki"], "eslesme_pct": round(sn["eslesti"] * 100.0 / n, 2) if n else None,
            "fark_try": _topla([abs(x) for x in farklar if x is not None]),
            "kur_yok": sum(1 for x in farklar if x is None),
            "haric": {s: sn[s] for s in ("iptal", "tutar_yok", "teslim_yok", "fatura_yok", "faturasiz",
                                         "fiyatsiz_faturali", "supheli", "fatura_kur_yok", "fatura_kur_farki",
                                         "kdv_belirsiz",
                                         "kdv_tutarsiz") if sn[s]},
            "supheli": sn["supheli"], "toplam": len(ks)}


def kapanma_ozeti(ks) -> dict:
    h, gunler = Counter(), []
    oy = to = 0
    for k in ks:
        if not kapanmis_kalem(k):
            h["kapanmadi"] += 1
            continue
        g = _gun(_baslangic(k), k["closed_date"])
        if g is None:
            h["kapanis_yok"] += 1
        elif g < 0:
            h["tarih_bozuk"] += 1
        else:
            gunler.append(g)
            oy += M.onay_yok(k)
            to += M.termin_onaydan_once(k)
    return {"kapanan": len(gunler), "medyan_gun": _medyan(gunler), "en_uzun_gun": max(gunler) if gunler else None,
            "ort_gun": round(sum(gunler) / len(gunler), 1) if gunler else None, "haric": dict(h), "toplam": len(ks),
            **M.sure_dayanagi(oy, to)}


# ═══ T15D — Risk › Gecikmiş açık kalem · firma göstergeleri (Mesaj 14) ═══════════════════════════════
# Sınıflama YENİ DEĞİL: termin_sinifi (gecikmis_acik + eksik_gecikmis). Burada yalnız açık kısmın tutarı ve özet.
GECIKMIS_KALEM_SINIF = ("gecikmis_acik", "eksik_gecikmis")
TERMINLI_ACIK_SINIF = GECIKMIS_KALEM_SINIF + ("bekliyor",)
ACIK_KISIM_KURALI = ("açık tutar yalnız teslim edilmemiş kısım: kısmi teslimde (sipariş miktarı − alınan miktar) × birim "
                     "fiyat, hiç teslim edilmemişte kalem tutarı · TL'ye kalemin kendi kuruyla (harcama kuralı) · kur yok ya "
                     "da miktar/fiyat boş kalem tutara girmez (sayısı söylenir)")
GECIKMIS_KALEM_KURALI = ("gecikmiş açık kalem = termini veri tarihinden önce kalmış AÇIK kalem (" + M.TANIM_ACIK + ") · "
                         "gecikme = veri tarihi − termin · dayanak: terminli açık kalem (termini dolu açık kalem) · "
                         "termini boş kalem hesaba girmez")


def acik_kisim_tutari(k) -> Optional[float]:
    """Teslim edilmemiş kısmın tutarı (kalem para biriminde); bilinmiyorsa None (0 uydurulmaz)."""
    if k["delivery_status"] == "Kısmen":
        q, r, p = k["quantity"], k["received_qty"], k["unit_price"]
        if q is None or r is None or p is None:
            return None
        return max(q - r, 0) * p
    return k["amount_excl_tax"]


def gecikmis_kalem_ozeti(ks, ref) -> dict:
    """Risk › Gecikmiş açık kalem — TEK hesap (uç, Risk sayacı ve testler bunu çağırır).
    durum: 'kilitli' (kapsamda termini dolu kalem yok → sayı YOK, 0 değil) | 'hesaplandi'."""
    iptal = sum(1 for k in ks if iptal_kalem(k))
    termin_yok = sum(1 for k in ks if not iptal_kalem(k) and _iso(k.get("promised_date")) is None)
    if not any(_iso(k.get("promised_date")) is not None for k in ks):
        return {"durum": "kilitli", "sayi": None, "terminli_acik": None, "kalemler": [], "acik_tutar_try": None,
                "kur_yok": 0, "tutar_yok": 0, "ort_gecikme": None, "en_uzun_gecikme": None, "en_cok_geciken": None,
                "iptal_haric": iptal, "termin_yok": termin_yok, "toplam": len(ks), "reference_date": ref}
    # Tur 47 E: açık tanımı TEK — metrikler.ACIK_KALEM / termin_gecmis_sql (Python eşi _bekleyen; Süzgeç
    # `soz_teslim~termin_gecmis` ve tablo filtresi ile aynı küme). Eskiden termin_sinifi(tol=None) durum kuralıydı:
    # 'OK' + stok girişi boş kalemi atlıyor, 'Hiç' + stok girişi dolu kalemi sayıyordu.
    xs, terminli_acik = [], 0
    r = _iso(ref)
    for k in ks:
        termin = _iso(k.get("promised_date"))
        if termin is None or not _bekleyen(k):
            continue
        terminli_acik += 1
        if r is not None and termin < r:
            g = (r - termin).days
            v = acik_kisim_tutari(k)
            xs.append({**k, "gecikme_gun": g, "acik_tutar": v, "acik_tutar_try": _tl_carp(v, k)})
    xs.sort(key=lambda x: (-x["gecikme_gun"], x["acik_tutar_try"] is None, -(x["acik_tutar_try"] or 0), x["id"]))
    tl = [x["acik_tutar_try"] for x in xs if x["acik_tutar_try"] is not None]
    kur_yok = sum(1 for x in xs if x["acik_tutar"] is not None and x["kur"] is None)
    tutar_yok = sum(1 for x in xs if x["acik_tutar"] is None)
    ted = defaultdict(lambda: {"kalem": 0, "tl": []})
    for x in xs:
        if x["supplier_id"] is not None:
            t = ted[x["supplier_id"]]
            t["kalem"] += 1
            if x["acik_tutar_try"] is not None:
                t["tl"].append(x["acik_tutar_try"])
    en_cok = None
    if ted:
        sid, t = min(ted.items(), key=lambda it: (-it[1]["kalem"], -sum(it[1]["tl"]), it[0]))
        en_cok = {"supplier_id": sid, "kalem": t["kalem"], "tutar_try": _topla(t["tl"])}
    gunler = [x["gecikme_gun"] for x in xs]
    return {"durum": "hesaplandi", "sayi": len(xs), "terminli_acik": terminli_acik, "kalemler": xs,
            "acik_tutar_try": _topla(tl), "kur_yok": kur_yok, "tutar_yok": tutar_yok,
            "ort_gecikme": round(sum(gunler) / len(gunler), 1) if gunler else None,
            "en_uzun_gecikme": max(gunler) if gunler else None, "en_cok_geciken": en_cok,
            "iptal_haric": iptal, "termin_yok": termin_yok, "toplam": len(ks), "reference_date": ref}


def kapsam_kalemleri(conn, year, company_id, aralik=None):
    """Süzgeçteki (firma/yıl/alan + yetki) kalemler — _KALEM_SQL (içgörü motoruyla AYNI sütunlar). Önbellekli (T17D):
    sayfa başına 2-3 kez aynı sorgu okunuyordu; satırlar kopya döner (çağıran değiştirebilir).
    Tur 40 R2: `aralik` (bas, bit) — dönem tarih aralığı, yıl YERİNE (po_filter); önbellek anahtarında."""
    ek = () if aralik is None else (("aralik",) + tuple(aralik),)
    return onbellekli("kapsam_kalemleri", suzgec_anahtari(year, company_id, *ek),
                      lambda: _kapsam_kalemleri(conn, year, company_id, aralik), kopya=_satir_kopyasi)


def _kapsam_kalemleri(conn, year, company_id, aralik=None):
    flt, fp = po_filter(year, company_id, kalem="oi", aralik=aralik)   # Tur 37-H: kalem süzgeci yalnız eşleşen kalem
    sql = _KALEM_SQL.format(cur=M.para_birimi_sql(), ukey=M.birim_sql(), kur=M.spend_sql("1.0"),
                            tl=M.kalem_tl_sql(), flt=flt)
    return [dict(r) for r in conn.execute(sql, fp)]


def gecikmis_kalem_kapsam(conn, year, company_id) -> dict:
    """Kapsamın (firma/yıl/alan + yetki) gecikmiş açık kalem özeti — Risk ucu ve Risk sekmesi AYNI çağrı."""
    return gecikmis_kalem_ozeti(kapsam_kalemleri(conn, year, company_id), M.ref_date_firma(conn, company_id))


def gecikmis_kalem_toplami(o) -> dict:
    """Risk sayacına giren tür (analytics.risk totals.gecikmis_kalem): {durum, count, …}; kilitliyken count None."""
    return {"durum": o["durum"], "count": o["sayi"], "terminli_acik": o["terminli_acik"],
            "amount": o["acik_tutar_try"], "kural": GECIKMIS_KALEM_KURALI}


def _ad_haritasi(conn, tablo, ids) -> dict:
    ids = sorted({i for i in ids if i is not None})
    out = {}
    for i in range(0, len(ids), 900):
        part = ids[i:i + 900]
        for r in conn.execute(f"SELECT id, name FROM {tablo} WHERE id IN ({','.join('?' * len(part))})", part):
            out[r["id"]] = r["name"]
    return out


def gecikmis_satirlari(conn, xs) -> list:
    """Gecikmiş açık kalem satırları (Risk sekmesi ve telefon 'Sizi bekleyenler' AYNI biçim) — adlar yetkili görünümden."""
    ted = _ad_haritasi(conn, "suppliers", [x["supplier_id"] for x in xs])
    frm = _ad_haritasi(conn, "companies", [x["company_id"] for x in xs])
    urun = _ad_haritasi(conn, "products", [x["product_id"] for x in xs])
    return [{"item_id": x["id"], "order_id": x["order_id"], "order_no": x["order_no"],
             "supplier_id": x["supplier_id"], "supplier_name": ted.get(x["supplier_id"]),
             "company_id": x["company_id"], "company_name": frm.get(x["company_id"]),
             "product_id": x["product_id"], "product_name": urun.get(x["product_id"]),
             "promised_date": x["promised_date"], "gecikme_gun": x["gecikme_gun"],
             "delivery_status": x["delivery_status"], "quantity": x["quantity"],
             "received_qty": x["received_qty"],
             "acik_tutar_try": round(x["acik_tutar_try"], 2) if x["acik_tutar_try"] is not None else None,
             "kur_yok": x["acik_tutar"] is not None and x["kur"] is None} for x in xs]


def katalog_kilitli(key, baslik, sutun_key):
    """Kilitli kart — 'şu sütunu yükle' metni KATALOGDAN (analiz_katalogu.json sütun etiketi; tek kaynak)."""
    from app.services.capabilities import katalog_yukle
    c = next(c for c in katalog_yukle()["sutunlar"] if c["key"] == sutun_key)
    r = _kilitli(key, baslik, c["label"])
    r["action"] = f"Sipariş dökümüne '{c['label']}' sütununu ekleyip yeniden içeri aktar"
    return r


def _ton_fark(pct, esik=1.0):
    return "kotu" if pct >= esik else "iyi" if pct <= -esik else "notr"


def _kur_notu(kur):
    return "" if kur is not None else " · kur yok: TL etkisi hesaplanmadı"


def _fiyat_hazir(k, key, baslik, cov=None):
    if k["product_id"] is None:
        return _hesaplanamaz(key, baslik, "kalemin ürün kodu yok", coverage=cov)
    if not (k["unit_price"] and k["unit_price"] > 0):
        return _hesaplanamaz(key, baslik, "kalemin birim fiyatı yok", coverage=cov)
    if not k["donem_tarihi"]:
        return _hesaplanamaz(key, baslik, "siparişin dönem tarihi yok (onay ve sipariş tarihi boş)", coverage=cov)
    return None


# ═══ KALEM ════════════════════════════════════════════════════════════════════════════════════════

ONCEKI_ALIM_KURALI = ("önceki alım: aynı firmada, aynı ürün kodu + aynı para birimi + aynı ölçü birimi, dönem tarihi (sipariş tarihi, yoksa onay tarihi) KESİN "
                      "önce (aynı gün sayılmaz) olan en son TEMİZ fiyatlı alım günü (10× şüpheli/belirsiz alım — grup: ürün + para birimi "
                      "+ ölçü birimi, görünür tüm firmalar, tüm dönem — referans olmaz, atlanır; önceki temiz alım yoksa "
                      "karşılaştırılmaz); o gün birden çok alım varsa o günün MİKTAR "
                      "AĞIRLIKLI ortalama birim fiyatı (miktarsız kalem hariç; hiçbirinde miktar yoksa basit ortalama); "
                      "oran 10×'u aşarsa birim/kayıt şüphesi — karşılaştırılmaz; önceki alım başka para biriminde ya da "
                      "başka ölçü biriminde ise karşılaştırılmaz; yalnız görünür (firma yetkisi + veri yetkisi) kayıtlardan")
# İKİ ANLAM, TEK FONKSİYON (KAPI Tur 6 denetim düzeltmesi Y1): onceki_alim(V, k, donem)
SON_ALIM_ANLAMI = ("son alım · dönemden bağımsız: görünür verinin tamamındaki gerçek son alım (yıl/dönem süzgeci önceki "
                   "alımı sınırlamaz)")


def donem_anlami(donem) -> str:
    """Dönem içi anlamın metni (Fiyat ekranı, Bulgular, kalem içgörüsü) — X6: karşılaştırma seçili dönemin içinde."""
    if donem is None:
        return "önceki alım seçili dönem içinde (dönem seçili değil: verinin tamamı)"
    return f"önceki alım seçili dönem ({donem_adi(donem)}) içinde — dönem dışındaki alım referans olmaz"


def donem_adi(donem) -> str:
    """Seçili dönemin kısa adı: yıl ("2025") ya da tarih aralığı ("01.01.2025–28.02.2025", Tur 40 R2)."""
    return f"{_tarih(donem[0])}–{_tarih(donem[1])}" if isinstance(donem, tuple) else str(int(donem))


def son_alim_tonu(pct) -> Optional[str]:
    """Son alıma göre değişimin tonu — TEK KURAL (kalem içgörüsü, Fiyat ekranı, Bulgular, sipariş listesi/çekmecesi):
    |%| ≤ M.SAPMA_NOTR_PCT (sınır DAHİL) nötr; üstü kotu (pahalı), altı iyi (ucuz). Karşılaştırma 4 haneye yuvarlanmış
    yüzdeyle (102/100 − 1 ikili float'ta %2,0000000000000018 çıkar; tam %2 nötr kalmalı). pct None → None."""
    if pct is None:
        return None
    p = round(pct, 4)
    return "notr" if abs(p) <= M.SAPMA_NOTR_PCT else "kotu" if p > 0 else "iyi"


def onceki_alim(V, k, donem=None) -> dict:
    """ÖNCEKİ ALIM — TEK KAYNAK, İKİ ANLAM (parametre `donem`):
    - donem=None → GERÇEK son alım, dönemden bağımsız (sipariş kalem listesi, sipariş çekmecesi, Excel kalem dökümü;
      kalem ve sipariş içgörüsü de dönemsizdir — süzgeçsiz görünümde iki anlam aynı sayıyı verir).
    - donem=yıl → SEÇİLİ DÖNEM içindeki önceki alım (Fiyat ekranı, Bulgular; X6): önceki alım da o yılın içinde olmalı.
    Dönüş: {durum, neden, onceki, fiyat, ayni_gun, pct, ton, etki}.
    durum: hesaplandi | ilk_alim | farkli_para_birimi | farkli_birim | supheli | urun_yok | fiyat_yok | tarih_yok.
    `onceki` = referans günün TEMSİLCİ kalemi (o günün tarih + kimlik sırasıyla son kaydı — bağlantı/sipariş no için;
    farkli_*: aynı ürünün son alımı, bilgi için) ya da None. `fiyat` = referans birim fiyat: o günün MİKTAR AĞIRLIKLI
    ortalaması (_ort; tek alımda o alımın fiyatı) — O1. `ayni_gun` = referans gündeki alım sayısı.
    `pct` yalnız hesaplandi'da (yoksa None — 0 DEĞİL). `ton` = son_alim_tonu(pct).
    `etki` = İŞARETLİ TL etkisi ((birim fiyat − fiyat) × miktar × kalemin kendi kuru; miktar ya da kur yoksa None) — kalem
    içgörüsünün impact_try'ı bunun mutlak değeridir."""
    def sonuc(durum, neden, onceki=None, fiyat=None, ayni_gun=0, pct=None):
        etki = _etki(k["unit_price"] - fiyat, k["quantity"], k["kur"]) if pct is not None else None
        return {"durum": durum, "neden": neden, "onceki": onceki, "fiyat": fiyat, "ayni_gun": ayni_gun, "pct": pct,
                "ton": son_alim_tonu(pct), "etki": etki}
    if k["product_id"] is None:
        return sonuc("urun_yok", "kalemin ürün kodu yok")
    if not (k["unit_price"] and k["unit_price"] > 0):
        return sonuc("fiyat_yok", "kalemin birim fiyatı yok")
    if not k["donem_tarihi"]:
        return sonuc("tarih_yok", "siparişin dönem tarihi yok (onay ve sipariş tarihi boş)")
    yer = "bu firmada" if donem is None else f"seçili dönemde ({donem_adi(donem)}) bu firmada"
    gun = V.son_onceki_gun(k, donem=donem)
    if not gun:
        sp = V.son_onceki_gun(k, donem=donem, supheli_dahil=True)
        if sp:      # aynı anahtarda önceki alım var ama hepsi 10× şüpheli/belirsiz (KAPI Tur 7): referans OLMAZ
            p = sp[-1]
            return sonuc("supheli", f"{yer} önceki temiz alım yok — önceki alımlar 10× şüpheli/belirsiz "
                         "(referans olmaz)", p, p["unit_price"], len(sp))
        g = V.son_onceki_gun(k, urun_geneli=True, donem=donem)
        if not g:
            return sonuc("ilk_alim", f"{yer} bu ürünün (aynı para birimi) önceki alımı yok — ilk alım")
        g = g[-1]
        if g["cur"] != k["cur"]:
            return sonuc("farkli_para_birimi", f"{yer} bu ürünün önceki alımı başka para biriminde ({g['cur']}) — "
                         "para birimleri karşılaştırılmaz", g, g["unit_price"], 1)
        return sonuc("farkli_birim", f"{yer} bu ürünün önceki alımı başka ölçü biriminde "
                     f"({g['ukey'] or 'birim yok'}) — karşılaştırılmaz · farklı birim", g, g["unit_price"], 1)
    p = gun[-1]
    fiyat = p["unit_price"] if len(gun) == 1 else _ort(gun)[0]
    if _supheli(k["unit_price"], fiyat):
        return sonuc("supheli", f"birim/kayıt şüphesi: önceki alıma oran "
                     f"{M.tr_sayi(k['unit_price'] / fiyat, 1)}× — farka katılmaz", p, fiyat, len(gun))
    return sonuc("hesaplandi", None, p, fiyat, len(gun), (k["unit_price"] / fiyat - 1) * 100)


def ayni_gun_notu(o) -> str:
    """Referans günde birden çok alım varsa dayanak notu (O1); yoksa boş."""
    n = o.get("ayni_gun") or 0
    return f" · o günün {n} alımının miktar ağırlıklı ortalaması" if n > 1 else ""


def onceki_alim_haritasi(conn, donem=None) -> dict:
    """Görünür kapsamın kalemleri için onceki_alim (kalem id → sonuç); önbellekli (anahtar: veri sürümü + firma yetkisi +
    sütun kuralı — _onbellekten — + dönem). donem=None: TÜM kalemler, gerçek son alım (liste sıralaması, X3, sayfadan
    bağımsız buna dayanır). donem=yıl: yalnız o yılın kalemleri, önceki alım da o yılın içinde (Fiyat ekranı)."""
    V = _veri(conn)
    if donem is None:
        return _onbellekten("onceki_alim", None, lambda: {k["id"]: onceki_alim(V, k) for k in V.kalemler})
    bas, son = donem_siniri(donem)
    anahtar = ("aralik",) + tuple(donem) if isinstance(donem, tuple) else ("donem", int(donem))     # Tur 40 R2
    return _onbellekten("onceki_alim", anahtar, lambda: {
        k["id"]: onceki_alim(V, k, donem=donem) for k in V.kalemler
        if k["donem_tarihi"] and bas <= k["donem_tarihi"] < son})


def onceki_alim_pahali_toplami(harita: dict, kalemler) -> dict:
    """'Önceki alıma göre pahalı' toplamı — Fiyat ekranı ve Bulgular AYNI fonksiyon (D1: TEK YUVARLAMA NOKTASI — kalem
    etkileri HAM toplanır, toplam bir kez 2 haneye yuvarlanır; kalem başına yuvarlanmış değer toplanmaz).
    karşılaştırılan = hesaplandi + şüpheli (şüpheli ayrıca `suphe_disi`); pahalı = ton kotu.
    Değişmez (DENETIM-15H #4): kalem = hesaplanan + kur_yok + miktar_yok + iptal (etkisi hesaplanamayan iptal kalem
    kur yok sayılmaz ama kaybolmaz — kendi sayacında)."""
    n, pahali, etki, kursuz, miktarsiz, suphe, hesap, iptal = 0, 0, 0.0, 0, 0, 0, 0, 0
    for x in kalemler:
        o = harita.get(x["id"])
        if o is None or o["durum"] not in ("hesaplandi", "supheli"):
            continue
        n += 1
        if o["durum"] == "supheli":
            suphe += 1
            continue
        if o["ton"] != "kotu":
            continue
        pahali += 1
        if o["etki"] is None:
            if x["kur"] is None and x.get("line_status") == M.IPTAL_DEGERI:
                iptal += 1                    # Tur 15H: iptal + kursuz — kur yok sayılmaz, ayrı sayılır
            else:
                kursuz += M.kur_yok_kalem(x)  # Tur 15B: iptal kalem kur yok sayılmaz (rate_missing_sql eşi)
                miktarsiz += x["kur"] is not None
        else:
            etki += o["etki"]
            hesap += 1
    return {"kalem": pahali, "karsilastirilan": n, "etki_try": round(etki, 2) if hesap else None,
            "kur_yok": kursuz, "miktar_yok": miktarsiz, "iptal": iptal, "suphe_disi": suphe}


def _k_onceki(V, k, donem=None):
    key, bas = "onceki_alim", "Önceki alıma göre fiyat"
    cov = V.kapsama(key)
    o = onceki_alim(V, k, donem=donem)
    if o["durum"] == "supheli":
        return _hesaplanamaz(key, bas, o["neden"], coverage=cov, records=o["ayni_gun"])
    if o["durum"] != "hesaplandi":
        return _hesaplanamaz(key, bas, o["neden"], coverage=cov)
    p, pct, ref = o["onceki"], o["pct"], o["fiyat"]
    fark = k["unit_price"] - ref
    ton = o["ton"]
    cur = k["cur"]
    if ton == "notr":
        c = f"Önceki alımla aynı düzeyde: {_fiyat(ref)} → {_fiyat(k['unit_price'])} {cur}."
    else:
        c = (f"Önceki alıma göre {_yuzde(pct, False)} {'pahalı' if pct > 0 else 'ucuz'}: "
             f"{_fiyat(ref)} → {_fiyat(k['unit_price'])} {cur}.")
    tedarikci = "aynı tedarikçi" if p["supplier_id"] == k["supplier_id"] else "başka tedarikçi"
    return _satir(key, ton, c, value=pct, unit="%", ratio=k["unit_price"] / ref,
                  etiket="fazla ödeme" if fark > 0 else "düşük ödeme",
                  impact=o["etki"], records=o["ayni_gun"], coverage=cov,
                  basis=(f"fark {_fiyat(abs(fark))} {cur} × miktar {M.tr_sayi(k['quantity'] or 0, 2)} × "
                         f"kalemin kendi kuru · önceki alım {_tarih(p['donem_tarihi'])}, {tedarikci} · aynı firma"
                         f"{ayni_gun_notu(o)} · {donem_anlami(donem)}{_kur_notu(k['kur'])}"),
                  action={"ekran": "kalem", "id": p["id"]}, onceki_kalem_id=p["id"],
                  onceki_fiyat=ref, onceki_tarih=p["donem_tarihi"], ayni_gun_alim=o["ayni_gun"])


def _k_son_ort(V, k):
    key, bas = "son_ort", "Son 3 / son 5 alım ortalamasına sapma"
    cov = V.kapsama(key)
    h = _fiyat_hazir(k, key, bas, cov)
    if h:
        return h
    onc_tum = V.onceki(k)
    onc = [x for x in onc_tum if not _supheli(k["unit_price"], x["unit_price"])]
    dis = len(onc_tum) - len(onc)
    dis_not = f"; {dis} önceki alım birim/kayıt şüphesiyle (10×) dışarıda" if dis else ""
    if len(onc) < 3:
        return _hesaplanamaz(key, bas, f"bu firmada karşılaştırılabilir önceki alım sayısı {len(onc)} (en az 3 "
                             f"gerekir){dis_not}", coverage=cov, records=len(onc))
    ort3 = sum(x["unit_price"] for x in onc[-3:]) / 3
    ort5 = sum(x["unit_price"] for x in onc[-5:]) / 5 if len(onc) >= 5 else None
    if _supheli(k["unit_price"], ort3):
        return _hesaplanamaz(key, bas, f"birim/kayıt şüphesi: son 3 ortalamasına oran "
                             f"{M.tr_sayi(k['unit_price'] / ort3, 1)}× — farka katılmaz", coverage=cov, records=3)
    pct3 = (k["unit_price"] / ort3 - 1) * 100
    ek = f" (son 5: {_fiyat(ort5)})" if ort5 else " (son 5 için yeterli alım yok)"
    fark = k["unit_price"] - ort3
    yon = "üstünde" if pct3 > 0 else "altında"
    cumle = (f"Son 3 alımın ortalaması {_fiyat(ort3)} {k['cur']}{ek}; bu kalem ortalamanın {_yuzde(pct3, False)} {yon}."
             if pct3 else f"Son 3 alımın ortalaması {_fiyat(ort3)} {k['cur']}{ek}; bu kalem ortalama düzeyinde.")
    return _satir(key, _ton_fark(pct3, 5.0), cumle,
                  etiket="fazla ödeme (son 3 ort.)" if fark > 0 else "düşük ödeme (son 3 ort.)",
                  value=pct3, unit="%", ratio=k["unit_price"] / ort3, impact=_etki(fark, k["quantity"], k["kur"]),
                  records=min(len(onc), 5), coverage=cov,
                  basis=(f"aynı firmada karşılaştırılabilir önceki {len(onc)} alımın son 3/5'inin basit ortalaması"
                         f"{dis_not.replace(';', ' ·')}{_kur_notu(k['kur'])}"),
                  son3_ort=ort3, son5_ort=ort5, dislanan=dis)


def _son_fiyatlar(ks, alan):
    """alan (supplier_id / company_id) başına en son fiyatlı kalem. İptal kalem son fiyat olmaz (Tur 79)."""
    out = {}
    for x in ks:                     # ks tarih sırasında
        if x[alan] is not None and not iptal_kalem(x):
            out[x[alan]] = x
    return out


def _k_en_ucuz(V, k):
    key, bas = "en_ucuz_tedarikci", "Aynı üründe en ucuz tedarikçi"
    cov = V.kapsama(key)
    h = _fiyat_hazir(k, key, bas, cov)
    if h:
        return h
    son = _son_fiyatlar(V.fiyat.get(V.anahtar(k), []), "supplier_id")
    son.pop(k["supplier_id"], None)
    if not son:
        return _hesaplanamaz(key, bas, "dönemde bu ürün (aynı para birimi) yalnız bu tedarikçiden alındı",
                             coverage=cov)
    gecerli = {s: x for s, x in son.items() if not _supheli(k["unit_price"], x["unit_price"])}
    olcek = len(son) - len(gecerli)
    if not gecerli:
        return _hesaplanamaz(key, bas, f"birim/kayıt şüphesi: diğer {len(son)} tedarikçinin fiyatı 10×'tan farklı",
                             coverage=cov, records=len(son))
    sid, x = min(gecerli.items(), key=lambda t: (t[1]["unit_price"], t[0]))
    basis = (f"her tedarikçinin dönemdeki son fiyatı · dönemde {len(gecerli) + 1} tedarikçiden alındı"
             + (f" · {olcek} tedarikçi birim şüphesiyle dışarıda" if olcek else "") + _kur_notu(k["kur"]))
    if x["unit_price"] >= k["unit_price"]:
        return _satir(key, "iyi", f"En ucuz fiyattan alındı: diğer {len(gecerli)} tedarikçinin son fiyatı "
                      f"{_fiyat(x['unit_price'])} {k['cur']} ya da üstü.", value=0.0, unit="%",
                      ratio=k["unit_price"] / x["unit_price"], records=len(gecerli) + 1, coverage=cov, basis=basis)
    fark = k["unit_price"] - x["unit_price"]
    pahali = (k["unit_price"] / x["unit_price"] - 1) * 100
    return _satir(key, "dikkat", f"Aynı üründe en ucuz tedarikçi {V.ad('suppliers', sid)}, {_fiyat(x['unit_price'])} "
                  f"{k['cur']}; bu kalem {_yuzde(pahali, False)} pahalı.", etiket="fırsat",
                  value=pahali, unit="%", ratio=k["unit_price"] / x["unit_price"],
                  impact=_etki(fark, k["quantity"], k["kur"]), records=len(gecerli) + 1, coverage=cov, basis=basis,
                  action={"ekran": "tedarikci", "id": sid}, tedarikci_id=sid, en_ucuz_fiyat=x["unit_price"],
                  en_ucuz_tarih=x["donem_tarihi"])


def _k_grup(V, k):
    key, bas = "grup_firmasi", "Grubun başka firmasının son fiyatı"
    cov = V.kapsama(key)
    h = _fiyat_hazir(k, key, bas, cov)
    if h:
        return h
    son = _son_fiyatlar(V.fiyat.get(V.anahtar(k), []), "company_id")
    son.pop(k["company_id"], None)
    if not son:
        return _hesaplanamaz(key, bas, "görebildiğiniz başka firma bu ürünü (aynı kod, aynı para birimi) almadı; "
                             "yalnız aynı kod karşılaştırılır", coverage=cov)
    gecerli = {c: x for c, x in son.items() if not _supheli(k["unit_price"], x["unit_price"])}
    if not gecerli:
        return _hesaplanamaz(key, bas, "birim/kayıt şüphesi: diğer firmaların fiyatı 10×'tan farklı",
                             coverage=cov, records=len(son))
    cid, x = min(gecerli.items(), key=lambda t: (t[1]["unit_price"], t[0]))
    basis = (f"{V.ad('companies', cid)} son alımı {_tarih(x['donem_tarihi'])} · "
             f"{M.tr_sayi(x['quantity'] or 0, 2)} miktar · görebildiğiniz {len(gecerli)} başka firma"
             f"{_kur_notu(k['kur'])}")
    if x["unit_price"] >= k["unit_price"]:
        return _satir(key, "iyi", f"Grubun diğer {len(gecerli)} firmasının son fiyatından pahalı değil "
                      f"(en düşük {_fiyat(x['unit_price'])} {k['cur']}).", value=0.0, unit="%",
                      ratio=k["unit_price"] / x["unit_price"], records=len(gecerli), coverage=cov, basis=basis)
    fark = k["unit_price"] - x["unit_price"]
    pct = (k["unit_price"] / x["unit_price"] - 1) * 100
    return _satir(key, "dikkat", f"{V.ad('companies', cid)} aynı ürünü {_fiyat(x['unit_price'])} {k['cur']} "
                  f"fiyatla aldı; bu kalem {_yuzde(pct, False)} pahalı.", value=pct, unit="%", etiket="grup farkı",
                  ratio=k["unit_price"] / x["unit_price"], impact=_etki(fark, k["quantity"], k["kur"]),
                  records=len(gecerli), coverage=cov, basis=basis, action={"ekran": "firma", "id": cid},
                  firma_id=cid, firma_fiyat=x["unit_price"])


def _evrak_disi_satiri(conn, key, bas, order_id):
    """Tur 45-E: sipariş teklif analizi kapsamı dışındaki evrak tipindeyse 'veri yok — … (Ayarlar)' satırı; değilse None."""
    from app.services.analytics import tasarruf as T
    evrak = T.teklif_evrak_tipleri(conn)
    if not evrak:
        return None
    r = conn.execute("SELECT order_type FROM purchase_orders WHERE id = ?", (order_id,)).fetchone()
    if r is None or T.teklif_evrak_icinde(evrak, r[0]):
        return None
    return _hesaplanamaz(key, bas, T.teklif_evrak_veri_yok(evrak), records=0,
                         basis=f"{T.teklif_evrak_kurali(evrak)} · bu siparişin evrak tipi: {r[0] or '(boş)'}")


def _k_teklif(TQ, k, conn):
    key, bas = "teklif", "Kazanan / en ucuz teklif"
    if (kd := _kapsam_disi(key, bas)) is not None:
        return kd
    if (ed := _evrak_disi_satiri(conn, key, bas, k["order_id"])) is not None:
        return ed
    neden, d = TQ.degerlendir(k)
    if neden:
        return _hesaplanamaz(key, bas, TEKLIF_NEDENLERI[neden])
    t = _teklif_ozeti(k, d, TQ.kazanan(conn, k, d))      # Tur 43 T1: kazanan tasarruf bulucu ile aynı kuraldan
    en, rakip = t["en"], t["rakip"]
    pes = d.get("pes_pese")       # Tur 81: Not ile aynı anlam; sayı da Not'un (süzgeçten sonra kalan tedarikçi)
    onek = f"{OD.pes_pese_metni(pes)}, tasarrufa girer. " if pes else ""
    adet = pes["teklif"] if pes else t["n"]
    basis = (f"{t['n']} teklif, {t['tedarikci']} tedarikçi · bağ: {teklif_bagi_metni(d)} · "
             f"en ucuz {_fiyat(en['price'])} {k['cur']} ({_tarih(en['quote_date'])}) · "
             + (f"rakiplerin en ucuzu {_fiyat(rakip['price'])} {k['cur']} · " if rakip else "rakip teklif yok · ")
             + f"ortalama {_fiyat(t['ort'])} · aynı firma, aynı para birimi"
             + (f" · {d['olcek']} teklif birim şüphesiyle dışarıda" if d["olcek"] else "") + _kur_notu(k["kur"]))
    # Tur 81-B: kıyas RAKİPLERE göre (tasarruf bulucu ile aynı); rakip yoksa kıyas yok, "en ucuzdan alındı" denmez
    if rakip is None:
        return _hesaplanamaz(key, bas, "karşılaştırılabilir rakip teklifi yok (yalnız seçilen tedarikçinin teklifleri)",
                             records=t["n"], basis=basis)
    pct = (k["unit_price"] / rakip["price"] - 1) * 100
    ek = dict(en_ucuz_teklif_id=en["id"], en_ucuz_fiyat=en["price"], rakip_en_ucuz=rakip["price"],
              rakip_en_ucuz_teklif_id=rakip["id"], teklif_ortalama=t["ort"], secilen_sira=t["sira"],
              kazanan_eslesme=t["kazanan_eslesme"], bag=d["yol"])
    if t["fark"] <= 0:
        c = (f"{adet} teklif içinde en ucuz fiyattan alındı." if k["unit_price"] <= en["price"] else
             f"Rakiplerin en ucuzundan ({_fiyat(rakip['price'])} {k['cur']}) pahalıya alınmadı; "
             "kazananın kendi teklifleri farklı fiyatlı.")
        return _satir(key, "iyi", onek + c, value=pct, unit="%",
                      ratio=k["unit_price"] / rakip["price"], records=t["n"], basis=basis,
                      action={"ekran": "teklifler", "id": k["id"]}, **ek)
    if t["sira"] == 1:
        return _satir(key, "dikkat", f"{onek}Seçilen tedarikçinin en iyi teklifi rakiplerden ucuz; ödenen fiyat rakiplerin en "
                      f"ucuzunun {_yuzde(pct, False)} üstünde.",
                      value=pct, unit="%", ratio=k["unit_price"] / rakip["price"], impact=t["etki"],
                      etiket="rakip en ucuza göre", records=t["n"], basis=basis,
                      action={"ekran": "teklifler", "id": k["id"]}, **ek)
    if t["sira"]:
        c = (f"Kazanan teklif en ucuz değildi: {t['tedarikci']} tedarikçinin teklifinden {t['sira']}. sıra seçildi "
             f"(rakip en ucuza göre {_yuzde(pct)}).")
    else:
        c = f"Seçilen tedarikçinin teklifi kayıtta yok; alım rakip en ucuz tekliften {_yuzde(pct)}."
    return _satir(key, "dikkat", onek + c, value=pct, unit="%", ratio=k["unit_price"] / rakip["price"], impact=t["etki"],
                  etiket="rakip en ucuza göre",
                  records=t["n"], basis=basis, action={"ekran": "teklifler", "id": k["id"]}, **ek)


def _k_anomali(V, k):
    key, bas = "anomali", "Ürün medyanına göre fiyat"
    cov = V.kapsama(key)
    h = _fiyat_hazir(k, key, bas, cov)
    if h:
        return h
    # Tur 79: iptal kalem referans olmaz: alım eşiği, görünen medyan ve kayıt sayısı gerçek alımdan
    ks = [x for x in V.fiyat.get(V.anahtar(k), []) if not iptal_kalem(x)]
    if len(ks) < 3:
        return _hesaplanamaz(key, bas, f"bu ürünün (aynı para birimi) alım sayısı {len(ks)} (en az 3 gerekir)",
                             coverage=cov, records=len(ks))
    sinif, sinif_med = kalem_siniflamasi(ks)
    temiz = [x for x, s in zip(ks, sinif) if s == "temiz"]
    dis = len(ks) - len(temiz)
    med = _medyan([x["unit_price"] for x in temiz])
    oran = k["unit_price"] / med
    # kalemin kendi sınıfı (grupta aynı nesne; grupta değilse grubuna eklenerek) — ≥3 alım: belirsiz olamaz
    ks_sinif = next((s for x, s in zip(ks, sinif) if x is k), None)
    if ks_sinif is None:
        ek_sinif, sinif_med = kalem_siniflamasi(ks + [k])
        ks_sinif = ek_sinif[-1]
    if ks_sinif != "temiz":
        # gösterilen oran SINIFLAMADA kullanılan medyana göre (g5 B4 içgörü ikizi; temiz medyan oranı 10×'un altında
        # görünüp "şüphe" diyebiliyordu)
        oran_s = k["unit_price"] / sinif_med if sinif_med else None
        return _hesaplanamaz(key, bas, "birim/kayıt şüphesi: " + (f"medyana oran {M.tr_sayi(oran_s, 1)}×"
                             if oran_s is not None else "gerçek alımların medyanına 10× dışında" if (k["unit_price"] or 0) > 0
                             else "fiyat 0 ya da boş"), coverage=cov, records=len(ks))
    basis = (f"kural: medyanın 1/3'ü ile 3 katı arası olağan · medyan {_fiyat(med)} {k['cur']} · {len(temiz)} alım"
             + (f" · {dis} alım 10× şüphesiyle medyan dışında" if dis else ""))
    if oran >= ANOMALI_KAT or oran <= 1 / ANOMALI_KAT:
        return _satir(key, "dikkat", f"Fiyat ürün medyanının {M.tr_sayi(oran, 1)} katı: olağan aralığın dışında.",
                      value=oran, unit="×", ratio=oran, records=len(ks), coverage=cov, basis=basis, medyan=med)
    return _satir(key, "iyi", "Fiyat olağan aralıkta.", value=oran, unit="×", ratio=oran, records=len(ks),
                  coverage=cov, basis=basis, medyan=med)


def _k_teslim(V, k):
    key, bas = "teslim_suresi", "Teslim süresi, tedarikçinin kendi medyanına göre"
    cov = V.kapsama(key)
    lead = _gun(_baslangic(k), k["stock_entry_date"])
    if lead_negatif(lead):      # Tur 35-B: tutarsız tarih ayrı söylenir (filters.TUTARSIZ_TARIH_KURALI)
        return _hesaplanamaz(key, bas, "tutarsız tarih: stok girişi onaydan (onay yoksa sipariş tarihinden) önce "
                                       "(negatif süre)", coverage=cov)
    if not lead_ok(lead):
        return _hesaplanamaz(key, bas, "stok giriş tarihi yok ya da süre 0–365 gün dışında", coverage=cov)
    if k["supplier_id"] is None:
        return _hesaplanamaz(key, bas, "siparişin tedarikçisi yok", coverage=cov)
    sup_ks = [x for x in V.kalemler if x["supplier_id"] == k["supplier_id"]]
    leads = [_gun(_baslangic(x), x["stock_entry_date"]) for x in sup_ks]
    tutarsiz = sum(1 for x in leads if lead_negatif(x))
    gecerli_ks = [x for x, d in zip(sup_ks, leads) if lead_ok(d)]
    leads = [x for x in leads if lead_ok(x)]
    if len(leads) < MIN_TESLIM_KALEM:
        return _hesaplanamaz(key, bas, f"tedarikçinin geçerli teslim sayısı {len(leads)} (en az {MIN_TESLIM_KALEM})",
                             coverage=cov, records=len(leads))
    med = _medyan(leads)
    fark = lead - med
    ton = "kotu" if lead >= 2 * med and fark >= 1 else "bilgi" if fark > 0 else "iyi"
    return _satir(key, ton, f"Teslim süresi {lead} gün; bu tedarikçinin kendi medyanı {_gun_str(med)} gün.",
                  value=fark, unit="gün", ratio=(lead / med) if med else None, records=len(leads), coverage=cov,
                  basis=(f"onay (yoksa sipariş tarihi) → stok girişi · {V.ad('suppliers', k['supplier_id'])} · "
                         f"{len(leads)} teslim (0–365 gün geçerli)"
                         + (f" · tutarsız tarih {tutarsiz} (hariç)" if tutarsiz else "")
                         + " · 2 katını aşarsa kötü"
                         + (" · bu kalemde onay tarihi yok — sipariş tarihi kullanıldı" if M.onay_yok(k) else "")
                         + (" · bu kalemde termin onaydan önce" if M.termin_onaydan_once(k) else "")
                         + _uyari_eki(gecerli_ks)),
                  medyan_gun=med, teslim_gun=lead, tutarsiz_tarih=tutarsiz)


def _kalem_tutar_notu(k):
    if k["tl"] is not None:
        return ""
    return "; tutar hesaplanamadı (kur yok)" if k["kur"] is None else "; tutar hesaplanamadı (tutar boş)"


def _k_teslim_fatura(conn, k, ref):
    key, bas = "teslim_fatura", "Teslim / fatura tutarlılığı"
    ds, inv = k["delivery_status"], k["invoice_status"]
    if not _durum_bilinen(k):
        return _hesaplanamaz(key, bas, "teslim durumu boş")
    if ds == "Hiç" and inv in ("OK", "Kısmen") and not iptal_kalem(k):      # IPTAL_DISI (faturalı teslimsiz paneliyle aynı)
        return _satir(key, "kotu", f"Teslim yok ama fatura var (fatura durumu '{inv}'){_kalem_tutar_notu(k)}.",
                      impact=k["tl"],
                      etiket="teslimsiz faturalı",
                      value=k["tl"], unit="TL", records=1,
                      basis="teslim durumu 'Hiç', fatura durumu 'OK'/'Kısmen', iptal kalem hariç · TL etkisi = kalem tutarı (kur çevrimli)")
    if _faturasiz(k):
        esik = M.ayar(conn, "analiz_gec_fatura_esik_gun")
        yas = _gun(k["stock_entry_date"], ref) if k["stock_entry_date"] and ref else None
        c = "Teslim alındı, faturası gelmemiş" + (f" ({yas} gündür)" if yas is not None else "") + _kalem_tutar_notu(k) + "."
        return _satir(key, "kotu" if yas is not None and yas > esik else "bilgi", c, impact=k["tl"],
                      etiket="faturası gelmemiş",
                      value=yas, unit="gün" if yas is not None else None, records=1,
                      basis=(f"{M.TANIM_FATURASIZ} · yaş: stok girişinden veri tarihine ({_tarih(ref)}) · "
                             f"geç fatura eşiği (Ayarlar) {esik} gün · TL etkisi = kalem tutarı"))
    if _bekleyen(k):
        esik = M.ayar(conn, "analiz_gecikme_esik_gun")
        yas = _gun(k["donem_tarihi"], ref) if ref else None
        return _satir(key, "kotu" if yas is not None and yas > esik else "bilgi",
                      f"Teslim bekleniyor (durum '{ds or 'boş'}')"
                      + (f"; sipariş tarihinden bu yana {yas} gün" if yas is not None else "")
                      + _kalem_tutar_notu(k) + ".",
                      impact=k["tl"], etiket="açık tutar", value=yas, unit="gün" if yas is not None else None, records=1,
                      basis=(f"{M.TANIM_ACIK} · yaş: dönem tarihi (sipariş tarihi, yoksa onay tarihi) → veri tarihi "
                             f"({_tarih(ref)}) · "
                             f"gecikme eşiği (Ayarlar) {esik} gün · TL etkisi = kalem tutarı (kısmi teslimde tamamı)"))
    if ds == "OK" and k["received_qty"] is not None and k["quantity"] is not None and k["received_qty"] > k["quantity"]:
        return _satir(key, "bilgi", f"Teslim 'OK' ama alınan miktar siparişten fazla "
                      f"({M.tr_sayi(k['received_qty'], 2)} > {M.tr_sayi(k['quantity'], 2)}).",
                      value=k["received_qty"] - k["quantity"], unit="fazla alınan miktar", records=1,
                      basis="durum 'OK' iken alınan > sipariş miktarı ('Fazla' durumu kullanılmamış) · "
                            "değer = alınan − sipariş miktarı")
    return _satir(key, "iyi", "Teslim ve fatura durumu tutarlı.", value=0, unit="tutarsızlık", records=1,
                  basis=f"teslim '{ds}', fatura '{inv}' · teslimsiz fatura, faturasız teslim, açık teslim ve fazla "
                        f"teslim kontrollerinin hiçbiri tutmadı — gerçek sıfır")


# ─── T13D kartları (mevcut içgörü kartı biçimi — yeni görünüm yok) ─────────────────────────────────

def _k_termin(V, k, ref, tol: Optional[float] = None):
    key, bas = "kalem_gecikme", "Gecikme günü (söz verilen tarihe göre)"
    if not V.dolu["promised_date"]:
        return katalog_kilitli(key, bas, "soz_teslim_tarihi")
    s, g = termin_sinifi(k, ref, tol)
    neden = {"iptal": "kalem iptal edilmiş — gecikme hesaplanmaz", "termin_yok": "bu kalemde söz verilen teslim tarihi boş",
             "durum_yok": "kalemin teslim durumu boş", "tarih_yok": "teslim alınmış ama stok giriş tarihi boş",
             "kapandi_tarihsiz": "kalem kısmi teslimle kapanmış, stok giriş tarihi boş",
             "miktar_yok": "sipariş miktarı boş ya da ≤0 — tamlık sınıflanmaz"}
    if s in neden:
        return _hesaplanamaz(key, bas, neden[s], records=1, basis=TERMIN_KURALI)
    t = _tarih(k["promised_date"])
    if s == "bekliyor":
        kalan = _gun(ref, k["promised_date"])
        return _satir(key, "bilgi", f"Termin {t}; henüz gelmedi" + (f" ({kalan} gün var)." if kalan is not None else "."),
                      value=kalan, unit="gün kaldı", records=1, basis=f"veri tarihi {_tarih(ref)} · {TERMIN_KURALI}")
    if s == "kapandi_eksik":
        return _satir(key, "dikkat", f"Kısmi teslimle kapandı: termin {t}, stok girişi {_tarih(k['stock_entry_date'])} "
                      "(zamanında ama eksik).", value=0, unit="gün gecikme", records=1, basis=TERMIN_KURALI, sinif=s)
    if s == "zamaninda_tam":
        return _satir(key, "iyi", f"Zamanında teslim: termin {t}, stok girişi {_tarih(k['stock_entry_date'])}.",
                      value=0, unit="gün gecikme", records=1, basis=TERMIN_KURALI, erken_gun=g)
    if s == "zamaninda_sapma":
        return _satir(key, "dikkat", f"Zamanında ama miktar toleransı dışında teslim: termin {t}, stok girişi "
                      f"{_tarih(k['stock_entry_date'])}.", value=0, unit="gün gecikme", records=1, basis=TERMIN_KURALI,
                      sinif=s, erken_gun=g)
    c = {"gec_tam": f"{g} gün geç teslim: termin {t}, stok girişi {_tarih(k['stock_entry_date'])}.",
         "gec_sapma": f"{g} gün geç ve miktar toleransı dışında teslim: termin {t}, stok girişi "
                      f"{_tarih(k['stock_entry_date'])}.",
         "gecikmis_acik": f"Termin {t}; {g} gündür gecikmiş, teslim edilmedi.",
         "eksik_gecikmis": f"Termin {t}; kısmi teslim zamanında, kalanı {g} gündür gecikmiş.",
         "kapandi_eksik_gec": f"{g} gün geç, kısmi teslimle kapandı: termin {t}, stok girişi {_tarih(k['stock_entry_date'])}."}[s]
    return _satir(key, "kotu", c, value=g, unit="gün gecikme", records=1,
                  basis=f"veri tarihi {_tarih(ref)} · {TERMIN_KURALI}", sinif=s)


def _k_uclu(V, k, tol: Optional[float] = None, esik_pct: Optional[float] = None):
    key, bas = "uclu_eslesme_tutar", "Tutar düzeyinde 3'lü eşleşme (sipariş–teslim–fatura)"
    if not V.dolu["invoice_unit_price"]:        # Tur 47 B: fatura tutarı = fatura br × gelen (invoice_amount %0)
        return katalog_kilitli(key, bas, "fatura_tutari_no")
    s, f = uclu_eslesme(k, tol, esik_pct)
    neden = {"iptal": "kalem iptal edilmiş", "tutar_yok": "kalem tutarı boş",
             "teslim_yok": "teslim alınan tutar bilinmiyor (teslim yok ya da alınan miktar boş)",
             "fatura_yok": "fatura durumu boş", "faturasiz": "kalem faturasız (fatura birim fiyatı 0, durum Hiç)",
             "fiyatsiz_faturali": "fatura durumu Kısmen/OK ama fatura birim fiyatı 0 — fiyatsız faturalı",
             "supheli": f"birim/tutar uyumsuz — {M.fatura_uyumsuz_nedeni(k) or ''} — toplama girmez",
             "fatura_kur_yok": "fatura para birimi dökümden ama kalemle çapraz kur yok — toplama girmez",
             "fatura_kur_farki": f"{M.kur_farki_metni(k) or M.KUR_FARKI_ADI} — toplama girmez",
             "kdv_belirsiz": "fatura KDV dahil ama KDV oranı dökümde yok — fark doğrulanamaz, toplama girmez",
             "kdv_tutarsiz": "fatura KDV dahil ama dökümdeki KDV oranı %20/%10/%1'e uymuyor — fark doğrulanamaz"}
    if s in neden:
        return _hesaplanamaz(key, bas, neden[s], records=1, basis=UCLU_KURALI)
    pb, fpb = k["cur"], fatura_para_birimi(k)          # Tur 47 G: 'tl' sınıfında fatura TL etiketiyle
    ucu = (f"sipariş {_fiyat(k['amount_excl_tax'])} · teslim {_fiyat(teslim_tutari(k))}"
           + (f" {pb}" if fpb != pb else "") + f" · fatura {_fiyat(M.fatura_tutari(k))} {fpb}")
    if s == "eslesti":
        return _satir(key, "iyi", f"Üç tutar eşleşiyor: {ucu}.", value=0, unit="TL fark", records=1, basis=UCLU_KURALI)
    ne = "fatura teslim tutarından farklı" if s == "fatura_farki" else "teslim sipariş tutarından farklı"
    return _satir(key, "kotu" if s == "fatura_farki" else "dikkat", f"Eşleşmiyor — {ne}: {ucu}.",
                  value=f, unit="TL fark", impact=f, etiket="tutar farkı", records=1,
                  basis=UCLU_KURALI + ("" if f is not None else " · kur yok — TL farkı hesaplanmadı"), sinif=s)


def _s_fatura(V, ks, tol: Optional[float] = None, esik_pct: Optional[float] = None, tol_metni: str = ""):
    """Sipariş çekmecesi: fatura–sipariş farkı ve faturalanmamış tutar (iki ayrı kart, toplanmaz). Tur 47 B: fatura
    tutarı = fatura br × gelen — kilit fatura birim fiyatı sütununa bakar (invoice_amount Canias'ta yok)."""
    if not V.dolu["invoice_unit_price"]:
        return [katalog_kilitli("fatura_siparis_farki", "Fatura – sipariş tutar farkı", "fatura_tutari_no"),
                katalog_kilitli("faturalanmamis_tutar", "Faturalanmamış tutar", "fatura_tutari_no")]
    out = []
    o = fatura_farki_ozeti(ks, esik_pct, tol)
    key, bas = "fatura_siparis_farki", "Fatura – sipariş tutar farkı"
    hn = _haric_notu(o["haric"], o.get("satir_toplami", 0))
    if not o["karsilastirilan"]:
        out.append(_hesaplanamaz(key, bas, "karşılaştırılabilir kalem yok" + (f" ({hn})" if hn else ""),
                                 records=0, basis=FATURA_FARKI_KURALI))
    elif not o["farkli"]:
        out.append(_satir(key, "iyi", f"Fatura tutarları sipariş tutarıyla eşleşiyor ({o['karsilastirilan']} kalem).",
                          value=0, unit="kalem", records=o["karsilastirilan"],
                          basis=f"{FATURA_FARKI_KURALI} · {tol_metni}" + (f" · hariç: {hn}" if hn else "")))
    else:
        parca = []
        if o["fazla_kalem"]:
            parca.append(f"{o['fazla_kalem']} kalem fazla faturalanmış"
                         + (f" ({_tl(o['fazla_try'])})" if o["fazla_try"] is not None else ""))
        if o["eksik_kalem"]:
            parca.append(f"{o['eksik_kalem']} kalem eksik faturalanmış"
                         + (f" ({_tl(o['eksik_try'])})" if o["eksik_try"] is not None else ""))
        out.append(_satir(key, "kotu" if o["fazla_kalem"] else "dikkat",
                          f"{o['farkli']} / {o['karsilastirilan']} kalemde fatura farkı: {'; '.join(parca)}.",
                          value=o["farkli"], unit="kalem", impact=o["fazla_try"], etiket="fazla faturalanan",
                          records=o["karsilastirilan"],
                          basis=(f"{FATURA_FARKI_KURALI} · {tol_metni} · fazla ve eksik ayrı, netleşmez"
                                 + (f" · kur yok {o['kur_yok']} kalem (TL'ye girmedi)" if o["kur_yok"] else "")
                                 + (f" · hariç: {hn}" if hn else "")), kur_yok=o["kur_yok"]))
    f = faturalanmamis_ozeti(ks)
    key, bas = "faturalanmamis_tutar", "Faturalanmamış tutar"
    hn = _haric_notu(f["haric"])
    if not f["hesaplanan"]:
        out.append(_hesaplanamaz(key, bas, "teslim alınmış ve fatura tutarı bilinen kalem yok" + (f" ({hn})" if hn else ""),
                                 records=0, basis=FATURALANMAMIS_KURALI))
    elif not f["kalem"]:
        out.append(_satir(key, "iyi", f"Teslim alınanın tamamı faturalanmış ({f['hesaplanan']} kalem).", value=0,
                          unit="TL", records=f["hesaplanan"],
                          basis=FATURALANMAMIS_KURALI + (f" · hariç: {hn}" if hn else "")))
    else:
        out.append(_satir(key, "dikkat", f"{f['kalem']} kalemde faturalanmamış tutar"
                          + (f" {_tl(f['tutar_try'])}" if f["tutar_try"] is not None else "")
                          + (f" (kur yok {f['kur_yok']} kalem — tutara girmedi)" if f["kur_yok"] else "") + ".",
                          value=f["tutar_try"], unit="TL", impact=f["tutar_try"], etiket="faturalanmamış",
                          records=f["hesaplanan"], basis=FATURALANMAMIS_KURALI + (f" · hariç: {hn}" if hn else ""),
                          kur_yok=f["kur_yok"]))
    return out


def _kapanma_karti(V, ks, key="kapanma_suresi", baslik="Kalem kapanma süresi"):
    if not V.dolu["line_status"] or not V.dolu["closed_date"]:
        return katalog_kilitli(key, baslik, "siparis_durumu_kapanma")
    o = kapanma_ozeti(ks)
    hn = _haric_notu(o["haric"])
    if not o["kapanan"]:
        return _hesaplanamaz(key, baslik, "kapanma tarihi bilinen kapanmış kalem yok" + (f" ({hn})" if hn else ""),
                             records=0, basis=KAPANMA_KURALI)
    return _satir(key, "bilgi", f"{o['kapanan']} kalem onaydan ortalama {M.tr_sayi(o['ort_gun'], 1)} günde kapandı "
                  f"(medyan {M.tr_sayi(o['medyan_gun'], 1)}, en uzun {o['en_uzun_gun']} gün).",
                  value=o["medyan_gun"], unit="gün", records=o["kapanan"],
                  basis=KAPANMA_KURALI + (f" · hariç: {hn}" if hn else ""))


def _t_termin(V, ks, ref, tol: Optional[float] = None, tol_metni: str = ""):
    """Tedarikçi çekmecesi: gerçek OTIF · gecikme günü · teslim güvenilirliği (aynı termin_ozeti)."""
    basliklar = (("gercek_otif", "Gerçek OTIF (söz verilen tarihe göre)"), ("gecikme_gunu", "Tedarikçi gecikme günü"),
                 ("teslim_guvenilirligi", "Teslim güvenilirliği"))
    if not V.dolu["promised_date"]:
        return [katalog_kilitli(k, b, "soz_teslim_tarihi") for k, b in basliklar]
    o = termin_ozeti(ks, ref, tol)
    hn = _haric_notu(o["haric"])
    ms = o["miktar_sapma"]
    b = (f"veri tarihi {_tarih(ref)} · {TERMIN_KURALI}" + (f" · {tol_metni}" if tol_metni else "")
         + (f" · tolerans dışı teslim: fazla {ms['fazla']}, eksik {ms['eksik']} kalem" if ms["fazla"] or ms["eksik"] else "")
         + (f" · hariç: {hn}" if hn else ""))
    if not o["degerlendirilen"]:
        neden = "termini değerlendirilebilir kalem yok" + (f" ({hn})" if hn else "")
        return [_hesaplanamaz(k, bb, neden, records=0, basis=b) for k, bb in basliklar]
    n = o["degerlendirilen"]
    otif = _satir("gercek_otif", "iyi" if o["otif_pct"] == 100 else "dikkat",
                  f"Zamanında ve tam teslim %{M.tr_sayi(o['otif_pct'], 1)} ({o['zamaninda_tam']} / {n} kalem).",
                  value=o["otif_pct"], unit="%", records=n, basis=f"{OTIF_KURALI} · {b}")
    if not o["gec_kalem"]:
        gec = _satir("gecikme_gunu", "iyi", f"Söz verilen tarihten geç kalan kalem yok ({n} kalem).", value=0,
                     unit="gün", records=n, basis=b)
    else:
        gec = _satir("gecikme_gunu", "kotu",
                     f"{o['gec_kalem']} / {n} kalem geç: ortalama {M.tr_sayi(o['ort_gecikme'], 1)} gün, en çok "
                     f"{o['en_cok_gecikme']} gün"
                     + (f"; {o['gecikmis_acik']} kalem hâlâ gecikmiş açık." if o["gecikmis_acik"] else "."),
                     value=o["ort_gecikme"], unit="gün", records=n, basis=b, medyan=o["medyan_gecikme"],
                     gecikmis_acik=o["gecikmis_acik"])
    guv = _satir("teslim_guvenilirligi", "iyi" if o["guvenilirlik_pct"] == 100 else "dikkat",
                 f"Termine kadar teslimat başlayan kalem %{M.tr_sayi(o['guvenilirlik_pct'], 1)} ({n} kalemden).",
                 value=o["guvenilirlik_pct"], unit="%", records=n, basis=f"{GUVENILIRLIK_KURALI} · {b}")
    return [otif, gec, guv]

def kalem(conn, item_id: int) -> Optional[dict]:
    V = _veri(conn)
    k = V.by_id.get(item_id)
    if k is None:
        return None
    ref = M.ref_date_firma(conn, k["company_id"])
    items = [_k_onceki(V, k), _k_son_ort(V, k), _k_en_ucuz(V, k), _k_grup(V, k),
             _k_teklif(_teklifler(conn, k["company_id"]), k, conn), _k_anomali(V, k), _k_teslim(V, k),
             _k_teslim_fatura(conn, k, ref), _k_termin(V, k, ref, M.miktar_toleransi(conn)),
             _k_uclu(V, k, M.miktar_toleransi(conn), M.ayar(conn, "fatura_birim_fiyat_esik_pct"))]
    return _yanit(items, {"entity": "kalem", "id": item_id, "order_id": k["order_id"],
                          "reference_date": ref, "reference_rule": M.REF_KURALI, "donem": V.donem(),
                          "currency": k["cur"]})


# ═══ SİPARİŞ ══════════════════════════════════════════════════════════════════════════════════════

def _s_teklif(conn, V, ks, po, tutar):
    key, bas = "teklif", "Teklif alındı mı"
    if (kd := _kapsam_disi(key, bas)) is not None:      # sütun kuralı: teklif görünmüyor → 'teklif yok' denmez
        return kd
    if (ed := _evrak_disi_satiri(conn, key, bas, po["order_id"])) is not None:
        return ed
    # İade (eksi toplamlı) sipariş: Süreç ve uyum ile AYNI kural (uyum.eksi_tutar — sipariş tutarı yalnız her kalemin
    # TL'si biliniyorsa) — orada teklifsizden dışlanır, burada "Teklif alınmadı" + etki denmez (Tur 5 entegre Ş2)
    from app.services.analytics.uyum import eksi_tutar
    t_top, t_kursuz, t_tutarsiz = _tl_topla(ks)
    if eksi_tutar({"tutar": None if (t_kursuz or t_tutarsiz) else t_top}):
        return _hesaplanamaz(key, bas, "iade/eksi tutar — teklif sınaması yapılmaz", records=len(ks),
                             basis="eksi toplamlı (iade/alacak) sipariş · Süreç ve uyumla aynı kural: bant ve teklifsiz "
                                   "sayımına girmez")
    # TEK teklifsiz tanımı (tasarruf.teklif_bagi — E2b KAPI kararı 1): Süreç ve uyum bantlarıyla aynı kural
    TQ = _teklifler(conn, po["company_id"])
    if not TQ.satir:
        return _hesaplanamaz(key, bas, TEKLIF_DOKUMU_YOK, records=len(ks), basis=TEKLIF_BAGI_KURALI)
    baglar = [(k,) + TQ.bag(k) for k in ks]
    durum = Counter(teklif_durumu(n) for _, n, _, _ in baglar)
    # Tur 81: peş peşe kalemin teklifleri hesapta kullanılan settir (TEK karar; kalem içgörüsü ve Not ile aynı), talep bağı değil
    pes = {k["id"]: d for k, (neden, d) in ((x, TQ.degerlendir(x)) for x in ks) if not neden and d["yol"] == "pes_pese"}
    bagli = {q["id"]: q for k, nd, sec, _ in baglar if nd is None and k["id"] not in pes for q in sec}   # olası (pencere) teklif bağlı DEĞİL
    bagli.update({q["id"]: q for d in pes.values() for q in d["adaylar"]})
    n, nsup = len(bagli), len({q["supplier_id"] for q in bagli.values() if q["supplier_id"] is not None})
    olasi = durum["olasi"] - sum(1 for _, _, _, yol in baglar if yol == "pes_pese")
    kural = (f"{TEKLIF_BAGI_KURALI} · {durum['teklifli']}/{len(ks)} kalem teklife bağlı"
             + (f" · {durum['baglanamaz']} kalem bağlanamadı (ürün yok ya da belirsiz eşleşme)" if durum["baglanamaz"] else "")
             + (f" · {olasi} kalem yalnız olası teklif (pencere; teklifli sayılmaz)" if olasi else "")
             + (f" · {len(pes)} kalem peş peşe alım (önceki sipariş teklif seti; talep bağı değil, tasarrufa girer)"
                if pes else ""))
    if not n:
        if durum["olasi"] and not durum["teklifsiz"]:
            return _hesaplanamaz(key, bas, "talep bağlı teklif yok; aynı ürünün pencerede olası teklifi var — teklifli "
                                 "sayılmaz", records=len(ks), basis=kural)
        if not durum["teklifsiz"]:
            return _hesaplanamaz(key, bas, "kalemlerin ürünü yok ya da teklif ürün kodu belirsiz eşleşiyor — teklif bağı "
                                 "sınanamadı (teklifsiz sayılmaz)", records=len(ks), basis=kural)
        tks = [k for k, nd, _, _ in baglar if teklif_durumu(nd) == "teklifsiz"]
        t_tl, kursuz, tutarsiz = _tl_topla(tks)
        enot = _eksik_not(kursuz, tutarsiz)
        return _satir(key, "kotu", "Teklif alınmadı: bu siparişin kalemlerine bağlı teklif yok"
                      + (f"; tutar{enot}" if enot else "") + ".", impact=t_tl,
                      etiket="teklifsiz", value=0, unit="teklif", records=0,
                      basis=f"{kural} · TL etkisi = teklifsiz kalemlerin tutarı{enot}")
    ozet, etki, n_kalem, sira, n_onceki, n_rakipsiz = [], 0.0, 0, [], 0, 0
    for k in ks:
        neden, d = TQ.degerlendir(k)
        if neden:
            continue
        t = _teklif_ozeti(k, d, TQ.kazanan(conn, k, d))    # Tur 43 T1: kalem içgörüsü / tasarruf ile aynı kazanan
        n_onceki += d["yol"] == "onceki"
        if t["rakip"] is None:      # Tur 81: kalem içgörüsüyle aynı anlam: rakipsiz kalemde kıyas yok, hesaba girmez
            n_rakipsiz += 1
            continue
        n_kalem += 1
        if t["etki"] is not None:
            etki += t["etki"]
        if t["fark"] > 0:
            ozet.append(k["id"])
            sira.append(t["sira"])
    rakipsiz_ek = f"; {n_rakipsiz} kalemde rakip teklifi yok" if n_rakipsiz else ""
    basis = (f"{kural} · {n} teklif, {nsup} tedarikçi · {n_kalem}/{len(ks)} kalem fiyatla karşılaştırıldı · aynı para birimi"
             + (f" · {n_rakipsiz} kalemde rakip teklifi yok (kıyas yok)" if n_rakipsiz else "")
             + (f" · {n_onceki} kalem önceki teklif referansıyla (talep bağı değil)" if n_onceki else ""))
    onek, teklif_metni = "", f"{n} teklif alındı ({nsup} tedarikçi)"
    if pes:          # bu siparişe teklif alınmadı: fiyat önceki alımın setiyle kıyaslandı, Not ile aynı cümle
        son = max(pes.values(), key=lambda d: d["pes_pese"]["siparis_tarihi"])
        onek = (OD.pes_pese_metni(son["pes_pese"]) + (f" (+{len(pes) - 1} kalem)" if len(pes) > 1 else "")
                + ", tasarrufa girer. ")
        teklif_metni = f"{n} teklif kıyaslandı ({nsup} tedarikçi)"
    if not n_kalem and n_rakipsiz:
        return _hesaplanamaz(key, bas, f"{onek}{teklif_metni}; karşılaştırılabilir rakip teklifi yok (yalnız seçilen "
                             "tedarikçinin teklifleri).", records=n, basis=basis)
    if not n_kalem:
        return _satir(key, "bilgi", f"{n} teklif alındı ({nsup} tedarikçi); kalem fiyatıyla karşılaştırılamadı.",
                      value=n, unit="teklif", records=n, basis=basis + " · ürün/para birimi/birim eşleşmedi")
    if not ozet:
        return _satir(key, "iyi", f"{onek}{teklif_metni}; kalemlerde rakip tekliflerden pahalı alım yok{rakipsiz_ek}.",
                      value=n, unit="teklif", records=n, basis=basis, action={"ekran": "teklifler", "id": po["order_id"]})
    # Sıra 1. iken "en ucuz seçilmedi" denmez: kalem içgörüsünün `sira == 1` cümlesiyle aynı anlam
    n_ilk = sum(1 for s in sira if s == 1)
    diger_sira = sorted({s for s in sira if s and s != 1})
    siralar = ", ".join(f"{s}." for s in diger_sira) or "seçilen tedarikçinin teklifi yok"
    parca = ([f"{len(ozet) - n_ilk} kalemde en ucuz teklif seçilmedi (seçilen sıra: {siralar})"] if len(ozet) > n_ilk else [])
    if n_ilk:
        parca.append(f"{n_ilk} kalemde seçilen tedarikçinin en iyi teklifi rakiplerden ucuz, ödenen fiyat rakiplerin en "
                     "ucuzunun üstünde")
    return _satir(key, "dikkat", f"{onek}{teklif_metni}; {'; '.join(parca)}{rakipsiz_ek}.",
                  value=n, unit="teklif", impact=etki, etiket="rakip en ucuza göre", records=n,
                  basis=basis + " · TL etkisi = Σ (birim fiyat − rakiplerin en ucuz teklifi) × miktar × kur",
                  action={"ekran": "teklifler", "id": po["order_id"]}, kalemler=ozet)


def _s_fiyat_etkisi(V, ks):
    key, bas = "fiyat_etkisi", "Kalemlerin önceki alıma göre fiyat etkisi"
    cov = V.kapsama("onceki_alim")
    toplam, taban, n, suphe, kursuz, ilk = 0.0, 0.0, 0, 0, 0, 0
    for k in ks:
        if not _fiyatli(k):
            continue
        o = onceki_alim(V, k)          # TEK KAYNAK (O1: aynı gün birden çok alım → o günün miktar ağırlıklı ortalaması)
        if o["durum"] == "supheli":
            suphe += 1
            continue
        if o["durum"] != "hesaplandi":
            ilk += 1
            continue
        e = o["etki"]
        b = _etki(o["fiyat"], k["quantity"], k["kur"])
        if e is None or b is None:
            kursuz += 1
            continue
        toplam += e
        taban += b
        n += 1
    onceli = n + suphe + kursuz
    basis = (f"{onceli}/{len(ks)} kalemde önceki alım var (aynı firma), {n} kalem karşılaştırıldı · {ilk} kalem ilk "
             f"alım · {ETKI_KURALI}"
             + (f" · {suphe} kalem birim/kayıt şüphesiyle (10×) dışarıda" if suphe else "")
             + (f" · {kursuz} kalem kur ya da miktar yok, dışarıda" if kursuz else ""))
    if not n or not taban:
        if not onceli:
            neden = "hiçbir kalemin önceki alımı yok (ilk alım ya da fiyat/tarih boş)"
        else:
            neden = "önceki alımı olan kalemler karşılaştırılamadı: " + ", ".join(
                x for x in (f"{suphe} kalem birim/kayıt şüphesi (10×)" if suphe else "",
                            f"{kursuz} kalem kur ya da miktar yok" if kursuz else "") if x)
        return _hesaplanamaz(key, bas, neden, coverage=cov, basis=basis, records=onceli)
    pct = toplam / taban * 100
    ton = _ton_fark(pct)
    yon = "fazla ödeme" if toplam > 0 else "daha az ödeme"
    return _satir(key, ton, f"Kalemlerin fiyat etkisi, önceki alımlara göre {_yuzde(pct)} ({yon}).", value=pct,
                  unit="%", impact=toplam, etiket="fazla ödeme" if toplam > 0 else "düşük ödeme", records=n,
                  coverage=cov, basis=basis, suphe_disi=suphe, kursuz_disi=kursuz, onceki_alimli=onceli)


def _s_onay(V, po, tutar):
    key, bas = "onay_zinciri", "Onay zinciri"
    if not (po["approval_info"] or "").strip():
        return _satir(key, "dikkat", "Onay kaydı boş — onaysız alındı demek değildir; ERP'ye yazılmamış olabilir"
                      + (f"; tutar{po['_tutar_notu']}" if po["_tutar_notu"] else "") + ".",
                      impact=tutar, etiket="onay kaydı boş", value=0, unit="kayıtlı onay adımı", records=1,
                      basis=f"onay bilgisi alanı boş · TL etkisi = sipariş tutarı (işaret, yargı değil){po['_tutar_notu']}")
    adim = _onay_adimlari(po["approval_info"])
    if not adim:
        from app.services.analytics.uyum import YER_TUTUCU_KURALI, onaylari_ayir
        if onaylari_ayir(po["approval_info"])[1]:
            return _satir(key, "dikkat", "Onay kaydında yalnız yer tutucu adım var (01.01.2100 ya da onaylayan adı boş) "
                          "— gerçek onay adımı yok" + (f"; tutar{po['_tutar_notu']}" if po["_tutar_notu"] else "") + ".",
                          impact=tutar, etiket="yer tutucu onay", value=0, unit="adım", records=1,
                          basis=f"{YER_TUTUCU_KURALI} · TL etkisi = sipariş tutarı (işaret, yargı değil){po['_tutar_notu']}")
        return _hesaplanamaz(key, bas, "onay bilgisi okunamadı (beklenen biçim: 'adım - onaylayan / tarih saat')")
    sure = _zincir_suresi(adim)
    zincir = " → ".join(a["name"] for a in adim)
    if sure is None:
        ts = next((a["ts"] for a in adim if a["ts"]), None)
        return _satir(key, "bilgi", f"Tek adımlı onay: {zincir}" + (f", {ts.strftime('%d.%m.%Y')}." if ts else "."),
                      value=len(adim), unit="adım", records=1, basis="onay bilgisi alanı · çok adımlı zincir yok")
    sureler = []
    for oid, xs in V.siparis.items():
        if xs[0]["company_id"] == po["company_id"] and (xs[0]["approval_info"] or "").strip():
            s = _zincir_suresi(_onay_adimlari(xs[0]["approval_info"]))
            if s is not None:
                sureler.append(s)
    med = _medyan(sureler)
    ton = "dikkat" if med is not None and sure > 2 * med and sure - med >= 1 else "bilgi"
    ek = f"; firma medyanı {_sure_str(med)}" if med is not None else ""
    return _satir(key, ton, f"Onay {_sure_str(sure)} içinde tamamlandı ({len(adim)} adım){ek}.",
                  value=sure, unit="gün", ratio=(sure / med) if med else None, records=len(sureler),
                  basis=f"{zincir} · ilk → son onay zaman damgası · firmanın {len(sureler)} çok adımlı siparişi",
                  adimlar=[{"adim": a["stage"], "onaylayan": a["name"],
                            "zaman": a["ts"].isoformat() if a["ts"] else None} for a in adim])


def _s_talep_onay(V, po):
    key, bas = "talep_onay", "Talep → onay süresi"
    d = _gun(po["request_date"], po["approval_date"])
    if not lead_ok(d):
        return _hesaplanamaz(key, bas, "talep ya da onay tarihi yok veya süre 0–365 gün dışında")
    ds = [_gun(xs[0]["request_date"], xs[0]["approval_date"]) for xs in V.siparis.values()
          if xs[0]["company_id"] == po["company_id"]]
    ds = [x for x in ds if lead_ok(x)]
    med = _medyan(ds)
    fark = d - med
    ton = "dikkat" if d >= 2 * med and fark >= 2 else "bilgi" if fark > 0 else "iyi"
    return _satir(key, ton, f"Talep → onay {d} gün; firma medyanı {_gun_str(med)} gün.", value=fark, unit="gün",
                  records=len(ds), basis=(f"onay tarihi − talep tarihi · firmanın {len(ds)} siparişi (0–365 gün)"
                                          + ("" if siparis_tarihi_var(V) else " · dökümde sipariş oluşturma tarihi yok")),
                  sure_gun=d, medyan_gun=med)


def _s_bolunme(V, po):
    # TEK gruplama (uyum.bolunme_anahtari): Süreç ve uyum "onay sınırı altı bölünmüş" kartı AYNI grubu kullanır ve
    # üstüne onay sınırı süzgeci ekler; bu satır sınıra bakmaz — adı "aynı gün grubu", bölünme iddiası değil.
    from app.services.analytics.uyum import bolunme_anahtari
    key, bas = "bolunme", "Aynı gün grubu (firma, tedarikçi)"
    anahtar = bolunme_anahtari(po)
    if anahtar is None:
        return _hesaplanamaz(key, bas, "siparişin tedarikçisi ya da dönem tarihi yok")
    kural = ("kural: aynı gün grubu = aynı dönem günü (sipariş tarihi, yoksa onay tarihi) + firma + tedarikçi (onay sınırına bakılmaz; Süreç ve uyum "
             "'onay sınırı altı bölünmüş' kartı aynı gruba onay sınırı süzgeci ekler)")
    grup = [(oid, xs) for oid, xs in V.siparis.items() if bolunme_anahtari(xs[0]) == anahtar]
    if len(grup) < 2:
        return _satir(key, "iyi", _siparis_yok("Aynı gün aynı firma ve tedarikçiye başka sipariş yok.",
                                               "Veri yetkinizde aynı gün aynı firma ve tedarikçiye başka sipariş yok "
                                               "(sütun kuralı)."),
                      value=max(len(grup) - 1, 0), unit="aynı gün başka sipariş", records=1,
                      basis=kural + " · gerçek sıfır")
    toplam, kursuz, tutarsiz = _tl_topla([x for _, xs in grup for x in xs])
    ayni_talepci = sum(1 for _, xs in grup if xs[0]["requestor"] and xs[0]["requestor"] == po["requestor"])
    diger = sorted(oid for oid, _ in grup if oid != po["order_id"])
    basis = (f"{_tarih(po['donem_tarihi'])} · {kural} · "
             f"{ayni_talepci} tanesi aynı talep edenden · TL etkisi = grubun toplam tutarı{_eksik_not(kursuz, tutarsiz)}")
    if toplam is None:
        return _hesaplanamaz(key, bas, f"aynı gün {len(grup)} sipariş var ama toplam tutar hesaplanamıyor"
                             f"{_eksik_not(kursuz, tutarsiz)}", records=len(grup), basis=basis)
    return _satir(key, "dikkat", f"Aynı gün, aynı firma ve tedarikçiye {len(grup)} sipariş: toplam {_tl(toplam)}"
                  f"{_eksik_not(kursuz, tutarsiz)}.",
                  value=len(grup), unit="sipariş", impact=toplam, etiket="aynı gün grubu", records=len(grup),
                  basis=basis, action={"ekran": "siparis", "id": diger}, siparisler=diger)


def _s_vade(V, po):
    key, bas = "vade", "Vade, tedarikçinin diğer siparişlerine göre"
    v = kalem_vadesi(po)
    if v is None:
        return _hesaplanamaz(key, bas, f"vade okunamadı ('{po['payment_terms'] or ''}')", basis=VADE_KURALI)
    if po["supplier_id"] is None:
        return _hesaplanamaz(key, bas, "siparişin tedarikçisi yok")
    diger = [kalem_vadesi(xs[0]) for oid, xs in V.siparis.items()
             if xs[0]["supplier_id"] == po["supplier_id"] and oid != po["order_id"]]
    diger = [x for x in diger if x is not None]
    if not diger:
        return _hesaplanamaz(key, bas, _siparis_yok("tedarikçinin (görebildiğiniz) başka vadesi okunur siparişi yok",
                                                    "veri yetkinizde tedarikçinin başka vadesi okunur siparişi yok "
                                                    "(sütun kuralı)"),
                             basis=VADE_KURALI)
    med = _medyan(diger)
    fark = v - med
    ton = "dikkat" if fark < 0 else "iyi" if fark > 0 else "notr"
    ad = "Peşin ödeme" if v == 0 else f"Vade {v} gün"
    return _satir(key, ton, f"{ad}; bu tedarikçinin diğer {len(diger)} siparişinde medyan {_gun_str(med)} gün.",
                  value=fark, unit="gün", records=len(diger), basis=f"{V.ad('suppliers', po['supplier_id'])} · {VADE_KURALI}",
                  vade_gun=v, medyan_gun=med)


def _acik_kalem(conn, ks, ref, key="acik_kalem", baslik="Açık kalem yaşı"):
    iptal = sum(1 for k in ks if iptal_kalem(k))
    bilinen = [k for k in ks if _durum_bilinen(k) and not iptal_kalem(k)]
    if not bilinen:
        return _hesaplanamaz(key, baslik, "kalemlerin hepsi iptal" if iptal and iptal == len(ks)
                             else "kalemlerin teslim durumu boş")
    acik = [k for k in bilinen if _bekleyen(k)]
    if not acik:
        bos = len(ks) - len(bilinen) - iptal
        return _satir(key, "iyi", f"Açık kalem yok: {len(bilinen)} / {len(ks)} kalem teslim alındı"
                      + (f", {iptal} kalem iptal." if iptal else "."), value=0,
                      unit="TL", records=len(bilinen),
                      basis=(f"teslim durumu bilinen {len(bilinen)} kalemin hiçbiri açık değil — gerçek sıfır · "
                             f"{M.TANIM_ACIK}"
                             + (f" · {bos} kalemin teslim durumu boş" if bos else "")
                             + (f" · {M.TANIM_IPTAL}" if iptal else "")))
    esik = M.ayar(conn, "analiz_gecikme_esik_gun")
    yaslar = [_gun(k["donem_tarihi"], ref) for k in acik if ref]
    yaslar = [y for y in yaslar if y is not None]
    en_yasli = max(yaslar) if yaslar else None
    gec = sum(1 for y in yaslar if y > esik)
    tutar, kursuz, tutarsiz = _tl_topla(acik)
    enot = _eksik_not(kursuz, tutarsiz)
    if tutar is None:
        return _hesaplanamaz(key, baslik, f"{len(acik)} açık kalem var ama açık tutar hesaplanamıyor{enot}",
                             records=len(acik), basis=f"{M.TANIM_ACIK} · veri tarihi {_tarih(ref)}")
    teslim = "yok" if all(k["delivery_status"] == "Hiç" for k in acik) else "eksik"
    if len(acik) == 1:
        c = "1 kalem" + (f" {en_yasli} gündür" if en_yasli is not None else "") + f" açık (teslim {teslim})."
    else:
        c = (f"{len(acik)} açık kalem (teslim {teslim})"
             + (f"; en eskisi {en_yasli} gündür açık" if en_yasli is not None else "")
             + (f"; {gec} kalem {esik} günü aştı." if gec else "."))
    if enot:
        c = c[:-1] + f"; açık tutar{enot}."
    kalan = (f" ({esik - en_yasli} gün kaldı)" if en_yasli is not None and not gec else "")
    return _satir(key, "kotu" if gec else "bilgi", c, value=en_yasli, unit="gün", impact=tutar, etiket="açık tutar",
                  records=len(acik),
                  basis=(f"{M.TANIM_ACIK} · yaş: dönem tarihinden (sipariş tarihi, yoksa onay tarihi) veri tarihine "
                         f"({_tarih(ref)}) · "
                         f"{esik} günde gecikmiş sayılır (Ayarlar){kalan} · TRY = açık kalemlerin tutarı "
                         f"(kısmi teslimde tamamı){enot}"),
                  acik_kalem=len(acik), esik_ustu=gec, kur_yok=kursuz)


def siparis(conn, order_id: int, year: Optional[int] = None, company_id: Optional[int] = None) -> Optional[dict]:
    """Sipariş içgörüleri. Tur 23-A kapsam (year/company_id): siparişin KENDİ kalemlerinden gelen satırlar kayıt
    düzeyidir (kapsam değiştirmez); karşılaştırma kümeleri (onay/talep süresi firma medyanı, aynı gün grubu, tedarikçinin
    vade medyanı) kapsamın süzgecinden; son alım dönemden bağımsızdır (kapsam_notu)."""
    V = _veri(conn)
    VK = _veri_kapsam(conn, year, company_id) if kapsam_var(year, company_id) else V
    ks = V.siparis.get(order_id)
    if not ks:
        r = conn.execute("SELECT company_id FROM purchase_orders WHERE id=?", (order_id,)).fetchone()
        if r is None:
            return None
        return kapsamla(_yanit([_hesaplanamaz("kalemler", "Sipariş içgörüleri", "siparişin kalemi yok")],
                               {"entity": "siparis", "id": order_id, "donem": V.donem()}), year, company_id, {})
    disi = {"fiyat_etkisi": NOT_SON_ALIM, "sozlesme_fiyati": NOT_KILIT}
    if kapsam_var(year, company_id) and order_id not in VK.siparis:
        # sipariş çekmecenin kapsamında değil (ör. zincirden açıldı): karşılaştırma kümesi kapsamdan kurulamaz → tüm
        # görünür veri, satırda açıkça yazılır
        VK = V
        disi.update({k: "Tüm dönem: sipariş çekmecenin kapsamında değil — karşılaştırma görünür verinin tamamından"
                     for k in ("onay_zinciri", "talep_onay", "bolunme", "vade")})
    po = dict(ks[0])
    tutar, kursuz, tutarsiz = _tl_topla(ks)
    po["_tutar_notu"] = _eksik_not(kursuz, tutarsiz)
    ref = M.ref_date_firma(conn, po["company_id"])
    items = [_s_teklif(conn, V, ks, po, tutar), _s_fiyat_etkisi(V, ks), _s_onay(VK, po, tutar), _s_talep_onay(VK, po),
             _s_bolunme(VK, po), _s_vade(VK, po), _acik_kalem(conn, ks, ref), *_s_fatura(V, ks, M.miktar_toleransi(conn), M.ayar(conn, "fatura_birim_fiyat_esik_pct"),
                                                M.tolerans_metni(conn)), _kapanma_karti(V, ks),
             _kilitli("sozlesme_fiyati", "Sözleşme fiyatına uygun mu?", "sözleşme / çerçeve anlaşma no")]
    return kapsamla(_yanit(items, {"entity": "siparis", "id": order_id, "reference_date": ref,
                                   "reference_rule": M.REF_KURALI, "donem": VK.donem(), "order_total_try": tutar,
                                   "order_total_missing_rate_items": kursuz,
                                   "order_total_missing_amount_items": tutarsiz}), year, company_id, disi)


# ─── Sipariş Süreç zaman çizelgesi (Tur 7 M6) ─────────────────────────────────────────────────────
# Adımlar: talep → [sipariş oluşturma: kilitli] → onay → teslim (stok girişi) → fatura → [ödeme: kilitli].
# Firma medyanı = firma döngü süreleriyle AYNI yardımcılar (siparis_sureleri / kalem_sureleri: geçerli 0–365 gün).

SUREC_KILITLI = {"siparis_olusturma": "siparis_olusturma_tarihi", "odeme": "gercek_odeme_tarihi"}   # katalog anahtarları
SUREC_UYARI_KAT = 2.0      # aralık firma medyanının bu katını AŞARSA uyarı tonu (tasarım m9: "2 katını aşan aralık")
# T24A: sipariş tarihi (purchase_orders.order_date) görünür veride en az bir siparişte doluysa "sipariş oluşturma" adımı
# AÇILIR ve iki aralık eklenir: talep → sipariş, sipariş → onay (siparis_sureleri — firma karnesiyle AYNI yardımcı).
# Görünür veride hiç sipariş tarihi yoksa adım kilitli kalır ve yanıt eskisiyle birebir aynıdır (geri uyum).
SUREC_KURALI = ("adımlar: talep (sipariş talep tarihi) → sipariş oluşturma (kilitli) → onay (onay tarihi) → teslim (kalem "
                "stok giriş tarihi) → fatura (kalem fatura tarihi) → ödeme (kilitli) · aralık = takvim günü; çok kalemde "
                "kalemler arası en az–en çok · firma medyanı: firmanın görünür tüm siparişleri (talep → onay) / kalemleri, "
                "geçerli süre 0–365 gün (firma döngü süreleriyle aynı kural) · eksik adım 'veri yok': 0 gün sayılmaz, "
                "medyana girmez · açık = adım bekliyor (teslim/fatura durumu), yaş veri tarihine göre · yer tutucu tarih "
                "(≥ 01.01.2100) gösterilir, hiçbir hesaba girmez · aralık medyanın "
                f"{M.tr_sayi(SUREC_UYARI_KAT)} katını aşarsa uyarı tonu")
SUREC_KURALI_SIPARIS = SUREC_KURALI.replace("sipariş oluşturma (kilitli)", "sipariş oluşturma (sipariş tarihi)").replace(
    "/ kalemleri,", "(talep → onay, talep → sipariş, sipariş → onay) / kalemleri,")


def siparis_tarihi_var(V) -> bool:
    """Görünür veride sipariş tarihi (order_date) dolu en az bir sipariş var mı — yoksa sipariş tarihli analizler
    kilitli kalır ('Sipariş tarihi sütunu yüklenince açılır'). Yer tutucu (≥2100) gerçek tarih sayılmaz."""
    return any(_gercek_tarih(xs[0].get("order_date")) for xs in V.siparis.values())


def yer_tutucu_tarih(d) -> bool:
    """ERP yer tutucu tarih (≥ 2100 — uyum.YER_TUTUCU_YIL, onay adımıyla AYNI eşik)."""
    from app.services.analytics.uyum import YER_TUTUCU_YIL
    s = str(d or "")[:4]
    return s.isdigit() and int(s) >= YER_TUTUCU_YIL


def _gercek_tarih(d) -> Optional[str]:
    return None if not d or yer_tutucu_tarih(d) else str(d)[:10]


def _surec_kilidi(kat, key, ad):
    c = kat.get(SUREC_KILITLI[key]) or {}
    return {"key": key, "ad": ad, "durum": "kilitli", "tarih": None, "tarih_son": None, "kayit": 0, "toplam": 0,
            "yer_tutucu_tarih": None,
            "kilit": {"katalog": SUREC_KILITLI[key], "sutun": c.get("label"), "ozet": c.get("ozet"), "erp": c.get("erp")}}


def _tarih_adimi(key, ad, tarihler, toplam, ham=()):
    """Adımın tarihi: tek değer ya da kalemler arası en erken (tarih) – en geç (tarih_son). Tarihi olmayan kayıt 'veri
    yok' (0 değil); yer tutucu tarih ayrı alanda gösterilir, tarihe girmez."""
    gercek = sorted(tarihler)
    yt = sorted({str(d)[:10] for d in ham if d and yer_tutucu_tarih(d)})
    durum = ("var" if gercek and len(gercek) == toplam else "kismi" if gercek else "yer_tutucu" if yt else "veri_yok")
    return {"key": key, "ad": ad, "durum": durum, "tarih": gercek[0] if gercek else None,
            "tarih_son": gercek[-1] if gercek and gercek[-1] != gercek[0] else None, "kayit": len(gercek),
            "toplam": toplam, "yer_tutucu_tarih": yt[0] if yt else None, "kilit": None}


def _aralik(key, ad, degerler, medyan_kume, toplam, acik=()):
    """Bu siparişin aralığı (iki ucu gerçek tarihli değerler) + firma medyanı. Değer yoksa: bekleyen adım → 'acik'
    (yaş veri tarihine göre), değilse 'veri_yok'. Negatif / 0–365 dışı değer gösterilir, sayılır; medyan kümesi
    zaten yalnız geçerli sürelerdir."""
    med = _medyan(medyan_kume)
    acik = [a for a in acik if a is not None and a >= 0]
    r = {"key": key, "ad": ad, "durum": "veri_yok", "gun": None, "gun_min": None, "gun_max": None,
         "kayit": len(degerler), "toplam": toplam, "negatif": sum(1 for d in degerler if d < 0),
         "aralik_disi": sum(1 for d in degerler if not lead_ok(d)), "acik_kalem": len(acik),
         "acik_gun": max(acik) if acik else None, "medyan": None if med is None else round(float(med), 1),
         "medyan_kayit": len(medyan_kume), "ton": "notr"}
    olc = None
    if degerler:
        r.update(durum="hesaplandi", gun_min=min(degerler), gun_max=max(degerler))
        if r["gun_min"] == r["gun_max"]:
            r["gun"] = r["gun_min"]
        olc = max(degerler + acik)
    elif acik:
        r["durum"] = "acik"
        olc = max(acik)
    if olc is not None and med and olc > SUREC_UYARI_KAT * med:
        r["ton"] = "uyari"
    return r


def _onay_kaydi(info) -> dict:
    """approval_info → onay kaydı durumu: bos · gercek · kismi (gerçek + yer tutucu adım) · yalniz_yer_tutucu · okunamadi.
    Yer tutucu adım (≥2100 ya da adsız) onay sayılmaz (uyum.onaylari_ayir — tek kural)."""
    from app.routers.analytics import _parse_approvals
    from app.services.analytics.uyum import YER_TUTUCU_YIL, onaylari_ayir
    if not (info or "").strip():
        return {"durum": "bos", "gercek_adim": 0, "yer_tutucu_adim": 0, "yer_tutucu_tarih": None}
    gercek, yt_n = onaylari_ayir(info)
    tum = _parse_approvals(info, yer_tutucu_dahil=True)
    yt = sorted(a["ts"].date().isoformat() for a in tum if a["ts"] is not None and a["ts"].year >= YER_TUTUCU_YIL)
    durum = "okunamadi" if not tum else "yalniz_yer_tutucu" if not gercek else "kismi" if yt_n else "gercek"
    return {"durum": durum, "gercek_adim": len(gercek), "yer_tutucu_adim": yt_n, "yer_tutucu_tarih": yt[0] if yt else None}


def siparis_sureci(conn, order_id: int) -> Optional[dict]:
    """Sipariş Süreç zaman çizelgesi (M6): adımlar, aralıklar (firma medyanıyla), süreç etiketleri. Görünmeyen → None."""
    po = conn.execute(f"SELECT po.id, po.company_id, {talep_tarihi_sql()} AS request_date, po.approval_date, "
                      "po.order_date, po.approval_info FROM purchase_orders po WHERE po.id=?", (order_id,)).fetchone()
    if po is None:
        return None
    from app.services.analytics.uyum import YER_TUTUCU_KURALI
    from app.services.capabilities import katalog_yukle
    kat = {c["key"]: c for c in katalog_yukle()["sutunlar"]}
    V = _veri(conn)
    cid = po["company_id"]
    ks = V.siparis.get(order_id, [])
    fks = [x for x in V.kalemler if x["company_id"] == cid]
    ref = M.ref_date_firma(conn, cid)
    talep, onay = _gercek_tarih(po["request_date"]), _gercek_tarih(po["approval_date"])
    sip_acik = siparis_tarihi_var(V)
    sip = _gercek_tarih(po["order_date"]) if sip_acik else None
    kal = [(k, _gercek_tarih(k["stock_entry_date"]), _gercek_tarih(k["invoice_date"])) for k in ks]
    n = len(ks)
    bas_t = onay or _gercek_tarih(po["order_date"])      # Tur 47 A: termin başlangıcı (onay ?? sipariş tarihi)

    onay_adimi = _tarih_adimi("onay", "Onay", [onay] if onay else [], 1, [po["approval_date"]])
    onay_adimi["onay_kaydi"] = _onay_kaydi(po["approval_info"])
    adimlar = [
        _tarih_adimi("talep", "Talep", [talep] if talep else [], 1, [po["request_date"]]),
        (_tarih_adimi("siparis_olusturma", "Sipariş oluşturma", [sip] if sip else [], 1, [po["order_date"]])
         if sip_acik else _surec_kilidi(kat, "siparis_olusturma", "Sipariş oluşturma")),
        onay_adimi,
        _tarih_adimi("teslim", "Teslim", [s for _, s, _ in kal if s], n, [k["stock_entry_date"] for k in ks]),
        _tarih_adimi("fatura", "Fatura", [f for _, _, f in kal if f], n, [k["invoice_date"] for k in ks]),
        _surec_kilidi(kat, "odeme", "Ödeme"),
    ]
    araliklar = [
        _aralik("talep_onay", "Talep → onay", [_gun(talep, onay)] if talep and onay else [], siparis_sureleri(V, cid), 1),
        # Tur 47 A: başlangıç = onay, yoksa sipariş tarihi (termin başlangıcı); yedekte ad ve uyarı bunu söyler
        _aralik("onay_teslim", "Onay → teslim" if onay else "Sipariş → teslim (onay tarihi yok)",
                [_gun(bas_t, s) for _, s, _ in kal if bas_t and s],
                kalem_sureleri(fks, BASLANGIC, "stock_entry_date"), n,
                [_gun(bas_t, ref) for k, s, _ in kal if bas_t and ref and not s and _bekleyen(k)]),
        _aralik("teslim_fatura", "Teslim → fatura", [_gun(s, f) for _, s, f in kal if s and f],
                kalem_sureleri(fks, "stock_entry_date", "invoice_date"), n,
                [_gun(s, ref) for k, s, f in kal if s and ref and not f and _faturasiz(k)]),
    ]
    if sip_acik:        # T24A: talep → sipariş, sipariş → onay (talep → onay'dan sonra; firma medyanı siparis_sureleri)
        araliklar[1:1] = [
            _aralik("talep_siparis", "Talep → sipariş", [_gun(talep, sip)] if talep and sip else [],
                    siparis_sureleri(V, cid, "request_date", "order_date"), 1),
            _aralik("siparis_onay", "Sipariş → onay", [_gun(sip, onay)] if sip and onay else [],
                    siparis_sureleri(V, cid, "order_date", "approval_date"), 1)]
    if not onay:        # onay yoksa talep → teslim gösterilir (onaydan bağımsız ölçü; tasarım m9 yer tutucu hâli)
        araliklar.insert(next(i for i, a in enumerate(araliklar) if a["key"] == "onay_teslim") + 1,
                         _aralik("talep_teslim", "Talep → teslim", [_gun(talep, s) for _, s, _ in kal if talep and s],
                                    kalem_sureleri(fks, "request_date", "stock_entry_date"), n))
    etiketler = []
    for key, ton, sayi, metin in (
            ("onay_talepten_once", "dikkat", 1 if talep and onay and onay < talep else 0,
             "onay tarihi talep tarihinden önce — şüphe (kayıt sırası)"),
            ("stok_onaydan_once", "dikkat", sum(1 for _, s, _ in kal if onay and s and s < onay),
             "stok girişi onaydan önce — şüphe (sipariş sonradan açılmış olabilir)"),
            ("fatura_stoktan_once", "bilgi", sum(1 for _, s, f in kal if s and f and f < s),
             "fatura stok girişinden önce — kaynak süreç anlamı (fatura malla gelir), hata değil"),
            ("fatura_onaydan_once", "dikkat", sum(1 for _, _, f in kal if onay and f and f < onay),
             "fatura onaydan önce — şüphe (sipariş sonradan açılmış olabilir)"),
            # Tur 47 A (kural 1 + 5): yedek başlangıç ve termin < başlangıç her süre raporunda aynı metinle
            ("onay_yok", "bilgi", sum(1 for k in ks if M.onay_yok(k)), "onay tarihi yok — sipariş tarihi kullanıldı"),
            ("termin_onaydan_once", "dikkat", sum(1 for k in ks if M.termin_onaydan_once(k)),
             "termin onaydan önce — söz verilen süre negatif sayılmaz, tutarsız sayılır")):
        if sayi:
            etiketler.append({"key": key, "ton": ton, "kayit": sayi, "metin": metin})
    return {"adimlar": adimlar, "araliklar": araliklar, "etiketler": etiketler, "kalem": n,
            "basis": {"kural": SUREC_KURALI_SIPARIS if sip_acik else SUREC_KURALI, "yer_tutucu_kurali": YER_TUTUCU_KURALI, "reference_date": ref,
                      "reference_rule": M.REF_KURALI, "medyan_firma_id": cid,
                      "medyan_kapsami": f"firmanın görünür {len(fks)} kalemi / {len({x['order_id'] for x in fks})} siparişi",
                      "uyari_kat": SUREC_UYARI_KAT}}


# ═══ ÜRÜN ═════════════════════════════════════════════════════════════════════════════════════════

def _ana_grup(V, pid):
    gruplar = {key: ks for key, ks in V.fiyat.items() if key[0] == pid}
    if not gruplar:
        return None, None, {}
    key = max(gruplar, key=lambda g: (sum(not iptal_kalem(x) for x in gruplar[g]), g[1] == "TL", g))
    return key, gruplar[key], gruplar


def _u_egilim(V, key, ks, digerleri):
    k_, bas = "fiyat_egilimi", "Fiyat eğilimi (ilk → son alım)"
    ks = [x for x in ks or [] if not iptal_kalem(x)]
    if not ks or len(ks) < 2:
        return _hesaplanamaz(k_, bas, f"alım sayısı {len(ks or [])} (en az 2 gerekir)", records=len(ks or []))
    a, b = ks[0], ks[-1]
    gun = _gun(a["donem_tarihi"], b["donem_tarihi"])
    if gun is None or gun < MIN_ARA_GUN:
        return _hesaplanamaz(k_, bas, f"ilk ve son alım arası {gun} gün (en az {MIN_ARA_GUN} gün gerekir)",
                             records=len(ks))
    if _supheli(b["unit_price"], a["unit_price"]):
        return _hesaplanamaz(k_, bas, f"birim/kayıt şüphesi: son/ilk oranı {M.tr_sayi(b['unit_price'] / a['unit_price'], 1)}×",
                             records=len(ks))
    r = b["unit_price"] / a["unit_price"]
    pct = (r - 1) * 100
    yillik = (r ** (365 / gun) - 1) * 100 if gun >= MIN_YILLIK_GUN else None
    ay = max(1, round(gun / AY_GUN))
    fiil = "arttı" if pct > 0 else "düştü" if pct < 0 else "değişmedi"
    ycumle = (f" Yıllığa çevrilmiş: {_yuzde(yillik)}." if yillik is not None
              else f" Yıllığa çevrilmedi (ara {MIN_YILLIK_GUN} günden kısa).")
    return _satir(k_, _ton_fark(pct), f"Fiyat ilk → son alımda ({ay} ay arayla) {_yuzde(pct)} {fiil}: "
                  f"{_fiyat(a['unit_price'])} → {_fiyat(b['unit_price'])} {key[1]}.{ycumle}",
                  value=pct, unit="%", ratio=r, records=len(ks),
                  basis=(f"ilk alım {_tarih(a['donem_tarihi'])}, son alım {_tarih(b['donem_tarihi'])} · {len(ks)} alım · "
                         f"yıllığa çevrilmiş = oran^(365/gün) − 1, yalnız ≥{MIN_YILLIK_GUN} gün arada; yıllığa çevrilmiş değer tahmindir"
                         + (f" · diğer para birimleri ayrı: {', '.join(sorted(digerleri))}" if digerleri else "")),
                  yillik_cevrilmis_pct=None if yillik is None else round(yillik, 4), ara_gun=gun)


def _u_tedarikci(V, key, ks):
    k_, bas = "en_ucuz_tedarikci", "Tedarikçi bazında fiyat, en ucuz"
    if not ks or all(iptal_kalem(x) for x in ks):
        return _hesaplanamaz(k_, bas, _siparis_yok("bu ürünün fiyatlı siparişi yok",
                                                   "veri yetkinizde bu ürünün fiyatlı siparişi yok (sütun kuralı)"))
    son = _son_fiyatlar(ks, "supplier_id")
    if len(son) < 2:
        return _hesaplanamaz(k_, bas, "dönemde yalnız 1 tedarikçiden alındı (aynı para birimi)", records=len(ks))
    sinif = dict(zip(son, suphe_siniflari([x["unit_price"] for x in son.values()])))
    gecerli = {s: x for s, x in son.items() if sinif[s] == "temiz"}
    bel = sum(1 for v in sinif.values() if v == "belirsiz")
    if len(gecerli) < 2:
        return _hesaplanamaz(k_, bas, ("10× belirsiz (az örnek): 2 tedarikçinin fiyatı 10×'tan farklı, hangisinin "
                                       "yanlış olduğu bilinemez" if bel else
                                       "birim/kayıt şüphesi: tedarikçi fiyatları 10×'tan farklı"),
                             records=len(ks), basis=_belirsiz_not(bel, "tedarikçi")[3:])
    sid, en = min(gecerli.items(), key=lambda t: (t[1]["unit_price"], t[0]))
    etki, n, suphe = 0.0, 0, 0
    for x in ks:
        if x["supplier_id"] == sid or x["supplier_id"] not in gecerli or iptal_kalem(x):
            continue
        if _supheli(x["unit_price"], en["unit_price"]):
            suphe += 1
            continue
        e = _etki(max(0.0, x["unit_price"] - en["unit_price"]), x["quantity"], x["kur"])
        if e is not None:
            etki += e
            n += 1
    tablo = sorted(({"tedarikci_id": s, "ad": V.ad("suppliers", s), "son_fiyat": x["unit_price"],
                     "son_tarih": x["donem_tarihi"], "alim": sum(1 for y in ks if y["supplier_id"] == s and not iptal_kalem(y))}
                    for s, x in gecerli.items()), key=lambda t: (t["son_fiyat"], t["tedarikci_id"]))
    return _satir(k_, "dikkat" if etki > 0 else "iyi",
                  (f"Hep en ucuz tedarikçiden ({V.ad('suppliers', sid)}, {_fiyat(en['unit_price'])} {key[1]}) alınsaydı "
                   f"{_tl(etki)} daha az ödenirdi." if etki > 0 else
                   f"Alımlar en ucuz tedarikçinin ({V.ad('suppliers', sid)}) fiyatında ya da altında."),
                  value=len(gecerli), unit="tedarikçi", impact=etki if etki > 0 else None, etiket="konsolidasyon",
                  records=n,
                  basis=(f"ölçüt: en ucuz tedarikçinin dönemdeki son fiyatı · {n} kalem × fark × miktar × kur"
                         + (f" · {suphe} kalem şüpheyle dışarıda" if suphe else "")
                         + (f" · {len(son) - len(gecerli)} tedarikçi şüpheyle dışarıda" if len(son) > len(gecerli) else "")),
                  action={"ekran": "tedarikci", "id": sid}, tablo=tablo)


def _grup_farki(ks, gort):
    """Kalemler × (birim fiyat − grup ortalaması) × kur — şüpheli kalem hariç. (etki, n, şüpheli)"""
    etki, n, s = 0.0, 0, 0
    for x in ks:
        if _supheli(x["unit_price"], gort):
            s += 1
            continue
        e = _etki(x["unit_price"] - gort, x["quantity"], x["kur"])
        if e is not None:
            etki += e
            n += 1
    return etki, n, s


def _u_firma_tesis(soz, xs):
    """Firma satırının tesis kovaları: kovanın kendi ortalaması ve son fiyatı; yalnız `alim` toplanır. Kapı kapalı → []."""
    if not soz:
        return []
    tesisler = defaultdict(list)
    for x in xs:
        tesisler[x["tesis_id"]].append(x)
    return tesis_svc.kirilim_sirala(
        tesis_svc.kirilim_satiri(soz, t, {"ortalama": _ort(ys)[0], "son_fiyat": ys[-1]["unit_price"], "alim": len(ys)})
        for t, ys in tesisler.items())


def _u_firma(V, key, ks):
    k_, bas = "firma_fiyat", "Firma bazında fiyat"
    if not ks or all(iptal_kalem(x) for x in ks):
        return _hesaplanamaz(k_, bas, _siparis_yok("bu ürünün fiyatlı siparişi yok",
                                                   "veri yetkinizde bu ürünün fiyatlı siparişi yok (sütun kuralı)"))
    temiz, sup, bel = _ayir(ks)
    dis = len(sup)
    firmalar = defaultdict(list)
    for x in temiz:
        firmalar[x["company_id"]].append(x)
    if not firmalar:        # yalnız belirsiz grup (2 kayıt, 10× fark): hangi fiyatın doğru olduğu bilinmiyor
        tek = {x["company_id"] for x in bel}
        return _hesaplanamaz(k_, bas, (f"yalnız {V.ad('companies', next(iter(tek)))} alıyor (görebildiğiniz firmalarda)"
                                       if len(tek) == 1 else
                                       f"10× belirsiz (az örnek): {len(bel)} kaydın fiyatı 10×'tan farklı, hangisinin "
                                       "yanlış olduğu bilinemez"), records=len(ks), basis=_belirsiz_not(len(bel))[3:])
    if len(firmalar) < 2:
        return _hesaplanamaz(k_, bas, f"yalnız {V.ad('companies', next(iter(firmalar)))} alıyor (görebildiğiniz firmalarda)"
                             + (f"; {dis} kayıt 10× şüphesiyle dışarıda" if dis else ""), records=len(ks))
    gort, yontem = _ort(temiz)
    tablo, en = [], None
    soz = tesis_svc.etiket_sozlugu(V.conn)
    for cid, xs in firmalar.items():
        ort, _ = _ort(xs)
        etki, n, s = _grup_farki(xs, gort)
        tablo.append({"firma_id": cid, "ad": V.ad("companies", cid), "ortalama": ort, "son_fiyat": xs[-1]["unit_price"],
                      "alim": len(xs), "tesis_kirilimi": _u_firma_tesis(soz, xs)})
        if ort > gort and not _supheli(ort, gort) and (en is None or etki > en[1]):
            en = (cid, etki, ort)
    tablo.sort(key=lambda t: (t["ortalama"], t["firma_id"]))
    ek_dis = {"dislanan": dis}
    basis = (f"grup ortalaması {_fiyat(gort)} {key[1]} ({yontem}) · {len(firmalar)} firma · {len(temiz)} alım"
             + (f" · {dis} kayıt 10× şüphesiyle ortalama dışında" if dis else ""))
    if en is None:
        # en yok = şüphe dışı hiçbir firma grup ortalamasının üstünde değil → sayı gerçek sıfır
        return _satir(k_, "iyi", "Firmalar bu ürünü grup ortalamasına yakın fiyattan alıyor.",
                      value=0, unit="firma ortalamanın üstünde", records=len(temiz),
                      basis=basis + " · ortalamanın üstünde alan firma yok (10× şüphesi hariç) — gerçek sıfır",
                      tablo=tablo, **ek_dis)
    cid, etki, ort = en
    pct = (ort / gort - 1) * 100
    return _satir(k_, "dikkat", f"{V.ad('companies', cid)} grup ortalamasının {_yuzde(pct, False)} üstünde alıyor "
                  f"({_fiyat(ort)} / {_fiyat(gort)} {key[1]}).", value=pct, unit="%", ratio=ort / gort,
                  impact=etki if etki > 0 else None, etiket="grup farkı", records=len(temiz),
                  basis=basis + " · TL etkisi = firmanın kalemleri × (fiyat − grup ort.) × kur",
                  action={"ekran": "firma", "id": cid}, tablo=tablo, **ek_dis)


def _u_teklif_bandi(conn, V, pid, code, key, ks):
    k_, bas = "teklif_bandi", "Teklif geçmişi ve fiyat bandı"
    if (kd := _kapsam_disi(k_, bas)) is not None:
        return kd
    qf, qp = po_filter(None, None, alias="q", alanlar=())
    kodk = teklif_anahtari(code)
    belirsiz = False
    if kodk:
        esler = [r[0] for r in conn.execute("SELECT id, code FROM products WHERE code IS NOT NULL AND TRIM(code) != ''")
                 if teklif_anahtari(r[1]) == kodk]
        belirsiz = len(esler) > 1
    rows = [dict(r) for r in conn.execute(f"""
        SELECT q.id, q.product_id, q.supplier_id, q.price, q.currency, q.unit, q.quote_date,
               COALESCE(NULLIF(TRIM(qp.code), ''), qp.name) AS qkey
        FROM quotes q LEFT JOIN products qp ON qp.id = q.product_id WHERE q.price > 0 {qf}""", qp)]
    eslesen = [q for q in rows if q["product_id"] == pid or
               (kodk and not belirsiz and teklif_anahtari(q["qkey"]) == kodk)]
    if not eslesen:
        return _hesaplanamaz(k_, bas, "hiç teklif yok" + (" (ürün kodu birden çok ürüne uyuyor)" if belirsiz else ""),
                             records=0)
    # Tur 43 T1: bant TEK birim kuralıyla (M.birim + birim eşleme) para birimi × ÖLÇÜ BİRİMİ bazında — KG teklifi AD
    # bandına karışmaz; birimi boş teklif hiçbir banda girmez (sayılır). Seçim: ürünün ana alım grubunun para birimi +
    # birimi; o grupta teklif yoksa en çok teklifli grup.
    es = M.birim_eslemesi(conn)
    cur, ub = (key[1], key[2]) if key else (None, None)
    grup = defaultdict(list)
    birimsiz = 0
    for q in eslesen:
        b_ = M.birim(q["unit"], es)
        if not b_:
            birimsiz += 1
            continue
        grup[(M.para_birimi(q["currency"]), b_)].append(q)
    birimsiz_bant = not grup        # HİÇBİR teklifte birim yok (sütun yüklenmemiş): birim sınanamaz — bant kurulur, notlu;
    if birimsiz_bant:               # son ödenen fiyatla KIYASLANMAZ (birimi boş teklif birimli alımla eşleşmez)
        for q in eslesen:
            grup[(M.para_birimi(q["currency"]), "")].append(q)
        birimsiz = 0
    sec = (cur, ub) if (cur, ub) in grup else max(grup, key=lambda g: (len(grup[g]), g[0] == cur, g))
    cur, birim_ = sec
    qs = grup[sec]
    gecerli, _, bel = _ayir(qs, "price")
    if not gecerli:         # 2 teklif 10× farklı: bant uydurulmaz (hangisi yanlış bilinemez)
        return _hesaplanamaz(k_, bas, f"10× belirsiz (az örnek): {len(bel)} teklifin fiyatı 10×'tan farklı ({cur}/"
                             f"{birim_}), hangisinin yanlış olduğu bilinemez", records=len(qs),
                             basis=_belirsiz_not(len(bel), "teklif")[3:])
    lo, hi = min(q["price"] for q in gecerli), max(q["price"] for q in gecerli)
    sups = {q["supplier_id"] for q in gecerli}
    son = ks[-1]["unit_price"] if ks and key and birim_ and key[1] == cur and key[2] == birim_ else None
    ton = "kotu" if son is not None and son > hi else "bilgi"
    diger = sorted(g for g in grup if g != sec)
    c = (f"{len(gecerli)} teklif ({len(sups)} tedarikçi): {_fiyat(lo)} – {_fiyat(hi)} {cur}{'/' + birim_ if birim_ else ''}, medyan "
         f"{_fiyat(_medyan([q['price'] for q in gecerli]))}."
         + (f" Son ödenen {_fiyat(son)}" + (" — bandın üstünde." if son > hi else ".") if son is not None else ""))
    return _satir(k_, ton, c, value=(hi / lo - 1) * 100, unit="%", ratio=hi / lo, records=len(gecerli),
                  basis=(f"teklif ürünü = aynı ürün ya da aynı kod (boşluk, büyük-küçük harf ve — yalnız rakamsa — "
                         f"baştaki sıfır farkı yok sayılır) · para birimi {cur} · "
                         + (f"ölçü birimi {birim_} (TEK birim kuralı, birim eşlemesi uygulanır; farklı birim ve para "
                            f"birimi karışmaz) · " if birim_ else
                            "tekliflerde ölçü birimi yok — birim sınanamadı, son ödenen fiyatla kıyaslanmaz · ")
                         + "bant genişliği en yüksek/en düşük" + (f" · {len(qs) - len(gecerli)} teklif medyandan 10× farklı, dışarıda"
                                                                 if len(qs) > len(gecerli) else "")
                         + (" · diğer gruplar: " + ", ".join(f"{c_}/{b_} ({len(grup[(c_, b_)])} teklif)" for c_, b_ in diger)
                            if diger else "")
                         + (f" · {birimsiz} teklif ölçü birimi boş, banda girmez" if birimsiz else "")),
                  action={"ekran": "teklifler", "id": pid}, en_dusuk=lo, en_yuksek=hi, birim=birim_ or None, para_birimi=cur,
                  birimsiz_teklif=birimsiz)


def _u_tek_kaynak(conn, V, pid):
    k_, bas = "tek_kaynak", "Tek kaynak"
    tk = _tek_kaynak(conn)
    b = tk["basis"]
    donem_ay = V.donem()["ay"]
    pencere = (f"dönem ({donem_ay} ay)" if donem_ay and b["window_months"] >= donem_ay
               else f"veri tarihinden geriye {b['window_months']} ay (Ayarlar)")
    kural = (f"tek kaynak kuralı: {pencere}, ≥{b['min_orders']} sipariş, tek tedarikçi, "
             f"harcama ≥ eşik (Ayarlar): {M.tr_sayi(b['threshold_try'])} TL")
    if b.get("no_data"):
        return _hesaplanamaz(k_, bas, "veri yok")
    r = next((x for x in tk["rows"] if x["product_id"] == pid), None)
    if r:
        return _satir(k_, "dikkat", f"Tek kaynak: {pencere} içinde {r['order_count']} sipariş, hepsi {r['supplier_name']}.",
                      value=1, unit="tedarikçi", impact=r["total_spend"], etiket="maruz kalan", records=r["order_count"],
                      basis=kural + " · TL etkisi = pencere harcaması (maruz kalan)",
                      action={"ekran": "tedarikci", "id": r["supplier_id"]})
    start, ref = tk["window"]
    sups = {x["supplier_id"] for x in V.kalemler if x["product_id"] == pid and x["donem_tarihi"]
            and start < x["donem_tarihi"] <= ref}
    return _satir(k_, "iyi", f"Tek kaynak değil: {pencere} içinde {len(sups)} tedarikçi" +
                  (" (sipariş sayısı ya da harcama eşiğin altında)." if len(sups) <= 1 else "."),
                  value=len(sups), unit="tedarikçi", records=len(sups), basis=kural)


def urun(conn, product_id: int, year: Optional[int] = None, company_id: Optional[int] = None) -> Optional[dict]:
    """Ürün içgörüleri. Tur 23-A kapsam (year/company_id): fiyat eğilimi, en ucuz tedarikçi, firma fiyatı kapsamın
    süzgecinden (ortak po_filter); teklif bandı (tüm teklif geçmişi) ve tek kaynak (kendi penceresi) kapsam dışı."""
    p = conn.execute("SELECT id, code, name FROM products WHERE id=?", (product_id,)).fetchone()
    if p is None:
        return None
    V = _veri(conn)
    VK = _veri_kapsam(conn, year, company_id) if kapsam_var(year, company_id) else V
    key, ks, gruplar = _ana_grup(VK, product_id)
    digerleri = {g[1] for g in gruplar if g != key}
    tkey, tks, _ = _ana_grup(V, product_id) if VK is not V else (key, ks, gruplar)
    items = [_u_egilim(VK, key, ks, digerleri), _u_tedarikci(VK, key, ks), _u_firma(VK, key, ks),
             _u_teklif_bandi(conn, V, product_id, p["code"], tkey, tks), _u_tek_kaynak(conn, V, product_id)]
    kalemler = [x for x in V.kalemler if x["product_id"] == product_id]
    if not any(x["ukey"] for x in kalemler):
        items.append(_kilitli("birim_ppv", "Birim fiyat varyansı (birim kesinliğiyle)", "kalem ölçü birimi"))
    kk = kalemler if VK is V else [x for x in VK.kalemler if x["product_id"] == product_id]
    return kapsamla(_yanit(items, {"entity": "urun", "id": product_id, "donem": VK.donem(),
                                   "currency": key[1] if key else None, "order_items": len(kk),
                                   "reference_date": M.ref_date_firma(conn, company_id if VK is not V else None),
                                   "reference_rule": M.REF_KURALI}), year, company_id,
                    {"teklif_bandi": NOT_TEKLIF_BANDI, "tek_kaynak": NOT_TEK_KAYNAK, "birim_ppv": NOT_KILIT})


# ═══ TEDARİKÇİ ════════════════════════════════════════════════════════════════════════════════════

def _artis_hizi(ks):
    """Ürün grubu (aynı anahtar, tarih sıralı) → aylık artış oranı (%), yoksa None. (oran, şüpheli mi)"""
    ks = [x for x in ks if not iptal_kalem(x)]
    if len(ks) < 2:
        return None, False
    a, b = ks[0], ks[-1]
    gun = _gun(a["donem_tarihi"], b["donem_tarihi"])
    if gun is None or gun < MIN_ARA_GUN:
        return None, False
    if _supheli(b["unit_price"], a["unit_price"]):
        return None, True
    return ((b["unit_price"] / a["unit_price"]) ** (AY_GUN / gun) - 1) * 100, False


def _t_fiyat_artis(V, sid):
    k_, bas = "fiyat_artis_hizi", "Fiyat artış hızı"
    grup = defaultdict(list)
    for key, ks in V.fiyat.items():
        for x in ks:
            if x["supplier_id"] is not None:
                grup[(x["supplier_id"],) + key].append(x)
    bu, hepsi, suphe = [], [], 0
    for g, ks in grup.items():
        h, s = _artis_hizi(ks)
        if g[0] == sid:
            suphe += s
            if h is not None:
                bu.append((h, g[1]))
        if h is not None:
            hepsi.append(h)
    if not bu:
        return _hesaplanamaz(k_, bas, f"aynı ürün {MIN_ARA_GUN}+ gün arayla iki kez alınmadı"
                             + (f" ({suphe} ürün birim şüphesiyle dışarıda)" if suphe else ""), records=0)
    med, gmed = _medyan([h for h, _ in bu]), _medyan(hepsi)
    en = max(bu)
    return _satir(k_, "kotu" if med > gmed and med > 0 else "iyi" if med <= 0 else "bilgi",
                  f"Fiyat artış hızı ayda {_yuzde(med)}: {len(bu)} üründe, {MIN_ARA_GUN}+ gün arayla alımlar.",
                  value=med, unit="%/ay", records=len(bu),
                  basis=(f"ürün başına (son/ilk)^(30,4/gün) − 1, medyan · görebildiğiniz tüm tedarikçilerin medyanı ayda "
                         f"{_yuzde(gmed)} ({len(hepsi)} ürün-tedarikçi çifti) · en hızlı: {V.ad('products', en[1])} "
                         f"{_yuzde(en[0])}" + (f" · {suphe} ürün şüpheyle dışarıda" if suphe else "")),
                  grup_medyan=gmed)


_TESLIM_KOVA = [(0, 5), (6, 10), (11, 15), (16, 20), (21, 25), (26, 30), (31, 40), (41, None)]


def _t_teslim(V, sid):
    k_, bas = "teslim_dagilimi", "Teslim süresi dağılımı"
    bu = [x for x in V.kalemler if x["supplier_id"] == sid]
    leads = [_gun(_baslangic(x), x["stock_entry_date"]) for x in bu]
    gecerli = [x for x in leads if lead_ok(x)]
    gecerli_ks = [x for x, d in zip(bu, leads) if lead_ok(d)]
    tutarsiz = sum(1 for x in leads if lead_negatif(x))
    hepsi = [x for x in (_gun(_baslangic(y), y["stock_entry_date"]) for y in V.kalemler) if lead_ok(x)]
    if len(gecerli) < MIN_TESLIM_DAGILIM:
        return _hesaplanamaz(k_, bas, f"geçerli teslim sayısı {len(gecerli)} (en az {MIN_TESLIM_DAGILIM})",
                             records=len(gecerli))
    med, gmed = _medyan(gecerli), _medyan(hepsi)
    kova = [{"aralik": f"{a}–{b}" if b is not None else f"{a - 1}+",
             "kalem": sum(1 for x in gecerli if x >= a and (b is None or x <= b))} for a, b in _TESLIM_KOVA]
    return _satir(k_, "dikkat" if med > gmed else "iyi",
                  f"Teslim süresi medyanı {_gun_str(med)} gün; görebildiğiniz tüm tedarikçilerde {_gun_str(gmed)} gün.",
                  value=med, unit="gün", ratio=(med / gmed) if gmed else None, records=len(gecerli),
                  basis=(f"onay (yoksa sipariş tarihi) → stok girişi · {len(gecerli)} kalem · tutarsız tarih {tutarsiz} "
                         f"(negatif süre) · {len(bu) - len(gecerli) - tutarsiz} kalem stok tarihi yok ya da 365 gün "
                         f"üstü, hariç" + _uyari_eki(gecerli_ks)),
                  dagilim=kova, tutarsiz_tarih=tutarsiz)


def _t_kazanim(conn, sid, year=None, company_id=None):
    """Teklif kazanım oranı — TEK KAZANAN TANIMI (Tur 7 KAPI): grup ve sonuç quotes.compute_comparisons +
    quotes.tedarikci_sonucu'dan; tedarikçi Teklifler listesi ve Portföy kazanımı ile AYNI sayı. Oran = Kazandı ÷ (Kazandı
    + Elendi + Bölündü); Belirsiz ve Siparişe bağlanamadı ayrı sayılır. İkinci sayı (ratio): tedarikçinin gruptaki en
    düşük teklifi ÷ grubun en düşük TEMİZ teklifi, medyan (10× sınıfı icgoru.suphe_siniflari — grupla aynı sınıflama)."""
    from app.routers import quotes as Q          # quotes bu modülü içe aktarır → döngüsel içe aktarma işlev içinde
    k_, bas = "teklif_kazanim", "Teklif kazanım oranı"
    if (kd := _kapsam_disi(k_, bas)) is not None:
        return kd
    # Tur 23-A: kapsam verilirse gruplar Teklifler sekmesiyle AYNI süzgeçten (compute_comparisons year/company_id: firma
    # teklifin firması, yıl grubun ilk teklif tarihi); teklif SATIRI sayısı da kapsamdan (firma = teklifin firması, yıl =
    # teklif tarihinin yılı) — DENETİM-23 bulgu 2: kapsamda teklif yokken "talep no'su yok" denmez, tüm yıllar sayılmaz
    kapsamli = bool(year or company_id)
    kosul, prm = "WHERE supplier_id = ?", [sid]
    if company_id:
        kosul, prm = kosul + " AND company_id = ?", prm + [company_id]
    if year:
        kosul, prm = kosul + " AND substr(quote_date, 1, 4) = ?", prm + [f"{int(year):04d}"]
    toplam = conn.execute("SELECT COUNT(*), SUM(TRIM(COALESCE(internal_req_no, '')) = '') FROM quotes " + kosul,
                          prm).fetchone()
    if not toplam[0]:
        return _hesaplanamaz(k_, bas, "bu dönemde (kapsamda) teklifi yok" if kapsamli else "tedarikçinin teklif kaydı yok",
                             records=0)
    groups, _ = Q.compute_comparisons(conn, year, company_id, supplier_id=sid, ayrinti=True, alanlar=())
    groups = [g for g in groups if sid in g["_ayrinti"]["teklifci"]]
    if not groups:
        if kapsamli and toplam[1] != toplam[0]:
            # kapsamda talep no'lu teklif var ama grubu kapsamda değil (grup yılı = ilk teklif tarihi) ya da siparişe
            # bağlanmıyor — "talep no'su yok" yanlış olur
            return _hesaplanamaz(k_, bas, f"kapsamdaki {toplam[0]} teklif satırından {toplam[0] - (toplam[1] or 0)} "
                                 "tanesi talep no'lu ama kapsamda siparişe bağlanan teklif grubu yok "
                                 "(grup yılı = ilk teklif tarihi)", records=toplam[0])
        return _hesaplanamaz(k_, bas, "tekliflerin talep no'su yok — siparişe bağlanamıyor", records=toplam[0])
    say = Q.kazanim_sayaci(Q._sonuc(g, sid)[0] for g in groups)
    oranlar, dis = [], Counter()
    for g in groups:
        a = g["_ayrinti"]
        s = a["sinif"].get(sid)
        if s is None:
            continue                              # karşılaştırma para biriminde teklifi yok (kur çevrilmez)
        if s != "temiz":
            dis[s] += 1
            continue
        oranlar.append(a["en_iyi"][sid] / min(p for x, p in a["en_iyi"].items() if a["sinif"][x] == "temiz"))
    medo = _medyan(oranlar)
    ek = f" Tekliflerinin medyanı en ucuza göre {_yuzde((medo - 1) * 100)}." if medo else ""
    bilinmeyen = (f" Sonucu bilinmeyen {say['sonucu_bilinmeyen']} grup (Belirsiz {say['belirsiz']}, siparişe "
                  f"bağlanamadı {say['baglanamadi']}) orana girmedi." if say["sonucu_bilinmeyen"] else "")
    dayanak = (f"{Q.ORAN_KURALI} · {Q.SONUC_KURALI} · {say['tumu']} teklif grubu: Kazandı {say['kazandi']}, Elendi "
               f"{say['elendi']}, Bölündü {say['bolundu']}, Belirsiz {say['belirsiz']}, siparişe bağlanamadı "
               f"{say['baglanamadi']} · {toplam[0]} teklif satırı, {toplam[1] or 0} tanesi talep no'suz (hariç) · teklif "
               "tarafında VKN yok, tedarikçi adla eşleşmiş olabilir"
               + (f" · {dis['supheli']} teklif 10× şüphesiyle oran dışında" if dis["supheli"] else "")
               + _belirsiz_not(dis["belirsiz"], "teklif"))
    ek_alan = {"sayac": say, **({"oran_disi": dict(dis)} if dis else {})}
    if not say["payda"]:
        r = _hesaplanamaz(k_, bas, f"sonucu belli teklif grubu yok ({say['tumu']} grubun sonucu bilinmiyor)",
                          records=0, basis=dayanak)
        r["basis"]["sayac"] = say
        return r
    pct = say["oran_pct"]
    if say["payda"] >= KAZANIM_ESIK and not say["kazandi"]:
        c, ton = f"Sonucu belli {say['payda']} teklif grubunun hiçbirini kazanamadı.{ek}{bilinmeyen}", "dikkat"
    else:
        c, ton = (f"Teklif kazanım oranı {_yuzde(pct, False)}: {say['kazandi']} / {say['payda']} teklif grubu kazanıldı."
                  f"{ek}{bilinmeyen}"), "bilgi"
    return _satir(k_, ton, c, value=pct, unit="%", ratio=medo, records=say["payda"], basis=dayanak, **ek_alan)


def _vade_tesis_kovalari(V, sid, soz):
    """{firma: {tesis: [vade]}}: siparişin okunur vadesi kalemlerinin her tesisine yazılır. Kapı kapalı → boş."""
    kova = defaultdict(lambda: defaultdict(list))
    if not soz:
        return kova
    for xs in V.siparis.values():
        v = kalem_vadesi(xs[0])
        if xs[0]["supplier_id"] == sid and v is not None:
            for t in {x["tesis_id"] for x in xs}:
                kova[xs[0]["company_id"]][t].append(v)
    return kova


def _vade_tesis_kirilimi(soz, kova):
    """Kovanın kendi medyanı; karışık sipariş iki kovaya yazıldığından `siparis` toplanmaz."""
    return tesis_svc.kirilim_sirala(
        tesis_svc.kirilim_satiri(soz, t, {"vade_medyan": _medyan(vs),
                                          "siparis": len(vs)})
        for t, vs in kova.items())


def _t_tesis_paylari(V, ks, soz):
    """`firma_paylari` kardeşi: (tesis_paylari, {(firma): kırılım}). Pay paydası kovanın kendisi: tedarikçi / aynı tesisin
    (firma kırılımında aynı firma + tesisin) toplamı; payda 0 → None. Harcama toplanır. Kapı kapalı → boş."""
    if not soz:
        return [], {}
    tesis_top, firma_tesis_top, bu_tesis, bu_firma_tesis = (defaultdict(float) for _ in range(4))
    for x in V.kalemler:
        if x["tl"] is not None:
            tesis_top[x["tesis_id"]] += x["tl"]
            firma_tesis_top[(x["company_id"], x["tesis_id"])] += x["tl"]
    for x in ks:
        if x["tl"] is not None:
            bu_tesis[x["tesis_id"]] += x["tl"]
            bu_firma_tesis[(x["company_id"], x["tesis_id"])] += x["tl"]

    def olcu(v, top):
        return {"harcama_try": round(v, 2), "pay_pct": round(v / top * 100, 2) if top else None}
    firma = defaultdict(list)
    for (c, t), v in bu_firma_tesis.items():
        firma[c].append(tesis_svc.kirilim_satiri(soz, t, olcu(v, firma_tesis_top[(c, t)])))
    return (tesis_svc.kirilim_sirala(tesis_svc.kirilim_satiri(soz, t, olcu(v, tesis_top[t])) for t, v in bu_tesis.items()),
            {c: tesis_svc.kirilim_sirala(s) for c, s in firma.items()})


def _t_vade(conn, V, sid):
    sip = [xs[0] for xs in V.siparis.values() if xs[0]["supplier_id"] == sid]
    vadeler = [(s["company_id"], kalem_vadesi(s)) for s in sip]
    # Tur 77: yetki maskesi vadesini sildiği karışık sipariş etki harcamasına girmez (`analiz_ekranlari._vade_farki` ile aynı)
    kismi = tesis_kismi_kimlikler(conn, "siparis", {s["order_id"] for s in sip})
    gizli = {s["order_id"] for s in sip if s["order_id"] in kismi and kalem_vadesi(s) is None}
    okunur = [v for _, v in vadeler if v is not None]
    sekil = Counter((s["payment_method"] or "").strip() or "boş" for s in sip)
    out = []
    if not okunur:
        out.append(_hesaplanamaz("vade_dagilimi", "Vade ve ödeme şekli dağılımı", "okunur vade yok",
                                 records=len(sip), basis=VADE_KURALI))
    else:
        pesin = sum(1 for v in okunur if v == 0)
        out.append(_satir("vade_dagilimi", "bilgi", f"Vade medyanı {_gun_str(_medyan(okunur))} gün; peşin sipariş payı "
                          f"{_yuzde(pesin / len(okunur) * 100, False)}.", value=_medyan(okunur), unit="gün",
                          records=len(okunur), basis=f"{len(sip)} sipariş · {VADE_KURALI}",
                          vade=dict(Counter(okunur)), odeme_sekli=dict(sekil)))
    firma = defaultdict(list)
    for cid, v in vadeler:
        if v is not None:
            firma[cid].append(v)
    k_, bas = "vade_firma_farki", "Firmalara göre vade"
    if len(firma) < 2:
        out.append(_hesaplanamaz(k_, bas, "tek firma (görebildiğiniz firmalarda)" if firma else "okunur vade yok",
                                 records=len(okunur)))
        return out
    med = {cid: _medyan(vs) for cid, vs in firma.items()}
    lo, hi = min(med.values()), max(med.values())
    soz = tesis_svc.etiket_sozlugu(V.conn)
    vade_tesis = _vade_tesis_kovalari(V, sid, soz)
    vade_kurali = VADE_KURALI + (" · tesis kırılımı: sipariş vadesi kalemlerinin her tesisine yazılır, sipariş sayısı "
                                 "toplanmaz" if soz else "")
    tablo = [{"firma_id": c, "ad": V.ad("companies", c), "vade_medyan": v, "siparis": len(firma[c]),
              "tesis_kirilimi": _vade_tesis_kirilimi(soz, vade_tesis[c]) if soz else []}
             for c, v in sorted(med.items(), key=lambda t: (t[1], t[0]))]
    if lo == hi:
        out.append(_satir(k_, "iyi", f"Tüm firmalara aynı vade: {_gun_str(lo)} gün.", value=0, unit="gün",
                          records=len(okunur), basis=vade_kurali, tablo=tablo))
    else:
        kisa = tablo[0]
        hedef = _medyan([v for c_, vs in firma.items() if c_ != kisa["firma_id"] for v in vs])
        d = V.donem()
        gun_sayisi = (_gun(d["baslangic"], d["bitis"]) or 0) + 1 if d["baslangic"] else None
        harcama = sum(x["tl"] for x in V.kalemler
                      if x["supplier_id"] == sid and x["company_id"] == kisa["firma_id"] and x["tl"] is not None
                      and x["order_id"] not in gizli)
        etki = (harcama / gun_sayisi * (hedef - kisa["vade_medyan"])
                if gun_sayisi and hedef is not None and hedef > kisa["vade_medyan"] else None)
        out.append(_satir(k_, "dikkat", f"Vade firmaya göre {_gun_str(lo)}–{_gun_str(hi)} gün: {kisa['ad']} en kısa "
                          f"vadeyi alıyor.", value=hi - lo, unit="gün", impact=etki, etiket="işletme sermayesi",
                          records=len(okunur), vade_gizli_siparis=len(gizli),
                          basis=(f"firma başına vade medyanı · {vade_kurali}"
                                 + (f" · vadesi yetki maskesiyle okunamayan {len(gizli)} sipariş etki harcamasına girmedi"
                                    if gizli else "")
                                 + (f" · {kisa['ad']} vadesi diğer firmaların medyanına ({_gun_str(hedef)} gün) "
                                    f"çıkarılsa: günlük harcama ({_tl(harcama)} / {gun_sayisi} gün) × "
                                    f"{_gun_str(hedef - kisa['vade_medyan'])} gün" if etki else "")),
                          tablo=tablo))
    return out


def _t_doviz(V, ks):
    k_, bas = "doviz_payi", "Döviz payı"
    bilinen = [x for x in ks if x["tl"] is not None]
    kursuz = len(ks) - len(bilinen)
    top = sum(x["tl"] for x in bilinen)
    if not ks or not top:
        return _hesaplanamaz(k_, bas, "kur çevrimli harcama yok", records=len(ks))
    doviz = sum(x["tl"] for x in bilinen if x["cur"] != "TL")
    pb = defaultdict(float)
    for x in ks:
        if x["cur"] != "TL" and x["unit_price"] is not None and x["quantity"] is not None:
            pb[x["cur"]] += x["unit_price"] * x["quantity"]
    pct = doviz / top * 100
    c = (f"Döviz payı {_yuzde(pct, False)}: " + (", ".join(sorted(pb)) if pb else "tüm alımlar TL")
         + (f"; kur yok {kursuz} kalem hesaba girmedi" if kursuz else "") + ".")
    return _satir(k_, "bilgi", c, value=pct, unit="%", records=len(bilinen),
                  basis=f"TL karşılığı kalemin kendi kuruyla · {M.KUR_KURALI}" + (f" · {kursuz} kalem kur yok, hariç" if kursuz else ""),
                  para_birimi_tutar={k: round(v, 2) for k, v in pb.items()})


def _t_acik(conn, ks, ref):
    out = []
    bilinen = [x for x in ks if _durum_bilinen(x) and not iptal_kalem(x)]
    for key, baslik, secici, tanim in (
            ("acik_teslim", "Açık teslim tutarı", _bekleyen, M.TANIM_ACIK),
            ("faturasiz", "Faturası gelmemiş tutar", _faturasiz, M.TANIM_FATURASIZ)):
        if not bilinen:
            out.append(_hesaplanamaz(key, baslik, "kalemlerin teslim durumu boş", records=len(ks)))
            continue
        xs = [x for x in bilinen if secici(x)]
        if not xs:
            out.append(_satir(key, "iyi", f"{baslik}: yok.", value=0, unit="TL", records=len(bilinen),
                              basis=f"{tanim} · {len(bilinen)} kalem — gerçek sıfır"))
            continue
        tutar, kursuz, tutarsiz = _tl_topla(xs)
        enot = _eksik_not(kursuz, tutarsiz)
        if tutar is None:
            out.append(_hesaplanamaz(key, baslik, f"{len(xs)} kalem var ama tutar hesaplanamıyor{enot}", records=len(xs),
                                     basis=tanim))
            continue
        alan = "donem_tarihi" if key == "acik_teslim" else "stock_entry_date"
        yas = [y for y in (_gun(x[alan], ref) for x in xs if ref and x[alan]) if y is not None]
        c = f"{baslik}: {len(xs)} kalem" + (f", en eskisi {max(yas)} gündür" if yas else "") + enot + "."
        out.append(_satir(key, "dikkat", c, value=tutar, unit="TL", impact=tutar,
                          etiket="açık tutar" if key == "acik_teslim" else "faturası gelmemiş", records=len(xs),
                          basis=(f"{tanim} · yaş veri tarihine ({_tarih(ref)}) göre · açık teslim ile faturasız "
                                 f"toplanmaz · kur çevrimli{enot}"), kur_yok=kursuz))
    return out


def tedarikci(conn, supplier_id: int, year: Optional[int] = None, company_id: Optional[int] = None) -> Optional[dict]:
    """Tedarikçi içgörüleri (13 tür). Tur 23-A kapsam (year/company_id): harcama, fiyat artış hızı, teslim dağılımı,
    teklif kazanımı, vade (dağılım + firma farkı), döviz payı, açık teslim, faturasız, OTIF, gecikme günü, teslim
    güvenilirliği kapsamın süzgecinden (sayfaların ortak po_filter'ı; veri tarihi ref_date_firma — firma kapsamına uyar,
    yıla uymaz, sayfalarla aynı); cari bakiye anlık durum: firma uygulanır, yıl uygulanmaz (kapsam_notu)."""
    s = conn.execute("SELECT id, name FROM suppliers WHERE id=?", (supplier_id,)).fetchone()
    if s is None:
        return None
    V0 = _veri(conn)                         # tüm görünür veri: sütun kilitleri (dolu) burada sınanır
    kapsamli = kapsam_var(year, company_id)
    V = _veri_kapsam(conn, year, company_id) if kapsamli else V0
    V.dolu = V0.dolu
    ks = [x for x in V.kalemler if x["supplier_id"] == supplier_id]
    ref = M.ref_date_firma(conn, company_id if kapsamli else None)
    items = []
    if not ks:
        items.append(_hesaplanamaz("harcama", "Dönem harcaması", _siparis_yok(
            "dönemde siparişi yok (yalnız teklif/cari kaydı)",
            "veri yetkinizde bu tedarikçinin dönemde siparişi yok (sütun kuralı)")))
    else:
        toplam, kursuz, tutarsiz = _tl_topla(ks)
        enot = _eksik_not(kursuz, tutarsiz)
        firma_top = defaultdict(float)
        for x in V.kalemler:
            if x["tl"] is not None:
                firma_top[x["company_id"]] += x["tl"]
        bu_firma = defaultdict(float)
        for x in ks:
            if x["tl"] is not None:
                bu_firma[x["company_id"]] += x["tl"]
        paylar = {c: v / firma_top[c] * 100 for c, v in bu_firma.items() if firma_top[c]}
        cmax = max(paylar, key=paylar.get) if paylar else None
        tesis_paylari, firma_tesis = _t_tesis_paylari(V, ks, tesis_svc.etiket_sozlugu(V.conn))
        siparis_n = M.sayim(ks)[0]           # 22-D tanımı (siparis_sayisi_sql'in eşi): iptal kalem dışı, sayfalarla aynı
        items.append(_hesaplanamaz("harcama", "Dönem harcaması", f"{len(ks)} kalem var ama tutar hesaplanamıyor{enot}",
                                   records=len(ks)) if toplam is None else
                     _satir("harcama", "bilgi",
                            f"Dönem harcaması {_tl(toplam)}{enot}: {siparis_n} sipariş, "
                            f"{len({x['product_id'] for x in ks if x['product_id']})} ürün, {len(bu_firma) or len({x['company_id'] for x in ks})} firma"
                            + (f"; en yüksek firma içi pay {_yuzde(paylar[cmax], False)} ({V.ad('companies', cmax)})." if cmax else "."),
                            value=toplam, unit="TL", records=len(ks),
                            basis=f"{V.donem()['metin']} · kur çevrimli{enot}", kur_yok=kursuz,
                            firma_paylari=[{"firma_id": c, "ad": V.ad("companies", c), "pay_pct": round(p, 2),
                                            "harcama_try": round(bu_firma[c], 2),
                                            "tesis_kirilimi": firma_tesis.get(c, [])}
                                           for c, p in sorted(paylar.items(), key=lambda t: -t[1])],
                            tesis_paylari=tesis_paylari))
    items += [_t_fiyat_artis(V, supplier_id), _t_teslim(V, supplier_id),
              _t_kazanim(conn, supplier_id, year, company_id) if kapsamli else _t_kazanim(conn, supplier_id)]
    items += _t_vade(conn, V, supplier_id)
    if ks:
        items.append(_t_doviz(V, ks))
        items += _t_acik(conn, ks, ref)
        items += _t_termin(V, ks, ref, M.miktar_toleransi(conn), M.tolerans_metni(conn))
    cari_var = conn.execute("SELECT COUNT(*) FROM ledger_balances").fetchone()[0]
    if (kd := _kapsam_disi("cari_bakiye", "Cari bakiye", "cari")) is not None:
        items.append(kd)
    elif not cari_var:
        items.append(_kilitli("cari_bakiye", "Cari bakiye", "cari dökümü (borç/alacak)"))
    else:
        # Bakiyesi boş (NULL = veri yok) cari satırı toplama 0 olarak girmez; hiçbirinde yoksa "0 TL" DEĞİL, hesaplanamaz
        fk = " AND company_id = ?" if company_id else ""          # Tur 23-A: firma kapsamı (yıl uygulanmaz)
        r = conn.execute("SELECT COUNT(*), SUM(balance_tl), COUNT(balance_tl) FROM ledger_balances WHERE supplier_id=?"
                         + fk, (supplier_id,) + ((company_id,) if company_id else ())).fetchone()
        if not r[0]:
            items.append(_hesaplanamaz("cari_bakiye", "Cari bakiye", "bu tedarikçinin cari kaydı yok"))
        elif not r[2]:
            items.append(_hesaplanamaz("cari_bakiye", "Cari bakiye", "cari kaydında TL bakiye verisi yok"))
        else:
            eksik = r[0] - r[2]
            items.append(_satir("cari_bakiye", "bilgi", f"Cari bakiye {_tl(r[1])}.", value=r[1], unit="TL",
                                records=r[2], basis="cari dökümü (son dönem) · TL karşılığı"
                                + (f" · {eksik} cari kaydında TL bakiye yok (toplama girmedi)" if eksik else "")))
    return kapsamla(_yanit(items, {"entity": "tedarikci", "id": supplier_id, "reference_date": ref,
                                   "reference_rule": M.REF_KURALI, "donem": V.donem()}), year, company_id,
                    {"cari_bakiye": NOT_CARI_YIL} if year else {})


# ═══ FİRMA ════════════════════════════════════════════════════════════════════════════════════════

def _pay_satiri(key, baslik, V, ks_firma, ks_grup, secici, tanim, etiket, ust_ton="dikkat"):
    def pay(ks):
        top = sum(x["tl"] for x in ks if x["tl"] is not None)
        s = sum(x["tl"] for x in ks if x["tl"] is not None and secici(x))
        return (s / top * 100 if top else None), s
    p, tutar = pay(ks_firma)
    g, _ = pay(ks_grup)
    _, kursuz, tutarsiz = _tl_topla(ks_firma)
    enot = _eksik_not(kursuz, tutarsiz)
    if p is None:
        return _hesaplanamaz(key, baslik, f"kur çevrimli harcama yok; %0 yazılmaz{enot}")
    ton = ust_ton if g is not None and p > g + 0.05 else "iyi" if g is not None and p < g - 0.05 else "notr"
    return _satir(key, ton, f"{baslik} {_yuzde(p, False)}; görebildiğiniz grup {_yuzde(g, False)}{enot}.",
                  value=p, unit="%", impact=tutar or None, etiket=etiket, ratio=(p / g) if g else None,
                  records=len(ks_firma),
                  basis=(f"{tanim} · harcama payı (kur çevrimli) · TRY = firmanın bu kategorideki harcaması · "
                         f"bu tutar diğer paylarla toplanmaz{enot}"), grup_pct=g)


def siparis_sureleri(V, cid=None, a="request_date", b="approval_date") -> list:
    """Sipariş düzeyi süreler (gün, b − a; sipariş başına bir değer) — geçerli olanlar (0–365, lead_ok). Tarihi boş ya da
    aralık dışı sipariş listeye girmez (0 sayılmaz). Firma döngü süresi ve Süreç zaman çizelgesi medyanı bu listeden.
    T24A: yer tutucu tarih (≥ 2100) iki uçta da süreye girmez (iki yer tutucu arası '0 gün' geçerli sayılmaz).
    Aynı yardımcı: firma çekmecesi (döngü süreleri), Performans firma göstergeleri, Süreç çizelgesi, Excel."""
    return [d for d in (_gun(xs[0][a], xs[0][b]) for xs in V.siparis.values()
                        if (cid is None or xs[0]["company_id"] == cid)
                        and not yer_tutucu_tarih(xs[0][a]) and not yer_tutucu_tarih(xs[0][b])) if lead_ok(d)]


class SiparisKumesi:
    """Kalem listesinden siparis_sureleri girdisi (V.siparis biçimi: sipariş → kalemleri). Performans firma göstergeleri
    süzgeçli kalemleri (kapsam_kalemleri) bununla AYNI yardımcıya verir — ekran, Excel ve çekmece aynı kuralı kullanır."""

    def __init__(self, ks):
        self.siparis = defaultdict(list)
        for k in ks:
            self.siparis[k["order_id"]].append(k)


# T24A: sipariş tarihli döngü süreleri — (anahtar, başlık, a, b). Firma çekmecesi ve Performans firma göstergeleri AYNI liste.
SIPARIS_TARIHLI_DONGULER = (("donu_talep_siparis", "Talep → sipariş", "request_date", "order_date"),
                            ("donu_siparis_onay", "Sipariş → onay", "order_date", "approval_date"))
SIPARIS_TARIHI_KILIDI = "Sipariş Tarihi"
SIPARIS_SURE_KURALI = ("medyan · {b} − {a} (sipariş başına bir değer) · geçerli 0–365 gün · tarihi boş, yer tutucu "
                       "(1990 öncesi / 2100 ve sonrası) ya da aralık dışı sipariş hesaba girmez (0 sayılmaz)")     # _kilitli: "'Sipariş Tarihi' sütunu içe aktarılınca açılır"


def kalem_sureleri(xs, a, b) -> list:
    """Kalem düzeyi süreler (gün, b − a) — geçerli olanlar (0–365, lead_ok); eksik tarih ve negatif (ör. fatura
    stok girişinden önce) listeye girmez."""
    return [d for d in (_gun(x[a], x[b]) for x in xs) if lead_ok(d)]


def firma(conn, company_id: int) -> Optional[dict]:
    c = conn.execute("SELECT id, name FROM companies WHERE id=?", (company_id,)).fetchone()
    if c is None:
        return None
    V = _veri(conn)
    ks = [x for x in V.kalemler if x["company_id"] == company_id]
    ref = M.ref_date_firma(conn, company_id)
    basis = {"entity": "firma", "id": company_id, "reference_date": ref, "reference_rule": M.REF_KURALI,
             "donem": V.donem()}
    if not ks:
        neden = _siparis_yok("bu dönemde firmanın siparişi yok — sıfır harcama değildir, %0 yazılmaz",
                             "veri yetkinizde bu firmanın siparişi yok (sütun kuralı) — sıfır harcama değildir, %0 yazılmaz")
        return _yanit([_hesaplanamaz(k, b, neden, records=0) for k, b in (
            ("harcama", "Harcama ve grup içi pay"), ("grup_pahali", "Grup ortalamasına göre fiyat"),
            ("paylar", "Teklifsiz, onaysız, peşin, kart payları"), ("donguler", "Döngü süreleri"))], basis)
    diger_firmalar = {x["company_id"] for x in V.kalemler} - {company_id}
    items = []
    # Harcama
    top, kursuz, tutarsiz = _tl_topla(ks)
    enot = _eksik_not(kursuz, tutarsiz)
    gtop, _, _ = _tl_topla(V.kalemler)
    sups = {x["supplier_id"] for x in ks if x["supplier_id"] is not None}
    pay = top / gtop * 100 if top is not None and gtop else None
    items.append(_hesaplanamaz("harcama", "Harcama ve grup içi pay", f"{len(ks)} kalem var ama tutar hesaplanamıyor{enot}",
                               records=len(ks)) if top is None else
                 _satir("harcama", "bilgi", f"Dönem harcaması {_tl(top)}{enot}"
                        + (f"; görebildiğiniz grup içinde pay {_yuzde(pay, False)}" if pay is not None else "")
                        + f"; {len(sups)} tedarikçi, {len({x['product_id'] for x in ks if x['product_id']})} ürün, "
                        f"{len({x['order_id'] for x in ks})} sipariş.", value=top, unit="TL", ratio=pay, records=len(ks),
                        basis=f"{V.donem()['metin']} · kur çevrimli · grup = görebildiğiniz {len(diger_firmalar) + 1} firma{enot}",
                        kur_yok=kursuz))
    # Ortak tedarikçiler
    if not diger_firmalar:
        items.append(_hesaplanamaz("ortak_tedarikci", "Grup firmalarıyla ortak tedarikçiler",
                                   "görebildiğiniz başka firma yok"))
    else:
        diger_sup = {x["supplier_id"] for x in V.kalemler if x["company_id"] != company_id}
        ortak = sups & diger_sup
        otut = sum(x["tl"] for x in ks if x["tl"] is not None and x["supplier_id"] in ortak)
        items.append(_satir("ortak_tedarikci", "bilgi", f"{len(ortak)} / {len(sups)} tedarikçi grubun başka "
                            f"firmalarına da satıyor" + (f" (harcama payı {_yuzde(otut / top * 100, False)})." if top else "."),
                            value=len(ortak), unit="tedarikçi", records=len(sups),
                            basis=f"görebildiğiniz {len(diger_firmalar)} başka firma · ortak alımlarda toplu pazarlık fırsatı"))
    # Grup ortalamasından pahalı
    etki_top, urun_n, suphe, kalem_n, belirsiz = 0.0, 0, 0, 0, 0
    if diger_firmalar:
        yontemler = Counter()
        for key, xs_tum in V.fiyat.items():
            if not any(x["company_id"] == company_id for x in xs_tum):
                continue
            xs, sp, bl = _ayir(xs_tum)
            if bl and len({x["company_id"] for x in bl}) >= 2:
                belirsiz += len(bl)      # iki firmanın 2 kaydı 10× farklı: hangi fiyat doğru bilinemez → ortalamaya girmez
            firmalar = {x["company_id"] for x in xs}
            if company_id not in firmalar or len(firmalar) < 2:
                continue
            suphe += len(sp)
            gort, yontem = _ort(xs)
            yontemler[yontem.split(" (")[0]] += 1
            fx = [x for x in xs if x["company_id"] == company_id]
            fort, _ = _ort(fx)
            if fort <= gort or _supheli(fort, gort):
                suphe += _supheli(fort, gort)
                continue
            e, n, s = _grup_farki(fx, gort)
            suphe += s
            if n and e > 0:
                etki_top += e
                urun_n += 1
                kalem_n += n
    if not diger_firmalar:
        items.append(_hesaplanamaz("grup_pahali", "Grup ortalamasına göre fiyat", "görebildiğiniz başka firma yok"))
    elif not urun_n:
        items.append(_satir("grup_pahali", "iyi", "Grup ortalamasının üstünde alınan ürün yok.", value=0, unit="ürün",
                            basis="en az bir başka firmanın da aldığı ürünler" + _belirsiz_not(belirsiz),
                            **({"belirsiz": belirsiz} if belirsiz else {})))
    else:
        items.append(_satir("grup_pahali", "dikkat", f"{urun_n} üründe grup ortalamasının üstünde alıyor.", value=urun_n,
                            unit="ürün", impact=etki_top, etiket="grup farkı", records=kalem_n,
                            basis=(f"grup ortalaması = görebildiğiniz tüm firmaların birim fiyat ortalaması ("
                                   + ", ".join(f"{a}: {b} ürün" for a, b in sorted(yontemler.items()))
                                   + ") · TL etkisi = firmanın kalemleri × (fiyat − grup ort.) × kur"
                                   + (f" · {suphe} kayıt 10× şüphesiyle dışarıda" if suphe else "")
                                   + _belirsiz_not(belirsiz)), dislanan=suphe, **({"belirsiz": belirsiz} if belirsiz else {})))
    # Paylar (teklifsiz / onaysız / peşin / kart) — birbirleriyle toplanmaz
    # Teklifsiz: TEK tanım (tasarruf.teklif_bagi — E2b KAPI kararı 1; Süreç ve uyum bantlarıyla aynı). Bağlanamayan
    # kalem (ürün yok / belirsiz) teklifsiz SAYILMAZ; paydada kalır ve dayanakta sayılır.
    # Firmanın teklif dökümü yoksa ya da hiçbir kalemi teklife bağlanmıyorsa (Uyum bantlarındaki kilitle AYNI koşul)
    # teklifsiz payı hesaplanamaz — "%100 teklifsiz" denmez.
    # Tur 45-E: teklifsiz payı yalnız Ayarlar'daki evrak tiplerinin kalemleriyle (firma ve grup paydası aynı kural)
    from app.services.analytics import tasarruf as _T
    _evrak = _T.teklif_evrak_tipleri(conn)
    _disi = _T.teklif_evrak_disi_siparisler(conn, _evrak)
    ks_t = [x for x in ks if x["order_id"] not in _disi]
    tum_t = [x for x in V.kalemler if x["order_id"] not in _disi]
    _ek = _T.teklif_evrak_ozeti(_evrak, len(ks) - len(ks_t), len(ks_t))
    _evrak_not = f" · {_ek['kural']} · {_ek['not']}" if _ek else ""
    tq = {cid: _teklifler(conn, cid) for cid in {x["company_id"] for x in V.kalemler}}
    tdurum = {x["id"]: kalem_teklif_durumu(tq[x["company_id"]], x) for x in tum_t}
    baglanamaz = sum(1 for x in ks_t if tdurum[x["id"]] == "baglanamaz")
    olasi = sum(1 for x in ks_t if tdurum[x["id"]] == "olasi")
    if _ek and _ek["veri_yok"]:
        teklif_pay = _hesaplanamaz("teklifsiz_pay", "Teklifsiz harcama", _ek["veri_yok"], records=0,
                                   basis=TEKLIF_BAGI_KURALI + _evrak_not)
    elif ks_t and not tq[company_id].satir:
        teklif_pay = _hesaplanamaz("teklifsiz_pay", "Teklifsiz harcama", TEKLIF_DOKUMU_YOK, records=len(ks),
                                   basis=TEKLIF_BAGI_KURALI)
    # Kilit Uyum ile AYNI (uyum._teklif_kilidi: teklifli de olası da yoksa): yalnız olası teklifi olan firmada satırlar
    # teklif dökümüne bağlanmıştır — "hiçbir satır bağlanamadı" denmez, pay hesaplanır (denetim siparis-kimlik B2)
    elif ks_t and not any(tdurum[x["id"]] in ("teklifli", "olasi") for x in ks_t):
        teklif_pay = _hesaplanamaz("teklifsiz_pay", "Teklifsiz harcama",
                                   "firmanın teklif dökümündeki hiçbir satır sipariş kalemine bağlanamadı — teklifsiz payı "
                                   "hesaplanamaz", records=len(ks_t), basis=TEKLIF_BAGI_KURALI + _evrak_not)
    else:
        teklif_pay = _pay_satiri("teklifsiz_pay", "Teklifsiz harcama", V, ks_t, tum_t,
                                 lambda x: tdurum[x["id"]] == "teklifsiz",
                                 f"{TEKLIF_BAGI_KURALI} · firmada {baglanamaz} kalem bağlanamadı (teklifsiz sayılmadı)"
                                 f" · {olasi} kalem olası teklifli (teklifli de teklifsiz de sayılmadı){_evrak_not}",
                                 "teklifsiz", "kotu")
    items += [
        _kapsam_disi("teklifsiz_pay", "Teklifsiz harcama") or teklif_pay,
        _pay_satiri("onaysiz_pay", "Onay kaydı boş harcama", V, ks, V.kalemler,
                    lambda x: not (x["approval_info"] or "").strip(), "onay bilgisi alanı boş (onaysız demek değildir)", "onay kaydı boş"),
        _pay_satiri("pesin_pay", "Peşin ödeme payı", V, ks, V.kalemler, lambda x: kalem_vadesi(x) == 0,
                    VADE_KURALI, "peşin"),
        _pay_satiri("kart_pay", "Kredi kartı payı", V, ks, V.kalemler,
                    kart_odeme, KART_KURALI, "kredi kartı"),
    ]
    # Döngü süreleri (sipariş Süreç zaman çizelgesinin firma medyanıyla AYNI yardımcılar)
    sip_acik = siparis_tarihi_var(V)
    for key, baslik, f, g in (
            ("donu_talep_onay", "Talep → onay", siparis_sureleri(V, company_id), siparis_sureleri(V)),
            *(((k, b, siparis_sureleri(V, company_id, x, y), siparis_sureleri(V, None, x, y))
               for k, b, x, y in SIPARIS_TARIHLI_DONGULER) if sip_acik else ()),
            ("donu_onay_teslim", "Onay → teslim", kalem_sureleri(ks, BASLANGIC, "stock_entry_date"),
             kalem_sureleri(V.kalemler, BASLANGIC, "stock_entry_date")),
            ("donu_teslim_fatura", "Teslim → fatura", kalem_sureleri(ks, "stock_entry_date", "invoice_date"),
             kalem_sureleri(V.kalemler, "stock_entry_date", "invoice_date"))):
        if not f:
            items.append(_hesaplanamaz(key, baslik, "geçerli (0–365 gün) süre yok", records=0))
            continue
        fm, gm = _medyan(f), _medyan(g)
        items.append(_satir(key, "dikkat" if fm > gm else "iyi" if fm < gm else "notr",
                            f"{baslik} medyanı {_gun_str(fm)} gün; görebildiğiniz grup {_gun_str(gm)} gün.",
                            value=fm - gm, unit="gün", records=len(f),
                            basis=(f"{len(f)} kayıt · 0–365 gün dışı ve tarihi boş kayıt hariç · grup {len(g)} kayıt"
                                   + (_uyari_eki([x for x in ks if lead_ok(_gun(x[BASLANGIC], x["stock_entry_date"]))])
                                      if key == "donu_onay_teslim" else "")),
                            firma_medyan=fm, grup_medyan=gm))
    if not sip_acik:        # T24A: sipariş tarihi yüklenmemiş → iki süre KİLİTLİ (0 ya da 'hesaplanamaz' değil)
        items += [_kilitli(k, b, SIPARIS_TARIHI_KILIDI) for k, b, _, _ in SIPARIS_TARIHLI_DONGULER]
    items.append(_acik_kalem(conn, ks, ref))
    return _yanit(items, basis)


# ─── Firma profili (Tur 7 M8): kategori dağılımı · tedarikçi yoğunlaşması (HHI) · dönem eğilimi ──────────────
FIRMA_PROFIL_KURALI = ("tutarlar kur çevrimli TRY (kur yok ve tutarı boş kalem hariç, sayılır) · dönem = görünür verinin "
                       "tamamı · kategori = ürün kategorisinin kök grubu (kod; ad için 'grup_kategori_adlari' sütunu "
                       "gerekli) · kategorisiz harcama ayrı satır, dağıtılmaz")
YOGUNLASMA_KURALI = ("HHI = Σ (tedarikçinin firma harcamasındaki payı, %)² · 0–10.000 · eşik (Ayarlar: analiz_hhi_yogun_esik) "
                     "üstü yoğun · tedarikçisi boş ya da kuru olmayan kalem hariç, sayılır")
EGILIM_KURALI = ("aylık harcama (dönem tarihinin ayı: sipariş tarihi, yoksa onay tarihi) · kalemi olmayan ay 'veri yok' (0 çizilmez) · önceki yıl verisi yoksa "
                 "yıl karşılaştırması ve fark yok (X1/X2)")


def _aylar(bas, son) -> list:
    if not bas or not son:
        return []
    y, m = int(bas[:4]), int(bas[5:7])
    out = []
    while (y, m) <= (int(son[:4]), int(son[5:7])):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


FIRMA_TESISLERI_KURALI = ("firmanın görünen tesisleri; kalem: dönemdeki iptal dışı kalem sayısı, Σ kalem = harcama.kalem; "
                          "0 = o tesiste kayıt yok; atanmamış kalem ayrı satırda, yoksa satır yok")


def _firma_tesisleri(conn, company_id: int, ks) -> list:
    """Firma kökünde tek tesis yok: ilk tesis yazılmaz, görünen tesislerin listesi. Kapı kapalıyken (`sozluk` boş) []."""
    sozluk = tesis_svc.etiket_sozlugu(conn)
    if not sozluk:
        return []
    say = Counter(x["tesis_id"] for x in ks)
    kimlikler = [r[0] for r in conn.execute("SELECT id FROM tesisler WHERE company_id = ?", (company_id,))]
    return tesis_svc.kirilim_sirala(tesis_svc.kirilim_satiri(sozluk, tid, {"kalem": say.get(tid, 0)})
                                    for tid in kimlikler + ([None] if say.get(None) else []))


def firma_profili(conn, company_id: int) -> Optional[dict]:
    """Firma çekmecesi Özet zenginliği (M8). Görünmeyen firma → None. Kategori kök grubu satırları ve grup HHI'leri
    Tedarikçi portföyünün `_hhi` fonksiyonundan (firma süzgeciyle); firma HHI'si aynı formülden (M.hhi_degeri)."""
    c = conn.execute("SELECT id, name FROM companies WHERE id=?", (company_id,)).fetchone()
    if c is None:
        return None
    from app.routers.analiz_ekranlari import _hhi
    from app.services.capabilities import katalog_yukle
    kat = {s["key"]: s for s in katalog_yukle()["sutunlar"]}.get("grup_kategori_adlari") or {}
    esik = M.ayar(conn, "analiz_hhi_yogun_esik")
    V = _veri(conn)
    donem = V.donem()
    # Tur 41 D: iptal kalem firma profilinin harcama/eğilim/sayacına girmez (yalnız iptalli firma = veri yok, 0 değil)
    ks = [x for x in V.kalemler if x["company_id"] == company_id and not iptal_kalem(x)]
    basis = {"kural": FIRMA_PROFIL_KURALI, "kur_kurali": M.KUR_KURALI, "donem": donem,
             "tesisler_kurali": FIRMA_TESISLERI_KURALI, "settings_keys": ["analiz_hhi_yogun_esik"]}
    tesisler = _firma_tesisleri(conn, company_id, ks)
    ad_kilidi = {"katalog": "grup_kategori_adlari", "sutun": kat.get("label"), "ozet": kat.get("ozet"), "erp": kat.get("erp")}
    if not ks:
        return {"company_id": company_id, "tesisler": tesisler, "durum": "veri_yok",
                "neden": _siparis_yok("bu dönemde firmanın siparişi yok — sıfır harcama değildir",
                                      "veri yetkinizde bu firmanın siparişi yok (sütun kuralı) — sıfır harcama değildir"),
                "harcama": None, "yogunlasma": None, "kategoriler": None, "egilim": None, "basis": basis}
    top, kursuz, tutarsiz = _tl_topla(ks)
    # Tedarikçi yoğunlaşması (firma geneli)
    ted, tedsiz_n, tedsiz_tl = defaultdict(float), 0, 0.0
    for x in ks:
        if x["tl"] is None:
            continue
        if x["supplier_id"] is None:
            tedsiz_n += 1
            tedsiz_tl += x["tl"]
            continue
        ted[x["supplier_id"]] += x["tl"]
    poz = {s: v for s, v in ted.items() if v > 0}
    ptop = sum(poz.values())
    hhi = M.hhi_degeri(poz.values())
    ilk = sorted(poz.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
    ilk3 = [{"supplier_id": s, "supplier": V.ad("suppliers", s), "harcama_try": round(v, 2),
             "pay_pct": round(v / ptop * 100, 2)} for s, v in ilk]
    # Kategori dağılımı: kök grup satırları _hhi'den (firma süzgeci); kategorisiz ve tedarikçisiz TL ayrıca sayılır
    flt, fp = po_filter(None, company_id, alanlar=())
    h = _hhi(conn, flt, fp, esik)
    ek = {(r["kat_yok"], r["ted_yok"]): (r["tl"], r["n"]) for r in conn.execute(f"""
        SELECT CASE WHEN pc.id IS NULL THEN 1 ELSE 0 END AS kat_yok, CASE WHEN po.supplier_id IS NULL THEN 1 ELSE 0 END AS ted_yok,
               SUM({M.spend_sql()}) AS tl, COUNT(oi.id) AS n
        FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
        LEFT JOIN products p ON p.id = oi.product_id LEFT JOIN product_categories pc ON pc.id = p.category_id
        WHERE {M.IPTAL_DISI} {flt} GROUP BY 1, 2""", fp)}
    katsiz_tl = [v[0] for (ky, _), v in ek.items() if ky == 1 and v[0] is not None]
    katli_tedsiz = ek.get((0, 1), (None, 0))
    pay = (lambda v: round(v / top * 100, 2) if top else None)
    satirlar = [{"grup_id": r["grup_id"], "kod": r["grup"], "harcama_try": r["harcama_try"],
                 "pay_pct": pay(r["harcama_try"]), "hhi": r["hhi"], "tedarikci": r["tedarikci"], "yogun": r["yogun"]}
                for r in h["satirlar"]]
    kategorisiz_try = round(sum(katsiz_tl), 2) if katsiz_tl else None
    # Dönem eğilimi (aylık)
    aylik, ay_kalem, ay_kursuz, tarihsiz = defaultdict(float), Counter(), Counter(), 0
    for x in ks:
        g = _gercek_tarih(x["donem_tarihi"])          # yer tutucu (≥2100) dönem tarihi aya konmaz, sayılır
        if not g:
            tarihsiz += 1
            continue
        m = g[:7]
        ay_kalem[m] += 1
        if x["tl"] is None:
            ay_kursuz[m] += M.kur_yok_kalem(x)   # Tur 15B: tek tanım (iptal kalem ks'de yok — Tur 41 D)
        else:
            aylik[m] += x["tl"]
    # ay aralığı: görünür verinin GERÇEK dönem tarihleri (yer tutucu dönemi 2100'e uzatmaz); metin V.donem ile aynı biçim
    gd = sorted(g for g in (_gercek_tarih(x["donem_tarihi"]) for x in V.kalemler) if g)
    aylar = _aylar(gd[0], gd[-1]) if gd else []
    ay_n = max(1, round(_gun(gd[0], gd[-1]) / AY_GUN)) if gd else None
    donem_metni = f"dönem ({ay_n} ay): {_tarih(gd[0])} – {_tarih(gd[-1])}" if gd else "veri yok"
    onceki = any(f"{int(m[:4]) - 1:04d}{m[4:]}" in ay_kalem for m in ay_kalem)
    return {
        "company_id": company_id, "tesisler": tesisler, "durum": "hesaplandi",
        "harcama": {"try": None if top is None else round(top, 2), "kalem": len(ks), "kur_yok": kursuz,
                    "tutar_bos": tutarsiz, "siparis": len({x["order_id"] for x in ks}),
                    "tedarikci": len({x["supplier_id"] for x in ks if x["supplier_id"] is not None})},
        "yogunlasma": {"hhi": None if hhi is None else round(hhi), "esik": esik,
                       "yogun": None if hhi is None else hhi > esik, "tedarikci": len(poz), "ilk3": ilk3,
                       "ilk3_pay_pct": round(sum(r["pay_pct"] for r in ilk3), 2) if ilk3 else None,
                       "tedarikcisiz_kalem": tedsiz_n, "tedarikcisiz_try": round(tedsiz_tl, 2) if tedsiz_n else None,
                       "kur_yok": kursuz, "kural": YOGUNLASMA_KURALI},
        "kategoriler": {"satirlar": satirlar, "kategorisiz_try": kategorisiz_try,
                        "kategorisiz_pay_pct": pay(kategorisiz_try) if kategorisiz_try is not None else None,
                        "kategorisiz_kalem": h["kategorisiz_kalem"],
                        "tedarikcisiz_try": None if katli_tedsiz[0] is None else round(katli_tedsiz[0], 2),
                        "tedarikcisiz_kalem": h["tedarikcisiz_kalem"], "kur_yok": h["kur_yok"],
                        "ad_kilidi": ad_kilidi, "kural": h["kural"]},
        "egilim": {"aylar": [{"ay": m, "harcama_try": round(aylik[m], 2) if m in aylik else None,
                              "kalem": ay_kalem.get(m, 0), "kur_yok": ay_kursuz.get(m, 0)} for m in aylar],
                   "onceki_yil_verisi": onceki, "tarihsiz_kalem": tarihsiz, "donem": donem_metni,
                   "kural": EGILIM_KURALI},
        "basis": basis,
    }
