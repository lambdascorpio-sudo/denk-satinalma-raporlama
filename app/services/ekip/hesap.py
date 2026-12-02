"""Ekip KPI hesabı — TEK hesap (Tur 31-A · Mesaj 21). Uçlar (app/routers/ekip.py) yalnız bunu çağırır.

KAPSAM: ortak süzgeç — yıl (dönem tarihi), firma, alan süzgeci (?f=, ürün grubu dahil), seçim ve FİRMA YETKİSİ
`po_filter` ile; talepler `po_filter(alias="r")` + talep tarihinin yılı (uyum._talep_dokumu emsali). Gölge görünümlü
bağlantıda yetki dışı satır hiçbir toplama girmez.
PARA: TL = metrikler.spend_sql / harcama_toplam_sql (kur kuralı AYNI); TL'si bilinmeyen sipariş tutar toplamına girmez,
"kur yok" sayılır. Eksik girdi → None ("veri yok"), 0 yalnız gerçek sıfırdır. Her KPI kaç kayıttan hesaplandığını
(`kpi_n`) taşır.
KİŞİ: kisi.Cozucu (normalize anahtar + eşleme yapılandırması) — kayıt DEĞİŞMEZ.
ADİL KARŞILAŞTIRMA: n < az veri eşiği kişi gri, medyana girmez; medyan yalnız eşiği geçen kişi sayısı ≥ ekip eşiği
iken. Portföy farkı = ürün grubu dağılımında kişi ile ekip arasındaki toplam fark (½ Σ |pay farkı|, %) ≥ eşik."""
import statistics
from collections import Counter, defaultdict
from datetime import date
from typing import Any, Dict, List, Optional, Tuple

from app.filters import delivery_known_sql, po_filter, tesis_talep_kalem_suzgec_sql
from app.routers.orders import TALEP_SIPARIS_GUN_KURALI, talep_siparis_gunu
from app.services import tesis as tesis_svc
from app.services.analytics import metrikler as M
from app.services.ekip import ayar as A
from app.services.ekip.kisi import Cozucu, esleme_oku, kisi_kimligi, oneriler
from app.services.ekip.onay_zinciri import kademe_sureleri, zinciri_coz

ROLLER = ("satinalmaci", "talepci", "onayci")
ROL_ETIKET = {"satinalmaci": "Satınalmacı", "talepci": "Talepçi", "onayci": "Onaycı"}
KAPSAM_ESIK_PCT = 95.0
GRUPSUZ = "(grupsuz)"
SPARK_AY = 12
# Tur 37-F (KAPI kararı): satınalmacı döngü süresi TEK tanım — KPI (dönem medyanı) ve kişi çekmecesinin aylık serisi
# (ay medyanı) aynı kayıt başı süreden (orders.talep_siparis_gunu); (i) metni bu sabitten türetilir
DONGU_SATINALMACI_TANIM = f"talep → sipariş süresi (medyan): {TALEP_SIPARIS_GUN_KURALI}"

# (i) metinleri: kodun dayanak alanı (yapılandırma DEĞİL). gerekli: hesap için gereken alan(lar) — yoksa "veri yok".
KPI_TANIMLARI: Dict[str, List[Dict[str, Any]]] = {
    "satinalmaci": [
        {"anahtar": "dongu_gun", "ad": "Döngü süresi", "birim": "gün", "gerekli_alan": "Talep tarihi",
         "tanim": DONGU_SATINALMACI_TANIM},
        {"anahtar": "teklif_kapsam_pct", "ad": "Teklif kapsamı", "birim": "%", "gerekli_alan": "Teklif dökümü",
         "tanim": "en az bir kalemi 2 ya da daha çok aday teklifle karşılaştırılabilen siparişlerin TL tutar payı "
                  "(teklif bağı: tasarruf bulucunun TEK kuralı — aynı firma, aynı ürün, aynı para birimi/birim)"},
        {"anahtar": "tasarruf_tl", "ad": "Tasarruf fırsatı", "birim": "TL", "gerekli_alan": "Teklif dökümü",
         "tanim": "kalem başına (birim fiyat − en ucuz aday teklif) × miktar, negatifse 0, TL (tasarruf bulucu ile "
                  "aynı formül); kişinin siparişlerinin kalemleri toplamı"},
        {"anahtar": "tam_teslim_pct", "ad": "Tam teslim", "birim": "%", "gerekli_alan": "Teslim Durumu",
         "tanim": "tam teslim kalem (|gelen − sipariş| ÷ sipariş ≤ miktar toleransı, Ayarlar) / teslim durumu bilinen "
                  "kalem (iptal ve sipariş miktarı ≤0 kalem paydada değil; miktar boşsa teslim durumu esas); termine bakmaz — ortak 'Tam teslim' "
                  "tanımı (Tur 47 B)"},
        {"anahtar": "kalem_siparis", "ad": "Kalem / sipariş", "birim": "adet", "gerekli_alan": None,
         "tanim": "iptal dışı kalem sayısı / sipariş sayısı"},
        {"anahtar": "gecikmis_acik_tl", "ad": "Gecikmiş açık tutar", "birim": "TL", "gerekli_alan": "Teslim Durumu",
         "tanim": "dönem tarihinden bu yana veri tarihine göre gecikme eşiğinden (Ayarlar) fazla geçmiş siparişlerin "
                  "teslim bekleyen kalemlerinin TL tutarı"},
        {"anahtar": "sozlesme_pay_pct", "ad": "Sözleşmeli harcama payı", "birim": "%", "gerekli_alan": "Sözleşme no",
         "tanim": "sözleşmeye bağlı siparişlerin TL payı; sözleşme alanı yüklenmeden hesaplanmaz"},
    ],
    "talepci": [
        {"anahtar": "acil_pct", "ad": "Acil talep payı", "birim": "%", "gerekli_alan": "İstenen teslim tarihi",
         "tanim": "istenen teslim süresi ürün grubunun olağan teslim süresinden kısa taleplerin payı; talep "
                  "içe aktarmasında istenen teslim tarihi alanı yok, hesaplanmıyor"},
        {"anahtar": "ret_pct", "ad": "Ret / iptal payı", "birim": "%", "gerekli_alan": "Talep durumu",
         "tanim": "reddedilen ya da iptal edilen taleplerin payı; talep içe aktarmasında talep durumu alanı yok, "
                  "hesaplanmıyor"},
        {"anahtar": "donusum_pct", "ad": "Talep → sipariş", "birim": "%", "gerekli_alan": None,
         "tanim": "aynı firmada, talep numarası bir sipariş kaleminin talep numarasıyla eşleşen taleplerin payı · talep başına "
                  "sayılır, Talepler listesinin satırı ise talep kalemidir · tesis kısıtında yalnız görünen sipariş sayılır: "
                  "listede \"yetki dışı sipariş\" görünen talep bu paya girmez"},
        {"anahtar": "mukerrer", "ad": "Parçalı / mükerrer talep", "birim": "adet", "gerekli_alan": None,
         "tanim": "aynı kişinin aynı ürünü önceki talebinden sonra mükerrer talep penceresi (Ayarlar) içinde yeniden "
                  "istediği talep sayısı"},
        {"anahtar": "ilk_onay_gun", "ad": "İlk onaya bekleme", "birim": "gün", "gerekli_alan": "Talep onay tarihi",
         "tanim": "talep tarihinden ilk onaya geçen gün; talep içe aktarmasında talep onay tarihi alanı yok, "
                  "hesaplanmıyor"},
    ],
    "onayci": [
        {"anahtar": "kuyruk_medyan_gun", "ad": "Kuyruk süresi (medyan)", "birim": "gün", "gerekli_alan": None,
         "tanim": "onay kademesinde bekleme: bu kademenin zamanı − önceki kademenin zamanı (1. kademede − sipariş "
                  "tarihi); yer tutucu adım, negatif süre ve önceki kademesi onaysız adım hariç"},
        {"anahtar": "kuyruk_ort_gun", "ad": "Kuyruk süresi (ortalama)", "birim": "gün", "gerekli_alan": None,
         "tanim": "aynı kademe süreleri ortalaması"},
        {"anahtar": "yavas_tutar_tl", "ad": "Uzun bekleyen tutar", "birim": "TL", "gerekli_alan": None,
         "tanim": "kişinin kademesinde 'uzun bekleme' sınırından (Ayarlar) uzun süren onayların sipariş TL tutarı"},
        {"anahtar": "toplu_onay", "ad": "Toplu onay", "birim": "adet", "gerekli_alan": None,
         "tanim": "aynı kişinin aynı dakikada toplu onay eşiği (Ayarlar) ya da daha fazla verdiği onay sayısı"},
    ],
}
BOS_DURUM = {
    "satinalmaci": ("Satınalmacı", "Siparişlere satınalmacı sütunu eklenince burada görünür"),
    "talepci": ("Talep dökümü · Oluşturan", "Talep dökümü (oluşturan sütunuyla) yüklenince burada görünür"),
    "onayci": ("Onay Bilgileri", "Siparişlere onay bilgileri sütunu eklenince burada görünür"),
}
HACIM_TANIMI = {
    "satinalmaci": "sipariş sayısı (iptal dışı) ve TL tutarı (kur çevrimli; kur yoksa tutara girmez)",
    "talepci": "talep sayısı (talep dökümü başlığı)",
    "onayci": ("onaylanan kademe sayısı ve onaylanan siparişlerin TL tutarı (ekip toplamında her sipariş bir kez; "
               "kişi satırında kişinin onayladığı siparişler)"),
}
GOODHART = ("Tek bir göstergeyle değerlendirmeyin: kısa onay süresi körlemesine onayla, yüksek tasarruf şişirilmiş ilk "
            "teklifle, düşük ret payı sorgusuz kabulle elde edilebilir. Göstergeler süreç darboğazını ve iş yükünü "
            "anlatır, kişiyi değil.")
