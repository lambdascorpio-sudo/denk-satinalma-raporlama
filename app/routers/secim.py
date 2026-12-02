"""
Seçim kapsamı — Toplu analiz (Tur 14B, Mesaj 12 R3). `GET /api/secim/analiz?tur=urun&id=..&year=&company_id=`

Seçim SÜZGEÇTEN BAĞIMSIZDIR (Tur 18E2 KAPI kararı, 18E6'da buraya da): analiz yalnız seçim + yetki (firma/sütun)
kapsamında hesaplanır — sayfa süzgeci (yıl/firma/alan) seçimi DARALTMAZ; liste/Excel ile aynı küme (filters.po_filter).
Süzgeç yalnız `genel` kıyasında ve `suzgec_disi` bilgi sayacında kullanılır ("bu süzgeçte görünmüyor" — analizden düşmez). Hesap KALEM düzeyinde (ürün seçimi = yalnız o ürünlerin kalemleri;
ürünü içeren siparişin diğer kalemleri girmez). Analizler panodakiyle AYNI kurallardan: kur (metrikler.spend_sql),
tasarruf (services.analytics.tasarruf), tek kaynak (metrikler.tek_kaynak), gecikme (metrikler.gecikmis_kosul),
önceki alıma göre pahalı (icgoru.onceki_alim_haritasi + onceki_alim_pahali_toplami), yoğunlaşma (metrikler.hhi_degeri),
12 ay değişim (karsilastir.yillik_degisim). Sipariş/tedarikçi seçimi mevcut uçlara `?secim=` ile de verilebilir
(filters.secim_kapsami). Görünmeyen (yetkisiz) ve var olmayan kimlik AYNI sayılır: `bulunamayan`.
"""
from collections import defaultdict
from contextlib import contextmanager
from typing import List, Optional

from fastapi import APIRouter, HTTPException, Query

from app.database import get_db
from app.filters import SECIM_EN_COK, SECIM_TURLERI, aktif_alanlar, alanlari_ayarla, po_filter
from app.routers import analiz_ekranlari as AE
from app.routers.karsilastir import temiz_kalemler, yillik_degisim
from app.services.analytics import icgoru as I
from app.services.analytics import metrikler as M
from app.services.analytics.tasarruf import tasarruf

router = APIRouter()

# tür → (görünürlük tablosu, kalem düzeyi ifade)
TUR = {"urun": ("products", "oi.product_id"), "tedarikci": ("suppliers", "po.supplier_id"),
       "siparis": ("purchase_orders", "po.id"), "kalem": ("order_items", "oi.id")}
ILK_TEDARIKCI = 12      # kart satırı: bu kadarı adıyla, kalanı "Diğer N tedarikçi" (CompactTable tavanıyla aynı)
ILK_DEGISIM = 12
AY = 12


def secim_kimlikleri(tur: Optional[str], ids: Optional[List[int]]) -> List[int]:
    if tur not in SECIM_TURLERI:
        raise HTTPException(400, "tur şunlardan biri olmalı: " + ", ".join(SECIM_TURLERI))
    ids = list(dict.fromkeys(ids or []))
    if not ids or len(ids) > SECIM_EN_COK:
        raise HTTPException(400, f"Seçim 1–{SECIM_EN_COK} kayıt olmalı")
    return ids


def gorunenler(conn, tur: str, ids: List[int]) -> set:
    tablo = TUR[tur][0]
    out = set()
    for i in range(0, len(ids), 900):
        part = ids[i:i + 900]
        out |= {r[0] for r in conn.execute(f"SELECT id FROM {tablo} WHERE id IN ({','.join('?' * len(part))})", part)}
    return out


def _kalemler(conn, flt, fp, kosul, kp):
    sql = I._KALEM_SQL.format(cur=M.para_birimi_sql(), ukey=M.birim_sql(), kur=M.spend_sql("1.0"),
                              tl=M.kalem_tl_sql(), flt=flt + kosul)
    return [dict(r) for r in conn.execute(sql, list(fp) + list(kp))]


