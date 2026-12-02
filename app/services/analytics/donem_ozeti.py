"""
Dönem satınalma özeti (Tur 41 A — kullanıcının Q3 / PO001 raporu). Uç: GET /api/quotes/donem-ozeti.

KAPSAM: iptal dışı kalemler · yıl ya da dönem aralığı (bas–bit, dönem tarihi) · firma · alan süzgeci (`?f=` — evrak tipi
`f=evrak_tipi:PO001` dahil; kalem düzeyi süzgeç yalnız eşleşen kalemleri alır) · firma/sütun yetkisi (po_filter + gölge
görünüm). Tasarruf bulucuyla (tasarruf.tasarruf) AYNI kalem kümesi ve aynı teklif bağı; bu modül teklif hesabı YAPMAZ,
kalem başına "diğer teklif" alanlarını oradan okur (tasarruf.diger_teklif_alanlari).

BÖLÜMLER
- Ürünler: harcamaya (TL, kur çevrimli; kur yok kalem hariç + sayılır) göre ilk N ürün. Adet ve ortalama birim fiyat
  (miktar ağırlıklı) YALNIZ ürünün kalemleri tek ölçü biriminde ve tek para birimindeyse — değilse boş + neden (farklı
  birim / para birimi TOPLANMAZ; birimi bilinmeyen kalem varsa da boş — motorla aynı kural, metrikler.birim_nedeni).
  Diğer teklif ortalaması miktar ağırlıklı, aynı tek birim/para birimi şartıyla.
  Ortalamaya göre tasarruf (TL) eksi olabilir, olduğu gibi. Vade: sipariş Ödeme koşulu ve diğer tekliflerin Ödeme
  koşulu aynı çeviriciyle (icgoru.vade_gun) gün; okunamayan hesaba girmez, sayılır.
- Toplam tasarruf: para birimi başına (toplanmaz) + TL karşılığı (kur yok kalem hariç, sayılır) — ilk N ve tüm kapsam.
- Malzeme / hizmet (KAPI kararı, kullanıcı "ürün grubundan ayırırız"): ÜRÜN GRUBUNDAN — `hizmet` = hizmet sayılacak ürün
  grubu kimlikleri (kullanıcı seçer; alt gruplar üst gruptan miras alır); seçilmeyen gruplar malzeme. Grubu boş ya da
  "*" olan kalem AYRI satır "Grubu yok" (malzeme sayılmaz). Seçim yoksa bölüm "hizmet grupları seçilmedi" der; sabit
  eşleme YOK. Pay tutar bazında (TL, kur çevrimli; kur yok kalem para birimi başına ayrıca) + kalem sayısı.
- Kişi: satınalmacı (Ekip ile aynı kişi çözücüsü) başına TL tutar, sipariş ve kalem sayısı — yalnız `kisi=True`.
"""
import json
import re
from collections import defaultdict
from typing import Optional, Sequence

from app.filters import kalem_suzgec_sql, po_filter
from app.services import tesis as tesis_svc
from app.services.analytics import icgoru as I
from app.services.analytics import metrikler as M
from app.services.analytics import onceki_durum as OD
from app.services.analytics import tasarruf as T

VARSAYILAN_N = 8
EN_COK_N = 50
HIZMET_SECILMEDI = "hizmet grupları seçilmedi — 'Hizmet sayılacak ürün grupları' parametresini seçin"
GRUP_VERI_YOK = "veri yok — ürün grubu sütunu yüklenmeli"
GRUBU_YOK = "Grubu yok"
MALZEME, HIZMET = "Malzeme", "Hizmet"
GRUPSUZ_ADLAR = ("", "*")     # Canias "grup yok" yer tutucusu — gerçek grup sayılmaz (pano yalan söylemez)
AYRIM_KURALI = ("malzeme/hizmet ayrımı ürün grubundan: seçilen hizmet grupları (alt grupları dahil) hizmet, diğer "
                "gruplar malzeme; grubu boş ya da '*' olan kalem 'Grubu yok' (malzeme sayılmaz) · ilk N ürünün kalemleri · "
                "pay TL tutara göre (kur çevrimli; kur yok kalem TL payına girmez, para birimi başına ayrıca) + kalem sayısı")
BIRIM_KARISIK = "kalemler farklı ölçü biriminde — miktar ve birim fiyat toplanmaz"
BIRIM_YOK = "ölçü birimi bilinmeyen kalem var — miktar ve birim fiyat hesaplanmaz"   # motorla aynı kural (M.birim_nedeni)
BIRIM_METNI = {"birim_yok": BIRIM_YOK, "birim_karisik": BIRIM_KARISIK}
PB_KARISIK = "kalemler farklı para biriminde — birim fiyat ortalaması alınmaz"
DIGER_YOK = "seçilen hariç kıyaslanabilir teklif yok"     # Tur 42: YALNIZ gerçekten başka teklif yoksa (hesap yapıldı, 0)
KAZANAN_TEKLIF_VERMEMIS = "kazanan teklif vermemiş: siparişe %1 yakın teklif hariç hepsi diğer"
BENZER_AD = "kazananın teklifi farklı adla kayıtlı olabilir: {}"
PARMAK_IZI = "kazananın teklifi fiyat parmak iziyle bulundu: {} (güven {})"      # Tur 42 KAPI (farklı kayıt)
GUVEN_ADI = {"yuksek": "yüksek — ortak kalem ≥ 2", "dusuk": "düşük — tek ortak kalem"}
# Tur 46-C ek iş (karar 2026-10-09): "İlk N ürün" sıralama ölçütü. Miktar YALNIZ aynı birimde, birim fiyat YALNIZ aynı
# birim + aynı para biriminde karşılaştırılır (kur çevrilmez); sıraya giremeyen ürün dışarıda SAYILIR, kural metnine yazılır.
SIRALAR = {"harcama": "En çok harcanan", "siparis": "En sık alınan", "miktar": "En çok alınan", "fiyat": "En pahalı"}
VARSAYILAN_SIRA = "harcama"
SIRA_KURALI = {
    "harcama": "ilk N ürün harcamaya (TL, kur çevrimli) göre",
    "siparis": "ilk N ürün sipariş sayısına (tekil sipariş) göre; eşitlikte harcama (TL)",
    "miktar": "ilk N ürün miktara göre — yalnız {birim} ürünler (birim eşlemesiyle); eşitlikte harcama (TL)",
    "fiyat": ("ilk N ürün miktar ağırlıklı ortalama birim fiyata göre — yalnız {birim} · {pb} ürünler (kendi para "
              "biriminde, kur çevrilmez); eşitlikte harcama (TL)"),
}
KURAL = (SIRA_KURALI["harcama"] + " · ortalama birim fiyat miktar ağırlıklı (tek birim + tek para "
         "birimi) · " + T.ORTALAMA_TASARRUF_KURALI + " · vade: " + I.VADE_KURALI + " · iptal kalem hariç")