KILIT_NOTU = "Kişi bazlı veriyi görme izniniz yok; ekip toplamları gösteriliyor (rol ayarı: Kişi bazlı veriyi görebilir)."


# ─── Ortak ──────────────────────────────────────────────────────────────────────────────────────────────────────────

def _medyan(xs) -> Optional[float]:
    xs = [x for x in xs if x is not None]
    return round(float(statistics.median(xs)), 4) if xs else None


def _ort(xs) -> Optional[float]:
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 4) if xs else None


def _pct(pay, payda) -> Optional[float]:
    return round(100.0 * pay / payda, 2) if payda else None


def _ay_listesi(ref: Optional[str]) -> List[str]:
    if not ref:
        return []
    y, m = int(ref[:4]), int(ref[5:7])
    out = []
    for _ in range(SPARK_AY):
        out.append(f"{y:04d}-{m:02d}")
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return out[::-1]


def _tvd(p: Dict[str, float], q: Dict[str, float]) -> Optional[float]:
    tp, tq = sum(p.values()), sum(q.values())
    if not tp or not tq:
        return None
    gruplar = set(p) | set(q)
    return round(50.0 * sum(abs(p.get(g, 0) / tp - q.get(g, 0) / tq) for g in gruplar), 2)


class Kapsam:
    """İsteğin süzgeci: siparişler (po) ve talepler (r) için WHERE parçaları."""

    def __init__(self, conn, year: Optional[int], company_id: Optional[int]):
        self.year, self.company_id = year, company_id
        # sipariş düzeyi (yalnız `po` okuyan sorgular: talep tarihi) · kalem kapsamlı (Tur 37-H: `oi` kalem satırı okuyan
        # sipariş/grup sorguları — kalem düzeyi süzgeçte yalnız EŞLEŞEN kalemler; Özet ile aynı küme)
        self.po_flt, self.po_par = po_filter(year, company_id, kalem=None)
        self.kalem_flt, self.kalem_par = po_filter(year, company_id, kalem="oi")
        r_flt, r_par = po_filter(None, company_id, alias="r")
        if year:
            r_flt += " AND strftime('%Y', r.request_date) = ?"
            r_par = list(r_par) + [str(year)]
        self.r_flt, self.r_par = r_flt, list(r_par)
        self.ri_flt, self.ri_par = tesis_talep_kalem_suzgec_sql()   # karışık talebin öbür tesis kalemi sayılmaz


# Satınalmacı: şema alanı `buyer`; boşsa eski yüklemenin / zenginleştirmenin serbest alanı `extra.satinalmaci`
# (Tur 31-C — GERİ UYUMLU OKUMA: kayıt değişmez, göç/ALTER yok; dolu `buyer` her zaman önceliklidir).
_ESKI_BUYER = ("NULLIF(TRIM(CAST(CASE WHEN json_valid(po.extra) THEN json_extract(po.extra, '$.satinalmaci') END "
               "AS TEXT)), '')")
BUYER_SQL = f"COALESCE(NULLIF(TRIM(po.buyer), ''), {_ESKI_BUYER})"
BUYER_ESKI_SQL = f"(NULLIF(TRIM(po.buyer), '') IS NULL AND {_ESKI_BUYER} IS NOT NULL)"


# ─── Ham kayıtlar ───────────────────────────────────────────────────────────────────────────────────────────────────

def _siparisler(conn, k: Kapsam) -> Dict[int, Dict[str, Any]]:
    sp = M.spend_sql("oi.amount_excl_tax")
    idisi = M.iptal_disi("oi")
    esik = M.ayar(conn, "analiz_gecikme_esik_gun")
    ref_g = M.ref_date_firma(conn, k.company_id)
    gecik = (f"CASE WHEN {M.gecikmis_kosul('po')} THEN SUM(CASE WHEN {M.BEKLEYEN_KALEM} THEN {sp} END) END"
             if ref_g else "NULL")
    gp = [ref_g, esik] if ref_g else []
    rows = conn.execute(f"""
        SELECT po.id, po.order_no, po.company_id, po.tesis_id, po.tesis_durumu, {BUYER_SQL} AS buyer, {BUYER_ESKI_SQL} AS buyer_eski,
               po.donem_tarihi, po.order_date, po.approval_info, s.name AS tedarikci, po.supplier_id AS tedarikci_id,
               SUM(CASE WHEN oi.id IS NOT NULL AND {idisi} THEN 1 ELSE 0 END) AS kalem,
               COUNT(oi.id) AS kalem_hepsi,
               {M.harcama_toplam_sql('oi.amount_excl_tax')} AS tutar_tl,
               SUM(CASE WHEN oi.id IS NOT NULL AND {idisi} AND oi.amount_excl_tax IS NOT NULL AND {sp} IS NULL
                        THEN 1 ELSE 0 END) AS kur_yok,
               SUM(CASE WHEN oi.id IS NOT NULL AND {idisi} AND {delivery_known_sql('oi')}
                        AND {M.tam_teslim_sql('oi')} THEN 1 ELSE 0 END) AS tam,      -- Tur 47 B: tek tam teslim kuralı
               SUM(CASE WHEN oi.id IS NOT NULL AND {idisi} AND {delivery_known_sql('oi')}
                        AND NOT {M.miktar_sifirdan_buyuk_degil_sql('oi')} THEN 1 ELSE 0 END) AS bilinen,
               {gecik} AS gecikmis_tl
        FROM purchase_orders po
        LEFT JOIN order_items oi ON oi.order_id = po.id
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        WHERE 1=1 {k.kalem_flt}
        GROUP BY po.id""", gp + list(k.kalem_par)).fetchall()
    out = {}
    for r in rows:
        if r["kalem_hepsi"] and not r["kalem"]:
            continue                          # yalnız iptal kalemli sipariş sayılmaz (metrikler.siparis_sayisi_sql)
        d = dict(r)
        d["gruplar"] = {}
        out[r["id"]] = d
    if out:
        for g in conn.execute(f"""
            SELECT oi.order_id, COALESCE(pc.name, '{GRUPSUZ}') AS grup, SUM({sp}) AS tl
            FROM purchase_orders po JOIN order_items oi ON oi.order_id = po.id
            LEFT JOIN products p ON p.id = oi.product_id LEFT JOIN product_categories pc ON pc.id = p.category_id
            WHERE {idisi} {k.kalem_flt}
            GROUP BY oi.order_id, grup""", list(k.kalem_par)):
            s = out.get(g["order_id"])
            if s is not None and g["tl"] is not None:
                s["gruplar"][g["grup"]] = s["gruplar"].get(g["grup"], 0.0) + g["tl"]
    return out


