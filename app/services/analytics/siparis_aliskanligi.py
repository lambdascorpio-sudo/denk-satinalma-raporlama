"""
Sipariş alışkanlığı (Tur 48-R — karar: "sipariş alışkanlığı raporunu da çekebilmeliyiz"). Uç:
GET /api/analytics/siparis-aliskanligi (ekran kapısı: Raporlar). Hazır rapor bu ucun yanıtını okur; tanım TEK YERDE burada.

TANIM (KAPI 2026-10-13)
- Grup = ürün × ölçü birimi (kırılım `urun`) ya da ürün × tedarikçi × ölçü birimi (`urun_tedarikci`). Birim kuralı
  metrikler.birim_sql (miktar/fiyat ile aynı); farklı birim TOPLANMAZ — aynı ürünün AD ve KG alımı ayrı satır.
- Sipariş = gruptaki ayrı sipariş (order); tarihi sipariş dönem tarihi (sipariş tarihi, yoksa onay tarihi).
- Sipariş aralığı (gün) = ardışık sipariş GÜNLERİ farkının MEDYANI (aynı gün verilen siparişler tek gün sayılır).
- Beklenen sonraki sipariş = son sipariş tarihi + medyan aralık (tam güne yuvarlanır).
- Sipariş başına miktar = siparişteki o grubun kalem miktarları toplamı; ortalama ve medyan. Miktarı boş/≤0 kalemli
  sipariş dağılıma girmez, sayılır. Birimi bilinmeyen grupta miktar gösterilmez.
- En sık gün / ay = siparişlerin dönem tarihinin haftanın günü / ayı içinde en çok görüleni (eşitlikte takvim sırasında
  ilki) + payı (%).
- AZ VERİ = "veri yok", 0 DEĞİL (kırmızı çizgi 1): sipariş günü 3'ten azsa aralık, beklenen sonraki, en sık gün/ay
  null + neden. Yalnız miktar ve son sipariş tarihi her grupta verilir.
- İptal kalem hariç (metrikler.IPTAL_DISI). Ürünsüz / (ürün × tedarikçide) tedarikçisiz / tarihsiz kalem gruba girmez,
  dayanakta sayılır. Kapsam: po_filter (yıl ya da tarih aralığı + firma + firma/sütun yetkisi + alan süzgeci).
"""
from collections import Counter, defaultdict
from datetime import date, timedelta
from statistics import mean, median
from typing import Dict, List, Optional

from app.filters import po_filter
from app.services import tesis as tesis_svc
from app.services.analytics import metrikler as M

KIRILIMLAR = {"urun": "Ürün", "urun_tedarikci": "Ürün × tedarikçi"}
VARSAYILAN_KIRILIM = "urun"
EN_AZ_GUN = 3
EN_COK_SATIR = 5000
VARSAYILAN_SATIR = 500
GUNLER = ("Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar")
AYLAR = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık")
AZ_VERI = f"veri yok — {EN_AZ_GUN} sipariş gününden az"
BIRIM_YOK = "ölçü birimi bilinmiyor — miktar gösterilmez"
MIKTAR_BOS = "miktarı boş ya da ≤0 kalemi olan sipariş var — o siparişler miktar ortalamasına girmez"
KURAL = ("sipariş aralığı = ardışık sipariş günleri farkının medyanı (aynı gün tek gün) · beklenen sonraki = son sipariş "
         "+ medyan aralık · sipariş başına miktar = siparişteki o ürünün (aynı birim) kalem miktarları toplamı · en sık "
         "gün/ay = siparişlerin dönem tarihinden, eşitlikte takvim sırasında ilki · "
         f"{EN_AZ_GUN} sipariş gününden az grupta aralık, beklenen sonraki ve en sık gün/ay 'veri yok' · ölçü birimi "
         "ayrı satır, farklı birim toplanmaz · tarih: sipariş dönem tarihi (sipariş tarihi, yoksa onay tarihi) · "
         "iptal kalem hariç")


def _yuvarla(v, n=2):
    return None if v is None else round(v, n)


def _en_sik(degerler: List[int], adlar) -> tuple:
    """(ad, pay %) — en çok görülen; eşitlikte takvim sırasında ilki."""
    say = Counter(degerler)
    en = max(say.values())
    i = min(x for x, n in say.items() if n == en)
    return adlar[i], round(en / len(degerler) * 100, 1)


