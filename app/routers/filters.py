"""
Gelişmiş süzgeç çubuğu (Tur 5 D) — süzgeçlenebilir alanlar, değer listesi, süzgeçli kayıt sayısı.

Süzgecin kendisi `?f=alan:değer1|değer2` parametresidir ve TÜM veri uçlarında `app.filters.po_filter`
(ve sipariş listesi/Excel: `orders_where`) üzerinden uygulanır; bu router yalnız seçiciyi besler.
Kurallar (mesaj5 "Kurallar"): alanlar arası VE, alan içinde VEYA; "(boş)" ayrı kova; değeri olmayan alan
listelenmez. Sayımlar mevcut firma/yıl + FİRMA YETKİSİ (gölge görünümler + po_filter) kapsamındadır —
kısıtlı kullanıcı görmediği değeri listede görmez, sayısı da sızmaz.
"""
from typing import Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query

from app.database import get_db
from app.filters import (ALAN_ONEK, SERBEST_DUZEY, STANDART_ALANLAR, AlanSuzgeci, KisiIzniYok, aktif_alanlar,
                         aktif_secim, alan_ifadesi, alan_suzgecleri_coz, kimlik_alani_mi, kisi_alani_mi, kisi_izni, menu_turu,
                         menude_mi, po_filter, sozluk)
from app.services.tesis import boyut_acik

router = APIRouter()

BASKIN_ESIK = 0.9          # tek değer bu oranı aşarsa "baskın değer" notu
DEGER_SINIRI = 2000        # değer listesinin en çok satırı (fazlası `truncated`)

_KALEM_FROM = ("FROM purchase_orders po LEFT JOIN order_items oi ON oi.order_id = po.id "
               "LEFT JOIN products p ON p.id = oi.product_id")
_BIRIM = {"siparis": "sipariş", "kalem": "kalem"}


def _pct(n: int, total: int) -> Optional[float]:
    return round(n * 100.0 / total, 2) if total else None


def _registry(conn) -> List[Dict]:
    """İsteğin görebildiği (gölge görünüm) sipariş/kalem/ürün serbest alanları."""
    from app.services.capabilities import registry
    return [f for f in registry(conn) if f["entity"] in SERBEST_DUZEY]


def _tek(conn, field: str) -> AlanSuzgeci:
    """Alan adını doğrular (beyaz liste / isteğin kaydı) → boş süzgeç nesnesi. Geçersiz → 400."""
    try:
        # Tur 47-L: kişi izni AÇIKÇA verilir → "kendi adıyla süzme" istisnası değer/alan listesine uygulanmaz (yer tutucu
        # değer kullanıcının adına denk gelse de satınalmacı listesi izinsiz açılmaz)
        # kimlik alanı yer tutucusu `1`: `tesis` yalnız kanonik pozitif kimlik kabul eder (`0` geçersiz)
        return alan_suzgecleri_coz(conn, [field + ":x" if not kimlik_alani_mi(field) else field + ":1"],
                                   kisi=kisi_izni())[0]
    except KisiIzniYok:
        raise HTTPException(403, "Bu süzgeç alanı profilinize açık değil")      # Tur 45-C: kişi alanı, ekip.kisi
    except ValueError as e:
        raise HTTPException(400, f"Süzgeç alanı geçersiz: {e}")


def _say(conn, year, company_id, alanlar) -> int:
    flt, fp = po_filter(year, company_id, alanlar=tuple(alanlar))
    return conn.execute(f"SELECT COUNT(*) FROM purchase_orders po WHERE 1=1 {flt}", fp).fetchone()[0]


