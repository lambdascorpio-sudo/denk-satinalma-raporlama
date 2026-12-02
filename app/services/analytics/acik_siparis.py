"""Tur 47-F — Açık sipariş takibi (Mesaj 36): dört kuyruk.

1 Gelmesi gereken · 2 Gecikmiş açık · 3 Fatura sapmaları · 4 Yanlış bağlanma şüphesi.

TEK TANIMLAR metriklerden okunur (SOZLESME "EK — Tur 47 E/F"): açık kalem `M.ACIK_KALEM`, kalan miktar
`M.kalan_miktar_sql`, gecikmiş açık `M.termin_gecmis_sql`, miktar sınıfı `M.miktar_sapma_sql`, faturasız teslim
`M.FATURASIZ_TESLIM`, fiyatsız faturalı `M.FIYATSIZ_FATURALI`, termin başlangıcı / onay yok `M.onay_yok_sql`, yaklaşan
pencere `ayar("termin_yaklasan_gun")`, tolerans `M.miktar_toleransi` / `M.tolerans_metni`. Fatura fiyat sınıfı
`M.fatura_fiyat_sinifi_sql`, fiyat farkı tutarı `M.fiyat_farki_sql` (Ajan E — tek tanım; Tur 47-H).
VERİ YOKKEN 0 YOK (Tur 47-H, kırmızı çizgi 1): gereken sütun kapsamda hiç yüklenmemişse kuyruk 3 alt sekmesi 'veri-yok',
kural 'kapali' (+ neden, "şu sütunu yükle") döner — icgoru._birim_fiyat_ozeti veri_yok kalıbı ve kural b ile aynı.
Kapsam: `po_filter` (yıl + firma + firma yetkisi + alan süzgeci `?f=` — "Benim verilerim" dahil) ve veri tarihi
`M.ref_date_firma` — Risk › Gecikmiş açık kalem ile AYNI kapsam ve AYNI tarih. Bu modül yeni tanım üretmez; yalnız
yukarıdaki tanımları birleştirir. Takip notu / tedarikçiyle iletişim YOK (karar 2026-10-09).
"""
import json
import re
from collections import defaultdict
from typing import Dict, List, Optional, Sequence, Tuple

from app import filters as _filtre
from app.filters import po_filter
from app.services import tablo_filtre as TF
from app.services.analytics import icgoru as I
from app.services.analytics import metrikler as M

KUYRUKLAR = ("gelecek", "gecikmis", "fatura", "baglanti")
FATURA_ALT = ("fiyat", "miktar", "faturasiz", "fiyatsiz")
# Tur 48-U (karar: "açık siparişler ileriye dönük gelmiyor"): kuyruk 1 alt sekmeleri. Yaklaşan = eski kural (veri tarihinden
# itibaren Ayarlar'daki N gün) · Tümü = termin ≥ veri tarihi, sınırsız · Termin yok = açık ama termini boş / geçerli tarih
# değil. Açık kalem kümesi = gecikmiş ∪ Tümü ∪ Termin yok — AYRIK ve TAM (termin < veri tarihi · ≥ · NULL; test).
GELECEK_ALT = ("yaklasan", "tumu", "termin_yok")
GELECEK_VARSAYILAN = "yaklasan"
KURALLAR = ("a", "b", "c", "d", "e", "f")
SAYFA_ILK, SAYFA_EN_COK = 50, 500
PARMAK_IZI_PAY = 0.005          # kural d: aday açık kalemin sipariş br'sine ±%0,5 (Mesaj 36)
YAPISAL_PAY = 0.5               # kural c: tipin tarihli faturalı kalemlerinin ÇOĞUNDA tetikleniyorsa yapısal

KURAL_ADI = {"a": "Aynı fatura no", "b": "Aynı irsaliye no", "c": "Fatura tarihi önce", "d": "Fiyat parmak izi",
             "e": "Gelmeden faturalı", "f": "Birim/tutar uyumsuz"}
KURAL_TANIMI = {
    "a": "aynı fatura no (saklı fatura anahtarı) iki ya da daha çok tedarikçinin kalemine bağlı · iptal hariç",
    "b": "aynı irsaliye no iki ya da daha çok tedarikçinin kalemine bağlı · irsaliye no veride yoksa kural KAPALI",
    "c": "fatura tarihi sipariş tarihinden önce · evrak tipi kırılımlı; tipin tarihli faturalı kalemlerinin çoğunda "
         "tetikleniyorsa yapısal (tek satır, peşin fatura olabilir) · stok girişinden önce kesilen fatura kural değildir",
    "d": "fatura br fiyatı kendi kaleminin sipariş br fiyatından eşik (Ayarlar: fatura_birim_fiyat_esik_pct) dışı, ama "
         "aynı tedarikçinin başka AÇIK kaleminin sipariş br fiyatına ±%0,5 içinde ve aynı para biriminde",
    "e": "gelen miktar 0 ama fatura birim fiyatı var (faturalı) · iptal hariç",
    "f": "birim/tutar uyumsuz: fatura br ÷ sipariş br (TL faturada ÷ kur) güvenilir bandın dışında (Ayarlar: "
         "fatura_fark_bandi, varsayılan 0,5–2 kat) ya da faturaya satır toplamı yazılmış (sipariş miktarı > 1, fatura br ≈ "
         "sipariş br × miktar / × gelen / KDV hariç satır tutarı, ±%0,5) — fiyat farkı değil, karşılaştırılamaz; TL "
         "toplamına ve fiyat farkı sayısına girmez, fatura tutarı yok, ayrı sayılır · iptal hariç",
}
KAPALI_B = ("irsaliye no veride yok — kural kapalı. Sipariş dökümüne 'İrsaliye No' sütunu eklenip yeniden içeri "
            "aktarılınca açılır.")
# Tur 47-H: kuyruk 3 alt sekmesi / kural → gereken sütunlar (şema adı, içe aktarma etiketi). Kapsamda bu sütunların
# HİÇBİRİ dolu değilse sayı verilmez (0 değil): alt sekme 'veri-yok', kural 'kapali' + neden.
SUTUN_ETIKETI = {"invoice_unit_price": "Fatura Birim Fiyatı", "invoice_status": "Fatura Durumu", "received_qty": "Gelen Miktar",
                 "invoice_key": "Fatura No", "invoice_date": "Fatura Tarihi"}
ALT_GEREKEN = {"fiyat": ("invoice_unit_price",), "miktar": ("invoice_unit_price", "received_qty"),
               "faturasiz": ("invoice_status",), "fiyatsiz": ("invoice_status", "invoice_unit_price")}
KURAL_GEREKEN = {"a": ("invoice_key",), "c": ("invoice_date",), "d": ("invoice_unit_price",),
                 "e": ("invoice_unit_price", "received_qty"), "f": ("invoice_unit_price",)}
VERI_YOK = "veri yok — bu kapsamda kalem yok"
KILIT_NEDENI = {"ref": "veri yok", "termin": "termin yok"}

FROM = """FROM order_items oi
    JOIN purchase_orders po ON po.id = oi.order_id
    LEFT JOIN suppliers s ON s.id = po.supplier_id
    LEFT JOIN products p ON p.id = oi.product_id"""

KUR = M.spend_sql("1.0")                # TL çarpanı (TL 1; geçerli kur; yoksa NULL) — Risk ile aynı (icgoru `kur`)
KUR_HAM = M.kalem_kur_sql("po", "oi")
TERMIN = "date(substr(oi.promised_date, 1, 10))"
# Açık kısmın tutarı (kalem para biriminde) — icgoru.acik_kisim_tutari'nın SQL eşi (Risk TL'si ile birebir). Kalan miktar
# TEK tanımdan (M.kalan_miktar_sql); icgoru gibi miktar/gelen/fiyat boşsa NULL (0 uydurulmaz) — koruma bu yüzden burada.
ACIK_KISIM = ("(CASE WHEN oi.delivery_status = 'Kısmen' THEN (CASE WHEN oi.quantity IS NOT NULL AND oi.received_qty IS "
              f"NOT NULL AND oi.unit_price IS NOT NULL THEN {M.kalan_miktar_sql('oi')} * oi.unit_price END) "
              "ELSE oi.amount_excl_tax END)")
# Teslim alınan kısmın tutarı — icgoru.teslim_tutari'nın SQL eşi
TESLIM_TUTARI = ("(CASE WHEN oi.received_qty IS NOT NULL AND oi.unit_price IS NOT NULL THEN oi.received_qty * oi.unit_price "
                 "WHEN oi.delivery_status IN ('OK', 'Fazla') THEN oi.amount_excl_tax END)")
# Tur 48-S (KAPI): durumu "Kısmen" olup gelen miktarı BOŞ kalem bir kısmı gelmiş demektir — "hiç gelmedi" sayılmaz
# (teslim_durumu "kısmen (miktar yok)" ile aynı; gelen 0 yazılıysa veri var: hiç gelmedi)
GELMEDI = "(COALESCE(oi.received_qty, 0) <= 0 AND NOT (COALESCE(oi.delivery_status, '') = 'Kısmen' AND oi.received_qty IS NULL))"

# Tur 48-J → 48-L: fatura para birimi — dökümde 'Fatura PB' sütunu doluysa DÖKÜMDEN (gerçek), boşsa kalem çekmecesiyle AYNI
# tahmin (M.fatura_pb_sql: fiyat sınıfı 'tl' → TL, değilse kalemin para birimi; fatura fiyatı yoksa boş). Hangisi olduğu
# `fatura_pb_dokumden` (1/0) ile satırda taşınır — ipucu "dökümden" / "tahmin". KDV: dökümdeki 0/1 + düşülen oran.
FATURA_PB = M.fatura_pb_sql("po", "oi")
FATURA_PB_KURALI = M.TANIM_FATURA_PB
KDV_KURALI = M.TANIM_FATURA_KDV

KALEM_SUTUNLARI = f"""oi.id AS item_id, oi.order_id, po.order_no, po.order_type, po.company_id, po.supplier_id,
    s.name AS supplier_name, s.supplier_code, s.vkn AS supplier_vkn, oi.product_id, p.name AS product_name,
    p.code AS product_code, oi.quantity, oi.received_qty, NULLIF(UPPER(TRIM(COALESCE(oi.unit, ''))), '') AS unit,
    oi.unit_price, oi.invoice_unit_price, {M.para_birimi_sql()} AS pb, oi.promised_date, oi.stock_entry_date,
    oi.invoice_date, oi.invoice_no, oi.waybill_no, oi.delivery_status, oi.invoice_status, po.buyer, po.order_date, po.approval_date,
    {FATURA_PB} AS fatura_pb, {M.fatura_pb_dokumden_sql()} AS fatura_pb_dokumden,
    oi.invoice_vat_included AS kdv_dahil, {M.fatura_kdv_orani_sql()} AS kdv_orani,
    {M.fatura_kdv_durumu_sql()} AS kdv_durumu"""


# ─── ortak ───────────────────────────────────────────────────────────────────────────────────────────────────
def _yuvarla(v):
    return None if v is None else round(v, 2)


def kapsam(conn, year, company_id) -> dict:
    flt, fp = po_filter(year, company_id, kalem="oi")
    return {"flt": flt, "fp": list(fp), "ref": M.ref_date_firma(conn, company_id),
            "gun": int(M.ayar(conn, "termin_yaklasan_gun")), "tol": M.miktar_toleransi(conn),
            "esik": float(M.ayar(conn, "fatura_birim_fiyat_esik_pct")) / 100.0}


def fiyat_sinifi_sql() -> str:
    """Fatura fiyat sınıfı ('ayni' · 'tl' · 'supheli' (birim/tutar uyumsuz) · 'normal' (fark bandı içi) · NULL) — TEK tanım
    metriklerde (Ajan E; Tur 89 bandı)."""
    return M.fatura_fiyat_sinifi_sql("po", "oi")


def veri_sayaclari(conn, k) -> dict:
    """Kapsamdaki kalem sayısı + gereken sütunların DOLU kalem sayısı (iptal dahil — sütunun yüklenip yüklenmediği)."""
    sut = list(SUTUN_ETIKETI)
    dolu = ", ".join(f"COUNT(NULLIF(TRIM(oi.{c}), ''))" for c in sut)
    r = conn.execute(f"SELECT COUNT(*), {dolu} {FROM} WHERE 1=1 {k['flt']}", k["fp"]).fetchone()
    return {"kalem": r[0] or 0, **{c: r[i + 1] or 0 for i, c in enumerate(sut)}}


def eksik_neden(v, gereken, ne) -> Optional[str]:
    """Gereken sütunlardan biri kapsamda HİÇ dolu değilse neden metni (sayı verilmez); hepsi varsa None."""
    if not v["kalem"]:
        return VERI_YOK
    eksik = [SUTUN_ETIKETI[c] for c in gereken if not v[c]]
    if not eksik:
        return None
    adlar = " ve ".join(f"'{x}'" for x in eksik)
    return f"{adlar} sütunu veride yok — {ne}. Sipariş dökümüne {adlar} eklenip yeniden içeri aktarılınca açılır."


