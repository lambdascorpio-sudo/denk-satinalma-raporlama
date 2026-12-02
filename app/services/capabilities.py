"""
Veri kapsamı (capabilities) — Temel ilke 1: "ne kadar veri, o kadar çıktı".

Hangi analiz hangi alanlara muhtaçtır, TEK YERDE ve VERİ olarak tanımlanır (`ANALYSES`, `FIELDS`).
Kapsam tahmin edilmez: her alan için gerçek sorguyla "kaç kayıtta dolu / toplam" ölçülür ve yıl/firma
filtresi (`app.filters.po_filter`) uygulanır. Kırmızı çizgi 1: kapsam 0 ise analiz KAPALI der, 0 göstermez.

Alan başvurusu biçimi:
  - standart alan: `FIELDS` anahtarı ('kalem.tutar', 'siparis.onay_tarihi' …)
  - serbest / tanınan alan: `alan:<field_registry anahtarı>` (extra JSON'undan okunur)

Serbest kırılım (`/api/analytics/breakdown`) boyut listesi de burada (`STANDARD_DIMS`): SQL'e yalnız bu
listedeki ifadeler girer; extra anahtarı yalnız parametre olarak (`json_extract(x.extra, ?)`) geçer.
"""
import json
import os
import re
from typing import Dict, List, Optional, Tuple

from app.auth import kapsam_disi_durumu
from app.filters import (aktif_alanlar, aktif_secim, kalem_suzgec_sql, po_filter, talep_bag_join, talep_eden_sql,
                         talep_tarihi_sql, tesis_suzgec_sql)
from app.services import tesis as tesis_svc

# ─── Kayıt tabanları (kapsam paydası) ────────────────────────────────────────
# Her tabanın FROM metni ve filtre üreticisi. Kalem/sipariş: ortak yıl/firma filtresi (po_filter).
BASES: Dict[str, Dict] = {
    "kalem": {
        "label": "sipariş kalemi",
        "from": """FROM order_items oi
                   JOIN purchase_orders po ON po.id = oi.order_id
                   LEFT JOIN products p ON p.id = oi.product_id""",
        "empty_action": "Sipariş listesini içeri aktar",
    },
    "siparis": {
        "label": "sipariş",
        "from": "FROM purchase_orders po",
        "olcum_join": talep_bag_join(),   # T17J: talep tarihi / talep eden alanları talep dökümünden de dolar
        "empty_action": "Sipariş listesini içeri aktar",
    },
    "teklif": {
        "label": "teklif satırı",
        "from": "FROM quotes q",
        "empty_action": "Teklif listesini içeri aktar",
    },
    "cari": {
        "label": "cari hesap satırı",
        "from": "FROM ledger_balances lb",
        "empty_action": "Borç/alacak (cari bakiye) listesini içeri aktar",
    },
    "talep": {
        "label": "talep satırı",
        "from": "FROM requisitions r",
        "empty_action": "Talep dökümünü içeri aktar",
    },
}


def base_filter(base: str, year: Optional[int], company_id: Optional[int]) -> Tuple[str, List, Dict]:
    """Tabanın WHERE eki + parametreleri + filtrenin nasıl uygulandığı (dayanakta açıkça söylenir).
    Tur 77: `?f=tesis:` dört tabanı da süzer; cari satırda tesis yoktur, süzülmez ve bunu `tesis` anahtarıyla söyler.
    `tesis` anahtarı yalnız süzgeç varken doğar (süzgeçsiz yanıt birebir eskisi). Seçim varken süzgeç düşer (po_filter)."""
    tesis = () if aktif_secim() else tuple(s for s in aktif_alanlar() if s.alan == "tesis")
    bilgi = lambda metin: {"tesis": metin} if tesis else {}
    if base in ("kalem", "siparis"):
        sql, params = po_filter(year, company_id)
        if base == "kalem":                # kalem sayımı yalnız uyan kalem; karışık siparişin öbür kalemi girmez
            ks, kp = kalem_suzgec_sql("oi", alanlar=tesis, secim=None)
            sql, params = sql + ks, list(params) + kp
        return sql, params, {"year": "dönem tarihi (sipariş tarihi, yoksa onay tarihi)" if year else None, "company_id": bool(company_id),
                             **bilgi("uyan kalem" if base == "kalem" else "uyan kalemi olan sipariş")}
    if base == "teklif":
        sql, params = "", []
        if year:
            sql += " AND strftime('%Y', q.quote_date) = ?"
            params.append(str(year))
        if company_id:
            sql += " AND q.company_id = ?"
            params.append(company_id)
        ts, tp = tesis_suzgec_sql(tesis, "q")
        return sql + ts, params + tp, {"year": "teklif tarihi" if year else None, "company_id": bool(company_id),
                                       **bilgi("teklif satırının tesisi")}
    if base == "talep":
        sql, params = "", []
        if year:
            sql += " AND strftime('%Y', r.request_date) = ?"
            params.append(str(year))
        if company_id:
            sql += " AND r.company_id = ?"
            params.append(company_id)
        ts, tp = tesis_suzgec_sql(tesis, "r")
        return sql + ts, params + tp, {"year": "talep tarihi" if year else None, "company_id": bool(company_id),
                                       **bilgi("talep başlığı ya da kalemi")}
    if base == "cari":
        sql, params = "", []
        if company_id:
            sql += " AND lb.company_id = ?"
            params.append(company_id)
        # Cari bakiye anlık görüntüdür; yılı yoktur → yıl filtresi UYGULANMAZ (açıkça bildirilir)
        return sql, params, {"year": "uygulanmaz (anlik bakiye)" if year else None,
                             "company_id": bool(company_id), **bilgi("uygulanmaz (cari satırda tesis yok)")}
    raise ValueError(base)


