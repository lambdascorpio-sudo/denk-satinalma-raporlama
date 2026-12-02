"""Nakliye kalemi tanımı + ayrı nakliye hesabı (veri girişi, karar 2026-10-04 · Mesaj 29 §1/§2.3/§2.4/§2.6).

Hangi sipariş kaleminin NAKLİYE olduğu bir AYARDIR (`settings.nakliye_kalem_kurali`, JSON liste) — koda sabit kural yok.
VARSAYILAN BOŞ: kural yoksa hiçbir kalem nakliye sayılmaz, uçlar "kural tanımlı değil" der (0 TL demez).
Kural türleri (birden çok kural VEYA ile birleşir):
  - kod           malzeme kodu deseni, `*` / `?` joker (büyük-küçük harf duyarsız) — ör. "*-HZM-403"
  - ad            malzeme adı İÇERİR (Türkçe katlamalı sözcük eşleşmesi) — ör. "nakliye giderleri"
  - malzeme_grubu ürünün Malzeme Grubu değeri BİREBİR (katlamalı) — ör. "NAKLİYE"
Ayarlar için ÖNERİ veriden çıkar (`oneri`): adında nakliye/navlun/kargo/freight geçen kalemlerin en sık adları ve kod son
ekleri — kullanıcı onaylar, öneri kendiliğinden kural olmaz.

"Dahil" ASLA çıkarılmaz: ayrı nakliye kalemi bulunmayan sipariş için yanıt {yok: "dahil olabilir, bilinmiyor"} — YALNIZ
siparişte Yükleme Tipi sütunu (order_items.yukleme_tipi) yokken; varsa siparişteki değer kesin bilgi olarak yazılır.
TL: kalemin kendi kuruyla (metrikler.spend_sql / rate_missing_sql — ortak yardımcılar); kur yoksa toplama girmez, sayılır.
"""
import fnmatch
import json
from collections import Counter, defaultdict
from typing import Dict, List, Optional, Tuple

from app.services import tesis as tesis_svc
from app.services.analytics import metrikler as M

AYAR = "nakliye_kalem_kurali"
PENCERE_AYAR = "nakliye_pencere_gun"
KURAL_TURLERI = ("kod", "ad", "malzeme_grubu")
DAHIL_BILINMIYOR = "dahil olabilir, bilinmiyor"
KURAL_YOK = "nakliye kalemi tanımı yok — Ayarlar'da nakliye kalemi kuralı tanımlanınca açılır"
KURAL_EN_COK = 50
DEGER_EN_COK = 200
ONERI_SOZCUKLERI = ("nakliye", "navlun", "kargo", "freight", "tasima", "shipping")   # yalnız ÖNERİ tohumu
AYRI_KURALI = ("ayrı nakliye: aynı siparişteki nakliye kalemleri + aynı firma ve aynı tedarikçinin YALNIZ NAKLİYE "
               "kalemli siparişlerinden dönem tarihi bu siparişinkinden ± {n} gün içinde olanlar (karma siparişin "
               "nakliyesi kendi siparişinindir, başka siparişe bağlanmaz) · iptal kalem hariç · TL kalemin kendi kuruyla, "
               "kur yoksa toplama girmez ve sayılır · bulunmazsa siparişteki Yükleme Tipi yazılır, o da yoksa 'dahil olabilir, bilinmiyor' (dahil "
               "ÇIKARILMAZ)")
KESIN_KURALI = ("kesin: nakliye kalemi mal kalemleriyle AYNI siparişte · tutar ve malın yüzdesi yalnız bundan · iptal kalem "
                "hariç · TL kalemin kendi kuruyla, kur yoksa toplama girmez ve sayılır")
OLASI_KURALI = ("olası: aynı firma ve aynı tedarikçinin YALNIZ nakliye kalemli siparişi, bu siparişin tarihinden ± {n} gün "
                "içinde ve en yakın mal siparişi bu · olası bağ hiçbir toplama girmez (KAPI kararı)")
CELISKI_KURALI = ("çelişki: Yükleme Tipi 'nakliye dahil', ama aynı siparişte ayrı nakliye kalemi ödenmiş (kesin bağ) · "
                  "kaynak: siparişin mal kalemlerinde tek değer varsa SİPARİŞ (kesin bilgi), yoksa siparişe bağlı teklif "
                  "(seçilen tedarikçinin mal kalemleri) · olası bağ çelişki sayılmaz")
BAGLANTI_KURALI = ("kesin: mal ve nakliye aynı siparişte · olası: yalnız nakliye siparişi, aynı firma ve tedarikçinin ± {n} "
                   "gün içinde mal siparişi var · bağlanamayan: pencerede mal siparişi yok · olası ve bağlanamayan "
                   "malın yüzdesine girmez (KAPI kararı)")
MALIN_YUZDESI_KURALI = (
    "malın yüzdesi = KESİN bağlı nakliye (mal kalemleriyle AYNI siparişteki nakliye kalemi) / ayrı nakliye ödediğimiz "
    "tedarikçilerin (dönemde en az bir nakliye kalemi olan) TÜM mal tutarı × 100 · başlık, şerit, tablo satırları ve "
    "Toplam aynı tanım: Toplam = satırların toplamı · olası ve bağlanamayan nakliye paya da paydaya da girmez, ayrı "
    "gösterilir (KAPI kararı 1) · iptal kalem hariç · TL kalemin kendi kuruyla, kur yoksa iki tarafta da toplama girmez")
ANALIZ_KURALI = ("nakliye = Ayarlar'daki nakliye kalemi kuralına uyan sipariş kalemi · mal = aynı kapsamdaki diğer kalemler · "
                 "malın yüzdesi = kesin bağlı nakliye TL / mal TL × 100 (mal TL yoksa veri yok) · kategori: siparişin en büyük mal "
                 "kategorisi (yalnız nakliye kalemli sipariş 'kategori yok') · iptal kalem hariç · TL kalemin kendi kuruyla")


def _katla(s) -> str:
    from app.services.importer import _norm_words          # tek normalleştirme (içe aktarma takma adlarıyla aynı)
    return _norm_words(s)


def kural_dogrula(v) -> List[Dict[str, str]]:
    """Ayar değeri → temiz kural listesi; geçersizse ValueError (Türkçe mesaj). Boş liste geçerlidir (= kural yok)."""
    if isinstance(v, str):
        v = json.loads(v) if v.strip() else []
    if not isinstance(v, list) or len(v) > KURAL_EN_COK:
        raise ValueError(f"kural listesi bekleniyor (en çok {KURAL_EN_COK})")
    out = []
    for x in v:
        if not isinstance(x, dict) or x.get("tur") not in KURAL_TURLERI:
            raise ValueError("her kural {tur: kod | ad | malzeme_grubu, deger: metin} olmalı")
        d = str(x.get("deger") or "").strip()
        if not d or len(d) > DEGER_EN_COK or (x["tur"] != "kod" and not _katla(d)):
            raise ValueError(f"kural değeri boş ya da {DEGER_EN_COK} karakterden uzun")
        out.append({"tur": x["tur"], "deger": d})
    return out


def kurallar(conn) -> Tuple[List[Dict[str, str]], Optional[str]]:
    """(kurallar, hata). Ayar yok/boş → ([], None). Bozuk ayar sessizce yutulmaz: ([], hata metni) — hiçbir kalem
    nakliye sayılmaz ve uçlar nedeni yazar."""
    r = conn.execute("SELECT value FROM settings WHERE key = ?", (AYAR,)).fetchone()
    if r is None or not str(r[0] or "").strip():
        return [], None
    try:
        return kural_dogrula(str(r[0])), None
    except (ValueError, TypeError):
        return [], "nakliye kalemi kuralı okunamadı (Ayarlar'da yeniden kaydedin) — hiçbir kalem nakliye sayılmadı"


def _eslesir(k: Dict[str, str], kod, ad, grup) -> bool:
    if k["tur"] == "kod":
        return bool(kod) and fnmatch.fnmatchcase(str(kod).strip().upper(), k["deger"].upper())
    if k["tur"] == "ad":
        a, d = f" {_katla(ad)} ", f" {_katla(k['deger'])} "
        return bool(ad) and d in a
    return bool(grup) and _katla(grup) == _katla(k["deger"])