def termin_kilidi(conn, k) -> Optional[str]:
    """Kuyruk 1/2 kilidi — özet VE liste aynı yerden okur: veri tarihi yok → 'veri yok' · kapsamda termini dolu (iptal
    dışı) kalem yok → 'termin yok' · ikisi de varsa None (hesaplanır)."""
    if k["ref"] is None:
        return KILIT_NEDENI["ref"]
    r = conn.execute(f"SELECT 1 {FROM} WHERE {TERMIN} IS NOT NULL AND {M.IPTAL_DISI} {k['flt']} LIMIT 1",
                     k["fp"]).fetchone()
    return None if r else KILIT_NEDENI["termin"]


def gelecek_alt(alt) -> str:
    """Kuyruk 1 alt sekmesi normalleştirme (bilinmeyen / boş → Yaklaşan: eski davranış)."""
    return alt if alt in GELECEK_ALT else GELECEK_VARSAYILAN


def _gelecek_kosul(k, alt=None) -> tuple:
    alt = gelecek_alt(alt)
    if alt == "tumu":
        return f"{M.ACIK_KALEM} AND {TERMIN} >= date(?)", [k["ref"]]
    if alt == "termin_yok":                     # ozet `termin_bos` sayacı ile AYNI ifade
        return f"{M.ACIK_KALEM} AND {TERMIN} IS NULL", []
    return (f"{M.ACIK_KALEM} AND {TERMIN} >= date(?) AND {TERMIN} <= date(?, '+{int(k['gun'])} days')",
            [k["ref"], k["ref"]])


def _tarih_kosul(k, kuyruk, alt=None) -> tuple:
    """Kuyruk 1 (alt sekmesiyle) / kuyruk 2 koşulu — özet, liste, dayanak, kırılım ve kimlik kümesi buradan okur."""
    return _gelecek_kosul(k, alt) if kuyruk == "gelecek" else _gecikmis_kosul(k)


def gelecek_kurali(k, alt) -> str:
    alt = gelecek_alt(alt)
    if alt == "tumu":
        return "termin veri tarihinde ya da sonrasında (pencere sınırı yok) · açık kalem"
    if alt == "termin_yok":
        return ("termini boş (ya da geçerli tarih değil) açık kalem · gecikme / yaklaşan hesabına girmez, burada ayrı "
                "listelenir")
    return f"termin veri tarihinden itibaren {k['gun']} gün içinde (Ayarlar: termin_yaklasan_gun) · açık kalem"


def _gecikmis_kosul(k) -> tuple:
    return M.termin_gecmis_sql("oi"), [k["ref"]]


def _fiyat_ifadeleri(k) -> tuple:
    """(koşul, fark TL, birim fark, karşılaştırılan sipariş br) — fiyat farkı alt sekmesi + plan şeridi.
    TEK tanım (Tur 47-H): sınıf `M.fatura_fiyat_sinifi_sql`, tutar `M.fiyat_farki_sql` (kalem para biriminde) × kalem kuru
    — icgoru._birim_fiyat_ozeti ile aynı küme: iptal değil · sınıf 'ayni'/'tl'/'normal' ('supheli' girmez, kural f) ·
    fatura br (‘tl’ sınıfında ÷ kur) sipariş br'den eşik dışı. Gelen miktar ŞART DEĞİL (E ile aynı): gelen 0 → fark 0,
    gelen boş → tutar yok (tutar_yok sayılır, toplama girmez)."""
    e = repr(float(k["esik"]))
    # Tur 48-L: tek ilişkili alt sorgu (M.fatura_ifadesi_sql) — fbr = NET (KDV'den arındırılmış) fatura br kalemin PB'sinde
    # ('tl' ÷ kur); 'kur_yok' sınıfı (fatura PB dökümden, çapraz kur yok) bu kümeye GİRMEZ (ayrı sayılır)
    # Tur 90-B (KAPI 2026-11-16): 'tl' + fatura günü kuru YOK (kalem kuruyla tolerans içi) fark 0 — kümeye girmez
    kosul = (f"{M.IPTAL_DISI} AND " + M.fatura_ifadesi_sql(
        f"((c IN ('ayni', 'normal') OR (c = 'tl' AND fk IS NOT NULL)) AND ABS(fbr - b) - b * {e} > 1e-9 * b)", "po", "oi"))
    fark_tl = f"({M.fiyat_farki_sql('oi', 'po')} * {KUR})"
    # Tur 48-T: KDV doğrulanamayan satırda karşılaştırılan br = ref (fatura PB'sinde) — ipucundaki aday sapmaları buna göre
    # Tur 90-B: TL faturada karşılaştırılan sipariş br = sipariş br × fatura günü kuru (yoksa kalem kuru); 'kur_farki'
    # (fatura günü kuru yok) satırında kalem kuruyla — gösterim, toplama girmez
    sbr = M.fatura_ifadesi_sql("(CASE WHEN c IN ('tl', 'kur_farki') THEN b * COALESCE(fk, kur) "
                               "WHEN c IN ('kdv_belirsiz', 'kdv_tutarsiz') THEN ref "
                               "ELSE b END)", "po", "oi")   # gösterim: TL faturada TL
    bf = M.fatura_ifadesi_sql("(fn - (CASE WHEN c IN ('tl', 'kur_farki') THEN b * COALESCE(fk, kur) ELSE b END))",
                              "po", "oi")   # net fatura br − sbr
    return kosul, fark_tl, bf, sbr


# Tur 48-T (DOGRULAMA-48L SARI-1): KDV dahil ama gerçek oran yok / tutarsız kalem — fiyat farkı listesinde GÖRÜNÜR satır
# (tutar boş, ipucunda aday sapmalar) ama sapma sayacına (özet `sayi`), TL toplamına ve plan şeridine GİRMEZ; ayrı sayılır.
# Tur 90-B: TL fatura, fatura günü kuru yok — "kur farkı olabilir": listede GÖRÜNÜR (tutar boş, satırda kur notu), sapma
# sayacına, TL toplamına ve plan şeridine GİRMEZ; ayrı sayılır (KDV doğrulanamaz ile aynı desen)
LISTEDE_AYRI = ("kdv_belirsiz", "kdv_tutarsiz", "kur_farki")
LISTEDE_AYRI_SQL = f"({M.IPTAL_DISI} AND {M.fatura_fiyat_sinifi_sql('po', 'oi')} IN {LISTEDE_AYRI!r})"


def fatura_ayri_sayaclar(conn, k) -> dict:
    """Fiyat farkına girmeyen, AYRI sayılan sınıflar (iptal dışı, kapsamda): fatura PB kur yok · KDV oranı yok · tutarsız ·
    Tur 89: birim/tutar uyumsuz (kural f ile AYNI küme) ve alt kümesi satır toplamı yazılmış · Tur 90-B: kur farkı olabilir
    (fatura günü kuru yok) ve fatura günü kuruyla ayrılan kur farkı (kalem sayısı + TL; fiyat farkına girmez)."""
    c = M.fatura_ifadesi_sql("(CASE WHEN c = 'supheli' AND st = 1 THEN 'supheli_st' ELSE c END)", "po", "oi")  # tek geçiş
    kf = M.kur_farki_tl_sql("oi", "po")
    r = conn.execute(f"""SELECT SUM(c = 'kur_yok'), SUM(c = 'kdv_belirsiz'), SUM(c = 'kdv_tutarsiz'),
            SUM(c IN ('supheli', 'supheli_st')), SUM(c = 'supheli_st'), SUM(c = 'kur_farki'), COUNT(kf), SUM(kf)
            FROM (SELECT {c} AS c, {kf} AS kf {FROM} WHERE {M.IPTAL_DISI} {k['flt']})""", k["fp"]).fetchone()
    return {"fatura_kur_yok": r[0] or 0, "kdv_belirsiz": r[1] or 0, "kdv_tutarsiz": r[2] or 0,
            "birim_tutar_uyumsuz": r[3] or 0, "satir_toplami": r[4] or 0,
            "fatura_kur_farki": r[5] or 0, "kur_farki_kalem": r[6] or 0, "kur_farki_try": _yuvarla(r[7])}


def _fatura_alt(k, alt) -> tuple:
    """Alt sekme → (koşul, params, tutar TL ifadesi, sıralama)."""
    if alt == "fiyat":
        kosul, fark_tl, _bf, _s = _fiyat_ifadeleri(k)
        return kosul, [], fark_tl
    if alt == "miktar":
        kosul = (f"{M.IPTAL_DISI} AND NOT {M.ACIK_KALEM} AND oi.invoice_unit_price > 0 AND oi.unit_price > 0 AND "
                 f"oi.quantity > 0 AND oi.received_qty IS NOT NULL AND "
                 f"{M.miktar_sapma_sql('oi', float(k['tol']))} IN ('fazla', 'eksik')")
        return kosul, [], f"((oi.received_qty - oi.quantity) * oi.unit_price * {KUR})"
    if alt == "faturasiz":
        return M.FATURASIZ_TESLIM, [], f"({TESLIM_TUTARI} * {KUR})"
    return M.FIYATSIZ_FATURALI, [], f"({TESLIM_TUTARI} * {KUR})"


def _say(conn, k, kosul, params, tutar=None, ek=""):
    t = f", SUM({tutar}), SUM(CASE WHEN ({tutar}) > 0 THEN {tutar} END), SUM(CASE WHEN ({tutar}) < 0 THEN {tutar} END)" \
        if tutar else ""
    r = conn.execute(f"SELECT COUNT(*), COUNT(DISTINCT po.supplier_id){t} {ek} {FROM} WHERE {kosul} {k['flt']}",
                     params + k["fp"]).fetchone()
    return r


# ─── özet (dört sayaç + açık tanım satırı) ──────────────────────────────────────────────────────────────────
def ozet(conn, year, company_id) -> dict:
    k = kapsam(conn, year, company_id)
    flt, fp, ref = k["flt"], k["fp"], k["ref"]
    a = conn.execute(f"""SELECT SUM(CASE WHEN {M.IPTAL_DISI} THEN 1 ELSE 0 END),
            SUM(CASE WHEN {M.ACIK_KALEM} THEN 1 ELSE 0 END),
            SUM(CASE WHEN {M.ACIK_KALEM} AND {GELMEDI} THEN 1 ELSE 0 END),
            SUM(CASE WHEN {M.ACIK_KALEM} AND NOT {GELMEDI} THEN 1 ELSE 0 END),
            SUM(CASE WHEN {M.ACIK_KALEM} AND {M.ONAY_YOK_SQL} THEN 1 ELSE 0 END),
            SUM(CASE WHEN {M.ACIK_KALEM} AND {TERMIN} IS NULL THEN 1 ELSE 0 END),
            SUM(CASE WHEN {M.kapali_sayilan_sql('oi')} THEN 1 ELSE 0 END)
            {FROM} WHERE 1=1 {flt}""", fp).fetchone()
    kilit = termin_kilidi(conn, k)
    kuyruk = {}

    def _tarih_sayaci(ad, alt=None):
        if kilit and not (ad == "gelecek" and alt == "termin_yok"):     # Termin yok termine/veri tarihine bağlı değil
            return {"durum": "kilitli", "sayi": None, "tutar_try": None, "tedarikci": None, "kur_yok": 0, "neden": kilit}
        kosul, p = _tarih_kosul(k, ad, alt)
        r = conn.execute(f"""SELECT COUNT(*), COUNT(DISTINCT po.supplier_id), SUM(({ACIK_KISIM}) * {KUR}),
                SUM(CASE WHEN ({ACIK_KISIM}) IS NOT NULL AND {KUR} IS NULL THEN 1 ELSE 0 END)
                {FROM} WHERE {kosul} {flt}""", p + fp).fetchone()
        return {"durum": "hesaplandi", "sayi": r[0], "tedarikci": r[1], "tutar_try": _yuvarla(r[2]), "kur_yok": r[3] or 0}

    # Tur 48-U: kuyruk 1 sayacı = varsayılan alt sekme (Yaklaşan — eski davranış); her alt sekmenin sayacı `alt`ta
    g_alt = {a: _tarih_sayaci("gelecek", a) for a in GELECEK_ALT}
    kuyruk["gelecek"] = {**g_alt[GELECEK_VARSAYILAN], "alt": g_alt, "varsayilan_alt": GELECEK_VARSAYILAN}
    kuyruk["gecikmis"] = _tarih_sayaci("gecikmis")
    v = veri_sayaclari(conn, k)
    alt = {}
    birlesik = []
    for ad in FATURA_ALT:
        neden = eksik_neden(v, ALT_GEREKEN[ad], "sapma hesaplanmaz")
        if neden:                                   # sütun yok → sayı YOK (0 değil)
            alt[ad] = {"durum": "veri-yok", "sayi": None, "tutar_try": None, "fazla_try": None, "eksik_try": None,
                       "neden": neden}
            continue
        kosul, p, tutar = _fatura_alt(k, ad)
        r = _say(conn, k, kosul, p, tutar)
        alt[ad] = {"durum": "hesaplandi", "sayi": r[0], "tutar_try": _yuvarla(r[2]), "fazla_try": _yuvarla(r[3]),
                   "eksik_try": _yuvarla(abs(r[4])) if r[4] is not None else None}
        if ad == "fiyat":       # Tur 48-L/48-T: kur yok · KDV oranı yok/tutarsız — kümeye girmez, AYRI sayılır
            alt[ad].update(fatura_ayri_sayaclar(conn, k))
        birlesik.append((kosul, p))
    if birlesik:
        birlik = " OR ".join(f"({c})" for c, _ in birlesik)
        n3 = conn.execute(f"SELECT COUNT(*) {FROM} WHERE ({birlik}) {flt}",
                          [x for _, p in birlesik for x in p] + fp).fetchone()[0]
        kuyruk["fatura"] = {"durum": "hesaplandi", "sayi": n3, "alt": alt,
                            "fazla_try": alt["fiyat"]["fazla_try"], "eksik_try": alt["fiyat"]["eksik_try"]}
    else:
        kuyruk["fatura"] = {"durum": "veri-yok", "sayi": None, "alt": alt, "fazla_try": None, "eksik_try": None,
                            "neden": alt["fiyat"]["neden"]}
    kurallar = baglanti_kurallari_onbellekli(conn, k)   # Tur 67-C: özet + kırılım aynı istekte aynı kapsamı iki kez hesaplıyordu (v = veri_sayaclari(conn, k), aynı)
    acik = [x for x in KURALLAR if kurallar[x]["durum"] == "hesaplandi"]
    kalemler = set().union(*(kurallar[x]["kalemler"] for x in acik)) if acik else set()
    kuyruk["baglanti"] = {"durum": "hesaplandi" if acik else "veri-yok",
                          "sayi": sum(kurallar[x]["sayi"] for x in acik) if acik else None,
                          "sayi_birimi": "kural isabeti",
                          "ayrik_kalem": len(kalemler) if acik else None,
                          "anahtar": (sum(kurallar[x]["sayi"] for x in acik if kurallar[x]["birim"] != "kalem")
                                      if acik else None),
                          "kurallar": {x: _kural_ozeti(kurallar[x]) for x in KURALLAR},
                          "acik_kural": len(acik), "kapali_kural": len(KURALLAR) - len(acik)}
    if not acik:
        kuyruk["baglanti"]["neden"] = kurallar["a"].get("neden")
    return {
        "reference_date": ref, "reference_rule": M.REF_KURALI,
        "tanim": M.TANIM_ACIK, "tolerans_metni": M.tolerans_metni(conn),
        "tolerans_pct": round(k["tol"] * 100, 4), "yaklasan_gun": k["gun"],
        "acik": {"toplam_kalem": a[0] or 0, "acik_kalem": a[1] or 0, "hic_gelmedi": a[2] or 0, "eksik": a[3] or 0,
                 "onay_yok": a[4] or 0, "onay_yok_uyari": M.onay_yok_metni(a[4] or 0), "termin_bos": a[5] or 0,
                 "durum_bos_tamam": a[6] or 0, "durum_bos_tamam_uyari": M.durum_bos_tamam_metni(a[6] or 0)},
        "kuyruklar": kuyruk,
        "fiyat_sinifi": True,
    }


