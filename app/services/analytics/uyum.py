"""
Süreç ve uyum (Tur 5 E2b) — uç: GET /api/analytics/uyum. Tasarım mesaj7 uyum-1440-r2; KAPI kararları KARAR-E2b.

KARTLAR (her biri kendi basis'iyle; eksik veri 0 yazılmaz):
- bantlar: sipariş büyüklük bandına göre harcama ve TEKLİFSİZ kısmı. Teklifsiz = TEK tanım (tasarruf.teklif_bagi,
  içgörü motorunun firma kapsamlı teklif dizini — sipariş çekmecesiyle AYNI sonuç). Sipariş tutarı kur çevrimli; bir
  kalemi kursuz (ya da tutarı boş) sipariş bantlara GİRMEZ, "kur yok N" / "tutar boş N" sayılır. Kapsama = teklife bağlanan
  kalem oranı. EKSİ toplamlı (iade/alacak) sipariş bantlara ve eşik listelerine GİRMEZ, "eksi tutar (iade) N · X TL" sayılır.
  Firmanın teklif dökümü yoksa kalemi teklifsiz DEĞİL "bağlanamadı"dır; kapsamda teklif satırı yoksa ya da hiçbir kalem
  teklife bağlanmıyorsa teklifsiz bantları KİLİTLİ (evrensel sütun ilkesi: "%100 teklifsiz" denmez).
- onaysiz: eşik (Ayarlar: uyum_onaysiz_esik_tl) üstünde ve onay bilgisi alanı boş sipariş listesi (TL'ye göre azalan).
- yer_tutucu: onay zaman damgası ≥ 2100 (ERP yer tutucusu, ör. 01.01.2100) olan adım ONAY SAYILMAZ; bu siparişler
  ayrı sayaç + liste. İçe aktarma/açılış temizliğine dokunulmaz — dışlama sorgu katmanında.
- bolunmus: "aynı gün grubu" (bolunme_anahtari — sipariş çekmecesiyle AYNI gruplama) + onay sınırı süzgeci: ≥2 sipariş,
  her parça onay sınırının ALTINDA, toplam sınırı AŞIYOR.
  Sınır: settings `onay_siniri:<firma>` varsa o, yoksa `onay_siniri` (genel). Hiçbiri yoksa kart KİLİTLİ.
- onay_hizi: onaylayan (ad · firma) başına adım süresi MEDYANI (gün, kesirli): önceki gerçek adımdan, 1. adımda talep
  tarihinden; 0–90 gün dışı hariç. Rol verisi yok → etiket ad · firma.
- talep_eden: siparişteki talep eden alanı (ad · firma) — sınırsız liste; boş alan ayrı sayılır.
- talep_dokumu: requisitions tablosu boşsa kilitli.
FİRMA YETKİSİ + ALAN SÜZGECİ: tüm sorgular po_filter (yetki + ?f=) ve gölge görünümlerle. Teklif dizini süzgeçten
bağımsızdır (kalemin teklif durumu liste süzgecine göre değişmez).
TUTAR alanlarında eşik/bant sınırları metin ya da "bin TL" cinsinden döner (ham TL eşiği gövdede sayı olarak yok).
"""
import statistics
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from typing import Optional

from app.services import tesis as tesis_svc
from app.filters import (po_filter, tesis_talep_kalem_suzgec_sql, talep_bag_join, talep_eden_sql, talep_kaynagi_say, talep_kaynak_sql,
                         talep_tarihi_sql)
from app.services.analytics import metrikler as M
from app.services.analytics.tasarruf import TEKLIF_BAGI_KURALI, teklif_talep_anahtar_sql, teklif_talep_no_sql

YER_TUTUCU_YIL = 2100
YER_TUTUCU_KURALI = ("onay zaman damgası 01.01.2100 ya da sonrası (ERP yer tutucusu) ya da onaylayan adı boş adım onay sayılmaz; "
                     "bu adımı taşıyan sipariş 'yer tutucu onay' olarak ayrı sayılır")
ONAY_SINIRI = "onay_siniri"
ONAYSIZ_ESIK = "uyum_onaysiz_esik_tl"
HIZ_MIN = "uyum_onay_hizi_min_siparis"
HIZ_MAX_GUN = 90
# (alt, üst) bin TL; üst None = sınırsız
BANTLAR = [(0, 50), (50, 250), (250, 1000), (1000, 5000), (5000, None)]


def _bin_metin(b) -> str:
    return f"{M.tr_sayi(b / 1000, 0 if b % 1000 == 0 else 1)} Mn" if b >= 1000 else f"{M.tr_sayi(b)} bin"


def bant_etiketi(alt, ust) -> str:
    if ust is None:
        return f"{_bin_metin(alt)}+"
    if alt == 0:
        return f"0–{_bin_metin(ust)}"
    a, u = _bin_metin(alt), _bin_metin(ust)
    if a.endswith(" bin") and u.endswith(" bin"):
        a = a[:-4]
    elif a.endswith(" Mn") and u.endswith(" Mn"):
        a = a[:-3]
    return f"{a}–{u}"


def tutar_metin(tl) -> str:
    if tl is None:
        return "—"
    if tl >= 1_000_000:
        return f"{M.tr_sayi(tl / 1_000_000, 1)} Mn TRY"
    if tl >= 1000:
        return f"{M.tr_sayi(tl / 1000, 0)} bin TRY"
    return f"{M.tr_sayi(tl)} TRY"


def yer_tutucu_adim(a) -> bool:
    """Gerçek onay adımı DEĞİL: zaman damgası ≥2100 (ERP yer tutucusu) ya da onaylayan adı boş."""
    return (a.get("ts") is not None and a["ts"].year >= YER_TUTUCU_YIL) or not (a.get("name") or "").strip()