# Sütun kuralı altında HİÇ görünmeyen taban → kayıt türü (auth.KAPSAM_DISI_TURLER). Görünmeyen taban "kapalı /
# içeri aktar" DEĞİLDİR: sayılar None, durum `kapsam_disi`, eylem yok (Tur 5 F son tur, F2-2).
BASE_KAPSAM_TURU = {"teklif": "teklif", "cari": "cari", "talep": "talep"}   # talep tabanı E2b'den (entegrasyon)


def _kapsam_disi(base: Optional[str], d: Dict) -> Dict:
    """`base` kural altında görünmüyorsa ölçüyü None + `kapsam_disi` yapar; kural yoksa `d` AYNEN döner."""
    kd = kapsam_disi_durumu(BASE_KAPSAM_TURU[base]) if base in BASE_KAPSAM_TURU else None
    if kd is None:
        return d
    return d | {k: None for k in ("filled", "total", "pct", "action", "distinct_values") if k in d} | {"kapsam_disi": kd}


def _dolu(expr: str) -> str:
    return f"({expr} IS NOT NULL AND TRIM(CAST({expr} AS TEXT)) != '')"


# ─── Standart alanlar (şema sütunları) ───────────────────────────────────────
# filled: kaydı "dolu" sayan SQL koşulu (taban takma adlarıyla). action: kapalıysa tek cümlelik eylem.
FIELDS: Dict[str, Dict[str, str]] = {
    "kalem.tutar":             {"label": "Tutar (KDV hariç)", "base": "kalem", "filled": _dolu("oi.amount_excl_tax"),
                                "action": "Sipariş dökümünde Tutar (KDV hariç) sütununu eşleyip yeniden içeri aktar"},
    "kalem.urun":              {"label": "Malzeme / hizmet", "base": "kalem", "filled": "oi.product_id IS NOT NULL",
                                "action": "Sipariş dökümünde Malzeme/Hizmet Adı sütununu eşle"},
    "kalem.kategori":          {"label": "Kategori (malzeme grubu)", "base": "kalem",
                                "filled": "p.category_id IS NOT NULL",
                                "action": "Malzeme grubu sütununu yükle veya yapıştır"},
    "kalem.teslim_durumu":     {"label": "Teslim durumu", "base": "kalem", "filled": _dolu("oi.delivery_status"),
                                "action": "Sipariş dökümünde Teslim Durumu sütununu eşle"},
    "kalem.stok_giris_tarihi": {"label": "Stok giriş tarihi", "base": "kalem", "filled": _dolu("oi.stock_entry_date"),
                                "action": "Sipariş dökümünde Stok Giriş Tarihi sütununu eşle"},
    "kalem.fatura_durumu":     {"label": "Fatura durumu", "base": "kalem", "filled": _dolu("oi.invoice_status"),
                                "action": "Sipariş dökümünde Fatura Durumu sütununu eşle"},
    "kalem.fatura_tarihi":     {"label": "Fatura tarihi", "base": "kalem", "filled": _dolu("oi.invoice_date"),
                                "action": "Sipariş dökümünde Fatura Tarihi sütununu eşle"},
    "kalem.birim_fiyat":       {"label": "Birim fiyat", "base": "kalem", "filled": _dolu("oi.unit_price"),
                                "action": "Sipariş dökümünde Birim Fiyat sütununu eşle"},
    "siparis.tedarikci":       {"label": "Tedarikçi", "base": "siparis", "filled": "po.supplier_id IS NOT NULL",
                                "action": "Sipariş dökümünde Tedarikçi Adı sütununu eşle"},
    "siparis.onay_tarihi":     {"label": "Sipariş onay tarihi", "base": "siparis", "filled": _dolu("po.approval_date"),
                                "action": "Sipariş dökümünde Sipariş Onay Tarihi sütununu eşle"},
    # T24A: siparişin açıldığı belge tarihi (onaydan ayrı) — talep → sipariş, sipariş → onay süreleri
    "siparis.siparis_tarihi":  {"label": "Sipariş tarihi", "base": "siparis", "filled": _dolu("po.order_date"),
                                "action": "Sipariş dökümünde Sipariş Tarihi sütununu eşle"},
    "siparis.talep_tarihi":    {"label": "Talep tarihi", "base": "siparis", "filled": _dolu(talep_tarihi_sql(tj="tj")),
                                "action": "Talep dökümünü (Talep No ile) içeri aktar ya da sipariş dökümünde Talep Tarihi sütununu eşle"},
    "siparis.odeme_yontemi":   {"label": "Ödeme şekli", "base": "siparis", "filled": _dolu("po.payment_method"),
                                "action": "Sipariş dökümünde Ödeme Şekli sütununu eşle"},
    "siparis.odeme_kosulu":    {"label": "Ödeme koşulu (vade)", "base": "siparis", "filled": _dolu("po.payment_terms"),
                                "action": "Sipariş dökümünde Ödeme Koşulu (vade) sütununu eşle"},
    "teklif.fiyat":            {"label": "Teklif fiyatı", "base": "teklif", "filled": _dolu("q.price"),
                                "action": "Teklif listesinde Fiyat sütununu eşle"},
    "teklif.tedarikci":        {"label": "Teklif veren tedarikçi", "base": "teklif",
                                "filled": "q.supplier_id IS NOT NULL",
                                "action": "Teklif listesinde Tedarikçi Adı sütununu eşle"},
    "teklif.talep_no":         {"label": "Dahili sipariş / talep no", "base": "teklif",
                                "filled": _dolu("q.internal_req_no"),
                                "action": "Teklif listesinde Dahili Sipariş No sütununu eşle"},
    "cari.satir":              {"label": "Cari bakiye satırı", "base": "cari", "filled": "lb.id IS NOT NULL",
                                "action": "Borç/alacak (cari bakiye) listesini içeri aktar"},
    "siparis.onay_bilgisi":    {"label": "Onay bilgisi (onaylayan / zaman)", "base": "siparis",
                                "filled": _dolu("po.approval_info"),
                                "action": "Sipariş dökümünde Onay Bilgisi sütununu eşle"},
    "siparis.talep_eden":      {"label": "Talep eden", "base": "siparis", "filled": _dolu(talep_eden_sql(tj="tj")),
                                "action": "Talep dökümünü (Talep No ile) içeri aktar ya da sipariş dökümünde Talep Eden sütununu eşle"},
    "talep.satir":             {"label": "Talep satırı", "base": "talep", "filled": "r.id IS NOT NULL",
                                "action": "Talep dökümünü içeri aktar"},
    # Tur 13 kalem sütunları (şema sözleşmesi §1) — eskiden serbest alan olarak ölçülüyordu (katalog `serbest`)
    "kalem.soz_teslim_tarihi": {"label": "Söz verilen teslim tarihi", "base": "kalem", "filled": _dolu("oi.promised_date"),
                                "action": "Sipariş dökümünde Söz Verilen Teslim Tarihi (termin) sütununu eşle"},
    "kalem.fatura_tutari":     {"label": "Fatura tutarı", "base": "kalem", "filled": _dolu("oi.invoice_amount"),
                                "action": "Sipariş dökümünde Fatura Tutarı sütununu eşle"},
    # Tur 47 B: Canias fatura TUTARI vermez; fatura tutarı = fatura birim fiyatı × gelen miktar (fatura-farki raporu)
    "kalem.fatura_birim_fiyati": {"label": "Fatura birim fiyatı", "base": "kalem", "filled": _dolu("oi.invoice_unit_price"),
                                  "action": "Sipariş dökümünde Fatura Br.Fiyat sütununu eşle"},
    "kalem.fatura_no":         {"label": "Fatura no", "base": "kalem", "filled": _dolu("oi.invoice_no"),
                                "action": "Sipariş dökümünde Fatura No sütununu eşle"},
    "kalem.siparis_durumu":    {"label": "Sipariş durumu (açık/kapandı/iptal)", "base": "kalem",
                                "filled": _dolu("oi.line_status"),
                                "action": "Sipariş dökümünde Sipariş Durumu sütununu eşle"},
    "kalem.kapanma_tarihi":    {"label": "Kapanma / iptal tarihi", "base": "kalem", "filled": _dolu("oi.closed_date"),
                                "action": "Sipariş dökümünde Kapanma/İptal Tarihi sütununu eşle"},
}

