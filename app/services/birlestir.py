"""Mevcut çift kayıtları birleştirme aracı (Tur 13 T13M) — firma ve tedarikçi.

Kullanım:  python -m app.services.birlestir --db <yol> [--uygula] [--json] [--gunluk-dizin <dizin>]
Varsayılan KURU: veritabanı salt-okur açılır, belleğe kopyalanır, tüm işlem kopyada yapılıp atılır — dosyaya HİÇBİR
şey yazılmaz; çıktı = plan. `--uygula`: tek işlem (transaction); herhangi bir hata / yabancı anahtar ihlali → geri al.

GENEL KURALLAR (müşteri verisinden bağımsız; bugünkü küme sayılarına göre yazılmadı):
- Küme = kimlik anahtarı eşit kayıtlar (app.services.kimlik TEK KAYNAK; bulanık eşleşme YOK).
    Firma:     numara_anahtari(kod) eşit. Kümede ad_anahtari(ad) farklıysa → birleştirilmez, raporlanır.
    Tedarikçi: ad_anahtari(ad) eşit. Kümede birden çok farklı DOLU VKN ya da birden çok farklı DOLU tedarikçi kodu
               varsa → birleştirilmez (ayrı hesap olabilir; seçim insanın), raporlanır.
- Kalan kayıt:
    Firma:     en son içe aktarmanın yazdığı kod (import_run_id damgalı satırlar → import_runs.ts) — gelecek yüklemeler
               birebir eşleşsin. Belirlenemez / eşitse en çok siparişli; o da eşitse en küçük id.
    Tedarikçi: VKN'li olan (birden çoksa en çok siparişli); VKN yoksa en çok siparişli; eşitse en küçük id. Kalanın BOŞ
               VKN / kod alanı kümedekilerden doldurulur; dolu alan üzerine yazılmaz.
- Referans taraması: şemadaki HER tablo sqlite_master'dan taranır (bildirilmiş yabancı anahtar + adı company_id /
  supplier_id olan sütun + entity_type/entity_id çok biçimli bağ). Kimliği metin/JSON içinde anan bilinen sütunlar
  (kayıtlı görünüm, kayıtlı rapor, bulgu kapsamı, sütun yetkisi, kod sözlüğü) taşınmaz: birleşen kaydı anıyorsa küme
  birleştirilmez (anahtar karması / kod metni sessizce değişmesin). Adı referans kokan ama tanınmayan dolu sütun →
  UYGULAMA DURUR (yeni şema aracın bilgisi dışında kalmasın).
- Çakışma (UNIQUE ihlali): taşınan satırın benzersiz anahtarı kalan tarafta başka satıra düşerse içerik karşılaştırılır
  (kimlik, taşınan sütun ve import_run_id hariç tüm sütunlar + CASCADE çocuk satırları çoklu küme olarak). Aynıysa
  birleşen taraftaki çift silinir (tam içeriği günlükte); FARKLIYSA küme birleştirilmez (sessiz seçim yok).
- Firma yetkisi: bir kullanıcı kümedeki firmaların bir kısmına yetkiliyse (hepsine değil) birleştirme yetkisini
  GENİŞLETİR → küme birleştirilmez, raporlanır. Hepsine yetkiliyse kullanıcı birleşme sonrası aynı veriyi görür.
- Teklif grupları (quotes; TeklifYenileme anahtarı rfq_no + internal_req_no + firma + tedarikçi + ürün): tedarikçi /
  firma birleşince iki grup tek gruba düşebilir. Grup = satırlarının birleşimi (satır silinmez, teklifte UNIQUE yok);
  sonraki içe aktarma iki yazımı da aynı kalan kimliğe çözer (birebir yoksa anahtar) → aynı gruba yazar. Düşen grup
  sayısı ve grup içi tam aynı satır çifti raporlanır.
- Tesis (Tur 77): firma birleşince aynı anahtarlı iki tesis tek tesise iner (açıklama, panel adı, tarih farkı engel değil;
  kalanın dolu değeri kalır, boşsa gelenin dolusu alınır). Tesis başvuruları yabancı anahtarsızdır: `tesis_id` taşıyan her
  tablo kalan tesise taşınır, başlıklar kalemden yeniden türer. Geri alma eski tesisi aynı kimlikle ve başvurularıyla döndürür.
- Geri dönüş: `<gunluk-dizin>/birlestirme-<ts>.json` — kalan ← birleşenler (tam satır), taşınan satır kimlikleri
  (tablo.sütun başına), silinen çiftlerin ve çocuklarının tam içeriği, doldurulan alanların önceki değeri."""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from collections import Counter
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from app.database import DAMGALI_ESLEME_TABLOLARI
from app.services import grup_vkn
from app.services import tesis as tesis_cekirdek
from app.services.kimlik import ad_anahtari, kimlik_vkn, numara_anahtari

VARLIKLAR = {"firma": "companies", "tedarikci": "suppliers", "urun": "products"}
# Ürün (Tur 14E): otomatik küme YOK (ürün kodu farklı yazım kimlik değildir) — yalnız Veri düzeltme merkezinde
# kullanıcının seçtiği küme `kume_birlestir` ile birleşir. CLI (`birlestir`) yalnız firma/tedarikçi kümeler.
_AD_SUTUN = {"companies": "company_id", "suppliers": "supplier_id", "products": "product_id"}
_COK_BICIM = {"companies": ("company",), "suppliers": ("supplier",), "products": ("product",)}   # entity_type değerleri
# Birleşince kalanın BOŞ alanı birleşenden doldurulur (dolu alan üzerine yazılmaz)
_DOLDUR = {"suppliers": ("vkn", "supplier_code"), "products": ("code",)}


def _dolu(alan: str, v):
    """Doldurma alanının kimlik anahtarı (boşsa None). VKN yalnız GEÇERLİYSE dolu (KPI H1, `kimlik.kimlik_vkn`):
    yer tutucu VKN kalana yazılmaz, kalandaki yer tutucu geçerli VKN ile değişir."""
    return numara_anahtari(kimlik_vkn(v) if alan == "vkn" else v)
# Kayıtlı liste (Tur 14B) türü — liste kalemi kayıt kimliğini yabancı anahtarsız taşır; birleşince kalana taşınır
_LISTE_TURU = {"suppliers": "tedarikci", "products": "urun"}
_META = {"import_run_id"}            # içerik karşılaştırmasında sayılmayan damga sütunu

# Kimliği METİN içinde anan bilinen sütunlar (taşınmaz; anıyorsa küme atlanır). tablo → (sütun, alan sütunu)
METIN_REF = {
    "saved_views": ("state", None),
    "saved_reports": ("definition", None),
    "finding_state": ("kapsam", None),
    "user_field_rules": ("value", "field"),
    "access_profile_rules": ("value", "field"),       # Tur 32-A: profil değer kuralı (user_field_rules ile aynı anlam)
    "code_dictionary": ("code", "field"),
}
# Adı referans kokan ama referans OLMAYAN sütunlar (gerekçeli)
REF_DEGIL = {
    ("users", "all_companies"): "tüm firmalar bayrağı (0/1)",
    ("access_profiles", "tum_firmalar"): "profilin tüm firmalar bayrağı (0/1)",
    ("suppliers", "supplier_code"): "tedarikçinin kendi kodu",
    ("quotes", "supplier_vkn"): "teklif satırındaki ham VKN metni (Tur 13; kimlik değil, supplier_id taşır)",
    ("quotes", "product_code"): "teklif satırındaki ham ürün kodu metni (Tur 13; kimlik değil, product_id taşır)",
    ("requisition_items", "product_code"): "talep kalemindeki ham ürün kodu metni (product_id taşır)",
    ("requisition_items", "product_name"): "talep kalemindeki ham ürün adı metni (product_id taşır)",
}
_REF_KOKU = re.compile(r"(compan|suppl|firma|tedarik|product|urun)", re.I)


class Atla(Exception):
    """Küme birleştirilmez — neden kullanıcıya raporlanır."""


class Dur(Exception):
    """Araç güvenle çalışamaz (tanınmayan referans, bütünlük hatası) — hiçbir şey yazılmaz."""


# ── Şema taraması ────────────────────────────────────────────────────────────


def _tablolar(conn) -> List[str]:
    return [r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]


def _sutunlar(conn, t: str) -> List[Tuple[str, int]]:
    """(ad, pk sırası) — PRAGMA table_info."""
    return [(r[1], r[5]) for r in conn.execute(f'PRAGMA table_info("{t}")')]


def _rowid_pk(conn, t: str) -> Optional[str]:
    """INTEGER PRIMARY KEY (rowid takma adı) sütunu; yoksa None."""
    pk = [r for r in conn.execute(f'PRAGMA table_info("{t}")') if r[5]]
    if len(pk) == 1 and (pk[0][2] or "").upper() == "INTEGER":
        return pk[0][1]
    return None


