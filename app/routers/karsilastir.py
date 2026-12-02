"""
Karşılaştır (Tur 14B — Mesaj 12 R2; KAPI kararları docs/tasarim/donusler/mesaj12/PUAN.md EZER).

Uçlar (hepsi `_auth`: oturum + firma yetkisi + alan süzgeci; veri gölge görünümlerden — yetkisiz kayıt görünmez):
  GET /api/karsilastir/urun?id=..(2–6)      GET /api/karsilastir/tedarikci?id=..(2–6)
  GET /api/karsilastir/kalem?id=..(2–6)     GET /api/karsilastir/teklif?key=..(2–6)
  GET /api/karsilastir/tesis?tesis=..(2–6)&yil=  +  /tesis.xlsx (Tur 77; yanıt biçimi kendi bölümünde)
Yanıt: {sutunlar: [{id, baslik, alt, bulunamadi}], satirlar: [{grup} | {anahtar, etiket, degerler: [hucre…]}], basis}
Hücre: {deger, dayanak, isaret: en_iyi|en_kotu|en_buyuk_firsat|null, not?, para_birimi?, birim?}.
Kurallar:
- İşaret YALNIZ yönü anlamlı satırda (PUAN karar 1): fiyat, 12 ay değişim, tedarikçi sayısı, OTIF, karne, gecikme,
  süreler. Harcama ve sipariş sayısı işaretsiz. Tasarruf "en_buyuk_firsat" (masada kalan para, başarı değil).
- Fiyat karşılaştırması yalnız AYNI para birimi + ölçü biriminde; farklı olan işaret almaz (ayrı seri/panel).
- İşaret için en az iki karşılaştırılabilir ve birbirinden farklı değer gerekir; eşitler aynı işareti alır.
- Veri yoksa deger null + not "veri yok" — 0 değil. Görünmeyen (yetkisiz) ve var olmayan kimlik AYNI sütunu alır
  ("bulunamadı"; varlık sızmaz).
"""
from collections import defaultdict
from datetime import date, timedelta
from typing import Annotated, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BeforeValidator

from app.auth import TESIS_YETKISIZ, get_current_user
from app.database import get_db
from app.filters import (BOSLUK, LEAD_MAX_DAYS, kalem_suzgec_sql, lead_avg_sql, lead_days_sql, lead_negatif, lead_ok,
                         lead_valid_sql, po_filter, secimde_suzgecsiz)
from app.routers import analiz_ekranlari as AE
from app.routers import products as P
from app.routers import quotes as Q
from app.routers import suppliers as S
from app.services import tesis as tesis_svc
from app.services.analytics import icgoru as I
from app.services.analytics import karne as K
from app.services.analytics import metrikler as M
from app.services.analytics.tasarruf import tasarruf, teklif_evrak_tipleri, teklif_evrak_veri_yok

router = APIRouter()

EN_AZ, EN_COK = 2, 6
PENCERE_GUN = 365
ORTAK_URUN_EN_COK = 50
VERI_YOK = "veri yok"
ISARET_KURALI = ("en iyi / en kötü yalnız yönü anlamlı satırda (fiyat, 12 ay değişim, tedarikçi sayısı, tam ve "
                 "zamanında teslim, karne, gecikme, süre); harcama ve sipariş sayısı işaretsiz; tasarruf 'en büyük "
                 "fırsat'. En az iki karşılaştırılabilir ve farklı değer gerekir; fiyatta yalnız aynı para birimi + "
                 "ölçü birimi karşılaştırılır")
DEGISIM_KURALI = (f"12 ay değişim: süzgeç kapsamındaki son dönem tarihinden (sipariş tarihi, yoksa onay tarihi) geriye {PENCERE_GUN} gün; aynı ürün + para "
                  "birimi + ölçü birimi (en çok alımlı seri); son alım gününün fiyatı ÷ ilk alım gününün fiyatı − 1 "
                  "(aynı gün birden çok alım miktar ağırlıklı); ilk ve son gün arası en az "
                  f"{I.MIN_ARA_GUN} gün; 10× şüpheli alım girmez; yüzde birimsiz olduğundan para birimleri arasında "
                  "karşılaştırılır")


# ─── Ortak yardımcılar ────────────────────────────────────────────────────────────────────────────

def hucre(deger, dayanak=None, isaret=None, **ek) -> dict:
    h = {"deger": deger, "dayanak": dayanak, "isaret": isaret}
    if deger is None and "not" not in ek:
        h["not"] = VERI_YOK
    h.update(ek)
    return h


def isaretle(hucreler: list, yon: str, grup=lambda h: None) -> None:
    """`yon`: 'dusuk' (küçük iyi) | 'yuksek' (büyük iyi) | 'firsat' (en büyük → en_buyuk_firsat, kötü yok).
    Karşılaştırma yalnız aynı `grup(h)` anahtarındaki dolu hücreler arasında; tek üyeli grup işaret almaz."""
    gruplar = defaultdict(list)
    for h in hucreler:
        if h is not None and h.get("deger") is not None and not h.get("karsilastirilamaz"):
            gruplar[grup(h)].append(h)
    for hs in gruplar.values():
        if len(hs) < 2:
            continue
        vals = [h["deger"] for h in hs]
        lo, hi = min(vals), max(vals)
        if yon == "firsat":
            if hi > 0:
                for h in hs:
                    if h["deger"] == hi:
                        h["isaret"] = "en_buyuk_firsat"
            continue
        if lo == hi:
            continue
        iyi, kotu = (lo, hi) if yon == "dusuk" else (hi, lo)
        for h in hs:
            h["isaret"] = "en_iyi" if h["deger"] == iyi else "en_kotu" if h["deger"] == kotu else None


def satir(anahtar: str, etiket: str, degerler: list, **ek) -> dict:
    return {"anahtar": anahtar, "etiket": etiket, "degerler": degerler, **ek}


def kimlikler(ids: Optional[List[int]], ad: str = "id") -> List[int]:
    ids = list(dict.fromkeys(ids or []))
    if not (EN_AZ <= len(ids) <= EN_COK):
        raise HTTPException(400, f"Karşılaştırma için {EN_AZ}–{EN_COK} kayıt seçilmeli ({ad})")
    return ids


def _ph(xs) -> str:
    return ",".join("?" * len(xs))


def _yuvarla(v, n=4):
    return None if v is None else round(v, n)


def _gun_once(ref: str, gun: int) -> str:
    return (date.fromisoformat(ref[:10]) - timedelta(days=gun)).isoformat()


def temiz_kalemler(conn, year, company_id, kosul: str = "", kp=()) -> list:
    """Süzgeçteki (firma/yıl/alan + yetki) fiyatlı ve 10× şüphesiz kalemler — AE._kalemler + içgörü dizininin
    şüphe sınıfı (tek kaynak). `kosul`: ek kalem koşulu (oi/po takma adlarıyla). Tur 37-H: kalem düzeyi süzgeç yalnız
    eşleşen kalemleri bırakır (po_filter kalem kapsamı)."""
    flt, fp = po_filter(year, company_id, kalem="oi")
    sql = I._KALEM_SQL.format(cur=M.para_birimi_sql(), ukey=M.birim_sql(), kur=M.spend_sql("1.0"),
                              tl=M.kalem_tl_sql(), flt=flt + kosul)
    ks = [dict(r) for r in conn.execute(sql, list(fp) + list(kp))]
    sinif = I._veri(conn).sinif
    return [k for k in ks if I._fiyatli(k) and sinif.get(k["id"], ("temiz",))[0] == "temiz" and not I.iptal_kalem(k)]