def _kural_ozeti(v) -> dict:
    """Kural özeti (satırlar ve kalem kümesi yanıta girmez)."""
    return {kk: x for kk, x in v.items() if kk not in ("satirlar", "kalemler")}


# ─── liste (kuyruk 1–3: SQL sayfalı) ────────────────────────────────────────────────────────────────────────
def _liste_sql(k, kuyruk, alt, supplier_id, item_ids=None, kuyruk_tf=()) -> tuple:
    """(SELECT gövdesi — sütunlar + FROM + WHERE, params, sıralama düz, sıralama gruplu, grup özeti sütunları).
    Tur 47-M: `item_ids` = tablo filtresinden geçen kalem kimlikleri (None = filtre yok) — TÜM kümeye uygulanır.
    Tur 48-D: `kuyruk_tf` = kuyruk sütunu koşulları (Kalan, Kalan/Fark TL, Termine/Gecikme) — gövdenin KENDİ hesap
    sütunları üzerinde (ekranda görünen değer = süzülen değer), TÜM kümeye."""
    ek_w, ek_p = ("AND po.supplier_id = ?", [supplier_id]) if supplier_id is not None else ("", [])
    if item_ids is not None:
        ek_w += " AND oi.id IN (SELECT value FROM json_each(?))"
        ek_p = ek_p + [json.dumps(sorted(item_ids))]
    if kuyruk in ("gelecek", "gecikmis"):
        kosul, p = _tarih_kosul(k, kuyruk, alt)
        sec = (f"{KALEM_SUTUNLARI}, {M.kalan_miktar_sql('oi')} AS kalan, ({ACIK_KISIM}) AS kalan_tutar, "
               f"({ACIK_KISIM}) * {KUR} AS tutar_try, "
               f"CAST(julianday(?) - julianday({TERMIN}) AS INTEGER) AS gecikme_gun, "
               f"{M.onay_yok_sql('po')} AS onay_yok, {M.termin_onaydan_once_sql('po', 'oi')} AS termin_onaydan_once")
        govde, params = _tf_sar(f"SELECT {sec} {FROM} WHERE {kosul} {k['flt']} {ek_w}", [k["ref"]] + p + k["fp"] + ek_p,
                                kuyruk, alt, kuyruk_tf)
        if kuyruk == "gelecek":
            return govde, params, "promised_date, item_id", "grp_ilk, supplier_id, promised_date, item_id"
        sira = "(gecikme_gun * COALESCE(tutar_try, 0)) DESC, gecikme_gun DESC, item_id"
        return govde, params, sira, "grp_ilk DESC, supplier_id, " + sira
    kosul, p, tutar = _fatura_alt(k, alt)
    ek = ""
    if alt == "fiyat":
        _k, _t, bf, sbr = _fiyat_ifadeleri(k)
        kosul = f"(({kosul}) OR {LISTEDE_AYRI_SQL})"      # Tur 48-T / 90-B: KDV doğrulanamaz, kur farkı olabilir — listede (ayrı sayılır)
        ek = f", {bf} AS birim_fark, {sbr} AS karsilastirilan_br"
        ek += f", {M.fatura_ifadesi_sql('ko', 'po', 'oi')} AS kdv_kaynak_orani"
        ek += f", ({fiyat_sinifi_sql()}) AS fiyat_sinifi"
        ek += f", {KUR_HAM} AS kur"            # Tur 48-R: kalem kuru (fatura sapması hazır raporunun Kur sütunu)
        # Tur 90-B: karşılaştırmada kullanılan fatura günü kuru ('tl') + kur farkı TL (fiyat farkına girmez)
        ek += f", {M.fatura_gunu_kuru_ifadesi_sql('po', 'oi')} AS fatura_kuru, {M.kur_farki_tl_sql('oi', 'po')} AS kur_farki_try"
        ek += f", {M.fatura_gunu_kuru_adet_sql('po', 'oi')} AS fatura_kuru_siparis"    # kaynak: aynı gün kaç sipariş
    elif alt == "miktar":
        ek = f", {M.miktar_sapma_sql('oi', float(k['tol']))} AS miktar_sinifi"
    govde, params = _tf_sar(f"SELECT {KALEM_SUTUNLARI}, {tutar} AS tutar_try{ek} {FROM} WHERE {kosul} {k['flt']} {ek_w}",
                            p + k["fp"] + ek_p, kuyruk, alt, kuyruk_tf)
    return govde, params, "ABS(COALESCE(tutar_try, 0)) DESC, item_id", "grp_ilk DESC, supplier_id, ABS(COALESCE(tutar_try, 0)) DESC, item_id"


def kur_notu(d) -> Optional[str]:
    """Tur 90-B: fiyat farkı satırının kur notu — 'kur_farki': kalem kuruyla oran ve "fiyat farkına girmez" · 'tl' + fatura
    günü kuru: kullanılan kur, kaynağı ve ayrılan kur farkı TL · diğer None."""
    sbr, bf = d.get("karsilastirilan_br"), d.get("birim_fark")
    if d.get("fiyat_sinifi") == "kur_farki":
        oran = (1 + bf / sbr) if sbr and bf is not None else None
        return f"{M.KUR_FARKI_ADI}: kalem kuruyla oran ×{M._kat_metni(oran)} — fiyat farkına girmez"
    fk = d.get("fatura_kuru")
    if d.get("fiyat_sinifi") != "tl" or fk is None:
        return None
    kf = d.get("kur_farki_try")
    m = M.fatura_gunu_kuru_kaynagi(fk, d.get("fatura_kuru_siparis"))
    return (m[0].upper() + m[1:] + f"; kalem kuru {M.kur_metni(d.get('kur'))}"
            + (f" · kur farkı {M.tr_sayi(kf, 2)} TL (fiyat farkına girmez)" if kf is not None else ""))


def _satir(r) -> dict:
    d = dict(r)
    if d.get("fiyat_sinifi") in M.FATURA_KDV_SINIFLARI:     # Tur 48-T: aday sapmalar (tahmin değil, hepsi yazılır)
        d["kdv_ipucu"] = M.kdv_aday_ipucu(d.get("invoice_unit_price"), d.get("karsilastirilan_br"), d.get("kdv_durumu"),
                                          d.get("kdv_kaynak_orani"))
    if "fiyat_sinifi" in d:                                  # Tur 90-B: kur notu (kullanılan kur ya da kur farkı olabilir)
        d["kur_notu"] = kur_notu(d)
    for x in ("tutar_try", "kalan_tutar", "birim_fark", "kur_farki_try"):
        if x in d:
            d[x] = _yuvarla(d[x])
    for x in ("onay_yok", "termin_onaydan_once"):
        if x in d:
            d[x] = bool(d[x])
    d.pop("grp_ilk", None)
    return d


def liste(conn, year, company_id, kuyruk: str, alt: Optional[str] = None, kural: Optional[str] = None,
          grupla: bool = False, supplier_id: Optional[int] = None, limit: int = SAYFA_ILK, offset: int = 0,
          item_ids=None, kuyruk_tf=()) -> dict:
    """Tur 47-M: `item_ids` (tablo filtresi, Mesaj 30 — kalemler kataloğu) liste, toplamlar, gruplar ve plan şeridine
    uygulanır; dört kuyruk sayacı (`ozet`) Süzgeç kapsamında kalır (Siparişler ile aynı: tf yalnız liste + Excel).
    `tablo_ozet.toplam_satir` = filtresiz kuyruk satırı."""
    k = kapsam(conn, year, company_id)
    if kuyruk == "baglanti":
        return _baglanti_listesi(conn, k, kural, grupla, supplier_id, limit, offset, item_ids, kuyruk_tf)
    if kuyruk == "fatura":
        alt = alt if alt in FATURA_ALT else "fiyat"
    elif kuyruk == "gelecek":
        alt = gelecek_alt(alt)
    taban = {"kuyruk": kuyruk, "alt": alt if kuyruk in ("fatura", "gelecek") else None, "reference_date": k["ref"],
             "grupla": grupla, "paging": {"limit": limit, "offset": offset}}
    kapali = _sql_kilidi(conn, k, kuyruk, alt)
    if kapali:
        return {**taban, "durum": kapali[0], "toplam": None, "neden": kapali[1], "satirlar": [], "gruplar": [],
                "dayanak": dayanak(conn, k, kuyruk, alt)}
    govde, params, sira, sira_g = _liste_sql(k, kuyruk, alt, supplier_id, item_ids, kuyruk_tf)
    grp = ("MIN(promised_date)" if kuyruk == "gelecek" else "MAX(gecikme_gun)" if kuyruk == "gecikmis"
           else "SUM(ABS(COALESCE(tutar_try, 0)))")
    fiyat_kuyrugu = kuyruk == "fatura" and alt == "fiyat"
    # Tur 68-B hız: fiyat kuyruğunda KDV sayaçları aynı alt sorgudan AYNI geçişte (eskiden ayrı sorgu = govde 2. kez)
    kdv_sut = (", SUM(fiyat_sinifi = 'kdv_belirsiz'), SUM(fiyat_sinifi = 'kdv_tutarsiz'), SUM(fiyat_sinifi = 'kur_farki')"
               if fiyat_kuyrugu else "")
    ozet_r = conn.execute(f"""SELECT COUNT(*), SUM(tutar_try), SUM(CASE WHEN tutar_try > 0 THEN tutar_try END),
            SUM(CASE WHEN tutar_try < 0 THEN tutar_try END), COUNT(DISTINCT supplier_id),
            SUM(CASE WHEN tutar_try IS NULL THEN 1 ELSE 0 END){kdv_sut} FROM ({govde})""", params).fetchone()
    pencere = f"{grp} OVER (PARTITION BY supplier_id)"
    rows = conn.execute(f"SELECT x.*, {pencere} AS grp_ilk FROM ({govde}) x ORDER BY {sira_g if grupla else sira} "
                        f"LIMIT ? OFFSET ?", params + [limit, offset]).fetchall()
    out = {**taban, "durum": "hesaplandi", "toplam": ozet_r[0], "tutar_try": _yuvarla(ozet_r[1]),
           "fazla_try": _yuvarla(ozet_r[2]), "eksik_try": _yuvarla(abs(ozet_r[3])) if ozet_r[3] is not None else None,
           "tedarikci": ozet_r[4], "tutar_yok": ozet_r[5] or 0,
           "satirlar": [_satir(r) for r in rows], "dayanak": dayanak(conn, k, kuyruk, alt)}
    out["paging"]["returned"] = len(rows)
    plan_govde = govde
    if fiyat_kuyrugu:
        # Tur 48-T: KDV doğrulanamayan satırlar listede ama sapma değil — ayrı sayaç; 'tutarı bilinmeyen'e karışmaz
        out["kdv_belirsiz"], out["kdv_tutarsiz"] = ozet_r[6] or 0, ozet_r[7] or 0
        out["fatura_kur_farki"] = ozet_r[8] or 0           # Tur 90-B: kur farkı olabilir — listede, toplamda yok
        out["tutar_yok"] -= out["kdv_belirsiz"] + out["kdv_tutarsiz"] + out["fatura_kur_farki"]
        plan_govde = f"SELECT * FROM ({govde}) WHERE COALESCE(fiyat_sinifi, '') NOT IN {LISTEDE_AYRI!r}"
    tum = ozet_r[0]
    if item_ids is not None or kuyruk_tf:
        g0, p0 = _liste_sql(k, kuyruk, alt, supplier_id)[:2]
        tum = conn.execute(f"SELECT COUNT(*) FROM ({g0})", p0).fetchone()[0]
    # Tur 90-B: n = toplama giren satır (tutarı bilinen) — KDV doğrulanamaz / kur farkı olabilir satırlarının tutarı boş
    out["tablo_ozet"] = tablo_ozeti(ozet_r[0], tum, ozet_r[0] - (ozet_r[5] or 0))
    if grupla:
        out["gruplar"] = gruplar(conn, govde, params, kuyruk)
    if kuyruk == "fatura" and alt == "fiyat":
        out["plan"] = plan_seridi(conn, plan_govde, params)
    return out