def nakliye_urunleri(conn, ks: List[Dict[str, str]]) -> List[int]:
    """Kurala uyan ürün kimlikleri (ürün düzeyi: kod, ad, malzeme grubu ürünün alanlarıdır)."""
    if not ks:
        return []
    out = []
    for r in conn.execute("SELECT id, code, name, extra FROM products"):
        try:
            ex = json.loads(r[3]) if r[3] else {}
        except (TypeError, ValueError):
            ex = {}
        grup = ex.get("malzeme_grubu") if isinstance(ex, dict) else None
        if any(_eslesir(k, r[1], r[2], grup) for k in ks):
            out.append(r[0])
    return out


def _sql(ids: List[int], oi: str) -> Tuple[str, list]:
    if not ids:
        return "(0)", []
    return f"({oi}.product_id IN (SELECT CAST(value AS INTEGER) FROM json_each(?)))", [json.dumps(ids)]


def nakliye_kalemi_sql(conn, oi: str = "oi") -> Tuple[str, list]:
    """TEK yardımcı: kalem nakliye mi — (SQL koşulu, parametreler). Kural yoksa '(0)' (hiçbir kalem nakliye değil)."""
    ks, _hata = kurallar(conn)
    return _sql(nakliye_urunleri(conn, ks), oi)


def _ayarlar(conn) -> dict:
    n = int(M.ayar(conn, PENCERE_AYAR))
    return {"pencere_gun": n, "kural": AYRI_KURALI.format(n=n), "settings_key": [AYAR, PENCERE_AYAR]}


# ─── Sipariş çekmecesi: ayrı nakliye ─────────────────────────────────────────────────────────────────────────────

def _satirlar(conn, kosul: str, prm: list, nsql: str, nprm: list, bag: str) -> List[dict]:
    rows = conn.execute(f"""
        SELECT po.id AS order_id, po.order_no, po.donem_tarihi, COUNT(oi.id) AS kalem,
               SUM({M.spend_sql()}) AS tl, SUM(CASE WHEN {M.rate_missing_sql()} THEN 1 ELSE 0 END) AS kur_yok
        FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
        WHERE {nsql} AND {M.IPTAL_DISI} AND {kosul}
        GROUP BY po.id ORDER BY po.donem_tarihi, po.id""", nprm + prm).fetchall()
    return [{"order_id": r["order_id"], "order_no": r["order_no"], "tarih": r["donem_tarihi"], "bag": bag,
             "kalem": r["kalem"], "tutar_try": None if r["tl"] is None else round(r["tl"], 2),
             "kur_yok": r["kur_yok"]} for r in rows]


def _en_yakin_mal_siparisi(conn, po, tarih: str, nsql: str, nprm: list, gun: int) -> Optional[int]:
    """Denetim şüphesi: yalnız-nakliye siparişi pencerede birden çok mal siparişine bağlanmaz — aynı firma + tedarikçinin
    (iptal dışı mal kalemli) siparişlerinden tarihi EN YAKIN olana; eşitlikte sipariş no, sonra kimlik."""
    r = conn.execute(f"""
        SELECT po.id FROM purchase_orders po
        WHERE po.company_id IS ? AND po.supplier_id = ? AND po.donem_tarihi IS NOT NULL
          AND ABS(julianday(po.donem_tarihi) - julianday(?)) <= ?
          AND EXISTS (SELECT 1 FROM order_items oi WHERE oi.order_id = po.id AND {M.IPTAL_DISI} AND NOT {nsql})
        ORDER BY ABS(julianday(po.donem_tarihi) - julianday(?)), po.order_no IS NULL, po.order_no, po.id
        LIMIT 1""", [po["company_id"], po["supplier_id"], tarih, gun] + nprm + [tarih]).fetchone()
    return r[0] if r else None


def ayri_nakliye_ozeti(kaynak: List[dict]) -> dict:
    if not kaynak:
        return {"yok": DAHIL_BILINMIYOR}
    tl = [x["tutar_try"] for x in kaynak if x["tutar_try"] is not None]
    return {"var": True, "tutar_try": round(sum(tl), 2) if tl else None,
            "kalem": sum(x["kalem"] for x in kaynak), "kur_yok": sum(x["kur_yok"] for x in kaynak), "kaynak": kaynak}


def _gun_farki(a: Optional[str], b: Optional[str]) -> Optional[int]:
    from datetime import date
    try:
        return (date.fromisoformat(str(a)[:10]) - date.fromisoformat(str(b)[:10])).days
    except (TypeError, ValueError):
        return None


# ─── Sipariş Yükleme Tipi (karar 2026-10-04, şema onaylı: order_items.yukleme_tipi, satır düzeyi) ───────────────
# "Kime ait" dili TEK SÖZLÜK: sunucu etiketi buradan; ekran (web/src/drawer/teklifKarsilastirmaVeri.ts YUKLEME_TIPI_ADI)
# birebir aynı metni kullanır — eşitlik testli (tests/test_siparis_yukleme.py).
KIME_AIT = {"nakliye_dahil": "Nakliye dahil", "nakliye_haric": "Nakliye hariç",
            "kendi_aracimiz": "Kendi aracımız", "kargo": "Kargo",
            "kargo_karsi_odemeli": "Kargo (karşı ödemeli)"}
KARISIK = "karisik"
KARISIK_ETIKET = "karışık (kalemlerde farklı)"
SIPARIS_YUKLEME_YOK = "Sipariş dökümüne Yükleme Tipi sütunu eklenince açılır"
HARIC_KALEMSIZ = "nakliye ayrı ödenmeli; kalemi bulunamadı"
SIPARIS_YUKLEME_KURALI = ("sipariş düzeyi değer = mal kalemlerinden (nakliye kuralına uyan ve iptal kalemler hariç): hepsi aynı "
                          "değerse o; farklıysa ya da bir kısmı boşsa 'karışık' + dağılım · hiçbiri dolu değilse bilinmiyor · "
                          "pay yalnız yükleme tipi bilinen siparişlerden · tutar TL, kalemin kendi kuruyla (kur yoksa sayılır)")


def siparis_yukleme_degeri(tipler) -> Optional[dict]:
    """TEK yardımcı: kalemlerin Yükleme Tipi değerleri → sipariş düzeyi değer. Hiçbiri dolu değilse None (bilinmiyor);
    hepsi aynıysa o; farklı ya da kısmen boşsa 'karisik' + dağılım (teklif B2 kuralıyla aynı: kısmen boş = karışık)."""
    tipler = list(tipler)
    if not any(tipler):
        return None
    say = Counter(t or "bilinmiyor" for t in tipler)
    dag = [{"yukleme_tipi": k, "kime_ait": KIME_AIT.get(k), "kalem": v}
           for k, v in sorted(say.items(), key=lambda x: (x[0] == "bilinmiyor", -x[1], x[0]))]
    if len(say) == 1:
        yt = next(iter(say))
        return {"yukleme_tipi": yt, "kime_ait": KIME_AIT.get(yt), "karisik": False, "kalem": len(tipler), "dagilim": dag}
    return {"yukleme_tipi": KARISIK, "kime_ait": None, "karisik": True, "kalem": len(tipler), "dagilim": dag}


def _kesin_tip(siparis: Optional[dict]) -> Optional[str]:
    """Sipariş düzeyi TEK ve bilinen değer (karışık/bilinmiyor değil) — yoksa None."""
    yt = (siparis or {}).get("yukleme_tipi")
    return yt if yt in KIME_AIT else None


def siparis_yukleme(conn, order_id: int, nakliye_urun: Optional[set] = None) -> Optional[dict]:
    """Siparişin mal kalemlerinden sipariş düzeyi Yükleme Tipi (siparis_yukleme_degeri). Sütun boşsa None."""
    if nakliye_urun is None:
        nakliye_urun = set(nakliye_urunleri(conn, kurallar(conn)[0]))
    rows = conn.execute(f"SELECT oi.product_id, oi.yukleme_tipi FROM order_items oi WHERE oi.order_id = ? "
                        f"AND {M.IPTAL_DISI} ORDER BY oi.id", (order_id,)).fetchall()
    return siparis_yukleme_degeri(r[1] for r in rows if r[0] not in nakliye_urun)