def yillik_degisim(ks: list, ref: Optional[str]) -> dict:
    """Ürün → 12 ay değişim (DEGISIM_KURALI). ks: temiz_kalemler çıktısı. {pid: {pct, alim, para_birimi, birim,
    ilk, son, neden}}"""
    out = {}
    if not ref:
        return out
    bas = _gun_once(ref, PENCERE_GUN)
    seri = defaultdict(list)
    for k in ks:
        if bas < k["donem_tarihi"][:10] <= ref[:10]:
            seri[(k["product_id"], k["cur"], k["ukey"])].append(k)
    ana = {}
    for key, xs in seri.items():
        if key[0] not in ana or len(xs) > len(seri[ana[key[0]]]):
            ana[key[0]] = key
    for pid, key in ana.items():
        xs = sorted(seri[key], key=I._sira)
        gunler = defaultdict(list)
        for k in xs:
            gunler[k["donem_tarihi"][:10]].append(k)
        g = sorted(gunler)
        r = {"pct": None, "alim": len(xs), "para_birimi": key[1], "birim": key[2] or None, "neden": None,
             "ilk": None, "son": None}
        if len(g) < 2:
            r["neden"] = "tek alım günü"
        else:
            f0, f1 = I._ort(gunler[g[0]])[0], I._ort(gunler[g[-1]])[0]
            r["ilk"], r["son"] = {"tarih": g[0], "fiyat": _yuvarla(f0)}, {"tarih": g[-1], "fiyat": _yuvarla(f1)}
            gun = I._gun(g[0], g[-1])
            if gun is None or gun < I.MIN_ARA_GUN:
                r["neden"] = f"ilk ve son alım arası {I.MIN_ARA_GUN} günden kısa"
            elif not f0 or I._supheli(f1, f0):
                r["neden"] = "10× şüpheli fark"
            else:
                r["pct"] = round((f1 / f0 - 1) * 100, 2)
        out[pid] = r
    return out


def aylik_seriler(ks: list, sahip, ref: Optional[str]) -> list:
    """Üst üste çizim serileri: para birimi + ölçü birimi başına AYRI panel; her kayıt için aylık miktar ağırlıklı
    ortalama (AE._aylik_fiyat — Fiyat ekranıyla aynı). `sahip(k)`: kalemin ait olduğu sütun kimliği."""
    if not ref:
        return []
    bas = _gun_once(ref, PENCERE_GUN)
    panel = defaultdict(lambda: defaultdict(list))
    for k in ks:
        if bas < k["donem_tarihi"][:10] <= ref[:10]:
            panel[(k["cur"], k["ukey"])][sahip(k)].append(k)
    out = []
    for (cur, ukey), kayitlar in sorted(panel.items(), key=lambda x: (x[0][0] not in ("TL", "TRY"), x[0][0], x[0][1] or "")):
        seriler = []
        for kid, xs in kayitlar.items():
            ay = AE._aylik_fiyat(xs)
            seriler.append({"id": kid, "alim": len(xs),
                            "aylik": [{"ay": m, "fiyat": _yuvarla(ay[m])} for m in sorted(ay)]})
        out.append({"para_birimi": cur, "birim": ukey or None, "seriler": seriler})
    return out


def _sutun_yok(i) -> dict:
    """Görünmeyen ya da var olmayan kayıt: istenen değer YANKILANMAZ (teklif anahtarı metin taşır); sütun sırası
    istek sırasıdır."""
    return {"id": None, "baslik": None, "alt": None, "bulunamadi": True}


# ─── Ürün ─────────────────────────────────────────────────────────────────────────────────────────

