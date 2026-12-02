"""
Zenginleştirme yapıştırması (docs/VERI-GIRIS-YOLLARI.md madde 2) — "ERP'den malzeme grubunu çekemiyorum".

Girdi: bir ANAHTAR sütun + bir ya da daha çok BİLGİ sütunu (kaynak: `sources.Kaynak`, tipik olarak pano).
  anahtar türü        hedef tablo        eşleşen sütun
  urun_kodu           products           code
  vkn                 suppliers          vkn
  tedarikci_kodu      suppliers          supplier_code
  siparis_no          purchase_orders    order_no

Yazılabilen alanlar (Temel ilke 1 — B1 kuralları AYNEN: `importer._merge_extra`, `field_registry`):
  products         → tanınan ürün alanları (malzeme_grubu, alt_grup, marka) + serbest alanlar → `extra`
  purchase_orders  → tanınan sipariş alanları (departman) + serbest alanlar → `extra`; "Satınalmacı" başlığı (eski
                     tanınan ad `satinalmaci` dahil) → şema sütunu `buyer` (Tur 31-C; Ekip sayfası bu alanı okur)
  suppliers        → yalnız şema sütunları: supplier_code / vkn (anahtar olmayanı), country.
                     `suppliers` tablosunda `extra` YOK → serbest alan yazılamaz (şema kararı gerekir).
Siparişlerin şema sütunlarına (`buyer` dışında), kalemlere ve TUTARLARA dokunulmaz; kayıt eklenmez/silinmez.

Rapor: eşleşen · eşleşmeyen (+ yazım farkı önerisi) · belirsiz (anahtar >1 kayda uyuyor) · iç çelişki
(aynı anahtar yapıştırmada farklı değerlerle) · çakışma (mevcut değer farklı: eski → yeni, kaynak).

Çakışma kaynağı:  elle  — ürün kategorisi elle atanmış (kategori kilidi)
                  veri  — değer daha önce içe aktarılmış veriden
                  kod   — ürün kategorisi kod önekinden türetilmiş (malzeme grubu yok)
                  anahtar-kelime / dis — kategori bu kaynaklardan
Çakışma kararı (`catismada`): 'yeniyi_al' | 'eskiyi_koru' | [{satir, alan?, karar}] (satır bazlı; listede
olmayan çakışma varsayılana düşer). VARSAYILAN: 'elle' kaynaklı korunur, diğerleri yeni değeri alır.
"""
import re
from collections import defaultdict
from typing import Any, Dict, List, Optional, Tuple

from app.services import capabilities as cap_svc
from app.services import categories as cat_svc
from app.services import grup_vkn
from app.services.importer import (
    RECOGNIZED_FIELDS, SRC_SERBEST, SRC_TANINAN, ExtraPlan, _ALIASES, _RECOGNIZED_ALIASES, _extra_value,
    _loads, _merge_extra, _norm_words, _recognized_match, _resolve_free_keys, _write_registry,
    DATA_TYPES, suggest_mapping,
)

YENIYI_AL = "yeniyi_al"
ESKIYI_KORU = "eskiyi_koru"
KARARLAR = (YENIYI_AL, ESKIYI_KORU)
LISTE_TAVANI = 500
# Sipariş tablosunda zenginleştirmeyle yazılabilen ŞEMA sütunları: seçim/tanınan ad → sütun. Eski tanınan alan adı
# `satinalmaci` (T31A öncesi serbest alana yazılıyordu) aynı sütuna yönlenir; çakışmada mevcut değer olarak eski
# serbest alan değeri de görünür (Ekip sayfasıyla aynı okuma: sütun boşsa extra.satinalmaci).
SIPARIS_SUTUNLARI: Dict[str, str] = {"buyer": "buyer", "satinalmaci": "buyer"}