KISI_KURALI = ("satınalmacı başına (Ekip kişi eşlemesiyle) iptal dışı sipariş ve kalem sayısı, TL tutar (kur çevrimli; "
               "kur yok kalem hariç, sayılır); satınalmacısı boş sipariş ayrı sayılır")


# Teklif dayanaklı alanlar — teklif kaydı sütun kuralıyla gizliyken "0" değil None (auth.kapsam_disi tek kaynak)
TEKLIF_DAYANAK = ("teklif_kesin_kalem", "diger_teklifli_kalem", "diger_teklif", "teklifsiz_kalem", "olasi_bag_kalem",
                  "baglanamaz_kalem", "kiyas_disi_kalem", "secilen_belirsiz", "secilen_teklifi_yok", "diger_teklif_yok",
                  "diger_birim_yok", "kazanan_teklif_vermemis", "kazanan_ad_benzer", "kazanan_parmak_izi_yuksek",
                  "kazanan_parmak_izi_dusuk", "onceki_teklif_kalem", "ek_siparis_olasi_kalem",
                  "onceki_durum_kalem", "onceki_durum_notu", "pes_pese_hesapli_kalem")
TEKLIF_URUN = ("diger_fiyat", "teklifli_birim_fiyat", "ort_tasarruf_try", "ort_tasarruf", "tasarruf_kalem",
               "tasarruf_kur_yok", "teklif_vade", "kiyas_vade", "teklifli_kalem", "olasi_kalem", "teklifsiz_kalem",
               "kazanan_teklif_vermemis_kalem", "onceki_kalem", "ek_siparis_kalem", "pes_pese_kalem")


def _ort(xs):
    return round(sum(xs) / len(xs), 2) if xs else None


def _agirlikli(cift):
    """(değer, miktar) çiftlerinden miktar ağırlıklı ortalama; miktar toplamı 0 ise None."""
    q = sum(m for _, m in cift)
    return M.fiyat_yuvarla(sum(v * m for v, m in cift) / q) if q else None


def _tl(xs):
    bilinen = [x for x in xs if x is not None]
    return round(sum(bilinen), 2) if bilinen else None


DUSUK_GUVEN_ADI = "Düşük güvenli tasarruf"
DUSUK_GUVEN_NOTU = ("kazananın teklifi tek ortak kalemde fiyat parmak iziyle bulundu — fiyat tek kalemde tutuyor, "
                    "pazarlıkla eşitlenmiş olabilir; satırda hesaplanır, başlık toplamına girmez")


def dusuk_guvenli(k) -> bool:
    """Tur 42 M42 (KAPI 3): kazanan tek ortak kalemli fiyat parmak iziyle bulunduysa kalemin tasarrufu başlık toplamına
    girmez (satır hesaplanır); ayrı 'düşük güvenli tasarruf' olarak sayılır."""
    return k.get("secilen_eslesme") == "parmak_izi" and k.get("secilen_guven") == "dusuk"


def _tasarruf_toplami(kalemler) -> dict:
    """Ortalamaya göre tasarruf: para birimi başına kendi tutarı (toplanmaz) + TL karşılığı (kur yok hariç, sayılır).
    Düşük güvenli kalem (dusuk_guvenli) başlık toplamına girmez; `dusuk_guven` altında ayrı toplanır."""
    pb = {}
    hesapli_tum = [k for k in kalemler if k.get("ort_tasarruf") is not None]
    hesapli = [k for k in hesapli_tum if not dusuk_guvenli(k)]
    dusuk = [k for k in hesapli_tum if dusuk_guvenli(k)]
    for k in hesapli:
        p = pb.setdefault(k["currency"], {"para_birimi": k["currency"], "tutar": 0.0, "kalem": 0})
        p["tutar"] = round(p["tutar"] + k["ort_tasarruf"], 2)
        p["kalem"] += 1
    dtl = _tl([k["ort_tasarruf_try"] for k in dusuk])
    # Tur 87: kıyası olan ÜRÜN sayısı — kalem sayısıyla aynı küme (düşük güvenli hariç); "N kalemde kıyas" ürün sanılmasın
    urun = len({k.get("product_id") for k in hesapli if k.get("product_id") is not None})
    tl = _tl([k["ort_tasarruf_try"] for k in hesapli])
    # Tur 88-P: tasarruf oranı = tasarruf TL ÷ aynı kalemlerin diğer-teklif-ortalamasıyla TL maliyeti (diğer fiyat × miktar ×
    # kur). Pay ve payda AYNI küme: başlık toplamına giren (düşük güvenli hariç), kuru bilinen kalemler. Payda yok/0 → None
    # ("veri yok"; 0 değil).
    tabanli = [k for k in hesapli if k["ort_tasarruf_try"] is not None and k.get("diger_fiyat") is not None
               and k.get("quantity") is not None and k.get("kur") is not None]
    taban = _tl([k["diger_fiyat"] * k["quantity"] * k["kur"] for k in tabanli])
    pay = _tl([k["ort_tasarruf_try"] for k in tabanli])
    oran = round(pay / taban * 100, 1) if (pay is not None and taban) else None
    return {"ad": T.ORTALAMA_TASARRUF_ADI, "tl": tl, "kalem": len(hesapli),
            "urun": urun,
            "oran_pct": oran, "oran_taban_tl": taban if oran is not None else None, "oran_kalem": len(tabanli),
            "kur_yok": sum(1 for k in hesapli if k["ort_tasarruf_try"] is None),
            "para_birimleri": sorted(pb.values(), key=lambda x: x["para_birimi"]),
            "dusuk_guven": {"ad": DUSUK_GUVEN_ADI, "tl": dtl, "kalem": len(dusuk),
                            "kur_yok": sum(1 for k in dusuk if k["ort_tasarruf_try"] is None), "not": DUSUK_GUVEN_NOTU,
                            # ekran/Excel dayanak satırı (hazır rapor dinamik notu); kalem yoksa satır yok
                            "metin": (f"{DUSUK_GUVEN_ADI} (başlık toplamına girmez): "
                                      f"{M.tr_sayi(dtl, 2) + ' TL' if dtl is not None else 'TL karşılığı yok'} · "
                                      f"{len(dusuk)} kalem — {DUSUK_GUVEN_NOTU}") if dusuk else None}}


