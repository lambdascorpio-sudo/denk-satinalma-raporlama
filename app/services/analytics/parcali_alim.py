"""
Parçalı alım (Tur 42 K1 — "Aynı ürünü kısa aralıklarla küçük siparişlerle mi alıyoruz?"). Uç: GET /api/analytics/parcali-alim.

TANIM TEK YERDE (KAPI 2026-10-07): aynı tedarikçiden aynı ürün, `gun` günlük pencerede en az `en_az` sipariş. Varsayılan
7 gün / 2 sipariş; ikisi de parametre ve Dayanak'ta yazılı. Ürün çekmecesinin Miktar sekmesi (Mesaj 32) aynı tanımı
`parcali_alim(..., product_id=...)` / `pencere_en_cok` / `tanim_metni` ile çağırır — eşik ya da pencere kuralı başka
yerde yeniden yazılmaz.

KURALLAR
- Grup = ürün × tedarikçi × ölçü birimi (metrikler.birim — miktar/fiyat ile aynı birim kuralı). Farklı birim TOPLANMAZ:
  aynı ürünün AD ve KG alımı ayrı gruptur (birlikte sayılmaz). Birimi bilinmeyen kalem kendi grubunda; miktar gösterilmez.
- Pencere: ilk ile son sipariş aynı `gun` günlük pencerede (aralarında en çok gun − 1 gün; aynı gün = 1 günlük pencere).
  Tarih: sipariş dönem tarihi (sipariş tarihi, yoksa onay tarihi).
- Sipariş başına miktar: siparişteki o ürünün (aynı birim) kalem miktarları toplamı; miktarı boş ya da ≤0 kalemi olan
  sipariş dağılıma girmez, sayılır.
- Sayılan sipariş (M42 denetimi): YALNIZ eşiği karşılayan bir pencereye (gun gün içinde ≥ en_az sipariş) düşen
  siparişler — sipariş sayısı, miktar dağılımı ve harcama bunlardan. Grubun dönemdeki tüm siparişi ayrı alan
  (`donem_siparis`); pencere dışı sipariş parçalı sayılmaz.
- İptal kalem hariç (metrikler.IPTAL_DISI); tamamı iptal sipariş hiç görünmez. Ürünsüz ya da tedarikçisiz kalem gruba
  girmez, sayılır. Firma/sütun yetkisi + yıl/aralık/alan süzgeci: po_filter (kalem süzgeci dahil).
"""
from collections import defaultdict
from datetime import date
from statistics import median
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.services import tesis as tesis_svc
from app.filters import po_filter
from app.services.analytics import metrikler as M

VARSAYILAN_GUN = 7
VARSAYILAN_EN_AZ = 2
GUN_ARALIGI = (1, 365)
EN_AZ_ARALIGI = (2, 50)
BIRIM_YOK = "ölçü birimi bilinmiyor — miktar gösterilmez"
MIKTAR_BOS = "miktarı boş ya da ≤0 kalemi olan sipariş var — o siparişler dağılıma girmez"


def tanim_metni(gun: int = VARSAYILAN_GUN, en_az: int = VARSAYILAN_EN_AZ) -> str:
    return (f"aynı tedarikçiden aynı ürün, {gun} günlük pencerede en az {en_az} sipariş (ilk ile son sipariş arası en çok "
            f"{gun - 1} gün; tarih: sipariş dönem tarihi) · ölçü birimi ayrı grup, farklı birim toplanmaz · "
            "sipariş başına miktar = siparişteki o ürünün kalem miktarları toplamı · sipariş sayısı, miktar ve "
            "harcama yalnız eşiği karşılayan pencerelere düşen siparişlerden · iptal kalem hariç")


def esik_dogrula(gun: int, en_az: int) -> Tuple[int, int]:
    """Parametre sınırları (uç + hazır rapor aynı kural). Geçersiz → ValueError (çağıran 400'e çevirir)."""
    if isinstance(gun, bool) or not isinstance(gun, int) or not GUN_ARALIGI[0] <= gun <= GUN_ARALIGI[1]:
        raise ValueError(f"gun: {GUN_ARALIGI[0]}–{GUN_ARALIGI[1]} arası tamsayı olmalı")
    if isinstance(en_az, bool) or not isinstance(en_az, int) or not EN_AZ_ARALIGI[0] <= en_az <= EN_AZ_ARALIGI[1]:
        raise ValueError(f"en_az: {EN_AZ_ARALIGI[0]}–{EN_AZ_ARALIGI[1]} arası tamsayı olmalı")
    return gun, en_az