def _teklif(conn, k: Kapsam) -> Tuple[Dict[int, Dict[str, Any]], int]:
    """Sipariş → {aday (en çok aday teklif), tasarruf_tl}; ve kapsamdaki teklif satırı sayısı (0 → veri yok)."""
    from app.services.analytics.tasarruf import tasarruf
    t = tasarruf(conn, k.year, k.company_id)
    out: Dict[int, Dict[str, Any]] = {}
    for it in t["items"]:
        d = out.setdefault(it["order_id"], {"aday": 0, "tasarruf_tl": 0.0, "kur_yok": 0})
        d["aday"] = max(d["aday"], it.get("candidate_quotes") or 0)
        if (it["saving"] or 0) > 0:
            if it.get("kur") is None:
                d["kur_yok"] += 1
            else:
                d["tasarruf_tl"] += it["saving"] * it["kur"]
    return out, int(t["basis"].get("quotes_in_scope") or 0)


def _talepler(conn, k: Kapsam) -> Dict[int, Dict[str, Any]]:
    # Tur 49-Z (KAPI kararı b): dönüşüm (VAR/YOK) TÜM siparişlerden — kural dışı siparişe dönen talep "dönmedi" sayılmaz.
    # Sütun kuralı varken ana tablo (yalnız yetkili firmalar; talep görünür olduğundan firması zaten yetkili); yalnız
    # EXISTS döner, sipariş ayrıntısı okunmaz. Kural yokken gölge görünüm = ana tablo.
    # Tur 77 (denetim S4): tesis kısıtında dönüşüm yalnız görünen siparişten; başka tesisin siparişi yüzdeye girmez.
    from app.database import aktif_tesis, siparis_kisitli
    if siparis_kisitli() and aktif_tesis() is None:   # Tur 53-P6: "yalnız kendi" de (başka satınalmacının siparişine dönen talep)
        from app.routers.talepler import yetki_disi_firma_kosulu
        oi_t, po_t = "main.order_items", "main.purchase_orders"
        firma = f" AND {yetki_disi_firma_kosulu('po2.company_id')}"
    else:
        oi_t, po_t, firma = "order_items", "purchase_orders", ""
    rows = conn.execute(f"""
        SELECT r.id, r.req_no, r.company_id, r.tesis_id, r.tesis_durumu, r.requestor, r.request_date,
               EXISTS(SELECT 1 FROM {oi_t} oi JOIN {po_t} po2 ON po2.id = oi.order_id
                      WHERE r.req_key IS NOT NULL AND oi.req_key = r.req_key AND po2.company_id = r.company_id{firma})
                   AS donustu
        FROM requisitions r WHERE 1=1 {k.r_flt}""", k.r_par).fetchall()
    out = {r["id"]: dict(r, urunler=set(), gruplar={}) for r in rows}
    if out:
        for g in conn.execute(f"""
            SELECT ri.requisition_id, ri.product_id, COALESCE(pc.name, '{GRUPSUZ}') AS grup
            FROM requisitions r JOIN requisition_items ri ON ri.requisition_id = r.id
            LEFT JOIN products p ON p.id = ri.product_id LEFT JOIN product_categories pc ON pc.id = p.category_id
            WHERE 1=1 {k.r_flt}{k.ri_flt}""", k.r_par + k.ri_par):
            t = out.get(g["requisition_id"])
            if t is None:
                continue
            if g["product_id"] is not None:
                t["urunler"].add(g["product_id"])
            t["gruplar"][g["grup"]] = t["gruplar"].get(g["grup"], 0.0) + 1
    return out


def _talep_kilidi() -> Optional[dict]:
    from app.auth import kapsam_disi_durumu
    return kapsam_disi_durumu("talep")


# ─── Rol kayıtları: kişi anahtarı → kayıt listesi ───────────────────────────────────────────────────────────────────

class Veri:
    """Bir isteğin tüm rol kayıtları (tek geçiş) + kişi çözücü."""

    def __init__(self, conn, year: Optional[int], company_id: Optional[int]):
        self.conn = conn
        self.ayar = A.oku(conn)
        self.kapsam = Kapsam(conn, year, company_id)
        self.cozucu = Cozucu(esleme_oku(conn))
        self.siparis = _siparisler(conn, self.kapsam)
        self.talep_kilit = _talep_kilidi()
        self.talep = {} if self.talep_kilit else _talepler(conn, self.kapsam)
        self._teklif = None
        self.kisiler: Dict[str, Dict[str, Dict[str, Any]]] = {r: {} for r in ROLLER}
        self.sayac: Dict[str, Dict[str, Any]] = {r: {} for r in ROLLER}
        self._kur()

    def teklif(self):
        if self._teklif is None:
            self._teklif = _teklif(self.conn, self.kapsam)
        return self._teklif

    def teklif_evrak(self):
        """45-E2 B2: (evrak tipleri, kapsam dışı evrak tipindeki sipariş kimlikleri) — tasarruf ile aynı ortak kural."""
        if "_teklif_evrak" not in self.__dict__:
            from app.services.analytics import tasarruf as T
            evrak = T.teklif_evrak_tipleri(self.conn)
            self._teklif_evrak = (evrak, T.teklif_evrak_disi_siparisler(self.conn, evrak))
        return self._teklif_evrak

    def _kisi(self, rol: str, ham: Any) -> Optional[Dict[str, Any]]:
        c = self.cozucu.coz(ham)
        if c is None:
            return None
        anahtar, kanonik, kod_adi = c
        p = self.kisiler[rol].setdefault(anahtar, {"anahtar": anahtar, "kanonik": kanonik, "adlar": Counter(),
                                                   "yazimlar": Counter(), "kayitlar": []})
        ham_s = str(ham)
        p["yazimlar"][ham_s] += 1
        p["adlar"][kod_adi or " ".join(ham_s.split())] += 1
        return p

    def _kur(self):
        z = {"ayristirilamadi": 0, "negatif": 0, "bekleyen": 0, "onceki_onaysiz": 0, "siparis_tarihsiz": 0,
             "aykiri": 0}
        self.zincir: Dict[int, Dict[str, Any]] = {}
        for s in self.siparis.values():
            p = self._kisi("satinalmaci", s["buyer"])
            if p is not None:
                p["kayitlar"].append(s)
            cz = zinciri_coz(s["approval_info"])
            z["ayristirilamadi"] += cz["ayristirilamadi"]
            z["aykiri"] += sum(1 for a in cz["adimlar"] if a.get("aykiri"))
            if not cz["adimlar"]:
                continue
            # 1. kademe başlangıcı yalnız SİPARİŞ TARİHİ: dönem tarihi sipariş tarihi yoksa ONAY tarihidir (= zincirin
            # sonu) → negatif süre üretir (tam veri denetimi Ş1: demo 10.923 zincirin 6.965'i). Yoksa 'siparis_tarihi_yok'.
            sureler = kademe_sureleri(cz["adimlar"], s["order_date"])
            self.zincir[s["id"]] = {"adimlar": cz["adimlar"], "sureler": sureler}
            z["bekleyen"] += sum(1 for a in cz["adimlar"] if not a["onaylandi"])
            for x in sureler:
                z["negatif"] += x["neden"] == "negatif"
                z["onceki_onaysiz"] += x["neden"] == "onceki_onaysiz"
                z["siparis_tarihsiz"] += x["neden"] == "siparis_tarihi_yok"
                z["aykiri"] += x["neden"] == "aykiri"
                p = self._kisi("onayci", x["kisi"])
                if p is not None:
                    p["kayitlar"].append({**s, "kademe": x["kademe"], "gun": x["gun"], "zaman": x["zaman"],
                                          "neden": x["neden"]})
        self.zincir_sayac = z
        for t in self.talep.values():
            p = self._kisi("talepci", t["requestor"])
            if p is not None:
                p["kayitlar"].append(t)

    @staticmethod
    def gorunen_ad(p) -> str:
        if p["kanonik"]:
            return p["kanonik"]
        # en sık yazım; eşitlikte küçük harf içeren (okunur), sonra sözlük sırası
        return min(p["adlar"].items(), key=lambda kv: (-kv[1], not any(ch.islower() for ch in kv[0]), kv[0]))[0]

    def talep_tarihleri(self, ids) -> Dict[int, Any]:
        """Tur 37-A: siparişin talep tarihi — filters.talep_tarihi_sql (TEK kural: dosya değeri, yoksa AYNI firmadaki
        bağlı talebin en erkeni). Yalnız verilen (zaten kapsamdaki) siparişler için; kapsam süzgeci yine uygulanır.
        Tur 37-F: KPI her kişi için istediğinden istek içinde önbellekli (aynı sipariş bir kez okunur)."""
        from app.filters import talep_tarihi_sql
        bellek: Dict[int, Any] = self.__dict__.setdefault("_talep_tarihi_bellek", {})
        ids = list(dict.fromkeys(ids))
        eksik = [i for i in ids if i not in bellek]
        for i in range(0, len(eksik), 500):
            parca = eksik[i:i + 500]
            for p in parca:
                bellek[p] = None            # kapsam dışı / bulunmayan: tarih yok
            for r in self.conn.execute(
                    f"SELECT po.id, {talep_tarihi_sql('po')} AS t FROM purchase_orders po "
                    f"WHERE po.id IN ({','.join('?' * len(parca))}) {self.kapsam.po_flt}",
                    parca + list(self.kapsam.po_par)):
                bellek[r["id"]] = r["t"]
        return {i: bellek[i] for i in ids if bellek[i] is not None}

    def roller(self, anahtar: str) -> Dict[str, int]:
        return {r: len(self.kisiler[r][anahtar]["kayitlar"]) for r in ROLLER if anahtar in self.kisiler[r]}