def _sql_kilidi(conn, k, kuyruk, alt) -> Optional[tuple]:
    """SQL kuyruklarının (1-3) kilidi — liste VE kalem kimlik kümesi (Tur 48-G) aynı yerden okur: (durum, neden) ya da
    None (hesaplanır). Kuyruk 1/2: özetle AYNI termin kilidi (Tur 47-H) · kuyruk 3: alt sekmenin gereken sütunu yok."""
    if kuyruk in ("gelecek", "gecikmis"):
        if kuyruk == "gelecek" and gelecek_alt(alt) == "termin_yok":
            return None                         # Tur 48-U: termini boş açık kalem termin / veri tarihi gerektirmez
        kilit = termin_kilidi(conn, k)
        if kilit:
            return "kilitli", kilit
    if kuyruk == "fatura":
        neden = eksik_neden(veri_sayaclari(conn, k), ALT_GEREKEN[alt], "sapma hesaplanmaz")
        if neden:
            return "veri-yok", neden
    return None


def gruplar(conn, govde, params, kuyruk) -> list:
    """Tedarikçi grup başlıkları (TÜM kümeden): kod · VKN · kalem · tutar TL · en erken termin / en eski gecikme."""
    sira = ("en_erken_termin, supplier_id" if kuyruk == "gelecek" else
            "en_eski_gecikme DESC, supplier_id" if kuyruk == "gecikmis" else "ABS(COALESCE(tutar_try, 0)) DESC, supplier_id")
    rs = conn.execute(f"""SELECT supplier_id, MAX(supplier_name) AS supplier_name, MAX(supplier_code) AS supplier_code,
            MAX(supplier_vkn) AS supplier_vkn, COUNT(*) AS kalem, SUM(tutar_try) AS tutar_try,
            MIN(promised_date) AS en_erken_termin, {'MAX(gecikme_gun)' if kuyruk == 'gecikmis' else 'NULL'} AS en_eski_gecikme
            FROM ({govde}) GROUP BY supplier_id ORDER BY {sira}""", params).fetchall()
    return [{**dict(r), "tutar_try": _yuvarla(r["tutar_try"])} for r in rs]


def plan_seridi(conn, govde, params) -> dict:
    """Kuyruk 3 · fiyat farkı planı: aylık (fatura tarihinin ayı) fazla / eksik TL + tedarikçi başına net (tüm küme)."""
    aylik = conn.execute(f"""SELECT COALESCE(substr(invoice_date, 1, 7), '') AS ay, COUNT(*) AS kalem,
            SUM(CASE WHEN tutar_try > 0 THEN tutar_try END) AS fazla, SUM(CASE WHEN tutar_try < 0 THEN -tutar_try END) AS eksik
            FROM ({govde}) GROUP BY ay ORDER BY ay""", params).fetchall()
    ted = conn.execute(f"""SELECT supplier_id, MAX(supplier_name) AS supplier_name, COUNT(*) AS kalem, SUM(tutar_try) AS net
            FROM ({govde}) GROUP BY supplier_id ORDER BY ABS(COALESCE(SUM(tutar_try), 0)) DESC, supplier_id""",
                       params).fetchall()
    return {"aylik": [{"ay": r["ay"] or None, "kalem": r["kalem"], "fazla_try": _yuvarla(r["fazla"]),
                       "eksik_try": _yuvarla(r["eksik"])} for r in aylik],
            "tedarikci": [{"supplier_id": r["supplier_id"], "supplier_name": r["supplier_name"], "kalem": r["kalem"],
                           "net_try": _yuvarla(r["net"])} for r in ted[:8]],
            "tedarikci_sayisi": len(ted), "net_try": _yuvarla(sum(r["net"] or 0 for r in ted)) if ted else None,
            "ay_kurali": "fatura tarihinin ayı · fatura tarihi boş kalem 'tarih yok'"}


# ─── dayanak ─────────────────────────────────────────────────────────────────────────────────────────────────
def dayanak(conn, k, kuyruk, alt=None) -> dict:
    d = {"tanim": M.TANIM_ACIK, "tolerans_metni": M.tolerans_metni(conn), "reference_date": k["ref"],
         "reference_rule": M.REF_KURALI}
    if kuyruk in ("gelecek", "gecikmis"):
        termin_yok = kuyruk == "gelecek" and gelecek_alt(alt) == "termin_yok"
        kosul, p = _tarih_kosul(k, kuyruk, alt) if (k["ref"] or termin_yok) else ("0", [])
        r = conn.execute(f"""SELECT {M.sure_sayaclari_sql(kosul)},
                SUM(CASE WHEN {M.ACIK_KALEM} AND {TERMIN} IS NULL THEN 1 ELSE 0 END),
                SUM(CASE WHEN ({kosul}) AND ({ACIK_KISIM}) IS NOT NULL AND {KUR} IS NULL THEN 1 ELSE 0 END),
                SUM(CASE WHEN {M.kapali_sayilan_sql('oi')} THEN 1 ELSE 0 END)
                {FROM} WHERE 1=1 {k['flt']}""", p + p + p + k["fp"]).fetchone()
        d.update(M.sure_dayanagi(r[0], r[1]))
        if not termin_yok:                      # Termin yok sekmesinde "termin boş N kalem hariç" yanlış olur — kümenin kendisi
            d["termin_bos"] = r[2] or 0
        d["kur_yok"] = r[3] or 0
        d["tutar_kurali"] = I.ACIK_KISIM_KURALI
        d["kural"] = gelecek_kurali(k, alt) if kuyruk == "gelecek" else I.GECIKMIS_KALEM_KURALI
        # Tur 80-B: kuralın kaç kalemi kapattığı dayanakta — ekrandaki Dayanak satırı `kural` metnini gösterir
        d["durum_bos_tamam_kalem"] = r[4] or 0
        d["durum_bos_tamam_uyari"] = M.durum_bos_tamam_metni(r[4] or 0)
        if d["durum_bos_tamam_uyari"]:
            d["kural"] = f"{d['kural']} · {d['durum_bos_tamam_uyari']}"
        d["yaklasan_gun"] = k["gun"]
        if kuyruk == "gelecek":
            d["alt"] = gelecek_alt(alt)
    elif kuyruk == "fatura":
        d["kural"] = {"fiyat": I.FATURA_BIRIM_KURALI, "miktar": M.tam_teslim_kurali(conn) + " · teslimi süren kalem hariç",
                      "faturasiz": M.TANIM_FATURASIZ, "fiyatsiz": M.TANIM_FIYATSIZ_FATURALI}[alt or "fiyat"]
        d["fatura_kurali"] = I.FATURA_FARKI_KURALI
        d["fiyat_sinifi"] = True
        d["esik_pct"] = round(k["esik"] * 100, 4)
        if (alt or "fiyat") == "fiyat":                 # Tur 48-T: ayrı sayılan sınıflar dayanakta (0 da yazılır — sayaç)
            d.update(fatura_ayri_sayaclar(conn, k))
    return d


# ─── Tur 48-R: kuyruk kırılımı (hazır rapor "Açık siparişler" konusu) ─────────────────────────────────────────
# Dört kuyruğun sayacı firma / satınalmacı / tedarikçi başına. YENİ TANIM YOK: koşullar ve tutarlar özetle (`ozet`) AYNI
# ifadelerden (_gelecek_kosul, _gecikmis_kosul, _fatura_alt, ACIK_KISIM × KUR, baglanti_kurallari) — kırılım satırlarının
# toplamı özetin sayacına eşittir (test). Kuyruk hesaplanamıyorsa (termin/sütun yok) o kuyruğun hücreleri None + neden
# (`durumlar`), 0 değil. Bağlanma: kalem bazlı kuralların (c–f) ayrık kalemi; a/b anahtar (fatura/irsaliye no) bazlıdır —
# kırılıma girmez, toplamda ayrıca sayılır.
KIRILIMLAR = {"firma": "Firma", "tesis": "Tesis", "tedarikci": "Tedarikçi", "satinalmaci": "Satınalmacı"}
VARSAYILAN_KIRILIM = "tedarikci"
GECIKME_BANTLARI = ((1, 7, "g_1_7", "1–7 gün"), (8, 30, "g_8_30", "8–30 gün"), (31, 90, "g_31_90", "31–90 gün"),
                    (91, None, "g_90_ustu", "90 gün üstü"))
GRUP_YOK = {"firma": "(firma yok)", "tesis": "Tesis atanmamış", "tedarikci": "(tedarikçi yok)", "satinalmaci": "(satınalmacı yok)"}
KIRILIM_ALANLARI = ("gecikmis_kalem", "gecikmis_try", "gelecek_kalem", "gelecek_try", "faturasiz_kalem", "faturasiz_try",
                    "fiyat_kalem", "fiyat_net_try", "baglanti_kalem", *(b[2] for b in GECIKME_BANTLARI),
                    "gelecek_tumu_kalem", "gelecek_tumu_try", "termin_yok_kalem", "termin_yok_try")
# Tur 48-U: kırılım sütunu → (kuyruk, alt sekme). `gelecek` = Yaklaşan (eski alan, değişmedi); `gelecek_tumu` = termin ≥ veri
# tarihi (sınırsız); `termin_yok` = termini boş açık kalem. gecikmis + gelecek_tumu + termin_yok = açık kalem (ayrık).
KIRILIM_TARIH = (("gecikmis", "gecikmis", None), ("gelecek", "gelecek", GELECEK_VARSAYILAN),
                 ("gelecek_tumu", "gelecek", "tumu"), ("termin_yok", "gelecek", "termin_yok"))
KIRILIM_KURALI = ("kuyruk koşulları Açık siparişler ekranıyla aynı: gecikmiş = termini veri tarihinden önce açık kalem; "
                  "yaklaşan = termini veri tarihinden itibaren Ayarlar'daki gün içinde; ileri (tümü) = termini veri tarihinde ya da "
                  "sonrasında, sınırsız; termin yok = termini boş açık kalem; fatura bekleyen = teslim alındı, "
                  "faturası gelmedi; fiyat farkı = fatura br fiyatı sipariş br fiyatından eşik dışı ('şüpheli' sınıf "
                  "girmez); bağlanma = kalem bazlı yanlış bağlanma kuralları (c–f) · tutar TL (kalem kuruyla; kur yoksa "
                  "tutara girmez)")
BAGLANTI_KIRILIM_NOTU = ("Yanlış bağlanma kırılımı kalem bazlı kuralların (c–f) ayrık kalemidir; aynı fatura no / aynı "
                         "irsaliye no kuralları (a, b) numara bazlıdır, kırılıma girmez — toplamda ayrı sayılır.")


def _kirilim_ifadesi(kirilim: str) -> Tuple[str, str]:
    """(grup anahtarı SQL, görünen ad SQL)."""
    if kirilim == "firma":
        return ("po.company_id", "(SELECT COALESCE(NULLIF(TRIM(cm.name), ''), cm.code) FROM companies cm "
                                 "WHERE cm.id = po.company_id)")
    if kirilim == "tesis":      # kimlikle gruplanır (iki firmada aynı kod ayrı satır); atanmamış kalem tek kova (GRUP_YOK)
        from app.services.tesis import tesis_etiket_sql
        return ("oi.tesis_id", f"(SELECT {tesis_etiket_sql()} FROM tesisler t JOIN companies c ON c.id = t.company_id "
                               "WHERE t.id = oi.tesis_id)")
    if kirilim == "tedarikci":
        return "po.supplier_id", "s.name"
    from app.services.ekip.hesap import BUYER_SQL        # satınalmacı: ham alan (Ekip kişi eşlemesi uygulanmaz)
    return BUYER_SQL, BUYER_SQL


