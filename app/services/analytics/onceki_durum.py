"""
Önceki teklif DURUMU (Tur 79-A, karar 2026-11-04): dönem özetinde kıyası olmayan kalemin Not sütunu.

Peş peşe alımda teklif sürecine çıkılmaz, önceki sipariş onayı referans gösterilip aynı fiyattan sipariş açılır; kalemin
"Diğer"i boş kalır ve rapor teklif hiç yokmuş gibi görünür. `onceki_teklif_durumu` YALNIZ bilgi cümlesi üretir: tasarruf
yoluna (tasarruf._tasarruf_hesapla, TeklifBaglayici) girmez, onu çağırmaz, sonucu tasarruf ölçülerine GİRMEZ.

PEŞ PEŞE ALIM İSTİSNASI (Tur 81, karar 2026-11-05; Tur 79-A kuralını yalnız bu sınıf için kaldırır): aynı tedarikçiden aynı
fiyata tekrar alımda fiyat, önceki alımın rekabetinin sonucudur. Normal akışı kıyas üretmeyen kalemde
tasarruf.TeklifBaglayici.pes_pese (TEK karar: tasarruf hesabı, teklif sınıfı, kalem/sipariş içgörüsü, ürün teklif geçmişi)
`pes_pese_seti` ile seti alır, TEK hesap yolundan geçirir (aday_degerlendir, kazanan, diğer teklif): Bizim/Diğer/Tasarruf dolar,
toplama girer. Bu modül yalnız seti seçer ve cümleyi kurar. Talep bağı SAYILMAZ, ayrı sayılır (basis.pes_pese). Fiyatı farklı
"önceki teklif" kalemi, başka firmanın seti ve `pes_pese_seti` şartını tutmayan set yalnız Not kalır.

SINIF (öncelik sırası, ilk tutan yazılır; ölçüm: kıyassız kalemin çoğunun "önceki" dediği teklif kendi talebiydi):
1) pes_pese: kalemin siparişinden ÖNCE, pencere içinde aynı ürün + firma + tedarikçi, aynı birim ve para birimi, fiyat
   ±%0,5 iptal dışı başka sipariş kalemi. Kapsam dışı evrak da referans sayılır. Varsa önceki teklif eki alır.
2) onceki_teklif: kalemin KENDİ talebinden farklı bir sette teklif. 3) tek_teklif: yalnız kendi talebinde tek tedarikçi;
"önceki" denmez. 4) kiyassiz: kendi talebinde çok teklif var, kıyas çıkmamış; birim/para birimi uymuyorsa bu söylenir,
uyuyorsa neden uydurulmaz (satırın diğer notları söyler). 5) yok. `bulundu` yalnız önceki teklif yazıldıysa doğrudur.

ARAMA: kalemin dönem tarihinden geriye `pencere` gün (Ayarlar: analiz_tasarruf_pencere_gun; iki uç dahil, mevcut önceki
teklif kuralıyla aynı). Önce aynı firma (ürün eşleşmesi tasarruftaki kuralla: kimlik, yoksa tek adaylı ürün anahtarı;
belirsiz anahtar bağlanmaz), o firmada önceki set yoksa yetkili diğer firmalar (yalnız dolu ürün koduyla). Tedarikçi
süzgeci yok. Set = aynı talep; talep no yoksa aynı RFQ, o da yoksa aynı gün. En yeni set tek tedarikçiliyse daha eski çok
tedarikçili set tercih edilir, en yeni tarih yine yazılır. Kendi talebinin teklifi talep bağıyla bulunur, pencereye
bakılmaz: siparişten sonra tarihli olsa da "teklif yok" denmez.

FİYAT: sipariş birim fiyatı ile setin seçilen fiyatı. Seçilen = setin talebinden sipariş verilen tedarikçinin teklifi, o
yoksa bu siparişin tedarikçisinin teklifi. Aynı birim şart, ±%0,5 "aynı". Tur 91-B: başka para birimli teklif TL karşılığı
üzerinden kıyaslanır (M.teklif_cevir: TEK kur kuralı; kur ve kaynağı Not'ta); kur yoksa Not "kur yok (…)" der. Birim
uymuyorsa Not yalnız birimi söyler (para birimi bahane edilmez).

YETKİ: `quotes` ve `order_items`/`purchase_orders` gölge görünümleri (firma/sütun/tesis) okunur, yetkisiz firma satırı
aday olamaz; metne tedarikçi adı girmez. Teklif verisi görünmüyorsa (tablo boş, fiyat ya da tarih sütunu gizli) dizin
None: durum yazılmaz, "yok" denmez.
"""
from collections import defaultdict
from datetime import date, timedelta
from typing import Optional