# ─── KPI ────────────────────────────────────────────────────────────────────────────────────────────────────────────

def _tutar(kayitlar) -> Optional[float]:
    tl = [k["tutar_tl"] for k in kayitlar if k.get("tutar_tl") is not None]
    return round(sum(tl), 2) if tl else None


def _kpi_satinalmaci(v: Veri, kayitlar) -> Tuple[Dict[str, Any], Dict[str, int]]:
    tekl, teklif_satiri = v.teklif()
    tam = sum(k["tam"] for k in kayitlar)
    bilinen = sum(k["bilinen"] for k in kayitlar)
    kalem = sum(k["kalem"] for k in kayitlar)
    disi = v.teklif_evrak()[1]          # 45-E2 B2: kapsam dışı evrak tipindeki sipariş paydaya da girmez
    tlli = [k for k in kayitlar if k["tutar_tl"] is not None and k["id"] not in disi]
    kapsam_tl = sum(k["tutar_tl"] for k in tlli if tekl.get(k["id"], {}).get("aday", 0) >= 2)
    toplam_tl = sum(k["tutar_tl"] for k in tlli)
    gec = [k["gecikmis_tl"] for k in kayitlar if k["gecikmis_tl"] is not None]
    ref_var = M.ref_date_firma(v.conn, v.kapsam.company_id) is not None
    dongu = [g for _, g in _talep_siparis_gunleri(v, kayitlar)]
    kpi = {
        "dongu_gun": _medyan(dongu) if dongu else None,     # Tur 37-F: aylık seriyle aynı tanım; kayıt yoksa veri yok
        "teklif_kapsam_pct": _pct(kapsam_tl, toplam_tl) if teklif_satiri and toplam_tl > 0 else None,
        "tasarruf_tl": (round(sum(tekl.get(k["id"], {}).get("tasarruf_tl", 0.0) for k in kayitlar), 2)
                        if teklif_satiri else None),
        "tam_teslim_pct": _pct(tam, bilinen),
        "kalem_siparis": round(kalem / len(kayitlar), 2) if kayitlar else None,
        "gecikmis_acik_tl": (round(sum(gec), 2) if gec else (0.0 if ref_var and bilinen else None)),
        "sozlesme_pay_pct": None,
    }
    n = {"dongu_gun": len(dongu), "teklif_kapsam_pct": len(tlli) if teklif_satiri else 0,
         "tasarruf_tl": len(kayitlar) if teklif_satiri else 0, "tam_teslim_pct": bilinen,
         "kalem_siparis": len(kayitlar), "gecikmis_acik_tl": bilinen if ref_var else 0, "sozlesme_pay_pct": 0}
    return kpi, n


# Tur 94-C: talep içe aktarmasında istenen teslim tarihi, talep durumu ve talep onay tarihi alanı YOK (importer
# "requisitions" alanları) → bu üç gösterge hiçbir veriyle hesaplanmaz. "veri_yok" (= alanı yükle) yalan olurdu:
# durum "hesaplanmiyor", arayüz göstermez. Alan eklenince buradan çıkarılır ve _kpi_talepci hesaplar.
# Tur 94-E: sipariş içe aktarmasında sözleşme no alanı da YOK → satınalmacı "Sözleşmeli harcama payı" aynı durumda.
HESAPLANMAYAN = {"talepci": frozenset({"acil_pct", "ret_pct", "ilk_onay_gun"}),
                 "satinalmaci": frozenset({"sozlesme_pay_pct"})}


def _kpi_talepci(v: Veri, kayitlar) -> Tuple[Dict[str, Any], Dict[str, int]]:
    pencere = v.ayar["mukerrer_gun"]
    tarihli = sorted((k for k in kayitlar if k["request_date"]), key=lambda k: (k["request_date"], k["id"]))
    muk = 0
    for i, t in enumerate(tarihli):
        dt = date.fromisoformat(t["request_date"][:10])
        for o in tarihli[:i]:
            if (dt - date.fromisoformat(o["request_date"][:10])).days <= pencere and t["urunler"] & o["urunler"]:
                muk += 1
                break
    kpi = {"acil_pct": None, "ret_pct": None,
           "donusum_pct": _pct(sum(1 for k in kayitlar if k["donustu"]), len(kayitlar)),
           "mukerrer": muk, "ilk_onay_gun": None}
    n = {"acil_pct": 0, "ret_pct": 0, "donusum_pct": len(kayitlar), "mukerrer": len(tarihli), "ilk_onay_gun": 0}
    return kpi, n


def _kpi_onayci(v: Veri, kayitlar) -> Tuple[Dict[str, Any], Dict[str, int]]:
    gun = [k["gun"] for k in kayitlar if k["gun"] is not None]
    # aynı kişi aynı siparişin iki yavaş kademesinde olsa da sipariş tutarı BİR kez sayılır (T31C)
    yavas = {k["id"]: k["tutar_tl"] for k in kayitlar if k["gun"] is not None and k["gun"] > v.ayar["yavas_gun"]}
    yavas_tl = [t for t in yavas.values() if t is not None]
    dakika = Counter(k["zaman"].strftime("%Y-%m-%d %H:%M") for k in kayitlar if k["zaman"] is not None)
    toplu = sum(n for n in dakika.values() if n >= v.ayar["toplu_onay_adet"])
    kpi = {"kuyruk_medyan_gun": _medyan(gun), "kuyruk_ort_gun": _ort(gun),
           "yavas_tutar_tl": round(sum(yavas_tl), 2) if gun else None, "toplu_onay": toplu}
    n = {"kuyruk_medyan_gun": len(gun), "kuyruk_ort_gun": len(gun), "yavas_tutar_tl": len(gun),
         "toplu_onay": sum(dakika.values())}
    return kpi, n


KPI_FONK = {"satinalmaci": _kpi_satinalmaci, "talepci": _kpi_talepci, "onayci": _kpi_onayci}


def _ay(rol: str, k) -> Optional[str]:
    if rol == "onayci":
        return k["zaman"].strftime("%Y-%m") if k.get("zaman") else None
    t = k["request_date"] if rol == "talepci" else k["donem_tarihi"]
    return str(t)[:7] if t else None


def _ref(v: Veri, rol: str) -> Optional[str]:
    aylar = [a for p in v.kisiler[rol].values() for a in (_ay(rol, k) for k in p["kayitlar"]) if a]
    if rol == "satinalmaci":
        aylar += [str(s["donem_tarihi"])[:7] for s in v.siparis.values() if s["donem_tarihi"]]
    return max(aylar) if aylar else None