# ─── Analiz tanımları — TEK YER (veri): analiz_katalogu.json ────────────────
# Veri kapsamı ekranının analizleri = katalogda `kapsam` taşıyanlar (Tur 5 E2b KAPI takip 1: ikinci liste yok).
# kapsam.alanlar: gereken alanlar (FIELDS anahtarı ya da 'alan:<registry anahtarı>').
# esik (analiz başına TEK alan, 0–1): her gereken alanın kapsamı bu oranın altındaysa analiz KISMİ; biri 0 ise KAPALI.
# Durum kuralı TEK fonksiyon (alan_durumu + analiz_durumu): Veri kapsamı (compute) ve Geniş analizler (katalog) aynı
# analiz için AYNI durumu verir (Tur 5 E2b düzeltme Y2). Genel eşik yok.
KATALOG_YOLU = os.path.join(os.path.dirname(__file__), "analiz_katalogu.json")


def katalog_yukle() -> Dict:
    with open(KATALOG_YOLU, encoding="utf-8") as f:
        return json.load(f)


def alan_durumu(filled: int, total: int, esik: float) -> str:
    """Tek alanın/sütunun durumu: hiç dolu değil → 'kapali'; dolu oranı eşiğin altında → 'kismi'; değilse 'acik'."""
    if not filled:
        return "kapali"
    return "kismi" if (filled / total if total else 0.0) < esik else "acik"


def analiz_durumu(durumlar) -> str:
    """Analizin durumu gereken alanların durumlarından: biri sütun kuralı yüzünden görünmüyor → 'kapsam_disi'
    (görünmeyen veri "kapalı / içeri aktar" değildir — Tur 5 F); biri kapalı → 'kapali'; biri kısmi → 'kismi';
    yoksa 'acik'."""
    durumlar = list(durumlar)
    for d in ("kapsam_disi", "kapali", "kismi"):
        if d in durumlar:
            return d
    return "acik"


def kapsam_analizleri(kat: Optional[Dict] = None) -> List[Dict]:
    kat = kat or katalog_yukle()
    return [{"key": a["key"], "title": a["baslik"], "threshold": a["esik"], "requires": a["kapsam"]["alanlar"]}
            for a in sorted((a for a in kat["analizler"] if "kapsam" in a), key=lambda a: a["kapsam"]["sira"])]


