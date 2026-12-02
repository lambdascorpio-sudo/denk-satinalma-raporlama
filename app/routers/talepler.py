"""Tur 36-B — Talep çekmecesi (Mesaj 23 + Mesaj 25 r2): GET /api/talepler/{req_id}.

Yetki: router `_auth` ile bağlanır (oturum + ekran kapısı + firma kapısı). Kayıt gölge görünümden okunur:
- başka firmanın talebi var olmayanla AYNI 404 (ad/sayı sızmaz);
- veri kuralı yalnız talepte karşılığı olan alanla talebi daraltır (Tur 49-Y2 karar C: para birimi / talep eden süzer,
  sipariş tipi girmez); talebi daraltan kural dışındaki talep 404;
- bağlı sipariş ve teklifler gölge görünümden (tip kuralı dışı sipariş listeye girmez); kural dışı siparişe dönmüş talep
  "veri yok" sayılmaz — yalnız VAR/YOK + dönüş günü (`ozet.yetki_disi_siparis`, Tur 49-Z KAPI kararı b).
Talepçi adı herkese görünür (KARAR, YETKI-API 32-C); kişi çekmecesi kimliği yalnız `ekip.kisi` açıksa döner.
Durum her zaman "veri yok" (M23 cevap 1 — bağlı siparişten türetilmez). Onay bilgisi talep dökümünde içeri aktarılmıyor:
onay akışı "veri_yok". Teklif ve siparişler kalem başlığıyla gruplu; teklifi/siparişi olmayan kalem de grupta (cevap 2).
"""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from app.auth import etkin_yetki, get_current_user, kapsam_disi_durumu
from app.database import get_db
from app.database import (aktif_izinli, aktif_sutun, aktif_tesis, siparis_kisitli, tesis_atanmamis_gizli, tesis_kismi_isaretle,
                          tesis_kismi_kimlikler)
from app.filters import (TUTARSIZ_TARIH_KURALI, _gercek_tarih_sql, _sabit, aktif_alanlar, aktif_secim, alan_suzgec_ozeti,
                         sutun_ikinci_kilit, tesis_satir_suzgec_sql, tesis_suzgec_sql)
from app.services import tablo_filtre as TF
from app.services import tesis as tesis_svc
from app.services.arama import AZAMI_UZUNLUK as ARAMA_AZAMI, sql_kosulu
from app.routers.orders import GUN_TARIHI_ADI, TALEP_SIPARIS_GUN_KURALI, talep_siparis_gunu
from app.services.analytics import metrikler as M
from app.services.analytics.icgoru import _gercek_tarih
from app.services.analytics.tasarruf import teklif_talep_anahtar_sql

router = APIRouter()

DURUM_NEDENI = "Talep durumu içeri aktarılan talep raporunda yok; bağlı siparişlerden türetilmez."
ONAY_NEDENI = "Bu talep için onay bilgisi içeri aktarılmamış (talep raporunda 'Onay Bilgileri' sütunu yok)."
# Özet alanları (M23): şemada karşılığı olmayan alan (ihtiyaç tarihi, masraf yeri) her zaman eksik sayılır
ALANLAR = ("talep_tarihi", "talep_eden", "talep_tipi", "departman", "ihtiyac_tarihi", "masraf_yeri")
# Tur 36-B2 (Ş1, Canias dökümü 2026-10-03): teklifteki "Dahili Sipariş No" SİPARİŞİN dahili sipariş no'sudur —
# Teklif satırları sipariş dahili no + ürünle eşleşir; talep no + ürünle eşleşme tesadüfidir.
# Teklif talebe SİPARİŞ ÜZERİNDEN bağlanır: teklif dahili no = siparişin dahili no'su (aynı firma) ve o siparişin bu talebe
# bağlı kaleminin ürünü = teklifin ürünü. Siparişe dönmemiş teklifin talebe bağı dökümde yoktur (bağlanamaz).
KURAL = ("Bağ: sipariş kalemi talep no (saklı anahtar) + aynı firma; teklif sipariş üzerinden — teklifin dahili sipariş "
         "no'su = bu talebe bağlı sipariş kaleminin siparişinin dahili sipariş no'su (aynı firma) ve aynı ürün (siparişe "
         "dönmemiş teklif bağlanamaz: dökümde talep no yok). Teklif/sipariş kalem eşlemesi ürün kimliğiyle; kalemi "
         "eşlenmeyen kayıt 'kalemi eşlenmeyen' başlığında. " + TALEP_SIPARIS_GUN_KURALI[0].upper()
         + TALEP_SIPARIS_GUN_KURALI[1:] + ". Seçilen teklif = aynı ürün için bu talepten siparişi verilen tedarikçinin "
         "teklifi.")


