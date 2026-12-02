"""Tur 30-B (Mesaj 20) — sipariş çekmecesi › Teklifler › "Karşılaştırmayı göster": kalem × tedarikçi matrisi.

Kurallar (tek yer; arayüz YENİDEN HESAPLAMAZ, yalnız bu çıktıyı çizer):
- Teklif kümesi sipariş çekmecesi Teklifler sekmesiyle AYNI (tek yardımcı `siparis_teklif_kumesi`): kalemin dahili
  talep no'su (internal_req_key) BİRİNCİL; talep bağı hiç yoksa teklif no (rfq_key) yalnız doğrulanırsa (aynı tedarikçi
  + kalem ürünü — `_siparis_teklifleri`); siparişin firmasıyla sınırlı. Kalem ↔ teklif bağı ÜRÜN kimliğidir (aynı ürünün birden çok teklifi varsa aynı
  tedarikçi sütununda en yeni tarihli — eşitlikte en büyük kimlik — kullanılır; kaç teklif olduğu `adet`te).
- Sütun = tedarikçi + para birimi (aynı tedarikçinin iki para birimindeki teklifi iki sütundur).
- TL karşılığı = birim fiyat × teklif para biriminin TL kuru — TEK tanım metrikler.teklif_tl_kuru (Tur 91-D, kıyas tarihi
  SİPARİŞ TARİHİ): sipariş günü kuru → teklifin kendi kuru (K1 denetiminden geçerse) → kur yok; TL teklifte kur kullanılmaz.
  Teklif kuru durumu metrikler.teklif_kur_durumu'dan (T30A + K1, tek yardımcı): boş/0/1,0 → 'yok'; ≤1 → 'supheli'; aynı
  firma + para biriminin kur medyanından (metrikler.kur_medyani) 5 katından fazla sapma → 'supheli'. Sütunda TL kuru
  bulunamayan teklif varsa sütunun TL karşılığı HESAPLANMAZ (sessiz yanlış sayı yok): toplam kendi para biriminde,
  sıralamaya / en düşük / seçilene göre hesabına girmez, sütun en sağdadır.
- En düşük = kalemde TL karşılığı en düşük birim fiyat (eşitlikte hepsi).
- Seçilene göre = Σ (tedarikçi − seçilen) × miktar, TL karşılığıyla; yalnız ikisinin de fiyat verdiği (ve TL
  karşılığı hesaplanabilen, miktarı bilinen) kalemler. Sütun sırası: seçilene göre farkı en düşük (negatifse) → siparişte
  seçilen → diğerleri (farka göre) → kur sorunlu.
- Teklif termini = teklif tarihi + teslim günü (T83-C; ayrı termin kolonu yok); biri boşsa None ("veri yok"), 0 değil.
  Ödeme vadesi = sütunun ödeme koşulu (ticari şartlar).
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from app.services.analytics import metrikler as M
from app.services.analytics import nakliye as N
from app.services.analytics.tasarruf import siparis_teklif_bagi_sql, teklif_talep_anahtar_sql

KURAL = {
    "tl_karsiligi": ("TL karşılığı = birim fiyat × kur: sipariş günü kuru (aynı firmada aynı para birimli siparişler, "
                     "±7 gün en yakın), yoksa teklifin kendi kuru (teklif tarihindeki kur, şüpheli değilse); TL teklifte "
                     "kur yok."),
    "secilene_gore": "Σ (tedarikçi − seçilen) × miktar, TL karşılığıyla; yalnız ikisinin de fiyat verdiği kalemler.",
    "en_dusuk": "Kalemde TL karşılığı en düşük birim fiyat; kuru olmayan ya da şüpheli teklif girmez.",
    "kur": ("Teklif kuru boşsa, 0 ya da 1,0 ise 'kur yok'; döviz teklifte 1'in altındaysa ya da aynı para biriminin "
            f"kur medyanından {int(M.KUR_SUPHE_KAT)} kat sapıyorsa 'kur şüpheli' — kullanılmaz; sipariş günü kuru da "
            "yoksa TL karşılığı hesaplanmaz, sıralamaya ve en düşük hesabına girmez, toplam kendi para biriminde."),
    "eslesme": "Kalem ↔ teklif: aynı ürün; aynı tedarikçinin birden çok teklifinde en yeni tarihli.",
    "termin": "Teklif termini = teklif tarihi + teslim günü (teklif dökümünde ayrı termin sütunu yok); teklif tarihi ya "
              "da teslim günü boşsa (“0” bilinmiyor) termin veri yok. Termine uyan = teklif termini ≤ kalemin "
              "istenen termini (sipariş kalemi teslim tarihi); ikisi de bilinen kalemler sayılır.",
}


def termin_kurali(hesaplanan: int, kalem: int) -> str:
    """Kural metni + kaç kalemde hesaplanabildiği (Pano yalan söylemez: kapsam görünür)."""
    return f"{KURAL['termin']} {hesaplanan} / {kalem} kalemde hesaplanabildi."


def _r(v, n=4):
    return None if v is None else round(v, n)


def _gun(v) -> Optional[date]:
    try:
        return date.fromisoformat(str(v)[:10]) if v else None
    except ValueError:
        return None


def teklif_termini(quote_date, teslim_gunu) -> Optional[date]:
    """Teklif termini = teklif tarihi + teslim günü. Biri boşsa None (0 gün / "uyar" sayılmaz; "0" importer'da NULL)."""
    t = _gun(quote_date)
    if t is None or teslim_gunu is None or teslim_gunu <= 0:
        return None
    try:
        return t + timedelta(days=round(teslim_gunu))
    except (OverflowError, ValueError):   # ERP yazım hatası (5.000.000 gün, inf): uç düşmez, termin "veri yok"
        return None


def _siparis_teklifleri(conn, o) -> tuple:
    """Siparişin bağlı TÜM teklifleri (ürün süzgeci yok) → (satırlar, teklif_no_yolu_mu). TEK yer: sipariş↔teklif
    bağında Teklif No (rfq_key) yalnız burada okunur (denetim denk-siparis-kimlik B1, KAPI 2026-10-04).
    1) Dahili talep bağı (kalem düzeyi, firma — tasarruf.siparis_teklif_bagi_sql) BİRİNCİL ve tek başına yeter.
    2) Siparişin HİÇBİR kaleminde talep bağı yoksa (teklif tarafında karşılığı olan dahili no yok) Teklif No ↔ teklif
       RFQ no denenir; YALNIZ teklif kümesi aynı firmada siparişin TEDARİKÇİSİNİN siparişin kalem ürünlerinden en az
       birine verdiği teklifi taşıyorsa kullanılır. Gerekçe: Canias'ta sipariş "Teklif No" ile teklif "RFQ no" iki ayrı
       numara uzayı (eşleşmeler yanlış çıkar); başka ERP'de aynı numara olabilir (evrensel sütunlar).
       Doğrulanmayan eşleşme kullanılmaz."""
    sec = """
        SELECT q.id, q.rfq_no, q.internal_req_no, q.internal_req_key, q.price, q.quantity, q.unit, q.currency,
               q.exchange_rate, q.quote_date, q.notes, q.supplier_id, q.product_id,
               q.yukleme_tipi, q.odeme_kosulu, q.teslim_gunu, q.gecerlilik_tarihi,
               s.name AS supplier_name, s.supplier_code, p.name AS product_name
        FROM quotes q
        LEFT JOIN suppliers s ON s.id = q.supplier_id
        LEFT JOIN products  p ON p.id = q.product_id
        WHERE {kosul} AND q.company_id = ?
        ORDER BY q.id"""
    # T37D: siparişin HERHANGİ bir kaleminin dahili no'su (kalem düzeyi; tek kaynak tasarruf.siparis_teklif_bagi_sql)
    rows = conn.execute(sec.format(kosul="q.internal_req_key IS NOT NULL AND EXISTS (SELECT 1 FROM purchase_orders "
                                         f"po WHERE po.id = ? AND {siparis_teklif_bagi_sql()})"),
                        (o["id"], o["company_id"])).fetchall()
    if rows or not o.get("rfq_key"):
        return [dict(r) for r in rows], False
    rows = [dict(r) for r in conn.execute(sec.format(kosul="q.rfq_key = ?"), (o["rfq_key"], o["company_id"]))]
    sid = o.get("supplier_id")
    if sid is None and rows:
        r = conn.execute("SELECT supplier_id FROM purchase_orders WHERE id = ?", (o["id"],)).fetchone()
        sid = r[0] if r else None
    urunler = {r[0] for r in conn.execute("SELECT product_id FROM order_items WHERE order_id = ? AND product_id IS NOT NULL",
                                          (o["id"],))}
    if sid is None or not any(q["supplier_id"] == sid and q["product_id"] in urunler for q in rows):
        return [], False
    return rows, True


def fiyat_var(q) -> bool:
    """0/boş fiyat gerçek fiyat değil ("fiyat yok") — karşılaştırmaya, en düşüğe, sıralamada öne girmez."""
    return (q.get("price") or 0) > 0


def siparis_teklif_kumesi(conn, o, kalemler=None) -> Dict[str, list]:
    """TEK YER (karar 2026-10-04): siparişin teklif kümesi — sipariş çekmecesi Teklifler sekmesi ve
    "Karşılaştırmayı göster" pop-up'ı bunu çağırır (kopya yok).
    - `ana`: siparişin bir KALEMİYLE aynı firma + aynı dahili talep no (kalemin kendi no'su; teklif no yolunda teklif
      no) + aynı ürün olan teklifler; her birinde `kalem_id` (eşleşen ilk kalem). Sıra: kalem → fiyatı olan önce →
      para birimi → fiyat → kimlik.
    - `diger`: aynı talepteki/teklif no'daki DİĞER ürünlerin teklifleri (veri kaybolmaz, ana listeye karışmaz).
    `o`: id, company_id, rfq_key. `kalemler`: verilmezse okunur (id, product_id sırasıyla)."""
    if kalemler is None:
        kalemler = _kalemler(conn, o["id"])
    teklifler, rfq_yolu = _siparis_teklifleri(conn, o)
    anahtar = {r["id"]: r["k"] for r in conn.execute(
        f"SELECT oi.id, {teklif_talep_anahtar_sql('po', 'oi')} AS k FROM order_items oi "
        "JOIN purchase_orders po ON po.id = oi.order_id WHERE oi.order_id = ?", (o["id"],))}
    sira = {k["id"]: i for i, k in enumerate(kalemler)}
    ana, diger = [], []
    for q in teklifler:
        kalem = next((k for k in kalemler if k["product_id"] is not None and k["product_id"] == q["product_id"]
                      and (rfq_yolu or anahtar.get(k["id"]) == q["internal_req_key"])), None)
        q["kalem_id"] = kalem["id"] if kalem else None
        (ana if kalem else diger).append(q)

    def _sira(q):
        return (sira.get(q["kalem_id"], len(sira)), q["product_name"] or "", not fiyat_var(q),
                M.para_birimi(q["currency"]) or "", q["price"] or 0, q["id"])
    ana.sort(key=_sira)
    diger.sort(key=_sira)
    return {"ana": ana, "diger": diger}


def _kalemler(conn, order_id) -> list:
    return [dict(r) for r in conn.execute("""
        SELECT oi.id, oi.product_id, oi.quantity, oi.unit, oi.unit_price, oi.promised_date,
               p.name AS product_name, p.code AS product_code
        FROM order_items oi LEFT JOIN products p ON p.id = oi.product_id
        WHERE oi.order_id = ? ORDER BY oi.id""", (order_id,)).fetchall()]


def _son_alim(conn, harita, kalem_ids) -> Dict[int, Optional[dict]]:
    """Kalemin son alımı (sipariş çekmecesi Kalemler ile AYNI kaynak: icgoru.onceki_alim_haritasi) + son alım MİKTARI."""
    out: Dict[int, Optional[dict]] = {}
    ref_ids = {}
    for kid in kalem_ids:
        o = harita.get(kid)
        p = o["onceki"] if o else None
        if p is None:
            out[kid] = None
            continue
        out[kid] = {"birim_fiyat": o["fiyat"], "tarih": p["donem_tarihi"], "para_birimi": p["cur"], "kur": p.get("kur"),
                    "siparis_id": p["order_id"], "kalem_id": p["id"], "miktar": None,
                    "durum": o["durum"]}
        ref_ids[p["id"]] = kid
    if ref_ids:
        ids = list(ref_ids)
        for r in conn.execute(f"SELECT id, quantity FROM order_items WHERE id IN ({','.join('?' * len(ids))})", ids):
            s = out[ref_ids[r["id"]]]
            if s is not None:
                s["miktar"] = r["quantity"]
    return out


TICARI_OZET_KURALI = (
    "en ucuz fiyat = siparişte seçilene göre ortak kalemlerde en düşük TL toplamı (seçilen teklif yoksa en düşük TL "
    "toplamı) · en ucuz toplam (bilinen) = toplam maliyeti bilinen ve seçilenle AYNI kalem kümesindeki teklifler içinde "
    "en düşük toplam maliyet · en ucuz fiyatın toplam maliyeti bilinmiyorsa 'karşılaştırılamaz' (ayrışma iddia edilmez) · "
    "nakliye bedeli payı: yükleme tipi nakliye dahil OLMAYAN sütunlar (kendi aracımız dahil) · toplam maliyete göre sıra: "
    "bilinen toplam artan, bilinmeyen ve kuru sorunlu en sonda")


def _ticari_ozet(sutunlar: Dict[str, dict], sel: Optional[dict], sec_anahtar: Optional[str],
                 mal_kume: Dict[str, frozenset], gecerli: list, sorunlu: list) -> dict:
    """Mesaj 29 §2.1 (m29a): pop-up başlık etiketleri, üst cümle ve "Sırala: Toplam maliyet" için TEK karar yeri.
    Sayı üretmez; sütunların zaten hesaplanmış toplam maliyet/fark alanlarından seçer."""
    # en ucuz fiyat: seçilene göre (sunucunun mevcut "en düşük sütun" kararı) — seçilen yoksa en düşük TL toplamı
    if sel is not None and sel["kur_durumu"] == "gecerli":
        ucuz_f = next((c for c in gecerli if c["en_dusuk_sutun"]), sel)
    else:
        aday = [c for c in gecerli if c["toplam_tl"] is not None]
        ucuz_f = min(aday, key=lambda c: (c["toplam_tl"], c["tedarikci"] or "")) if aday else None
    # en ucuz toplam (bilinen): yalnız aynı (mal) kalem kümesi — B3 ile aynı kural
    if sel is not None:
        aday = [c for c in sutunlar.values() if c["toplam_maliyet"] is not None
                and mal_kume.get(c["anahtar"]) == mal_kume.get(sec_anahtar)]
    else:
        aday = [c for c in sutunlar.values() if c["toplam_maliyet"] is not None]
        if len({mal_kume.get(c["anahtar"]) for c in aday}) > 1:
            aday = []
    ucuz_t = min(aday, key=lambda c: (c["toplam_maliyet"], not c["secilen"], c["tedarikci"] or "")) if aday else None
    for c in sutunlar.values():
        c["en_ucuz_toplam_sutun"] = ucuz_t is not None and c is ucuz_t
    if ucuz_f is None or ucuz_t is None:
        durum = None
    elif ucuz_f is ucuz_t:
        durum = "ayni"
    elif ucuz_f["toplam_maliyet"] is None or ucuz_f not in aday:
        durum = "karsilastirilamaz"
    else:
        durum = "ayrisiyor"
    yt = [c["ticari_sartlar"]["yukleme_tipi"] for c in sutunlar.values()]
    gereken = [c for c in sutunlar.values() if c["ticari_sartlar"]["yukleme_tipi"] not in (None, "nakliye_dahil")]
    sira_t = sorted(gecerli, key=lambda c: (c["toplam_maliyet"] is None, c["toplam_maliyet"] or 0, not c["secilen"],
                                            c["tedarikci"] or "")) + list(sorunlu)
    return {
        "en_ucuz_fiyat": ucuz_f["anahtar"] if ucuz_f else None,
        "en_ucuz_toplam": ucuz_t["anahtar"] if ucuz_t else None,
        "durum": durum,
        "sutun": len(sutunlar),
        "yukleme_tipi_bilinen": sum(1 for v in yt if v is not None),
        "nakliye_bedeli_bilinen": sum(1 for c in gereken if c["nakliye_bedeli"] is not None),
        "nakliye_bedeli_gereken": len(gereken),
        "teslim_gunu_bilinen": sum(1 for c in sutunlar.values() if c["ticari_sartlar"]["teslim_gunu"] is not None),
        "toplam_maliyet_bilinen": sum(1 for c in sutunlar.values() if c["toplam_maliyet"] is not None),
        "toplam_maliyet_sira": [c["anahtar"] for c in sira_t],
        "kural": TICARI_OZET_KURALI,
    }


def karsilastirma(conn, order_id: int, harita: dict) -> Optional[Dict[str, Any]]:
    """Sipariş için kalem × tedarikçi teklif matrisi. Sipariş görünmüyorsa None (çağıran 404 verir)."""
    o = conn.execute("""
        SELECT po.id, po.order_no, po.company_id, po.supplier_id, po.currency, po.exchange_rate, po.approval_date,
               po.order_date,
               po.rfq_key, po.internal_req_key, s.name AS supplier_name, po.order_type
        FROM purchase_orders po LEFT JOIN suppliers s ON s.id = po.supplier_id WHERE po.id = ?""",
        (order_id,)).fetchone()
    if not o:
        return None
    o = dict(o)
    kalemler = _kalemler(conn, order_id)
    kume = siparis_teklif_kumesi(conn, o, kalemler)   # Teklifler sekmesiyle AYNI küme (tek yardımcı)
    # Tur 45-E: teklif analizi yalnız Ayarlar'daki evrak tiplerinde — kapsam dışı siparişte matris kurulmaz, "veri yok"
    from app.services.analytics import tasarruf as T
    evrak = T.teklif_evrak_tipleri(conn)
    evrak_disi = not T.teklif_evrak_icinde(evrak, o["order_type"])
    if evrak_disi:
        kume = {**kume, "ana": [], "diger": []}
    eslesen = kume["ana"]
    teklifler = eslesen + kume["diger"]
    siparis_pb = M.para_birimi(o["currency"])
    siparis_kur = o["exchange_rate"] if not M.yerel_mi(o["currency"]) and M.kur_gecerli(o["exchange_rate"]) else None

    # ── sütunlar: tedarikçi + para birimi ──
    sutunlar: Dict[str, dict] = {}
    secim: Dict[tuple, dict] = {}         # (sütun, ürün) → seçilen teklif
    adet: Dict[tuple, int] = {}
    for q in eslesen:
        pb = M.para_birimi(q["currency"])
        kim = q["supplier_id"] if q["supplier_id"] is not None else f"ad:{q['supplier_name'] or ''}"
        anahtar = f"{kim}|{pb}"
        c = sutunlar.setdefault(anahtar, {
            "anahtar": anahtar, "tedarikci_id": q["supplier_id"], "tedarikci": q["supplier_name"],
            "tedarikci_kodu": q["supplier_code"], "para_birimi": pb,
            "para_birimi_ham": (q["currency"] or "").strip() or None, "yerel": pb == M.YEREL_PB,
            "_durumlar": set(), "_kurlar": [], "_kullanilan": [], "_kaynak": set(), "_kursuz": False,
            "teklif_sayisi": 0})
        c["teklif_sayisi"] += 1
        k = (anahtar, q["product_id"])
        adet[k] = adet.get(k, 0) + 1
        e = secim.get(k)
        # karar 2026-10-04: en yeni GEÇERLİ (fiyatı olan) teklif seçilir; 0/boş fiyatlı daha yeni teklif eski geçerli
        # fiyatın yerine geçmez (hücrede "daha yeni teklif fiyatsız" notu). Hiç geçerli yoksa en yeni fiyatsız kalır.
        if e is None or (fiyat_var(q), (q["quote_date"] or ""), q["id"]) > (fiyat_var(e), (e["quote_date"] or ""), e["id"]):
            secim[k] = q
    yeni_fiyatsiz: Dict[tuple, int] = {}
    for q in eslesen:
        kim = q["supplier_id"] if q["supplier_id"] is not None else f"ad:{q['supplier_name'] or ''}"
        k = (f"{kim}|{M.para_birimi(q['currency'])}", q["product_id"])
        e = secim[k]
        if fiyat_var(e) and not fiyat_var(q) and ((q["quote_date"] or ""), q["id"]) > ((e["quote_date"] or ""), e["id"]):
            yeni_fiyatsiz[k] = yeni_fiyatsiz.get(k, 0) + 1
    # Tur 91-B/91-D (KAPI 2026-11-25): hücrenin TL kuru TEK kur önceliğiyle (M.teklif_tl_kuru), kıyas tarihi SİPARİŞ TARİHİ
    # (S1): sipariş günü kuru (aynı firma + PB, ±7 gün) → teklifin kendi kuru (K1 denetiminden geçerse) → yok. Teklif kuru
    # durumu (sütun `teklif_kur_durumu`) ve medyanı da TEK yerden (M.teklif_kur_durumu / M.kur_medyani).
    tl_kurlari = M.teklif_kurlari(conn) if any(not c["yerel"] for c in sutunlar.values()) else None
    siparis_tarihi = o.get("order_date") or o.get("approval_date")      # = po.donem_tarihi
    kur_sec: Dict[tuple, Optional[dict]] = {}
    for (anahtar, pid), q in secim.items():
        c = sutunlar[anahtar]
        d = M.teklif_kur_durumu({**q, "company_id": o["company_id"]}, tl_kurlari)
        c["_durumlar"].add(d)
        if not c["yerel"] and d == "gecerli":
            c["_kurlar"].append(q["exchange_rate"])
        if not c["yerel"]:
            tk = M.teklif_tl_kuru({**q, "company_id": o["company_id"]}, tl_kurlari, siparis_tarihi)
            kur_sec[(anahtar, pid)] = tk
            if tk is None:
                c["_kursuz"] = True
            else:
                c["_kullanilan"].append(tk["kur"])
                c["_kaynak"].add(tk["kaynak"])
                # kur_farkli: teklifin KENDİ geçerli kuru ile kıyasta kullanılan kur farklı mı (bilgi; S1 sipariş günü
                # kuru teklif kurunun önüne geçer)
                if d == "gecerli" and abs(float(q["exchange_rate"]) - tk["kur"]) > 1e-9:
                    c["_farkli"] = True

    for c in sutunlar.values():
        ds = c.pop("_durumlar")
        kurlar = sorted(set(c.pop("_kurlar")))
        kullanilan = sorted(set(c.pop("_kullanilan")))
        kaynak, kursuz = c.pop("_kaynak"), c.pop("_kursuz")
        c["teklif_kur_durumu"] = "gecerli" if ds <= {"gecerli"} else ("supheli" if "supheli" in ds else "yok")
        # kur_durumu = TL karşılığı kullanılabilir mi: teklif kuru sorunlu ama her teklifin sipariş kuru varsa "gecerli"
        c["kur_durumu"] = "gecerli" if c["teklif_kur_durumu"] == "gecerli" or not kursuz else c["teklif_kur_durumu"]
        c["kur_kaynagi"] = (None if c["yerel"] or c["kur_durumu"] != "gecerli" or not kaynak else
                            "karisik" if len(kaynak) > 1 else next(iter(kaynak)))
        # Ek karar (KAPI 2026-11-25): "Kur" BİLGİ olarak teklifin KENDİ geçerli kurunu gösterir; kıyasta kullanılan kur
        # (S1: sipariş günü kuru → teklifin kendi kuru) ayrı alanda (`kiyas_kur*`) ve hücre notunda (`kur_notu`)
        if c["yerel"]:
            c["kur"] = c["kur_en_az"] = c["kur_en_cok"] = None
            c["kiyas_kur"] = c["kiyas_kur_en_az"] = c["kiyas_kur_en_cok"] = None
        else:
            c["kur"] = kurlar[0] if len(kurlar) == 1 else None
            c["kur_en_az"] = kurlar[0] if kurlar else None
            c["kur_en_cok"] = kurlar[-1] if kurlar else None
            kg = kullanilan if c["kur_durumu"] == "gecerli" else []
            c["kiyas_kur"] = kg[0] if len(kg) == 1 else None
            c["kiyas_kur_en_az"] = kg[0] if kg else None
            c["kiyas_kur_en_cok"] = kg[-1] if kg else None
        c["medyan_kur"] = _r(M.kur_medyani(tl_kurlari, o["company_id"], c["para_birimi"])) if not c["yerel"] else None
        # sorunlu kurun kendisi (nedeni yazmak için): sütundaki ilk sorunlu satırın ham kuru
        c["sorunlu_kur"] = None
        if c["teklif_kur_durumu"] != "gecerli":
            for (a, _), q in secim.items():
                if a == c["anahtar"] and M.teklif_kur_durumu({**q, "company_id": o["company_id"]},
                                                             tl_kurlari) != "gecerli":
                    c["sorunlu_kur"] = q["exchange_rate"]
                    break
        ayni_pb = not c["yerel"] and c["para_birimi"] == siparis_pb and siparis_kur is not None
        c["siparis_kuru"] = siparis_kur if ayni_pb else None
        c["kur_farkli"] = bool(c.pop("_farkli", False)) and c["kur_durumu"] == "gecerli"
        c["secilen"] = False

    # siparişte seçilen sütun: siparişin tedarikçisi (iki para birimi varsa siparişinkiyle aynı olan)
    adaylar = [c for c in sutunlar.values() if o["supplier_id"] is not None and c["tedarikci_id"] == o["supplier_id"]]
    if adaylar:
        sec = next((c for c in adaylar if c["para_birimi"] == siparis_pb), adaylar[0])
        sec["secilen"] = True
    sec_anahtar = next((c["anahtar"] for c in sutunlar.values() if c["secilen"]), None)

    # ── satırlar (kalemler) ──
    satirlar = []
    for i, k in enumerate(kalemler, start=1):
        miktar = k["quantity"]
        hucreler: Dict[str, dict] = {}
        for a, c in sutunlar.items():
            q = secim.get((a, k["product_id"])) if k["product_id"] is not None else None
            if q is None:
                continue
            fiyat = q["price"] if fiyat_var(q) else None   # 0/boş fiyat gerçek fiyat değil (diğer teklif kodu gibi)
            tk = kur_sec.get((a, k["product_id"]))     # Tur 91-B: kur önceliği (teklif kuru → sipariş kuru)
            tl_ok = c["kur_durumu"] == "gecerli" and fiyat is not None and (c["yerel"] or tk is not None)
            tl_birim = (fiyat if c["yerel"] else fiyat * tk["kur"]) if tl_ok else None
            tutar = fiyat * miktar if fiyat is not None and miktar is not None else None
            hucreler[a] = {
                "teklif_id": q["id"], "birim_fiyat": fiyat, "para_birimi": c["para_birimi_ham"] or c["para_birimi"],
                # Kur = teklifin KENDİ kuru (bilgi, ek karar); kıyasta kullanılan kur `kiyas_kuru` + `kur_notu`
                "kur": None if c["yerel"] else q["exchange_rate"],
                "kiyas_kuru": None if c["yerel"] or tk is None else tk["kur"],
                "kur_kaynak": None if c["yerel"] or tk is None else tk["kaynak"],
                "kur_notu": None if c["yerel"] or tk is None else (
                    f"kıyas kuru {M.kur_metni(tk['kur'])} ("
                    f"{M.teklif_kur_kaynagi_metni(tk['kaynak'], tk['esas'], tk['gun'], tk['supheli_kur'])})"),
                "tl_birim": _r(tl_birim), "_tl": tl_birim, "tutar": _r(tutar, 2),
                "tl_tutar": _r(tl_birim * miktar, 2) if tl_birim is not None and miktar is not None else None,
                "teklif_miktari": q["quantity"],
                "miktar_farkli": q["quantity"] is not None and miktar is not None and abs(q["quantity"] - miktar) > 1e-9,
                "tarih": q["quote_date"], "adet": adet[(a, k["product_id"])], "not": q["notes"],
                "daha_yeni_fiyatsiz": yeni_fiyatsiz.get((a, k["product_id"]), 0),
                "termin": None, "termin_gecikme_gun": None,     # aşağıda: teklif tarihi + teslim günü
                "ticari_sartlar": N.ticari_sartlar(q),          # veri girişi (Mesaj 29 §2.1)
            }
        istenen = _gun(k["promised_date"])
        for a, h in hucreler.items():
            q = secim[(a, k["product_id"])]
            t = teklif_termini(q["quote_date"], q["teslim_gunu"])
            h["termin"] = t.isoformat() if t else None
            h["termin_gecikme_gun"] = (t - istenen).days if t and istenen else None
        # karşılaştırma YUVARLANMAMIŞ TL birim fiyatıyla (çok küçük birim fiyat × büyük miktarda 4 hane yetmez)
        tl = {a: h["_tl"] for a, h in hucreler.items() if h["_tl"] is not None}
        en_az = min(tl.values()) if tl else None
        en_dusuk = sorted(a for a, v in tl.items() if en_az is not None and abs(v - en_az) <= 1e-12 * max(1.0, abs(en_az)))
        satirlar.append({
            "no": i, "kalem_id": k["id"], "urun_id": k["product_id"], "kalem": k["product_name"],
            "urun_kodu": k["product_code"], "miktar": miktar, "birim": k["unit"],
            "istenen_termin": k["promised_date"], "hucreler": hucreler, "en_dusuk": en_dusuk,
        })

    # son alım (miktarı dahil)
    sa = _son_alim(conn, harita, [k["id"] for k in kalemler])
    for s in satirlar:
        s["son_alim"] = son = sa.get(s["kalem_id"])
        # son alıma göre % (hücre ipucu): yalnız AYNI para biriminde (kur çevrimi yok; değişim kuralı Kalemler ile aynı)
        for a, h in s["hucreler"].items():
            ok = (son is not None and son["birim_fiyat"] and h["birim_fiyat"] is not None
                  and M.para_birimi(son["para_birimi"]) == sutunlar[a]["para_birimi"])
            h["son_alima_gore_pct"] = _r((h["birim_fiyat"] / son["birim_fiyat"] - 1) * 100) if ok else None
            h["son_alima_gore_tl"] = False
            # Tur 91-B: farklı para biriminde TL karşılıklarıyla (teklif: hücrenin TL birimi; son alım: kalemin kendi kuru)
            if not ok and son is not None and son["birim_fiyat"] and h["_tl"] is not None:
                spb = M.para_birimi(son["para_birimi"])
                skur = 1.0 if spb == M.YEREL_PB else (son.get("kur") if M.kur_gecerli(son.get("kur")) else None)
                if skur is not None and spb != sutunlar[a]["para_birimi"]:
                    h["son_alima_gore_pct"] = _r((h["_tl"] / (son["birim_fiyat"] * skur) - 1) * 100)
                    h["son_alima_gore_tl"] = True

    # ── sütun özetleri ──
    n_kalem = len(kalemler)
    # nakliye kalemi (Ayarlar kuralı, tek yardımcı): ticari şart/toplam maliyet MAL kalemlerinden, nakliye ayrı (B2/B4)
    nak_urun = set(N.nakliye_urunleri(conn, N.kurallar(conn)[0]))
    nak_kalem = {s["kalem_id"] for s in satirlar if s["urun_id"] in nak_urun}
    mal_kume: Dict[str, frozenset] = {}
    for a, c in sutunlar.items():
        hs = [s["hucreler"][a] for s in satirlar if a in s["hucreler"]]
        c["teklif_verilen_kalem"] = len(hs)
        c["eksik_kalem"] = n_kalem - len(hs)
        tutarlar = [h["tutar"] for h in hs if h["tutar"] is not None]
        c["toplam"] = _r(sum(tutarlar), 2) if tutarlar else None
        c["toplam_kalem"] = len(tutarlar)
        if c["kur_durumu"] == "gecerli":
            tls = [h["tl_tutar"] for h in hs if h["tl_tutar"] is not None]
            c["toplam_tl"] = _r(sum(tls), 2) if tls else None
        else:
            c["toplam_tl"] = None
        c["en_dusuk_kalem"] = sum(1 for s in satirlar if a in s["en_dusuk"])
        # veri girişi (Mesaj 29 §2.1): sütunun ticari şartları — sütundaki MAL kalemi tekliflerinde TEK değer varsa o;
        # farklıysa YA DA bir kısmında boşsa (denetim B2) None + `karisik` alan listesi (sessiz seçim yok); hiç değer
        # yoksa None ("veri yok"). Nakliye kalemi teklifi (yükleme tipi çoğunlukla boş) şartı karıştırmaz.
        mal_hs = [s["hucreler"][a] for s in satirlar if a in s["hucreler"] and s["kalem_id"] not in nak_kalem]
        mal_kume[a] = frozenset(s["kalem_id"] for s in satirlar if a in s["hucreler"]
                                and s["kalem_id"] not in nak_kalem and s["hucreler"][a]["tl_tutar"] is not None)
        ts, karisik = {}, []
        for alan in N.TICARI_SART_ALANLARI:
            tum = [h["ticari_sartlar"][alan] for h in (mal_hs or hs)]
            degerler = {v for v in tum if v is not None}
            eksik = bool(degerler) and any(v is None for v in tum)
            ts[alan] = next(iter(degerler)) if len(degerler) == 1 and not eksik else None
            if len(degerler) > 1 or eksik:
                karisik.append(alan)
        c["ticari_sartlar"], c["ticari_sart_karisik"] = ts, karisik
        c["odeme_vadesi"] = ts["odeme_kosulu"]
        # teslim günü dağılımı (özet satırı "kalemlerde farklı" ipucu ve "N/M kalem" kapsamı)
        dag: Dict[float, int] = {}
        for h in (mal_hs or hs):
            g = h["ticari_sartlar"]["teslim_gunu"]
            if g is not None and g > 0:     # "0" = bilinmiyor (importer NULL yazar; eski kayıtta 0 kalmış olabilir)
                dag[g] = dag.get(g, 0) + 1
        c["teslim_gunu_dagilim"] = [{"gun": g, "kalem": n} for g, n in sorted(dag.items())]
        c["teslim_gunu_kalem"] = len(mal_hs or hs)
        # termine uyan: teklif termini ≤ istenen termin; payda = ikisi de bilinen kalem (bilinmeyen 0/uyar sayılmaz)
        gec = [h["termin_gecikme_gun"] for h in (mal_hs or hs) if h["termin_gecikme_gun"] is not None]
        c["termin_bilinen"] = len(gec)
        c["termine_uyan"] = sum(1 for g in gec if g <= 0) if gec else None
        c["secilene_gore"] = None
        c["secilene_gore_kalem"] = None
    sel = sutunlar.get(sec_anahtar) if sec_anahtar else None
    if sel is not None and sel["kur_durumu"] == "gecerli":
        for a, c in sutunlar.items():
            if a == sec_anahtar or c["kur_durumu"] != "gecerli":
                continue
            fark, n = 0.0, 0
            for s in satirlar:
                h, hs_ = s["hucreler"].get(a), s["hucreler"].get(sec_anahtar)
                if h and hs_ and h["_tl"] is not None and hs_["_tl"] is not None and s["miktar"] is not None:
                    fark += (h["_tl"] - hs_["_tl"]) * s["miktar"]
                    n += 1
            c["secilene_gore"] = _r(fark, 2) if n else None
            c["secilene_gore_kalem"] = n
    # ── toplam maliyet (Mesaj 29 §2.1/§5): nakliye dahil → fiyat; nakliye hariç → fiyat + bedel YALNIZ biliniyorsa
    # (seçilen sütun: siparişin ayrı nakliye kalemi); bilinmiyorsa null + not. Seçilene göre İKİ sayı: fiyat farkı
    # (secilene_gore) + bilinen toplam maliyet farkı.
    nak = N.siparis_nakliyesi(conn, o["id"])
    ayri = (nak or {}).get("ayri_nakliye") or {}
    for a, c in sutunlar.items():
        yt = c["ticari_sartlar"]["yukleme_tipi"]
        c["toplam_maliyet"], c["toplam_maliyet_notu"], c["nakliye_bedeli"] = None, None, None
        # B4: tedarikçinin siparişteki NAKLİYE kalemine verdiği teklif toplam_tl'de zaten var → bedelin tek kaynağı o
        nak_tl = [s["hucreler"][a]["tl_tutar"] for s in satirlar if a in s["hucreler"] and s["kalem_id"] in nak_kalem
                  and s["hucreler"][a]["tl_tutar"] is not None]
        if c["toplam_tl"] is None:
            c["toplam_maliyet_notu"] = "TL toplamı yok (kur sorunlu ya da tutar yok)"
        elif "yukleme_tipi" in c["ticari_sart_karisik"]:          # B2: karışık/eksik → "nakliye dahil" sayılmaz
            c["toplam_maliyet_notu"] = "kalemlerin nakliye bilgisi farklı/eksik"
        elif nak_tl and yt is not None:
            c["nakliye_bedeli"] = _r(sum(nak_tl), 2)
            c["toplam_maliyet"] = c["toplam_tl"]
            c["toplam_maliyet_notu"] = "nakliye bedeli teklifteki nakliye kaleminden"
        elif yt == "nakliye_dahil":
            c["toplam_maliyet"] = c["toplam_tl"]
        elif yt == "nakliye_haric" and a == sec_anahtar and ayri.get("tutar_try") is not None:
            c["nakliye_bedeli"] = ayri["tutar_try"]
            c["toplam_maliyet"] = _r(c["toplam_tl"] + ayri["tutar_try"], 2)
            c["toplam_maliyet_notu"] = "nakliye bedeli siparişin ayrı nakliye kaleminden"
        else:
            c["toplam_maliyet_notu"] = N.maliyet_notu(yt)
        c["sart_farki"] = None
        c["secilene_gore_toplam_maliyet"] = None
        c["secilene_gore_toplam_maliyet_notu"] = None
    if sel is not None:
        for a, c in sutunlar.items():
            if a == sec_anahtar:
                continue
            c["sart_farki"] = N.sart_farki(c["ticari_sartlar"], sel["ticari_sartlar"])
            if c["toplam_maliyet"] is not None and sel["toplam_maliyet"] is not None:
                # B3: fark yalnız AYNI (mal) kalem kümesinde — farklı kümelerin toplamı "tasarruf" değildir
                if mal_kume[a] == mal_kume[sec_anahtar]:
                    c["secilene_gore_toplam_maliyet"] = _r(c["toplam_maliyet"] - sel["toplam_maliyet"], 2)
                else:
                    c["secilene_gore_toplam_maliyet_notu"] = (
                        f"teklif verilen kalemler farklı (ortak {len(mal_kume[a] & mal_kume[sec_anahtar])} kalem) · "
                        "toplam maliyet farkı yalnız aynı kalemlerde hesaplanır")

    # ── sıra ──
    gecerli = [c for c in sutunlar.values() if c["kur_durumu"] == "gecerli"]
    sorunlu = sorted((c for c in sutunlar.values() if c["kur_durumu"] != "gecerli"),
                     key=lambda c: (not c["secilen"], c["tedarikci"] or ""))
    for c in sutunlar.values():
        c["en_dusuk_sutun"] = False
    if sel is not None and sel["kur_durumu"] == "gecerli":
        digerleri = sorted((c for c in gecerli if not c["secilen"]),
                           key=lambda c: (c["secilene_gore"] is None, c["secilene_gore"] or 0, c["tedarikci"] or ""))
        if digerleri and digerleri[0]["secilene_gore"] is not None and digerleri[0]["secilene_gore"] < 0:
            digerleri[0]["en_dusuk_sutun"] = True
            sira = [digerleri[0], sel] + digerleri[1:]
        else:
            sira = [sel] + digerleri
    else:
        sira = sorted(gecerli, key=lambda c: (c["toplam_tl"] is None, c["toplam_tl"] or 0, c["tedarikci"] or ""))
    sira += sorunlu
    ticari_ozet = _ticari_ozet(sutunlar, sel, sec_anahtar, mal_kume, gecerli, sorunlu)

    # ── analiz: seçilenle fark en büyük 6 kalem (TL) ──
    farklar = []
    if sel is not None and sel["kur_durumu"] == "gecerli":
        for s in satirlar:
            hs_ = s["hucreler"].get(sec_anahtar)
            if not hs_ or hs_["_tl"] is None or s["miktar"] is None or not s["en_dusuk"]:
                continue
            ed = s["en_dusuk"][0]
            en = s["hucreler"][ed]["_tl"]
            f = (hs_["_tl"] - en) * s["miktar"]
            if f > 0.005:
                farklar.append({"kalem_id": s["kalem_id"], "no": s["no"], "kalem": s["kalem"],
                                "en_dusuk_sutun": ed, "en_dusuk_tl": _r(en), "secilen_tl": hs_["tl_birim"],
                                "fark_tl": _r(f, 2)})
        farklar.sort(key=lambda x: (-x["fark_tl"], x["no"]))

    for s in satirlar:
        for h in s["hucreler"].values():
            h.pop("_tl", None)
    karsilastirilabilir = len(sutunlar)
    if not teklifler:
        neden = "Bu siparişe bağlı teklif yok"
    elif not eslesen:
        neden = "Teklifler sipariş kalemlerinin ürünleriyle eşleşmiyor"
    elif karsilastirilabilir < 2:
        neden = "Kalemlerle eşleşen teklif tek tedarikçiden"
    else:
        neden = None
    if evrak_disi:
        neden = T.teklif_evrak_veri_yok(evrak)
    termin_kalem = sum(1 for s in satirlar if any(h["termin"] for h in s["hucreler"].values()))
    return {
        "siparis": {"id": o["id"], "siparis_no": o["order_no"], "para_birimi": o["currency"],
                    "kur": siparis_kur, "tedarikci_id": o["supplier_id"], "tedarikci": o["supplier_name"]},
        "teklif_sayisi": len(teklifler),
        "eslesmeyen_teklif": len(teklifler) - len(eslesen),
        "kalem_sayisi": n_kalem,
        "karsilastirilabilir": karsilastirilabilir,
        "neden": neden,
        "tum_yerel": all(c["yerel"] for c in sutunlar.values()),
        "termin_var": termin_kalem > 0,
        "secilen": sec_anahtar,
        "sutunlar": sira,
        "satirlar": satirlar,
        "analiz": {"en_buyuk_fark": farklar, "ilk_gosterilen": 6},   # Tur 35-D: hepsi döner (sessiz kesme yok)
        "nakliye": nak,
        "ticari_ozet": ticari_ozet,
        "basis": {"kural": {**KURAL, "termin": termin_kurali(termin_kalem, n_kalem)}, "kur_kurali": M.KUR_KURALI, "kur_suphe_kat": M.KUR_SUPHE_KAT,
                  "toplam_maliyet": N.TOPLAM_MALIYET_KURALI,
                  "evrak_kapsami": T.teklif_evrak_ozeti(evrak, n_kalem if evrak_disi else 0, 0 if evrak_disi else n_kalem)},
    }
