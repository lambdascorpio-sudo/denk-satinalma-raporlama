"""
Söz verilen ile gerçekleşen teslim süresi (Tur 42 K1). Uç: GET /api/analytics/teslim-sozu.

KURALLAR
- Başlangıç = termin başlangıcı (metrikler.termin_baslangic: onay tarihi, yoksa sipariş tarihi — Tur 47 A; yedek
  kullanılan kalem dayanakta "onay tarihi yok — sipariş tarihi kullanıldı (N kalem)").
  Söz verilen süre = söz verilen teslim tarihi (oi.promised_date) − başlangıç, gün.
  Gerçekleşen süre = stok giriş tarihi (oi.stock_entry_date) − başlangıç. Sapma = stok giriş − söz verilen (artı = geç).
- Kıyaslanan kalem: teslim edilmiş (açık değil, stok girişi dolu), termin dolu, gerçekleşen süre 0–LEAD_MAX_DAYS gün.
  Gerçekleşen süresi negatif/aşırı olan kalem hesaba girmez, "tutarsız tarih" sayılır (0 uydurulmaz). Termini
  başlangıçtan önce olan kalem (termin onaydan önce) DIŞLANMAZ: gerçekleşen süre ve sapmaya girer, söz verilen süresi
  negatif yazılmaz (ortalamaya girmez), ayrı sayılır. Söz verilen süresi LEAD_MAX_DAYS'i aşan kalem tutarsız sayılır.
- Açık kalem (metrikler.ACIK_KALEM — stok girişi boş ya da 'Kısmen'; Python eşi icgoru._bekleyen) süre ortalamasına
  girmez; söz verilen tarihi VERİ TARİHİNDEN (metrikler.ref_date_firma) önceyse "söz tarihi geçmiş açık kalem" sayılır.
  Kısmi teslimle kapanmış, stok girişi boş kalem açık değildir; teslim de sayılmaz, ayrı sayılır.
- İptal kalem hariç (metrikler.IPTAL_DISI). Firma/sütun yetkisi + yıl/aralık/alan süzgeci po_filter'dan (kalem süzgeci dahil).
- Kırılım: tedarikçi | ürün | kategori (ürünün kendi ürün grubu; grupsuz ürün "Ürün grubu yok" satırı).
"""
from collections import defaultdict
from statistics import median
from typing import Optional

from app.filters import LEAD_MAX_DAYS, lead_ok, po_filter
from app.services import tesis as tesis_svc
from app.services.analytics import metrikler as M

KIRILIMLAR = {"tedarikci": "Tedarikçi", "urun": "Ürün", "kategori": "Ürün grubu"}
VARSAYILAN_KIRILIM = "tedarikci"
KAYIT_TURU = {"tedarikci": "tedarikci", "urun": "urun", "kategori": None}
GRUPSUZ = "Ürün grubu yok"
KURAL = ("söz verilen süre = söz verilen teslim tarihi − termin başlangıcı (onay tarihi, yoksa sipariş tarihi); "
         "gerçekleşen süre = stok giriş tarihi − termin başlangıcı; sapma = stok giriş − söz verilen (artı = geç) · "
         f"teslim edilmiş, termini dolu ve gerçekleşen süresi 0–{LEAD_MAX_DAYS} gün olan kalem kıyaslanır · termin "
         "onaydan önceyse söz verilen süre ortalamaya girmez (ayrı sayılır) · iptal kalem hariç · yıl/dönem sipariş "
         "dönem tarihine göre")
ACIK_KURALI = (M.TANIM_ACIK + " · açık kalem süreye girmez; söz verilen tarihi veri tarihinden önceyse 'söz tarihi "
               "geçmiş açık kalem' sayılır · veri tarihi: " + M.REF_KURALI)


def _ort(xs):
    return round(sum(xs) / len(xs), 1) if xs else None


def _gun(a: Optional[str], b: Optional[str]) -> Optional[int]:
    from datetime import date
    if not a or not b:
        return None
    try:
        return (date.fromisoformat(b[:10]) - date.fromisoformat(a[:10])).days
    except ValueError:
        return None


def _tesis_kirilimi(sozluk: dict, xs: list) -> list:
    """Tur 77: satır içi kırılım, kalem kendi tesisine (Σ kalem = satır). Ortalama ve sapma kovanın kendi kalemlerinden."""
    kova = defaultdict(list)
    for x in xs:
        kova[x[3]].append(x)
    return tesis_svc.kirilim_sirala([tesis_svc.kirilim_satiri(sozluk, tid, {
        "kalem": len(ys), "soz_ort": _ort([y[0] for y in ys if y[0] is not None]), "gercek_ort": _ort([y[1] for y in ys]),
        "sapma_ort": _ort([y[2] for y in ys]), "gec_kalem": sum(1 for y in ys if y[2] > 0)}) for tid, ys in kova.items()])


