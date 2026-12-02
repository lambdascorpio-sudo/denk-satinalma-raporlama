from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse
from typing import List, Optional
from pydantic import BaseModel
from app.auth import kapsam_disi_durumu
from app.database import get_db, satinalmaci_ayikla, satinalmaci_gizli, tesis_kismi_isaretle, tesis_kismi_kimlikler
from app.services import tesis as tesis_svc
from app.filters import (po_filter, otif_sql, lead_avg_sql, lead_days_sql, delivery_known_sql,
                         aktif_alanlar, aktif_secim, alan_suzgec_sql, secim_sql, secimde_suzgecsiz, talep_bag_join,
                         talep_eden_sql, talep_tarihi_sql, cevirme_gun_sql, TUTARSIZ_TARIH_KURALI, lead_ok, lead_negatif,
                         kod_adi, kalem_suzgec_sql)
from app.services.analytics import metrikler as M
from app.services.analytics import icgoru as I
from app.services.arama import AZAMI_UZUNLUK as ARAMA_AZAMI, siparis_liste_kosulu
from app.routers.products import SAPMA_NOTR_PCT, sapma_durumu
from app.services import tablo_filtre as TF
import io
import json

router = APIRouter()


_ORDER_SORT_COLS = {
    # T24A: liste tarihi = DÖNEM tarihi (sipariş tarihi, yoksa onay tarihi); eski 'approval_date' anahtarı geri uyum için aynı
    # sıralamaya gider (arayüz eski sürümü 'Tarih' sütununu bu adla ister)
    'donem_tarihi': 'po.donem_tarihi',
    'approval_date': 'po.donem_tarihi',
    'supplier_name': 's.name',
    'total_excl_tax': 'total_excl_tax',
    'company_code': 'c.code',
    'tesis': 'tesis',       # Tur 77: etiket takma adı, iç ve dış sorguda aynı
    'order_type': 'po.order_type',
    'order_no': 'po.order_no',
}

def orders_where(
    company_id: Optional[int] = None,
    supplier_id: Optional[int] = None,
    order_type: Optional[str] = None,
    status: Optional[str] = None,
    year: Optional[int] = None,
    search: Optional[str] = None,
    ozel=None,
    secim=None,
):
    """Sipariş listesi filtresi — liste ucu ve Excel dışa aktarma AYNI mantığı kullanır.
    '?' parametreli (WHERE metni, parametreler) döner. `ozel`: ozel_suzgecler() çıktısı (sql, params).
    `secim` (filters.Secim, `?secim=siparis:…|tedarikci:…`): verilirse SÜZGEÇTEN BAĞIMSIZ — yalnız seçilen kayıtlar
    (Tur 18E2 KAPI kararı: seçim süzgeçle kesişmez). Firma/sütun yetkisi bağlantının gölge görünümlerindedir
    (database.get_db): yetkisiz kimlik yine düşer, seçim yetkiyi genişletemez."""
    if secim is not None:
        ss, sp = secim_sql(secim, "po")
        return "1=1" + ss, list(sp)
    where = ["1=1"]
    params: list = []
    if ozel:
        where += ozel[0]; params += ozel[1]

    if company_id:
        where.append("po.company_id = ?"); params.append(company_id)
    # Alan süzgeçleri (?f=, Tur 5 D): po_filter ile AYNI yardımcı — liste ve Excel aynı kümeyi görür
    fs, fp = alan_suzgec_sql(aktif_alanlar())
    if fs:
        where.append("1=1" + fs); params += fp
    if supplier_id:
        where.append("po.supplier_id = ?"); params.append(supplier_id)
    if order_type:
        where.append("po.order_type = ?"); params.append(order_type)
    if year:
        where.append("strftime('%Y', po.donem_tarihi) = ?"); params.append(str(year))
    if search:
        # Tur 33-A: katlamalı + virgüllü çoklu terim (VE); talep no ve teklif no da aranır (Ara ekranı "talep" sonucu).
        # Tur 64-A: ve satırın görünen her sütunu (tutar, tarih, durum, serbest alan — siparis_kaynagi; Türkçe yazımla)
        ks, kp = siparis_liste_kosulu(search, genel=siparis_arama_satirlari(" AND ".join(where), list(params)))
        if ks:
            where.append(ks); params += kp

    if status == "pending_delivery":
        where.append(f"oi.delivery_status != 'OK' AND {M.IPTAL_DISI}")   # iptal kalem bekleyen değil (T13D)
    elif status == "pending_invoice":
        where.append("oi.invoice_status != 'OK'")
    return " AND ".join(where), params


_KALEM_BAGI = "oi.order_id = po.id"
ORDERS_FROM = """
        FROM purchase_orders po
        LEFT JOIN companies c  ON c.id = po.company_id
        LEFT JOIN suppliers s  ON s.id = po.supplier_id
        LEFT JOIN order_items oi ON oi.order_id = po.id
        LEFT JOIN products p ON p.id = oi.product_id
"""

def ozel_suzgecler(conn, year=None, company_id=None, gecikmis=False, faturasiz=False, tek_kaynak=False):
    """Sunucu tarafı risk süzgeçleri (Tur 4 M1) — tanımlar risk ucuyla AYNI (metrikler).
    Dönüş: ((WHERE parçaları, parametreler), basis). Süzgeçler VE ile birleşir."""
    where, params, basis = [], [], {}
    if gecikmis:
        ref = M.ref_date_firma(conn, company_id)
        esik = M.ayar(conn, "analiz_gecikme_esik_gun")
        where.append(f"EXISTS (SELECT 1 FROM order_items oi WHERE oi.order_id = po.id AND {M.BEKLEYEN_KALEM})"
                     f" AND {M.gecikmis_kosul()}")
        params += [ref, esik]
        basis["gecikmis"] = {"tanim": M.tanim_gecikmis(esik), "reference_date": ref, "threshold_days": esik,
                             "reference_rule": M.REF_KURALI,
                             "settings_key": "analiz_gecikme_esik_gun"}
    if faturasiz:
        where.append(f"EXISTS (SELECT 1 FROM order_items oi WHERE oi.order_id = po.id AND {M.FATURASIZ_KALEM})")
        basis["faturasiz"] = {"tanim": "en az bir kalemi: " + M.TANIM_FATURASIZ}
    if tek_kaynak:
        tk = M.tek_kaynak(conn, year, company_id, suzgecli=True)
        ids = [r["product_id"] for r in tk["rows"]]
        if ids and tk["window"]:
            where.append("po.donem_tarihi > ? AND po.donem_tarihi <= ? AND EXISTS (SELECT 1 FROM order_items oi "
                         f"WHERE oi.order_id = po.id AND oi.product_id IN ({','.join('?' * len(ids))}))")
            params += list(tk["window"]) + ids
        else:
            where.append("0")
        basis["tek_kaynak"] = {**tk["basis"], "kapsam": "tek kaynak ürünü içeren, pencere içindeki siparişler"}
    return (where, params), basis


_SP = M.spend_sql()
ORDERS_SELECT = f"""
        SELECT
            po.id, po.order_no, po.approval_date, po.request_date,
            po.donem_tarihi,
            po.supplier_id, po.company_id,
            po.order_type, po.currency, po.exchange_rate, po.payment_terms,
            po.requestor,
            c.code  AS company_code,
            c.name  AS company_name,
            po.tesis_id, po.tesis_durumu,
            {tesis_svc.tesis_baslik_etiket_sql('po')} AS tesis,
            s.name  AS supplier_name,
            s.vkn   AS supplier_vkn,
            COUNT(oi.id)                AS item_count,
            SUM(oi.amount_excl_tax)     AS total_excl_tax,
            SUM(oi.amount_incl_tax)     AS total_incl_tax,
            SUM(oi.received_qty)        AS total_received,
            GROUP_CONCAT(DISTINCT oi.delivery_status)  AS delivery_statuses,
            GROUP_CONCAT(DISTINCT oi.invoice_status)   AS invoice_statuses,
            SUM({_SP})                                 AS total_try,
            SUM(CASE WHEN oi.id IS NOT NULL AND {M.rate_missing_sql()} THEN 1 ELSE 0 END) AS missing_rate_items,
            SUM(CASE WHEN oi.delivery_status = 'OK' THEN 1 ELSE 0 END)             AS delivered_items,
            SUM(CASE WHEN {delivery_known_sql()} THEN 1 ELSE 0 END)               AS delivery_known_items,
            SUM(CASE WHEN oi.invoice_status = 'OK' THEN 1 ELSE 0 END)              AS invoiced_items,
            SUM(CASE WHEN oi.invoice_status IS NOT NULL AND TRIM(oi.invoice_status) != ''
                     THEN 1 ELSE 0 END)                                            AS invoice_known_items,
            SUM(CASE WHEN {M.FATURASIZ_KALEM} THEN 1 ELSE 0 END)                  AS delivered_uninvoiced_items,
            SUM(CASE WHEN oi.id IS NOT NULL AND {M.ACIK_KALEM} THEN 1 ELSE 0 END) AS acik_items
"""


def orders_order_by(sort_by: Optional[str] = None, sort_dir: Optional[str] = None) -> str:
    """Beyaz listeli sıralama — kullanıcı metni SQL'e doğrudan girmez."""
    col = _ORDER_SORT_COLS.get(sort_by, 'po.donem_tarihi')
    yon = 'ASC' if (sort_dir or '').upper() == 'ASC' else 'DESC'
    # Tur 94-E X3: tarihsiz sipariş iki yönde de SONDA (SQLite ASC'de NULL'ı başa alır)
    return f"NULLIF({col}, '') IS NULL, {col} {yon}" if col == 'po.donem_tarihi' else f"{col} {yon}"


# T17J ek: liste/CSV/Excel talep tarihi ve talep edeni TÜRETİLMİŞ gösterir (dosya değeri > talep dökümü, tek kural
# app.filters.talep_*_sql). Türetme YALNIZ çıkan (sayfalanmış) satırlarda koşar: iç sorgu ham değerle süzer/sıralar/
# sayfalar, dış sorgu değeri değiştirir (iç sorguda her siparişte koşunca 50'lik sayfa 94 → 169 ms idi).
# Sütun sırası ORDERS_SELECT ile aynı (tests/test_t17j_talep_turetme.py yanıt anahtarlarını denetler).
_ORDERS_SUTUNLAR = ("id", "order_no", "approval_date", "@request_date", "donem_tarihi", "supplier_id", "company_id", "order_type",
                    "currency", "exchange_rate", "payment_terms", "@requestor", "company_code", "company_name",
                    "tesis_id", "tesis_durumu", "tesis", "supplier_name", "supplier_vkn", "item_count", "total_excl_tax", "total_incl_tax", "total_received",
                    "delivery_statuses", "invoice_statuses", "total_try", "missing_rate_items", "delivered_items",
                    "delivery_known_items", "invoiced_items", "invoice_known_items", "delivered_uninvoiced_items",
                    "acik_items")
_ORDERS_DIS = ", ".join(
    {"@request_date": f"{talep_tarihi_sql('o')} AS request_date",
     "@requestor": f"{talep_eden_sql('o')} AS requestor"}.get(k, f"o.{k}") for k in _ORDERS_SUTUNLAR)


_DIS_SIRA = {"po.approval_date": "o.approval_date", "po.donem_tarihi": "o.donem_tarihi", "s.name": "o.supplier_name", "total_excl_tax": "o.total_excl_tax",
             "c.code": "o.company_code", "po.order_type": "o.order_type", "po.order_no": "o.order_no"}


def tesis_kalem_kosulu() -> tuple:
    """Tur 77 (denetim bulgusu): `?f=tesis:` varken liste satırının toplamları yalnız uyan kalemden, kalem bağının `ON` eki
    (sql, params). `tablo_ozet.toplam_try` ile aynı küme (`eslesen_ozet`). Tesis süzgeci yoksa boş, sorgu birebir eskisi; öbür
    kalem süzgeçlerinin davranışı değişmez. Seçim varken alan süzgeci uygulanmaz (`kalem_suzgec_sql`)."""
    if not any(s.alan == "tesis" for s in aktif_alanlar()):
        return "", []
    return kalem_suzgec_sql("oi")


def _orders_from(kalem_on: str = "") -> str:
    return ORDERS_FROM.replace(_KALEM_BAGI, _KALEM_BAGI + kalem_on) if kalem_on else ORDERS_FROM


def orders_query(where_sql: str, order_by: str, limit: str = "", pencere: str = "", kalem_on: str = "") -> str:
    """Filtrelenmiş, sipariş başına tek satır sorgu. `limit`: liste ucu " LIMIT ? OFFSET ?" (parametreler sonda),
    CSV " LIMIT 10000"; sayfalama iç sorguda, türetme dışta (yalnız çıkan satırlar)."""
    ic = f"{ORDERS_SELECT}{pencere} {_orders_from(kalem_on)} WHERE {where_sql} GROUP BY po.id ORDER BY {order_by}{limit}"
    # KAPI: alt sorgu sırası SQLite'ta garanti değil → dış sorgu aynı sıralamayı AÇIKÇA tekrarlar (kolonlar dışta da var)
    dis = order_by
    for ic_ad, dis_ad in _DIS_SIRA.items():
        dis = dis.replace(ic_ad, dis_ad)
    dis_pencere = "".join(f", o.{TF.OZET_PENCERE_ONEK}{k}" for k in ("n", "tl", "tn", "ky")
                          if f"AS {TF.OZET_PENCERE_ONEK}{k}" in pencere)
    return f"SELECT {_ORDERS_DIS}{dis_pencere} FROM ({ic}) o ORDER BY {dis}"