@router.get("/urun")
def karsilastir_urun(id: Optional[List[int]] = Query(None), year: Optional[int] = None,
                     company_id: Optional[int] = None):
    """2–6 ürün yan yana: harcama/sipariş (işaretsiz), tedarikçi sayısı, son fiyat (aynı pb+birim), 12 ay değişim,
    en ucuz tedarikçi, tasarruf fırsatı (en büyük fırsat), risk + fiyat geçmişi serileri (pb+birim başına panel)."""
    ids = kimlikler(id)
    conn = get_db()
    try:
        gor = {r["id"]: dict(r) for r in conn.execute(
            f"SELECT id, code, name FROM products WHERE id IN ({_ph(ids)})", ids)}
        liste = {r["product_id"]: r for r in P.urun_listesi(conn, year, company_id)["rows"] if r["product_id"] in gor}
        # veri tarihi sipariş düzeyinde (sorguda kalem satırı yok); TL karşılığı kalem kapsamlı (eşleşen kalem)
        sflt, sfp = po_filter(year, company_id, kalem=None)
        ref = M.ref_date(conn, sflt, sfp)
        flt, fp = po_filter(year, company_id, kalem="oi")
        gids = list(gor)
        ks = temiz_kalemler(conn, year, company_id, f" AND oi.product_id IN ({_ph(gids)})", gids) if gids else []
        degisim = yillik_degisim(ks, ref)
        seriler = aylik_seriler(ks, lambda k: k["product_id"], ref)
        # en ucuz tedarikçi: ürünün ana (en çok alımlı) serisinde tedarikçi başına SON fiyat; en düşüğü
        son_ted = {}
        for k in sorted(ks, key=I._sira):
            d = degisim.get(k["product_id"])
            if d and (k["cur"], k["ukey"] or None) == (d["para_birimi"], d["birim"]) and k["supplier_id"] is not None:
                son_ted[(k["product_id"], k["supplier_id"])] = k["unit_price"]
        en_ucuz = {}
        for (pid, sid), fiyat in son_ted.items():
            if pid not in en_ucuz or fiyat < en_ucuz[pid][1]:
                en_ucuz[pid] = (sid, fiyat)
        ted_ad = AE._adlar(conn, "suppliers", [v[0] for v in en_ucuz.values()])
        # son fiyatın TL karşılığı (döviz): son alımın kendi kuruyla; kur yoksa null
        tl_karsilik = {}
        for pid, r in liste.items():
            if r["currency"] and r["currency"] not in ("TL", "TRY") and r["last_unit_price"] is not None:
                x = conn.execute(f"""SELECT {M.spend_sql("1.0")} AS kur FROM order_items oi
                    JOIN purchase_orders po ON po.id = oi.order_id
                    WHERE oi.product_id = ? AND {M.para_birimi_sql()} = ? AND oi.unit_price > 0 {flt}
                    ORDER BY po.donem_tarihi IS NULL, po.donem_tarihi DESC, oi.id DESC LIMIT 1""",
                                 [pid, r["currency"]] + list(fp)).fetchone()
                tl_karsilik[pid] = _yuvarla(r["last_unit_price"] * x["kur"]) if x and x["kur"] else None
        ts = tasarruf(conn, year, company_id)
    finally:
        conn.close()
    firsat = defaultdict(lambda: defaultdict(float))
    teklifli, rakipsiz = set(), set()
    for it in ts.get("items") or []:
        if it["product_id"] in gor:
            if it["saving"] is None:       # Tur 81: rakipsiz kalem fırsat toplamına girmez; hepsi rakipsizse "veri yok"
                rakipsiz.add(it["product_id"])
                continue
            teklifli.add(it["product_id"])
            firsat[it["product_id"]][it["currency"]] += it["saving"]

    sutunlar = [({"id": i, "baslik": gor[i]["name"], "alt": gor[i]["code"], "bulunamadi": False}
                 if i in gor else _sutun_yok(i)) for i in ids]

    def her(fn):
        out = []
        for i in ids:
            if i not in gor:
                out.append(hucre(None, **{"not": "bulunamadı"}))
            elif i not in liste:
                out.append(hucre(None, **{"not": "bu süzgeçte alım yok"}))
            else:
                out.append(fn(i, liste[i]))
        return out

    harcama = her(lambda i, r: hucre(_yuvarla(r["total_spend"], 2), f"{r['order_count']} siparişten",
                                     kur_yok=r["missing_rate_items"]))
    siparis = her(lambda i, r: hucre(r["order_count"], f"{r['item_count']} kalemden"))
    tedarikci = her(lambda i, r: hucre(r["supplier_count"], f"{r['order_count']} siparişten",
                                       tek_kaynak=r["single_source"]))
    isaretle(tedarikci, "yuksek")
    son_fiyat = her(lambda i, r: hucre(r["last_unit_price"], "son alım", para_birimi=r["currency"],
                                       birim=(r["units"][0] if len(r["units"]) == 1 else None),
                                       tarih=(r["last_order_date"] or "")[:10] or None,
                                       tl_karsiligi=tl_karsilik.get(i),
                                       karsilastirilamaz=len(r["units"]) > 1))
    isaretle(son_fiyat, "dusuk", lambda h: (h.get("para_birimi"), h.get("birim")))

    def _degisim(i, r):
        d = degisim.get(i)
        if d is None:
            return hucre(None, **{"not": "son 12 ayda alım yok"})
        return hucre(d["pct"], f"{d['alim']} alımdan", para_birimi=d["para_birimi"], birim=d["birim"],
                     ilk=d["ilk"], son=d["son"], **({"not": d["neden"]} if d["neden"] else {}))
    degisim_h = her(_degisim)
    isaretle(degisim_h, "dusuk")

    def _ucuz(i, r):
        e = en_ucuz.get(i)
        if e is None:
            return hucre(None)
        return hucre(_yuvarla(e[1]), "son 12 ay, tedarikçi başına son fiyat", tedarikci_id=e[0],
                     tedarikci=ted_ad.get(e[0]), para_birimi=degisim[i]["para_birimi"], birim=degisim[i]["birim"])
    ucuz = her(_ucuz)

    def _firsat(i, r):
        if i not in teklifli:
            return hucre(None, **{"not": ("kapsam dışı" if ts.get("kapsam_disi") is not None else
                                          "rakip teklifi yok" if i in rakipsiz else "teklif bağı yok")})
        f = firsat[i]
        pb = r["currency"] if r["currency"] in f else sorted(f)[0]
        return hucre(round(f[pb], 2), f"{r['order_count']} siparişten", para_birimi=pb,
                     diger_para_birimleri={c: round(v, 2) for c, v in f.items() if c != pb} or None)
    tasarruf_h = her(_firsat)
    isaretle(tasarruf_h, "firsat", lambda h: h.get("para_birimi"))
    risk = her(lambda i, r: hucre(r["risk"] or None, "ürün listesi risk rozetleri",
                                  **({"not": "risk yok"} if not r["risk"] else {})))

    satirlar = [
        {"grup": "Harcama ve hacim"},
        satir("harcama_try", "Harcama TL", harcama, isaretli=False),
        satir("siparis", "Sipariş", siparis, isaretli=False),
        satir("tedarikci_sayisi", "Tedarikçi", tedarikci, isaretli=True),
        {"grup": "Fiyat"},
        satir("son_fiyat", "Son fiyat", son_fiyat, isaretli=True),
        satir("degisim_12_ay", "12 ay değişim", degisim_h, isaretli=True),
        satir("en_ucuz_tedarikci", "En ucuz tedarikçi", ucuz, isaretli=False),
        {"grup": "Fırsat ve risk"},
        satir("tasarruf", "Tasarruf fırsatı", tasarruf_h, isaretli=True),
        satir("risk", "Risk", risk, isaretli=False),
    ]
    return {"tur": "urun", "sutunlar": sutunlar, "satirlar": satirlar, "fiyat_serileri": seriler,
            "basis": {"donem": {"year": year, "company_id": company_id}, "referans_tarih": ref,
                      "isaret_kurali": ISARET_KURALI, "degisim_kurali": DEGISIM_KURALI,
                      "kur_kurali": M.KUR_KURALI, "sapma_kurali": P.SAPMA_KURALI,
                      "tasarruf_tanim": (ts.get("basis") or {}).get("tanim"),
                      "seri_kurali": "panel = para birimi + ölçü birimi; farklı olan aynı eksene konmaz; aylık miktar "
                                     "ağırlıklı ortalama (Fiyat ekranıyla aynı), alım olmayan ay yok (0 çizilmez)"}}


# ─── Tedarikçi ────────────────────────────────────────────────────────────────────────────────────