from app.filters import po_filter
from app.services.analytics import metrikler as M
from app.services.analytics import tasarruf as T

AYNI_ESIK_PCT = 0.5
KIYASSIZ = "fiyat kıyaslanmadı"
PES_PESE = "Peş peşe alım · önceki sipariş {}, aynı fiyat"
PES_PESE_HESAP = PES_PESE + " · {} teklif setiyle hesaplandı ({} teklif)"
TEK_TEKLIF = "Tek teklif alınmış · {} · kıyas yok"
BIRIM_FARKLI = "Teklif var, birim farklı ({}), kıyaslanmadı"          # Tur 91-B: birim ile kur yok ayrı cümle
KUR_YOK = "Teklif var, {}, kıyaslanmadı"
KIYAS_CIKMADI = "Teklif var, kıyaslanmadı"
YOK = "Teklif yok · {} günde önceki teklif de yok"
KURAL = ("Önceki teklif durumu: kıyası olmayan kalemde önce siparişten geriye {} gün içinde aynı tedarikçiden aynı "
         "fiyatlı önceki sipariş, sonra kalemin kendi talebi dışındaki en son teklif seti (önce aynı firma, yoksa yetkili "
         "diğer firmalar; ürün koduyla), sonra kendi talebinin teklifi. Bilgi amaçlıdır, tasarruf hesabına girmez; "
         "yalnız kalemin tedarikçisinin de teklif verdiği ve başka tedarikçinin kıyaslanabilir teklifi kalan önceki "
         "sipariş setiyle hesaplanan peş peşe alım tasarrufa girer.")


def _urun_k(code, pid):
    return T.anahtar(code) or ("kimlik", pid)


def teklif_dizini(quotes, siparis_urunleri, talep_siparisleri, siparis_kalemleri=(), kurlar=None) -> Optional[dict]:
    """Satırlardan arama dizini (saf). `quotes`: id, company_id, product_id, code, qkey, internal_req_key, rfq_no,
    supplier_id, supplier_vkn, price, unit, currency, quote_date · `siparis_urunleri`: (firma, ürün kimliği, ürün kodu) ·
    `talep_siparisleri`: (firma, talep anahtarı, ürün kimliği, ürün kodu, tedarikçi, VKN) · `siparis_kalemleri`: item_id,
    order_id, company_id, product_id, supplier_id, supplier_vkn, talep, iptal_disi, donem_tarihi, unit, unit_price,
    currency (normalleşmiş) · `kurlar`: M.teklif_kurlari (Tur 91-B; None = çevrim yok). Tarihli teklif yoksa None."""
    gorunen = [q for q in quotes if T._tarih(q["quote_date"])]
    if not gorunen:
        return None
    kod_haritasi, siparis = defaultdict(set), set()
    for cid, pid, code in siparis_urunleri:
        siparis.add((cid, pid))
        k = T.anahtar(code)
        if k:
            kod_haritasi[(cid, k)].add(pid)
    firma, kod, belirsiz = defaultdict(list), defaultdict(list), set()
    for q in gorunen:
        k = T.anahtar(q["code"])
        if k:
            kod[k].append(q)
        if (q["company_id"], q["product_id"]) in siparis:
            firma[(q["company_id"], q["product_id"])].append(q)
            continue
        qk = T.anahtar(q["qkey"])
        adaylar = kod_haritasi.get((q["company_id"], qk), set()) if qk else set()
        if len(adaylar) == 1:
            firma[(q["company_id"], next(iter(adaylar)))].append(q)
        elif len(adaylar) > 1:
            belirsiz.add((q["company_id"], qk))
    kazanan = defaultdict(set)
    for cid, talep, pid, code, sid, vkn in talep_siparisleri:
        if talep:
            kazanan[(cid, talep, _urun_k(code, pid))].add((sid, T._vkn_anahtari(vkn)))
    kalem_talep, kalem_kim, gecmis = {}, {}, defaultdict(list)
    for o in siparis_kalemleri:
        kalem_talep[o["item_id"]] = o["talep"]
        kalem_kim[o["item_id"]] = (o.get("supplier_name"), o["supplier_vkn"])
        t = T._tarih(o["donem_tarihi"])
        if t and o["iptal_disi"] and o["unit_price"] and o["unit_price"] > 0:
            gecmis[(o["company_id"], o["product_id"])].append({**o, "tarih": t, "vkn": T._vkn_anahtari(o["supplier_vkn"])})
    for satirlar in gecmis.values():
        satirlar.sort(key=lambda o: (o["tarih"], o["item_id"]), reverse=True)
    return {"firma": firma, "kod": kod, "belirsiz": belirsiz, "kazanan": kazanan, "kalem_talep": kalem_talep,
            "kalem_kim": kalem_kim, "gecmis": gecmis, "kurlar": kurlar}