def siparis_kaynagi(conn, where_sql: str, toplu: bool = True, kalem_on: str = "") -> str:
    """Mesaj 30: sipariş satırının TÜM katalog sütunları (tablo_filtre.STANDART['siparisler'] + sipariş serbest alanları),
    sipariş başına tek satır. Tablo filtresi, değer listesi, tablo_ozet ve Excel sütun seçimi bunu okur; liste sayfası
    satırlarına eksik sütunlar buradan eklenir. Tutarlar ORDERS_SELECT ile aynı ifadeler."""
    serbest = "".join(f', {TF.serbest_ifadesi(k, "po")} AS "alan:{k}"'
                      for k, _l, _v in TF.serbest_alanlar(conn, "siparisler"))
    tj = "tj" if toplu else None      # çok sipariş: toplu talep türetmesi; sayfa satırları: skaler (aynı kural, T17J)
    return f"""
        SELECT po.id AS id, po.order_no, po.donem_tarihi, po.order_date, po.approval_date,
               {talep_tarihi_sql('po', tj)} AS request_date, po.order_type, po.currency, po.exchange_rate,
               po.payment_terms, po.payment_method, {talep_eden_sql('po', tj)} AS requestor, po.buyer,
               po.approval_info, po.internal_req_no, po.rfq_no, c.code AS company_code, c.name AS company_name,
               {tesis_svc.tesis_baslik_etiket_sql('po')} AS tesis,
               s.name AS supplier_name, s.vkn AS supplier_vkn, s.supplier_code,
               COUNT(oi.id) AS item_count, SUM(oi.amount_excl_tax) AS total_excl_tax,
               SUM(oi.amount_incl_tax) AS total_incl_tax, SUM(oi.received_qty) AS total_received,
               GROUP_CONCAT(DISTINCT oi.delivery_status) AS delivery_statuses,
               GROUP_CONCAT(DISTINCT oi.invoice_status) AS invoice_statuses, SUM({_SP}) AS total_try,
               SUM(CASE WHEN oi.id IS NOT NULL AND {M.rate_missing_sql()} THEN 1 ELSE 0 END) AS missing_rate_items,
               SUM(CASE WHEN oi.delivery_status = 'OK' THEN 1 ELSE 0 END) AS delivered_items,
               SUM(CASE WHEN oi.invoice_status = 'OK' THEN 1 ELSE 0 END) AS invoiced_items,
               SUM(CASE WHEN {M.FATURASIZ_KALEM} THEN 1 ELSE 0 END) AS delivered_uninvoiced_items,
               SUM(CASE WHEN oi.id IS NOT NULL AND {M.ACIK_KALEM} THEN 1 ELSE 0 END) AS acik_items,
               {cevirme_gun_sql('po', tj)} AS talepten_siparise_gun{serbest}
        {_orders_from(kalem_on)} {talep_bag_join('po', 'tj') if toplu else ''}
        WHERE {where_sql} GROUP BY po.id"""


def siparis_arama_satirlari(where_sql: str, params: list):
    """Tur 64-A: liste aramasının "görünen her sütun" kaynağı — sipariş satırının katalog sütunları (siparis_kaynagi;
    tablo filtresi ve Excel ile AYNI değerler), aramadan önceki süzgeç kümesinde. [(sipariş id, dolu değerler)];
    içgörü önbelleğinde (veri sürümü + yetki anahtarlı) — aynı süzgeçle sayaç istekleri yeniden okumaz."""
    def oku(conn):
        def kur():
            cur = conn.execute(siparis_kaynagi(conn, where_sql), list(params))
            adlar = [d[0] for d in cur.description]
            i = adlar.index("id")
            t = adlar.index("tesis") if not acik else -1     # kapı kapalıyken görünmeyen etiket arama kümesini değiştirmez
            return [(r[i], tuple(v for j, v in enumerate(r) if j not in (i, t) and v is not None and v != "")) for r in cur]
        acik = tesis_svc.boyut_acik(conn)
        return I.onbellekli("siparis_arama", (where_sql, json.dumps(params, default=str), acik), kur, kopya=lambda x: x)
    return oku


# Tur 64-A: kalem görünümünün görünen sütunları (k0) — kalem satırında aranır (ara_skor; tutar/tarih Türkçe yazımla)
KALEM_ARAMA_ALANLARI = ("po.order_no", "po.approval_date", "po.donem_tarihi", "c.code", "c.name", "s.name", "p.code",
                        "p.name", "oi.quantity", "oi.unit", "oi.unit_price", "oi.amount_excl_tax", "oi.amount_incl_tax",
                        "oi.promised_date", "oi.invoice_amount", "oi.invoice_no", "oi.line_status", "oi.closed_date",
                        "oi.delivery_status", "oi.invoice_status")


def siparis_tf_where(conn, where_sql: str, params: list, kosullar, kalem: tuple = ("", [])) -> tuple:
    """Tablo filtresini liste WHERE'ine ekler (liste, sayım, özet, Excel AYNI küme): koşul sipariş satırının katalog
    sütunlarında (siparis_kaynagi) değerlendirilir. Koşul yoksa girdi aynen döner."""
    if not kosullar:
        return where_sql, list(params)
    tfs, tfp = TF.tf_sql(kosullar, "t")
    return (f"{where_sql} AND po.id IN (SELECT t.id FROM ({siparis_kaynagi(conn, where_sql, kalem_on=kalem[0])}) t WHERE 1=1{tfs})",
            list(params) + list(kalem[1]) + list(params) + tfp)


def siparis_ek_alanlar(conn, rows: list) -> list:
    """Sayfa satırlarına katalogdaki eksik sütunlar (satırın kendi değeri ezilmez)."""
    if not rows:
        return rows
    ek = {r["id"]: dict(r) for r in conn.execute(
        siparis_kaynagi(conn, "po.id IN (SELECT value FROM json_each(?))", len(rows) > 200),
        [json.dumps([r["id"] for r in rows])])}
    return [{**r, **{k: v for k, v in ek.get(r["id"], {}).items() if k not in r}} for r in rows]


@router.get("/")
def list_orders(
    company_id: Optional[int] = None,
    supplier_id: Optional[int] = None,
    order_type: Optional[str] = None,
    status: Optional[str] = None,
    year: Optional[int] = None,
    search: Optional[str] = Query(None, max_length=ARAMA_AZAMI),  # Tur 33-B: /api/ara ile aynı sınır (aşan 422)
    sort_by: Optional[str] = None,
    sort_dir: Optional[str] = None,
    page: int = 1,
    page_size: int = 50,
    gecikmis: bool = False,
    faturasiz: bool = False,
    tek_kaynak: bool = False,
    ozet: bool = False,
    tf: Optional[List[str]] = Query(None, description="Tablo filtresi `sütun:koşul:değer` (tekrarlanabilir, VE). "
                                    "Sütunlar: GET /api/tablolar/siparisler/sutunlar"),
    siralama: Optional[str] = Query(None, max_length=90, description="Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun; sort_by/sort_dir yerine)"),
):
    conn = get_db()
    kat, kosullar = TF.istek_kosullari(conn, "siparisler", tf, company_id)
    sort_by, sort_dir = TF.siralama_coz(kat, siralama, sort_by, sort_dir)
    ozel, ozel_basis = ozel_suzgecler(conn, year, company_id, gecikmis, faturasiz, tek_kaynak)
    where0, params0 = orders_where(company_id, supplier_id, order_type, status, year, search, ozel, aktif_secim())
    kalem_on, kalem_p = tesis_kalem_kosulu()    # Tur 77: `?f=tesis:` varken satır yalnız uyan kalemi gösterir
    where_sql, params = siparis_tf_where(conn, where0, params0, kosullar, (kalem_on, kalem_p))

    # tablo_ozet + toplam: sayfa sorgusunun pencere sütunlarından (LIMIT'ten önceki tüm küme; ikinci tam
    # toplulaştırma yok — siparis_kaynagi ile AYNI tutar ifadeleri). Sayfa boşsa ayrı sorgu.
    ky_sql = f"SUM(CASE WHEN oi.id IS NOT NULL AND {M.rate_missing_sql()} THEN 1 ELSE 0 END)"
    sql = orders_query(where_sql, orders_order_by(sort_by, sort_dir), " LIMIT ? OFFSET ?",
                       TF.ozet_penceresi("siparisler", kat, f"SUM({_SP})", ky_sql), kalem_on)
    ham = [dict(r) for r in conn.execute(sql, list(kalem_p) + params + [page_size, (page - 1) * page_size])]
    oz = TF.ozet_penceresinden(ham)
    if oz is None:
        oz = conn.execute(TF.ozet_sorgusu(
            f"(SELECT SUM({_SP}) AS total_try, {ky_sql} AS missing_rate_items {_orders_from(kalem_on)} WHERE {where_sql} "
            "GROUP BY po.id) t", "siparisler", kat), list(kalem_p) + params).fetchone()
    total = oz["n"]
    toplam_satir = total if not kosullar else conn.execute(
        f"SELECT COUNT(DISTINCT po.id) {ORDERS_FROM} WHERE {where0}", params0).fetchone()[0]
    rows = tesis_kismi_isaretle(conn, "siparis", siparis_ek_alanlar(conn, ham))   # Tur 77: yalnız bit, kısıt yokken alan yok
    tesis_svc.satir_etiketle(conn, rows)
    eslesen = eslesen_kalemler(conn, rows)
    tablo_ozet = TF.ozet_satirdan(oz, toplam_satir, "siparisler")
    if eslesen is not None:          # kalem süzgecinde hücreler eşleşen kalem tutarı → toplam da AYNI kümeden (pano yalan söylemez)
        tablo_ozet = eslesen_ozet(conn, tablo_ozet, where_sql, params)
    ozet_blok = siparis_ozeti(conn, where_sql, params) if ozet else None
    conn.close()

    yanit = {
        "total": total,
        "page": page,
        "page_size": page_size,
        "data": rows,
        "tablo_ozet": tablo_ozet,
        "basis": {
            "suzgecler": ozel_basis,
            "total_try": "kur çevrimli tutar (TL); " + M.KUR_KURALI,
            "item_counts": "delivered/invoiced = durumu 'OK' kalem; *_known = durumu dolu kalem (payda)",
        },
    }
    if eslesen is not None:
        yanit["kalem_suzgeci"] = True
        yanit["basis"]["eslesen"] = ESLESEN_KURALI
    if kalem_on:
        yanit["basis"]["tesis_suzgeci"] = ("satırdaki tutarlar ve kalem sayısı yalnız süzgece uyan kalemlerden; "
                                           "üstteki toplam da aynı kalemlerden.")
    if ozet:
        yanit["ozet"] = ozet_blok
    return satinalmaci_ayikla(yanit)       # Tur 53-P5: ad anahtarı kapalı → `buyer` alanı hiç yok


ESLESEN_KURALI = ("kalem düzeyi süzgeçte: kalem_eslesen = süzgece uyan iptal dışı kalem, kalem_toplam = siparişin iptal "
                  "dışı tüm kalemi; eslesen_tutar = eşleşen kalemlerin KDV hariç tutarı (sipariş para biriminde), "
                  "eslesen_tutar_try = harcama kuralı (kur çevrimli TL, kur yok kalem girmez → eslesen_kur_yok); "
                  "eşleşen kalem yoksa tutarlar veri yok")


def eslesen_kalemler(conn, rows: list):
    """Tur 46-D (Mesaj 34 karar 4): kalem düzeyi süzgeç varken sayfa satırlarına "eşleşen / toplam kalem" ve yalnız
    eşleşen kalemlerin tutarı eklenir. Koşul kalem_suzgec_sql (Özet/ürün listesiyle aynı); satırlar zaten yetkili
    liste kümesinden — yeni sipariş seçmez. Kalem süzgeci yoksa None (alanlar hiç eklenmez). Satırı yerinde günceller."""
    ks, kp = kalem_suzgec_sql("oi")
    if not ks:
        return None
    if not rows:
        return {}
    sp = M.spend_sql("oi.amount_excl_tax", "po", "oi")
    sonuc = {r["id"]: r for r in conn.execute(
        f"SELECT t.order_id AS id, COUNT(*) AS toplam, SUM(t.m) AS eslesen, "
        f"SUM(CASE WHEN t.m = 1 THEN t.tutar END) AS tutar, SUM(CASE WHEN t.m = 1 THEN t.tl END) AS tl, "
        f"SUM(CASE WHEN t.m = 1 THEN t.ky ELSE 0 END) AS kur_yok "
        f"FROM (SELECT oi.order_id, CASE WHEN 1=1{ks} THEN 1 ELSE 0 END AS m, oi.amount_excl_tax AS tutar, {sp} AS tl, "
        f"CASE WHEN {M.rate_missing_sql('po', 'oi')} THEN 1 ELSE 0 END AS ky "
        f"FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
        f"WHERE {M.IPTAL_DISI} AND oi.order_id IN (SELECT value FROM json_each(?))) t GROUP BY t.order_id",
        list(kp) + [json.dumps([r["id"] for r in rows])])}
    for r in rows:
        e = sonuc.get(r["id"])
        r["kalem_eslesen"] = e["eslesen"] if e else 0
        r["kalem_toplam"] = e["toplam"] if e else 0
        r["eslesen_tutar"] = None if not e or e["tutar"] is None else round(e["tutar"], 2)
        r["eslesen_tutar_try"] = None if not e or e["tl"] is None else round(e["tl"], 2)
        r["eslesen_kur_yok"] = e["kur_yok"] if e else 0
    return sonuc


def eslesen_ozet(conn, tablo_ozet: dict, where_sql: str, params) -> dict:
    """Tur 46 (KAPI, 46-D denetim): kalem süzgeci varken sonuç satırının TL toplamı süzgeçteki TÜM siparişlerin yalnız
    eşleşen kalemlerinden (iptal dışı; eslesen_kalemler ile aynı koşul) — hücreler eşleşen tutarı gösterirken toplamın
    siparişin tam tutarını toplaması tutarsızdı. Kuru olmayan eşleşen kalem toplama girmez, sayılır."""
    ks, kp = kalem_suzgec_sql("oi")
    sp = M.spend_sql("oi.amount_excl_tax", "po", "oi")
    r = conn.execute(
        f"SELECT SUM({sp}) AS tl, COUNT(*) AS n, SUM(CASE WHEN {M.rate_missing_sql('po', 'oi')} THEN 1 ELSE 0 END) AS ky "
        f"FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
        f"WHERE {M.IPTAL_DISI}{ks} AND oi.order_id IN (SELECT po.id {ORDERS_FROM} WHERE {where_sql})",
        list(kp) + list(params)).fetchone()
    ky = r["ky"] or 0
    return dict(tablo_ozet, toplam_try=None if r["tl"] is None or (r["n"] or 0) - ky <= 0 else round(r["tl"], 2),
                kural=(tablo_ozet.get("kural") or "") + f"; kalem süzgeci: toplam yalnız eşleşen kalemlerden (iptal dışı), "
                      f"kuru olmayan {ky} eşleşen kalem toplama girmedi")