def _benzersizler(conn, t: str) -> List[List[str]]:
    out = []
    for r in conn.execute(f'PRAGMA index_list("{t}")'):
        if r[2]:
            out.append([c[2] for c in conn.execute(f'PRAGMA index_info("{r[1]}")')])
    return out


def referans_tara(conn) -> Dict[str, Any]:
    """Şemadaki her tablo için firma/tedarikçi referanslarını bulur. Dönen:
    {"companies": [ref…], "suppliers": [ref…], "metin": [...], "tanınmayan": [...], "taranan_tablo": n}
    ref = {"tablo", "sutun", "neden", "kosul" (entity_type değerleri ya da None), "benzersiz": [[sütunlar]…]}."""
    refs: Dict[str, List[Dict[str, Any]]] = {h: [] for h in _AD_SUTUN}
    tablolar = _tablolar(conn)
    taninan = set(REF_DEGIL)
    for t in tablolar:
        cols = [c for c, _ in _sutunlar(conn, t)]
        uniq = _benzersizler(conn, t)
        bulunan: Dict[Tuple[str, str], str] = {}
        for fk in conn.execute(f'PRAGMA foreign_key_list("{t}")'):
            if fk[2] in refs:
                bulunan[(fk[2], fk[3])] = "yabancı anahtar"
        for hedef, ad in _AD_SUTUN.items():
            if ad in cols and (hedef, ad) not in bulunan and t != hedef:
                bulunan[(hedef, ad)] = "sütun adı"
        for (hedef, sutun), neden in bulunan.items():
            refs[hedef].append({"tablo": t, "sutun": sutun, "neden": neden, "kosul": None,
                                "benzersiz": [u for u in uniq if sutun in u]})
            taninan.add((t, sutun))
        if "entity_type" in cols and "entity_id" in cols:
            for hedef, turler in _COK_BICIM.items():
                refs[hedef].append({"tablo": t, "sutun": "entity_id", "neden": "çok biçimli (entity_type)",
                                    "kosul": list(turler), "benzersiz": [u for u in uniq if "entity_id" in u]})
            taninan.update({(t, "entity_id"), (t, "entity_type")})
    metin = []
    for t, (sutun, alan) in METIN_REF.items():
        if t in tablolar:
            metin.append({"tablo": t, "sutun": sutun, "alan_sutunu": alan})
            taninan.add((t, sutun))
            if alan:
                taninan.add((t, alan))
    tanimayan = []
    for t in tablolar:
        if t in refs:           # companies / suppliers kendi sütunları
            continue
        for c, _ in _sutunlar(conn, t):
            if (t, c) in taninan or not _REF_KOKU.search(c):
                continue
            dolu = conn.execute(f'SELECT COUNT(*) FROM "{t}" WHERE "{c}" IS NOT NULL').fetchone()[0]
            tanimayan.append({"tablo": t, "sutun": c, "dolu": dolu})
    return {**refs, "metin": metin,
            "tanınmayan": tanimayan, "taranan_tablo": len(tablolar)}


# ── Küme bulma ───────────────────────────────────────────────────────────────


def _siparis_sayilari(conn, sutun: str) -> Counter:
    if "purchase_orders" not in _tablolar(conn):
        return Counter()
    return Counter(dict(conn.execute(
        f"SELECT {sutun}, COUNT(*) FROM purchase_orders WHERE {sutun} IS NOT NULL GROUP BY {sutun}").fetchall()))


def _son_yukleme(conn, refs) -> Dict[int, Tuple[str, int]]:
    """Firma id → (import_runs.ts, run id) — firmayı anan satırları en son yazan yükleme."""
    if "import_runs" not in _tablolar(conn):
        return {}
    out: Dict[int, Tuple[str, int]] = {}
    for ref in refs:
        t, s = ref["tablo"], ref["sutun"]
        # Tur 82: eşleme tablosunun damgası "firmanın verisini yazan yükleme" değildir
        if ref["kosul"] or t in DAMGALI_ESLEME_TABLOLARI or "import_run_id" not in [c for c, _ in _sutunlar(conn, t)]:
            continue
        for cid, ts, rid in conn.execute(
                f'SELECT x."{s}", r.ts, r.id FROM "{t}" x JOIN import_runs r ON r.id = x.import_run_id '
                f'WHERE x."{s}" IS NOT NULL'):
            k = (ts or "", rid)
            if cid not in out or k > out[cid]:
                out[cid] = k
    return out


def firma_kumeleri(conn, refs) -> List[Dict[str, Any]]:
    rows = [dict(zip(("id", "code", "name"), r)) for r in conn.execute("SELECT id, code, name FROM companies")]
    gruplar: Dict[str, List[Dict]] = {}
    for r in rows:
        k = numara_anahtari(r["code"])
        if k is not None:
            gruplar.setdefault(k, []).append(r)
    sip = _siparis_sayilari(conn, "company_id")
    son = _son_yukleme(conn, refs)
    out = []
    for k, uyeler in sorted(gruplar.items()):
        if len(uyeler) < 2:
            continue
        uyeler.sort(key=lambda r: r["id"])
        kume = {"varlik": "firma", "anahtar": k, "uyeler": uyeler, "atla": None}
        if len({ad_anahtari(u["name"]) for u in uyeler}) > 1:
            kume["atla"] = "adlar farklı (ad anahtarı eşit değil)"
            out.append(kume)
            continue
        damgali = [u for u in uyeler if u["id"] in son]
        en_son = max((son[u["id"]] for u in damgali), default=None)
        adaylar = [u for u in damgali if son[u["id"]] == en_son]
        if len(adaylar) == 1:
            kalan, neden = adaylar[0], f"en son içe aktarma (yükleme #{en_son[1]}, {en_son[0]})"
        else:
            havuz = adaylar or uyeler
            kalan = max(havuz, key=lambda u: (sip[u["id"]], -u["id"]))
            neden = ("en çok siparişli" + (" (en son yükleme birden çok kodu yazdı)" if adaylar else
                                           " (yükleme damgası yok)"))
        kume.update(kalan=kalan, kalan_neden=neden)
        out.append(kume)
    return out


def tedarikci_kumeleri(conn) -> List[Dict[str, Any]]:
    rows = [dict(zip(("id", "vkn", "supplier_code", "name", "country", "is_group_co"), r)) for r in conn.execute(
        "SELECT id, vkn, supplier_code, name, country, is_group_co FROM suppliers")]
    gruplar: Dict[str, List[Dict]] = {}
    for r in rows:
        k = ad_anahtari(r["name"])
        if k is not None:
            gruplar.setdefault(k, []).append(r)
    sip = _siparis_sayilari(conn, "supplier_id")
    out = []
    for k, uyeler in sorted(gruplar.items()):
        if len(uyeler) < 2:
            continue
        uyeler.sort(key=lambda r: r["id"])
        kume = {"varlik": "tedarikci", "anahtar": k, "uyeler": uyeler, "atla": None}
        vknler = {numara_anahtari(kimlik_vkn(u["vkn"])) for u in uyeler} - {None}
        if len(vknler) > 1:
            kume["atla"] = f"farklı dolu VKN ({len(vknler)})"
        else:
            vknli = [u for u in uyeler if numara_anahtari(kimlik_vkn(u["vkn"])) is not None]
            havuz = vknli or uyeler
            kalan = kume["kalan"] = max(havuz, key=lambda u: (sip[u["id"]], -u["id"]))
            kume["kalan_neden"] = ("VKN'li" + (", en çok siparişli" if len(vknli) > 1 else "")) if vknli \
                else "en çok siparişli (VKN yok)"
            atla, kume["not"] = _kod_denetle(uyeler, kalan, "supplier_code", "tedarikçi kodu",
                                             ("country", "is_group_co"))
            if atla:
                kume["atla"] = atla
        out.append(kume)
    return out


def _kod_denetle(uyeler, kalan, kod: str, etiket: str, not_alanlari) -> Tuple[Optional[str], List[str]]:
    """Kod alanı kimlik değildir (tedarikçi kodu: içe aktarma kodla eşleştirmez, yalnız doldurur; ürün birleştirmesi
    zaten FARKLI kodları kullanıcı kararıyla birleştirir): farklı kodlar birleşmeyi engellemez; kalanın kodu korunur,
    birleşenlerin kodu günlükte kalır. Kalanın kodu BOŞSA ve birleşenlerde birden çok farklı kod varsa doldurma seçimi
    belirsiz → küme atlanır (sessiz seçim yok). Dönen: (atlama nedeni ya da None, notlar)."""
    notlar: List[str] = []
    atla = None
    kodlar = {numara_anahtari(u[kod]) for u in uyeler if u["id"] != kalan["id"]} - {None}
    if numara_anahtari(kalan[kod]) is None and len(kodlar) > 1:
        atla = f"kalanın kodu boş, birleşenlerde {len(kodlar)} farklı kod (doldurma belirsiz)"
    elif kodlar - {numara_anahtari(kalan[kod])} and kalan[kod]:
        notlar.append(f"{etiket} farklı: kalan '{kalan[kod]}' korunur; birleşen kod(lar) "
                      + ", ".join(sorted({str(u[kod]) for u in uyeler if u['id'] != kalan['id'] and u[kod]}))
                      + " günlükte")
    for alan in not_alanlari:
        if len({u[alan] for u in uyeler}) > 1:
            notlar.append(f"{alan} farklı: " + ", ".join(sorted({str(u[alan]) for u in uyeler})))
    return atla, notlar