def durum_dizini(conn) -> Optional[dict]:
    """Dizini gölge görünümlerden yükler (firma/sütun/tesis yetkisi uygulanmış satırlar). Alan süzgeci önceki alıma
    uygulanmaz: önceki teklif ekranın süzgecinde olmayabilir. Tur 81: tasarruf hesabı ve dönem özeti aynı istekte okur;
    bayt tavanlı büyük nesne önbelleğinde tek kurulur (anahtar: veri sürümü + yetki + bu süzgeç), salt okunur paylaşılır.
    Tavanı tek başına aşan dizin saklanmaz; çağıran yeniden kurar. "Dizin yok" da saklanır ({}), sorgu tekrar açılmaz."""
    from app.services.analytics import icgoru as I      # icgoru tasarruf'u içe aktarır: döngü olmasın diye burada
    qf, qp = po_filter(None, None, alias="q", alanlar=())
    ff, fp = po_filter(None, None, alanlar=())
    anahtar = I.buyuk_anahtar("onceki_durum_dizini", (qf, tuple(qp), ff, tuple(fp)))
    dizin = I.buyuk_al(anahtar)
    if dizin is None:
        dizin = _dizin_kur(conn, qf, qp, ff, fp) or {}
        I.buyuk_koy(anahtar, dizin)
    return dizin or None


def _dizin_kur(conn, qf, qp, ff, fp) -> Optional[dict]:
    quotes = [dict(r) for r in conn.execute(f"""
        SELECT q.id, q.company_id, q.product_id, q.internal_req_key, q.internal_req_no, q.rfq_no, q.supplier_id,
               s.name AS supplier_name, s.vkn AS supplier_vkn, q.price, q.unit, q.currency, q.exchange_rate, q.quote_date,
               q.yukleme_tipi, q.odeme_kosulu, q.teslim_gunu, q.gecerlilik_tarihi, NULLIF(TRIM(qp.code), '') AS code,
               COALESCE(NULLIF(TRIM(qp.code), ''), qp.name) AS qkey
        FROM quotes q
        LEFT JOIN products qp ON qp.id = q.product_id
        LEFT JOIN suppliers s ON s.id = q.supplier_id
        WHERE q.company_id IS NOT NULL AND q.price > 0 {qf}""", qp)]
    if not quotes:
        return None
    urunler, talepler, kalemler = set(), set(), []
    for r in conn.execute(f"""
        SELECT po.company_id AS cid, oi.product_id AS pid, p.code AS code, po.supplier_id AS sid, s.vkn AS vkn,
               s.name AS sname, {T.teklif_talep_anahtar_sql()} AS talep, {M.IPTAL_DISI} AS iptal_disi, oi.id AS item_id,
               oi.order_id AS order_id, po.donem_tarihi AS donem_tarihi, oi.unit AS unit, oi.unit_price AS unit_price,
               {M.para_birimi_sql()} AS currency, {M.spend_sql("1.0")} AS kur
        FROM order_items oi
        JOIN purchase_orders po ON po.id = oi.order_id
        JOIN products p ON p.id = oi.product_id
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        WHERE 1=1 {ff}""", list(fp)):
        urunler.add((r["cid"], r["pid"], r["code"]))
        if r["iptal_disi"] and r["sid"] is not None and r["talep"]:
            talepler.add((r["cid"], r["talep"], r["pid"], r["code"], r["sid"], r["vkn"]))
        kalemler.append({"item_id": r["item_id"], "order_id": r["order_id"], "company_id": r["cid"], "product_id": r["pid"],
                         "supplier_id": r["sid"], "supplier_vkn": r["vkn"], "supplier_name": r["sname"], "talep": r["talep"],
                         "iptal_disi": r["iptal_disi"], "donem_tarihi": r["donem_tarihi"], "unit": r["unit"],
                         "unit_price": r["unit_price"], "currency": r["currency"], "kur": r["kur"]})
    return teklif_dizini(quotes, urunler, talepler, kalemler, M.teklif_kurlari(conn))


