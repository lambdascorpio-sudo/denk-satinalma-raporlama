"""
Ürünler listesi (Tur 5 İş B) — `GET /api/products/`. Excel: `GET /api/export/products.xlsx` (AYNI hesap: `urun_listesi`).

Kurallar (kırmızı çizgi 1 "pano yalan söylemez"; hepsi yanıtın `basis`'inde yazılı):
- Satır = süzgeçte (yıl + firma + firma yetkisi, po_filter) en az bir sipariş kalemi olan ürün (`products.id`).
  Kalem düzeyi alan süzgeci (`f=kategori…`, birim, teslim/fatura durumu) KALEM düzeyinde (Tur 37-B): yalnız eşleşen
  kalemler sayılır; sipariş düzeyi süzgeç siparişin tüm kalemlerini kapsar.
- Harcama TL'ye KUR ÇEVRİMLİ (metrikler.spend_sql); kursuz döviz kalem toplama girmez, `missing_rate_items` sayılır.
- ABC sınıfı: /api/analytics/pareto ile AYNI kural (metrikler.kumulatif_sinifla) — ürün (p.id) harcamaları azalan
  (NULLS LAST, p.id) sırada, ürünün payı eklenmeden ÖNCEKİ kümülatif pay; payda süzgeçteki TÜM kur çevrimli harcama
  (ürünü boş kalem dahil); <%80 A, <%95 B, kalan C (en büyük ürün her zaman A).
- Fiyat: son birim fiyat KENDİ para biriminde (çevrilmez). Sapma = son birim fiyat ÷ ortalama − 1; ortalama aynı ürün
  kodu (boşluk, büyük-küçük harf ve — yalnız rakamsa — baştaki sıfır farkı yok sayılır; kod boşsa yalnız ürünün
  kendisi) + aynı para birimi, süzgeç dönemi içinde MİKTAR AĞIRLIKLI
  (birim fiyatı >0 ve miktarı >0 kalemler). Ortalama <2 kalemden ise ya da kalemlerin bilinen ölçü birimleri farklıysa
  sapma verilmez (null + neden). |sapma| ≤ %2 nötr; ≥ %20 "fiyatı sapan".
- Tek kaynak: metrikler.tek_kaynak (Ayarlar eşikleri). Pencerede tek bilinen tedarikçi + en az sipariş şartı var ama
  harcama eşiğin altında → "esik_alti" (rozet değil, gerekçe).
- Tasarruf fırsatı: tasarruf bulucu (services.analytics.tasarruf) ile AYNI hesap; para birimi başına ayrı, toplanmaz.
- Para birimleri asla toplanmaz; "veri yok" = null, 0 değil.
"""
import json
import re
from collections import defaultdict
from typing import List, Optional

from fastapi import APIRouter, HTTPException, Query

from app.auth import kapsam_disi_durumu
from app.database import get_db
from app.filters import DONEM_KURALI, aralik_coz, po_filter, secimde_suzgecsiz
from app.services.analytics import metrikler as M
from app.services.arama import AZAMI_UZUNLUK as ARAMA_AZAMI, ayristir, metin_eslesir, satir_degerleri
from app.services.analytics import fiyat_gecmisi as FG
from app.services.analytics.tasarruf import anahtar, tasarruf, teklif_talep_anahtar_sql
from app.services import tablo_filtre as TF

router = APIRouter()

SEKMELER = ("tumu", "a_sinifi", "tek_kaynakli", "fiyati_sapan", "tasarruf", "kategorisiz")
SIRALAMA = ("total_spend", "share", "name", "code", "supplier_count", "deviation_pct", "order_count",
            "item_count", "last_order_date")
SAPMA_NOTR_PCT = M.SAPMA_NOTR_PCT          # tek sabit metriklerde (son alım değişimi de aynı bant)
SAPMA_SAPAN_PCT = 20.0
MAX_SAYFA = 1000

SEKME_TANIM = {
    "tumu": "süzgeçte en az bir sipariş kalemi olan tüm ürünler",
    "a_sinifi": "ABC sınıfı A (ürünün payı eklenmeden ÖNCEKİ kümülatif harcama payı < %80 — Pareto ile aynı kural)",
    "tek_kaynakli": "tek kaynak riski taşıyan ürünler (tanım basis.tek_kaynak.tanim; eşikler Ayarlar'da)",
    "fiyati_sapan": (f"son birim fiyatı, son alımın para birimindeki ortalamanın %{int(SAPMA_SAPAN_PCT)} ya da "
                     "daha fazla üstünde"),
    "tasarruf": "tasarruf bulucuya göre en ucuz teklifle alınsaydı daha az ödenecek kalemi olan ürünler",
    "kategorisiz": "kategorisi (malzeme grubu) boş ürünler",
}
SAPMA_KURALI = ("son birim fiyat ÷ ortalama − 1. Ortalama: aynı ürün kodu (boşluk, büyük-küçük harf ve — yalnız "
                "rakamsa — baştaki sıfır farkı yok sayılır; kod boşsa ürünün kendisi) + aynı para birimi, süzgeç "
                "dönemi içinde miktar ağırlıklı (birim fiyatı >0 ve miktarı >0 "
                f"kalemler). Ortalama <{M.FIYAT_MIN_KALEM} kalemden ise ya da kalemlerin bilinen ölçü birimleri farklıysa "
                f"sapma verilmez. |sapma| ≤ %{int(SAPMA_NOTR_PCT)} nötr; ≥ %{int(SAPMA_SAPAN_PCT)} fiyatı sapan. "
                "Fiyat kendi para biriminde; çevrilmez")
KARSILASTIRILAMAZ = {
    "fiyat_yok": "birim fiyatı >0 kalemi yok",
    "yetersiz_kalem": f"ortalama <{M.FIYAT_MIN_KALEM} kalemden (miktarı ve fiyatı dolu) — tek alımın sapması hesaplanmaz",
    "birim_karisik": "aynı kod + para biriminde farklı ölçü birimleri var — ortalama anlamsız",
}


_ALFABE = "0123456789aâbcçdefgğhıiîjklmnoöpqrsştuûüvwxyz"
_SIRA = {ch: i for i, ch in enumerate(_ALFABE)}