def kirilim(conn, year, company_id, kirilim: str = VARSAYILAN_KIRILIM) -> dict:
    if kirilim not in KIRILIMLAR:
        raise ValueError("kirilim: " + ", ".join(KIRILIMLAR))
    k = kapsam(conn, year, company_id)
    anahtar, ad = _kirilim_ifadesi(kirilim)
    satirlar: Dict = {}
    toplam = {a: 0 for a in KIRILIM_ALANLARI}
    durumlar: Dict[str, Optional[str]] = {}
    gec_toplam = [0, 0, None]           # gecikme günü toplamı, kalem, en uzun

    def _satir(key, adi):
        if key not in satirlar:
            satirlar[key] = {"anahtar": key, "ad": adi if adi not in (None, "") else GRUP_YOK[kirilim],
                             **{a: None for a in KIRILIM_ALANLARI}, "ort_gecikme": None, "en_uzun_gecikme": None}
        return satirlar[key]

    def _grupla(sec, kosul, p_sec, p_kosul):
        return conn.execute(f"SELECT {anahtar} AS anahtar, MAX({ad}) AS ad, {sec} {FROM} WHERE {kosul} {k['flt']} "
                            f"GROUP BY 1", p_sec + p_kosul + k["fp"]).fetchall()

    kilit = termin_kilidi(conn, k)
    for kuyruk, kq, alt_q in KIRILIM_TARIH:
        durumlar[kuyruk] = None if alt_q == "termin_yok" else kilit
        if durumlar[kuyruk]:
            continue
        kosul, p = _tarih_kosul(k, kq, alt_q)
        gun = f"CAST(julianday(?) - julianday({TERMIN}) AS INTEGER)"
        bant = ""
        p_sec: list = []
        if kuyruk == "gecikmis":
            for alt_, ust, ad_, _m in GECIKME_BANTLARI:
                sinir = f"{gun} >= {alt_}" + (f" AND {gun} <= {ust}" if ust is not None else "")
                bant += f", SUM(CASE WHEN {sinir} THEN 1 ELSE 0 END) AS {ad_}"
                p_sec += [k["ref"]] * (2 if ust is not None else 1)
            bant += f", SUM({gun}) AS gun_toplam, MAX({gun}) AS en_uzun"
            p_sec += [k["ref"], k["ref"]]
        for r in _grupla(f"COUNT(*) AS n, SUM(({ACIK_KISIM}) * {KUR}) AS tl{bant}", kosul, p_sec, p):
            s = _satir(r["anahtar"], r["ad"])
            s[f"{kuyruk}_kalem"], s[f"{kuyruk}_try"] = r["n"], r["tl"]
            toplam[f"{kuyruk}_kalem"] += r["n"]
            toplam[f"{kuyruk}_try"] += r["tl"] or 0
            if kuyruk == "gecikmis":
                for b in GECIKME_BANTLARI:
                    s[b[2]] = r[b[2]] or 0
                    toplam[b[2]] += r[b[2]] or 0
                s["ort_gecikme"] = round(r["gun_toplam"] / r["n"], 1) if r["n"] else None
                s["en_uzun_gecikme"] = r["en_uzun"]
                gec_toplam[0] += r["gun_toplam"] or 0
                gec_toplam[1] += r["n"]
                gec_toplam[2] = r["en_uzun"] if gec_toplam[2] is None else max(gec_toplam[2], r["en_uzun"])
    v = veri_sayaclari(conn, k)
    for alt, kalem_a, tl_a in (("faturasiz", "faturasiz_kalem", "faturasiz_try"),
                               ("fiyat", "fiyat_kalem", "fiyat_net_try")):
        neden = eksik_neden(v, ALT_GEREKEN[alt], "sapma hesaplanmaz")
        durumlar[alt] = neden
        if neden:
            continue
        kosul, p, tutar = _fatura_alt(k, alt)
        for r in _grupla(f"COUNT(*) AS n, SUM({tutar}) AS tl", kosul, [], p):
            s = _satir(r["anahtar"], r["ad"])
            s[kalem_a], s[tl_a] = r["n"], r["tl"]
            toplam[kalem_a] += r["n"]
            toplam[tl_a] += r["tl"] or 0
    kurallar = baglanti_kurallari_onbellekli(conn, k)   # Tur 67-C: özet + kırılım aynı istekte aynı kapsamı iki kez hesaplıyordu (v = veri_sayaclari(conn, k), aynı)
    acik = [x for x in KURALLAR if kurallar[x]["durum"] == "hesaplandi"]
    durumlar["baglanti"] = None if acik else (kurallar["a"].get("neden") or VERI_YOK)
    anahtar_isabet = (sum(kurallar[x]["sayi"] for x in acik if kurallar[x]["birim"] != "kalem") if acik else None)
    if acik:
        ids = set().union(*(kurallar[x]["kalemler"] for x in acik))
        for r in _grupla("COUNT(*) AS n", "oi.id IN (SELECT value FROM json_each(?))", [],
                         [json.dumps(sorted(ids))]):
            s = _satir(r["anahtar"], r["ad"])
            s["baglanti_kalem"] = r["n"]
            toplam["baglanti_kalem"] += r["n"]
    # hesaplanan kuyrukta isabeti olmayan satır 0 (hesaplandı, kalem yok); hesaplanamayan kuyruk None kalır (veri yok)
    hesaplanan = {"gecikmis": ("gecikmis_kalem", "gecikmis_try", *(b[2] for b in GECIKME_BANTLARI)),
                  "gelecek": ("gelecek_kalem", "gelecek_try"), "gelecek_tumu": ("gelecek_tumu_kalem", "gelecek_tumu_try"),
                  "termin_yok": ("termin_yok_kalem", "termin_yok_try"), "faturasiz": ("faturasiz_kalem", "faturasiz_try"),
                  "fiyat": ("fiyat_kalem", "fiyat_net_try"), "baglanti": ("baglanti_kalem",)}
    for kuyruk, alanlar in hesaplanan.items():
        if durumlar[kuyruk]:
            for a in alanlar:
                toplam[a] = None
            continue
        for s in satirlar.values():
            if s[alanlar[0]] is None:          # bu grupta bu kuyruğun kalemi yok: sayı ve tutar 0 (hesaplandı)
                for a in alanlar:
                    s[a] = 0
    out = []
    for s in satirlar.values():
        for a in ("gecikmis_try", "gelecek_try", "gelecek_tumu_try", "termin_yok_try", "faturasiz_try", "fiyat_net_try"):
            s[a] = _yuvarla(s[a])
        out.append(s)
    out.sort(key=lambda s: (-(s["gecikmis_try"] or 0), -(s["gecikmis_kalem"] or 0), -(s["gelecek_kalem"] or 0),
                            str(s["ad"])))
    for a in ("gecikmis_try", "gelecek_try", "gelecek_tumu_try", "termin_yok_try", "faturasiz_try", "fiyat_net_try"):
        toplam[a] = _yuvarla(toplam[a])
    toplam["ort_gecikme"] = round(gec_toplam[0] / gec_toplam[1], 1) if gec_toplam[1] else None
    toplam["en_uzun_gecikme"] = gec_toplam[2]
    toplam["baglanti_anahtar_isabet"] = anahtar_isabet
    toplam["grup"] = len(out)
    toplam["gecikmis_grup"] = sum(1 for s in out if s["gecikmis_kalem"])
    return {"kirilim": kirilim, "kirilim_adi": KIRILIMLAR[kirilim], "reference_date": k["ref"],
            "yaklasan_gun": k["gun"], "satirlar": out, "toplam": toplam, "durumlar": durumlar,
            "dayanak": {"kural": KIRILIM_KURALI, "tanim": M.TANIM_ACIK, "reference_rule": M.REF_KURALI,
                        "gecikme_bantlari": " · ".join(b[3] for b in GECIKME_BANTLARI) + " (veri tarihine göre)",
                        "baglanti_notu": BAGLANTI_KIRILIM_NOTU, "tutar_kurali": I.ACIK_KISIM_KURALI,
                        "fatura_kurali": I.FATURA_BIRIM_KURALI}}


def gecikmis_tesis_ekle(conn, year, company_id, satirlar: list) -> list:
    """Tur 77: tedarikçi kırılımı satırına gecikmiş kalemlerinin `tesis_kirilimi`si (`acik-gecikme`). Kapsam ve kuyruk koşulu
    `kirilim` ile aynı: Σ gecikmis_kalem ve Σ gecikmis_try satıra toplanır. Kapı kapalıyken ya da termin kilitliyken alan yok."""
    from app.services import tesis as tesis_svc
    sozluk = tesis_svc.etiket_sozlugu(conn)
    k = kapsam(conn, year, company_id)
    if not sozluk or not satirlar or termin_kilidi(conn, k):
        return satirlar
    kosul, p = _tarih_kosul(k, "gecikmis", None)
    kova: Dict = {}
    for r in conn.execute(f"SELECT po.supplier_id AS anahtar, oi.tesis_id AS tesis_id, COUNT(*) AS n, "
                          f"SUM(({ACIK_KISIM}) * {KUR}) AS tl {FROM} WHERE {kosul} {k['flt']} GROUP BY 1, 2",
                          list(p) + k["fp"]).fetchall():
        kova.setdefault(r["anahtar"], []).append(tesis_svc.kirilim_satiri(
            sozluk, r["tesis_id"], {"gecikmis_kalem": r["n"], "gecikmis_try": _yuvarla(r["tl"])}))
    for s in satirlar:
        s["tesis_kirilimi"] = tesis_svc.kirilim_sirala(kova.get(s["anahtar"], []))
    return satirlar


# ─── kuyruk 4: yanlış bağlanma ──────────────────────────────────────────────────────────────────────────────
def _kalem_kaniti(r, ek=None) -> dict:
    d = {"tur": "kalem", "item_id": r["item_id"], "order_id": r["order_id"], "order_no": r["order_no"],
         "supplier_id": r["supplier_id"], "supplier_name": r["supplier_name"], "supplier_code": r["supplier_code"],
         "fatura_no": r["invoice_no"], "fatura_tarihi": r["invoice_date"], "siparis_tarihi": r["order_date"],
         "stok_girisi": r["stock_entry_date"], "siparis_br": r["unit_price"], "fatura_br": r["invoice_unit_price"],
         "gelen": r["received_qty"], "miktar": r["quantity"], "unit": r["unit"], "pb": r["pb"],
         "irsaliye_no": r["waybill_no"]}
    if ek:
        d.update(ek)
    return d


def _kural_satiri(kural, r, sag, neden, cakisan, tutar, ek=None) -> dict:
    d = {"kural": kural, "kural_adi": KURAL_ADI[kural], "item_id": r["item_id"], "order_id": r["order_id"],
         "order_no": r["order_no"], "order_type": r["order_type"], "supplier_id": r["supplier_id"],
         "supplier_name": r["supplier_name"], "supplier_code": r["supplier_code"], "product_name": r["product_name"],
         "buyer": r["buyer"], "tutar_try": _yuvarla(tutar), "kanit": {"sol": _kalem_kaniti(r), "sag": sag,
                                                                       "cakisan": cakisan}, "neden": neden,
         # Tur 48-J: bağlı kalemin fatura no / sipariş tarihi / fatura PB tahmini (fatura kuyruklarıyla aynı sütunlar)
         "invoice_no": r["invoice_no"], "order_date": r["order_date"], "invoice_date": r["invoice_date"],
         "fatura_pb": r["fatura_pb"], "fatura_pb_dokumden": r["fatura_pb_dokumden"], "kdv_dahil": r["kdv_dahil"],
         "kdv_orani": r["kdv_orani"]}
    if ek:
        d.update(ek)
    return d


def _ayni_anahtar(conn, k, sutun, kural) -> list:
    """Kural a/b: aynı anahtar (fatura anahtarı / irsaliye no) ≥2 tedarikçide. Satır = anahtar; kanıt = ilk iki tedarikçinin
    ilk kalemi. Tutar = anahtara bağlı kalemlerin kalem TL toplamı."""
    anahtar = (f"NULLIF(TRIM(oi.{sutun}), '')" if sutun == "invoice_key" else f"NULLIF(UPPER(TRIM(oi.{sutun})), '')")
    rs = conn.execute(f"""SELECT {KALEM_SUTUNLARI}, {anahtar} AS anahtar, {M.spend_sql()} AS kalem_tl {FROM}
            WHERE {M.IPTAL_DISI} AND {anahtar} IS NOT NULL AND po.supplier_id IS NOT NULL {k['flt']}
            AND {anahtar} IN (SELECT {anahtar} {FROM} WHERE {M.IPTAL_DISI} AND {anahtar} IS NOT NULL {k['flt']}
                              GROUP BY {anahtar} HAVING COUNT(DISTINCT po.supplier_id) >= 2)
            ORDER BY anahtar, oi.id""", k["fp"] + k["fp"]).fetchall()
    grup = defaultdict(list)
    for r in rs:
        grup[r["anahtar"]].append(r)
    out = []
    for key, xs in grup.items():
        ilk = xs[0]
        ikinci = next(x for x in xs if x["supplier_id"] != ilk["supplier_id"])
        ted = len({x["supplier_id"] for x in xs})
        tl = [x["kalem_tl"] for x in xs if x["kalem_tl"] is not None]
        ne = "fatura numarası" if kural == "a" else "irsaliye numarası"
        out.append(_kural_satiri(kural, ilk, _kalem_kaniti(ikinci), f"Aynı {ne} {ted} farklı "
                                 f"tedarikçinin kalemine bağlı.", ["fatura_no" if kural == "a" else "irsaliye_no"],
                                 sum(tl) if tl else None,
                                 {"anahtar": key, "tedarikci_sayisi": ted, "kalem_sayisi": len(xs)}))
    return out