def pencere_en_cok(tarihler: Sequence[str], gun: int) -> Tuple[int, Optional[str], Optional[str]]:
    """Sıralı/sırasız ISO tarihlerden: `gun` günlük pencereye düşen en çok sipariş + o pencerenin ilk/son tarihi."""
    ds = sorted(date.fromisoformat(t[:10]) for t in tarihler if t)
    en, bas, bit = 0, None, None
    i = 0
    for j, d in enumerate(ds):
        while (d - ds[i]).days > gun - 1:
            i += 1
        if j - i + 1 > en:
            en, bas, bit = j - i + 1, ds[i].isoformat(), d.isoformat()
    return en, bas, bit


def pencere_siparisleri(tarihler: Dict[int, str], gun: int, en_az: int) -> set:
    """Sipariş kimliği → ISO tarih: eşiği karşılayan (gun günlük pencerede ≥ en_az sipariş) en az bir pencereye düşen
    siparişler. Pencere kuralı `pencere_en_cok` ile aynı (ilk ile son arası en çok gun − 1 gün)."""
    sira = sorted((date.fromisoformat(t[:10]), oid) for oid, t in tarihler.items() if t)
    isaretli: set = set()
    i = 0
    for j, (d, _) in enumerate(sira):
        while (d - sira[i][0]).days > gun - 1:
            i += 1
        if j - i + 1 >= en_az:
            isaretli.update(oid for _, oid in sira[i:j + 1])
    return isaretli


def _yuvarla(v):
    return None if v is None else round(v, 4)


def _tesis_kirilimi(sozluk: dict, siparisler: Dict[int, dict]) -> List[dict]:
    """Pencereye düşen siparişler tesis başına, kalem düzeyinde (karışık sipariş bölünür, tutar iki kez sayılmaz):
    `harcama_try` ve `kur_yok` satıra toplanır, `siparis` toplanmaz."""
    kova: Dict[Any, dict] = {}
    for s in siparisler.values():
        for t, v in s["tesis"].items():
            k = kova.setdefault(t, {"tl": 0.0, "kur_yok": 0, "siparis": 0})
            k["tl"] += v["tl"]
            k["kur_yok"] += v["kur_yok"]
            k["siparis"] += 1
    return tesis_svc.kirilim_sirala(tesis_svc.kirilim_satiri(sozluk, t, {
        "harcama_try": round(k["tl"], 2), "kur_yok": k["kur_yok"], "siparis": k["siparis"]}) for t, k in kova.items())