def onaylari_ayir(info):
    """approval_info → (gerçek adımlar, yer tutucu adım sayısı). Yer tutucu adım onay sayılmaz."""
    from app.routers.analytics import _parse_approvals
    adim = _parse_approvals(info or "", yer_tutucu_dahil=True)
    gercek = [a for a in adim if not yer_tutucu_adim(a)]
    return gercek, len(adim) - len(gercek)


def _sayi(v) -> Optional[float]:
    try:
        f = float(str(v).strip().strip('"'))
    except (TypeError, ValueError):
        return None
    return f if f > 0 and f == f and f != float("inf") else None


def onay_sinirlari(conn):
    """(genel sınır ya da None, {firma: sınır}) — settings'te pozitif sayı olmayan değer YOK sayılır."""
    genel, firma = None, {}
    for r in conn.execute("SELECT key, value FROM settings WHERE key = ? OR key LIKE ?", (ONAY_SINIRI, ONAY_SINIRI + ":%")):
        v = _sayi(r["value"])
        if v is None:
            continue
        if r["key"] == ONAY_SINIRI:
            genel = v
        else:
            try:
                firma[int(r["key"].split(":", 1)[1])] = v
            except ValueError:
                continue
    return genel, firma


def eksi_tutar(s) -> bool:
    """Sipariş toplamı (kur çevrimli) sıfırın altında: iade/alacak siparişi — bant ve eşik listelerine girmez."""
    return s["tutar"] is not None and s["tutar"] < 0


PENCERE_CAPASI = date(1970, 1, 5)      # Pazartesi: 7 günlük pencere = Pazartesi–Pazar takvim haftası


def pencere_baslangici(gun: str, pencere_gun: int) -> Optional[str]:
    """'YYYY-MM-DD' → içinde bulunduğu `pencere_gun` günlük takvim penceresinin ilk günü (Pazartesi çapalı; 1 = günün
    kendisi, 7 = haftanın Pazartesi'si). Tarih okunamazsa None."""
    try:
        d = date.fromisoformat(gun)
    except ValueError:
        return None
    n = max(int(pencere_gun), 1)
    return (d - timedelta(days=(d - PENCERE_CAPASI).days % n)).isoformat()


def bolunme_anahtari(s, pencere_gun: int = 1):
    """TEK bölünme gruplaması (Uyum 'onay sınırı altı bölünmüş' kartı + sipariş çekmecesi 'aynı gün grubu' satırı):
    (firma, tedarikçi, DÖNEM günü — sipariş tarihi, yoksa onay tarihi). Tedarikçisi ya da dönem tarihi olmayan sipariş
    gruplanmaz (None). Tur 36-E genelleme: `pencere_gun` > 1 → üçüncü öğe dönem gününün takvim penceresinin ilk günü
    (Yönetici Göstergeleri 'birleştirme fırsatı', varsayılan 7 = hafta). Varsayılan (1) davranış AYNEN."""
    if s.get("supplier_id") is None or not s.get("donem_tarihi"):
        return None
    gun = str(s["donem_tarihi"])[:10]
    if pencere_gun > 1:
        gun = pencere_baslangici(gun, pencere_gun)
        if gun is None:
            return None
    return s.get("company_id"), s["supplier_id"], gun


def bolunme_gruplari(siparisler, pencere_gun: int = 1):
    """Siparişler → {bolunme_anahtari: [sipariş, ...]} (gruplanamayanlar dışarıda)."""
    g = defaultdict(list)
    for s in siparisler:
        # pencere 1 = aynı gün: TEK anahtar fonksiyonu tek argümanla (çekmece ile birebir aynı çağrı)
        k = bolunme_anahtari(s) if pencere_gun == 1 else bolunme_anahtari(s, pencere_gun)
        if k is not None:
            g[k].append(s)
    return g


def _bant_bul(bantlar, tutar):
    """Tutarın bandı; hiçbir banda uymuyorsa None (eksi tutar çağıran tarafta zaten dışlanır)."""
    return next((b for b in bantlar if tutar >= b["alt_bin"] * 1000
                 and (b["ust_bin"] is None or tutar < b["ust_bin"] * 1000)), None)


_SQL = """
    SELECT oi.id, oi.order_id, oi.tesis_id, oi.product_id, oi.quantity, oi.unit_price, p.code AS pcode,
           po.order_no, po.company_id, c.name AS company_name, po.supplier_id, s.name AS supplier_name,
           po.approval_date, po.donem_tarihi, """ + talep_tarihi_sql(tj="tj") + """ AS request_date,
           """ + teklif_talep_no_sql() + """ AS internal_req_no, po.approval_info,
           """ + teklif_talep_anahtar_sql() + """ AS internal_req_key, """ + talep_eden_sql(tj="tj") + """ AS requestor,
           """ + talep_kaynak_sql("talep_eden") + """ AS te_kaynak,
           {cur} AS cur, {ukey} AS ukey, {kur} AS kur, {tl} AS tl, po.order_type
    FROM order_items oi
    JOIN purchase_orders po ON po.id = oi.order_id
    LEFT JOIN products p ON p.id = oi.product_id
    LEFT JOIN companies c ON c.id = po.company_id
    LEFT JOIN suppliers s ON s.id = po.supplier_id""" + talep_bag_join() + """
    WHERE """ + M.IPTAL_DISI + """ {flt}"""   # Tur 41 D: iptal kalem uyum kümesine girmez (sayı/tutar/bant)