def hizmet_gruplari(conn, secilen: Optional[Sequence[int]]) -> Optional[set]:
    """Seçilen ürün grupları + TÜM alt grupları (parent_id ağacı; döngüye dayanıklı). Seçim yoksa None; bilinmeyen grup
    kimliği → ValueError (sessiz düşmez)."""
    if not secilen:
        return None
    agac = defaultdict(list)
    var = set()
    for r in conn.execute("SELECT id, parent_id FROM product_categories"):
        var.add(r["id"])
        agac[r["parent_id"]].append(r["id"])
    bilinmeyen = [i for i in secilen if i not in var]
    if bilinmeyen:
        raise ValueError(f"bilinmeyen ürün grubu: {', '.join(str(i) for i in bilinmeyen[:5])}")
    kume, yigin = set(), list(secilen)
    while yigin:
        i = yigin.pop()
        if i not in kume:
            kume.add(i)
            yigin.extend(agac.get(i, []))
    return kume


def grupsuz(k) -> bool:
    return k["kategori_id"] is None or (k["kategori_adi"] or "").strip() in GRUPSUZ_ADLAR


def donem_ozeti(conn, year: Optional[int] = None, company_id: Optional[int] = None, aralik=None,
                n: int = VARSAYILAN_N, hizmet: Optional[Sequence[int]] = None, kisi: bool = False,
                sira: Optional[str] = None, birim: Optional[str] = None, para_birimi: Optional[str] = None) -> dict:
    sira = sira or VARSAYILAN_SIRA
    if sira not in SIRALAR:
        raise ValueError(f"sira: {', '.join(SIRALAR)} olmalı")
    from app.routers.analytics import _BD_FROM
    from app.services.ekip.hesap import BUYER_SQL
    flt, fp = po_filter(year, company_id, aralik=aralik)
    kf, kp = kalem_suzgec_sql()
    hz = hizmet_gruplari(conn, hizmet)
    kalemler = [dict(r) for r in conn.execute(f"""
        SELECT oi.id AS item_id, po.id AS order_id, oi.product_id, p.code AS product_code, p.name AS product_name,
               oi.quantity, oi.unit, oi.unit_price, {M.para_birimi_sql()} AS currency, {M.spend_sql()} AS tl, {M.spend_sql("1.0")} AS kalem_kuru,
               po.payment_terms, {BUYER_SQL} AS buyer, oi.amount_excl_tax AS tutar, p.category_id AS kategori_id,
               pc.name AS kategori_adi, po.order_type, oi.tesis_id, po.company_id, po.donem_tarihi, po.supplier_id,
               s.vkn AS supplier_vkn
        {_BD_FROM.format(flt=f" AND {M.IPTAL_DISI} {flt} {kf}")}""", list(fp) + list(kp))]
    ts = T.tasarruf(conn, year, company_id, aralik=aralik)
    kd = ts.get("kapsam_disi")
    evrak = T.teklif_evrak_tipleri(conn)
    tk = {k["item_id"]: k for k in ts["items"]}
    neden = ts.get("kalem_nedeni") or {}
    onceki = ts.get("kalem_onceki") or {}
    for k in kalemler:
        k.update({x: tk.get(k["item_id"], {}).get(x) for x in
                  ("diger_fiyat", "diger_tedarikci", "diger_vade", "ort_tasarruf", "ort_tasarruf_try",
                   "secilen_eslesme", "kur", "diger_birim_yok", "secilen_benzer_ad", "secilen_guven",
                   "secilen_parmak_tedarikci", "diger_ham")})
        # Tur 42 L1: önceki teklif referansı talep bağından AYRI işaretlenir (hesaba girse de girmese de)
        k["onceki"] = onceki.get(k["item_id"])
        # Tur 81: peş peşe referansla hesaplanan kalem de talep bağı sayılmaz; kendi talebinde tek teklifi olan "kesin" kalır
        k["pes_pese"] = tk.get(k["item_id"], {}).get("pes_pese")
        k["bag"] = ("onceki" if k["onceki"] else
                    "pes_pese" if k["pes_pese"] and not k["pes_pese"]["talep_bagli"] else
                    "kesin" if k["item_id"] in tk else
                    T.teklif_durumu(neden[k["item_id"]]) if k["item_id"] in neden else
                    # Tur 45-E: teklif analizi kapsamı dışındaki evrak tipi — teklif tarafı hesaplanmaz, sayılır
                    "evrak_disi" if not T.teklif_evrak_icinde(evrak, k["order_type"]) else None)
        if neden.get(k["item_id"]) == "unit_unknown":     # Tur 42: TEK birim kuralı tasarrufta da — birimi bilinmeyen
            k["diger_birim_yok"] = True                    # kalem teklifle kıyaslanmadı; "veri yok" olarak SAYILIR
        k["siparis_vade"] = I.vade_gun(k["payment_terms"])

    # Tur 46 (KAPI, kullanıcı "teklif analizi yalnız PO001"): bu rapor bir teklif raporudur — ürün seçimi (İlk N) de
    # yalnız teklif evrakı kapsamındaki kalemlerden yapılır; dışarıda kalan kalem SAYILIR (dayanak), tabloya girmez.
    # Aksi hâlde ilk N'i PO001 dışı ürünler (katkı payı, danışmanlık) doldurup tasarrufu "veri yok"a düşürüyordu.
    evrak_disi_kalem = [k for k in kalemler if k["bag"] == "evrak_disi"]
    if evrak:
        kalemler = [k for k in kalemler if k["bag"] != "evrak_disi"]

    es = M.birim_eslemesi(conn)             # Tur 42: TEK birim kuralı (eş birimler kanonik birime)
    # Tur 81: peş peşe referansla hesaplanan kalemin Notu (tasarruf hesabından gelen kayıttan; toplama kuralı aynı)
    for k in kalemler:
        if k["pes_pese"]:
            k["onceki_durum"] = {"bulundu": False, "metin": OD.pes_pese_metni(k["pes_pese"]),
                                 "teklif": k["pes_pese"]["teklif"], "sinif": PES_PESE_HESAP}
    # Tur 79-A: kıyası olmayan kaleme önceki teklif durumu (Not). Yalnız metin: yukarıdaki tasarruf alanlarına dokunmaz.
    # Teklif kapsam dışı ya da hiç görünmüyorsa dizin yok: durum yazılmaz (veri yok ≠ "önceki teklif yok").
    kiyassiz = [k for k in kalemler if k["diger_fiyat"] is None and k["product_id"] is not None]
    dizin = OD.durum_dizini(conn) if kiyassiz and not kd else None
    if dizin:
        gun = M.ayar(conn, "analiz_tasarruf_pencere_gun")
        for k in kiyassiz:
            # Tur 91-B: Not'un kıyası TL karşılığıyla — kalemin kendi kuru (tasarruf kaydı yoksa sorgudaki kalem_kuru)
            kk = k if k["kur"] is not None else {**k, "kur": k.get("kalem_kuru")}
            k["onceki_durum"] = OD.onceki_teklif_durumu(kk, dizin, gun, es)
    urunler = defaultdict(list)
    for k in kalemler:
        if k["product_id"] is not None:
            urunler[k["product_id"]].append(k)
    satirlar = [_urun_satiri(pid, ks, es) for pid, ks in urunler.items()]
    sozluk = tesis_svc.etiket_sozlugu(conn)
    if sozluk:       # Tur 77: kapı kapalıyken alan oluşmaz
        for s in satirlar:
            s["tesis_kirilimi"] = _tesis_kirilimi(sozluk, urunler[s["product_id"]])
    satirlar.sort(key=lambda s: (s["harcama_try"] is None, -(s["harcama_try"] or 0), s["product_id"]))
    sirali, siralama = _sirala(satirlar, sira, M.birim(birim, es) if birim else None,
                               M.para_birimi(para_birimi) if (para_birimi or "").strip() else None)
    n = max(1, min(int(n or VARSAYILAN_N), EN_COK_N))
    ilk = sirali[:n]
    ilk_idler = {s["product_id"] for s in ilk}
    ilk_kalem = [k for k in kalemler if k["product_id"] in ilk_idler]

    def say(ks, kosul):
        return sum(1 for k in ks if kosul(k))

    dayanak = {
        "kalem": len(kalemler), "siparis": len({k["order_id"] for k in kalemler}),
        "urun": len(satirlar), "urunsuz_kalem": say(kalemler, lambda k: k["product_id"] is None),
        "kur_yok": say(kalemler, lambda k: k["tl"] is None),
        "teklif_kesin_kalem": say(kalemler, lambda k: k["bag"] == "kesin"),
        "diger_teklifli_kalem": say(kalemler, lambda k: k["diger_fiyat"] is not None),
        # Tur 91-B: Diğer fiyatı başka para birimli tekliften TL karşılığıyla çevrilen kalem (ayrı sayaç; kur kuralı tanımda)
        "tl_cevrili_kalem": say(kalemler, lambda k: bool(k.get("diger_ham"))),
        "tl_cevrim_kurali": M.TANIM_TEKLIF_KURU,
        "diger_teklif": sum(k["diger_tedarikci"] or 0 for k in kalemler),
        "teklifsiz_kalem": say(kalemler, lambda k: k["bag"] == "teklifsiz"),
        "olasi_bag_kalem": say(kalemler, lambda k: k["bag"] == "olasi"),
        "baglanamaz_kalem": say(kalemler, lambda k: k["bag"] == "baglanamaz"),
        "kiyas_disi_kalem": say(kalemler, lambda k: k["bag"] == "teklifli"),   # bağ var; para birimi/birim/10× dışı
        "secilen_belirsiz": say(kalemler, lambda k: k["secilen_eslesme"] == "belirsiz"),
        "secilen_teklifi_yok": say(kalemler, lambda k: k["secilen_eslesme"] == "yok"),
        "diger_teklif_yok": say(kalemler, lambda k: k["secilen_eslesme"] in ("tedarikci", "fiyat", "vkn",
                                                                             "teklif_vermemis", "parmak_izi")
                                and not k["diger_tedarikci"] and not k["diger_birim_yok"]),
        # Tur 42 KAPI: kazanan talebe teklif vermemiş → tüm teklifler diğer (hesaplandı); adı benzer → hesaplanmadı
        "kazanan_teklif_vermemis": say(kalemler, lambda k: k["secilen_eslesme"] == "teklif_vermemis"),
        "kazanan_ad_benzer": say(kalemler, lambda k: k["secilen_eslesme"] == "ad_benzer"),
        # Tur 42 KAPI fiyat parmak izi: kazananın teklifi farklı kayıtla bulundu (güven ortak kalem sayısından)
        "kazanan_parmak_izi_yuksek": say(kalemler, lambda k: k["secilen_eslesme"] == "parmak_izi"
                                         and k["secilen_guven"] == "yuksek"),
        "kazanan_parmak_izi_dusuk": say(kalemler, lambda k: k["secilen_eslesme"] == "parmak_izi"
                                        and k["secilen_guven"] == "dusuk"),
        # sipariş kaleminin ölçü birimi bilinmiyor: diğer teklif ortalaması "veri yok" (TEK birim kuralı) — sayılır
        "diger_birim_yok": say(kalemler, lambda k: bool(k["diger_birim_yok"])),
        "siparis_vadesi_okunamayan": say(kalemler, lambda k: k["siparis_vade"] is None),
        # ürün grubu boş ya da '*' (grupsuz) kalem — malzeme/hizmet ayrımının kör noktası, kapsamın tamamında
        "grupsuz_kalem": say(kalemler, grupsuz),
        "grupsuz_pct": round(say(kalemler, grupsuz) * 100.0 / len(kalemler), 2) if kalemler else None,
        # Tur 42 L1: talebinde teklif yok → önceki N gündeki en yeni talebin teklif seti (hesaba girer, ayrı sayılır)
        "onceki_teklif_kalem": say(kalemler, lambda k: k["bag"] == "onceki"),
        "ek_siparis_olasi_kalem": say(kalemler, lambda k: bool(k["onceki"] and k["onceki"]["ek_siparis"])),
        "onceki_teklif_notu": T.ONCEKI_TEKLIF_KURALI,
        "onceki_durum_kalem": say(kalemler, _durum_bulundu),
        "onceki_durum_notu": _durum_sayim_notu(kalemler),
        # Tur 81: peş peşe alım önceki siparişin teklif setiyle hesaplandı (tasarrufa girer, talep bağı sayılmaz)
        "pes_pese_hesapli_kalem": say(kalemler, lambda k: bool(k["pes_pese"])),
        "pes_pese_notu": T.PES_PESE_KURALI,
        "olasi_bag_notu": "pencere eşleşmesi (talep bağı yok) olası tekliftir — ortalamaya ve tasarrufa girmez",
        "secilen_eslesme_nedenleri": T.SECILEN_ESLESME,
        "kural": KURAL.replace(SIRA_KURALI["harcama"], siralama["kural"], 1),
        "siralama_notu": siralama["notu"],
    }
    # Tur 45-E: teklif tarafı yalnız Ayarlar'daki evrak tiplerinde; dışarıda kalan kalem sayılır, kural metnine yazılır
    ek = (ts.get("basis") or {}).get("evrak_kapsami")
    dayanak["evrak_kapsam_disi_kalem"] = len(evrak_disi_kalem) if evrak else 0
    dayanak["evrak_kapsami"] = ek
    if evrak:
        dayanak["kural"] = (f"{KURAL} · {T.teklif_evrak_kurali(evrak)} · kapsam dışı evrak tipi: "
                            f"{dayanak['evrak_kapsam_disi_kalem']} kalem")
    teklif_veri_yok = (T.teklif_evrak_veri_yok(evrak) if evrak and evrak_disi_kalem and not kalemler else None)
    out = {"n": n, "urunler": ilk, "urun_sayisi": len(sirali), "siralama": siralama,
           "tasarruf_ilk_n": _tasarruf_toplami(ilk_kalem), "tasarruf_tum": _tasarruf_toplami(kalemler),
           "harcama_ilk_n_try": _tl([s["harcama_try"] for s in ilk]),
           # Tur 88-E: ilk N içinde harcaması bilinmeyen (tüm kalemleri kur yok) ürün — toplama girmez, sayısı söylenir
           "harcama_ilk_n_bos": sum(1 for s in ilk if s["harcama_try"] is None),
           "harcama_tum_try": _tl([k["tl"] for k in kalemler]),
           "malzeme_hizmet": _ayrim(conn, ilk_kalem, hz), "dayanak": dayanak,
           "kapsam_disi": kd, "teklif_veri_yok": teklif_veri_yok}
    if teklif_veri_yok and not kd:   # kapsamda teklif analizi yapılacak kalem yok: tasarruf 0 değil "veri yok"
        out["tasarruf_ilk_n"] = out["tasarruf_tum"] = None
    if kd:   # sütun kuralı teklifleri gizliyor: teklif tarafı "0" değil kapsam dışı (None + kapsam_disi)
        out["tasarruf_ilk_n"] = out["tasarruf_tum"] = None
        dayanak.update({k: None for k in TEKLIF_DAYANAK})
        for u in satirlar:
            u.update({k: None for k in TEKLIF_URUN})
            u["neden"] = " · ".join(x for x in (u["neden"] or "").split(" · ") if x and x != DIGER_YOK) or None
    if kisi:
        out["kisiler"] = _kisiler(conn, kalemler)
    return out