def parcali_alim(conn, year: Optional[int] = None, company_id: Optional[int] = None, aralik=None,
                 gun: int = VARSAYILAN_GUN, en_az: int = VARSAYILAN_EN_AZ, product_id: Optional[int] = None) -> dict:
    gun, en_az = esik_dogrula(gun, en_az)
    flt, fp = po_filter(year, company_id, aralik=aralik, kalem="oi")
    urun_flt, urun_p = ("AND oi.product_id = ?", [product_id]) if product_id is not None else ("", [])
    kalemler = conn.execute(f"""
        SELECT oi.order_id, oi.tesis_id, oi.product_id, p.code AS product_code, p.name AS product_name, po.supplier_id,
               s.name AS supplier_name, {M.birim_sql()} AS birim, oi.quantity, date(po.donem_tarihi) AS tarih,
               {M.spend_sql()} AS tl, CASE WHEN {M.rate_missing_sql()} THEN 1 ELSE 0 END AS kur_yok
        FROM order_items oi
        JOIN purchase_orders po ON po.id = oi.order_id
        LEFT JOIN suppliers s ON s.id = po.supplier_id
        LEFT JOIN products p ON p.id = oi.product_id
        WHERE {M.IPTAL_DISI} {flt} {urun_flt}""", list(fp) + urun_p).fetchall()

    urunsuz = tedarikcisiz = tarihsiz = 0
    gruplar: Dict[tuple, Dict[int, dict]] = defaultdict(dict)
    adlar: Dict[tuple, tuple] = {}
    for k in kalemler:
        if k["product_id"] is None:
            urunsuz += 1
            continue
        if k["supplier_id"] is None:
            tedarikcisiz += 1
            continue
        if not k["tarih"]:
            tarihsiz += 1
            continue
        anahtar = (k["product_id"], k["supplier_id"], k["birim"] or "")
        adlar[anahtar] = (k["product_code"], k["product_name"], k["supplier_name"])
        s = gruplar[anahtar].setdefault(k["order_id"], {"tarih": k["tarih"], "miktar": 0.0, "miktar_bos": False,
                                                         "tl": 0.0, "kur_yok": 0, "tesis": {}})
        kova = s["tesis"].setdefault(k["tesis_id"], {"tl": 0.0, "kur_yok": 0})
        q = k["quantity"]
        if q is None or not isinstance(q, (int, float)) or q <= 0:
            s["miktar_bos"] = True
        else:
            s["miktar"] += q
        if k["kur_yok"]:
            s["kur_yok"] += 1
            kova["kur_yok"] += 1
        elif k["tl"] is not None:
            s["tl"] += k["tl"]
            kova["tl"] += k["tl"]

    satirlar: List[dict] = []
    sozluk = tesis_svc.etiket_sozlugu(conn)     # kapı kapalıyken boş: alan eklenmez
    for (pid, sid, birim), siparisler in gruplar.items():
        en, pbas, pbit = pencere_en_cok([s["tarih"] for s in siparisler.values()], gun)
        if en < en_az:
            continue
        kod, ad, ted = adlar[(pid, sid, birim)]
        donem_siparis = len(siparisler)
        secili = pencere_siparisleri({oid: s["tarih"] for oid, s in siparisler.items()}, gun, en_az)
        siparisler = {oid: s for oid, s in siparisler.items() if oid in secili}
        bilinen = [s["miktar"] for s in siparisler.values() if not s["miktar_bos"]]
        miktar_bos = sum(1 for s in siparisler.values() if s["miktar_bos"])
        neden = BIRIM_YOK if not birim else (MIKTAR_BOS if miktar_bos else None)
        goster = bool(birim) and bool(bilinen)
        satirlar.append({
            "product_id": pid, "product_code": kod, "product_name": ad, "supplier_id": sid, "supplier_name": ted,
            "birim": birim or None, "siparis": len(siparisler), "donem_siparis": donem_siparis,
            "pencere_siparis": en, "pencere_bas": pbas,
            "pencere_bit": pbit,
            "miktar_en_az": _yuvarla(min(bilinen)) if goster else None,
            "miktar_medyan": _yuvarla(median(bilinen)) if goster else None,
            "miktar_en_cok": _yuvarla(max(bilinen)) if goster else None,
            "miktar_toplam": _yuvarla(sum(bilinen)) if goster else None,
            "miktar_bos_siparis": miktar_bos,
            "harcama_try": round(sum(s["tl"] for s in siparisler.values()), 2),
            "kur_yok": sum(s["kur_yok"] for s in siparisler.values()), "neden": neden,
            **({"tesis_kirilimi": _tesis_kirilimi(sozluk, siparisler)} if sozluk else {})})
    satirlar.sort(key=lambda r: (-r["pencere_siparis"], -r["siparis"], -(r["harcama_try"] or 0), r["product_id"],
                                 r["supplier_id"], r["birim"] or ""))
    return {
        "satirlar": satirlar,
        "ozet": {"grup": len(gruplar), "isaretli_grup": len(satirlar),
                 "isaretli_urun": len({r["product_id"] for r in satirlar}),
                 "isaretli_siparis": sum(r["siparis"] for r in satirlar),
                 "isaretli_harcama_try": round(sum(r["harcama_try"] for r in satirlar), 2),
                 "kur_yok": sum(r["kur_yok"] for r in satirlar)},
        "dayanak": {"kural": tanim_metni(gun, en_az), "gun": gun, "en_az": en_az, "kalem": len(kalemler),
                    "urunsuz_kalem": urunsuz, "tedarikcisiz_kalem": tedarikcisiz, "tarihsiz_kalem": tarihsiz,
                    "kur_kurali": M.KUR_KURALI},
    }
