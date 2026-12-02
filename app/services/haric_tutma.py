"""Rapordan satır çıkarma (Tur 63-F, Mesaj 41) — hariç tutma çekirdeği. Arayüz YOK (tasarım dönüşü bekleniyor).

İKİ DÜZEY (Sahip S1=C):
  (a) Yalnız bu rapor — kayıtlı raporun tanımında (`tanim.haric`): paylaşım / zamanlama / gelen kutusunda tanımla gider.
  (b) Kalıcı kural — `hesap_haric_kurallari` (database.goc_t63f_haric_tutma): ürün ya da kalem tüm rapor ve fiyat /
      tasarruf analizlerinde hesaba girmeden önce süzülür. Yalnız yönetici kurar ve geri alır; geri alınan silinmez.
DÜZEY SATIRI İZLER (S2=C): ürün satırı → ürünün bu rapordaki tüm kalemleri · kalem satırı → o sipariş satırı ·
  tedarikçi satırı → tedarikçinin bu rapordaki kalemleri (yalnız tek rapor) · sipariş satırı → siparişin kalemleri
  (yalnız tek rapor; "gruplu satır = altındaki tüm kalemler").
NOT GİZLİ (S3=A): not gizlenince rapor çıkarılmış KALIR; rozet ("N satır çıkarıldı") ve çıkarma sonrası kayıt sayısı
  HERKESE her zaman döner — yalnız ayrıntı tablosu ve önce → sonra şeridi okuyandan saklanır.

PANO YALAN SÖYLEMEZ: veri SİLİNMEZ, DÜZENLENMEZ (Veri düzeltme ayrı iştir); süzme SQL koşuludur. Tüm satırlar çıkarsa
"veri yok" (0 değil). Her toplam çıkarma SONRASI kaç kayıttan hesaplandığını söyler.
GÜVENLİK: SQL metnine yalnız bu dosyadaki sabit ifadeler girer (düzey → sütun sözlüğü); kimlikler `json_each(?)`
parametresidir. Kalıcı kural koşulu kuralı okuyan bağlantıdan bağımsız sabit metindir.
"""
import json
import uuid
from datetime import datetime
from typing import Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException

TABLO = "main.hesap_haric_kurallari"
NEDENLER: Dict[str, str] = {"yillik_anlasma": "Yıllık anlaşma", "depozitolu_iade": "Depozitolu iade",
                            "ek_maliyet": "Ek maliyet (nakliye/gümrük)", "diger": "Diğer"}
RAPOR_DUZEYLERI = ("urun", "kalem", "tedarikci", "siparis")
KURAL_DUZEYLERI = ("urun", "kalem")
DUZEY_ADI = {"urun": "ürün", "kalem": "kalem", "tedarikci": "tedarikçinin satırları", "siparis": "sipariş"}
# Rapor tabanı → satırın düzeyi (S2=C). Firma / teklif / talep tabanında satır çıkarılmaz (firma satırı süzgeçtir;
# teklif ve talep sipariş kalemi değildir).
TABAN_DUZEYI = {"urun": "urun", "kalem": "kalem", "tedarikci": "tedarikci", "siparis": "siparis"}
KAPSAM_RAPOR, KAPSAM_KURAL = "Yalnız bu rapor", "Kalıcı kural"
ETKI_ALANI = "fiyat_tasarruf"           # ileride 'harcama_dahil' (Mesaj 41 BİTTİ açık soru 2)
ETKI_ALANLARI = ("fiyat_tasarruf",)
ETKI_ALANI_METNI = ("Fiyat ve tasarruf hesapları — fiyat / tasarruf / pahalı alım / teklif kapsamı hesaplayan rapor ve "
                    "analizlerde satır tamamen çıkar (tutar dahil); Özet ve Siparişler harcaması DEĞİŞMEZ")
ACIKLAMA_EN_AZ, ACIKLAMA_EN_COK = 10, 160
HARIC_EN_COK = 200           # bir raporda en çok çıkarma (Mesaj 41 ölçek: 40)
TOPLU_EN_COK = 200           # tek istekte en çok hedef (SelectionBar "Rapordan çıkar (N)")
AD_EN_COK = 300
KURAL_METNI = ("çıkarılan satırlar hesaba girmeden önce süzülür; tutar, miktar, ağırlık, kalem, sipariş ve oranlar "
               "kalan kalemlerden yeniden hesaplanır · veri silinmez, düzenlenmez · tüm satırlar çıkarsa veri yok "
               "(0 değil)")
AGIRLIK_KURALI = ("ağırlık: ağırlık sütunu yok — ölçü birimi (eşleme sonrası) KG olan kalemlerin miktarı; başka birimli "
                  "kalem ağırlığa girmez, kg kalemi yoksa veri yok")