def celiski_kaynagi(ayri: dict, siparis: Optional[dict], teklif: Optional[dict]) -> Optional[str]:
    """Çelişki (aynı siparişte KESİN ayrı nakliye var ama 'nakliye dahil' denmiş) — kaynak 'siparis' | 'teklif' | None.
    Sipariş tek değer biliyorsa kaynak YALNIZ sipariştir (kesin bilgi teklifi ezer); yoksa bağlı teklif."""
    if not ayri.get("var"):
        return None
    sy = _kesin_tip(siparis)
    if sy is not None:
        return "siparis" if sy == "nakliye_dahil" else None
    return "teklif" if teklif and teklif.get("yukleme_tipi") == "nakliye_dahil" else None


def teklif_farki(siparis: Optional[dict], teklif: Optional[dict]) -> Optional[dict]:
    """Bağlı teklifin yükleme tipi ≠ siparişinki (ikisi de tek ve bilinen) → not; aksi hâlde None."""
    sy, ty = _kesin_tip(siparis), (teklif or {}).get("yukleme_tipi")
    if sy is None or ty not in KIME_AIT or sy == ty:
        return None
    return {"teklif": ty, "siparis": sy, "not": f"teklifte {KIME_AIT[ty]}, siparişte {KIME_AIT[sy]}"}


def _yok_metni(siparis: Optional[dict]) -> str:
    """Ayrı nakliye kalemi yokken söylenecek söz: 'dahil olabilir, bilinmiyor' YALNIZ siparişte değer yokken."""
    if siparis is None:
        return DAHIL_BILINMIYOR
    sy = _kesin_tip(siparis)
    return f"Siparişte: {KIME_AIT[sy]}" if sy else f"Siparişte: {KARISIK_ETIKET}"


def siparis_teklif_yukleme(conn, order_id: int, nakliye_urun: Optional[set] = None) -> Optional[dict]:
    """Siparişe BAĞLI teklifteki Yükleme Tipi (siparişte bu sütun yok). Bağ: sipariş çekmecesi Teklifler sekmesiyle AYNI
    küme (teklif_karsilastirma.siparis_teklif_kumesi — tek yer), yalnız SEÇİLEN tedarikçinin MAL kalemi teklifleri.
    Teklif yoksa None. Kalemlerin değeri farklı ya da kısmen boşsa `yukleme_tipi` None + `karisik` (B2 kuralıyla aynı)."""
    from app.services.analytics import teklif_karsilastirma as TK        # döngüsel içe aktarma: TK bu modülü kullanır
    o = conn.execute("SELECT id, company_id, supplier_id, rfq_key FROM purchase_orders WHERE id = ?",
                     (order_id,)).fetchone()
    if o is None or o["supplier_id"] is None:
        return None
    if nakliye_urun is None:
        nakliye_urun = set(nakliye_urunleri(conn, kurallar(conn)[0]))
    qs = [q for q in TK.siparis_teklif_kumesi(conn, dict(o))["ana"]
          if q["supplier_id"] == o["supplier_id"] and q["product_id"] not in nakliye_urun]
    if not qs:
        return None
    tipler = {q["yukleme_tipi"] for q in qs}
    yt = next(iter(tipler)) if len(tipler) == 1 else None
    no = next((q["rfq_no"] or q["internal_req_no"] for q in qs if q["rfq_no"] or q["internal_req_no"]), None)
    return {"yukleme_tipi": yt, "etiket": KIME_AIT.get(yt) if yt else None, "karisik": len(tipler) > 1,
            "teklif": len(qs), "teklif_no": no}


def celiski_mi(ayri: dict, teklif: Optional[dict], siparis: Optional[dict] = None) -> bool:
    """KAPI kararı 2: "nakliye dahil" denmiş (sipariş, yoksa bağlı teklif) ama aynı siparişte (KESİN) ayrı nakliye ödendi."""
    return celiski_kaynagi(ayri, siparis, teklif) is not None


def siparis_nakliyesi(conn, order_id: int) -> Optional[dict]:
    """Sipariş çekmecesi ek alanı. Sipariş görünmüyorsa None (yetki gölge görünümden).
    KAPI kararı 1 (Mesaj 29): `ayri_nakliye` YALNIZ KESİN bağdır (aynı siparişteki nakliye kalemi) — tutar ve oran
    bundan; pencere bağı (yalnız-nakliye siparişi ± N gün) `olasi` altında AYRI durur, hiçbir toplama girmez."""
    po = conn.execute("SELECT id, company_id, supplier_id, donem_tarihi FROM purchase_orders WHERE id = ?",
                      (order_id,)).fetchone()
    if po is None:
        return None
    a = _ayarlar(conn)
    ks, hata = kurallar(conn)
    ids = nakliye_urunleri(conn, ks)
    teklif = siparis_teklif_yukleme(conn, order_id, set(ids))
    siparis = siparis_yukleme(conn, order_id, set(ids))
    sip = {"siparis": siparis, "teklif_farki": teklif_farki(siparis, teklif), "siparis_kurali": SIPARIS_YUKLEME_KURALI}
    if not ks:
        # kural yok: nakliye kalemi aranamaz → "kalemi bulunamadı" iddiası da yok
        return {"kural_tanimli": False, "neden": hata or KURAL_YOK, "durum": "yok",
                "ayri_nakliye": {"yok": _yok_metni(siparis)}, "olasi": None, "teklif": teklif, "celiski": False,
                "celiski_kaynagi": None, "haric_kalemsiz": False, "haric_kalemsiz_notu": None,
                "bagli_mal_siparisi": None, **sip, **a}
    nsql, nprm = _sql(ids, "oi")
    kesin = _satirlar(conn, "po.id = ?", [order_id], nsql, nprm, "ayni_siparis")
    xsql, xprm = _sql(ids, "x")
    mal = conn.execute(f"""
        SELECT COUNT(oi.id), SUM({M.spend_sql()}), SUM(CASE WHEN {M.rate_missing_sql()} THEN 1 ELSE 0 END)
        FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
        WHERE oi.order_id = ? AND {M.IPTAL_DISI} AND NOT {nsql}""",
                       [order_id] + nprm).fetchone()
    olasi: List[dict] = []
    if mal[0] and po["supplier_id"] is not None and po["donem_tarihi"]:
        olasi = _satirlar(
            conn, f"""po.id != ? AND po.company_id IS ? AND po.supplier_id = ? AND po.donem_tarihi IS NOT NULL
                AND ABS(julianday(po.donem_tarihi) - julianday(?)) <= ?
                AND NOT EXISTS (SELECT 1 FROM order_items x WHERE x.order_id = po.id
                                AND ({M.iptal_disi('x')}) AND NOT {xsql})""",
            [order_id, po["company_id"], po["supplier_id"], po["donem_tarihi"], a["pencere_gun"]] + xprm,
            nsql, nprm, "pencere")
        olasi = [dict(x, gun_farki=_gun_farki(x["tarih"], po["donem_tarihi"])) for x in olasi
                 if _en_yakin_mal_siparisi(conn, po, x["tarih"], nsql, nprm, a["pencere_gun"]) == order_id]
    bagli = None
    if not mal[0] and kesin and po["supplier_id"] is not None and po["donem_tarihi"]:
        m = _en_yakin_mal_siparisi(conn, po, po["donem_tarihi"], nsql, nprm, a["pencere_gun"])
        if m is not None:
            r = conn.execute("SELECT id, order_no, donem_tarihi FROM purchase_orders WHERE id = ?", (m,)).fetchone()
            bagli = {"order_id": r["id"], "order_no": r["order_no"], "tarih": r["donem_tarihi"],
                     "gun_farki": _gun_farki(r["donem_tarihi"], po["donem_tarihi"])}
    mal_tl = None if mal[1] is None else round(mal[1], 2)
    ozet = ayri_nakliye_ozeti(kesin)
    if not ozet.get("var"):
        ozet = {"yok": _yok_metni(siparis)}
    o_ozet = ayri_nakliye_ozeti(olasi) if olasi else None
    # siparişte "hariç" (tek değer) ama ne aynı siparişte ne pencerede nakliye kalemi var → ayrı ödenmeli, bulunamadı
    haric_kalemsiz = _kesin_tip(siparis) == "nakliye_haric" and not ozet.get("var") and not olasi
    ck = celiski_kaynagi(ozet, siparis, teklif)
    oran = _oran(ozet.get("tutar_try"), mal_tl if mal_tl and mal_tl > 0 else None)
    durum = "kesin" if ozet.get("var") else ("olasi" if olasi else "yok")
    return {"kural_tanimli": True, "neden": None, "durum": durum, "ayri_nakliye": ozet,
            "olasi": None if o_ozet is None else {
                **o_ozet, "nakliye_mal_orani_pct": _oran(o_ozet.get("tutar_try"), mal_tl if mal_tl and mal_tl > 0 else None),
                "not": "olası bağ toplamlara girmez"},
            "mal": {"kalem": mal[0], "tutar_try": mal_tl, "kur_yok": mal[2] or 0},
            "nakliye_mal_orani_pct": oran, "siparis_yalniz_nakliye": not mal[0] and bool(kesin),
            "bagli_mal_siparisi": bagli, "teklif": teklif, "celiski": ck is not None, "celiski_kaynagi": ck,
            "haric_kalemsiz": haric_kalemsiz, "haric_kalemsiz_notu": HARIC_KALEMSIZ if haric_kalemsiz else None, **sip,
            "kesin_kurali": KESIN_KURALI, "olasi_kurali": OLASI_KURALI.format(n=a["pencere_gun"]), **a}


