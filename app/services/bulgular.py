"""
Bulgular (Tur 5 Dalga 3 — KAPI kararı iç kayıt "Bulgular").

Bulgu = KURAL × KAPSAM (dönem + firma + alan süzgeci özeti). Kimlik kararlı: kural + kapsam karması.
Kural hesapları BURADA YAZILMAZ — her kural tek kaynağını çağırır (kopya yok):
  teklifsiz / onaysiz-buyuk / bolunmus  → app.services.analytics.uyum.uyum (E2b: bant, onay sınırı, 2100 dışlama)
  tek-kaynak / acik-90                  → app.routers.analytics.risk_analysis (/risk tek kaynak)
  faturasiz-30                          → app.routers.analytics.gec_fatura_frm (/risky-suppliers eşiği)
  mukerrer-fatura / fatura-farki        → içgörü tek tanımları I.mukerrer_fatura_gruplari / I.fatura_farki_ozeti (T13D)
  en-ucuz-teklif                        → app.services.analytics.tasarruf.tasarruf (/quotes/savings)
  son-alim-pahali                       → içgörü motorunun KALEM fonksiyonu _k_onceki süzgeçteki her kaleme toplu
                                           DÖNEM İÇİ anlamla (donem=yıl; Fiyat ekranı `onceki_alim` ile aynı cevap)
  hep-en-ucuz / kardes-firma / fiyat-endeksi → app.routers.analiz_ekranlari.fiyat (E2a Fiyat ekranı: konsolidasyon,
                                           kardeş farkı alt–üst, zincir endeks TRY serisi; KAPI takip kararı 1)
Burada yalnız TOPLAMA (sayı, TRY tutarı, kur yok sayacı), sıralama (X3) ve durum (işaretle/ata/kapat) var.
Pano yalan söylemez: hesaplanamayan kural "0" demez — hesap durumu veri_yok / kilitli / kapsam_disi ve nedeni döner.
ERP'ye hiçbir şey yazılmaz: durum yalnız bu uygulamanın finding_state / finding_history tablolarındadır.
"""
import hashlib
import json
import sys
from typing import Optional

from app.auth import kapsam_disi_durumu
from app.database import aktif_izinli, aktif_sutun, siparis_kisitli
from app.filters import aktif_alanlar, kod_adi, po_filter
from app.services import tesis as tesis_svc
from app.services.analytics import icgoru as I
from app.services.analytics import metrikler as M

# ─── Kural kataloğu ────────────────────────────────────────────────────────────────────────────────
# grup: ölçü ailesi (farklı aileler TOPLANMAZ) · hedef: ayrıntının olduğu ekran
KURALLAR = {
    "teklifsiz":       {"alan": "Uyum", "baslik": "Teklif alınmadan harcanan tutar", "olcu": "kontrol dışı tutar",
                        "grup": "kontrol", "hedef": "/analizler/surec-uyum", "hedef_ad": "Süreç ve uyum"},
    "tek-kaynak":      {"alan": "Risk", "baslik": "Tek kaynak riski", "olcu": "maruz kalan harcama",
                        "grup": "maruz", "hedef": "/risk", "hedef_ad": "Risk"},
    "onaysiz-buyuk":   {"alan": "Uyum", "baslik": "Eşik üstü, onay kaydı boş sipariş", "olcu": "kontrol dışı tutar",
                        "grup": "kontrol", "hedef": "/analizler/surec-uyum", "hedef_ad": "Süreç ve uyum"},
    "faturasiz-30":    {"alan": "Nakit", "baslik": "Geç fatura (eşik Ayarlar'dan)",
                        "olcu": "geç fatura tutarı", "grup": "acik", "hedef": "/analizler/nakit-vade",
                        "hedef_ad": "Nakit ve vade"},
    # T13D — Tur 13 fatura sütunları (fatura_tutari_no); sütun yüklenmemişse hesap 'kilitli' + katalog etiketi
    "mukerrer-fatura": {"alan": "Nakit", "baslik": "Mükerrer fatura şüphesi", "olcu": "mükerrer fatura tutarı",
                        "grup": "kontrol", "hedef": "/siparisler", "hedef_ad": "Siparişler"},
    "fatura-farki":    {"alan": "Nakit", "baslik": "Sipariş tutarından fazla faturalanan kalem", "olcu": "fazla faturalanan",
                        "grup": "kontrol", "hedef": "/siparisler", "hedef_ad": "Siparişler"},
    "hep-en-ucuz":     {"alan": "Fiyat", "baslik": "Hep en ucuz tedarikçiden alınsaydı", "olcu": "fırsat",
                        "grup": "firsat", "hedef": "/analizler/fiyat", "hedef_ad": "Fiyat"},
    "bolunmus":        {"alan": "Uyum", "baslik": "Bölünmüş sipariş şüphesi", "olcu": "kontrol dışı tutar",
                        "grup": "kontrol", "hedef": "/analizler/surec-uyum", "hedef_ad": "Süreç ve uyum"},
    "acik-90":         {"alan": "Risk", "baslik": "Uzun süredir açık kalem", "olcu": "açık tutar",
                        "grup": "acik", "hedef": "/risk", "hedef_ad": "Risk"},
    "son-alim-pahali": {"alan": "Fiyat", "baslik": "Son alıma göre pahalı alınan kalemler", "olcu": "fazla ödeme",
                        "grup": "firsat", "hedef": "/analizler/fiyat", "hedef_ad": "Fiyat"},
    "kardes-firma":    {"alan": "Fiyat", "baslik": "Kardeş firma daha ucuza alıyor", "olcu": "grup farkı",
                        "grup": "firsat", "hedef": "/analizler/fiyat", "hedef_ad": "Fiyat"},
    # Tur 42 L1 (karar 2026-10-07): talebinde teklif yok, önceki talebin teklifleri referans; aynı tedarikçi o talepten
    # de sipariş almış → fazla gelen ürünün kabulü için teklifsiz açılmış ek sipariş olabilir
    "teklifsiz-ek-siparis": {"alan": "Uyum", "baslik": "Teklifsiz ek sipariş", "olcu": "kontrol dışı tutar",
                        "grup": "kontrol", "hedef": "/teklifler", "hedef_ad": "Teklifler"},
    "en-ucuz-teklif":  {"alan": "Fiyat", "baslik": "En ucuz teklif seçilmedi · kalem", "olcu": "rakip en ucuz teklife göre",
                        "grup": "firsat", "hedef": "/teklifler", "hedef_ad": "Teklifler"},
    "fiyat-endeksi":   {"alan": "Fiyat", "baslik": "Tekrar eden ürünlerde fiyat endeksi", "olcu": "endeks · tutar değil",
                        "grup": "endeks", "hedef": "/analizler/fiyat", "hedef_ad": "Fiyat"},
    # Tur 7 M11 — para DIŞI aileler: nakit (TL-yıl) ve veri kalitesi (KAYIT sayısı). Para aileleriyle TOPLANMAZ.
    "acik-taahhut-tlyil": {"alan": "Nakit", "baslik": "Açık taahhütte bağlı sermaye", "olcu": "TL-yıl · para değil",
                        "grup": "nakit", "hedef": "/ozet", "hedef_ad": "Özet"},
    "yer-tutucu-tarih": {"alan": "Veri", "baslik": "Yer tutucu onay tarihi (01.01.2100)", "olcu": "kayıt · para değil",
                        "grup": "kalite", "hedef": "/analizler/surec-uyum", "hedef_ad": "Süreç ve uyum"},
    "kur-sapmasi":     {"alan": "Veri", "baslik": "Kur sapması (aynı para biriminde medyandan 10×)",
                        "olcu": "kayıt · para değil", "grup": "kalite", "hedef": "/siparisler", "hedef_ad": "Siparişler"},
    "tedarikci-tekrar": {"alan": "Veri", "baslik": "Tedarikçi kimlik tekrarı", "olcu": "kayıt · para değil",
                        "grup": "kalite", "hedef": "/tedarikciler", "hedef_ad": "Tedarikçiler"},
    # Mesaj 29 KAPI kararı 2 — düşük önem (para dışı, kayıt sayısı): teklif "nakliye dahil", ayrı nakliye ödendi
    "nakliye-celiski": {"alan": "Nakliye", "baslik": "Nakliye dahil denmiş, ayrı nakliye ödendi",
                        "olcu": "kayıt · para değil", "grup": "kalite", "hedef": "/analizler/nakliye",
                        "hedef_ad": "Nakliye ve ticari şartlar"},
}
PARA_DISI = ("nakit", "kalite")      # değer `deger` + `deger_birim`de; tutar_try HER ZAMAN None (para değil)
HESAP = ("bulgu", "temiz", "veri_yok", "kilitli", "kapsam_disi")
KANIT_EN_COK = 20
RISK_LISTE = 500            # /risk satır listesinin üst sınırı (uç `le=500`); sayılar bundan DEĞİL `totals`tan
SIRA_KURALI = ("TRY tutarı büyükten küçüğe; tutarı bilinmeyen (kur yok) bulgular sonra; endeks en sonda · farklı ölçüler "
               "toplanmaz (fırsat, kontrol dışı, maruz kalan, açık tutar ayrı ailelerdir)")