AGIRLIK_BIRIMI = "KG"
SIPARIS_NOTU = "siparişin {kalan} kalemi raporda kaldı — sipariş sayısı düşmez"
ETKISIZ_METNI = "Rapor süzgecinde olmadığı için etkisi yok"
TUMU_CIKTI = "Tüm satırlar rapordan çıkarıldı — veri yok (0 değil). Geri al ile satırlar geri gelir."
NOT_GIZLI_IPUCU = "Ayrıntıyı rapor sahibi gizledi · toplamlar {kalem} kalemden"
_DUZEY_SQL = {"kalem": "oi.id", "urun": "oi.product_id", "tedarikci": "po.supplier_id", "siparis": "po.id"}


def _hata(kod: int, mesaj: str):
    raise HTTPException(kod, mesaj)


# ─── Doğrulama (sunucu tek kaynak) ──────────────────────────────────────────────────────────────────────────────────

def aciklama_dogrula(v) -> str:
    if not isinstance(v, str):
        _hata(400, "Açıklama metin olmalı")
    v = " ".join(v.split())
    if not ACIKLAMA_EN_AZ <= len(v) <= ACIKLAMA_EN_COK:
        _hata(400, f"Açıklama {ACIKLAMA_EN_AZ}–{ACIKLAMA_EN_COK} karakter olmalı")
    return v


def neden_dogrula(v) -> str:
    if not isinstance(v, str) or v not in NEDENLER:
        _hata(400, "Neden: " + " · ".join(NEDENLER.values()))
    return v


def _int(v, ad: str) -> int:
    if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 2 ** 63 - 1:
        _hata(400, f"{ad} pozitif tamsayı olmalı")
    return v


def hedefler_dogrula(v) -> List[int]:
    if not isinstance(v, list) or not 1 <= len(v) <= TOPLU_EN_COK:
        _hata(400, f"hedefler 1–{TOPLU_EN_COK} kimlikli liste olmalı")
    out = [_int(x, "hedef") for x in v]
    return list(dict.fromkeys(out))


def _metin(v, ad: str, en_cok: int) -> str:
    if not isinstance(v, str) or len(v) > en_cok:
        _hata(400, f"haric.{ad} en çok {en_cok} karakterli metin olmalı")
    return v


def tanim_haric_dogrula(h) -> Optional[Dict]:
    """Saklanan `tanim.haric` → normal biçim (rapor_motoru.dogrula çağırır). Yok/null → None. Bozuk → 400."""
    if h is None:
        return None
    if not isinstance(h, dict) or set(h) - {"satirlar", "not_gizli", "not_gizleyen", "not_zaman"}:
        _hata(400, "haric: yalnız satirlar, not_gizli, not_gizleyen, not_zaman")
    sat = h.get("satirlar", [])
    if not isinstance(sat, list) or len(sat) > HARIC_EN_COK:
        _hata(400, f"haric.satirlar en çok {HARIC_EN_COK} ögeli liste olmalı")
    out = []
    anahtarlar = {"id", "duzey", "hedef", "ad", "neden", "aciklama", "kim", "kim_id", "zaman"}
    for s in sat:
        if not isinstance(s, dict) or set(s) - anahtarlar or not {"id", "duzey", "hedef", "neden", "aciklama"} <= set(s):
            _hata(400, "haric.satirlar ögesi geçersiz")
        if s["duzey"] not in RAPOR_DUZEYLERI:
            _hata(400, "haric.duzey geçersiz")
        out.append({"id": _metin(s["id"], "id", 32), "duzey": s["duzey"], "hedef": _int(s["hedef"], "haric.hedef"),
                    "ad": _metin(s.get("ad") or "", "ad", AD_EN_COK), "neden": neden_dogrula(s["neden"]),
                    "aciklama": aciklama_dogrula(s["aciklama"]), "kim": _metin(s.get("kim") or "", "kim", 200),
                    "kim_id": None if s.get("kim_id") is None else _int(s["kim_id"], "haric.kim_id"),
                    "zaman": _metin(s.get("zaman") or "", "zaman", 19)})
    gizli = h.get("not_gizli", False)
    if not isinstance(gizli, bool):
        _hata(400, "haric.not_gizli true/false olmalı")
    n = {"satirlar": out, "not_gizli": gizli}
    if h.get("not_gizleyen") is not None:
        n["not_gizleyen"] = _metin(h["not_gizleyen"], "not_gizleyen", 200)
    if h.get("not_zaman") is not None:
        n["not_zaman"] = _metin(h["not_zaman"], "not_zaman", 19)
    return n


def simdi() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def yeni_kimlik() -> str:
    return uuid.uuid4().hex[:12]


# ─── Kalıcı kurallar ───────────────────────────────────────────────────────────────────────────────────────────────

def tablo_var(conn) -> bool:
    return conn.execute("SELECT 1 FROM main.sqlite_master WHERE type='table' AND name='hesap_haric_kurallari'"
                        ).fetchone() is not None