HEDEFLER: Dict[str, Dict[str, str]] = {
    "urun_kodu":      {"tablo": "products",        "sutun": "code",          "etiket": "Ürün / malzeme kodu"},
    "vkn":            {"tablo": "suppliers",       "sutun": "vkn",           "etiket": "VKN / TCKN"},
    "tedarikci_kodu": {"tablo": "suppliers",       "sutun": "supplier_code", "etiket": "Tedarikçi kodu"},
    "siparis_no":     {"tablo": "purchase_orders", "sutun": "order_no",      "etiket": "Sipariş no"},
}
ANAHTAR_TAKMA: Dict[str, List[str]] = {
    "urun_kodu": _ALIASES["product_code"] + ["ürün kodu", "malzeme no", "malzeme numarası", "stok no",
                                             "material code", "material no", "material number",
                                             "item code", "item no", "sku"],
    "vkn": _ALIASES["supplier_vkn"] + ["vkn/tckn", "vkn tckn", "vergi no", "vergi numarası",
                                       "vergi kimlik no", "vergi kimlik numarası", "tax id", "tax number"],
    "tedarikci_kodu": _ALIASES["supplier_code"] + ["tedarikçi no", "cari kodu", "cari hesap kodu",
                                                   "satıcı kodu", "vendor code", "vendor no"],
    "siparis_no": ["sipariş no", "sipariş numarası", "sip no", "sip.no", "po no", "po number", "order no",
                   "purchase order no"],
}
# Tedarikçide yazılabilir şema sütunları (anahtar olan hariç)
TEDARIKCI_ALANLARI: Dict[str, Dict[str, Any]] = {
    "supplier_code": {"etiket": "Tedarikçi kodu", "takma": ANAHTAR_TAKMA["tedarikci_kodu"]},
    "vkn":           {"etiket": "VKN / TCKN", "takma": ANAHTAR_TAKMA["vkn"]},
    "country":       {"etiket": "Ülke", "takma": ["ülke", "ülke kodu", "country", "country code"]},
}
# Kaydın ADI zenginleştirmeyle değişmez (sonraki içe aktarmalar adla eşleşir) — bu başlıklar yazılmaz
AD_TAKMA = {
    "products": ["malzeme adı", "ürün adı", "malzeme/hizmet adı", "malzeme açıklaması",
                 "malzeme/hizmet açıklaması", "product name", "item name", "açıklama"],
    "suppliers": ["tedarikçi adı", "cari adı", "firma adı", "unvan", "ünvan", "supplier name", "vendor name"],
    "purchase_orders": [],
}
ENTITY_ETIKET = {"products": "ürün", "suppliers": "tedarikçi", "purchase_orders": "sipariş",
                 "order_items": "sipariş kalemi"}


class ZenginlestirmeHatasi(ValueError):
    pass


def tum_takma_adlar() -> List[str]:
    out = []
    for v in ANAHTAR_TAKMA.values():
        out += v
    for v in TEDARIKCI_ALANLARI.values():
        out += v["takma"]
    for v in AD_TAKMA.values():
        out += v
    return out


def _eslesir(header: str, takmalar: List[str]) -> bool:
    w = _norm_words(header)
    return bool(w) and any(w == _norm_words(a) for a in takmalar)


def anahtar_oner(basliklar: List[str]) -> Optional[Tuple[str, int]]:
    """En soldaki tanınan anahtar sütun: (anahtar_tur, sütun). Kullanıcı anahtarı genelde ilk sütuna koyar;
    başka anahtar sütunu (ör. VKN yanında tedarikçi kodu) bilgi sütunu olarak yazılabilir."""
    for i, h in enumerate(basliklar):
        for tur in HEDEFLER:
            if _eslesir(h, ANAHTAR_TAKMA[tur]):
                return tur, i
    return None


# ─── Tür önerisi (pano önizleme) ────────────────────────────────────────────