def _tedarikci_sayisi(qs) -> int:
    """Aynı VKN tek tedarikçidir: VKN varsa VKN ile, yoksa kimlikle sayılır; tedarikçisiz satır tedarikçi değildir, sayılmaz."""
    return len({a for a in map(T.tedarikci_anahtari, qs) if a})


def _setler(qs, bas, son) -> list:
    """Penceredeki teklifler aynı talep (yoksa RFQ, o da yoksa gün) kümesine → yeniden eskiye set listesi."""
    kume = defaultdict(list)
    for q in qs:
        t = T._tarih(q["quote_date"])
        if not (t and bas <= t <= son):
            continue
        rfq = (q.get("rfq_no") or "").strip()
        k = (("talep", q["internal_req_key"]) if q["internal_req_key"] else ("rfq", rfq) if rfq else ("gun", t))
        kume[(q["company_id"],) + k].append(q)
    setler = []
    for grup in kume.values():
        setler.append({"teklifler": grup, "tarih": max(T._tarih(q["quote_date"]) for q in grup),
                       "son_id": max(q["id"] for q in grup), "teklif": _tedarikci_sayisi(grup)})
    return sorted(setler, key=lambda s: (s["tarih"], s["son_id"]), reverse=True)


def _sec(setler) -> tuple:
    """(kullanılacak set, en yeni tarih) — en yeni set tek tedarikçiliyse daha eski çok tedarikçili set; yoksa kendisi."""
    if setler[0]["teklif"] >= 2:
        return setler[0], None
    cok = next((s for s in setler[1:] if s["teklif"] >= 2), None)
    return (cok, setler[0]["tarih"]) if cok else (setler[0], None)


def _seciliyi_bul(kalem, s, kazanan) -> list:
    """Setin seçilen teklifleri: talebinden sipariş verilen tedarikçi (bu siparişin tedarikçisi onların arasındaysa o),
    o yoksa bu siparişin tedarikçisi. Bulunamazsa []."""
    def uyan(sid, vkn):
        return [q for q in s["teklifler"] if (sid is not None and q["supplier_id"] == sid)
                or (vkn and T._vkn_anahtari(q["supplier_vkn"]) == vkn)]
    ilk = s["teklifler"][0]
    talep = ilk["internal_req_key"]
    kaz_kimlik = kazanan.get((ilk["company_id"], talep, _urun_k(ilk["code"], ilk["product_id"])), ()) if talep else ()
    kaz = {q["id"]: q for sid, vkn in kaz_kimlik for q in uyan(sid, vkn)}
    kendi = uyan(kalem.get("supplier_id"), T._vkn_anahtari(kalem.get("supplier_vkn")))
    ortak = [q for q in kendi if q["id"] in kaz]
    return ortak or list(kaz.values()) or kendi


def _cevir(kalem, qs, kurlar):
    """Tur 91-B: teklifler kalemin para birimine TL karşılığıyla (M.teklifleri_cevir — TEK kur kuralı)."""
    return M.teklifleri_cevir(qs, kalem.get("currency"), kalem.get("kur"), kurlar, kalem.get("donem_tarihi"))


def _pb_uyar(kalem, q, kurlar) -> bool:
    """Teklif kalemle aynı para biriminde ya da TL karşılığıyla çevrilebiliyor."""
    d = M.teklif_cevir(q, kalem.get("currency"), kalem.get("kur"), kurlar, kalem.get("donem_tarihi"))[1]
    return d in ("ayni", "cevrildi")


def _birim_farki(ub, qs, esleme) -> str:
    """'teklif KG, sipariş ADET' — birim farkının kendisi (Not dürüst neden yazar)."""
    tb = sorted({M.birim(q.get("unit"), esleme) or "boş" for q in qs})
    return f"teklif {', '.join(tb)}, sipariş {ub}"


def _kur_yok_nedeni(qs) -> str:
    return M.teklif_kur_yok_metni(", ".join(sorted({M.para_birimi(q.get("currency")) for q in qs})))