def etkin_kurallar(conn, tum: bool = False) -> List[Dict]:
    """OKUYUCUNUN firma kapsamındaki etkin kurallar (eski DB'de tablo yoksa boş — göç açılışta kurar).
    F3 (DOGRULAMA-63F B1/B2, KAPI kararı): kural bilgisi (ürün adı, sipariş no, açıklama, adet, "kayıt bulunamadı")
    yalnız okuyucunun izinli firmalarındaki kurallardan üretilir — başka firmanın kuralı okuyucu için YOKTUR (ne listelenir
    ne "bulunamadı" sayılır). Hesap değişmez: kapsam dışı kuralın SQL koşulu zaten görünmeyen kalemle eşleşirdi.
    Tur 77: tesis kısıtlı okuyucuda kural ayrıca görünür kaleme bağlıdır (`_tesis_kapsaminda`).
    `tum=True` yalnız kapsamsız iç işler için (yönetici listesi kendi sorgusunu kullanır)."""
    if not tablo_var(conn):
        return []
    rows = [dict(r) for r in conn.execute(
        f"SELECT id, firma_id, duzey, hedef_id, hedef_ad, hedef_kod, neden, aciklama, etki_alani, olusturan, olusturma "
        f"FROM {TABLO} WHERE durum = 'etkin' ORDER BY id")]
    if tum:
        return rows
    return _okuyucu_kapsaminda(conn, rows)


def _okuyucu_kapsaminda(conn, rows: List[Dict]) -> List[Dict]:
    """Etkin kapsamdaki okuyucunun görebileceği kurallar (firma + tesis). Kural satırında firma_id, duzey, hedef_id yeter."""
    from app.database import aktif_izinli, aktif_tesis
    izinli, tesis = aktif_izinli(), aktif_tesis()
    if izinli is not None:
        rows = [k for k in rows if _kapsamda(conn, k, izinli)]
    return rows if tesis is None else _tesis_kapsaminda(conn, rows, tesis)


def _kapsamda(conn, k: Dict, izinli) -> bool:
    """Kural okuyucunun firma kapsamında mı: firmalı kural → firması izinli · tüm firmalar ürün kuralı → evet · firmasız
    kalem kuralı (eski kayıt) → kalemin ANA tablodaki firması izinli (kalem yoksa firması bilinemez → hayır)."""
    if k["firma_id"] is not None:
        return k["firma_id"] in izinli
    if k["duzey"] != "kalem":
        return True
    r = conn.execute("SELECT po.company_id FROM main.order_items oi JOIN main.purchase_orders po ON po.id = oi.order_id "
                     "WHERE oi.id = ?", (k["hedef_id"],)).fetchone()
    return r is not None and r[0] in izinli


def _tesis_kapsaminda(conn, kurallar: List[Dict], tesis) -> List[Dict]:
    """Tesis kısıtlı okuyucuda kural, hedefi okuyucunun GÖRÜNÜR kaleminde geçiyorsa vardır (fail-closed). `hedef_ad`,
    `hedef_kod`, `aciklama` başka tesisin ürün ve kalem bilgisidir: ad tek başına sızıntı sayılır.
    Kalem kuralı: o kalem görünürse. Ürün kuralı (firmalı): ürün o firmanın görünür kaleminde ya da teklifinde geçiyorsa.
    Tüm firmalar ürün kuralı: ürün herhangi bir görünür kalem ya da teklifte geçiyorsa; ürün başka tesiste de olabilir,
    okuyucunun görmediği yerde geçmesi kuralı görünür yapmaz. Teklif şart: ürün kuralı teklif kapsamı hesabını da süzer.
    Hedefi bulunamayan kural (görünür satır yok) da gizli: "N kural bulunamadı" sayısı başka tesisi ele vermez.
    Hesap değişmez: gizlenen kuralın görünür satırı olmadığından koşulu zaten hiçbir satırla eşleşmezdi."""
    if not kurallar:
        return kurallar
    from app.database import _tesis_satir_yuklemi, tesis_kalem_yuklemi
    kalem_prm: List = [json.dumps([k["hedef_id"] for k in kurallar if k["duzey"] == "kalem"])]
    kalem_kosul = tesis_kalem_yuklemi(tesis, "oi", kalem_prm)
    kalemler = {r[0] for r in conn.execute(
        f"SELECT oi.id FROM main.order_items oi WHERE oi.id IN (SELECT value FROM json_each(?)) AND ({kalem_kosul})",
        kalem_prm)}
    urun_prm: List = [json.dumps([k["hedef_id"] for k in kurallar if k["duzey"] == "urun"])]
    urun_kosul = tesis_kalem_yuklemi(tesis, "oi", urun_prm)
    urunler: Dict[int, set] = {}
    for r in conn.execute(
            f"SELECT DISTINCT oi.product_id, po.company_id FROM main.order_items oi "
            f"JOIN main.purchase_orders po ON po.id = oi.order_id "
            f"WHERE oi.product_id IN (SELECT value FROM json_each(?)) AND ({urun_kosul})", urun_prm):
        urunler.setdefault(r[0], set()).add(r[1])
    for r in conn.execute(f"SELECT DISTINCT q.product_id, q.company_id FROM main.quotes q WHERE q.product_id IN "
                          f"(SELECT value FROM json_each(?)) AND ({_tesis_satir_yuklemi(tesis, 'q')})", urun_prm[:1]):
        urunler.setdefault(r[0], set()).add(r[1])

    def gorunur(k: Dict) -> bool:
        if k["duzey"] == "kalem":
            return k["hedef_id"] in kalemler
        firmalar = urunler.get(k["hedef_id"], ())
        return bool(firmalar) if k["firma_id"] is None else k["firma_id"] in firmalar

    return [k for k in kurallar if gorunur(k)]