def _kisi_izni(user) -> bool:
    """Kişi bağlantısı = `ekip.kisi` izni VE `ekip` ekranı (Tur 36-B2 Ş3): bağlantı /ekip'e gider; ekran kapalıysa 403'e
    düşerdi. Profil kaydı bu ikiliyi zaten zorlar (ekip kapalı → kişi kapalı); burada da ikisi birden aranır."""
    acik = etkin_yetki(user).acik
    return "ekip.kisi" in acik and "ekip" in acik


# ── Talepler listesi (Mesaj 30 karar 12) ──────────────────────────────────────────────────────────────────────────
# Satır = talep kalemi (kalemi olmayan eski başlık tek satır). Bağ talep çekmecesiyle AYNI: aynı firmada sipariş kaleminin
# saklı talep anahtarı (order_items.req_key = requisitions.req_key). Bağlı sipariş kümesi gölge görünümden okunur (tip
# kuralı dışı sipariş bağ sayılmaz). Talep yalnız kendi tablosunda karşılığı olan kuralla daralır (Tur 49-Y2 karar C).
# Tur 49-Z (KAPI kararı b, "pano yalan söylemez"): kural dışı siparişe dönmüş talep "Bekliyor" DEĞİL — durum ve gün TÜM
# siparişlerden (ana tablo, yalnız kullanıcının yetkili firmaları) VAR/YOK + dönüş tarihi olarak; sipariş no/tutar/
# tedarikçi/tip dönmez (siparis_no/siparis_id yalnız görünen siparişten).
YETKI_DISI = "siparise_dondu_yetki_disi"
YETKI_DISI_AD = "Siparişe döndü · yetki dışı sipariş"
YETKI_DISI_KURALI = ("Siparişe döndü · yetki dışı sipariş = bu talebe bağlı sipariş var ama veri yetkinizin (sütun "
                     "kuralı ya da tesis) dışında; sipariş no, tutar, tedarikçi gösterilmez, bekleme günü o siparişin "
                     "dönem tarihinden; tesis yetkisi kısıtlıysa görünmeyen siparişin tarihi ve günü de verilmez (veri yok).")
LISTE_KURALI = ("Satır = talep kalemi. Durum: Siparişe döndü = aynı firmada bu talep no'suna bağlı (talep no bağı) en az "
                "bir sipariş kalemi var; yoksa Bekliyor (dökümde iptal bilgisi yok — iptal edilen talep Bekliyor görünür). "
                "Sipariş = bağlı siparişlerin dönem tarihi en erken olanı. Bekleme gün: döndüyse talep tarihi → ilk "
                "siparişin dönem tarihi, bekliyorsa talep tarihi → veri tarihi; tarih yoksa ya da tutarsızsa (negatif) "
                "veri yok. Talepte fiyat yok: tutar yok. Yıl = talep tarihinin yılı; sipariş alan süzgeçleri talebe "
                "uygulanmaz. " + YETKI_DISI_KURALI)
_BAG = """(SELECT oi_b.req_key AS req_key, po_b.company_id AS company_id, COUNT(DISTINCT po_b.id) AS n,
              MIN(COALESCE(po_b.donem_tarihi, '9999-12-31') || printf('%012d', po_b.id)) AS ilk
           FROM order_items oi_b JOIN purchase_orders po_b ON po_b.id = oi_b.order_id
           WHERE oi_b.req_key IS NOT NULL GROUP BY oi_b.req_key, po_b.company_id)"""