def _secenekler(degerler) -> list:
    """Değer → ürün sayısı (çoktan aza, eşitlikte ada göre) — seçim listesi kapsamdaki veriden."""
    say: dict = defaultdict(int)
    for d in degerler:
        if d:
            say[d] += 1
    return [{"deger": d, "urun": c} for d, c in sorted(say.items(), key=lambda x: (-x[1], x[0]))]


def _sirala(satirlar, sira: str, birim: Optional[str], pb: Optional[str]):
    """Harcamaya göre sıralı ürün satırları → (seçilen ölçüte göre sıraya GİREN satırlar, sıralama bilgisi). Miktar /
    fiyat ölçütünde birim (ve fiyatta para birimi) verilmezse kapsamda en çok üründe geçen seçilir; o birimde olmayan,
    karışık birimli (ya da fiyatta karışık para birimli) ürün sıraya girmez ve dışarıda sayılır."""
    harc = lambda s: (s["harcama_try"] is None, -(s["harcama_try"] or 0), s["product_id"])   # noqa: E731
    bilgi = {"sira": sira, "ad": SIRALAR[sira], "birim": None, "para_birimi": None, "birimler": [],
             "para_birimleri": [], "disarida": 0, "disarida_farkli": 0, "disarida_karisik": 0, "disarida_eksik": 0,
             "kural": SIRA_KURALI[sira], "notu": None}
    if sira == "harcama":
        return satirlar, bilgi
    if sira == "siparis":
        return sorted(satirlar, key=lambda s: (-s["siparis"],) + harc(s)), bilgi
    bilgi["birimler"] = _secenekler(s["birim"] for s in satirlar)
    b = birim or (bilgi["birimler"][0]["deger"] if bilgi["birimler"] else None)
    bilgi["birim"] = b
    if sira == "miktar":
        giren = [s for s in satirlar if b and s["birim"] == b and s["miktar"] is not None]
        karisik = sum(1 for s in satirlar if s["birim"] is None)
        eksik = sum(1 for s in satirlar if b and s["birim"] == b and s["miktar"] is None)   # denetim S6
        anahtar = lambda s: (-s["miktar"],) + harc(s)   # noqa: E731
        etiket = f"{b or '—'}"
    else:
        ayni_birim = [s for s in satirlar if b and s["birim"] == b]
        bilgi["para_birimleri"] = _secenekler(s["para_birimi"] for s in ayni_birim)
        p = pb or (bilgi["para_birimleri"][0]["deger"] if bilgi["para_birimleri"] else None)
        bilgi["para_birimi"] = p
        giren = [s for s in ayni_birim if p and s["para_birimi"] == p and s["ort_birim_fiyat"] is not None]
        karisik = sum(1 for s in satirlar if s["birim"] is None or s["para_birimi"] is None)
        eksik = sum(1 for s in ayni_birim if p and s["para_birimi"] == p and s["ort_birim_fiyat"] is None)   # S6
        anahtar = lambda s: (-s["ort_birim_fiyat"],) + harc(s)   # noqa: E731
        etiket = f"{b or '—'} · {p or '—'}"
    disarida = len(satirlar) - len(giren)
    # denetim S6: birimi (ve fiyatta para birimi) uyan ama miktarı / fiyatı olmayan ürün "farklı birim" sayılmaz
    farkli = disarida - karisik - eksik
    bilgi.update({"disarida": disarida, "disarida_karisik": karisik, "disarida_farkli": farkli,
                  "disarida_eksik": eksik,
                  "kural": SIRA_KURALI[sira].format(birim=b or "—", pb=bilgi["para_birimi"] or "—")})
    neden = "farklı birim" if sira == "miktar" else "farklı birim / para birimi"
    eksik_ad = "miktar yok" if sira == "miktar" else "fiyat yok"
    ek = (f" ({neden} {farkli} · karışık {karisik}" + (f" · {eksik_ad} {eksik}" if eksik else "") + ")"
          if disarida else "")
    bilgi["notu"] = f"Sıralama: {SIRALAR[sira]} — yalnız {etiket} ürünler · {disarida} ürün dışarıda{ek}"
    return sorted(giren, key=anahtar), bilgi