# ─── SQL koşulları ─────────────────────────────────────────────────────────────────────────────────────────────────
# Koşul = (sql, params): kalem satırı (`oi`, `po` takma adlı) eşleşirse 1, yoksa 0 — ASLA NULL (COALESCE): NOT (...)
# boş ürünlü / tedarikçisiz kalemi yanlışlıkla düşürmez.

def _kosul(duzey: str, ids: Iterable[int], firma: Optional[int] = None) -> Tuple[str, List]:
    s = f"COALESCE({_DUZEY_SQL[duzey]} IN (SELECT value FROM json_each(?)), 0)"
    p: List = [json.dumps(sorted(set(ids)))]
    if firma is not None:
        s, p = f"({s} AND po.company_id = ?)", p + [firma]
    return s, p


def rapor_kosullari(satirlar: List[Dict]) -> List[Tuple[str, List]]:
    grup: Dict[str, List[int]] = {}
    for s in satirlar:
        grup.setdefault(s["duzey"], []).append(s["hedef"])
    return [_kosul(d, ids) for d, ids in sorted(grup.items())]


def kural_kosullari(kurallar: List[Dict]) -> List[Tuple[str, List]]:
    grup: Dict[Tuple[str, Optional[int]], List[int]] = {}
    for k in kurallar:
        grup.setdefault((k["duzey"], k["firma_id"]), []).append(k["hedef_id"])
    return [_kosul(d, ids, f) for (d, f), ids in sorted(grup.items(), key=lambda x: (x[0][0], x[0][1] or 0))]


def disla_sql(kosullar: List[Tuple[str, List]]) -> Tuple[str, List]:
    """`AND NOT (k1 OR k2 …)` — kalem süzgecine EK (koşul yoksa boş, sorgu metni birebir eski)."""
    if not kosullar:
        return "", []
    return (" AND NOT (" + " OR ".join(k for k, _ in kosullar) + ")", [p for _, ps in kosullar for p in ps])


def kural_disla_sql(conn, oi_takma: str = "oi") -> Tuple[str, List]:
    """Analizlerin (fiyat / tasarruf) kalem sorgusuna eklenecek kalıcı kural süzgeci. `oi`/`po` takma adı şart."""
    assert oi_takma == "oi"
    return disla_sql(kural_kosullari(etkin_kurallar(conn)))


def kural_eslesir(k: Dict, kalem: Dict) -> bool:
    """Python eşi (içgörü kalem listesi): kalem sözlüğü id, product_id, company_id taşır."""
    if k["firma_id"] is not None and kalem.get("company_id") != k["firma_id"]:
        return False
    return kalem.get("id" if k["duzey"] == "kalem" else "product_id") == k["hedef_id"]


def kalemleri_suz(kurallar: List[Dict], kalemler: List[Dict]) -> Tuple[List[Dict], Dict[int, int]]:
    """(kalan kalemler, {kural_id: çıkardığı kalem sayısı}) — analiz kalem listesi için (veri değişmez, kopya liste)."""
    if not kurallar:
        return kalemler, {}
    sayac: Dict[int, int] = {}
    kalan = []
    for x in kalemler:
        vuran = next((k for k in kurallar if kural_eslesir(k, x)), None)
        if vuran is None:
            kalan.append(x)
        else:
            sayac[vuran["id"]] = sayac.get(vuran["id"], 0) + 1
    return kalan, sayac


def kural_ozeti(k: Dict) -> Dict:
    """Kuralın analiz/çekmece kapsam satırındaki hali (ScopeBanner popover'ı)."""
    return {"id": k["id"], "ne": k.get("hedef_ad"), "kod": k.get("hedef_kod"), "duzey": k["duzey"],
            "duzey_adi": DUZEY_ADI[k["duzey"]], "neden": k["neden"], "neden_adi": NEDENLER[k["neden"]],
            "aciklama": k["aciklama"], "kim": k.get("olusturan"), "ne_zaman": k.get("olusturma"),
            "firma_id": k.get("firma_id"), "kapsam": KAPSAM_KURAL, "etki_alani": k.get("etki_alani") or ETKI_ALANI}