ANALYSES: List[Dict] = kapsam_analizleri()

# ─── Serbest kırılım boyutları ───────────────────────────────────────────────
# key: gruplama anahtarı (SQL ifadesi), label: gösterilen ad. Boş anahtar "(boş)" satırına düşer.
# İfadeler breakdown FROM'undaki takma adları kullanır: oi, po, c, s, p, pc.
from app.services.analytics.metrikler import para_birimi_sql as _pb_sql   # noqa: E402 (döngü yok: metrikler → filters)
_PB_KALEM = _pb_sql("po", "oi")
# Tur 77 P8: kapılı boyut STANDARD_DIMS'in parçasıdır; her sunan yer kapıya bakar (`tesis.boyut_acik`): `compute`, `_bd_dim`,
# rapor motoru `katalog`. Kapı kapalıyken seçiciye düşmez, ölçülmemiş veri tek "atanmamış" satırı olmaz.
KAPILI_DIMS: Dict[str, Dict[str, str]] = {
    "tesis": {"title": "Tesis", "key": "oi.tesis_id", "label": tesis_svc.tesis_etiket_sql("tes", "c"),
              "bos_etiket": tesis_svc.ATANMAMIS_ETIKET},
}
STANDARD_DIMS: Dict[str, Dict[str, str]] = {
    "firma":         {"title": "Firma", "key": "po.company_id", "label": "c.name"},
    "tedarikci":     {"title": "Tedarikçi", "key": "po.supplier_id", "label": "s.name"},
    "kategori":      {"title": "Kategori", "key": "p.category_id", "label": "pc.name"},
    "siparis_tipi":  {"title": "Sipariş tipi", "key": "NULLIF(TRIM(po.order_type), '')",
                      "label": "NULLIF(TRIM(po.order_type), '')"},
    "odeme_yontemi": {"title": "Ödeme şekli", "key": "NULLIF(TRIM(po.payment_method), '')",
                      "label": "NULLIF(TRIM(po.payment_method), '')"},
    # kur kuralıyla AYNI normalleştirme: TRY/TL/boş → 'TL'. T17C: TEK yardımcıdan, kalem (satır) düzeyi
    "para_birimi":   {"title": "Para birimi", "key": _PB_KALEM, "label": _PB_KALEM},
    "ay":            {"title": "Ay (dönem: sipariş tarihi, yoksa onay tarihi)", "key": "strftime('%Y-%m', po.donem_tarihi)",
                      "label": "strftime('%Y-%m', po.donem_tarihi)"},
    **KAPILI_DIMS,
}
# extra alanının hangi takma adla okunacağı (breakdown FROM'u ve kalem tabanı)
ENTITY_ALIAS = {"order_items": "oi", "purchase_orders": "po", "products": "p", "quotes": "q"}
ENTITY_BASE = {"order_items": "kalem", "products": "kalem", "purchase_orders": "siparis", "quotes": "teklif"}
BREAKABLE_ENTITIES = ("order_items", "purchase_orders", "products")
FIELD_PREFIX = "alan:"
_KEY_RE = re.compile(r"[a-z0-9_]{1,64}")


def extra_value_expr(entity: str, key: str) -> Tuple[str, List]:
    """extra JSON değeri → boşsa NULL olan metin ifadesi. Anahtar SQL'e GİRMEZ, JSON yolu parametredir."""
    if not _KEY_RE.fullmatch(key or ""):
        raise ValueError("gecersiz alan anahtari")
    alias = ENTITY_ALIAS[entity]
    return (f"NULLIF(TRIM(CAST(json_extract({alias}.extra, ?) AS TEXT)), '')", [f'$."{key}"'])


def registry(conn) -> List[Dict]:
    """field_registry'deki alanlar (yalnız içe aktarmada GERÇEKTEN görülmüş olanlar; anahtarı geçerli olanlar)."""
    return [dict(r) for r in conn.execute(
        "SELECT key, label, entity, source FROM field_registry ORDER BY entity, key")
        if _KEY_RE.fullmatch(r["key"] or "") and r["entity"] in ENTITY_ALIAS]


def _pct(filled: int, total: int) -> Optional[float]:
    return round(filled * 100.0 / total, 2) if total else None


def _measure_standard(conn, year, company_id) -> Tuple[Dict[str, Dict], Dict[str, Dict]]:
    """Her taban için TEK sorgu: toplam + her standart alanın dolu sayısı."""
    out, bases = {}, {}
    for base, spec in BASES.items():
        keys = [k for k, f in FIELDS.items() if f["base"] == base]
        where, params, how = base_filter(base, year, company_id)
        cols = ", ".join(f"COALESCE(SUM(CASE WHEN {FIELDS[k]['filled']} THEN 1 ELSE 0 END), 0) AS c{i}"
                         for i, k in enumerate(keys))
        r = conn.execute(f"SELECT COUNT(*) AS total, {cols} {spec['from']} {spec.get('olcum_join', '')} WHERE 1=1 {where}",
                         params).fetchone()
        total = r["total"]
        bases[base] = _kapsam_disi(base, {"label": spec["label"], "total": total, "filter": how})
        for i, k in enumerate(keys):
            filled = r[f"c{i}"]
            out[k] = _kapsam_disi(base, {"field": k, "label": FIELDS[k]["label"], "source": "standart", "base": base,
                                         "filled": filled, "total": total, "pct": _pct(filled, total),
                                         "action": BASES[base]["empty_action"] if total == 0 else FIELDS[k]["action"]})
    return out, bases