def _tr_sira(s):
    """Türkçe alfabe sırası (Ç, Ğ, I/İ, Ö, Ş, Ü yerinde); boş en sonda kalır (çağıran ayırır)."""
    t = str(s).replace("I", "ı").replace("İ", "i").lower()
    return [(_SIRA.get(ch, 1000 + ord(ch))) for ch in t]


def sapma_durumu(d: Optional[float]) -> Optional[str]:
    """null (veri yok) · notr (|d| ≤ %2) · sapan (d ≥ %20) · yukari · asagi."""
    if d is None:
        return None
    if abs(d) <= SAPMA_NOTR_PCT:
        return "notr"
    if d >= SAPMA_SAPAN_PCT:
        return "sapan"
    return "yukari" if d > 0 else "asagi"


def _abc(conn, flt: str, fp: list):
    """Pareto (analytics.pareto) ile AYNI sorgu ve AYNI kümülatif kural → ({pid: (sınıf, kümülatif %)}, payda)."""
    sp = M.spend_sql()
    rows = conn.execute(f"""
        SELECT p.id AS product_id, SUM({sp}) AS total_spend
        FROM order_items oi
        JOIN purchase_orders po ON po.id = oi.order_id
        LEFT JOIN products p  ON p.id = oi.product_id
        LEFT JOIN product_categories pc ON pc.id = p.category_id
        WHERE 1=1 {flt}
        GROUP BY p.id
        ORDER BY total_spend DESC NULLS LAST, p.id
    """, fp).fetchall()
    total = conn.execute(f"""SELECT SUM({sp}) FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
                             WHERE 1=1 {flt}""", fp).fetchone()[0] or 0
    # Sınıf TEK YARDIMCIDAN (Tur 5 E2a son tur): payı eklenmeden ÖNCEKİ kümülatif; toplam ≤ 0 → sınıf yok (null)
    siniflar = M.kumulatif_sinifla((r["total_spend"] for r in rows), total, M.ABC_ESIKLERI, M.ABC_KALAN) or ()
    return {r["product_id"]: (s[0], round(s[2], 2)) for r, s in zip(rows, siniflar)
            if r["product_id"] is not None}, total


def _kalem_kapsami(year, company_id, aralik=None):
    """Tur 37-B: ürün listesi KALEM sayar → kalem düzeyi alan süzgeci (kategori, birim…) kalem düzeyinde uygulanır
    (po_filter kalem kapsamı): eşleşen kalemi olan siparişteki BAŞKA ürünler listeye, tutar ve adede girmez.
    Sipariş düzeyi süzgeç (evrak tipi, tedarikçi…) değişmez: siparişin tüm kalemleri. Bu dosyadaki her sorgu `oi`
    takma adlı kalem satırı üzerindedir. (Önbellek anahtarı suzgec_anahtari: f süzgeci zaten anahtarda.)
    Tur 37-K: tek mekanizma po_filter(kalem="oi") — eski iki parçalı kurulumla birebir (seçimde kalem koşulu boş)."""
    return po_filter(year, company_id, kalem="oi", aralik=aralik)


MIKTAR_KURALI = ("miktar = iptal dışı kalemlerin miktar toplamı; YALNIZ tüm kalemler aynı ölçü biriminde ve miktarı "
                 "dolu (> 0) ise — birim karışık / birim bilinmiyor / miktar boş ise toplanmaz (null + neden)")
MIKTAR_NEDENI = {"kalem_yok": "iptal dışı kalem yok", "birim_yok": "ölçü birimi bilinmeyen kalem var",
                 "birim_karisik": "birden çok ölçü birimi — toplanmaz", "miktar_yok": "miktarı boş ya da ≤ 0 kalem var"}


def _miktar(ks):
    """Ürünün miktar toplamı (Hazır rapor "kaç adet"): (miktar, birim, neden). Farklı birimler TOPLANMAZ (5 KG + 3 AD
    anlamsız); bilinmeyen birim ya da boş miktar varsa toplam yanlış olur → null + neden (0 değil)."""
    aktif = [k for k in ks if k["aktif"]]
    if not aktif:
        return None, None, "kalem_yok"
    birimler = {k["ub"] for k in aktif}
    if None in birimler or "" in birimler:
        return None, None, "birim_yok"
    if len(birimler) > 1:
        return None, None, "birim_karisik"
    if any(k["q"] is None or k["q"] <= 0 for k in aktif):
        return None, next(iter(birimler)), "miktar_yok"
    return round(sum(k["q"] for k in aktif), 6), next(iter(birimler)), None


SON_MIKTAR_KURALI = ("son alım miktarı = en son iptal dışı kalemin (dönem tarihi, eşitlikte kalem no) KENDİ miktarı ve "
                     "ölçü birimi — toplama yok. 10× işareti (yalnız işaret, veri değişmez): aynı ürün + aynı ölçü "
                     "birimindeki iptal dışı kalem miktarlarının grup kuralı (icgoru.suphe_siniflamasi — fiyattaki desen)")


def _son_miktar(ks, son):
    """Tur 41 B: (son alım kalemi, miktar 10× sınıfı). Sınıf yalnız birimi bilinen son alımda; grup = ürünün aynı
    birimli iptal dışı kalemleri (I.suphe_siniflamasi — fiyat şüphesiyle aynı kural, eşik tek yerde)."""
    from app.services.analytics import icgoru as I
    aktif = [k for k in ks if k["aktif"]]
    sk = son(aktif)
    if sk is None or not sk["ub"] or sk["q"] is None:
        return sk, None
    grup = [k for k in aktif if k["ub"] == sk["ub"]]
    sinif = I.suphe_siniflamasi([k["q"] for k in grup])[0]
    return sk, next(s for k, s in zip(grup, sinif) if k is sk)