def _kalemler(conn, year, company_id):
    # Tur 37-K (KAPI karar 1): kalem kapsamlı — kalem düzeyi süzgeçte yalnız EŞLEŞEN kalemler (Özet/Pareto ile aynı küme;
    # sipariş tutarı ve bantlar bu kalemlerden). Sipariş düzeyi süzgeçte ek boş → sonuç eskisiyle birebir.
    flt, fp = po_filter(year, company_id, kalem="oi")
    sql = _SQL.format(cur=M.para_birimi_sql(), ukey=M.birim_sql(), kur=M.spend_sql("1.0"), tl=M.spend_sql(), flt=flt)
    return [dict(r) for r in conn.execute(sql, fp)]


def _siparisler(ks):
    """Kalemler → sipariş özetleri (tutar kur çevrimli; kursuz/tutarsız kalem varsa tutar None)."""
    out = {}
    for k in ks:
        s = out.get(k["order_id"])
        if s is None:
            s = out[k["order_id"]] = {
                "order_id": k["order_id"], "order_no": k["order_no"], "company_id": k["company_id"],
                "company_name": k["company_name"], "supplier_id": k["supplier_id"], "supplier_name": k["supplier_name"],
                "approval_date": k["approval_date"], "donem_tarihi": k["donem_tarihi"], "request_date": k["request_date"],
                "approval_info": k["approval_info"], "requestor": k["requestor"],
                "tl": 0.0, "kursuz": 0, "tutarsiz": 0, "kalem": 0, "urunler": set(), "tesisler": set(), "tesis_tl": {},
                "teklifli": 0, "teklifsiz": 0, "baglanamaz": 0, "olasi": 0, "teklifsiz_tl": 0.0, "baglanamaz_tl": 0.0,
                "olasi_tl": 0.0, "evrak_disi": 0}
        s["kalem"] += 1
        s["tesisler"].add(k["tesis_id"])
        if k["product_id"] is not None:
            s["urunler"].add(k["product_id"])
        if k["tl"] is None:
            if k["kur"] is None:
                s["kursuz"] += 1
            else:
                s["tutarsiz"] += 1
        else:
            s["tl"] += k["tl"]
        d = k.get("_teklif")
        if d == "evrak_disi":       # Tur 45-E: teklif analizi kapsamı dışındaki evrak tipi — teklif sınıfı yok
            s["evrak_disi"] += 1
        elif d:
            s[d] += 1
            if d != "teklifli" and k["tl"] is not None:
                s[d + "_tl"] += k["tl"]
        if k["tl"] is not None:
            kova = s["tesis_tl"].setdefault(k["tesis_id"], {"tl": 0.0, "teklifsiz": 0.0})
            kova["tl"] += k["tl"]
            if d == "teklifsiz":
                kova["teklifsiz"] += k["tl"]
    for s in out.values():
        s["tutar"] = None if (s["kursuz"] or s["tutarsiz"]) else s["tl"]
        s["onay"] = onaylari_ayir(s["approval_info"])
    return out


def _tesis_ozeti(kume):
    """Kalemlerin tesis kümesinden satır alanları, başlık kuralıyla: tek dolu → o; iki tesis ya da dolu + boş → karışık (tek tesis
    yazılmaz); hepsi boş → atanmamış. Etiketi `satir_etiketle` koyar (`_uyum_hesapla`)."""
    dolu = [t for t in kume if t is not None]
    tesis_id, durum = tesis_svc.baslik_kurali(len(kume), len(dolu), len(dolu), dolu[0] if dolu else None)
    return {"tesis_id": tesis_id, "tesis_durumu": durum}


def _satir(s, **ek):
    return {"order_id": s["order_id"], "order_no": s["order_no"], "company_id": s["company_id"],
            "company_name": s["company_name"], **_tesis_ozeti(s["tesisler"]),
            "supplier_id": s["supplier_id"], "supplier_name": s["supplier_name"],
            "approval_date": s["approval_date"], "tutar_try": None if s["tutar"] is None else round(s["tutar"], 2), **ek}


def _eksi_sayac(sip):
    xs = [s for s in sip.values() if eksi_tutar(s)]
    return {"siparis": len(xs), "toplam_try": round(sum(s["tutar"] for s in xs), 2) if xs else None,
            "metin": "eksi tutar (iade/alacak) — bant ve eşik listelerine girmez"}


def _teklif_kilidi(ks, kapsama, teklif_satir):
    """Teklifsiz payı hesaplanabilir mi? (None = evet; aksi hâlde kilit nedeni). Evrensel sütun ilkesi."""
    from app.auth import KAPSAM_DISI_NEDEN, kapsam_disi      # sütun kuralı: görünmeyen teklif "yüklenmedi" DEĞİL (Tur 5 F)
    # Kural altında kalem olmasa da kilitli: aksi hâlde boş kapsamda teklif sayaçları 0 döner (kapsam dışı ≠ 0)
    if "teklif" in kapsam_disi():
        return KAPSAM_DISI_NEDEN["teklif"] + " — teklifsiz payı hesaplanmaz."
    if kapsama.get("evrak_veri_yok"):      # Tur 45-E: kapsamın tüm kalemleri teklif analizi dışındaki evrak tipinde
        return kapsama["evrak_veri_yok"]
    if not ks:
        return None
    if not teklif_satir:
        return "Teklif dökümü yüklenmedi — teklif alınıp alınmadığı bilinemez; teklifsiz payı hesaplanmaz."
    if not kapsama["n"] and not kapsama.get("olasi"):
        return ("Teklif dökümündeki hiçbir satır sipariş kalemine bağlanamadı (ürün kodu eşleşmiyor) — teklifsiz "
                "payı hesaplanmaz.")
    return None