def _sparkline(rol: str, kayitlar, aylar: List[str]) -> List[Dict[str, Any]]:
    adet, tl = Counter(), defaultdict(float)
    tl_var = set()
    for k in kayitlar:
        a = _ay(rol, k)
        if a is None:
            continue
        adet[a] += 1
        if rol != "talepci" and k.get("tutar_tl") is not None:
            tl[a] += k["tutar_tl"]
            tl_var.add(a)
    return [{"ay": a, "adet": adet.get(a, 0), "tutar_tl": round(tl[a], 2) if a in tl_var else None} for a in aylar]


# Tur 37-A: kişi çekmecesi 12 ay sekmesinin aylık döngü süresi — rolün KENDİ süre tanımı (yeniden kullanım, kopya yok):
# satınalmacı = talep → sipariş günü (orders.talep_siparis_gunu: dönem tarihi − talep tarihi, 0–365, yer tutucu girmez);
# onaycı = kuyruk süresi KPI'sının kademe süresi (aynı kayıt, aynı süzgeç); talepçi = talep onay tarihi alanı şemada yok.
# Ay = `_ay` (sparkline ile aynı ay). Değer = ayın medyanı; `n` = o ayda süresi hesaplanan kayıt; kaydı olmayan ay null.
DONGU_SERI_NEDENI = {"talepci": "İlk onaya bekleme: talep onay tarihi alanı yüklenmeden aylık süre hesaplanmaz"}


def _talep_siparis_gunleri(v: "Veri", kayitlar) -> List[Tuple[Dict[str, Any], float]]:
    """Tur 37-F: satınalmacı kayıtlarının talep → sipariş günü (orders.talep_siparis_gunu; 0–365, yer tutucu/tutarsız
    girmez) — KPI ve aylık seri BU listeden. Süresi hesaplanamayan kayıt listede yok."""
    tt = v.talep_tarihleri([k["id"] for k in kayitlar])
    out = []
    for k in kayitlar:
        g = talep_siparis_gunu(tt.get(k["id"]), k["order_date"], k["donem_tarihi"])["gun"]
        if g is not None:
            out.append((k, g))
    return out


def _dongu_tanimi(rol: str) -> Optional[str]:
    if rol == "satinalmaci":
        return f"{DONGU_SATINALMACI_TANIM}; aylık seride ay medyanı, ay = siparişin dönem tarihi"
    if rol == "onayci":
        t = next(x for x in KPI_TANIMLARI["onayci"] if x["anahtar"] == "kuyruk_medyan_gun")
        return f"Kuyruk süresi (ay medyanı): {t['tanim']}; ay = onay zamanı"
    return None


def _dongu_serisi(v: "Veri", rol: str, kayitlar, aylar: List[str]) -> List[Dict[str, Any]]:
    gunler: Dict[str, List[float]] = defaultdict(list)
    if rol == "satinalmaci":
        for k, g in _talep_siparis_gunleri(v, kayitlar):
            a = _ay(rol, k)
            if a:
                gunler[a].append(g)
    elif rol == "onayci":
        for k in kayitlar:
            a = _ay(rol, k)
            if a and k["gun"] is not None:
                gunler[a].append(k["gun"])
    return [{"ay": a, "gun": _medyan(gunler[a]) if gunler.get(a) else None, "n": len(gunler.get(a, ()))}
            for a in aylar]


def _portfoy(rol: str, kayitlar) -> Dict[str, float]:
    d: Dict[str, float] = defaultdict(float)
    for k in kayitlar:
        for g, x in k["gruplar"].items():
            d[g] += x
    return dict(d)


def _kisi_ozeti(v: Veri, rol: str, anahtar: str, aylar) -> Dict[str, Any]:
    p = v.kisiler[rol][anahtar]
    ks = p["kayitlar"]
    kpi, kpi_n = KPI_FONK[rol](v, ks)
    siparis_ids = {k["id"] for k in ks}
    return {"kisi_id": kisi_kimligi(anahtar), "anahtar": anahtar, "ad": Veri.gorunen_ad(p), "n": len(ks),
            "az_veri": len(ks) < v.ayar["az_veri_esik"],
            "hacim_adet": len(ks), "siparis_adet": len(siparis_ids) if rol != "talepci" else None,
            "hacim_tutar_tl": None if rol == "talepci" else _tutar(
                [v.siparis[i] for i in siparis_ids] if rol == "onayci" else ks),
            "kpi": kpi, "kpi_n": kpi_n, "sparkline": _sparkline(rol, ks, aylar),
            "_portfoy": _portfoy(rol, [v.siparis[i] for i in siparis_ids] if rol == "onayci" else ks),
            "diger_roller": {r: n for r, n in v.roller(anahtar).items() if r != rol}}


def _medyanlar(v: Veri, rol: str, kisiler) -> Tuple[Dict[str, Optional[float]], bool, int]:
    yeterli = [k for k in kisiler if not k["az_veri"]]
    cizgi = len(yeterli) >= v.ayar["ekip_esik"] and len(yeterli) > 0
    med = {}
    for t in KPI_TANIMLARI[rol]:
        a = t["anahtar"]
        med[a] = _medyan(k["kpi"][a] for k in yeterli) if cizgi else None
    return med, cizgi, len(yeterli)


def _konum(deger, medyan) -> Optional[str]:
    if deger is None or medyan is None:
        return None
    return "ust" if deger > medyan else "alt" if deger < medyan else "esit"


def _kapsam(v: Veri, rol: str) -> Dict[str, Any]:
    if rol == "talepci":
        toplam = len(v.talep)
        dolu = sum(1 for t in v.talep.values() if v.cozucu.coz(t["requestor"]) is not None)
        d = {"alan": "Talep dökümü · Oluşturan", "birim": "talep", "toplam": toplam, "dolu": dolu,
             "oran_pct": _pct(dolu, toplam)}
        if v.talep_kilit:
            d["kapsam_disi"] = v.talep_kilit
        return d
    alan = "buyer" if rol == "satinalmaci" else "approval_info"
    toplam = len(v.siparis)
    dolu_s = [s for s in v.siparis.values() if s[alan] is not None and str(s[alan]).strip()]
    tl_toplam = sum(s["tutar_tl"] for s in v.siparis.values() if s["tutar_tl"] is not None)
    tl_dolu = sum(s["tutar_tl"] for s in dolu_s if s["tutar_tl"] is not None)
    d = {"alan": BOS_DURUM[rol][0], "birim": "sipariş", "toplam": toplam, "dolu": len(dolu_s),
         "oran_pct": _pct(len(dolu_s), toplam), "tutar_oran_pct": _pct(tl_dolu, tl_toplam) if tl_toplam > 0 else None}
    if rol == "onayci":
        d.update({"ayristirilamadi": v.zincir_sayac["ayristirilamadi"], "negatif_sure": v.zincir_sayac["negatif"],
                  "onceki_onaysiz": v.zincir_sayac["onceki_onaysiz"],
                  "siparis_tarihsiz": v.zincir_sayac["siparis_tarihsiz"], "bekleyen_kademe": v.zincir_sayac["bekleyen"],
                  "aykiri": v.zincir_sayac["aykiri"]})
    if rol == "satinalmaci":
        d["eski_alandan"] = sum(1 for s in v.siparis.values() if s["buyer_eski"])
    return d


def _tanimlar(v: Veri, rol: str, kisiler) -> List[Dict[str, Any]]:
    out = []
    for t in KPI_TANIMLARI[rol]:
        if t["anahtar"] in HESAPLANMAYAN.get(rol, ()):
            out.append({**t, "durum": "hesaplanmiyor"})
            continue
        hesap = any(k["kpi"][t["anahtar"]] is not None for k in kisiler)
        tanim = t["tanim"]
        if rol == "satinalmaci" and t["anahtar"] == "teklif_kapsam_pct":
            tanim = _teklif_evrak_dayanagi(v, tanim)
        out.append({**t, "tanim": tanim, "durum": "hesaplandi" if hesap else "veri_yok"})
    return out