def yetki_disi_firma_kosulu(sutun: str) -> str:
    """Ana tabloya (main.*) inen yetki dışı sipariş sorgularının FİRMA kilidi: yalnız kullanıcının yetkili olduğu firmalar
    (başka firmanın siparişinin var/yok bilgisi de sızmaz). Kimlikler int'e zorlanır (görünüm emsali)."""
    izinli = aktif_izinli()
    if izinli is None:
        return "1"
    ids = sorted(int(i) for i in izinli)
    return f"{sutun} IN ({','.join(str(i) for i in ids)})" if ids else "0"


def yetki_disi_bag_sql() -> str:
    """Tur 49-Z: talep anahtarı + firma başına TÜM siparişlerden (ana tablo) yalnız ilk dönem tarihi — sayı/no/tutar yok.
    Yalnız sütun kuralı ya da tesis kısıtı varken kullanılır (ikisi de yokken gölge görünüm = ana tablo); tesis kısıtında
    yalnız VAR/YOK okunur, `ilk_tarih` okunmaz (denetim S1)."""
    return f"""(SELECT oi_t.req_key AS req_key, po_t.company_id AS company_id,
              NULLIF(MIN(COALESCE(po_t.donem_tarihi, '9999-12-31')), '9999-12-31') AS ilk_tarih
           FROM main.order_items oi_t JOIN main.purchase_orders po_t ON po_t.id = oi_t.order_id
           WHERE oi_t.req_key IS NOT NULL AND {yetki_disi_firma_kosulu("po_t.company_id")}
           GROUP BY oi_t.req_key, po_t.company_id)"""


def talep_tesis_suzgeci() -> list:
    """İsteğin `?f=tesis:` süzgeçleri; seçim varken alan süzgeci uygulanmaz (po_filter ile aynı)."""
    return [] if aktif_secim() else [s for s in aktif_alanlar() if s.alan == "tesis"]


def talep_suzgec_dayanagi(conn) -> dict:
    """Liste dayanağı ve Excel Dayanak sayfası için tesis süzgecinin okunur özeti, kimlik yerine etiketle. Süzgeç yoksa boş."""
    alanlar = talep_tesis_suzgeci()
    return alan_suzgec_ozeti(alanlar, conn) if alanlar else {}