def siparis_tesis_kirilimi(sozluk, siparisler, teklifsiz=False) -> list:
    """Tutarı bilinen siparişlerin kalem tutarı tesis başına: karışık sipariş kalem düzeyinde bölünür, tutar iki kez sayılmaz.
    `harcama_try` (`teklifsiz=True` ise `teklifsiz_try` de) satıra toplanır; `siparis` toplanmaz. Kapı kapalıyken `[]`."""
    if not sozluk:
        return []
    kova: dict = {}
    for s in siparisler:
        if s["tutar"] is None:
            continue
        for t, v in s["tesis_tl"].items():
            k = kova.setdefault(t, {"tl": 0.0, "teklifsiz": 0.0, "siparis": 0})
            k["tl"] += v["tl"]
            k["teklifsiz"] += v["teklifsiz"]
            k["siparis"] += 1
    return tesis_svc.kirilim_sirala(tesis_svc.kirilim_satiri(sozluk, t, {
        "harcama_try": round(k["tl"], 2), **({"teklifsiz_try": round(k["teklifsiz"], 2)} if teklifsiz else {}),
        "siparis": k["siparis"]}) for t, k in kova.items())


def _bantlar(sip, ks, kapsama, teklif_satir, sozluk=None):
    bantlar = [{"key": f"b{i}", "label": bant_etiketi(a, u), "alt_bin": a, "ust_bin": u, "siparis": 0,
                "harcama_try": 0.0, "teklifsiz_try": 0.0, "baglanamaz_try": 0.0, "teklifli_siparis": 0,
                "olasi_try": 0.0, "olasi_siparis": 0}
               for i, (a, u) in enumerate(BANTLAR)]
    kursuz_sip = [s for s in sip.values() if s["kursuz"]]
    tutarsiz_sip = [s for s in sip.values() if not s["kursuz"] and s["tutarsiz"]]
    eksi = _eksi_sayac(sip)
    bant_disi = 0
    uyeler: dict = {}
    for s in sip.values():
        if s["tutar"] is None or eksi_tutar(s):
            continue
        b = _bant_bul(bantlar, s["tutar"])
        if b is None:           # savunma: bant listesi 0'dan başlar, eksi dışlandı — buraya düşen olmamalı
            bant_disi += 1
            continue
        uyeler.setdefault(b["key"], []).append(s)
        b["siparis"] += 1
        b["harcama_try"] += s["tutar"]
        b["teklifsiz_try"] += s["teklifsiz_tl"]
        b["baglanamaz_try"] += s["baglanamaz_tl"]
        b["teklifli_siparis"] += s["teklifli"] > 0
        b["olasi_try"] += s["olasi_tl"]
        b["olasi_siparis"] += s["teklifli"] == 0 and s["olasi"] > 0     # talep bağı yok, yalnız pencere (B2)
    top = {"siparis": 0, "harcama_try": 0.0, "teklifsiz_try": 0.0, "baglanamaz_try": 0.0, "teklifli_siparis": 0,
           "olasi_try": 0.0, "olasi_siparis": 0}
    for b in bantlar:
        for k in top:
            top[k] += b[k]
    kilit = _teklif_kilidi(ks, kapsama, teklif_satir)
    from app.auth import kapsam_disi_durumu
    kd = kapsam_disi_durumu("teklif")        # kural yoksa None → yanıt AYNEN
    for x in bantlar + [top]:
        x["harcama_try"] = round(x["harcama_try"], 2)
        if kilit:               # teklif verisi yokken "teklifsiz" yazılmaz (0 da %100 de değil)
            x["teklifsiz_try"] = x["baglanamaz_try"] = x["teklifli_siparis"] = x["teklifsiz_pct"] = None
            x["olasi_try"] = x["olasi_siparis"] = None
            continue
        for k in ("teklifsiz_try", "baglanamaz_try", "olasi_try"):
            x[k] = round(x[k], 2)
        x["teklifsiz_pct"] = round(x["teklifsiz_try"] / x["harcama_try"] * 100, 1) if x["harcama_try"] else None
    if sozluk:                  # kilitliyken teklifsiz kırılımı da yok (0 değil)
        for b in bantlar:
            b["tesis_kirilimi"] = siparis_tesis_kirilimi(sozluk, uyeler.get(b["key"], []), teklifsiz=not kilit)
        top["tesis_kirilimi"] = siparis_tesis_kirilimi(sozluk, [s for xs in uyeler.values() for s in xs], teklifsiz=not kilit)
    if kd:   # teklif dayanaklı sayaçlar kural altında bilinmiyor: None (0 değil) + kapsam_disi; yükleme önerilmez
        teklif_satir = None
        kapsama = kapsama | {k: None for k in ("n", "pct", "teklifsiz", "baglanamaz", "olasi", "teklif_dokumu_yok")}
    return {
        "status": "kilitli" if kilit else "hesaplandi", "reason": kilit,
        "column": "Teklif dökümü" if kilit and not kd and not kapsama.get("evrak_veri_yok") else None,
        "rows": bantlar, "toplam": top,
        "basis": {
            "text": ("sipariş tutarı (kur çevrimli) bandı · teklifsiz = teklif bağı olmayan kalemlerin tutarı · "
                     f"{TEKLIF_BAGI_KURALI} · {M.KUR_KURALI} · eksi toplamlı (iade) sipariş bantlara girmez"),
            "kural": TEKLIF_BAGI_KURALI, "kur_kurali": M.KUR_KURALI,
            "siparis_toplam": len(sip), "siparis_bantta": top["siparis"],
            "kur_yok_siparis": len(kursuz_sip), "tutar_bos_siparis": len(tutarsiz_sip),
            "eksi_tutar_siparis": eksi["siparis"], "eksi_tutar_try": eksi["toplam_try"], "bant_disi_siparis": bant_disi,
            "teklif_satir": teklif_satir,
            "kalem_toplam": len(ks), "kapsama": kapsama,
            "not": ("bağlanamayan kalem (ürün yok / belirsiz eşleşme / firmanın teklif dökümü yok) teklifsiz sayılmaz; "
                    "baglanamaz_try ayrı · olası teklif (talep bağı yok, yalnız onaydan önceki pencerede aynı ürünün "
                    "teklifi) teklifli sayılmaz ve teklifsiz de sayılmaz; olasi_try / olasi_siparis ayrı"),
        },
    } | ({"kapsam_disi": kd} if kd else {})