def kapsam_bilgisi(kurallar: List[Dict], sayac: Dict[int, int], kalem_kalan: int, conn=None) -> Dict:
    """Fiyat analizi / tasarruf yanıtındaki kalıcı kural kapsam bloğu. Yalnız kapsamda kalem çıkaran kurallar listelenir
    (kural var ama bu süzgeçte etkisi yoksa satır yok — gürültü değil). F3 (Ş1): ne etkili kural ne kayıt uyarısı varsa
    None → çağıran `basis.kalici_kural` alanını HİÇ yazmaz (sözleşme: kural yoksa alan yok)."""
    vuran = [k for k in kurallar if sayac.get(k["id"])]
    uyari = kayitsiz_uyarisi(conn, kurallar) if conn is not None else None
    if not vuran and not uyari:
        return None
    urun = sum(1 for k in vuran if k["duzey"] == "urun")
    kalem = sum(1 for k in vuran if k["duzey"] == "kalem")
    parca = ([f"{urun} ürün"] if urun else []) + ([f"{kalem} kalem"] if kalem else [])
    return {"kural_sayisi": len(vuran), "urun": urun, "kalem": kalem,
            "cikarilan_kalem": sum(sayac.get(k["id"], 0) for k in vuran), "kalan_kalem": kalem_kalan,
            "metin": (" · ".join(parca) + " kural gereği hariç") if vuran else None,
            "kaynak_metni": f"{kalem_kalan} kalemden",
            "kurallar": [dict(kural_ozeti(k), cikarilan_kalem=sayac.get(k["id"], 0)) for k in vuran],
            "kural": KURAL_METNI,
            "uyari": uyari}


# ─── Etki (önce → sonra) ───────────────────────────────────────────────────────────────────────────────────────────

def _iptal_disi():
    from app.services.analytics.metrikler import IPTAL_DISI
    return IPTAL_DISI


def ozet_sorgusu(conn, flt: str, fprm: List) -> Dict:
    """Kapsamın (rapor süzgeci `flt`, `oi`/`po` takma adlı) çıkarma metrikleri: kalem, sipariş, TL tutar (kur çevrimli,
    kur yok sayılır), miktar (birim başına; farklı birim toplanmaz), ağırlık (KG kalemleri). Hepsi iptal dışı."""
    from app.routers.analytics import _BD_FROM, _SPEND
    from app.services.analytics.metrikler import birim_sql, rate_missing_sql
    ic = _iptal_disi()
    r = conn.execute(f"""SELECT COUNT(CASE WHEN {ic} THEN oi.id END) AS kalem,
                                COUNT(DISTINCT CASE WHEN {ic} THEN po.id END) AS siparis,
                                SUM({_SPEND}) AS tutar, COUNT(CASE WHEN {ic} AND {_SPEND} IS NOT NULL THEN 1 END) AS tutar_n,
                                COUNT(CASE WHEN {ic} AND {rate_missing_sql()} THEN 1 END) AS kur_yok
                         {_BD_FROM.format(flt=flt)}""", fprm).fetchone()
    birimler = [dict(x) for x in conn.execute(f"""
        SELECT {birim_sql()} AS birim, SUM(CASE WHEN oi.quantity > 0 THEN oi.quantity END) AS deger,
               COUNT(CASE WHEN oi.quantity > 0 THEN 1 END) AS n, COUNT(*) AS kalem
        {_BD_FROM.format(flt=flt + f' AND {ic}')} GROUP BY 1 ORDER BY 1""", fprm)]
    miktar = [{"birim": b["birim"] or None, "deger": b["deger"], "n": b["n"], "kalem": b["kalem"]} for b in birimler]
    kg = next((b for b in birimler if b["birim"] == AGIRLIK_BIRIMI), None)
    return {"kalem": r["kalem"], "siparis": r["siparis"],
            "tutar": r["tutar"] if r["tutar_n"] else None, "tutar_n": r["tutar_n"], "kur_yok": r["kur_yok"],
            "miktar": miktar,
            "agirlik_kg": kg["deger"] if kg and kg["n"] else None, "agirlik_n": kg["n"] if kg else 0}