def siparis_aliskanligi(conn, year: Optional[int] = None, company_id: Optional[int] = None, aralik=None,
                        kirilim: str = VARSAYILAN_KIRILIM, limit: Optional[int] = VARSAYILAN_SATIR) -> dict:
    """`limit=None` = TÜM gruplar (yalnız iç çağrı — hazır rapor tablosu: ekran sunucudan sayfalı, Excel tümünü yazar;
    Tur 60-D, BORC B4). HTTP ucu 1–EN_COK_SATIR ister (None gelemez); hesap zaten tüm gruplar üzerinden yapılır."""
    if kirilim not in KIRILIMLAR:
        raise ValueError("kirilim: " + ", ".join(KIRILIMLAR))
    if limit is not None and (isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= EN_COK_SATIR):
        raise ValueError(f"limit: 1–{EN_COK_SATIR} arası olmalı")
    tedarikcili = kirilim == "urun_tedarikci"
    flt, fp = po_filter(year, company_id, aralik=aralik, kalem="oi")
    kalemler = conn.execute(f"""
        SELECT oi.order_id, oi.product_id, p.code AS product_code, p.name AS product_name, po.supplier_id,
               s.name AS supplier_name, {M.birim_sql()} AS birim, oi.quantity, date(po.donem_tarihi) AS tarih, oi.tesis_id
        FROM order_items oi
        JOIN purchase_orders po ON po.id = oi.order_id
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        LEFT JOIN products p ON p.id = oi.product_id
        WHERE {M.IPTAL_DISI} {flt}""", list(fp)).fetchall()

    urunsuz = tedarikcisiz = tarihsiz = 0
    gruplar: Dict[tuple, Dict[int, dict]] = defaultdict(dict)
    adlar: Dict[tuple, tuple] = {}
    # Tur 77: satırın kalemleri tesis başına. Kalem kendi tesisinde sayılır; sipariş iki tesiste olabilir, sayısı kırılmaz
    tesis_kalem: Dict[tuple, Counter] = defaultdict(Counter)
    sozluk = tesis_svc.etiket_sozlugu(conn)
    for k in kalemler:
        if k["product_id"] is None:
            urunsuz += 1
            continue
        if tedarikcili and k["supplier_id"] is None:
            tedarikcisiz += 1
            continue
        if not k["tarih"]:
            tarihsiz += 1
            continue
        anahtar = (k["product_id"], k["supplier_id"] if tedarikcili else None, k["birim"] or "")
        adlar[anahtar] = (k["product_code"], k["product_name"], k["supplier_name"] if tedarikcili else None)
        tesis_kalem[anahtar][k["tesis_id"]] += 1
        s = gruplar[anahtar].setdefault(k["order_id"], {"tarih": k["tarih"], "miktar": 0.0, "miktar_bos": False})
        q = k["quantity"]
        if q is None or not isinstance(q, (int, float)) or q <= 0:
            s["miktar_bos"] = True
        else:
            s["miktar"] += q

    satirlar: List[dict] = []
    for (pid, sid, birim), siparisler in gruplar.items():
        kod, ad, ted = adlar[(pid, sid, birim)]
        tarihler = [date.fromisoformat(s["tarih"][:10]) for s in siparisler.values()]
        gunler = sorted(set(tarihler))
        son = gunler[-1]
        yeterli = len(gunler) >= EN_AZ_GUN
        aralik_gun = median([(b - a).days for a, b in zip(gunler, gunler[1:])]) if yeterli else None
        bilinen = [s["miktar"] for s in siparisler.values() if not s["miktar_bos"]]
        miktar_bos = sum(1 for s in siparisler.values() if s["miktar_bos"])
        goster = bool(birim) and bool(bilinen)
        gun_adi, gun_pay = _en_sik([t.weekday() for t in tarihler], GUNLER) if yeterli else (None, None)
        ay_adi, ay_pay = _en_sik([t.month - 1 for t in tarihler], AYLAR) if yeterli else (None, None)
        notlar = [n for n in (None if yeterli else AZ_VERI, BIRIM_YOK if not birim else None,
                              MIKTAR_BOS if (birim and miktar_bos) else None) if n]
        satirlar.append({
            "product_id": pid, "product_code": kod, "product_name": ad, "supplier_id": sid, "supplier_name": ted,
            "birim": birim or None, "siparis": len(siparisler), "siparis_gunu": len(gunler),
            "aralik_medyan_gun": _yuvarla(aralik_gun, 1),
            "miktar_ort": _yuvarla(mean(bilinen)) if goster else None,
            "miktar_medyan": _yuvarla(median(bilinen)) if goster else None,
            "miktar_bos_siparis": miktar_bos,
            "ilk_siparis": gunler[0].isoformat(), "son_siparis": son.isoformat(),
            "beklenen_sonraki": (son + timedelta(days=round(aralik_gun))).isoformat() if yeterli else None,
            "en_sik_gun": gun_adi, "en_sik_gun_pct": gun_pay, "en_sik_ay": ay_adi, "en_sik_ay_pct": ay_pay,
            "veri_yeterli": yeterli, "neden": " · ".join(notlar) or None,
            **({"tesis_kirilimi": tesis_svc.kirilim_sirala(
                tesis_svc.kirilim_satiri(sozluk, t, {"kalem": n}) for t, n in tesis_kalem[(pid, sid, birim)].items())}
               if sozluk else {})})
    satirlar.sort(key=lambda r: (-r["siparis"], -r["siparis_gunu"], r["product_id"], r["supplier_id"] or 0,
                                 r["birim"] or ""))
    yeterli_n = sum(1 for r in satirlar if r["veri_yeterli"])
    return {
        "kirilim": kirilim, "kirilim_adi": KIRILIMLAR[kirilim],
        "satirlar": satirlar[:limit], "toplam_satir": len(satirlar), "limit": limit,
        "ozet": {"grup": len(satirlar), "veri_yeterli_grup": yeterli_n, "az_veri_grup": len(satirlar) - yeterli_n,
                 "urun": len({r["product_id"] for r in satirlar}),
                 "siparis": len({oid for g in gruplar.values() for oid in g}),
                 "aralik_medyan_gun": _yuvarla(median([r["aralik_medyan_gun"] for r in satirlar if r["veri_yeterli"]]),
                                               1) if yeterli_n else None},
        "dayanak": {"kural": KURAL, "en_az_gun": EN_AZ_GUN, "kalem": len(kalemler), "urunsuz_kalem": urunsuz,
                    "tedarikcisiz_kalem": tedarikcisiz, "tarihsiz_kalem": tarihsiz,
                    "birimsiz_grup": sum(1 for r in satirlar if not r["birim"])},
    }