def _measure_registry(conn, year, company_id) -> List[Dict]:
    fields = registry(conn)
    out = []
    for f in fields:
        base = ENTITY_BASE[f["entity"]]
        expr, xparams = extra_value_expr(f["entity"], f["key"])
        where, params, _how = base_filter(base, year, company_id)
        from_sql = BASES[base]["from"]
        r = conn.execute(
            f"SELECT COUNT(*) AS total, COUNT({expr}) AS filled, COUNT(DISTINCT {expr}) AS distinct_values "
            f"{from_sql} WHERE 1=1 {where}", xparams + xparams + params).fetchone()
        breakable = f["entity"] in BREAKABLE_ENTITIES
        out.append(_kapsam_disi(base, {
            "field": FIELD_PREFIX + f["key"], "key": f["key"], "label": f["label"], "entity": f["entity"],
            "source": f["source"], "base": base, "filled": r["filled"], "total": r["total"],
            "pct": _pct(r["filled"], r["total"]), "distinct_values": r["distinct_values"],
            "breakdown_dim": (FIELD_PREFIX + f["key"]) if breakable else None,
            "action": (BASES[base]["empty_action"] if r["total"] == 0 else
                       f"'{f['label']}' sütununu içeren dökümü yükle veya yapıştır"),
        }))
    return out


def _alan_olcumu(by_ref: Dict[str, Dict], ref: str) -> Dict:
    f = by_ref.get(ref)
    if f is None:   # tanımda anılan ama hiç görülmemiş serbest alan → kapsam 0
        label = ref[len(FIELD_PREFIX):] if ref.startswith(FIELD_PREFIX) else ref
        f = {"field": ref, "label": label, "source": "serbest", "base": None, "filled": 0,
             "total": 0, "pct": None, "action": f"'{label}' sütununu yükle veya yapıştır"}
    return f


def _gereken_alanlar(by_ref: Dict[str, Dict], requires: List[str], esik: float) -> List[Dict]:
    return [{k: f[k] for k in ("field", "label", "source", "base", "filled", "total", "pct")}
            | {"status": "kapsam_disi" if f.get("kapsam_disi") else alan_durumu(f["filled"], f["total"], esik),
               "action": f["action"]}
            | ({"kapsam_disi": f["kapsam_disi"]} if f.get("kapsam_disi") else {})
            for f in (_alan_olcumu(by_ref, ref) for ref in requires)]


def compute(conn, year: Optional[int] = None, company_id: Optional[int] = None) -> Dict:
    std, bases = _measure_standard(conn, year, company_id)
    free = _measure_registry(conn, year, company_id)
    by_ref = dict(std)
    by_ref.update({f["field"]: f for f in free})

    analyses = []
    summary = {"acik": 0, "kismi": 0, "kapali": 0}
    for a in ANALYSES:
        req = _gereken_alanlar(by_ref, a["requires"], a["threshold"])
        status = analiz_durumu(r["status"] for r in req)
        closed = [r for r in req if r["status"] == "kapali"]
        partial = sorted((r for r in req if r["status"] == "kismi"), key=lambda r: r["pct"] or 0)
        action = (None if status == "kapsam_disi" else closed[0]["action"] if closed
                  else partial[0]["action"] if partial else None)
        summary[status] = summary.get(status, 0) + 1   # "kapsam_disi" anahtarı yalnız kural altında doğar
        disi = [r for r in req if r.get("kapsam_disi")]
        analyses.append({"key": a["key"], "title": a["title"], "status": status,
                         "threshold_pct": round(a["threshold"] * 100, 2), "requires": req, "action": action}
                        | ({"kapsam_disi": disi[0]["kapsam_disi"]} if disi else {}))

    dims = [{"dim": k, "title": d["title"], "source": "standart"} for k, d in STANDARD_DIMS.items() if k not in KAPILI_DIMS]
    if tesis_svc.boyut_acik(conn):
        dims += [{"dim": k, "title": d["title"], "source": "standart"} for k, d in KAPILI_DIMS.items()]
    dims += [{"dim": f["breakdown_dim"], "title": f["label"], "source": f["source"]}
             for f in free if f["breakdown_dim"]]
    return {
        "analyses": analyses,
        "summary": summary,
        "fields": free,
        "breakdown_dims": dims,
        "basis": {
            "period": {"year": year, "company_id": company_id},
            "bases": bases,
            "standard_fields": list(std.values()),
            "rule": "kapali = gereken alanlardan biri hic dolu degil; kismi = biri esigin altinda"
                    + ("; kapsam_disi = veri yetkiniz (sutun kurali) bu kayitlari kapsamiyor, kapali degil"
                       if kapsam_disi_durumu("teklif") else ""),
            "registry_fields": len(free),
        },
    }


# ─── Analiz kataloğu (Tur 5 E2b — Geniş analizler + Veri yol haritası) ───────
# TEK veri dosyası: analiz_katalogu.json (analiz → gereken sütunlar → ekran). Sütun durumu burada GERÇEK veriyle
# ölçülür (tahmin yok); olgunluk paydası katalogdaki analiz sayısıdır. ERP alan adları örnektir (dosyada ve ekranda).
ONCELIKLI_N = 4


