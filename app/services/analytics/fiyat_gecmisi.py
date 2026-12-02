"""Ürün fiyat geçmişi (M1) + alımdan alıma değişim (M2) + kalemin ürün fiyat dağılımındaki yeri (M7) — Tur 7 t7a.
Tasarım: docs/tasarim/donusler/mesaj9/m9-urun-fiyat.dc.html, m9-siparis-kalem-firma.dc.html (kalem bölümü).

KURAL YOK, YENİDEN KULLANIM VAR (ihlal = ret; KAPI Tur 6 tek kaynak kararları):
- Veri: içgörü motorunun görünür kalem dizini (`icgoru._veri`: gölge görünümler + po_filter → firma yetkisi + sütun
  kuralı). Görünmeyen ürün/kalem → None (uç 404).
- 10× şüphe: `icgoru._Veri.sinif` (suphe_siniflamasi), grup = ürün + para birimi + ölçü birimi, TÜM görünür firmalar
  (`_Veri.fiyat` — kalem içgörüsü `_k_anomali` ile AYNI grup). Şüpheli ve belirsiz alım ölçeğe, ortalamaya ve değişim
  zincirine girmez; ölçek dışı şeritte ayrı gösterilir.
- Önceki alım / değişim: `icgoru.onceki_alim` (aynı firma · aynı ürün kodu · aynı para birimi · aynı ölçü birimi;
  referans günün miktar ağırlıklı ortalaması), ton `icgoru.son_alim_tonu` (±`metrikler.SAPMA_NOTR_PCT` sınır DAHİL
  nötr). Aynı gün birden çok alım: `icgoru._ort` (miktar ağırlıklı) tek nokta.
- Aylık ortalama: `analiz_ekranlari._aylik_fiyat` (Fiyat ekranının aylık miktar ağırlıklı ortalaması).
- En ucuz teklif: `icgoru._teklifler(...).degerlendir` + `icgoru._teklif_ozeti` (kalem içgörüsü "Kazanan / en ucuz
  teklif" ile AYNI bağ); sütun kuralı teklifleri gizliyorsa katman "kapsam dışı" — "teklif yok" DENMEZ.
- Kalem dağılımı: `analiz_ekranlari._supheli_ayir` (Fiyat ekranı şüphe/anomali hesabı) aynı anahtarda.
Para birimleri asla karışmaz: her seri tek para birimidir; kura çevrilmez.
"""
import statistics
from collections import Counter, defaultdict
from typing import Optional

from app.auth import kapsam_disi_durumu
from app.routers import analiz_ekranlari as AE
from app.services import tesis as tesis_svc
from app.services.analytics import icgoru as I
from app.services.analytics import metrikler as M
from app.services.analytics import tasarruf as T

MIN_GRAFIK_ALIM = 2          # tek alımda grafik ve değişim çizilmez (eksen tek değerden ölçek uydurur)
MIN_DAGILIM = 3              # medyan / çeyrekler: _k_anomali ile aynı en az alım
SERI_KURALI = ("seri = aynı firma · aynı ürün kodu · aynı para birimi (+ ölçü birimi anahtarı; birim boşsa aynı kod "
               "aynı birim sayılır). Para birimleri ayrı seri, kura çevrilmez, tek eksende gösterilmez.")
BIRIMSIZ_KURALI = ("aynı firma ve para biriminde bilinen ölçü birimli alım varken birimi BOŞ alım o birime "
                   "varsayılmaz: grafikte ve ortalamada yok, ayrıca sayılır")
DEGISIM_KURALI = ("her nokta aynı firmadaki önceki alım gününe göre (icgoru.onceki_alim, tek kaynak); aynı gün birden "
                  f"çok alım miktar ağırlıklı tek nokta; |değişim| ≤ %{M.tr_sayi(M.SAPMA_NOTR_PCT)} sınır dahil nötr; "
                  "artış kötü, düşüş iyi. Şüpheli (10×) alım zincire girmez ve referans olmaz: sonraki alım bir önceki "
                  "TEMİZ alıma kıyaslanır (KAPI Tur 7)")
AYLIK_KURALI = ("ayın miktar ağırlıklı ortalaması (miktarsız alım hariç; hiçbirinde miktar yoksa basit ortalama); "
                "alım olmayan ayda çizgi kesilir, sıfıra inmez; şüpheli alım ortalamaya girmez")