def _fiyat_metni(kalem, s, kazanan, esleme, kurlar=None) -> str:
    secili = _seciliyi_bul(kalem, s, kazanan)
    bakilan = secili or s["teklifler"]
    ub = M.birim(kalem.get("unit"), esleme)
    if not ub:
        return f"sipariş birimi yok, {KIYASSIZ}"
    birimi_uyan = [q for q in bakilan if M.teklif_birimi_uyar(ub, q["unit"], esleme)]
    if not birimi_uyan:
        return f"birim farklı ({_birim_farki(ub, bakilan, esleme)}), {KIYASSIZ}"
    uyan, kur_yok = _cevir(kalem, birimi_uyan, kurlar)
    if not uyan:
        return f"{_kur_yok_nedeni(kur_yok or birimi_uyan)}, {KIYASSIZ}"
    if not secili:
        return f"seçilen teklif bulunamadı, {KIYASSIZ}"
    up = kalem.get("unit_price")
    if not (up and up > 0):
        return f"sipariş fiyatı yok, {KIYASSIZ}"
    q = min(uyan, key=lambda x: (abs(x["price"] - up), -x["id"]))
    if T._olcek_suphesi(up, q["price"]):
        return f"fiyat ölçeği şüpheli, {KIYASSIZ}"
    fark = round((up - q["price"]) / q["price"] * 100, 6)
    kur = f" (TL karşılığıyla; {M.teklif_kur_metni(q)})" if q.get("ham_pb") else ""
    if abs(fark) <= AYNI_ESIK_PCT:
        return "sipariş fiyatı aynı" + kur
    return f"sipariş %{M.tr_sayi(abs(fark), 1)} {'yüksek' if fark > 0 else 'düşük'}" + kur


def _tr_tarih(t) -> str:
    return t.strftime("%d.%m.%Y")


def _pes_pese_alimlari(kalem, bas, son, gecmis, esleme):
    """Bu siparişten önceki (aynı gün önce sayılmaz), penceredeki aynı tedarikçi + birim + para birimi + fiyat kalemleri, en
    yeniden eskiye. Fiyat şartı her alım için KALEMLE ±%0,5 (zincir geçişli değil). Birim, para birimi ya da fiyat
    bilinmiyorsa aranmaz: "aynı fiyat" denemez."""
    up, ub, pb = kalem.get("unit_price"), M.birim(kalem.get("unit"), esleme), kalem.get("currency")
    if not (up and up > 0 and ub and pb):
        return
    sid, vkn = kalem.get("supplier_id"), T._vkn_anahtari(kalem.get("supplier_vkn"))
    for o in gecmis.get((kalem.get("company_id"), kalem["product_id"]), ()):      # geçmiş tarih azalan (teklif_dizini)
        if o["tarih"] < bas:
            break
        if (o["tarih"] < son and ((sid is not None and o["supplier_id"] == sid) or (vkn and o["vkn"] == vkn))
                and o["currency"] == pb and M.birim(o["unit"], esleme) == ub
                and abs(round((up - o["unit_price"]) / o["unit_price"] * 100, 6)) <= AYNI_ESIK_PCT):
            yield o


def _pes_pese(kalem, bas, son, gecmis, esleme) -> Optional[dict]:
    """Penceredeki en yeni peş peşe alım (Not'un bilgi cümlesi)."""
    return next(_pes_pese_alimlari(kalem, bas, son, gecmis, esleme), None)


def _kiyaslanan_set(kalem, s, esleme, kurlar=None) -> Optional[dict]:
    """Set şartı, TEK aday süzgecinden (birim, para birimi, 10×) SONRA: kalemin tedarikçisi (kimlik ya da VKN) sette kalmış
    VE en az bir BAŞKA tedarikçinin teklifi kalmış olmalı; değilse None. Yani kazanan bu yolda hep kimlik/VKN'dir: ad
    benzerliği ve "teklif vermemiş" kolları hesap üretmez. Aynı VKN'nin ikinci kaydı "diğer" sayılmasın diye setten çıkar."""
    neden, gecerli, _ = T.aday_degerlendir(kalem.get("currency"), M.birim(kalem.get("unit"), esleme), kalem.get("unit_price"),
                                           kalem.get("quantity"), s["teklifler"], esleme, kalem.get("kur"), kurlar,
                                           kalem.get("donem_tarihi"))
    if neden is not None:
        return None
    sid, vkn = kalem.get("supplier_id"), T._vkn_anahtari(kalem.get("supplier_vkn"))

    def kendi_mi(q):
        return (sid is not None and q["supplier_id"] == sid) or bool(vkn and T._vkn_anahtari(q["supplier_vkn"]) == vkn)
    kendi = [q for q in gecerli if kendi_mi(q)]
    if not kendi or not any(q["supplier_id"] is not None and not kendi_mi(q) for q in gecerli):
        return None
    ana = sid if any(q["supplier_id"] == sid for q in kendi) else kendi[0]["supplier_id"]
    return {**s, "teklifler": [q for q in s["teklifler"] if not kendi_mi(q) or q["supplier_id"] == ana]}


