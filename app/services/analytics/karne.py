"""
Tedarikçi karnesi — 5 boyut, TEK hesap (Tur 4 M1b madde 5). `/api/analytics/supplier-scorecard` (tüm
tedarikçiler, sıralı) ve `/api/suppliers/{id}/scorecard` (tek tedarikçi) bu fonksiyonu kullanır.

Boyutlar (0–100; veri yoksa NULL + neden — varsayılan puan YOK, kırmızı çizgi 1):
- otif ("Tam teslim"; alan adı geriye uyum): tam teslim kalem (Tur 47 B: |gelen − sipariş| ÷ sipariş ≤ miktar toleransı)
  / teslim durumu bilinen kalem, termine bakmaz, iptal paydada değil
  (ortak otif_sql). Bilinen kalem yoksa null. "Zamanında ve tam" (termine göre OTIF) = zamaninda_pct, puana girmez.
- invoice: fatura durumu 'OK' kalem / fatura durumu bilinen kalem. Bilinen yoksa null.
- price_stability: aynı ürün + para birimi + ölçü birimi grubunda ≥2 fiyatı olan grupların değişim katsayısı
  (std/ortalama), kalem sayısıyla ağırlıklı ortalama; puan = (1 − min(cv, 1)) × 100. Farklı ürün ya da para
  biriminin fiyatları birbirine karıştırılmaz. Böyle grup yoksa null (eski kural: 100).
- speed: ortalama sipariş→stok günü (ortak süre kuralı 0..365); puan = (1 − ort / en yavaş ort) × 100, en
  yavaş = sıralamaya giren (≥2 siparişli) tedarikçiler içinde. Süresi olmayan tedarikçi null (eski: 50).
- trend: son 6 ay OTIF − önceki dönem OTIF, puan = 50 + fark (0..100). Son 6 ay veri tarihine göre
  (`ref_date_firma`: firma süzgecine uyar, yıl süzgecine uymaz; now() YOK). İki dönemden biri yoksa null
  (eski: 50 ya da yalnız son dönem OTIF'i).
TOPLAM: null OLMAYAN boyutların eşit ağırlıklı ortalaması; null boyut 0 ya da ortalama olarak sayılmaz.
Dolu boyut sayısı < KARNE_MIN_BOYUT ise toplam null (az boyutlu puan çok boyutluyla aynı sıraya konmaz).
"""
from collections import defaultdict
from typing import Optional

from app.filters import (po_filter, otif_sql, otif_n_sql, otif_missing_sql, lead_days_sql, lead_valid_sql,
                         lead_avg_sql, lead_negative_sql, talep_bag_join, talep_tarihi_sql)
from app.services.analytics import metrikler as M

KARNE_MIN_BOYUT = 3
ZAMANINDA_AZ_VERI = 10      # T15D: bu sayıdan az değerlendirilen kalemli "Zamanında" oranı "az veri" işaretlenir (renk yok)
ZAMANINDA_KURALI = ("Zamanında = termininde ve tam teslim edilen kalem / değerlendirilen kalem (içgörü gerçek OTIF, tek "
                    "tanım icgoru.termin_ozeti) · karne harfine/puanına KATILMAZ, ayrı sütundur · termini boş tedarikçi "
                    f"'veri yok' · {ZAMANINDA_AZ_VERI} kalemden az ise 'az veri'")
BOYUTLAR = ("otif_pct", "invoice_pct", "price_stability", "speed_score", "trend_score")
TREND_AY = 6
SERI_AY = 6

TOPLAM_KURALI = (f"toplam = dolu (null olmayan) boyutların eşit ağırlıklı ortalaması; null boyut 0 ya da "
                 f"ortalama sayılmaz; dolu boyut < {KARNE_MIN_BOYUT} ise toplam null ve sıralamaya girmez")