TEKLIF_KURALI = ("en ucuz teklif = kalemin teklif bağındaki (aynı dahili talep no; talepte teklif yoksa önceki teklif "
                 "referansı — pencere eşleşmesi olası tekliftir, girmez) aynı para birimli, aynı ölçü birimli, 10× şüphesiz "
                 "en düşük teklif; seçilen sıra = kazananın (kimlik → VKN → fiyat parmak izi → ad) teklif sırası — kalem "
                 "içgörüsü ve tasarruf bulucu ile aynı (tasarruf.TeklifBaglayici); alımın farkı (pct) rakip en ucuza göre: "
                 "tedarikçinin kendi teklifi rakip değildir, rakip yoksa fark yok (boş)")


SON_ALIM_KURALI = ("son alımlar = serinin (aynı firma · para birimi · ölçü birimi) her alımı (kalem) ayrı satır, yeniden "
                   "eskiye. 'Önceki alıma göre' programdaki TEK tanımdır (icgoru.onceki_alim — kalem çekmecesi, sipariş "
                   "listesi, Fiyat ekranı, Bulgular, teklif hücresi aynı): bu alımın tarihinden önceki EN SON alım GÜNÜ; "
                   "o gün birden çok alım varsa günün miktar ağırlıklı ortalaması. Aynı gündeki alımlar birbiriyle "
                   "kıyaslanmaz (ikisi de önceki güne); kayıt sırası sonucu değiştirmez. 10× şüpheli/belirsiz alım "
                   "listede görünür ama kıyaslanmaz ve referans olmaz. Grafik aylık ortalamadır (ayrı tanım)")


SIKLIK_KURALI = ("alım sıklığı = serinin (firma · para birimi · ölçü birimi) iptal dışı alım GÜNLERİ arasındaki ortalama "
                 "gün: (son alım günü − ilk alım günü) ÷ (alım günü − 1); aynı gün birden çok alım tek gün. En az 2 alım "
                 "günü gerekir. 'Son alımdan bu yana' serinin firmasının veri tarihine göre (bugüne "
                 "göre değil): " + M.REF_KURALI)
MIKTAR_SUPHE_KURALI = ("miktar 10× işareti: serinin iptal dışı alım miktarları fiyattaki grup kuralıyla "
                       "(icgoru.suphe_siniflamasi) sınıflanır — YALNIZ işaret; miktar ve hesaplar değişmez")


def _siklik(ks, ref) -> dict:
    """Tur 41 B: alım sıklığı (SIKLIK_KURALI). `ks` serinin kalemleri; iptal kalem alım sayılmaz."""
    from datetime import date
    gunler = sorted({k["donem_tarihi"][:10] for k in ks if not I.iptal_kalem(k)})
    out = {"alim_gunu": len(gunler), "ilk_alim": gunler[0] if gunler else None,
           "son_alim": gunler[-1] if gunler else None, "ort_aralik_gun": None, "son_alimdan_gun": None,
           "referans_tarih": ref, "neden": None}
    if len(gunler) >= 2:
        fark = (date.fromisoformat(gunler[-1]) - date.fromisoformat(gunler[0])).days
        out["ort_aralik_gun"] = round(fark / (len(gunler) - 1), 1)
    else:
        out["neden"] = "tek alım günü — aralık hesaplanmaz" if gunler else "iptal dışı alım yok"
    if gunler and ref:
        out["son_alimdan_gun"] = (date.fromisoformat(ref) - date.fromisoformat(gunler[-1])).days
    return out


def _miktar_siniflari(ks) -> dict:
    """Tur 41 B: kalem id → miktar 10× sınıfı ("temiz" | "supheli" | "belirsiz"); iptal kalem sınıflanmaz (None)."""
    aktif = [k for k in ks if not I.iptal_kalem(k)]
    return dict(zip((k["id"] for k in aktif), I.suphe_siniflamasi([k["quantity"] for k in aktif])[0]))


def _r(v, n=4):
    return None if v is None else round(v, n)