def _onaysiz(conn, sip):
    esik = M.ayar(conn, ONAYSIZ_ESIK)
    satir, kursuz, eksi = [], 0, 0
    for s in sip.values():
        if (s["approval_info"] or "").strip():
            continue
        if s["tutar"] is None:
            kursuz += 1
            continue
        if eksi_tutar(s):
            eksi += 1
            continue
        if s["tutar"] >= esik:
            satir.append(_satir(s))
    satir.sort(key=lambda r: (-r["tutar_try"], r["order_id"]))
    toplam = round(sum(r["tutar_try"] for r in satir), 2)
    bos = sum(1 for s in sip.values() if not (s["approval_info"] or "").strip())
    return {
        "esik_metin": tutar_metin(esik), "esik_bin_tl": round(esik / 1000, 3), "ayar": ONAYSIZ_ESIK,
        "siparis": len(satir), "toplam_try": toplam if satir else None,
        "en_kucuk_try": satir[-1]["tutar_try"] if satir else None, "rows": satir,
        "basis": {"text": (f"onay bilgisi alanı boş ve sipariş tutarı ≥ {tutar_metin(esik)} (Ayarlar) · onaysız demek "
                           "değildir; ERP'ye yazılmamış olabilir · yer tutucu onaylı sipariş bu listede değil, ayrı sayılır"),
                  "onay_kaydi_bos_siparis": bos, "kur_yok_siparis": kursuz, "eksi_tutar_siparis": eksi, "sira": "tutar (TRY) büyükten küçüğe"},
    }


def _yer_tutucu(sip):
    satir, sadece = [], 0
    for s in sip.values():
        tarih_yt = bool(s["approval_date"]) and str(s["approval_date"])[:4] >= str(YER_TUTUCU_YIL)
        gercek, yt = s["onay"]
        if not yt and not tarih_yt:
            continue
        sadece += not gercek
        satir.append(_satir(s, gercek_adim=len(gercek), yer_tutucu_adim=yt, onay_tarihi_yer_tutucu=tarih_yt))
    satir.sort(key=lambda r: (r["tutar_try"] is None, -(r["tutar_try"] or 0), r["order_id"]))
    bilinen = [r["tutar_try"] for r in satir if r["tutar_try"] is not None]
    return {
        "siparis": len(satir), "yalniz_yer_tutucu": sadece, "kismi": len(satir) - sadece,
        "toplam_try": round(sum(bilinen), 2) if bilinen else None, "kur_yok_siparis": len(satir) - len(bilinen),
        "rows": satir,
        "basis": {"text": YER_TUTUCU_KURALI + " · yalniz_yer_tutucu = hiç gerçek onay adımı yok · kismi = gerçek adım "
                          "da var (yer tutucu adımlar sayılmaz)", "kural": YER_TUTUCU_KURALI},
    }


def _bolunmus(conn, sip, firmalar):
    genel, firma_sinir = onay_sinirlari(conn)
    sinir = {cid: firma_sinir.get(cid, genel) for cid in firmalar}
    kaynak = {cid: ("firma" if cid in firma_sinir else "genel" if genel is not None else None) for cid in firmalar}
    if not any(v is not None for v in sinir.values()):
        return {"status": "kilitli", "reason": "Onay sınırı ayarlanmamış — Ayarlar › Süreç eşikleri'nden sınır girin.",
                "ayar": ONAY_SINIRI, "rows": [], "cift": None, "toplam_try": None,
                "basis": {"text": ("kural: aynı gün grubu (dönem günü: sipariş tarihi, yoksa onay tarihi + firma + tedarikçi — sipariş çekmecesiyle aynı gruplama) "
                                   "+ onay sınırı süzgeci: toplam sınırı aşıyor, parçalar aşmıyor"),
                          "sinirsiz_firma": len(firmalar)}}
    eksi = sum(1 for s in sip.values() if eksi_tutar(s))
    gruplar = bolunme_gruplari(s for s in sip.values() if not eksi_tutar(s))
    satir, kursuz, sinirsiz = [], 0, 0
    for (cid, sid, gun), xs in gruplar.items():
        if len(xs) < 2:
            continue
        lim = sinir.get(cid)
        if lim is None:
            sinirsiz += 1
            continue
        if any(x["tutar"] is None for x in xs):
            kursuz += 1
            continue
        parca = sorted((x["tutar"] for x in xs), reverse=True)
        top = sum(parca)
        if top >= lim and all(p < lim for p in parca):
            satir.append({"company_id": cid, "company_name": xs[0]["company_name"],
                          **_tesis_ozeti(set().union(*(x["tesisler"] for x in xs))), "supplier_id": sid,
                          "supplier_name": xs[0]["supplier_name"], "gun": gun,
                          "parcalar_try": [round(p, 2) for p in parca], "toplam_try": round(top, 2),
                          "siparisler": sorted(x["order_id"] for x in xs),
                          "sinir_metin": tutar_metin(lim), "sinir_kaynak": kaynak[cid]})
    satir.sort(key=lambda r: (-r["toplam_try"], r["gun"]))
    return {"status": "hesaplandi", "reason": None, "ayar": ONAY_SINIRI, "cift": len(satir),
            "toplam_try": round(sum(r["toplam_try"] for r in satir), 2) if satir else None, "rows": satir,
            "sinirlar": [{"company_id": cid, "sinir_metin": tutar_metin(v) if v is not None else None,
                          "kaynak": kaynak[cid]} for cid, v in sorted(sinir.items())],
            "basis": {"text": ("kural: aynı gün grubu (dönem günü: sipariş tarihi, yoksa onay tarihi + firma + tedarikçi — sipariş çekmecesiyle aynı gruplama), "
                               "≥2 sipariş + onay sınırı süzgeci: her parça sınırın altında, toplam sınırı aşıyor · sınır "
                               "Ayarlar'dan (firma başına, yoksa genel) · kur çevrimli · eksi tutarlı (iade) sipariş gruplanmaz"),
                      "grup_kur_yok": kursuz, "eksi_tutar_siparis": eksi, "grup_sinirsiz_firma": sinirsiz,
                      "sinirsiz_firma": sum(1 for v in sinir.values() if v is None)}}