SUTUN_DURUMU = {"kapali": "yok", "kismi": "kismi", "acik": "var", "kapsam_disi": "kapsam_disi"}
ANALIZ_DURUMU = {"kapali": "kilitli", "kismi": "kismi", "acik": "acik",     # ekran adı (Veri kapsamı 'kapali' der)
                 "kapsam_disi": "kapsam_disi"}    # yalnız sütun kuralı altında: görünmeyen veri "yok/kilitli" değil


def _olc_ozel(conn, ad: str, year, company_id) -> Dict:
    from app.services.analytics import metrikler as M
    if ad == "kalem_birim":
        where, params, _ = base_filter("kalem", year, company_id)
        r = conn.execute(f"SELECT COUNT(*) AS total, COALESCE(SUM(CASE WHEN {M.birim_sql()} != '' THEN 1 ELSE 0 END), 0) "
                         f"AS filled {BASES['kalem']['from']} WHERE 1=1 {where}", params).fetchone()
        return {"filled": r["filled"], "total": r["total"],
                "olcu": "birim kuralına uyan (harf içeren) ölçü birimi dolu kalem"}
    if ad == "onceki_yil":
        # yıl süzgeci UYGULANMAZ: soru "veride birden çok yıl var mı"
        where, params = po_filter(None, company_id)
        yillar = [r[0] for r in conn.execute(
            f"SELECT DISTINCT strftime('%Y', po.donem_tarihi) FROM purchase_orders po "
            f"WHERE po.donem_tarihi IS NOT NULL {where} ORDER BY 1", params) if r[0]]
        return {"filled": 1 if len(yillar) >= 2 else 0, "total": 1,
                "olcu": f"verideki yıllar: {', '.join(yillar) or 'yok'} (en az 2 yıl gerekir)"}
    if ad == "teklif_vkn_no":
        # Tur 94-C: teklif dökümündeki VKN standart alandır (içe aktarma tedarikçi kaydına yazar: suppliers.vkn) — serbest
        # alan olarak aranırsa hiç bulunmaz, analiz kilitli kalırdı. Dolu = teklifin tedarikçisinde GEÇERLİ VKN (yer tutucu
        # ve sağlamasız sayılmaz — suppliers._kimlik ile aynı ölçüt) VE teklif no (rfq_no) dolu.
        from app.services.kimlik import vkn_gecerli_mi
        where, params, _ = base_filter("teklif", year, company_id)
        rs = conn.execute(f"SELECT s.vkn AS vkn, COUNT(*) AS n, COALESCE(SUM(CASE WHEN {_dolu('q.rfq_no')} THEN 1 ELSE 0 "
                          f"END), 0) AS no_dolu {BASES['teklif']['from']} LEFT JOIN suppliers s ON s.id = q.supplier_id "
                          f"WHERE 1=1 {where} GROUP BY s.vkn", params).fetchall()
        return {"filled": sum(r["no_dolu"] for r in rs if vkn_gecerli_mi(r["vkn"])), "total": sum(r["n"] for r in rs),
                "olcu": "geçerli tedarikçi VKN'si ve teklif no'su dolu teklif satırı"}
    if ad == "grup_vkn_eslesme":
        # Tur 94-C: grup içi alım (analytics/grup_ici.py) grup VKN listesi (Ayarlar) + sipariş tedarikçisinin VKN'siyle
        # hesaplanır; serbest alan aranmaz. Liste boşsa ölçülemez (0). Dolu = VKN'si olan sipariş tedarikçisi.
        from app.services import grup_vkn
        where, params = po_filter(year, company_id)
        teds = conn.execute(f"SELECT DISTINCT s.id, s.vkn FROM purchase_orders po JOIN suppliers s ON s.id = po.supplier_id "
                            f"WHERE 1=1 {where}", list(params)).fetchall()
        liste = grup_vkn.liste_anahtarlari(conn)
        if not liste:
            return {"filled": 0, "total": len(teds), "olcu": "grup VKN listesi girilmemiş (Ayarlar)"}
        return {"filled": sum(1 for t in teds if grup_vkn.anahtar(t[1])), "total": len(teds),
                "olcu": f"grup VKN listesi ({len(liste)}) · VKN'si dolu sipariş tedarikçisi"}
    raise ValueError(ad)


def _gizli_serbest_alan(conn, key: str) -> Optional[Dict]:
    """Sütun kuralı altında gölge alan kaydında (database.firma_gorunumleri_sql) görünmeyen serbest alanın kapsam dışı
    durumu YALNIZ alan kaydının taban METADATASINDAN (field_registry.entity → taban → kayıt türü) belirlenir; gizli
    kayıtlara BAKILMAZ (KAPI, denetim D2: 1 bit de olsa sızıntı). Taban bilinmiyorsa ya da kapsam içindeyse None
    (alan kural altında listelenmez / görünen ölçüm geçerli). Kural yoksa None."""
    if not _KEY_RE.fullmatch(key or ""):
        return None
    r = conn.execute("SELECT entity FROM main.field_registry WHERE key=?", (key,)).fetchone()
    base = ENTITY_BASE.get(r[0]) if r else None
    return kapsam_disi_durumu(BASE_KAPSAM_TURU[base]) if base in BASE_KAPSAM_TURU else None