def alim_degisimleri(V, ks, sinif) -> list:
    """Serinin her alımı (kalem) ayrı satır + önceki alıma göre değişim — Özet "Son alımlar" listesi, "Son fiyat"
    kutusu ve Fiyat geçmişi "Son alım" kutusu bunu okur. HESAP BURADA YOK: her temiz alım için `icgoru.onceki_alim`
    (programdaki TEK "önceki alım" tanımı: önceki EN SON alım GÜNÜ, çok alımlı günde miktar ağırlıklı ortalama, aynı gün
    kıyaslanmaz) çağrılır — kalem çekmecesi, sipariş listesi, Bulgular ve teklif hücresiyle birebir aynı sayı.
    `ks` aynı seri (firma × para birimi × ölçü birimi). Dönüş kronolojik (I._sira)."""
    ks = sorted(ks, key=I._sira)
    gun_say = Counter(k["donem_tarihi"][:10] for k in ks)
    out = []
    for k in ks:
        s = sinif.get(k["id"], ("temiz",))[0]
        tarih = k["donem_tarihi"][:10]
        satir = {"kalem_id": k["id"], "order_id": k["order_id"], "order_no": k["order_no"], "tarih": tarih,
                 "tedarikci_id": k["supplier_id"], "tedarikci": V.ad("suppliers", k["supplier_id"]),
                 "fiyat": k["unit_price"], "miktar": k["quantity"], "para_birimi": k["cur"],
                 "birim": k["ukey"] or None, "sinif": s, "ayni_gun": gun_say[tarih], "line_status": k.get("line_status"),
                 "durum": s, "neden": None, "pct": None, "ton": None,
                 "onceki_kalem_id": None, "onceki_fiyat": None, "onceki_tarih": None, "onceki_tedarikci_id": None,
                 "onceki_tedarikci": None, "onceki_ayni_gun": 0}
        if I.iptal_kalem(k):        # iptal kalem kıyaslanmaz: satırı kalır, yüzdesi yok
            satir.update(durum="iptal", neden="iptal kalem — kıyaslanmaz, önceki alım sayılmaz")
        elif s != "temiz":
            satir["neden"] = ("10× şüpheli fiyat — kıyaslanmaz, önceki alım sayılmaz" if s == "supheli"
                              else "fiyatı belirsiz (10× kıyası yapılamadı) — kıyaslanmaz, önceki alım sayılmaz")
        else:
            o = I.onceki_alim(V, k)
            satir.update(durum=o["durum"], neden=o["neden"], pct=_r(o["pct"]), ton=o["ton"])
            p = o["onceki"]
            if o["durum"] == "hesaplandi" and p is not None:
                n = o["ayni_gun"] or 1
                satir.update(onceki_fiyat=M.fiyat_yuvarla(o["fiyat"]), onceki_tarih=p["donem_tarihi"][:10], onceki_ayni_gun=n,
                             # çok alımlı referans günde tek bir "önceki alım" yok: kalem/tedarikçi yalnız tek alımda
                             onceki_kalem_id=p["id"] if n == 1 else None,
                             onceki_tedarikci_id=p["supplier_id"] if n == 1 else None,
                             onceki_tedarikci=V.ad("suppliers", p["supplier_id"]) if n == 1 else None)
        out.append(satir)
    return out


def _alim(V, k, sinif):
    s, med = sinif.get(k["id"], ("temiz", None))
    return {"kalem_id": k["id"], "order_id": k["order_id"], "order_no": k["order_no"], "tarih": k["donem_tarihi"][:10],
            "fiyat": k["unit_price"], "miktar": k["quantity"], "tedarikci_id": k["supplier_id"],
            "tedarikci": V.ad("suppliers", k["supplier_id"]), "sinif": s,
            "medyana_oran": _r(k["unit_price"] / med, 2) if (s != "temiz" and med) else None}


def _gunler(ks):
    """Temiz alımları güne indirger: aynı gün miktar ağırlıklı tek nokta (icgoru._ort)."""
    gun = defaultdict(list)
    for k in ks:
        gun[k["donem_tarihi"][:10]].append(k)
    out = []
    for t in sorted(gun):
        xs = gun[t]
        fiyat = xs[0]["unit_price"] if len(xs) == 1 else I._ort(xs)[0]
        out.append({"tarih": t, "fiyat": fiyat, "ayni_gun": len(xs), "kalemler": [x["id"] for x in xs],
                    "tedarikciler": sorted({x["supplier_id"] for x in xs if x["supplier_id"] is not None}), "_xs": xs})
    return out