def satir_etkileri(conn, flt: str, fprm: List, kosullar: List[Tuple[str, List]]) -> List[Dict]:
    """Her çıkarmanın TEK BAŞINA etkisi (çıkarma ÖNCESİ kapsamda): kalem, sipariş (yalnız bütün kalemleri çıkan sipariş
    düşer — fixture: Filtre kağıdı 1 kalem / 0 sipariş), tutar, miktar, ağırlık. Örtüşen çıkarmalar ayrı ayrı sayılır
    (toplam etki önce − sonra'dır; satır etkilerinin toplamı değil)."""
    from app.routers.analytics import _BD_FROM, _SPEND
    from app.services.analytics.metrikler import birim_sql
    if not kosullar:
        return []
    ic = _iptal_disi()
    secim = ", ".join(f"{k} AS e{i}" for i, (k, _) in enumerate(kosullar))
    kp = [p for _, ps in kosullar for p in ps]
    rows = conn.execute(f"""SELECT oi.id AS iid, po.id AS oid, {_SPEND} AS spend, oi.quantity AS q, {birim_sql()} AS b,
                                   {secim}
                            {_BD_FROM.format(flt=flt + f' AND {ic}')}""", kp + list(fprm)).fetchall()
    toplam_oid: Dict[int, int] = {}
    for r in rows:
        toplam_oid[r["oid"]] = toplam_oid.get(r["oid"], 0) + 1
    out = []
    for i in range(len(kosullar)):
        es = [r for r in rows if r[f"e{i}"]]
        oid_n: Dict[int, int] = {}
        for r in es:
            oid_n[r["oid"]] = oid_n.get(r["oid"], 0) + 1
        dusen = sum(1 for o, n in oid_n.items() if n == toplam_oid[o])
        kalan = {o: toplam_oid[o] - n for o, n in oid_n.items() if n < toplam_oid[o]}
        tl = [r["spend"] for r in es if r["spend"] is not None]
        mk: Dict[str, float] = {}
        for r in es:
            if r["q"] is not None and r["q"] > 0:
                mk[r["b"] or ""] = mk.get(r["b"] or "", 0) + r["q"]
        # KAPI 3: sipariş yalnız TÜM satırları çıkınca düşer — kısmi çıkarma ayrı alanda (kalem −1, sipariş 0)
        e = {"kalem": len(es), "siparis": dusen, "siparis_kismi": len(kalan), "tutar": sum(tl) if tl else None,
             "miktar": [{"birim": b or None, "deger": v} for b, v in sorted(mk.items())],
             "agirlik_kg": mk.get(AGIRLIK_BIRIMI)}
        if kalan and not dusen:
            e["siparis_notu"] = SIPARIS_NOTU.format(kalan=sum(kalan.values()))
        out.append(e)
    return out


def dayanak_metni(once: Dict, sonra: Dict) -> Dict:
    """KAPI 6 / BİTTİ: Dayanak gerçek sayıyı ikisi birden yazar — "329 / 412 kalem · 140 / 168 sipariş"."""
    return {"kalem": {"once": once["kalem"], "sonra": sonra["kalem"]},
            "siparis": {"once": once["siparis"], "sonra": sonra["siparis"]},
            "metin": f"{sonra['kalem']} / {once['kalem']} kalem · {sonra['siparis']} / {once['siparis']} sipariş"}


def yeni_kural_ozeti(conn, uid: int, zamanlama_id: int) -> Dict:
    """KAPI 7: zamanlanmış gönderimde bu alıcıya SON gönderimden beri eklenen / geri alınan kalıcı kural sayısı (alan
    olarak; arayüz sonra). İlk gönderimde sayı yok (None + ilk_gonderim). Zamanlar yerel (gelen kutusu ile aynı saat;
    dakika hassasiyeti — aynı dakikadaki kural "yeni" sayılır: eksik değil fazla söyler).
    Tur 77 (denetim B1): yalnız alıcının kapsamındaki kurallar sayılır; çağıran alıcının kapsamını `gecici_kapsam` ile kurar."""
    r = conn.execute("SELECT olusma FROM gelen_raporlar WHERE kullanici_id = ? AND zamanlama_id = ? "
                     "ORDER BY id DESC LIMIT 1", (uid, zamanlama_id)).fetchone()
    if r is None:
        return {"ilk_gonderim": True, "beri": None, "eklenen": None, "geri_alinan": None, "metin": None}
    beri = r[0]
    if not tablo_var(conn):
        return {"ilk_gonderim": False, "beri": beri, "eklenen": 0, "geri_alinan": 0, "metin": None}

    def say(sutun: str) -> int:
        return len(_okuyucu_kapsaminda(conn, [
            {"firma_id": r[0], "duzey": r[1], "hedef_id": r[2]}
            for r in conn.execute(f"SELECT firma_id, duzey, hedef_id FROM {TABLO} WHERE {sutun} >= ?", (beri,))]))

    ek, ga = say("olusturma"), say("geri_alma")
    parca = ([f"{ek} kural eklendi"] if ek else []) + ([f"{ga} kural geri alındı"] if ga else [])
    return {"ilk_gonderim": False, "beri": beri, "eklenen": ek, "geri_alinan": ga,
            "metin": ("Son gönderimden beri " + " · ".join(parca)) if parca else None}


def rozet(adet: int) -> Optional[str]:
    return f"{adet} satır çıkarıldı" if adet else None


