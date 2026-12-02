"""
Analytics endpoint'leri — tüm hesaplamalar Python'da, frontend sadece render eder.

Dayanak (basis) sözleşmesi — kırmızı çizgi 1 "Pano yalan söylemez":
- Her GET ucu, hesaba giren kayıt sayısını ve DIŞLANAN kayıtları sebebiyle bildirir.
- Sözlük (dict) dönen uçlarda: gövdede `basis` anahtarı.
- Liste dönen uçlarda: gövde biçimi AYNEN korunur (mevcut arayüz kırılmaz); dayanak
  `X-Basis` yanıt başlığında JSON olarak taşınır.
- Basis sayıları, metrikle AYNI FROM/JOIN/WHERE metninden (`frm` değişkeni) üretilir.
- Hesap davranışı DEĞİŞTİRİLMEZ; "sessiz sıfır" (veri yokken 0/varsayılan dönen) yerler
  yalnız sayılır.
"""
import json
from fastapi import APIRouter, Response, Query
from typing import Optional
from datetime import datetime, date
from collections import Counter, defaultdict
import statistics
from app.database import get_db
from app.services.analytics import metrikler as M
from app.services.analytics.metrikler import spend_sql, rate_missing_sql, KUR_KURALI
from app.services.analytics import uyum as uyum_svc
from app.services.analytics.veri_tazeligi import firma_tazeligi
from app.filters import (po_filter, kalem_suzgec_sql, aktif_alanlar, aralik_coz, DONEM_KURALI, secimde_suzgecsiz, otif_sql, otif_n_sql, otif_missing_sql, lead_days_sql,
                         lead_valid_sql, lead_avg_sql, lead_ok, lead_negatif, lead_negative_sql, LEAD_MAX_DAYS,
                         TUTARSIZ_TARIH_KURALI, talep_tarihi_sql, talep_eden_sql,
                         talep_kaynagi_say, talep_kaynak_sql, talep_bag_join,
                         TALEP_TURETME_KURALI, cevirme_gun_sql, CEVIRME_KURALI)

# T17J: talep tarihi / talep eden = dosya değeri, yoksa talep dökümü (Talep No bağı, aynı firma) — toplu biçim:
# sorgu FROM'una {_TJ} eklenir (sipariş başına tek türetme, app.filters.talep_bag_join)
_TJ = talep_bag_join()
_TALEP_T = talep_tarihi_sql(tj="tj")
_TALEP_E = talep_eden_sql(tj="tj")
_CEVIRME = cevirme_gun_sql(tj="tj")   # T24A: çevirme gün — tarihlerden, yoksa hazır sütun (CEVIRME_KURALI)

# Tur 47 A (T1/T5): süre başlangıcı TEK yerden — onay tarihi, yoksa sipariş tarihi (metrikler.termin_baslangic_sql).
# "Talep→Sipariş" fazı adıyla aynı: talep tarihi → SİPARİŞ tarihi (eskiden talep → onay; ad/hesap uyuşmuyordu).
_BAS = M.termin_baslangic_sql()
_REQ_TO_ORDER = f"CAST({M.talep_siparis_gun_sql(_TALEP_T)} AS INTEGER)"     # Tur 47 G: T5 tek tanım (metrikler)
REQ_TO_ORDER_KURALI = M.TANIM_TALEP_SIPARIS
_LEAD = lead_days_sql()          # termin başlangıcı (onay, yoksa sipariş tarihi — Tur 47 A) → stok girişi (gün)

router = APIRouter()


# ─── Dayanak (basis) yardımcıları ────────────────────────────────────────────

_SPEND = spend_sql()   # kur çevrimli; kur yoksa NULL (app.services.analytics.metrikler)
_NON_LOCAL = M.yerel_degil_sql()   # para birimi normalleştirmesi tek kuraldan (metrikler, TRIM+UPPER)


def _cnt(cond: str) -> str:
    """Koşula uyan satır sayısı; hiç satır yoksa 0 (sayaç için 0 doğru cevaptır)."""
    return f"COALESCE(SUM(CASE WHEN {cond} THEN 1 ELSE 0 END), 0)"


# Harcama metriklerinin ortak dayanağı. LEFT JOIN'li sorgularda oi.id NULL satırlar sayılmaz.
# Tur 15B: kalem / sipariş SAYISI iptal kalem dışıdır (IPTAL_DISI tek tanım; iptal kalem harcama değil — spend_sql 0);
# iptal kalem ve yalnız iptal kalemli sipariş ayrı sayılır (iptal_items / iptal_orders — sayının dayanağı).
_SPEND_BASIS_COLS = f"""
    {_cnt(f"oi.id IS NOT NULL AND {M.IPTAL_DISI}")}                           AS item_count,
    COUNT(DISTINCT CASE WHEN oi.id IS NOT NULL AND {M.IPTAL_DISI} THEN po.id END) AS order_count,
    {_cnt(f"oi.id IS NOT NULL AND NOT {M.IPTAL_DISI}")}                       AS iptal_items,
    COUNT(DISTINCT CASE WHEN oi.id IS NOT NULL THEN po.id END)
      - COUNT(DISTINCT CASE WHEN oi.id IS NOT NULL AND {M.IPTAL_DISI} THEN po.id END) AS iptal_orders,
    {_cnt(f"oi.id IS NOT NULL AND {M.IPTAL_DISI} AND oi.amount_excl_tax IS NULL")} AS missing_amount,
    {_cnt(f"oi.id IS NOT NULL AND {M.IPTAL_DISI} AND {_NON_LOCAL}")}          AS non_try_items,
    {_cnt(f"oi.id IS NOT NULL AND {_NON_LOCAL} AND {rate_missing_sql()}")}
                                                                              AS missing_rate,
    {M.harcama_toplam_sql()}                                                  AS spend_total
"""

# Ürün/kategori kırılımlı uçlar (products p + product_categories pc JOIN'li sorgular).
_CATEGORY_BASIS_COLS = f"""
    {_cnt("oi.id IS NOT NULL AND pc.id IS NULL")}                             AS uncategorized_items,
    SUM(CASE WHEN pc.id IS NULL THEN {_SPEND} END)                            AS uncategorized_spend,
    {_cnt("oi.id IS NOT NULL AND p.id IS NULL")}                              AS unknown_product_items
"""


def _period(year, company_id) -> dict:
    return {"year": year, "company_id": company_id}


def _row(conn, sql: str, params) -> dict:
    r = conn.execute(sql, params).fetchone()
    return dict(r) if r else {}


def _group_stats(conn, frm: str, group_by: str, params) -> dict:
    """GROUP BY + HAVING total_spend > 0 kalıbında kaç grup/kalem dışarıda kaldı."""
    return _row(conn, f"""
        SELECT COUNT(*)                                                   AS groups,
               {_cnt("ts > 0")}                                           AS positive_spend_groups,
               {_cnt("ts IS NULL")}                                       AS null_spend_groups,
               COALESCE(SUM(CASE WHEN ts IS NULL OR ts <= 0 THEN n ELSE 0 END), 0)
                                                                          AS nonpositive_group_items
        FROM (SELECT SUM({_SPEND}) AS ts, COUNT(oi.id) AS n {frm} GROUP BY {group_by})
    """, params)


def _basis_header(response: Response, basis: dict) -> None:
    """Liste dönen uçlar: gövde biçimi korunur, dayanak `X-Basis` başlığında (ASCII JSON)."""
    response.headers["X-Basis"] = json.dumps(basis, ensure_ascii=True, separators=(",", ":"), default=str)


def _sum_or_none(vals):
    vals = [v for v in vals if v is not None]
    return sum(vals) if vals else None


# ─── Şirket Listesi ──────────────────────────────────────────────────────────

@router.get("/companies")
def list_companies(response: Response, year: Optional[int] = None, company_id: Optional[int] = None):
    """Firma listesi + sipariş sayısı/harcama. Tur 22-D: `year`/`company_id` verilirse sayılar o kapsamdan (po_filter,
    siparişin JOIN koşulunda — kapsam dışı firma satırı kalır, sayısı 0/null); parametre yoksa tüm dönem (geri uyum)."""
    kapsamli = bool(year or company_id)
    flt, fp = po_filter(year, company_id) if kapsamli else ("", [])
    # Tur 37-G: kalem düzeyi süzgeç kalem JOIN'inde (yalnız eşleşen kalem; Özet ile aynı küme)
    kf, kp = kalem_suzgec_sql() if kapsamli else ("", [])
    fp = list(fp) + kp
    conn = get_db()
    frm = f"""
        FROM companies c
        LEFT JOIN purchase_orders po ON po.company_id = c.id {flt}
        LEFT JOIN order_items oi ON oi.order_id = po.id {kf}
    """
    rows = conn.execute(f"""
        SELECT c.id, c.name, c.code,
               {M.siparis_sayisi_sql()} AS order_count,      -- Tur 17 H2: iptal dışı (Özet ile aynı sayım)
               {M.harcama_toplam_sql()} AS total_spend
        {frm}
        GROUP BY c.id
        ORDER BY total_spend DESC NULLS LAST
    """, fp).fetchall()
    b = _row(conn, f"SELECT COUNT(DISTINCT c.id) AS company_count, {_SPEND_BASIS_COLS} {frm}", fp)
    b["companies_without_items"] = _row(conn, f"""
        SELECT COUNT(*) AS n FROM (SELECT COUNT(oi.id) AS k {frm} GROUP BY c.id) WHERE k = 0
    """, fp)["n"]
    conn.close()
    result = [dict(r) for r in rows]
    b["companies_null_spend"] = sum(1 for r in result if r["total_spend"] is None)
    b["filter_applied"] = kapsamli  # Tur 22-D: parametre yoksa tüm zamanlar
    b["kapsam"] = {"year": year, "company_id": company_id}
    _basis_header(response, b)
    return result


# ─── Tesis listesi (Tur 77) ──────────────────────────────────────────────────