# ─── Nakliye analizi (tedarikçi / firma / kategori, mal tutarına oran, eğilim) ─────────────────────────────────

def _oran(n, m):
    return round(n / m * 100, 2) if n is not None and m else None


def _kume():
    return {"nakliye_try": 0.0, "mal_try": 0.0, "nakliye_kalem": 0, "mal_kalem": 0, "kur_yok": 0, "_nv": False,
            "_mv": False}


def _bitir(d: dict) -> dict:
    n = round(d["nakliye_try"], 2) if d["_nv"] else None
    m = round(d["mal_try"], 2) if d["_mv"] else None
    out = {k: v for k, v in d.items() if not k.startswith("_")}
    out.update(nakliye_try=n, mal_try=m, oran_pct=_oran(n, m))
    if not d["nakliye_kalem"]:
        out["ayri_nakliye"] = {"yok": DAHIL_BILINMIYOR}
    return out


def _baglanti_siniflari(conn, yalniz: set, xsql: str, xprm: list, gun: int) -> set:
    """Yalnız-nakliye siparişlerinden OLASI bağı olanlar: aynı firma + tedarikçinin ± `gun` içinde (iptal dışı) mal
    kalemli siparişi var (çekmecedeki en-yakın-mal-siparişi kuralının varlık koşulu — en yakın varsa bağ vardır)."""
    if not yalniz:
        return set()
    return {r[0] for r in conn.execute(f"""
        SELECT po.id FROM purchase_orders po
        WHERE po.id IN (SELECT CAST(value AS INTEGER) FROM json_each(?)) AND po.supplier_id IS NOT NULL
          AND po.donem_tarihi IS NOT NULL
          AND EXISTS (SELECT 1 FROM purchase_orders m WHERE m.id != po.id AND m.company_id IS po.company_id
                      AND m.supplier_id = po.supplier_id AND m.donem_tarihi IS NOT NULL
                      AND ABS(julianday(m.donem_tarihi) - julianday(po.donem_tarihi)) <= ?
                      AND EXISTS (SELECT 1 FROM order_items x WHERE x.order_id = m.id AND ({M.iptal_disi('x')})
                                  AND NOT {xsql}))""", [json.dumps(sorted(yalniz)), gun] + xprm)}


def _bag_kume():
    return {"siparis": 0, "nakliye_try": 0.0, "kur_yok": 0, "_v": False}


def _bag_bitir(d: dict) -> dict:
    return {"siparis": d["siparis"], "nakliye_try": round(d["nakliye_try"], 2) if d["_v"] else None,
            "kur_yok": d["kur_yok"]}


def _ted_satiri(s, ad, d: dict, sayi: Counter, tl: Optional[dict]) -> dict:
    """Tedarikçi satırı. `nakliye_try` = tedarikçinin TÜM nakliye kalemleri (kesin + olası + bağlanamayan); malın
    yüzdesi (`oran_pct`) YALNIZ kesin bağlı nakliyeden — MALIN_YUZDESI_KURALI (Toplam satırıyla aynı tanım)."""
    out = {"supplier_id": s, "tedarikci": ad, **_bitir(d),
           "siparis_kesin": sayi["kesin"], "siparis_olasi": sayi["olasi"], "siparis_baglanamayan": sayi["baglanamayan"]}
    b = {k: _bag_bitir(v) for k, v in tl.items()} if tl else {}
    for k in ("kesin", "olasi", "baglanamayan"):
        out[f"nakliye_{k}_try"] = (b.get(k) or {}).get("nakliye_try")
    out["oran_pct"] = _oran(out["nakliye_kesin_try"], out["mal_try"]) if out["nakliye_kalem"] else None
    return out


def _topla(xs: List[dict], alan: str) -> Optional[float]:
    v = [x[alan] for x in xs if x.get(alan) is not None]
    return round(sum(v), 2) if v else None


def _malin_yuzdesi(satirlar: List[dict]) -> dict:
    """TEK tanım (başlık, şerit kartı, tablo Toplam satırı, rapor): verilen tedarikçi satırlarının kesin nakliyesi /
    mal tutarı. Toplam = satırların toplamı (kopya hesap yok); olası ve bağlanamayan ayrı, paya girmez."""
    n, m = _topla(satirlar, "nakliye_kesin_try"), _topla(satirlar, "mal_try")
    return {"tedarikci": len(satirlar), "nakliye_try": n, "mal_try": m, "oran_pct": _oran(n, m),
            "olasi_try": _topla(satirlar, "nakliye_olasi_try"),
            "baglanamayan_try": _topla(satirlar, "nakliye_baglanamayan_try"),
            "kur_yok": sum(x.get("kur_yok") or 0 for x in satirlar), "kural": MALIN_YUZDESI_KURALI}


