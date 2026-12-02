"""K7 — atama: başlık + içerik + kısıt puanları → her alan en çok bir sütun, en iyi toplam (Macar algoritması).

Kademe:
  KESIN    — ≥2 BAĞIMSIZ güçlü kanıt türü (başlık TAM · içerik sözlük/sağlama · kısıt), hiç çelişki yok ve en yakın
             rakip sütuna fark ≥ KESIN_FARK_ESIGI. < 20 satırda kısıt güçlü sayılmaz: KESİN yalnız başlık TAM + içerik.
  ONERI    — en az bir kanıt var ama KESİN koşulu yok (tek kanıt türü / çelişki / fark eşik altı); `oneri_nedeni` söyler.
  ADAY_YOK — iki (ya da daha çok) sütun EŞİT derecede uygun: hiçbiri seçilmez, aday tablosu döner (bugünkü
             "eşit derecede uygun → öneri yok" kuralının genellemesi; takma ad sırası sonucu belirlemez).
  YOK      — kanıt yok.

Başlık puanı bugünkü motorun kendisidir (`suggest_mapping_detay`, `baslik_eslesmesi`, takma ad tablosu) — kopya yok;
tanıma yalnız ERP kısaltmalarını ("Mlz.Kd.", "Br.Fyt", "Tut.KDV Hr.") sözcük düzeyinde açıp aynı motora verir."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from app.services.importer import (BELIRSIZ_TAKMA_AD, CODE_FIELDS, DATA_TYPES, DATE_FIELDS, NUMERIC_FIELDS, KISMI,
                                   TAM, _norm_words, _sozcukler, _sozluk, alan_takma_adlari, baslik_eslesmesi,
                                   column_samples, suggest_mapping_detay, veri_turu)
from app.services.tanima import kisit as K
from app.services.tanima.profil import (ORNEK_TAVAN, SutunProfili, ornek_satirlar, profil_cikar, sayi_metni,
                                        sira_no_mu)
from app.services.tanima.ogrenme import basliga_gore

KESIN, ONERI, ADAY_YOK, YOK = "KESIN", "ONERI", "ADAY_YOK", "YOK"

# ERP başlık kısaltmaları — VERİ TANIMI (normalize sözcük → açılım). Belirsiz kısaltma (iki anlama gelen) YAZILMAZ.
KISALTMALAR = {
    "mlz": "malzeme", "malz": "malzeme", "kd": "kodu", "br": "birim", "fyt": "fiyat", "fiy": "fiyat",
    "tut": "tutar", "tutr": "tutar", "hr": "haric", "har": "haric", "dh": "dahil", "dah": "dahil",
    "sip": "siparis", "trh": "tarihi", "tar": "tarihi", "tdk": "tedarikci", "ted": "tedarikci",
    "mkt": "miktar", "mik": "miktar", "mikt": "miktar", "pb": "para birimi", "dvz": "doviz", "tlp": "talep",
    "ft": "fatura", "fat": "fatura", "irs": "irsaliye", "stk": "stok", "odm": "odeme", "tsl": "teslim",
    "tlpc": "talepci", "dhl": "dahili",
    # 17E P8: "Öd.Şek" tanınmıyordu (od/sek sözlükte yoktu) → başlık kanıtı yok, az çeşitli metin olduğu için içerik
    # sezgisi onu MALZEME GRUBU sandı. Aynı dökümdeki "Ftr.No / Ftr.Trh", "Tkl.No" da aynı nedenle tanınmıyordu.
    "od": "odeme", "sek": "sekli", "ftr": "fatura", "tkl": "teklif",
    # 17H: demo 11 (Logo/SAP tarzı döküm) dört başlığı tanınmıyordu. "Grş" = mal/stok girişi (sistemde "giriş" geçen
    # tek alan stok giriş tarihi), "Kpn" = kapanış, "İç" = dahili, "Onaylar" = onay bilgileri (onaylayan listesi).
    "grs": "stok giris", "kpn": "kapanis", "ic": "dahili", "onaylar": "onay bilgileri",
    # T24A devam (R1): "Malzeme Grb." / "Mal. Grp" → grubu. Yalın "Gr" BİLEREK yok: gram da olabilir (belirsiz) —
    # "Mlz.Gr" malzeme_grubu takma adı "malzeme gr" ile tanınır (yalnız 'malzeme' yanında anlamlı).
    "grb": "grubu", "grp": "grubu",
}

# Puan ağırlıkları (0–~70 ölçeği; arayüz "fark N, kesin için M gerekir" metnini bu sayılardan yazar).
# Kısıt başlıktan ağırdır: başlık yalan söyleyebilir (miktar ↔ birim fiyat yer değiştirmiş), satırların %90'ında tutan
# aritmetik ilişki söylemez. Çelişki her zaman kademeyi ÖNERİ'ye indirir.
P_TAM, P_KISMI, P_ICERIK, P_KISIT, P_KISIT_ZAYIF, P_CELISKI = 15.0, 7.5, 15.0, 20.0, 5.0, 10.0
P_ICERIK_ZAYIF = 7.5    # Tur 16E içerik SEZGİSİ (kategori, firma, tarih sırası…): puan verir, KESİN türü sayılmaz
P_OGRENILEN = 1.0       # K8: öğrenilen başlık, takma adın en özgül TAM eşleşmesinden bir adım önde
P_OZGUL = 0.25          # takma ad sözcük sayısı başına (bugünkü motorun "en özgül kazanır" kuralı)
P_DETAY = 0.05          # bugünkü motorun seçtiği sütun (eşitlikte bugünkü karar korunur)
# KESİN için en yakın rakibe asgari fark = bir güçlü başlık/içerik kanıtı. Gerekçe (derlem ölçümü, RAPOR-14A):
# rakip tek bir güçlü kanıt kadar yakınsa, o kanıtın yanlış okunması kararı çevirir — bu "kesin" değildir.
KESIN_FARK_ESIGI = 15.0
EPS = 1e-6

METIN_ALANLARI = {"supplier_name", "product_name", "company_name", "requestor", "approval_info"}
TARIH_SIRASI = (("request_date", "approval_date"), ("approval_date", "termin_tarihi"),
                ("approval_date", "stock_entry_date"), ("approval_date", "invoice_date"),
                ("request_date", "invoice_date"), ("request_date", "termin_tarihi"),
                # T24A: sipariş tarihi zinciri talep → sipariş oluşturma → onay (iki sütun da eşlenmişse sınanır)
                ("request_date", "order_date"), ("order_date", "approval_date"))
ANAHTAR_ALAN = {"orders": "order_no", "requisitions": "req_no"}
BASLIK_DUZEYI = {
    "orders": {"company_code", "company_name", "supplier_name", "supplier_code", "supplier_vkn", "approval_date",
               "order_date",
               "order_type", "payment_method", "payment_terms", "approval_info", "departman", "satinalmaci",
               "buyer"},
    "requisitions": {"company_code", "request_date", "requestor", "dept", "req_type"},
}
BAKIYE_ALANLARI = (("debt", "credit", "balance"), ("debt_tl", "credit_tl", "balance_tl"))
SIPARIS_NO_DOLULUK = 0.98       # 17E: sipariş no içerikten yalnız (neredeyse) tam dolu sütunda aranır
CARPIM_ALANLARI = ("quantity", "unit_price", "amount_excl_tax")


def kisaltma_ac(baslik: Any) -> str:
    w = _norm_words(baslik).split()
    return " ".join(KISALTMALAR.get(t, t) for t in w) if any(t in KISALTMALAR for t in w) else str(baslik or "")


class Baglam:
    """Veri türünden bağımsız hazırlık (profil + kısıtlar) — beş veri türü aynı dosyada tek profil paylaşır."""

    def __init__(self, headers: List[Any], rows: List[List[Any]]):
        self.headers = [str(h) if h is not None else "" for h in headers]
        self.ornek = ornek_satirlar([list(r) for r in rows])
        self.n = len(self.ornek)
        self.profiller: List[SutunProfili] = profil_cikar(self.headers, self.ornek)
        self.headers += [""] * (len(self.profiller) - len(self.headers))
        self.acik = [kisaltma_ac(h) for h in self.headers]
        self.samples = column_samples(self.ornek)
        self.carpim = K.carpim_iliskileri(self.profiller)
        self.kdv = K.kdv_iliskileri(self.profiller)
        para = [p.sutun for p in self.profiller if p.dolu and p.sozluk_orani("para") >= 0.9]
        self.kur = K.kur_para_iliskileri(self.profiller, para)
        self._bakiye = None
        # Tur 16E: örnek dosya sırasıyla ardışık mı (tabakalı örnekte değil) · kalem sıra no sütunları
        self.bitisik = len(rows) <= ORNEK_TAVAN or self.n < ORNEK_TAVAN
        self.sira_no = {p.sutun for p in self.profiller if sira_no_mu(p, self.bitisik)}

    @property
    def bakiye(self):
        if self._bakiye is None:
            self._bakiye = K.bakiye_iliskileri(self.profiller)
        return self._bakiye


def hazirla(headers: List[Any], rows: List[List[Any]]) -> Baglam:
    return Baglam(headers, rows)


def sutun_ozeti(bg: Baglam) -> List[Dict[str, Any]]:
    """Sütun başına doluluk %, farklı değer sayısı, baskın tür ve ≤3 örnek değer (arayüz sol listesi)."""
    out = []
    for p in bg.profiller:
        turler = {"tarih": p.tarih_say, "sayi": p.sayi_say, "metin": p.metin_say}
        out.append({"sutun": p.sutun, "baslik": p.baslik, "doluluk": round(100 * p.doluluk),
                    "farkli": p.tekil, "tur": max(turler, key=turler.get) if p.dolu else None,
                    "ornek": list(p.ornekler), "ortusme": None,        # ortusme: K6 (DB kesişimi) sonraki iş
                    # Tur 16E: alanı olmayan içerik rolü (serbest alan adayı) — şimdilik yalnız kalem sıra no
                    "icerik_rolu": "kalem_sira_no" if p.sutun in bg.sira_no else None})
    return out


# ─── Kanıt toplama ────────────────────────────────────────────────────────────

def _kanit(tur: str, metin: str, sayi: Optional[int] = None, toplam: Optional[int] = None, gecti: bool = True,
           alanlar=(), guclu: bool = True) -> Dict[str, Any]:
    """Tek kanıt. tur: baslik | icerik | kisit | celiski. `alanlar`: kanıtın BİRLİKTE bağladığı alanlar
    (ör. miktar × birim fiyat ≈ tutar üç alana birden bağlıdır)."""
    return {"tur": tur, "metin": metin, "sayi": sayi, "toplam": toplam, "gecti": gecti, "alanlar": list(alanlar),
            "guclu": guclu}


def _iliski_kaniti(r: K.Iliski, alanlar, ek: str = "") -> Dict[str, Any]:
    return _kanit("kisit", r.metin + ek, r.tutan, r.n, True, alanlar, r.guclu)


class _Kanitlar:
    def __init__(self, fields: List[str]):
        self.b: Dict[Tuple[str, int], Tuple[float, Dict, bool]] = {}      # (puan, kanıt, TAM mı)
        self.i: Dict[Tuple[str, int], Dict] = {}
        self.k: Dict[Tuple[str, int], List[Dict]] = {}
        self.x: Dict[Tuple[str, int], List[Dict]] = {}
        self.engel: set = set()           # K8 olumsuz öğrenme: (alan, sütun) önerilmez
        self.fields = fields

    def kisit(self, f, c, kanit):
        if f in self.fields and c is not None:
            lst = self.k.setdefault((f, c), [])
            if all(k["metin"] != kanit["metin"] for k in lst):
                lst.append(kanit)

    def celiski(self, f, c, metin, alanlar=None, sayi=None, toplam=None):
        if f in self.fields and c is not None:
            lst = self.x.setdefault((f, c), [])
            if all(k["metin"] != metin for k in lst):
                lst.append(_kanit("celiski", metin, sayi, toplam, False, alanlar or [f]))

    def guclu_kisit(self, f, c) -> bool:
        return any(k["guclu"] for k in self.k.get((f, c), []))

    def puan(self, f, c) -> float:
        s = self.b.get((f, c), (0.0, None, False))[0]
        if (f, c) in self.i:
            s += P_ICERIK if self.i[(f, c)].get("guclu", True) else P_ICERIK_ZAYIF
        if self.guclu_kisit(f, c):
            s += P_KISIT
        elif self.k.get((f, c)):
            s += P_KISIT_ZAYIF
        s -= P_CELISKI * len(self.x.get((f, c), []))
        return s


def _kapi(f: str, p: SutunProfili) -> bool:
    """Tür kapısı: sütun alanın değer türüne uymuyorsa aday bile değildir (importer tür kalkanının profil hali)."""
    if not p.dolu:
        return False
    # T24A: yer tutucu tarih (1975) tarih sütunu sayılır — tür kapısı onu metin sanıp tarih alanından dışlamaz
    if f in DATE_FIELDS:
        return p.oran(p.tarih_say + p.yer_tutucu_say) >= 0.5
    if p.oran(p.tarih_say + p.yer_tutucu_say) >= 0.5:
        return False
    if f in NUMERIC_FIELDS:
        return p.oran(p.sayi_say) >= 0.5
    if f in CODE_FIELDS:
        return p.oran(p.sayi_say) <= 0.5
    if f == "supplier_vkn":
        return p.oran(sum(p.rakam_uzunluk.values())) >= 0.5
    if f in METIN_ALANLARI:
        return p.oran(p.metin_say) >= 0.5
    return True


def _etiket(data_type: str, f: str) -> str:
    return DATA_TYPES.get(data_type, {}).get("fields", {}).get(f, {}).get("label", f)


def _baslik_kanitlari(bg: Baglam, data_type: str, fields: List[str], kn: _Kanitlar,
                      ogrenilen: Optional[Dict[str, Dict[str, int]]] = None):
    detay, supheli = suggest_mapping_detay(bg.acik, data_type, bg.samples)
    sozluk = _sozluk()
    for f in fields:
        takma = [a for a in alan_takma_adlari(f, data_type) if " ".join(_sozcukler(a)) not in BELIRSIZ_TAKMA_AD]
        for c, h in enumerate(bg.acik):
            if not h.strip():
                continue
            en = None
            for a in takma:
                kd = baslik_eslesmesi(h, a, f, sozluk)
                if kd is not None and (en is None or (kd, len(_sozcukler(a))) > en):
                    en = (kd, len(_sozcukler(a)))
            if detay.get(f) == c and en is None:                 # tanınan alan: izinli ek ("Depo Kodu")
                en = (KISMI if supheli.get(f, {}).get("tur") == "kismi_eslesme" else TAM, 1)
            if en is None:
                continue
            kd, aw = en
            ham = bg.headers[c]
            acilim = f" (kısaltma → '{h}')" if h != ham else ""
            metin = (f"başlık '{ham}' birebir{acilim}" if kd == TAM
                     else f"başlık '{ham}' kısmen uyuyor{acilim}")
            puan = (P_TAM if kd == TAM else P_KISMI) + P_OZGUL * aw + (P_DETAY if detay.get(f) == c else 0.0)
            kn.b[(f, c)] = (puan, _kanit("baslik", metin, alanlar=[f], guclu=kd == TAM), kd == TAM)
    # K8 (Tur 14D): kullanıcının önceki yüklemede onayladığı başlık → TAM kanıt; reddettiği → o alana önerilmez
    for c, alanlar in basliga_gore(ogrenilen, bg.headers).items():
        for f, olumlu in alanlar.items():
            if f not in fields:
                continue
            if olumlu:
                kn.b[(f, c)] = (P_TAM + P_OGRENILEN, _kanit(
                    "baslik", f"başlık '{bg.headers[c]}' öğrenildi (önceki yüklemede onaylandı)", alanlar=[f],
                    guclu=True), True)
            else:
                kn.b.pop((f, c), None)
                kn.engel.add((f, c))
    # Başlık BAŞKA bir alanı birebir söylüyorsa bu alan için çelişkidir
    for (g, c), (_, _, tam) in list(kn.b.items()):
        if not tam:
            continue
        for f in fields:
            if f != g and not kn.b.get((f, c), (0, None, False))[2]:
                kn.celiski(f, c, f"başlık '{bg.headers[c]}' başka alanı söylüyor ({_etiket(data_type, g)})")
    return detay, supheli


def _icerik_kanitlari(bg: Baglam, fields: List[str], kn: _Kanitlar):
    def koy(f, c, metin, sayi, toplam):
        if f in fields:
            kn.i[(f, c)] = _kanit("icerik", metin, sayi, toplam, True, [f])

    for p in bg.profiller:
        if p.dolu < 3:
            continue
        c, n = p.sutun, p.dolu
        if p.vergi_orani() >= 0.9:
            v, t = p.vergi["vkn"], p.vergi["tckn"]
            parca = ([f"VKN sağlaması {sayi_metni(v)}/{sayi_metni(n)} satırda doğru"] if v else []) + \
                    ([f"TCKN sağlaması {sayi_metni(t)}/{sayi_metni(n)} satırda doğru"] if t else [])
            koy("supplier_vkn", c, f"{p.baskin_hane()} hane · " + " · ".join(parca), v + t, n)
        if p.sozluk_orani("para") >= 0.9:
            koy("currency", c, f"para birimi sözlüğü {sayi_metni(p.sozluk['para'])}/{sayi_metni(n)} satırda",
                p.sozluk["para"], n)
        if p.sozluk_orani("birim") >= 0.9:
            koy("unit", c, f"ölçü birimi sözlüğü {sayi_metni(p.sozluk['birim'])}/{sayi_metni(n)} satırda",
                p.sozluk["birim"], n)
        durum = p.sozluk["durum"]
        for f, sinif, ad in (("delivery_status", "teslim", "teslim"), ("invoice_status", "fatura", "fatura")):
            uyan = p.sozluk[sinif] + durum
            if p.oran(uyan) >= 0.9 and p.oran(p.sozluk[sinif]) >= 0.2:
                koy(f, c, f"{ad} durumu sözcükleri {sayi_metni(uyan)}/{sayi_metni(n)} satırda", uyan, n)


def _kisit_kanitlari(bg: Baglam, data_type: str, fields: List[str], kn: _Kanitlar):
    P = bg.profiller
    kur_sutunlari = {r.roller["kur"] for r in bg.kur}
    for r in bg.kur:
        k = _iliski_kaniti(r, ["currency", "exchange_rate"])
        kn.kisit("currency", r.roller["para"], k)
        kn.kisit("exchange_rate", r.roller["kur"], k)

    if "quantity" in fields and "amount_excl_tax" in fields:
        # Kur ya da çoğu 1 olan sütun çarpan olamaz (tutar × kur = TL tutar, fiyat × 1 = fiyat ilişkilerini ele)
        rels = [r for r in bg.carpim
                if not ({r.roller["x"], r.roller["y"]} & kur_sutunlari)
                and all(P[r.roller[k]].oran(P[r.roller[k]].bir_say) < 0.3 for k in ("x", "y"))]
        rels.sort(key=lambda r: (r.oran, r.n), reverse=True)
        if rels:
            r = rels[0]
            x, y, z = r.roller["x"], r.roller["y"], r.roller["z"]
            kdv = [k for k in bg.kdv if k.roller["haric"] == z]
            kdv_ters = [k for k in bg.kdv if k.roller["dahil"] == z]
            tutar_alani = "amount_incl_tax" if (kdv_ters and not kdv) else "amount_excl_tax"
            q, neden = _yonlendir(P, x, y, (x, y, z))
            alanlar = ["quantity", "unit_price", tutar_alani]
            kn.kisit(tutar_alani, z, _iliski_kaniti(r, alanlar))
            if tutar_alani == "amount_incl_tax":
                kn.celiski("amount_excl_tax", z, "kısıt: KDV dahil tutar rolünde", alanlar)
            for k in kdv:
                kk = _iliski_kaniti(k, ["amount_excl_tax", "amount_incl_tax"])
                kn.kisit("amount_excl_tax", k.roller["haric"], kk)
                kn.kisit("amount_incl_tax", k.roller["dahil"], kk)
                kn.celiski("amount_incl_tax", k.roller["haric"], "kısıt: KDV hariç rolünde")
                kn.celiski("amount_excl_tax", k.roller["dahil"], "kısıt: KDV dahil rolünde")
            if q is not None:
                p = y if q == x else x
                kk = _iliski_kaniti(r, alanlar, f"; {neden}")
                kn.kisit("quantity", q, kk)
                kn.kisit("unit_price", p, kk)
                kn.celiski("quantity", p, "kısıt: birim fiyat rolünde", alanlar)
                kn.celiski("unit_price", q, "kısıt: miktar rolünde", alanlar)
            else:
                zayif = _kanit("kisit", f"{r.metin}; hangisinin miktar olduğu belirsiz", r.tutan, r.n, True,
                               alanlar, False)
                for c in (x, y):
                    kn.kisit("quantity", c, zayif)
                    kn.kisit("unit_price", c, zayif)
        elif len(bg.kdv) == 1:
            k = bg.kdv[0]
            kk = _iliski_kaniti(k, ["amount_excl_tax", "amount_incl_tax"])
            kn.kisit("amount_excl_tax", k.roller["haric"], kk)
            kn.kisit("amount_incl_tax", k.roller["dahil"], kk)

    if data_type == "ledger":
        for r in bg.bakiye:
            grup, b = r.roller["grup"], r.roller["bakiye"]
            for alanlar in BAKIYE_ALANLARI:
                zayif = _kanit("kisit", f"borç/alacak/bakiye grubu: {r.metin}", r.tutan, r.n, True, alanlar, False)
                for c in grup:
                    if c != b:
                        for f in alanlar:
                            kn.kisit(f, c, zayif)
                if b is not None:
                    kn.kisit(alanlar[2], b, _iliski_kaniti(r, alanlar))
                    for f in alanlar[:2]:
                        kn.celiski(f, b, "kısıt: bakiye rolünde (negatif değer)", list(alanlar))
                    for c in grup:
                        if c != b:
                            kn.celiski(alanlar[2], c, "kısıt: borç/alacak rolünde", list(alanlar))


def _icerik_sezgileri(bg: Baglam, data_type: str, fields: List[str], kn: _Kanitlar):
    """Tur 16E — BAŞLIK KANITI OLMAYAN sütun ve alanlarda içerik sezgileri (başlıksız ERP dökümü, "KolonN" başlıkları).
    Başlığı tanınan sütuna ve başlıkla bulunmuş alana dokunulmaz (başlıklı dosyada bugünkü karar değişmez).
      · şirket eki + çok çeşit → tedarikçi adı (güçlü) · şirket eki + az çeşit (≤20) → firma adı (sezgi)
      · VKN ↔ tedarikçi adı birebir → ikisine kısıt · kısa kod + az çeşit → firma kodu (sezgi), firma adıyla birebir
      · kod/numara deseni, tekrar eden → sipariş no; tekrar grubunda tarih + taraf sabit, kalem değişiyor → kısıt
      · kod deseni ↔ çok sözcüklü, eksiz metin birebir → malzeme kodu/adı (sipariş içinde değişiyorsa güçlü)
      · numara deseni, tekrar eden ama sipariş yapısına uymayan → dahili sipariş/talep no (sezgi)
      · az çeşitli metin, malzeme adı belirliyor → malzeme grubu (sezgi) · tarih sırası → tarih rolleri (sezgi)
      · kalem sıra no (1, 2, 3 …) hiçbir alana önerilmez.
    Sezgi (guclu=False) puan verir ama KESİN için kanıt türü sayılmaz: bu alanlar içerikten en çok ÖNERİ olur."""
    P = bg.profiller
    b_sutun = {c for _, c in kn.b}
    b_alan = {f for f, _ in kn.b}
    guclu_n = bg.n >= K.GUCLU_ASGARI_SATIR
    # Tur 77: talep ve teklif dosyasında "az çeşit şirket eki" tedarikçi de olabilir; firma adı yalnız başlıkla bağlanır
    if data_type in ("requisitions", "quotes"):
        fields =[f for f in fields if f != "company_name"]

    def acik(f):
        return f in fields and f not in b_alan

    def koy(f, c, metin, sayi, toplam, guclu):
        if acik(f) and (f, c) not in kn.i and (f, c) not in kn.engel:
            kn.i[(f, c)] = _kanit("icerik", metin, sayi, toplam, True, [f], guclu)

    def bagla(alanlar, sutunlar, r: K.Iliski, guclu):
        k = _kanit("kisit", r.metin, r.tutan, r.n, True, alanlar, guclu and guclu_n)
        for f, c in zip(alanlar, sutunlar):
            if acik(f):
                kn.kisit(f, c, k)

    def oran(say, p):
        return f"{sayi_metni(say)}/{sayi_metni(p.dolu)} satırda"

    for c in bg.sira_no - b_sutun:                         # kalem sıra no: miktar / sipariş no / kod SANILMAZ
        for f in fields:
            kn.engel.add((f, c))
    iliskili = {c for r in bg.carpim + bg.kdv + bg.kur for c in r.roller.values()}
    aday = [p for p in P if p.dolu >= 5 and p.sutun not in b_sutun and p.sutun not in bg.sira_no
            and p.oran(p.tarih_say) < 0.5]

    def metin_mi(p):
        return p.oran(p.metin_say) >= 0.9

    def sozluklu(p):
        return sum(p.sozluk.values()) >= 0.5 * p.dolu

    # 1) Şirket adı: çeşitli → tedarikçi, az çeşitli → firma
    tedarikci, firma = [], []
    for p in aday:
        if not metin_mi(p) or p.oran(p.sirket_eki) < 0.6:
            continue
        ek = f"şirket eki (LTD/ŞTİ/A.Ş./SAN./TİC./HOLDİNG) {oran(p.sirket_eki, p)}"
        if p.tekil > 20:
            tedarikci.append(p.sutun)
            koy("supplier_name", p.sutun, f"{ek}; {sayi_metni(p.tekil)} farklı ad (çeşitli → tedarikçi)",
                p.sirket_eki, p.dolu, True)
        elif p.dolu >= 20 and p.tekil * 5 <= p.dolu:
            firma.append(p.sutun)
            koy("company_name", p.sutun, f"{ek}; yalnız {sayi_metni(p.tekil)} farklı ad (az çeşitli → firma)",
                p.sirket_eki, p.dolu, False)
    vkn = [p.sutun for p in P if p.dolu >= 5 and p.vergi_orani() >= 0.9]
    for v in vkn:
        for t in tedarikci:
            r = K.birebir(P, v, t)
            if r and r.ek["ab"] >= 0.98 and r.ek["ba"] >= 0.9 and min(r.ek["farkli_a"], r.ek["farkli_b"]) >= 3:
                bagla(["supplier_vkn", "supplier_name"], [v, t], r, True)

    # 2) Firma kodu: kısa kod, az çeşit; firma adıyla birebir (≥2 değer) → kısıt (zayıf: tedarikçi kodu ↔ adı da birebir)
    firma_kodu: List[int] = []
    for p in aday:
        if (p.dolu < 20 or p.oran(p.kisa_kod) < 0.9 or not 1 <= p.tekil <= 20 or p.tekil * 5 > p.dolu
                or p.vergi_orani() >= 0.5 or p.sutun in iliskili or p.tamsayi_say != p.sayi_say):
            continue
        firma_kodu.append(p.sutun)
        koy("company_code", p.sutun, f"kısa kod (≤6 karakter) {oran(p.kisa_kod, p)}; yalnız {sayi_metni(p.tekil)} "
                                     f"farklı değer (firma kodu biçimi)", p.kisa_kod, p.dolu, False)
        for a in firma:
            r = K.birebir(P, p.sutun, a)
            if r and r.ek["ab"] >= 0.98 and r.ek["ba"] >= 0.98 and r.ek["farkli_a"] >= 2:
                bagla(["company_code", "company_name"], [p.sutun, a], r, False)

    # 3) Numara sütunları; sipariş no = tekrar eden numara + başlık/kalem yapısı
    numara = [p for p in aday if p.vergi_orani() < 0.5 and p.sutun not in iliskili and p.tekil >= 3
              and max(p.oran(p.kod_desen), p.oran(p.uzun_numara)) >= 0.9]
    anahtar: Dict[int, Dict] = {}
    if ANAHTAR_ALAN.get(data_type) == "order_no":
        taraf = vkn + tedarikci
        # 17E P7: sipariş no her kalemde DOLUDUR (boş satır yazılamaz) — kısmen dolu numara (dahili no, fatura no)
        # sipariş no adayı değildir. Numara firma içinde tekil olabilir (firmalar aynı numaralamayı kullanır):
        # tek başına başlık/kalem yapısı kurulamazsa firma kodu / firma adı adayıyla birlikte (firma + no) denenir.
        for p in numara:
            if p.tekil <= 0.9 * p.dolu and p.doluluk >= SIPARIS_NO_DOLULUK:
                ka = K.kalem_anahtari(P, p.sutun, taraf) or next(
                    (r for f in firma_kodu + firma if f != p.sutun
                     for r in [K.kalem_anahtari(P, p.sutun, taraf, bolum=f)] if r), None)
                if ka:
                    anahtar[p.sutun] = ka
        for p in numara:
            if p.tekil <= 0.9 * p.dolu and p.doluluk >= SIPARIS_NO_DOLULUK and (p.tekil >= 10 or p.sutun in anahtar):
                desen = max(p.kod_desen, p.uzun_numara)
                koy("order_no", p.sutun, f"numara deseni {oran(desen, p)}; {sayi_metni(p.tekil)} farklı değer "
                                         f"satırlarda tekrar ediyor (kalemli belge)", desen, p.dolu, True)
        for c, ka in anahtar.items():
            G = ka["gruplar"]
            if acik("order_no"):
                bolum = f" (firma '{P[ka['bolum']].baslik}' + numara)" if ka.get("bolum") is not None else ""
                kn.kisit("order_no", c, _kanit(
                    "kisit", f"'{P[c].baslik}'{bolum} tekrarında tarih '{P[ka['tarih'][0]].baslik}' ve taraf "
                             f"'{P[ka['taraf'][0]].baslik}' sabit, {len(ka['degisen'])} sütun değişiyor "
                             f"({sayi_metni(G)} çok satırlı grup)", G, G, True, ["order_no"], guclu_n))
    kalem = anahtar[next(iter(anahtar))]["oran"] if len(anahtar) == 1 else {}

    def kalem_duzeyi(c):
        return c in kalem and kalem[c] < 0.5

    # 4) Malzeme adı / kodu
    ad_aday = [p for p in aday if metin_mi(p) and p.oran(p.sirket_eki) < 0.05 and p.oran(p.cok_kelime) >= 0.5
               and p.tekil > 20 and not sozluklu(p)]
    for p in ad_aday:
        kd = kalem_duzeyi(p.sutun)
        koy("product_name", p.sutun, f"çok sözcüklü metin, şirket eki yok; {sayi_metni(p.tekil)} farklı ad"
                                     + ("; sipariş içinde değişiyor (kalem düzeyi)" if kd else ""),
            p.cok_kelime, p.dolu, kd)
    urun_kodu = set()
    for p in numara:
        if p.sutun in anahtar or p.tekil < 10:
            continue
        kd = kalem_duzeyi(p.sutun)
        desen = max(p.kod_desen, p.uzun_numara)
        koy("product_code", p.sutun, f"kod deseni {oran(desen, p)}; {sayi_metni(p.tekil)} farklı kod"
                                     + ("; sipariş içinde değişiyor (kalem düzeyi)" if kd else ""), desen, p.dolu, kd)
        for a in ad_aday:
            r = K.birebir(P, p.sutun, a.sutun)
            if r and r.ek["ab"] >= 0.98 and r.ek["ba"] >= 0.8:
                urun_kodu.add(p.sutun)
                bagla(["product_code", "product_name"], [p.sutun, a.sutun], r, True)

    # 5) Dahili sipariş / talep no: numara deseni, tekrar eden, ama sipariş yapısına ve malzemeye uymuyor
    for p in numara:
        if p.sutun in anahtar or p.sutun in urun_kodu or p.tekil < 10 or p.tekil > 0.9 * p.dolu:
            continue
        koy("internal_req_no", p.sutun, f"numara deseni; {sayi_metni(p.tekil)} farklı değer tekrar ediyor ama "
                                        f"sipariş başlık/kalem yapısına uymuyor (sipariş no değil)", p.tekil, p.dolu,
            False)

    # 6) Kategori: az çeşitli, eksiz metin; malzeme adı onu belirliyor (tersi değil)
    for p in aday:
        if (not metin_mi(p) or p.oran(p.sirket_eki) >= 0.05 or not 2 <= p.tekil <= 60 or p.tekil > 0.2 * p.dolu
                or sozluklu(p) or p in ad_aday):
            continue
        for a in ad_aday:
            r = K.birebir(P, a.sutun, p.sutun)
            if r and r.ek["ab"] >= 0.98 and r.ek["ba"] < 0.5:
                koy("malzeme_grubu", p.sutun, f"az çeşitli metin ({sayi_metni(p.tekil)} değer); malzeme adı "
                                              f"'{a.baslik}' bunu belirliyor ({sayi_metni(r.tutan)}/"
                                              f"{sayi_metni(r.n)} satır) — kategori", r.tutan, r.n, False)
                break

    # 7) Tarihler: başlıkla bulunan tarih alanı YOKSA sıra kısıtıyla (talep ≤ onay ≤ termin; kısmi dolu → fatura)
    tarih_alanlari = [f for f in fields if f in DATE_FIELDS]
    if tarih_alanlari and not set(tarih_alanlari) & b_alan:
        D = [p for p in P if p.dolu >= 5 and p.sutun not in b_sutun and p.oran(p.tarih_say) >= 0.9 and p.tekil >= 2]
        tam = [p for p in D if p.doluluk >= 0.9]
        kismi = [p for p in D if p.doluluk < 0.9]

        def once(a, b):
            le, _, n = K.tarih_sirasi(P, a, b)
            return n >= 5 and le >= 0.95 * n

        zincir = sorted(tam, key=lambda p: -sum(once(p.sutun, q.sutun) for q in tam if q is not p))
        sirali = all(once(zincir[i].sutun, zincir[i + 1].sutun) for i in range(len(zincir) - 1))
        tek = next((f for f in ("approval_date", "request_date", "quote_date") if f in fields), None)
        roller = {1: [tek], 2: ["approval_date", "termin_tarihi"],
                  3: ["request_date", "approval_date", "termin_tarihi"]}.get(len(tam)) if sirali else None
        if roller and all(roller):
            adlar = " ≤ ".join(f"'{p.baslik}'" for p in zincir)
            for i, (f, p) in enumerate(zip(roller, zincir)):
                metin = ("tek tam dolu tarih sütunu" if len(zincir) == 1
                         else f"tarih sırası {adlar}: {i + 1}. sırada")
                koy(f, p.sutun, f"{metin} (doluluk %{round(100 * p.doluluk)})", p.dolu, p.n, False)
            onay = next((p.sutun for f, p in zip(roller, zincir) if f == "approval_date"), None)
            if len(kismi) == 1 and onay is not None and once(onay, kismi[0].sutun):
                q = kismi[0]
                koy("invoice_date", q.sutun, f"onay tarihinden sonra, kısmen dolu tarih (doluluk "
                                             f"%{round(100 * q.doluluk)}) — fatura tarihi adayı", q.dolu, q.n, False)
        else:
            # 17E P7: ERP dökümünde tarih çoktur (talep, onay, termin, stok giriş, fatura, kapanma); ≥%90 dolu olanlar
            # 3'ü aşınca zincir kurulmuyordu. Rol yalnız HER kalemde dolu (≥%98) tarihlerden kurulur: talep ≤ sipariş
            # (onay) ≤ termin. Kısmen dolu tarihler (teslim edilmemiş/faturalanmamış kalemde boş) aşağıda durum
            # sütunlarıyla bağlanır. Hepsi sezgidir (en çok ÖNERİ).
            tam2 = [p for p in D if p.doluluk >= SIPARIS_NO_DOLULUK]
            zincir2 = sorted(tam2, key=lambda p: -sum(once(p.sutun, q.sutun) for q in tam2 if q is not p))
            roller2 = ({1: [tek], 2: ["approval_date", "termin_tarihi"],
                        3: ["request_date", "approval_date", "termin_tarihi"]}.get(len(tam2))
                       if len(tam2) < len(tam) and all(once(zincir2[i].sutun, zincir2[i + 1].sutun)
                                                       for i in range(len(zincir2) - 1)) else None)
            if roller2 and all(roller2):
                adlar = " ≤ ".join(f"'{p.baslik}'" for p in zincir2)
                for i, (f, p) in enumerate(zip(roller2, zincir2)):
                    koy(f, p.sutun, f"her kalemde dolu tarihler {adlar}: {i + 1}. sırada (doluluk "
                                    f"%{round(100 * p.doluluk)})", p.dolu, p.n, False)
        _durum_sezgisi(bg, fields, kn, koy, aday, D, once)
    else:
        _durum_sezgisi(bg, fields, kn, koy, aday, [], None)


# ─── 17E P7: durum sütunları (sözlük) + kısmen dolu tarih bağı ────────────────────────────────────────────────────
# Sözlükler 17B'nin içe aktarma normallemesidir (importer.durum_normalle / teslim_normalle / fatura_normalle) —
# kopyalanmaz. Teslim ve fatura sözlükleri ortak sözcük taşır (OK / Kısmen / Hiç / Fazla): ikisine de uyan sütunun
# hangisi olduğu içerikten ayrılır — 1) "Hiç" satırlarında boş kalan kısmen dolu tarih (teslim → stok giriş, fatura →
# fatura tarihi) ve bu iki tarihin sırası (stok giriş ≤ fatura), 2) yoksa süreç sırası: teslim OK iken fatura Hiç olan
# satır, tersinden belirgin çoksa önceki adım teslimdir. Ayrılamazsa iki alan iki sütuna da aday olur (eşit → sütunu
# kullanıcı seçer). Hepsi sezgi (guclu=False) → en çok ÖNERİ.
DURUM_ESIGI = 0.9               # sütunun ≥%90 dolu değeri sözlükte
BAG_ESIGI = 0.98                # "Hiç" ⇔ tarih boş satır uyumu


def _durum_sezgisi(bg: "Baglam", fields: List[str], kn: "_Kanitlar", koy, aday, D, once):
    from app.services.importer import durum_normalle, fatura_normalle, teslim_normalle
    P = bg.profiller
    istenen = [f for f in ("siparis_durumu", "delivery_status", "invoice_status") if f in fields]
    if not istenen:
        return

    def uyum(p, fn):
        return sum(1 for v in p.anahtarlar if v is not None and fn(v) is not None) / max(p.dolu, 1)

    adaylar = [p for p in aday if p.oran(p.metin_say) >= 0.9 and 2 <= p.tekil <= 12]
    tf = []
    for p in adaylar:
        t, f, s = uyum(p, teslim_normalle), uyum(p, fatura_normalle), uyum(p, durum_normalle)
        if s >= DURUM_ESIGI and max(t, f) < DURUM_ESIGI:
            koy("siparis_durumu", p.sutun, f"sipariş durumu sözlüğü %{round(100 * s)} satırda", p.dolu, p.dolu, False)
        elif max(t, f) >= DURUM_ESIGI:
            tf.append((p, t >= DURUM_ESIGI, f >= DURUM_ESIGI))
    if not tf:
        return
    kismi = [d for d in D if d.doluluk < SIPARIS_NO_DOLULUK] if once else []

    def bag(p, fn):
        """p'nin 'Hiç' satırlarında boş, diğerlerinde dolu kısmen dolu tarih (tek aday)."""
        out = []
        for d in kismi:
            n = uy = hic = 0
            for v, t in zip(p.anahtarlar, d.tarihler):
                if v is None:
                    continue
                n += 1
                h = fn(v) == "Hiç"
                hic += h
                uy += h == (t is None)
            if n and hic and uy >= BAG_ESIGI * n:
                out.append(d)
        return out[0] if len(out) == 1 else None

    def sayac(a, b, fa, fb):
        return sum(1 for x, y in zip(a.anahtarlar, b.anahtarlar)
                   if x is not None and y is not None and fa(x) == "OK" and fb(y) == "Hiç")

    teslim = [p for p, t, f in tf if t and not f]
    fatura = [p for p, t, f in tf if f and not t]
    ikisi = [p for p, t, f in tf if t and f]
    neden: Dict[int, str] = {}
    if len(ikisi) == 2 and not teslim and not fatura:
        a, b = ikisi
        da, db = bag(a, teslim_normalle), bag(b, fatura_normalle)
        if da is not None and db is not None and da is not db and once(da.sutun, db.sutun) != once(db.sutun, da.sutun):
            ilk = once(da.sutun, db.sutun)
            teslim, fatura = ([a], [b]) if ilk else ([b], [a])
            for p, d in ((a, da), (b, db)):
                neden[p.sutun] = f"'Hiç' satırlarında '{d.baslik}' boş"
        else:
            ab, ba = sayac(a, b, teslim_normalle, fatura_normalle), sayac(b, a, teslim_normalle, fatura_normalle)
            if max(ab, ba) >= 5 and max(ab, ba) >= 3 * min(ab, ba):
                teslim, fatura = ([a], [b]) if ab > ba else ([b], [a])
                for p in (a, b):
                    neden[p.sutun] = (f"süreç sırası: teslim OK iken fatura Hiç {max(ab, ba)} satır, tersi "
                                      f"{min(ab, ba)}")
            else:
                teslim, fatura = list(ikisi), list(ikisi)          # ayrılamadı: iki alan iki sütuna eşit aday
    elif ikisi:
        teslim, fatura = teslim + ikisi, fatura + ikisi
    tarih_bos = lambda f: not any(ff == f for ff, _ in kn.i) and f in fields
    for alan, tarih_alani, fn, sutunlar in (("delivery_status", "stock_entry_date", teslim_normalle, teslim),
                                            ("invoice_status", "invoice_date", fatura_normalle, fatura)):
        for p in sutunlar:
            ek = f"; {neden[p.sutun]}" if p.sutun in neden else ""
            koy(alan, p.sutun, f"{'teslim' if alan == 'delivery_status' else 'fatura'} durumu sözlüğü "
                               f"%{round(100 * uyum(p, fn))} satırda{ek}", p.dolu, p.dolu, False)
        if len(sutunlar) == 1 and kismi and tarih_bos(tarih_alani):
            d = bag(sutunlar[0], fn)
            if d is not None:
                koy(tarih_alani, d.sutun, f"kısmen dolu tarih; '{sutunlar[0].baslik}' 'Hiç' olan satırlarda boş "
                                          f"(doluluk %{round(100 * d.doluluk)})", d.dolu, d.n, False)