def _degisim(V, g):
    """Günün önceki alıma göre değişimi — icgoru.onceki_alim (TEK KAYNAK; referans seçimi, 10× kıyası, "önceki temiz
    alım yok", yüzde ve ton ORADA). Burada hesap YOK: çok alımlı günde onceki_alim, günün temsilci kaydının birim fiyatı
    günün miktar ağırlıklı fiyatıyla değiştirilmiş kopyasına uygulanır (referans günü yalnız firma/anahtar/tarihe bağlı —
    günün tüm kalemleri için aynı). Tek alımlı günde kalemin kendisi: değer içgörüyle birebir."""
    xs = g["_xs"]
    k = xs[-1]                       # temsilci: günün son kaydı (önceki gün tüm gün için aynı)
    o = I.onceki_alim(V, k if len(xs) == 1 else dict(k, unit_price=g["fiyat"]))
    ki = o if len(xs) == 1 else I.onceki_alim(V, k)       # temsilci kalemin KENDİ içgörü değeri (bilgi)
    return {"tarih": g["tarih"], "fiyat": M.fiyat_yuvarla(g["fiyat"]), "ayni_gun": g["ayni_gun"], "durum": o["durum"],
            "neden": o["neden"], "onceki_fiyat": M.fiyat_yuvarla(o["fiyat"]), "onceki_ayni_gun": o["ayni_gun"] or 0,
            "onceki_tarih": o["onceki"]["donem_tarihi"][:10] if o["onceki"] else None,
            "pct": _r(o["pct"]), "ton": o["ton"], "icgoru_pct": _r(ki["pct"]), "kalem_id": k["id"]}