def _gun_farki(a: datetime, b: datetime) -> float:
    return (a - b).total_seconds() / 86400


def _onay_kirilimi(olaylar, sozluk, sip_tesis):
    """Onay sipariş düzeyindedir: karışık sipariş her tesisinde sayılır, kısıtlı kullanıcıda öbür tesis zaten kümede yok.
    Medyan tesisin kendi adımlarından; `siparis` ve `adim` firma satırına toplanmaz."""
    if not sozluk:
        return []
    kova = defaultdict(lambda: {"gunler": [], "siparis": set()})
    for oid, gun in olaylar:
        for tid in sip_tesis[oid]:
            kova[tid]["siparis"].add(oid)
            if gun is not None:
                kova[tid]["gunler"].append(gun)
    return tesis_svc.kirilim_sirala(tesis_svc.kirilim_satiri(sozluk, t, {
        "medyan_gun": round(statistics.median(k["gunler"]), 2) if k["gunler"] else None,
        "adim": len(k["gunler"]), "siparis": len(k["siparis"])}) for t, k in kova.items())


def _onay_hizi(sip, min_siparis, ks=(), sozluk=None):
    sip_tesis = defaultdict(set)
    for k in ks:
        sip_tesis[k["order_id"]].add(k["tesis_id"])
    grup = defaultdict(lambda: {"gunler": [], "siparis": set(), "olay": []})
    disari, tarihsiz, yt_adim = 0, 0, 0
    for s in sip.values():
        gercek, yt = s["onay"]
        yt_adim += yt
        by_stage = {a["stage"]: a for a in gercek}
        for a in gercek:
            g = grup[(a["name"] or "(adsız)", s["company_id"])]
            g["siparis"].add(s["order_id"])
            g["olay"].append((s["order_id"], None))
            g["firma"] = s["company_name"]
            if a["ts"] is None:
                tarihsiz += 1
                continue
            prev = by_stage.get(a["stage"] - 1)
            if prev is not None and prev["ts"] is not None:
                d = _gun_farki(a["ts"], prev["ts"])
            elif a["stage"] == 1 and s["request_date"]:
                try:
                    d = _gun_farki(a["ts"], datetime.strptime(str(s["request_date"])[:10], "%Y-%m-%d"))
                except ValueError:
                    tarihsiz += 1
                    continue
            else:
                tarihsiz += 1
                continue
            if 0 <= d <= HIZ_MAX_GUN:
                g["gunler"].append(d)
                g["olay"].append((s["order_id"], d))
            else:
                disari += 1
    satir = []
    for (ad, cid), g in grup.items():
        med = statistics.median(g["gunler"]) if g["gunler"] else None
        satir.append({"onaylayan": ad, "company_id": cid, "company_name": g.get("firma"),
                      "etiket": f"{ad} · {g.get('firma') or '—'}", "medyan_gun": None if med is None else round(med, 2),
                      "adim": len(g["gunler"]), "siparis": len(g["siparis"]),
                      "tesis_kirilimi": _onay_kirilimi(g["olay"], sozluk, sip_tesis)})
    az = sorted((r for r in satir if r["siparis"] < min_siparis), key=lambda r: (-r["siparis"], r["etiket"]))
    satir = [r for r in satir if r["siparis"] >= min_siparis]
    satir.sort(key=lambda r: (r["medyan_gun"] is None, -(r["medyan_gun"] or 0), -r["siparis"], r["etiket"]))
    return {"rows": satir, "az_ornek": az, "min_siparis": min_siparis, "ayar": HIZ_MIN,
            "basis": {"text": ("onaylayan (ad · firma) başına adım süresi medyanı (gün): önceki gerçek onay adımından, "
                               f"1. adımda talep tarihinden; 0–{HIZ_MAX_GUN} gün dışı hariç · rol verisi yok (etiket ad · firma) "
                               "· yer tutucu adım (≥2100) sayılmaz"),
                      "rol_verisi": "yok", "disari_0_90": disari, "suresiz_adim": tarihsiz, "yer_tutucu_adim": yt_adim,
                      "onaylayan": len(satir), "az_ornek_onaylayan": len(az),
                      "az_ornek_kurali": (f"{min_siparis} siparişten az onaylayan 'az örnek' grubunda, sıralamaya "
                                          "girmez (Ayarlar: uyum_onay_hizi_min_siparis)"),
                      "sira": "medyan gün büyükten küçüğe (yalnız yeterli örnekli onaylayanlar)"}}