def nakliye_analizi(conn, flt: str, prm: list, ilk: int = 20, ks: Optional[List[dict]] = None,
                    pencere_gun: Optional[int] = None) -> dict:
    """`flt`/`prm`: po_filter çıktısı (firma yetkisi + yıl/firma + alan süzgeçleri, kalem='oi').
    `ks`/`pencere_gun` verilirse kayıtlı ayar yerine onlar (Ayarlar canlı önizlemesi — aynı hesap, kopya yok)."""
    hata = None
    if ks is None:
        ks, hata = kurallar(conn)
    gun = int(M.ayar(conn, PENCERE_AYAR)) if pencere_gun is None else int(pencere_gun)
    taban = {"kural_tanimli": bool(ks), "kurallar": ks, "settings_key": AYAR, "kural": ANALIZ_KURALI,
             "pencere_gun": gun, "baglanti_kurali": BAGLANTI_KURALI.format(n=gun)}
    if not ks:
        return {**taban, "neden": hata or KURAL_YOK, "veri_yok": True, "toplam": None, "tedarikci": [], "firma": [],
                "tesis_kirilimi": [], "kategori": [], "egilim": [], "ayri_nakliyesiz_tedarikci": None, "baglanti": None,
                "ayri_odenen": None,
                "basis": {"kalem": None, "nakliye_kalem": None, "kur_yok": None, "kur_kurali": M.KUR_KURALI}}
    ids = nakliye_urunleri(conn, ks)
    nsql, nprm = _sql(ids, "oi")
    rows = conn.execute(f"""
        SELECT oi.order_id, oi.tesis_id, po.company_id, c.name AS firma, po.supplier_id, s.name AS tedarikci,
               pc.name AS kategori, strftime('%Y-%m', po.donem_tarihi) AS ay,
               CASE WHEN {nsql} THEN 1 ELSE 0 END AS nak, {M.kalem_tl_sql()} AS tl,
               CASE WHEN {M.rate_missing_sql()} THEN 1 ELSE 0 END AS kur_yok
        FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
        LEFT JOIN companies c ON c.id = po.company_id
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        LEFT JOIN products p ON p.id = oi.product_id
        LEFT JOIN product_categories pc ON pc.id = p.category_id
        WHERE {M.IPTAL_DISI} {flt}""", nprm + list(prm)).fetchall()
    # sipariş → en büyük mal kategorisi (TL; TL yoksa kalem sayısı)
    kat_tl: Dict[int, Counter] = defaultdict(Counter)
    for r in rows:
        if not r["nak"]:
            kat_tl[r["order_id"]][r["kategori"] or "Kategorisiz"] += (r["tl"] or 0) + 1e-9
    sip_kat = {o: c.most_common(1)[0][0] for o, c in kat_tl.items()}
    toplam, ted, firma, kat, ay = _kume(), defaultdict(_kume), defaultdict(_kume), defaultdict(_kume), defaultdict(_kume)
    adlar_t, adlar_f = {}, {}
    sozluk = tesis_svc.etiket_sozlugu(conn)      # kapı kapalıyken boş: kırılımlar [] kalır
    tesis_k, firma_tesis = defaultdict(_kume), defaultdict(lambda: defaultdict(_kume))
    ted_tesis = defaultdict(lambda: defaultdict(_kume))
    nak_sip, mal_sip = set(), set()
    sip_ted: Dict[int, object] = {}
    sip_nak: Dict[int, list] = defaultdict(lambda: [0.0, False, 0])       # nakliye TL, TL var mı, kur yok
    sip_mal: Dict[int, list] = defaultdict(lambda: [0.0, False])
    for r in rows:
        k = "nakliye" if r["nak"] else "mal"
        (nak_sip if r["nak"] else mal_sip).add(r["order_id"])
        sip_ted[r["order_id"]] = r["supplier_id"]
        hedef_sip = sip_nak[r["order_id"]] if r["nak"] else sip_mal[r["order_id"]]
        if r["tl"] is not None:
            hedef_sip[0] += r["tl"]
            hedef_sip[1] = True
        elif r["nak"]:
            sip_nak[r["order_id"]][2] += 1
        adlar_t[r["supplier_id"]], adlar_f[r["company_id"]] = r["tedarikci"], r["firma"]
        hedefler = [toplam, ted[r["supplier_id"]], firma[r["company_id"]], ay[r["ay"]]]
        hedefler.append(kat[sip_kat.get(r["order_id"], "kategori yok (yalnız nakliye siparişi)")])
        if sozluk:
            hedefler += [tesis_k[r["tesis_id"]], firma_tesis[r["company_id"]][r["tesis_id"]],
                         ted_tesis[r["supplier_id"]][r["tesis_id"]]]
        for d in hedefler:
            d[f"{k}_kalem"] += 1
            if r["tl"] is not None:
                d[f"{k}_try"] += r["tl"]
                d[f"_{k[0]}v"] = True
            if r["kur_yok"]:
                d["kur_yok"] += 1
    # ── bağlantı (KAPI kararı 1): kesin = karma sipariş · olası = yalnız-nakliye, ± N gün mal siparişi var ·
    # bağlanamayan = yalnız-nakliye, pencerede mal siparişi yok. Olası TOPLAMLARA (oran) girmez, ayrı sayaç.
    karma, yalniz = nak_sip & mal_sip, nak_sip - mal_sip
    xsql, xprm = _sql(ids, "x")
    olasi = _baglanti_siniflari(conn, yalniz, xsql, xprm, gun)
    sinif = {o: ("kesin" if o in karma else "olasi" if o in olasi else "baglanamayan") for o in nak_sip}
    bag = {"kesin": _bag_kume(), "olasi": _bag_kume(), "baglanamayan": _bag_kume()}
    ted_bag: Dict[object, Counter] = defaultdict(Counter)
    ted_bag_tl: Dict[object, dict] = defaultdict(lambda: {k: _bag_kume() for k in bag})
    for o, sn in sinif.items():
        for d in (bag[sn], ted_bag_tl[sip_ted[o]][sn]):
            d["siparis"] += 1
            d["kur_yok"] += sip_nak[o][2]
            if sip_nak[o][1]:
                d["nakliye_try"] += sip_nak[o][0]
                d["_v"] = True
        ted_bag[sip_ted[o]][sn] += 1
    baglanti = {k: _bag_bitir(v) for k, v in bag.items()}
    t = _bitir(toplam)
    t.update(siparis_nakliyeli=len(nak_sip), siparis_yalniz_nakliye=len(yalniz),
             siparis_karma=len(karma), siparis_nakliyesiz=len(mal_sip - nak_sip),
             harcama_payi_pct=_oran(t["nakliye_try"], (t["nakliye_try"] or 0) + (t["mal_try"] or 0)
                                    if t["nakliye_try"] is not None else None))
    tl = [_ted_satiri(s, adlar_t.get(s), d, ted_bag[s], ted_bag_tl.get(s)) for s, d in ted.items()]
    nakliyeli = sorted((x for x in tl if x["nakliye_kalem"]), key=lambda x: -(x["nakliye_try"] or 0))
    nakliyesiz = sorted((x for x in tl if not x["nakliye_kalem"]), key=lambda x: -(x["mal_try"] or 0))

    def _kirilim(kume):
        return tesis_svc.kirilim_sirala(tesis_svc.kirilim_satiri(sozluk, t, _bitir(d)) for t, d in kume.items())

    if sozluk:                  # kapı kapalıyken alan yok
        for x in tl:
            x["tesis_kirilimi"] = _kirilim(ted_tesis[x["supplier_id"]])
    mn, ms = _topla(nakliyeli, "mal_try"), _topla(nakliyesiz, "mal_try")
    payda = (mn or 0) + (ms or 0)
    ayri_odenen = {"nakliyeli": {"tedarikci": len(nakliyeli), "mal_try": mn, "pay_pct": _oran(mn, payda or None)},
                   "nakliyesiz": {"tedarikci": len(nakliyesiz), "mal_try": ms, "pay_pct": _oran(ms, payda or None),
                                  "not": DAHIL_BILINMIYOR},
                   "kural": "pay = tedarikçi grubunun MAL tutarı / iki grubun mal tutarı toplamı · nakliyeli = dönemde "
                            "en az bir nakliye kalemi olan tedarikçi (malın yüzdesinin paydasıyla AYNI küme)"}
    return {**taban, "neden": None, "veri_yok": not rows, "toplam": t, "baglanti": baglanti,
            "ayri_odenen": ayri_odenen, "malin_yuzdesi": _malin_yuzdesi(nakliyeli),
            "tedarikci": nakliyeli[:ilk], "tedarikci_sayisi": len(nakliyeli),
            "tedarikci_diger": _malin_yuzdesi(nakliyeli[ilk:]) if len(nakliyeli) > ilk else None,
            "ayri_nakliyesiz_tedarikci": {"sayi": len(nakliyesiz), "ilk": nakliyesiz[:ilk], "not": DAHIL_BILINMIYOR},
            "firma": sorted(({"company_id": f, "firma": adlar_f.get(f), **_bitir(d), "tesis_kirilimi": _kirilim(firma_tesis[f])}
                             for f, d in firma.items()), key=lambda x: -(x["nakliye_try"] or 0)),
            "tesis_kirilimi": _kirilim(tesis_k),
            "kategori": sorted(({"kategori": k, **_bitir(d)} for k, d in kat.items() if d["nakliye_kalem"]),
                               key=lambda x: -(x["nakliye_try"] or 0)),
            "egilim": [{"ay": a, **_bitir(d)} for a, d in sorted(ay.items(), key=lambda x: x[0] or "") if a],
            "basis": {"kalem": len(rows), "nakliye_kalem": t["nakliye_kalem"], "kur_yok": t["kur_yok"],
                      "siparis": len(nak_sip | mal_sip), "tedarikci": len(tl), "kur_kurali": M.KUR_KURALI}}