def pes_pese_seti(kalem: dict, dizin: Optional[dict], pencere, esleme=None) -> Optional[dict]:
    """Saf (Tur 81): peş peşe alımın tasarrufa referans seti → {"set", "siparis_tarihi", "kaynak"} ya da None. Yalnız kalemle
    aynı firma, birim ve para birimindeki teklifler bakılır. Kalemin kendi talebinde dizine göre (ekran süzgeci yok) çok
    tedarikçili set varsa None: kıyası olan kalem peş peşe sayılmaz, süzgeç o seti gizlese de. Penceredeki aynı fiyatlı alımlar
    en yeniden eskiye gezilir, geçerli set üreten İLK alım kullanılır (zincir kopmaz; tarih ve kaynak o alımınki). Bir alımın
    seti: kendi talep seti ('talep'; setin tarihi [kalem tarihi − pencere, kalem tarihi] içinde olmalı); o talepte uyan teklif
    yoksa, kalemin kendi talebi dışında, [kalem tarihi − pencere, o sipariş tarihi] aralığındaki en yeni uygun set ('pencere').
    Uygunluk `_kiyaslanan_set`. Talep seti uymayan alımda pencereye düşülmez, bir eski alıma geçilir. Belirsiz ürün anahtarında
    bağlanmaz. Kalem alanları ayrıca: quantity. Hesap çağıranda (tasarruf.TeklifBaglayici.pes_pese: TEK karar)."""
    return _pes_pese_ara(kalem, dizin, pencere, esleme)[0]


# Tur 90-C: peş peşe Notu tabloyla çelişmesin — set bulunamadıysa NEDENİ (aynı arama yolundan, `_pes_pese_ara`)
PES_KIYASSIZ = "kıyaslanmadı: {}"
PN_BELIRSIZ = "ürün kodu birden çok ürüne bağlı"
PN_KENDI_TALEP = "kendi talebinde teklif seti var, o set kıyaslanamadı"
PN_PENCERE = "önceki alımın teklif seti pencere dışında"
PN_SET_YOK = "aynı firmada pencere içinde kıyaslanacak teklif seti yok"
PN_BIRIM_YOK = "sipariş birimi yok"
PN_FIYAT_YOK = "sipariş fiyatı ya da miktarı yok"
PN_KENDI_YOK = "tedarikçinin bu sette teklifi yok"
PN_RAKIP_YOK = "sette başka tedarikçinin teklifi yok"
PN_KENDI_UYMAZ = "tedarikçinin teklifi farklı birimde ya da kuru yok"
PN_RAKIP_PB = "rakip teklifler başka para biriminde, kur yok"      # Tur 91-B: çevrilebilen rakip kıyaslanır
PN_RAKIP_BIRIM = "rakip teklifler farklı birimde"
PN_OLCEK = "fiyat ölçeği şüpheli (10 kat)"
PN_KIYAS = "rakip teklifle kıyas çıkmadı"


def _set_nedeni(kalem, teklifler, esleme, kurlar=None) -> Optional[str]:
    """Setin (tüm birim/para birimleriyle) `_kiyaslanan_set` şartını neden tutmadığı; tutuyorsa None."""
    ub, pb, up, qty = M.birim(kalem.get("unit"), esleme), kalem.get("currency"), kalem.get("unit_price"), kalem.get("quantity")
    if not ub:
        return PN_BIRIM_YOK
    if not (up and up > 0 and qty and qty > 0):
        return PN_FIYAT_YOK
    sid, vkn = kalem.get("supplier_id"), T._vkn_anahtari(kalem.get("supplier_vkn"))

    def kendi_mi(q):
        return (sid is not None and q["supplier_id"] == sid) or bool(vkn and T._vkn_anahtari(q["supplier_vkn"]) == vkn)

    def uyar(q):
        return _pb_uyar(kalem, q, kurlar) and M.teklif_birimi_uyar(ub, q["unit"], esleme)
    kendi = [q for q in teklifler if kendi_mi(q)]
    rakip = [q for q in teklifler if q["supplier_id"] is not None and not kendi_mi(q)]
    if not kendi:
        return PN_KENDI_YOK
    if not rakip:
        return PN_RAKIP_YOK
    if not any(uyar(q) for q in kendi):
        return PN_KENDI_UYMAZ
    rakip_pb = [q for q in rakip if _pb_uyar(kalem, q, kurlar)]
    if not rakip_pb:
        return PN_RAKIP_PB
    if not any(M.teklif_birimi_uyar(ub, q["unit"], esleme) for q in rakip_pb):
        return PN_RAKIP_BIRIM
    if _kiyaslanan_set(kalem, {"teklifler": [q for q in teklifler if uyar(q)]}, esleme, kurlar) is None:
        return PN_OLCEK
    return None