@router.get("/tedarikci")
def karsilastir_tedarikci(id: Optional[List[int]] = Query(None), year: Optional[int] = None,
                          company_id: Optional[int] = None):
    """2–6 tedarikçi: harcama/pay/6 ay eğilim (işaretsiz), OTIF, karne, gecikmiş sipariş, açık kalem + ortak ürün
    kesişimi ve ürün başına son birim fiyat (aynı pb + birim)."""
    ids = kimlikler(id)
    conn = get_db()
    try:
        gor = {r["id"]: dict(r) for r in conn.execute(
            f"SELECT id, name, vkn FROM suppliers WHERE id IN ({_ph(ids)})", ids)}
        gids = list(gor)
        suzgec = po_filter(year, company_id)
        flt, fp = suzgec
        rows, zb = [], {}
        if gids:
            where, wp = S.suppliers_where(ids=gids, suzgec=suzgec)
            kf, kp = kalem_suzgec_sql()   # Tur 37-F: tutar/pay listeyle aynı kalem düzeyi kuralla (S.kalem_kapsami)
            rows = [dict(r) for r in conn.execute(S.suppliers_query(where, po_flt=flt, oi_flt=kf), list(fp) + kp + wp)]
            zb = S._zenginlestir(conn, rows, suzgec, year, company_id)
        by = {r["id"]: r for r in rows}
        kr = {r["supplier_id"]: r for r in K.karne(conn, year, company_id)["rows"] if r["supplier_id"] in gor}
        acik = {r[0]: r[1] for r in conn.execute(
            f"""SELECT po.supplier_id, COUNT(oi.id) FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
                WHERE po.supplier_id IN ({_ph(gids)}) AND {M.BEKLEYEN_KALEM} {flt} GROUP BY po.supplier_id""",
            gids + list(fp))} if gids else {}
        ks = temiz_kalemler(conn, year, company_id, f" AND po.supplier_id IN ({_ph(gids)})", gids) if gids else []
        urun_ad = AE._adlar(conn, "products", list({k["product_id"] for k in ks}))
    finally:
        conn.close()

    sutunlar = [({"id": i, "baslik": gor[i]["name"], "alt": gor[i]["vkn"], "bulunamadi": False}
                 if i in gor else _sutun_yok(i)) for i in ids]

    def her(fn, kaynak):
        out = []
        for i in ids:
            if i not in gor:
                out.append(hucre(None, **{"not": "bulunamadı"}))
            elif kaynak.get(i) is None or not (by.get(i) or {}).get("order_count"):
                out.append(hucre(None, **{"not": "bu süzgeçte sipariş yok"}))
            else:
                out.append(fn(i, kaynak[i]))
        return out

    harcama = her(lambda i, r: hucre(_yuvarla(r["total_spend"], 2), f"{r['order_count']} siparişten",
                                     kur_yok=r["missing_rate_items"]), by)
    pay = her(lambda i, r: hucre(r["spend_share_pct"], "görünür süzgeçteki tüm kur çevrimli harcama"), by)
    egilim = her(lambda i, r: hucre(r["trend_6m"], f"son 6 ay · referans {zb.get('reference_date')}"), by)
    # Tur 17 H1: iki ayrı ölçü, iki ayrı ad — "Zamanında ve tam" (termine göre OTIF, TEK tanım icgoru.termin_ozeti;
    # karne zamaninda_pct) ve "Tam teslim" (termine bakmaz, otif_sql). Tek satırda karışmaz.
    zamaninda = her(lambda i, r: hucre(_yuvarla(r.get("zamaninda_pct"), 2), f"{r.get('zamaninda_n') or 0} kalemden",
                                       **({"not": r.get("zamaninda_neden")} if r.get("zamaninda_neden") else {})), kr)
    isaretle(zamaninda, "yuksek")
    otif = her(lambda i, r: hucre(_yuvarla(r.get("otif_pct"), 2), f"{r.get('otif_n') or 0} kalemden",
                                  teslim_durumu_bos=r.get("missing_delivery_status")), kr)
    isaretle(otif, "yuksek")
    karne_h = her(lambda i, r: hucre(r.get("total_score"), f"{r.get('total_score_dims') or 0} boyuttan",
                                     sira=r.get("rank")), kr)
    isaretle(karne_h, "yuksek")
    gecikme = her(lambda i, r: hucre(r["risk"]["delayed_orders"], "gecikmiş sipariş (risk ucuyla aynı tanım)"), by)
    isaretle(gecikme, "dusuk")
    acik_h = her(lambda i, r: hucre(acik.get(i, 0), "bekleyen kalem"), by)
    satirlar = [
        {"grup": "Harcama"},
        satir("harcama_try", "Harcama TL", harcama, isaretli=False),
        satir("pay", "Pay", pay, isaretli=False),
        satir("egilim_6_ay", "6 ay eğilim", egilim, isaretli=False),
        {"grup": "Teslim ve karne"},
        satir("zamaninda", "Zamanında ve tam teslim", zamaninda, isaretli=True),
        satir("otif", "Tam teslim", otif, isaretli=True),
        satir("karne", "Karne", karne_h, isaretli=True),
        satir("gecikme", "Gecikmiş sipariş", gecikme, isaretli=True),
        satir("acik_kalem", "Açık kalem", acik_h, isaretli=False),
    ]

    # Ortak ürünler: ürün başına hangi tedarikçiler satıyor (süzgeç kapsamı) + aynı pb/birimde SON birim fiyat
    son = {}
    for k in sorted(ks, key=I._sira):
        son[(k["product_id"], k["cur"], k["ukey"], k["supplier_id"])] = k
    satanlar = defaultdict(set)
    for (pid, cur, ukey, sid) in son:
        satanlar[pid].add(sid)
    ortak = {pid for pid, ss in satanlar.items() if len(ss) >= 2}
    hepsi = {pid for pid, ss in satanlar.items() if len(ss) == len(gids) and len(gids) >= 2}
    urun_sat = []
    for pid in ortak:
        anahtarlar = {(cur, ukey) for (p, cur, ukey, _s) in son if p == pid}
        for cur, ukey in sorted(anahtarlar, key=lambda x: (x[0], x[1] or "")):
            hs = []
            for i in ids:
                k = son.get((pid, cur, ukey, i))
                hs.append(hucre(k["unit_price"], "son alım", tarih=k["donem_tarihi"][:10]) if k else
                          hucre(None, **{"not": "satmıyor"}))
            if sum(h["deger"] is not None for h in hs) < 2:
                continue
            isaretle(hs, "dusuk")
            urun_sat.append({"urun_id": pid, "urun": urun_ad.get(pid), "para_birimi": cur, "birim": ukey or None,
                             "satan": sum(h["deger"] is not None for h in hs), "fiyatlar": hs})
    urun_sat.sort(key=lambda r: (-r["satan"], r["urun"] or "", r["para_birimi"]))
    ciftler = []
    for a in range(len(gids)):
        for b in range(a + 1, len(gids)):
            n = sum(1 for ss in satanlar.values() if gids[a] in ss and gids[b] in ss)
            ciftler.append({"a": gids[a], "b": gids[b], "ortak_urun": n})
    ortak_endeks = _ortak_sepet_endeksi(ks, gids, urun_ad)
    return {"tur": "tedarikci", "sutunlar": sutunlar, "satirlar": satirlar, "ortak_endeks": ortak_endeks,
            "ortak_urunler": {"hepsinde": len(hepsi), "en_az_iki": len(ortak), "ciftler": ciftler,
                              "satirlar": urun_sat, "toplam_satir": len(urun_sat),
                              # Tur 35-D: sessiz kesme yok — tüm satırlar döner; çekmece ilk ORTAK_URUN_EN_COK'u gösterir, "Tümünü göster" kalanı açar
                              "ilk_gosterilen": ORTAK_URUN_EN_COK},
            "basis": {"donem": {"year": year, "company_id": company_id}, "isaret_kurali": ISARET_KURALI,
                      "kur_kurali": M.KUR_KURALI, "karne": K.TOPLAM_KURALI,
                      "ortak_urun_kurali": ("süzgeç kapsamında her iki (ya da tüm) tedarikçiden en az bir fiyatlı, "
                                            "10× şüphesiz alım; fiyat = tedarikçinin o ürün + para birimi + ölçü "
                                            "birimindeki SON alımı; farklı pb/birim ayrı satır"),
                      "risk_tanim": zb.get("risk_tanim"), "trend_note": zb.get("trend_note")}}


ORTAK_SEPET_KURALI = ("ortak sepet: süzgeç kapsamında (dönem + firma yetkisi) en az iki seçili tedarikçinin sattığı ürün "
                      "anahtarları (ürün + para birimi + ölçü birimi); her tedarikçinin serisi sepetin kendi sattığı "
                      "kısmından · ")