NEDENLER = {
    "otif_pct": "teslim durumu bilinen kalem yok",
    "invoice_pct": "fatura durumu bilinen kalem yok",
    "price_stability": "aynı ürün + para birimi + ölçü biriminde ≥2 fiyat yok",
    "speed_score": "geçerli onay (yoksa sipariş tarihi) → stok süresi yok (tarih boş ya da 0..365 gün dışı)",
    "trend_score_recent": (f"referans tarihinden (yıl seçiliyse o yılın süzgeçli son dönem tarihi, değilse veri tarihi) "
                           f"önceki {TREND_AY} ayda teslim durumu bilinen kalem yok"),
    "trend_score_older": (f"referans tarihinden {TREND_AY} ay öncesinde (seçili süzgeç içinde) teslim durumu "
                          f"bilinen kalem yok"),
}

_LEAD = lead_days_sql()    # Tur 47 A: termin başlangıcı (onay, yoksa sipariş tarihi) → stok girişi
# T17J: talep tarihi dosyadan, yoksa talep dökümünden. surec_ortalamalari_sql() kullanan sorgu FROM'una TALEP_TJ
# (talep_bag_join) ekler; tek siparişlik sorgu `tj=None` ile skaler biçimi alır (aynı kural)
TALEP_TJ = talep_bag_join()
_REQ = M.talep_siparis_gun_sql(talep_tarihi_sql(tj="tj"))     # Tur 47 G: T5 — talep → SİPARİŞ tarihi (tek tanım)
_INV = lead_days_sql(end="oi.invoice_date")
_INV_KNOWN = "(oi.invoice_status IS NOT NULL AND TRIM(oi.invoice_status) != '')"


def _cnt(cond: str) -> str:
    return f"COALESCE(SUM(CASE WHEN {cond} THEN 1 ELSE 0 END), 0)"


def surec_ortalamalari_sql(tj: Optional[str] = "tj") -> str:
    """Süreç ortalamaları (gün) + n — sipariş karnesi ve tedarikçi karnesi AYNI metni kullanır.
    `tj`: sorguda TALEP_TJ varsa onun adı (toplu biçim); None = tek siparişlik sorgu, skaler talep tarihi (T17J)."""
    req = _REQ if tj == "tj" else M.talep_siparis_gun_sql(talep_tarihi_sql(tj=tj))
    return f"""
        {lead_avg_sql(req)} AS avg_req_to_order_days, {_cnt(lead_valid_sql(req))} AS req_to_order_n,
        {lead_avg_sql(_LEAD)} AS avg_delivery_days, {_cnt(lead_valid_sql(_LEAD))} AS delivery_n,
        {_cnt(lead_negative_sql(_LEAD))} AS delivery_tutarsiz_tarih,
        {_cnt(f"{lead_valid_sql(_LEAD)} AND {M.onay_yok_sql()}")} AS delivery_onay_yok,
        {_cnt(f"{lead_valid_sql(_LEAD)} AND {M.termin_onaydan_once_sql()}")} AS delivery_termin_once,
        {lead_avg_sql(_INV)} AS avg_invoice_days, {_cnt(lead_valid_sql(_INV))} AS invoice_days_n,
        {otif_sql()} AS otif_pct, {otif_n_sql()} AS otif_n,
        100.0 * SUM(CASE WHEN oi.invoice_status = 'OK' THEN 1 ELSE 0 END)
            / NULLIF(SUM(CASE WHEN {_INV_KNOWN} THEN 1 ELSE 0 END), 0) AS invoice_pct,
        {_cnt(_INV_KNOWN)} AS invoice_n
    """


