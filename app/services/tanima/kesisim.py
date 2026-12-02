"""K6 — veritabanı kesişimi (Tur 14G). Yapay zekâ / model YOK.

Dosyadaki bir sütunun değerleri mevcut kayıtlarla örtüşüyor mu: firma kodu, tedarikçi VKN / adı, ürün kodu,
sipariş / talep / dahili no. Karşılaştırma anahtarı `app/services/kimlik` (numara_anahtari, ad_anahtari — Türkçe
harf KATLANMAZ). Firma yetkisi içinde: `izinli` (auth.izinli_firmalar) None değilse yalnız o firmaların kayıtları.

Performans: sütun başına en çok `ORNEK_TAVAN` farklı değer; numara/kod hedefleri dizinli sütunda `IN (...)` sorgusu
(companies.code, suppliers.vkn, products.code, purchase_orders.order_no, requisitions.req_no). İstisnalar (raporda):
purchase_orders.internal_req_no dizinsiz (tek tablo taraması) · tedarikçi adı: saklı ad anahtarı sütunu yok, anahtar
tedarikçi tablosunun tek taramasıyla hesaplanır (tablo küçük). Saklı anahtar sütunları T13K ile gelince dizinli olur.

Çıktı kanıttır, karar DEĞİL: tanıma puanını/kademesini değiştirmez (motor eşiği DB'siz derlemle ayarlandı);
`tanima.sutunlar[].ortusme`, `adaylar[].ortusme` ve atanan alanın `kanitlar` listesine "ortusme" kanıtı olarak girer.
Boş veritabanında kanıt yoktur (hata değil)."""
from __future__ import annotations

import time
from typing import Any, Dict, FrozenSet, Iterable, List, Optional, Tuple

from app.services.kimlik import ad_anahtari, numara_anahtari
from app.services.tanima.profil import ornek_satirlar

ORNEK_TAVAN = 200          # sütun başına sorgulanan en çok farklı değer
GUCLU_ORAN = 60            # % — "bağlantı anahtarı" eşiği (tasarım: %60 örtüşme)
EN_AZ_ESLESEN = 2          # tek tesadüfi eşleşme kanıt sayılmaz
_PARCA = 400               # SQLite değişken sınırı altında IN parçası

# hedef → (etiket, tanıma alanları, tür)
HEDEFLER: Dict[str, Tuple[str, Tuple[str, ...], str]] = {
    "firma_kodu": ("kayıtlı firma kodları", ("company_code",), "numara"),
    "vkn": ("kayıtlı tedarikçi VKN'leri", ("supplier_vkn",), "numara"),
    "tedarikci_adi": ("kayıtlı tedarikçi adları", ("supplier_name",), "ad"),
    "urun_kodu": ("kayıtlı ürün kodları", ("product_code",), "numara"),
    "siparis_no": ("kayıtlı sipariş numaraları", ("order_no",), "numara"),
    "talep_no": ("kayıtlı talep numaraları", ("req_no",), "numara"),
    "dahili_no": ("siparişlerdeki dahili talep numaraları", ("internal_req_no",), "numara"),
}
ALAN_HEDEF: Dict[str, str] = {a: h for h, (_, alanlar, _) in HEDEFLER.items() for a in alanlar}


def _firma_kosulu(izinli: Optional[FrozenSet[int]], sutun: str) -> Tuple[str, List[Any]]:
    if izinli is None:
        return "", []
    ids = sorted(izinli)
    if not ids:
        return " AND 0", []
    return f" AND {sutun} IN ({','.join('?' * len(ids))})", ids


def _tedarikci_kapsami(izinli: Optional[FrozenSet[int]]) -> Tuple[str, List[Any]]:
    """Tedarikçi firmaya bağlı değildir: izinli firmalardan birinde sipariş/teklif/cari kaydı olan tedarikçiler."""
    if izinli is None:
        return "", []
    ids = sorted(izinli)
    if not ids:
        return " AND 0", []
    q = ",".join("?" * len(ids))
    return (f" AND (EXISTS (SELECT 1 FROM purchase_orders po WHERE po.supplier_id=s.id AND po.company_id IN ({q}))"
            f" OR EXISTS (SELECT 1 FROM quotes qt WHERE qt.supplier_id=s.id AND qt.company_id IN ({q}))"
            f" OR EXISTS (SELECT 1 FROM ledger_balances lb WHERE lb.supplier_id=s.id AND lb.company_id IN ({q})))",
            ids * 3)