def _te_kume():
    return {"siparis": set(), "tl": 0.0, "kursuz": 0, "bilinen": 0, "urun": set(), "tesis": {}}


def _te_olcu(g):
    return {"siparis": len(g["siparis"]), "harcama_try": round(g["tl"], 2) if g["bilinen"] else None,
            "kur_yok_kalem": g["kursuz"], "urun_cesidi": len(g["urun"])}


def _talep_eden(ks, sip, sozluk=None):
    grup = defaultdict(_te_kume)
    bos_sip = set()
    for k in ks:
        r = (k["requestor"] or "").strip()
        if not r:
            bos_sip.add(k["order_id"])
            continue
        g = grup[(r, k["company_id"])]
        g["firma"] = k["company_name"]
        hedefler = [g, g["tesis"].setdefault(k["tesis_id"], _te_kume())] if sozluk else [g]
        for h in hedefler:
            h["siparis"].add(k["order_id"])
            if k["product_id"] is not None:
                h["urun"].add(k["product_id"])
            if k["tl"] is None:
                h["kursuz"] += k["kur"] is None
            else:
                h["tl"] += k["tl"]
                h["bilinen"] += 1
    satir = [{"talep_eden": ad, "company_id": cid, "company_name": g.get("firma"),
              "etiket": f"{ad} · {g.get('firma') or '—'}", **_te_olcu(g),
              "tesis_kirilimi": tesis_svc.kirilim_sirala(tesis_svc.kirilim_satiri(sozluk, t, _te_olcu(v))
                                                         for t, v in g["tesis"].items())}
             for (ad, cid), g in grup.items()]
    satir.sort(key=lambda r: (-r["siparis"], -(r["harcama_try"] or 0), r["etiket"]))
    return {"rows": satir,
            "basis": {"text": ("siparişteki 'talep eden' alanı (ad · firma); boşsa talep dökümünden (Talep No bağı, "
                               "aynı firma; en çok kalemi olan talep eden) · sınırsız liste (ilk 20 kısıtı yok) · "
                               "talep eden bulunamayan sipariş ayrı sayılır, sıralamaya girmez · harcama kur çevrimli · "
                               "tesis kırılımında harcama ve kur yok toplanır; sipariş ve ürün çeşidi toplanmaz"),
                      "bos_alan_siparis": len(bos_sip), "talep_eden": len(satir),
                      "sira": "sipariş sayısı büyükten küçüğe"}
                      | {"talep_kaynagi": talep_kaynagi_say(k.get("te_kaynak") for k in ks)}}


def _talep_dokumu(conn, company_id):
    from app.auth import kapsam_disi_durumu
    kd = kapsam_disi_durumu("talep")
    if kd:   # sütun kuralı talepleri gizler: "tablo boş" DEĞİL, veri yetkisi dışı (Tur 5 F)
        return {"status": "kilitli", "satir": None, "column": None, "reason": kd["neden"] + ".", "kapsam_disi": kd}
    flt, fp = po_filter(None, company_id, alias="r")
    kf, kp = tesis_talep_kalem_suzgec_sql()       # Tur 77: karışık talebin öbür tesis kalemi bu tesiste sayılmaz
    # Tur 13: talep sayısı başlıktan, kalem sayısı talep kalemlerinden (çok kalemli talep artık tek satıra inmez)
    n, k = conn.execute(f"SELECT COUNT(*), (SELECT COUNT(*) FROM requisition_items ri "
                        f"JOIN requisitions r ON r.id = ri.requisition_id WHERE 1=1 {flt}{kf}) "
                        f"FROM requisitions r WHERE 1=1 {flt}",
                        fp + kp + fp).fetchone()
    if not n:
        return {"status": "kilitli", "satir": 0, "kalem": 0, "column": "Talep dökümü",
                "reason": ("Talep → sipariş dönüşümü, reddedilen/bekleyen talepler ve miktar farkları için talep "
                           "tablosu gerekli; bugün boş.")}
    return {"status": "hesaplanamaz", "satir": n, "kalem": k, "column": None,
            "reason": f"{n} talep ({k} kalem) yüklü; talep → sipariş dönüşüm analizi bu sürümde yok."}


def _cumle(bant, onaysiz):
    t = bant["toplam"]
    onay = (f" {M.tr_sayi(onaysiz['siparis'])} sipariş {onaysiz['esik_metin']} üstünde ve onay kaydı boş."
            if onaysiz["siparis"] else "")
    if bant.get("kapsam_disi") and t["siparis"]:   # sütun kuralı: cümle kurulamadı ≠ "veri yok" (Tur 5 entegre, KAPI 3)
        return "Teklifsiz harcama payı veri yetkinizin dışında (sütun kuralı)." + onay
    if t["teklifsiz_pct"] is None:
        if bant["status"] == "kilitli" and onaysiz["siparis"]:      # teklif verisi yok: cümle teklif iddiası taşımaz
            return f"{M.tr_sayi(onaysiz['siparis'])} sipariş {onaysiz['esik_metin']} üstünde ve onay kaydı boş."
        return None
    parca = [f"Teklifsiz harcama payı %{M.tr_sayi(t['teklifsiz_pct'], 0)}"]
    ust = bant["rows"][-1]
    if ust["teklifsiz_pct"] is not None:
        parca.append(f"en büyük bantta ({ust['label']}) %{M.tr_sayi(ust['teklifsiz_pct'], 0)}")
    cumle = "; ".join(parca) + "."
    if onaysiz["siparis"]:
        cumle += f" {M.tr_sayi(onaysiz['siparis'])} sipariş {onaysiz['esik_metin']} üstünde ve onay kaydı boş."
    return cumle