EN_UCUZ_AYRISAN_KURALI = (
    "sipariş başına teklif karşılaştırma pop-up'ının kararı (ticari özet — kopya hesap yok): en ucuz fiyat toplam "
    "maliyette en ucuz değilse 'ayrışıyor' · toplam maliyet = fiyat (nakliye dahil) ya da fiyat + siparişteki KESİN "
    "nakliye kalemi (nakliye hariç, seçilen tedarikçi; olası nakliye girmez) · en ucuz fiyatın toplamı bilinmiyorsa "
    "(nakliye hariç, kargo, kendi aracımız, bedel yok) 'karşılaştırılamaz' — ayrı sayılır, ayrışma iddia edilmez · fark = "
    "en ucuz fiyatın toplam maliyeti − en ucuz toplam maliyet · incelenen: nakliye bedeli kaynağı olan (siparişte KESİN "
    "nakliye kalemi — kalemin kendisi ya da tedarikçinin ona verdiği teklif) ve kalemiyle aynı firma + ürüne Yükleme Tipi dolu teklifi "
    "bulunan siparişler — bedel kaynağı yoksa bilinen toplam maliyet = fiyat, en ucuz fiyat toplamda da en ucuzdur")


def en_ucuz_ayrisan(conn, flt: str, prm: list) -> dict:
    """Hazır rapor "Hangi tekliflerde en ucuz fiyat toplam maliyette en ucuz değildi?" (Mesaj 29, m29c). Her aday
    sipariş için teklif karşılaştırma pop-up'ının KENDİSİ çağrılır (TK.karsilastirma → ticari_ozet); sayı üretilmez,
    pop-up'ın sütun alanları taşınır. `flt`/`prm`: po_filter(kalem='oi'). Yükleme tipi hiç yoksa veri yok (0 değil)."""
    from app.services.analytics import icgoru as I
    from app.services.analytics import teklif_karsilastirma as TK  # döngüsel içe aktarma: TK bu modülü kullanır
    bos = {"kural": EN_UCUZ_AYRISAN_KURALI, "satirlar": [], "incelenen": None, "ayrisiyor": None,
           "karsilastirilamaz": None, "ayni": None}
    if conn.execute("SELECT 1 FROM quotes WHERE yukleme_tipi IS NOT NULL LIMIT 1").fetchone() is None:
        return {**bos, "veri_yok": True,
                "neden": "tekliflerde Yükleme Tipi verisi yok — toplam maliyet bilinmiyor, karşılaştırılamaz"}
    ks, hata = kurallar(conn)
    if not ks:                                  # nakliye bedeli kaynağı yok → toplam maliyet = fiyat, ayrışma olamaz
        return {**bos, "veri_yok": True, "neden": hata or KURAL_YOK}
    nids = nakliye_urunleri(conn, ks)
    xsql, xprm = _sql(nids, "x")
    baslik = {r[0]: (r[1], r[2]) for r in conn.execute(f"""
        SELECT DISTINCT po.id, po.tesis_id, po.tesis_durumu FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
        WHERE {M.IPTAL_DISI} {flt}
          AND EXISTS (SELECT 1 FROM quotes q WHERE q.company_id = po.company_id AND q.product_id = oi.product_id
                      AND q.yukleme_tipi IS NOT NULL)
          AND EXISTS (SELECT 1 FROM order_items x WHERE x.order_id = po.id AND ({M.iptal_disi('x')}) AND {xsql})
        ORDER BY po.id""", list(prm) + xprm)}
    ids = list(baslik)
    tesisli = tesis_svc.boyut_acik(conn)        # satır siparişin kendisi: tesisi sipariş başlığı (karışık = Karışık)
    harita = I.onceki_alim_haritasi(conn) if ids else {}
    say, out = Counter(), []
    for oid in ids:
        d = TK.karsilastirma(conn, oid, harita)
        oz = (d or {}).get("ticari_ozet") or {}
        say[oz.get("durum")] += 1
        if oz.get("durum") != "ayrisiyor":
            continue
        sut = {c["anahtar"]: c for c in d["sutunlar"]}
        f, t = sut[oz["en_ucuz_fiyat"]], sut[oz["en_ucuz_toplam"]]
        out.append({
            "order_id": oid, "order_no": d["siparis"]["siparis_no"], "secilen_tedarikci": d["siparis"]["tedarikci"],
            "en_ucuz_fiyat_tedarikci": f["tedarikci"], "en_ucuz_fiyat_tutar_try": f["toplam_tl"],
            "en_ucuz_fiyat_yukleme_tipi": f["ticari_sartlar"]["yukleme_tipi"], "nakliye_bedeli": f["nakliye_bedeli"],
            "en_ucuz_fiyat_toplam_maliyet": f["toplam_maliyet"],
            "en_ucuz_toplam_tedarikci": t["tedarikci"], "en_ucuz_toplam_maliyet": t["toplam_maliyet"],
            "en_ucuz_toplam_yukleme_tipi": t["ticari_sartlar"]["yukleme_tipi"],
            "fark_try": round(f["toplam_maliyet"] - t["toplam_maliyet"], 2),
            **({"tesis_id": baslik[oid][0], "tesis_durumu": baslik[oid][1]} if tesisli else {})})
    if tesisli:
        tesis_svc.satir_etiketle(conn, out)
    out.sort(key=lambda x: (-x["fark_try"], x["order_no"] or ""))
    return {**bos, "veri_yok": False, "neden": None, "satirlar": out, "incelenen": len(ids),
            "ayrisiyor": say["ayrisiyor"], "karsilastirilamaz": say["karsilastirilamaz"], "ayni": say["ayni"]}


def teklif_yukleme_dagilimi(conn, year: Optional[int], company_id: Optional[int], uyan: Optional[set],
                            tesis_uyan: Optional[set] = None) -> dict:
    """Tekliflerde Yükleme Tipi dağılımı + tedarikçi başına sayım. Kapsam: firma yetkisi (gölge görünüm) + firma +
    yıl (TEKLİF tarihinin yılı) + alan süzgeci (`uyan`: süzgece uyan siparişlerin (firma, talep anahtarı) kümesi —
    teklif karşılaştırma ile aynı kural; None = süzgeç yok). `tesis_uyan`: tesis süzgecine kendi tesisiyle uyan teklif
    kimlikleri (Tur 77, satır düzeyi; None = süzgeç yok). Boş değer 'bilinmiyor' olarak ayrı sayılır (0 değil)."""
    kosul, prm = ["1=1"], []
    if company_id:
        kosul.append("q.company_id = ?")
        prm.append(company_id)
    if year:
        kosul.append("substr(q.quote_date, 1, 4) = ?")
        prm.append(str(year))
    rows = conn.execute(f"SELECT q.company_id, q.internal_req_key, q.supplier_id, q.yukleme_tipi, q.id FROM quotes q "
                        f"WHERE {' AND '.join(kosul)}", prm).fetchall()
    if uyan is not None:
        rows = [r for r in rows if (r[0], r[1]) in uyan]
    if tesis_uyan is not None:
        rows = [r for r in rows if r[4] in tesis_uyan]
    tip, ted = Counter(), defaultdict(Counter)
    for r in rows:
        tip[r[3] or "bilinmiyor"] += 1
        if r[2] is not None:
            ted[r[2]][r[3] or "bilinmiyor"] += 1
    bilinen = sum(v for k, v in tip.items() if k != "bilinmiyor")
    return {"teklif": len(rows), "bilinen": bilinen, "veri_yok": bilinen == 0,
            "dagilim": [{"yukleme_tipi": k, "etiket": KIME_AIT.get(k, "bilinmiyor"), "teklif": v,
                         "pay_pct": _oran(v, bilinen) if k != "bilinmiyor" else None}
                        for k, v in sorted(tip.items(), key=lambda x: (x[0] == "bilinmiyor", -x[1]))],
            "tedarikci": {s: dict(c) for s, c in ted.items()},
            "kural": "teklif satırı başına · kapsam: firma + teklif tarihinin yılı + alan süzgecine uyan talepler · "
                     "pay yalnız yükleme tipi bilinen tekliflerden"
                     + (" · tesis süzgeci teklif satırının kendi tesisine bakar" if tesis_uyan is not None else "")}