def _pes_pese_ara(kalem: dict, dizin: Optional[dict], pencere, esleme=None) -> tuple:
    """`pes_pese_seti`in TEK arama yolu → (referans ya da None, neden ya da None). Neden yalnız referans bulunamadıysa ve
    aranabildiyse yazılır: en yeni peş peşe alımın setinin şartı neden tutmadığı (Not'un "kıyaslanmadı: …" eki)."""
    son = T._tarih(kalem.get("donem_tarihi"))
    if not dizin or not son or kalem.get("product_id") is None or pencere is None:
        return None, None
    cid, kk = kalem.get("company_id"), T.anahtar(kalem.get("product_code"))
    if kk and (cid, kk) in dizin["belirsiz"]:
        return None, PN_BELIRSIZ
    bas = son - timedelta(days=int(pencere))
    tum = dizin["firma"].get((cid, kalem["product_id"]), ())
    kendi_talep = dizin["kalem_talep"].get(kalem.get("item_id"))
    if kendi_talep and _tedarikci_sayisi([q for q in tum if q["internal_req_key"] == kendi_talep]) >= 2:
        return None, PN_KENDI_TALEP
    ub, kurlar = M.birim(kalem.get("unit"), esleme), dizin.get("kurlar")
    uyan = [q for q in tum if _pb_uyar(kalem, q, kurlar) and M.teklif_birimi_uyar(ub, q["unit"], esleme)]
    uyan_id, ilk_neden = {id(q) for q in uyan}, None
    for pes in _pes_pese_alimlari(kalem, bas, son, dizin["gecmis"], esleme):
        talep_seti = [q for q in uyan if pes["talep"] and q["internal_req_key"] == pes["talep"]]
        if talep_seti:
            s, kaynak = _setler(talep_seti, date.min, date.max)[0], "talep"
            if bas <= s["tarih"] <= son:
                s = _kiyaslanan_set(kalem, s, esleme, kurlar)
                neden = None if s else _set_nedeni(kalem, [q for q in tum if q["internal_req_key"] == pes["talep"]], esleme,
                                                   kurlar)
            else:
                s, neden = None, PN_PENCERE
        else:
            disari = [q for q in tum if not (kendi_talep and q["internal_req_key"] == kendi_talep)]
            adaylar = _setler([q for q in disari if id(q) in uyan_id], bas, pes["tarih"])
            s, kaynak = next(filter(None, (_kiyaslanan_set(kalem, x, esleme, kurlar) for x in adaylar)), None), "pencere"
            hepsi = _setler(disari, bas, pes["tarih"])
            neden = None if s else (_set_nedeni(kalem, hepsi[0]["teklifler"], esleme, kurlar) if hepsi else PN_SET_YOK)
        if s:
            return {"set": s, "siparis_tarihi": pes["tarih"].isoformat(), "kaynak": kaynak}, None
        ilk_neden = ilk_neden or neden or PN_KIYAS
    return None, ilk_neden


def pes_pese_nedeni(kalem: dict, dizin: Optional[dict], pencere, esleme=None) -> str:
    """Notu peş peşe diyen ama tasarruf hesabına GİRMEYEN kalemin nedeni (Tur 90-C: Not ile tablo çelişmez). Referans seti
    bulunuyorsa hesap kıyas aşamasında düşmüştür (rakip teklifle kıyas çıkmadı). Tedarikçi VKN'si kalemde yoksa dizinden."""
    tam = {**kalem, "supplier_vkn": kalem.get("supplier_vkn") or dizin["kalem_kim"].get(kalem.get("item_id"), (None, None))[1]}
    _, neden = _pes_pese_ara(tam, dizin, pencere, esleme)
    return PES_KIYASSIZ.format(neden or PN_KIYAS)


def pes_pese_metni(kayit: dict) -> str:
    """Hesaplanan peş peşe alımın Not cümlesi (tasarruf kaleminin `pes_pese` kaydından); tedarikçi adı girmez."""
    return PES_PESE_HESAP.format(_tr_tarih(date.fromisoformat(kayit["siparis_tarihi"])),
                                 _tr_tarih(date.fromisoformat(kayit["set_tarihi"])), kayit["teklif"])