def _kural_c(conn, k) -> tuple:
    fat, sip = "date(substr(oi.invoice_date, 1, 10))", "date(substr(po.order_date, 1, 10))"
    tarihli = f"{M.IPTAL_DISI} AND {fat} IS NOT NULL AND {sip} IS NOT NULL"
    kir = conn.execute(f"""SELECT COALESCE(po.order_type, '') AS tip, COUNT(*) AS payda,
            SUM(CASE WHEN {fat} < {sip} THEN 1 ELSE 0 END) AS sayi {FROM} WHERE {tarihli} {k['flt']}
            GROUP BY tip ORDER BY sayi DESC, tip""", k["fp"]).fetchall()
    kirilim = [{"tip": r["tip"] or None, "sayi": r["sayi"], "payda": r["payda"],
                "oran": round(r["sayi"] / r["payda"], 4) if r["payda"] else None,
                "yapisal": bool(r["payda"]) and r["sayi"] / r["payda"] > YAPISAL_PAY} for r in kir if r["sayi"]]
    yapisal = {x["tip"] or "" for x in kirilim if x["yapisal"]}
    rs = conn.execute(f"""SELECT {KALEM_SUTUNLARI}, {M.spend_sql()} AS kalem_tl,
            CAST(julianday({sip}) - julianday({fat}) AS INTEGER) AS gun {FROM}
            WHERE {tarihli} AND {fat} < {sip} {k['flt']} ORDER BY oi.id""", k["fp"]).fetchall()
    satirlar, ytl = [], defaultdict(list)
    for r in rs:
        tip = r["order_type"] or ""
        if tip in yapisal:
            if r["kalem_tl"] is not None:
                ytl[tip].append(r["kalem_tl"])
            continue
        sag = {"tur": "siparis", "order_id": r["order_id"], "order_no": r["order_no"], "siparis_tarihi": r["order_date"],
               "stok_girisi": r["stock_entry_date"]}
        satirlar.append(_kural_satiri("c", r, sag, f"Fatura tarihi sipariş tarihinden {r['gun']} gün önce.",
                                      ["tarih"], r["kalem_tl"], {"gun": r["gun"]}))
    for x in kirilim:
        if x["yapisal"]:
            t = ytl.get(x["tip"] or "")
            satirlar.append({"kural": "c", "kural_adi": KURAL_ADI["c"], "yapisal": True, "order_type": x["tip"],
                             "item_id": None, "supplier_id": None, "supplier_name": None, "tutar_try": _yuvarla(sum(t)) if t else None,
                             "kalem_sayisi": x["sayi"], "payda": x["payda"], "oran": x["oran"], "kanit": None,
                             "neden": f"{x['tip'] or '(tip yok)'} tipinin tarihli faturalı kalemlerinin "
                                      f"%{M.tr_sayi(x['oran'] * 100, 0)}'inde fatura siparişten önce — yapısal "
                                      "(peşin fatura olabilir), kalem kalem listelenmez."})
    return satirlar, kirilim, len(rs), {r["item_id"] for r in rs}


def _kural_d(conn, k) -> list:
    """Aday açık kalem: AYNI tedarikçi + AYNI firma (fatura başka tüzel kişinin siparişine bağlanamaz — KAPI kararı Tur
    47-H) + aynı kapsam (yıl / firma / firma yetkisi / alan süzgeci `?f=` aday CTE'ye de uygulanır)."""
    e = repr(float(k["esik"]))
    rs = conn.execute(f"""WITH aday AS (
            SELECT oi.id AS aid, oi.order_id AS a_order_id, po.order_no AS a_order_no, po.supplier_id AS a_sup,
                   po.company_id AS a_firma, oi.unit_price AS a_br, {M.para_birimi_sql()} AS a_pb,
                   oi.promised_date AS a_termin, oi.quantity AS a_miktar
            {FROM}
            WHERE {M.ACIK_KALEM} AND oi.unit_price > 0 AND po.supplier_id IS NOT NULL {k['flt']})
        SELECT {KALEM_SUTUNLARI}, {M.spend_sql()} AS kalem_tl, a.aid, a.a_order_id, a.a_order_no, a.a_br, a.a_termin,
               a.a_miktar, ABS(oi.invoice_unit_price - a.a_br) / a.a_br AS a_sapma
        {FROM} JOIN aday a ON a.a_sup = po.supplier_id AND a.a_firma IS po.company_id AND a.aid != oi.id
                          AND a.a_pb = {M.para_birimi_sql()}
        WHERE {M.IPTAL_DISI} AND oi.invoice_unit_price > 0 AND oi.unit_price > 0
          AND ABS(oi.invoice_unit_price - oi.unit_price) - oi.unit_price * {e} > 1e-9 * oi.unit_price
          AND ABS(oi.invoice_unit_price - a.a_br) <= a.a_br * {PARMAK_IZI_PAY!r} {k['flt']}
        ORDER BY oi.id, a_sapma, a.aid""", k["fp"] + k["fp"]).fetchall()
    out, gorulen = [], set()
    for r in rs:
        if r["item_id"] in gorulen:
            continue
        gorulen.add(r["item_id"])
        kendi = (r["invoice_unit_price"] - r["unit_price"]) / r["unit_price"]
        aday_sapma = (r["invoice_unit_price"] - r["a_br"]) / r["a_br"]
        sag = {"tur": "aday", "item_id": r["aid"], "order_id": r["a_order_id"], "order_no": r["a_order_no"],
               "supplier_id": r["supplier_id"], "supplier_name": r["supplier_name"], "supplier_code": r["supplier_code"],
               "siparis_br": r["a_br"], "pb": r["pb"], "termin": r["a_termin"], "miktar": r["a_miktar"],
               "sapma_pct": round(aday_sapma * 100, 2)}
        out.append(_kural_satiri("d", r, sag, "Fatura fiyatı kendi kaleminden uzak, aynı tedarikçinin başka açık "
                                 "kalemine çok yakın.", ["fiyat"], r["kalem_tl"],
                                 {"kendi_sapma_pct": round(kendi * 100, 2), "aday_sapma_pct": round(aday_sapma * 100, 2)}))
    return out


def _kural_kalem(conn, k, kural, kosul, neden, cakisan) -> list:
    """`neden` None → satır başına birim/tutar uyumsuz nedeni (Tur 89, kural f): satır toplamı yazılmış ya da oran ×…"""
    ek = (f", {M.fatura_orani_sql('po', 'oi')} AS uy_oran, {M.fatura_satir_toplami_sql('po', 'oi')} AS uy_st"
          if neden is None else "")
    rs = conn.execute(f"SELECT {KALEM_SUTUNLARI}, {M.spend_sql()} AS kalem_tl{ek} {FROM} WHERE {kosul} {k['flt']} "
                      f"ORDER BY oi.id", k["fp"]).fetchall()
    out = []
    for r in rs:
        sag = {"tur": "fatura", "fatura_no": r["invoice_no"], "fatura_tarihi": r["invoice_date"],
               "fatura_br": r["invoice_unit_price"], "siparis_br": r["unit_price"], "pb": r["pb"],
               "oran": round(r["invoice_unit_price"] / r["unit_price"], 4) if r["unit_price"] else None}
        ek_alan = None
        n = neden
        if neden is None:
            n = M.uyumsuz_neden_metni(r["uy_oran"], r["uy_st"]) + "."
            ek_alan = {"satir_toplami": bool(r["uy_st"]),
                       "uyumsuz_oran": round(r["uy_oran"], 4) if r["uy_oran"] is not None else None}
        out.append(_kural_satiri(kural, r, sag, n, cakisan, r["kalem_tl"], ek_alan))
    return out


def baglanti_kurallari(conn, k, v=None) -> dict:
    """Altı kuralın satırları + durum. Durum: 'hesaplandi' · 'kapali' (gereken sütun kapsamda hiç yok — kural b: irsaliye
    no; a/c/d/e/f: KURAL_GEREKEN — ASLA 0, neden + "şu sütunu yükle"). `kalemler`: kuralın isabet ettiği kalem kimlikleri
    (a/b anahtar başınadır — ayrık kalem sayısına girmez; özette yanıttan çıkarılır)."""
    v = v or veri_sayaclari(conn, k)
    out = {}

    def kapali(x, birim) -> bool:
        n = eksik_neden(v, KURAL_GEREKEN[x], "kural kapalı")
        if n:
            out[x] = {"durum": "kapali", "sayi": None, "birim": birim, "satirlar": [], "kalemler": set(), "neden": n,
                      "tanim": KURAL_TANIMI[x]}
        return bool(n)

    if not kapali("a", "fatura no"):
        a = _ayni_anahtar(conn, k, "invoice_key", "a")
        out["a"] = {"durum": "hesaplandi", "sayi": len(a), "birim": "fatura no", "satirlar": a, "kalemler": set(),
                    "tanim": KURAL_TANIMI["a"]}
    dolu = conn.execute(f"SELECT COUNT(*) {FROM} WHERE TRIM(COALESCE(oi.waybill_no, '')) != '' {k['flt']}",
                        k["fp"]).fetchone()[0]
    if not dolu:
        out["b"] = {"durum": "kapali", "sayi": None, "birim": "irsaliye no", "satirlar": [], "kalemler": set(),
                    "neden": KAPALI_B, "tanim": KURAL_TANIMI["b"]}
    else:
        b = _ayni_anahtar(conn, k, "waybill_no", "b")
        out["b"] = {"durum": "hesaplandi", "sayi": len(b), "birim": "irsaliye no", "satirlar": b, "kalemler": set(),
                    "tanim": KURAL_TANIMI["b"]}
    if not kapali("c", "kalem"):
        c, kirilim, n_c, ids = _kural_c(conn, k)
        out["c"] = {"durum": "hesaplandi", "sayi": n_c, "birim": "kalem", "satirlar": c, "kalemler": ids,
                    "kirilim": kirilim, "yapisal_kalem": sum(x["sayi"] for x in kirilim if x["yapisal"]),
                    "tanim": KURAL_TANIMI["c"]}
    if not kapali("d", "kalem"):
        d = _kural_d(conn, k)
        out["d"] = {"durum": "hesaplandi", "sayi": len(d), "birim": "kalem", "satirlar": d,
                    "kalemler": {r["item_id"] for r in d}, "tanim": KURAL_TANIMI["d"]}
    if not kapali("e", "kalem"):
        e = _kural_kalem(conn, k, "e", f"{M.IPTAL_DISI} AND oi.received_qty IS NOT NULL AND oi.received_qty <= 0 AND "
                         "oi.invoice_unit_price > 0", "Gelen miktar 0 olan kaleme fatura bağlı.", ["gelen"])
        out["e"] = {"durum": "hesaplandi", "sayi": len(e), "birim": "kalem", "satirlar": e,
                    "kalemler": {r["item_id"] for r in e}, "tanim": KURAL_TANIMI["e"]}
    if not kapali("f", "kalem"):
        f = _kural_kalem(conn, k, "f", f"{M.IPTAL_DISI} AND ({fiyat_sinifi_sql()}) = 'supheli'", None, ["fiyat"])
        out["f"] = {"durum": "hesaplandi", "sayi": len(f), "birim": "kalem", "satirlar": f,
                    "kalemler": {r["item_id"] for r in f}, "tanim": KURAL_TANIMI["f"]}
    return {x: out[x] for x in KURALLAR}


def _baglanti_kilidi(kurallar, kural) -> Optional[tuple]:
    """Kuyruk 4 durumu — liste VE kalem kimlik kümesi (Tur 48-G) aynı yerden okur: (durum, neden) ya da None. Seçili
    kural kapalı → o kuralın durumu · kural seçilmedi ve hiçbir kural açık değil → 'veri-yok' ("şüphe yok" değil)."""
    if kural in KURALLAR:
        if kurallar[kural]["durum"] != "hesaplandi":
            return kurallar[kural]["durum"], kurallar[kural].get("neden")
    elif all(kurallar[x]["durum"] != "hesaplandi" for x in KURALLAR):
        return "veri-yok", kurallar["a"].get("neden")
    return None