def siparis_ozeti(conn, where_sql: str, params) -> dict:
    """KPI şeridi özeti (Tur 10 T10B · mesaj10 N1) — liste süzgecinin (sekme/arama/tedarikçi dahil) TAM kümesinden,
    sayfadan bağımsız. SAYILAR iptal kalem dışı (M.siparis_sayisi_sql / kalem_sayisi_sql — Özet ile tek tanım; tam veri
    denetimi H1: şerit 11.256/33.072 gösteriyordu, Özet 11.058/32.056). Tutar kur çevrimli TL (metrikler.spend_sql; kursuz kalem tutara girmez, `kur_yok_kalem` ile
    sayılır). Teslim payı paydası durumu DOLU kalem; durumu boş kalem ne pay ne paydadır (sayılır). Veri yoksa
    tutar/pay None — asla 0 uydurulmaz."""
    sp = M.spend_sql()
    t = conn.execute(f"""
        SELECT {M.kalem_sayisi_sql()} AS kalem,
               COUNT(DISTINCT CASE WHEN {M.IPTAL_DISI} THEN po.supplier_id END) AS tedarikci,
               {M.siparis_sayisi_sql()} AS siparis, SUM({sp}) AS tutar_try,
               SUM(CASE WHEN oi.id IS NOT NULL AND {M.IPTAL_DISI} AND {M.rate_missing_sql()} THEN 1 ELSE 0 END)
                   AS kur_yok_kalem,
               SUM(CASE WHEN oi.delivery_status = 'OK' AND {M.IPTAL_DISI} THEN 1 ELSE 0 END) AS teslim_ok_kalem,
               SUM(CASE WHEN {delivery_known_sql()} AND {M.IPTAL_DISI} THEN 1 ELSE 0 END) AS teslim_bilinen_kalem,
               MIN(po.donem_tarihi) AS ilk_tarih, MAX(po.donem_tarihi) AS son_tarih
        {ORDERS_FROM} WHERE {where_sql}
    """, params).fetchone()
    # Tur 10 T10B3 (KAPI B1) + T12C: faturası gelmemiş tutar Risk "Geç faturalama" ile TEK fonksiyondan
    # (M.faturasiz_ozet) — siparişin TÜM kalemleri değil, yalnız faturasız kalemler
    faturasiz = M.faturasiz_ozet(conn, f"{ORDERS_FROM} WHERE {where_sql}", params)
    aylik = [{"ay": r["ay"], "tutar_try": r["tutar_try"], "kalem": r["kalem"]} for r in conn.execute(f"""
        SELECT strftime('%Y-%m', po.donem_tarihi) AS ay, SUM({sp}) AS tutar_try, COUNT(oi.id) AS kalem
        {ORDERS_FROM} WHERE {where_sql} AND po.donem_tarihi IS NOT NULL
        GROUP BY ay ORDER BY ay
    """, params)]
    d = dict(t)
    kalem = d["kalem"] or 0
    bilinen = d["teslim_bilinen_kalem"] or 0
    return {
        "siparis": d["siparis"], "kalem": kalem, "tedarikci": d["tedarikci"],
        "tutar_try": None if kalem == 0 or d["tutar_try"] is None else round(d["tutar_try"], 2),
        "kur_yok_kalem": d["kur_yok_kalem"] or 0,
        "teslim_ok_kalem": d["teslim_ok_kalem"] or 0, "teslim_bilinen_kalem": bilinen,
        "teslim_pay_pct": round((d["teslim_ok_kalem"] or 0) / bilinen * 100, 2) if bilinen else None,
        "donem": {"ilk": d["ilk_tarih"], "son": d["son_tarih"]},
        "aylik": aylik,
        "faturasiz": faturasiz,
        "basis": {
            "kapsam": "liste süzgecinin tam kümesi (firma/yıl/alan süzgeci, sekme, tedarikçi, arama) — sayfadan bağımsız",
            "tutar_try": "kur çevrimli TL, KDV hariç tutar; " + M.KUR_KURALI,
            "teslim_pay_pct": "teslim durumu 'OK' kalem ÷ teslim durumu dolu kalem × 100; durumu boş kalem hariç (sayılır)",
            "aylik": "dönem tarihine (sipariş tarihi, yoksa onay tarihi) göre ay; ay satırı yoksa o ayda sipariş yok; tutar_try None = o ayın tüm kalemleri kursuz",
            "faturasiz": "kümedeki faturası gelmemiş KALEMLER (Risk 'Geç faturalama' ile aynı tanım): " + M.TANIM_FATURASIZ
                         + "; tutar kur çevrimli TL, " + M.KUR_KURALI,
        },
    }


@router.get("/types/list")
def list_order_types(year: Optional[int] = None, company_id: Optional[int] = None):
    """Veritabanındaki tüm benzersiz sipariş tiplerini döner."""
    conn = get_db()
    filters, filter_params = po_filter(year, company_id, kalem="oi")   # Tur 37-G: kalem süzgecinde yalnız eşleşen kalem
    rows = conn.execute(f"""
        SELECT po.order_type,
               COUNT(DISTINCT po.id) AS order_count,
               SUM({_SP}) AS total_spend,
               SUM(CASE WHEN oi.id IS NOT NULL AND {M.rate_missing_sql()} THEN 1 ELSE 0 END) AS missing_rate_items
        FROM purchase_orders po
        LEFT JOIN order_items oi ON oi.order_id = po.id
        WHERE po.order_type IS NOT NULL AND po.order_type != '' {filters}
        GROUP BY po.order_type
        ORDER BY total_spend DESC NULLS LAST
    """, filter_params).fetchall()
    ad = kod_adi(conn, "evrak_tipi")       # Tur 38: tipe göre kırılımda sözlük adı (yoksa kod); kod `order_type`'ta
    conn.close()
    return [dict(r) | {"name": ad(r["order_type"])} for r in rows]


# ─── Kalem görünümü + fiyat sapması (Tur 4 M1b madde 7) ─────────────────────────────────────────
KALEM_SIRALAMA = {
    "sapma_mutlak": "ABS(k.price_deviation_pct)",
    "sapma": "k.price_deviation_pct",
    "tutar": "k.amount_try",
    "tarih": "k.donem_tarihi",
}
KALEM_YON = ("ust", "alt")
# Son alım sütunları (Tur 6 K7): değer içgörü motorundan (icgoru.onceki_alim — TEK KAYNAK), sıralama sunucuda (X3):
# süzgeçteki kalem kimlikleri görünür kapsamın önbellekli haritasıyla Python'da sıralanır (O(n log n); json_each
# birleştirmesi 41k satırda dizinsiz O(n²) idi), yalnız sayfanın satırları çekilir. Excel dışa aktarma bu anahtarları
# taşımaz. Karşılaştırılamayan (değişimi olmayan) kalem her yönde SONDA; eşitlikte kalem kimliği artan (SQL ile aynı).
SON_ALIM_SIRALAMA = {
    "son_alim": lambda o: o["onceki"]["donem_tarihi"] if o and o["durum"] == "hesaplandi" else None,
    "degisim": lambda o: _pct4(o["pct"]) if o and o["durum"] == "hesaplandi" else None,
}
SON_ALIM_KURALI = (I.SON_ALIM_ANLAMI + " — " + I.ONCEKI_ALIM_KURALI + "; değişim = (birim fiyat ÷ son alım birim fiyatı − 1) × 100; "
                   f"|değişim| ≤ %{int(SAPMA_NOTR_PCT)} nötr, sınır dahil (Ürünler sapma bandıyla aynı sabit); önceki alım yoksa ilk alım "
                   "(değer yok, 0 değil)")
SON_ALIM_KARSILASTIRILAMAZ = ("farkli_para_birimi", "farkli_birim", "supheli")


def _pct4(v):
    """Değişim % — içgörü satırıyla AYNI yuvarlama (icgoru._satir value: 4 hane); ton bandı yuvarlanmış değerden
    (102 / 100 − 1 ikili float'ta %2,0000000000000018 çıkar, tam %2 kenarı nötr kalmalı)."""
    return None if v is None else round(v, 4)


def son_alim_alanlari(harita: dict, item_id) -> dict:
    """Kalemin 'Son alım' alanları — icgoru.onceki_alim sonucunun API biçimi (kalem listesi + sipariş çekmecesi AYNI).
    son_alim: referans alım {birim_fiyat, tarih, siparis_id, siparis_no, kalem_id, para_birimi, olcu_birimi} ya da None
    (farklı para/ölçü biriminde ise bilgi için döner ama değişim verilmez). son_alima_gore_pct: yalnız karşılaştırılabilir
    alımda; yoksa None + son_alim_neden."""
    o = harita.get(item_id)
    if o is None:           # görünür kapsam dışı (olmamalı: liste ve çekmece de aynı yetkiyle süzülür) — uydurma yok
        return {"son_alim": None, "son_alima_gore_pct": None, "son_alim_durum": "kapsam_disi",
                "son_alim_neden": "kalem görünür kapsamda değil", "son_alim_sapma_durumu": None}
    p, pct = o["onceki"], _pct4(o["pct"])
    return {
        "son_alim": None if p is None else {
            # birim_fiyat = referans fiyat (O1: o günün miktar ağırlıklı ortalaması; tek alımda o alımın fiyatı);
            # kalem/sipariş = o günün temsilci (son) kaydı; ayni_gun_alim = o gündeki alım sayısı
            "birim_fiyat": o["fiyat"], "tarih": p["donem_tarihi"], "siparis_id": p["order_id"],
            "siparis_no": p["order_no"], "kalem_id": p["id"], "para_birimi": p["cur"], "olcu_birimi": p["ukey"] or None,
            "ayni_gun_alim": o["ayni_gun"]},
        "son_alima_gore_pct": pct,
        "son_alim_durum": o["durum"], "son_alim_neden": o["neden"],
        "son_alim_sapma_durumu": sapma_durumu(pct),
        # işaretli fark × miktar × kalemin kendi kuru (TL); miktar/kur yoksa None — çekmece toplamı bunların toplamı
        "son_alim_etki_try": None if o["etki"] is None else round(o["etki"], 2),
    }


def son_alim_ozeti(harita: dict, kalemler) -> dict:
    """Sipariş çekmecesi Kalemler toplam satırı (mesaj8 r3 K7; KAPI Tur 6 denetim düzeltmesi): yalnız KARŞILAŞTIRILAN
    kalemler. agirlikli_pct = Σ(değişim % × kalem TRY tutarı) / Σ kalem TRY tutarı — ağırlık MİKTAR DEĞİL tutar (farklı ölçü
    birimli kalemlerin miktarı aynı paydaya girmez). Siparişin para birimi ve kuru TEK olduğundan TRY tutarı = kalem
    tutarı (KDV hariç) × aynı kur: oran kur çarpanından bağımsızdır; bu yüzden ağırlık kalem tutarıyla hesaplanır ve kur
    yoksa da % verilir (TRY ağırlığıyla birebir aynı sonuç). etki_try = Σ kalem son_alim_etki_try (fark × miktar × kur;
    her kalemin yuvarlanmış değeri — satırların toplamı = toplam satırı). Dışarıda kalanlar sayılır, 0 sayılmaz:
    tutar_yok → % ağırlığına girmez · miktar_yok / kur_yok → TL etkisine girmez."""
    n = {"toplam": 0, "karsilastirilan": 0, "ilk_alim": 0, "karsilastirilamaz": 0, "veri_yok": 0, "tutar_yok": 0,
         "miktar_yok": 0, "kur_yok": 0}
    pay = payda = 0.0
    etkiler = []
    for k in kalemler:
        n["toplam"] += 1
        o = harita.get(k["id"])
        d = o["durum"] if o else "veri_yok"
        if d != "hesaplandi":
            n["ilk_alim" if d == "ilk_alim" else "karsilastirilamaz" if d in SON_ALIM_KARSILASTIRILAMAZ else "veri_yok"] += 1
            continue
        n["karsilastirilan"] += 1
        w = k["amount_excl_tax"]
        if w and w > 0:
            pay += _pct4(o["pct"]) * w
            payda += w
        else:
            n["tutar_yok"] += 1
        q = k["quantity"]
        if not (q and q > 0):
            n["miktar_yok"] += 1
        elif o["etki"] is None:
            n["kur_yok"] += 1
        else:
            etkiler.append(round(o["etki"], 2))
    ort = round(pay / payda, 4) if payda else None
    return {"agirlikli_pct": ort, "agirlikli_sapma_durumu": sapma_durumu(ort),
            "etki_try": round(sum(etkiler), 2) if etkiler else None, "etki_kalem": len(etkiler), "sayac": n,
            "kural": ("tutar ağırlıklı ortalama = Σ(son alıma göre % × kalem TRY tutarı) / Σ kalem TRY tutarı (miktar "
                      "değil — farklı ölçü birimleri karışmaz; siparişin tek kuru oranı değiştirmez); TL etkisi = Σ (birim "
                      "fiyat − son alım fiyatı) × miktar × kalemin kendi kuru; yalnız karşılaştırılan kalemler (ilk alım ve "
                      "karşılaştırılmaz hariç, sayılır); tutarı olmayan kalem ortalamaya, miktarı ya da kuru olmayan kalem "
                      "TL etkisine girmez (sayılır)")}