def okuyana_gore(blok: Optional[Dict], tam_gorur: bool) -> Optional[Dict]:
    """S3=A: not gizliyse ve okuyan rapor sahibi / yönetici değilse ayrıntı (satırlar, önce → sonra) düşer; rozet, adet,
    çıkarma sonrası kayıt sayısı ve not_gizli bayrağı HER ZAMAN kalır."""
    if not blok or not blok.get("not_gizli") or tam_gorur:
        return blok
    kalan = {k: v for k, v in blok.items() if k not in GIZLI_AYRINTI}
    kalan["ipucu"] = NOT_GIZLI_IPUCU.format(kalem=(blok.get("kayit") or {}).get("kalem"))
    return kalan


GIZLI_AYRINTI = ("satirlar", "once", "sonra", "etkisiz")


def tanim_okuyana_gore(t: Optional[Dict], tam_gorur: bool) -> Optional[Dict]:
    """Tur 63-K (DOGRULAMA-63-SON B1): okuyucuya DÖNEN tanımın `haric`ı — `okuyana_gore` ile AYNI kural: not gizliyse ve
    okuyan sahip / yönetici değilse çıkarma satırları (açıklama, ürün adı, kim) düşer, not_gizli bayrağı kalır. Yalnız
    YANIT içindir: hesap saklı tanımla yapılır (kırpılan tanım motora gitmez; kopya sunucuda kaynaktan)."""
    h = (t or {}).get("haric") if isinstance(t, dict) else None
    if not isinstance(h, dict) or not h.get("not_gizli") or tam_gorur:
        return t
    return {**t, "haric": {k: v for k, v in h.items() if k not in GIZLI_AYRINTI}}


def disa_aktarim_notlari(blok: Optional[Dict]) -> List[str]:
    """PDF/Excel/gelen kutusu: not açıksa özet satırı (+ ayrı Çıkarılanlar tablosu çağıranda), gizliyse yalnız rozet +
    kayıt sayısı. Okuyandan BAĞIMSIZ (dosya iletilir): gizli not dosyada da gizlidir, rozet her zaman yazılır."""
    if not blok or not blok.get("adet"):
        return []
    k = blok.get("kayit") or {}
    bas = (f"{blok['rozet']} · toplamlar yeniden hesaplandı · {k.get('kalem')} kalem, {k.get('siparis')} siparişten"
           + (f" ({blok['dayanak']['metin']})" if blok.get("dayanak") else ""))
    if blok.get("tumu_cikarildi"):
        bas += " · " + TUMU_CIKTI
    if blok.get("not_gizli"):
        return [bas + " · ayrıntıyı rapor sahibi gizledi"]
    o, s = blok.get("once") or {}, blok.get("sonra") or {}

    def f(v):
        return "veri yok" if v is None else (f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
                                              if isinstance(v, float) else str(v))
    return [bas, f"Önce → sonra: tutar {f(o.get('tutar'))} → {f(s.get('tutar'))} TL · kalem {o.get('kalem')} → "
                 f"{s.get('kalem')} · sipariş {o.get('siparis')} → {s.get('siparis')} · ağırlık "
                 f"{f(o.get('agirlik_kg'))} → {f(s.get('agirlik_kg'))} kg", KURAL_METNI]


def excel_ust_satirlari(blok: Optional[Dict]) -> List[str]:
    """F2 (tasarım J): Excel veri sayfasında tablonun HEMEN ÜSTÜ — çıkarma işareti + Dayanak (önce / sonra). Gizli
    notta yalnız işaret satırı (rozet + kayıt sayısı); ayrıntı ve Çıkarılanlar sayfası yok."""
    n = disa_aktarim_notlari(blok)
    return n[:1] if (blok or {}).get("not_gizli") else n[:2]


CIKARILANLAR_SUTUNLARI = [("Ne", "text", 36), ("Düzey", "text", 14), ("Neden", "text", 22), ("Açıklama", "text", 60),
                          ("Kim", "text", 18), ("Ne zaman", "text", 18), ("Kapsam", "text", 16),
                          ("Etki · tutar (TL)", "money", 16), ("Etki · kalem", "int", 10),
                          ("Etki · sipariş", "int", 10)]


def cikarilanlar_satirlari(blok: Optional[Dict]) -> Optional[list]:
    """Excel "Çıkarılanlar" sayfası satırları; not gizliyse ya da çıkarma yoksa None (sayfa eklenmez)."""
    if not blok or not blok.get("adet") or blok.get("not_gizli") or not blok.get("satirlar"):
        return None
    return [[s.get("ne"), s.get("duzey_adi"), s.get("neden_adi"), s.get("aciklama"), s.get("kim"), s.get("ne_zaman"),
             s.get("kapsam"), (s.get("etki") or {}).get("tutar"), (s.get("etki") or {}).get("kalem"),
             (s.get("etki") or {}).get("siparis")] for s in blok["satirlar"]]


# ─── Hedef adı (düzey satırı izler) ────────────────────────────────────────────────────────────────────────────────