def _urun_kapsami(izinli: Optional[FrozenSet[int]]) -> Tuple[str, List[Any]]:
    if izinli is None:
        return "", []
    ids = sorted(izinli)
    if not ids:
        return " AND 0", []
    q = ",".join("?" * len(ids))
    return (f" AND (EXISTS (SELECT 1 FROM order_items oi JOIN purchase_orders po ON po.id=oi.order_id"
            f" WHERE oi.product_id=p.id AND po.company_id IN ({q}))"
            f" OR EXISTS (SELECT 1 FROM requisitions r WHERE r.product_id=p.id AND r.company_id IN ({q})))", ids * 2)


# hedef → (SELECT ifadesi — ilk sütun karşılaştırılan değer, WHERE'e eklenecek IN sütunu, kapsam üretici)
def _sorgu(hedef: str, izinli) -> Tuple[str, str, Tuple[str, List[Any]]]:
    if hedef == "firma_kodu":
        return "SELECT c.code FROM companies c WHERE 1", "c.code", _firma_kosulu(izinli, "c.id")
    if hedef == "vkn":
        return "SELECT s.vkn FROM suppliers s WHERE 1", "s.vkn", _tedarikci_kapsami(izinli)
    if hedef == "urun_kodu":
        return "SELECT p.code FROM products p WHERE 1", "p.code", _urun_kapsami(izinli)
    if hedef == "siparis_no":
        return "SELECT o.order_no FROM purchase_orders o WHERE 1", "o.order_no", _firma_kosulu(izinli, "o.company_id")
    if hedef == "talep_no":
        return "SELECT r.req_no FROM requisitions r WHERE 1", "r.req_no", _firma_kosulu(izinli, "r.company_id")
    if hedef == "dahili_no":
        return ("SELECT o.internal_req_no FROM purchase_orders o WHERE 1", "o.internal_req_no",
                _firma_kosulu(izinli, "o.company_id"))
    raise KeyError(hedef)


def _varyantlar(v: Any) -> List[str]:
    """Dizinli IN sorgusu için ham yazım adayları; eşleşme sonra ANAHTARLA doğrulanır."""
    out = []
    if isinstance(v, float) and v.is_integer():
        out.append(str(int(v)))
    s = str(v).strip()
    if s:
        out.append(s)
    k = numara_anahtari(v)
    if k:
        out.append(k)
    return out


def _numara_eslesen(conn, hedef: str, degerler: List[Any], izinli) -> int:
    anahtar_deger: Dict[str, Any] = {}
    for v in degerler:
        k = numara_anahtari(v)
        if k and k not in anahtar_deger:
            anahtar_deger[k] = v
    if not anahtar_deger:
        return 0
    varyant = sorted({x for v in anahtar_deger.values() for x in _varyantlar(v)})
    sec, sutun, (kosul, prm) = _sorgu(hedef, izinli)
    bulunan = set()
    for i in range(0, len(varyant), _PARCA):
        parca = varyant[i:i + _PARCA]
        sql = f"{sec} AND {sutun} IN ({','.join('?' * len(parca))}){kosul}"
        for (x,) in conn.execute(sql, parca + prm):
            k = numara_anahtari(x)
            if k:
                bulunan.add(k)
    return sum(1 for k in anahtar_deger if k in bulunan)


def _ad_kumesi(conn, izinli) -> set:
    kosul, prm = _tedarikci_kapsami(izinli)
    return {k for (n,) in conn.execute(f"SELECT s.name FROM suppliers s WHERE 1{kosul}", prm)
            if (k := ad_anahtari(n))}


def _dolu(v: Any) -> bool:
    return v is not None and str(v).strip() != ""


def _sutun_degerleri(rows: List[List[Any]], c: int) -> List[Any]:
    gor, out = set(), []
    for r in rows:
        v = r[c] if c < len(r) else None
        if not _dolu(v):
            continue
        k = str(v).strip()
        if k in gor:
            continue
        gor.add(k)
        out.append(v)
        if len(out) >= ORNEK_TAVAN:
            break
    return out


def _numara_adayi(degerler: List[Any]) -> bool:
    """Kesirli sayılar ve tarih nesneleri numara/kod olamaz."""
    for v in degerler:
        if isinstance(v, float) and not v.is_integer():
            return False
        if hasattr(v, "year") and hasattr(v, "month"):
            return False
    return True


def _ad_adayi(degerler: List[Any]) -> bool:
    metin = sum(1 for v in degerler if isinstance(v, str) and any(ch.isalpha() for ch in v))
    return metin * 2 >= len(degerler)


def _kayit_var(conn) -> bool:
    for t in ("companies", "suppliers", "products", "purchase_orders", "requisitions"):
        if conn.execute(f"SELECT 1 FROM {t} LIMIT 1").fetchone():
            return True
    return False


def _metin(baslik: Any, sayi: int, toplam: int, etiket: str) -> str:
    oran = round(100 * sayi / toplam) if toplam else 0
    return f"'{baslik}' değerlerinin {sayi}/{toplam}'i {etiket} ile örtüşüyor (%{oran})"