def _teklif_evrak_dayanagi(v: Veri, tanim: str) -> str:
    """45-E2 B2: Teklif kapsamı dayanağına evrak kuralı + paydadan çıkan kapsam dışı sipariş sayısı/tutarı."""
    from app.services.analytics import tasarruf as T
    evrak, disi = v.teklif_evrak()
    if not evrak:
        return tanim
    ds = [s for s in v.siparis.values() if s["id"] in disi and s["buyer"] is not None]
    tl = f"{sum(s['tutar_tl'] for s in ds if s['tutar_tl'] is not None):,.2f}"
    tl = tl.replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{tanim}; {T.teklif_evrak_kurali(evrak)} — kapsam dışı evrak tipi: {len(ds)} sipariş, {tl} TL paydaya girmez"


def ozet(conn, rol: str, year: Optional[int], company_id: Optional[int], kisi_izni: bool) -> Dict[str, Any]:
    v = Veri(conn, year, company_id)
    aylar = _ay_listesi(_ref(v, rol))
    kisiler = [_kisi_ozeti(v, rol, a, aylar) for a in v.kisiler[rol]]
    med, cizgi, yeterli = _medyanlar(v, rol, kisiler)
    ekip_portfoy: Dict[str, float] = defaultdict(float)
    for k in kisiler:
        for g, x in k["_portfoy"].items():
            ekip_portfoy[g] += x
    for k in kisiler:
        k["medyan_konum"] = {a: (None if k["az_veri"] else _konum(k["kpi"][a], med[a])) for a in med}
        fark = _tvd(k.pop("_portfoy"), ekip_portfoy)
        k["portfoy_fark_pct"] = fark
        k["portfoy_farki"] = fark is not None and fark >= v.ayar["portfoy_fark_pct"]
    kisiler.sort(key=lambda k: (-k["hacim_adet"], -(k["hacim_tutar_tl"] or 0), k["ad"]))
    kapsam = _kapsam(v, rol)
    veri_var = bool(kisiler)
    bos = None
    if not veri_var:
        alan, metin = BOS_DURUM[rol]
        if rol == "talepci" and v.talep_kilit:
            metin = v.talep_kilit["neden"]
        elif kapsam["toplam"] == 0:
            metin = "Bu dönemde kayıt yok"
        bos = {"gerekli_alan": alan, "neden": metin}
    oran = kapsam["oran_pct"]
    uyari = None
    if veri_var and oran is not None and oran < KAPSAM_ESIK_PCT:
        uyari = (f"Kayıtların %{M.tr_sayi(100 - oran, 1)}'inde {kapsam['alan'].lower()} boş; göstergeler dolu "
                 f"kayıtlardan hesaplandı")
    sayac = {a: {"yazimlar": dict(p["yazimlar"]), "kayit": len(p["kayitlar"])} for a, p in v.kisiler[rol].items()}
    olasi = sum(1 for o in oneriler(sayac) if not o["otomatik"])
    if rol == "onayci":     # aynı siparişi birden çok kişi onaylar: ekip tutarı siparişi BİR kez sayar
        ekip_tl_deger = _tutar([v.siparis[i] for i in {k["id"] for p in v.kisiler[rol].values() for k in p["kayitlar"]}])
    else:
        ekip_tl = [k["hacim_tutar_tl"] for k in kisiler if k["hacim_tutar_tl"] is not None]
        ekip_tl_deger = round(sum(ekip_tl), 2) if ekip_tl else None
    for k in kisiler:
        k.pop("anahtar")
    return {
        "rol": rol, "rol_etiket": ROL_ETIKET[rol], "veri_var": veri_var, "bos_durum": bos,
        "kapsam": kapsam, "kapsam_uyari": uyari, "kapsam_esik_pct": KAPSAM_ESIK_PCT,
        # RF (pano yalan söylemez): alan boşken 0 kişi / 0 adet değil null — neden + açan sütun `bos_durum`da
        "ekip": {"kisi_sayisi": len(kisiler) if veri_var else None,
                 "hacim_adet": sum(k["hacim_adet"] for k in kisiler) if veri_var else None,
                 "hacim_tutar_tl": ekip_tl_deger, "medyanlar": med,
                 "medyan_cizgisi": cizgi, "medyan_kisi": yeterli, "hacim_tanimi": HACIM_TANIMI[rol]},
        "kpi_tanimlari": _tanimlar(v, rol, kisiler), "esikler": dict(v.ayar), "olasi_tekrar": olasi,
        "sparkline_aylari": aylar, "kisi_izni": kisi_izni,
        "kisiler": kisiler if kisi_izni else [], "kilit_notu": None if kisi_izni else KILIT_NOTU,
        "goodhart": GOODHART, "varsayilan_siralama": "hacim (azalan)",
        **_suzgec_notu(rol),
    }


TALEP_SUZGEC_NOTU = ("Talep kayıtlarında sipariş alanları yok: alan süzgeci (ürün grubu dahil) ve seçim talepçi "
                     "rolüne uygulanmadı — yalnız yıl ve firma uygulandı")


def _suzgec_notu(rol: str) -> Dict[str, Any]:
    """Talepçi rolü talep dökümünden hesaplanır; `?f=` (alan süzgeci, ürün grubu dahil) ve `?secim=` sipariş/kalem
    alanlarına bağlıdır → talepte UYGULANAMAZ. Sessiz kalmaz: hangi süzgecin uygulanmadığı döner (T31C)."""
    if rol != "talepci":
        return {"suzgec_uygulanmadi": [], "suzgec_notu": None}
    from app.filters import aktif_alanlar, aktif_secim
    uyg = (["f"] if aktif_alanlar() else []) + (["secim"] if aktif_secim() else [])
    return {"suzgec_uygulanmadi": uyg, "suzgec_notu": TALEP_SUZGEC_NOTU if uyg else None}


# ─── Kişi çekmecesi ─────────────────────────────────────────────────────────────────────────────────────────────────

def _is_satiri(rol: str, k) -> Dict[str, Any]:
    if rol == "talepci":
        return {"tur": "talep", "kimlik": k["id"], "no": k["req_no"], "tarih": k["request_date"],
                "firma_id": k["company_id"], "tesis_id": k["tesis_id"], "tesis_durumu": k["tesis_durumu"], "tutar_tl": None, "tedarikci": None, "tedarikci_id": None, "kademe": None, "gun": None,
                "siparise_donustu": bool(k["donustu"])}
    return {"tur": "siparis", "kimlik": k["id"], "no": k["order_no"],
            "tarih": (k["zaman"].strftime("%Y-%m-%d %H:%M") if rol == "onayci" and k.get("zaman") else k["donem_tarihi"]),
            "firma_id": k["company_id"], "tesis_id": k["tesis_id"], "tesis_durumu": k["tesis_durumu"], "tutar_tl": k["tutar_tl"], "tedarikci": k["tedarikci"],
            "tedarikci_id": k.get("tedarikci_id"),   # Tur 35-D: satır → tedarikçi çekmecesi
            "kademe": k.get("kademe"), "gun": k.get("gun"), "siparise_donustu": None}


def _kademe_ozeti(kayitlar) -> List[Dict[str, Any]]:
    g: Dict[int, List[float]] = defaultdict(list)
    adet: Counter = Counter()
    for k in kayitlar:
        adet[k["kademe"]] += 1
        if k["gun"] is not None:
            g[k["kademe"]].append(k["gun"])
    return [{"kademe": kd, "onay": adet[kd], "n": len(g[kd]), "medyan_gun": _medyan(g[kd]),
             "ortalama_gun": _ort(g[kd])} for kd in sorted(adet)]