def _yonlendir(P, x, y, uclu) -> Tuple[Optional[int], str]:
    """Çarpımın iki çarpanından hangisi miktar? 1) gelen miktar ≤ miktar ilişkisi yalnız birinde varsa o;
    2) tamsayı oranı farkı ≥ 0,3 ise tamsayılı olan. İkisi de yoksa belirsiz (None)."""
    gx = K.gelen_miktar_iliskileri(P, x, uclu)
    gy = K.gelen_miktar_iliskileri(P, y, uclu)
    if gx and not gy:
        return x, f"'{P[gx[0].roller['gelen']].baslik}' ≤ '{P[x].baslik}' (gelen miktar)"
    if gy and not gx:
        return y, f"'{P[gy[0].roller['gelen']].baslik}' ≤ '{P[y].baslik}' (gelen miktar)"
    fark = P[x].tamsayi_orani - P[y].tamsayi_orani
    if abs(fark) >= 0.3:
        q, p = (x, y) if fark > 0 else (y, x)
        return q, (f"tamsayı oranı '{P[q].baslik}' %{round(100 * P[q].tamsayi_orani)}, "
                   f"'{P[p].baslik}' %{round(100 * P[p].tamsayi_orani)}")
    return None, ""


def _atamaya_bagli_kanitlar(bg: Baglam, data_type: str, fields: List[str], kn: _Kanitlar, atanan: Dict[str, int]):
    """2. geçiş: ilk atamaya göre sınanan kısıtlar (tarih sırası, başlık/kalem yapısı, gelen miktar, borç/alacak)."""
    P = bg.profiller
    for f1, f2 in TARIH_SIRASI:
        a, b = atanan.get(f1), atanan.get(f2)
        if a is None or b is None or a == b:
            continue
        le, gt, n = K.tarih_sirasi(P, a, b)
        if n < 5:
            continue
        guclu = n >= K.GUCLU_ASGARI_SATIR
        if le >= 0.95 * n:
            k = _kanit("kisit", f"tarih sırası '{P[a].baslik}' ≤ '{P[b].baslik}' {sayi_metni(le)}/{sayi_metni(n)} "
                                f"satırda", le, n, True, [f1, f2], guclu)
            kn.kisit(f1, a, k)
            kn.kisit(f2, b, k)
        elif gt >= 0.9 * n:
            m = f"tarih sırası ters: '{P[a].baslik}' > '{P[b].baslik}' {sayi_metni(gt)}/{sayi_metni(n)} satırda"
            kn.celiski(f1, a, m, [f1, f2], gt, n)
            kn.celiski(f2, b, m, [f1, f2], gt, n)
            k = _kanit("kisit", m + " (yer değiştirmiş olabilir)", gt, n, True, [f1, f2], guclu)
            kn.kisit(f1, b, k)
            kn.kisit(f2, a, k)
        elif le < 0.8 * n:
            m = f"tarih sırası tutarsız ('{P[a].baslik}' ≤ '{P[b].baslik}' yalnız {sayi_metni(le)}/{sayi_metni(n)})"
            kn.celiski(f1, a, m, [f1, f2], le, n)
            kn.celiski(f2, b, m, [f1, f2], le, n)

    anahtar_alan = ANAHTAR_ALAN.get(data_type)
    k = atanan.get(anahtar_alan) if anahtar_alan else None
    if k is not None:
        def yapi(bk):
            G = bk["gruplar"]
            sabit = {c: s / G for c, s in bk["sabit"].items() if c != bk.get("bolum")}
            return (G, sabit, [c for c, o in sabit.items() if o >= 0.95 and P[c].oran(P[c].tarih_say) >= 0.5],
                    [c for c, o in sabit.items() if o >= 0.95 and P[c].oran(P[c].metin_say) >= 0.5],
                    [c for c, o in sabit.items() if o < 0.5])

        bk = K.baslik_kalem(P, k)
        fk = atanan.get("company_code")
        if bk and fk is not None and fk != k and not all(yapi(bk)[2:]):
            # 17E: numara tek başına başlık/kalem yapısı kurmuyorsa firma + no (numara firma içinde tekil) denenir;
            # kuruluyorsa bugünkü karar değişmez
            bk = K.baslik_kalem(P, k, fk) or bk
        if bk:
            G, sabit, sabit_tarih, sabit_metin, degisen = yapi(bk)
            guclu = bg.n >= K.GUCLU_ASGARI_SATIR
            if sabit_tarih and sabit_metin and degisen:
                kn.kisit(anahtar_alan, k, _kanit(
                    "kisit", f"'{P[k].baslik}' tekrarında {len(sabit_tarih) + len(sabit_metin)} tarih/metin sütunu "
                             f"sabit, {len(degisen)} sütun değişiyor ({sayi_metni(G)} çok satırlı grup)",
                    G, G, True, [anahtar_alan], guclu))
                for f in BASLIK_DUZEYI.get(data_type, ()):
                    c = atanan.get(f)
                    if c is None or c == k or c not in sabit:
                        continue
                    s = bk["sabit"][c]
                    if sabit[c] >= 0.95:
                        kn.kisit(f, c, _kanit("kisit", f"'{P[k].baslik}' başına sabit ({sayi_metni(s)}/"
                                                       f"{sayi_metni(G)} grup)", s, G, True, [anahtar_alan, f], guclu))
                    elif sabit[c] <= 0.7:
                        kn.celiski(f, c, f"'{P[k].baslik}' içinde değişiyor (sabit {sayi_metni(s)}/{sayi_metni(G)} "
                                         f"grup) — başlık düzeyi alan beklenirdi", [anahtar_alan, f], s, G)

    q = atanan.get("quantity")
    if q is not None and "received_qty" in fields:
        haric = tuple(c for c in (atanan.get("unit_price"), atanan.get("amount_excl_tax"),
                                  atanan.get("amount_incl_tax")) if c is not None)
        for r in K.gelen_miktar_iliskileri(P, q, haric):
            kn.kisit("received_qty", r.roller["gelen"], _iliski_kaniti(r, ["received_qty", "quantity"]))

    if data_type == "ledger":
        for alanlar in BAKIYE_ALANLARI:
            b = atanan.get(alanlar[2])
            if b is None or not kn.guclu_kisit(alanlar[2], b):
                continue
            for r in bg.bakiye:
                if r.roller["bakiye"] != b:
                    continue
                digerleri = [c for c in r.roller["grup"] if c != b]
                if {atanan.get(alanlar[0]), atanan.get(alanlar[1])} == set(digerleri):
                    kk = _iliski_kaniti(r, alanlar)
                    kk["metin"] = f"bakiye grubu: {r.metin}"
                    for f in alanlar[:2]:
                        kn.kisit(f, atanan[f], kk)