def baglanti_kurallari_onbellekli(conn, k) -> dict:
    """Tur 60-D: `baglanti_kurallari` + süreç içi önbellek. Altı kural (~0,6 sn) liste, değer listesi, katalog ve kalem
    kimlik kümesi isteklerinin HER birinde yeniden koşuyordu. Önbellekte nesne değil pickle baytı durur: boy ölçümü
    getsizeof (anlık; dict ağacında ~0,19 sn), bellek ~5× küçük (ölçüm: birkaç bin satırda) ve her çağrı TAZE
    kopya alır (ham_ekle sayfa satırlarını değiştirir — paylaşılan nesne kirlenmez). Anahtar kalem kimlik kümesiyle aynı
    (`_kapsam_anahtari` + icgoru.buyuk_anahtar: veri sürümü, firma/sütun yetkisi, isteyen, kişi izni) ve hesaptan ÖNCE."""
    import pickle
    anahtar = I.buyuk_anahtar("acik_baglanti_kurallari", _kapsam_anahtari(k))
    b = I.buyuk_al(anahtar)
    if b is not None:
        return pickle.loads(b)
    kurallar = baglanti_kurallari(conn, k)
    I.buyuk_koy(anahtar, pickle.dumps(kurallar, protocol=pickle.HIGHEST_PROTOCOL))
    return kurallar


def _baglanti_satirlari(kurallar, kural, grupla, supplier_id, item_ids=None, kuyruk_tf=()) -> tuple:
    """Kuyruk 4 satırları (seçili kural · tedarikçi · tablo filtresi · kuyruk tf'si) sıralı + filtresiz satır sayısı —
    liste ve değer listesi (Tur 60-D) AYNI fonksiyondan okur."""
    secili = [kural] if kural in KURALLAR else list(KURALLAR)
    rows = [r for x in secili for r in kurallar[x]["satirlar"]]
    if supplier_id is not None:
        rows = [r for r in rows if r.get("supplier_id") == supplier_id
                or ((r.get("kanit") or {}).get("sag") or {}).get("supplier_id") == supplier_id]
    tum = len(rows)
    if item_ids is not None:        # Tur 47-M: tablo filtresi — kuralın bağlı kalemi (sol kayıt) filtreden geçmeli
        rows = [r for r in rows if r.get("item_id") in item_ids]
    if kuyruk_tf:                   # Tur 48-D: Kural · Kanıt · Tutar TL — satırın kendi alanından (görünen = süzülen)
        rows = kuyruk_tf_python(rows, kuyruk_tf, kuyruk_sutunlari("baglanti"))
    sira = (lambda r: (r.get("supplier_name") or "~", r.get("supplier_id") or 0, -(abs(r["tutar_try"] or 0))))
    rows.sort(key=sira if grupla else (lambda r: (not r.get("yapisal"), -(abs(r["tutar_try"] or 0)),
                                                 KURALLAR.index(r["kural"]), r.get("item_id") or 0)))
    return rows, tum


def _baglanti_listesi(conn, k, kural, grupla, supplier_id, limit, offset, item_ids=None, kuyruk_tf=()) -> dict:
    kurallar = baglanti_kurallari_onbellekli(conn, k)
    rows, tum = _baglanti_satirlari(kurallar, kural, grupla, supplier_id, item_ids, kuyruk_tf)
    tl = [r["tutar_try"] for r in rows if r["tutar_try"] is not None]
    out = {"kuyruk": "baglanti", "kural": kural if kural in KURALLAR else None, "durum": "hesaplandi",
           "reference_date": k["ref"], "grupla": grupla, "toplam": len(rows), "tutar_try": _yuvarla(sum(tl)) if tl else None,
           "tutar_yok": len(rows) - len(tl),
           "satirlar": rows[offset:offset + limit],
           "paging": {"limit": limit, "offset": offset, "returned": len(rows[offset:offset + limit])},
           "tablo_ozet": tablo_ozeti(len(rows), tum, len(tl)),
           "kurallar": {x: _kural_ozeti(kurallar[x]) for x in KURALLAR},
           "dayanak": {**dayanak(conn, k, "baglanti"), "parmak_izi_pay_pct": PARMAK_IZI_PAY * 100,
                       "esik_pct": round(k["esik"] * 100, 4), "yapisal_kurali": f"tipin tarihli faturalı kalemlerinin "
                       f"%{int(YAPISAL_PAY * 100)}'inden fazlasında tetiklenirse yapısal"}}
    kapali = _baglanti_kilidi(kurallar, kural)
    if kapali:
        out["durum"], out["toplam"], out["neden"] = kapali[0], None, kapali[1]
    if grupla:
        g = defaultdict(lambda: {"kalem": 0, "tl": []})
        adlar = {}
        for r in rows:
            sid = r.get("supplier_id")
            g[sid]["kalem"] += 1
            adlar[sid] = (r.get("supplier_name"), r.get("supplier_code"))
            if r["tutar_try"] is not None:
                g[sid]["tl"].append(r["tutar_try"])
        out["gruplar"] = [{"supplier_id": sid, "supplier_name": adlar[sid][0], "supplier_code": adlar[sid][1],
                           "kalem": v["kalem"], "tutar_try": _yuvarla(sum(v["tl"])) if v["tl"] else None}
                          for sid, v in g.items()]
    return out


def tum_satirlar(conn, year, company_id, kuyruk, alt=None, kural=None, grupla=False, supplier_id=None,
                 item_ids=None, kuyruk_tf=()) -> dict:
    """Excel: listenin TAMAMI (aynı fonksiyon, tek sayfa; tablo filtresi dahil)."""
    return liste(conn, year, company_id, kuyruk, alt, kural, grupla, supplier_id, limit=10 ** 9, offset=0,
                 item_ids=item_ids, kuyruk_tf=kuyruk_tf)


# ─── Tur 48-J: satırın TAM kalem gövdesi (`ham`) — Sütunlar menüsündeki kalem kataloğu sütunları ────────────────
# Değer kalem kataloğunun KENDİ gövdesinden (orders.kalem_sorgusu, ek="hepsi"): talep eden = filters.talep_eden_sql
# (dosya değeri > talep dökümü), serbest alanlar `alan:*` dahil — ekranda görünen = süzülen = Excel'e giden (tek tanım).
FATURA_NO_AYRAC = re.compile(r"[;,|\r\n]+")


def fatura_nolari(v) -> Optional[str]:
    """Çok faturalı kalemin fatura no'ları (kaynakta ; , | ya da satır sonuyla ayrılmış) → tekrarsız, virgülle."""
    if v is None:
        return None
    parca = [x.strip() for x in FATURA_NO_AYRAC.split(str(v)) if x.strip()]
    return ", ".join(dict.fromkeys(parca)) or None


def ham_ekle(conn, year, company_id, satirlar) -> list:
    from app.services import tesis as tesis_svc
    """Satırlara `ham` (kalem kataloğu anahtarı → değer) ekler; kalemi olmayan satır (yapısal) boş sözlük alır."""
    ids = {r.get("item_id") for r in satirlar if r.get("item_id") is not None}
    harita = {}
    if ids:
        from app.routers.orders import kalem_sorgusu
        cte, p = kalem_sorgusu(conn, year, company_id, item_ids=ids, ek="hepsi")
        cur = conn.execute(f"{cte} SELECT * FROM k", p)
        adlar = [c[0] for c in cur.description]
        for row in cur.fetchall():
            d = dict(zip(adlar, row))
            harita[d["item_id"]] = d
        tesis_svc.satir_etiketle(conn, list(harita.values()))
    for r in satirlar:
        r["ham"] = harita.get(r.get("item_id"), {})
        r["tesis_id"], r["tesis"] = r["ham"].get("tesis_id"), r["ham"].get("tesis")     # Tur 77: kalem kendi tesisini taşır
    return satirlar


TABLO_OZET_KURALI = ("satır = tablo filtresi uygulanmış; toplam satır = kuyruğun süzgeçteki tümü; dört kuyruk sayacı "
                     "tablo filtresini almaz (Süzgeç kapsamı); toplam = tutarı bilinen satırlardan")


def tablo_ozeti(satir, toplam_satir, n) -> dict:
    """Mesaj 30 `tablo_ozet` biçimi (TabloFiltre sonuç satırı). TL toplamı kuyruğun kendi toplamında (`tutar_try`).
    Tur 90-B: `n` = toplama giren (tutarı bilinen) satır sayısı — eskiden sabit 0 yazılıyordu ("0 kayıttan")."""
    return {"satir": satir, "toplam_satir": toplam_satir, "toplam_try": None, "kural": TABLO_OZET_KURALI, "n": n}


def tf_kalemleri(conn, year, company_id, kosullar) -> Optional[set]:
    """Tablo filtresinden (kalemler kataloğu) geçen kalem kimlikleri; koşul yoksa None (filtre yok). Kalem listesi ucu ile
    AYNI satır kümesi ve AYNI koşul SQL'i (orders.kalem_sorgusu) — tanım tekrarlanmaz."""
    if not kosullar:
        return None
    from app.routers.orders import kalem_ek_anahtarlari, kalem_sorgusu
    cte, p = kalem_sorgusu(conn, year, company_id, tf=kosullar, ek=kalem_ek_anahtarlari(kosullar))
    return {r[0] for r in conn.execute(f"{cte} SELECT item_id FROM k", p)}


def kural_sayilari(conn, year, company_id) -> dict:
    """Test/rapor yardımcısı: kural başına sayı (durum kapalı → None)."""
    k = kapsam(conn, year, company_id)
    return {x: v["sayi"] for x, v in baglanti_kurallari(conn, k).items()}



# ─── Tur 48-D: kuyruk sütunlarının tablo filtresi (karar 2026-10-12 "sütun başlıkları filtrelenemiyor") ───────────
# Kalem kataloğunda OLMAYAN, kuyruğa özel hesap sütunları. WHITELIST: anahtar → (katalog sütunu, SQL ifadesi, Python
# değeri). tf yalnız buradaki anahtarla SQL'e girer; ifade koddadır, kullanıcı değeri `tf_kosul(?)` parametresidir.
# Hesap YENİ formül değildir: SQL ifadesi liste gövdesinin KENDİ sütunudur — kalan = M.kalan_miktar_sql, Kalan TL =
# ACIK_KISIM × kur, gecikme_gun = veri tarihi − termin (gecikmiş kuyruğu M.termin_gecmis_sql), Fark TL =
# M.fiyat_farki_sql × kur (`_liste_sql`). Böylece ekranda görünen değer ile süzülen değer AYNI ifadedir.
# Boş değer (tutar yok / termin yok) "(boş)" kovasıdır — 0'a dönmez (TF.normal None → boş).
KUYRUK_TF_ONEK = "kuyruk_"
KURAL_ETIKETI = tuple((x, f"{x} · {KURAL_ADI[x]}") for x in KURALLAR)


def kanit_metni(r) -> Optional[str]:
    """Kuyruk 4 Kanıt hücresinin düz metni (filtre + değer listesi): iki kaydın no'ları, tedarikçisi ve neden cümlesi."""
    kn = r.get("kanit") or {}
    parca = []
    for t in (kn.get("sol"), kn.get("sag")):
        if not t:
            continue
        parca += [t.get("order_no"), f"fatura {t['fatura_no']}" if t.get("fatura_no") else None,
                  f"irsaliye {t['irsaliye_no']}" if t.get("irsaliye_no") else None, t.get("supplier_name")]
    if r.get("yapisal"):
        parca += [r.get("order_type") or "(tip yok)", "yapısal"]
    parca.append(r.get("neden"))
    metin = " · ".join(str(p) for p in dict.fromkeys(p for p in parca if p))
    return metin or None


def _ks(anahtar, ad, tur, kural, **k) -> TF.Sutun:
    return TF.Sutun(anahtar, ad, "hesaplanan", tur, True, False, kural=kural, **k)


def _gun(r, isaret=1):
    v = r.get("gecikme_gun")
    return None if v is None else isaret * v


_KALAN = (_ks("kuyruk_kalan", "Kalan", "sayi", "kalan = sipariş − gelen (en az 0; metrikler.kalan_miktar_sql)"),
          'q."kalan"', lambda r: r.get("kalan"))
_TERMINE = (_ks("kuyruk_termine", "Termine (gün)", "sayi", "termine kalan gün = termin − veri tarihi"),
            '(-q."gecikme_gun")', lambda r: _gun(r, -1))
_GECIKME = (_ks("kuyruk_gecikme", "Gecikme (gün)", "sayi", "gecikme = veri tarihi − termin (gecikmiş açık kalem; "
                "metrikler.termin_gecmis_sql)"), 'q."gecikme_gun"', _gun)


_FATURA_PB = (_ks("kuyruk_fatura_pb", "Fatura PB", "durum", FATURA_PB_KURALI), 'q."fatura_pb"',
              lambda r: r.get("fatura_pb"))
# Tur 48-L: KDV durumu — süzgeç değeri 'Dahil' / 'Hariç' (düşülen oran satırda ayrı: kdv_orani)
KDV_ADI = {1: "Dahil", 0: "Hariç"}
_KDV = (_ks("kuyruk_kdv", "KDV", "durum", KDV_KURALI), """(CASE q."kdv_dahil" WHEN 1 THEN 'Dahil' WHEN 0 THEN 'Hariç' END)""",
        lambda r: KDV_ADI.get(r.get("kdv_dahil")))


def fatura_pb_metni(r) -> Optional[str]:
    """Excel hücresi: dökümden gelen fatura PB aynen; tahmin ise '(tahmin)' ekiyle (pano yalan söylemez)."""
    pb = r.get("fatura_pb")
    if pb is None:
        return None
    return pb if r.get("fatura_pb_dokumden") else f"{pb} (tahmin)"