def _tesis_kirilimi(sozluk, ks) -> list:
    """Ürünün kalemleri tesis başına: Σ kalem ve Σ harcama_try satıra toplanır, kalem kendi tesisinde (iki kez sayılmaz)."""
    kova = defaultdict(list)
    for k in ks:
        kova[k["tesis_id"]].append(k)
    return tesis_svc.kirilim_sirala(
        tesis_svc.kirilim_satiri(sozluk, t, {"kalem": len(xs), "harcama_try": _tl([x["tl"] for x in xs])})
        for t, xs in kova.items())


def _urun_satiri(pid, ks, esleme=None) -> dict:
    birimler = [M.birim(k["unit"], esleme) for k in ks]
    bn = M.birimler_nedeni(birimler)       # TEK birim kuralı: boş birim → birim_yok, birden çok → birim_karisik
    pbler = {k["currency"] for k in ks}
    tek = bn is None and len(pbler) == 1
    nedenler = ([BIRIM_METNI[bn]] if bn else []) + ([PB_KARISIK] if len(pbler) > 1 else [])
    fiyatli = [k for k in ks if (k["unit_price"] or 0) > 0 and (k["quantity"] or 0) > 0]
    diger = [k for k in fiyatli if k["diger_fiyat"] is not None]
    tas = [k for k in ks if k["ort_tasarruf"] is not None]
    vade_kiyas = [k for k in diger if k["siparis_vade"] is not None and k["diger_vade"] is not None]
    birim = birimler[0] if bn is None else None
    s = {
        "product_id": pid, "product_code": ks[0]["product_code"], "product_name": ks[0]["product_name"],
        "kalem": len(ks), "siparis": len({k["order_id"] for k in ks}),
        "harcama_try": _tl([k["tl"] for k in ks]), "kur_yok": sum(1 for k in ks if k["tl"] is None),
        "para_birimi": next(iter(pbler)) if len(pbler) == 1 else None,
        "birim": birim,
        "miktar": (round(sum(k["quantity"] for k in ks if k["quantity"] is not None), 6)
                   if bn is None and any(k["quantity"] is not None for k in ks) else None),
        "ort_birim_fiyat": _agirlikli([(k["unit_price"], k["quantity"]) for k in fiyatli]) if tek else None,
        # aynı kalem kümesinde (diğer teklifi olan) bizim fiyat ve diğerlerinin fiyatı — elmayla elma
        "teklifli_birim_fiyat": _agirlikli([(k["unit_price"], k["quantity"]) for k in diger]) if tek else None,
        "diger_fiyat": _agirlikli([(k["diger_fiyat"], k["quantity"]) for k in diger]) if tek else None,
        "ort_tasarruf_try": _tl([k["ort_tasarruf_try"] for k in tas]),
        "ort_tasarruf": round(sum(k["ort_tasarruf"] for k in tas), 2) if (tas and len(pbler) == 1) else None,
        "tasarruf_kalem": len(tas), "tasarruf_kur_yok": sum(1 for k in tas if k["ort_tasarruf_try"] is None),
        # tüm alım vadesi (rakip teklifi olmayan kalemler dahil) — kıyas DEĞİL; kıyas vadesi aşağıda aynı kümeden
        "bizim_vade": _ort([k["siparis_vade"] for k in ks if k["siparis_vade"] is not None]),
        # Tur 47-N (KAPI, Mazot): kıyas vadesi fiyat kıyasıyla AYNI kalemlerde (diğer teklifi olan) ve yalnız iki vadesi
        # de okunan kalemde — bizim ve diğer aynı küme, aynı (basit) ortalama
        "kiyas_vade": _ort([k["siparis_vade"] for k in vade_kiyas]),
        "teklif_vade": _ort([k["diger_vade"] for k in vade_kiyas]),
        "teklifli_kalem": len(diger), "olasi_kalem": sum(1 for k in ks if k["bag"] == "olasi"),
        "teklifsiz_kalem": sum(1 for k in ks if k["bag"] == "teklifsiz"),
        "kazanan_teklif_vermemis_kalem": sum(1 for k in ks if k["secilen_eslesme"] == "teklif_vermemis"),
        "onceki_kalem": sum(1 for k in ks if k["bag"] == "onceki"),
        "ek_siparis_kalem": sum(1 for k in ks if k.get("onceki") and k["onceki"]["ek_siparis"]),
        "pes_pese_kalem": sum(1 for k in ks if k.get("pes_pese")),
        "neden": " · ".join(nedenler + _teklif_notlari(ks, diger) + _kur_notlari(diger)) or None,
        "diger_ham": _diger_ham(diger) if tek else None,
    }
    h = s["diger_ham"]
    # ekranın küçük eki (Diğer hücresinde) ve Excel'de ayrı sütun: çevrilen teklifin orijinal fiyatı/para birimi
    s["diger_ham_metni"] = (None if not h else f"orijinal {M.tr_sayi(h['fiyat'], 2)} {h['para_birimi']}" if h["fiyat"] is not None
                            else "çevrili · " + ", ".join(h["para_birimleri"]))
    return s