def _fiyat_istikrari(conn, flt, params):
    """sid → (puan, grup sayısı, kalem sayısı). Grup = ürün + para birimi + ölçü birimi, ≥2 fiyat."""
    gruplar = defaultdict(list)
    for r in conn.execute(f"""
        SELECT po.supplier_id AS sid, oi.product_id AS pid, {M.para_birimi_sql()} AS cur,
               {M.birim_sql()} AS unit, oi.unit_price AS p
        FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
        WHERE oi.unit_price > 0 AND oi.product_id IS NOT NULL AND po.supplier_id IS NOT NULL AND {M.IPTAL_DISI} {flt}
    """, params):
        gruplar[(r["sid"], r["pid"], r["cur"], r["unit"])].append(r["p"])
    acc = defaultdict(lambda: [0.0, 0, 0])      # sid → [Σ cv×n, Σ n, grup]
    for (sid, *_), ps in gruplar.items():
        if len(ps) < 2:
            continue
        avg = sum(ps) / len(ps)
        cv = (sum((p - avg) ** 2 for p in ps) / len(ps)) ** 0.5 / avg
        a = acc[sid]
        a[0] += min(cv, 1.0) * len(ps)
        a[1] += len(ps)
        a[2] += 1
    return {sid: (max(0, round((1 - a[0] / a[1]) * 100)), a[2], a[1]) for sid, a in acc.items()}


def karne(conn, year: Optional[int] = None, company_id: Optional[int] = None, min_siparis: int = 2) -> dict:
    """Tüm tedarikçilerin karnesi. Dönüş: {"rows": [...], "basis": {...}}. `rows` sıralı: toplam puana göre
    azalan (null toplam sonda); `eligible` = sipariş sayısı ≥ min_siparis (sıralama ve hız ölçeği bunlarla).
    Önbellekli (T17D hız): anahtar veri sürümü + yetki + süzgeç + min_siparis, sonuç kopya döner."""
    from app.services.analytics import icgoru as I
    return I.onbellekli("karne", I.suzgec_anahtari(year, company_id, min_siparis),
                        lambda: _karne_hesapla(conn, year, company_id, min_siparis))