def tur_oner(basliklar: List[str], samples: Optional[Dict[int, List[Any]]] = None) -> Dict[str, Any]:
    """'tam_kayit' (bir veri türünün zorunlu alanlarının hepsi eşlenebiliyor) | 'zenginlestirme' (anahtar +
    1+ bilgi sütunu, tam kayıt zorunluları yok) | 'belirsiz'."""
    en_iyi, en_yakin = None, None
    for dt, spec in DATA_TYPES.items():
        m = suggest_mapping(basliklar, dt, samples)
        req = [f for f, info in spec["fields"].items() if info.get("required")]
        eksik = [f for f in req if m.get(f) is None]
        eslenen = sum(1 for v in m.values() if v is not None)
        if not eksik and (en_iyi is None or eslenen > en_iyi[1]):
            en_iyi = (dt, eslenen)
        if en_yakin is None or len(eksik) < len(en_yakin[1]):
            en_yakin = (dt, eksik)
    if en_iyi:
        return {"tur": "tam_kayit", "data_type": en_iyi[0],
                "gerekce": f"'{DATA_TYPES[en_iyi[0]]['label']}' için zorunlu alanların hepsi eşlendi"}
    anahtar = anahtar_oner(basliklar)
    bilgi = [i for i, h in enumerate(basliklar) if h.strip() and (anahtar is None or i != anahtar[1])]
    eksik_etiket = [DATA_TYPES[en_yakin[0]]["fields"][f]["label"] for f in en_yakin[1]] if en_yakin else []
    if anahtar and bilgi:
        tur, idx = anahtar
        return {"tur": "zenginlestirme", "anahtar": {"tur": tur, "sutun": idx, "baslik": basliklar[idx],
                                                     "hedef": HEDEFLER[tur]["tablo"]},
                "bilgi_sutunlari": bilgi,
                "gerekce": (f"anahtar '{basliklar[idx]}' ({HEDEFLER[tur]['etiket']}) + {len(bilgi)} bilgi "
                            f"sütunu; tam kayıt için eksik zorunlu: {', '.join(eksik_etiket)}")}
    return {"tur": "belirsiz", "gerekce": ("ne tam kayıt zorunluları ne de tanınan bir anahtar sütun bulundu"
                                           if not anahtar else "anahtar var ama bilgi sütunu yok"),
            "en_yakin_data_type": en_yakin[0] if en_yakin else None, "eksik_zorunlu": eksik_etiket}


# ─── Alan planı ─────────────────────────────────────────────────────────────

def _alan_plani(tablo: str, anahtar_tur: str, anahtar_sutun: int, basliklar: List[str],
                ncol: int, override: Dict[int, str]) -> List[Dict[str, Any]]:
    """Her bilgi sütunu için: {sutun, baslik, alan, tur (taninan|serbest|standart), yazilabilir, neden}."""
    entity = tablo
    out = []
    for i in range(ncol):
        if i == anahtar_sutun:
            continue
        h = basliklar[i] if i < len(basliklar) else ""
        w = _norm_words(h)
        secim = override.get(i)
        d = {"sutun": i, "baslik": h, "alan": None, "tur": None, "yazilabilir": False, "neden": None}
        if secim == "atla":
            d["neden"] = "kullanıcı atladı"
        elif secim and secim != "serbest":
            if tablo == "purchase_orders" and secim in SIPARIS_SUTUNLARI:
                d.update(alan=SIPARIS_SUTUNLARI[secim], tur="standart", yazilabilir=True)
            elif tablo == "suppliers":
                if secim in TEDARIKCI_ALANLARI and secim != HEDEFLER[anahtar_tur]["sutun"]:
                    d.update(alan=secim, tur="standart", yazilabilir=True)
                else:
                    d["neden"] = f"'{secim}' tedarikçide yazılabilir alan değil"
            elif secim in RECOGNIZED_FIELDS and RECOGNIZED_FIELDS[secim]["entity"] == entity:
                d.update(alan=secim, tur="taninan", yazilabilir=True)
            else:
                d["neden"] = f"'{secim}' {ENTITY_ETIKET[entity]} düzeyinde tanınan alan değil"
        elif secim == "serbest":
            if tablo == "suppliers":
                d["neden"] = "tedarikçi tablosunda serbest alan (extra) yok — şema kararı gerekir"
            elif not w:
                d["neden"] = "başlıksız sütun serbest alan olamaz"
            else:
                d.update(tur="serbest", yazilabilir=True)
        elif not w:
            d["neden"] = "başlıksız sütun — alanı elle seçin"
        elif _eslesir(h, AD_TAKMA.get(tablo, [])):
            d["neden"] = "kaydın adı zenginleştirmeyle değişmez (sonraki içe aktarmalar adla eşleşir)"
        elif tablo == "suppliers":
            hit = next((k for k, v in TEDARIKCI_ALANLARI.items()
                        if k != HEDEFLER[anahtar_tur]["sutun"] and _eslesir(h, v["takma"])), None)
            if hit:
                d.update(alan=hit, tur="standart", yazilabilir=True)
            else:
                d["neden"] = "tedarikçi tablosunda serbest alan (extra) yok — şema kararı gerekir"
        else:
            hit = next((k for k in RECOGNIZED_FIELDS
                        if any(_recognized_match(w, a) for a in _RECOGNIZED_ALIASES.get(k, []))), None)
            if hit and tablo == "purchase_orders" and hit in SIPARIS_SUTUNLARI:
                d.update(alan=SIPARIS_SUTUNLARI[hit], tur="standart", yazilabilir=True)
            elif hit and RECOGNIZED_FIELDS[hit]["entity"] == entity:
                d.update(alan=hit, tur="taninan", yazilabilir=True)
            elif hit:
                ent = RECOGNIZED_FIELDS[hit]["entity"]
                d["neden"] = (f"'{RECOGNIZED_FIELDS[hit]['label']}' {ENTITY_ETIKET[ent]} düzeyinde bir alan; "
                              f"{ENTITY_ETIKET[entity]} anahtarıyla yazılamaz (serbest alan olarak yazmak için "
                              f"alanlar ile 'serbest' seçin)")
            else:
                d.update(tur="serbest", yazilabilir=True)
        out.append(d)
    return out