@router.get("/tesisler")
def list_tesisler(year: Optional[int] = None, company_id: Optional[int] = None):
    """Tesis listesi + kapsamdaki sipariş/kalem/harcama. Kimlik `tesis_id`; etiket firma koduyla (`tesis_etiket_sql`), çıplak
    tesis kodu kimlik değildir. Sayılar iç sorguda tesis başına toplanır: `tesisler` üstüne LEFT JOIN + süzgeç, kapsamda
    kalemi olmayan tesisi düşürürdü. Kapı kapalıyken liste boş, `boyut_acik` false; yine de 200 + dayanak."""
    year, company_id = secimde_suzgecsiz(year, company_id)
    flt, fp = po_filter(year, company_id, kalem="oi")
    conn = get_db()
    try:
        acik = tesis_svc.boyut_acik(conn)
        rows = []
        if acik:
            firma, firma_p = (" AND t.company_id = ?", [company_id]) if company_id else ("", [])
            rows = [dict(r) for r in conn.execute(f"""
                SELECT t.id AS tesis_id, t.company_id, c.code AS company_code, c.name AS company_name, t.tesis_kodu,
                       t.name AS tesis_adi, {tesis_svc.tesis_etiket_sql('t', 'c')} AS tesis,
                       COALESCE(x.item_count, 0) AS item_count, COALESCE(x.order_count, 0) AS order_count, x.total_spend,
                       COALESCE(x.kur_yok, 0) AS kur_yok, COALESCE(x.missing_amount, 0) AS missing_amount,
                       COALESCE(x.karisik_order_count, 0) AS karisik_order_count, x.son_veri
                FROM tesisler t JOIN companies c ON c.id = t.company_id
                LEFT JOIN (SELECT oi.tesis_id AS tid, COUNT(CASE WHEN {M.IPTAL_DISI} THEN oi.id END) AS item_count,
                                  COUNT(DISTINCT CASE WHEN {M.IPTAL_DISI} THEN po.id END) AS order_count,
                                  COUNT(DISTINCT CASE WHEN {M.IPTAL_DISI} AND po.tesis_durumu = 'karisik' THEN po.id END) AS karisik_order_count,
                                  MAX(CASE WHEN {M.IPTAL_DISI} THEN po.donem_tarihi END) AS son_veri,
                                  {M.harcama_toplam_sql()} AS total_spend,
                                  {_cnt(f"{_NON_LOCAL} AND {rate_missing_sql()}")} AS kur_yok,
                                  {_cnt(f"{M.IPTAL_DISI} AND oi.amount_excl_tax IS NULL")} AS missing_amount
                           FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
                           WHERE oi.tesis_id IS NOT NULL {flt} GROUP BY oi.tesis_id) x ON x.tid = t.id
                WHERE 1=1 {firma}
                ORDER BY c.code, t.tesis_kodu
            """, list(fp) + firma_p).fetchall()]
        basis = {"period": _period(year, company_id), "boyut_acik": acik, "tesis_count": len(rows),
                 "tesis_without_items": sum(1 for r in rows if not r["item_count"]),
                 "tesis_kapsama": _tesis_kapsama(conn, flt, fp),
                 "null_value_means": "veri yok (0 degil)",
                 "rule": "atanmamis kalem hicbir tesise sayilmaz; satirlar ve kapsama iptal disi (tum_veri ham sayim, iptal "
                         "dahil); kur yok ve tutar yok kalem harcamaya girmez, satirda kur_yok/missing_amount; etiket firma "
                         "kodu + tesis kodu"}
        if acik:
            d = _row(conn, f"SELECT {_SPEND_BASIS_COLS} FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                           f"WHERE oi.tesis_id IS NOT NULL {flt}", fp)
            basis.update(d, kur_yok=d["missing_rate"])
    finally:
        conn.close()
    return {"tesisler": rows, "basis": basis}


# ─── Özet / KPI'lar ──────────────────────────────────────────────────────────

@router.get("/kpis")
def get_kpis(year: Optional[int] = None, company_id: Optional[int] = None):
    conn = get_db()
    y_filter, y_params = po_filter(year, company_id, kalem="oi")

    row = conn.execute(f"""
        SELECT
            -- Tur 15B: sipariş sayısı iptal kalem dışı (kalemsiz sipariş başlığı sayılır; yalnız iptal kalemli
            -- sipariş sayılmaz, basis.iptal.siparis'te ayrı)
            {M.siparis_sayisi_sql()}                                        AS order_count,
            COUNT(DISTINCT po.supplier_id)                                  AS supplier_count,
            {M.harcama_toplam_sql()}                                        AS total_spend,
            {otif_sql()}                                                    AS otif_pct,
            {lead_avg_sql(_LEAD)}                                           AS avg_lead_time,
            COUNT(DISTINCT CASE WHEN s.is_group_co=0 THEN po.supplier_id END) AS ext_supplier_count,
            COUNT(DISTINCT CASE WHEN s.is_group_co=1 THEN po.supplier_id END) AS grp_supplier_count,
            -- dayanak (basis) — yukarıdaki KPI'larla AYNI FROM/JOIN/WHERE
            {_cnt(f"oi.id IS NOT NULL AND {M.IPTAL_DISI}")}                 AS b_item_count,
            {_cnt(f"oi.id IS NOT NULL AND NOT {M.IPTAL_DISI}")}             AS b_iptal_items,
            COUNT(DISTINCT po.id)                                           AS b_order_all,
            MIN(po.donem_tarihi)                                          AS b_date_min,
            MAX(po.donem_tarihi)                                          AS b_date_max,
            {_cnt(lead_valid_sql(_LEAD))}                                   AS b_lead_n,
            {_cnt(lead_negative_sql(_LEAD))}                                AS b_lead_negative,
            {_cnt(f"{_LEAD} > {LEAD_MAX_DAYS}")}                            AS b_lead_over_max,
            SUM(CASE WHEN oi.id IS NOT NULL AND oi.stock_entry_date IS NULL
                     THEN 1 ELSE 0 END)                                    AS b_lead_missing_stock,
            -- Tur 47 A: başlangıç = onay ?? sipariş tarihi; yedek sayacı + termin onaydan önce + başlangıçsız (sessiz değil)
            {_cnt(f"oi.stock_entry_date IS NOT NULL AND {M.termin_baslangic_sql()} IS NULL")} AS b_lead_missing_start,
            {M.sure_sayaclari_sql(lead_valid_sql(_LEAD))},
            {otif_n_sql()}                                                  AS b_otif_n,
            {otif_missing_sql()}                                            AS b_otif_missing_status,
            -- Tur 17 H2: harcama dayanağı iptal kalem dışı (companies/trend basis ile aynı sayım)
            SUM(CASE WHEN oi.id IS NOT NULL AND {M.IPTAL_DISI} AND oi.amount_excl_tax IS NULL
                     THEN 1 ELSE 0 END)                                    AS b_spend_missing_amount,
            SUM(CASE WHEN oi.id IS NOT NULL AND {M.IPTAL_DISI} AND {_NON_LOCAL}
                     THEN 1 ELSE 0 END)                                    AS b_spend_non_try,
            SUM(CASE WHEN oi.id IS NOT NULL AND {rate_missing_sql()}
                     THEN 1 ELSE 0 END)                                    AS b_spend_missing_rate,
            COUNT(CASE WHEN {M.IPTAL_DISI} THEN oi.amount_excl_tax END)   AS b_spend_n
        FROM purchase_orders po
        LEFT JOIN order_items oi ON oi.order_id = po.id
        LEFT JOIN suppliers s    ON s.id = po.supplier_id
        WHERE 1=1 {y_filter}
    """, y_params).fetchone()

    # HHI — tedarikçi konsantrasyonu
    supplier_shares = conn.execute(f"""
        SELECT po.supplier_id, SUM({_SPEND}) AS spend
        FROM purchase_orders po JOIN order_items oi ON oi.order_id=po.id
        WHERE 1=1 {y_filter}
        GROUP BY po.supplier_id
    """, y_params).fetchall()
    # T27A: kur yok yüzünden toplama girmeyen tutar, para birimi cinsinden (TEK yardımcı; sayaç b_spend_missing_rate ile aynı küme)
    kur_yok = (M.kur_yok_tutar(conn, f"FROM purchase_orders po LEFT JOIN order_items oi ON oi.order_id = po.id "
                                     f"WHERE 1=1 {y_filter}", y_params)
               if row["b_spend_missing_rate"] else [])
    # Tur 94-E: grup içi alım (katalog "grup_ici_alim" → Özet) — tek yardımcı, harcamadan ÇIKARILMAZ; ölçülemezse deger None
    from app.services.analytics.grup_ici import grup_ici_alim_tutari
    grup_ici = grup_ici_alim_tutari(conn, year, company_id)
    conn.close()

    # Veri yokken (tutarı dolu / kuru olan kalem yok) toplam harcama NULL = "veri yok", 0 DEĞİL (Tur 4 M1)
    total_spend = float(row["total_spend"]) if row["total_spend"] is not None else None
    hhi = 0.0
    if total_spend is not None and total_spend > 0:
        for sr in supplier_shares:
            share = (float(sr["spend"] or 0) / total_spend) * 100
            hhi += share ** 2

    # Dayanak (basis) — her KPI hangi veriden/kaç kayıttan hesaplandı (kırmızı çizgi 1).
    basis = {
        "period": {"year": year, "company_id": company_id},
        "date_range": {"min": row["b_date_min"], "max": row["b_date_max"]},
        "order_count": row["order_count"],
        "item_count": row["b_item_count"],
        # Tur 15B: iptal kalem sayılardan ayrı (ana sayı iptal dışı) — yalnız iptal kalemli sipariş + iptal kalem
        "iptal": {"siparis": row["b_order_all"] - row["order_count"], "kalem": row["b_iptal_items"],
                  "kural": M.TANIM_IPTAL_SAYIM},
        "avg_lead_time": {
            "n": row["b_lead_n"],
            "missing_stock_date": row["b_lead_missing_stock"],
            "missing_start_date": row["b_lead_missing_start"],
            "excluded_negative": row["b_lead_negative"],
            f"excluded_over_{LEAD_MAX_DAYS}": row["b_lead_over_max"],
            **M.sure_dayanagi(row["onay_yok_kalem"], row["termin_onaydan_once_kalem"]),
        },
        "otif_pct": {
            # payda = teslim durumu BİLİNEN kalem; boş durum paydadan çıkar (ortak kural, app.filters)
            "n": row["b_otif_n"],
            "missing_delivery_status": row["b_otif_missing_status"],
        },
        "total_spend": {
            "missing_amount": row["b_spend_missing_amount"],
            "non_try_items": row["b_spend_non_try"],
            "missing_rate": row["b_spend_missing_rate"],
            # T27A (geri uyumlu ek alan): hariç kalan tutar, KENDİ para biriminde; TL karşılığı verilmez (kur yok)
            "kur_yok_tutar": kur_yok,
            # tutarı dolu kalem sayısı; 0 ise total_spend=0 "veri yok" demektir (sessiz sıfır)
            "n": row["b_spend_n"],
            "zero_because_no_data": row["total_spend"] is None,   # ad geriye uyum (web); değer artık null
            "kur_kurali": KUR_KURALI,
        },
        "hhi": {
            "supplier_groups": len(supplier_shares),
            "null_spend_groups": sum(1 for sr in supplier_shares if sr["spend"] is None),
            "zero_because_no_spend": not (total_spend is not None and total_spend > 0),
        },
    }

    public_row = {k: row[k] for k in row.keys() if not k.startswith("b_")}
    return {
        **public_row,
        "hhi": round(hhi, 1) if total_spend is not None and total_spend > 0 else None,
        "total_spend": total_spend,
        "grup_ici": {k: grup_ici[k] for k in ("deger", "durum", "neden")},
        "basis": basis,
    }


# ─── Aylık trend ─────────────────────────────────────────────────────────────

def _donemsiz_kalem(conn, company_id, kosul: str = "1") -> int:
    """T24A — dışarıda kalan: DÖNEM tarihi boş (onay da sipariş tarihi de yok) kalem. YIL SÜZGECİ UYGULANMAZ: bu kalemler
    hiçbir yıla düşmez; yıl seçiliyken de sayılır (eskiden yıl süzgeci içinde sayıldığı için her zaman 0 — sessiz).
    Firma, yetki, alan süzgeci ve seçim uygulanır (po_filter, yıl hariç)."""
    flt, prm = po_filter(None, company_id, kalem="oi")
    return _row(conn, f"""
        SELECT COUNT(oi.id) AS n FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id
        WHERE po.donem_tarihi IS NULL AND {kosul} {flt}
    """, prm)["n"]


@router.get("/nakliye")
def nakliye(year: Optional[int] = None, company_id: Optional[int] = None, ayrisan: bool = False):
    """Veri girişi (Mesaj 29 §2.4): nakliye harcaması tedarikçi / firma / kategori, mal tutarına oran, eğilim, ayrı
    nakliyesi görünmeyen tedarikçiler ("dahil olabilir, bilinmiyor"). Nakliye kalemi = Ayarlar kuralı (yoksa kural
    tanımlı değil, 0 TL değil). Kapsam: po_filter (firma yetkisi + yıl/firma + alan süzgeçleri, kalem düzeyi)."""
    from app.auth import kapsam_disi_durumu
    from app.filters import aktif_alanlar
    from app.routers.quotes import _suzgece_uyan_talepler, _tesis_uyan_teklifler
    from app.services.analytics import nakliye as N
    flt, prm = po_filter(year, company_id, kalem="oi")
    conn = get_db()
    try:
        out = N.nakliye_analizi(conn, flt, prm)
        # Mesaj 29 (m29b): tekliflerde yükleme tipi — teklif karşılaştırma ile aynı kapsam (firma + teklif yılı + alan
        # süzgecine uyan talepler); tedarikçi satırlarına "teklifte" sayımı
        # sütun kuralı teklifleri gizliyorsa "0 teklif" iddia edilmez: null + kapsam_disi (Tur 5 F B1/B2 kuralı)
        if (kd := kapsam_disi_durumu("teklif")) is not None:
            ty = {"teklif": None, "bilinen": None, "veri_yok": True, "dagilim": [], "kapsam_disi": kd, "tedarikci": {}}
        else:
            # Tur 77: tesis süzgeci teklif satırının kendi tesisine bakar (teklif ekranıyla aynı kural); öteki alanlar sipariş üzerinden
            alanlar = aktif_alanlar()
            ty = N.teklif_yukleme_dagilimi(conn, year, company_id,
                                           _suzgece_uyan_talepler(conn, company_id, tuple(s for s in alanlar if s.alan != "tesis")),
                                           _tesis_uyan_teklifler(conn, alanlar))
        ted = ty.pop("tedarikci")
        for x in out["tedarikci"] + ((out.get("ayri_nakliyesiz_tedarikci") or {}).get("ilk") or []):
            x["teklif_yukleme"] = ted.get(x["supplier_id"]) or None
        out["teklif_yukleme"] = ty
        # Sipariş Yükleme Tipi (2026-10-04): siparişlerde dağılım — sipariş ucu ile aynı kapsam (po_filter, kalem düzeyi)
        out["siparis_yukleme"] = N.siparis_yukleme_dagilimi(conn, flt, prm)
        # m29c: hazır rapor "en ucuz fiyat toplam maliyette en ucuz değildi" — yalnız istenince (sipariş başına pop-up)
        if ayrisan:
            out["ayrisan"] = ({"satirlar": None, "incelenen": None, "ayrisiyor": None, "karsilastirilamaz": None,
                               "ayni": None, "veri_yok": True, "kapsam_disi": kd,
                               "neden": "teklifler veri yetkinizin dışında", "kural": N.EN_UCUZ_AYRISAN_KURALI}
                              if kd is not None else N.en_ucuz_ayrisan(conn, flt, prm))
        return out
    finally:
        conn.close()


@router.get("/monthly-trend")
def monthly_trend(response: Response, year: Optional[int] = None, company_id: Optional[int] = None):
    conn = get_db()
    y_filter, y_params = po_filter(year, company_id, kalem="oi")
    frm = f"""
        FROM purchase_orders po
        JOIN order_items oi ON oi.order_id = po.id
        WHERE po.donem_tarihi IS NOT NULL {y_filter}
    """
    rows = conn.execute(f"""
        SELECT
            strftime('%Y-%m', po.donem_tarihi) AS month,
            {M.harcama_toplam_sql()}  AS total_spend,
            {M.siparis_sayisi_sql()}  AS order_count,   -- Tur 15B/17 H2: iptal dışı (tek sayım yardımcısı)
            {_cnt(M.IPTAL_DISI)}                AS item_count,
            {_cnt(f"NOT {M.IPTAL_DISI}")}       AS iptal_items,
            SUM(CASE WHEN oi.amount_excl_tax IS NULL THEN 1 ELSE 0 END) AS missing_amount
        {frm}
        GROUP BY month HAVING {_cnt(M.IPTAL_DISI)} > 0   -- Tur 41 D: yalnız iptal kalemli ay satır değil
        ORDER BY month
    """, y_params).fetchall()
    b = _row(conn, f"SELECT {_SPEND_BASIS_COLS} {frm}", y_params)
    b["excluded_missing_donem_tarihi"] = _donemsiz_kalem(conn, company_id)
    conn.close()
    b["period"] = _period(year, company_id)
    _basis_header(response, b)
    return [dict(r) for r in rows]


def _kapsam_tedarikci_sayisi(conn, year, company_id, items) -> None:
    """Tur 90 (M.KAPSAM_HESAP_KURALI): satırın `supplier_count`'u ürünün hiçbir alan süzgeci uygulanmadan tedarikçi sayısı —
    süzgeç öbür tedarikçiyi gizleyip "tek tedarikçi" göstermesin; süzgeç yalnız listeyi
    (hangi ürünler, harcama) belirler. Süzgeç yoksa dokunulmaz (sayım zaten kapsamdan)."""
    say = M.kapsam_tedarikci_sayilari(conn, year, company_id, [i["product_id"] for i in items])
    if say is not None:
        for i in items:
            if i["product_id"] is not None:
                i["supplier_count"] = say.get(i["product_id"], i["supplier_count"])


# ─── Pareto / ABC Analizi ─────────────────────────────────────────────────────

@router.get("/pareto")
def pareto(response: Response, year: Optional[int] = None, company_id: Optional[int] = None):
    conn = get_db()
    # Tur 37-F/37-G: kalem düzeyi süzgeç (kategori, birim, teslim/fatura durumu) yalnız EŞLEŞEN kalemleri sayar
    # — Özet ve ürün listesi ABC'siyle aynı küme (po_filter kalem kapsamı); sipariş düzeyi süzgeç siparişin tüm kalemleri
    y_filter, y_params = po_filter(year, company_id, kalem="oi")
    frm = f"""
        FROM order_items oi
        JOIN purchase_orders po ON po.id = oi.order_id
        LEFT JOIN products p  ON p.id = oi.product_id
        LEFT JOIN product_categories pc ON pc.id = p.category_id
        WHERE 1=1 {y_filter}
    """
    rows = conn.execute(f"""
        SELECT
            p.id                            AS product_id,
            COALESCE(p.name, 'Bilinmeyen') AS product_name,
            COALESCE(pc.name, 'Diğer')     AS category,
            SUM({_SPEND})         AS total_spend,
            {M.siparis_sayisi_sql()}        AS order_count,   -- DISTINCT sipariş (denetim siparis-kimlik B3); iptal dışı
            {M.kalem_sayisi_sql()}          AS kalem_sayisi,  -- kalem sayısı ayrı ad (Tur 17 H2: iptal dışı)
            {M.tedarikci_sayisi_sql()}      AS supplier_count   -- Tur 90-D: iptal dışı (süzgeçli kapsam sayımıyla aynı)
        {frm}
        GROUP BY p.id
        ORDER BY total_spend DESC NULLS LAST, p.id
    """, y_params).fetchall()
    b = _row(conn, f"SELECT {_SPEND_BASIS_COLS}, {_CATEGORY_BASIS_COLS} {frm}", y_params)
    g = _group_stats(conn, frm, "p.id", y_params)
    tk_ids = {r["product_id"] for r in M.tek_kaynak(conn, year, company_id, suzgecli=True)["rows"]}
    items = [dict(r) for r in rows]
    _kapsam_tedarikci_sayisi(conn, year, company_id, items)
    conn.close()

    # Sınıflar TÜM ürün sıralamasından (Tur 4 M1b): liste ilk 200 ürünü döner ama sınıf özeti (ürün sayısı,
    # harcama, tek kaynak) 200 sınırından bağımsızdır; payda süzgeçteki tüm kur çevrimli harcama
    # Payda TÜM harcama (yalnız listelenen ilk 200 ürün değil — Tur 4 M1; eski payda eksik kalıyordu)
    total = b["spend_total"] or 0
    # Sınıf TEK YARDIMCIDAN (Tur 5 E2a son tur): payı eklenmeden ÖNCEKİ kümülatif → en büyük ürün her zaman A.
    # cumulative_pct = payı EKLENMİŞ kümülatif (eğri); toplam ≤ 0 → sınıf ve kümülatif null (veri yok).
    siniflar = M.kumulatif_sinifla((i["total_spend"] for i in items), total, M.ABC_ESIKLERI, M.ABC_KALAN)
    for n, item in enumerate(items):
        s = siniflar[n] if siniflar else None
        item["cumulative_pct"] = round(s[2], 2) if s else None
        item["abc_class"] = s[0] if s else None
    ozet = {k: {"products": 0, "spend": 0.0, "single_source_products": 0} for k in ("A", "B", "C")}
    for item in items:
        if item["abc_class"] is None:
            continue
        o = ozet[item["abc_class"]]
        o["products"] += 1
        o["spend"] += item["total_spend"] or 0
        o["single_source_products"] += item["product_id"] in tk_ids
    all_count = len(items)
    items = items[:200]

    b.update({
        "period": _period(year, company_id),
        "product_groups": g["groups"],
        "returned": len(items),
        "truncated_groups": max(0, g["groups"] - len(items)),  # liste ilk 200
        "class_summary": ozet,
        "abc_kurali": M.ABC_KURALI,
        "kalem_suzgec_kurali": ("kalem düzeyi süzgeç (kategori, birim, teslim/fatura durumu, kalem/ürün serbest alanı) "
                                "yalnız EŞLEŞEN kalemleri sayar — ürün listesiyle aynı küme; sipariş düzeyi süzgeç "
                                "siparişin tüm kalemlerini kapsar"),
        "class_summary_note": ("sınıf özeti TÜM ürünlerden (liste 200 ile sınırlı değil); harcaması bilinmeyen "
                               "(kursuz) ürün 0 sayılır ve sıralamanın sonuna düşer; tek kaynak tanımı "
                               "/risk ile aynı"),
        "class_summary_products": all_count,
        # cumulative_pct paydası: süzgeçteki TÜM kur çevrimli harcama (liste LIMIT 200 olsa da)
        "cumulative_pct_denominator": total,
        "spend_in_list": _sum_or_none(i["total_spend"] for i in items),
        "null_spend_groups_as_zero": sum(1 for i in items if i["total_spend"] is None),
        "cumulative_pct_zero_because_no_spend": bool(items) and not total,
    })
    _basis_header(response, b)
    return items


# ─── Kraljic Matrisi ─────────────────────────────────────────────────────────

@router.get("/kraljic")
def kraljic(response: Response, year: Optional[int] = None, company_id: Optional[int] = None):
    conn = get_db()
    y_filter, y_params = po_filter(year, company_id, kalem="oi")
    frm = f"""
        FROM order_items oi
        JOIN purchase_orders po ON po.id = oi.order_id
        LEFT JOIN products p  ON p.id = oi.product_id
        LEFT JOIN product_categories pc ON pc.id = p.category_id
        WHERE 1=1 {y_filter}
    """

    rows = conn.execute(f"""
        SELECT
            p.id                             AS product_id,
            COALESCE(p.name, 'Bilinmeyen')  AS product_name,
            COALESCE(pc.name, 'Diğer')      AS category,
            SUM({_SPEND})          AS total_spend,
            {M.tedarikci_sayisi_sql()}       AS supplier_count,   -- Tur 90-D: iptal dışı
            {M.siparis_sayisi_sql()}         AS order_count,   -- DISTINCT sipariş (denetim siparis-kimlik B3; eskiden kalem)
            {M.kalem_sayisi_sql()}           AS kalem_sayisi
        {frm}
        GROUP BY p.id
        HAVING total_spend > 0
        ORDER BY total_spend DESC
        LIMIT 150
    """, y_params).fetchall()
    b = _row(conn, f"SELECT {_SPEND_BASIS_COLS}, {_CATEGORY_BASIS_COLS} {frm}", y_params)
    g = _group_stats(conn, frm, "p.id", y_params)
    items = [dict(r) for r in rows]
    _kapsam_tedarikci_sayisi(conn, year, company_id, items)
    conn.close()

    b.update({
        "period": _period(year, company_id),
        "product_groups": g["groups"],
        "excluded_nonpositive_spend_groups": g["groups"] - g["positive_spend_groups"],
        "excluded_nonpositive_spend_items": g["nonpositive_group_items"],
        "returned": len(items),
        "truncated_groups": max(0, g["positive_spend_groups"] - len(items)),  # LIMIT 150
        # supplier_count=0 (tedarikçisiz) ürün 'tek tedarikçi' sayılır → risk_score 100
        "no_supplier_as_single_source": sum(1 for i in items if not i["supplier_count"]),
    })
    _basis_header(response, b)
    if not items:
        return []

    max_spend = max(i["total_spend"] for i in items)
    for item in items:
        # X ekseni: harcama değeri (normalize 0-100)
        item["spend_score"] = round(item["total_spend"] / max_spend * 100, 1)
        # Y ekseni: tedarikçi riski — tek tedarikçi = yüksek risk
        sup_cnt = item["supplier_count"] or 1
        item["risk_score"] = round(max(0, 100 - (sup_cnt - 1) * 20), 1)
        # Quadrant
        x, y = item["spend_score"], item["risk_score"]
        if x >= 50 and y >= 50:
            item["quadrant"] = "strategic"      # Stratejik
        elif x >= 50 and y < 50:
            item["quadrant"] = "leverage"       # Kaldıraç
        elif x < 50 and y >= 50:
            item["quadrant"] = "bottleneck"     # Darboğaz
        else:
            item["quadrant"] = "routine"        # Rutin

    return items


# ─── Tedarikçi Karne + Risk Haritası ────────────────────────────────────────

def _tutarsiz_tablo_disi(rows, b) -> dict:
    """Tur 37-B: karne tablosuna GİRMEYEN tutarsız tarihli kalemler — dürüst etiket (sayaç tabloyla aynı kümeyi sayar,
    dışarıda kalan ayrı söylenir). az sipariş = sıralama eşiğinin (min_orders_for_ranking) altındaki tedarikçiler;
    tedarikçisiz = siparişinde tedarikçi boş (karne hiç saymaz). `kalem_toplam` süzgeçteki tümü (eski sayaç)."""
    az = [i for i in rows if not i["eligible"] and i["delivery_tutarsiz_tarih"]]
    az_kalem = sum(i["delivery_tutarsiz_tarih"] for i in az)
    ted_yok = b["tutarsiz_tedarikcisiz"]
    parca = []
    if az:
        parca.append(f"{len(az)} tedarikçi {b['min_orders_for_ranking']}'den az sipariş, tabloda yok "
                     f"({az_kalem} tutarsız kalem)")
    if ted_yok:
        parca.append(f"{ted_yok} tutarsız kalemin tedarikçisi boş, tabloda yok")
    return {"az_siparis_tedarikci": len(az), "az_siparis_kalem": az_kalem, "tedarikcisiz_kalem": ted_yok,
            "kalem_toplam": b["lead_excluded_negative"], "etiket": " · ".join(parca) or None}


@router.get("/supplier-scorecard")
def supplier_scorecard_all(response: Response, year: Optional[int] = None, company_id: Optional[int] = None):
    """5 boyutlu karne — TÜM (≥2 siparişli) tedarikçiler (Tur 4 M1b; eski LIMIT 150 kalktı). Hesap
    `app.services.analytics.karne` (tek tedarikçi ucu ile aynı). Veri yok = null + neden (varsayılan puan yok)."""
    from app.services.analytics.karne import karne
    conn = get_db()
    y_filter, y_params = po_filter(year, company_id, kalem="oi")
    frm = f"""
        FROM purchase_orders po
        JOIN order_items oi ON oi.order_id = po.id
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        WHERE 1=1 {y_filter}
    """
    # Tur 47 A: başlangıç = termin başlangıcı (onay, yoksa sipariş tarihi); onayı olmayan kalem artık eksik değil, yedekle sayılır
    both = f"oi.stock_entry_date IS NOT NULL AND {M.termin_baslangic_sql()} IS NOT NULL"
    lead = _LEAD
    b = _row(conn, f"""
        SELECT {_SPEND_BASIS_COLS},
               COUNT(DISTINCT s.id)                                        AS supplier_count,
               {_cnt("s.id IS NULL")}                                      AS items_no_supplier,
               {otif_missing_sql()}                                        AS missing_delivery_status,
               {otif_n_sql()}                                              AS otif_n,
               {_cnt("oi.invoice_status IS NULL OR oi.invoice_status = ''")}   AS missing_invoice_status,
               {_cnt(lead_valid_sql(lead))}                                AS lead_n,
               {_cnt(f"NOT ({both})")}                                     AS lead_missing_date,
               {_cnt(f"{both} AND {lead_negative_sql(lead)}")}              AS lead_excluded_negative,
               {_cnt(f"po.supplier_id IS NULL AND {both} AND {lead_negative_sql(lead)}")} AS tutarsiz_tedarikcisiz,
               {_cnt(f"{both} AND {lead} > {LEAD_MAX_DAYS}")}              AS lead_excluded_over_365,
               {M.sure_sayaclari_sql(lead_valid_sql(lead))}
        {frm}
    """, y_params)
    b.update(M.sure_dayanagi(b["onay_yok_kalem"], b["termin_onaydan_once_kalem"]))
    k = karne(conn, year, company_id)
    conn.close()
    items = [i for i in k["rows"] if i["eligible"]]
    b.update(k["basis"])
    b.update({
        "period": _period(year, company_id),
        "excluded_under_2_orders": b["supplier_count"] - b["eligible_suppliers"],
        # Tur 37-B: sayaç TABLO ile aynı küme (sıralanan tedarikçilerin satırlarındaki delivery_tutarsiz_tarih toplamı).
        # Eskiden süzgeçteki TÜM kalemi sayıyordu (2'den az siparişli + tedarikçisiz dahil) → tablo toplamını aşıyordu.
        "tutarsiz_tarih": sum(i["delivery_tutarsiz_tarih"] for i in items),
        "tutarsiz_tarih_tablo_disi": _tutarsiz_tablo_disi(k["rows"], b),
        "tutarsiz_tarih_kurali": TUTARSIZ_TARIH_KURALI,
        "returned": len(items),
        "truncated_suppliers": 0,       # LIMIT yok: tüm uygun tedarikçiler döner
    })
    _basis_header(response, b)
    return items


# ─── Tedarikçi harcama dağılımı ──────────────────────────────────────────────

@router.get("/supplier-spend")
def supplier_spend(response: Response, year: Optional[int] = None, top: int = 15, company_id: Optional[int] = None):
    conn = get_db()
    y_filter, y_params = po_filter(year, company_id, kalem="oi")
    frm = f"""
        FROM purchase_orders po
        JOIN order_items oi ON oi.order_id = po.id
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        WHERE 1=1 {y_filter}
    """
    rows = conn.execute(f"""
        SELECT s.name AS supplier_name, SUM({_SPEND}) AS total_spend,
               COUNT(DISTINCT po.id) AS order_count
        {frm}
        GROUP BY po.supplier_id ORDER BY total_spend DESC LIMIT ?
    """, y_params + [top]).fetchall()
    b = _row(conn, f"SELECT {_SPEND_BASIS_COLS}, {_cnt('po.supplier_id IS NULL')} AS items_no_supplier {frm}",
             y_params)
    g = _group_stats(conn, frm, "po.supplier_id", y_params)
    conn.close()
    result = [dict(r) for r in rows]
    b.update({
        "period": _period(year, company_id),
        "supplier_groups": g["groups"],
        "null_spend_groups": g["null_spend_groups"],
        "returned": len(result),
        "truncated_groups": max(0, g["groups"] - len(result)),  # LIMIT top
        "spend_in_list": _sum_or_none(r["total_spend"] for r in result),
    })
    _basis_header(response, b)
    return result


# ─── Sankey verisi (Firma → Kategori → Tedarikçi) ────────────────────────────

@router.get("/sankey")
def sankey(response: Response, year: Optional[int] = None, top_suppliers: int = 10, top_categories: int = 8, company_id: Optional[int] = None):
    conn = get_db()
    y_filter, y_params = po_filter(year, company_id, kalem="oi")
    frm = f"""
        FROM purchase_orders po
        JOIN order_items oi ON oi.order_id = po.id
        LEFT JOIN companies c ON c.id = po.company_id
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        LEFT JOIN products p  ON p.id = oi.product_id
        LEFT JOIN product_categories pc ON pc.id = p.category_id
        WHERE 1=1 {y_filter}
    """

    rows = conn.execute(f"""
        SELECT
            c.id AS _firma, pc.id AS _kat, s.id AS _ted,
            c.name  AS company,
            COALESCE(pc.name, 'Diğer')  AS category,
            s.name  AS supplier,
            SUM({_SPEND})     AS total_spend
        {frm}
        GROUP BY c.id, pc.id, s.id
        HAVING total_spend > 0
    """, y_params).fetchall()
    b = _row(conn, f"""
        SELECT {_SPEND_BASIS_COLS}, {_CATEGORY_BASIS_COLS},
               {_cnt("s.id IS NULL")} AS items_no_supplier,
               {_cnt("c.id IS NULL")} AS items_no_company
        {frm}
    """, y_params)
    g = _group_stats(conn, frm, "c.id, pc.id, s.id", y_params)
    # Tur 77: firma düğümü tesise bölünmez (görsel firma akışı); her bağ kendi değerinin tesis kırılımını taşır
    rows = [dict(r) for r in rows]
    _kirilim_bagla(conn, tesis_svc.etiket_sozlugu(conn), rows,
                   f"""SELECT c.id AS _firma, pc.id AS _kat, s.id AS _ted, oi.tesis_id, SUM({_SPEND}) AS value {frm}
                       AND {M.IPTAL_DISI} GROUP BY c.id, pc.id, s.id, oi.tesis_id""",
                   y_params, ("_firma", "_kat", "_ted"), lambda d: {"value": d["value"] or 0})
    conn.close()

    top_sup_set = set()
    top_cat_set = set()
    sup_totals = defaultdict(float)
    cat_totals = defaultdict(float)
    for r in rows:
        sup_totals[r["supplier"]] += r["total_spend"] or 0
        cat_totals[r["category"]] += r["total_spend"] or 0
    top_sup_set = set(sorted(sup_totals, key=sup_totals.get, reverse=True)[:top_suppliers])
    top_cat_set = set(sorted(cat_totals, key=cat_totals.get, reverse=True)[:top_categories])

    links = []
    for r in rows:
        sup = r["supplier"] if r["supplier"] in top_sup_set else "Diğer"
        cat = r["category"] if r["category"] in top_cat_set else "Diğer"
        links.append({
            "company": r["company"] or "Belirsiz",
            "category": cat,
            "supplier": sup,
            "value": r["total_spend"] or 0,
            "tesis_kirilimi": r["tesis_kirilimi"],
        })

    b.update({
        "period": _period(year, company_id),
        "groups": g["groups"],
        "excluded_nonpositive_spend_groups": g["groups"] - g["positive_spend_groups"],
        "excluded_nonpositive_spend_items": g["nonpositive_group_items"],
        "link_count": len(links),
        "spend_in_links": _sum_or_none(r["total_spend"] for r in rows),
        # 'Diğer' kategori düğümü = kategorisiz (uncategorized_*) + ilk N dışı kategoriler
        "other_category_spend_bucketed": sum(r["total_spend"] for r in rows if r["category"] not in top_cat_set),
        "other_supplier_spend_bucketed": sum(r["total_spend"] for r in rows if r["supplier"] not in top_sup_set),
    })
    _basis_header(response, b)
    return links


# ─── Lead Time analizi ────────────────────────────────────────────────────────

@router.get("/lead-time")
def lead_time(year: Optional[int] = None, company_id: Optional[int] = None):
    conn = get_db()
    y_filter, y_params = po_filter(year, company_id, kalem="oi")

    rows = conn.execute(f"""
        SELECT
            po.approval_date,
            oi.stock_entry_date,
            oi.invoice_date,
            {_TALEP_T} AS request_date,
            {talep_kaynak_sql("talep_tarihi")} AS _tt_kaynak,
            s.name AS supplier_name,
            CAST(julianday(oi.stock_entry_date) - julianday({_BAS}) AS INTEGER) AS order_to_stock,
            CAST(julianday(oi.invoice_date)     - julianday({_BAS}) AS INTEGER) AS order_to_invoice,
            {_REQ_TO_ORDER} AS req_to_order,
            {M.onay_yok_sql()} AS _onay_yok, {M.termin_onaydan_once_sql()} AS _termin_once
        FROM purchase_orders po
        JOIN order_items oi ON oi.order_id = po.id {_TJ}
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        WHERE {_BAS} IS NOT NULL {y_filter}
        ORDER BY {_BAS} DESC
    """, y_params).fetchall()
    # Tur 47 A: onay tarihi yoksa sipariş tarihi kullanılır (yedek sayılır); yalnız İKİSİ de yoksa dışlanır (sayılır)
    excluded_missing_approval_date = _row(conn, f"""
        SELECT COUNT(oi.id) AS n FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id
        WHERE {_BAS} IS NULL {y_filter}
    """, y_params)["n"]
    conn.close()

    data = [dict(r) for r in rows]
    sure_say = M.sure_dayanagi(sum(r.pop("_onay_yok") or 0 for r in data),
                               sum(1 for r in data if r.pop("_termin_once")))
    total_rows = len(data)
    # T17J dayanak: hesaba giren (onay tarihli) kalemin talep tarihi dosyadan / talep dökümünden / yok
    talep_kaynagi = {"talep_tarihi": talep_kaynagi_say(r.pop("_tt_kaynak") for r in data), "kural": TALEP_TURETME_KURALI}

    def percentile(vals, p):
        if not vals:
            return None
        s = sorted(v for v in vals if lead_ok(v))   # ortak süre kuralı: 0 ≤ gün ≤ LEAD_MAX_DAYS
        if not s:
            return None
        idx = int(len(s) * p / 100)
        return s[min(idx, len(s) - 1)]

    o2s = [r["order_to_stock"] for r in data if r["order_to_stock"] is not None]
    o2i = [r["order_to_invoice"] for r in data if r["order_to_invoice"] is not None]
    r2o = [r["req_to_order"] for r in data if r["req_to_order"] is not None]

    # Dayanak (basis) — order_to_stock (histogramın kaynağı) neden hesaba girmedi.
    # Ortak süre kuralı (app.filters.lead_ok, KAPI 2026-09-25): median/p90, histogram ve en yavaş
    # tedarikçiler AYNI kuralla hesaplanır — negatif ve LEAD_MAX_DAYS üstü dışlanır, burada sayılır.
    lead_time_basis = {
        "n_order_to_stock":   len(o2s),
        "n_order_to_invoice": len(o2i),
        "n_req_to_order":     len(r2o),
        "excluded_negative":  sum(1 for v in o2s if lead_negatif(v)),
        "tutarsiz_tarih":     sum(1 for v in o2s if lead_negatif(v)),   # Tur 35-B: ekran dili
        "tutarsiz_tarih_kurali": TUTARSIZ_TARIH_KURALI,
        "excluded_over_365":  sum(1 for v in o2s if v > LEAD_MAX_DAYS),
        "percentile_n":       sum(1 for v in o2s if lead_ok(v)),
        "histogram_n":        sum(1 for v in o2s if lead_ok(v)),
        "percentile_n_order_to_invoice": sum(1 for v in o2i if lead_ok(v)),
        "percentile_n_req_to_order":     sum(1 for v in r2o if lead_ok(v)),
        "missing_stock_date": total_rows - len(o2s),
        "excluded_missing_approval_date": excluded_missing_approval_date,   # onay da sipariş tarihi de yok
        "req_to_order_kurali": REQ_TO_ORDER_KURALI,
        **sure_say,
        "data_rows_returned": min(total_rows, 200),
        "talep_kaynagi": talep_kaynagi,     # T17J: talep tarihi dosyadan / talep dökümünden / yok (kalem)
    }

    # Lead Time Dağılımı histogramı (Sipariş → Stok, 30 günlük 13 kova) —
    # frontend'in daha önce lt.data üzerinde yaptığı hesapla birebir aynı.
    BUCKET = 30
    buckets = [0] * 13
    for v in o2s:
        if lead_ok(v):
            buckets[min(v // BUCKET, 12)] += 1
    histogram_order_to_stock = [
        {"label": (f"{i * BUCKET}-{(i + 1) * BUCKET}g" if i < 12 else "360g+"), "count": buckets[i]}
        for i in range(13)
    ]

    # "En Uzun Lead Time — Tedarikçiler" tablosu — frontend'in lt.data üzerinde
    # yaptığı gruplama/sıralama ile birebir aynı, sunucuda hesaplanır.
    sup_map: dict = {}
    for r in data:
        name = r["supplier_name"]
        if not name:
            continue
        m = sup_map.setdefault(name, {"o2s": [], "o2i": []})
        if lead_ok(r["order_to_stock"]):
            m["o2s"].append(r["order_to_stock"])
        if lead_ok(r["order_to_invoice"]):
            m["o2i"].append(r["order_to_invoice"])

    def _avg(lst):
        return sum(lst) / len(lst) if lst else None

    slowest_suppliers = [
        {"name": name, "o2s": _avg(v["o2s"]), "o2i": _avg(v["o2i"]), "cnt": len(v["o2s"])}
        for name, v in sup_map.items()
    ]
    slowest_suppliers = [s for s in slowest_suppliers if s["o2s"] is not None]
    slowest_suppliers.sort(key=lambda s: s["o2s"], reverse=True)
    slowest_suppliers = slowest_suppliers[:15]
    lead_time_basis["slowest_excluded_no_supplier_rows"] = sum(1 for r in data if not r["supplier_name"])

    return {
        "data": data[:200],
        "total_rows": total_rows,
        "stats": {
            "order_to_stock":   {"median": percentile(o2s, 50), "p90": percentile(o2s, 90), "count": len(o2s)},
            "order_to_invoice": {"median": percentile(o2i, 50), "p90": percentile(o2i, 90), "count": len(o2i)},
            "req_to_order":     {"median": percentile(r2o, 50), "p90": percentile(r2o, 90), "count": len(r2o)},
            "basis": lead_time_basis,
        },
        "histogram": {
            "order_to_stock": histogram_order_to_stock,
        },
        "slowest_suppliers": slowest_suppliers,
        # üst düzey kopya: genel detektör (tests/test_dayanak_genis.py) her dict yanıtta
        # üst düzey `basis` arar. stats.basis geriye uyumluluk için yerinde kalır.
        "basis": {**lead_time_basis, "period": _period(year, company_id)},
    }


# ─── 3-Way Match ─────────────────────────────────────────────────────────────

@router.get("/three-way-match/{order_id}")
def three_way_match(order_id: int, response: Response):
    conn = get_db()
    items = conn.execute("""
        SELECT oi.*, p.name AS product_name
        FROM order_items oi
        LEFT JOIN products p ON p.id = oi.product_id
        WHERE oi.order_id = ?
    """, (order_id,)).fetchall()
    order_exists = conn.execute("SELECT COUNT(*) FROM purchase_orders WHERE id = ?", (order_id,)).fetchone()[0] > 0
    conn.close()

    result = []
    for item in items:
        i = dict(item)
        ordered   = i.get("amount_excl_tax") or 0
        received  = i.get("received_qty") or 0
        qty       = i.get("quantity") or 1
        unit_price = i.get("unit_price") or 0
        received_amount = received * unit_price if unit_price else 0

        # Faturalanan tutar — eğer fatura_status=OK tutarla eşit say, kısmende orant
        if i.get("invoice_status") == "OK":
            invoiced = ordered
        elif i.get("invoice_status") == "Kısmen":
            invoiced = received_amount
        else:
            invoiced = 0

        result.append({
            **i,
            "ordered_amount": ordered,
            "received_amount": received_amount,
            "invoiced_amount": invoiced,
            "match_status": (
                "OK" if abs(ordered - invoiced) < 0.01 and abs(ordered - received_amount) < 0.01
                else "FARK" if (invoiced > 0 or received_amount > 0) else "BEKLENİYOR"
            ),
        })

    raw = [dict(r) for r in items]
    _basis_header(response, {
        "order_exists": order_exists,
        "item_count": len(raw),
        # aşağıdakiler 0 kabul edilerek eşleştirmeye girer (sessiz sıfır)
        "missing_amount_as_zero": sum(1 for i in raw if i.get("amount_excl_tax") is None),
        "missing_received_qty_as_zero": sum(1 for i in raw if i.get("received_qty") is None),
        "missing_unit_price_as_zero": sum(1 for i in raw if not i.get("unit_price")),
        "missing_invoice_status": sum(1 for i in raw if not i.get("invoice_status")),
        "invoiced_zero_by_status": sum(1 for i in raw if i.get("invoice_status") not in ("OK", "Kısmen")),
    })
    return result


# ─── Risk analizi ─────────────────────────────────────────────────────────────

def _gecikmis_tedarikciler(rows) -> list:
    """Gecikmiş siparişlerin TAM kümesinden tedarikçi başına sayaç: sipariş sayısı, en eski yaş, açık tutar (bir
    siparişin tutarı bilinmiyorsa tedarikçi tutarı None — kısmi toplam tam gibi gösterilmez). Sıra X3: TRY büyükten
    küçüğe, tutarı bilinmeyen en sonda."""
    g: dict = {}
    for r in rows:
        k = (r["supplier_id"], r["supplier_name"])
        d = g.setdefault(k, {"supplier_id": r["supplier_id"], "supplier_name": r["supplier_name"],
                             "order_count": 0, "oldest_age_days": None, "_tutar": []})
        d["order_count"] += 1
        if r["age_days"] is not None:
            d["oldest_age_days"] = max(d["oldest_age_days"] or 0, r["age_days"])
        d["_tutar"].append(r["total_spend"])
    out = []
    for d in g.values():
        t = d.pop("_tutar")
        d["total_spend"] = None if any(v is None for v in t) else sum(t)
        out.append(d)
    out.sort(key=lambda d: (d["total_spend"] is None, -(d["total_spend"] or 0), d["supplier_id"] or 0))
    return out


@router.get("/risk")
def risk_analysis(year: Optional[int] = None, company_id: Optional[int] = None,
                  limit: int = Query(20, ge=1, le=500), offset: int = Query(0, ge=0)):
    """Risk listeleri (Tur 4 M1). Üç liste de yıl/firma süzgecine uyar, her biri toplam sayı + toplam
    tutar (`totals`) ve `limit`/`offset` ile sayfalı satır döner; satırlarda sipariş/tedarikçi/ürün
    KİMLİĞİ var. Gün sayımı `now()` değil VERİ TARİHİNE göre (app.services.analytics.metrikler)."""
    # Her sayfanın üst çubuğu çağırır → önbellekli (T17D hız): anahtar veri sürümü + yetki + süzgeç + sayfa
    from app.services.analytics import icgoru as _icgoru
    year, company_id = secimde_suzgecsiz(year, company_id)          # 18G: seçim süzgeçten bağımsız
    return _icgoru.onbellekli("risk", _icgoru.suzgec_anahtari(year, company_id, limit, offset),
                              lambda: _risk_hesapla(year, company_id, limit, offset))


def _risk_hesapla(year, company_id, limit, offset):
    conn = get_db()
    try:
        y_filter, y_params = po_filter(year, company_id, kalem="oi")
        sp = spend_sql()

        # 1) Tek kaynak riski — tanım metrikler.tek_kaynak (basis'te yazılı)
        tk = M.tek_kaynak(conn, year, company_id, suzgecli=True)
        ss_rows = tk["rows"]
        ss_basis = dict(tk["basis"])
        ss_basis["returned"] = len(ss_rows[offset:offset + limit])

        # 2) Geç faturalama (teslim alındı, fatura yok) — tedarikçi başına
        frm_li = f"""
            FROM order_items oi
            JOIN purchase_orders po ON po.id = oi.order_id
            LEFT JOIN suppliers s ON s.id = po.supplier_id
            WHERE {M.FATURASIZ_KALEM} {y_filter}
        """
        li_all = conn.execute(f"""
            SELECT po.supplier_id, s.name AS supplier_name, COUNT(*) AS count,
                   COUNT(DISTINCT po.id) AS order_count, SUM({sp}) AS total_amount,
                   {_cnt(rate_missing_sql())} AS missing_rate_items
            {frm_li}
            GROUP BY po.supplier_id
            ORDER BY total_amount IS NULL, total_amount DESC, po.supplier_id
        """, y_params).fetchall()
        # T12C: kalem sayısı / tutar / kur yok TEK fonksiyondan (M.faturasiz_ozet — Siparişler KPI özeti de onu çağırır)
        fo = M.faturasiz_ozet(conn, f"FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                                    f"WHERE 1=1 {y_filter}", y_params)
        li = {"item_count": fo["kalem"]} | _row(conn, f"""
            SELECT COUNT(DISTINCT po.supplier_id) AS supplier_groups,
                   COUNT(DISTINCT po.id) AS order_count,
                   {_cnt("po.supplier_id IS NULL")} AS items_no_supplier,
                   {_cnt("oi.amount_excl_tax IS NULL")} AS missing_amount
            {frm_li}
        """, y_params) | {"total_amount": fo["tutar_try"], "missing_rate": fo["kur_yok_kalem"]}
        li["delivered_missing_invoice_status"] = _row(conn, f"""
            SELECT {_cnt("oi.invoice_status IS NULL OR oi.invoice_status = ''")} AS n
            FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
            WHERE oi.delivery_status = 'OK' {y_filter}
        """, y_params)["n"]
        li["tanim"] = M.TANIM_FATURASIZ
        li["returned"] = len(li_all[offset:offset + limit])
        # Tur 77: tedarikçi toplamı kalem düzeyinde tesise bölünür (Σ kırılım = satır); kapı kapalıyken alan oluşmaz
        li_sayfa = [dict(r) for r in li_all[offset:offset + limit]]
        li_sozluk = tesis_svc.etiket_sozlugu(conn)
        if li_sozluk:
            _kirilim_bagla(conn, li_sozluk, li_sayfa,
                           f"""SELECT po.supplier_id, oi.tesis_id, COUNT(*) AS count, COUNT(DISTINCT po.id) AS order_count,
                                      SUM({sp}) AS total_amount, {_cnt(rate_missing_sql())} AS missing_rate_items
                               {frm_li} GROUP BY po.supplier_id, oi.tesis_id""",
                           y_params, ("supplier_id",))
            li["tesis_kirilimi_kurali"] = ("count, total_amount, missing_rate_items toplanir; order_count toplanmaz "
                                           "(karisik siparis her tesisinde sayilir)")

        # 3) Gecikmiş siparişler — veri tarihi = firma süzgecine uyan en son onay (M.REF_KURALI)
        ref = M.ref_date_firma(conn, company_id)
        esik = M.ayar(conn, "analiz_gecikme_esik_gun")
        age = "CAST(julianday(?) - julianday(po.donem_tarihi) AS INTEGER)"
        frm_old = f"""
            FROM purchase_orders po
            JOIN order_items oi ON oi.order_id = po.id
            LEFT JOIN suppliers s ON s.id = po.supplier_id
            LEFT JOIN companies c ON c.id = po.company_id
            WHERE {M.BEKLEYEN_KALEM} AND {M.gecikmis_kosul()} {y_filter}
        """
        op = [ref, esik] + y_params
        old_all = conn.execute(f"""
            SELECT po.id AS order_id, po.order_no, po.supplier_id, s.name AS supplier_name,
                   po.company_id, c.name AS company_name, po.approval_date, po.donem_tarihi, po.currency,
                   {age} AS age_days, COUNT(oi.id) AS pending_items,
                   SUM({sp}) AS total_spend, {_cnt(rate_missing_sql())} AS missing_rate_items
            {frm_old}
            GROUP BY po.id
            ORDER BY total_spend IS NULL, total_spend DESC, age_days DESC, po.id
        """, [ref] + op).fetchall() if ref else []
        # X3: liste TRY etkisine göre (en büyük açık tutar önde; kur yok = tutarı bilinmeyen en sonda) — sayfa
        # kesilince (limit ≤ 500) en eski değil en BÜYÜK siparişler kalır. Sayı/tutar/en eski TAM kümeden.
        old = _row(conn, f"""
            SELECT COUNT(oi.id) AS item_count, COUNT(DISTINCT po.id) AS order_count,
                   SUM({sp}) AS total_amount, {_cnt(rate_missing_sql())} AS missing_rate
            {frm_old}
        """, op) if ref else {"item_count": 0, "order_count": 0, "total_amount": None, "missing_rate": 0}
        base = f"FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id WHERE 1=1 {y_filter}"
        # Yalnız yaş eşiğini geçmiş siparişlerdeki durumu boş kalemler (denetim B7: eskiden tümü sayılıyordu). Tur 47 A:
        # durumu boş ama stok girişi de boş kalem AÇIK sayılır (dışlanmaz) → sayaç yalnız gerçekten dışarıda kalanı sayar
        old["excluded_null_delivery_status"] = _row(conn, f"""
            SELECT {_cnt(f"(oi.delivery_status IS NULL OR TRIM(oi.delivery_status) = '') AND NOT {M.ACIK_KALEM}")} AS n
            {base} AND {M.gecikmis_kosul()}
        """, y_params + [ref, esik])["n"] if ref else 0
        old["excluded_missing_donem_tarihi"] = _donemsiz_kalem(conn, company_id)
        old.update({"reference_date": ref, "threshold_days": esik,
                    "settings_key": "analiz_gecikme_esik_gun", "tanim": M.tanim_gecikmis(esik),
                    "reference_rule": M.REF_KURALI, "sort": "total_spend_desc",
                    "oldest_age_days": max((r["age_days"] for r in old_all if r["age_days"] is not None),
                                           default=None),
                    # tedarikçi başına TAM küme sayacı (Paranın yolu işaretleri listelenen sayfadan değil buradan)
                    "suppliers": _gecikmis_tedarikciler(old_all),
                    "returned": len(old_all[offset:offset + limit]), "filter_applied": True})
        # T15D (Mesaj 14 KAPI 1): Gecikmiş açık kalem Risk sayacına girer — sayı TEK hesaptan (icgoru.gecikmis_kalem_ozeti;
        # Risk sekme listesi /api/analiz/gecikmis-kalem aynı fonksiyonu çağırır). Termin yoksa durum 'kilitli', sayı null.
        from app.services.analytics import icgoru as _icgoru
        gko = _icgoru.gecikmis_kalem_kapsam(conn, year, company_id)
        gk = _icgoru.gecikmis_kalem_toplami(gko)
        # telefon "Sizi bekleyenler" 5. tür satırları: diğer listeler gibi limit/offset ile sayfalı, gecikmeye göre sıralı
        gk_rows = _icgoru.gecikmis_satirlari(conn, gko["kalemler"][offset:offset + limit])
        # Tur 77: kalem satırı kendi tesisini, sipariş satırı satır içi kırılımı taşır (Σ kırılım = sipariş)
        sozluk = tesis_svc.etiket_sozlugu(conn)
        harita = {}
        if sozluk and gk_rows:
            yer = ",".join("?" * len(gk_rows))
            harita = {r[0]: r[1] for r in conn.execute(f"SELECT id, tesis_id FROM order_items WHERE id IN ({yer})",
                                                       [r["item_id"] for r in gk_rows])}
        for r in gk_rows:
            r.update(tesis_svc.tesis_alanlari(sozluk, harita.get(r["item_id"])))
        old_sayfa = [dict(r) for r in old_all[offset:offset + limit]]
        _kirilim_bagla(conn, sozluk, old_sayfa,
                       f"""SELECT po.id AS order_id, oi.tesis_id, COUNT(oi.id) AS pending_items, SUM({sp}) AS total_spend,
                                  {_cnt(rate_missing_sql())} AS missing_rate_items {frm_old} GROUP BY po.id, oi.tesis_id""",
                       op, ("order_id",))
    finally:
        conn.close()

    def _tot(rows, amount_key):
        return {"count": len(rows), "amount": _sum_or_none(r[amount_key] for r in rows)}

    return {
        "single_source_products": ss_rows[offset:offset + limit],
        "late_invoice_suppliers": li_sayfa,
        "old_pending_orders": old_sayfa,
        "gecikmis_kalem_items": gk_rows,
        "totals": {
            "single_source_products": _tot(ss_rows, "total_spend"),
            # tutar TEK hesaptan (M.faturasiz_ozet) — tedarikçi satırlarının toplamı değil (Siparişler özetiyle aynı sayı)
            "late_invoice_suppliers": {"count": len(li_all), "amount": li["total_amount"], "item_count": li["item_count"]},
            "old_pending_orders": _tot(old_all, "total_spend"),
            "gecikmis_kalem": gk,
        },
        "paging": {"limit": limit, "offset": offset},
        "basis": {
            "period": _period(year, company_id),
            "kur_kurali": KUR_KURALI,
            "single_source_products": ss_basis,
            "late_invoice_suppliers": li,
            "old_pending_orders": old,
        },
    }


# ─── Tedarikçi segmentasyonu ─────────────────────────────────────────────────

@router.get("/supplier-segments")
def supplier_segments(response: Response, year: Optional[int] = None, company_id: Optional[int] = None):
    conn = get_db()
    y_filter, y_params = po_filter(year, company_id, kalem="oi")
    frm = f"""
        FROM purchase_orders po
        JOIN order_items oi ON oi.order_id = po.id
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        WHERE 1=1 {y_filter}
    """
    rows = conn.execute(f"""
        SELECT s.id, s.name, SUM({_SPEND}) AS total_spend,
               COUNT(DISTINCT po.id) AS order_count
        {frm}
        GROUP BY s.id HAVING total_spend > 0
        ORDER BY total_spend DESC
    """, y_params).fetchall()
    b = _row(conn, f"SELECT {_SPEND_BASIS_COLS}, {_cnt('s.id IS NULL')} AS items_no_supplier {frm}", y_params)
    g = _group_stats(conn, frm, "s.id", y_params)
    # Segment TEK KAYNAKTAN (Tur 5 E2a B2): Tedarikçiler sekmesi ve Portföy ile aynı fonksiyon, aynı sayı.
    seg, _ = M.tedarikci_segmentleri(conn, y_filter, y_params)
    conn.close()

    items = [dict(r) for r in rows]
    for item in items:
        sg = seg.get(item["id"]) if item["id"] is not None else None
        item["segment"] = sg["segment"] if sg else None   # tedarikçisi boş grup segment almaz
    b.update({
        "segment_kurali": M.SEGMENT_KURALI,
        "period": _period(year, company_id),
        "supplier_groups": g["groups"],
        "excluded_nonpositive_spend_groups": g["groups"] - g["positive_spend_groups"],
        "excluded_nonpositive_spend_items": g["nonpositive_group_items"],
        "returned": len(items),
        "no_supplier_group_listed": any(i["id"] is None for i in items),
    })
    _basis_header(response, b)
    return items


# ─── Ödeme analizi ────────────────────────────────────────────────────────────

def _kirilim_bagla(conn, sozluk, satirlar, sql, params, anahtar, olcu=dict):
    """Toplam satırına satır içi `tesis_kirilimi` (Tur 77). `sql`: aynı küme, `anahtar` alanları + `oi.tesis_id` ile gruplu;
    sayfa kesimi YOK; HAVING yalnız yalnız-iptal kovayı eler (Tur 79), Σ kırılım = satır. Kapı kapalıyken (`sozluk` boş) sorgu
    çalışmaz, liste boş kalır."""
    gruplar = {}
    if sozluk:
        for p in conn.execute(sql, params).fetchall():
            d = dict(p)
            k, tid = tuple(d.pop(a) for a in anahtar), d.pop("tesis_id")
            gruplar.setdefault(k, []).append(tesis_svc.kirilim_satiri(sozluk, tid, olcu(d)))
    for s in satirlar:
        s["tesis_kirilimi"] = tesis_svc.kirilim_sirala(gruplar.get(tuple(s[a] for a in anahtar), []))


@router.get("/payments")
def payment_analysis(year: Optional[int] = None, company_id: Optional[int] = None):
    conn = get_db()
    y_filter, y_params = po_filter(year, company_id, kalem="oi")
    frm_bm = f"""
        FROM purchase_orders po JOIN order_items oi ON oi.order_id=po.id
        WHERE 1=1 {y_filter}
    """
    frm_up = f"""
        FROM purchase_orders po
        JOIN order_items oi ON oi.order_id = po.id
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        WHERE oi.invoice_status != 'OK'
          AND po.donem_tarihi IS NOT NULL {y_filter}
    """

    by_method = conn.execute(f"""
        SELECT po.payment_method, SUM({_SPEND}) AS total_spend, COUNT(*) AS count
        {frm_bm}
        GROUP BY po.payment_method ORDER BY total_spend DESC
    """, y_params).fetchall()

    upcoming = conn.execute(f"""
        SELECT po.id AS order_id, po.order_no, po.supplier_id, s.name AS supplier_name, po.company_id,
               po.payment_terms, po.approval_date,
               SUM({_SPEND}) AS total_spend
        {frm_up}
        GROUP BY po.id
        ORDER BY po.donem_tarihi ASC LIMIT 20
    """, y_params).fetchall()

    bm = _row(conn, f"""
        SELECT {_SPEND_BASIS_COLS},
               {_cnt("po.payment_method IS NULL OR po.payment_method = ''")} AS missing_payment_method
        {frm_bm}
    """, y_params)
    up = _row(conn, f"SELECT COUNT(oi.id) AS item_count, COUNT(DISTINCT po.id) AS order_count {frm_up}", y_params)
    # invoice_status NULL → `!= 'OK'` NULL döner, bekleyen ödeme sayılmaz
    up["excluded_null_invoice_status"] = _row(conn, f"""
        SELECT COUNT(oi.id) AS n FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id
        WHERE oi.invoice_status IS NULL AND po.donem_tarihi IS NOT NULL {y_filter}
    """, y_params)["n"]
    up["excluded_missing_donem_tarihi"] = _donemsiz_kalem(
        conn, company_id, "(oi.invoice_status IS NULL OR oi.invoice_status != 'OK')")
    up["returned"] = len(upcoming)
    up["filter_applied"] = True   # Tur 4 M1b: yıl/firma süzgeci uygulanır (eskiden uygulanmıyordu)
    yaklasan = [dict(r) for r in upcoming]
    _kirilim_bagla(conn, tesis_svc.etiket_sozlugu(conn), yaklasan,
                   f"SELECT po.id AS order_id, oi.tesis_id, SUM({_SPEND}) AS total_spend {frm_up} AND {M.IPTAL_DISI} GROUP BY po.id, oi.tesis_id",
                   y_params, ("order_id",))

    conn.close()
    return {
        "by_method": [dict(r) for r in by_method],
        "upcoming_payments": yaklasan,
        "basis": {"period": _period(year, company_id), "by_method": bm, "upcoming_payments": up},
    }


# ─── Sabah Brifingi / Aktivite Feed ──────────────────────────────────────────

@router.get("/activity-feed")
def activity_feed(response: Response, limit: int = 20):
    """Son eklenen siparişler + kritik uyarılar."""
    conn = get_db()
    recent = conn.execute(f"""
        SELECT po.id, po.order_no, po.approval_date, po.donem_tarihi,
               s.name AS supplier_name,
               SUM({_SPEND}) AS total_spend,
               GROUP_CONCAT(DISTINCT oi.delivery_status)  AS del_status,
               GROUP_CONCAT(DISTINCT oi.invoice_status)   AS inv_status
        FROM purchase_orders po
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        LEFT JOIN order_items oi ON oi.order_id = po.id
        WHERE po.donem_tarihi IS NOT NULL
        GROUP BY po.id
        ORDER BY po.donem_tarihi DESC
        LIMIT ?
    """, (limit,)).fetchall()
    b = _row(conn, f"""
        SELECT {_cnt("donem_tarihi IS NOT NULL")} AS orders_with_date,
               {_cnt("donem_tarihi IS NULL")}     AS excluded_missing_donem_tarihi
        FROM purchase_orders
    """, [])
    conn.close()
    result = [dict(r) for r in recent]
    b.update({
        "returned": len(result),
        "returned_null_spend": sum(1 for r in result if r["total_spend"] is None),
        "filter_applied": False,
    })
    _basis_header(response, b)
    return result


# ─── Firma Disiplini (şirket bazında yaşlı sipariş analizi) ─────────────────

@router.get("/firm-discipline")
def firm_discipline(response: Response, year: Optional[int] = None, company_id: Optional[int] = None):
    """Firma disiplini: bekleyen kalemlerin yaş kovaları VERİ TARİHİNE göre (Tur 4 M1b; ref_date_firma:
    firma süzgecine uyar, yıl süzgecine uymaz). Bekleyen = ortak açık kalem tanımı (metrikler.ACIK_KALEM, Tur 47 A:
    stok girişi boş ya da 'Kısmen'; iptal/kapanmış değil)."""
    conn = get_db()
    y_filter, y_params = po_filter(year, company_id, kalem="oi")
    ref = M.ref_date_firma(conn, company_id)
    frm = f"""
        FROM purchase_orders po
        JOIN order_items oi ON oi.order_id = po.id
        LEFT JOIN companies c ON c.id = po.company_id
        CROSS JOIN (SELECT ? AS ref) w
        WHERE po.donem_tarihi IS NOT NULL {y_filter}
    """
    f_params = [ref] + y_params
    olcu_sql = f"""
            COUNT(DISTINCT po.id) AS total_orders,
            SUM(CASE WHEN CAST(julianday(w.ref) - julianday(po.donem_tarihi) AS INTEGER) <= 30
                     AND {M.BEKLEYEN_KALEM} THEN 1 ELSE 0 END) AS age_0_30,
            SUM(CASE WHEN CAST(julianday(w.ref) - julianday(po.donem_tarihi) AS INTEGER) BETWEEN 31 AND 90
                     AND {M.BEKLEYEN_KALEM} THEN 1 ELSE 0 END) AS age_31_90,
            SUM(CASE WHEN CAST(julianday(w.ref) - julianday(po.donem_tarihi) AS INTEGER) BETWEEN 91 AND 180
                     AND {M.BEKLEYEN_KALEM} THEN 1 ELSE 0 END) AS age_91_180,
            SUM(CASE WHEN CAST(julianday(w.ref) - julianday(po.donem_tarihi) AS INTEGER) > 180
                     AND {M.BEKLEYEN_KALEM} THEN 1 ELSE 0 END) AS age_180_plus,
            SUM(CASE WHEN oi.delivery_status = 'OK' THEN 1 ELSE 0 END) AS completed"""
    rows = conn.execute(f"""
        SELECT c.id AS _firma, c.name AS company_name, {olcu_sql}
        {frm}
        GROUP BY c.id
        ORDER BY total_orders DESC
    """, f_params).fetchall()
    b = _row(conn, f"""
        SELECT COUNT(oi.id) AS item_count, COUNT(DISTINCT po.id) AS order_count,
               {_cnt(f"(oi.delivery_status IS NULL OR TRIM(oi.delivery_status) = '') AND NOT {M.ACIK_KALEM}")}
                                                     AS excluded_null_delivery_status,   -- Tur 47 A: stok boşsa açık sayılır
               {_cnt("c.id IS NULL")} AS items_no_company,
               {_cnt(f"{M.BEKLEYEN_KALEM} AND CAST(julianday(w.ref) - julianday(po.donem_tarihi) AS INTEGER) < 0")}
                                                     AS future_dated_in_0_30
        {frm}
    """, f_params)
    b["excluded_missing_donem_tarihi"] = _donemsiz_kalem(conn, company_id)

    def _skorla(d):        # kırılımda da kendi paydası: skor toplanmaz
        total = d["total_orders"] or 1
        d["pending_count"] = d["age_0_30"] + d["age_31_90"] + d["age_91_180"] + d["age_180_plus"]
        d["discipline_score"] = round(max(0, 100 - ((d["age_91_180"] + d["age_180_plus"]) / total) * 100))
        return d

    result = []
    clamped = 0
    for r in rows:
        d = dict(r)
        if 100 - ((d["age_91_180"] + d["age_180_plus"]) / (d["total_orders"] or 1)) * 100 < 0:
            clamped += 1
        result.append(_skorla(d))
    _kirilim_bagla(conn, tesis_svc.etiket_sozlugu(conn), result,
                   f"SELECT c.id AS _firma, oi.tesis_id, {olcu_sql} {frm} GROUP BY c.id, oi.tesis_id HAVING SUM({M.IPTAL_DISI}) > 0",
                   f_params, ("_firma",), _skorla)
    conn.close()
    for d in result:
        del d["_firma"]
    b.update({
        "tesis_kirilimi_kurali": "age_*, completed, pending_count toplanir; total_orders ve discipline_score toplanmaz "
                                 "(karisik siparis her tesisinde sayilir, skor kendi paydasiyla); yalniz iptal kalemli tesis kovasi "
                                 "acilmaz, o kalemler yalniz firma satirinin completed ve total_orders sayisinda kalir",
        "period": _period(year, company_id),
        # yaş kovaları KALEM sayar, total_orders SİPARİŞ sayar; skor bu oranla hesaplanır
        "unit_note": "age_* = kalem, total_orders = siparis",
        "reference_date": ref,
        "reference_rule": M.REF_KURALI,
        "pending_rule": M.TANIM_BEKLEYEN,
        "score_clamped_to_zero": clamped,
        "returned": len(result),
    })
    _basis_header(response, b)
    return result


# ─── Talepçi Aktivitesi ───────────────────────────────────────────────────────

@router.get("/requestor-activity")
def requestor_activity(response: Response, year: Optional[int] = None, company_id: Optional[int] = None):
    conn = get_db()
    y_filter, y_params = po_filter(year, company_id, kalem="oi")
    frm = f"""
        FROM purchase_orders po
        JOIN order_items oi ON oi.order_id = po.id {_TJ}
        WHERE NULLIF(TRIM({_TALEP_E}), '') IS NOT NULL {y_filter}
    """
    rows = conn.execute(f"""
        SELECT
            {_TALEP_E} AS requestor,
            COUNT(DISTINCT po.id) AS order_count,
            SUM({_SPEND}) AS total_spend,
            COUNT(DISTINCT oi.product_id) AS product_variety,
            AVG({_CEVIRME}) AS avg_lead_days
        {frm}
        GROUP BY {_TALEP_E}
        ORDER BY order_count DESC
        LIMIT 20
    """, y_params).fetchall()
    b = _row(conn, f"""
        SELECT {_SPEND_BASIS_COLS},
               COUNT(DISTINCT {_TALEP_E})                          AS requestor_count,
               COUNT({_CEVIRME})                                     AS avg_lead_days_n,
               {_cnt(f"{_CEVIRME} IS NULL")}                       AS avg_lead_days_missing
        {frm}
    """, y_params)
    ex = _row(conn, f"""
        SELECT COUNT(oi.id) AS items, COUNT(DISTINCT po.id) AS orders
        FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id {_TJ}
        WHERE NULLIF(TRIM({_TALEP_E}), '') IS NULL {y_filter}
    """, y_params)
    conn.close()
    result = [dict(r) for r in rows]
    b.update({
        "period": _period(year, company_id),
        "excluded_no_requestor_items": ex["items"],
        "excluded_no_requestor_orders": ex["orders"],
        "returned": len(result),
        "truncated_requestors": max(0, b["requestor_count"] - len(result)),  # LIMIT 20
        "talep_eden_kurali": TALEP_TURETME_KURALI,
    })
    _basis_header(response, b)
    return result


# ─── Onay Süreci Analizi ─────────────────────────────────────────────────────

@router.get("/veri-tazeligi")
def veri_tazeligi(company_id: Optional[int] = None):
    """Tur 74 (karar 2026-10-22): gecikme ve termin hesapları VERİ TARİHİNE göre kalır (gelmiş ama raporda henüz
    görünmeyen mal gecikmiş sayılmaz); veri eskiyse bunu söyleyen şerit için veri tarihi ↔ bugün farkı. Veri tarihi açık
    sipariş termin hesaplarıyla AYNI kaynaktan (`M.ref_date_firma`: firma süzgeci + yetki, yıl süzgeci yok). Eşik Ayarlar
    `veri_eski_gun` (0 = kapalı). `eski` = gün farkı eşiği AŞARSA; veri yoksa ya da tarih ileri ise False."""
    conn = get_db()
    try:
        ref = M.ref_date_firma(conn, company_id)
        esik = int(M.ayar(conn, "veri_eski_gun"))
        firma_kirilimi = firma_tazeligi(conn, company_id)     # Tur 80-A: genel tarih eski firmayı gizlemesin (madde 5)
        # Dayanak (kırmızı çizgi 1): veri tarihi kaç siparişten çıktı — ref_date_firma ile AYNI süzgeç (firma + yetki;
        # yıl ve alan süzgeci yok). Dönem tarihi boş sipariş veri tarihine girmez, ayrıca sayılır.
        flt, params = po_filter(None, company_id, alanlar=())
        b = _row(conn, f"""
            SELECT COUNT(*) AS orders,
                   COUNT(po.donem_tarihi) AS orders_with_date,
                   {_cnt("po.donem_tarihi IS NULL")} AS orders_missing_date
            FROM purchase_orders po WHERE 1=1 {flt}
        """, params)
    finally:
        conn.close()
    bugun = date.today()
    try:
        gun = (bugun - date.fromisoformat(ref)).days if ref else None
    except ValueError:
        gun = None
    b.update({"veri_tarihi": ref, "kaynak": "purchase_orders.donem_tarihi", "reference_rule": M.REF_KURALI,
              "period": _period(None, company_id), "esik_ayari": "veri_eski_gun"})
    return {"veri_tarihi": ref, "bugun": bugun.isoformat(), "gun": gun, "esik_gun": esik,
            "eski": bool(esik > 0 and gun is not None and gun > esik), **firma_kirilimi, "basis": b}


import re as _re
_ONAY_ADIMI = _re.compile(r"\s*(\d+)\s*-\s*(.+?)\s*/\s*((\d{2})\.(\d{2})\.(\d{4})\s+(\d{2}):(\d{2}):(\d{2}))")

def _parse_approvals(info_str: str, yer_tutucu_dahil: bool = False):
    """'1 - AD SOYAD / DD.MM.YYYY HH:MM:SS || 2 - ...' formatını parse eder.
    Tur 5 E2b (KAPI takip 3): zaman damgası ≥2100 (ERP yer tutucusu) ya da adı boş adım GERÇEK ONAY ADIMI DEĞİLDİR ve
    varsayılan olarak döndürülmez (sipariş çekmecesi "N adım", onay satırı, onay hızı aynı sayıyı görür).
    `yer_tutucu_dahil=True` yalnız bu adımları SAYAN çağıranlar içindir (uyum.onaylari_ayir, approval-process)."""
    if not info_str:
        return []
    result = []
    for part in info_str.split("||"):
        m = _ONAY_ADIMI.match(part.strip())
        if m:
            try:   # strptime("%d.%m.%Y %H:%M:%S") ile aynı sonuç/aynı ValueError, ~10× hızlı (T17D)
                if not m.group(3).isascii():
                    raise ValueError("ASCII dışı rakam")      # strptime da ASCII dışı rakamı reddeder
                ts = datetime(int(m.group(6)), int(m.group(5)), int(m.group(4)),
                              int(m.group(7)), int(m.group(8)), int(m.group(9)))
            except ValueError:
                ts = None
            result.append({"stage": int(m.group(1)), "name": m.group(2).strip(), "ts": ts})
    if not yer_tutucu_dahil:
        result = [a for a in result if not uyum_svc.yer_tutucu_adim(a)]
    return result


@router.get("/approval-process")
def approval_process(year: Optional[int] = None, company_id: Optional[int] = None):
    """
    Onay süreci analizi:
    - Onaycı leaderboard: kim kaç sipariş onayladı, ortalama kaç günde
    - Aşama dağılımı: 1/2/3/4+ onaycılı sipariş yüzdesi
    - Talep→1.onay ortalama süresi
    """
    conn = get_db()
    y_filter, y_params = po_filter(year, company_id, kalem="oi")
    frm = f"""
        FROM purchase_orders po
        JOIN order_items oi ON oi.order_id = po.id {_TJ}
        WHERE po.approval_info IS NOT NULL AND po.approval_info != '' AND {M.IPTAL_DISI} {y_filter}
    """

    rows = conn.execute(f"""
        SELECT po.id AS order_id, po.order_no, po.company_id, po.tesis_id, po.tesis_durumu, po.approval_info,
               {_TALEP_T} AS request_date, po.approval_date,
               SUM({_SPEND}) AS total_spend
        {frm}
        GROUP BY po.id
    """, y_params).fetchall()
    sozluk = tesis_svc.etiket_sozlugu(conn)     # Tur 77: sipariş satırı başlığın tesisini taşır; kapı kapalıyken alan yok
    scope = _row(conn, f"""
        SELECT COUNT(DISTINCT po.id) AS orders_in_filter,
               COUNT(DISTINCT CASE WHEN po.approval_info IS NULL OR po.approval_info = '' THEN po.id END)
                                     AS excluded_no_approval_info
        FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id
        WHERE {M.IPTAL_DISI} {y_filter}   -- Tur 41 D: tamamı iptal sipariş kapsamda değil
    """, y_params)
    conn.close()

    approver_map: dict = {}   # name → {count, spend, stage1_days[]}
    stage_dist   = defaultdict(int)   # stage_count → order_count
    req_to_first  = []        # days: request_date → 1st approval timestamp
    # dayanak sayaçları — yalnız sayar, akışı değiştirmez
    b_unparseable = 0
    b_null_spend = 0
    rtf = {"missing_first_approval_ts": 0, "missing_request_date": 0,
           "bad_request_date": 0, "excluded_out_of_0_365": 0}
    b_days_out_of_range = 0

    yer_tutucu = []           # Tur 5 E2b: ≥2100 zaman damgalı adım onay SAYILMAZ (uyum.YER_TUTUCU_KURALI)
    for row in rows:
        approvals = _parse_approvals(row["approval_info"] or "", yer_tutucu_dahil=True)
        if not approvals:
            b_unparseable += 1
            continue
        gercek = [a for a in approvals if not uyum_svc.yer_tutucu_adim(a)]
        if len(gercek) != len(approvals):
            yer_tutucu.append({"order_id": row["order_id"], "order_no": row["order_no"],
                               "company_id": row["company_id"], "gercek_adim": len(gercek),
                               "yer_tutucu_adim": len(approvals) - len(gercek),
                               **tesis_svc.baslik_alanlari(sozluk, row["tesis_id"], row["tesis_durumu"])})
        approvals = gercek
        if not approvals:
            continue
        stage_dist[len(approvals)] += 1
        spend = row["total_spend"] or 0
        if row["total_spend"] is None:
            b_null_spend += 1

        # Talep → 1. onay süresi
        first = next((a for a in approvals if a["stage"] == 1), None)
        if first and first["ts"] and row["request_date"]:
            try:
                req_dt = datetime.strptime(row["request_date"], "%Y-%m-%d")
                days = (first["ts"] - req_dt).days
                if lead_ok(days):   # ortak süre kuralı
                    req_to_first.append(days)
                else:
                    rtf["excluded_out_of_0_365"] += 1
            except ValueError:
                rtf["bad_request_date"] += 1
        elif not (first and first["ts"]):
            rtf["missing_first_approval_ts"] += 1
        else:
            rtf["missing_request_date"] += 1

        # Onaycı istatistikleri
        for appr in approvals:
            name = appr["name"]
            if name not in approver_map:
                approver_map[name] = {"name": name, "count": 0, "spend": 0.0, "days": []}
            approver_map[name]["count"] += 1
            approver_map[name]["spend"] += spend

            # Onay süresi: bir önceki aşamaya (veya talep tarihine) göre
            if appr["ts"]:
                prev = next((a for a in approvals if a["stage"] == appr["stage"] - 1), None)
                if prev and prev["ts"]:
                    d = (appr["ts"] - prev["ts"]).days
                    if 0 <= d <= 90:
                        approver_map[name]["days"].append(d)
                    else:
                        b_days_out_of_range += 1
                elif appr["stage"] == 1 and row["request_date"]:
                    try:
                        req_dt = datetime.strptime(row["request_date"], "%Y-%m-%d")
                        d = (appr["ts"] - req_dt).days
                        if 0 <= d <= 90:
                            approver_map[name]["days"].append(d)
                        else:
                            b_days_out_of_range += 1
                    except ValueError:
                        pass

    leaderboard = []
    for v in approver_map.values():
        leaderboard.append({
            "name":      v["name"],
            "count":     v["count"],
            "spend":     round(v["spend"]),
            "avg_days":  round(statistics.mean(v["days"]), 1) if v["days"] else None,
        })
    leaderboard.sort(key=lambda x: x["count"], reverse=True)

    total_orders = sum(stage_dist.values())
    stage_summary = [
        {"stages": k, "count": v, "pct": round(v / total_orders * 100, 1) if total_orders else 0}
        for k, v in sorted(stage_dist.items())
    ]

    return {
        "leaderboard":     leaderboard[:25],
        "stage_dist":      stage_summary,
        "req_to_first_avg": round(statistics.mean(req_to_first), 1) if req_to_first else None,
        "req_to_first_p90": round(sorted(req_to_first)[int(len(req_to_first) * 0.9)], 1) if req_to_first else None,
        "total_orders_with_approval": total_orders,
        "basis": {
            "period": _period(year, company_id),
            **scope,
            "orders_with_approval_info": len(rows),
            "excluded_unparseable_approval_info": b_unparseable,
            "orders_counted": total_orders,
            "null_spend_orders_as_zero": b_null_spend,
            "req_to_first": {"n": len(req_to_first), **rtf},
            "approver_days_excluded_out_of_0_90": b_days_out_of_range,
            "approvers_total": len(leaderboard),
            "approvers_returned": min(len(leaderboard), 25),
            "approvers_without_days": sum(1 for x in leaderboard if x["avg_days"] is None),
            "excluded_placeholder_only": sum(1 for y in yer_tutucu if not y["gercek_adim"]),
            "placeholder_rule": uyum_svc.YER_TUTUCU_KURALI,
        },
        "yer_tutucu": {"siparis": len(yer_tutucu),
                       "yalniz_yer_tutucu": sum(1 for y in yer_tutucu if not y["gercek_adim"]),
                       "rows": sorted(yer_tutucu, key=lambda y: y["order_id"])},
    }


# ─── Süreç ve uyum (Tur 5 E2b) ──────────────────────────────────────────────

@router.get("/uyum")
def surec_uyum(year: Optional[int] = None, company_id: Optional[int] = None):
    """Süreç ve uyum sekmesi: teklifsiz bantlar, eşik üstü onay kaydı boş, yer tutucu onay (≥2100), bölünmüş sipariş
    (onay sınırı Ayarlar'dan), onay hızı (medyan), talep eden etkinliği, talep dökümü kilidi. Kural: uyum.py."""
    year, company_id = secimde_suzgecsiz(year, company_id)          # 18G: seçim süzgeçten bağımsız
    conn = get_db()
    try:
        return uyum_svc.uyum(conn, year, company_id)
    finally:
        conn.close()


# ─── Riskli Cari Tespiti (erken/geç fatura) ──────────────────────────────────

GEC_FATURA_BEKLEME = "CAST(julianday(?) - julianday(oi.stock_entry_date) AS INTEGER)"


def gec_fatura_frm(y_filter: str) -> str:
    """Geç faturalama kümesi (tek kaynak: /risky-suppliers ve Bulgular `faturasiz-30`). Parametreler sırayla:
    (veri tarihi, eşik gün) + po_filter parametreleri; SELECT'te GEC_FATURA_BEKLEME kullanan ek (veri tarihi) önce gelir."""
    return f"""
        FROM order_items oi
        JOIN purchase_orders po ON po.id = oi.order_id
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        WHERE oi.delivery_status = 'OK'
          AND oi.invoice_status = 'Hiç' AND {M.IPTAL_DISI}
          AND oi.stock_entry_date IS NOT NULL
          AND {GEC_FATURA_BEKLEME} > ?
          {y_filter}
    """


@router.get("/risky-suppliers")
def risky_suppliers(year: Optional[int] = None, company_id: Optional[int] = None):
    """
    Erken faturalama: fatura var ama mal gelmemiş.
    Geç faturalama: mal geldi ama fatura yok ve stok girişinden bu yana VERİ TARİHİNE göre eşikten
    (varsayılan 30 gün, ayar `analiz_gec_fatura_esik_gun`) fazla geçmiş. Tur 4 M1: eski sorguda eşik yoktu.
    """
    conn = get_db()
    y_filter, y_params = po_filter(year, company_id, kalem="oi")
    ref = M.ref_date_firma(conn, company_id)
    gec_esik = M.ayar(conn, "analiz_gec_fatura_esik_gun")
    wait = GEC_FATURA_BEKLEME
    frm_early = f"""
        FROM order_items oi
        JOIN purchase_orders po ON po.id = oi.order_id
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        WHERE oi.invoice_date IS NOT NULL
          AND oi.delivery_status = 'Hiç'
          AND oi.stock_entry_date IS NULL
          AND {M.IPTAL_DISI}
          {y_filter}
    """
    frm_late = gec_fatura_frm(y_filter)
    late_params = [ref, gec_esik] + y_params

    early_invoice = conn.execute(f"""
        SELECT s.name AS supplier_name, s.vkn,
               COUNT(*) AS count,
               SUM({_SPEND}) AS total_amount
        {frm_early}
        GROUP BY po.supplier_id
        ORDER BY total_amount DESC LIMIT 10
    """, y_params).fetchall()

    late_invoice = conn.execute(f"""
        SELECT s.name AS supplier_name, s.vkn,
               COUNT(*) AS count,
               SUM({_SPEND}) AS total_amount,
               AVG({wait}) AS avg_wait_days
        {frm_late}
        GROUP BY po.supplier_id
        ORDER BY total_amount DESC LIMIT 10
    """, [ref] + late_params).fetchall()

    grp = "COUNT(oi.id) AS item_count, COUNT(DISTINCT po.supplier_id) AS supplier_groups, " \
          f"{_cnt('po.supplier_id IS NULL')} AS items_no_supplier, {_cnt('oi.amount_excl_tax IS NULL')} AS missing_amount"
    eb = _row(conn, f"SELECT {grp} {frm_early}", y_params)
    lb = _row(conn, f"SELECT {grp} {frm_late}", late_params)
    lb["excluded_under_threshold"] = _row(conn, f"""
        SELECT {_cnt(f"{wait} <= ?")} AS n FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
        WHERE oi.delivery_status = 'OK' AND oi.invoice_status = 'Hiç' AND oi.stock_entry_date IS NOT NULL
          AND {M.IPTAL_DISI} {y_filter}
    """, [ref, gec_esik] + y_params)["n"]
    lb.update({"threshold_days": gec_esik, "reference_date": ref,
               "settings_key": "analiz_gec_fatura_esik_gun"})
    base = """FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id WHERE 1=1"""
    # durum alanı boş olduğu için kalıba hiç uymayan kalemler (sessizce listede yok)
    eb["excluded_missing_delivery_status"] = _row(conn, f"""
        SELECT {_cnt("oi.delivery_status IS NULL OR oi.delivery_status = ''")} AS n {base}
          AND oi.invoice_date IS NOT NULL AND oi.stock_entry_date IS NULL {y_filter}
    """, y_params)["n"]
    lb["excluded_missing_invoice_status"] = _row(conn, f"""
        SELECT {_cnt("oi.invoice_status IS NULL OR oi.invoice_status = ''")} AS n {base}
          AND oi.delivery_status = 'OK' AND oi.stock_entry_date IS NOT NULL {y_filter}
    """, y_params)["n"]
    item_count = _row(conn, f"SELECT COUNT(oi.id) AS n {base} {y_filter}", y_params)["n"]
    conn.close()
    eb["returned"] = len(early_invoice)
    lb["returned"] = len(late_invoice)
    return {
        "early_invoice": [dict(r) for r in early_invoice],
        "late_invoice":  [dict(r) for r in late_invoice],
        "basis": {
            "period": _period(year, company_id),
            "item_count": item_count,
            "early_invoice": eb,
            # Tur 4 M1: eşik artık sorguda (threshold_days, veri tarihine göre)
            "late_invoice": lb,
        },
    }


# ─── Lead Time Karnesi (4 faz) ────────────────────────────────────────────────

@router.get("/lead-time-karne")
def lead_time_karne(year: Optional[int] = None, company_id: Optional[int] = None):
    """Talep→Sipariş (talep → sipariş tarihi), Onay→Stok, Onay→Fatura faz karnesi (Tur 47 A: başlangıç = onay ?? sipariş)."""
    conn = get_db()
    y_filter, y_params = po_filter(year, company_id, kalem="oi")

    rows = conn.execute(f"""
        SELECT
            po.supplier_id,
            s.name AS supplier_name,
            {_REQ_TO_ORDER}                                                       AS req_to_order,
            CAST(julianday(oi.stock_entry_date) - julianday({_BAS}) AS INTEGER) AS order_to_stock,
            CAST(julianday(oi.invoice_date)     - julianday({_BAS}) AS INTEGER) AS order_to_invoice,
            {_CEVIRME} AS approval_to_order_days,
            {M.onay_yok_sql()} AS onay_yok, {M.termin_onaydan_once_sql()} AS termin_once
        FROM purchase_orders po
        JOIN order_items oi ON oi.order_id = po.id {_TJ}
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        WHERE {_BAS} IS NOT NULL {y_filter}
    """, y_params).fetchall()
    excluded_missing_approval_date = _row(conn, f"""
        SELECT COUNT(oi.id) AS n FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id
        WHERE {_BAS} IS NULL {y_filter}
    """, y_params)["n"]
    conn.close()

    def _stats(vals):
        v = sorted(x for x in vals if lead_ok(x))
        if not v:
            return {"median": None, "p90": None, "avg": None, "count": 0}
        med = v[len(v)//2]
        p90 = v[int(len(v)*0.9)]
        avg = sum(v)/len(v)
        return {"median": round(med), "p90": round(p90), "avg": round(avg), "count": len(v)}

    r2o_vals = [r["req_to_order"]    for r in rows]
    o2s_vals = [r["order_to_stock"]  for r in rows]
    o2i_vals = [r["order_to_invoice"] for r in rows]

    # En yavaş 10 tedarikçi (order_to_stock bazında)
    sup_map = {}
    for r in rows:
        n = r["supplier_name"] or "?"
        if n not in sup_map:
            sup_map[n] = []
        if lead_ok(r["order_to_stock"]):
            sup_map[n].append(r["order_to_stock"])

    slowest = sorted(
        [{"supplier": k, "median": sorted(v)[len(v)//2], "count": len(v)} for k, v in sup_map.items() if v],
        key=lambda x: x["median"], reverse=True
    )[:10]

    # Tur 78: aynı liste talep → sipariş süresiyle ("Talepten siparişe" raporunun tablosu; order_to_stock başka soru)
    r2o_map = {}
    for r in rows:
        if lead_ok(r["req_to_order"]):
            r2o_map.setdefault(r["supplier_name"] or "?", []).append(r["req_to_order"])
    slowest_r2o = sorted(
        [{"supplier": k, "median": sorted(v)[len(v)//2], "count": len(v)} for k, v in r2o_map.items()],
        key=lambda x: x["median"], reverse=True
    )[:10]

    def _phase_basis(vals):
        return {
            "n": sum(1 for x in vals if lead_ok(x)),
            "missing_date": sum(1 for x in vals if x is None),
            "excluded_negative": sum(1 for x in vals if lead_negatif(x)),
            f"excluded_over_{LEAD_MAX_DAYS}": sum(1 for x in vals if x is not None and x > LEAD_MAX_DAYS),
        }

    return {
        "phases": {
            "req_to_order":     _stats(r2o_vals),
            "order_to_stock":   _stats(o2s_vals),
            "order_to_invoice": _stats(o2i_vals),
        },
        "slowest_suppliers": slowest,
        "slowest_suppliers_req_to_order": slowest_r2o,
        "basis": {
            "period": _period(year, company_id),
            "item_count": len(rows),
            "excluded_missing_approval_date": excluded_missing_approval_date,   # onay da sipariş tarihi de yok
            "req_to_order_kurali": REQ_TO_ORDER_KURALI,
            **M.sure_dayanagi(sum(1 for r in rows if r["onay_yok"]), sum(1 for r in rows if r["termin_once"])),
            "req_to_order": _phase_basis(r2o_vals),
            "order_to_stock": _phase_basis(o2s_vals),
            "order_to_invoice": _phase_basis(o2i_vals),
            # ortak süre kuralı (app.filters.LEAD_MAX_DAYS) — /lead-time ve /kpis ile aynı üst sınır
            "upper_bound_days": LEAD_MAX_DAYS,
            "no_supplier_rows_as_question_mark": sum(1 for r in rows if not r["supplier_name"]),
            "suppliers_with_data": sum(1 for v in sup_map.values() if v),
            "slowest_returned": len(slowest),
        },
    }


# ─── Stok gecikme analizi ─────────────────────────────────────────────────────

@router.get("/stock-delay")
def stock_delay(response: Response, year: Optional[int] = None, company_id: Optional[int] = None):
    """Fatura hızlı geldi ama mal geç — 'riskli faturalama' tespiti."""
    conn = get_db()
    y_filter, y_params = po_filter(year, company_id, kalem="oi")
    rows = conn.execute(f"""
        SELECT s.name AS supplier_name,
               po.order_no,
               po.approval_date,
               oi.invoice_date,
               oi.stock_entry_date,
               oi.amount_excl_tax,
               CAST(julianday(oi.stock_entry_date) - julianday(oi.invoice_date) AS INTEGER) AS stock_after_invoice_days
        FROM order_items oi
        JOIN purchase_orders po ON po.id = oi.order_id
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        WHERE oi.invoice_date IS NOT NULL
          AND oi.stock_entry_date IS NOT NULL
          AND julianday(oi.stock_entry_date) > julianday(oi.invoice_date)
          {y_filter}
        ORDER BY stock_after_invoice_days DESC
        LIMIT 20
    """, y_params).fetchall()
    both = "oi.invoice_date IS NOT NULL AND oi.stock_entry_date IS NOT NULL"
    b = _row(conn, f"""
        SELECT COUNT(oi.id)                                   AS item_count,
               {_cnt("oi.invoice_date IS NULL")}              AS excluded_missing_invoice_date,
               {_cnt("oi.invoice_date IS NOT NULL AND oi.stock_entry_date IS NULL")}
                                                              AS excluded_missing_stock_date,
               {_cnt(f"{both} AND julianday(oi.stock_entry_date) <= julianday(oi.invoice_date)")}
                                                              AS excluded_not_delayed,
               {_cnt(f"{both} AND julianday(oi.stock_entry_date) > julianday(oi.invoice_date)")}
                                                              AS delayed_total
        FROM order_items oi
        JOIN purchase_orders po ON po.id = oi.order_id
        WHERE 1=1 {y_filter}
    """, y_params)
    conn.close()
    result = [dict(r) for r in rows]
    b.update({"period": _period(year, company_id), "returned": len(result),
              "truncated": max(0, b["delayed_total"] - len(result))})  # LIMIT 20
    _basis_header(response, b)
    return result


# ─── Kategori harcama (Firma × Kategori heatmap verisi) ──────────────────────

@router.get("/category-spend")
def category_spend(response: Response, year: Optional[int] = None, company_id: Optional[int] = None):
    conn = get_db()
    y_filter, y_params = po_filter(year, company_id, kalem="oi")
    frm = f"""
        FROM purchase_orders po
        JOIN order_items oi ON oi.order_id = po.id
        LEFT JOIN companies c ON c.id = po.company_id
        LEFT JOIN products p ON p.id = oi.product_id
        LEFT JOIN product_categories pc ON pc.id = p.category_id
        WHERE 1=1 {y_filter}
    """
    rows = conn.execute(f"""
        SELECT
            c.id AS _firma, pc.id AS _kat,
            c.name AS company_name,
            COALESCE(pc.name, 'Diğer') AS category,
            SUM({_SPEND}) AS total_spend,
            {M.siparis_sayisi_sql()} AS order_count   -- F40: iptal dışı (Tur 17 H2)
        {frm}
        GROUP BY c.id, pc.id
        HAVING total_spend > 0
        ORDER BY total_spend DESC
    """, y_params).fetchall()
    b = _row(conn, f"""
        SELECT {_SPEND_BASIS_COLS}, {_CATEGORY_BASIS_COLS}, {_cnt("c.id IS NULL")} AS items_no_company
        {frm}
    """, y_params)
    g = _group_stats(conn, frm, "c.id, pc.id", y_params)
    result = [dict(r) for r in rows]
    _kirilim_bagla(conn, tesis_svc.etiket_sozlugu(conn), result,
                   f"""SELECT c.id AS _firma, pc.id AS _kat, oi.tesis_id, SUM({_SPEND}) AS total_spend,
                              {M.siparis_sayisi_sql()} AS order_count {frm} AND {M.IPTAL_DISI} GROUP BY c.id, pc.id, oi.tesis_id""",
                   y_params, ("_firma", "_kat"))
    conn.close()
    for d in result:
        del d["_firma"], d["_kat"]
    b.update({
        "tesis_kirilimi_kurali": "total_spend toplanir; order_count toplanmaz (karisik siparis her tesisinde sayilir)",
        "period": _period(year, company_id),
        "groups": g["groups"],
        "excluded_nonpositive_spend_groups": g["groups"] - g["positive_spend_groups"],
        "excluded_nonpositive_spend_items": g["nonpositive_group_items"],
        "returned": len(result),
    })
    _basis_header(response, b)
    return result


# ─── Ürün Detay ──────────────────────────────────────────────────────────────

_BAS_ACIKLAMA = "Tarih aralığı başlangıcı YYYY-AA-GG (dönem tarihi, dahil); `bit` ile birlikte. Yıl yerine geçer (Tur 40 R2)"
_BIT_ACIKLAMA = "Tarih aralığı bitişi YYYY-AA-GG (dahil); `bas` ile birlikte"

@router.get("/product/{product_id}/siparisler")
def product_siparisler(product_id: int, year: Optional[int] = None, company_id: Optional[int] = None,
                       limit: int = Query(15, ge=1, le=500), offset: int = Query(0, ge=0),
                       bas: Optional[str] = Query(None, max_length=10, description=_BAS_ACIKLAMA),
                       bit: Optional[str] = Query(None, max_length=10, description=_BIT_ACIKLAMA)):
    """Tur 35-D — ürün çekmecesi › Siparişler sekmesinin sayfalı ucu (sessiz kesme yok): ürün çekmecesiyle AYNI süzgeç
    (po_filter; firma yetkisi bağlantının gölge görünümlerinde) ve AYNI sıra (dönem tarihi azalan; eşitlikte kalem
    kimliği azalan — sayfalar kararlı). `total` = kapsamdaki tüm sipariş kalemi.
    Tur 40 R2: `bas`/`bit` (Ürünler tarih aralığı) — çekmeceyle aynı kural (aralık yıl yerine geçer)."""
    aralik = aralik_coz(bas, bit)
    # Tur 37-G: alan süzgeci (`?f=`) tek başına da kapsamdır (çekmeceyle aynı kural); kalem süzgeci yalnız eşleşen kalem
    flt, fp = (po_filter(year, company_id, kalem="oi", aralik=aralik)
               if (year or company_id or aralik or aktif_alanlar()) else ("", []))
    conn = get_db()
    try:
        # DENETIM-35D: var olmayan / görünmeyen ürün → 404 (kardeş uç /product/{id} ile aynı yanıt; varlık sızmaz)
        if not conn.execute("SELECT 1 FROM products WHERE id = ?", (product_id,)).fetchone():
            from fastapi import HTTPException
            raise HTTPException(404, "Ürün bulunamadı")
        rows = conn.execute(f"""
            SELECT oi.id AS item_id, po.id, po.order_no, po.approval_date, po.donem_tarihi,
                   c.code AS company_code, c.name AS company_name, oi.tesis_id, po.supplier_id, s.name AS supplier_name,
                   oi.quantity, oi.unit_price, oi.amount_excl_tax,
                   {M.para_birimi_sql()} AS currency,      -- DENETIM-35D: birim fiyatın kendi para birimi (yerel → TL)
                   NULLIF({M.birim_sql()}, '') AS unit,    -- Tur 41 B: miktarın ölçü birimi (BIRIM_KURALI; bilinmiyor → null)
                   oi.delivery_status, oi.invoice_status
            FROM order_items oi
            JOIN purchase_orders po ON po.id = oi.order_id
            LEFT JOIN companies c ON c.id = po.company_id
            LEFT JOIN suppliers s ON s.id = po.supplier_id
            WHERE oi.product_id = ? {flt}
            ORDER BY po.donem_tarihi DESC, oi.id DESC
            LIMIT ? OFFSET ?
        """, [product_id] + list(fp) + [limit, offset]).fetchall()
        total = conn.execute(f"""
            SELECT COUNT(*) FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
            WHERE oi.product_id = ? {flt}
        """, [product_id] + list(fp)).fetchone()[0]
        return {"data": tesis_svc.satir_etiketle(conn, [dict(r) for r in rows]), "total": total, "limit": limit, "offset": offset,
                "basis": {"siralama": "dönem tarihi azalan, eşitlikte kalem kimliği azalan",
                          "birim_fiyat": "kalemin kendi para biriminde (çevrilmez)"}}
    finally:
        conn.close()


# Tur 41 B: tedarikçi ortalama birim fiyatına giren kalem — iptal dışı, birim fiyatı ve miktarı > 0
_AGIRLIK = f"({M.IPTAL_DISI} AND oi.unit_price > 0 AND oi.quantity > 0)"


@router.get("/product/{product_id}")
def product_detail(product_id: int, year: Optional[int] = None, company_id: Optional[int] = None,
                   bas: Optional[str] = Query(None, max_length=10, description=_BAS_ACIKLAMA),
                   bit: Optional[str] = Query(None, max_length=10, description=_BIT_ACIKLAMA)):
    """Tek ürün için: tedarikçi karşılaştırması, sipariş listesi, ABC sınıfı (fiyat geçmişi: /api/products/{id}/fiyat-gecmisi).
    Tur 22-D: `year`/`company_id` verilirse tüm bloklar (ABC dahil) ürün listesiyle AYNI süzgeçten (po_filter; firma
    yetkisi dahil) — çekmece kapsam çipiyle sayı çelişmez. Parametre yoksa tüm dönem (geri uyum).
    Tur 40 R2: `bas`/`bit` — Ürünler'in tarih aralığı (filters.DONEM_KURALI: aralık yıl YERİNE geçer); çekmece satırla
    AYNI kalem kümesinden hesaplar (satır tutarı = çekmece tutarı). Geçersiz aralık 400 (aralik_coz)."""
    aralik = aralik_coz(bas, bit)
    yil_yok = year if (aralik and year) else None
    if aralik:
        year = None                       # aralık yıl yerine geçer (ürün listesiyle aynı)
    # Tur 37-G: alan süzgeci (`?f=`) tek başına da kapsamdır (yalnız yıl/firma değil); kalem süzgecinde TÜM bloklar
    # yalnız eşleşen kalemleri sayar (po_filter kalem kapsamı — Pareto, ürün listesi ve Özet ile aynı küme)
    kapsamli = bool(year or company_id or aralik or aktif_alanlar())
    flt, fp = po_filter(year, company_id, kalem="oi", aralik=aralik) if kapsamli else ("", [])
    conn = get_db()

    # Ürün bilgisi
    product = conn.execute("""
        SELECT p.*, pc.name AS category_name
        FROM products p
        LEFT JOIN product_categories pc ON pc.id = p.category_id
        WHERE p.id = ?
    """, (product_id,)).fetchone()
    if not product:
        from fastapi import HTTPException
        raise HTTPException(404, "Ürün bulunamadı")

    # Yıllık harcama trendi
    spend_by_year = conn.execute(f"""
        SELECT strftime('%Y', po.donem_tarihi) AS year,
               SUM({_SPEND}) AS total_spend,
               {M.siparis_sayisi_sql()} AS order_count,   -- Tur 22-D: ürün listesiyle aynı sayım (iptal dışı)
               AVG(CASE WHEN {M.IPTAL_DISI} THEN oi.unit_price END) AS avg_unit_price   -- Tur 41 D: iptal dışı
        FROM order_items oi
        JOIN purchase_orders po ON po.id = oi.order_id
        WHERE oi.product_id = ? AND po.donem_tarihi IS NOT NULL {flt}
        GROUP BY year HAVING {M.kalem_sayisi_sql()} > 0 ORDER BY year
    """, [product_id] + fp).fetchall()

    # Tedarikçi karşılaştırması — X6: fiyat yalnız AYNI ürün + AYNI para birimi içinde ortalanır. Satır = tedarikçi ×
    # para birimi; karışık para birimli tedarikçi birden çok satır alır. TRY'ye çevrilmiş tek fiyat ortalaması YOK
    # (total_spend kur çevrimli harcamadır, fiyat değildir).
    supplier_comparison = conn.execute(f"""
        SELECT s.id AS supplier_id, s.name AS supplier_name,
               {M.para_birimi_sql()} AS currency,
               NULLIF({M.birim_sql()}, '') AS unit,        -- Tur 41 B: satır = tedarikçi × para birimi × ölçü birimi
               {M.siparis_sayisi_sql()} AS order_count,   -- Tur 22-D: ürün listesiyle aynı sayım (iptal dışı)
               SUM({_SPEND}) AS total_spend,
               MIN(CASE WHEN {M.IPTAL_DISI} THEN oi.unit_price END) AS min_price,   -- Tur 41 D: iptal fiyat değil
               MAX(CASE WHEN {M.IPTAL_DISI} THEN oi.unit_price END) AS max_price,
               -- Tur 41 B: MİKTAR AĞIRLIKLI (Σ fiyat×miktar ÷ Σ miktar), iptal dışı, fiyatı ve miktarı > 0 kalemlerden;
               -- birim satır anahtarında olduğundan farklı birimler ortalanmaz. Uygun kalem yoksa null (0 değil)
               SUM(CASE WHEN {_AGIRLIK} THEN oi.unit_price * oi.quantity END)
                 / SUM(CASE WHEN {_AGIRLIK} THEN oi.quantity END) AS avg_price,
               SUM(CASE WHEN {_AGIRLIK} THEN 1 ELSE 0 END) AS avg_price_n,
               {lead_avg_sql(_LEAD)} AS avg_lead_days,
               MAX(CASE WHEN {M.IPTAL_DISI} THEN po.donem_tarihi END) AS last_order_date,
               {otif_sql()} AS otif_pct
        FROM order_items oi
        JOIN purchase_orders po ON po.id = oi.order_id
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        WHERE oi.product_id = ? {flt}
        GROUP BY po.supplier_id, 3, 4 HAVING {M.kalem_sayisi_sql()} > 0   -- Tur 41 D: yalnız iptal satırı tedarikçi değil
        ORDER BY total_spend DESC, po.supplier_id, 3, 4
    """, [product_id] + fp).fetchall()      # T17C: 3 = para birimi (kalem düzeyi; ad 'currency' artık iki tabloda da var); 4 = birim

    # Tur 90 (M.KAPSAM_HESAP_KURALI): çekmecenin "Tedarikçi" sayısı şirket genelinden (firma/yıl + yetki; Ürünler satırıyla
    # aynı yardımcı) — alan süzgeci yalnız tedarikçi karşılaştırma LİSTESİNİ daraltır, öbür tedarikçiyi gizleyip sahte
    # "tek tedarikçi" göstermez. Süzgeç yoksa None: arayüz listedeki tedarikçi sayısını kullanır (aynı küme).
    kapsam_ted = M.kapsam_tedarikci_sayilari(conn, year, company_id, [product_id], aralik=aralik)

    # Fiyat geçmişi burada YOK (Tur 7 KAPI kararı 2): tüm dönem, seri ayrımlı uç /api/products/{id}/fiyat-gecmisi

    # Son siparişler
    recent_orders = conn.execute(f"""
        SELECT po.id, po.order_no, po.approval_date, po.donem_tarihi,
               c.code AS company_code, c.name AS company_name, oi.tesis_id, s.name AS supplier_name,
               oi.quantity, oi.unit_price, oi.amount_excl_tax,
               oi.delivery_status, oi.invoice_status
        FROM order_items oi
        JOIN purchase_orders po ON po.id = oi.order_id
        LEFT JOIN companies c ON c.id = po.company_id
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        WHERE oi.product_id = ? {flt}
        ORDER BY po.donem_tarihi DESC, oi.id DESC      -- aynı gün: kayıt sırası (kararlı; Siparişler sekmesiyle aynı)
        LIMIT 15
    """, [product_id] + fp).fetchall()
    recent_satirlar = tesis_svc.satir_etiketle(conn, [dict(r) for r in recent_orders])

    # ABC sınıfı (tüm ürünlerin pareto sıralamasında nerede?) — Tur 37-F/37-G: kapsamlıysa kalem düzeyi süzgeç de kalem
    # düzeyinde (flt kalem kapsamlı; Pareto ve ürün listesiyle aynı küme)
    all_spend = conn.execute(f"""
        SELECT oi.product_id, SUM({_SPEND}) AS spend
        FROM order_items oi
        JOIN purchase_orders po ON po.id = oi.order_id
        WHERE 1=1 {flt}
        GROUP BY oi.product_id ORDER BY spend DESC, oi.product_id
    """, list(fp)).fetchall()
    total_all = sum(r["spend"] or 0 for r in all_spend)
    abc_class = "C"
    abc_found = False
    # Sınıf TEK YARDIMCIDAN (Tur 5 E2a son tur): payı eklenmeden ÖNCEKİ kümülatif; toplam ≤ 0 → bulunamadı
    siniflar = M.kumulatif_sinifla((r["spend"] for r in all_spend), total_all, M.ABC_ESIKLERI, M.ABC_KALAN)
    for r, s in zip(all_spend, siniflar or ()):
        if r["product_id"] == product_id:
            abc_class = s[0]
            abc_found = True
            break

    b = _row(conn, f"""
        SELECT {_SPEND_BASIS_COLS},
               {_cnt("po.approval_date IS NULL")}                AS missing_approval_date,
               {_cnt("oi.unit_price IS NULL")}                   AS null_unit_price,
               {_cnt("oi.unit_price <= 0")}                      AS nonpositive_unit_price_in_avg,
               {_cnt("oi.stock_entry_date IS NULL")}             AS missing_stock_date,
               {_cnt(lead_negative_sql(_LEAD))}                  AS lead_excluded_negative,
               {_cnt(f"{_LEAD} > {LEAD_MAX_DAYS}")}              AS lead_excluded_over_365,
               {otif_missing_sql()}                              AS missing_delivery_status,
               {_cnt("po.supplier_id IS NULL")}                  AS items_no_supplier,
               {_cnt(f"oi.stock_entry_date IS NOT NULL AND {_BAS} IS NULL")} AS lead_missing_start_date,
               {M.sure_sayaclari_sql(lead_valid_sql(_LEAD))}
        FROM order_items oi
        JOIN purchase_orders po ON po.id = oi.order_id
        WHERE oi.product_id = ? {flt}
    """, [product_id] + fp)
    conn.close()
    # Tur 47 A: avg_lead_days başlangıcı onay ?? sipariş tarihi — yedek + termin onaydan önce sayaçları (missing_approval_date
    # artık dışlama değil, bilgi: o kalemler sipariş tarihiyle süreye girer)
    b.update(M.sure_dayanagi(b["onay_yok_kalem"], b["termin_onaydan_once_kalem"]))
    b.update({
        "filter_applied": kapsamli,  # Tur 22-D: year/company_id verildiyse tüm bloklar o kapsamda
        "kapsam": {"year": year, "company_id": company_id} if aralik is None else
                  {"year": None, "company_id": company_id, "bas": aralik[0], "bit": aralik[1], "yil_yok_sayildi": yil_yok,
                   "donem_kurali": DONEM_KURALI},
        # ürün harcama listesinde yoksa abc_class varsayılan "C" kalır (sessiz varsayılan)
        "abc_found": abc_found,
        "abc_default_c": not abc_found,
        "tedarikci_sayisi_kurali": M.TEDARIKCI_SAYISI_DAYANAGI,
        "recent_orders_returned": len(recent_orders),
        # X6: tedarikçi karşılaştırması tedarikçi × para birimi satırıdır; birden çok para birimli tedarikçi sayısı
        "supplier_comparison_rule": ("aynı ürün, aynı para birimi, aynı ölçü birimi (tedarikçi × para birimi × birim "
                                     "satırı; çevrilmiş ortalama yok) · ortalama birim fiyat miktar ağırlıklı, iptal "
                                     "dışı, fiyatı ve miktarı > 0 kalemlerden (avg_price_n)"),
        "suppliers_multi_currency": sum(1 for v in Counter(sid for sid, _pb in
                                                           {(x["supplier_id"], x["currency"]) for x in supplier_comparison}
                                                           ).values() if v > 1),
    })

    return {
        "product": dict(product),
        "abc_class": abc_class,
        "spend_by_year": [dict(r) for r in spend_by_year],
        "supplier_comparison": [dict(r) for r in supplier_comparison],
        "supplier_count": None if kapsam_ted is None else kapsam_ted.get(product_id, 0),
        "recent_orders": recent_satirlar,
        "basis": b,
    }


# ─── Serbest kırılım (breakdown) ─────────────────────────────────────────────
# Boyut: standart (cap_svc.STANDARD_DIMS) YA DA field_registry / tanınan alan (extra JSON).
# SQL'e yalnız izinli listedeki ifadeler girer; extra anahtarı JSON yolu PARAMETRESİ olarak geçer.
# Kırmızı çizgi 1: boş değerli kayıt "(boş)" satırına düşer, ilk-N dışı "Diğer" satırında toplanır —
# hiçbir kalem sessizce düşmez; ölçü için dışlananlar sebebiyle `basis`te.

from fastapi import Depends, HTTPException, Query  # noqa: E402
from app.auth import etkin_yetki, get_current_user  # noqa: E402
from app.services import capabilities as cap_svc  # noqa: E402
from app.services import tesis as tesis_svc  # noqa: E402
from app.services.importer import RECOGNIZED_FIELDS  # noqa: E402

_BD_FROM = """
    FROM order_items oi
    JOIN purchase_orders po ON po.id = oi.order_id
    LEFT JOIN companies c ON c.id = po.company_id
    LEFT JOIN suppliers s ON s.id = po.supplier_id
    LEFT JOIN products p ON p.id = oi.product_id
    LEFT JOIN product_categories pc ON pc.id = p.category_id
    LEFT JOIN tesisler tes ON tes.id = oi.tesis_id
    WHERE 1=1 {flt}
"""

# Ölçüler iç sorgunun sütunları üzerinden ({a} = takma ad). n: ölçüye giren kayıt sayısı.
# additive: satır değerlerinin toplamı genel toplama eşit mi (oran/ortalama/farklı sayım: hayır).
# Harcamanın n'i TL toplamına GERÇEKTEN giren kalemdir (kur çevrimli tutarı olan): kur yok kalem n'e girmez,
# satır/hücre/toplamda `kur_yok` olarak AYRI sayılır — rapor motoru da bu sözlüğü kullanır (kural tek yerde).
# Rapor düzeltme B1: İPTAL kalemin spend'i 0'dır (metrikler.spend_sql) — toplama bir şey katmaz, n'e de GİRMEZ
# (`iid` iptal dışı kalem kimliği; kalem sayısıyla aynı küme). Eskiden COUNT(spend) iptalleri sayıyordu (n > kalem).
_BD_MEASURES = {
    "harcama":          {"title": "Harcama (TRY, kur çevrimli)", "sql": "SUM({a}.spend)",
                         "n": "COUNT(CASE WHEN {a}.iid IS NOT NULL THEN {a}.spend END)", "additive": True},
    "siparis_sayisi":   {"title": "Sipariş sayısı", "sql": "COUNT(DISTINCT {a}.oid)",
                         "n": "COUNT({a}.iid)", "additive": False},
    "kalem_sayisi":     {"title": "Kalem sayısı", "sql": "COUNT({a}.iid)",
                         "n": "COUNT({a}.iid)", "additive": True},
    # Rapor 1/3 EK: tedarikçi sayısının n'i de iptal dışı kalemdir (harcama n'i ile aynı sınıf; eskiden COUNT(sid))
    # Tur 41 D: değeri de iptal dışı (yalnız iptal kalemli tedarikçi sayılmaz; n ile aynı küme)
    "tedarikci_sayisi": {"title": "Tedarikçi sayısı", "sql": "COUNT(DISTINCT CASE WHEN {a}.iid IS NOT NULL THEN {a}.sid END)",
                         "n": "COUNT(CASE WHEN {a}.iid IS NOT NULL THEN {a}.sid END)", "additive": False},
    "otif":             {"title": "Tam teslim %", "sql": otif_sql(alias="{a}"),
                         "n": otif_n_sql(alias="{a}"), "additive": False},
    "teslim_suresi":    {"title": "Ort. teslim süresi (gün, sipariş onayı → stok girişi)",
                         "sql": lead_avg_sql("{a}.lead"),
                         "n": _cnt(lead_valid_sql("{a}.lead")), "additive": False},
}


def _bd_dim(conn, dim: str, param: str) -> dict:
    """Boyut adını izinli listeden çözer; bilinmeyen → 400. Ham ad SQL'e ASLA girmez. Tur 77: kapılı boyut (tesis) kapı
    açıkken çekirdektir (aynı anahtarlı serbest alana `alan:<anahtar>` ile ulaşılır); kapı kapalıyken aynı anahtarlı serbest
    alan varsa eski yol aynen çalışır, yoksa 400: ölçülmemiş veri tek "atanmamış" satırı olarak gösterilmez."""
    if dim in cap_svc.KAPILI_DIMS:
        if tesis_svc.boyut_acik(conn):
            d = cap_svc.KAPILI_DIMS[dim]
            return {"dim": dim, "title": d["title"], "source": "standart", "entity": None,
                    "key": d["key"], "label": d["label"], "params": [], "bos_etiket": d["bos_etiket"]}
        if not any(r["key"] == dim for r in cap_svc.registry(conn)):
            raise HTTPException(400, f"Tesis kırılımı kapalı: tesis ataması yapılmış kalem yok ya da tesis boyutu "
                                     f"açılmamış ({param})")
    if dim in cap_svc.STANDARD_DIMS and dim not in cap_svc.KAPILI_DIMS:     # kapı kapalı: yukarıdaki kural, serbest alan yolu
        d = cap_svc.STANDARD_DIMS[dim]
        return {"dim": dim, "title": d["title"], "source": "standart", "entity": None,
                "key": d["key"], "label": d["label"], "params": []}
    key = dim[len(cap_svc.FIELD_PREFIX):] if dim.startswith(cap_svc.FIELD_PREFIX) else dim
    reg = {r["key"]: r for r in cap_svc.registry(conn)}
    if key in reg:
        entity, title, source = reg[key]["entity"], reg[key]["label"], reg[key]["source"]
    elif key in RECOGNIZED_FIELDS:
        spec = RECOGNIZED_FIELDS[key]
        entity, title, source = spec["entity"], spec["label"], "taninan"
    else:
        raise HTTPException(400, f"Bilinmeyen kırılım boyutu ({param})")
    if entity not in cap_svc.BREAKABLE_ENTITIES:
        raise HTTPException(400, f"Bu alan sipariş kalemlerine bağlı değil, kırılımda kullanılamaz ({param})")
    expr, xp = cap_svc.extra_value_expr(entity, key)
    return {"dim": cap_svc.FIELD_PREFIX + key, "title": title, "source": source, "entity": entity,
            "key": expr, "label": expr, "params": xp + xp}


def _tesis_kapsama(conn, flt: str, fparams: list) -> dict:
    """Süzgeç kapsamında (`flt`, kalem="oi") atanmış / atanmamış kalem + görünen tüm veride kapsama. Atanmamış kalem hiçbir
    tesise sayılmaz, 0 da değildir: ayrı kovadır."""
    r = conn.execute(f"""SELECT COUNT(CASE WHEN {M.IPTAL_DISI} THEN oi.id END) AS n,
                                COUNT(CASE WHEN {M.IPTAL_DISI} THEN oi.tesis_id END) AS atanmis FROM order_items oi
                         JOIN purchase_orders po ON po.id = oi.order_id WHERE 1=1 {flt}""", fparams).fetchone()
    return {"kalem_atanmis": r["atanmis"], "kalem_atanmamis": r["n"] - r["atanmis"], "tum_veri": tesis_svc.kapsama(conn),
            "kural": "kalem_atanmis/kalem_atanmamis iptal disi; tum_veri ham sayim, iptal dahil"}


def _bd_bucket(col: str, top: list):
    """Kova: boş → 'bos', ilk-N → 'deger' (anahtarıyla), kalan → 'diger'. İlk-N değerleri parametredir."""
    if top:
        ph = ",".join("?" for _ in top)
        b = f"CASE WHEN t.{col} IS NULL THEN 'bos' WHEN t.{col} IN ({ph}) THEN 'deger' ELSE 'diger' END"
        k = f"CASE WHEN t.{col} IN ({ph}) THEN t.{col} END"
        return b, k, list(top) + list(top)
    return f"CASE WHEN t.{col} IS NULL THEN 'bos' ELSE 'diger' END", "NULL", []


_BD_KIND_ORDER = {"deger": 0, "diger": 1, "bos": 2}


@router.get("/breakdown")
def breakdown(dim: str = "firma", measure: str = "harcama", dim2: Optional[str] = None,
              limit: int = Query(50, ge=1, le=500), year: Optional[int] = None,
              company_id: Optional[int] = None, user: dict = Depends(get_current_user)):
    if measure not in _BD_MEASURES:
        raise HTTPException(400, "Bilinmeyen ölçü (measure)")
    # Rapor 1/3 EK: kişi adı taşıyan boyut (satınalmacı, talep eden, onaylayan…) Keşfet'te de yalnız `ekip.kisi` ile —
    # rapor motorunun AYNI kuralı (rapor_motoru.kisi_boyutu_mu); hiçbir sorgu koşmadan 403.
    from app.services.rapor_motoru import (KISI_ANAHTARI, KISI_IZNI_YOK, SATINALMACI_YOK, kisi_boyutu_mu,
                                           satinalmaci_boyutu_mu, satinalmaci_kapali)
    if any(d and kisi_boyutu_mu(d) for d in (dim, dim2)) and KISI_ANAHTARI not in etkin_yetki(user).acik:
        raise HTTPException(403, KISI_IZNI_YOK)
    # Tur 53-P5: satınalmacı adı anahtarı kapalıysa satınalmacı boyutuyla Keşfet 403 (rapor motoruyla AYNI kural)
    if any(d and satinalmaci_boyutu_mu(d) for d in (dim, dim2)) and satinalmaci_kapali(etkin_yetki(user).acik):
        raise HTTPException(403, SATINALMACI_YOK)
    m = {k: (v.format(a="t") if isinstance(v, str) else v) for k, v in _BD_MEASURES[measure].items()}
    mu = {k: (v.format(a="u") if isinstance(v, str) else v) for k, v in _BD_MEASURES[measure].items()}
    conn = get_db()
    try:
        d1 = _bd_dim(conn, dim, "dim")
        d2 = _bd_dim(conn, dim2, "dim2") if dim2 else None
        if d2 and d2["dim"] == d1["dim"]:
            raise HTTPException(400, "dim ve dim2 aynı olamaz")
        flt, fparams = po_filter(year, company_id, kalem="oi")

        # İç sorgu: her kalem bir satır; boyut anahtarları + ölçü hammaddesi
        k2, l2 = (d2["key"], d2["label"]) if d2 else ("NULL", "NULL")
        inner = f"""
            SELECT {d1['key']} AS k1, {d1['label']} AS l1, {k2} AS k2, {l2} AS l2,
                   -- Tur 17 H2: sipariş/kalem sayısı iptal dışı (tek sayım kuralı); OTIF için durum sütunu
                   CASE WHEN {M.IPTAL_DISI} THEN oi.id END AS iid, CASE WHEN {M.IPTAL_DISI} THEN po.id END AS oid,
                   po.supplier_id AS sid, oi.line_status AS line_status,
                   {_SPEND} AS spend, oi.amount_excl_tax AS amt,
                   CASE WHEN {_NON_LOCAL} THEN 1 ELSE 0 END AS non_local,
                   CASE WHEN {rate_missing_sql()}
                        THEN 1 ELSE 0 END AS no_rate,
                   oi.id AS id, oi.delivery_status AS delivery_status,
                   oi.quantity AS quantity, oi.received_qty AS received_qty,   -- Tur 47 B: tam teslim toleransı
                   {_LEAD} AS lead,
                   {M.onay_yok_sql()} AS onay_yok, {M.termin_onaydan_once_sql()} AS termin_once
            {_BD_FROM.format(flt=flt)}
        """
        iparams = d1["params"] + (d2["params"] if d2 else []) + fparams

        def ranked(col):
            rows = conn.execute(f"""
                SELECT t.{col} AS k, {m['sql']} AS v FROM ({inner}) t
                WHERE t.{col} IS NOT NULL GROUP BY t.{col}
                ORDER BY v IS NULL, v DESC, t.{col}
            """, iparams).fetchall()
            return [r["k"] for r in rows]

        def agg(buckets):
            """buckets: [(anahtar sütunu, etiket sütunu, ilk-N listesi)] → kova başına ölçü + sayaçlar."""
            sel, bp = [], []
            for i, (col, lab, top) in enumerate(buckets):
                b, k, p = _bd_bucket(col, top)
                sel.append(f"{b} AS b{i}, {k} AS kk{i}, t.{lab} AS lab{i}")
                bp += p
            outer = ", ".join(f"u.b{i}, u.kk{i}, MAX(u.lab{i}) AS lab{i}" for i in range(len(buckets)))
            grp = ", ".join(f"u.b{i}, u.kk{i}" for i in range(len(buckets)))
            return [dict(r) for r in conn.execute(f"""
                SELECT {outer}, COUNT(u.iid) AS item_count, COUNT(DISTINCT u.oid) AS order_count,
                       {mu['sql']} AS value, {mu['n']} AS n, {_cnt('u.no_rate = 1')} AS kur_yok
                FROM (SELECT t.*, {', '.join(sel)} FROM ({inner}) t) u
                GROUP BY {grp}
            """, bp + iparams).fetchall()]

        def shape(r, i, top, groups_total, bos_etiket="(boş)"):
            kind = r[f"b{i}"]
            out = {"key": r[f"kk{i}"] if kind == "deger" else None, "kind": kind}
            if kind == "deger":
                out["label"] = r[f"lab{i}"] if r[f"lab{i}"] is not None else str(r[f"kk{i}"])
                out["_rank"] = top.index(r[f"kk{i}"])
            elif kind == "bos":
                out["label"], out["_rank"] = bos_etiket, 0
            else:
                out["label"], out["_rank"] = "Diğer", 0
                out["groups"] = groups_total - len(top)
            return out

        def order(rows):
            rows.sort(key=lambda x: (_BD_KIND_ORDER[x["kind"]], x.pop("_rank")))
            return rows

        bos1 = d1.get("bos_etiket", "(boş)")
        bos2 = d2.get("bos_etiket", "(boş)") if d2 else "(boş)"
        top1 = ranked("k1")
        g1 = len(top1)
        top1 = top1[:limit]
        rows = order([{**shape(r, 0, top1, g1, bos1), "value": r["value"], "n": r["n"], "kur_yok": r["kur_yok"],
                       "item_count": r["item_count"], "order_count": r["order_count"]}
                      for r in agg([("k1", "l1", top1)])])

        columns, g2, top2 = None, 0, []
        if d2:
            top2 = ranked("k2")
            g2 = len(top2)
            top2 = top2[:limit]
            columns = order([{**shape(r, 0, top2, g2, bos2), "value": r["value"], "n": r["n"],
                              "kur_yok": r["kur_yok"], "item_count": r["item_count"]}
                             for r in agg([("k2", "l2", top2)])])
            cells: dict = defaultdict(list)
            for r in agg([("k1", "l1", top1), ("k2", "l2", top2)]):
                cells[(r["b0"], r["kk0"])].append({**shape(r, 1, top2, g2, bos2), "value": r["value"],
                                                   "n": r["n"], "kur_yok": r["kur_yok"],
                                                   "item_count": r["item_count"]})
            for row in rows:
                row["cells"] = order(cells.get((row["kind"], row["key"]), []))

        t = _row(conn, f"""
            SELECT COUNT(t.iid) AS item_count, COUNT(DISTINCT t.oid) AS order_count,
                   {m['sql']} AS total, {m['n']} AS n,
                   {_cnt('t.k1 IS NULL')} AS dim_empty_items,
                   {_cnt('t.k2 IS NULL')} AS dim2_empty_items,
                   {_cnt('t.amt IS NULL')} AS missing_amount,
                   {_cnt('t.non_local = 1')} AS non_try_items,
                   {_cnt('t.no_rate = 1')} AS missing_rate,
                   {_cnt('t.sid IS NULL')} AS items_no_supplier,
                   {otif_missing_sql(alias='t')} AS missing_delivery_status,
                   {_cnt('t.lead IS NULL')} AS lead_missing_date,
                   {_cnt(lead_negative_sql('t.lead'))} AS lead_excluded_negative,
                   {_cnt(f't.lead > {LEAD_MAX_DAYS}')} AS lead_excluded_over_365,
                   {_cnt(f"{lead_valid_sql('t.lead')} AND t.onay_yok")} AS lead_onay_yok,
                   {_cnt(f"{lead_valid_sql('t.lead')} AND t.termin_once")} AS lead_termin_once
            FROM ({inner}) t
        """, iparams)
        # kalemsiz sipariş sayacı: kalem satırı yok → sipariş düzeyi süzgeç (kalem kapsamı burada anlamsız)
        sflt, sparams = po_filter(year, company_id, kalem=None)
        orders_without_items = _row(conn, f"""
            SELECT COUNT(*) AS n FROM purchase_orders po
            WHERE NOT EXISTS (SELECT 1 FROM order_items oi WHERE oi.order_id = po.id) {sflt}
        """, sparams)["n"]
        tesis_ek = ({"tesis_kapsama": _tesis_kapsama(conn, flt, fparams)}
                    if "tesis" in (d1["dim"], d2["dim"] if d2 else None) else {})
    finally:
        conn.close()

    excluded = {
        "harcama": {"missing_amount": t["missing_amount"],
                    "non_try_items": t["non_try_items"], "missing_rate": t["missing_rate"]},
        "siparis_sayisi": {},
        "kalem_sayisi": {},
        "tedarikci_sayisi": {"items_no_supplier": t["items_no_supplier"]},
        "otif": {"missing_delivery_status": t["missing_delivery_status"]},
        "teslim_suresi": {"missing_date": t["lead_missing_date"],
                          "negative": t["lead_excluded_negative"],
                          "over_365": t["lead_excluded_over_365"],
                          **M.sure_dayanagi(t["lead_onay_yok"], t["lead_termin_once"])},
    }[measure]

    def pub(d):
        return None if d is None else {k: d[k] for k in ("dim", "title", "source", "entity")}

    return {
        "dim": pub(d1),
        "dim2": pub(d2),
        "measure": {"key": measure, "title": m["title"], "additive": m["additive"]},
        "total": t["total"],
        "rows": rows,
        "columns": columns,
        "basis": {
            "period": _period(year, company_id),
            "item_count": t["item_count"],
            "order_count": t["order_count"],
            # /kpis order_count kalemsiz siparişleri de sayar; kırılım kalem tabanlıdır → bunlar dışarıda
            "orders_without_items": orders_without_items,
            "dim_empty_items": t["dim_empty_items"],
            "dim2_empty_items": t["dim2_empty_items"] if d2 else None,
            "groups": g1,
            "shown_groups": len(top1),
            "other_groups": g1 - len(top1),
            "groups2": g2 if d2 else None,
            "shown_groups2": len(top2) if d2 else None,
            "limit": limit,
            "measure_n": t["n"],
            "measure_excluded": excluded,
            # kur yok kalem: harcamada TL toplamına ve n'e girmez, ayrı sayılır (satırlarda da `kur_yok`)
            "kur_yok": t["missing_rate"],
            # false: bir sipariş/tedarikçi birden çok satırda sayılabilir; oran/ortalama toplanmaz
            "rows_sum_to_total": m["additive"],
            "null_value_means": "veri yok (0 degil)",
            **tesis_ek,
        },
    }


# ─── Tur 42 K1: söz verilen / gerçekleşen teslim süresi + parçalı alım (hazır rapor kaynakları) ──────────────────

def _basisli(d: dict) -> dict:
    """Kırmızı çizgi 1 (tests/test_dayanak_genis.py): her analytics ucu `basis` taşır. Servis dayanağı `dayanak`
    adıyla döner (hazır rapor yolları onu okur); `basis` AYNI dayanaktır — ikinci hesap yok."""
    d["basis"] = d["dayanak"]
    return d


@router.get("/teslim-sozu")
def teslim_sozu(year: Optional[int] = None, company_id: Optional[int] = None,
                bas: Optional[str] = Query(None, max_length=10, description="Dönem başlangıcı YYYY-AA-GG (dönem tarihi, dahil)"),
                bit: Optional[str] = Query(None, max_length=10, description="Dönem bitişi YYYY-AA-GG (dahil)"),
                kirilim: str = Query("tedarikci", description="tedarikci | urun | kategori")):
    """Söz verilen (termin − onay) ile gerçekleşen (stok giriş − onay) teslim süresi, kırılım başına
    (app.services.analytics.teslim_sozu). İptal kalem hariç; açık kalem veri tarihine göre ayrı sayılır."""
    from fastapi import HTTPException
    from app.services.analytics.teslim_sozu import teslim_sozu as hesap
    aralik = aralik_coz(bas, bit)
    conn = get_db()
    try:
        return _basisli(hesap(conn, year, company_id, aralik=aralik, kirilim=kirilim))
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        conn.close()


@router.get("/parcali-alim")
def parcali_alim(year: Optional[int] = None, company_id: Optional[int] = None,
                 bas: Optional[str] = Query(None, max_length=10, description="Dönem başlangıcı YYYY-AA-GG (dönem tarihi, dahil)"),
                 bit: Optional[str] = Query(None, max_length=10, description="Dönem bitişi YYYY-AA-GG (dahil)"),
                 gun: int = Query(7, description="Pencere (gün, 1–365)"),
                 en_az: int = Query(2, description="Pencerede en az sipariş (2–50)"),
                 product_id: Optional[int] = Query(None, description="Yalnız bu ürün (ürün çekmecesi)")):
    """Parçalı alım: aynı tedarikçiden aynı ürün, `gun` günlük pencerede en az `en_az` sipariş (tanım TEK yerde:
    app.services.analytics.parcali_alim). Birim bazında; farklı birim toplanmaz; iptal kalem hariç."""
    from fastapi import HTTPException
    from app.services.analytics.parcali_alim import parcali_alim as hesap
    aralik = aralik_coz(bas, bit)
    conn = get_db()
    try:
        return _basisli(hesap(conn, year, company_id, aralik=aralik, gun=gun, en_az=en_az, product_id=product_id))
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        conn.close()


@router.get("/teslim-durumu")
def teslim_durumu(year: Optional[int] = None, company_id: Optional[int] = None,
                  bas: Optional[str] = Query(None, max_length=10, description="Dönem başlangıcı YYYY-AA-GG (dönem tarihi, dahil)"),
                  bit: Optional[str] = Query(None, max_length=10, description="Dönem bitişi YYYY-AA-GG (dahil)")):
    """Tur 48-R: teslim durumu dağılımı (tam / eksik / fazla / teslim edilmedi / sürüyor) tedarikçi ve ay başına
    (app.services.analytics.teslim_durumu — sınıflar metriklerin tek tanımlarından). İptal kalem hariç."""
    from app.services.analytics.teslim_durumu import teslim_durumu as hesap
    aralik = aralik_coz(bas, bit)
    conn = get_db()
    try:
        return _basisli(hesap(conn, year, company_id, aralik=aralik))
    finally:
        conn.close()


@router.get("/siparis-aliskanligi")
def siparis_aliskanligi(year: Optional[int] = None, company_id: Optional[int] = None,
                        bas: Optional[str] = Query(None, max_length=10, description="Dönem başlangıcı YYYY-AA-GG (dönem tarihi, dahil)"),
                        bit: Optional[str] = Query(None, max_length=10, description="Dönem bitişi YYYY-AA-GG (dahil)"),
                        kirilim: str = Query("urun", description="urun | urun_tedarikci"),
                        limit: int = Query(500, description="Satır (1–5000); özet ve toplam_satir tüm gruplardan")):
    """Tur 48-R: sipariş alışkanlığı — ürün (× tedarikçi) başına sipariş sayısı, medyan sipariş aralığı, miktar, son ve
    beklenen sonraki sipariş, en sık gün/ay (tanım TEK yerde: app.services.analytics.siparis_aliskanligi). Az veri = null."""
    from fastapi import HTTPException
    from app.services.analytics.siparis_aliskanligi import siparis_aliskanligi as hesap
    aralik = aralik_coz(bas, bit)
    conn = get_db()
    try:
        return _basisli(hesap(conn, year, company_id, aralik=aralik, kirilim=kirilim, limit=limit))
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        conn.close()