def urun_listesi(conn, year: Optional[int] = None, company_id: Optional[int] = None, aralik=None) -> dict:
    """Süzgeç kapsamındaki TÜM ürün satırları (süzülmemiş, sıralanmamış) + dayanak. Liste ucu ve Excel bunu kullanır.
    Önbellekli (T17D hız): anahtar veri sürümü + yetki + süzgeç (+ Tur 39 U2 tarih aralığı), sonuç kopya döner.
    `aralik` (bas, bit): yıl YERİNE dönem aralığı (filters.aralik_coz doğrular) — satır, tutar, sapma, ABC, tek kaynak,
    tasarruf hep aralığın kalemlerinden."""
    from app.services.analytics import icgoru as I
    ek = () if aralik is None else (("aralik",) + tuple(aralik),)
    return I.onbellekli("urun_listesi", I.suzgec_anahtari(year, company_id, *ek),
                        lambda: _urun_listesi_hesapla(conn, year, company_id, aralik))


def _urun_listesi_hesapla(conn, year: Optional[int] = None, company_id: Optional[int] = None, aralik=None) -> dict:
    yil_yok = year if (aralik and year) else None
    if aralik:
        year = None                       # aralık yıl yerine geçer (filters.DONEM_KURALI)
    flt, fp = _kalem_kapsami(year, company_id, aralik)
    sp = M.spend_sql()
    agg = {r["pid"]: dict(r) for r in conn.execute(f"""
        SELECT oi.product_id AS pid, SUM({sp}) AS total_spend,
               SUM(CASE WHEN {M.rate_missing_sql()} THEN 1 ELSE 0 END) AS missing_rate_items,
               {M.kalem_sayisi_sql()} AS item_count, {M.siparis_sayisi_sql()} AS order_count,   -- Tur 17 H2
               COUNT(DISTINCT po.supplier_id) AS supplier_count,
               SUM(CASE WHEN po.supplier_id IS NULL THEN 1 ELSE 0 END) AS items_no_supplier,
               MAX(CASE WHEN {M.iptal_disi()} THEN po.donem_tarihi END) AS last_order_date   -- F40: iptal son alım değil
        FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
        WHERE oi.product_id IS NOT NULL {flt}
        GROUP BY oi.product_id
        HAVING {M.kalem_sayisi_sql()} > 0      -- Tur 41 D: yalnız iptal kalemli ürün listelenmez (motor B2 deseni)
    """, fp)}
    kalemler = [dict(r) for r in conn.execute(f"""
        SELECT oi.id AS item_id, oi.product_id AS pid, po.supplier_id AS sid, po.donem_tarihi AS d,
               {M.para_birimi_sql()} AS cur, {sp} AS spend, {M.rate_missing_sql()} AS no_rate,
               oi.unit_price AS up, oi.quantity AS q, {M.birim_sql()} AS ub, {M.iptal_disi()} AS aktif,
               po.company_id AS cid, oi.order_id AS oid, {teklif_talep_anahtar_sql()} AS rk
        FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
        WHERE oi.product_id IS NOT NULL {flt}
    """, fp)]
    pids = sorted(agg)
    # Tur 90 (M.KAPSAM_HESAP_KURALI): tedarikçi sayısı hiçbir alan süzgeci olmadan (şirket geneli) — süzgeç
    # öbür tedarikçiyi gizlemez; süzgeç yalnız listeyi ve tutarları belirler. Süzgeç yoksa None (sayım zaten kapsamdan).
    kapsam_ted = M.kapsam_tedarikci_sayilari(conn, year, company_id, pids, aralik=aralik)
    urun = {}
    for i in range(0, len(pids), 900):
        part = pids[i:i + 900]
        for p in conn.execute(f"""SELECT p.id, p.code, p.name, p.category_id, pc.name AS category_name
                                  FROM products p LEFT JOIN product_categories pc ON pc.id = p.category_id
                                  WHERE p.id IN ({','.join('?' * len(part))})""", part):
            urun[p["id"]] = dict(p)
    # Aynı kod birden çok ad: görünür ürünlerde normalleşmiş kod → farklı adlar
    adlar = defaultdict(set)
    for p in conn.execute("SELECT code, name FROM products WHERE code IS NOT NULL AND TRIM(code) != ''"):
        k = anahtar(p["code"])
        if k and p["name"] is not None and str(p["name"]).strip():
            adlar[k].add(str(p["name"]).strip())

    def fiyat_anahtari(pid):
        k = anahtar((urun.get(pid) or {}).get("code"))
        return ("kod", k) if k else ("urun", pid)

    # Miktar ağırlıklı ortalama: (kod anahtarı, para birimi) → Σ(fiyat×miktar), Σmiktar, n, bilinen birimler
    ort = defaultdict(lambda: {"pq": 0.0, "q": 0.0, "n": 0, "birimler": set()})
    urun_kalem = defaultdict(list)
    tedarikciler = defaultdict(set)
    for k in kalemler:
        if not k["aktif"]:
            continue      # F40: iptal kalem fiyat ortalamasına, tedarikçi/para birimi sayısına, son fiyata girmez
        urun_kalem[k["pid"]].append(k)
        if k["sid"] is not None:
            tedarikciler[k["pid"]].add(k["sid"])
        if k["up"] is not None and k["up"] > 0 and k["q"] is not None and k["q"] > 0:
            o = ort[(fiyat_anahtari(k["pid"]), k["cur"])]
            o["pq"] += k["up"] * k["q"]
            o["q"] += k["q"]
            o["n"] += 1
            if k["ub"]:
                o["birimler"].add(k["ub"])

    abc, payda = _abc(conn, flt, fp)
    tk = M.tek_kaynak(conn, year, company_id, aralik=aralik, suzgecli=True)
    tk_ids = {r["product_id"] for r in tk["rows"]}
    tek_ted = _tek_tedarikci_nedeni(conn, tk, flt, fp, tk_ids)
    esik_alti = {pid for pid, n in tek_ted.items() if n == "esik_alti"}
    ts = tasarruf(conn, year, company_id, aralik=aralik)
    firsat = defaultdict(dict)
    for r in ts["rows"]:
        if (r["saving"] or 0) > 0:
            firsat[r["product_id"]][r["currency"]] = r["saving"]

    teklif_alma = _teklif_alma(conn, urun_kalem, urun)

    def son(lst):
        """En son kalem (onay tarihi azalan — boş tarih en eski — sonra kalem no azalan)."""
        return max(lst, key=lambda k: (k["d"] is not None, k["d"] or "", k["item_id"])) if lst else None

    sayac = {k: 0 for k in KARSILASTIRILAMAZ}
    karsilastirilan = 0
    satirlar = []
    for pid in pids:
        a, u = agg[pid], urun.get(pid) or {"code": None, "name": None, "category_id": None, "category_name": None}
        ks = urun_kalem[pid]
        fiyatli = [k for k in ks if k["aktif"] and k["up"] is not None and k["up"] > 0]   # F40: iptal son fiyat değil
        sonk = son(fiyatli)
        pb = []
        for cur in sorted({k["cur"] for k in ks}):
            kc = [k for k in ks if k["cur"] == cur]
            fc = son([k for k in kc if k["aktif"] and k["up"] is not None and k["up"] > 0])
            o = ort.get((fiyat_anahtari(pid), cur))
            neden, avg, dev = None, None, None
            if fc is None:
                neden = "fiyat_yok"
            elif o is None or o["n"] < M.FIYAT_MIN_KALEM or o["q"] <= 0:
                neden = "yetersiz_kalem"
            elif len(o["birimler"]) > 1:
                neden = "birim_karisik"
            else:
                avg = o["pq"] / o["q"]
                dev = round((fc["up"] - avg) / avg * 100, 4)
            spends = [k["spend"] for k in kc if k["spend"] is not None]
            pb.append({"currency": cur, "item_count": len(kc),
                       "spend_try": sum(spends) if spends else None,
                       "missing_rate_items": sum(1 for k in kc if k["no_rate"]),
                       "last_unit_price": fc["up"] if fc else None, "last_price_date": fc["d"] if fc else None,
                       "avg_price": round(avg, 6) if avg is not None else None, "avg_n": o["n"] if o else 0,
                       "deviation_pct": dev, "deviation_state": sapma_durumu(dev), "not_comparable": neden,
                       "saving": firsat[pid].get(cur)})
        ana = next((c for c in pb if sonk and c["currency"] == sonk["cur"]), None)
        if ana is None or ana["not_comparable"]:
            sayac[ana["not_comparable"] if ana else "fiyat_yok"] += 1
        else:
            karsilastirilan += 1
        birimler = sorted({k["ub"] for k in ks if k["ub"]})
        miktar, miktar_birim, miktar_neden = _miktar(ks)
        son_mk, son_mk_sinif = _son_miktar(ks, son)
        k_ad = anahtar(u["code"])
        ad_listesi = sorted(adlar.get(k_ad, set())) if k_ad else []
        cls = abc.get(pid)
        dev = ana["deviation_pct"] if ana else None
        risk = []
        if pid in tk_ids:
            risk.append("tek_kaynak")
        if firsat[pid]:
            risk.append("tasarruf")
        if sapma_durumu(dev) == "sapan":
            risk.append("fiyati_sapan")
        if a["missing_rate_items"]:
            risk.append("kur_yok")
        if pid in esik_alti:
            risk.append("esik_alti")
        satirlar.append({
            "product_id": pid, "code": u["code"], "name": u["name"],
            "category_id": u["category_id"], "category_name": u["category_name"],
            "total_spend": a["total_spend"], "missing_rate_items": a["missing_rate_items"],
            "share_pct": (round(a["total_spend"] / payda * 100, 4)
                          if (payda and a["total_spend"] is not None) else None),
            "abc_class": cls[0] if cls else None, "cumulative_pct": cls[1] if cls else None,
            "supplier_count": (len(tedarikciler[pid]) if kapsam_ted is None
                               else kapsam_ted.get(pid, len(tedarikciler[pid]))), "items_no_supplier": a["items_no_supplier"],
            "last_unit_price": sonk["up"] if sonk else None, "currency": sonk["cur"] if sonk else None,
            "deviation_pct": dev, "deviation_state": sapma_durumu(dev),
            "not_comparable": ana["not_comparable"] if ana else "fiyat_yok",
            "order_count": a["order_count"], "item_count": a["item_count"], "last_order_date": a["last_order_date"],
            "units": birimler, "currencies": pb, "currency_count": len(pb),
            "quantity": miktar, "quantity_unit": miktar_birim, "quantity_reason": miktar_neden,
            # Tur 41 B: son alım miktarı (en son iptal dışı kalem; kendi birimi — toplanmaz) + miktar 10× işareti
            "last_quantity": son_mk["q"] if son_mk else None,
            "last_quantity_unit": (son_mk["ub"] or None) if son_mk else None,
            "last_quantity_date": son_mk["d"][:10] if son_mk and son_mk["d"] else None,
            "last_quantity_class": son_mk_sinif,
            "single_source": pid in tk_ids, "below_threshold": pid in esik_alti,
            "single_supplier_reason": tek_ted.get(pid),
            "saving_by_currency": dict(firsat[pid]) or None,
            "name_count": len(ad_listesi) if ad_listesi else 1, "names": ad_listesi[:5] if len(ad_listesi) > 1 else [],
            "risk": risk,
            **teklif_alma.get(pid, TEKLIF_ALMA_BOS),
        })

    esik = tk["basis"]["threshold_try"]
    kategorili = sum(1 for s in satirlar if s["category_id"] is not None)
    birimli = sum(1 for s in satirlar if s["units"])
    basis = {
        "period": {"year": year, "company_id": company_id,
                   "bas": aralik[0] if aralik else None, "bit": aralik[1] if aralik else None,
                   "yil_yok_sayildi": yil_yok, "donem_kurali": DONEM_KURALI},
        "kur_kurali": M.KUR_KURALI,
        "teklif_alma_kurali": teklif_alma_kurali(conn),
        "spend_total_try": payda or None,
        "share_denominator": "süzgeçteki TÜM kur çevrimli harcama (ürünü boş kalem dahil) — Pareto ile aynı payda",
        "kalem_suzgec_kurali": ("kalem düzeyi süzgeç (kategori, birim, teslim/fatura durumu, kalem/ürün serbest alanı) "
                                "yalnız EŞLEŞEN kalemleri sayar: satırlar, tutar, adet ve pay paydası bu kalemlerden; "
                                "sipariş düzeyi süzgeç siparişin tüm kalemlerini kapsar"),
        "abc_kurali": (M.ABC_KURALI + "; harcaması bilinmeyen (kursuz) ürün 0 sayılır, sona düşer — "
                       "/api/analytics/pareto ile aynı"),
        "sapma_kurali": SAPMA_KURALI,
        "miktar_kurali": MIKTAR_KURALI,
        "son_miktar_kurali": SON_MIKTAR_KURALI,
        "esikler": {"sapma_notr_pct": SAPMA_NOTR_PCT, "sapma_sapan_pct": SAPMA_SAPAN_PCT,
                    "fiyat_min_kalem": M.FIYAT_MIN_KALEM, "tek_kaynak_esik_try": esik,
                    "tek_kaynak_min_siparis": tk["basis"]["min_orders"],
                    "tek_kaynak_pencere_ay": tk["basis"]["window_months"],
                    "tasarruf_pencere_gun": ts["basis"]["window_days"]},
        "sekme_tanimlari": SEKME_TANIM,
        "esik_alti_tanim": ("tek kaynak penceresinde tek bilinen tedarikçi ve en az sipariş şartı var ama harcama "
                            "eşiğin (Ayarlar) altında — rozet almaz, gerekçe yazılır"),
        "tek_tedarikci_nedenleri": {
            "tek_siparis": "tek bilinen tedarikçi ama pencerede tek sipariş (kural: en az sipariş şartı)",
            "az_siparis": "tek bilinen tedarikçi ama pencerede en az sipariş şartının altında",
            "kur_yok": "tek bilinen tedarikçi ama harcama kur yok yüzünden bilinemiyor",
            "esik_alti": "tek bilinen tedarikçi, sipariş şartı var ama harcama eşiğin (Ayarlar) altında",
            "not": "rozet almaz; satırda gerekçe olarak yazılır (tek kaynak değildir)"},
        "tek_kaynak": tk["basis"],
        "tasarruf_tanim": ts["basis"]["tanim"],
        "tasarruf_para_birimi": "tasarruf para birimi başına ayrı; toplanmaz, kur çevrilmez",
        "sayilar": {
            "products": len(satirlar), "items": len(kalemler),
            "orders": conn.execute(
                f"SELECT COUNT(DISTINCT po.id) FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id "
                f"WHERE oi.product_id IS NOT NULL AND {M.IPTAL_DISI} {flt}", fp).fetchone()[0],   # Tur 41 D
            "items_no_product": conn.execute(
                f"SELECT COUNT(oi.id) FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                f"WHERE oi.product_id IS NULL {flt}", fp).fetchone()[0],
            "missing_rate_items": sum(s["missing_rate_items"] for s in satirlar),
            "products_with_category": kategorili, "products_with_unit": birimli,
            "category_coverage_pct": round(kategorili / len(satirlar) * 100, 2) if satirlar else None,
            "unit_coverage_pct": round(birimli / len(satirlar) * 100, 2) if satirlar else None,
            "multi_currency_products": sum(1 for s in satirlar if s["currency_count"] > 1),
            "multi_name_products": sum(1 for s in satirlar if s["name_count"] > 1),
        },
        "karsilastirma": {"karsilastirilan": karsilastirilan, "karsilastirilamayan": sayac,
                          "nedenler": KARSILASTIRILAMAZ,
                          "not": "ürünün son alımının para birimindeki sapmaya göre sayılır"},
        "ozet": _ozet(satirlar, payda),
    }
    return {"rows": satirlar, "basis": basis}


# Tur 43 T1: ürün başına TEKLİF ALMA ORANI — sınıf TEK teklif yolundan (tasarruf.TeklifBaglayici; Süreç ve uyum ile aynı
# teklif sınıfı: teklifli = yalnız talep bağı). Önceki teklif referansı ve olası (pencere) AYRI sayılır, orana girmez.
TEKLIF_ALMA_KURALI = ("teklif alma oranı = teklifli kalem ÷ (iptal dışı kalem − bağlanamayan kalem) × 100. Teklifli = "
                      "kalemin dahili talep no'sunda aynı ürünün teklifi var (Süreç ve uyum ile aynı). Talebinde teklif "
                      "yokken önceki teklif referansı kullanılan kalem `teklif_onceki_kalem`, yalnız pencere eşleşmesi "
                      "`teklif_olasi_kalem` — ikisi de teklifli SAYILMAZ. Bağlanamayan (ürün kodu belirsiz / firmanın "
                      "teklif dökümü yok) paydaya girmez; hiç sınanabilir kalem yoksa oran boş (veri yok, 0 değil). "
                      "Sütun kuralı teklifleri kapsam dışı bırakıyorsa tüm alanlar boş")
TEKLIF_ALMA_BOS = {"teklif_alma_orani": None, "teklif_kalem": None, "teklif_onceki_kalem": None,
                   "teklif_olasi_kalem": None, "teklif_teklifsiz_kalem": None, "teklif_baglanamaz_kalem": None}


def _teklif_alma(conn, urun_kalem: dict, urun: dict) -> dict:
    """ürün → teklif alma alanları (TEKLIF_ALMA_KURALI). `urun_kalem`: ürün → iptal dışı kalemler (liste sorgusu)."""
    if kapsam_disi_durumu("teklif") is not None:
        return {}
    from app.services.analytics import icgoru as I
    from app.services.analytics.tasarruf import teklif_durumu, teklif_evrak_disi_siparisler, teklif_evrak_tipleri
    evrak = teklif_evrak_tipleri(conn)        # Tur 45-E: teklif alma oranı yalnız Ayarlar'daki evrak tiplerinde
    disi = teklif_evrak_disi_siparisler(conn, evrak)
    tq, out = {}, {}
    for pid, ks in urun_kalem.items():
        say = {"teklifli": 0, "onceki": 0, "olasi": 0, "teklifsiz": 0, "baglanamaz": 0, "evrak_disi": 0}
        kod = (urun.get(pid) or {}).get("code")
        for k in ks:
            if k["oid"] in disi:            # kapsam dışı evrak tipi: oranın paydasına girmez, sayılır
                say["evrak_disi"] += 1
                continue
            if k["cid"] not in tq:
                tq[k["cid"]] = I._teklifler(conn, k["cid"])
            T = tq[k["cid"]]
            if not T.satir:                 # firmanın teklif dökümü yok → sınanamaz (teklifsiz DEĞİL)
                say["baglanamaz"] += 1
                continue
            kd = {"item_id": k["item_id"], "order_id": k["oid"], "company_id": k["cid"], "product_id": pid,
                  "product_code": kod, "ub": k["ub"], "unit": k["ub"], "unit_price": k["up"], "quantity": k["q"],
                  "currency": k["cur"], "internal_req_key": k["rk"], "donem_tarihi": k["d"], "supplier_id": k["sid"]}
            neden, _, yol = T.bl.sinif_bagi(kd)
            c = teklif_durumu(neden, yol)
            if c in ("olasi", "teklifsiz") and yol != "pes_pese" and T.bl.bag(kd)[2] == "onceki":
                c = "onceki"
            say[c] += 1
        payda = len(ks) - say["baglanamaz"] - say["evrak_disi"]
        out[pid] = {"teklif_alma_orani": round(say["teklifli"] / payda * 100, 2) if payda > 0 else None,
                    "teklif_kalem": say["teklifli"], "teklif_onceki_kalem": say["onceki"],
                    "teklif_olasi_kalem": say["olasi"], "teklif_teklifsiz_kalem": say["teklifsiz"],
                    "teklif_baglanamaz_kalem": say["baglanamaz"],
                    **({"teklif_evrak_disi_kalem": say["evrak_disi"]} if evrak else {})}
    return out


def teklif_alma_kurali(conn) -> str:
    """TEKLIF_ALMA_KURALI + Tur 45-E evrak tipi kapsamı (kısıt yoksa kural aynen)."""
    from app.services.analytics.tasarruf import teklif_evrak_kurali, teklif_evrak_tipleri
    ek = teklif_evrak_kurali(teklif_evrak_tipleri(conn))
    return (f"{TEKLIF_ALMA_KURALI} · {ek}; kapsam dışı evrak tipindeki kalem paydaya girmez "
            "(teklif_evrak_disi_kalem)") if ek else TEKLIF_ALMA_KURALI


def _tek_tedarikci_nedeni(conn, tk: dict, flt: str, fp: list, tk_ids: set) -> dict:
    """Tek kaynak penceresinde tek BİLİNEN tedarikçiden alınan ama tek kaynak sayılmayan ürün → neden:
    'tek_siparis' (1 sipariş) / 'az_siparis' (en az sipariş şartının altında) / 'kur_yok' (harcama bilinemiyor) /
    'esik_alti' (harcama eşiğin altında). metrikler.tek_kaynak sınıflandırmasıyla aynı sıra."""
    if not tk.get("window"):
        return {}
    start, ref = tk["window"]
    b = tk["basis"]
    out = {}
    for r in conn.execute(f"""
        SELECT oi.product_id AS pid, COUNT(DISTINCT po.id) AS oc, COUNT(DISTINCT po.supplier_id) AS sc,
               SUM(CASE WHEN po.supplier_id IS NULL THEN 1 ELSE 0 END) AS no_sup, SUM({M.spend_sql()}) AS spend
        FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
        WHERE po.donem_tarihi > ? AND po.donem_tarihi <= ? {flt} AND oi.product_id IS NOT NULL AND {M.iptal_disi()}
        GROUP BY oi.product_id
    """, [start, ref] + list(fp)):
        if r["sc"] != 1 or r["no_sup"] or r["pid"] in tk_ids:
            continue
        if r["oc"] < b["min_orders"]:
            out[r["pid"]] = "tek_siparis" if r["oc"] == 1 else "az_siparis"
        elif r["spend"] is None:
            out[r["pid"]] = "kur_yok"
        elif r["spend"] < b["threshold_try"]:
            out[r["pid"]] = "esik_alti"
    return out


def _ozet(satirlar, payda) -> dict:
    """Karar cümlesinin sayıları (süzgeç kapsamında; arama/sekmeden bağımsız)."""
    a = [s for s in satirlar if s["abc_class"] == "A"]
    a_spend = sum(s["total_spend"] or 0 for s in a)
    en = {}
    for s in satirlar:
        for cur, v in (s["saving_by_currency"] or {}).items():
            if cur not in en or v > en[cur]["saving"]:
                en[cur] = {"product_id": s["product_id"], "name": s["name"], "code": s["code"],
                           "currency": cur, "saving": v}
    # Toplam ≤ 0 ya da yok → sınıflama yapılamadı: "0 A ürünü" değil, veri yok (kırmızı çizgi 1)
    siniflandi = bool(payda and payda > 0)
    return {
        "a_products": len(a) if siniflandi else None, "a_spend_try": a_spend if a else None,
        "a_share_pct": round(a_spend / payda * 100, 2) if (siniflandi and a) else None,
        "a_single_source": sum(1 for s in a if s["single_source"]) if siniflandi else None,
        "price_outliers": sum(1 for s in satirlar if s["deviation_state"] == "sapan"),
        "top_saving_by_currency": sorted(en.values(), key=lambda x: x["currency"]),
        "note": "fırsat para birimi başına ayrı; farklı para birimleri karşılaştırılmaz",
    }


def _sekmede(s: dict, sekme: str) -> bool:
    if sekme == "a_sinifi":
        return s["abc_class"] == "A"
    if sekme == "tek_kaynakli":
        return s["single_source"]
    if sekme == "fiyati_sapan":
        return s["deviation_state"] == "sapan"
    if sekme == "tasarruf":
        return bool(s["saving_by_currency"])
    if sekme == "kategorisiz":
        return s["category_id"] is None
    return True


def _siralama_anahtari(sort_by: str):
    alan = {"share": "total_spend"}.get(sort_by, sort_by)
    if alan in ("name", "code"):
        return lambda s: _tr_sira(s[alan]) if s[alan] not in (None, "") else None
    return lambda s: s[alan]


# Tur 64-A: liste araması ürün tablosunun katalog sütunlarında (görünen sütunlar; iç alanlar hariç)
_ARAMA_SUTUNLARI = frozenset(s.anahtar for s in TF.STANDART["urunler"])


def suz_ve_sirala(sonuc: dict, sekme: Optional[str] = None, search: Optional[str] = None,
                  supplier_id: Optional[int] = None, currency: Optional[str] = None,
                  sort_by: Optional[str] = None, sort_dir: Optional[str] = None, conn=None,
                  year: Optional[int] = None, company_id: Optional[int] = None, aralik=None):
    """(sıralı süzülmüş satırlar, sekme sayıları). Sekme sayıları arama/tedarikçi/para birimi süzgeciyle."""
    sekme = sekme or "tumu"
    if sekme not in SEKMELER:
        raise HTTPException(400, f"sekme şunlardan biri olmalı: {', '.join(SEKMELER)}")
    if sort_by is not None and sort_by not in SIRALAMA:
        raise HTTPException(400, f"sort_by şunlardan biri olmalı: {', '.join(SIRALAMA)}")
    rows = sonuc["rows"]
    if search and search.strip():
        # Tur 33-A: arama katlaması + virgüllü çoklu terim (VE) + ürün grubu adı (services/arama — tek yardımcı)
        terimler = ayristir(search)
        # Tur 64-A: görünen her sütun — satırın tüm düz değerleri (tutar/tarih/miktar Türkçe yazımla da; iç kimlik hariç)
        rows = [s for s in rows if metin_eslesir(terimler, s["name"], s["code"], s.get("category_name"), *satir_degerleri(s, _ARAMA_SUTUNLARI))]
    if currency and currency.strip():
        c = M.para_birimi(currency)
        rows = [s for s in rows if any(x["currency"] == c for x in s["currencies"])]
    if supplier_id is not None:
        flt, fp = _kalem_kapsami(None if aralik else year, company_id, aralik)
        ids = {r[0] for r in conn.execute(
            f"SELECT DISTINCT oi.product_id FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
            f"WHERE po.supplier_id = ? {flt}", [supplier_id] + fp)}
        rows = [s for s in rows if s["product_id"] in ids]
    counts = {k: sum(1 for s in rows if _sekmede(s, k)) for k in SEKMELER}
    rows = [s for s in rows if _sekmede(s, sekme)]
    alan = sort_by or "total_spend"
    ters = (sort_dir or ("asc" if alan in ("name", "code") else "desc")).lower() != "asc"
    key = _siralama_anahtari(alan)
    dolu = sorted((s for s in rows if key(s) is not None), key=lambda s: s["product_id"])
    dolu.sort(key=key, reverse=ters)
    bos = sorted((s for s in rows if key(s) is None), key=lambda s: s["product_id"])
    return dolu + bos, counts


def urun_serbest_alanlari(conn, rows: list) -> list:
    """Mesaj 30: ürün satırına ürün serbest alanları (`alan:<anahtar>`, field_registry varlık products). Değer SQL
    yoluyla AYNI normalleştirme (tablo_filtre.serbest_ifadesi: metin, boşluk kırpılmış, boş → None)."""
    alanlar = [k for k, _l, _v in TF.serbest_alanlar(conn, "urunler")]
    if not alanlar or not rows:
        return rows
    ex = {}
    for r in conn.execute("SELECT id, extra FROM products WHERE id IN (SELECT value FROM json_each(?))",
                          [json.dumps([r["product_id"] for r in rows if r.get("product_id") is not None])]):
        try:
            d = json.loads(r[1]) if r[1] else {}
        except (TypeError, ValueError):
            d = {}
        ex[r[0]] = d if isinstance(d, dict) else {}
    out = []
    for r in rows:
        d = ex.get(r.get("product_id"), {})
        ek = {}
        for k in alanlar:
            v = d.get(k)
            v = None if v is None or isinstance(v, (dict, list)) else TF.bosluk_kirp(str(v)) or None
            ek[TF.ALAN_ONEK + k] = v
        out.append({**r, **ek})
    return out


def urun_tf(conn, rows: list, tf, company_id=None):
    """Ürün listesi tablo filtresi — Python'da, tablo_filtre.uyar ile (SQL uçlarıyla AYNI kural).
    Dönüş: (süzülmüş satırlar, tablo_ozet, katalog, koşullar)."""
    kat, kosullar = TF.istek_kosullari(conn, "urunler", tf, company_id)
    rows = urun_serbest_alanlari(conn, rows)
    sec = TF.tf_python(rows, kosullar)
    return sec, TF.ozet_python(sec, len(rows), "urunler", kat), kat, kosullar


@router.get("/")
def list_products(
    year: Optional[int] = None,
    company_id: Optional[int] = None,
    sekme: Optional[str] = None,
    search: Optional[str] = Query(None, max_length=ARAMA_AZAMI),  # Tur 33-B: /api/ara ile aynı sınır (aşan 422)
    supplier_id: Optional[int] = None,
    currency: Optional[str] = None,
    sort_by: Optional[str] = None,
    sort_dir: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(100, ge=1, le=MAX_SAYFA),
    tf: Optional[List[str]] = Query(None, description="Tablo filtresi `sütun:koşul:değer` (tekrarlanabilir, VE). "
                                    "Sütunlar: GET /api/tablolar/urunler/sutunlar"),
    siralama: Optional[str] = Query(None, max_length=90, description="Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun; sort_by/sort_dir yerine)"),
    bas: Optional[str] = Query(None, max_length=10, description="Tarih aralığı başlangıcı YYYY-AA-GG (dönem tarihi, dahil); `bit` ile birlikte. Yıl yerine geçer"),
    bit: Optional[str] = Query(None, max_length=10, description="Tarih aralığı bitişi YYYY-AA-GG (dahil); `bas` ile birlikte"),
):
    """Ürün listesi (Tur 5 İş B). Sekme süzgeçleri SUNUCUDA (`sekme`); sekme sayıları tek istekte (`counts`).
    Tanımlar, eşikler, karşılaştırılamayan ürün sayısı ve nedeni `basis`'te. Tur 39 U2: `bas`/`bit` tarih aralığı
    (yıl yerine; kural basis.period.donem_kurali)."""
    year, company_id = secimde_suzgecsiz(year, company_id)          # 18G: seçim süzgeçten bağımsız
    aralik = aralik_coz(bas, bit)
    conn = get_db()
    try:
        if siralama:
            sort_by, sort_dir = TF.siralama_coz(TF.katalog_sozluk(conn, "urunler", False), siralama)
        sonuc = urun_listesi(conn, year, company_id, aralik)
        rows, counts = suz_ve_sirala(sonuc, sekme, search, supplier_id, currency, sort_by, sort_dir, conn,
                                     year, company_id, aralik)
        rows, tablo_ozet, _kat, _k = urun_tf(conn, rows, tf, company_id)
    finally:
        conn.close()
    basis = sonuc["basis"]
    basis["sekme"] = sekme or "tumu"
    basis["siralama"] = {"izinli": list(SIRALAMA), "secili": sort_by or "total_spend",
                         "bos_deger": "boş (veri yok) değerler yönden bağımsız en sonda"}
    basis["suzgec_notu"] = ("arama (ad/kod), tedarikçi ve para birimi süzgeci ürün kümesini daraltır; satırın "
                            "tutarları ve sapması değişmez (dönem/tarih aralığı + firma kapsamından)")
    start = (page - 1) * page_size
    yanit = {"total": len(rows), "page": page, "page_size": page_size, "counts": counts,
             "data": rows[start:start + page_size], "basis": basis, "tablo_ozet": tablo_ozet}
    kd = kapsam_disi_durumu("teklif")
    if kd is not None:   # sütun kuralı teklifleri gizliyor: tasarruf sekmesi "0 / gerçek sıfır" iddia etmez (Tur 5 F son tur)
        counts["tasarruf"] = None
        basis["ozet"]["top_saving_by_currency"] = None
        yanit["kapsam_disi"] = {"counts.tasarruf": kd, "basis.ozet.top_saving_by_currency": kd}
    return yanit


@router.get("/{product_id}/fiyat-gecmisi")
def urun_fiyat_gecmisi(
    product_id: int,
    bas: Optional[str] = Query(None, max_length=10, description="Tarih aralığı başlangıcı YYYY-AA-GG (dönem tarihi, dahil); `bit` ile birlikte"),
    bit: Optional[str] = Query(None, max_length=10, description="Tarih aralığı bitişi YYYY-AA-GG (dahil); `bas` ile birlikte"),
):
    """Ürün çekmecesi Fiyat geçmişi (Tur 7 M1 + M2): TÜM dönem, seri = firma × para birimi × ölçü birimi; 10× şüpheli
    ölçek dışı; değişim icgoru.onceki_alim (tek kaynak). Kurallar ve dayanak yanıtın `basis`'inde. Hesap:
    app/services/analytics/fiyat_gecmisi.py. Görünmeyen ürün → 404 (var olmayanla aynı yanıt).
    Tur 43 T1: `bas`/`bit` verilirse yalnız aralıktaki alımlar (Ürünler tarih aralığı / çekmece kapsamı); aralıksız birebir eski."""
    aralik = aralik_coz(bas, bit)
    conn = get_db()
    try:
        out = FG.urun_fiyat_gecmisi(conn, product_id, aralik)
        if out is not None:
            out["kalici_kural"] = _urun_kurallari(conn, product_id)
    finally:
        conn.close()
    if out is None:
        raise HTTPException(404, "Kayıt bulunamadı")
    return out


def _urun_kurallari(conn, product_id: int):
    """Tur 63-F (Mesaj 41 G): ürün çekmecesinin üst notu — "Fiyat ve tasarruf hesaplarından kural gereği hariç · kim ·
    ne zaman" + açıklama. Ürün kuralı (firma kapsamıyla) ve bu ürünün kalem kuralları; yoksa None (not yok).
    Fiyat geçmişi serisi DEĞİŞMEZ (ham alımlar görünür kalır — kural hesabı süzer, veriyi değil)."""
    from app.services import haric_tutma as HT
    kurallar = HT.etkin_kurallar(conn)
    if not kurallar:
        return None
    urun = [HT.kural_ozeti(k) for k in kurallar if k["duzey"] == "urun" and k["hedef_id"] == product_id]
    kalem_ids = [k["hedef_id"] for k in kurallar if k["duzey"] == "kalem"]
    kalem = []
    if kalem_ids:
        bu = {r[0] for r in conn.execute(
            "SELECT id FROM order_items WHERE product_id = ? AND id IN (SELECT value FROM json_each(?))",
            (product_id, json.dumps(kalem_ids)))}
        kalem = [HT.kural_ozeti(k) for k in kurallar if k["duzey"] == "kalem" and k["hedef_id"] in bu]
    if not urun and not kalem:
        return None
    return {"urun": urun, "kalem": kalem,
            "metin": "Fiyat ve tasarruf hesaplarından kural gereği hariç" if urun else
                     f"{len(kalem)} kalemi fiyat ve tasarruf hesaplarından kural gereği hariç",
            "kural": HT.KURAL_METNI}


@router.get("/{product_id}/teklifler")
def urun_teklifleri(
    product_id: int,
    company_id: Optional[int] = None,
    bas: Optional[str] = Query(None, max_length=10, description="Teklif tarihi aralığı başlangıcı YYYY-AA-GG (dahil); `bit` ile birlikte"),
    bit: Optional[str] = Query(None, max_length=10, description="Teklif tarihi aralığı bitişi YYYY-AA-GG (dahil); `bas` ile birlikte"),
):
    """Ürünün HAM teklif geçmişi (Tur 43 T1): tarih × tedarikçi × fiyat × birim × para birimi × miktar × talep no × vade
    (gün) × durum (kazandı / kaybetti / kazanan belirsiz / önceki teklif referansı / bağlanamadı) — alıma bağlanmamış
    teklifler dahil. Durum TEK teklif yolundan (tasarruf.TeklifBaglayici). Firma yetkisi + `company_id`; sütun kuralı
    teklifleri gizliyorsa `kapsam_disi`. Görünmeyen ürün → 404. Excel: /api/export/products/{id}/teklifler.xlsx."""
    from app.services.analytics.tasarruf import urun_teklif_gecmisi
    year, company_id = secimde_suzgecsiz(None, company_id)
    aralik = aralik_coz(bas, bit)
    conn = get_db()
    try:
        out = urun_teklif_gecmisi(conn, product_id, company_id, aralik)
    finally:
        conn.close()
    if out is None:
        raise HTTPException(404, "Kayıt bulunamadı")
    return out