DURUMLAR = ("acik", "isaretli", "kapatildi", "yeniden_acildi")
NEDENLER = {"beklenen": "beklenen (kur, sözleşme)", "veri_hatasi": "veri hatası",
            "incelendi_islem_yok": "incelendi, işlem yok"}
ERP_NOTU = "ERP'ye hiçbir şey yazılmaz; durum yalnız bu uygulamada tutulur."


# ─── Kapsam ve kimlik ─────────────────────────────────────────────────────────────────────────────

def kapsam(year: Optional[int], company_id: Optional[int]) -> dict:
    """Bulgunun kapsamı: dönem + firma + alan süzgeci özeti (isteğin doğrulanmış `?f=` süzgeçleri, sıralı)."""
    # Tur 45-C: koşullu süzgeç (`alan~op:`) kimliğe koşul + argümanla girer; 'in' süzgecinin biçimi AYNEN (kayıtlı
    # bulguların kapsamı değişmez)
    f = [[s.alan, sorted(s.degerler), bool(s.bos)] + ([] if s.op == "in" else [s.op, s.spec])
         for s in sorted(aktif_alanlar(), key=lambda s: s.alan)]
    return {"year": year or None, "company_id": company_id or None, "f": f}


def kapsam_metni(k: dict) -> str:
    return json.dumps(k, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def kimlik(kural: str, k: dict) -> str:
    return hashlib.sha256(f"{kural}|{kapsam_metni(k)}".encode("utf-8")).hexdigest()[:32]


def imza(b: dict) -> str:
    """Bulgunun o anki içeriğinin karması (kapanışta saklanır; yeni veride farklıysa bulgu yeniden açılır).
    Geri çevrilemez: geçmiş kaydı kısıtlı izleyiciye başka firmanın toplamını göstermez."""
    ham = f"{b['hesap']}|{b['sayi']}|{round(b['tutar_try'] or 0)}|{b.get('endeks_son')}"
    if b.get("deger") is not None:          # para dışı aileler (Tur 7): eski kuralların imzası değişmez
        ham += f"|{round(b['deger'])}"
    return hashlib.sha256(ham.encode("utf-8")).hexdigest()[:16]


def kisitsiz_gorunum() -> bool:
    """Yönetici gibi tüm veriyi gören istek mi (firma kısıtı ve sütun kuralı yok)? Değilse istek KISITLI görünümdür:
    bulgu durumu (durum, kapanış nedeni, atanan, geçmiş) ne okunur ne yanıta girer, yeniden açma sınanmaz
    (KAPI kararı, denetim D3a B2 — kısıtsız hesap kısıtlı istekte HİÇ yapılmaz; çıkarım kanalı kalmaz)."""
    return aktif_izinli() is None and not siparis_kisitli()      # Tur 53-P6: "yalnız kendi" de kısıtlı görünüm


# ─── Yardımcılar ──────────────────────────────────────────────────────────────────────────────────

def _bos(kural: str) -> dict:
    return {"kural": kural, **KURALLAR[kural], "hesap": "veri_yok", "neden": None, "sayi": None, "birim": None,
            "deger": None, "deger_birim": None,
            "alt": None, "tutar_try": None, "kur_yok": 0, "haric": [], "tanim": None, "endeks_son": None,
            "seri": None,
            "kanit": {"sutunlar": [], "satirlar": [], "toplam": 0}, "not": None, "aralik": None}


def _yuvarla(v):
    return None if v is None else round(v, 2)


def _kanit(satirlar, sutunlar, anahtar=lambda r: r["tutar_try"], toplam=None, kesik=None):
    """Kanıt: ilk KANIT_EN_COK satır (TRY büyükten küçüğe) + `toplam` = TAM kümenin sayısı. Kaynak liste kesilmişse
    (`toplam` > liste boyu) `toplam` çağıran tarafından TAM sayaçtan verilir ve `kesik` metni listenin neyden
    seçildiğini söyler (denetim D3a B1/B5: sayı kesilmiş listenin boyu olamaz)."""
    satirlar = sorted(satirlar, key=lambda r: (anahtar(r) is None, -(anahtar(r) or 0)))
    tam = len(satirlar) if toplam is None else toplam
    return {"sutunlar": sutunlar, "satirlar": satirlar[:KANIT_EN_COK], "toplam": tam, "liste": len(satirlar),
            "kesik": kesik if tam > len(satirlar) else None, "_tum": satirlar}


def _satir(ad, alt, deger, tutar, cekmece=None):
    return {"ad": ad, "alt": alt, "deger": deger, "tutar_try": _yuvarla(tutar), "cekmece": cekmece}


def _siparis_kimligi_ekle(conn, items) -> None:
    """Sipariş kimliği = firma + sipariş tipi + no (denetim siparis-kimlik B4/B5): çekmecesi sipariş olan kanıt satırına
    `firma_kodu` + `siparis_tipi` eklenir (tek yer; kural fonksiyonları yalnız no yazar). Sayfalı uç `_tum`dan okur;
    `satirlar` aynı satır nesnelerini paylaşır."""
    satirlar = [r for x in items for kn in [x.get("kanit") or {}]
                for r in (kn.get("_tum") or kn.get("satirlar") or [])
                if isinstance(r, dict) and (r.get("cekmece") or {}).get("kind") == "siparis"]
    ids = sorted({r["cekmece"]["id"] for r in satirlar})
    harita = {}
    tip_adi = kod_adi(conn, "evrak_tipi")
    for i in range(0, len(ids), 900):
        parca = ids[i:i + 900]
        harita.update({r[0]: (r[1], r[2], r[3], tip_adi(r[2]), r[4], r[5]) for r in conn.execute(
            "SELECT po.id, c.code, po.order_type, c.name, po.tesis_id, po.tesis_durumu "
            "FROM purchase_orders po LEFT JOIN companies c ON c.id = po.company_id "
            f"WHERE po.id IN ({','.join('?' * len(parca))})", parca)})
    for r in satirlar:
        # Tur 38: + firma_adi / siparis_tipi_adi (Kod sözlüğü adı; yoksa kod) — ekranda kimlik adla, kod alanı aynen
        r["firma_kodu"], r["siparis_tipi"], r["firma_adi"], r["siparis_tipi_adi"], r["tesis_id"], r["tesis_durumu"] = harita.get(
            r["cekmece"]["id"], (None, None, None, None, None, None))
    tesis_svc.satir_etiketle(conn, satirlar)


def _pay(n, d) -> str:
    return f"%{M.tr_sayi(n / d * 100, 1)}" if d else "—"


# ─── Uyum (E2b) ───────────────────────────────────────────────────────────────────────────────────

def _uyum_kurallari(conn, year, company_id) -> list:
    from app.services.analytics import uyum as U
    u = U.uyum(conn, year, company_id)
    siparis_var = u["basis"]["siparis"] > 0

    # teklifsiz — teklif dayanaklı: sütun kuralı altında kapsam dışı (gizlenmez, 0 denmez)
    t = _bos("teklifsiz")
    bant = u["bantlar"]
    kd = kapsam_disi_durumu("teklif")
    t["tanim"] = bant["basis"]["text"]
    if kd:
        t.update(hesap="kapsam_disi", neden=kd["neden"])
    elif not siparis_var:
        t["neden"] = "bu seçimde sipariş yok"
    elif bant["status"] == "kilitli":
        t.update(hesap="kilitli", neden=bant["reason"])
    else:
        top = bant["toplam"]
        t.update(tutar_try=top["teklifsiz_try"],
                 kur_yok=bant["basis"]["kur_yok_siparis"], hesap="bulgu" if top["teklifsiz_try"] else "temiz",
                 alt=(f"harcamanın %{M.tr_sayi(top['teklifsiz_pct'], 0)}’i · {len(bant['rows'])} büyüklük bandı"
                      if top["teklifsiz_pct"] is not None else None))
        if bant["basis"]["kur_yok_siparis"]:
            t["haric"].append({"metin": "kur yok (sipariş)", "sayi": bant["basis"]["kur_yok_siparis"]})
        t["kanit"] = _kanit([_satir(b["label"], f"{M.tr_sayi(b['siparis'])} sipariş",
                                    f"%{M.tr_sayi(b['teklifsiz_pct'], 1)}" if b["teklifsiz_pct"] is not None else "—",
                                    b["teklifsiz_try"]) for b in bant["rows"] if b["siparis"]],
                            ["Bant", "Teklifsiz pay", "Teklifsiz TRY"])

    # onaysiz-buyuk
    o = _bos("onaysiz-buyuk")
    on = u["onaysiz"]
    o["baslik"] = f"{on['esik_metin']} üstü, onay kaydı boş sipariş"
    o["tanim"] = on["basis"]["text"]
    if not siparis_var:
        o["neden"] = "bu seçimde sipariş yok"
    else:
        o.update(sayi=on["siparis"], birim="sipariş", tutar_try=on["toplam_try"],
                 hesap="bulgu" if on["siparis"] else "temiz", kur_yok=on["basis"].get("kur_yok_siparis") or 0)
        o["kanit"] = _kanit([_satir(r["order_no"], r["supplier_name"], None, r["tutar_try"],
                                    {"kind": "siparis", "id": r["order_id"]}) for r in on["rows"]],
                            ["Sipariş · tedarikçi", "", "TRY"])

    # bolunmus
    b = _bos("bolunmus")
    bo = u["bolunmus"]
    b["tanim"] = bo["basis"]["text"]
    if not siparis_var:
        b["neden"] = "bu seçimde sipariş yok"
    elif bo["status"] == "kilitli":
        b.update(hesap="kilitli", neden=bo["reason"])
    else:
        b.update(sayi=bo["cift"], birim="grup", tutar_try=bo["toplam_try"], hesap="bulgu" if bo["cift"] else "temiz",
                 alt="aynı gün, firma, tedarikçi", kur_yok=bo["basis"].get("grup_kur_yok") or 0)
        b["kanit"] = _kanit([_satir(f"{r['supplier_name'] or '—'} · {r['gun']}", r["company_name"],
                                    f"{len(r['siparisler'])} sipariş · sınır {r['sinir_metin']}", r["toplam_try"],
                                    {"kind": "siparis", "id": r["siparisler"][0]}) for r in bo["rows"]],
                            ["Tedarikçi · gün", "Parçalar", "TRY"])
    return [t, o, b]


# ─── Risk (/risk tek kaynak) ve geç fatura (/risky-suppliers eşiği) ──────────────────────────────

def _risk_kurallari(conn, year, company_id) -> list:
    from app.routers.analytics import risk_analysis
    # TAM küme (limitsiz doğrudan çağrı): /risk açık sipariş listesini YAŞA göre sıralar — 500'de kesilmiş listeden
    # seçilen kanıt "en eski 500'ün en büyüğü" olurdu, gerçek en büyük TRY değil (KAPI, Tur 5 küçükler). Sayı/tutar
    # yine `totals`tan. Tek kaynak listesi kaynakta TRY'ye göre LİMİT ÖNCESİ sıralı: ilk RISK_LISTE satırı en büyük
    # TRY'leri zaten içerir, o liste eskisi gibi kesilir (B1/B5).
    r = risk_analysis(year=year, company_id=company_id, limit=sys.maxsize, offset=0)
    bs = r["basis"]

    t = _bos("tek-kaynak")
    ss = bs["single_source_products"]
    t["tanim"] = ss.get("tanim")
    t["not"] = ss.get("alan_suzgeci")
    if ss.get("no_data"):
        t["neden"] = "tek kaynak penceresinde alım yok (veri tarihi bilinmiyor)"
    else:
        tot = r["totals"]["single_source_products"]
        t.update(sayi=tot["count"], birim="ürün", tutar_try=tot["amount"], hesap="bulgu" if tot["count"] else "temiz",
                 alt="dönemde tek tedarikçi, ≥ 2 sipariş, harcama ≥ eşik (Ayarlar)",
                 kur_yok=ss.get("excluded_spend_unknown_no_rate") or 0)
        t["kanit"] = _kanit([_satir(x["product_name"], x["supplier_name"], f"{M.tr_sayi(x['order_count'])} sipariş",
                                    x["total_spend"], {"kind": "urun", "id": x["product_id"]})
                             for x in r["single_source_products"][:RISK_LISTE]], ["Ürün · tedarikçi", "Sipariş", "TRY"],
                            toplam=tot["count"],
                            kesik=f"kanıt Risk ekranı listesinin ilk {M.tr_sayi(RISK_LISTE)} ürününden seçildi")

    a = _bos("acik-90")
    old = bs["old_pending_orders"]
    a["tanim"] = old.get("tanim")
    esik = old.get("threshold_days")
    a["baslik"] = f"{M.tr_sayi(esik)} günden uzun açık kalem" if esik is not None else a["baslik"]
    if not old.get("reference_date"):
        a["neden"] = "veri tarihi yok (dönem tarihi olan sipariş yok)"
    else:
        rows = r["old_pending_orders"]              # TAM küme (/risk TRY'ye göre sıralı, X3); kanıt _kanit'te TRY'ye göre seçilir
        tot = r["totals"]["old_pending_orders"]
        en_eski = max((x["age_days"] for x in rows if x["age_days"] is not None), default=None)
        a.update(sayi=tot["count"], birim="sipariş", tutar_try=tot["amount"],
                 hesap="bulgu" if tot["count"] else "temiz", kur_yok=old.get("missing_rate") or 0,
                 alt=f"teslim yok · en eski {M.tr_sayi(en_eski)} gün" if en_eski is not None else "teslim yok")
        a["kanit"] = _kanit([_satir(x["order_no"], x["supplier_name"], f"{M.tr_sayi(x['age_days'])} gün",
                                    x["total_spend"], {"kind": "siparis", "id": x["order_id"]}) for x in rows],
                            ["Sipariş · tedarikçi", "Yaş", "TRY"], toplam=tot["count"])
    return [t, a, _gec_fatura(conn, year, company_id)]


def _gec_fatura(conn, year, company_id) -> dict:
    from app.routers.analytics import GEC_FATURA_BEKLEME, gec_fatura_frm
    g = _bos("faturasiz-30")
    ref = M.ref_date_firma(conn, company_id)
    esik = M.ayar(conn, "analiz_gec_fatura_esik_gun")
    g["baslik"] = f"{M.tr_sayi(esik)}+ gün geç fatura"
    g["tanim"] = (f"teslim durumu 'OK', fatura durumu 'Hiç' ve stok girişinden bu yana veri tarihine göre {M.tr_sayi(esik)} "
                  "günden fazla (Ayarlar › analiz_gec_fatura_esik_gun) — Riskli cari ile aynı küme; Risk ekranındaki "
                  "'faturası gelmemiş (tümü)' eşiksiz, AYRI kümedir")
    flt, fp = po_filter(year, company_id, kalem="oi")      # Tur 37-H: gec_fatura_frm kalem satırı `oi` (Risk ile aynı)
    if not ref:
        g["neden"] = "veri tarihi yok (dönem tarihi olan sipariş yok)"
        return g
    frm = gec_fatura_frm(flt)
    rows = [dict(x) for x in conn.execute(f"""
        SELECT oi.id AS item_id, po.id AS order_id, po.order_no, s.name AS supplier_name,
               {GEC_FATURA_BEKLEME} AS bekleme, {M.kalem_tl_sql()} AS tl
        {frm}""", [ref, ref, esik] + fp)]
    bilinen = [x["tl"] for x in rows if x["tl"] is not None]
    en_eski = max((x["bekleme"] for x in rows), default=None)
    g.update(sayi=len(rows), birim="kalem", tutar_try=sum(bilinen) if bilinen else None,
             hesap="bulgu" if rows else "temiz", kur_yok=len(rows) - len(bilinen),
             alt=f"en eski {M.tr_sayi(en_eski)} gün" if en_eski is not None else None)
    g["kanit"] = _kanit([_satir(x["order_no"], x["supplier_name"], f"{M.tr_sayi(x['bekleme'])} gün", x["tl"],
                                {"kind": "kalem", "id": x["item_id"]}) for x in rows],
                        ["Sipariş · tedarikçi", "Bekleme", "TRY"])
    return g


def _fatura_kurallari(conn, year, company_id, V) -> list:
    """mukerrer-fatura / fatura-farki: içgörü kartlarıyla AYNI tek tanım (I.*), süzgeçteki kalemler üzerinde."""
    m, f = _bos("mukerrer-fatura"), _bos("fatura-farki")
    tol, esik = M.miktar_toleransi(conn), M.ayar(conn, "fatura_birim_fiyat_esik_pct")
    m["tanim"], f["tanim"] = I.MUKERRER_KURALI, f"{I.FATURA_FARKI_KURALI} · {M.tolerans_metni(conn)}"
    if not V.dolu["invoice_unit_price"] and not V.dolu["invoice_no"]:
        from app.services.capabilities import katalog_yukle
        etiket = next(c["label"] for c in katalog_yukle()["sutunlar"] if c["key"] == "fatura_tutari_no")
        for b in (m, f):
            b.update(hesap="kilitli", neden=f"'{etiket}' sütunu yüklenince açılır")
        return [m, f]
    flt, fp = po_filter(year, company_id, kalem="oi")      # Tur 37-H: kalem düzeyi süzgeçte yalnız eşleşen kalemler
    ids = [r[0] for r in conn.execute(
        f"SELECT oi.id FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id WHERE 1=1 {flt}", fp)]
    ks = [V.by_id[i] for i in ids if i in V.by_id]
    if not V.dolu["invoice_no"]:
        m.update(hesap="kilitli", neden="'Fatura no' sütunu yüklenince açılır")
    else:
        g = I.mukerrer_fatura_gruplari(ks)
        gr = g["gruplar"]
        bilinen = [x["tutar_try"] for x in gr if x["tutar_try"] is not None]
        m.update(sayi=len(gr), birim="fatura no", hesap="bulgu" if gr else "temiz",
                 tutar_try=sum(bilinen) if bilinen else None,
                 kur_yok=sum(x["tutar_bilinmeyen"] for x in gr),
                 alt=f"{M.tr_sayi(g['incelenen'])} faturalı kalem incelendi"
                     + (f" · {M.supheli_metni(g['supheli'])}" if g["supheli"] else ""))   # Tur 47 G: TL'ye girmez
        if not g["incelenen"]:
            m.update(hesap="veri_yok", neden="süzgeçte fatura no dolu kalem yok", sayi=None, birim=None)
        m["kanit"] = _kanit([_satir(x["fatura_no"], V.ad("suppliers", x["supplier_id"]),
                                    f"{M.tr_sayi(len(x['siparis']))} sipariş", x["tutar_try"],
                                    {"kind": "siparis", "id": x["siparis"][1]}) for x in gr],
                            ["Fatura no · tedarikçi", "Sipariş", "TRY"])
    if not V.dolu["invoice_unit_price"]:      # Tur 47 B: fatura tutarı = fatura br × gelen (invoice_amount yok)
        f.update(hesap="kilitli", neden="'Fatura birim fiyatı' sütunu yüklenince açılır")
    else:
        o = I.fatura_farki_ozeti(ks, esik, tol)
        if not o["karsilastirilan"]:
            f["neden"] = ("süzgeçte karşılaştırılabilir kalem yok (fatura birim fiyatı ve sipariş birim fiyatı > 0)"
                          + (f" · {M.supheli_metni(o['supheli'], o.get('satir_toplami', 0))}" if o["supheli"] else ""))
        else:
            fark = {k["id"]: sum(I.fatura_farki_kalemi(k, esik, tol)[1:]) for k in o["farkli_kalemler"]}
            fazla = [k for k in o["farkli_kalemler"] if fark[k["id"]] > 0]
            f.update(sayi=len(fazla), birim="kalem", hesap="bulgu" if fazla else "temiz", tutar_try=o["fazla_try"],
                     kur_yok=sum(1 for k in fazla if k["kur"] is None),
                     alt=f"{M.tr_sayi(o['karsilastirilan'])} kalem karşılaştırıldı · eksik faturalanan "
                         f"{M.tr_sayi(o['eksik_kalem'])} kalem ayrı (bulgu değil)"
                         + (f" · fiyatsız faturalı {M.tr_sayi(o['fiyatsiz_faturali'])} kalem (fatura br 0)"
                            if o["fiyatsiz_faturali"] else "")
                         + (f" · {M.supheli_metni(o['supheli'], o.get('satir_toplami', 0))}" if o["supheli"] else ""))
            f["kanit"] = _kanit([_satir(k["order_no"], V.ad("suppliers", k["supplier_id"]),
                                        # Tur 47 G: 'tl' sınıfında fatura TL yazılmış — etiketi TL
                                        (f"{I._fiyat(k['amount_excl_tax'])} → {I._fiyat(M.fatura_tutari(k))} {k['cur']}"
                                         if I.fatura_para_birimi(k) == k["cur"] else
                                         f"{I._fiyat(k['amount_excl_tax'])} {k['cur']} → "
                                         f"{I._fiyat(M.fatura_tutari(k))} {I.fatura_para_birimi(k)}"),
                                        I._tl_carp(fark[k["id"]], k),
                                        {"kind": "kalem", "id": k["id"]}) for k in fazla],
                                ["Sipariş · tedarikçi", "Sipariş → fatura", "TRY"])
    return [m, f]


# ─── Teklif (quotes/savings) ──────────────────────────────────────────────────────────────────────

def _teklif_kurali(conn, year, company_id, V) -> dict:
    from app.services.analytics.tasarruf import tasarruf
    e = _bos("en-ucuz-teklif")
    kd = kapsam_disi_durumu("teklif")
    if kd:
        e.update(hesap="kapsam_disi", neden=kd["neden"])
        return e
    ts = tasarruf(conn, year, company_id)
    bs = ts["basis"]
    e["tanim"] = bs["tanim"]
    _kural_harici_yaz(e, bs.get("kalici_kural"))
    if not bs["quotes_in_scope"]:
        e["neden"] = "teklif dökümü yüklenmedi — en ucuz teklif sınanamaz"
        return e
    if not bs["items_matched"]:
        e["neden"] = "hiçbir sipariş kalemi bir teklife bağlanamadı (ürün kodu eşleşmiyor)"
        return e
    from app.services.analytics.tasarruf import TOPLAM_MALIYET_FARKI_KURALI, toplam_maliyet_farki
    satir, onbellek = [], {}
    for it in ts["items"]:
        if (it["saving"] or 0) <= 0:      # rakipsiz kalem (None) bulgu değil
            continue
        # tasarruf kalemin para biriminde → siparişin kuru (tasarruf.toplam_try ile AYNI kur: spend_sql("1.0"))
        tl = it["saving"] * it["kur"] if it["kur"] is not None else None
        r = _satir(it["product_name"], it["supplier_name"],
                   f"{I._fiyat(it['unit_price'])} → rakip en ucuz {I._fiyat(it['min_quote_price'])} {it['currency']}",
                   tl, {"kind": "kalem", "id": it["item_id"]})
        # m29a (Mesaj 29 §2.2, KAPI 5): ikinci sayı (bilinen toplam maliyet farkı) + ticari şart satır notu
        tm = toplam_maliyet_farki(conn, it, onbellek)
        r["toplam_maliyet_try"], r["not"] = tm["tutar_try"], tm["not"]
        satir.append(r)
    n = len(satir)
    tt = ts["toplam_try"]       # Tur 17 H7: tasarruf bulucu ile AYNI sayı (tek hesap)
    bilinen = [r["toplam_maliyet_try"] for r in satir if r["toplam_maliyet_try"] is not None]
    e["toplam_maliyet"] = {"tutar_try": round(sum(bilinen), 2) if bilinen else None, "bilinen": len(bilinen),
                           "toplam": n, "bilinmiyor": n - len(bilinen),
                           "sart_farkli": sum(1 for r in satir if r["not"].startswith("fark ticari")),
                           "kural": TOPLAM_MALIYET_FARKI_KURALI}
    tm_alt = (f" · bilinen toplam maliyet farkı {M.tr_sayi(e['toplam_maliyet']['tutar_try'])} TL "
              f"({len(bilinen)} / {n} kalem)" if bilinen else (" · toplam maliyet farkı bilinmiyor" if n else ""))
    e.update(sayi=n, birim="kalem", tutar_try=tt["tutar"], kur_yok=tt["kur_yok"], tutar_adi=tt["ad"],
             hesap="bulgu" if n else "temiz",
             alt=f"teklife bağlı kalemlerin {_pay(n, bs['items_matched'])}’i" + tm_alt)
    e["kanit"] = _kanit(satir, ["Ürün · tedarikçi", "Fiyat", "TRY", "Toplam maliyet farkı · bilinen", "Ticari şart"])
    return e


def _ek_siparis_kurali(conn, year, company_id) -> dict:
    """Tur 42 L1 "Teklifsiz ek sipariş": önceki teklif referansına bağlanan (tasarruf.onceki_teklif_seti — TEK kural)
    ve aynı tedarikçinin önceki talepten de sipariş aldığı kalemler. Tutar = kalem tutarı (birim fiyat × miktar, siparişin
    kuruyla TL; kur yok hariç, sayılır). Kanıt satırı: ürün · tedarikçi, önceki teklif notu, önceki sipariş no."""
    from app.services.analytics.tasarruf import ONCEKI_TEKLIF_KURALI, tasarruf
    e = _bos("teklifsiz-ek-siparis")
    kd = kapsam_disi_durumu("teklif")
    if kd:
        e.update(hesap="kapsam_disi", neden=kd["neden"])
        return e
    ts = tasarruf(conn, year, company_id)
    e["tanim"] = ONCEKI_TEKLIF_KURALI
    if not ts["basis"]["quotes_in_scope"]:
        e["neden"] = "teklif dökümü yüklenmedi — önceki teklif sınanamaz"
        return e
    ek = [o for o in (ts.get("kalem_onceki") or {}).values() if o["ek_siparis"]]
    satir = []
    for o in ek:
        r = _satir(o["product_name"], o["supplier_name"],
                   f"{o['not']} · önceki sipariş {', '.join(o['onceki_siparis'])}", o["tutar_try"],
                   {"kind": "kalem", "id": o["item_id"]})
        r["order_no"], r["onceki_siparis"] = o["order_no"], o["onceki_siparis"]
        satir.append(r)
    bilinen = [r["tutar_try"] for r in satir if r["tutar_try"] is not None]
    n = len(satir)
    e.update(sayi=n, birim="kalem", tutar_try=round(sum(bilinen), 2) if bilinen else None,
             kur_yok=n - len(bilinen), hesap="bulgu" if n else "temiz",
             alt=(f"önceki teklife bağlanan {ts['basis']['onceki_teklif']['kalem']} kalemin {n}’i"
                  if n else None))
    e["kanit"] = _kanit(satir, ["Ürün · tedarikçi", "Önceki teklif · önceki sipariş", "TRY"])
    return e


# ─── Fiyat: içgörü motorunun kalem fonksiyonları toplu ────────────────────────────────────────────

SUPHE_ONEK = "birim/kayıt şüphesi"


def _kalem_kurali(kural, V, ks, fn, ton, deger, alt_bicim):
    """`fn` (içgörü kalem fonksiyonu) süzgeçteki her kaleme çağrılır; `ton` tonundaki hesaplanmış satırlar bulgudur."""
    b = _bos(kural)
    if not ks:
        b["neden"] = "bu seçimde sipariş kalemi yok"
        return b
    karsi, suphe, bulgu = 0, 0, []
    for k in ks:
        r = fn(V, k)
        if r["status"] == "hesaplandi":
            karsi += 1
            if r["tone"] == ton:
                bulgu.append((k, r))
        elif (r["reason"] or "").startswith(SUPHE_ONEK):
            suphe += 1
    if suphe:
        b["haric"].append({"metin": "birim/kayıt şüphesi (>10×)", "sayi": suphe})
    if not karsi:
        b["neden"] = "karşılaştırılabilir kalem yok (" + {
            "son-alim-pahali": "bu seçimdeki kalemlerin aynı firmada önceki alımı yok",
            "hep-en-ucuz": "ürünler dönemde tek tedarikçiden alındı",
            "kardes-firma": "görebildiğiniz başka firma aynı ürünü almadı"}[kural] + ")"
        return b
    bilinen = [r["impact_try"] for _, r in bulgu if r["impact_try"] is not None]
    kursuz = sum(1 for k, r in bulgu if r["impact_try"] is None and k["kur"] is None)
    miktarsiz = sum(1 for k, r in bulgu if r["impact_try"] is None and k["kur"] is not None)
    if miktarsiz:
        b["haric"].append({"metin": "miktar yok", "sayi": miktarsiz})
    b.update(sayi=len(bulgu), birim="kalem", tutar_try=sum(bilinen) if bilinen else None, kur_yok=kursuz,
             hesap="bulgu" if bulgu else "temiz", alt=alt_bicim(bulgu, karsi),
             tanim=(bulgu[0][1]["basis"]["text"] if bulgu else None))
    b["kanit"] = _kanit([_satir(V.ad("products", k["product_id"]), V.ad("suppliers", k["supplier_id"]),
                                deger(V, k, r), r["impact_try"], {"kind": "kalem", "id": k["id"]}) for k, r in bulgu],
                        ["Ürün · tedarikçi", "Fiyat", "TRY"])
    return b


KURAL_HARIC_METNI = "kalıcı kural gereği hariç kalem"
KURAL_GIZLI_METNI = "{n} bulgu kural gereği gösterilmiyor"


def _kural_suz(conn, ks):
    """(kalan kalemler, kural gereği çıkan kalemler) — OKUYUCUNUN kapsamındaki etkin kalıcı kurallar (HT.etkin_kurallar,
    Fiyat ekranı _kural_suz ile aynı eşleşme). Kural yoksa liste birebir."""
    from app.services import haric_tutma as HT
    kurallar = HT.etkin_kurallar(conn)
    if not kurallar:
        return ks, []
    kalan, _ = HT.kalemleri_suz(kurallar, ks)
    ic = {id(k) for k in kalan}
    return kalan, [k for k in ks if id(k) not in ic]


def _kural_harici_yaz(b: dict, kapsam_kural) -> None:
    """Kaynağı (Fiyat ekranı / tasarruf) kuralı zaten uygulayan bulguda kaç kalemin kural gereği hesaba girmediği."""
    n = (kapsam_kural or {}).get("cikarilan_kalem")
    if n:
        b["haric"].append({"metin": KURAL_HARIC_METNI, "sayi": n})


def kural_ozeti(items: list):
    """Bulgular yanıtının `basis.kalici_kural`ı: kural gereği gösterilmeyen (kanıt satırı olmayan) bulgu sayısı. Hiçbir
    bulguda kural etkisi yoksa None (alan yazılmaz, yanıt birebir eski)."""
    etkili = [b for b in items if any(h["metin"] == KURAL_HARIC_METNI for h in b.get("haric") or [])]
    if not etkili:
        return None
    n = sum(b.get("kural_gizlenen") or 0 for b in items)
    return {"gizlenen": n, "metin": KURAL_GIZLI_METNI.format(n=n) if n else None,
            "kurallar": {b["kural"]: next(h["sayi"] for h in b["haric"] if h["metin"] == KURAL_HARIC_METNI)
                         for b in etkili},
            "kural": "kalıcı hariç tutma kuralına giren ürün / kalem fiyat ve tasarruf bulgusu üretmez; sayı "
                     "'gizlenen'de, kural başına hesaba girmeyen kalem 'kurallar'da"}


def _fiyat_kurallari(conn, year, company_id, V, F) -> list:
    """son-alim-pahali: içgörü kalem fonksiyonu (Fiyat ekranının `onceki_alim`i ile birebir). hep-en-ucuz ve kardes-firma:
    bağlandıkları Fiyat ekranının hesabı (`F` = analiz_ekranlari.fiyat, dönem ortalaması, X6) TEK KAYNAK (KAPI takip
    kararı 1) — bulgu sayısı/tutarı = Fiyat ekranı. Kalem çekmecesi içgörüsü değişmez."""
    flt, fp = po_filter(year, company_id, kalem="oi")      # Tur 37-H: kalem düzeyi süzgeçte yalnız eşleşen kalemler
    ids = [r[0] for r in conn.execute(
        f"SELECT oi.id FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id WHERE 1=1 {flt}", fp)]
    ks = [V.by_id[i] for i in ids if i in V.by_id]
    donem = year or None
    # F4 (pano yalan söylemez): kalıcı hariç tutma kuralına giren kalem "pahalı alım" bulgusu ÜRETMEZ — Fiyat ekranı
    # (`F`, tutarın kaynağı) aynı kalemleri zaten süzüyordu; sayı süzülmüyordu (sayı ≠ tutar). Gizlenen bulgu sayılır.
    ks, gizli = _kural_suz(conn, ks)
    son = _kalem_kurali(
        "son-alim-pahali", V, ks, lambda V, k: I._k_onceki(V, k, donem=donem), "kotu",
        lambda V, k, r: f"{I._fiyat(r['basis']['onceki_fiyat'])} → {I._fiyat(k['unit_price'])} {k['cur']} · "
                        f"%{M.tr_sayi(r['value'], 1)}",
        lambda b, n: f"önceki alımı olan {M.tr_sayi(n)} kalemin {_pay(len(b), n)}’i")
    if gizli:
        n_kalem = len(gizli)
        n_bulgu = sum(1 for k in gizli if (r := I._k_onceki(V, k, donem=donem))["status"] == "hesaplandi"
                      and r["tone"] == "kotu")
        son["haric"].append({"metin": KURAL_HARIC_METNI, "sayi": n_kalem})
        son["kural_gizlenen"] = n_bulgu
    if son["hesap"] == "bulgu":
        # D1: TL toplamı Fiyat ekranının toplamıyla AYNI fonksiyon ve TEK yuvarlama noktası (kalem etkileri ham toplanır,
        # toplam bir kez yuvarlanır — kalem başına yuvarlanmış impact_try toplanmaz)
        son["tutar_try"] = F["onceki_alim"]["etki_try"]
    son["tanim"] = ("Σ (son birim fiyat − aynı firmadaki önceki birim fiyat) × miktar × kalemin kendi kuru · yalnız fiyatı "
                    f"%{M.tr_sayi(M.SAPMA_NOTR_PCT, 0)}'den fazla artanlar (±%{M.tr_sayi(M.SAPMA_NOTR_PCT, 0)} sınır dahil nötr) · "
                    f"{I.donem_anlami(donem)} · aynı ürün kodu, aynı para birimi, aynı ölçü birimi; aynı gün birden çok "
                    "önceki alım varsa o günün miktar ağırlıklı ortalaması (Fiyat ekranı 'önceki alıma göre pahalı' ile aynı)")
    # Tur 36-D2 (DENETIM B4): kanıt Fiyat ekranının ilk-N listesi değil TAM listesi (aynı hesap) — Kayıtlar sekmesi
    # sayaç kadar satır getirir; sayı/tutar yine F'den (Fiyat ekranıyla aynı)
    from app.routers.analiz_ekranlari import fiyat_firsat_tam
    T = fiyat_firsat_tam(conn, year, company_id)
    out = [son, _konsolidasyon_kurali(F["konsolidasyon"], T["konsolidasyon"]["satirlar"]),
           _kardes_kurali(F["kardes"], T["kardes"]["satirlar"])]
    for b in out[1:]:
        _kural_harici_yaz(b, (F.get("basis") or {}).get("kalici_kural"))
    return out


def _konsolidasyon_kurali(k, tam_satirlar=None) -> dict:
    b = _bos("hep-en-ucuz")
    b["tanim"] = k["kural"] + " (Fiyat ekranı 'konsolidasyon fırsatı' ile aynı hesap)"
    if k["suphe_disi"]:
        b["haric"].append({"metin": "birim/kayıt şüphesi (>10×)", "sayi": k["suphe_disi"]})
    if k["miktar_yok"]:
        b["haric"].append({"metin": "miktar yok", "sayi": k["miktar_yok"]})
    b["kur_yok"] = k["kur_yok"]
    if k["neden"] == "kalem_yok":
        b["neden"] = "aynı ürünü (aynı kod, para birimi, birim) en az 2 tedarikçiden alan ürün yok"
        return b
    if k["neden"] == "kur_yok":
        b["neden"] = f"fark var ama kalemlerin kuru/miktarı yok (kur yok {M.tr_sayi(k['kur_yok'])}) — TRY hesaplanamadı"
        return b
    b.update(sayi=k["kalem"], birim="kalem", tutar_try=k["toplam_try"], hesap="bulgu" if k["kalem"] else "temiz",
             alt=f"{M.tr_sayi(k['urun'])} ürün · {I.KARSILASTIRMA_KURALI}")
    satir = [_satir(r["product_name"], None, "ürün toplamı", r["etki_try"], {"kind": "urun", "id": r["product_id"]})
             for r in (k["satirlar"] if tam_satirlar is None else tam_satirlar)]
    b["kanit"] = _kanit_sirali_tl(satir, ["Ürün", "Kapsam", "TRY"], k["urun"],
                                  "kanıt Fiyat ekranının 'konsolidasyon fırsatı' listesinden")
    return b


def _kardes_kurali(k, tam_satirlar=None) -> dict:
    b = _bos("kardes-firma")
    b["tanim"] = k["kural"] + " (Fiyat ekranı 'kardeş firma farkı' ile aynı hesap)"
    b["kur_yok"] = k["kur_yok"]
    if k["neden"] == "kalem_yok":
        b["neden"] = "görebildiğiniz en az 2 firmanın aldığı ortak ürün yok (aynı kod, para birimi, birim)"
        return b
    if k["neden"] in ("kur_yok", "miktar_yok"):
        b["neden"] = "ortak ürün var ama kalemlerin " + ("kuru" if k["neden"] == "kur_yok" else "miktarı") +                      " yok — TRY hesaplanamadı"
        return b
    ust, alt = k["etki_ucuza_try"], k["etki_ortalamaya_try"]
    b.update(sayi=k["anahtar"], birim="ürün", tutar_try=ust, hesap="bulgu" if ust else "temiz",
             aralik={"alt": _yuvarla(alt), "ust": _yuvarla(ust)},
             alt=(f"alt: grup ortalamasına {M.tr_sayi((alt or 0) / 1e6, 1)} Mn · üst: grup en ucuzuna "
                  f"{M.tr_sayi((ust or 0) / 1e6, 1)} Mn"))
    satir = [_satir(r["product_name"], f"{r['pahali_firma'] or '—'} → {r['ucuz_firma'] or '—'}",
                    f"%{M.tr_sayi(r['fark_pct'], 1)} · {r['currency']}", r["etki_try"],
                    {"kind": "urun", "id": r["product_id"]})
             for r in (k["satirlar"] if tam_satirlar is None else tam_satirlar)]
    b["kanit"] = _kanit_sirali_tl(satir, ["Ürün · pahalı → ucuz firma", "Fark", "TRY (üst)"], k["anahtar"],
                                  "kanıt Fiyat ekranının 'kardeş firma farkı' listesinden")
    return b


def _kanit_sirali_tl(satirlar, sutunlar, toplam, kaynak):
    """Fiyat ekranı listesinden gelen kanıt (sıra kaynağın sırası korunur — Fiyat ekranıyla aynı). `_kanit` sözleşmesi:
    `toplam` TAM küme, `liste` satır sayısı, `_tum` tam liste (sayfalı uç); liste toplamdan kısaysa `kesik` nedeni
    SÖYLER (sessiz kesme yok)."""
    return {"sutunlar": sutunlar, "satirlar": satirlar[:KANIT_EN_COK], "toplam": toplam, "liste": len(satirlar),
            "kesik": (f"{kaynak} — liste {M.tr_sayi(len(satirlar))} / {M.tr_sayi(toplam)} satır"
                      if toplam > len(satirlar) else None), "_tum": satirlar}


def _endeks_kurali(F) -> dict:
    e = _bos("fiyat-endeksi")
    en = F["endeks"]
    e["tanim"] = en["kural"]
    _kural_harici_yaz(e, (F.get("basis") or {}).get("kalici_kural"))
    tl = next((s for s in en["seriler"] if s["currency"] == "TL"), None)
    diger = [s["currency"] for s in en["seriler"] if s["currency"] != "TL"]
    if diger:
        e["not"] = "yalnız TRY ile alınanlar; ayrı seriler: " + ", ".join(diger) + " (Fiyat ekranı)"
    if tl is None or not tl["urun"]:
        e["neden"] = "TRY ile ardışık iki ayda alınan tekrar eden ürün yok — endeks kurulamadı"
        return e
    # Tur 37-A: önce/sonra serisi — Fiyat ekranının TL zincir endeksinin KENDİSİ (kopya hesap yok); `n` = ayın eşleşen
    # ürün sayısı (basis), baz ay = 100; zincir koptuysa sonraki aylar null (taşınmaz, 0 değil)
    e["seri"] = {"aylar": en["aylar"], "degerler": tl["degerler"], "n": tl["eslesen_urun"], "baz_ay": tl["baz_ay"],
                 "para_birimi": "TRY"}
    if tl["degisim_pct"] is None:
        e["neden"] = "zincir koptu: bir ayda eşleşen ürün yok — dönem sonu endeksi bilinmiyor"
        return e
    e.update(sayi=tl["urun"], birim="ürün", endeks_son=tl["son"], hesap="bulgu" if tl["degisim_pct"] > 0 else "temiz",
             alt=f"dönemde 100 → {M.tr_sayi(tl['son'], 0)} · TRY ile alınanlar")
    return e


# ─── Para dışı aileler (Tur 7 M11): nakit TL-yıl + veri kalitesi (kayıt) ────────────────────────────

def _kanit_sirali(satirlar, sutunlar, sira):
    """Para dışı kanıt: satırlar `sira` anahtarına göre (büyükten küçüğe), TRY sütunu yok."""
    satirlar = sorted(satirlar, key=lambda r: -r.pop("_s"))
    return {"sutunlar": sutunlar, "satirlar": satirlar[:KANIT_EN_COK], "toplam": len(satirlar), "liste": len(satirlar),
            "kesik": None, "_tum": satirlar}


def _para_disi_kurallar(conn, year, company_id) -> list:
    """Hesap TEK kaynağından: app.routers.analiz_ekranlari (tl_yil / kur_sapmasi / tedarikci_tekrari — Özet ve Risk ile
    aynı fonksiyonlar) + uyum._yer_tutucu (Süreç ve uyum ile aynı)."""
    from app.routers import analiz_ekranlari as A
    from app.services.analytics import uyum as U
    # Tur 37-H: kur sapması kalem satırı (`oi`) okur → kalem kapsamlı; tedarikçi tekrarı sipariş düzeyi (yalnız `po`)
    flt, fp = po_filter(year, company_id, kalem=None)
    kflt, kfp = po_filter(year, company_id, kalem="oi")
    ks = A._kalemler(conn, year, company_id)

    n = _bos("acik-taahhut-tlyil")
    ty = A.tl_yil(ks, M.ref_date_firma(conn, company_id))
    n["tanim"] = ty["kural"] + " · " + A.ACIK_TAAHHUT_KURALI
    n["kur_yok"] = ty["kur_yok"]
    if ty["tarih_yok"]:
        n["haric"].append({"metin": "dönem tarihi yok / yer tutucu", "sayi": ty["tarih_yok"]})
    if ty["tutar_yok"]:
        n["haric"].append({"metin": "tutar boş", "sayi": ty["tutar_yok"]})
    if ty["tl_yil"] is None and ty["kur_yok"]:
        n["neden"] = f"açık taahhüdün kuru yok (kur yok {M.tr_sayi(ty['kur_yok'])}) — TL-yıl hesaplanamadı"
    elif ty["tl_yil"] is None and ty["acik_kalem"]:
        # açık kalem var ama hepsi tarihsiz / tutarsız: "temiz 0" değil veri yok (T8B B3)
        n["neden"] = (f"açık kalemlerin dönem tarihi ya da tutarı yok (tarih yok {M.tr_sayi(ty['tarih_yok'])}, "
                      f"tutar boş {M.tr_sayi(ty['tutar_yok'])}) — TL-yıl hesaplanamadı")
    elif ty["tl_yil"] is None:
        n.update(hesap="temiz", sayi=0, birim="sipariş", deger_birim="TL-yıl")
    else:
        # sayı = Özet 'Açık taahhüt' siparişi (aynı küme); TL-yılı hesaplanamayan sipariş haric'te söylenir (Tur 17)
        if ty["acik_siparis"] > ty["siparis"]:
            n["haric"].append({"metin": "TL-yılı hesaplanamayan sipariş (kur yok / tarih yok)",
                               "sayi": ty["acik_siparis"] - ty["siparis"]})
        n.update(hesap="bulgu" if ty["tl_yil"] > 0 else "temiz", sayi=ty["acik_siparis"], birim="sipariş",
                 deger=ty["tl_yil"], deger_birim="TL-yıl", alt=f"veri tarihi {I._tarih(ty['reference_date'])}")
        n["kanit"] = _kanit_sirali([{**_satir(r["order_no"], f"{M.tr_sayi(r['yas'])} gün · {M.tr_sayi(r['tutar_try'])} TRY",
                                              f"{M.tr_sayi(r['tl_yil'])} TL-yıl", None,
                                              {"kind": "siparis", "id": r["order_id"]}), "_s": r["tl_yil"]}
                                    for r in ty["satirlar"]], ["Sipariş", "Yaş · açık tutar", "TL-yıl"], "tl_yil")

    y = _bos("yer-tutucu-tarih")
    # Tur 63-C (hız): Süreç ve uyum ekranının KENDİ yer tutucu sonucu (uyum önbelleğinden; aynı `_yer_tutucu` aynı kalem
    # kümesinde — kalemlere eklenen teklif durumu bu hesaba girmez). Eskiden kalemler + sipariş özetleri burada ikinci kez
    # kuruluyordu (60 bin satırda ~0,8 sn, soğuk açılışın ~%10'u).
    yt = U.uyum(conn, year, company_id)["yer_tutucu"]
    y.update(tanim=yt["basis"]["text"], hesap="bulgu" if yt["siparis"] else "temiz", sayi=yt["siparis"],
             birim="kayıt", deger=yt["siparis"], deger_birim="kayıt",
             alt=f"{M.tr_sayi(yt['yalniz_yer_tutucu'])} siparişte hiç gerçek onay adımı yok")
    y["kanit"] = _kanit_sirali([{**_satir(r["order_no"], r["supplier_name"],
                                          "onay tarihi 2100" if r["onay_tarihi_yer_tutucu"]
                                          else f"{r['yer_tutucu_adim']} yer tutucu adım", None,
                                          {"kind": "siparis", "id": r["order_id"]}), "_s": -r["order_id"]}
                                for r in yt["rows"]], ["Sipariş · tedarikçi", "Onay alanı", ""], "no")

    k = _bos("kur-sapmasi")
    kr = A.kur_sapmasi(conn, kflt, kfp)
    k.update(tanim=kr["kural"], sayi=kr["sayi"], birim="kayıt", deger=kr["sayi"], deger_birim="kayıt",
             hesap="bulgu" if kr["sayi"] else "temiz", alt=f"{M.tr_sayi(kr['kurlu_siparis'])} kurlu dövizli sipariş")
    if kr["belirsiz"]:
        k["haric"].append({"metin": "az örnekli para birimi (belirsiz)", "sayi": kr["belirsiz"]})
    k["kanit"] = _kanit_sirali([{**_satir(r["order_no"], r["cur"], f"kur {M.tr_sayi(r['kur'], 4)} · medyan "
                                          f"{M.tr_sayi(r['medyan'], 4) if r['medyan'] is not None else '—'}", None,
                                          {"kind": "siparis", "id": r["order_id"]}), "_s": -r["order_id"]}
                                for r in kr["satirlar"]], ["Sipariş · para birimi", "Kur", ""], "no")

    t = _bos("tedarikci-tekrar")
    tt = A.tedarikci_tekrari(conn, flt, fp)
    t.update(tanim=tt["kural"], sayi=tt["sayi"], birim="kayıt", deger=tt["sayi"], deger_birim="kayıt",
             hesap="bulgu" if tt["sayi"] else "temiz",
             alt=f"{M.tr_sayi(tt['kume'])} küme · {M.tr_sayi(tt['tedarikci'])} tedarikçi")
    t["kanit"] = _kanit_sirali([{**_satir(" · ".join(x["supplier_name"] or "—" for x in v), None, f"{len(v)} kayıt",
                                          None, {"kind": "tedarikci", "id": v[0]["supplier_id"]}), "_s": len(v)}
                                for v in tt["kumeler"]], ["Küme", "", "Kayıt"], "kayit")
    return [n, y, k, t]


def _nakliye_celiski(conn, year, company_id) -> dict:
    """Tek kaynak: nakliye.celiski_siparisleri (sipariş çekmecesi `celiski` ile aynı tanım). Nakliye kuralı yoksa ya da
    tekliflerde Yükleme Tipi hiç yoksa veri_yok + neden (0 değil)."""
    from app.services.analytics import nakliye as N
    flt, fp = po_filter(year, company_id, kalem="oi")
    c = N.celiski_siparisleri(conn, flt, fp)
    b = _bos("nakliye-celiski")
    b["tanim"] = c["kural"]
    if c["neden"]:
        b["neden"] = c["neden"]
        return b
    xs = c["satirlar"]
    tl = [x["tutar_try"] for x in xs if x["tutar_try"] is not None]
    b.update(hesap="bulgu" if xs else "temiz", sayi=len(xs), birim="sipariş", deger=len(xs), deger_birim="kayıt",
             kur_yok=sum(x["kur_yok"] for x in xs),
             alt=(f"ayrı ödenen nakliye {M.tr_sayi(sum(tl))} TL" if tl else None))
    b["kanit"] = _kanit_sirali([{**_satir(x["order_no"], x["tedarikci"],
                                          ("sipariş: nakliye dahil · ayrı " if x.get("kaynak") == "siparis" else
                                           f"teklif {x['teklif_no'] or '—'} nakliye dahil · ayrı ")
                                          + f"{M.tr_sayi(x['tutar_try']) if x['tutar_try'] is not None else 'kur yok'} TL",
                                          None, {"kind": "siparis", "id": x["order_id"]}), "_s": x["tutar_try"] or 0}
                                for x in xs], ["Sipariş · tedarikçi", "Kaynak · ayrı nakliye", ""], "tutar")
    return b


# ─── Hesap (önbellekli) + sıra ────────────────────────────────────────────────────────────────────

TEKLIF_DAYANAKLI = ("teklifsiz", "en-ucuz-teklif", "teklifsiz-ek-siparis")


def _hesapla(conn, year, company_id) -> list:
    flt, fp = po_filter(year, company_id, kalem=None)      # sipariş sayacı (kalem satırı yok)
    siparis = conn.execute(f"SELECT COUNT(*) FROM purchase_orders po WHERE 1=1 {flt}", fp).fetchone()[0]
    if not siparis:
        # Seçimde sipariş yok: hiçbir kural "0" demez (yaş/pencere kuralları veri tarihine bakıp boş küme döndürse de)
        out = []
        kd = kapsam_disi_durumu("teklif")
        for kural in KURALLAR:
            b = _bos(kural)
            if kd and kural in TEKLIF_DAYANAKLI:
                b.update(hesap="kapsam_disi", neden=kd["neden"])
            else:
                b["neden"] = "bu seçimde sipariş yok"
            out.append(b)
        return out
    from app.routers.analiz_ekranlari import fiyat
    V = I._veri(conn)
    F = fiyat(conn, year, company_id)          # Fiyat ekranı: endeks + konsolidasyon + kardeş (tek kaynak)
    out = (_uyum_kurallari(conn, year, company_id) + _risk_kurallari(conn, year, company_id)
           + [_teklif_kurali(conn, year, company_id, V), _ek_siparis_kurali(conn, year, company_id)]
           + _fiyat_kurallari(conn, year, company_id, V, F)
           + [_endeks_kurali(F)] + _para_disi_kurallar(conn, year, company_id)
           + _fatura_kurallari(conn, year, company_id, V) + [_nakliye_celiski(conn, year, company_id)])
    _siparis_kimligi_ekle(conn, out)
    for b in out:
        b["tutar_try"] = _yuvarla(b["tutar_try"])
        if b["grup"] in PARA_DISI:
            b["tutar_try"] = None         # para değil: TRY ailelerine hiçbir yoldan karışmaz
            if b["hesap"] == "temiz":
                b["deger"] = 0            # hesaplandı, bulgu yok: gerçek sıfır (kayıt / TL-yıl)
        elif b["hesap"] == "temiz" and b["grup"] != "endeks":
            b["tutar_try"] = 0.0          # hesaplandı, bulgu yok: GERÇEK sıfır (veri yok değil)
    return out


def sirala(items: list) -> list:
    """X3: bulgular TRY büyükten küçüğe; tutarsız (kur yok) bulgu sonra; endeks en sonda; hesaplanamayan en altta."""
    def anahtar(b):
        return (HESAP.index(b["hesap"]) if b["hesap"] != "bulgu" else -1, b["grup"] == "endeks",
                b["tutar_try"] is None, -(b["tutar_try"] or 0), b["kural"])
    return sorted(items, key=anahtar)


def hesapla(conn, year: Optional[int], company_id: Optional[int]) -> list:
    """Kural sonuçları (durumsuz). İçgörü önbelleğinde: anahtar veri sürümü + firma/sütun yetkisi + kapsam; geri dönüş
    (restore_backup → onbellek_temizle) ve her yazma (data_version) önbelleği geçersiz kılar."""
    import copy
    return [copy.deepcopy(x) for x in _hesapla_onbellek(conn, year, company_id)]


def _ayir(items: list):
    """Tur 36-D2 (DENETIM-36D B2): hesap sonucunu ikiye böler — özet (yanıtın kendisi; kanıtta yalnız ilk KANIT_EN_COK
    satır) ana önbelleğe, kuralların TAM kanıt listesi (`_tum`) bayt tavanlı büyük nesne önbelleğine. Eskiden tam liste
    ana önbellek girdisinin içindeydi: büyük veride tek girdi 0,2 MB yerine ~20 MB, tavan girdi sayısıyla."""
    ozet, tum = [], {}
    for x in items:
        kn = x.get("kanit") or {}
        if "_tum" in kn:
            tum[x["kural"]] = kn["_tum"]
            x = {**x, "kanit": {a: v for a, v in kn.items() if a != "_tum"}}
        ozet.append(x)
    return ozet, tum


def _hesapla_onbellek(conn, year: Optional[int], company_id: Optional[int]) -> list:
    k = kapsam(year, company_id)
    ek = kapsam_metni(k)
    tum_anahtar = I.buyuk_anahtar("bulgular-kanit", ek)       # hesaptan ÖNCE (sürüm yarışı)

    def kur():
        ozet, tum = _ayir(sirala(_hesapla(conn, year, company_id)))
        I.buyuk_koy(tum_anahtar, tum)
        return ozet
    return I._onbellekten("bulgular", ek, kur)


def _tam_kanitlar(conn, year: Optional[int], company_id: Optional[int]) -> dict:
    """Kural → TAM kanıt listesi. Büyük nesne önbelleğinde yoksa (tavan ya da LRU düşürdü) aynı hesapla yeniden kurulur —
    sayfa yanıtı birebir aynı, yalnız süre uzar."""
    ek = kapsam_metni(kapsam(year, company_id))
    anahtar = I.buyuk_anahtar("bulgular-kanit", ek)
    tum = I.buyuk_al(anahtar)
    if tum is None:
        _, tum = _ayir(sirala(_hesapla(conn, year, company_id)))
        I.buyuk_koy(anahtar, tum)
    return tum


KANIT_SAYFA_EN_COK = 200


def kanit_sayfasi(conn, year: Optional[int], company_id: Optional[int], kural: str, sayfa: int, boy: int) -> dict:
    """Tur 36-D: bir kuralın kanıt kayıtları sayfa sayfa (Bulgu çekmecesi "Kayıtlar" sekmesi; ilk 20 sessiz kesme
    kalkar). Hesap `/api/bulgular/` ile AYNI önbellekten (aynı kapsam: dönem + firma + alan süzgeci + firma/sütun
    yetkisi) — ayrı sorgu yok. `toplam` = kuralın TAM kümesi; `liste` = kaynak listenin boyu (kaynak kesikse
    `kesik` metni neyden seçildiğini söyler; sayfa yalnız listeden okunur, sayı uydurulmaz)."""
    b = next((x for x in _hesapla_onbellek(conn, year, company_id) if x["kural"] == kural), None)
    kn = (b or {}).get("kanit") or {}
    tum = _tam_kanitlar(conn, year, company_id).get(kural) if b is not None else None
    if tum is None:
        tum = kn.get("satirlar") or []
    bas = (sayfa - 1) * boy
    import copy
    return {"kural": kural, "hesap": (b or {}).get("hesap"), "sutunlar": kn.get("sutunlar") or [],
            "satirlar": copy.deepcopy(tum[bas:bas + boy]), "toplam": kn.get("toplam", len(tum)), "liste": len(tum),
            "kesik": kn.get("kesik"), "sayfa": sayfa, "sayfa_boyu": boy}