def _kendi_metni(kalem, s, esleme, kurlar=None) -> str:
    """Kendi talebinde çok teklif var, kıyas çıkmamış: birim yalnız gerçekten uymuyorsa, kur yalnız gerçekten yoksa söylenir
    (Tur 91-B: başka para birimi tek başına neden DEĞİL — TL karşılığıyla kıyaslanır; iki ayrı cümle)."""
    ub, pb = M.birim(kalem.get("unit"), esleme), kalem.get("currency")
    if not (ub and pb):
        return KIYAS_CIKMADI
    birimsiz = [q for q in s["teklifler"] if not M.teklif_birimi_uyar(ub, q["unit"], esleme)]
    if birimsiz:
        return BIRIM_FARKLI.format(_birim_farki(ub, birimsiz, esleme))
    kursuz = [q for q in s["teklifler"] if not _pb_uyar(kalem, q, kurlar)]
    return KUR_YOK.format(_kur_yok_nedeni(kursuz)) if kursuz else KIYAS_CIKMADI


def _sonuc(sinif, metin, teklif=0, bulundu=False) -> dict:
    return {"bulundu": bulundu, "metin": metin, "teklif": teklif, "sinif": sinif}


def onceki_teklif_durumu(kalem: dict, dizin: Optional[dict], pencere, esleme=None) -> Optional[dict]:
    """Saf: kalem + dizin → {"bulundu", "metin", "teklif", "sinif"} ya da None (dizin yok, ürün/tarih yok, ürün anahtarı
    belirsiz; belirsizde kimlikle bulunan peş peşe alım yine yazılır). Kalem alanları: item_id, company_id, product_id,
    product_code, donem_tarihi, unit, currency (normalleşmiş), unit_price, supplier_id, supplier_vkn."""
    son = T._tarih(kalem.get("donem_tarihi"))
    if not dizin or not son or kalem.get("product_id") is None or pencere is None:
        return None
    cid, kk = kalem.get("company_id"), T.anahtar(kalem.get("product_code"))
    bas = son - timedelta(days=int(pencere))
    pes = _pes_pese(kalem, bas, son, dizin["gecmis"], esleme)
    # Tur 90-C: bu yola gelen peş peşe kalem tasarrufa GİRMEMİŞTİR (girseydi kıyası olurdu) — Not nedenini söyler
    pes_metin = PES_PESE.format(_tr_tarih(pes["tarih"])) if pes else None
    pes_ek = pes_pese_nedeni(kalem, dizin, pencere, esleme) if pes else None
    if kk and (cid, kk) in dizin["belirsiz"]:
        return _sonuc("pes_pese", f"{pes_metin} · {pes_ek}") if pes else None
    talep = dizin["kalem_talep"].get(kalem.get("item_id"))
    firma_q = dizin["firma"].get((cid, kalem["product_id"]), [])
    kendi = _setler([q for q in firma_q if talep and q["internal_req_key"] == talep], date.min, date.max)
    kendi = kendi[0] if kendi else None
    setler = _setler([q for q in firma_q if not (talep and q["internal_req_key"] == talep)], bas, son)
    baska = False
    if not setler and kk:
        setler = _setler([q for q in dizin["kod"].get(kk, []) if q["company_id"] != cid], bas, son)
        baska = bool(setler)
    if setler:
        s, en_yeni = _sec(setler)
        if pes:
            ek = f"önceki teklif {_tr_tarih(s['tarih'])}, {s['teklif']} teklif" + (", başka firmada" if baska else "")
            return _sonuc("pes_pese", f"{pes_metin} · {ek} · {pes_ek}", s["teklif"], True)
        if kendi and kendi["teklif"] == 1 and s["tarih"] < kendi["tarih"] <= son:
            en_yeni = max(en_yeni or kendi["tarih"], kendi["tarih"])
        parca = [f"Önceki teklif {_tr_tarih(s['tarih'])}", f"{s['teklif']} teklif"]
        if baska:
            parca.append("başka firmada")
        parca.append(_fiyat_metni(kalem, s, dizin["kazanan"], esleme, dizin.get("kurlar")))
        if en_yeni:
            parca.append(f"en yeni {_tr_tarih(en_yeni)} tek teklif")
        return _sonuc("onceki_teklif", " · ".join(parca), s["teklif"], True)
    if pes:
        return _sonuc("pes_pese", f"{pes_metin} · {pes_ek}")
    if not kendi:
        return _sonuc("yok", YOK.format(int(pencere)))
    if kendi["teklif"] == 1:
        return _sonuc("tek_teklif", TEK_TEKLIF.format(_tr_tarih(kendi["tarih"])), 1)
    return _sonuc("kiyassiz", _kendi_metni(kalem, kendi, esleme, dizin.get("kurlar")), kendi["teklif"])