def siparis_yukleme_dagilimi(conn, flt: str, prm: list) -> dict:
    """Siparişlerde Yükleme Tipi dağılımı (tekliflerdekinin yanına) — sipariş sayısı + mal tutarı (TL). Sipariş düzeyi değer
    TEK yardımcıdan (siparis_yukleme_degeri). `flt`/`prm`: po_filter(kalem='oi') — firma yetkisi (gölge görünüm) + yıl/firma
    + alan süzgeçleri. Mal kalemi = nakliye kuralına uymayan, iptal dışı kalem (kural yoksa hepsi). Veri yoksa veri_yok +
    neden (0 değil)."""
    nsql, nprm = nakliye_kalemi_sql(conn, "oi")
    rows = conn.execute(f"""
        SELECT po.id, oi.yukleme_tipi, COUNT(oi.id) AS n, SUM({M.spend_sql()}) AS tl,
               SUM(CASE WHEN {M.rate_missing_sql()} THEN 1 ELSE 0 END) AS kur_yok
        FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
        WHERE {M.IPTAL_DISI} AND NOT {nsql} {flt}
        GROUP BY po.id, oi.yukleme_tipi ORDER BY po.id""", nprm + list(prm)).fetchall()
    sip: Dict[int, dict] = {}
    for r in rows:
        s = sip.setdefault(r[0], {"tipler": [], "tl": None, "kur_yok": 0})
        s["tipler"] += [r[1]] * r[2]
        if r[3] is not None:
            s["tl"] = (s["tl"] or 0) + r[3]
        s["kur_yok"] += r[4] or 0
    agg: Dict[str, dict] = {}
    for s in sip.values():
        d = siparis_yukleme_degeri(s["tipler"])
        k = d["yukleme_tipi"] if d else "bilinmiyor"
        a = agg.setdefault(k, {"siparis": 0, "tl": None, "kur_yok": 0})
        a["siparis"] += 1
        if s["tl"] is not None:
            a["tl"] = (a["tl"] or 0) + s["tl"]
        a["kur_yok"] += s["kur_yok"]
    bilinen = sum(v["siparis"] for k, v in agg.items() if k != "bilinmiyor")
    taban = {"siparis": len(sip), "bilinen": bilinen, "veri_yok": bilinen == 0, "kural": SIPARIS_YUKLEME_KURALI}
    if not bilinen:
        return {**taban, "neden": SIPARIS_YUKLEME_YOK, "dagilim": []}
    etiket = {**KIME_AIT, KARISIK: KARISIK_ETIKET, "bilinmiyor": "bilinmiyor"}
    return {**taban, "neden": None,
            "dagilim": [{"yukleme_tipi": k, "kime_ait": etiket.get(k, k), "siparis": v["siparis"],
                         "tutar_try": None if v["tl"] is None else round(v["tl"], 2), "kur_yok": v["kur_yok"],
                         "pay_pct": _oran(v["siparis"], bilinen) if k != "bilinmiyor" else None}
                        for k, v in sorted(agg.items(), key=lambda x: (x[0] == "bilinmiyor", x[0] == KARISIK,
                                                                       -x[1]["siparis"], x[0]))]}


def celiski_siparisleri(conn, flt: str, prm: list) -> dict:
    """KAPI kararı 2 — Bulgular satırı: bağlı teklif 'nakliye dahil' deyip aynı siparişte ayrı nakliye ödenen siparişler.
    Çekmecedeki `celiski` ile AYNI tanım (celiski_mi + siparis_teklif_yukleme). `flt`: po_filter(kalem='oi')."""
    ks, hata = kurallar(conn)
    if not ks:
        return {"kural_tanimli": False, "neden": hata or KURAL_YOK, "satirlar": [], "kural": CELISKI_KURALI}
    if (conn.execute("SELECT 1 FROM quotes WHERE yukleme_tipi IS NOT NULL LIMIT 1").fetchone() is None
            and conn.execute("SELECT 1 FROM order_items WHERE yukleme_tipi IS NOT NULL LIMIT 1").fetchone() is None):
        return {"kural_tanimli": True, "neden": "tekliflerde ve siparişlerde Yükleme Tipi verisi yok — çelişki aranamadı",
                "satirlar": [], "kural": CELISKI_KURALI}
    ids = nakliye_urunleri(conn, ks)
    nsql, nprm = _sql(ids, "oi")
    xsql, xprm = _sql(ids, "x")
    rows = conn.execute(f"""
        SELECT po.id, po.order_no, po.donem_tarihi, s.name AS tedarikci, COUNT(oi.id) AS kalem,
               SUM({M.spend_sql()}) AS tl, SUM(CASE WHEN {M.rate_missing_sql()} THEN 1 ELSE 0 END) AS kur_yok
        FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        WHERE {nsql} AND {M.IPTAL_DISI} {flt}
          AND EXISTS (SELECT 1 FROM order_items x WHERE x.order_id = po.id AND ({M.iptal_disi('x')}) AND NOT {xsql})
          AND (EXISTS (SELECT 1 FROM quotes q WHERE q.company_id = po.company_id AND q.supplier_id = po.supplier_id
                       AND q.yukleme_tipi = 'nakliye_dahil')
               OR EXISTS (SELECT 1 FROM order_items y WHERE y.order_id = po.id AND y.yukleme_tipi = 'nakliye_dahil'))
        GROUP BY po.id ORDER BY po.donem_tarihi, po.id""", nprm + list(prm) + xprm).fetchall()
    urun = set(ids)
    out = []
    for r in rows:
        t = siparis_teklif_yukleme(conn, r["id"], urun)
        k = celiski_kaynagi({"var": True}, siparis_yukleme(conn, r["id"], urun), t)
        if k:
            out.append({"order_id": r["id"], "order_no": r["order_no"], "tarih": r["donem_tarihi"],
                        "tedarikci": r["tedarikci"], "kalem": r["kalem"],
                        "tutar_try": None if r["tl"] is None else round(r["tl"], 2), "kur_yok": r["kur_yok"],
                        "teklif_no": (t or {}).get("teklif_no"), "kaynak": k})
    return {"kural_tanimli": True, "neden": None, "satirlar": out, "kural": CELISKI_KURALI}


def onizle(conn, ks: List[dict], pencere_gun: Optional[int] = None, ornek: int = 8) -> dict:
    """Ayarlar canlı önizlemesi: verilen (KAYDEDİLMEMİŞ) kurallarla her kuralın eşleştirdiği kalem/sipariş/TL + örnek
    ürünler ve bağlantı sınıfları. Analiz ile AYNI hesap (nakliye_analizi, ks verilerek). Görünür kapsamdan sayılır.
    `supheli`: ürün adında nakliye/navlun/kargo… geçmiyor — 'nakliye olmayabilir' işareti (kural değiştirmez)."""
    def _say(ids):
        sql, prm = _sql(ids, "oi")
        r = conn.execute(f"""SELECT COUNT(oi.id), COUNT(DISTINCT oi.order_id), SUM({M.spend_sql()}),
                   SUM(CASE WHEN {M.rate_missing_sql()} THEN 1 ELSE 0 END)
            FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id WHERE {sql} AND {M.IPTAL_DISI}""",
                         prm).fetchone()
        return {"kalem": r[0], "siparis": r[1], "tutar_try": None if r[2] is None else round(r[2], 2),
                "kur_yok": r[3] or 0}
    kural_satir = []
    for k in ks:
        ids = nakliye_urunleri(conn, [k])
        kural_satir.append({**k, **_say(ids), "urun": len(ids)})
    ids = nakliye_urunleri(conn, ks)
    orn = []
    if ids:
        sql, prm = _sql(ids, "oi")
        for r in conn.execute(f"""SELECT p.code, p.name, COUNT(oi.id) AS n FROM order_items oi
                JOIN purchase_orders po ON po.id = oi.order_id JOIN products p ON p.id = oi.product_id
                WHERE {sql} AND {M.IPTAL_DISI} GROUP BY p.id ORDER BY n DESC, p.code LIMIT ?""", prm + [ornek]):
            ad = _katla(r["name"]).split()
            orn.append({"kod": r["code"], "ad": r["name"], "kalem": r["n"],
                        "supheli": not any(w == s or w.startswith(s) for w in ad for s in ONERI_SOZCUKLERI)})
    a = nakliye_analizi(conn, "", [], ilk=0, ks=ks, pencere_gun=pencere_gun)
    return {"kurallar": kural_satir, "toplam": {**_say(ids), "urun": len(ids)}, "ornek": orn,
            "baglanti": a["baglanti"], "pencere_gun": a["pencere_gun"], "baglanti_kurali": a["baglanti_kurali"],
            "not": "önizleme kaydedilmemiş kurallarla; kaydedilince tüm ekranlara yansır"}