# ─── Eşleşme ────────────────────────────────────────────────────────────────

def _norm_anahtar(s: str) -> str:
    """Yazım farkı normalizasyonu: Türkçe küçük harf + aksan katlama (ı/i, ş/s … — 'ABI' ile 'abi' aynı),
    boşluk ve . - _ / ayraçları atılır."""
    return re.sub(r"[\s.\-_/]+", "", cat_svc.fold(s or ""))


def _metin(v: Any) -> Optional[str]:
    v = _extra_value(v)
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = re.sub(r"\s+", " ", str(v)).strip()
    return s or None


def _ayni(a: Any, b: Any, alan: str) -> bool:
    if a is None or b is None:
        return a is b
    sa, sb = re.sub(r"\s+", " ", str(a)).strip(), re.sub(r"\s+", " ", str(b)).strip()
    if alan in cat_svc.DATA_GROUP_FIELDS:
        return cat_svc.tr_lower(sa) == cat_svc.tr_lower(sb)
    return sa == sb


_KAYNAK_ADI = {cat_svc.SRC_ELLE: "elle", cat_svc.SRC_VERI: "veri", cat_svc.SRC_KOD: "kod",
               cat_svc.SRC_AD_KODU: "kod", cat_svc.SRC_KELIME: "anahtar-kelime", cat_svc.SRC_DIS: "dis"}


def _kayitlar(conn, tablo: str) -> Dict[int, Dict]:
    if tablo == "products":
        sql = "SELECT id, code AS anahtar, name, category_id, extra FROM products"
    elif tablo == "purchase_orders":
        sql = "SELECT id, order_no AS anahtar, company_id, source, extra, buyer FROM purchase_orders"
    else:
        sql = "SELECT id, vkn, supplier_code, country, name FROM suppliers"
    return {r["id"]: dict(r) for r in conn.execute(sql)}


def _varsayilan_karar(kaynak: str) -> str:
    return ESKIYI_KORU if kaynak == "elle" else YENIYI_AL


def _karar(catismada, satir: int, alan: str, kaynak: str) -> str:
    if isinstance(catismada, str):
        return catismada
    if isinstance(catismada, list):
        for k in catismada:
            if int(k.get("satir", -1)) == satir and k.get("alan") in (None, "", alan):
                return k["karar"]
    return _varsayilan_karar(kaynak)


def kapsam_ozeti(conn) -> Dict[str, Any]:
    c = cap_svc.compute(conn)
    alanlar = {f["field"]: {"label": f["label"], "filled": f["filled"], "total": f["total"], "pct": f["pct"]}
               for f in c["basis"]["standard_fields"] + c["fields"]}
    return {"summary": c["summary"],
            "analizler": {a["key"]: {"title": a["title"], "status": a["status"]} for a in c["analyses"]},
            "alanlar": alanlar}


def kapsam_farki(once: Dict, sonra: Dict) -> Dict[str, Any]:
    acilan = [{"key": k, "title": v["title"], "once": once["analizler"].get(k, {}).get("status"),
               "sonra": v["status"]}
              for k, v in sonra["analizler"].items() if once["analizler"].get(k, {}).get("status") != v["status"]]
    alan = [{"field": k, "label": v["label"], "once_pct": once["alanlar"].get(k, {}).get("pct"),
             "sonra_pct": v["pct"], "once_filled": once["alanlar"].get(k, {}).get("filled"),
             "sonra_filled": v["filled"]}
            for k, v in sonra["alanlar"].items()
            if once["alanlar"].get(k, {}).get("filled") != v["filled"]]
    return {"once": once["summary"], "sonra": sonra["summary"], "degisen_analizler": acilan,
            "degisen_alanlar": alan}