def _diger_ham(diger) -> Optional[dict]:
    """Tur 91-B: ürünün Diğer fiyatı TL karşılığıyla çevrilmiş tekliflerden geldiyse ekranın küçük eki "(4,10 USD)": tüm kalemlerin
    diğerleri tek para biriminden çevrildiyse miktar ağırlıklı orijinal fiyat; karışıksa yalnız para birimleri. Çevrim yoksa
    None (yanıt birebir eski)."""
    hamlar = [k["diger_ham"] for k in diger if k.get("diger_ham")]
    if not hamlar:
        return None
    pbler = sorted({p for h in hamlar for p in h["para_birimleri"]})
    tek = len(hamlar) == len(diger) and all(h["fiyat"] is not None and h["para_birimi"] == pbler[0] for h in hamlar)         and len(pbler) == 1
    return {"cevrilen_kalem": len(hamlar), "para_birimleri": pbler, "para_birimi": pbler[0] if tek else None,
            "fiyat": _agirlikli([(k["diger_ham"]["fiyat"], k["quantity"]) for k in diger]) if tek else None}


def _kur_notlari(diger) -> list:
    """Tur 91-B: Not sütunu kıyasın TL karşılığıyla yapıldığını, kullanılan kuru ve kaynağını söyler (şeffaflık)."""
    notlar = [n for k in diger if k.get("diger_ham") for n in k["diger_ham"]["notlar"] if n]
    if not notlar:
        return []
    return [f"TL karşılığıyla: {kisa_not(notlar[0])}" + (f" · +{len(notlar) - 1} teklif" if len(notlar) > 1 else "")]