def _ortak_sepet_endeksi(ks: list, gids: list, urun_ad: dict) -> dict:
    """Tur 37-A: Karşılaştır çekmecesi › ortak ürün aylık fiyat endeksi. Hesap Tedarikçi çekmecesinin sepet endeksinin
    KENDİSİ (analiz_ekranlari.sepet_endeksi — tutar ağırlıklı zincir, kur yoksa ağırlık bilinmez → çift hariç ve
    sayılır); yalnız sepet ORTAK anahtarlarla sınırlı. `ks` = temiz_kalemler (süzgeç + yetki + 10× şüphesiz)."""
    satan = defaultdict(set)
    for k in ks:
        satan[(k["product_id"], k["cur"], k["ukey"])].add(k["supplier_id"])
    ortak = {a for a, ss in satan.items() if len(ss) >= 2}
    aylar = AE._donem(ks)["aylar"]
    grup = defaultdict(list)
    for k in sorted(ks, key=I._sira):
        a = (k["product_id"], k["cur"], k["ukey"])
        if a in ortak:
            grup[(a, k["supplier_id"])].append(k)
    seriler = []
    for i in gids:
        e = AE.sepet_endeksi({a: xs for (a, s), xs in grup.items() if s == i}, aylar, urun_ad)
        seriler.append({"id": i, "degerler": e["degerler"], "cift": e["cift"], "durum": e["durum"], "son": e["son"],
                        "degisim_pct": e["degisim_pct"], "urun": e["urun"], "hesaplanan_ay": e["hesaplanan_ay"],
                        "tutar_bilinmeyen_cift": e["tutar_bilinmeyen_cift"], "suphe_disi_oran": e["suphe_disi_oran"]})
    if not ortak:
        neden = "Seçili tedarikçilerin bu süzgeçte ortak ürünü yok — ortak sepet endeksi kurulamaz"
    elif not any(x["durum"] == "hesaplandi" for x in seriler):
        neden = (f"Ortak sepette hiçbir ayda en az {AE.ENDEKS_MIN_CIFT} ürün çifti yok — endeks çizilmez "
                 "(ay köprülenmez)")
    else:
        neden = None
    return {"aylar": aylar, "etiketler": [AE._ay_etiketi(m) for m in aylar], "sepet_urun": len(ortak),
            "seriler": seriler, "min_cift": AE.ENDEKS_MIN_CIFT, "neden": neden,
            "tutar_bilinmeyen_cift": sum(x["tutar_bilinmeyen_cift"] for x in seriler),
            "kural": ORTAK_SEPET_KURALI + AE.SEPET_KURALI, "kur_kurali": M.KUR_KURALI}


TERMIN_DAYANAK = {"zamaninda_tam": "zamanında teslim", "gec_tam": "geç teslim (stok girişi − termin)",
                  "eksik_gecikmis": "kısmi teslim, kalanı gecikmiş (veri tarihi − termin)",
                  "gecikmis_acik": "teslim edilmedi (veri tarihi − termin)",
                  "kapandi_eksik": "kısmi teslimle kapandı, zamanında",
                  "kapandi_eksik_gec": "kısmi teslimle kapandı, geç (stok girişi − termin)",
                  "zamaninda_sapma": "zamanında, miktar toleransı dışında",
                  "gec_sapma": "geç ve miktar toleransı dışında (stok girişi − termin)"}
TERMIN_NOT = {"iptal": "kalem iptal", "durum_yok": "teslim durumu boş", "tarih_yok": "stok giriş tarihi boş",
              "bekliyor": "termin henüz gelmedi", "kapandi_tarihsiz": "kapanmış, stok giriş tarihi boş",
              "miktar_yok": "sipariş miktarı boş"}          # termin_yok → "veri yok" (hucre varsayılanı)


# ─── Sipariş kalemi ───────────────────────────────────────────────────────────────────────────────

@router.get("/kalem")
def karsilastir_kalem(id: Optional[List[int]] = Query(None)):
    """2–6 sipariş kalemi: talep → onay ve onay → teslim süresi, birim fiyat (aynı pb + birim), ortalamaya göre
    (aynı ürün + pb + birim, kalemin onayından önceki 12 ay, kalem hariç), teslim ve fatura durumu (işaretsiz).
    Dönem/firma süzgeci UYGULANMAZ (seçilen kalemler); firma ve veri yetkisi uygulanır."""
    ids = kimlikler(id)
    conn = get_db()
    try:
        flt, fp = po_filter(None, None, alanlar=(), secim=None)
        sql = I._KALEM_SQL.format(cur=M.para_birimi_sql(), ukey=M.birim_sql(), kur=M.spend_sql("1.0"),
                                  tl=M.kalem_tl_sql(), flt=flt + f" AND oi.id IN ({_ph(ids)})")
        gor = {r["id"]: dict(r) for r in conn.execute(sql, list(fp) + ids)}
        pids = list({k["product_id"] for k in gor.values() if k["product_id"] is not None})
        ks = temiz_kalemler(conn, None, None, f" AND oi.product_id IN ({_ph(pids)})", pids) if pids else []
        urun_ad = AE._adlar(conn, "products", pids)
        ted_ad = AE._adlar(conn, "suppliers", [k["supplier_id"] for k in gor.values()])
        # termin gecikmesi: kalem içgörüsüyle AYNI veri tarihi (firmanın en son onayı) ve AYNI sınıflama
        refs = {c: M.ref_date_firma(conn, c) for c in {k["company_id"] for k in gor.values()}}
        tol = M.miktar_toleransi(conn)      # Tur 47 B: termin hücresinin "tam"ı Özet OTIF ile aynı tolerans
    finally:
        conn.close()
    sutunlar = [({"id": i, "baslik": f"{gor[i]['order_no']}", "alt": urun_ad.get(gor[i]["product_id"]),
                  "tedarikci": ted_ad.get(gor[i]["supplier_id"]), "siparis_id": gor[i]["order_id"],
                  "bulunamadi": False} if i in gor else _sutun_yok(i)) for i in ids]

    def her(fn):
        return [fn(gor[i]) if i in gor else hucre(None, **{"not": "bulunamadı"}) for i in ids]

    def _sure(a, b, ad):
        def f(k):
            g = I._gun(k[a], k[b]) if k[a] and k[b] else None
            if not lead_ok(g):
                return hucre(None, ad, **{"not": VERI_YOK if g is None else
                                          "tutarsız tarih (bitiş başlangıçtan önce; hesaba girmez)" if lead_negatif(g)
                                          else f"{LEAD_MAX_DAYS} gün üstü süre (hesaba girmez)"})
            return hucre(g, ad)
        return f
    talep_onay = her(_sure("request_date", "approval_date", "talep ve onay tarihinden"))
    isaretle(talep_onay, "dusuk")
    onay_teslim = her(_sure("approval_date", "stock_entry_date", "onay ve stok giriş tarihinden"))
    isaretle(onay_teslim, "dusuk")
    fiyat = her(lambda k: hucre(k["unit_price"] if k["unit_price"] and k["unit_price"] > 0 else None, "kalem",
                                para_birimi=k["cur"], birim=k["ukey"] or None))
    isaretle(fiyat, "dusuk", lambda h: (h.get("para_birimi"), h.get("birim")))

    def _ort(k):
        if not (k["unit_price"] and k["unit_price"] > 0 and k["donem_tarihi"]):
            return hucre(None)
        bas = _gun_once(k["donem_tarihi"], PENCERE_GUN)
        xs = [x for x in ks if x["id"] != k["id"] and (x["product_id"], x["cur"], x["ukey"]) ==
              (k["product_id"], k["cur"], k["ukey"]) and bas < x["donem_tarihi"][:10] <= k["donem_tarihi"][:10]]
        if len(xs) < M.FIYAT_MIN_KALEM:
            return hucre(None, f"{len(xs)} alım", **{"not": f"ortalama için en az {M.FIYAT_MIN_KALEM} alım"})
        o = I._ort(xs)[0]
        return hucre(round((k["unit_price"] / o - 1) * 100, 2) if o else None,
                     f"aynı ürün, önceki 12 ay, {len(xs)} alım", ortalama=_yuvarla(o))
    ort = her(_ort)
    isaretle(ort, "dusuk")
    def _termin(k):
        s, g = I.termin_sinifi(k, refs.get(k["company_id"]), tol)
        if s in I.DEGERLENDIRILEN:
            return hucre(0 if s in ("zamaninda_tam", "zamaninda_sapma") else g, TERMIN_DAYANAK[s], termin=k["promised_date"])
        return hucre(None, **({"not": TERMIN_NOT[s]} if s in TERMIN_NOT else {}))
    termin = her(_termin)
    isaretle(termin, "dusuk")
    teslim = her(lambda k: hucre((k["delivery_status"] or "").strip(BOSLUK) or None, "teslim durumu",
                                 miktar=k["quantity"], teslim_alinan=k["received_qty"]))
    fatura = her(lambda k: hucre((k["invoice_status"] or "").strip(BOSLUK) or None, "fatura durumu"))
    satirlar = [
        {"grup": "Süreç"},
        satir("talep_onay_gun", "Talep → onay", talep_onay, isaretli=True),
        satir("onay_teslim_gun", "Onay → teslim", onay_teslim, isaretli=True),
        {"grup": "Fiyat"},
        satir("birim_fiyat", "Birim fiyat", fiyat, isaretli=True),
        satir("ortalamaya_gore", "Ortalamaya göre", ort, isaretli=True),
        {"grup": "Teslim ve fatura"},
        satir("termin_gecikme_gun", "Termine göre gecikme", termin, isaretli=True),
        satir("teslim", "Teslim", teslim, isaretli=False),
        satir("fatura", "Fatura", fatura, isaretli=False),
    ]
    return {"tur": "kalem", "sutunlar": sutunlar, "satirlar": satirlar,
            "basis": {"isaret_kurali": ISARET_KURALI, "sure_kurali": f"0–{LEAD_MAX_DAYS} gün dışı süre hesaba girmez (metrik kuralı)",
                      "ortalama_kurali": ("aynı ürün + para birimi + ölçü birimi, kalemin dönem tarihinden önceki "
                                          f"{PENCERE_GUN} gün, kalemin kendisi hariç, miktar ağırlıklı; 10× şüpheli "
                                          "alım girmez"),
                      "termin": ("termine göre gecikme günü (0 = zamanında); termin boşsa veri yok · "
                                 f"veri tarihi: kalemin firmasında {M.REF_KURALI} · {I.TERMIN_KURALI}")}}