def _aylar(ref: str) -> List[str]:
    y, m = int(ref[:4]), int(ref[5:7])
    out = []
    for _ in range(AY):
        out.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out[::-1]


@contextmanager
def _alan_suzgecsiz():
    """Seçim tarafı hesapları (tasarruf, temiz kalemler) isteğin alan süzgecini (?f=) kendileri okur; seçim süzgeçten
    bağımsız olduğundan geçici kaldırılır. Yetki (firma/sütun) po_filter'da ve bağlantının gölge görünümlerinde kalır."""
    onceki = aktif_alanlar()
    alanlari_ayarla(())
    try:
        yield
    finally:
        alanlari_ayarla(onceki)


def _medyan(xs):
    return round(I._medyan(xs), 2) if xs else None


@router.get("/analiz")
def toplu_analiz(tur: Optional[str] = None, id: Optional[List[int]] = Query(None), year: Optional[int] = None,
                 company_id: Optional[int] = None):
    """Seçimin toplu analizi: kapsam · özet KPI · 12 ay eğilim · tedarikçi yoğunlaşması · fiyat değişimi · risk. Seçim
    süzgeçten bağımsız (yalnız seçim + yetki); `year`/`company_id`/`?f=` yalnız `genel` kıyasında ve `suzgec_disi` bilgi
    sayacında kullanılır."""
    ids = secim_kimlikleri(tur, id)
    ifade = TUR[tur][1]
    conn = get_db()
    try:
        gor = gorunenler(conn, tur, ids)
        gl = sorted(gor)
        flt, fp = po_filter(year, company_id)                          # sayfa süzgeci: yalnız genel + bilgi (veri tarihi)
        kflt, kfp = po_filter(year, company_id, kalem="oi")            # kalem toplayan genel/bilgi: yalnız EŞLEŞEN kalem
        sflt, sfp = po_filter(None, None, alanlar=(), secim=None)       # seçim: yalnız yetki (firma + sütun)
        kosul, kp = (f" AND {ifade} IN ({','.join('?' * len(gl))})", gl) if gl else (" AND 0", [])
        ks = _kalemler(conn, sflt, sfp, kosul, kp)
        tum = _kalemler(conn, kflt, kfp, "", [])
        ref = M.ref_date(conn, sflt, sfp)
        genel_ref = M.ref_date(conn, flt, fp)
        anahtar = {"urun": "product_id", "tedarikci": "supplier_id", "siparis": "order_id", "kalem": "id"}[tur]
        suzgecte = {k[anahtar] for k in _kalemler(conn, kflt, kfp, kosul, kp)}   # bilgi: bu süzgeçte görünenler
        # tasarruf (pano ile aynı hesap, süzgeçsiz kapsam) — kalem kimliğiyle seçime daraltılır
        with _alan_suzgecsiz():
            ts = tasarruf(conn, None, None)
            temiz = temiz_kalemler(conn, None, None, kosul, kp)
        kid = {k["id"] for k in ks}
        firsat, firsat_urun = defaultdict(float), set()
        for it in ts.get("items") or []:
            if it["item_id"] in kid and (it["saving"] or 0) > 0:
                firsat[it["currency"]] += it["saving"]
                firsat_urun.add(it["product_id"])
        # risk
        tk = M.tek_kaynak(conn, None, None)
        pids = {k["product_id"] for k in ks if k["product_id"] is not None}
        tk_urun = sorted({r["product_id"] for r in tk["rows"]} & pids)
        gref = M.ref_date_firma(conn, None)
        esik = M.ayar(conn, "analiz_gecikme_esik_gun")
        gec = conn.execute(
            f"SELECT COUNT(oi.id), COUNT(DISTINCT po.supplier_id) FROM order_items oi "
            f"JOIN purchase_orders po ON po.id = oi.order_id WHERE {M.gecikmis_kosul()} AND {M.BEKLEYEN_KALEM} "
            f"{kosul} {sflt}", [gref, esik] + list(kp) + list(sfp)).fetchone() if gref else (None, None)
        pahali = I.onceki_alim_pahali_toplami(I.onceki_alim_haritasi(conn), ks)
        # fiyat değişimi (seçim ve pano geneli aynı kural)
        degisim = yillik_degisim(temiz, ref)
        genel_degisim = yillik_degisim(temiz_kalemler(conn, year, company_id), genel_ref)
        urun_ad = AE._adlar(conn, "products", list(degisim))
        sids = {k["supplier_id"] for k in ks if k["supplier_id"] is not None}
        ted_ad = AE._adlar(conn, "suppliers", list(sids))
    finally:
        conn.close()

    def tl_ozet(xs):
        # TEK kur-yok tanımı (icgoru._tl_topla ≡ metrikler.rate_missing_sql): iptal kalem tutarı 0, kur yok sayılmaz
        tl, kur_yok, _ = I._tl_topla(xs)
        return (round(tl, 2) if tl is not None else None), kur_yok

    harcama, kur_yok = tl_ozet(ks)
    canli = [k for k in ks if not I.iptal_kalem(k)]     # TEK iptal tanımı: pay, sayaç ve harcama aynı kalemlerden
    canli_ted = {k["supplier_id"] for k in canli if k["supplier_id"] is not None}
    kapsam = {"tur": tur, "secilen": len(ids), "bulunamayan": len(ids) - len(gor), "gorunen": len(gor),
              "suzgecte": len(suzgecte), "suzgec_disi": len(gor) - len(suzgecte),
              "suzgec_disi_ids": sorted(gor - suzgecte)[:SECIM_EN_COK],
              "not": ("seçim süzgeçten bağımsızdır: görünen seçimin tümü analizde · süzgeç dışı = bu süzgeçte kaydı "
                      "olmayan seçim (yalnız bilgi, analizden düşmez) · bulunamayan = silinmiş ya da yetkiniz dışında "
                      "(ayrılmaz)")}
    siparis_n, kalem_n = M.sayim(ks)        # Tur 17 H2: tek sayım yardımcısı (iptal dışı)
    ozet = {"harcama_try": harcama, "kur_yok_kalem": kur_yok, "siparis": siparis_n,
            "kalem": kalem_n, "tedarikci": len(canli_ted),
            "tasarruf": {"para_birimi": {c: round(v, 2) for c, v in firsat.items()} or None,
                         "urun": len(firsat_urun), "kapsam_disi": ts.get("kapsam_disi")}}
    # eğilim: son 12 ay (süzgeç referans tarihinin ayı dahil); kalemi olmayan ay "veri yok" (null), 0 değil
    egilim = []
    if ref:
        ay_k = defaultdict(list)
        for k in ks:
            if k["donem_tarihi"]:
                ay_k[k["donem_tarihi"][:7]].append(k)
        for m in _aylar(ref):
            h, ky = tl_ozet(ay_k[m]) if ay_k.get(m) else (None, 0)
            egilim.append({"ay": m, "harcama_try": h, "siparis": M.sayim(ay_k.get(m, []))[0],
                           "kur_yok_kalem": ky})
    # yoğunlaşma: seçimdeki TL harcama payı (payda: tedarikçisi boş kalem dahil tüm TL harcama)
    ted = defaultdict(float)
    tedarikcisiz = None
    for k in canli:
        if k["tl"] is None:
            continue
        if k["supplier_id"] is None:
            tedarikcisiz = (tedarikcisiz or 0.0) + k["tl"]
        else:
            ted[k["supplier_id"]] += k["tl"]
    sira = sorted(ted.items(), key=lambda x: (-x[1], x[0]))

    def pay(v, payda):
        return round(v / payda * 100, 2) if payda else None
    gted = defaultdict(float)
    for k in tum:
        if k["tl"] is not None and k["supplier_id"] is not None and not I.iptal_kalem(k):
            gted[k["supplier_id"]] += k["tl"]
    gharcama = tl_ozet(tum)[0]
    yogunlasma = {
        "ilk": [{"tedarikci_id": s, "tedarikci": ted_ad.get(s), "harcama_try": round(v, 2), "pay_pct": pay(v, harcama)}
                for s, v in sira[:ILK_TEDARIKCI]],
        "diger": {"tedarikci": max(0, len(sira) - ILK_TEDARIKCI),
                  "harcama_try": round(sum(v for _, v in sira[ILK_TEDARIKCI:]), 2) if len(sira) > ILK_TEDARIKCI else None,
                  "pay_pct": pay(sum(v for _, v in sira[ILK_TEDARIKCI:]), harcama) if len(sira) > ILK_TEDARIKCI else None},
        # pay toplamı %100 kalsın: paydadaki tedarikçisi boş harcama kendi satırında; TL'si olmayan tedarikçi paya girmez, sayılır
        "tedarikcisiz": {"harcama_try": round(tedarikcisiz, 2) if tedarikcisiz is not None else None,
                         "pay_pct": pay(tedarikcisiz, harcama) if tedarikcisiz is not None else None},
        "harcamasiz_tedarikci": len(canli_ted - set(ted)),
        "hhi": M.hhi_degeri([v for _, v in sira]),
        "genel_ilk_pay_pct": pay(max(gted.values()), gharcama) if gted else None,
    }
    dsat = sorted(({"urun_id": p, "urun": urun_ad.get(p), **d} for p, d in degisim.items() if d["pct"] is not None),
                  key=lambda r: (-r["pct"], r["urun"] or ""))
    fiyat = {"medyan_pct": _medyan([d["pct"] for d in degisim.values() if d["pct"] is not None]),
             "hesaplanan_urun": len(dsat), "hesaplanamayan_urun": len(degisim) - len(dsat),
             "alimsiz_urun": len(pids - set(degisim)),
             "en_cok_artan": dsat[:ILK_DEGISIM],
             "genel_medyan_pct": _medyan([d["pct"] for d in genel_degisim.values() if d["pct"] is not None])}
    risk = {"tek_kaynak_urun": len(tk_urun), "tek_kaynak_urun_ids": tk_urun,
            "gecikmis_kalem": gec[0], "gecikmis_tedarikci": gec[1],
            "onceki_alima_gore_pahali": pahali, "kur_yok_kalem": kur_yok}
    return {"kapsam": kapsam, "ozet": ozet, "egilim": egilim, "yogunlasma": yogunlasma, "fiyat_degisimi": fiyat,
            "risk": risk, "genel": {"harcama_try": gharcama, "kalem": len(tum)},
            "basis": {"donem": {"year": year, "company_id": company_id}, "referans_tarih": ref,
                      "secim_kurali": ("seçim süzgeçten bağımsız: yalnız seçim + firma/sütun yetkisi; dönem (yıl/firma/"
                                       "alan süzgeci) yalnız `genel` kıyasına ve süzgeç dışı bilgi sayacına uygulanır"),
                      "hesap_duzeyi": "kalem (seçilen kayıtların kalemleri; siparişin diğer kalemleri girmez)",
                      "kur_kurali": M.KUR_KURALI, "tek_kaynak": tk["basis"],
                      "tasarruf_tanim": (ts.get("basis") or {}).get("tanim"),
                      "gecikme": M.tanim_gecikmis(esik), "gecikme_referans": gref,
                      "pahali_kurali": I.ONCEKI_ALIM_KURALI,
                      "egilim_kurali": "son 12 ay; kalemi olmayan ay null (veri yok), 0 değil; kursuz kalem ayrı sayılır",
                      "yogunlasma_kurali": ("tedarikçi TL harcaması ÷ seçimin TL harcaması (iptal kalem girmez; "
                                            "tedarikçisi boş kalem paydada ve kendi satırında; ilk "
                                            f"{ILK_TEDARIKCI} tedarikçi adıyla, kalanı Diğer); HHI "
                                            "metrikler.hhi_degeri"),
                      "degisim_kurali": "karsilastir.DEGISIM_KURALI (12 ay, ilk/son alım günü)"}}