def hedef_durumu(conn, k: Dict) -> str:
    """Kural anındaki kod ile bugünkü kayıt (yeniden içe aktarma kimlik kaydırabilir — sessiz kalmaz). F3 (B1): ANA
    tablodan — okuyucunun gölgesinde görünmeyen (sütun kuralı / "yalnız kendi") kayıt "bulunamadı" sayılmaz."""
    b = hedef_bilgisi(conn, k["duzey"], k["hedef_id"], ana=True)
    if b is None:
        return "kayit_yok"
    return "eslesiyor" if (b["kod"] or None) == (k.get("hedef_kod") or None) else "kayit_degisti"


def kayitsiz_uyarisi(conn, kurallar: List[Dict]) -> Optional[Dict]:
    """F2 (KAPI 3): hedefi bulunamayan (kayit_yok) ya da kodu değişmiş (kayit_degisti) ETKİN kural sessiz etkisiz
    kalmaz — kural uygulanan yanıtın kapsam notunda "N kural kaydı bulunamadı". Otomatik yeniden bağlama YOK."""
    bul = []
    for k in kurallar:
        d = hedef_durumu(conn, k)
        if d != "eslesiyor":
            bul.append({"id": k["id"], "duzey": k["duzey"], "hedef_id": k["hedef_id"], "hedef_ad": k.get("hedef_ad"),
                        "hedef_kod": k.get("hedef_kod"), "hedef_durumu": d})
    if not bul:
        return None
    return {"adet": len(bul), "metin": f"{len(bul)} kural kaydı bulunamadı", "kurallar": bul}


def hedef_bilgisi(conn, duzey: str, hedef: int, ana: bool = False) -> Optional[Dict]:
    """Hedefin okuyanın kapsamındaki adı (`conn` gölge görünümlü: görünmeyen kayıt None → 404) + kalemin firması.
    `ana=True`: gölgesiz ANA tablolar — yalnız kaydın VAR OLUP OLMADIĞI (hedef_durumu); ad okuyana dönmez."""
    m = "main." if ana else ""
    if duzey == "urun":
        r = conn.execute(f"SELECT id, code, name FROM {m}products WHERE id = ?", (hedef,)).fetchone()
        return None if r is None else {"ad": r["name"] + (f" ({r['code']})" if r["code"] else ""), "kod": r["code"],
                                       "firma_id": None}
    if duzey == "kalem":
        r = conn.execute(f"""SELECT oi.id, oi.order_id, po.order_no, po.company_id, p.name AS urun,
                                   (SELECT COUNT(*) FROM {m}order_items x WHERE x.order_id = oi.order_id AND x.id <= oi.id)
                                   AS sira
                            FROM {m}order_items oi JOIN {m}purchase_orders po ON po.id = oi.order_id
                            LEFT JOIN {m}products p ON p.id = oi.product_id WHERE oi.id = ?""", (hedef,)).fetchone()
        if r is None:
            return None
        return {"ad": f"{r['urun'] or '(ürünsüz)'} · {r['order_no'] or '(no yok)'} / satır {r['sira']}",
                "kod": r["order_no"], "firma_id": r["company_id"]}
    if duzey == "tedarikci":
        r = conn.execute(f"SELECT id, name FROM {m}suppliers WHERE id = ?", (hedef,)).fetchone()
        return None if r is None else {"ad": r["name"], "kod": None, "firma_id": None}
    r = conn.execute(f"SELECT id, order_no, company_id FROM {m}purchase_orders WHERE id = ?", (hedef,)).fetchone()
    return None if r is None else {"ad": r["order_no"] or f"#{r['id']}", "kod": r["order_no"],
                                   "firma_id": r["company_id"]}


def satir_metni(s: Dict) -> Dict:
    """Rapor düzeyi çıkarmanın şeffaflık satırı (etki çağıranda eklenir)."""
    return {"id": s["id"], "kaynak": "rapor", "ne": s.get("ad"), "duzey": s["duzey"], "duzey_adi": DUZEY_ADI[s["duzey"]],
            "hedef": s["hedef"], "neden": s["neden"], "neden_adi": NEDENLER[s["neden"]], "aciklama": s["aciklama"],
            "kim": s.get("kim"), "ne_zaman": s.get("zaman"), "kapsam": KAPSAM_RAPOR, "geri_alinabilir": True}


def kural_satir_metni(k: Dict) -> Dict:
    o = kural_ozeti(k)
    return {"id": f"kural-{k['id']}", "kaynak": "kural", "kural_id": k["id"], "ne": o["ne"], "duzey": k["duzey"],
            "duzey_adi": o["duzey_adi"], "hedef": k["hedef_id"], "neden": k["neden"], "neden_adi": o["neden_adi"],
            "aciklama": k["aciklama"], "kim": o["kim"], "ne_zaman": o["ne_zaman"], "kapsam": KAPSAM_KURAL,
            "geri_alinabilir": False, "geri_al_yeri": "Ayarlar › Hesap kuralları › Hariç tutma"}