def _son_alim_sayac(harita: dict, ids) -> dict:
    """Süzgeçteki kalemlerin son alım dağılımı (sayfadan bağımsız) — Dayanak: kaç kalemde değer var / ilk alım / neden yok."""
    n = {"karsilastirilan": 0, "pahali": 0, "ucuz": 0, "notr": 0, "ilk_alim": 0, "karsilastirilamaz": 0, "veri_yok": 0}
    for i in ids:
        o = harita.get(i)
        d = o["durum"] if o else "veri_yok"
        if d == "hesaplandi":
            n["karsilastirilan"] += 1
            n[{"notr": "notr", "iyi": "ucuz", "kotu": "pahali"}[o["ton"]]] += 1
        elif d == "ilk_alim":
            n["ilk_alim"] += 1
        elif d in SON_ALIM_KARSILASTIRILAMAZ:
            n["karsilastirilamaz"] += 1
        else:
            n["veri_yok"] += 1
    return n


def kalem_siralama_denetle(kat, sort_by) -> None:
    """sort_by: eski anahtarlar (KALEM_SIRALAMA, SON_ALIM_SIRALAMA) ya da sıralanır katalog sütunu (Mesaj 30)."""
    from fastapi import HTTPException
    if sort_by is not None and sort_by not in KALEM_SIRALAMA and sort_by not in SON_ALIM_SIRALAMA             and not TF.siralanir_mi(kat, sort_by):
        raise HTTPException(400, f"sort_by şunlardan biri olmalı: {', '.join([*KALEM_SIRALAMA, *SON_ALIM_SIRALAMA])} "
                                 "ya da sıralanır bir tablo sütunu (GET /api/tablolar/kalemler/sutunlar)")


def kalem_sirali_satirlar(conn, cte, params, ids, harita, sort_by, yon_sql, limit=-1, offset=0):
    """Kalem listesi satırları EKRAN SIRASIYLA — liste ucu ve Excel dışa aktarma AYNI yardımcı. Son alım anahtarları
    (SON_ALIM_SIRALAMA) Python'da, diğerleri SQL'de sıralanır; limit=-1 → hepsi."""
    if sort_by in SON_ALIM_SIRALAMA:
        deger = SON_ALIM_SIRALAMA[sort_by]
        dolu = sorted(((v, i) for i in ids if (v := deger(harita.get(i))) is not None),
                      key=lambda t: t[1])                                   # eşitlikte kimlik artan (kararlı)
        dolu.sort(key=lambda t: t[0], reverse=yon_sql == "DESC")
        sirali = [i for _, i in dolu] + sorted(i for i in ids if deger(harita.get(i)) is None)
        sayfa = sirali[offset:] if limit < 0 else sirali[offset:offset + limit]
        sira = {i: n for n, i in enumerate(sayfa)}
        return sorted(conn.execute(f"{cte} SELECT * FROM k WHERE k.item_id IN (SELECT value FROM json_each(?))",
                                   params + [json.dumps(sayfa)]).fetchall(), key=lambda r: sira[r["item_id"]])
    col = KALEM_SIRALAMA.get(sort_by or "sapma_mutlak") or f"k.{TF._q(sort_by)}"     # Mesaj 30: katalog sütunu
    return conn.execute(f"{cte} SELECT * FROM k ORDER BY {col} IS NULL, {col} {yon_sql}, k.item_id LIMIT ? OFFSET ?",
                        params + [limit, offset]).fetchall()


def _sabitle(sql: str, params) -> str:
    """Parametreli parçayı sabit gömülü SQL'e çevirir (SELECT listesinde parametre sırası bozulmasın). Değerler
    filters._sabit ile tırnaklanır (NUL/vekil karakter reddedilir)."""
    from app.filters import _sabit
    parca = sql.split("?")
    if len(parca) - 1 != len(params):
        raise ValueError("parametre sayısı tutmuyor")
    return parca[0] + "".join(_sabit(p) + parca[i + 1] for i, p in enumerate(params))


_TJ_ANAHTARLARI = ("request_date", "requestor", "talepten_siparise_gun")   # talep dökümünden türeyenler


def kalem_ek_ifadeleri(conn, company_id=None, toplu: bool = True) -> dict:
    """Mesaj 30: kalem satırının EK katalog sütunları (tablo_filtre.STANDART['kalemler'] + serbest alanlar) → SQL ifadesi.
    Parametre YOK (sabitler gömülü: ref tarihi, nakliye ürünleri). `toplu`: talep türetmesi `tj` birleşimiyle (çok
    satır), değilse skaler alt sorguyla (sayfa satırları) — filters.talep_*_sql'in iki biçimi (aynı kural, T17J testi)."""
    from app.filters import _sabit
    from app.services.analytics.nakliye import nakliye_kalemi_sql
    ref = M.ref_date_firma(conn, company_id)
    nk, nkp = nakliye_kalemi_sql(conn, "oi")
    termin = "substr(oi.promised_date, 1, 10)"
    tj = "tj" if toplu else None
    out = {
        "order_type": "po.order_type", "order_date": "po.order_date", "payment_method": "po.payment_method",
        "payment_terms": "po.payment_terms", "approval_info": "po.approval_info", "buyer": "po.buyer",
        "tesis": tesis_svc.tesis_etiket_alt_sql("oi.tesis_id"),     # Tur 77: kalem kendi tesisini taşır
        "internal_req_no": "COALESCE(NULLIF(TRIM(oi.internal_req_no), ''), po.internal_req_no)", "req_no": "oi.req_no",
        "rfq_no": "COALESCE(NULLIF(TRIM(oi.rfq_no), ''), po.rfq_no)",
        "request_date": talep_tarihi_sql("po", tj), "requestor": talep_eden_sql("po", tj),
        "supplier_code": "s.supplier_code", "supplier_vkn": "s.vkn", "category_name": "pc_k.name",
        "amount_incl_tax": "oi.amount_incl_tax", "received_qty": "oi.received_qty",
        "stock_entry_date": "oi.stock_entry_date", "waybill_no": "oi.waybill_no", "invoice_date": "oi.invoice_date",
        "invoice_unit_price": "oi.invoice_unit_price", "yukleme_tipi": "oi.yukleme_tipi",
        # Tur 48-L: dökümdeki fatura PB (kanonik) + KDV durumu (1/0 → dahil/haric; boş = bilinmiyor)
        "invoice_currency": "NULLIF(TRIM(COALESCE(oi.invoice_currency, '')), '')",
        "fatura_kdv": "(CASE oi.invoice_vat_included WHEN 1 THEN 'dahil' WHEN 0 THEN 'haric' END)",
        # Tur 47 A (SÖZLEŞME kural 2): açık kalemde veri tarihi − termin (yalnız termin geçmişse; termini gelmemiş açık kalem
        # boş — negatif "gecikme" yazılmaz) · teslim edilmiş kalemde stok girişi − termin, erken teslim 0 (negatif yok)
        "gecikme_gun": (f"CASE WHEN julianday({termin}) IS NULL OR {termin} < '1990-01-01' THEN NULL "
                        f"WHEN {M.ACIK_KALEM} THEN CASE WHEN {_sabit(ref)} > {termin} "
                        f"THEN CAST(julianday({_sabit(ref)}) - julianday({termin}) AS INTEGER) END "
                        f"WHEN {M.IPTAL_DISI} AND julianday(substr(oi.stock_entry_date, 1, 10)) IS NOT NULL "
                        f"THEN MAX(CAST(julianday(substr(oi.stock_entry_date, 1, 10)) - julianday({termin}) AS INTEGER), 0) "
                        f"END") if ref else "NULL",
        # Tur 47 (kullanıcı tanımı 4): fatura tutarı verilmez → kalem fatura farkı = fiyat farkı × gelen (M.fiyat_farki_sql,
        # fiyat sınıfı: 'tl' kurla, 'supheli' boş — toplama girmez)
        "fatura_farki": f"ROUND({M.fiyat_farki_sql('oi', 'po')}, 2)",
        "talepten_siparise_gun": cevirme_gun_sql("po", tj),
        "nakliye_kalemi": f"CASE WHEN {_sabitle(nk, nkp)} THEN 1 ELSE 0 END",
    }
    alias = {"order_items": "oi", "purchase_orders": "po", "products": "p"}
    for key, _label, varlik in TF.serbest_alanlar(conn, "kalemler"):
        out[TF.ALAN_ONEK + key] = TF.serbest_ifadesi(key, alias[varlik])
    return out


def kalem_ek_secimi(ifadeler: dict, anahtarlar) -> tuple:
    """(SELECT eki, JOIN eki) — yalnız istenen ek sütunlar (performans: hesaplanan sütun yalnız gerekince)."""
    istenen = list(ifadeler) if anahtarlar == "hepsi" else [a for a in ifadeler if a in set(anahtarlar or ())]
    sec = "".join(f', {ifadeler[a]} AS {TF._q(a)}' for a in istenen)
    join = " LEFT JOIN product_categories pc_k ON pc_k.id = p.category_id "
    if any(a in _TJ_ANAHTARLARI for a in istenen) and "tj.talep" in sec:
        join += talep_bag_join("po", "tj")
    return sec, join


def kalem_ek_anahtarlari(kosullar=(), *ekler) -> set:
    """Koşulların, sıralamanın ve değer listesinin ihtiyaç duyduğu ek sütunlar. Tur 47 A: `termin_gecmis` koşulu açık
    kalem tanımı için stok giriş tarihini, Tur 80-B: gelen miktarı ister (metrikler.ACIK_KALEM; quantity k0'da hep var)."""
    termin = ({"stock_entry_date", "received_qty"} if any(getattr(k, "termin_ref", None) is not None
                                                           for k in (kosullar or ())) else set())
    return {k.anahtar for k in (kosullar or ())} | {e for e in ekler if e} | termin


def kalem_tf_cte(conn, kosullar, sort_by, year=None, company_id=None, supplier_id=None, product_id=None, currency=None,
                 search=None, min_sapma=None, yon=None, item_ids=None):
    """Tablo filtresi TEK geçişte değerlendirilir (Python koşul işlevi satır başına bir kez): koşul varsa önce kimlikler
    işaretlenir (süzgeçteki tümü sayılır), sonraki sorgular (sıralı sayfa, toplamlar) eşleşen kimlik kümesiyle koşar.
    Dönüş (cte, params, toplam_satir | None)."""
    ek = kalem_ek_anahtarlari((), sort_by)
    if not kosullar:
        cte, p = kalem_sorgusu(conn, year, company_id, supplier_id, product_id, currency, search, min_sapma, yon,
                               item_ids=item_ids, ek=ek)
        return cte, p, None
    cb, pb = kalem_sorgusu(conn, year, company_id, supplier_id, product_id, currency, search, min_sapma, yon,
                           item_ids=item_ids, tf=kosullar, ek=kalem_ek_anahtarlari(kosullar), tf_bayrak=True)
    isaret = conn.execute(f"{cb} SELECT item_id, _tf FROM k", pb).fetchall()
    secilen = [r[0] for r in isaret if r[1]]
    cte, p = kalem_sorgusu(conn, year, company_id, supplier_id, product_id, currency, search, min_sapma, yon,
                           item_ids=secilen, ek=ek)
    return cte, p, len(isaret)


def kalem_ek_degerleri(conn, rows: list, company_id=None) -> list:
    """Sayfa / Excel satırlarına EK katalog sütunları (satırın kendi alanı ezilmez). Çok satırda toplu talep türetmesi."""
    if not rows:
        return rows
    toplu = len(rows) > 200
    ifade = kalem_ek_ifadeleri(conn, company_id, toplu)
    sec, join = kalem_ek_secimi(ifade, "hepsi")
    ek = {r["item_id"]: dict(r) for r in conn.execute(
        f"SELECT oi.id AS item_id{sec} FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
        f"LEFT JOIN suppliers s ON s.id = po.supplier_id LEFT JOIN products p ON p.id = oi.product_id {join} "
        "WHERE oi.id IN (SELECT value FROM json_each(?))", [json.dumps([r["item_id"] for r in rows])])}
    return [{**r, **{k: v for k, v in ek.get(r["item_id"], {}).items() if k not in r}} for r in rows]