# ── Metin referansı ve yetki denetimi ────────────────────────────────────────


def _yapraklar(o, yol=(), baglam=()):
    """JSON yaprakları: (anahtar yolu, bağlam kelimeleri, değer). `{"alan": "tedarikci", ...}` alt ağacı bağlam taşır."""
    if isinstance(o, dict):
        ek = tuple(str(o[a]) for a in ("alan", "field") if isinstance(o.get(a), str))
        for k, v in o.items():
            yield from _yapraklar(v, yol + (str(k),), baglam + ek)
    elif isinstance(o, list):
        for v in o:
            yield from _yapraklar(v, yol, baglam)
    else:
        yield yol, baglam, o


def _anar(hedef: str, kayit: Dict[str, Any], yol, baglam, v) -> bool:
    """JSON yaprağı birleşen kaydı anıyor mu? Kimlik anahtarı (company_id / supplier_id …) ya da firma / tedarikçi
    bağlamında kod · VKN · ad."""
    if v is None or v == "":
        return False
    kelimeler = " ".join(yol + baglam).lower()
    son = yol[-1].lower() if yol else ""
    if hedef == "companies":
        if son in ("company_id", "firma", "firma_id") and v in (kayit["id"], str(kayit["id"]), kayit["code"]):
            return True
        return ("firma" in kelimeler or "compan" in kelimeler) and son in ("kod", "code") and v == kayit["code"]
    if hedef == "products":
        if son in ("product_id", "urun", "urun_id") and v in (kayit["id"], str(kayit["id"])):
            return True
        return ("urun" in kelimeler or "product" in kelimeler) and son in ("kod", "code") and v == kayit.get("code")
    if son in ("supplier_id", "tedarikci", "tedarikci_id") and v in (kayit["id"], str(kayit["id"])):
        return True
    if "tedarik" in kelimeler or "supplier" in kelimeler:
        s = {"kod": "supplier_code", "code": "supplier_code", "vkn": "vkn", "ad": "name", "name": "name"}.get(son)
        return s is not None and v == kayit.get(s)
    return False


def metin_referanslari(conn, metin_refs, hedef: str, kayit: Dict[str, Any]) -> List[str]:
    """Birleşen kaydı metin/JSON içinde anan satırlar ("tablo#rowid")."""
    hit = []
    for m in metin_refs:
        t, s, alan = m["tablo"], m["sutun"], m["alan_sutunu"]
        secim = f'rowid, "{s}"' + (f', "{alan}"' if alan else "")
        for row in conn.execute(f'SELECT {secim} FROM "{t}" WHERE "{s}" IS NOT NULL'):
            rid, deger = row[0], row[1]
            if alan:                         # alan/değer satırı (sütun yetkisi, kod sözlüğü): alan adı bağlamdır
                f = str(row[2]).lower()
                if hedef == "suppliers" and ("tedarik" in f or "suppl" in f):
                    anan = deger in (str(kayit["id"]),) + tuple(x for x in (kayit.get("supplier_code"), kayit.get("vkn"),
                                                                            kayit.get("name")) if x)
                elif hedef == "companies" and ("firma" in f or "compan" in f):
                    anan = deger in (str(kayit["id"]), kayit["code"])
                elif hedef == "products" and ("urun" in f or "product" in f):
                    anan = deger in (str(kayit["id"]),) + tuple(x for x in (kayit.get("code"), kayit.get("name")) if x)
                else:
                    anan = False
                if anan:
                    hit.append(f"{t}#{rid}")
                continue
            try:
                aday = list(_yapraklar(json.loads(deger)))
            except (TypeError, ValueError):
                continue
            if any(_anar(hedef, kayit, y, b, d) for y, b, d in aday):
                hit.append(f"{t}#{rid}")
    return hit


def kismi_yetki(conn, refs, ids: List[int]) -> List[int]:
    """Kümedeki firmaların bir kısmına (hepsine değil) yetkili kullanıcılar — birleşme yetkiyi genişletirdi."""
    out = set()
    for ref in refs:
        t = ref["tablo"]
        if "user_id" not in [c for c, _ in _sutunlar(conn, t)]:
            continue
        ph = ",".join("?" * len(ids))
        for uid, n in conn.execute(f'SELECT user_id, COUNT(DISTINCT "{ref["sutun"]}") FROM "{t}" '
                                   f'WHERE "{ref["sutun"]}" IN ({ph}) GROUP BY user_id', ids):
            if n < len(ids):
                out.add(uid)
    return sorted(out)


def _atanmamis_kaydi_var(conn, firma: int) -> bool:
    """Firmada `atanmamis` bayrağının açtığı satır var mı: tesisi boş kalem, kalemsiz sipariş, tesisi boş talep başlığı ya
    da kalemi, tesisi boş teklif."""
    for sql in ("SELECT 1 FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
                "WHERE po.company_id=? AND oi.tesis_id IS NULL LIMIT 1",
                "SELECT 1 FROM purchase_orders po WHERE po.company_id=? AND NOT EXISTS "
                "(SELECT 1 FROM order_items oi WHERE oi.order_id = po.id) LIMIT 1",
                "SELECT 1 FROM requisitions WHERE company_id=? AND tesis_id IS NULL LIMIT 1",
                "SELECT 1 FROM requisition_items ri JOIN requisitions r ON r.id = ri.requisition_id "
                "WHERE r.company_id=? AND ri.tesis_id IS NULL LIMIT 1",
                "SELECT 1 FROM quotes WHERE company_id=? AND tesis_id IS NULL LIMIT 1"):
        if conn.execute(sql, (firma,)).fetchone():
            return True
    return False


def kismi_tesis_yetkisi(conn, ids: List[int]) -> List[int]:
    """Tur 77: birleşme kapsamını genişletecek tesis kısıtlı profiller (`kismi_yetki`nin tesis eşi). Birleşince aynı
    anahtarlı tesisler teke iner, tesisi boş kayıtlar ayırt edilemez olur, `tum` ve `atanmamis` bayrağı birleşik firmanın
    tamamına yayılır; profilin önce görmediği tesis ya da tesisi boş kayıt sonra görünecekse küme birleştirilmez.
    Kümedeki hiçbir firmaya izni olmayan profil önce de sonra da görmez (satırları etkisiz, atlanır). İzin kaybı yok:
    tesis izni ve bayraklar kalana taşınır; bayrakları farklı iki satır `_tasi`da "çakışma içerik farklı" ile atlanır."""
    gerekli = {"tesisler", "access_profiles", "access_profile_companies", "access_profile_tesisler",
               "access_profile_tesis_firmalari"}
    if not gerekli <= set(_tablolar(conn)) or "tum_tesisler" not in [c for c, _ in _sutunlar(conn, "access_profiles")]:
        return []
    profiller = conn.execute("SELECT id, tum_firmalar FROM access_profiles "
                             "WHERE tum_tesisler=0 AND builtin IS NOT 'yonetici' ORDER BY id").fetchall()
    if not profiller:
        return []
    ph = ",".join("?" * len(ids))
    tesisler = {r[0]: (r[1], r[2]) for r in conn.execute(
        f"SELECT id, company_id, tesis_anahtari FROM tesisler WHERE company_id IN ({ph})", ids)}
    atanmamis: Dict[int, bool] = {}
    engel = []
    for pid, tum_firmalar in profiller:
        izinli = set(ids) if tum_firmalar else {r[0] for r in conn.execute(
            f"SELECT company_id FROM access_profile_companies WHERE profile_id=? AND company_id IN ({ph})", [pid] + ids)}
        if not izinli:
            continue
        secili = {r[0] for r in conn.execute("SELECT tesis_id FROM access_profile_tesisler WHERE profile_id=?", (pid,))
                  if r[0] in tesisler}
        bayrak = {r[0]: (r[1], r[2]) for r in conn.execute(
            f"SELECT company_id, tum, atanmamis FROM access_profile_tesis_firmalari "
            f"WHERE profile_id=? AND company_id IN ({ph})", [pid] + ids)}
        once_tesis = {t for t, (f, _a) in tesisler.items()
                      if f in izinli and (t in secili or bayrak.get(f, (0, 0))[0])}
        once_bos = {f for f in izinli if any(bayrak.get(f, (0, 0)))}
        sonra_tum = any(b[0] for b in bayrak.values())
        sonra_anahtar = {tesisler[t][1] for t in secili}
        genisler = any((sonra_tum or a in sonra_anahtar) and t not in once_tesis for t, (_f, a) in tesisler.items())
        if not genisler and any(any(b) for b in bayrak.values()):
            for f in ids:
                if f in once_bos:
                    continue
                if f not in atanmamis:
                    atanmamis[f] = _atanmamis_kaydi_var(conn, f)
                genisler = genisler or atanmamis[f]
        if genisler:
            engel.append(pid)
    return engel