def teslim_sozu(conn, year: Optional[int] = None, company_id: Optional[int] = None, aralik=None,
                kirilim: str = VARSAYILAN_KIRILIM) -> dict:
    if kirilim not in KIRILIMLAR:
        raise ValueError("kirilim: tedarikci, urun ya da kategori olmalı")
    flt, fp = po_filter(year, company_id, aralik=aralik, kalem="oi")
    rows = conn.execute(f"""
        SELECT oi.id, oi.tesis_id, po.supplier_id, s.name AS supplier_name, oi.product_id, p.code AS product_code,
               p.name AS product_name, p.category_id, pc.name AS kategori_adi, po.approval_date, po.order_date,
               oi.promised_date, oi.stock_entry_date, oi.delivery_status, oi.line_status, oi.quantity, oi.received_qty
        FROM order_items oi
        JOIN purchase_orders po ON po.id = oi.order_id
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        LEFT JOIN products p ON p.id = oi.product_id
        LEFT JOIN product_categories pc ON pc.id = p.category_id
        WHERE {M.IPTAL_DISI} {flt}""", list(fp)).fetchall()
    ref = M.ref_date_firma(conn, company_id)

    from app.services.analytics.icgoru import _bekleyen
    say = {"soz_yok": 0, "onay_yok": 0, "tarih_yok": 0, "acik": 0, "acik_gecmis": 0, "kapanmis_teslimsiz": 0,
           "tutarsiz": 0, "termin_once": 0, "kirilimsiz": 0}
    gruplar = defaultdict(list)
    adlar = {}
    for r in rows:
        r = dict(r)
        if not r["promised_date"]:
            say["soz_yok"] += 1
            continue
        if _bekleyen(r):                    # Tur 47 A: TEK açık tanımı (stok boş ya da Kısmen)
            say["acik"] += 1
            if ref and r["promised_date"][:10] < ref:
                say["acik_gecmis"] += 1
            continue
        if not r["stock_entry_date"]:
            say["kapanmis_teslimsiz"] += 1  # kısmi teslimle kapanmış, stok girişi yok: açık değil, teslim de değil
            continue
        bas = M.termin_baslangic(r["approval_date"], r["order_date"])
        if bas is None:
            say["tarih_yok"] += 1           # onay da sipariş tarihi de yok (sayılır, sessiz dışlama yok)
            continue
        if M.onay_yok(r):
            say["onay_yok"] += 1
        soz, gercek = _gun(bas, r["promised_date"]), _gun(bas, r["stock_entry_date"])
        if not lead_ok(gercek):
            say["tutarsiz"] += 1
            continue
        if soz is not None and soz < 0:     # kural 5: termin onaydan önce — dışlanmaz, söz süresi negatif yazılmaz
            say["termin_once"] += 1
            soz = None
        elif not lead_ok(soz):
            say["tutarsiz"] += 1
            continue
        if kirilim == "tedarikci":
            anahtar, ad, kod = r["supplier_id"], r["supplier_name"], None
        elif kirilim == "urun":
            anahtar, ad, kod = r["product_id"], r["product_name"], r["product_code"]
        else:
            grupsuz = r["category_id"] is None or (r["kategori_adi"] or "").strip() in ("", "*")
            anahtar, ad, kod = (None if grupsuz else r["category_id"]), (GRUPSUZ if grupsuz else r["kategori_adi"]), None
        if anahtar is None and kirilim != "kategori":
            say["kirilimsiz"] += 1          # tedarikçisi / ürünü boş kalem: genel ortalamada var, satırda yok
        gruplar[anahtar].append((soz, gercek, _gun(r["promised_date"], r["stock_entry_date"]), r["tesis_id"]))
        adlar[anahtar] = (ad, kod)

    tum = [x for k, xs in gruplar.items() for x in xs]
    sozluk = tesis_svc.etiket_sozlugu(conn)     # kapı kapalıyken boş: satırda kırılım alanı oluşmaz
    satirlar = []
    for anahtar, xs in gruplar.items():
        if anahtar is None and kirilim != "kategori":
            continue
        sapmalar = [x[2] for x in xs]
        gec = sum(1 for s in sapmalar if s > 0)
        ad, kod = adlar[anahtar]
        satirlar.append({
            "id": anahtar, "kayit_tur": KAYIT_TURU[kirilim] if anahtar is not None else None,
            "ad": ad if ad else f"#{anahtar}", "kod": kod, "kalem": len(xs),
            "soz_ort": _ort([x[0] for x in xs if x[0] is not None]), "gercek_ort": _ort([x[1] for x in xs]), "sapma_ort": _ort(sapmalar),
            "sapma_medyan": round(median(sapmalar), 1), "gec_kalem": gec, "gec_pct": round(100.0 * gec / len(xs), 1),
            "en_gec": max(sapmalar), **({"tesis_kirilimi": _tesis_kirilimi(sozluk, xs)} if sozluk else {})})
    satirlar.sort(key=lambda s: (-(s["sapma_ort"] or 0), -s["kalem"], str(s["ad"])))
    gec_tum = sum(1 for x in tum if x[2] > 0)
    return {
        "kirilim": kirilim, "kirilim_adi": KIRILIMLAR[kirilim], "satirlar": satirlar,
        "ozet": {"kalem": len(tum), "soz_ort": _ort([x[0] for x in tum if x[0] is not None]), "gercek_ort": _ort([x[1] for x in tum]),
                 "sapma_ort": _ort([x[2] for x in tum]),
                 "gec_pct": round(100.0 * gec_tum / len(tum), 1) if tum else None, "gec_kalem": gec_tum,
                 "acik_gecmis": say["acik_gecmis"]},
        "dayanak": {"kural": KURAL, "acik_kurali": ACIK_KURALI, "reference_date": ref, "toplam_kalem": len(rows),
                    "soz_yok_kalem": say["soz_yok"], "acik_kalem": say["acik"], "onay_yok_kalem": say["onay_yok"],
                    "tutarsiz_kalem": say["tutarsiz"], "kirilimsiz_kalem": say["kirilimsiz"],
                    "tarih_yok_kalem": say["tarih_yok"], "kapanmis_teslimsiz_kalem": say["kapanmis_teslimsiz"],
                    **M.sure_dayanagi(say["onay_yok"], say["termin_once"])},
    }