def kalem_sorgusu(conn, year=None, company_id=None, supplier_id=None, product_id=None, currency=None,
                  search=None, min_sapma=None, yon=None, item_ids=None, tf=(), tf_haric=None, ek=(), tf_bayrak=False):
    """Kalem listesi CTE'si — liste ucu ve Excel dışa aktarma AYNI metni kullanır. Dönüş (sql, params):
    `sql` bir `k` CTE'si tanımlar (WITH ...), ardına SELECT eklenir. Ortalama kapsamı: yıl + firma süzgeci
    (ve firma yetkisi); diğer süzgeçler ortalamayı DEĞİŞTİRMEZ. Tüm değerler bağlı parametre.
    18G: seçim (`?secim=`) varken yıl/firma ortalama kapsamına da girmez (seçim süzgeçten bağımsız) — liste ve Excel."""
    year, company_id = secimde_suzgecsiz(year, company_id)
    flt, fp = po_filter(year, company_id, kalem="oi")   # Tur 37-G: kalem süzgeci yalnız EŞLEŞEN kalemleri listeler
    # ortalama kapsamı alan süzgecini (?f=) de ALMAZ — 'diğer süzgeçler ortalamayı değiştirmez' kuralı
    flt_ort, fp_ort = po_filter(year, company_id, alanlar=())
    pb, br = M.para_birimi_sql(), M.birim_sql()
    where, params = [], []
    if supplier_id:
        where.append("po.supplier_id = ?"); params.append(supplier_id)
    if product_id:
        where.append("oi.product_id = ?"); params.append(product_id)
    if currency:
        where.append(f"{pb} = ?"); params.append(M.para_birimi(currency))
    if search:
        # Tur 33-A: katlamalı, çoklu (Ara ile aynı dizin); Tur 64-A: + kalemin görünen sütunları (KALEM_ARAMA_ALANLARI)
        ks, kp = siparis_liste_kosulu(search, kalem=True, genel_alanlar=KALEM_ARAMA_ALANLARI)
        if ks:
            where.append(ks); params += kp
    if item_ids is not None:
        where.append("oi.id IN (SELECT value FROM json_each(?))")
        params.append(json.dumps(sorted({int(i) for i in item_ids})))
    dis, params_out = [], []
    if min_sapma is not None:
        dis.append("ABS(price_deviation_pct) >= ?"); params_out.append(float(min_sapma))
    if yon == "ust":
        dis.append("price_deviation_pct > 0")
    elif yon == "alt":
        dis.append("price_deviation_pct < 0")
    # Mesaj 30: ek katalog sütunları yalnız koşul/sıralama/değer listesi isterse (`ek`: anahtarlar ya da "hepsi")
    ek_sec, ek_join = kalem_ek_secimi(kalem_ek_ifadeleri(conn, company_id), ek)
    dis_sql = "WHERE 1=1" + "".join(" AND " + d for d in dis)
    tfs, tfp = TF.tf_sql(tf or (), "k0", tf_haric)     # Mesaj 30: tablo filtresi satırın katalog sütunlarında
    bayrak = ""
    if tf_bayrak:       # süzmeden işaretle: tek geçişte hem filtreli kimlikler hem süzgeçteki tümü (tablo_ozet)
        bayrak = f", CASE WHEN 1=1{tfs} THEN 1 ELSE 0 END AS _tf"
        params_out = tfp + params_out
    else:
        dis_sql += tfs
        params_out += tfp
    sql = f"""
        WITH ort AS ({M.fiyat_ort_sql(flt_ort)}
        ), k0 AS (
            SELECT oi.id AS item_id, po.id AS order_id, po.order_no, po.approval_date, po.donem_tarihi,
                   po.company_id, c.code AS company_code, c.name AS company_name, oi.tesis_id,
                   po.supplier_id, s.name AS supplier_name,
                   oi.product_id, p.code AS product_code, p.name AS product_name,
                   oi.quantity, oi.unit, oi.unit_price, oi.amount_excl_tax,
                   {pb} AS currency, {M.kalem_kur_sql()} AS exchange_rate,      -- T17C: satır kuru
                   {M.kalem_tl_sql()} AS amount_try,
                   CASE WHEN {M.rate_missing_sql()} THEN 1 ELSE 0 END AS missing_rate,
                   oi.delivery_status, oi.invoice_status,
                   oi.promised_date, oi.invoice_amount, oi.invoice_no, oi.line_status, oi.closed_date,
                   o.avg_p AS price_avg, COALESCE(o.n, 0) AS price_avg_n,
                   CASE WHEN o.n >= {M.FIYAT_MIN_KALEM} AND oi.unit_price > 0 AND o.avg_p > 0
                        THEN ROUND((oi.unit_price - o.avg_p) * 100.0 / o.avg_p, 4) END AS price_deviation_pct
                   {ek_sec}
            FROM order_items oi
            JOIN purchase_orders po ON po.id = oi.order_id
            LEFT JOIN companies c ON c.id = po.company_id
            LEFT JOIN suppliers s ON s.id = po.supplier_id
            LEFT JOIN products p ON p.id = oi.product_id
            LEFT JOIN ort o ON o.pid = oi.product_id AND o.cur = {pb} AND o.unit_key = {br}
            {ek_join}
            WHERE 1=1 {flt} {''.join(' AND ' + w for w in where)}
        ), k AS (SELECT *{bayrak} FROM k0 {dis_sql})
    """
    return sql, fp_ort + fp + params + params_out


@router.get("/items")
def list_order_items(
    year: Optional[int] = None,
    company_id: Optional[int] = None,
    supplier_id: Optional[int] = None,
    product_id: Optional[int] = None,
    currency: Optional[str] = None,
    search: Optional[str] = Query(None, max_length=ARAMA_AZAMI),  # Tur 33-B: /api/ara ile aynı sınır (aşan 422)
    min_sapma: Optional[float] = Query(None, ge=0),
    yon: Optional[str] = None,
    sort_by: Optional[str] = None,
    sort_dir: Optional[str] = None,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    tf: Optional[List[str]] = Query(None, description="Tablo filtresi `sütun:koşul:değer` (tekrarlanabilir, VE). "
                                    "Sütunlar: GET /api/tablolar/kalemler/sutunlar"),
    siralama: Optional[str] = Query(None, max_length=90, description="Sıralama `sütun:asc|desc` (katalogda siralanir olan sütun; sort_by/sort_dir yerine)"),
):
    """Kalem düzeyi liste + fiyat sapması (kalemin birim fiyatı, aynı ürün + para birimi + ölçü birimi
    ortalamasına göre %). Süzgeçli, sayfalı; `totals` sayfadan bağımsız TAM toplamdır ve para birimi
    başına ayrıdır (döviz tutarları toplanmaz; TL karşılığı ayrıca kur çevrimli)."""
    from fastapi import HTTPException
    if yon is not None and yon not in KALEM_YON:
        raise HTTPException(400, f"yon şunlardan biri olmalı: {', '.join(KALEM_YON)}")
    conn = get_db()
    try:
        kat, kosullar = TF.istek_kosullari(conn, "kalemler", tf, company_id)
        sort_by, sort_dir = TF.siralama_coz(kat, siralama, sort_by, sort_dir)
        yon_sql = "ASC" if (sort_dir or "").lower() == "asc" else "DESC"
        kalem_siralama_denetle(kat, sort_by)
        harita = I.onceki_alim_haritasi(conn)
        cte, params, toplam_satir = kalem_tf_cte(conn, kosullar, sort_by, year, company_id, supplier_id, product_id,
                                                 currency, search, min_sapma, yon)
        ids = [r[0] for r in conn.execute(f"{cte} SELECT item_id FROM k", params)]
        sayac = _son_alim_sayac(harita, ids)
        rows = kalem_sirali_satirlar(conn, cte, params, ids, harita, sort_by, yon_sql, limit, offset)
        tot = conn.execute(f"""{cte}
            SELECT COUNT(*) AS n, COUNT(price_deviation_pct) AS with_dev,
                   SUM(CASE WHEN product_id IS NOT NULL AND (unit_price IS NULL OR unit_price <= 0)
                            THEN 1 ELSE 0 END) AS no_price,
                   SUM(CASE WHEN product_id IS NULL THEN 1 ELSE 0 END) AS no_product,
                   SUM(amount_try) AS amount_try, SUM(missing_rate) AS missing_rate_items,
                   SUM(CASE WHEN COALESCE(missing_rate, 0) = 0 THEN amount_try END) AS tl,
                   COUNT(CASE WHEN COALESCE(missing_rate, 0) = 0 AND amount_try IS NOT NULL THEN 1 END) AS tn,
                   SUM(CASE WHEN COALESCE(missing_rate, 0) > 0 THEN 1 ELSE 0 END) AS ky
            FROM k""", params).fetchone()
        by_cur = [dict(r) for r in conn.execute(f"""{cte}
            SELECT currency, COUNT(*) AS item_count, SUM(amount_excl_tax) AS amount,
                   SUM(amount_try) AS amount_try, SUM(missing_rate) AS missing_rate_items,
                   AVG(price_deviation_pct) AS avg_deviation_pct, COUNT(price_deviation_pct) AS deviation_n
            FROM k GROUP BY currency ORDER BY currency""", params)]
        oz = tot     # tablo_ozet: aynı geçişte (n, tl, tn, ky) — TF.ozet_sorgusu ile aynı tanım
        if toplam_satir is None:
            toplam_satir = oz["n"]
        sayfa = tesis_svc.satir_etiketle(conn, kalem_ek_degerleri(conn, [dict(r) for r in rows], company_id))
    finally:
        conn.close()
    t = dict(tot)
    return satinalmaci_ayikla({        # Tur 53-P5: ad anahtarı kapalı → `buyer` alanı hiç yok
        "tablo_ozet": TF.ozet_satirdan(oz, toplam_satir, "kalemler"),
        "total": t["n"],
        "paging": {"limit": limit, "offset": offset},
        "data": [r | son_alim_alanlari(harita, r["item_id"]) for r in sayfa],
        "totals": {"item_count": t["n"], "amount_try": t["amount_try"], "missing_rate_items": t["missing_rate_items"],
                   "by_currency": by_cur},
        "basis": {
            "price_avg_rule": M.FIYAT_ORT_KURALI,
            # 18G ek: seçim modunda ortalama yıl/firma süzgecini almaz (kalem_sorgusu → secimde_suzgecsiz)
            "price_avg_scope": (("seçim modu: firma yetkisindeki tüm veri — yıl/firma süzgeci uygulanmaz (seçim süzgeçten "
                                 "bağımsız); seçim, alan süzgeci (?f=)/tedarikçi/ürün/para birimi/arama/sapma süzgeçleri "
                                 "ortalamayı değiştirmez") if aktif_secim() is not None else
                                ("yıl + firma süzgeci (firma yetkisi dahil); alan süzgeci (?f=)/tedarikçi/ürün/para "
                                 "birimi/arama/sapma süzgeçleri ortalamayı değiştirmez")),
            "deviation": "(birim fiyat − ortalama) / ortalama × 100",
            "deviation_null": {"total": t["n"] - t["with_dev"], "no_unit_price": t["no_price"] or 0,
                               "no_product": t["no_product"] or 0,
                               "under_min_items": t["n"] - t["with_dev"] - (t["no_price"] or 0) - (t["no_product"] or 0)},
            "kur_kurali": M.KUR_KURALI,
            "totals_rule": "para birimi başına ayrı (amount = sipariş para biriminde); amount_try kur çevrimli TL",
            "sort": f"{sort_by or 'sapma_mutlak'} {yon_sql.lower()} (boş değer sonda)",
            "son_alim": {"kural": SON_ALIM_KURALI, "notr_pct": SAPMA_NOTR_PCT, "sayac": sayac,
                         "siralama": "son_alim = son alım tarihi · degisim = son alıma göre % (karşılaştırılamayan sonda)"},
        },
    })


def talep_nolari(kalemler) -> list:
    """Sipariş kalemlerindeki talep no'ları — tekil, sıralı, boş/boşluk hariç (T12C)."""
    return sorted({str(k["req_no"]).strip() for k in kalemler
                   if k["req_no"] is not None and str(k["req_no"]).strip()})


def talep_kimlikleri(conn, order_id: int, company_id) -> list:
    """Tur 36-B: kalemlerdeki talep no -> talep kaydı kimliği (talep çekmecesi). Bağ saklı anahtar + aynı firma (süreç
    sekmesinin bağlı talepleriyle AYNI kural). Talep kaydı görünmeyen (yok / sütun kuralı) no listeye girmez: arayüz o
    numarayı bağlantısız yazar.
    Tur 36-B2 (DENETIM-36B #2): `kalem_nolari` = bu talebe bağlanan kalemlerin HAM talep no'ları (talep_nolari ile aynı
    biçim: kırpılmış). Bağ numara anahtarıyla kurulur (baştaki sıfır vb. — kimlik.numara_anahtari); arayüz eşlemeyi
    ham metinle yeniden YAPMAZ, bu listeden okur ('00777' kalemi '777' talebine bağlanır)."""
    talepler: dict = {}
    for r in conn.execute("""
        SELECT req.req_no, req.id, TRIM(oi.req_no) AS ham FROM order_items oi
        JOIN requisitions req ON req.req_key = oi.req_key AND req.company_id = ?
        WHERE oi.order_id = ? ORDER BY req.req_no, req.id""", (company_id, order_id)).fetchall():
        t = talepler.setdefault(r["id"], {"talep_no": r["req_no"], "id": r["id"], "kalem_nolari": []})
        if r["ham"] and r["ham"] not in t["kalem_nolari"]:
            t["kalem_nolari"].append(r["ham"])
    for t in talepler.values():
        t["kalem_nolari"].sort()
    return list(talepler.values())


# Tur 36-B2 (DENETIM-36B #1 + Ş2): talep → sipariş GÜNÜ — talep çekmecesi ve sipariş Özet'i (olağan) TEK yardımcıdan.
# Bitiş = siparişin DÖNEM tarihi (database.DONEM_TARIHI_IFADE / sanal `donem_tarihi` sütunu: sipariş tarihi, yoksa onay
# tarihi); hangisinden hesaplandığı `gun_tarihi` ile söylenir. Ortak süre kuralı (filters.lead_ok, 0–365): aralık dışı
# hesaba girmez; negatif = TUTARSIZ TARİH (filters.lead_negatif) — ayrı işaretlenir, ekranda "−N gün" asla.
GUN_TARIHI_ADI = {"siparis_tarihi": "sipariş tarihi", "onay_tarihi": "onay tarihi (sipariş tarihi yok)"}
TALEP_SIPARIS_GUN_KURALI = ("talepten siparişe gün = siparişin dönem tarihi (sipariş tarihi, yoksa onay tarihi) − talep "
                            "tarihi; geçerli 0–365 gün, yer tutucu tarih girmez; tarih yoksa veri yok (0 sayılmaz); "
                            "negatif = tutarsız tarih (hesaba girmez, ayrı sayılır)")


def talep_siparis_gunu(talep_tarihi, siparis_tarihi, donem_tarihi) -> dict:
    """{'gun', 'gun_tarihi', 'tutarsiz_tarih'} — `donem_tarihi` = satırın sanal donem_tarihi sütunu (kural orada)."""
    from app.services.analytics.icgoru import _gercek_tarih, _gun
    t, b = _gercek_tarih(talep_tarihi), _gercek_tarih(donem_tarihi)
    d = _gun(t, b) if t and b else None
    if d is None:
        return {"gun": None, "gun_tarihi": None, "tutarsiz_tarih": False}
    dolu = siparis_tarihi is not None and str(siparis_tarihi).strip() != ""
    return {"gun": d if lead_ok(d) else None, "gun_tarihi": "siparis_tarihi" if dolu else "onay_tarihi",
            "tutarsiz_tarih": lead_negatif(d)}