def talep_kaynagi(conn, year=None, company_id=None, search=None, tesis_suzgeci: bool = False) -> tuple:
    """Talep satırlarının TÜM katalog sütunları (tablo_filtre.STANDART['talepler']) — liste, Excel, değer listesi ve
    tablo_ozet AYNI kümeyi okur. Dönüş (FROM'a konacak alt sorgu, parametreler). Firma yetkisi: gölge görünüm + açık
    izinli küme (po_filter ile aynı iki kilit); sütun kuralı: yalnız talepte karşılığı olan kurallar (Tur 49-Y2)."""
    ref = M.ref_date_firma(conn, company_id)
    ref_sql = _sabit(ref) if ref else "NULL"
    tt = _gercek_tarih_sql("req.request_date")
    where, params = ["1=1"], []
    # Tur 77 (denetim bulgusu): `?f=tesis:` liste, Excel ve değer listesinde uygulanır; satır kalem başınadır, uyan kalem kalır
    tesis_kim = "COALESCE(ri.tesis_id, req.tesis_id)"
    if tesis_suzgeci and (alanlar := talep_tesis_suzgeci()):
        ts, tp = tesis_suzgec_sql(alanlar, "req")
        tsa, tpa = tesis_satir_suzgec_sql(alanlar, tesis_kim)
        where.append(f"1=1{ts}{tsa}")
        params += tp + tpa
    if year:
        where.append("strftime('%Y', req.request_date) = ?")
        params.append(str(year))
    if company_id:
        where.append("req.company_id = ?")
        params.append(company_id)
    izinli = aktif_izinli()
    if izinli is not None:
        ids = sorted(int(i) for i in izinli)
        where.append(f"req.company_id IN ({','.join('?' * len(ids))})" if ids else "0")
        params += ids
    if sutun := aktif_sutun():      # Tur 49-Y2 (karar C): yalnız talepte karşılığı olan kurallar (gölge görünümle aynı)
        ks, kp = sutun_ikinci_kilit(sutun, "req", "requisitions")
        where.append(ks)
        params += kp
    tesis_kisitli = aktif_tesis() is not None
    if sutun or tesis_kisitli:   # Tur 49-Z: durum + dönüş tarihi tüm siparişlerden (yalnız VAR/YOK + tarih), no/kimlik görünenden
        durum = (f"CASE WHEN COALESCE(b.n, 0) > 0 THEN 'siparise_dondu' WHEN bt.req_key IS NOT NULL THEN '{YETKI_DISI}' "
                 "ELSE 'bekliyor' END")
        # Tur 77 (denetim S1): tesis kısıtında başka tesisin tarihi güne girmez; tarih ve gün yalnız görünen siparişten
        ilk_t = "po_i.donem_tarihi" if tesis_kisitli else "bt.ilk_tarih"
        bt_join = f"LEFT JOIN {yetki_disi_bag_sql()} bt ON bt.req_key = req.req_key AND bt.company_id = req.company_id"
    else:
        durum = "CASE WHEN COALESCE(b.n, 0) > 0 THEN 'siparise_dondu' ELSE 'bekliyor' END"
        ilk_t, bt_join = "po_i.donem_tarihi", ""
    st = _gercek_tarih_sql(ilk_t)
    ic = f"""
        SELECT req.id AS id, ri.id AS kalem_id, req.req_no AS talep_no,
               CASE WHEN {tt} THEN substr(req.request_date, 1, 10) END AS talep_tarihi,
               req.company_id, c.code AS company_code, c.name AS company_name, {tesis_kim} AS tesis_id,
               {tesis_svc.tesis_etiket_alt_sql(tesis_kim)} AS tesis,
               COALESCE(p.code, ri.product_code) AS product_code, COALESCE(p.name, ri.product_name) AS product_name,
               COALESCE(ri.quantity, req.quantity) AS quantity, COALESCE(ri.unit, req.unit) AS unit,
               NULLIF(TRIM(req.requestor), '') AS talep_eden, req.req_type AS talep_tipi, req.dept AS departman,
               req.notes AS notlar,
               {durum} AS durum,
               COALESCE(b.n, 0) AS siparis_sayisi, po_i.id AS siparis_id, po_i.order_no AS siparis_no,
               CASE WHEN {st} THEN substr({ilk_t}, 1, 10) END AS ilk_siparis_tarihi
        FROM requisitions req
        LEFT JOIN requisition_items ri ON ri.requisition_id = req.id
        LEFT JOIN products p ON p.id = COALESCE(ri.product_id, req.product_id)
        LEFT JOIN companies c ON c.id = req.company_id
        LEFT JOIN {_BAG} b ON b.req_key = req.req_key AND b.company_id = req.company_id
        LEFT JOIN purchase_orders po_i ON po_i.id = CAST(substr(b.ilk, -12) AS INTEGER)
        {bt_join}
        WHERE {' AND '.join(where)}"""
    gun = ("CASE WHEN x.talep_tarihi IS NULL THEN NULL "
           "WHEN x.durum != 'bekliyor' THEN (CASE WHEN julianday(x.ilk_siparis_tarihi) >= julianday(x.talep_tarihi) "
           "THEN CAST(julianday(x.ilk_siparis_tarihi) - julianday(x.talep_tarihi) AS INTEGER) END) "
           f"WHEN julianday({ref_sql}) >= julianday(x.talep_tarihi) "
           f"THEN CAST(julianday({ref_sql}) - julianday(x.talep_tarihi) AS INTEGER) END")
    dis = f"SELECT x.*, {gun} AS bekleme_gun FROM ({ic}) x"
    if search:
        # Tur 64-A: görünen her sütun (tarih/miktar/gün Türkçe yazımla da — arama.alan_skoru)
        ks, kp = sql_kosulu(search, ["x.talep_no", "x.product_code", "x.product_name", "x.talep_eden", "x.siparis_no",
                                     "x.talep_tarihi", "x.company_code", "x.company_name", "x.quantity", "x.unit",
                                     "x.talep_tipi", "x.departman", "x.notlar", "x.durum", "x.siparis_sayisi",
                                     "x.ilk_siparis_tarihi", gun])
        if ks:
            dis += f" WHERE {ks}"
            params += kp
    return f"({dis})", params