# ─── Teklif grubu ─────────────────────────────────────────────────────────────────────────────────

def _evrak_dusen_notlari(conn, eksik, ek) -> dict:
    """45-E2 S7: listede olmayan grup evrak tipi kapsamı yüzünden mi düştü? Tek grup hesabı (aynı compute_comparisons)
    düşen grup sayarsa not = evrak veri yok metni ("teklif analizi yalnız … evraklarında"); değilse "bulunamadı"."""
    if not ek or not ek.get("dusen_grup"):
        return {}
    out, evrak = {}, teklif_evrak_tipleri(conn)
    for k in eksik:
        try:
            anahtar = Q.parse_key(k)
        except HTTPException:
            continue
        _, b = Q.compute_comparisons(conn, None, None, key=anahtar)
        e = b.get("evrak_kapsami") or {}
        if e.get("dusen_grup"):
            out[k] = teklif_evrak_veri_yok(evrak)
    return out


@router.get("/teklif")
def karsilastir_teklif(key: Optional[List[str]] = Query(None)):
    """2–6 teklif grubu: teklif sayısı (çok iyi), fiyat aralığı ve fark % (grubun kendi para biriminde; yalnız aynı
    para biriminde işaret), seçilen − rakip en ucuz (az iyi), tasarruf (fazla ödenen; en büyük fırsat)."""
    keys = kimlikler(key, "key")
    conn = get_db()
    try:
        groups, basis = Q.compute_comparisons(conn, None, None)
        by = {g["key"]: g for g in groups if g["key"] in keys}
        evrak_notu = _evrak_dusen_notlari(conn, [k for k in keys if k not in by], basis.get("evrak_kapsami"))
    finally:
        conn.close()
    sutunlar = [({"id": k, "baslik": by[k]["internal_req_no"], "alt": by[k]["product_name"], "bulunamadi": False}
                 if k in by else _sutun_yok(k)) for k in keys]

    def her(fn):
        return [fn(by[k]) if k in by else hucre(None, **{"not": evrak_notu.get(k, "bulunamadı")}) for k in keys]
    sayi = her(lambda g: hucre(g["quote_count"], f"{g['supplier_count']} tedarikçiden",
                               **({"not": "tek teklif"} if g["quote_count"] == 1 else {})))
    isaretle(sayi, "yuksek")

    def _aralik(g):
        if g["quote_count"] < 2 or g["min_price"] is None:
            return hucre(None, f"{g['quote_count']} teklif", **{"not": "tek teklifte aralık yok"})
        return hucre(g["spread_pct"], f"{g['quote_count']} teklif", para_birimi=g["currency"],
                     en_ucuz=g["min_price"], en_pahali=g["max_price"])
    aralik = her(_aralik)
    isaretle(aralik, "dusuk", lambda h: h.get("para_birimi"))     # PUAN 12 karar 1: yalnız aynı para biriminde

    def _secilen(g):
        w = g.get("winner")
        if not w:
            return hucre(None, **{"not": "seçilen bilinmiyor"})
        return hucre(w["quote_price"], "sipariş bağı", para_birimi=w["currency"], tedarikci=w["supplier_name"],
                     tedarikci_id=w["supplier_id"], en_ucuz_secildi=g.get("winner_is_cheapest"))
    secilen = her(_secilen)

    def _fark(g):
        w = g.get("winner")
        # Tur 81-B: kıyas fazla ödenenle aynı (rakiplerin en ucuzu); rakip yoksa kıyas yok. Eksi = rakiplerden ucuza alındı.
        if not w or g["rakip_en_ucuz"] is None or Q._cur(w["currency"]) != g["currency"]:
            return hucre(None)
        fark_ = round(w["quote_price"] - g["rakip_en_ucuz"], 6)
        return hucre(fark_, "seçilen − rakip en ucuz", para_birimi=g["currency"], miktar=w["ordered_qty"],
                     tutar=round(fark_ * w["ordered_qty"], 2) if w["ordered_qty"] else None)
    fark = her(_fark)
    isaretle(fark, "dusuk", lambda h: h.get("para_birimi"))

    def _odenen(g):
        if g.get("overpaid") is None:
            return hucre(None, **{"not": g.get("overpaid_status") or VERI_YOK})
        return hucre(g["overpaid"], "fazla ödenen (seçilen − rakip en ucuz) × miktar", para_birimi=g["currency"])
    tasarruf_h = her(_odenen)
    isaretle(tasarruf_h, "firsat", lambda h: h.get("para_birimi"))
    satirlar = [
        {"grup": "Teklifler"},
        satir("teklif_sayisi", "Teklif sayısı", sayi, isaretli=True),
        satir("fiyat_araligi", "Fiyat aralığı", aralik, isaretli=True),
        {"grup": "Seçim"},
        satir("secilen", "Seçilen", secilen, isaretli=False),
        satir("secilen_eksi_en_ucuz", "Seçilen − rakip en ucuz", fark, isaretli=True),
        satir("tasarruf", "Tasarruf", tasarruf_h, isaretli=True),
    ]
    return {"tur": "teklif", "sutunlar": sutunlar, "satirlar": satirlar,
            "basis": {"isaret_kurali": ISARET_KURALI, "kaynak": "quotes.compute_comparisons (Teklifler ekranıyla aynı)",
                      "para_birimi": "aralık ve fark her grubun kendi para biriminde; işaret yalnız aynı para biriminde"}}