def _ozet(conn, s: AlanSuzgeci) -> Dict:
    from app.filters import alan_suzgec_ozeti
    lbl = _etiket(conn, s.alan)
    vals = list(s.degerler)
    if kimlik_alani_mi(s.alan) and vals:
        adlar = _kimlik_adlari(conn, s.alan, [int(v) for v in vals])
        vals_lbl = [adlar.get(int(v), v) for v in vals]
    else:
        # Kod sözlüğü (Tur 5 F): çipte ad; kod `values`'ta kalır. Tur 38 (detektör bulgusu): süzgeç değeri kullanıcının
        # YAZDIĞI metindir — adı yalnız kapsamında GÖRÜNEN kodun verilir; görmediği kodun adı (ör. f=firma_kodu:<B>)
        # sözlükten öğrenilmez, çipte yazdığı kod kalır.
        sz = _gorunen_adlar(conn, s, vals)
        vals_lbl = [sz.get(v, v) for v in vals]
    return {"field": s.alan, "label": lbl, "values": list(s.degerler), "value_labels": vals_lbl,
            "empty": s.bos, "level": s.duzey, "text": next(iter(alan_suzgec_ozeti([s], conn).values()))}


def _gorunen_adlar(conn, s: AlanSuzgeci, kodlar) -> Dict[str, str]:
    """{kod: sözlük adı} — yalnız isteğin kapsamında (gölge görünümler) en az bir siparişte geçen kodlar."""
    sz = sozluk(conn, s.alan).get(s.alan, {})
    aday = sorted({k for k in kodlar if k in sz})
    if not aday:
        return {}
    e, xp = alan_ifadesi(s)
    kaynak = "FROM purchase_orders po" if s.duzey == "siparis" else _KALEM_FROM
    yer = ",".join("?" * len(aday))
    gorunen = {r[0] for r in conn.execute(
        f"SELECT DISTINCT v FROM (SELECT {e} AS v {kaynak}) WHERE v IN ({yer})", xp + aday)}
    return {k: sz[k] for k in aday if k in gorunen}


def _etiket(conn, alan: str) -> str:
    if alan.startswith(ALAN_ONEK):
        r = conn.execute("SELECT label FROM field_registry WHERE key = ?", (alan[len(ALAN_ONEK):],)).fetchone()
        return r[0] if r else alan[len(ALAN_ONEK):]
    return STANDART_ALANLAR[alan]["label"]


def _kimlik_adlari(conn, alan: str, ids: List[int]) -> Dict[int, str]:
    out: Dict[int, str] = {}
    sql = STANDART_ALANLAR[alan]["etiket"]
    for i in range(0, len(ids), 500):
        parca = ids[i:i + 500]
        for r in conn.execute(sql.format(ids=",".join("?" * len(parca))), parca):
            out[r[0]] = r[1]
    return out