# ── Taşıma ───────────────────────────────────────────────────────────────────


def _satir(conn, t: str, rid: int) -> Dict[str, Any]:
    cur = conn.execute(f'SELECT rowid AS __rowid, * FROM "{t}" WHERE rowid=?', (rid,))
    names = [d[0] for d in cur.description]
    r = cur.fetchone()
    return dict(zip(names, r)) if r else {}


def _cocuklar(conn, t: str) -> List[Tuple[str, str]]:
    """t'ye yabancı anahtarla bağlı çocuk tablolar: (çocuk tablo, çocuk sütunu) — yalnız rowid hedefli bağlar."""
    pk = _rowid_pk(conn, t)
    out = []
    for c in _tablolar(conn):
        for fk in conn.execute(f'PRAGMA foreign_key_list("{c}")'):
            if fk[2] == t and (fk[4] is None or fk[4] == pk):
                out.append((c, fk[3]))
    return out


def _cocuk_satirlari(conn, t: str, rid: int) -> Dict[str, List[Dict[str, Any]]]:
    out = {}
    for c, s in _cocuklar(conn, t):
        cur = conn.execute(f'SELECT rowid AS __rowid, * FROM "{c}" WHERE "{s}"=?', (rid,))
        names = [d[0] for d in cur.description]
        out[f"{c}.{s}"] = [dict(zip(names, r)) for r in cur.fetchall()]
    return out


def _icerik(conn, t: str, satir: Dict[str, Any], haric: set) -> Tuple:
    pk = _rowid_pk(conn, t)
    dis = {"__rowid", pk} | haric | _META
    return tuple(sorted((k, repr(v)) for k, v in satir.items() if k not in dis))


def _tesis_dosyadan_mi(s: Dict[str, Any]) -> bool:
    return s.get("tesis_id") is not None and s.get("tesis_kaynak") != "bagli_siparis"