def _kur_kisa(m) -> str:
    """Not'ta kur 10 ve üstüyse 2 ondalık (51,8534 → 51,85); küçük kur (JPY vb.) olduğu gibi. Tam kur teklif çekmecesinde."""
    v = float(m.group(1).replace(".", "").replace(",", "."))
    return "kur " + (M.tr_sayi(v, 2) if v >= 10 else m.group(1))


# Tur 93 (karar 2026-11-25: "notlar sütunu çok genişletmesin, kip dursun tablo"): dönem özeti Not'unun kısa biçimi. Anlam
# korunur — kur, kaynağı (sipariş günü / teklif günü sipariş kuru / teklif kuru), şüpheli teklif kuru, birim farkı ve
# kur yok para birimi Not'ta kalır; "en yakın sipariş N gün önce" ayrıntısı teklif çekmecesinde ve ipucunda. Ortak metin
# (metrikler / onceki_durum) DEĞİŞMEZ: başka ekranlar onu kullanır; kısaltma yalnız bu raporun Not'unda.
KISA_NOT = (
    (re.compile(r"^Önceki teklif (\d{2}\.\d{2}\.\d{4}) · (\d+) teklif"), r"Önceki \1: \2 teklif"),
    (re.compile(r"en yeni (\d{2}\.\d{2}\.\d{4}) tek teklif"), r"son \1 tek teklif"),
    (re.compile(r"sipariş fiyatı aynı"), "fiyat aynı"),
    (re.compile(r"TL karşılığıyla; teklif "), "TL karşılığıyla: "),
    (re.compile(r"^teklif (?=[\d.,]+ [A-Z]{2,4}\b)"), ""),
    (re.compile(r", en yakın sipariş \d+ gün (?:önce|sonra)"), ""),
    (re.compile(r"kalem kuru yok, sipariş günü kuru "), "kalem kuru: sipariş günü "),
    (re.compile(r"teklif tarihindeki sipariş kuru"), "teklif günü sipariş kuru"),
    (re.compile(r"teklif tarihindeki kur\b"), "teklif kuru"),
    (re.compile(r"sipariş günü kuru"), "sipariş günü"),
    (re.compile(r"; teklif kuru şüpheli \(([^()]+)\), sipariş kuru kullanıldı"), r"; teklif kuru \1 şüpheli"),
    (re.compile(r"kur yok \(([^:()]+): ±\d+ gün içinde aynı firmada [^()]*\)"), r"kur yok (\1)"),
    (re.compile(r", (?:fiyat )?kıyaslanmad[ı](?=$| ·|\))"), ", kıyas yok"),   # [ı]: t13k dedektörü "ad(" kalıbını SQL işlevi sanmasın
    (re.compile(r"kur (\d{1,3}(?:\.\d{3})*,\d{3,4})\b"), _kur_kisa),
)


def kisa_not(metin: Optional[str]) -> Optional[str]:
    """Dönem özeti Not parçasının kısa biçimi (KISA_NOT kuralları sırayla)."""
    if not metin:
        return metin
    for desen, yerine in KISA_NOT:
        metin = desen.sub(yerine, metin)
    return metin


def _ayrim(conn, ilk_kalem, hz: Optional[set]) -> dict:
    temel = {"kural": AYRIM_KURALI, "satirlar": [], "hizmet_gruplari": None}
    if not conn.execute("SELECT 1 FROM product_categories LIMIT 1").fetchone():
        return {**temel, "veri_yok": True, "neden": GRUP_VERI_YOK}
    if hz is None:
        return {**temel, "veri_yok": True, "neden": HIZMET_SECILMEDI}
    adlar = sorted({r["name"] for r in conn.execute(
        "SELECT name FROM product_categories WHERE id IN (SELECT value FROM json_each(?))", [json.dumps(sorted(hz))])})
    if not ilk_kalem:
        return {**temel, "veri_yok": True, "neden": "veri yok — kapsamda kalem yok", "hizmet_gruplari": adlar}
    sinif = defaultdict(list)
    for k in ilk_kalem:
        sinif[GRUBU_YOK if grupsuz(k) else HIZMET if k["kategori_id"] in hz else MALZEME].append(k)
    toplam_tl = _tl([k["tl"] for k in ilk_kalem])
    satirlar = []
    for ad in (MALZEME, HIZMET, GRUBU_YOK):
        ks = sinif.get(ad, [])
        tl = _tl([k["tl"] for k in ks])
        pb = {}
        for k in ks:
            if k["tl"] is None and k["tutar"] is not None:      # kur yok: TL payına girmez, kendi para biriminde
                x = pb.setdefault(k["currency"], {"para_birimi": k["currency"], "tutar": 0.0, "kalem": 0})
                x["tutar"] = round(x["tutar"] + k["tutar"], 2)
                x["kalem"] += 1
        satirlar.append({"deger": ad, "kalem": len(ks), "kalem_pct": round(len(ks) * 100.0 / len(ilk_kalem), 2),
                         "harcama_try": tl, "pay_pct": round(tl / toplam_tl * 100, 2) if (tl is not None and toplam_tl)
                         else (0.0 if (not ks and toplam_tl) else None),
                         "kur_yok": sum(1 for k in ks if k["tl"] is None),
                         "kur_yok_para_birimleri": sorted(pb.values(), key=lambda x: x["para_birimi"])})
    return {**temel, "veri_yok": False, "neden": None, "satirlar": satirlar, "hizmet_gruplari": adlar}


def _kisiler(conn, kalemler) -> dict:
    """Satınalmacı başına — Ekip ile AYNI kişi çözücüsü (ad eşlemesi, kimlik) ve görünen ad kuralı."""
    from app.services.ekip.hesap import Veri
    from app.services.ekip.kisi import Cozucu, esleme_oku, kisi_kimligi
    cozucu = Cozucu(esleme_oku(conn))
    kisiler, bos = {}, set()
    for k in kalemler:
        c = cozucu.coz(k["buyer"]) if k["buyer"] is not None else None
        if c is None:
            bos.add(k["order_id"])
            continue
        anahtar, kanonik, kod_adi = c
        p = kisiler.setdefault(anahtar, {"anahtar": anahtar, "kanonik": kanonik, "adlar": defaultdict(int),
                                         "siparis": set(), "kalem": 0, "tl": [], "kur_yok": 0})
        p["adlar"][kod_adi or " ".join(str(k["buyer"]).split())] += 1
        p["siparis"].add(k["order_id"])
        p["kalem"] += 1
        p["tl"].append(k["tl"])
        p["kur_yok"] += k["tl"] is None
    satirlar = [{"kisi_id": kisi_kimligi(p["anahtar"]), "ad": Veri.gorunen_ad(p), "harcama_try": _tl(p["tl"]),
                 "siparis": len(p["siparis"]), "kalem": p["kalem"], "kur_yok": p["kur_yok"]}
                for p in kisiler.values()]
    satirlar.sort(key=lambda s: (s["harcama_try"] is None, -(s["harcama_try"] or 0), s["ad"]))
    return {"satirlar": satirlar, "kisi": len(satirlar), "satinalmacisiz_siparis": len(bos), "kural": KISI_KURALI}