def teklif_durumlu_kalemler(conn, year, company_id):
    """Süzgeçteki kalemler + kalem başına teklif durumu (`_teklif`: teklifli | olasi | teklifsiz | baglanamaz) — uyum ekranı ve
    Özet 'kontrol altındaki harcama' AYNI fonksiyondan (Tur 7). Dönüş: (ks, teklif dizinleri, kapsama).
    Önbellekli (T17D): kalemler kopya, teklif dizinleri paylaşılan salt-okur nesneler (zaten içgörü önbelleğinde)."""
    from app.services.analytics import icgoru as I
    return I.onbellekli("teklif_durumlu_kalemler", I.suzgec_anahtari(year, company_id),
                        lambda: _teklif_durumlu_kalemler(conn, year, company_id),
                        kopya=lambda v: (I._satir_kopyasi(v[0]), dict(v[1]), dict(v[2])))


def _teklif_durumlu_kalemler(conn, year, company_id):
    from app.services.analytics.icgoru import _teklifler, kalem_teklif_durumu   # firma kapsamlı TEK teklif dizini
    from app.services.analytics import tasarruf as T
    ks = _kalemler(conn, year, company_id)
    evrak = T.teklif_evrak_tipleri(conn)     # Tur 45-E: teklif sınıfı yalnız Ayarlar'daki evrak tiplerinde
    tq = {}
    durum = Counter()
    dokumsuz = evrak_disi = 0
    for k in ks:
        if not T.teklif_evrak_icinde(evrak, k["order_type"]):
            k["_teklif"] = "evrak_disi"
            evrak_disi += 1
            continue
        cid = k["company_id"]
        if cid not in tq:
            tq[cid] = _teklifler(conn, cid)
        k["_teklif"] = kalem_teklif_durumu(tq[cid], k)
        dokumsuz += not tq[cid].satir
        durum[k["_teklif"]] += 1
    n_ic = len(ks) - evrak_disi
    kapsama = {"n": durum["teklifli"], "total": n_ic,
               "pct": round(durum["teklifli"] / n_ic * 100, 1) if n_ic else None,
               "teklifsiz": durum["teklifsiz"], "baglanamaz": durum["baglanamaz"], "olasi": durum["olasi"],
               "teklif_dokumu_yok": dokumsuz}
    ek = T.teklif_evrak_ozeti(evrak, evrak_disi, n_ic)
    if ek is not None:
        kapsama.update(evrak_disi=evrak_disi, evrak_kapsami=ek, evrak_veri_yok=ek["veri_yok"])
    # sonuç önbelleğe girer: bağlantı ve peş peşe dizini isteğin bağlı kopyasında kalır, saklanmaz
    return ks, {cid: t.baglan(None) for cid, t in tq.items()}, kapsama


def uyum(conn, year: Optional[int] = None, company_id: Optional[int] = None) -> dict:
    """Önbellekli (T17D hız): her sayfanın çağırdığı uç; anahtar veri sürümü + yetki + süzgeç, sonuç kopya döner."""
    from app.services.analytics import icgoru as I
    return I.onbellekli("uyum", I.suzgec_anahtari(year, company_id), lambda: _uyum_hesapla(conn, year, company_id))


def _uyum_hesapla(conn, year, company_id) -> dict:
    ks, tq, kapsama = teklif_durumlu_kalemler(conn, year, company_id)
    sip = _siparisler(ks)
    firmalar = sorted({s["company_id"] for s in sip.values() if s["company_id"] is not None})
    # Tur 45-E: teklifsiz bantları yalnız teklif analizi kapsamındaki evrak tiplerinin siparişleri (pay paydası dahil);
    # onay/bölünmüş/onay hızı gibi teklif dışı bölümler tüm siparişlerle kalır
    bant = _bantlar({o: s for o, s in sip.items() if not s["evrak_disi"]},
                    [k for k in ks if k.get("_teklif") != "evrak_disi"], kapsama, sum(t.satir for t in tq.values()),
                    tesis_svc.etiket_sozlugu(conn))
    if kapsama.get("evrak_kapsami"):
        ek = kapsama["evrak_kapsami"]
        bant["basis"]["evrak_kapsami"] = ek
        bant["basis"]["evrak_disi_siparis"] = sum(1 for s in sip.values() if s["evrak_disi"])
        bant["basis"]["text"] += f" · {ek['kural']} · {ek['not']}"
    onaysiz = _onaysiz(conn, sip)
    yer_tutucu, bolunmus = _yer_tutucu(sip), _bolunmus(conn, sip, firmalar)
    tesis_svc.satir_etiketle(conn, [*onaysiz["rows"], *yer_tutucu["rows"], *bolunmus["rows"]])
    return {
        "cumle": _cumle(bant, onaysiz),
        "bantlar": bant,
        "onaysiz": onaysiz,
        "yer_tutucu": yer_tutucu,
        "bolunmus": bolunmus,
        "onay_hizi": _onay_hizi(sip, M.ayar(conn, HIZ_MIN), ks, tesis_svc.etiket_sozlugu(conn)),
        "talep_eden": _talep_eden(ks, sip, tesis_svc.etiket_sozlugu(conn)),
        "talep_dokumu": _talep_dokumu(conn, company_id),
        "basis": {"period": {"year": year, "company_id": company_id}, "siparis": len(sip), "kalem": len(ks),
                  "firma": len(firmalar), "alan_suzgeci": "uygulanır (?f=)", "kur_kurali": M.KUR_KURALI,
                  "eksi_tutar": _eksi_sayac(sip)},
    }