OLAGAN_EN_AZ = 3      # olağan süre medyanı en az bu kadar geçmiş siparişten (azsa hesaplanmaz)
OLAGAN_KURALI = ("Olağan = bu tedarikçinin aynı kategorideki (siparişte geçen kategorilerden biri) diğer siparişlerinin "
                 f"talep → sipariş süre medyanı; en az {OLAGAN_EN_AZ} sipariş yoksa tedarikçinin tüm diğer siparişleri; o da "
                 "yoksa hesaplanmaz. Süre = sipariş tarihi (yoksa onay tarihi) − talep tarihi, geçerli 0–365 gün, yer "
                 "tutucu tarih girmez, negatif = tutarsız tarih (hesaba girmez). Bu siparişin süresi olağanın Ayarlar'daki "
                 "katını (surec_olagan_esik_kat) aşarsa dikkat.")


def talep_siparis_olagan(conn, o: dict, order_id: int) -> dict:
    """Tur 36-B (Mesaj 25 K8): sipariş Özet zaman çizelgesi — talep → sipariş süresi + olağan (aynı tedarikçi/kategori
    medyanı) + eşik katı AYARDAN. Görünür veri (gölge görünümler) üzerinden."""
    from app.services.analytics.icgoru import _medyan
    esik = M.ayar(conn, "surec_olagan_esik_kat")
    kendi_gun = talep_siparis_gunu(o.get("request_date"), o.get("order_date"), o.get("donem_tarihi"))
    gun = kendi_gun["gun"]
    kapsam, kume, kume_tarihi = None, [], []
    if o.get("supplier_id"):
        rows = conn.execute(f"""
            SELECT po.id, {talep_tarihi_sql('po')} AS t, po.order_date AS s, po.donem_tarihi AS dt,
                   (SELECT GROUP_CONCAT(DISTINCT p.category_id) FROM order_items oi JOIN products p ON p.id = oi.product_id
                    WHERE oi.order_id = po.id) AS kat
            FROM purchase_orders po WHERE po.supplier_id = ? AND po.id != ?""", (o["supplier_id"], order_id)).fetchall()
        kendi = {str(r[0]) for r in conn.execute(
            "SELECT DISTINCT p.category_id FROM order_items oi JOIN products p ON p.id = oi.product_id "
            "WHERE oi.order_id = ? AND p.category_id IS NOT NULL", (order_id,)).fetchall()}

        tum = [(r, talep_siparis_gunu(r["t"], r["s"], r["dt"])) for r in rows]
        tk = [g for r, g in tum if g["gun"] is not None and kendi & set((r["kat"] or "").split(","))]
        td = [g for _r, g in tum if g["gun"] is not None]
        if len(tk) >= OLAGAN_EN_AZ:
            kapsam, kume_tarihi = "tedarikci_kategori", tk
        elif len(td) >= OLAGAN_EN_AZ:
            kapsam, kume_tarihi = "tedarikci", td
        kume = [g["gun"] for g in kume_tarihi]
    med = _medyan(kume)
    med = None if med is None else round(float(med), 1)
    ton = "dikkat" if gun is not None and med is not None and gun > med * esik else "notr"
    return {"gun": gun, "gun_tarihi": kendi_gun["gun_tarihi"], "tutarsiz_tarih": kendi_gun["tutarsiz_tarih"],
            "medyan": med, "kayit": len(kume), "kapsam": kapsam, "esik_kat": esik,
            # olağan kümesindeki sürelerin kaçı sipariş, kaçı onay tarihinden (Ş2 — basis)
            "kume_tarihi": {k: sum(1 for g in kume_tarihi if g["gun_tarihi"] == k) for k in GUN_TARIHI_ADI},
            "settings_key": "surec_olagan_esik_kat", "ton": ton, "kural": OLAGAN_KURALI}


def _alan(i, k):
    """Satırda sütun yoksa (eski çağıranın dar sorgusu) None — sqlite3.Row ve dict ikisi de."""
    try:
        return i[k]
    except (KeyError, IndexError):
        return None


def kalem_kur_alanlari(o, i) -> dict:
    """Tur 29-B: kalemin KENDİ para birimi ve kuru (metrikler.kalem_pb_sql / kalem_kur_sql'in Python eşi: kalem para
    birimi boşsa siparişinki) + `yerel` (TL mi — metrikler.PARA_BIRIMI_ESANLAMLARI tek kaynak). İstemci TL'yi kendi
    sabit listesiyle sınamaz; bu alanı okur."""
    kendi = i["currency"] is not None
    pb = i["currency"] if kendi else o.get("currency")
    kur = i["exchange_rate"] if kendi else o.get("exchange_rate")
    # Tur 47 G: fatura birim fiyatı/tutarı hangi para biriminde — 'tl' fiyat sınıfında TL yazılmış (icgoru.fatura_para_birimi
    # ile aynı kural, M.fatura_fiyat_sinifi); istemci etiketi bunu okur
    # Tur 48-L: fatura PB dökümden (invoice_currency) ve KDV dahil (invoice_vat_included) varsa sınıf onları kullanır
    fk = {"invoice_unit_price": i["invoice_unit_price"], "unit_price": i["unit_price"], "cur": pb, "kur": kur,
          "invoice_currency": _alan(i, "invoice_currency"), "invoice_vat_included": _alan(i, "invoice_vat_included"),
          # Tur 48-T: gerçek KDV oranı kaynakları (dökümdeki oran · KDV dahil/hariç tutar · extra.kdv tutarı)
          "invoice_vat_rate": _alan(i, "invoice_vat_rate"), "amount_excl_tax": _alan(i, "amount_excl_tax"),
          "amount_incl_tax": _alan(i, "amount_incl_tax"), "extra": _alan(i, "extra"),
          # Tur 89: satır toplamı (sipariş miktarı / gelen) + fark bandı K (sorgu M.FATURA_BANDI_SQL'i seçer; yoksa varsayılan)
          "quantity": _alan(i, "quantity"), "received_qty": _alan(i, "received_qty"),
          "fatura_bant": _alan(i, "fatura_bant"),
          # Tur 90-B: fatura günü kuru + kur toleransı (sorgu M.fatura_gunu_kuru_sql / M.FATURA_KUR_TOL_SQL'i seçer)
          "fatura_kuru": _alan(i, "fatura_kuru"), "fatura_kur_tol": _alan(i, "fatura_kur_tol"),
          "fatura_kuru_siparis": _alan(i, "fatura_kuru_siparis")}
    sinif = M.fatura_fiyat_sinifi(fk)
    oran = M.fatura_kdv_orani(fk)
    kdv_d = M.fatura_kdv_durumu(fk)
    # Tur 47 I: fatura tutarı = fatura br × gelen (M.fatura_tutari tek kural; Canias invoice_amount vermiyor) —
    # fatura br'nin para biriminde (fatura_para_birimi). Tur 89: birim/tutar uyumsuz ('supheli') kalemde None (veri yok —
    # br × gelen sahte tutar üretir); istemci "veri yok" + uyumsuz nedeni gösterir
    tutar = M.fatura_tutari({"invoice_unit_price": i["invoice_unit_price"], "received_qty": i["received_qty"],
                             "invoice_status": i["invoice_status"]}, sinif)
    return {"kalem_para_birimi": pb, "kalem_kur": kur, "yerel": M.yerel_mi(pb),
            "fatura_para_birimi": M.fatura_para_birimi(fk, sinif), "fatura_fiyat_sinifi": sinif,
            "fatura_tutari": tutar, "fatura_uyumsuz_nedeni": M.fatura_uyumsuz_nedeni(fk, sinif),     # Tur 89
            # Tur 48-L: PB kaynağı (dökümden / tahmin) + KDV (1/0/None, düşülen oran %, ekran metni)
            "fatura_pb_dokumden": M.fatura_pb_modu(fk) is not None, "fatura_kdv_dahil": fk["invoice_vat_included"],
            "fatura_kdv_orani": oran, "fatura_kdv_metni": M.kdv_metni(fk, oran, kdv_d), "fatura_kdv_durumu": kdv_d,
            "fatura_kdv_ipucu": (M.kdv_aday_ipucu(fk["invoice_unit_price"], M._fatura_ref(fk), kdv_d,
                                                  M.fatura_kdv_kaynagi(fk)[0])
                                 if sinif in M.FATURA_KDV_SINIFLARI else None),
            "fatura_br_net": (round(M.fatura_br_net(fk, oran), 6) if oran is not None else None),
            # Tur 90-B: karşılaştırmada kullanılan fatura günü kuru ('tl' sınıfında; yoksa None) · kur farkı TL (fiyat
            # farkına girmez) · kur notu (kullanılan kur ve kaynağı ya da "kur farkı olabilir" nedeni)
            "fatura_gunu_kuru": M.fatura_gunu_kuru(fk) if sinif == "tl" else None,
            "kur_farki_try": (round(x, 2) if (x := M.kur_farki_tl(fk, sinif)) is not None else None),
            "fatura_kur_notu": M.kur_farki_metni(fk, sinif),
            "fatura_kur_toleransi_ici": M.kur_toleransi_ici(fk, sinif)}


@router.get("/{order_id}")
def get_order(order_id: int):
    conn = get_db()
    # Tur 45-A: satınalmacı Ekip ekranıyla AYNI kuraldan (ekip.hesap.BUYER_SQL: dolu `buyer` > eski `extra.satinalmaci`);
    # yerel içe aktarma — hesap.py bu modülü içe aktarır (döngü)
    from app.services.ekip.hesap import BUYER_SQL
    # T17K: talep tarihi / talep eden liste ile AYNI kuraldan (app.filters.talep_*_sql: dosya değeri > talep dökümü).
    # Yetki gölge görünümden gelir: sütun kuralı talepleri gizliyorsa türetme NULL → yalnız dosya değeri görünür.
    order = conn.execute(
        f"""
        SELECT po.*, c.code AS company_code, c.name AS company_name,
               s.name AS supplier_name, s.vkn AS supplier_vkn, s.supplier_code,
               {talep_tarihi_sql('po')} AS t17k_talep_tarihi, {talep_eden_sql('po')} AS t17k_talep_eden,
               {BUYER_SQL} AS t45a_buyer
        FROM purchase_orders po
        LEFT JOIN companies c ON c.id = po.company_id
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        WHERE po.id = ?
        """,
        (order_id,),
    ).fetchone()

    if not order:
        from fastapi import HTTPException
        raise HTTPException(404, "Sipariş bulunamadı")

    items = conn.execute(
        """
        SELECT oi.*, p.name AS product_name, p.code AS product_code,
               pc.name AS category_name, """ + M.FATURA_BANDI_SQL + """ AS fatura_bant,
               """ + M.fatura_gunu_kuru_sql("po", "oi") + """ AS fatura_kuru, """ + M.FATURA_KUR_TOL_SQL + """ AS fatura_kur_tol,
               """ + M.fatura_gunu_kuru_adet_sql("po", "oi") + """ AS fatura_kuru_siparis
        FROM order_items oi
        JOIN purchase_orders po ON po.id = oi.order_id
        LEFT JOIN products p ON p.id = oi.product_id
        LEFT JOIN product_categories pc ON pc.id = p.category_id
        WHERE oi.order_id = ?
        ORDER BY oi.id
        """,
        (order_id,),
    ).fetchall()
    # Yaş/gecikme göstergeleri "bugün"e değil VERİ TARİHİNE göre (Risk ve sipariş süzgeciyle aynı kural).
    ref = M.ref_date_firma(conn, order["company_id"])
    esik = M.ayar(conn, "analiz_gecikme_esik_gun")
    harita = I.onceki_alim_haritasi(conn)
    talepler = talep_kimlikleri(conn, order_id, order["company_id"])
    from app.services.analytics import nakliye as N
    nakliye = N.siparis_nakliyesi(conn, order_id)        # veri girişi (Mesaj 29 §2.3): ayrı nakliye, "dahil" denmez
    kismi = tesis_kismi_kimlikler(conn, "siparis", [order_id])
    conn.close()

    # T12C: başlıktaki `internal_req_no` içe aktarmada son satırın değeridir (çok talepli siparişte tek değer); kalemlerin
    # TÜM talep no'ları ayrıca döner (tekil, sıralı, boş hariç) — bağ sayımları değişmez
    o = dict(order)
    o["request_date"], o["requestor"] = o.pop("t17k_talep_tarihi"), o.pop("t17k_talep_eden")
    o["buyer"] = o.pop("t45a_buyer")
    if satinalmaci_gizli():                # Tur 53-P5: ad anahtarı kapalı → alan hiç yok (gölge görünüm zaten NULL)
        o.pop("buyer", None)
    if kismi:                              # Tur 77: yetki dışında kalemi var; yalnız bit, adet ve tutar yok
        o["kismi"] = True
    # Tur 36-B: sütun kuralı talepleri gizliyorsa boş liste "bağlı talep yok" demez: None + kapsam_disi (Tur 5 F Ş2)
    kd_talep = kapsam_disi_durumu("talep")
    return {"order": o | {"talep_nolari": talep_nolari(items), "talepler": None if kd_talep else talepler,
                          "yerel": M.yerel_mi(o["currency"])},
            "items": [dict(i) | son_alim_alanlari(harita, i["id"]) | kalem_kur_alanlari(o, i) for i in items],
            "son_alim_ozeti": son_alim_ozeti(harita, items),
            "nakliye": nakliye,
            "basis": {"reference_date": ref, "reference_rule": M.REF_KURALI, "threshold_days": esik,
                      "settings_key": "analiz_gecikme_esik_gun",
                      "son_alim": {"kural": SON_ALIM_KURALI, "notr_pct": SAPMA_NOTR_PCT}}} | (
        {"kapsam_disi": {"talepler": kd_talep}} if kd_talep else {})