ONCEKI_NOT_EN_COK = 3
ONCEKI_DURUM_NOTU = "{} peş peşe alım, {} önceki teklif, {} tek teklif; tasarruf hesabına girmez"
PES_PESE_HESAP = "pes_pese_hesap"     # Tur 81: onceki_durum sınıfı (ONCEKI_DURUM_NOTU sayımına girmez)
PES_PESE_HESAP_NOTU = "{} peş peşe alım önceki sipariş teklif setiyle hesaplandı, tasarrufa girer"


def _durum_bulundu(k) -> bool:
    return bool((k.get("onceki_durum") or {}).get("bulundu"))


def _durum_sayim_notu(ks) -> Optional[str]:
    """Dayanak notu: ayrı sayılar. "önceki teklif" = onceki_durum_kalem (peş peşe alımın önceki teklif eki dahil), yani bir
    kalem iki sayıda da geçebilir; tek teklif ve teklifsiz kalem "önceki teklif" sayılmaz. Üçü de sıfırsa not yok. Tur 81:
    hesaplanan peş peşe alım bu cümlede sayılmaz ("girmez" onlar için doğru değil), ayrı cümleyle söylenir."""
    def sinif(ad):
        return sum(1 for k in ks if (k.get("onceki_durum") or {}).get("sinif") == ad)
    pes, onceki, tek = sinif("pes_pese"), sum(1 for k in ks if _durum_bulundu(k)), sinif("tek_teklif")
    parca = [ONCEKI_DURUM_NOTU.format(pes, onceki, tek)] if pes or onceki or tek else []
    if sinif(PES_PESE_HESAP):
        parca.append(PES_PESE_HESAP_NOTU.format(sinif(PES_PESE_HESAP)))
    return " · ".join(parca) or None


def _durum_notu(ks) -> list:
    """Tur 79-A satır notu: kıyassız kalemlerin önceki teklif durumu. Birden çok kalemde en son siparişin cümlesi yazılır,
    farklı cümle sayısı eklenir; satırda kıyaslı kalem de varsa cümlenin kaç kaleme ait olduğu söylenir."""
    ds = [k for k in ks if k.get("onceki_durum")]
    if not ds:
        return []
    son = max(ds, key=lambda k: (k.get("donem_tarihi") or "", k.get("item_id") or 0))
    farkli = len({k["onceki_durum"]["metin"] for k in ds}) - 1
    return [(f"{len(ds)} kalem: " if len(ds) < len(ks) else "") + kisa_not(son["onceki_durum"]["metin"])
            + (f" (+{farkli} farklı durum)" if farkli else "")]


def _onceki_notlari(ks) -> list:
    """Tur 42 L1 satır notları: "Önceki teklif: GG.AA.YYYY, talep X — N gün önce" (farklı setler, ilk 3 + kalan sayısı) ve
    ek sipariş olasılığı (önceki talepten aynı tedarikçiye sipariş no'larıyla)."""
    ok = [k["onceki"] for k in ks if k.get("onceki")]
    if not ok:
        return []
    metin = sorted({o["not"] for o in ok})
    notlar = metin[:ONCEKI_NOT_EN_COK] + ([f"{len(metin) - ONCEKI_NOT_EN_COK} önceki teklif seti daha"]
                                          if len(metin) > ONCEKI_NOT_EN_COK else [])
    ek = [o for o in ok if o["ek_siparis"]]
    if ek:
        nolar = sorted({n for o in ek for n in o["onceki_siparis"]})
        notlar.append(f"{T.EK_SIPARIS_ADI}: {len(ek)} kalem — önceki talepten aynı tedarikçiye sipariş "
                      + ", ".join(nolar[:ONCEKI_NOT_EN_COK]) + (" …" if len(nolar) > ONCEKI_NOT_EN_COK else ""))
    return notlar


def _teklif_notlari(ks, diger) -> list:
    """Satırın teklif notları (Tur 42 KAPI). Kazanan teklif vermemişse söylenir (tüm teklifler diğer sayıldı). Diğer
    teklif hesabı yoksa: kazanan adı bir teklif verenle benziyorsa adla not (hesaplanmadı); seçilen belirsiz / bulunamadı
    ise o neden; "kıyaslanabilir teklif yok" YALNIZ hiçbir kalem hesaptan alıkonmadıysa (gerçekten başka teklif yok)."""
    notlar = _onceki_notlari(ks)
    disi = sum(1 for k in ks if k.get("bag") == "evrak_disi")     # Tur 45-E: teklif analizi kapsamı dışındaki evrak tipi
    if disi:
        notlar.append(f"kapsam dışı evrak tipi: {disi} kalem")
        if disi == len(ks):          # hiç kıyaslanacak kalem yok — "kıyaslanabilir teklif yok" denmez
            return notlar
    notlar += [KAZANAN_TEKLIF_VERMEMIS] if any(k.get("secilen_eslesme") == "teklif_vermemis" for k in ks) else []
    notlar += sorted({PARMAK_IZI.format(k.get("secilen_parmak_tedarikci") or "adı yok", GUVEN_ADI[k["secilen_guven"]])
                      for k in ks if k.get("secilen_eslesme") == "parmak_izi" and k.get("secilen_guven") in GUVEN_ADI})
    if diger:
        return notlar + _durum_notu(ks)
    benzer = sorted({k["secilen_benzer_ad"] for k in ks if k.get("secilen_benzer_ad")})
    if benzer:
        notlar.append(BENZER_AD.format(", ".join(benzer)))
    alikonan = [k for k in ks if k.get("secilen_eslesme") in ("belirsiz", "yok", "ad_benzer")]
    notlar += [T.SECILEN_ESLESME[e] for e in ("belirsiz", "yok") if any(k["secilen_eslesme"] == e for k in alikonan)]
    # Tur 79-A: çok teklifli önceki set bulunduysa "teklif yok" izlenimi verilmez; kıyas boşluğu Diğer sütununda görünür
    if not alikonan and not any((k.get("onceki_durum") or {}).get("teklif", 0) >= 2 for k in ks):
        notlar.append(DIGER_YOK)
    return notlar + _durum_notu(ks)