def _karne_hesapla(conn, year: Optional[int] = None, company_id: Optional[int] = None, min_siparis: int = 2) -> dict:
    y_filter, y_params = po_filter(year, company_id, kalem=None)   # sipariş düzeyi (veri tarihi)
    # Tur 37-G: kalem toplayan sorgular kalem kapsamlı (kalem süzgecinde yalnız EŞLEŞEN kalem — Özet ile aynı küme);
    # veri tarihi (ref_date) sipariş düzeyinde kalır (kalem satırı yok)
    k_filter, k_params = po_filter(year, company_id, kalem="oi")
    # Trend ve aylık seri referansı (KAPI kararı, denetim M1b S1): yıl seçiliyse SEÇİLİ YILIN süzgeçli son onay
    # tarihi (geçmiş yıl seçilince trend o yılın son 6 ayına bakar); yıl yoksa ref_date_firma (firma süzgeci).
    ref = M.ref_date(conn, y_filter, y_params) if year else M.ref_date_firma(conn, company_id)
    cut = conn.execute("SELECT date(?, ?)", (ref, f"-{TREND_AY} months")).fetchone()[0] if ref else None
    # Son 6 ay / önceki dönem koşulları — tarih değerleri SQL'e bağlı parametreyle (CTE) girer
    recent = "(po.donem_tarihi > w.cut AND po.donem_tarihi <= w.ref)"
    older = "(po.donem_tarihi <= w.cut)"
    rows = conn.execute(f"""
        WITH w(cut, ref) AS (SELECT ?, ?)
        SELECT po.supplier_id AS supplier_id, s.name AS supplier_name,
               COUNT(oi.id) AS total_items, COUNT(DISTINCT po.id) AS order_count,
               SUM({M.spend_sql()}) AS total_spend,
               {_cnt(M.rate_missing_sql())} AS missing_rate_items,
               MAX(po.donem_tarihi) AS last_order_date,
               {otif_missing_sql()} AS missing_delivery_status,
               {surec_ortalamalari_sql()},
               {otif_sql(recent)} AS recent_otif, {otif_n_sql(recent)} AS recent_n,
               {otif_sql(older)} AS older_otif, {otif_n_sql(older)} AS older_n
        FROM purchase_orders po
        JOIN order_items oi ON oi.order_id = po.id
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        CROSS JOIN w {TALEP_TJ}
        WHERE po.supplier_id IS NOT NULL AND {M.IPTAL_DISI} {k_filter}   -- Tur 41 D: iptal kalem karneye girmez
        GROUP BY po.supplier_id
    """, [cut, ref] + k_params).fetchall()
    items = [dict(r) for r in rows]
    fiyat = _fiyat_istikrari(conn, k_filter, k_params)

    # Aylık OTIF serisi (referans tarihinden geriye 6 ay; yıl + firma süzgeci + yetki — trendle aynı kapsam)
    months, seri = [], {}
    if ref:
        months = [conn.execute("SELECT strftime('%Y-%m', date(?, 'start of month', ?))",
                               (ref, f"-{k} months")).fetchone()[0] for k in range(SERI_AY - 1, -1, -1)]
        f_flt, f_params = k_filter, k_params
        for r in conn.execute(f"""
            SELECT po.supplier_id AS sid, strftime('%Y-%m', po.donem_tarihi) AS m,
                   {otif_sql()} AS otif, {otif_n_sql()} AS n, {otif_missing_sql()} AS miss
            FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id
            WHERE po.supplier_id IS NOT NULL AND strftime('%Y-%m', po.donem_tarihi) >= ?
              AND po.donem_tarihi <= ? AND {M.IPTAL_DISI} {f_flt}
            GROUP BY po.supplier_id, m
        """, [months[0], ref] + f_params):
            seri[(r["sid"], r["m"])] = r

    eligible = [i for i in items if i["order_count"] >= min_siparis]
    leads = [i["avg_delivery_days"] for i in eligible if i["avg_delivery_days"] is not None]
    max_lead = max(leads) if leads else None
    nulls = {k: 0 for k in BOYUTLAR}
    for i in items:
        i["eligible"] = i["order_count"] >= min_siparis
        neden = {}
        for k in ("otif_pct", "invoice_pct"):
            if i[k] is None:
                neden[k] = NEDENLER[k]
        f = fiyat.get(i["supplier_id"])
        i["price_stability"] = f[0] if f else None
        i["price_groups"] = f[1] if f else 0
        i["price_items"] = f[2] if f else 0
        if f is None:
            neden["price_stability"] = NEDENLER["price_stability"]
        a = i["avg_delivery_days"]
        if a is None:
            i["speed_score"] = None
            neden["speed_score"] = NEDENLER["speed_score"]
        elif not max_lead:
            i["speed_score"] = 100          # sıralanan tüm tedarikçiler 0 günde teslim etmiş
        else:
            i["speed_score"] = max(0, min(100, round((1 - a / max_lead) * 100)))
        r, o = i["recent_otif"], i["older_otif"]
        if r is not None and o is not None:
            i["trend_score"] = max(0, min(100, round(50 + (r - o))))
        else:
            i["trend_score"] = None
            neden["trend_score"] = NEDENLER["trend_score_recent" if r is None else "trend_score_older"]
        dolu = [i[k] for k in BOYUTLAR if i[k] is not None]
        i["total_score_dims"] = len(dolu)
        i["total_score"] = round(sum(dolu) / len(dolu)) if len(dolu) >= KARNE_MIN_BOYUT else None
        i["null_reasons"] = neden
        i["otif_6m"] = [{"month": m, "otif_pct": seri[(i["supplier_id"], m)]["otif"] if (i["supplier_id"], m) in seri
                         else None,
                         "otif_n": seri[(i["supplier_id"], m)]["n"] if (i["supplier_id"], m) in seri else 0,
                         "missing_delivery_status": seri[(i["supplier_id"], m)]["miss"]
                         if (i["supplier_id"], m) in seri else 0} for m in months]
        if i["eligible"]:
            for k in BOYUTLAR:
                nulls[k] += i[k] is None

    _zamaninda_ekle(conn, items, year, company_id)
    items.sort(key=lambda x: (x["total_score"] is None, -(x["total_score"] or 0), -(x["total_spend"] or 0),
                              x["supplier_id"]))
    rank = 0
    for i in items:
        if i["eligible"] and i["total_score"] is not None:
            rank += 1
            i["rank"] = rank
        else:
            i["rank"] = None
    basis = {
        "reference_date": ref,
        "reference_rule": ("yıl seçiliyse seçili yıl + firma süzgecindeki en son dönem tarihi; yıl seçili değilse "
                           + M.REF_KURALI),
        "trend_window": {"recent": [cut, ref], "older_until": cut, "months": TREND_AY},
        "otif_6m_months": months,
        "otif_6m_note": ("aylık OTIF: referans tarihinden geriye 6 ay, yıl + firma süzgecine uyar; o ay durumu "
                         "bilinen kalem yoksa null"),
        "min_orders_for_ranking": min_siparis,
        "speed_scale_max_avg_days": max_lead,
        "total_score_rule": TOPLAM_KURALI,
        "min_dims_for_total": KARNE_MIN_BOYUT,
        "dimension_rules": {
            "otif_pct": "Tam teslim: OK / teslim durumu bilinen kalem (termine bakmaz, iptal hariç)",
            "invoice_pct": "fatura 'OK' / fatura durumu bilinen kalem",
            "price_stability": "ürün+para birimi+birim grubunda (≥2 fiyat) kalem ağırlıklı değişim katsayısı; (1−cv)×100",
            "speed_score": ("(1 − ort. onay→stok günü / sıralamadaki en yavaş ort.) × 100 · " + M.TANIM_TERMIN_BASLANGIC),
            "trend_score": f"50 + (son {TREND_AY} ay OTIF − önceki dönem OTIF), 0..100",
        },
        "null_reasons": NEDENLER,
        "kur_kurali": M.KUR_KURALI,
        "suppliers_total": len(items),
        "eligible_suppliers": len(eligible),
        "null_dimension_counts_eligible": nulls,
        "total_score_null_eligible": sum(1 for i in eligible if i["total_score"] is None),
        "zamaninda_kurali": ZAMANINDA_KURALI,
        "zamaninda_az_veri_esik": ZAMANINDA_AZ_VERI,
    }
    return {"rows": items, "basis": basis}