def _kademe_tesis_kirilimi(conn, kayit, kademeler) -> None:
    """Tur 77: kademe satırına `tesis_kirilimi`. Onay sipariş başlığınındır, kaleme bölünmez: tek tesisli başlık tesisine,
    karışık başlık kendi `Karışık` kovasına, tesissiz başlık atanmamış kovasına düşer (Σ onay = satır, iki kez sayılmaz).
    Kapı kapalıyken alan oluşmaz."""
    sozluk = tesis_svc.etiket_sozlugu(conn)
    if not sozluk:
        return
    kova: Dict[Tuple[int, bool, Optional[int]], List[Dict[str, Any]]] = defaultdict(list)
    for k in kayit:
        karisik = k["tesis_durumu"] == "karisik"
        kova[(k["kademe"], karisik, None if karisik else k["tesis_id"])].append(k)
    satirlar: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    for (kademe, karisik, tid), ys in kova.items():
        olcu = {a: d for a, d in _kademe_ozeti(ys)[0].items() if a != "kademe"}
        satirlar[kademe].append({"tesis_id": None, "tesis": tesis_svc.KARISIK_ETIKET, **olcu} if karisik
                                else tesis_svc.kirilim_satiri(sozluk, tid, olcu))
    for s in kademeler:
        s["tesis_kirilimi"] = tesis_svc.kirilim_sirala(satirlar[s["kademe"]])


def kisi(conn, rol: str, kisi_id: str, year: Optional[int], company_id: Optional[int], sayfa: int,
         sayfa_boyu: int) -> Dict[str, Any]:
    v = Veri(conn, year, company_id)
    anahtar = next((a for a in v.kisiler[rol] if kisi_kimligi(a) == kisi_id), None)
    if anahtar is None:
        # var olmayan ya da yetki dışı kişi: AYNI yanıt (varlık sızmaz)
        return {"kisi_id": kisi_id, "bulundu": False, "rol": rol, "ad": None, "yazimlar": [], "roller": {},
                "ozet": None, "isler": None, "surec": None, "portfoy": None}
    aylar = _ay_listesi(_ref(v, rol))
    tum = [_kisi_ozeti(v, rol, a, aylar) for a in v.kisiler[rol]]
    med, cizgi, _ = _medyanlar(v, rol, tum)
    ben = next(k for k in tum if k["anahtar"] == anahtar)
    ekip_p: Dict[str, float] = defaultdict(float)
    for k in tum:
        for g, x in k["_portfoy"].items():
            ekip_p[g] += x
    esik = v.ayar["portfoy_fark_pct"]
    benzer = [k for k in tum if k is not ben and not k["az_veri"]
              and (_tvd(k["_portfoy"], ben["_portfoy"]) or 0) < esik and k["_portfoy"]]
    ozet_kpi = {}
    for t in KPI_TANIMLARI[rol]:
        a = t["anahtar"]
        ozet_kpi[a] = {"deger": ben["kpi"][a], "n": ben["kpi_n"][a], "ekip_medyan": med[a],
                       "benzer_medyan": _medyan(k["kpi"][a] for k in benzer) if benzer else None,
                       "konum": None if ben["az_veri"] else _konum(ben["kpi"][a], med[a])}
    p = v.kisiler[rol][anahtar]
    ks = sorted(p["kayitlar"], key=lambda k: (str(_is_satiri(rol, k)["tarih"] or ""), k["id"]), reverse=True)
    bas = (sayfa - 1) * sayfa_boyu
    pay_toplam = sum(ben["_portfoy"].values())
    ekip_toplam = sum(ekip_p.values())
    gruplar = [{"grup": g, "deger": round(x, 2), "pay_pct": _pct(x, pay_toplam),
                "ekip_pay_pct": _pct(ekip_p.get(g, 0.0), ekip_toplam)}
               for g, x in sorted(ben["_portfoy"].items(), key=lambda kv: -kv[1])]
    ted: Dict[Any, float] = defaultdict(float)   # anahtar (tedarikçi kimliği, ad) — Tur 35-D: çekmece açılır
    if rol != "talepci":
        for i in {k["id"] for k in ks}:
            s = v.siparis[i]
            if s["tutar_tl"] is not None:
                ted[(s.get("tedarikci_id"), s["tedarikci"] or "(tedarikçisiz)")] += s["tutar_tl"]
    ted_toplam = sum(ted.values())
    fark = _tvd(ben["_portfoy"], ekip_p)
    # Tur 36-D: 12 ay sekmesinin kesikli ekip medyanı — her ay, kapsamdaki (az verili olmayan) kişilerin o ayki adet /
    # tutarının medyanı. Kişi yoksa None (0 uydurulmaz). Kapsam `tum` ile AYNI (dönem + firma yetkisi).
    # Tur 36-D2 (DENETIM B1): ekip eşiği KPI medyanlarıyla aynı kural — yeterli verili kişi `ekip_esik`in altındaysa
    # ekip medyanı YOK (null + neden); ay düzeyinde de değeri olan kişi sayısı eşiğin altındaysa o ay null.
    yeterli = [k for k in tum if not k["az_veri"]]
    esik_e = v.ayar["ekip_esik"]

    esik_alti_ay = []

    def _ay_medyani(degerler):
        d = [x for x in degerler if x is not None]
        if cizgi and 0 < len(d) < esik_e:
            esik_alti_ay.append(1)
        return _medyan(d) if cizgi and len(d) >= esik_e else None

    ekip_trend = [{"ay": a, "adet": _ay_medyani(k["sparkline"][i]["adet"] for k in yeterli),
                   "tutar_tl": None if rol == "talepci" else _ay_medyani(k["sparkline"][i]["tutar_tl"] for k in yeterli)}
                  for i, a in enumerate(aylar)]
    if not cizgi:
        trend_neden = (f"Yeterli verili kişi sayısı ({len(yeterli)}) ekip eşiğinin ({esik_e}) altında — ekip medyanı "
                       "hesaplanmaz")
    elif esik_alti_ay:
        trend_neden = f"Değeri olan kişi sayısı ekip eşiğinin ({esik_e}) altında kalan aylarda ekip medyanı yok"
    else:
        trend_neden = None
    dongu = _dongu_serisi(v, rol, p["kayitlar"], aylar)
    surec: Dict[str, Any]
    if rol == "onayci":
        surec = {"tur": "kademe", "kisi": _kademe_ozeti(ks),
                 "ekip": _kademe_ozeti([k for x in v.kisiler[rol].values() for k in x["kayitlar"]])}
    elif rol == "satinalmaci":
        surec = {"tur": "dongu", "dagilim": None, "veri_yok": "Döngü süresi dağılımı hesaplanmıyor; döngü süresi "
                                                            "göstergesi ve 12 ay serisi talep → sipariş tanımıyla"}
    else:
        surec = {"tur": "istenen_sure", "dagilim": None, "veri_yok": "İstenen teslim tarihi alanı yüklenmeden "
                                                                    "istenen süre / olağan teslim karşılaştırılmaz"}
    return {
        "kisi_id": kisi_id, "bulundu": True, "rol": rol, "ad": ben["ad"], "yazimlar": sorted(p["yazimlar"]),
        "roller": v.roller(anahtar), "az_veri": ben["az_veri"], "n": ben["n"],
        "ozet": {"kpi": ozet_kpi, "trend": ben["sparkline"], "ekip_trend": ekip_trend, "ekip_trend_neden": trend_neden,
                 "sparkline_aylari": aylar,
                 "dongu_trend": dongu, "dongu_n": sum(x["n"] for x in dongu), "dongu_tanim": _dongu_tanimi(rol),
                 "dongu_neden": DONGU_SERI_NEDENI.get(rol),
                 "medyan_cizgisi": cizgi,
                 "hacim_adet": ben["hacim_adet"], "hacim_tutar_tl": ben["hacim_tutar_tl"]},
        "isler": {"satirlar": tesis_svc.satir_etiketle(conn, [_is_satiri(rol, k) for k in ks[bas:bas + sayfa_boyu]]), "toplam": len(ks),
                  "sayfa": sayfa, "sayfa_boyu": sayfa_boyu},
        "surec": surec,
        "portfoy": {"birim": "talep kalemi" if rol == "talepci" else "TL", "gruplar": gruplar,
                    "tedarikciler": [{"tedarikci": t[1], "tedarikci_id": t[0], "tutar_tl": round(x, 2),
                                      "pay_pct": _pct(x, ted_toplam)}
                                     for t, x in sorted(ted.items(), key=lambda kv: -kv[1])],
                    # Tur 36-D: ilk 10 sessiz kesme kalktı — liste tam, toplam ayrıca (Toplamlı liste başlığı)
                    "tedarikci_toplam": len(ted),
                    "fark_pct": fark, "esik_pct": esik, "portfoy_farki": fark is not None and fark >= esik,
                    "benzer_kisi_sayisi": len(benzer),
                    "tanim": ("ürün grubu dağılımında kişi ile ekip arasındaki toplam fark: ½ × Σ |kişi payı − ekip "
                              "payı|; eşiği aşınca döngü süresi ve tasarruf doğrudan kıyaslanamaz. Benzer portföy: "
                              "farkı eşiğin altında kalan, yeterli veri olan kişiler")},
    }