# ─── Macar algoritması (en iyi toplam, alan başına en çok bir sütun) ──────────

def _macar(maliyet: List[List[float]]) -> List[Optional[int]]:
    """n ≤ m dikdörtgen en küçük maliyet ataması (Kuhn–Munkres, O(n²m)). Satır → sütun."""
    n, m = len(maliyet), len(maliyet[0]) if maliyet else 0
    INF = float("inf")
    u, v, p, way = [0.0] * (n + 1), [0.0] * (m + 1), [0] * (m + 1), [0] * (m + 1)
    for i in range(1, n + 1):
        p[0], j0 = i, 0
        minv, used = [INF] * (m + 1), [False] * (m + 1)
        while True:
            used[j0] = True
            i0, delta, j1 = p[j0], INF, 0
            for j in range(1, m + 1):
                if not used[j]:
                    cur = maliyet[i0 - 1][j - 1] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j], way[j] = cur, j0
                    if minv[j] < delta:
                        delta, j1 = minv[j], j
            for j in range(m + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while j0:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
    out: List[Optional[int]] = [None] * n
    for j in range(1, m + 1):
        if p[j]:
            out[p[j] - 1] = j - 1
    return out


def _ata(fields: List[str], m: int, S) -> Dict[str, int]:
    """Puanı > 0 olan (alan, sütun) çiftleri arasında toplamı en büyük atama. Her alana bir 'boş' sütun eklenir
    (maliyet 0): kanıtı olmayan alan boş kalır."""
    if not fields or not m:
        return {}
    maliyet = [[-max(S(f, c), 0.0) for c in range(m)] + [0.0] * len(fields) for f in fields]
    sonuc = _macar(maliyet)
    return {f: c for f, c in zip(fields, sonuc) if c is not None and c < m and S(f, c) > EPS}


# ─── Genel API ────────────────────────────────────────────────────────────────

def tani(headers: List[Any], rows: List[List[Any]], data_type: str,
         baglam: Optional[Baglam] = None,
         ogrenilen: Optional[Dict[str, Dict[str, int]]] = None) -> Dict[str, Dict[str, Any]]:
    """{alan: sonuç} — veri türünün HER alanı için. Sonuç:
      sutun (0 tabanlı | None) · baslik · kademe (KESIN | ONERI | ADAY_YOK | YOK) · puan · fark (en yakın rakibe)
      · kesin_fark_esigi · kanit (tek satır Türkçe) · kanitlar [{tur, metin, sayi, toplam, gecti, alanlar, guclu}]
      · oneri_nedeni (yalnız ONERI) · adaylar [{sutun, baslik, doluluk, farkli, ortusme, puan}] (yalnız ADAY_YOK)."""
    data_type = veri_turu(data_type)          # 16H: eski orders_sa / orders_sd adı boş sonuç vermez (geriye uyum)
    bg = baglam or hazirla(headers, rows)
    fields = list(DATA_TYPES.get(data_type, {}).get("fields", {}))
    P = bg.profiller
    m = len(P)
    kn = _Kanitlar(fields)
    _, supheli = _baslik_kanitlari(bg, data_type, fields, kn, ogrenilen)
    _icerik_kanitlari(bg, fields, kn)
    _kisit_kanitlari(bg, data_type, fields, kn)
    _icerik_sezgileri(bg, data_type, fields, kn)

    def S(f, c):
        return kn.puan(f, c) if _kapi(f, P[c]) and (f, c) not in kn.engel else 0.0

    def rakipler(f, c, ters) -> List[Tuple[float, int]]:
        """(etkin puan, sütun): c2'ye geçmenin toplamı ne yapacağı — c2 başka alanın ise o alanın kaybı düşülür."""
        out = []
        for c2 in range(m):
            s2 = S(f, c2)
            if c2 == c or s2 <= EPS:
                continue
            g = ters.get(c2)
            out.append((s2 if g is None else s2 - S(g, c2) + max(S(g, c), 0.0), c2))
        return sorted(out, reverse=True)

    def esitsiz(atanan):
        """Eşitlikte Macar'ın keyfi seçtiği atama 2. geçişe GİRMEZ: keyfi seçimi 'doğrulayan' kanıt üretilmesin."""
        ters = {c: f for f, c in atanan.items()}
        return {f: c for f, c in atanan.items()
                if not (rk := rakipler(f, c, ters)) or S(f, c) - rk[0][0] > EPS}

    atanan = _ata(fields, m, S)
    _atamaya_bagli_kanitlar(bg, data_type, fields, kn, esitsiz(atanan))
    atanan = _ata(fields, m, S)
    ters = {c: f for f, c in atanan.items()}

    def aday(c, puan):
        p = P[c]
        return {"sutun": c, "baslik": bg.headers[c], "doluluk": round(100 * p.doluluk), "farkli": p.tekil,
                "ortusme": None, "puan": round(puan, 2)}

    out: Dict[str, Dict[str, Any]] = {}
    for f in fields:
        c = atanan.get(f)
        taban = {"kesin_fark_esigi": KESIN_FARK_ESIGI, "oneri_nedeni": None}
        if c is None:
            neden = supheli.get(f, {}).get("neden")
            out[f] = {"sutun": None, "baslik": None, "kademe": YOK, "puan": 0.0, "fark": None, **taban,
                      "kanit": neden or "kanıt yok (başlık, içerik ve kısıt uymadı)", "kanitlar": []}
            continue
        s = S(f, c)
        rk = rakipler(f, c, ters)
        fark = s - rk[0][0] if rk else s
        b = kn.b.get((f, c))
        kanitlar = ([b[1]] if b else []) + ([kn.i[(f, c)]] if (f, c) in kn.i else []) \
            + sorted(kn.k.get((f, c), []), key=lambda k: not k["guclu"]) + kn.x.get((f, c), [])
        if fark <= EPS:
            esit = [c] + [c2 for p2, c2 in rk if p2 >= s - EPS]
            adlar = " ve ".join(f"'{bg.headers[i]}'" for i in esit)
            out[f] = {"sutun": None, "baslik": None, "kademe": ADAY_YOK, "puan": round(s, 2), "fark": 0.0, **taban,
                      "kanit": f"{adlar} eşit derecede uygun (fark 0, kesin için {KESIN_FARK_ESIGI:g} gerekir); "
                               f"sütunu elle seçin",
                      "kanitlar": kanitlar, "adaylar": [aday(i, S(f, i)) for i in esit]}
            continue
        turler = set()
        if b and b[2]:
            turler.add("B")
        if (f, c) in kn.i and kn.i[(f, c)].get("guclu", True):
            turler.add("I")
        if kn.guclu_kisit(f, c):
            turler.add("K")
        xs = kn.x.get((f, c), [])
        iki_kanit = len(turler) >= 2 and (bg.n >= K.GUCLU_ASGARI_SATIR or {"B", "I"} <= turler)
        if xs:
            neden = f"çelişen kanıt: {xs[0]['metin']}"
        elif not iki_kanit:
            neden = ("az satır (<20): kısıt kesin kanıt sayılmaz" if bg.n < K.GUCLU_ASGARI_SATIR and _kisit_var(kn, f, c)
                     else "içerik sezgisi — tek başına kesin sayılmaz, onay gerekir"
                     if (f, c) in kn.i and not kn.i[(f, c)].get("guclu", True) and not turler
                     else "tek kanıt türü — onay gerekir")
        elif fark < KESIN_FARK_ESIGI:
            neden = f"en yakın rakibe fark {fark:g}, kesin için {KESIN_FARK_ESIGI:g} gerekir"
        else:
            neden = None
        kademe = KESIN if neden is None else ONERI
        parca = [k["metin"] for k in kanitlar if k["tur"] != "celiski"][:4] + \
                [f"UYARI: {k['metin']}" for k in xs]
        if neden and not xs:
            parca.append(neden)
        out[f] = {"sutun": c, "baslik": bg.headers[c], "kademe": kademe, "puan": round(s, 2),
                  "fark": round(fark, 2), "kesin_fark_esigi": KESIN_FARK_ESIGI, "oneri_nedeni": neden,
                  "kanit": " · ".join(parca), "kanitlar": kanitlar}
    return out


def _kisit_var(kn: _Kanitlar, f: str, c: int) -> bool:
    return bool(kn.k.get((f, c)))


def tani_hepsi(headers: List[Any], rows: List[List[Any]],
               ogrenilen: Optional[Dict[str, Dict[str, Dict[str, int]]]] = None) -> Dict[str, Any]:
    """Önizleme yanıtı için: {sutunlar: [sütun özeti], turler: {veri_türü: tani(...)}} — profil ve kısıtlar bir kez.
    ogrenilen (K8): {veri_türü: {başlık anahtarı: {alan: 1|0}}} — `tanima.ogrenme.yukle`."""
    bg = hazirla(headers, rows)
    og = ogrenilen or {}
    return {"sutunlar": sutun_ozeti(bg),
            "turler": {dt: tani(headers, rows, dt, bg, og.get(dt)) for dt in DATA_TYPES}}