# BT'ye gönderilecek sütunlar (Mesaj 29 karar 11) — bugün dökümde YOK ya da kısmi; gelince "bilinmiyor" kesinleşir
BT_SUTUNLARI = (
    {"dokum": "Teklif", "sutun": "Nakliye Bedeli", "acar": "toplam maliyet her teklifte (bugün yalnız siparişteki nakliye kaleminden)"},
    {"dokum": "Teklif", "sutun": "Teslim Günü", "acar": "teslim günü satırı (bugün '0' = bilinmiyor)", "alan": "teslim_gunu"},
    {"dokum": "Teklif", "sutun": "Ödeme Şekli", "acar": "ticari şartlar (siparişte var, teklifte yok)"},
    {"dokum": "Teklif", "sutun": "Teslim Şekli (Incoterms)", "acar": "ticari şartlar"},
    {"dokum": "Sipariş", "sutun": "Yükleme Tipi", "acar": "sipariş çekmecesi › Nakliye: teklif bağı olmadan da kesin",
     "alan": "siparis_yukleme_tipi"},
    {"dokum": "Sipariş", "sutun": "Teslim Şekli (Incoterms)", "acar": "sipariş çekmecesi › Nakliye"},
    {"dokum": "Sipariş", "sutun": "İrsaliye No", "acar": "nakliye siparişini teslimata bağlama"},
    {"dokum": "Sipariş", "sutun": "Gümrük Beyannamesi No", "acar": "ithalat nakliyesi ve gümrük gideri"},
)
ZATEN_VAR = "Yükleme Tipi, Ödeme Koşulu, Teklif Son Tarihi (teklif) · Ödeme Şekli, Ödeme Koşulu (sipariş)"


def bt_sutunlari(conn) -> dict:
    """BT listesi + bugünkü durum: 'yok' ya da (veritabanında alanı olan) 'kısmi' — dolu oranı veriden."""
    n = conn.execute("SELECT COUNT(*), COUNT(teslim_gunu) FROM quotes").fetchone()
    s = conn.execute("SELECT COUNT(*), COUNT(yukleme_tipi) FROM order_items").fetchone()
    out = []
    for x in BT_SUTUNLARI:
        d = {k: v for k, v in x.items() if k != "alan"}
        if x.get("alan") == "siparis_yukleme_tipi":           # veriden: var (her kalemde) / kısmi / yok
            d.update(bugun="var" if s[0] and s[1] == s[0] else ("kismi" if s[1] else "yok"), dolu=s[1], toplam=s[0])
        elif x.get("alan") == "teslim_gunu" and n[1]:
            d.update(bugun="kismi", dolu=n[1], toplam=n[0])
        else:
            d.update(bugun="yok", dolu=0 if x.get("alan") else None, toplam=n[0] if x.get("alan") else None)
        out.append(d)
    return {"sutunlar": out, "zaten_var": ZATEN_VAR}


# ─── Ayarlar: veriden öneri ──────────────────────────────────────────────────────────────────────────────────

def oneri(conn, ilk: int = 10) -> dict:
    """Adında öneri sözcüğü geçen kalemlerin en sık adları + kod son ekleri (son iki '-' parçası) — kural ÖNERİSİ.
    Görünür kapsamdan (gölge görünümler) sayılır; kendiliğinden kural olmaz."""
    adlar, ekler, kod_ornek = Counter(), Counter(), {}
    n = 0
    for r in conn.execute("SELECT p.name, p.code FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                          "JOIN products p ON p.id = oi.product_id WHERE p.name IS NOT NULL"):
        a = _katla(r[0])
        if not any(w in a.split() or any(x.startswith(w) for x in a.split()) for w in ONERI_SOZCUKLERI):
            continue
        n += 1
        adlar[str(r[0]).strip()] += 1
        kod = str(r[1] or "").strip().upper()
        parca = kod.split("-")
        if len(parca) >= 3:
            ek = "-".join(parca[-2:])
            ekler[ek] += 1
            kod_ornek.setdefault(ek, kod)
    oneriler = ([{"tur": "ad", "deger": a, "kalem": c} for a, c in adlar.most_common(ilk)]
                + [{"tur": "kod", "deger": f"*-{e}", "kalem": c, "ornek": kod_ornek[e]} for e, c in ekler.most_common(ilk)])
    mevcut, hata = kurallar(conn)
    return {"oneriler": oneriler, "incelenen_kalem": n, "mevcut": mevcut, "hata": hata,
            "not": "öneri veriden çıkar (adında nakliye/navlun/kargo/freight geçen kalemler); onaylanmadan kural olmaz"}


# ─── Teklif ticari şartları (teklif karşılaştırma + "en ucuz seçilmedi") ──────────────────────────────────────

TICARI_SART_ALANLARI = ("yukleme_tipi", "odeme_kosulu", "teslim_gunu", "gecerlilik_tarihi")
YUKLEME_ETIKETI = {"nakliye_dahil": "nakliye dahil", "nakliye_haric": "nakliye hariç",
                   "kendi_aracimiz": "kendi aracımız", "kargo": "kargo", "kargo_karsi_odemeli": "kargo karşı ödemeli"}
TOPLAM_MALIYET_KURALI = ("toplam maliyet = teklif fiyatı, yalnız nakliye DAHİL teklifte; nakliye hariç teklifte fiyat + "
                         "nakliye bedeli — bedelin TEK kaynağı: önce tedarikçinin siparişteki nakliye kalemine verdiği "
                         "teklif (fiyata zaten dahil, ayrıca eklenmez), yoksa siparişin ayrı nakliye satırı (seçilen "
                         "tedarikçi) · sütunda kalemlerin yükleme tipi farklı ya da eksikse toplam maliyet yok · seçilene "
                         "göre toplam maliyet farkı yalnız AYNI kalem kümesinde · bilinmiyorsa toplam maliyet yok — fiyat "
                         "farkı yine gösterilir")


def ticari_sartlar(q) -> Optional[dict]:
    if q is None:
        return None
    return {k: q.get(k) if isinstance(q, dict) else q[k] for k in TICARI_SART_ALANLARI}


def maliyet_notu(yt: Optional[str]) -> Optional[str]:
    """Fiyat toplam maliyet mi? None = evet (nakliye dahil); değilse neden metni."""
    if yt == "nakliye_dahil":
        return None
    if yt is None:
        return "yükleme tipi bilinmiyor · nakliye bedeli bilinmiyor"
    return f"{YUKLEME_ETIKETI.get(yt, yt)} · bedeli bilinmiyor"


def _arama_katla(v) -> str:
    from app.services.arama import katla                    # tek katlama (arama kutusu ile aynı)
    return katla(v)


def sart_farki(a: Optional[dict], b: Optional[dict]) -> Optional[str]:
    """`a` (karşılaştırılan, ör. en ucuz) ile `b` (seçilen) teklifin ticari şartları farklı ya da bilinmiyorsa not;
    aynı ve biliniyorsa None. Sayı değiştirmez — fiyat farkı ayrıca gösterilir."""
    a, b = a or {}, b or {}
    parca = []
    ya, yb = a.get("yukleme_tipi"), b.get("yukleme_tipi")
    if ya is None or yb is None:
        parca.append("yükleme tipi bilinmiyor")
    elif ya != yb:
        parca.append(f"{YUKLEME_ETIKETI.get(ya, ya)} (seçilen: {YUKLEME_ETIKETI.get(yb, yb)})")
    for alan, ad in (("odeme_kosulu", "ödeme koşulu"), ("teslim_gunu", "teslim günü")):
        x, y = a.get(alan), b.get(alan)
        if x is None and y is None:
            continue
        if x is None or y is None:
            parca.append(f"{ad} bilinmiyor")
        elif _arama_katla(x) != _arama_katla(y):              # Türkçe katlama (arama ile aynı): "peşin" = "PEŞİN"
            parca.append(f"{ad} farklı ({x} / {y})")
    return ("fark ticari şarttan olabilir: " + "; ".join(parca)) if parca else None