@router.get("/fields")
def list_fields(year: Optional[int] = None, company_id: Optional[int] = None):
    """Süzgeçlenebilir alanlar: tanınan (standart) + serbest (içeri aktarılan `extra`). Doluluk ve farklı
    değer sayısı firma/yıl + DİĞER aktif alan süzgeçleri (`?f=`) kapsamında ölçülür — değer listesiyle (/values) AYNI
    kural: alanın kendi süzgeci kendi sayımını daraltmaz. Tur 90-A (karar: "kendini seçince alakasız süzgeçler de
    geliyor"): eskiden alan süzgeçleri hiç uygulanmıyordu; "Benim verilerim" açıkken menü bütün satınalmacıların
    alanlarını ve değer sayılarını gösteriyordu. `?f=` verilmezse sonuç birebir eskisi (alan geçerlilik listesi).
    Seçim (`?secim=`) varken alan süzgeci veri uçlarında uygulanmaz → burada da uygulanmaz.
    Değeri olmayan alan listelenmez (`hidden_empty`: alan + ad — geçerli ama bu kapsamda boş)."""
    conn = get_db()
    try:
        aktif = () if aktif_secim() is not None else tuple(aktif_alanlar())
        suzulen = {s.alan for s in aktif}

        def kapsam(alan: Optional[str]):
            """Alanın ölçüldüğü süzgeç: kendi süzgeci hariç diğer aktif süzgeçler (/values ile aynı)."""
            return tuple(x for x in aktif if x.alan != alan) if alan in suzulen else aktif

        out, bos = [], []
        for duzey in ("siparis", "kalem"):
            # 36-C: bağlantı süzgeci menüde yok · 46-A: para/tarih menüde (Mesaj 34; `tur` işaretiyle) · kişi alanı
            # yalnız `ekip.kisi` izniyle — izinsizde hidden_empty'de de yok (varlığı sızmaz)
            keys = [k for k, s in STANDART_ALANLAR.items() if s["duzey"] == duzey and menude_mi(k)
                    and (kisi_izni() or not kisi_alani_mi(k))]
            frm = ("FROM purchase_orders po" if duzey == "siparis" else
                   "FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                   "LEFT JOIN products p ON p.id = oi.product_id")
            # süzgeci olmayan alanlar tek sorguda; süzgeçli her alan kendi süzgeci hariç ayrı sorguda
            gruplar: Dict[Optional[str], List[str]] = {}
            for k in keys:
                gruplar.setdefault(k if k in suzulen else None, []).append(k)
            olcum: Dict[str, tuple] = {}
            for g, ks in gruplar.items():
                # kalem düzeyinde yalnız süzgece uyan kalemler ölçülür (Özet = Pareto ile aynı kalem kapsamı)
                flt, fp = po_filter(year, company_id, alanlar=kapsam(g), kalem="oi" if duzey == "kalem" else None)
                cols, params = [], []
                for i, k in enumerate(ks):
                    e, xp = alan_ifadesi(AlanSuzgeci(k, (), False, duzey))
                    cols.append(f"COUNT({e}) AS f{i}, COUNT(DISTINCT {e}) AS d{i}")
                    params += xp + xp
                r = conn.execute(f"SELECT COUNT(*) AS total, {', '.join(cols)} {frm} WHERE 1=1 {flt}",
                                 params + fp).fetchone()
                for i, k in enumerate(ks):
                    olcum[k] = (r["total"], r[f"f{i}"], r[f"d{i}"])
            for k in keys:
                total, filled, farkli = olcum[k]
                item = {"field": k, "label": STANDART_ALANLAR[k]["label"], "group": "taninan", "level": duzey,
                        "tur": menu_turu(k), "unit": _BIRIM[duzey], "filled": filled, "total": total,
                        "pct": _pct(filled, total), "distinct_values": farkli}
                (out if item["distinct_values"] else bos).append(item)
        for f in _registry(conn):
            if not kisi_izni() and kisi_alani_mi(ALAN_ONEK + f["key"]):
                continue                                   # kişi adı taşıyan serbest sütun: izinsizde yok
            s = AlanSuzgeci(ALAN_ONEK + f["key"], (), False, SERBEST_DUZEY[f["entity"]], f["entity"])
            e, xp = alan_ifadesi(s)
            frm = ("FROM purchase_orders po" if s.duzey == "siparis" else
                   "FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                   "LEFT JOIN products p ON p.id = oi.product_id")
            flt, fp = po_filter(year, company_id, alanlar=kapsam(s.alan), kalem="oi" if s.duzey == "kalem" else None)
            r = conn.execute(f"SELECT COUNT(*) AS total, COUNT({e}) AS filled, COUNT(DISTINCT {e}) AS d "
                             f"{frm} WHERE 1=1 {flt}", xp + xp + fp).fetchone()
            item = {"field": s.alan, "label": f["label"], "group": "serbest", "level": s.duzey,
                    "tur": menu_turu(s.alan), "unit": _BIRIM[s.duzey], "filled": r["filled"], "total": r["total"],
                    "pct": _pct(r["filled"], r["total"]), "distinct_values": r["d"]}
            (out if item["distinct_values"] else bos).append(item)
    finally:
        conn.close()
    return {
        "fields": out,
        "hidden_empty": [{"field": b["field"], "label": b["label"]} for b in bos],
        "basis": {"period": {"year": year, "company_id": company_id},
                  "rule": "doluluk ve farkli deger sayisi firma/yil + diger aktif alan suzgecleri kapsaminda (alanin "
                          "kendi suzgeci kendini daraltmaz; secim varken alan suzgeci yok); degeri olmayan alan listelenmez",
                  "other_filters": [s.alan for s in aktif],
                  "level": "siparis alani siparis basina, kalem alani kalem basina olculur"},
    }


@router.get("/values")
def list_values(field: str = Query(..., max_length=80, description="alan adı ya da alan:<anahtar>"),
                year: Optional[int] = None, company_id: Optional[int] = None,
                limit: int = Query(500, ge=1, le=DEGER_SINIRI)):
    """Bir alanın değerleri + SİPARİŞ sayısı: mevcut firma/yıl + DİĞER aktif süzgeçlerle (alanın kendi
    süzgeci sayımı daraltmaz). "(boş)" ayrı kova (`empty`), hiçbir değere katılmaz. `label`: kod sözlüğündeki ad
    (Tur 5 F; yoksa ham değer), kimlik alanlarında kayıt adı; `value` her zaman koddur. Tur 77: `boyut_kapisi` taşıyan alan
    kapı kapalıyken (`tesis.boyut_acik`) değer ve "(boş)" kovası vermez, yanıt biçimi ve dayanak aynı kalır."""
    conn = get_db()
    try:
        s = _tek(conn, field)
        if STANDART_ALANLAR.get(s.alan, {}).get("gizli"):
            # Tur 37-B: bağlantı süzgeci (menüde yok) değer listesi vermez — ağaç süzgecinin yaprak sayımı yanıltır
            raise HTTPException(400, f"Süzgeç alanı '{s.alan}' değer listesi vermez: yalnız bağlantı süzgecidir "
                                     "(menüde listelenmez); değer listesi için 'kategori' alanını kullanın")
        diger = tuple(x for x in aktif_alanlar() if x.alan != s.alan)
        flt, fp = po_filter(year, company_id, alanlar=diger)
        total = conn.execute(f"SELECT COUNT(*) FROM purchase_orders po WHERE 1=1 {flt}", fp).fetchone()[0]
        e, xp = alan_ifadesi(s)
        if s.duzey == "siparis":
            q = f"SELECT {e} AS v, COUNT(*) AS n FROM purchase_orders po WHERE 1=1 {flt} GROUP BY v"
        else:
            q = f"SELECT {e} AS v, COUNT(DISTINCT po.id) AS n {_KALEM_FROM} WHERE 1=1 {flt} GROUP BY v"
        kapali = STANDART_ALANLAR.get(s.alan, {}).get("boyut_kapisi") and not boyut_acik(conn)
        rows = [] if kapali else conn.execute(q, xp + fp).fetchall()
        empty_n = next((r["n"] for r in rows if r["v"] is None), 0)
        dolu = sorted(((r["v"], r["n"]) for r in rows if r["v"] is not None), key=lambda t: (-t[1], str(t[0])))
        # kimlik alanında ad; metin alanında kod sözlüğü adı (Tur 5 F) — yalnız listede GÖRÜNEN kodların adı
        adlar = (_kimlik_adlari(conn, s.alan, [int(v) for v, _ in dolu[:limit]]) if kimlik_alani_mi(s.alan)
                 else sozluk(conn, s.alan).get(s.alan, {}))
        values = [{"value": str(v), "label": adlar.get(v, str(v)) if adlar else str(v), "count": n,
                   "share": round(n / total, 4) if total else None} for v, n in dolu[:limit]]
        dominant = None
        if values and total and values[0]["count"] / total >= BASKIN_ESIK and len(dolu) + (1 if empty_n else 0) > 1:
            dominant = {"value": values[0]["value"], "label": values[0]["label"], "share": values[0]["share"]}
        label = _etiket(conn, s.alan)
        diger_ozet = [_ozet(conn, x) for x in diger]
    finally:
        conn.close()
    return {
        "field": s.alan, "label": label, "level": s.duzey, "unit": "sipariş", "total": total,
        "values": values, "empty": {"count": empty_n, "share": round(empty_n / total, 4) if total else None},
        "distinct_values": len(dolu), "truncated": len(dolu) > limit,
        "dominant": dominant, "dominant_threshold": BASKIN_ESIK,
        "basis": {"period": {"year": year, "company_id": company_id}, "other_filters": diger_ozet,
                  "count_rule": ("sipariş sayısı; kalem alanında bir sipariş birden çok değerde sayılabilir "
                                 "(kalemi olmayan sipariş '(boş)' kovasında)" if s.duzey == "kalem" else
                                 "sipariş sayısı; her sipariş tek kovada"),
                  "label_rule": "etiket = kod sozlugundeki ad (yoksa ham deger); kimlik alaninda kayit adi"},
    }


def _kalem_tutar(conn, year, company_id, alanlar) -> Dict:
    """Tur 46-A (KAPI sözleşme eki, Benim verilerim bandı): süzgeçli siparişlerin iptal dışı KALEM sayısı + TL tutar.
    Kalem düzeyi süzgeç varsa yalnız eşleşen kalemler (Mesaj 34 karar 4). Tutar = harcama kuralı (metrikler.spend_sql,
    kur çevrimli, KDV hariç); kur yok kalem tutara girmez, sayısı `kur_yok`. Hiç tutar yoksa `tutar_try` None (0 değil)."""
    from app.services.analytics import metrikler as M
    flt, fp = po_filter(year, company_id, alanlar=tuple(alanlar), kalem="oi")     # kalem kapsamı: Özet ile aynı kural
    r = conn.execute(
        f"SELECT COUNT(*) AS kalem, SUM({M.spend_sql('oi.amount_excl_tax', 'po', 'oi')}) AS tutar, "
        f"COALESCE(SUM(CASE WHEN {M.rate_missing_sql('po', 'oi')} THEN 1 ELSE 0 END), 0) AS kur_yok, "
        f"COALESCE(SUM(CASE WHEN oi.amount_excl_tax IS NULL THEN 1 ELSE 0 END), 0) AS tutar_bos "
        f"FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id WHERE {M.IPTAL_DISI} {flt}",
        fp).fetchone()
    return {"kalem": r["kalem"], "tutar_try": None if r["tutar"] is None else round(r["tutar"], 2),
            "kur_yok": r["kur_yok"], "tutar_bos": r["tutar_bos"],
            "kalem_kurali": "iptal disi kalem; kalem duzeyi suzgecte yalniz eslesen kalemler · tutar KDV haric TL "
                            "(harcama kurali), kur yok kalem tutara girmez (kur_yok); tutari bos kalem sayilir (tutar_bos)"}


@router.get("/count")
def filtered_count(year: Optional[int] = None, company_id: Optional[int] = None,
                   adim: bool = Query(False, description="Tur 46-A (Mesaj 34 karar 2): `adimlar` = çip sırasıyla "
                                                         "kümülatif sayı (o çipe kadar kalan sipariş)")):
    """Aktif süzgeçlerle sipariş sayısı + süzgeçsiz (firma/yıl) sayı + HER süzgeç kaldırılınca kaç sipariş
    geleceği (0 kayıt ekranı: "Firma süzgecini kaldır · 2 sipariş"). Sayılar isteğin yetkisiyle. `?adim=1`:
    `adimlar[i].orders` = ilk i+1 süzgeç (f sırası) uygulanınca kalan sipariş — son adım `orders` ile aynı."""
    conn = get_db()
    try:
        aktif = aktif_alanlar()
        n = _say(conn, year, company_id, aktif)
        without = [{"kind": "alan", "field": s.alan, "label": _etiket(conn, s.alan),
                    "orders": _say(conn, year, company_id, [x for x in aktif if x is not s])} for s in aktif]
        if company_id:
            without.append({"kind": "firma", "field": "company_id", "label": "Firma",
                            "orders": _say(conn, year, None, aktif)})
        if year:
            without.append({"kind": "yil", "field": "year", "label": "Yıl",
                            "orders": _say(conn, None, company_id, aktif)})
        base = _say(conn, year, company_id, ())
        filters = [_ozet(conn, s) for s in aktif]
        adimlar = ([{"field": s.alan, "orders": _say(conn, year, company_id, aktif[:i + 1])}
                    for i, s in enumerate(aktif)] if adim else None)
        kalem = _kalem_tutar(conn, year, company_id, aktif)
    finally:
        conn.close()
    ek = {"adimlar": adimlar} if adim else {}
    return {"orders": n, "base_orders": base, "filters": filters, "without": without, **ek, **kalem,
            "basis": {"period": {"year": year, "company_id": company_id},
                      "rule": "alanlar arasi VE, alan icinde VEYA; (bos) ayri kova; firma yetkisi her zaman ustte"}}