def _ayni_mi(conn, t: str, sutun: str, a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    # Tur 77: türetilmiş tesis satırın içeriği değildir, birleşme sonunda yeniden hesaplanır; birleşmeyi engellemez
    haric = {sutun}
    if not _tesis_dosyadan_mi(a) and not _tesis_dosyadan_mi(b):
        haric |= {"tesis_id", "tesis_durumu", "tesis_kaynak"}
    if _icerik(conn, t, a, haric) != _icerik(conn, t, b, haric):
        return False
    ca, cb = _cocuk_satirlari(conn, t, a["__rowid"]), _cocuk_satirlari(conn, t, b["__rowid"])
    for anahtar in ca:
        c, s = anahtar.split(".", 1)
        if Counter(_icerik(conn, c, r, {s}) for r in ca[anahtar]) != \
                Counter(_icerik(conn, c, r, {s}) for r in cb[anahtar]):
            return False
    return True


def _tasi(conn, ref, kalan_id: int, birlesen_id: int, kayit: Dict[str, Any]) -> None:
    t, s = ref["tablo"], ref["sutun"]
    kosul, prm = "", []
    if ref["kosul"]:
        kosul = f' AND entity_type IN ({",".join("?" * len(ref["kosul"]))})'
        prm = list(ref["kosul"])
    rids = [r[0] for r in conn.execute(f'SELECT rowid FROM "{t}" WHERE "{s}"=?{kosul}', [birlesen_id] + prm)]
    anahtar = f"{t}.{s}"
    tasinan = kayit["tasinan"].setdefault(anahtar, {}).setdefault(str(birlesen_id), [])
    if not rids:
        return
    if not ref["benzersiz"]:
        conn.execute(f'UPDATE "{t}" SET "{s}"=? WHERE "{s}"=?{kosul}', [kalan_id, birlesen_id] + prm)
        tasinan.extend(rids)
        return
    for rid in rids:
        satir = _satir(conn, t, rid)
        cakisan = None
        for uniq in ref["benzersiz"]:
            degerler = [kalan_id if c == s else satir[c] for c in uniq]
            if any(v is None for v in degerler):
                continue                      # SQLite UNIQUE: NULL'lar birbirine eşit sayılmaz
            q = " AND ".join(f'"{c}"=?' for c in uniq)
            r = conn.execute(f'SELECT rowid FROM "{t}" WHERE {q} AND rowid<>?', degerler + [rid]).fetchone()
            if r:
                cakisan = _satir(conn, t, r[0])
                break
        if cakisan is None:
            conn.execute(f'UPDATE "{t}" SET "{s}"=? WHERE rowid=?', (kalan_id, rid))
            tasinan.append(rid)
            continue
        if not _ayni_mi(conn, t, s, satir, cakisan):
            raise Atla(f"çakışma içerik farklı: {t} satır {rid} ↔ {cakisan['__rowid']} (anahtar {uniq})")
        kayit["silinen"].append({"tablo": t, "satir": satir, "cocuklar": _cocuk_satirlari(conn, t, rid),
                                 "esi": cakisan["__rowid"]})
        for c, cs in _cocuklar(conn, t):
            conn.execute(f'DELETE FROM "{c}" WHERE "{cs}"=?', (rid,))
        conn.execute(f'DELETE FROM "{t}" WHERE rowid=?', (rid,))


def _dolu_metin(v) -> bool:
    return v is not None and str(v).strip() != ""


def _parcali_guncelle(conn, t: str, yeni: int, eski: int, rids: List[int]) -> int:
    """Yalnız hâlâ `eski` tesisi gösteren satırlar; dönen güncellenen satır sayısı."""
    say = 0
    for n in range(0, len(rids), 500):
        parca = rids[n:n + 500]
        say += conn.execute(f'UPDATE "{t}" SET tesis_id=? WHERE tesis_id=? AND rowid IN ({",".join("?" * len(parca))})',
                            [yeni, eski] + parca).rowcount
    return say


def _tesis_birlestir(conn, kalan_id: int, birlesen_id: int, kayit: Dict[str, Any]) -> None:
    """Tur 77: birleşen firmanın tesisleri çocuk satırlar taşınmadan ÖNCE kalana iner; böylece çakışan sipariş içerik
    karşılaştırması aynı tesis kimliğini görür. Anahtarı kalanda olmayan tesis firma değiştirir (zincirde sonraki birleşen
    ona iner), olan tesisin başvuruları kalan tesise geçer ve satır silinir. Geri dönüş `tesis_esleme` kaydından."""
    if "tesisler" not in _tablolar(conn):
        return
    tablolar = [t for t in _tablolar(conn) if "tesis_id" in [c for c, _ in _sutunlar(conn, t)]]
    for rid, anahtar in conn.execute("SELECT id, tesis_anahtari FROM tesisler WHERE company_id=? ORDER BY id",
                                     (birlesen_id,)).fetchall():
        r = conn.execute("SELECT id FROM tesisler WHERE company_id=? AND tesis_anahtari=?", (kalan_id, anahtar)).fetchone()
        if r is None:
            conn.execute("UPDATE tesisler SET company_id=? WHERE id=?", (kalan_id, rid))
            kayit["tasinan"].setdefault("tesisler.company_id", {}).setdefault(str(birlesen_id), []).append(rid)
            continue
        kalan_tesis = r[0]
        gelen, kalan = _satir(conn, "tesisler", rid), _satir(conn, "tesisler", kalan_tesis)
        esleme: Dict[str, Any] = {"kalan_tesis": kalan_tesis, "silinen": gelen, "doldurulan": {}, "tasinan": {}, "dusen": []}
        for alan in ("aciklama", "ad_panel"):
            if not _dolu_metin(kalan[alan]) and _dolu_metin(gelen[alan]):
                esleme["doldurulan"][alan] = {"onceki": kalan[alan], "yeni": gelen[alan]}
                conn.execute(f'UPDATE tesisler SET "{alan}"=? WHERE id=?', (gelen[alan], kalan_tesis))
        for t in tablolar:
            rids = [x[0] for x in conn.execute(f'SELECT rowid FROM "{t}" WHERE tesis_id=?', (rid,)).fetchall()]
            tasinan = []
            for x in rids:      # benzersiz dizinli tabloda (profil izni) kalan tesiste zaten olan satır düşer
                if conn.execute(f'UPDATE OR IGNORE "{t}" SET tesis_id=? WHERE rowid=?', (kalan_tesis, x)).rowcount:
                    tasinan.append(x)
                else:
                    esleme["dusen"].append({"tablo": t, "satir": _satir(conn, t, x)})
                    conn.execute(f'DELETE FROM "{t}" WHERE rowid=?', (x,))
            if tasinan:
                esleme["tasinan"][t] = tasinan
        conn.execute("DELETE FROM tesisler WHERE id=?", (rid,))
        kayit.setdefault("tesis_esleme", []).append(esleme)


def _tesis_basliklari(conn, eslemeler: List[Dict[str, Any]]) -> None:
    """Tesisi taşınan başlıklar kalemden yeniden türer (`tesis.basliklari_turet`; silinmiş başlık sessizce atlanır)."""
    for ust, alt, bag, tur in (("purchase_orders", "order_items", "order_id", "siparis"),
                               ("requisitions", "requisition_items", "requisition_id", "talep")):
        ids = {x for e in eslemeler for x in e["tasinan"].get(ust, [])}
        kalem = [x for e in eslemeler for x in e["tasinan"].get(alt, [])]
        for n in range(0, len(kalem), 500):
            parca = kalem[n:n + 500]
            ids.update(r[0] for r in conn.execute(
                f'SELECT "{bag}" FROM "{alt}" WHERE rowid IN ({",".join("?" * len(parca))})', parca))
        if ids:
            tesis_cekirdek.basliklari_turet(conn, ids, tur)


def _liste_tasi(conn, hedef: str, kalan_id: int, birlesen_ids: List[int]) -> Dict[str, List[List[int]]]:
    """Kayıtlı liste kalemleri (Tur 14B; kayit_id yabancı anahtarsız) kalana taşınır. Liste kalanı zaten içeriyorsa
    birleşenin kalemi düşer (aynı kayıt iki kez olmaz). Dönen: {"tasinan": [[liste, birleşen]], "dusen": [[…]]}."""
    out: Dict[str, List[List[int]]] = {"tasinan": [], "dusen": []}
    tur = _LISTE_TURU.get(hedef)
    if tur is None or "kayitli_liste_kalemleri" not in _tablolar(conn):
        return out
    for bid in birlesen_ids:
        for (lid,) in conn.execute(
                "SELECT k.liste_id FROM kayitli_liste_kalemleri k JOIN kayitli_listeler l ON l.id = k.liste_id "
                "WHERE l.tur=? AND k.kayit_id=? ORDER BY k.liste_id", (tur, bid)).fetchall():
            if conn.execute("SELECT 1 FROM kayitli_liste_kalemleri WHERE liste_id=? AND kayit_id=?",
                            (lid, kalan_id)).fetchone():
                conn.execute("DELETE FROM kayitli_liste_kalemleri WHERE liste_id=? AND kayit_id=?", (lid, bid))
                out["dusen"].append([lid, bid])
            else:
                conn.execute("UPDATE kayitli_liste_kalemleri SET kayit_id=? WHERE liste_id=? AND kayit_id=?",
                             (kalan_id, lid, bid))
                out["tasinan"].append([lid, bid])
    return out


# Tur 63-F2 (KAPI kararı 3): kalıcı hariç tutma kuralının ürün hedefi (`hedef_id`, yabancı anahtarsız) birleşince
# KALANA taşınır; ad/kod anlık görüntüsü kalanınkine güncellenir (kayıt eşleşmesi sürer). Kalan için aynı firma
# kapsamında ETKİN kural zaten varsa birleşenin etkin kuralı mükerrer olur → geri alınır (`geri_alan` = birleştirme
# izi; tarihçe kalır). Kalem kuralı (order_items kimliği) ürün birleşmesinde değişmez. Günlük kaydı geri almanın kaynağı.
KURAL_BIRLESTIRME_IZI = "Birleştirme"


def _kural_cakismasi(conn, firma_ids: List[int]) -> Optional[str]:
    """F3 (DOGRULAMA-63F Ş2): firma birleşirken kümedeki İKİ firmada aynı hedefe ETKİN kalıcı kural varsa birleşenin
    kuralı kalana taşınınca kısmi tekil indeks (ux_haric_kural_etkin — ifade indeksi, `_tasi` tanımaz) ihlal olur.
    Sessiz seçim yok: küme birleştirilmez (Atla → SAVEPOINT geri alınır, veri bozulmaz), neden Türkçe. Kullanıcı
    kurallardan birini Ayarlar'dan geri alınca birleşme serbest kalır (geri alınan kural tarihçe olarak taşınır)."""
    if "hesap_haric_kurallari" not in _tablolar(conn):
        return None
    yer = ",".join("?" * len(firma_ids))
    r = conn.execute(f"SELECT duzey, hedef_id, GROUP_CONCAT(id) FROM hesap_haric_kurallari WHERE durum='etkin' "
                     f"AND firma_id IN ({yer}) GROUP BY duzey, hedef_id HAVING COUNT(*) > 1 ORDER BY 1, 2",
                     list(firma_ids)).fetchone()
    if r is None:
        return None
    return (f"iki firmada aynı hedefe ({r[0]} #{r[1]}) etkin kalıcı hariç tutma kuralı var (kural #"
            + " ↔ #".join(sorted(r[2].split(","), key=int)) + ") — birini Ayarlar › Hesap kuralları › Hariç tutma'dan "
            "geri alın, sonra birleştirin")


def _kural_tasi(conn, hedef: str, kalan_id: int, birlesen_ids: List[int]) -> Dict[str, List[List[Any]]]:
    out: Dict[str, List[List[Any]]] = {"tasinan": [], "emekli": []}
    if hedef != "products" or "hesap_haric_kurallari" not in _tablolar(conn):
        return out
    k = conn.execute("SELECT name, code FROM products WHERE id=?", (kalan_id,)).fetchone()
    k_ad, k_kod = (k[0], k[1]) if k else (None, None)
    for bid in birlesen_ids:
        for rid, durum, firma, ad, kod in conn.execute(
                "SELECT id, durum, firma_id, hedef_ad, hedef_kod FROM hesap_haric_kurallari "
                "WHERE duzey='urun' AND hedef_id=? ORDER BY id", (bid,)).fetchall():
            if durum == "etkin" and conn.execute(
                    "SELECT 1 FROM hesap_haric_kurallari WHERE duzey='urun' AND hedef_id=? AND durum='etkin' "
                    "AND COALESCE(firma_id, 0) = COALESCE(?, 0)", (kalan_id, firma)).fetchone():
                conn.execute("UPDATE hesap_haric_kurallari SET durum='geri_alindi', geri_alan=?, "
                             "geri_alma=datetime('now', 'localtime') WHERE id=?",
                             (f"{KURAL_BIRLESTIRME_IZI} (#{kalan_id})", rid))
                out["emekli"].append([rid, bid])
            conn.execute("UPDATE hesap_haric_kurallari SET hedef_id=?, hedef_ad=?, hedef_kod=? WHERE id=?",
                         (kalan_id, k_ad, k_kod, rid))
            out["tasinan"].append([rid, bid, ad, kod])
    return out


# Tur 19B: teklif grup anahtarı `firma_talepAnahtarı_ürün` (routers/quotes.make_key; KEY_SEP "_"). Firma ya da ürün
# birleşince gruptaki kimlik değişir → kayıtlı teklif listesindeki anahtar da aynı işlemde yeni kimliğe taşınır.
_TEKLIF_ANAHTAR_PARCA = {"companies": 0, "products": 2}


def _teklif_anahtar_parcala(k: str):
    try:
        firma, kalan = k.split("_", 1)
        talep, urun = kalan.rsplit("_", 1)
        return [firma, talep, urun]
    except (ValueError, AttributeError):
        return None


def _teklif_liste_tasi(conn, hedef: str, kalan_id: int, birlesen_ids: List[int]) -> Dict[str, List[List[Any]]]:
    """Kayıtlı TEKLİF listesi kalemleri (Tur 19B, `kayitli_liste_anahtarlari`): birleşen firma/ürünü taşıyan grup
    anahtarı kalanın kimliğine yazılır. Liste yeni anahtarı zaten içeriyorsa eski kalem düşer (iki kez olmaz).
    Dönen: {"tasinan": [[liste, eski, yeni]], "dusen": [[liste, eski, yeni]]} — geri almanın kaynağı."""
    out: Dict[str, List[List[Any]]] = {"tasinan": [], "dusen": []}
    i = _TEKLIF_ANAHTAR_PARCA.get(hedef)
    if i is None or not birlesen_ids or "kayitli_liste_anahtarlari" not in _tablolar(conn):
        return out
    birlesen = {str(b) for b in birlesen_ids}
    for lid, eski in conn.execute("SELECT liste_id, anahtar FROM kayitli_liste_anahtarlari ORDER BY liste_id, rowid"
                                  ).fetchall():
        p = _teklif_anahtar_parcala(eski)
        if p is None or p[i] not in birlesen:
            continue
        p[i] = str(kalan_id)
        yeni = "_".join(p)
        if conn.execute("SELECT 1 FROM kayitli_liste_anahtarlari WHERE liste_id=? AND anahtar=?", (lid, yeni)).fetchone():
            conn.execute("DELETE FROM kayitli_liste_anahtarlari WHERE liste_id=? AND anahtar=?", (lid, eski))
            out["dusen"].append([lid, eski, yeni])
        else:
            conn.execute("UPDATE kayitli_liste_anahtarlari SET anahtar=? WHERE liste_id=? AND anahtar=?", (yeni, lid, eski))
            out["tasinan"].append([lid, eski, yeni])
    return out


def _takma_ad_tasi(conn, hedef: str, kalan_id: int, birlesen_ids: List[int]) -> List[List[int]]:
    """Tur 15B: birleşme takma adı (yabancı anahtarsız `kalan_id`) birleşen kayda bağlıysa yeni kalana taşınır — zincir
    birleşmede (A←B, sonra C←A) B'nin yazımı C'ye bağlı kalır. Dönen [[takma ad satırı, önceki kalan]] (geri alma)."""
    tur = _LISTE_TURU.get(hedef)
    if tur is None or not birlesen_ids or "birlesme_takma_adlari" not in _tablolar(conn):
        return []
    ph = ",".join("?" * len(birlesen_ids))
    rows = [[r[0], r[1]] for r in conn.execute(
        f"SELECT id, kalan_id FROM birlesme_takma_adlari WHERE varlik=? AND kalan_id IN ({ph}) ORDER BY id",
        [tur] + list(birlesen_ids))]
    for rid, _ in rows:
        conn.execute("UPDATE birlesme_takma_adlari SET kalan_id=? WHERE id=?", (kalan_id, rid))
    return rows


def _teklif_gruplari(conn) -> Dict[Tuple, List[Tuple]]:
    if "quotes" not in _tablolar(conn):
        return {}
    g: Dict[Tuple, List[Tuple]] = {}
    for r in conn.execute("SELECT rfq_no, internal_req_no, company_id, supplier_id, product_id, id, price, currency,"
                          " quantity, unit, quote_date, notes FROM quotes"):
        g.setdefault(tuple(r[:5]), []).append(tuple(r[5:]))
    return g


def _kume_uygula(conn, tarama, kume) -> Dict[str, Any]:
    hedef = VARLIKLAR[kume["varlik"]]
    kalan = kume["kalan"]
    birlesenler = [u for u in kume["uyeler"] if u["id"] != kalan["id"]]
    ids = [u["id"] for u in kume["uyeler"]]
    kayit: Dict[str, Any] = {"varlik": kume["varlik"], "anahtar": kume["anahtar"], "kalan_neden": kume["kalan_neden"],
                             "kalan": _satir(conn, hedef, kalan["id"]),
                             "birlesenler": [_satir(conn, hedef, u["id"]) for u in birlesenler],
                             "tasinan": {}, "silinen": [], "doldurulan": {}, "not": kume.get("not", [])}
    for u in birlesenler:
        anan = metin_referanslari(conn, tarama["metin"], hedef, u)
        if anan:
            raise Atla(f"birleşen kayıt (id {u['id']}) metin içinde anılıyor: " + ", ".join(anan[:5]))
    if hedef == "companies":
        kismi = kismi_yetki(conn, tarama[hedef], ids)
        if kismi:
            raise Atla(f"kısmi firma yetkisi (kullanıcı {kismi}) — birleşme yetkiyi genişletirdi")
        kismi_profil = sorted(r[0] for r in conn.execute(     # profil satırı `user_id` taşımaz, kismi_yetki görmez
            "SELECT profile_id FROM access_profile_companies WHERE company_id IN (" + ",".join("?" * len(ids)) + ") "
            "GROUP BY profile_id HAVING COUNT(DISTINCT company_id) < ?", [*ids, len(ids)]))
        if kismi_profil:
            raise Atla(f"kısmi firma yetkisi (profil {kismi_profil}) — birleşme yetkiyi genişletirdi")
        kismi_tesis = kismi_tesis_yetkisi(conn, ids)
        if kismi_tesis:
            raise Atla(f"kısmi tesis yetkisi (profil {kismi_tesis}) — birleşme tesis kapsamını genişletirdi")
        cakisan = _kural_cakismasi(conn, ids)
        if cakisan:
            raise Atla(cakisan)
    gruplar_once = _teklif_gruplari(conn)
    if hedef == "companies":
        for u in birlesenler:
            _tesis_birlestir(conn, kalan["id"], u["id"], kayit)
    for u in birlesenler:
        for ref in tarama[hedef]:
            _tasi(conn, ref, kalan["id"], u["id"], kayit)
    for u in birlesenler:
        conn.execute(f'DELETE FROM "{hedef}" WHERE id=?', (u["id"],))
    if kayit.get("tesis_esleme"):
        _tesis_basliklari(conn, kayit["tesis_esleme"])
    if hedef == "companies":
        tesis_cekirdek.bagli_turet(conn)     # birleşince bağ kurulabilir ya da çok tesisli olabilir
    for alan in _DOLDUR.get(hedef, ()):
        if _dolu(alan, kalan[alan]) is None:     # KPI H1: kalanın yer tutucu VKN'si boş sayılır, geçerliyle dolar
            kaynak = [u for u in sorted(birlesenler, key=lambda u: u["id"]) if _dolu(alan, u[alan])]
            if kaynak:
                kayit["doldurulan"][alan] = {"onceki": kalan[alan], "yeni": kaynak[0][alan],
                                             "kaynak_id": kaynak[0]["id"]}
                conn.execute(f'UPDATE "{hedef}" SET {alan}=? WHERE id=?', (kaynak[0][alan], kalan["id"]))
                if hedef == "suppliers" and alan == "vkn":     # Tur 80-A: grup işareti VKN'den türer
                    grup_vkn.isaretle(conn)
    kayit["liste"] = _liste_tasi(conn, hedef, kalan["id"], [u["id"] for u in birlesenler])
    kayit["takma_ad"] = _takma_ad_tasi(conn, hedef, kalan["id"], [u["id"] for u in birlesenler])
    kayit["teklif_liste"] = _teklif_liste_tasi(conn, hedef, kalan["id"], [u["id"] for u in birlesenler])
    kayit["haric_kural"] = _kural_tasi(conn, hedef, kalan["id"], [u["id"] for u in birlesenler])     # Tur 63-F2
    # Teklif grubu bütünlüğü: satır silinmez → her grup = önceki grupların birleşimi (satır sayısı korunur)
    gruplar_sonra = _teklif_gruplari(conn)
    if gruplar_once and sum(map(len, gruplar_once.values())) != sum(map(len, gruplar_sonra.values())):
        raise Dur("teklif satır sayısı değişti — beklenmeyen durum")
    dusen = sum(1 for g in gruplar_once) - sum(1 for g in gruplar_sonra)
    ayni = 0      # bilgi: birleşen grupta tam aynı (fiyat, para, miktar, birim, tarih, not) satır çifti — silinmez
    for g, rows in gruplar_sonra.items():
        if len(rows) > len(gruplar_once.get(g, ())):
            ayni += sum(n - 1 for n in Counter(r[1:] for r in rows).values() if n > 1)
    kayit["teklif_grubu_birlesen"] = dusen
    kayit["teklif_grup_ici_ayni_satir"] = ayni
    kayit["ozet"] = {k: sum(len(v) for v in d.values()) for k, d in kayit["tasinan"].items()
                     if sum(len(v) for v in d.values())}
    kayit["silinen_cift"] = len(kayit["silinen"])
    return kayit


def birlestir(conn, gunluk_yolu: Optional[str] = None) -> Dict[str, Any]:
    """Çağıran işlem sınırını yönetir (bağlantı açık işlem içinde olmalı). Küme başına SAVEPOINT: atlanan küme
    yaptığı her şeyi geri alır. Dönen plan/günlük sözlüğü."""
    tarama = referans_tara(conn)
    plan: Dict[str, Any] = {"tarama": tarama, "birlesen": [], "atlanan": []}
    if [t for t in tarama["tanınmayan"] if t["dolu"]]:
        raise Dur("tanınmayan dolu referans sütunu: " +
                  ", ".join(f"{t['tablo']}.{t['sutun']}" for t in tarama["tanınmayan"] if t["dolu"]))
    for varlik in ("firma", "tedarikci"):
        kumeler = firma_kumeleri(conn, tarama["companies"]) if varlik == "firma" else tedarikci_kumeleri(conn)
        for kume in kumeler:
            ozet = {"varlik": varlik, "anahtar": kume["anahtar"],
                    "uyeler": [{k: u[k] for k in u} for u in kume["uyeler"]]}
            if kume["atla"]:
                plan["atlanan"].append({**ozet, "neden": kume["atla"]})
                continue
            conn.execute("SAVEPOINT kume")
            try:
                plan["birlesen"].append(_kume_uygula(conn, tarama, kume))
            except Atla as e:
                conn.execute("ROLLBACK TO kume")
                plan["atlanan"].append({**ozet, "neden": str(e)})
            conn.execute("RELEASE kume")
    fk = conn.execute("PRAGMA foreign_key_check").fetchall()
    if fk:
        raise Dur(f"yabancı anahtar ihlali: {fk[:5]}")
    plan["sayilar"] = {
        "firma_kume_birlesen": sum(1 for k in plan["birlesen"] if k["varlik"] == "firma"),
        "tedarikci_kume_birlesen": sum(1 for k in plan["birlesen"] if k["varlik"] == "tedarikci"),
        "silinen_kayit": sum(len(k["birlesenler"]) for k in plan["birlesen"]),
        "silinen_cift": sum(k["silinen_cift"] for k in plan["birlesen"]),
        "teklif_grubu_birlesen": sum(k["teklif_grubu_birlesen"] for k in plan["birlesen"]),
        "atlanan_kume": len(plan["atlanan"]),
    }
    return plan


# ── Kullanıcının seçtiği küme (Tur 14E, Veri düzeltme merkezi) ───────────────
# Otomatik kümelemeden (kimlik anahtarı eşitliği) farklı olarak üyeleri ve kalanı KULLANICI seçer (benzer ad önerisi,
# onaysız birleştirme yok — Mesaj 12 PUAN karar 4). Taşıma, çakışma, metin referansı ve günlük aynı çekirdektir
# (`_kume_uygula`); engel kuralları aynı: tedarikçide birden çok farklı DOLU VKN → birleştirilmez.

_UYE_SQL = {"suppliers": "SELECT id, vkn, supplier_code, name, country, is_group_co FROM suppliers WHERE id IN ({})",
            "products": "SELECT id, code, name, category_id, unit FROM products WHERE id IN ({})"}


def kullanici_kumesi(conn, varlik: str, kalan_id: int, ids: List[int]) -> Dict[str, Any]:
    """Küme sözlüğü (`_kume_uygula` biçimi). `atla` doluysa birleştirilemez (neden kullanıcıya gösterilir)."""
    hedef = VARLIKLAR.get(varlik)
    if hedef not in _UYE_SQL:
        raise Dur(f"bu kayıt türü birleştirilemez: {varlik}")
    ids = sorted({int(i) for i in ids} | {int(kalan_id)})
    if len(ids) < 2:
        raise Atla("birleştirmek için en az iki kayıt gerekir")
    cur = conn.execute(_UYE_SQL[hedef].format(",".join("?" * len(ids))), ids)
    adlar = [d[0] for d in cur.description]
    uyeler = sorted((dict(zip(adlar, r)) for r in cur.fetchall()), key=lambda u: u["id"])
    if len(uyeler) != len(ids):
        raise Atla("kümedeki kayıtlardan biri artık yok (liste yenilenmeli)")
    kalan = next(u for u in uyeler if u["id"] == int(kalan_id))
    kume: Dict[str, Any] = {"varlik": varlik, "anahtar": ad_anahtari(kalan["name"]) or str(kalan["id"]),
                            "uyeler": uyeler, "kalan": kalan, "kalan_neden": "kullanıcı seçti", "atla": None,
                            "not": []}
    if hedef == "suppliers":
        vknler = sorted({numara_anahtari(kimlik_vkn(u["vkn"])) for u in uyeler} - {None})
        if len(vknler) > 1:
            kume["atla"] = f"farklı dolu VKN ({len(vknler)}: {', '.join(vknler)}) — ayrı hesap olabilir"
            return kume
        kume["atla"], kume["not"] = _kod_denetle(uyeler, kalan, "supplier_code", "tedarikçi kodu",
                                                 ("country", "is_group_co"))
    else:
        kume["atla"], kume["not"] = _kod_denetle(uyeler, kalan, "code", "ürün kodu", ("unit", "category_id"))
    return kume


def kume_birlestir(conn, varlik: str, kalan_id: int, ids: List[int]) -> Dict[str, Any]:
    """Kullanıcı kümesini birleştirir. Çağıran işlem sınırını yönetir (açık işlem içinde; kuru önizleme için çağıran
    geri alır). Engel → Atla (hiçbir şey yazılmamış olur); güvensiz durum → Dur. Dönen: günlük kaydı."""
    kume = kullanici_kumesi(conn, varlik, kalan_id, ids)
    if kume["atla"]:
        raise Atla(kume["atla"])
    tarama = referans_tara(conn)
    dolu = [t for t in tarama["tanınmayan"] if t["dolu"]]
    if dolu:
        raise Dur("tanınmayan dolu referans sütunu: " + ", ".join(f"{t['tablo']}.{t['sutun']}" for t in dolu))
    conn.execute("SAVEPOINT kume")
    try:
        kayit = _kume_uygula(conn, tarama, kume)
        fk = conn.execute("PRAGMA foreign_key_check").fetchall()
        if fk:
            raise Dur(f"yabancı anahtar ihlali: {[tuple(r) for r in fk[:5]]}")
    except BaseException:
        conn.execute("ROLLBACK TO kume")
        conn.execute("RELEASE kume")
        raise
    conn.execute("RELEASE kume")
    return kayit


def _ekle(conn, t: str, satir: Dict[str, Any]) -> None:
    cols = [k for k in satir if k != "__rowid"]
    conn.execute(f'INSERT INTO "{t}" ({",".join(chr(34) + c + chr(34) for c in cols)}) '
                 f'VALUES ({",".join("?" * len(cols))})', [satir[c] for c in cols])


def geri_al(conn, kayit: Dict[str, Any]) -> Dict[str, int]:
    """Birleştirme günlüğünden geri dönüş: kalanın doldurulan alanı eski hâline, birleşen kayıtlar AYNI kimlikle geri,
    taşınan satırlar (yalnız hâlâ kalanı gösterenler — sonradan başka yüklemenin değiştirdiği satıra dokunulmaz,
    sayılır) birleşene, silinen çiftler ve çocukları geri, liste kalemleri geri. Çağıran işlem sınırını yönetir."""
    hedef = VARLIKLAR[kayit["varlik"]]
    kalan_id = kayit["kalan"]["id"]
    if not conn.execute(f'SELECT 1 FROM "{hedef}" WHERE id=?', (kalan_id,)).fetchone():
        raise Atla("kalan kayıt artık yok — geri alınamaz")
    for b in kayit["birlesenler"]:
        if conn.execute(f'SELECT 1 FROM "{hedef}" WHERE id=?', (b["id"],)).fetchone():
            raise Atla(f"kayıt kimliği {b['id']} yeniden kullanılmış — geri alınamaz")
    for e in kayit.get("tesis_esleme") or []:
        if conn.execute("SELECT 1 FROM tesisler WHERE id=?", (e["silinen"]["id"],)).fetchone():
            raise Atla(f"tesis kimliği {e['silinen']['id']} yeniden kullanılmış — geri alınamaz")
    sonuc ={"geri_tasinan": 0, "tasinmayan": 0, "geri_eklenen_cift": 0, "liste": 0}
    conn.execute("SAVEPOINT geri")
    try:
        for alan, d in (kayit.get("doldurulan") or {}).items():
            conn.execute(f'UPDATE "{hedef}" SET "{alan}"=? WHERE id=? AND "{alan}" IS ?',
                         (d["onceki"], kalan_id, d["yeni"]))
        for b in kayit["birlesenler"]:
            _ekle(conn, hedef, b)
        for anahtar, d in kayit["tasinan"].items():
            t, s = anahtar.split(".", 1)
            for bid, rids in d.items():
                for n in range(0, len(rids), 500):
                    parca = rids[n:n + 500]
                    c = conn.execute(f'UPDATE "{t}" SET "{s}"=? WHERE "{s}"=? AND rowid IN '
                                     f'({",".join("?" * len(parca))})', [int(bid), kalan_id] + parca).rowcount
                    sonuc["geri_tasinan"] += c
                    sonuc["tasinmayan"] += len(parca) - c
        for sil in kayit["silinen"]:
            _ekle(conn, sil["tablo"], sil["satir"])
            for anahtar, satirlar in sil["cocuklar"].items():
                for r in satirlar:
                    _ekle(conn, anahtar.split(".", 1)[0], r)
            sonuc["geri_eklenen_cift"] += 1
        # Tur 77: eski tesis aynı kimlikle döner. Taşınan satırlardan yalnız hâlâ kalan tesisi gösterenler geri gider
        # (geri eklenen çift satırlar dahil; rowid'leri aynıdır). Ters sıra: zincirde önce sonra birleşen çözülür.
        eslemeler = list(kayit.get("tesis_esleme") or [])
        for e in reversed(eslemeler):
            _ekle(conn, "tesisler", e["silinen"])
            for t, rids in e["tasinan"].items():
                c = _parcali_guncelle(conn, t, e["silinen"]["id"], e["kalan_tesis"], rids)
                sonuc["geri_tasinan"] += c
                sonuc["tasinmayan"] += len(rids) - c
            for d in e["dusen"]:
                _ekle(conn, d["tablo"], d["satir"])
            for alan, d in e["doldurulan"].items():
                conn.execute(f'UPDATE tesisler SET "{alan}"=? WHERE id=? AND "{alan}" IS ?',
                             (d["onceki"], e["kalan_tesis"], d["yeni"]))
        if eslemeler:
            _tesis_basliklari(conn, eslemeler)
        if hedef == "companies":
            tesis_cekirdek.bagli_turet(conn)
        for rid, onceki in kayit.get("takma_ad") or []:        # Tur 15B: zincirle taşınan takma adlar geri
            conn.execute("UPDATE birlesme_takma_adlari SET kalan_id=? WHERE id=? AND kalan_id=?", (onceki, rid, kalan_id))
        liste = kayit.get("liste") or {}
        # Tur 20-D (19D Ş2'nin tamsayı eşi): düşen kalem YALNIZ kalan hâlâ listedeyse geri gelir — kullanıcı birleşik
        # kaydı sonradan listeden çıkardıysa eski kayıtlar dirilmez. Koşul taşınanlar geri dönmeden ÖNCE sınanır (iki
        # birleşenden biri taşınıp öteki düştüyse kalanın kalemi taşınanın geri dönüşüyle kaybolur).
        for lid, bid in liste.get("dusen", []):
            sonuc["liste"] += conn.execute("INSERT OR IGNORE INTO kayitli_liste_kalemleri(liste_id, kayit_id) "
                                           "SELECT ?, ? WHERE EXISTS (SELECT 1 FROM kayitli_liste_kalemleri "
                                           "WHERE liste_id=? AND kayit_id=?)", (lid, bid, lid, kalan_id)).rowcount
        for lid, bid in liste.get("tasinan", []):
            sonuc["liste"] += conn.execute("UPDATE OR IGNORE kayitli_liste_kalemleri SET kayit_id=? "
                                           "WHERE liste_id=? AND kayit_id=?", (bid, lid, kalan_id)).rowcount
        tl = kayit.get("teklif_liste") or {}               # Tur 19B: teklif listesi anahtarları eski hâline
        # Tur 19D (Ş2): düşen kalem YALNIZ birleşik grup hâlâ listedeyse geri gelir — kullanıcı birleşik grubu sonradan
        # çıkardıysa eski grup dirilmez. Koşul taşınanlar geri dönmeden ÖNCE sınanır (iki birleşen tek gruba düştüyse
        # birleşik grubun anahtarı taşınanın geri dönüşüyle kaybolur).
        for lid, eski, yeni in tl.get("dusen", []):
            sonuc["liste"] += conn.execute("INSERT OR IGNORE INTO kayitli_liste_anahtarlari(liste_id, anahtar) "
                                           "SELECT ?, ? WHERE EXISTS (SELECT 1 FROM kayitli_liste_anahtarlari "
                                           "WHERE liste_id=? AND anahtar=?)", (lid, eski, lid, yeni)).rowcount
        for lid, eski, yeni in tl.get("tasinan", []):
            sonuc["liste"] += conn.execute("UPDATE OR IGNORE kayitli_liste_anahtarlari SET anahtar=? "
                                           "WHERE liste_id=? AND anahtar=?", (eski, lid, yeni)).rowcount
        hk = kayit.get("haric_kural") or {}                # Tur 63-F2: kural hedefi birleşene, mükerrer emeklisi etkin
        for rid, bid, ad, kod in hk.get("tasinan", []):
            conn.execute("UPDATE hesap_haric_kurallari SET hedef_id=?, hedef_ad=?, hedef_kod=? WHERE id=? AND hedef_id=?",
                         (bid, ad, kod, rid, kalan_id))
        for rid, _bid in hk.get("emekli", []):
            conn.execute("UPDATE hesap_haric_kurallari SET durum='etkin', geri_alan=NULL, geri_alma=NULL "
                         "WHERE id=? AND durum='geri_alindi' AND geri_alan_id IS NULL AND geri_alan LIKE ?",
                         (rid, f"{KURAL_BIRLESTIRME_IZI} (#%"))
        if hedef == "suppliers":           # Tur 80-A: VKN geri döndü; grup işareti listeden yeniden türer
            grup_vkn.isaretle(conn)
        fk = conn.execute("PRAGMA foreign_key_check").fetchall()
        if fk:
            raise Dur(f"yabancı anahtar ihlali: {[tuple(r) for r in fk[:5]]}")
    except BaseException:
        conn.execute("ROLLBACK TO geri")
        conn.execute("RELEASE geri")
        raise
    conn.execute("RELEASE geri")
    return sonuc


def calistir(db: str, uygula: bool = False, gunluk_dizin: Optional[str] = None) -> Dict[str, Any]:
    """Kuru (varsayılan): salt-okur kaynak → bellek kopyası → işlem → atılır. Uygula: dosyada tek işlem; hata → geri al;
    günlük JSON commit'ten ÖNCE yazılır (commit başarısızsa günlükte durum='geri_alindi')."""
    if not os.path.exists(db):
        raise Dur(f"veritabanı yok: {db}")
    if not uygula:
        kaynak = sqlite3.connect(f"file:{os.path.abspath(db)}?mode=ro", uri=True)
        conn = sqlite3.connect(":memory:", isolation_level=None)
        try:
            kaynak.backup(conn)
        finally:
            kaynak.close()
        try:
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("BEGIN")
            plan = birlestir(conn)
            conn.execute("ROLLBACK")
        finally:
            conn.close()
        plan["mod"] = "kuru"
        return plan
    conn = sqlite3.connect(db, isolation_level=None, timeout=10)
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=10000")
        conn.execute("BEGIN IMMEDIATE")
        try:
            plan = birlestir(conn)
            ic = conn.execute("PRAGMA integrity_check").fetchone()[0]
            if ic != "ok":
                raise Dur(f"integrity_check: {ic}")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
        plan["mod"] = "uygula"
        plan["gunluk"] = None
        if plan["birlesen"]:
            dizin = gunluk_dizin or os.path.join(os.path.dirname(os.path.abspath(db)), "yedekler")
            os.makedirs(dizin, exist_ok=True)
            yol = os.path.join(dizin, f"birlestirme-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}.json")
            plan["gunluk"] = yol
            _yaz(yol, {**plan, "durum": "uygulandi", "db": os.path.abspath(db)})
            try:
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                _yaz(yol, {**plan, "durum": "geri_alindi", "db": os.path.abspath(db)})
                raise
        else:
            conn.execute("ROLLBACK")      # yapılacak iş yok: hiçbir şey yazılmaz
        return plan
    finally:
        conn.close()


def _yaz(yol: str, veri) -> None:
    with open(yol, "w", encoding="utf-8") as f:
        json.dump(veri, f, ensure_ascii=False, indent=1, default=str)


def ozet_metni(plan: Dict[str, Any]) -> str:
    t = plan["tarama"]
    satir = [f"MOD: {plan['mod']}" + (f" · günlük: {plan.get('gunluk')}" if plan.get("gunluk") else ""),
             f"Tarama: {t['taranan_tablo']} tablo · firma ref: " +
             ", ".join(f"{r['tablo']}.{r['sutun']}" for r in t["companies"]) +
             " · tedarikçi ref: " + ", ".join(f"{r['tablo']}.{r['sutun']}" for r in t["suppliers"]),
             "Metin ref (taşınmaz, anıyorsa atla): " + ", ".join(f"{m['tablo']}.{m['sutun']}" for m in t["metin"]),
             "Tanınmayan: " + (", ".join(f"{x['tablo']}.{x['sutun']}(dolu {x['dolu']})" for x in t["tanınmayan"])
                               or "yok"),
             "Sayılar: " + json.dumps(plan["sayilar"], ensure_ascii=False)]
    for k in plan["birlesen"]:
        satir.append(f"  BİRLEŞ {k['varlik']} '{k['anahtar']}': kalan #{k['kalan']['id']} ({k['kalan_neden']}) ← "
                     + ", ".join(f"#{b['id']}" for b in k["birlesenler"])
                     + f" · taşınan {k['ozet']} · çift sil {k['silinen_cift']}"
                     + (f" · doldur {list(k['doldurulan'])}" if k["doldurulan"] else "")
                     + (f" · not {k['not']}" if k["not"] else ""))
    for k in plan["atlanan"]:
        satir.append(f"  ATLA {k['varlik']} '{k['anahtar']}' ({len(k['uyeler'])} kayıt): {k['neden']}")
    return "\n".join(satir)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m app.services.birlestir",
                                 description="Çift firma/tedarikçi kayıtlarını birleştirir (varsayılan KURU).")
    ap.add_argument("--db", required=True)
    ap.add_argument("--uygula", action="store_true", help="değişikliği yaz (yoksa yalnız plan)")
    ap.add_argument("--json", action="store_true", help="planı JSON olarak dök")
    ap.add_argument("--gunluk-dizin", default=None, help="günlük dizini (varsayılan <db dizini>/yedekler)")
    a = ap.parse_args(argv)
    try:
        plan = calistir(a.db, uygula=a.uygula, gunluk_dizin=a.gunluk_dizin)
    except Dur as e:
        print(f"DUR: {e}", file=sys.stderr)
        return 2
    print(json.dumps(plan, ensure_ascii=False, indent=1, default=str) if a.json else ozet_metni(plan))
    return 0


if __name__ == "__main__":
    sys.exit(main())