@router.get("/{order_id}/process")
def get_order_process(order_id: int):
    """Sipariş süreç zinciri: Talep → Onay → Teslim → Fatura."""
    conn = get_db()
    # Tur 18E6: talep tarihi / talep eden liste ve çekmeceyle (T17J/T17K) AYNI kuraldan (app.filters.talep_*_sql:
    # dosya değeri > talep dökümü). Yetki gölge görünümden: sütun kuralı talepleri gizliyorsa türetme NULL.
    order = conn.execute(f"""
        SELECT po.*, c.code AS company_code, s.name AS supplier_name,
               {talep_tarihi_sql('po')} AS t18e6_talep_tarihi, {talep_eden_sql('po')} AS t18e6_talep_eden
        FROM purchase_orders po
        LEFT JOIN companies c ON c.id = po.company_id
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        WHERE po.id = ?
    """, (order_id,)).fetchone()
    if not order:
        from fastapi import HTTPException
        raise HTTPException(404, "Sipariş bulunamadı")
    o = dict(order)
    o["request_date"], o["requestor"] = o.pop("t18e6_talep_tarihi"), o.pop("t18e6_talep_eden")

    # Bağlı talepler (order_items.req_key → requisitions.req_key, T15A saklı anahtar; firma koşulu korunur) — Tur 13:
    # talebin KALEMLERİ listelenir (requisition_items);
    # kalemi olmayan eski başlık (göç öncesi doğrudan yazılmış) başlığın ürün alanlarıyla tek satır görünür
    linked_reqs = conn.execute("""
        SELECT DISTINCT req.id AS req_id, req.req_no, req.requestor, req.request_date, req.req_type, req.dept,
               ri.line_no,
               CASE WHEN ri.id IS NULL THEN hp.name ELSE COALESCE(p.name, ri.product_name) END AS product_name,
               CASE WHEN ri.id IS NULL THEN req.quantity ELSE ri.quantity END AS quantity,
               CASE WHEN ri.id IS NULL THEN req.unit ELSE ri.unit END AS unit
        FROM order_items oi
        JOIN requisitions req ON req.req_key = oi.req_key AND req.company_id = ?
        LEFT JOIN requisition_items ri ON ri.requisition_id = req.id
        LEFT JOIN products p ON p.id = ri.product_id
        LEFT JOIN products hp ON hp.id = req.product_id
        WHERE oi.order_id = ?
        ORDER BY req.req_no, ri.line_no
    """, (o["company_id"], order_id)).fetchall()

    # Aynı teklif No'lu diğer siparişler (teklif karşılaştırması)
    # T16B: teklif bağı tüm siparişlerde (eski "yalnız SA" koşulu kalktı).
    rfq_orders = []
    if o.get("rfq_key"):
        rfq_orders = conn.execute(f"""
            SELECT po2.id, po2.order_no, po2.approval_date, po2.donem_tarihi,
                   s2.name AS supplier_name, po2.currency,
                   SUM({M.spend_sql("oi2.amount_excl_tax", "po2")}) AS total_spend,
                   SUM(oi2.amount_excl_tax) AS total_amount_original,
                   SUM(CASE WHEN oi2.id IS NOT NULL AND {M.rate_missing_sql("po2", "oi2")} THEN 1 ELSE 0 END)
                       AS missing_rate_items,
                   GROUP_CONCAT(DISTINCT oi2.delivery_status) AS del_status
            FROM purchase_orders po2
            LEFT JOIN suppliers s2 ON s2.id = po2.supplier_id
            LEFT JOIN order_items oi2 ON oi2.order_id = po2.id
            WHERE po2.rfq_key = ? AND po2.company_id = ?
            GROUP BY po2.id
            ORDER BY po2.donem_tarihi DESC
        """, (o["rfq_key"], o["company_id"])).fetchall()

    # Quotes tablosundan gerçek teklifler — karar 2026-10-04: "Karşılaştırmayı göster" pop-up'ıyla AYNI küme
    # (tek yardımcı teklif_karsilastirma.siparis_teklif_kumesi: firma + kalemin dahili no'su / teklif no + ürün).
    # Aynı talepteki diğer ürünlerin teklifleri ayrı alanda (diger_quotes) — kaybolmaz, ana listeye karışmaz.
    # Fiyatı 0/boş teklif fiyat değildir: price None ("fiyat yok"), ürün grubunun sonunda.
    from app.services.analytics.teklif_karsilastirma import fiyat_var, siparis_teklif_kumesi
    _ALAN = ("id", "rfq_no", "internal_req_no", "price", "quantity", "unit", "currency", "quote_date", "notes",
             "supplier_id", "product_id", "supplier_name", "product_name", "kalem_id")

    def _teklif_satiri(q):
        d = {k: q.get(k) for k in _ALAN}
        d["price"] = q["price"] if fiyat_var(q) else None
        return d
    _kume = siparis_teklif_kumesi(conn, o)
    actual_quotes = [_teklif_satiri(q) for q in _kume["ana"]]
    diger_quotes = [_teklif_satiri(q) for q in _kume["diger"]]

    # Kalem bazlı süreç tarihleri (product_id + unit_price dahil)
    # Tur 47 A: süre başlangıcı = termin başlangıcı (onay, yoksa sipariş tarihi) — karne ortalamalarıyla aynı kural
    items_timeline = conn.execute(f"""
        SELECT oi.id, oi.product_id, p.name AS product_name, oi.quantity, oi.unit,
               oi.unit_price, oi.amount_excl_tax, oi.delivery_status, oi.invoice_status,
               oi.stock_entry_date, oi.invoice_date, oi.waybill_no, oi.req_no,
               CAST(julianday(oi.stock_entry_date) - julianday({M.termin_baslangic_sql()}) AS INTEGER) AS days_to_stock,
               CAST(julianday(oi.invoice_date) - julianday({M.termin_baslangic_sql()}) AS INTEGER) AS days_to_invoice
        FROM order_items oi
        JOIN purchase_orders po ON po.id = oi.order_id
        LEFT JOIN products p ON p.id = oi.product_id
        WHERE oi.order_id = ?
    """, (order_id,)).fetchall()

    o["talep_nolari"] = talep_nolari(items_timeline)   # T12C: başlıktaki tek değer yerine kalemlerin tümü

    # Aynı tedarikçiden önceki siparişler
    supplier_history = []
    supplier_history_total = 0
    if o.get("supplier_id"):
        supplier_history = conn.execute(f"""
            SELECT po2.id, po2.order_no, po2.approval_date, po2.donem_tarihi, po2.currency,
                   SUM({M.spend_sql("oi2.amount_excl_tax", "po2")}) AS total_spend,
                   SUM(oi2.amount_excl_tax) AS total_amount_original,
                   SUM(CASE WHEN oi2.id IS NOT NULL AND {M.rate_missing_sql("po2", "oi2")} THEN 1 ELSE 0 END)
                       AS missing_rate_items,
                   COUNT(oi2.id) AS item_count
            FROM purchase_orders po2
            LEFT JOIN order_items oi2 ON oi2.order_id = po2.id
            WHERE po2.supplier_id = ? AND po2.id != ? AND po2.donem_tarihi IS NOT NULL
            GROUP BY po2.id
            ORDER BY po2.donem_tarihi DESC, po2.id DESC
            LIMIT 5
        """, (o["supplier_id"], order_id)).fetchall()
        # Tur 35-D: sessiz kesme yok — 5 satırın yanında aynı koşuldaki GERÇEK toplam ("5 / N")
        supplier_history_total = conn.execute(
            "SELECT COUNT(*) FROM purchase_orders WHERE supplier_id = ? AND id != ? AND donem_tarihi IS NOT NULL",
            (o["supplier_id"], order_id)).fetchone()[0]

    # Karne + Akıllı Analiz için benchmark (sadece pozitif farklar — ters tarih girişlerini dışla).
    # T17J: genel ortalamalar (tüm siparişler) sipariş başına değişmez → içgörü önbelleğinde (veri sürümü + yetki
    # anahtarlı, 17D); talep dökümü türetmesi (talep_bag_join) her çekmece açılışında yeniden koşmaz.
    from app.services.analytics.karne import TALEP_TJ, surec_ortalamalari_sql
    sq = surec_ortalamalari_sql()

    def _genel():
        bm = conn.execute(f"""
        SELECT
            {lead_avg_sql(M.talep_siparis_gun_sql(talep_tarihi_sql(tj="tj")))} AS avg_req_to_order_days,
            {lead_avg_sql(lead_days_sql())} AS avg_delivery_days,
            {lead_avg_sql(lead_days_sql(end="oi.invoice_date"))} AS avg_invoice_days,
            {otif_sql()} AS global_otif
        FROM purchase_orders po
        LEFT JOIN order_items oi ON oi.order_id = po.id {talep_bag_join()}
        """).fetchone()
        gb = conn.execute(f"""
            SELECT COUNT(DISTINCT po.id) AS order_count, COUNT(oi.id) AS item_count, {sq}
            FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id {TALEP_TJ}
        """).fetchone()
        return [dict(bm) if bm else {}, dict(gb)]
    benchmarks, glob_bm = I.onbellekli("siparis_genel_ortalama", (), _genel)

    # SİPARİŞ DÜZEYİ KARNE (Tur 4 M1b): bu siparişin süreç süreleri + OTIF/fatura oranı; aynı tedarikçinin
    # ortalamaları ve genel ortalama AYNI SQL metninden (karne.surec_ortalamalari_sql)
    order_sc = dict(conn.execute(f"""
        SELECT COUNT(oi.id) AS item_count, {surec_ortalamalari_sql(tj=None)}
        FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id WHERE po.id = ?
    """, (order_id,)).fetchone())
    sup_bm = None
    if o.get("supplier_id"):
        sup_bm = dict(conn.execute(f"""
            SELECT COUNT(DISTINCT po.id) AS order_count, COUNT(oi.id) AS item_count, {sq}
            FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id {TALEP_TJ} WHERE po.supplier_id = ?
        """, (o["supplier_id"],)).fetchone())

    def _fark(k):
        x, y = order_sc.get(k), (sup_bm or {}).get(k)
        return round(x - y, 2) if x is not None and y is not None else None
    order_scorecard = {
        "order": order_sc, "supplier": sup_bm, "global": glob_bm,
        "vs_supplier": {k: _fark(k) for k in ("avg_req_to_order_days", "avg_delivery_days",
                                              "avg_invoice_days", "otif_pct", "invoice_pct")},
    }

    # Fiyat ortalaması: ürün + PARA BİRİMİ + ölçü birimi (metrikler.fiyat_ortalamalari) — TL ve EUR fiyatı
    # aynı ortalamaya girmez. Kapsam: görünür tüm veri (firma yetkisi). Sapma ≥2 kalemlik ortalamadan.
    product_ids = list({r["product_id"] for r in items_timeline if r["product_id"]})
    ort = M.fiyat_ortalamalari(conn, product_ids=product_ids) if product_ids else {}
    cur = M.para_birimi(o.get("currency"))
    item_price_avgs, items_out = {}, []
    harita = I.onceki_alim_haritasi(conn)
    es = M.birim_eslemesi(conn)             # Tur 42: TEK birim kuralı (fiyat_ortalamalari birim_sql ile aynı anahtar)
    for r in items_timeline:
        d = dict(r) | son_alim_alanlari(harita, r["id"])
        k = ort.get((d["product_id"], cur, M.birim(d["unit"], es)))
        d["price_avg"] = M.fiyat_yuvarla(k["avg"]) if k else None
        d["price_avg_n"] = k["n"] if k else 0
        d["price_deviation_pct"] = M.sapma_pct(d["unit_price"], k)
        items_out.append(d)
        if k and str(d["product_id"]) not in item_price_avgs:
            item_price_avgs[str(d["product_id"])] = {"avg": M.fiyat_yuvarla(k["avg"]), "min": M.fiyat_yuvarla(k["min"]),
                                                     "n": k["n"], "currency": cur, "unit": M.birim(d["unit"], es)}

    surec = I.siparis_sureci(conn, order_id)      # M6 zaman çizelgesi (firma medyanı: icgoru döngü yardımcıları)
    olagan = talep_siparis_olagan(conn, o, order_id)
    conn.close()
    # Sütun kuralı talep/teklifi gizliyorsa boş liste "bağlı kayıt yok" demez: None + kapsam_disi (Tur 5 F son tur Ş2)
    kd = {alan: d for alan, tur in (("linked_requisitions", "talep"), ("actual_quotes", "teklif"))
          if (d := kapsam_disi_durumu(tur)) is not None}
    return {
        "order": satinalmaci_ayikla(o),         # Tur 53-P5: ad anahtarı kapalı → `buyer` hiç yok
        "linked_requisitions": None if "linked_requisitions" in kd else [dict(r) for r in linked_reqs],
        "rfq_comparison": [dict(r) for r in rfq_orders],
        "actual_quotes": None if "actual_quotes" in kd else actual_quotes,
        "diger_quotes": None if "actual_quotes" in kd else diger_quotes,
        "items_timeline": items_out,
        "supplier_history": [dict(r) for r in supplier_history],
        "supplier_history_total": supplier_history_total,
        "benchmarks": dict(benchmarks) if benchmarks else {},
        "order_scorecard": order_scorecard,
        "item_price_avgs": item_price_avgs,
        "surec": surec,
        "talep_siparis_olagan": olagan,
        "basis": {
            "kur_kurali": M.KUR_KURALI,
            "total_spend": "rfq_comparison/supplier_history total_spend kur çevrimli TL; "
                           "total_amount_original = sipariş para biriminde ham toplam",
            "item_price_avgs": M.FIYAT_ORT_KURALI + f"; para birimi = bu siparişinki ({cur}); kapsam: görünür tüm veri",
            "order_scorecard": ("süreç süreleri ortak süre kuralı (0..365 gün); OTIF/fatura oranı durumu bilinen kalemden; "
                                f"delivery_tutarsiz_tarih = {TUTARSIZ_TARIH_KURALI}"),
            "son_alim": SON_ALIM_KURALI,
        },
    } | ({"kapsam_disi": kd} if kd else {})