def _kapsam_disi_sutun(c: Dict, kd: Dict, sutun_esik: Dict[str, float]) -> Dict:
    """Sütun kuralı altında HİÇ görünmeyen tabana dayanan katalog sütunu: "yok / yükle" DEĞİL, kapsam dışı (Tur 5 F)."""
    return {
        "key": c["key"], "label": c["label"], "adim": c["adim"], "zorluk": c.get("zorluk"),
        "durum": SUTUN_DURUMU["kapsam_disi"], "filled": None, "total": None, "pct": None,
        "esik_pct": round(sutun_esik.get(c["key"], 1.0) * 100, 2), "olcu": kd["neden"],
        "ozet": c.get("ozet"), "erp": c.get("erp"), "kapsam_disi": kd,
    }


HESAP_YOK_NEDENI = "sütun var, analiz bu sürümde yok"


def katalog(conn, year: Optional[int] = None, company_id: Optional[int] = None) -> Dict:
    kat = katalog_yukle()
    std, bases = _measure_standard(conn, year, company_id)
    free = _measure_registry(conn, year, company_id)
    reg = {f["key"]: f for f in free}
    by_ref = dict(std)
    by_ref.update({f["field"]: f for f in free})
    # Sütunun eşiği = onu gerektiren analizlerin en yükseği ("var" = hiçbir analizi eşiğin altında bırakmıyor)
    sutun_esik: Dict[str, float] = {}
    for a in kat["analizler"]:
        for k in a["sutunlar"]:
            sutun_esik[k] = max(sutun_esik.get(k, 0.0), float(a["esik"]))

    sutunlar = {}
    for c in kat["sutunlar"]:
        o = c["olcum"]
        olcu, filled, total = "standart şemada sütun yok", 0, 0
        # Sütun kuralı altında HİÇ görünmeyen tabana dayanan sütun "yok / yükle" DEĞİL, kapsam dışı (Tur 5 F);
        # kural yoksa None → davranış AYNEN
        kd = next((f["kapsam_disi"] for f in ([std[a] for a in o.get("alanlar", [])]
                                             + ([bases[o["taban"]]] if "taban" in o else []))
                   if f.get("kapsam_disi")), None)
        if kd:
            sutunlar[c["key"]] = _kapsam_disi_sutun(c, kd, sutun_esik)
            continue
        if "alanlar" in o:
            fs = [std[a] for a in o["alanlar"]]
            en_az = min(fs, key=lambda f: (f["filled"] / f["total"]) if f["total"] else 0)
            filled, total = en_az["filled"], en_az["total"]
            olcu = "en düşük kapsamlı alan: " + en_az["label"]
        elif "ozel" in o:
            m = _olc_ozel(conn, o["ozel"], year, company_id)
            filled, total, olcu = m["filled"], m["total"], m["olcu"]
        elif "taban" in o:
            filled = total = bases[o["taban"]]["total"]
            olcu = f"{bases[o['taban']]['label']} sayısı"
        # Serbest/tanınan alan olarak içe aktarılmışsa ölçülür (evrensel sütunlar — adı değil içeriği tanınır).
        # Sütun kuralı altında görünmeyen tabandaki (teklif/talep/cari) serbest alan ölçülemez (None): görünen hiçbir
        # ölçüm bir şey bulmadıysa sütun "yok" DEĞİL kapsam dışıdır (Tur 5 entegre denetim D2)
        kd_serbest = None
        for k in o.get("serbest", []):
            f = reg.get(k)
            if f is None:
                kd_serbest = kd_serbest or _gizli_serbest_alan(conn, k)
            elif f.get("kapsam_disi"):
                kd_serbest = kd_serbest or f["kapsam_disi"]
            elif f["filled"] > filled:
                filled, total, olcu = f["filled"], f["total"], f"serbest alan: {f['label']}"
        if kd_serbest and not filled:
            sutunlar[c["key"]] = _kapsam_disi_sutun(c, kd_serbest, sutun_esik)
            continue
        es = sutun_esik.get(c["key"], 1.0)
        sutunlar[c["key"]] = {
            "key": c["key"], "label": c["label"], "adim": c["adim"], "zorluk": c.get("zorluk"),
            "durum": SUTUN_DURUMU[alan_durumu(filled, total, es)], "filled": filled, "total": total,
            "pct": round(filled * 100.0 / total, 2) if total else None, "esik_pct": round(es * 100, 2),
            "olcu": olcu, "ozet": c.get("ozet"), "erp": c.get("erp"),
        }

    analizler = []
    for a in kat["analizler"]:
        es = float(a["esik"])
        sd = {k: ("kapsam_disi" if sutunlar[k].get("kapsam_disi") else
                  alan_durumu(sutunlar[k]["filled"], sutunlar[k]["total"], es)) for k in a["sutunlar"]}
        eksik_alan = []
        if "kapsam" in a:
            # Veri kapsamında da görünen analiz: durum AYNI ölçümden (gereken alanlar) ve AYNI fonksiyondan
            req = _gereken_alanlar(by_ref, a["kapsam"]["alanlar"], es)
            durum = analiz_durumu(r["status"] for r in req)
            eksik_alan = [r["label"] for r in req if r["status"] not in ("acik", "kapsam_disi")]
        else:
            durum = analiz_durumu(sd.values())
        # T12C: sütun var (ya da kısmi) ama analizin hesabı bu sürümde yazılmadıysa (katalog 'hesap_yok') kilit AÇILMAZ —
        # "açık" demek pano yalanı olur. Sütun durumu yine gerçek ölçümdür; yalnız analiz kilitli kalır ve nedeni söylenir
        kilit_nedeni = None
        if a.get("hesap_yok") and durum in ("acik", "kismi"):
            durum, kilit_nedeni = "kapali", HESAP_YOK_NEDENI
        # Açık analizi hiçbir sütun "bekletmez" (yol haritası yalnız açık olmayan analizi sayar); kapsam dışı sütun
        # "yüklenecek eksik" değildir (veri yetkisi, Tur 5 F)
        eksik = [] if durum == "acik" else [k for k in a["sutunlar"] if sd[k] not in ("acik", "kapsam_disi")]
        disi = next((sutunlar[k]["kapsam_disi"] for k in a["sutunlar"] if sd[k] == "kapsam_disi"), None)
        analizler.append({"key": a["key"], "baslik": a["baslik"], "durum": ANALIZ_DURUMU[durum],
                          "esik_pct": round(es * 100, 2), "ekranlar": a["ekranlar"], "sutunlar": a["sutunlar"],
                          "eksik": eksik, "eksik_alan": eksik_alan}
                         | ({"kapsam_disi": disi} if durum == "kapsam_disi" and disi else {})
                         | ({"kilit_nedeni": kilit_nedeni} if kilit_nedeni else {})
                         # T12D: hesabı bu sürümde yazılmamış analiz sütun eklemekle AÇILMAZ — yol haritası onu
                         # "sütun eklenirse açılır" diye saymaz, ayrı sayar (sütun durumundan bağımsız işaret)
                         | ({"hesap_yok": True} if a.get("hesap_yok") and durum != "acik" else {}))

    for c in sutunlar.values():
        acar = [a for a in analizler if c["key"] in a["eksik"] and not a.get("hesap_yok")]
        c["analiz"] = len(acar)
        c["analizler"] = [a["baslik"] for a in acar]
        c["ekranlar"] = sorted({e for a in acar for e in a["ekranlar"]})
        c["ekran"] = len(c["ekranlar"])
        c["oncelik"], c["oncelikli"] = None, False
    eksik = sorted((c for c in sutunlar.values() if c["durum"] not in ("var", "kapsam_disi")),
                   key=lambda c: (-c["analiz"], -c["ekran"], c["zorluk"] or 9, c["label"]))
    for i, c in enumerate(eksik, 1):
        c["oncelik"] = i
        c["oncelikli"] = i <= ONCELIKLI_N

    adimlar, siradaki = [], None
    for ad in sorted(kat["adimlar"], key=lambda x: x["no"]):
        cs = [c for c in sutunlar.values() if c["adim"] == ad["key"]]
        if all(c["durum"] in ("var", "kapsam_disi") for c in cs):
            durum = "tamam"
        elif siradaki is None:
            durum, siradaki = "siradaki", ad["key"]
        else:
            durum = "bekliyor"
        adimlar.append({**ad, "durum": durum, "sutun": len(cs),
                        "eksik_sutun": sum(1 for c in cs if c["durum"] not in ("var", "kapsam_disi"))})

    n = len(analizler)
    acik = sum(1 for a in analizler if a["durum"] == "acik")
    kismi = sum(1 for a in analizler if a["durum"] == "kismi")
    disi = sum(1 for a in analizler if a["durum"] == "kapsam_disi")
    # T12D: hesabı yazılmamış (katalog 'hesap_yok') kilitli analiz — sütun eklense de açılmaz; kapsam dışı ile çakışmaz
    hesap_yok = sum(1 for a in analizler if a.get("hesap_yok") and a["durum"] not in ("acik", "kapsam_disi"))
    return {
        "adimlar": adimlar,
        "sutunlar": [sutunlar[c["key"]] for c in kat["sutunlar"]],
        "eksik_sutunlar": [c["key"] for c in eksik],
        "analizler": analizler,
        "ozet": {"toplam": n, "acik": acik, "kismi": kismi, "kilitli": n - acik - kismi - disi,
                 **({"kapsam_disi": disi} if disi else {}),   # anahtar yalnız sütun kuralı altında doğar
                 "olgunluk_pct": round(acik * 100.0 / n, 1) if n else None,
                 # kapsam dışı analiz sütun eklemekle açılmaz → "eklenirse açılır" sayısına girmez (denetim O3)
                 # hesabı yazılmamış analiz de sütun eklemekle açılmaz → ayrı sayı "hesap_yok" (T12D)
                 "eksik_sutun": len(eksik), "acilacak_analiz": n - acik - disi - hesap_yok, "hesap_yok": hesap_yok,
                 "sonraki": eksik[0]["key"] if eksik else None},
        "ornekler": kat.get("ornekler", []),
        "basis": {
            "period": {"year": year, "company_id": company_id},
            "kaynak": f"app/services/analiz_katalogu.json (sürüm {kat.get('surum')})",
            "olgunluk": "açık analiz / katalogdaki analiz sayısı (kısmi açık sayılmaz)",
            "durum_kurali": ("eşik analiz başına (katalog 'esik'; genel eşik yok) · analiz: gereken alanlardan/sütunlardan "
                             "biri hiç dolu değilse kilitli, biri eşiğin altındaysa kısmi · Veri kapsamında da görünen "
                             "analizin durumu oradakiyle aynı ölçüm ve aynı kural · sütun: onu gerektiren analizlerin en "
                             "yüksek eşiğine göre var / kısmi / yok"),
            "erp_alan_adlari": "örnek — ERP sürümüne ve özelleştirmeye göre değişir, ERP yöneticinizle teyit edin",
            "ornekler": "ornekler bölümündeki sayılar uydurma gösterim verisidir (gerçek değil)",
            "bases": bases,
        },
    }