# ─── Tesis karşılaştırma (Tur 77) ─────────────────────────────────────────────────────────────────
# Tutar kalem düzeyinde: karışık sipariş kalem bazında bölünür; atanmamış kalem hiçbir sütuna girmez, ayrı döner.
# Fark hesabı ekranın işi: uç, istenen tesis sırasıyla ham değerleri verir.

TESIS_DONEM_KURALI = ("Yıl süzgeci, kalemin bağlı olduğu siparişin dönem tarihine (sipariş tarihi, yoksa onay tarihi) "
                      "uygulanır; yıl boşsa tüm dönemler. Dönem tarihi olmayan kalem yıl seçiliyken girmez, sayısı "
                      "tarihsiz_kalem alanındadır. Gecikme yaşı seçili yıla değil tesisin firmasının son veri tarihine göre "
                      "hesaplanır.")
TESIS_YON_KURALI = ("yon: yüksek değerin anlamı (iyi | kotu); harcama, açık tutar ve sayımlarda null. İşaret yalnız yönü "
                    "anlamlı ölçüde ve satırdaki tüm tesisler ölçülebiliyorsa verilir; eşit değerler işaret almaz")
_HARFLER = "ABCDEF"
# (grup, [(anahtar, etiket, birim, yon)]): yon = yüksek değerin anlamı
_TESIS_OLCULERI = (
    ("Hacim", (("harcama", "Harcama", "TL", None), ("siparis", "Sipariş sayısı", "adet", None),
               ("kalem", "Kalem sayısı", "adet", None), ("tedarikci", "Tedarikçi sayısı", "adet", None))),
    ("Teslim", (("ort_teslim", "Ortalama teslim", "gün", "kotu"), ("zamaninda", "Zamanında teslim", "%", "iyi"))),
    ("Açık", (("gecikmis", "Gecikmiş açık kalem", "adet", "kotu"), ("acik_tutar", "Açık tutar", "TL", None))),
)


def _bos_yil(v):
    return None if v == "" else v


YilParam = Annotated[Optional[int], BeforeValidator(_bos_yil), Query()]


def _say(kosul: str) -> str:
    return f"SUM(CASE WHEN {kosul} THEN 1 ELSE 0 END)"


def _veri_yok_hucreleri() -> dict:
    return {a: hucre(None, "0 kalem", kalem=0) for _, olcu in _TESIS_OLCULERI for a, *_ in olcu}


def _tesis_hucreleri(o, ks: list, ref: Optional[str], tol: float) -> dict:
    """Tek tesisin sekiz ölçüsü. `o`: SQL toplamı, `ks`: iptal dahil kalem satırları. Kalem yoksa hepsi veri yok."""
    kalem = o["kalem"] if o else 0
    if not kalem:
        return _veri_yok_hucreleri()
    say = f"{kalem} kalem"
    t = I.termin_ozeti(ks, ref, tol)
    zamaninda_ek = {}
    if t["otif_pct"] is None and t["haric"].get("termin_yok"):
        zamaninda_ek["not"] = f"termini boş {t['haric']['termin_yok']} kalem"
    g = I.gecikmis_kalem_ozeti(ks, ref)
    if ref is None or g["durum"] != "hesaplandi":
        gecikmis = hucre(None, f"termini boş {g['termin_yok']} kalem", kalem=0)
    else:
        gecikmis = hucre(g["sayi"], f"{g['terminli_acik']} terminli açık kalem", kalem=g["terminli_acik"])
    acik = [k for k in ks if I._bekleyen(k)]
    yerel = [I.acik_kisim_tutari(k) for k in acik]
    tl = [I._tl_carp(v, k) for v, k in zip(yerel, acik)]
    bilinen = [v for v in tl if v is not None]
    tutar_yok = sum(1 for v in yerel if v is None)
    # Açık kalem yok = ölçülmüş sıfır; açık kalem var, tutarı bilinmiyor = veri yok
    acik_deger = 0.0 if not acik else I._topla(bilinen)
    return {
        "harcama": hucre(_yuvarla(o["harcama"], 2), f"{o['harcama_kalem']} kalem", kalem=o["harcama_kalem"],
                         kur_yok=o["kur_yok"], tutar_yok=o["tutar_yok"]),
        "siparis": hucre(o["siparis"], say, kalem=kalem),
        "kalem": hucre(kalem, say, kalem=kalem),
        "tedarikci": hucre(o["tedarikci"] or None, say, kalem=kalem),
        "ort_teslim": hucre(_yuvarla(o["ort_teslim"], 1), f"{o['teslim_kalem']} kalem", kalem=o["teslim_kalem"]),
        "zamaninda": hucre(t["otif_pct"], f"{t['zamaninda_tam']}/{t['degerlendirilen']} kalem", kalem=t["degerlendirilen"],
                           **zamaninda_ek),
        "gecikmis": gecikmis,
        "acik_tutar": hucre(acik_deger, f"{len(bilinen)}/{len(acik)} açık kalem", kalem=len(bilinen),
                            kur_yok=len(acik) - len(bilinen) - tutar_yok, tutar_yok=tutar_yok),
    }