@router.get("/{order_id}/tedarikci-gecmisi")
def get_tedarikci_gecmisi(order_id: int, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=200)):
    """Tur 36-B (Mesaj 25 K4): sipariş çekmecesi › Tedarikçi geçmişi — aynı tedarikçinin DİĞER siparişleri, süreç
    ucunun `supplier_history` ilk 5'iyle AYNI koşul ve sıra (dönem tarihi, yeni önce), sayfalı + gerçek toplam.
    Görünmeyen sipariş var olmayanla aynı (404)."""
    conn = get_db()
    try:
        r = conn.execute("SELECT supplier_id FROM purchase_orders WHERE id = ?", (order_id,)).fetchone()
        if r is None:
            from fastapi import HTTPException
            raise HTTPException(404, "Sipariş bulunamadı")
        if r["supplier_id"] is None:
            return {"data": [], "total": 0, "offset": offset, "limit": limit}
        rows = conn.execute(f"""
            SELECT po2.id, po2.order_no, po2.approval_date, po2.donem_tarihi, po2.currency,
                   SUM({M.spend_sql("oi2.amount_excl_tax", "po2")}) AS total_spend,
                   SUM(oi2.amount_excl_tax) AS total_amount_original,
                   SUM(CASE WHEN oi2.id IS NOT NULL AND {M.rate_missing_sql("po2", "oi2")} THEN 1 ELSE 0 END)
                       AS missing_rate_items,
                   COUNT(oi2.id) AS item_count,
                   SUM(CASE WHEN oi2.id IS NOT NULL AND NOT {M.iptal_disi("oi2")} THEN 1 ELSE 0 END) AS iptal_kalem,
                   (SELECT p.name FROM order_items oi3 LEFT JOIN products p ON p.id = oi3.product_id
                    WHERE oi3.order_id = po2.id ORDER BY oi3.amount_excl_tax DESC, oi3.id LIMIT 1) AS ana_urun
            FROM purchase_orders po2
            LEFT JOIN order_items oi2 ON oi2.order_id = po2.id
            WHERE po2.supplier_id = ? AND po2.id != ? AND po2.donem_tarihi IS NOT NULL
            GROUP BY po2.id
            ORDER BY po2.donem_tarihi DESC, po2.id DESC
            LIMIT ? OFFSET ?
        """, (r["supplier_id"], order_id, limit, offset)).fetchall()
        total = conn.execute(
            "SELECT COUNT(*) FROM purchase_orders WHERE supplier_id = ? AND id != ? AND donem_tarihi IS NOT NULL",
            (r["supplier_id"], order_id)).fetchone()[0]
    finally:
        conn.close()
    return {"data": [dict(x) for x in rows], "total": total, "offset": offset, "limit": limit,
            "basis": {"total_spend": "kur çevrimli TL (kur yoksa boş, missing_rate_items sayılır; tamamı iptal "
                                     "siparişte boş, iptal_kalem = item_count)",
                      "ana_urun": "siparişin en yüksek tutarlı kaleminin ürünü"}}


@router.get("/{order_id}/teklif-karsilastirma")
def get_teklif_karsilastirma(order_id: int):
    """Tur 30-B (Mesaj 20): siparişin teklifleri kalem × tedarikçi matrisi — TL karşılığı Tur 91 kur kuralıyla (sipariş günü kuru, yoksa denetimden geçen teklif kuru),
    kur durumu metrikler.kur_durumu (T30A); en düşük / sıra / seçilene göre SUNUCUDA (arayüz yeniden hesaplamaz).
    Kural metni `basis.kural` (services/analytics/teklif_karsilastirma.KURAL). Firma yetkisi gölge görünümden:
    yetkisiz siparişin yanıtı var olmayanınkiyle aynı (404). Sütun kuralı teklifleri gizliyorsa kapsam_disi."""
    from app.services.analytics import teklif_karsilastirma as TK
    kd = kapsam_disi_durumu("teklif")
    conn = get_db()
    try:
        d = TK.karsilastirma(conn, order_id, I.onceki_alim_haritasi(conn)) if kd is None else None
        if kd is not None and conn.execute("SELECT 1 FROM purchase_orders WHERE id = ?", (order_id,)).fetchone():
            return {"kapsam_disi": {"teklif": kd}}
    finally:
        conn.close()
    if d is None:
        from fastapi import HTTPException
        raise HTTPException(404, "Sipariş bulunamadı")
    return d


class OnayKademesi(BaseModel):
    kademe: int
    kisi: Optional[str]
    zaman: Optional[str]
    durum: str                                   # onaylandi · bekliyor
    gun: Optional[float]
    neden: Optional[str]                         # süre yoksa: negatif · onceki_onaysiz · siparis_tarihi_yok
    bekleme_gun: Optional[int]                   # yalnız ilk bekleyen kademe: son onaydan (yoksa sipariş tarihinden) veri tarihine
    istisna: Optional[str]                       # en_uzun · uzun_bekleyen (turuncu tek anlam)


class OnayAkisi(BaseModel):
    durum: str                                   # var · bos · ayristirilamadi
    kademeler: List[OnayKademesi]
    ayristirilamadi: int
    ham_metin: Optional[str]                     # çözümlenemeyen parça varsa ham metin (sessiz atılmaz)
    en_uzun_kademe: Optional[int]
    toplam_gun: Optional[float]
    bekleyen: int
    uzun_bekleme_esik_gun: int
    veri_tarihi: Optional[str]
    tanim: str


ONAY_AKISI_TANIMI = (
    "Kademeler siparişin Onay Bilgileri metninden. Kademe süresi: bu kademenin onay zamanı − önceki kademenin onay "
    "zamanı; 1. kademede − sipariş tarihi (sipariş tarihi yoksa 1. kademe süresi veri yok; onay tarihi başlangıç "
    "sayılmaz). Boş ad ya da yer tutucu tarih (01.01.2100 / 1990 öncesi) onay sayılmaz: kademe bekliyor. Bekleme: ilk bekleyen kademe için son onaydan (yoksa sipariş tarihinden) "
    "veri tarihine gün. En uzun kademe: en az iki ölçülen kademe varken süresi en büyük olan. Uzun bekleme sınırı "
    "Ekip ayarındadır. Toplam: tüm kademeler onaylı ve süreleri ölçülebilirse.")


@router.get("/{order_id}/onay-akisi", response_model=OnayAkisi)
def get_onay_akisi(order_id: int):
    """Tur 31-D: siparişin onay zinciri kademe kademe (Süreç sekmesi). Çözümleme TEK yerde
    (app/services/ekip/onay_zinciri); süre/istisna burada, arayüz hesaplamaz. Kişi izninden bağımsız (karar:
    sipariş ekranında onaycı adı görünür); firma yetkisi gölge görünümden — yetkisiz sipariş var olmayanla aynı (404)."""
    from datetime import date
    from app.services.ekip import ayar as EA
    from app.services.ekip.onay_zinciri import kademe_sureleri, zinciri_coz
    conn = get_db()
    try:
        r = conn.execute("SELECT company_id, order_date, approval_info FROM purchase_orders WHERE id = ?",
                         (order_id,)).fetchone()
        if r is not None:
            esik = int(EA.oku(conn)["yavas_gun"])
            ref = M.ref_date_firma(conn, r["company_id"])
    finally:
        conn.close()
    if r is None:
        from fastapi import HTTPException
        raise HTTPException(404, "Sipariş bulunamadı")
    metin = r["approval_info"]
    cz = zinciri_coz(metin)
    adimlar = cz["adimlar"]
    sure = {s["kademe"]: s for s in kademe_sureleri(adimlar, r["order_date"])}   # başlangıç YALNIZ sipariş tarihi (KAPI kuralı 31-D)
    olculen = [s for s in sure.values() if s["gun"] is not None]
    en_uzun = max(olculen, key=lambda s: (s["gun"], -s["kademe"]))["kademe"] if len(olculen) >= 2 else None
    bekleyen = [a for a in adimlar if not a["onaylandi"]]
    ilk_bek, bekleme = (bekleyen[0]["kademe"] if bekleyen else None), None
    if ilk_bek is not None and ref:
        onc = [a["zaman"] for a in adimlar if a["onaylandi"] and a["kademe"] < ilk_bek]
        bas = max(onc).date() if onc else (date.fromisoformat(r["order_date"][:10]) if r["order_date"] else None)
        bekleme = (date.fromisoformat(ref[:10]) - bas).days if bas is not None else None
        if bekleme is not None and bekleme < 0:                      # son onay veri tarihinden sonra: yaş yazılmaz
            bekleme = None
    kademeler = []
    for a in adimlar:
        s = sure.get(a["kademe"]) if a["onaylandi"] else None
        bg = bekleme if a["kademe"] == ilk_bek and not a["onaylandi"] else None
        ist = ("en_uzun" if a["onaylandi"] and a["kademe"] == en_uzun
               else "uzun_bekleyen" if bg is not None and bg > esik else None)
        kademeler.append({"kademe": a["kademe"], "kisi": a["kisi"],
                          "zaman": a["zaman"].isoformat() if a["zaman"] else None,
                          "durum": "onaylandi" if a["onaylandi"] else "bekliyor",
                          "gun": s["gun"] if s else None, "neden": s["neden"] if s else None,
                          "bekleme_gun": bg, "istisna": ist})
    hepsi = bool(adimlar) and not bekleyen and all(sure[a["kademe"]]["gun"] is not None for a in adimlar)
    durum = "var" if adimlar else ("ayristirilamadi" if cz["ayristirilamadi"] else "bos")
    return {"durum": durum, "kademeler": kademeler, "ayristirilamadi": cz["ayristirilamadi"],
            "ham_metin": str(metin) if cz["ayristirilamadi"] else None, "en_uzun_kademe": en_uzun,
            "toplam_gun": round(sum(sure[a["kademe"]]["gun"] for a in adimlar), 4) if hepsi else None,
            "bekleyen": len(bekleyen), "uzun_bekleme_esik_gun": esik, "veri_tarihi": ref, "tanim": ONAY_AKISI_TANIMI}


def _csv_tutar(v) -> str:
    return "" if v is None else str(round(v, 2))


@router.get("/export/csv")
def export_orders_csv(
    company_id: Optional[int] = None,
    supplier_id: Optional[int] = None,
    order_type: Optional[str] = None,
    status: Optional[str] = None,
    year: Optional[int] = None,
    search: Optional[str] = Query(None, max_length=ARAMA_AZAMI),  # Tur 33-B: /api/ara ile aynı sınır (aşan 422)
    sort_by: Optional[str] = None,
    sort_dir: Optional[str] = None,
):
    """Siparişleri CSV formatında indir — liste ucuyla AYNI filtre (orders_where) ve sıralama;
    metin hücreleri Excel dışa aktarmanın formül enjeksiyonu kalkanından geçer."""
    # export.py bu modülü içe aktarır; döngüsel içe aktarmayı önlemek için burada yüklenir
    from app.routers.export import safe_text

    conn = get_db()
    where_sql, params = orders_where(company_id, supplier_id, order_type, status, year, search, secim=aktif_secim())
    rows = conn.execute(
        orders_query(where_sql, orders_order_by(sort_by, sort_dir), " LIMIT 10000"), params
    ).fetchall()
    conn.close()

    lines = ["Sipariş No,Onay Tarihi,Talep Tarihi,Sipariş Tipi,Firma,Tedarikçi,Tutar (KDV Hariç),Tutar (KDV Dahil),Para Birimi,Ödeme Koşulu,Teslim Durumu,Fatura Durumu,Talepçi"]
    for r in rows:
        def q(v): return f'"{(safe_text(v) or "").replace(chr(34), chr(39))}"'
        lines.append(",".join([
            q(r["order_no"]), q(r["approval_date"]), q(r["request_date"]),
            q(r["order_type"]), q(r["company_code"]), q(r["supplier_name"]),
            # Tur 17: tutar yüklenmemişse hücre BOŞ (0 değil — pano yalan söylemez)
            _csv_tutar(r["total_excl_tax"]), _csv_tutar(r["total_incl_tax"]),
            q(r["currency"]), q(r["payment_terms"]),
            q(r["delivery_statuses"]), q(r["invoice_statuses"]), q(r["requestor"]),
        ]))

    content = "﻿" + "\n".join(lines)  # BOM for Excel Turkish char support
    return StreamingResponse(
        io.BytesIO(content.encode("utf-8")),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="siparisler.csv"'},
    )


@router.get("/stats/overview")
def orders_overview(year: Optional[int] = None, company_id: Optional[int] = None):
    """Genel bakış — tutarlar KUR ÇEVRİMLİ (TL; ortak kural metrikler.spend_sql). Kursuz döviz kalem tutara
    girmez, `basis.missing_rate_items` ile sayılır. Tur 35-B: `company_id` ortak süzgeçten (po_filter; firma yetkisi
    ayrıca her zaman uygulanır) — eskiden yok sayılıyordu."""
    conn = get_db()
    flt, params = po_filter(year, company_id, kalem="oi")   # Tur 37-G: Özet ile aynı küme (yalnız eşleşen kalem)
    ex = M.spend_sql()
    stats = conn.execute(f"""
        SELECT
            {M.siparis_sayisi_sql()}        AS order_count,       -- Tur 17 H2: iptal dışı (Özet ile aynı)
            COUNT(DISTINCT po.supplier_id)  AS supplier_count,
            -- Tur 17: KDV dahil sütunu yüklenmemişse "veri yok" (null), 0 DEĞİL — harcama_toplam_sql
            {M.harcama_toplam_sql()}        AS total_excl_tax,
            {M.harcama_toplam_sql("oi.amount_incl_tax")} AS total_incl_tax,
            AVG({cevirme_gun_sql()}) AS avg_lead_time_days,  -- T24A: CEVIRME_KURALI
            SUM(CASE WHEN oi.delivery_status='OK' THEN {ex} END)   AS delivered_amount,
            SUM(CASE WHEN oi.invoice_status='OK'  THEN {ex} END)   AS invoiced_amount,
            SUM(CASE WHEN oi.id IS NOT NULL AND {M.rate_missing_sql()} THEN 1 ELSE 0 END) AS missing_rate_items
        FROM purchase_orders po
        LEFT JOIN order_items oi ON oi.order_id = po.id
        WHERE 1=1 {flt}
    """, params).fetchone()
    conn.close()
    d = dict(stats)
    d["basis"] = {"kur_kurali": M.KUR_KURALI, "missing_rate_items": d.pop("missing_rate_items"),
                  "amounts": "TL, kur çevrimli", "period": {"year": year, "company_id": company_id}}
    return d