def kdv_metni(r) -> Optional[str]:
    """Ekran/Excel KDV hücresi: 'Dahil (%20 düşüldü)' · 'Dahil (oran yok)' · 'Dahil (oran tutarsız)' · 'Dahil' · 'Hariç' ·
    None (M.kdv_metni — satırın kdv_orani / kdv_durumu'yla)."""
    return M.kdv_metni({"invoice_vat_included": r.get("kdv_dahil")}, r.get("kdv_orani"), r.get("kdv_durumu"))


def _tl(ad, kural):
    s = _ks("kuyruk_tutar", ad, "sayi", kural + " · TL (kur çevrimli); tutarı olmayan satır '(boş)' — 0 değil")
    return s, 'q."tutar_try"', lambda r: r.get("tutar_try")


def kuyruk_sutunlari(kuyruk: str, alt: Optional[str] = None) -> Dict[str, Tuple[TF.Sutun, Optional[str], object]]:
    """Kuyruğun (ve fatura alt sekmesinin) filtrelenebilir hesap sütunları — sıra ekrandaki sütun sırasıdır. Kuyruk 1–3
    SQL ifadesiyle, kuyruk 4 (satırlar Python'da kurulur) Python değeriyle süzülür."""
    if kuyruk in ("gelecek", "gecikmis"):
        cols = [_KALAN, _tl("Kalan TL", "açık kısmın tutarı (" + I.ACIK_KISIM_KURALI + ")"),
                _TERMINE if kuyruk == "gelecek" else _GECIKME]
    elif kuyruk == "fatura":
        fark = (alt if alt in FATURA_ALT else "fiyat") in ("fiyat", "miktar")
        cols = [_tl("Fark TL" if fark else "Tutar TL",
                    "fazla (+) / eksik (−) faturalanan (metrikler.fiyat_farki_sql)" if fark
                    else "teslim alınan kısmın tutarı (gelen × sipariş fiyatı)")]
    elif kuyruk == "baglanti":
        cols = [(_ks("kuyruk_kural", "Kural", "durum", "bağlanma kuralı a–f", etiketler=KURAL_ETIKETI), None,
                 lambda r: r.get("kural")),
                (_ks("kuyruk_kanit", "Kanıt", "metin", "iki çakışan kaydın no'ları, tedarikçisi ve neden cümlesi"), None,
                 kanit_metni),
                _tl("Tutar TL", "bağlı kalemin tutarı")]
    else:
        cols = []
    if cols:
        cols.append(_FATURA_PB)        # Tur 48-J: her kuyrukta seçilebilir (varsayılan gizli — istemci)
        cols.append(_KDV)              # Tur 48-L: her kuyrukta seçilebilir (fatura kuyruğunda varsayılan görünür — istemci)
    return {c[0].anahtar: c for c in cols}


def tf_ayir(ham: Optional[Sequence[str]]) -> Tuple[List[str], List[str]]:
    """tf listesi → (kalem kataloğu tf'leri, kuyruk sütunu tf'leri). Sözdizimi hatası → ValueError (uç 400 döner)."""
    kalem, kuyruk = [], []
    for h in ham or ():
        (kuyruk if TF.tf_parcala(h)[0].startswith(KUYRUK_TF_ONEK) else kalem).append(h)
    return kalem, kuyruk


def kuyruk_kosullari(kuyruk: str, alt: Optional[str], ham: Sequence[str]) -> List[TF.Kosul]:
    """Kuyruk sütunu tf'leri → Kosul. Bu kuyrukta olmayan / bilinmeyen anahtar → ValueError (whitelist)."""
    kat = {a: v[0] for a, v in kuyruk_sutunlari(kuyruk, alt).items()}
    return TF.tf_coz(kat, list(ham or ()), None)


def _tf_sar(govde: str, params: list, kuyruk, alt, kosullar) -> tuple:
    """Liste gövdesini kuyruk sütunu koşullarıyla sarar (aynı sütunun koşulları VEYA, farklı sütunlar VE — TF.gruplu)."""
    if not kosullar:
        return govde, params
    sut = kuyruk_sutunlari(kuyruk, alt)
    sql, p = "", []
    for anahtar, grup in TF.gruplu(kosullar).items():
        ifade = sut[anahtar][1]
        sql += " AND (" + " OR ".join(f"tf_kosul(?, {ifade}, NULL)" for _ in grup) + ")"
        p += [k.spec for k in grup]
    return f"SELECT q.* FROM ({govde}) q WHERE 1=1{sql}", params + p


def _py_uyar(r, kosullar, sut) -> bool:
    return all(any(TF.uyar(*TF._spec(k.spec), sut[a][2](r), None) for k in grup)
               for a, grup in TF.gruplu(kosullar).items())


def kuyruk_tf_python(rows, kosullar, sut) -> list:
    """Kuyruk 4 (Python'da kurulan satırlar): aynı `uyar()` kuralı (TF modülünün tek koşul anlamı)."""
    return [r for r in rows if _py_uyar(r, kosullar, sut)]


def kuyruk_degerleri(conn, year, company_id, kuyruk, alt, kural, supplier_id, sutun: str, ara: Optional[str],
                     item_ids=None, kuyruk_tf=()) -> dict:
    """Kuyruk sütununun değer listesi (TF.deger_listesi biçimi) — diğer filtrelerin süzdüğü TÜM kümeden; değer, süzmeyle
    AYNI ifadeden okunur (SQL kuyruklarında gövde sütunu, kuyruk 4'te satır alanı). Bilinmeyen sütun → ValueError."""
    sut = kuyruk_sutunlari(kuyruk, alt)
    if sutun not in sut:
        raise ValueError("bilinmeyen sütun")
    s, ifade, py = sut[sutun]
    diger = [x for x in kuyruk_tf if x.anahtar != sutun]
    # Tur 60-D: liste() artık çağrılmaz (SQL kuyruklarında limit=1 liste özet + plan + dayanak sorgularını boşa koşturup
    # ardından gövdeyi İKİNCİ kez okuyordu; kuyruk 4'te tüm satırları sayfa nesnesine kurup dayanak hesaplıyordu). Durum
    # liste ile AYNI kilitten (_baglanti_kilidi / _sql_kilidi — liste'nin 'hesaplandi' dışı dönüşünün tek kaynağı), satır
    # kümesi AYNI gövdeden (_baglanti_satirlari / _liste_sql). Eşdeğerlik: tests/test_t60d_acik_filtre_hizi.py.
    k = kapsam(conn, year, company_id)
    if kuyruk == "baglanti":
        kurallar = baglanti_kurallari_onbellekli(conn, k)
        if _baglanti_kilidi(kurallar, kural):    # kural kapalı / hiçbir kural açık değil: liste yok → değer listesi de yok
            return TF.deger_listesi(s, (), ara)
        rows = _baglanti_satirlari(kurallar, kural, False, supplier_id, item_ids, diger)[0]
        return TF.deger_listesi(s, ((py(r), None) for r in rows), ara)
    alt = (alt if alt in FATURA_ALT else "fiyat") if kuyruk == "fatura" else gelecek_alt(alt) if kuyruk == "gelecek" \
        else alt                                 # liste() ile aynı normalleştirme
    if _sql_kilidi(conn, k, kuyruk, alt):        # kilitli / veri yok: liste yok → değer listesi de yok
        return TF.deger_listesi(s, (), ara)
    govde, params = _liste_sql(k, kuyruk, alt, supplier_id, item_ids, diger)[:2]
    return TF.deger_listesi(s, ((r[0], None) for r in conn.execute(f"SELECT {ifade} FROM ({govde}) q", params)), ara)


# ─── Tur 48-G: kalem kimlik kümesi — tek hesap + süreç içi önbellek ─────────────────────────────────────────────────
# Eskiden her katalog / değer isteği `liste()`'yi koşturuyordu: SQL kuyruklarında özet + dayanak sorguları (limit=1) ve
# ARDINDAN aynı gövde ikinci kez (çift iş); bağlanmada altı kural her istekte yeniden. Şimdi: kilit tek yerden
# (_sql_kilidi / _baglanti_kilidi — liste ile AYNI), gövde / kurallar bir kez; yalnız SONUÇ (kimlik kümesi, küçük)
# içgörü büyük-nesne önbelleğinde (bayt tavanlı). Tur 60-D: bağlanma kural satırları da önbellekte — nesne değil pickle
# baytı olarak (`baglanti_kurallari_onbellekli`: ~5× küçük, boy ölçümü anlık, her çağrı taze kopya).
# ANAHTAR (yetki kümesi ASLA paylaşılmaz): icgoru.buyuk_anahtar → veri sürümü (her commit) + firma yetkisi (izinli) +
# sütun yetkisi; ek → kapsamın SQL metni + parametreleri (yıl, firma, seçim, alan süzgeci ?f= / Benim verilerim), veri
# tarihi + ayarlar, isteyen kullanıcı ve kişi izni (aynı süzgeçli iki kullanıcı da ayrı girdi), kuyruk/alt/kural, kuyruk
# tf'leri. Önbellekteki nesne SALT-OKUR paylaşılır; dışarı yalnız kopya (yeni set) çıkar.

def _kapsam_anahtari(k) -> tuple:
    return (k["flt"], repr(k["fp"]), k["ref"], k["gun"], k["tol"], k["esik"], _filtre._ISTEYEN.get(),
            _filtre.kisi_izni())


def _kalem_kimlikleri_hesapla(conn, k, kuyruk, alt, kural, kuyruk_tf) -> frozenset:
    if kuyruk == "baglanti":
        kurallar = baglanti_kurallari_onbellekli(conn, k)
        if _baglanti_kilidi(kurallar, kural):
            return frozenset()
        rows = [r for x in ([kural] if kural in KURALLAR else KURALLAR) for r in kurallar[x]["satirlar"]]
        if kuyruk_tf:
            rows = kuyruk_tf_python(rows, kuyruk_tf, kuyruk_sutunlari("baglanti"))
        return frozenset(r["item_id"] for r in rows if r.get("item_id") is not None)
    if _sql_kilidi(conn, k, kuyruk, alt):
        return frozenset()
    govde, params = _liste_sql(k, kuyruk, alt, None, None, kuyruk_tf)[:2]
    return frozenset(r[0] for r in conn.execute(f"SELECT item_id FROM ({govde})", params))


def kuyruk_alt_kural(kuyruk, alt, kural) -> tuple:
    """liste() ile aynı alt / kural normalleştirmesi — Tur 48-U: kuyruk 1 alt sekmesi de anahtarda (Yaklaşan / Tümü /
    Termin yok ayrı küme). Tur 60-D2: önbellek anahtarına giren her alt / kural buradan geçer (geçersiz değer → varsayılan;
    ham sorgu değeri anahtara girip her rastgele değerde yeni girdi açmaz)."""
    alt = ((alt if alt in FATURA_ALT else "fiyat") if kuyruk == "fatura" else gelecek_alt(alt) if kuyruk == "gelecek"
           else None)
    kural = kural if kuyruk == "baglanti" and kural in KURALLAR else None
    return alt, kural


def kuyruk_onbellekli(conn, year, company_id, tur: str, ek: tuple, hesapla):
    """Tur 60-D: kuyruğa bağlı KÜÇÜK sonuç (ör. katalogun 'veri yok' sütunları) için aynı anahtar kalıbı — kalem kimlik
    kümesiyle aynı kapsam/yetki anahtarı + `ek`; hesaptan ÖNCE anahtar. Dönen nesne paylaşılır: değişmez tip ver (tuple)."""
    anahtar = I.buyuk_anahtar(tur, tuple(ek) + _kapsam_anahtari(kapsam(conn, year, company_id)))
    v = I.buyuk_al(anahtar)
    if v is None:
        v = hesapla()
        I.buyuk_koy(anahtar, v)
    return v


def kuyruk_kalem_kimlikleri(conn, year, company_id, kuyruk, alt=None, kural=None, kuyruk_tf=()) -> set:
    """Tur 48-E: kuyruğun TÜM satırlarının kalem kimlikleri (kuyruk sütunu tf'leri dahil; kalem tf'si hariç) — Açık
    siparişler sayfasının kalem kataloğu / değer listesi YALNIZ bu kümeden okunur (Siparişler verisi sızmaz). Liste ile
    AYNI gövde (`_liste_sql` / kuyruk 4 satırları) ve AYNI kilit; kilitli / veri yok / kural kapalı → boş küme.
    Tur 48-G: tek hesap (çift iş yok) + süreç içi önbellek (anahtar: yukarıdaki blok notu)."""
    k = kapsam(conn, year, company_id)
    alt, kural = kuyruk_alt_kural(kuyruk, alt, kural)
    tf_anahtar = tuple((x.anahtar, x.op, x.spec, x.termin_ref) for x in (kuyruk_tf or ()))
    anahtar = I.buyuk_anahtar("acik_kuyruk_kimlik", (kuyruk, alt, kural, tf_anahtar) + _kapsam_anahtari(k))
    v = I.buyuk_al(anahtar)
    if v is None:
        v = _kalem_kimlikleri_hesapla(conn, k, kuyruk, alt, kural, kuyruk_tf)
        I.buyuk_koy(anahtar, v)
    return set(v)