def hesapla(conn, headers: List[Any], rows: List[List[Any]], izinli: Optional[FrozenSet[int]] = None
            ) -> Tuple[Dict[int, Dict[str, Dict[str, Any]]], Dict[str, Any]]:
    """Sütun başına hedef örtüşmeleri: ({sütun: {hedef: {hedef, etiket, sayi, toplam, oran, guclu, metin}}}, özet).
    Yalnız en az EN_AZ_ESLESEN değer eşleşen hedefler döner. Boş veritabanı → ({}, {durum: 'veri_yok'})."""
    t0 = time.perf_counter()
    if not _kayit_var(conn):
        return {}, {"durum": "veri_yok", "metin": "Veritabanında karşılaştırılacak kayıt yok — örtüşme kanıtı ikinci "
                                                  "dosyadan itibaren", "sure_ms": 0}
    ornek = ornek_satirlar(rows)
    ad_kumesi: Optional[set] = None
    out: Dict[int, Dict[str, Dict[str, Any]]] = {}
    for c, baslik in enumerate(headers):
        degerler = _sutun_degerleri(ornek, c)
        if len(degerler) < EN_AZ_ESLESEN:
            continue
        hits: Dict[str, Dict[str, Any]] = {}
        numara = _numara_adayi(degerler)
        for hedef, (etiket, _, tur) in HEDEFLER.items():
            if tur == "numara":
                if not numara:
                    continue
                toplam = len({k for v in degerler if (k := numara_anahtari(v))})
                sayi = _numara_eslesen(conn, hedef, degerler, izinli)
            else:
                if not _ad_adayi(degerler):
                    continue
                if ad_kumesi is None:
                    ad_kumesi = _ad_kumesi(conn, izinli)
                anahtarlar = {k for v in degerler if (k := ad_anahtari(v))}
                toplam, sayi = len(anahtarlar), len(anahtarlar & ad_kumesi)
            if toplam and sayi >= EN_AZ_ESLESEN:
                oran = round(100 * sayi / toplam)
                hits[hedef] = {"hedef": hedef, "etiket": etiket, "sayi": sayi, "toplam": toplam, "oran": oran,
                               "guclu": oran >= GUCLU_ORAN, "metin": _metin(baslik, sayi, toplam, etiket)}
        if hits:
            out[c] = hits
    return out, {"durum": "tamam", "sure_ms": round(1000 * (time.perf_counter() - t0)),
                 "ornek_tavan": ORNEK_TAVAN}


def _en_iyi(hits: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not hits:
        return None
    return max(hits.values(), key=lambda h: (h["oran"], h["sayi"]))


def uygula(tanima: Dict[str, Any], ortusmeler: Dict[int, Dict[str, Dict[str, Any]]], ozet: Dict[str, Any]
           ) -> Dict[str, Any]:
    """`tani_hepsi` çıktısına K6 kanıtını işler (yerinde; aynı sözlüğü döner):
    sutunlar[].ortusme = en güçlü örtüşme · ADAY_YOK adaylar[].ortusme = o ALANIN hedefiyle örtüşme ·
    atanan sütun alanın hedefiyle örtüşüyorsa kanitlar'a {tur: 'ortusme', ...} (puan/kademe DEĞİŞMEZ)."""
    tanima["kesisim"] = ozet
    for s in tanima.get("sutunlar") or []:
        s["ortusme"] = _en_iyi(ortusmeler.get(s["sutun"], {}))
    for alanlar in (tanima.get("turler") or {}).values():
        for alan, k in alanlar.items():
            hedef = ALAN_HEDEF.get(alan)
            if not hedef or not isinstance(k, dict):
                continue
            for a in k.get("adaylar") or []:
                a["ortusme"] = ortusmeler.get(a.get("sutun"), {}).get(hedef)
            c = k.get("sutun")
            h = ortusmeler.get(c, {}).get(hedef) if c is not None else None
            if h:
                k.setdefault("kanitlar", []).append({
                    "tur": "ortusme", "metin": h["metin"], "sayi": h["sayi"], "toplam": h["toplam"], "gecti": True,
                    "alanlar": [alan], "guclu": False})
                k["ortusme"] = h
    return tanima


def kesisim_ekle(conn, tanima: Optional[Dict[str, Any]], headers: List[Any], rows: Iterable[List[Any]],
                 izinli: Optional[FrozenSet[int]] = None) -> Optional[Dict[str, Any]]:
    if not tanima:
        return tanima
    ortusmeler, ozet = hesapla(conn, headers, list(rows), izinli)
    return uygula(tanima, ortusmeler, ozet)