# ─── Onay zinciri özeti ─────────────────────────────────────────────────────────────────────────────────────────────

def onay_zinciri(conn, year: Optional[int], company_id: Optional[int]) -> Dict[str, Any]:
    v = Veri(conn, year, company_id)
    kayit = [k for p in v.kisiler["onayci"].values() for k in p["kayitlar"]]
    kademeler = _kademe_ozeti(kayit)
    _kademe_tesis_kirilimi(conn, kayit, kademeler)
    sureli = [k for k in kademeler if k["ortalama_gun"] is not None]
    en_uzun = max(sureli, key=lambda k: (k["ortalama_gun"], -k["kademe"]))["kademe"] if sureli else None
    uzunluk = Counter(len({a["kademe"] for a in z["adimlar"]}) for z in v.zincir.values())
    uctan = []
    for i, z in v.zincir.items():
        s = z["sureler"]
        if s and all(x["gun"] is not None for x in s) and all(a["onaylandi"] for a in z["adimlar"]):
            uctan.append(sum(x["gun"] for x in s))
    yavas_gun = v.ayar["yavas_gun"]
    ref = M.ref_date_firma(conn, company_id)
    acik_tl, acik_n = 0.0, 0
    if ref:
        rd = date.fromisoformat(ref)
        for i, z in v.zincir.items():
            bek = [a for a in z["adimlar"] if not a["onaylandi"]]
            if not bek:
                continue
            onc = [a["zaman"] for a in z["adimlar"] if a["onaylandi"] and a["kademe"] < bek[0]["kademe"]]
            bas = max(onc).date() if onc else (date.fromisoformat(v.siparis[i]["order_date"][:10])
                                               if v.siparis[i]["order_date"] else None)
            if bas is not None and (rd - bas).days > yavas_gun:
                acik_n += 1
                acik_tl += v.siparis[i]["tutar_tl"] or 0.0
    # RF (pano yalan söylemez): onay bilgisi alanı boş / çözümlenemiyorsa sayaçlar "0 bekleyen" diye okunmasın —
    # veri yok + açan sütun (Ekip özetinin boş durumuyla aynı metin; hazır rapor sayıları bununla null olur)
    veri_var = bool(v.zincir)
    bos = None
    if not veri_var:
        alan, metin = BOS_DURUM["onayci"]
        bos = {"gerekli_alan": alan, "neden": "Bu dönemde kayıt yok" if not v.siparis else metin}
    return {
        "veri_var": veri_var, "bos_durum": bos,
        "kademeler": kademeler, "en_uzun_kademe": en_uzun,
        "uzunluk_dagilimi": [{"kademe_sayisi": n, "siparis": uzunluk[n]} for n in sorted(uzunluk)],
        "uctan_uca_medyan_gun": _medyan(uctan), "uctan_uca_n": len(uctan),
        "zincirli_siparis": len(v.zincir), "ayristirilamadi": v.zincir_sayac["ayristirilamadi"],
        "negatif_sure": v.zincir_sayac["negatif"], "onceki_onaysiz": v.zincir_sayac["onceki_onaysiz"],
        "siparis_tarihsiz": v.zincir_sayac["siparis_tarihsiz"], "bekleyen_kademe": v.zincir_sayac["bekleyen"],
        "aykiri": v.zincir_sayac["aykiri"],
        "uzun_bekleyen_acik": {"siparis": acik_n, "tutar_tl": round(acik_tl, 2) if ref else None,
                               "gun_esik": yavas_gun, "tutar_esik_mn_tl": v.ayar["yavas_tutar_mn_tl"],
                               "istisna": bool(ref) and acik_tl > v.ayar["yavas_tutar_mn_tl"] * 1_000_000, "veri_tarihi": ref},
        "tanim": ("kademe süresi: bu kademenin onay zamanı − önceki kademenin onay zamanı; 1. kademede − sipariş "
                  "tarihi (yoksa onay tarihi). Yer tutucu adım (boş ad, 01.01.2100 / 1990 öncesi tarih) onay "
                  "sayılmaz; negatif süre ve önceki kademesi onaysız adım süreye girmez (ayrı sayılır). En uzun "
                  "kademe: ortalama süresi en büyük kademe. Açık uzun bekleme: onaylanmamış kademesi olan ve son "
                  "onaydan (yoksa sipariş tarihinden) veri tarihine kadar uzun bekleme sınırını aşan siparişler. "
                  "Aykırı: bugünden 1 yıl sonrasına tarihli onay sayılmaz; 730 günü aşan kademe süresi süreye girmez "
                  "(ikisi de 'aykırı' sayılır)"),
    }


# ─── Kişi eşleme ekranı ─────────────────────────────────────────────────────────────────────────────────────────────

def esleme_ekrani(conn) -> Dict[str, Any]:
    v = Veri(conn, None, None)
    sayac: Dict[str, Dict[str, Any]] = {}
    roller: Dict[str, Dict[str, int]] = defaultdict(dict)
    ham_cozucu = Cozucu({"kodlar": v.cozucu.kodlar})          # öneri: birleştirme ÖNCESİ anahtarlar üzerinde
    for rol in ROLLER:
        for p in v.kisiler[rol].values():
            roller[p["anahtar"]][rol] = len(p["kayitlar"])
            for ham, n in p["yazimlar"].items():
                c = ham_cozucu.coz(ham)
                if c is None:
                    continue
                s = sayac.setdefault(c[0], {"yazimlar": Counter(), "kayit": 0})
                s["yazimlar"][ham] += n
                s["kayit"] += n
    def _zaten_birlesik(o):            # etkin bir grup bu anahtarların hepsini aynı kişiye bağlamış
        return len({v.cozucu.bag.get(a, a) for a in o["anahtarlar"]}) == 1
    oner = [o for o in oneriler({a: {"yazimlar": dict(s["yazimlar"]), "kayit": s["kayit"]} for a, s in sayac.items()})
            if o["otomatik"] or not _zaten_birlesik(o)]
    kisiler = []
    for a, r in roller.items():
        p = next(v.kisiler[x][a] for x in ROLLER if a in v.kisiler[x])
        kisiler.append({"kisi_id": kisi_kimligi(a), "ad": Veri.gorunen_ad(p), "roller": r,
                        "kayit": sum(r.values()), "iki_rolde": len(r) > 1})
    kisiler.sort(key=lambda k: (-k["kayit"], k["ad"]))
    es = esleme_oku(conn)
    gruplar = []
    for g in es["gruplar"]:
        etk = sum(sayac.get(a, {}).get("kayit", 0) for a in g.get("anahtarlar", []))
        gruplar.append({**g, "etkilenen_kayit": etk})
    return {"oneriler": oner, "olasi_tekrar": sum(1 for o in oner if not o["otomatik"]), "gruplar": gruplar,
            "kodlar": es["kodlar"], "kisiler": kisiler,
            "tanim": "eşleme kaydı değiştirmez, yalnız hesapta kişi kimliğini bağlar; her birleştirme geri alınabilir"}


def etkilenen_kayit(conn, yazimlar) -> int:
    """Birleştirmenin etkileyeceği kayıt sayısı (tüm roller, tüm firmalar — yönetici ucu)."""
    v = Veri(conn, None, None)
    ham = Cozucu({"kodlar": v.cozucu.kodlar})
    hedef = {ham.coz(y)[0] for y in yazimlar if ham.coz(y)}
    n = 0
    for rol in ROLLER:
        for p in v.kisiler[rol].values():
            for y, c in p["yazimlar"].items():
                r = ham.coz(y)
                if r and r[0] in hedef:
                    n += c
    return n