def talep_siralama(kat, sort_by: Optional[str], sort_dir: Optional[str]) -> str:
    if sort_by is not None and not TF.siralanir_mi(kat, sort_by):
        raise HTTPException(400, "sort_by sıralanır bir tablo sütunu olmalı (GET /api/tablolar/talepler/sutunlar)")
    col = f"t.{TF._q(sort_by or 'talep_tarihi')}"
    yon = "ASC" if (sort_dir or "").lower() == "asc" else "DESC"
    return f"{col} IS NULL, {col} {yon}, t.id, t.kalem_id"


def talep_satirlari(conn, kat, kosullar, year=None, company_id=None, search=None, sort_by=None, sort_dir=None,
                    limit: int = -1, offset: int = 0):
    """(satırlar, toplam, tablo_ozet) — liste ucu ve Excel AYNI yardımcı."""
    src, sp = talep_kaynagi(conn, year, company_id, search, tesis_suzgeci=True)
    tfs, tfp = TF.tf_sql(kosullar, "t")
    sira = talep_siralama(kat, sort_by, sort_dir)
    rows = [dict(r) for r in conn.execute(f"SELECT t.* FROM {src} t WHERE 1=1{tfs} ORDER BY {sira} LIMIT ? OFFSET ?",
                                          sp + tfp + [limit, offset])]
    oz = conn.execute(f"SELECT COUNT(*) AS n, AVG(t.bekleme_gun) AS ort, COUNT(t.bekleme_gun) AS gn "
                      f"FROM {src} t WHERE 1=1{tfs}", sp + tfp).fetchone()
    toplam_satir = oz["n"] if not kosullar else conn.execute(f"SELECT COUNT(*) FROM {src} t", sp).fetchone()[0]
    ozet = TF.tablo_ozet(oz["n"], toplam_satir, None, "talepte fiyat yok (tutar yok); ortalama bekleme = bekleme günü "
                                                      "olan satırların ortalaması")
    ozet["ort_bekleme_gun"] = None if oz["ort"] is None else round(oz["ort"], 1)
    ozet["bekleme_n"] = oz["gn"]
    return rows, oz["n"], ozet


@router.get("/")
def list_talepler(
    year: Optional[int] = None,
    company_id: Optional[int] = None,
    search: Optional[str] = Query(None, max_length=ARAMA_AZAMI),
    sort_by: Optional[str] = None,
    sort_dir: Optional[str] = None,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=1000),
    tf: Optional[List[str]] = Query(None, description="Tablo filtresi `sütun:koşul:değer` (tekrarlanabilir, VE). "
                                    "Sütunlar: GET /api/tablolar/talepler/sutunlar"),
    siralama: Optional[str] = Query(None, max_length=90, description="Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun; sort_by/sort_dir yerine)"),
):
    """Talepler listesi (Mesaj 30 karar 12): sayfalı, sıralı, aranır; durum (Siparişe döndü / Bekliyor), bağlı sipariş,
    bekleme gün. Kurallar `basis.kural`'da. Tur 49-Y2: sütun kuralı talepleri BÜTÜNÜYLE kapatıyorsa "0 talep" iddia
    edilmez — total None + `kapsam_disi` (Teklifler ile aynı; Tur 5 F sessiz boşluk yasak)."""
    if (kd := kapsam_disi_durumu("talep")) is not None:
        return {"total": None, "page": page, "page_size": page_size, "data": [], "kapsam_disi": kd,
                "basis": {"kural": LISTE_KURALI, "kapsam_disi": kd}}
    conn = get_db()
    try:
        kat, kosullar = TF.istek_kosullari(conn, "talepler", tf, company_id)
        sort_by, sort_dir = TF.siralama_coz(kat, siralama, sort_by, sort_dir)
        rows, total, ozet = talep_satirlari(conn, kat, kosullar, year, company_id, search, sort_by, sort_dir,
                                            page_size, (page - 1) * page_size)
        rows = tesis_svc.satir_etiketle(conn, tesis_kismi_isaretle(conn, "talep", rows))
        atanmamis = tesis_atanmamis_gizli(conn, "talep", company_id)
        tesis_dayanak = talep_suzgec_dayanagi(conn)
    finally:
        conn.close()
    return {"total": total, "page": page, "page_size": page_size, "data": rows, "tablo_ozet": ozet,
            "basis": {"kural": LISTE_KURALI, "bag_kurali": KURAL, "durum_nedeni": DURUM_NEDENI, **atanmamis,
                      **({"tesis_suzgeci": tesis_dayanak} if tesis_dayanak else {})}}