def _zamaninda_ekle(conn, items, year, company_id):
    """T15D (Mesaj 14 N2): tedarikçi başına Zamanında (gerçek OTIF) — toplam puana/harfe GİRMEZ (BOYUTLAR dışında).
    Veri tarihi Özet 'Zamanında' ile aynı (ref_date_firma). Termini boş tedarikçi: değer null + neden (0 değil)."""
    from app.services.analytics import icgoru as I
    ref = M.ref_date_firma(conn, company_id)
    tol = M.miktar_toleransi(conn)          # Tur 47 B: OTIF'in "tam"ı — Özet ile aynı tolerans
    grup = defaultdict(list)
    for k in I.kapsam_kalemleri(conn, year, company_id):
        if k["supplier_id"] is not None:
            grup[k["supplier_id"]].append(k)
    for i in items:
        ks = grup.get(i["supplier_id"], [])
        o = I.termin_ozeti(ks, ref, tol)
        n = o["degerlendirilen"]
        termin = any(I._iso(k.get("promised_date")) is not None for k in ks)
        i["zamaninda_pct"] = o["otif_pct"]
        i["zamaninda_n"] = n
        i["zamaninda_neden"] = None if n else ("termin yüklenmedi" if not termin else "değerlendirilebilir kalem yok")
        i["zamaninda_az_veri"] = 0 < n < ZAMANINDA_AZ_VERI