@router.get("/tesis")
def karsilastir_tesis(tesis: Optional[List[int]] = Query(None), yil: YilParam = None):
    """Seçili tesislerin sekiz ölçüsü, istenen sırada. 400: kimlik sayısı (2-6) ya da tesis kapısı kapalı. 403: görünmeyen ve
    var olmayan kimlik aynı `TESIS_YETKISIZ` (yöneticide de; varlık sızmaz). Veri yoksa `deger: null`, 0 değil."""
    ids = kimlikler(tesis, "tesis")
    yil, _ = secimde_suzgecsiz(yil, None)
    ph = _ph(ids)
    conn = get_db()
    try:
        if not tesis_svc.boyut_acik(conn):
            raise HTTPException(400, "Tesis karşılaştırması kapalı: tesis boyutu açılmalı ve kalemlere tesis atanmış olmalı")
        kim = {r[0]: {"company_id": r[1], "firma": r[2]} for r in conn.execute(
            f"SELECT t.id, t.company_id, c.code FROM tesisler t JOIN companies c ON c.id = t.company_id WHERE t.id IN ({ph})", ids)}
        if len(kim) < len(ids):
            raise HTTPException(403, TESIS_YETKISIZ)
        sozluk = tesis_svc.etiket_sozlugu(conn)
        flt, fp = po_filter(yil, None, kalem="oi")
        tum_flt, tum_fp = po_filter(None, None, kalem="oi")
        secili = f" AND oi.tesis_id IN ({ph})"
        kaynak = "FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id"
        lead = lead_days_sql()
        spend = M.spend_sql("oi.amount_excl_tax")
        olcu = {r["tid"]: dict(r) for r in conn.execute(f"""
            SELECT oi.tesis_id AS tid, COUNT(CASE WHEN {M.IPTAL_DISI} THEN oi.id END) AS kalem,
                   {M.siparis_sayisi_sql()} AS siparis,
                   COUNT(DISTINCT CASE WHEN {M.IPTAL_DISI} THEN po.supplier_id END) AS tedarikci,
                   {M.harcama_toplam_sql()} AS harcama, {_say(f"{spend} IS NOT NULL")} AS harcama_kalem,
                   {_say(f"{M.yerel_degil_sql()} AND {M.rate_missing_sql()}")} AS kur_yok,
                   {_say(f"{M.IPTAL_DISI} AND oi.amount_excl_tax IS NULL")} AS tutar_yok,
                   {lead_avg_sql(lead)} AS ort_teslim, {_say(lead_valid_sql(lead))} AS teslim_kalem
            {kaynak} WHERE 1=1 {flt}{secili} GROUP BY oi.tesis_id""", [*fp, *ids])}
        kalemler = defaultdict(list)
        for r in conn.execute(I._KALEM_SQL.format(cur=M.para_birimi_sql(), ukey=M.birim_sql(), kur=M.spend_sql("1.0"),
                                                  tl=M.kalem_tl_sql(), flt=flt + secili), [*fp, *ids]):
            kalemler[r["tesis_id"]].append(dict(r))
        tol = M.miktar_toleransi(conn)
        firma_ref = {cid: M.ref_date_firma(conn, cid) for cid in {k["company_id"] for k in kim.values()}}
        hucreler = {i: _tesis_hucreleri(olcu.get(i), kalemler[i], firma_ref[kim[i]["company_id"]], tol) for i in ids}

        d = conn.execute(f"SELECT MIN(po.donem_tarihi), MAX(po.donem_tarihi) {kaynak} WHERE {M.IPTAL_DISI} {flt}{secili}",
                         [*fp, *ids]).fetchone()
        tarihsiz = conn.execute(f"SELECT COUNT(*) {kaynak} WHERE {M.IPTAL_DISI} AND po.donem_tarihi IS NULL {tum_flt}{secili}",
                                [*tum_fp, *ids]).fetchone()[0]
        yillar = [int(r[0]) for r in conn.execute(
            f"SELECT DISTINCT substr(po.donem_tarihi, 1, 4) AS y {kaynak} WHERE po.donem_tarihi IS NOT NULL AND {M.IPTAL_DISI} "
            f"{tum_flt}{secili} ORDER BY y DESC", [*tum_fp, *ids]) if str(r[0]).isdigit()]

        cids = sorted({k["company_id"] for k in kim.values()})
        firma_kosul = f" AND oi.tesis_id IS NULL AND po.company_id IN ({_ph(cids)})"
        a = conn.execute(f"SELECT COUNT(CASE WHEN {M.IPTAL_DISI} THEN oi.id END), {M.harcama_toplam_sql()} {kaynak} "
                         f"WHERE 1=1 {flt}{firma_kosul}", [*fp, *cids]).fetchone()
        a_tum = conn.execute(f"SELECT COUNT(CASE WHEN {M.IPTAL_DISI} THEN oi.id END) {kaynak} WHERE 1=1 {tum_flt}{firma_kosul}",
                             [*tum_fp, *cids]).fetchone()[0]
        kar_kosul = f"{M.IPTAL_DISI} AND po.tesis_durumu = 'karisik' {flt}{secili}"
        kar_toplam = conn.execute(f"SELECT COUNT(DISTINCT po.id) {kaynak} WHERE {kar_kosul}", [*fp, *ids]).fetchone()[0]
        kar = {r[0]: (r[1], r[2]) for r in conn.execute(
            f"SELECT oi.tesis_id, COUNT(DISTINCT po.id), {M.harcama_toplam_sql()} {kaynak} WHERE {kar_kosul} GROUP BY oi.tesis_id",
            [*fp, *ids])}
    finally:
        conn.close()

    harf = dict(zip(ids, _HARFLER))
    sutunlar = [tesis_svc.kirilim_satiri(sozluk, i, {"harf": harf[i], **kim[i], "kalem": hucreler[i]["kalem"]["kalem"]})
                for i in ids]
    satirlar = []
    for grup, olculer in _TESIS_OLCULERI:
        satirlar.append({"grup": grup})
        for anahtar, etiket, birim, yon in olculer:
            degerler = [hucreler[i][anahtar] for i in ids]
            if yon and all(h["deger"] is not None for h in degerler):
                isaretle(degerler, "yuksek" if yon == "iyi" else "dusuk")
            satirlar.append(satir(anahtar, etiket, degerler, birim=birim, yon=yon, isaretli=yon is not None))
    return {
        "tur": "tesis", "sutunlar": sutunlar, "satirlar": satirlar,
        "ozet": {"tesis_sayisi": len(ids), "firma_sayisi": len(cids), "kalem": sum(s["kalem"] for s in sutunlar),
                 "son_veri": d[1]},
        "donem": {"yil": yil, "ilk": d[0], "son": d[1], "tarihsiz_kalem": tarihsiz, "kural": TESIS_DONEM_KURALI},
        "yillar": yillar,
        "atanmamis": {"kalem": a[0], "tutar_try": _yuvarla(a[1], 2), "tum_donem_kalem": a_tum},
        "karisik": {"siparis": kar_toplam,
                    "sutunlar": [tesis_svc.kirilim_satiri(sozluk, i, {"harf": harf[i], "siparis": kar[i][0],
                                                                      "tutar_try": _yuvarla(kar[i][1], 2)})
                                 for i in ids if i in kar]},
        "basis": {"yon_kurali": TESIS_YON_KURALI, "null_value_means": "veri yok (0 değil)",
                  "atanmamis_kurali": "tesisi boş kalem hiçbir sütuna girmez; sayı ve tutar, seçili tesislerin firmaları için ayrı",
                  "karisik_kurali": "birden çok tesisli sipariş kalem bazında bölünür; her tesis yalnız kendi kaleminin tutarını alır",
                  "kaynak": "teslim: tesis listesi ve Risk ile aynı hesap (lead_valid_sql, termin_ozeti, gecikmis_kalem_ozeti)"},
    }


@router.get("/tesis.xlsx")
def karsilastir_tesis_xlsx(request: Request, tesis: Optional[List[int]] = Query(None), yil: YilParam = None,
                           user: dict = Depends(get_current_user)):
    """Ekran tablosunun aynısı: satır = ölçü, her tesise değer + dayanak sütunu. Kapı ve yetki `karsilastir_tesis` ile aynı."""
    from app.routers.export import EkranTablosu, ekran_tablosu_xlsx
    d = karsilastir_tesis(tesis, yil)
    sutunlar = [("Ölçü", "text", 26, lambda r: r["etiket"]), ("Birim", "text", 8, lambda r: r["birim"])]
    for n, s in enumerate(d["sutunlar"]):
        sutunlar.append((s["tesis"], "num", 24, lambda r, n=n: r["degerler"][n]["deger"]))
        sutunlar.append((f"{s['tesis']} dayanak", "text", 22,
                         lambda r, n=n: r["degerler"][n].get("not") or r["degerler"][n]["dayanak"]))
    ata, kar = d["atanmamis"], d["karisik"]
    tutar = "tutar veri yok" if ata["tutar_try"] is None else f"{M.tr_sayi(ata['tutar_try'], 2)} TL"
    notlar = [d["donem"]["kural"], f"Atanmamış kalem hiçbir sütuna girmez: {ata['kalem']} kalem, {tutar}",
              f"Karışık sipariş kalem bazında bölünür: {kar['siparis']} sipariş"]
    tablo = EkranTablosu(sayfa="Tesis karşılaştırma", sutunlar=sutunlar,
                         satirlar=[r for r in d["satirlar"] if "anahtar" in r], notlar=notlar)
    return ekran_tablosu_xlsx(request, user, ekran="tesis-karsilastirma", baslik="Tesis karşılaştırma", tablo=tablo,
                              suzgec={"yıl": yil if yil is not None else "Tümü",
                                      "tesisler": ", ".join(s["tesis"] for s in d["sutunlar"])})