@router.get("/{req_id}")
def get_talep(req_id: int, user=Depends(get_current_user)):
    conn = get_db()
    try:
        r = conn.execute("""
            SELECT req.*, c.code AS company_code, c.name AS company_name
            FROM requisitions req LEFT JOIN companies c ON c.id = req.company_id
            WHERE req.id = ?""", (req_id,)).fetchone()
        if r is None:
            raise HTTPException(404, "Talep bulunamadı")
        t = dict(r)
        cid = t["company_id"]
        kalem_rows = conn.execute("""
            SELECT ri.id, ri.line_no, ri.product_id, COALESCE(p.code, ri.product_code) AS product_code,
                   COALESCE(p.name, ri.product_name) AS product_name, ri.quantity, ri.unit
            FROM requisition_items ri LEFT JOIN products p ON p.id = ri.product_id
            WHERE ri.requisition_id = ? ORDER BY ri.line_no, ri.id""", (req_id,)).fetchall()
        if kalem_rows:
            kalemler = [{"anahtar": f"k{k['id']}", "satir_no": k["line_no"], "urun_id": k["product_id"],
                         "urun_kodu": k["product_code"], "urun_adi": k["product_name"], "miktar": k["quantity"],
                         "birim": k["unit"]} for k in kalem_rows]
        else:   # kalemi olmayan eski başlık (Tur 13 öncesi): başlığın ürün alanlarıyla tek satır
            p = conn.execute("SELECT code, name FROM products WHERE id = ?", (t["product_id"],)).fetchone() \
                if t["product_id"] else None
            kalemler = [{"anahtar": "baslik", "satir_no": None, "urun_id": t["product_id"],
                         "urun_kodu": p["code"] if p else None, "urun_adi": p["name"] if p else None,
                         "miktar": t["quantity"], "birim": t["unit"]}]
        key = t.get("req_key")
        siparis_rows = conn.execute(f"""
            SELECT oi.id AS kalem_id, oi.product_id, oi.quantity, oi.unit, oi.delivery_status,
                   po.id AS order_id, po.order_no, po.order_date, po.donem_tarihi, po.supplier_id,
                   s.name AS supplier_name,
                   {M.kalem_tl_sql("oi.amount_excl_tax", "po")} AS tutar_tl,
                   {M.rate_missing_sql("po", "oi")} AS kur_yok
            FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
            LEFT JOIN suppliers s ON s.id = po.supplier_id
            WHERE oi.req_key = ? AND po.company_id = ?
            ORDER BY po.order_date, po.id, oi.id""", (key, cid)).fetchall() if key else []
        teklif_rows = conn.execute(f"""
            SELECT q.id, q.supplier_id, s.name AS supplier_name, q.product_id, q.price, q.quantity, q.unit, q.currency,
                   q.quote_date, q.rfq_no, q.odeme_kosulu, q.teslim_gunu, q.gecerlilik_tarihi
            FROM quotes q LEFT JOIN suppliers s ON s.id = q.supplier_id
            WHERE q.company_id = ? AND q.internal_req_key IS NOT NULL AND EXISTS (
                SELECT 1 FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
                WHERE oi.req_key = ? AND po.company_id = ? AND {teklif_talep_anahtar_sql()} = q.internal_req_key
                  AND oi.product_id = q.product_id)
            ORDER BY q.currency, q.price, q.id""", (cid, key, cid)).fetchall() if key else []
        # Tur 49-Z (KAPI kararı b): kural dışı (gölgede görünmeyen) bağlı sipariş — yalnız tarihleri (dönüş günü için);
        # no/tutar/tedarikçi/tip okunmaz. Talep görünür olduğundan firması yetkili; firma kilidi yine de ayrıca.
        # Tur 77 (denetim S4): tesis kısıtında sipariş başlığı görünürken bağlı kalem gizli olabilir; liste gibi kalem düzeyinde.
        gizli_kosul = ("oi.id NOT IN (SELECT id FROM order_items)" if aktif_tesis() is not None
                       else "po.id NOT IN (SELECT id FROM purchase_orders)")
        gizli_rows = conn.execute(f"""
            SELECT po.order_date, po.donem_tarihi FROM main.order_items oi
            JOIN main.purchase_orders po ON po.id = oi.order_id
            WHERE oi.req_key = ? AND po.company_id = ? AND {yetki_disi_firma_kosulu("po.company_id")}
              AND {gizli_kosul}""", (key, cid)).fetchall()             if key and siparis_kisitli() else []   # 53-P6
        kisi_id = None
        if t.get("requestor") and _kisi_izni(user):
            from app.services.ekip.kisi import kisi_kimligi
            kisi_id = kisi_kimligi(t["requestor"])
        kismi = tesis_kismi_kimlikler(conn, "talep", [req_id])
        tesis_svc.satir_etiketle(conn, [t])
    finally:
        conn.close()

    talep_tarihi = _gercek_tarih(t.get("request_date"))
    urun_kalem = {}
    for k in kalemler:
        if k["urun_id"] is not None:
            urun_kalem.setdefault(k["urun_id"], k["anahtar"])

    def kalem_anahtari(pid):
        return urun_kalem.get(pid) if pid is not None else None

    siparisler, siparis_ted = [], set()
    for s in siparis_rows:
        g = talep_siparis_gunu(talep_tarihi, s["order_date"], s["donem_tarihi"])
        siparisler.append({"kalem_anahtar": kalem_anahtari(s["product_id"]), "siparis_id": s["order_id"],
                           "siparis_no": s["order_no"], "siparis_kalem_id": s["kalem_id"],
                           "tedarikci_id": s["supplier_id"], "tedarikci": s["supplier_name"],
                           "tarih": s["order_date"], "miktar": s["quantity"], "birim": s["unit"],
                           "tutar_tl": None if s["kur_yok"] else s["tutar_tl"], "kur_yok": bool(s["kur_yok"]),
                           "teslim_durumu": s["delivery_status"], "talepten_gun": g["gun"],
                           "gun_tarihi": g["gun_tarihi"], "tutarsiz_tarih": g["tutarsiz_tarih"],
                           "donem_tarihi": s["donem_tarihi"]})
        if s["supplier_id"] is not None:
            siparis_ted.add((s["product_id"], s["supplier_id"]))
    teklifler = [{"kalem_anahtar": kalem_anahtari(q["product_id"]), "id": q["id"], "tedarikci_id": q["supplier_id"],
                  "tedarikci": q["supplier_name"], "fiyat": q["price"], "para_birimi": q["currency"],
                  "miktar": q["quantity"], "birim": q["unit"], "tarih": q["quote_date"], "teklif_no": q["rfq_no"],
                  # Tur 45-B: ticari şartlar (gölge `quotes` görünümünden; sütun kuralı altında talep zaten görünmez)
                  "odeme_kosulu": q["odeme_kosulu"], "teslim_gunu": q["teslim_gunu"],
                  "son_tarih": q["gecerlilik_tarihi"],
                  "secilen": (q["product_id"], q["supplier_id"]) in siparis_ted} for q in teklif_rows]

    def gruplar(liste, alan):
        out = [{"kalem_anahtar": k["anahtar"], alan: [x for x in liste if x["kalem_anahtar"] == k["anahtar"]]}
               for k in kalemler]
        disarda = [x for x in liste if x["kalem_anahtar"] is None]
        if disarda:
            out.append({"kalem_anahtar": None, alan: disarda})
        return out

    # ilk sipariş = dönem tarihi (sipariş tarihi, yoksa onay tarihi) en erken olan; süresi geçerli olanlardan
    gecerli = [s for s in sorted(siparisler, key=lambda x: (x["donem_tarihi"] or "9999", x["siparis_id"]))
               if s["talepten_gun"] is not None]
    # Tur 49-Z: dönüş günü TÜM siparişlerden — kural dışı siparişin yalnız günü/gün tarihi (kimliksiz) adaya girer
    # Tur 77 (denetim S1): tesis kısıtında yalnız VAR/YOK biti kalır, başka tesisin tarihi güne girmez
    gizli_gun = []
    for s in ([] if aktif_tesis() is not None else gizli_rows):
        g = talep_siparis_gunu(talep_tarihi, s["order_date"], s["donem_tarihi"])
        if g["gun"] is not None:
            gizli_gun.append({"donem_tarihi": s["donem_tarihi"], "talepten_gun": g["gun"], "gun_tarihi": g["gun_tarihi"]})
    gecerli = sorted(gecerli + gizli_gun, key=lambda x: x["donem_tarihi"] or "9999")
    talep = {"id": t["id"], "talep_no": t["req_no"], "firma": {"id": cid, "kod": t["company_code"], "ad": t["company_name"]},
             "tesis_id": t["tesis_id"], "tesis_durumu": t["tesis_durumu"], "tesis": t["tesis"],
             "talep_tarihi": talep_tarihi, "talep_eden": t.get("requestor"), "talep_eden_kisi_id": kisi_id,
             "talep_tipi": t.get("req_type"), "departman": t.get("dept"), "ihtiyac_tarihi": None, "masraf_yeri": None,
             "notlar": t.get("notes"), "para_birimi": t.get("currency"), **({"kismi": True} if kismi else {})}
    return {
        "talep": talep,
        "eksik_alanlar": [a for a in ALANLAR if talep.get(a) in (None, "")],
        "durum": {"deger": None, "neden": DURUM_NEDENI},
        # Tur 49-Z: bağlı sipariş var ama veri yetkisi dışında (VAR/YOK) — ayrıntı dönmez
        "yetki_disi": ({"deger": YETKI_DISI, "ad": YETKI_DISI_AD, "kural": YETKI_DISI_KURALI} if gizli_rows else None),
        "kalemler": kalemler,
        "teklif_gruplari": gruplar(teklifler, "teklifler"),
        "siparis_gruplari": gruplar(siparisler, "siparisler"),
        "ozet": {"kalem": len(kalemler), "teklif": len(teklifler), "siparis": len({s["siparis_id"] for s in siparisler}),
                 # ilk siparişin (dönem tarihi en erken) süresi; tarih yoksa / tutarsızsa veri yok (0 değil)
                 "talepten_siparise_gun": gecerli[0]["talepten_gun"] if gecerli else None,
                 "talepten_siparise_tarih": gecerli[0]["gun_tarihi"] if gecerli else None,
                 "tutarsiz_tarih": sum(1 for s in siparisler if s["tutarsiz_tarih"]), "onay_gun": None,
                 "yetki_disi_siparis": bool(gizli_rows)},
        "onay_akisi": {"durum": "veri_yok", "neden": ONAY_NEDENI, "kademeler": []},
        "basis": {"kural": KURAL, "kur_kurali": M.KUR_KURALI, "siparis_kalem": len(siparisler),
                  "tutarsiz_tarih_kurali": TUTARSIZ_TARIH_KURALI,
                  # günü hesaplanan sipariş kalemlerinin kaçı sipariş, kaçı onay tarihinden (Ş2)
                  "gun_tarihi": {k: sum(1 for s in siparisler if s["talepten_gun"] is not None and s["gun_tarihi"] == k)
                                 for k in GUN_TARIHI_ADI}},
    }