def calistir(conn, kaynak, *, kaynak_parametreleri: Optional[Dict] = None, anahtar_tur: Optional[str] = None,
             anahtar_sutun: Optional[int] = None, alanlar: Optional[Dict[Any, str]] = None,
             catismada=None, oneri_kabul=None, yaz: bool = False, kapsam: bool = True) -> Dict[str, Any]:
    """Zenginleştirmeyi hesaplar; `yaz=True` ise AÇIK işlemin (conn) içine yazar — COMMIT/ROLLBACK çağıranın.
    `kapsam=True`: yazılanlardan sonra (ürün grubu yazıldıysa kategoriler aynı işlemde yeniden
    hesaplanarak) capabilities önce/sonra ölçülür. Önizlemede çağıran ROLLBACK yapar → iz kalmaz.
    oneri_kabul: True (tüm yazım farkı önerileri) | [satır no] | None."""
    if catismada not in (None, *KARARLAR) and not isinstance(catismada, list):
        raise ZenginlestirmeHatasi("catismada: 'yeniyi_al' | 'eskiyi_koru' | satır listesi olmalı")
    if isinstance(catismada, list):
        for k in catismada:
            if not isinstance(k, dict) or k.get("karar") not in KARARLAR or not isinstance(k.get("satir"), int):
                raise ZenginlestirmeHatasi("satır bazlı karar: {satir: int, alan?: str, karar: yeniyi_al|eskiyi_koru}")

    okuma = kaynak.oku(kaynak_parametreleri)
    basliklar, satirlar = okuma
    rows = list(satirlar)
    if okuma.bos:
        raise ZenginlestirmeHatasi("Yapıştırma boş")
    ncol = max([len(basliklar)] + [len(r) for r in rows])
    if anahtar_tur is None or anahtar_sutun is None:
        oneri = anahtar_oner(basliklar)
        if oneri is None:
            raise ZenginlestirmeHatasi("Anahtar sütun tanınmadı — anahtar_tur ve anahtar_sutun verin "
                                       f"(türler: {', '.join(HEDEFLER)})")
        anahtar_tur = anahtar_tur or oneri[0]
        anahtar_sutun = oneri[1] if anahtar_sutun is None else anahtar_sutun
    if anahtar_tur not in HEDEFLER:
        raise ZenginlestirmeHatasi(f"Geçersiz anahtar türü. Seçenekler: {list(HEDEFLER)}")
    if not (0 <= int(anahtar_sutun) < ncol):
        raise ZenginlestirmeHatasi("anahtar_sutun yapıştırmanın dışında")
    anahtar_sutun = int(anahtar_sutun)
    hedef = HEDEFLER[anahtar_tur]
    tablo = hedef["tablo"]
    override = {int(k): v for k, v in (alanlar or {}).items()}
    plan_alan = _alan_plani(tablo, anahtar_tur, anahtar_sutun, basliklar, ncol, override)
    yazilir = [d for d in plan_alan if d["yazilabilir"]]
    if not yazilir:
        raise ZenginlestirmeHatasi("Yazılabilir bilgi sütunu yok", )

    # serbest alan anahtarları (B1 kuralı: aynı başlık aynı anahtar, çakışmada _2)
    xplan = ExtraPlan()
    serbest = [(d["sutun"], d["baslik"].strip()) for d in yazilir if d["tur"] == "serbest"]
    if serbest:
        for idx, key, label in _resolve_free_keys(conn, tablo, serbest):
            next(d for d in yazilir if d["sutun"] == idx)["alan"] = key
            xplan.add(tablo, key, idx, "raw", label, SRC_SERBEST)
    for d in yazilir:
        if d["tur"] == "taninan":
            spec = RECOGNIZED_FIELDS[d["alan"]]
            xplan.add(tablo, d["alan"], d["sutun"], spec["kind"], spec["label"], SRC_TANINAN)

    # ── yapıştırma satırları → anahtar başına değerler
    anahtarsiz, bos_satir = [], 0
    gruplar: Dict[str, List[Tuple[int, Dict[str, Any]]]] = defaultdict(list)
    for i, r in enumerate(rows):
        row_no = i + okuma.ilk_veri_satiri
        if not any(_metin(c) is not None for c in r):
            bos_satir += 1
            continue
        k = _metin(r[anahtar_sutun] if anahtar_sutun < len(r) else None)
        if k is None:
            anahtarsiz.append(row_no)
            continue
        vals = {}
        for d in yazilir:
            v = _metin(r[d["sutun"]] if d["sutun"] < len(r) else None)
            if v is not None:
                vals[d["alan"]] = v
        gruplar[k].append((row_no, vals))

    ic_celiski, tekrar = [], 0
    girdiler: List[Tuple[int, str, Dict[str, Any]]] = []
    for k, lst in gruplar.items():
        farkli = {tuple(sorted(v.items())) for _, v in lst}
        if len(farkli) > 1:
            ic_celiski.append({"anahtar": k, "satirlar": [n for n, _ in lst]})
            continue
        tekrar += len(lst) - 1
        girdiler.append((lst[0][0], k, lst[0][1]))

    # ── veritabanı kayıtları
    kayit = _kayitlar(conn, tablo)
    col = "anahtar" if tablo != "suppliers" else hedef["sutun"]
    tam: Dict[str, List[int]] = defaultdict(list)
    nrm: Dict[str, set] = defaultdict(set)
    for rid, r in kayit.items():
        v = _metin(r.get(col))
        if v is None:
            continue
        tam[v].append(rid)
        nrm[_norm_anahtar(v)].add(rid)

    kabul_hepsi = oneri_kabul is True
    kabul_satir = set(oneri_kabul) if isinstance(oneri_kabul, list) else set()

    eslesen, eslesmeyen, belirsiz, oneriyle = [], [], [], 0
    atanan: Dict[int, int] = {}
    for row_no, k, vals in girdiler:
        ids = tam.get(k, [])
        if len(ids) > 1:
            belirsiz.append({"satir": row_no, "anahtar": k, "kayit_sayisi": len(ids)})
            continue
        rid, via = (ids[0], None) if ids else (None, None)
        if rid is None:
            aday = nrm.get(_norm_anahtar(k), set())
            oneri = None
            if len(aday) == 1:
                cid = next(iter(aday))
                oneri = {"deger": _metin(kayit[cid].get(col)), "kayit_id": cid}
            if oneri and (kabul_hepsi or row_no in kabul_satir):
                rid, via = oneri["kayit_id"], oneri["deger"]
            else:
                eslesmeyen.append({"satir": row_no, "anahtar": k, "oneri": oneri})
                continue
        if rid in atanan:
            # yalnız yazım farkı önerisiyle olur (tam eşleşmede her kaydın tek anahtarı var): ikisi de yazılmaz
            ic_celiski.append({"anahtar": k, "satirlar": [atanan[rid], row_no],
                               "neden": "iki satır aynı kayda düşüyor (yazım farkı önerisiyle)"})
            onceki = [e for e in eslesen if e[1] == rid]
            eslesen = [e for e in eslesen if e[1] != rid]
            oneriyle -= sum(1 for e in onceki if e[2] != _metin(kayit[rid].get(col)))
            continue
        atanan[rid] = row_no
        if via is not None:
            oneriyle += 1
        eslesen.append((row_no, rid, k, vals))

    # ── kategori durumu (ürün grubu çakışması için)
    kat_src: Dict[int, Tuple[str, Optional[str]]] = {}
    if tablo == "products" and any(a in cat_svc.DATA_GROUP_FIELDS for d in yazilir for a in [d["alan"]]):
        plan = cat_svc.make_plan(conn)
        adlar = {r[0]: r[1] for r in conn.execute("SELECT id, name FROM product_categories")}
        for pid, (_leaf, mcid, src, _c) in plan.final.items():
            cid = mcid if src == cat_svc.SRC_ELLE else kayit.get(pid, {}).get("category_id")
            kat_src[pid] = (_KAYNAK_ADI.get(src, src), adlar.get(cid) if cid else None)

    # ── çakışma + yazım planı
    catisma, doldurulan, ustune, korunan, ayni_sayi = [], 0, 0, 0, 0
    yazim: Dict[int, Dict[str, Any]] = {}
    alt_grup_silinen = 0
    hatalar = []
    for row_no, rid, k, vals in eslesen:
        r = kayit[rid]
        mevcut = _loads(r.get("extra")) if tablo != "suppliers" else {}
        if tablo == "purchase_orders":
            # şema sütunu; boşsa eski serbest alan değeri (Ekip'in gördüğü değer — çakışma ondan sorulur)
            mevcut = {**(mevcut or {}), "buyer": _metin(r.get("buyer")) or _metin((mevcut or {}).get("satinalmaci"))}
        yeni_d = {}
        for alan, yeni in vals.items():
            if tablo == "suppliers":
                eski, kaynak = _metin(r.get(alan)), "veri"
            elif alan == "malzeme_grubu":
                src, kat_adi = kat_src.get(rid, ("veri", None))
                if src == "elle":
                    eski, kaynak = (kat_adi or "(kategorisiz — elle kilit)"), "elle"
                elif _metin(mevcut.get(alan)) is not None:
                    eski, kaynak = _metin(mevcut.get(alan)), "veri"
                elif kat_adi:
                    eski, kaynak = kat_adi, src
                else:
                    eski, kaynak = None, None
            elif alan == "alt_grup":
                # malzeme_grubu ile AYNI kural: elle kilitli üründe alt grup boş olsa da çakışmadır
                # (varsayılan eskiyi_koru) — kilitli ürünün grup bilgisi sessizce değişmez
                if kat_src.get(rid, ("",))[0] == "elle":
                    eski, kaynak = (_metin(mevcut.get(alan)) or "(boş — elle kilitli ürün)"), "elle"
                else:
                    eski, kaynak = _metin(mevcut.get(alan)), "veri"
            else:
                eski, kaynak = _metin(mevcut.get(alan)), "veri"
            if eski is None:
                yeni_d[alan] = yeni
                doldurulan += 1
                continue
            if _ayni(eski, yeni, alan):
                ayni_sayi += 1
                continue
            karar = _karar(catismada, row_no, alan, kaynak)
            if len(catisma) < LISTE_TAVANI:
                catisma.append({"satir": row_no, "anahtar": k, "kayit_id": rid, "alan": alan, "eski": eski,
                                "yeni": yeni, "kaynak": kaynak, "varsayilan": _varsayilan_karar(kaynak),
                                "karar": karar})
            if karar == YENIYI_AL:
                yeni_d[alan] = yeni
                ustune += 1
            else:
                korunan += 1
        if not yeni_d:
            continue
        if tablo == "suppliers":
            # VKN şemada UNIQUE; tedarikçi kodu anahtar olarak kullanılır → ikisi de başka kayıtta olamaz
            for f, etiket in (("vkn", "VKN"), ("supplier_code", "Tedarikçi kodu")):
                if f not in yeni_d:
                    continue
                sahibi = [i for i, x in kayit.items() if i != rid and _metin(x.get(f)) == yeni_d[f]]
                if sahibi or any(y.get(f) == yeni_d[f] for y in yazim.values()):
                    hatalar.append({"satir": row_no, "hata": f"{etiket} {yeni_d[f]} başka bir tedarikçide var"})
                    yeni_d.pop(f)
            if not yeni_d:
                continue
        if tablo == "products" and "malzeme_grubu" in yeni_d and "alt_grup" not in yeni_d \
                and _metin(mevcut.get("alt_grup")) is not None:
            alt_grup_silinen += 1
        yazim[rid] = yeni_d

    kapsam_once = kapsam_ozeti(conn) if kapsam else None
    degisen_kayit = 0
    if yaz:
        for rid, yeni_d in yazim.items():
            if tablo == "suppliers":
                sets = ", ".join(f"{a}=?" for a in yeni_d)
                conn.execute(f"UPDATE suppliers SET {sets} WHERE id=?", list(yeni_d.values()) + [rid])
                degisen_kayit += 1
            else:
                sutun_d = {a: x for a, x in yeni_d.items() if tablo == "purchase_orders" and a in SIPARIS_SUTUNLARI}
                extra_d = {a: x for a, x in yeni_d.items() if a not in sutun_d}
                degisti = False
                if sutun_d:
                    sets = ", ".join(f"{a}=?" for a in sutun_d)
                    conn.execute(f"UPDATE purchase_orders SET {sets} WHERE id=?", list(sutun_d.values()) + [rid])
                    degisti = True
                if extra_d:
                    old = kayit[rid].get("extra")
                    merged = _merge_extra(old, extra_d)
                    if merged != old:
                        conn.execute(f"UPDATE {tablo} SET extra=? WHERE id=?", (merged, rid))
                        degisti = True
                    xplan.count(extra_d)
                degisen_kayit += degisti
        if tablo != "suppliers":
            _write_registry(conn, xplan)
        elif any("vkn" in y for y in yazim.values()):     # Tur 80-A: grup işareti VKN'den türer; işlem sonunda bir kez
            grup_vkn.isaretle(conn)
    else:
        degisen_kayit = len(yazim)

    grup_yazildi = tablo == "products" and any(
        a in y for y in yazim.values() for a in cat_svc.DATA_GROUP_FIELDS)
    kapsam_sonuc = None
    if kapsam:
        if yaz:
            kat = None
            if grup_yazildi:
                try:
                    kat = cat_svc.apply(conn)
                except cat_svc.StateError as e:
                    kat = {"error": str(e)}
            kapsam_sonuc = kapsam_farki(kapsam_once, kapsam_ozeti(conn))
            kapsam_sonuc["kategori_yeniden_hesap"] = (
                {k: kat[k] for k in ("by_source", "uncategorized", "products_changed")} if kat and
                "error" not in kat else kat)
        else:
            kapsam_sonuc = {"once": kapsam_once}

    eslesen_sayi = len(eslesen)
    anahtar_sayi = len(gruplar)
    return {
        "anahtar": {"tur": anahtar_tur, "sutun": anahtar_sutun, "baslik": basliklar[anahtar_sutun]
                    if anahtar_sutun < len(basliklar) else "", "hedef": tablo, "etiket": hedef["etiket"]},
        "alanlar": plan_alan,
        "satir": len(rows),
        "bos_satir": bos_satir,
        "anahtarsiz": {"sayi": len(anahtarsiz), "satirlar": anahtarsiz[:LISTE_TAVANI]},
        "farkli_anahtar": anahtar_sayi,
        "tekrar_eden_ayni_satir": tekrar,
        "eslesen": eslesen_sayi,
        "eslesen_oneriyle": oneriyle,
        "eslesme_orani_pct": round(eslesen_sayi * 100.0 / anahtar_sayi, 2) if anahtar_sayi else None,
        "eslesmeyen": {"sayi": len(eslesmeyen), "oneri_olan": sum(1 for e in eslesmeyen if e["oneri"]),
                       "liste": eslesmeyen[:LISTE_TAVANI]},
        "belirsiz": {"sayi": len(belirsiz), "liste": belirsiz[:LISTE_TAVANI]},
        "ic_celiski": {"sayi": len(ic_celiski), "liste": ic_celiski[:LISTE_TAVANI]},
        "catisma": {"sayi": ustune + korunan, "yeniyi_alan": ustune, "eskiyi_koruyan": korunan,
                    "liste": catisma},
        "doldurulan_alan": doldurulan,
        "ayni_deger": ayni_sayi,
        "alt_grup_silinecek": alt_grup_silinen,
        "degisecek_kayit": len(yazim),
        "degisen_kayit": degisen_kayit if yaz else 0,
        "hatalar": hatalar,
        "grup_yazildi": grup_yazildi,
        "kapsam": kapsam_sonuc,
        "uyarilar": okuma.uyarilar,
        "catisma_kurali": "varsayılan: 'elle' kaynaklı eski değer korunur, diğerlerinde yeni değer alınır",
    }


def kayit_ozeti(sonuc: Dict[str, Any]) -> Dict[str, Any]:
    """Yükleme kaydına (import_runs.kalite) giren özet — liste yok, yalnız sayılar."""
    return {k: sonuc[k] for k in ("satir", "farkli_anahtar", "eslesen", "eslesen_oneriyle", "eslesme_orani_pct",
                                  "doldurulan_alan", "ayni_deger", "alt_grup_silinecek", "degisecek_kayit")} | {
        "anahtar": {k: sonuc["anahtar"][k] for k in ("tur", "hedef", "baslik")},
        "eslesmeyen": sonuc["eslesmeyen"]["sayi"], "belirsiz": sonuc["belirsiz"]["sayi"],
        "ic_celiski": sonuc["ic_celiski"]["sayi"], "anahtarsiz": sonuc["anahtarsiz"]["sayi"],
        "catisma": {k: sonuc["catisma"][k] for k in ("sayi", "yeniyi_alan", "eskiyi_koruyan")},
        "alanlar": [d["alan"] for d in sonuc["alanlar"] if d["yazilabilir"]],
        "hata": len(sonuc["hatalar"]),
    }