def _aylar(bas, son):
    y, m = int(bas[:4]), int(bas[5:7])
    out = []
    while (y, m) <= (int(son[:4]), int(son[5:7])):
        out.append(f"{y:04d}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _teklif_katmani(conn, temiz, company_id, kd):
    if kd is not None:
        return {"durum": "kapsam_disi", "neden": kd["neden"], "noktalar": [], "nedenler": {}}
    TQ = I._teklifler(conn, company_id)
    if not TQ.satir:
        return {"durum": "dokum_yok", "neden": I.TEKLIF_DOKUMU_YOK, "noktalar": [], "nedenler": {}}
    evrak = T.teklif_evrak_tipleri(conn)     # 45-E2 B1: teklif kıyası yalnız Ayarlar'daki evrak tiplerinde
    disi = T.teklif_evrak_disi_siparisler(conn, evrak)
    ic = [k for k in temiz if k["order_id"] not in disi]
    ek = T.teklif_evrak_ozeti(evrak, len(temiz) - len(ic), len(ic))
    if ek and ek["veri_yok"]:
        return {"durum": "veri_yok", "neden": ek["veri_yok"], "noktalar": [], "nedenler": {}, "evrak_kapsami": ek}
    noktalar, nedenler = [], Counter()
    for k in ic:
        neden, d = TQ.degerlendir(k)
        if neden:
            nedenler[neden] += 1
            continue
        t = I._teklif_ozeti(k, d, TQ.kazanan(conn, k, d))     # Tur 43 T1: kalem içgörüsü / tasarruf ile aynı kazanan
        en, rakip = t["en"], t["rakip"]       # `fiyat` tüm tekliflerin gerçek en ucuzu; fark yalnız rakibe göre (Tur 81)
        noktalar.append({"kalem_id": k["id"], "tarih": k["donem_tarihi"][:10], "fiyat": en["price"],
                         "teklif_tarihi": (en["quote_date"] or "")[:10] or None, "alim_fiyati": k["unit_price"],
                         "rakip_fiyat": rakip["price"] if rakip else None,
                         "pct": _r((k["unit_price"] / rakip["price"] - 1) * 100) if rakip else None, "teklif_sayisi": t["n"],
                         "tedarikci_sayisi": t["tedarikci"], "secilen_sira": t["sira"],
                         "kazanan_eslesme": t["kazanan_eslesme"], "bag": d["yol"],
                         "onceki": d["onceki"],
                         # Tur 91-B: TL karşılığıyla seriye çevrilen teklifin orijinali + kur notu (çevrim yoksa None)
                         "ham_fiyat": en.get("ham_fiyat"), "ham_pb": en.get("ham_pb"),
                         "kur_notu": M.teklif_kur_metni(en),
                         "rakip_ham_fiyat": rakip.get("ham_fiyat") if rakip else None,
                         "rakip_ham_pb": rakip.get("ham_pb") if rakip else None,
                         "rakip_kur_notu": M.teklif_kur_metni(rakip) if rakip else None})
    return {"durum": "var" if noktalar else "teklif_yok",
            "neden": None if noktalar else "bu seride teklif bağı kurulan alım yok",
            "noktalar": noktalar, "nedenler": {I.TEKLIF_NEDENLERI.get(n, n): c for n, c in nedenler.items()},
            "evrak_kapsami": ek}


TESISLER_KURALI = ("seri firma × para birimi × ölçü birimidir, tek tesise ait değildir; `tesisler` serideki alımların "
                   "tesis dağılımı, Σ alim = ozet.alim; atanmamış alım ayrı satırda")


def _seri_tesisleri(sozluk, ks):
    """Seride tek tesis yok: ilk tesis yazılmaz, alım sayısıyla kardeş liste. Kapı kapalıyken (`sozluk` boş) []."""
    if not sozluk:
        return []
    return tesis_svc.kirilim_sirala(tesis_svc.kirilim_satiri(sozluk, tid, {"alim": n})
                                    for tid, n in Counter(k["tesis_id"] for k in ks).items())


def _seri(conn, V, key, ks, sinif, birimsiz, kd, ref=None, sozluk=None):
    company_id, cur, ukey = key
    ks = sorted(ks, key=I._sira)
    # Ölçek (ortalama, en düşük, aylık, son fiyat): iptal kalem fiyat referansı olmaz; kendi satırı alimlar'da kalır
    temiz = [k for k in ks if sinif.get(k["id"], ("temiz",))[0] == "temiz" and not I.iptal_kalem(k)]
    # Denklem: alim = olcekte + supheli + belirsiz + iptal (ayrık; 10× dışındaki iptal yalnız `iptal`ta sayılır)
    iptal_n = sum(1 for k in ks if I.iptal_kalem(k))
    supheli = [k for k in ks if sinif.get(k["id"], ("temiz",))[0] == "supheli" and not I.iptal_kalem(k)]
    belirsiz = [k for k in ks if sinif.get(k["id"], ("temiz",))[0] == "belirsiz"]
    gunler = _gunler(temiz)
    degisim = [_degisim(V, g) for g in gunler]
    aylik = []
    if temiz:
        ay = AE._aylik_fiyat(temiz)
        say = Counter(k["donem_tarihi"][:7] for k in temiz)
        aylik = [{"ay": m, "fiyat": M.fiyat_yuvarla(ay.get(m)), "alim": say.get(m, 0)}
                 for m in _aylar(temiz[0]["donem_tarihi"], temiz[-1]["donem_tarihi"])]
    ort, ort_notu = I._ort(temiz) if temiz else (None, "ölçekte alım yok")
    en_dusuk = min(temiz, key=lambda k: (k["unit_price"], k["donem_tarihi"], k["id"])) if temiz else None
    son_gun = degisim[-1] if degisim else None
    alim_deg = alim_degisimleri(V, ks, sinif)
    msinif = _miktar_siniflari(ks)
    for a in alim_deg:
        a["miktar_sinif"] = msinif.get(a["kalem_id"])      # Tur 41 B: yalnız işaret (MIKTAR_SUPHE_KURALI)
    olcekte = {k["id"] for k in temiz}
    son_alim = next((a for a in reversed(alim_deg) if a["kalem_id"] in olcekte), None)   # son TEMİZ alım (ölçekteki)
    tedarikciler = []
    for sid in dict.fromkeys(k["supplier_id"] for k in ks):
        tedarikciler.append({"id": sid, "ad": V.ad("suppliers", sid), "alim": sum(1 for k in ks if k["supplier_id"] == sid)})
    tedarikciler.sort(key=lambda t: (-t["alim"], t["ad"] or "", t["id"] or 0))
    return {
        "anahtar": f"{company_id}|{cur}|{ukey}",
        "firma_id": company_id, "firma": V.ad("companies", company_id), "tesisler": _seri_tesisleri(sozluk, ks),
        "para_birimi": cur, "birim": ukey or None, "birim_bilinmiyor": not ukey,
        "ozet": {"alim": len(ks), "olcekte": len(temiz), "supheli": len(supheli), "belirsiz": len(belirsiz), "iptal": iptal_n,
                 "gun": len(gunler), "birimsiz_haric": birimsiz,
                 "agirlikli_ort": M.fiyat_yuvarla(ort), "agirlikli_ort_notu": ort_notu,
                 "en_dusuk": None if en_dusuk is None else {
                     "fiyat": en_dusuk["unit_price"], "tarih": en_dusuk["donem_tarihi"][:10],
                     "tedarikci": V.ad("suppliers", en_dusuk["supplier_id"]),
            "tedarikci_id": en_dusuk["supplier_id"]},
                 "son": son_gun and {k: son_gun[k] for k in ("tarih", "fiyat", "ayni_gun", "durum", "neden", "pct",
                                                              "ton", "onceki_fiyat", "onceki_tarih", "icgoru_pct")},
                 # karar 2026-10-04: "Son fiyat · önceki alıma göre" — son ALIM vs bir önceki ALIM (alim_degisimleri)
                 "son_alim": son_alim,
                 "siklik": _siklik(ks, ref)},                # Tur 41 B: "ortalama X günde bir · son alımdan Y gün"
        "son_alimlar": list(reversed(alim_deg)),     # her satır bir alım, yeniden eskiye (aynı yardımcı)
        "grafik": len(gunler) >= MIN_GRAFIK_ALIM,
        "alimlar": [_alim(V, k, sinif) for k in ks],
        "gunler": [{k: v for k, v in g.items() if k != "_xs"} | {"fiyat": M.fiyat_yuvarla(g["fiyat"])} for g in gunler],
        "degisim": degisim,
        "aylik": aylik,
        "tedarikciler": tedarikciler,
        "teklif": _teklif_katmani(conn, temiz, company_id, kd),
    }


def urun_fiyat_gecmisi(conn, product_id: int, aralik=None) -> Optional[dict]:
    """Ürünün TÜM dönem fiyat geçmişi; seri = firma × para birimi × ölçü birimi. Görünmeyen ürün → None.
    Tur 43 T1: `aralik` (bas, bit — filters.aralik_coz doğrular) verilirse yalnız dönem tarihi aralıktaki alımlar seriye
    girer (Ürünler tarih aralığı / çekmece kapsamı); önceki alım referansı ve 10× sınıfı TÜM dönemden kalır (tek kaynak)."""
    p = conn.execute("SELECT id, code, name FROM products WHERE id=?", (product_id,)).fetchone()
    if p is None:
        return None
    V = I._veri(conn)
    tum = [k for k in V.kalemler if k["product_id"] == product_id]
    if aralik:
        tum = [k for k in tum if k["donem_tarihi"] and aralik[0] <= k["donem_tarihi"][:10] <= aralik[1]]
    fiyatli = [k for k in tum if I._fiyatli(k)]
    sinif = V.sinif          # 10× grup sınıfı TEK YER: icgoru._Veri (onceki_alim referans seçimiyle aynı)
    gruplar = defaultdict(list)
    for k in fiyatli:
        gruplar[(k["company_id"], k["cur"], k["ukey"])].append(k)
    # birim bilinmiyor: aynı firma + pb'de bilinen birimli seri varsa boş birimli alımlar o birime varsayılmaz
    bilinen = {(c, cur) for (c, cur, u) in gruplar if u}
    birimsiz = {}
    for key in list(gruplar):
        c, cur, u = key
        if not u and (c, cur) in bilinen:
            birimsiz[(c, cur)] = len(gruplar.pop(key))
    kd = kapsam_disi_durumu("teklif")
    ref = M.ref_date_firma(conn, None)      # veri tarihi: görünür veride en son dönem tarihi (yetki uygulanır)
    # "son alımdan bu yana": serinin FİRMASININ veri tarihine göre (denetim T41 ş3) — başka firmanın daha yeni verisi
    # bu firmanın alım aralığını uzatmaz (karne/icgoru ile aynı: ref_date_firma firma süzgecine uyar)
    firma_ref = {c: M.ref_date_firma(conn, c) for c in {key[0] for key in gruplar}}
    sozluk = tesis_svc.etiket_sozlugu(conn)
    seriler = [_seri(conn, V, key, ks, sinif, birimsiz.get(key[:2], 0) if key[2] else 0, kd, firma_ref[key[0]], sozluk)
               for key, ks in gruplar.items()]
    seriler.sort(key=lambda s: (-(s["ozet"]["alim"] - s["ozet"]["iptal"]), s["para_birimi"] not in ("TL", "TRY"), s["firma"] or "",
                                s["para_birimi"], s["birim"] or ""))
    out = {
        "urun": {"id": p["id"], "kod": p["code"], "ad": p["name"]},
        "seriler": seriler,
        "para_birimleri": sorted({s["para_birimi"] for s in seriler}),
        "basis": {
            "kalem": len(tum), "fiyatli": len(fiyatli),
            "haric": {"fiyatsiz": sum(1 for k in tum if not (k["unit_price"] and k["unit_price"] > 0)),
                      "tarihsiz": sum(1 for k in tum if (k["unit_price"] and k["unit_price"] > 0)
                                      and not k["donem_tarihi"]),
                      "birimsiz": sum(birimsiz.values())},
            "donem": "tüm dönem (firma/yıl süzgeci uygulanmaz; firma yetkisi ve veri yetkisi uygulanır)",
            "seri_kurali": SERI_KURALI, "tesisler_kurali": TESISLER_KURALI, "birimsiz_kurali": BIRIMSIZ_KURALI, "degisim_kurali": DEGISIM_KURALI,
            "aylik_kurali": AYLIK_KURALI, "teklif_kurali": TEKLIF_KURALI, "suphe_kurali": I.SUPHE_KURALI,
            "onceki_alim_kurali": I.ONCEKI_ALIM_KURALI, "son_alim_kurali": SON_ALIM_KURALI,
            "siklik_kurali": SIKLIK_KURALI, "miktar_suphe_kurali": MIKTAR_SUPHE_KURALI, "reference_date": ref,
            "notr_esik_pct": M.SAPMA_NOTR_PCT,
            "min_grafik_alim": MIN_GRAFIK_ALIM,
        },
    }
    if aralik:      # aralıksız yanıt birebir eski (anahtar eklenmez)
        out["basis"]["period"] = {"bas": aralik[0], "bit": aralik[1]}
        out["basis"]["donem"] = (f"dönem tarihi {aralik[0]} – {aralik[1]} (uçlar dahil) alımları; önceki alım referansı ve "
                                 "10× sınıfı tüm dönemden (firma yetkisi ve veri yetkisi uygulanır)")
    return out


def _ceyrekler(xs):
    if len(xs) < MIN_DAGILIM:
        return None, None
    q = statistics.quantiles(xs, n=4, method="inclusive")
    return q[0], q[2]


def kalem_fiyat_dagilimi(conn, item_id: int) -> Optional[dict]:
    """Kalemin, ürünün aynı para birimli (+ ölçü birimi) diğer alımlarının dağılımındaki yeri — tüm görünür firmalar,
    tüm dönem (_k_anomali grubu). 10× şüpheli/belirsiz alım dağılıma girmez; anomali (3×) Fiyat ekranı hesabından."""
    V = I._veri(conn)
    k = V.by_id.get(item_id)
    if k is None:
        return None
    yanit = {"kalem_id": item_id, "para_birimi": k["cur"], "birim": k["ukey"] or None, "fiyat": k["unit_price"],
             "durum": "hesaplandi", "neden": None, "noktalar": [], "diger_para_birimleri": []}
    h = I._fiyat_hazir(k, "dagilim", "Fiyat dağılımı")
    if h:
        return yanit | {"durum": "hesaplanamaz", "neden": h["reason"]}
    key = V.anahtar(k)
    ks = V.fiyat.get(key, [])
    temiz_d, suphe, anomali, medyan, belirsiz = AE._supheli_ayir({key: ks})
    temiz = [x for x in temiz_d.get(key, []) if not I.iptal_kalem(x)]     # iptal kalem dağılım noktası/referansı olmaz
    diger = Counter(x["cur"] for (pid, cur, u), xs in V.fiyat.items() if pid == k["product_id"] and cur != k["cur"]
                    for x in xs)
    yanit["diger_para_birimleri"] = [{"para_birimi": c, "alim": n} for c, n in sorted(diger.items())]
    kendi = "iptal" if I.iptal_kalem(k) else "temiz" if any(x is k for x in temiz) else ("supheli" if any(x is k for x, _ in suphe) else "belirsiz")
    anomali_ids = {x["id"] for x, _ in anomali}
    yanit["noktalar"] = tesis_svc.satir_etiketle(conn, [
        {"kalem_id": x["id"], "fiyat": x["unit_price"], "tarih": x["donem_tarihi"][:10],
         "firma": V.ad("companies", x["company_id"]), "tesis_id": x["tesis_id"], "tedarikci": V.ad("suppliers", x["supplier_id"]),
         "bu": x is k, "anomali": x["id"] in anomali_ids} for x in temiz])
    yanit["basis"] = {"alim": len(ks), "olcekte": len(temiz), "supheli": len(suphe), "belirsiz": len(belirsiz),
                      "iptal": len(temiz_d.get(key, [])) - len(temiz),
                      "kural": ("aynı ürün kodu · aynı para birimi · aynı ölçü birimi, tüm görünür firmalar, tüm dönem; "
                                "10× şüpheli/belirsiz alım dağılıma girmez; anomali: temiz medyanın 3 katı dışı "
                                "(Fiyat ekranı ile aynı)"),
                      "min_dagilim": MIN_DAGILIM}
    if kendi == "iptal":
        return yanit | {"durum": "iptal", "neden": "iptal kalem — fiyat dağılımına girmez"}
    if kendi != "temiz":
        return yanit | {"durum": kendi, "neden": "bu kalemin fiyatı 10× şüpheli/belirsiz — dağılıma girmez"}
    if len(temiz) < 2:
        return yanit | {"durum": "tek_alim", "neden": "bu ürünün aynı para biriminde başka alımı yok"}
    fiyatlar = sorted(x["unit_price"] for x in temiz)
    med = I._medyan(fiyatlar) if len(temiz) >= MIN_DAGILIM else None
    q1, q3 = _ceyrekler(fiyatlar)
    sira = 1 + sum(1 for x in temiz if (x["unit_price"], x["id"]) < (k["unit_price"], k["id"]))
    pahali = [x for x in temiz if x is not k and x["unit_price"] > k["unit_price"]]
    en_pahali = max(pahali, key=lambda x: (x["unit_price"], x["id"])) if pahali else None
    med_pct = (k["unit_price"] / med - 1) * 100 if med else None
    return yanit | {
        "durum": "hesaplandi" if med is not None else "az_alim",
        "neden": None if med is not None else f"medyan ve çeyrekler için en az {MIN_DAGILIM} alım gerekir",
        "medyan": M.fiyat_yuvarla(med), "q1": M.fiyat_yuvarla(q1), "q3": M.fiyat_yuvarla(q3), "en_dusuk": fiyatlar[0], "en_yuksek": fiyatlar[-1],
        "sira": sira, "n": len(temiz),
        "medyana_gore_pct": _r(med_pct),
        # ton: TEK bant kuralı (±SAPMA_NOTR_PCT sınır dahil nötr, üstü kötü, altı iyi). Anomali tonu EZMEZ: medyanın
        # altındaki anomali (ucuz) "iyi"dir, kırmızı gösterilmez (KAPI Tur 7 denetim düzeltmesi)
        "ton": I.son_alim_tonu(med_pct),
        "ust_yuzde": _r((len(temiz) - sira + 1) / len(temiz) * 100, 1),
        "anomali": k["id"] in anomali_ids,
        "daha_pahali": len(pahali),
        "en_pahali": None if en_pahali is None else {
            "fiyat": en_pahali["unit_price"], "tarih": en_pahali["donem_tarihi"][:10],
            "tedarikci": V.ad("suppliers", en_pahali["supplier_id"]),
            "tedarikci_id": en_pahali["supplier_id"]},
    }
