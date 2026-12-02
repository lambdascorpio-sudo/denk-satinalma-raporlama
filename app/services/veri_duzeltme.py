"""Veri düzeltme merkezi (Tur 14E, Mesaj 12 R4; KAPI kararları PUAN 4–6).

İki iş, tek değişiklik kaydı:
1. Elle düzeltilecek — yeniden eşlemenin "şüphede silme" kuralıyla YERİNDE BIRAKTIĞI değerler (`import_runs.kalite.
   temizlenmedi`, yeniden_esleme T11G). Her kayıt için panodaki değer ↔ yeniden eşlenen dosyadaki değer. Yeniden eşleme
   o alanı eşlemeden çıkardığı için dosyadaki değer HER ZAMAN boştur (alan yeni eşlemede yok). Kararlar: dosyadakini al
   (değeri boşalt) · mevcut kalsın · elle düzenle; tek kayıt, seçili kayıtlar ya da grubun tümü. Değeri sonradan boşalan
   kayıt "dosyadaki ile aynı — kendiliğinden kapandı", başka değer yazılan kayıt "sonradan değişti" sayılır.
2. Benzer adlar — tedarikçi / ürün öneri kümeleri. Kaynak: `kimlik.ad_anahtari_gevsek` eşitliği (Türkçe harf ↔ ASCII
   farkı) + gerçek yazım benzerliği (normalize Levenshtein ≥ BENZERLIK_ESIK; tedarikçide şirket eki olmadan gövde de
   karşılaştırılır). Sayılar (ölçü, numara) farklıysa ÖNERİLMEZ ("M8x20" ≠ "M8x25"). Onaysız birleştirme yok (karar 4):
   birleştirme `birlestir.kume_birlestir` çekirdeğiyle, kalan adı kullanıcı seçer. "Bunlar farklı" kalıcıdır.

Her karar `degisiklik_kaydi`na yazılır; geri alma tek kayıt ya da grup (grup_id) düzeyindedir ve kendisi de kayıttır.
"""
import json
import re
import sqlite3
import uuid
from bisect import bisect_right
from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List, Optional, Tuple

from app import database
from app.services import birlestir as B
from app.services import grup_vkn
from app.services import importer as imp
from app.services import yeniden_esleme as ye
from app.services.analytics import metrikler as M
from app.services.kimlik import _EK_YAZIM, _katla, ad_anahtari, ad_anahtari_gevsek, kimlik_vkn, numara_anahtari

BENZERLIK_ESIK = 0.85         # normalize düzenleme benzerliği (1 − mesafe / uzun olanın boyu); testle ayarlandı
ORTAK_UCLU_TAVAN = 300        # bu kadar çok adda geçen üçlü aday üretmez (" LT", "TIC" gibi) — hız
SAYFA = 200
KARARLAR = ("al", "kalsin", "elle")
VARLIK_TABLO = {"tedarikci": "suppliers", "urun": "products"}
KUME_YAZIM_FARKI = "yazim_farki"
KUME_AYNI_AD_FARKLI_KOD = "ayni_ad_farkli_kod"
KUME_ETIKET = {KUME_YAZIM_FARKI: "yazım farkı",
               KUME_AYNI_AD_FARKLI_KOD: "aynı ad, farklı kod — ERP bunları farklı ürün sayıyor"}
ETIKET = {"suppliers": "tedarikçi", "products": "ürün"}


class DuzeltmeHatasi(Exception):
    def __init__(self, durum: int, mesaj: str):
        super().__init__(mesaj)
        self.durum, self.mesaj = durum, mesaj


def yaz_baglantisi() -> sqlite3.Connection:
    """Yazma bağlantısı: firma gölge görünümü YOK (yalnız yönetici; tüm veri), özerk işlem sınırı."""
    conn = sqlite3.connect(database.DB_PATH, isolation_level=None, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=10000")
    return conn


def _j(v) -> str:
    return json.dumps(v, ensure_ascii=False, default=str)


def _yeni_grup() -> str:
    return uuid.uuid4().hex[:16]


def _kaydet(conn, kullanici, tur, tablo, kayit_id, alan, eski, yeni, grup_id) -> int:
    return conn.execute(
        "INSERT INTO degisiklik_kaydi(kullanici, tur, tablo, kayit_id, alan, eski, yeni, grup_id) "
        "VALUES(?,?,?,?,?,?,?,?)", (kullanici, tur, tablo, kayit_id, alan, eski, yeni, grup_id)).lastrowid


# ═══ 1. Elle düzeltilecek ═══════════════════════════════════════════════════

ALAN_ADI_TEDARIKCI = {"vkn": "VKN", "supplier_code": "Tedarikçi kodu"}


def _alan_adi(conn, tablo: str, alan: str, kaynak_sutun: Optional[str]) -> str:
    if tablo == "suppliers":
        return ALAN_ADI_TEDARIKCI.get(alan, alan)
    k = alan[5:]
    r = conn.execute("SELECT label FROM field_registry WHERE key=? LIMIT 1", (k,)).fetchone() \
        if _tablo_var(conn, "field_registry") and "label" in _sutunlar(conn, "field_registry") else None
    return (r[0] if r and r[0] else None) or kaynak_sutun or k


def _tablo_var(conn, t: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone() is not None


def _sutunlar(conn, t: str) -> set:
    return {r[1] for r in conn.execute(f'PRAGMA table_info("{t}")')}


def _gecerli(tablo: str, alan: str) -> bool:
    return ((tablo in ye.TEMIZLENMEYEN_TABLOLAR and isinstance(alan, str) and alan.startswith("alan:"))
            or (tablo == "suppliers" and alan in ye.TEDARIKCI_ALANLARI))


def _topla(conn) -> Dict[Tuple[str, str], Dict[str, Any]]:
    """Tüm gerçek yüklemelerin kalıcı `temizlenmedi` listeleri → (tablo, alan) grubu. Aynı kayıt birden çok yüklemede
    geçiyorsa (yeniden eşleme zinciri) EN YENİ yüklemenin beklediği değer geçerlidir."""
    gruplar: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for r in conn.execute("SELECT id, kalite FROM import_runs WHERE dry_run=0 AND kalite IS NOT NULL "
                          "AND kalite LIKE '%temizlenmedi%' ORDER BY id"):
        for oge in ye.temizlenmedi_kalici_oku(r["kalite"]):
            g = gruplar.setdefault((oge["tablo"], oge["alan"]), {
                "tablo": oge["tablo"], "alan": oge["alan"], "duzey": ye.DUZEY.get(oge["tablo"], oge["tablo"]),
                "kaynak_sutun": oge.get("kaynak_sutun"), "run_id": r["id"], "beklenen": {}})
            g["run_id"] = r["id"]
            if oge.get("kaynak_sutun"):
                g["kaynak_sutun"] = oge["kaynak_sutun"]
            for c in oge["degerler"]:
                if isinstance(c, list) and len(c) == 2:
                    g["beklenen"][int(c[0])] = c[1]
    return gruplar


def _simdiki(conn, tablo: str, alan: str, ids: List[int]) -> Dict[int, Any]:
    """Kayıt → panodaki değer (kayıt yoksa anahtar yok)."""
    out: Dict[int, Any] = {}
    sutunlu = tablo == "suppliers"
    for n in range(0, len(ids), 500):
        parca = ids[n:n + 500]
        for r in conn.execute(f"SELECT id, {alan if sutunlu else 'extra'} AS d FROM {tablo} "
                              f"WHERE id IN ({','.join('?' * len(parca))})", parca):
            out[r["id"]] = r["d"] if sutunlu else imp._loads(r["d"]).get(alan[5:])
    return out


_kararlar = ye.kararli_kayitlar      # TEK tanım (yükleme geçmişi rozeti de aynı sayıyı görür)


def _durumlar(conn, g: Dict[str, Any]) -> Dict[int, Tuple[str, Any]]:
    """Kayıt → (durum, panodaki değer). durum: acik · karar (kararlı, değer kararın yazdığı) · kendiliginden
    (değer boşaldı = dosyadaki ile aynı) · degisti (sonradan başka değer yazıldı) · yok (kayıt silinmiş)."""
    ids = sorted(g["beklenen"])
    simdi = _simdiki(conn, g["tablo"], g["alan"], ids)
    karar = _kararlar(conn, g["tablo"], g["alan"])
    out = {}
    for i in ids:
        if i not in simdi:
            out[i] = ("yok", None)
            continue
        v = simdi[i]
        if i in karar and karar[i] == v:
            out[i] = ("karar", v)
        elif v is not None and v == g["beklenen"][i]:
            out[i] = ("acik", v)
        elif v is None:
            out[i] = ("kendiliginden", None)
        else:
            out[i] = ("degisti", v)
    return out


def gruplar(conn) -> Dict[str, Any]:
    """Elle düzeltilecek grup özeti (sol liste + sekme sayısı)."""
    out = []
    for (tablo, alan), g in sorted(_topla(conn).items()):
        say = defaultdict(int)
        for d, _ in _durumlar(conn, g).values():
            say[d] += 1
        out.append({"tablo": tablo, "alan": alan, "alan_adi": _alan_adi(conn, tablo, alan, g["kaynak_sutun"]),
                    "duzey": g["duzey"], "kaynak_sutun": g["kaynak_sutun"], "run_id": g["run_id"],
                    "acik": say["acik"], "kendiliginden": say["kendiliginden"], "degisti": say["degisti"],
                    "karar": say["karar"], "yok": say["yok"]})
    son = conn.execute("SELECT MAX(zaman) FROM degisiklik_kaydi WHERE tur='duzeltme'").fetchone()[0]
    return {"gruplar": [x for x in out if x["acik"] or x["karar"] or x["kendiliginden"] or x["degisti"]],
            "toplam_acik": sum(x["acik"] for x in out), "son_karar": son}


def _etiketler(conn, tablo: str, ids: List[int]) -> Dict[int, Dict[str, Any]]:
    """Kayıt sütunu: başlık (numara / ad) + alt satır (firma · tarih / kod)."""
    if not ids:
        return {}
    sql = {
        "purchase_orders": "SELECT x.id, x.order_no AS b, c.name AS a, x.approval_date AS t FROM purchase_orders x "
                           "LEFT JOIN companies c ON c.id = x.company_id",
        "requisitions": "SELECT x.id, x.req_no AS b, c.name AS a, x.request_date AS t FROM requisitions x "
                        "LEFT JOIN companies c ON c.id = x.company_id",
        "quotes": "SELECT x.id, COALESCE(x.rfq_no, x.internal_req_no) AS b, s.name AS a, x.quote_date AS t "
                  "FROM quotes x LEFT JOIN suppliers s ON s.id = x.supplier_id",
        "ledger_balances": "SELECT x.id, COALESCE(x.cari_code, s.name) AS b, c.name AS a, NULL AS t "
                           "FROM ledger_balances x LEFT JOIN suppliers s ON s.id = x.supplier_id "
                           "LEFT JOIN companies c ON c.id = x.company_id",
        "products": "SELECT x.id, x.name AS b, x.code AS a, NULL AS t FROM products x",
        "suppliers": "SELECT x.id, x.name AS b, x.vkn AS a, NULL AS t FROM suppliers x",
    }[tablo]
    out = {}
    for n in range(0, len(ids), 500):
        parca = ids[n:n + 500]
        for r in conn.execute(f"{sql} WHERE x.id IN ({','.join('?' * len(parca))})", parca):
            out[r["id"]] = {"baslik": r["b"] if r["b"] is not None else f"#{r['id']}", "alt": r["a"], "tarih": r["t"]}
    return out


def _grup_bul(conn, tablo: str, alan: str) -> Dict[str, Any]:
    if not _gecerli(tablo, alan):
        raise DuzeltmeHatasi(400, "Geçersiz tablo/alan")
    g = _topla(conn).get((tablo, alan))
    if g is None:
        raise DuzeltmeHatasi(404, "Bu alan için düzeltilecek kayıt yok")
    return g


def grup_kayitlari(conn, tablo: str, alan: str, sayfa: int = 0) -> Dict[str, Any]:
    """Açık kayıtlar (panodaki ↔ dosyadaki) + kapanan sayıları. Sayfa başına SAYFA kayıt."""
    g = _grup_bul(conn, tablo, alan)
    dur = _durumlar(conn, g)
    acik = [i for i, (d, _) in dur.items() if d == "acik"]
    parca = acik[sayfa * SAYFA:(sayfa + 1) * SAYFA]
    et = _etiketler(conn, tablo, parca)
    say = defaultdict(int)
    for d, _ in dur.values():
        say[d] += 1
    return {"tablo": tablo, "alan": alan, "alan_adi": _alan_adi(conn, tablo, alan, g["kaynak_sutun"]),
            "duzey": g["duzey"], "run_id": g["run_id"], "kaynak_sutun": g["kaynak_sutun"],
            "acik": len(acik), "kendiliginden": say["kendiliginden"], "degisti": say["degisti"],
            "karar": say["karar"], "yok": say["yok"], "sayfa": sayfa, "sayfa_boyu": SAYFA,
            "dosyadaki_kural": "yeniden eşleme bu alanı eşlemeden çıkardı — dosyada değer yok (boş)",
            "kayitlar": [{"kayit_id": i, **et.get(i, {"baslik": f"#{i}", "alt": None, "tarih": None}),
                          "panoda": dur[i][1], "dosyada": None} for i in parca]}


def _deger_yaz(conn, tablo: str, alan: str, kayit_id: int, deger: Any) -> None:
    if tablo == "suppliers":
        conn.execute(f"UPDATE suppliers SET {alan}=? WHERE id=?", (deger, kayit_id))
        if alan == "vkn":                    # Tur 80-A: grup işareti VKN'den türer
            grup_vkn.isaretle(conn)
        return
    r = conn.execute(f"SELECT extra FROM {tablo} WHERE id=?", (kayit_id,)).fetchone()
    d = imp._loads(r["extra"]) if r else {}
    k = alan[5:]
    if deger is None:
        d.pop(k, None)
    else:
        d[k] = deger
    conn.execute(f"UPDATE {tablo} SET extra=? WHERE id=?",
                 (json.dumps(d, ensure_ascii=False) if d else None, kayit_id))


def karar_ver(tablo: str, alan: str, karar: str, kayit_ids: Optional[List[int]], deger: Any,
              kullanici: str) -> Dict[str, Any]:
    """kayit_ids None → grubun tüm AÇIK kayıtları. Yalnız hâlâ açık kayıt yazılır; diğerleri `atlanan`."""
    if karar not in KARARLAR:
        raise DuzeltmeHatasi(400, "karar: al | kalsin | elle")
    if karar == "elle":
        deger = deger.strip() if isinstance(deger, str) else deger
        if deger is None or deger == "":
            raise DuzeltmeHatasi(400, "Elle düzenlenen değer boş olamaz — boşaltmak için 'Dosyadakini al'")
    conn = yaz_baglantisi()
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            g = _grup_bul(conn, tablo, alan)
            dur = _durumlar(conn, g)
            hedef = [i for i, (d, _) in dur.items() if d == "acik"] if kayit_ids is None else \
                [int(i) for i in kayit_ids]
            grup_id = _yeni_grup()
            yazilan, atlanan = 0, 0
            for i in hedef:
                if dur.get(i, ("yok",))[0] != "acik":
                    atlanan += 1
                    continue
                eski = dur[i][1]
                yeni = None if karar == "al" else (eski if karar == "kalsin" else deger)
                if yeni != eski:
                    _deger_yaz(conn, tablo, alan, i, yeni)
                _kaydet(conn, kullanici, "duzeltme", tablo, i, alan, _j(eski), _j(yeni), grup_id)
                yazilan += 1
            if karar == "al" and tablo != "suppliers" and yazilan:
                database.reconcile_field_registry(conn)
            conn.execute("COMMIT")
        except sqlite3.IntegrityError as e:
            conn.execute("ROLLBACK")
            raise DuzeltmeHatasi(409, f"Değer yazılamadı (benzersizlik): {e} — aynı değer başka kayıtta var")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
    return {"yazilan": yazilan, "atlanan": atlanan, "grup_id": grup_id if yazilan else None}


# ═══ Geri al (düzeltme + birleştirme) ════════════════════════════════════════

def geri_al(kullanici: str, kayit_id: Optional[int] = None, grup_id: Optional[str] = None) -> Dict[str, Any]:
    if (kayit_id is None) == (grup_id is None):
        raise DuzeltmeHatasi(400, "kayit_id ya da grup_id (yalnız biri)")
    conn = yaz_baglantisi()
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            if kayit_id is not None:
                rows = conn.execute("SELECT * FROM degisiklik_kaydi WHERE id=?", (int(kayit_id),)).fetchall()
            else:
                rows = conn.execute("SELECT * FROM degisiklik_kaydi WHERE grup_id=? ORDER BY id DESC",
                                    (grup_id,)).fetchall()
            if not rows:
                raise DuzeltmeHatasi(404, "Kayıt bulunamadı")
            rows = [r for r in rows if r["tur"] in ("duzeltme", "birlestirme")]
            if not rows or all(r["geri_alindi"] for r in rows):
                raise DuzeltmeHatasi(409, "Zaten geri alındı")
            yeni_grup = _yeni_grup()
            sonuc: Dict[str, Any] = {"geri_alinan": 0, "sonradan_degisen": 0, "grup_id": yeni_grup}
            for r in rows:
                if r["geri_alindi"]:
                    continue
                if r["tur"] == "birlestirme":
                    # Tur 15B: bu birleştirmenin yazdığı takma adlar gider (içe aktarma yazımı yeniden ayrı açar)
                    if _tablo_var(conn, "birlesme_takma_adlari"):
                        sonuc["takma_ad_silinen"] = sonuc.get("takma_ad_silinen", 0) + conn.execute(
                            "DELETE FROM birlesme_takma_adlari WHERE birlestirme_id=?", (r["id"],)).rowcount
                    try:
                        s = B.geri_al(conn, json.loads(r["eski"]))
                    except (B.Atla, B.Dur) as e:
                        raise DuzeltmeHatasi(409, f"Birleştirme geri alınamadı: {e}")
                    sonuc["birlestirme"] = s
                else:
                    simdi = _simdiki(conn, r["tablo"], r["alan"], [r["kayit_id"]])
                    if r["kayit_id"] not in simdi or simdi[r["kayit_id"]] != json.loads(r["yeni"]):
                        sonuc["sonradan_degisen"] += 1        # karardan sonra başka değer yazılmış: dokunulmaz
                        continue
                    _deger_yaz(conn, r["tablo"], r["alan"], r["kayit_id"], json.loads(r["eski"]))
                conn.execute("UPDATE degisiklik_kaydi SET geri_alindi=1 WHERE id=?", (r["id"],))
                _kaydet(conn, kullanici, "geri_al", r["tablo"], r["kayit_id"], r["alan"], r["yeni"] if
                        r["tur"] == "duzeltme" else None, r["eski"] if r["tur"] == "duzeltme" else _j({"kayit": r["id"]}),
                        yeni_grup)
                sonuc["geri_alinan"] += 1
            if sonuc["geri_alinan"] == 0:
                raise DuzeltmeHatasi(409, "Geri alınamadı: değerler karardan sonra değişmiş")
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
    return sonuc


def kayit_listesi(conn, limit: int = 200) -> Dict[str, Any]:
    """Kayıt sekmesi: değişiklik kaydı (yeni önce) + "Bunlar farklı" ile kapatılan kümeler."""
    satirlar = []
    for r in conn.execute("SELECT id, zaman, kullanici, tur, tablo, kayit_id, alan, grup_id, geri_alindi, "
                          "CASE WHEN tur='birlestirme' THEN NULL ELSE eski END AS eski, yeni "
                          "FROM degisiklik_kaydi ORDER BY id DESC LIMIT ?", (int(limit),)):
        d = dict(r)
        for k in ("eski", "yeni"):
            try:
                d[k] = json.loads(d[k]) if d[k] is not None else None
            except ValueError:
                pass
        satirlar.append(d)
    ayri = [dict(r) | {"adlar": json.loads(r["adlar"] or "[]")} for r in conn.execute(
        "SELECT id, varlik, imza, adlar, kullanici, zaman FROM ayri_tutulan_kumeler ORDER BY id DESC")]
    return {"kayitlar": satirlar, "ayri_tutulan": ayri}


# ═══ 2. Benzer adlar ═════════════════════════════════════════════════════════

_EKLER = frozenset(_katla(k) for k in _EK_YAZIM) | {"AS", "VE", "AND"}
_SAYI = re.compile(r"[0-9]+")


def levenshtein(a: str, b: str) -> int:
    """Düzenleme mesafesi (ekle / sil / değiştir + komşu iki harfin yer değiştirmesi = 1; Damerau OSA)."""
    if a == b:
        return 0
    iki_once: List[int] = []
    onceki = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        simdi = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            m = a[i - 1] != b[j - 1]
            simdi[j] = min(onceki[j] + 1, simdi[j - 1] + 1, onceki[j - 1] + m)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                simdi[j] = min(simdi[j], iki_once[j - 2] + 1)
        iki_once, onceki = onceki, simdi
    return onceki[-1]


def benzerlik(a: str, b: str) -> float:
    """Normalize Levenshtein benzerliği [0, 1]: 1 − mesafe / uzun olanın boyu."""
    if not a or not b:
        return 0.0
    return 1.0 - levenshtein(a, b) / max(len(a), len(b))


def _govde(anahtar: str) -> str:
    """Gevşek anahtardan şirket ekleri atılmış gövde (ilk kelime her zaman kalır)."""
    t = anahtar.split()
    return " ".join([t[0]] + [w for w in t[1:] if w not in _EKLER]) if t else ""


def _ucluler(s: str) -> set:
    s = f"  {s} "
    return {s[i:i + 3] for i in range(len(s) - 2)}


KELIME_ESIK = 0.6            # yalnız bir yanda kalan kelime, öbür yandaki bir kelimenin yazım farkı mı?


def _kelime_esi(w: str, adaylar: List[str]) -> bool:
    """w öbür yandaki bir kelimenin yazım farkı ya da kısaltması mı ("AMBALJ"~"AMBALAJ", "ELEKT"~"ELEKTRIK")."""
    return any(benzerlik(w, o) >= KELIME_ESIK or (min(len(w), len(o)) >= 3 and (o.startswith(w) or w.startswith(o)))
               for o in adaylar)


def _yazim_benzerligi(a: str, b: str) -> float:
    """Yazım farkı benzerliği. Boşluk yeri farkı ("M8X20" ~ "M 8X20") tam benzerdir. İki yanda da yalnız o yanda kalan
    kelime varsa her biri öbür yanda yazım eşine sahip olmalı — yoksa FARKLI KELİME (ör. "ZARF … FİNCAN" ≠ "KUTU …
    FİNCAN", "MAKİNE BAKIM" ≠ "BİNA BAKIM"): 0. Yalnız bir yanda fazladan kelime → düzenleme mesafesi cezalandırır."""
    if a.replace(" ", "") == b.replace(" ", ""):
        return 1.0
    ta, tb = a.split(), b.split()
    ya, yb = [w for w in ta if w not in tb], [w for w in tb if w not in ta]
    if ya and yb and not (all(_kelime_esi(w, yb) for w in ya) and all(_kelime_esi(w, ya) for w in yb)):
        return 0.0
    return benzerlik(a, b)


def ad_benzerligi(a: str, b: str, sirket: bool) -> float:
    """İki gevşek anahtarın benzerliği [0, 1]. Sayı dizisi farklıysa 0 (ölçü/numara farkı ayrı kayıttır). Tedarikçide
    (sirket) şirket eki olmadan gövde de karşılaştırılır ("REMTA MAKİNA" ~ "REMTA MAKİNA SAN TİC LTD ŞTİ")."""
    if a == b:
        return 1.0
    if _SAYI.findall(a) != _SAYI.findall(b):
        return 0.0
    s = _yazim_benzerligi(a, b)
    if sirket:
        ga, gb = _govde(a), _govde(b)
        if ga and gb:
            s = max(s, _yazim_benzerligi(ga, gb))
    return s


def kumele(adlar: Dict[int, str], sirket: bool, esik: float = BENZERLIK_ESIK,
           oncelik: Optional[Dict[int, Any]] = None, vkn: Optional[Dict[int, Any]] = None) -> List[List[int]]:
    """{kimlik: ad} → benzer ad kümeleri (≥2 üye). Gevşek anahtarı eşit adlar hep birliktedir. Aday çiftler ortak
    üçlüden üretilir (çok yaygın üçlü hariç). ZİNCİRLEME YOK (A~B, B~C diye A ile C aynı kümeye düşmez): öncelik sırasıyla
    (varsayılan kalan — en çok siparişli) her merkez, kendine `ad_benzerligi ≥ esik` olan boştaki adları toplar; böylece
    kümedeki her ad varsayılan kalana eşiğin üstünde benzerdir.
    T17C (H5) `vkn` ({kimlik: VKN}; tedarikçi): düğüm = (gevşek ad, VKN anahtarı). FARKLI dolu VKN'li iki kayıt aynı
    kümeye GİRMEZ (aynı gevşek ad olsa da) — küme "birleştirilemez" diye kilitlenmez, VKN'ye göre bölünür. VKN'siz kayıt
    adına EN BENZER VKN'li düğümün kümesine gider (merkez daha benzer bir VKN'li komşuya bırakır)."""
    vk = {i: numara_anahtari(kimlik_vkn(v)) for i, v in (vkn or {}).items()}     # KPI H1: yalnız geçerli VKN
    anahtar = {i: ad_benzerligi_anahtari(v) for i, v in adlar.items()}
    anahtar = {i: (k, vk.get(i)) for i, k in anahtar.items() if k}
    ayni: Dict[Tuple[str, Optional[str]], List[int]] = defaultdict(list)
    for i, k in sorted(anahtar.items(), key=lambda x: x[0]):
        ayni[k].append(i)
    onc = oncelik or {}

    def sira(k):
        return max((onc.get(i, 0), -i) for i in ayni[k])

    def uyumlu(a, b) -> bool:
        return a[1] is None or b[1] is None or a[1] == b[1]

    def dsira(k):          # düğümlerin kararlı sırası (None VKN karşılaştırılabilir)
        return (k[0], k[1] or "")

    ad_dugum: Dict[str, List] = defaultdict(list)
    for k in ayni:
        ad_dugum[k[0]].append(k)
    dizin: Dict[str, List[str]] = defaultdict(list)
    uclu = {}
    for a in ad_dugum:
        uclu[a] = _ucluler(_govde(a) if sirket else a) | _ucluler(a)
        for u in uclu[a]:
            dizin[u].append(a)
    komsu: Dict[Any, Dict[Any, float]] = defaultdict(dict)

    def bagla(x, y, b):
        for kx in ad_dugum[x]:
            for ky in ad_dugum[y]:
                if kx != ky and uyumlu(kx, ky):
                    komsu[kx][ky] = komsu[ky][kx] = b

    # Tur 68-B hız (ozet / ayarlar-bekleyen ılık ~2,3 sn'nin ~2,4'ü bu döngüydü): aday sayımı C düzeyinde — üçlü listesi
    # ada göre SIRALI tutulur, "o > a" olanlar bisect ile dilimlenir, Counter.update sayar. Aday KÜMESİ ve ortak üçlü
    # sayısı eskisiyle birebir; yalnız adayların gezilme SIRASI değişir. Sıra sonucu değiştirmez: komsu değeri çift başına
    # tek kez yazılır, okuyan iki yer de benzersiz anahtarla sıralar — tercih (b, sira) [sira'da −kimlik benzersiz], küme
    # dolumu (−b, dsira) [düğüm (ad, VKN) benzersiz; numara_anahtari "" döndürmez]. Kanıt: tests/test_t68b_kumele_hiz.py.
    sirali_dizin = {u: sorted(lst) for u, lst in dizin.items() if len(lst) <= ORTAK_UCLU_TAVAN}
    uclu_sayi = {a: len(s) for a, s in uclu.items()}
    for a in ad_dugum:
        bagla(a, a, 1.0)                        # aynı gevşek ad, uyumlu VKN (ya da VKN'siz) düğümler
        aday = Counter()
        for u in uclu[a]:
            lst = sirali_dizin.get(u)
            if lst is not None:
                aday.update(lst[bisect_right(lst, a):])
        na = uclu_sayi[a]
        for o in [o for o, ortak in aday.items() if not 2 * ortak / (na + uclu_sayi[o]) < 0.4]:
            b = ad_benzerligi(a, o, sirket)
            if b >= esik:
                bagla(a, o, b)
    # VKN'siz düğümün tercih ettiği VKN'li komşu: en benzer (eşitse öncelikli)
    tercih = {}
    for k in ayni:
        if k[1] is None:
            vk_komsu = [(b, sira(o), o) for o, b in komsu.get(k, {}).items() if o[1] is not None]
            if vk_komsu:
                tercih[k] = max(vk_komsu, key=lambda t: (t[0], t[1]))[2]
    atanan: set = set()
    out = []
    for k in sorted(ayni, key=lambda x: (sira(x), dsira(x)), reverse=True):
        if k in atanan:
            continue
        uye, kume_vkn = [k], k[1]
        for o in sorted(komsu.get(k, {}), key=lambda o: (-komsu[k][o], dsira(o))):
            if o in atanan:
                continue
            if o[1] is not None and kume_vkn is not None and o[1] != kume_vkn:
                continue                         # kümede başka dolu VKN var → ayrı küme
            if o[1] is None and o in tercih:
                t = tercih[o]
                if t not in atanan and t[1] != kume_vkn and komsu[o][t] > komsu[k][o]:
                    continue                     # daha benzer VKN'li düğümün kümesine bırak
            uye.append(o)
            if o[1] is not None:
                kume_vkn = o[1]
        atanan.update(uye)
        ids = sorted(i for x in uye for i in ayni[x])
        if len(ids) > 1:
            out.append(ids)
    return sorted(out)


def ad_benzerligi_anahtari(v: Any) -> Optional[str]:
    return ad_anahtari_gevsek(v)


def imza(varlik: str, ids: Iterable[int]) -> str:
    return f"{varlik}:" + ",".join(str(i) for i in sorted(set(int(x) for x in ids)))


def _istatistik(conn, hedef: str, ids: List[int]) -> Dict[int, Dict[str, Any]]:
    """Kayıt → sipariş sayısı, harcama TL (kur çevrimli, iptal kalem hariç — spend_sql), kur yok kalem, teklif grubu,
    alım (sipariş kalemi) sayısı."""
    out = {i: {"siparis": 0, "harcama_try": None, "kur_yok": 0, "teklif_grubu": 0, "alim": 0} for i in ids}
    if not ids:
        return out
    ph = ",".join("?" * len(ids))
    anahtar = "po.supplier_id" if hedef == "suppliers" else "oi.product_id"
    for r in conn.execute(f"""
            SELECT {anahtar} AS k, COUNT(DISTINCT po.id) AS s, SUM({M.spend_sql()}) AS tl, COUNT(oi.id) AS alim,
                   SUM(CASE WHEN {M.rate_missing_sql()} THEN 1 ELSE 0 END) AS ky
            FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id
            WHERE {anahtar} IN ({ph}) GROUP BY {anahtar}""", ids):
        out[r["k"]].update(siparis=r["s"], harcama_try=None if r["tl"] is None else round(r["tl"], 2),
                           kur_yok=r["ky"] or 0, alim=r["alim"])
    if hedef == "suppliers":
        # kalemsiz sipariş başlığı da sipariştir
        for r in conn.execute(f"SELECT supplier_id AS k, COUNT(*) AS s FROM purchase_orders WHERE supplier_id IN "
                              f"({ph}) GROUP BY supplier_id", ids):
            out[r["k"]]["siparis"] = max(out[r["k"]]["siparis"], r["s"])
    sutun = "supplier_id" if hedef == "suppliers" else "product_id"
    for r in conn.execute(f"SELECT {sutun} AS k, COUNT(*) AS g FROM (SELECT DISTINCT rfq_no, internal_req_no, "
                          f"company_id, supplier_id, product_id FROM quotes WHERE {sutun} IN ({ph})) GROUP BY {sutun}",
                          ids):
        out[r["k"]]["teklif_grubu"] = r["g"]
    return out


def _uyeler(conn, hedef: str, ids: Optional[List[int]] = None) -> Dict[int, Dict[str, Any]]:
    sql = B._UYE_SQL[hedef]
    if ids is None:
        sql = sql.split(" WHERE ")[0]
        cur = conn.execute(sql)
    else:
        cur = conn.execute(sql.format(",".join("?" * len(ids))), ids)
    adlar = [d[0] for d in cur.description]
    return {r[0]: dict(zip(adlar, r)) for r in cur.fetchall()}


def benzer_kumeler(conn, varlik: str) -> Dict[str, Any]:
    """Öneri kümeleri (ayrı tutulanlar hariç). Küme başına varyantlar: ad, kod/VKN, sipariş, harcama, teklif grubu,
    varsayılan kalana benzerlik %. Varsayılan kalan: en çok siparişli (eşitse en küçük kimlik)."""
    hedef = VARLIK_TABLO[varlik]
    uyeler = _uyeler(conn, hedef)
    sip = {r[0]: r[1] for r in conn.execute(
        "SELECT supplier_id, COUNT(*) FROM purchase_orders WHERE supplier_id IS NOT NULL GROUP BY supplier_id"
        if hedef == "suppliers" else
        "SELECT product_id, COUNT(DISTINCT order_id) FROM order_items WHERE product_id IS NOT NULL GROUP BY product_id")}
    kumeler = kumele({i: u["name"] for i, u in uyeler.items()}, sirket=hedef == "suppliers", oncelik=sip,
                     vkn={i: u.get("vkn") for i, u in uyeler.items()} if hedef == "suppliers" else None)
    ayri = {r[0] for r in conn.execute("SELECT imza FROM ayri_tutulan_kumeler WHERE varlik=?", (varlik,))}
    kumeler = [k for k in kumeler if imza(varlik, k) not in ayri]
    ist = _istatistik(conn, hedef, sorted({i for k in kumeler for i in k}))
    out = []
    for k in kumeler:
        kalan = max(k, key=lambda i: (ist[i]["siparis"], -i))
        ka = ad_anahtari_gevsek(uyeler[kalan]["name"])
        varyant = []
        for i in k:
            u = uyeler[i]
            varyant.append({"id": i, "ad": u["name"],
                            "kod": u.get("supplier_code") if hedef == "suppliers" else u.get("code"),
                            "vkn": u.get("vkn"), "birim": u.get("unit"), **ist[i],
                            "benzerlik": round(100 * ad_benzerligi(ka, ad_anahtari_gevsek(u["name"]),
                                                                   hedef == "suppliers")) if i != kalan else 100})
        varyant.sort(key=lambda v: (-v["siparis"], v["id"]))
        vknler = {numara_anahtari(kimlik_vkn(u["vkn"])) for u in (uyeler[i] for i in k)} - {None} if hedef == "suppliers" else set()
        kodlar = {numara_anahtari(uyeler[i]["code"]) for i in k} - {None} if hedef == "products" else set()
        oranlar = [v["benzerlik"] for v in varyant if v["id"] != kalan]
        # Tur 15B (14E KAPI hükmü 2): ad anahtarı TEK ama dolu ürün kodu farklı → yazım farkı değil, ERP'nin ayrı saydığı
        # ürünler; ayrı tür + etiket, listede varsayılan GİZLİ (süzgeçle gösterilir)
        ayni_ad = hedef == "products" and len(kodlar) > 1 and len({ad_anahtari(uyeler[i]["name"]) for i in k}) == 1
        out.append({"imza": imza(varlik, k), "varlik": varlik, "varsayilan_kalan": kalan,
                    "tur": KUME_AYNI_AD_FARKLI_KOD if ayni_ad else KUME_YAZIM_FARKI,
                    "etiket": KUME_ETIKET[KUME_AYNI_AD_FARKLI_KOD] if ayni_ad else None,
                    "varsayilan_gizli": ayni_ad,
                    "ad": uyeler[kalan]["name"], "ad_sayisi": len(k),
                    "benzerlik_en_az": min(oranlar), "benzerlik_en_cok": max(oranlar),
                    "engel": f"farklı dolu VKN ({len(vknler)}) — ayrı hesap olabilir; birleştirilemez"
                    if len(vknler) > 1 else None,
                    "ozellik": ("aynı VKN yok" if not vknler else "tek VKN") if hedef == "suppliers"
                    else ("ürün kodları farklı" if len(kodlar) > 1 else "kod tek ya da boş"),
                    "buyuk": len(k) >= 20, "varyantlar": varyant})
    out.sort(key=lambda x: (-sum(v["siparis"] for v in x["varyantlar"]), x["imza"]))
    return {"varlik": varlik, "kumeler": out, "esik": BENZERLIK_ESIK,
            "kural": ("gevşek ad anahtarı eşit (Türkçe harf / ASCII farkı) ya da yazım benzerliği ≥ "
                      f"%{round(100 * BENZERLIK_ESIK)} (normalize Levenshtein"
                      + ("; şirket eki olmadan gövde de karşılaştırılır" if hedef == "suppliers" else "")
                      + "); sayılar farklıysa önerilmez"),
            "bilgi": ("Büyük/küçük harf, boşluk, noktalama ve şirket eki yazımı içe aktarmada kendiliğinden birleşir; "
                      "aynı VKN ya da aynı ürün kodu da. Burada yalnız gerçek yazım farkları önerilir; adı aynı ama ürün kodu "
                      "farklı kümeler ayrı türdür (ERP bunları farklı ürün sayıyor) ve varsayılan gizlidir.")}


def benzer_sayilari(conn) -> Tuple[Dict[str, int], Dict[str, int]]:
    """Sekme sayısı: (varsayılan GÖRÜNEN kümeler, varsayılan GİZLİ kümeler — aynı ad farklı kod) tür başına."""
    gorunen, gizli = {}, {}
    for v in VARLIK_TABLO:
        ks = benzer_kumeler(conn, v)["kumeler"]
        gizli[v] = sum(1 for k in ks if k["varsayilan_gizli"])
        gorunen[v] = len(ks) - gizli[v]
    return gorunen, gizli


def _listeler(conn, hedef: str, ids: List[int], kullanici_id: Optional[int]) -> Dict[str, Any]:
    tur = B._LISTE_TURU[hedef]
    if not ids or not _tablo_var(conn, "kayitli_liste_kalemleri"):
        return {"liste": 0, "kalem": 0, "adlar": []}
    ph = ",".join("?" * len(ids))
    rows = conn.execute(f"SELECT l.id, l.ad, l.sahip_kullanici, COUNT(*) AS n FROM kayitli_liste_kalemleri k "
                        f"JOIN kayitli_listeler l ON l.id = k.liste_id WHERE l.tur=? AND k.kayit_id IN ({ph}) "
                        f"GROUP BY l.id ORDER BY l.id", [tur] + ids).fetchall()
    # listeler KİŞİSEL (PUAN karar 2): başkasının liste ADI gösterilmez, yalnız sayılır
    return {"liste": len(rows), "kalem": sum(r["n"] for r in rows),
            "adlar": [{"ad": r["ad"], "kalem": r["n"]} for r in rows if r["sahip_kullanici"] == kullanici_id],
            "baska_kullanici_listesi": sum(1 for r in rows if r["sahip_kullanici"] != kullanici_id)}


def onizleme(varlik: str, kalan_id: int, ids: List[int], kullanici_id: Optional[int]) -> Dict[str, Any]:
    """Etki önizlemesi: kopyada (işlem geri alınır) birleştirme denenir → engel/uyarılar; taşınacak sipariş, teklif
    grubu, TL, fiyat geçmişi alımı, kayıtlı liste etkisi."""
    hedef = VARLIK_TABLO.get(varlik)
    if hedef is None:
        raise DuzeltmeHatasi(400, "varlik: tedarikci | urun")
    ids = sorted({int(i) for i in ids} | {int(kalan_id)})
    birlesen = [i for i in ids if i != int(kalan_id)]
    conn = yaz_baglantisi()
    try:
        uy = _uyeler(conn, hedef, ids)
        if len(uy) != len(ids):
            raise DuzeltmeHatasi(409, "Kümedeki kayıtlardan biri artık yok — liste yenilenmeli")
        ist = _istatistik(conn, hedef, ids)
        tas = [ist[i] for i in birlesen]
        tl = [x["harcama_try"] for x in tas if x["harcama_try"] is not None]
        out: Dict[str, Any] = {
            "varlik": varlik, "kalan": {"id": int(kalan_id), "ad": uy[int(kalan_id)]["name"]},
            "birlesen": [{"id": i, "ad": uy[i]["name"]} for i in birlesen],
            "siparis": sum(x["siparis"] for x in tas), "teklif_grubu": sum(x["teklif_grubu"] for x in tas),
            "harcama_try": round(sum(tl), 2) if tl else None, "kur_yok": sum(x["kur_yok"] for x in tas),
            "alim_toplam": sum(ist[i]["alim"] for i in ids), "alim_kalan": ist[int(kalan_id)]["alim"],
            "listeler": _listeler(conn, hedef, birlesen, kullanici_id), "engel": None, "notlar": [],
            "sonraki_yukleme": _sonraki_yukleme(conn, hedef, uy, int(kalan_id), birlesen)}
        conn.execute("BEGIN")
        try:
            k = B.kume_birlestir(conn, varlik, int(kalan_id), birlesen)
            out["notlar"] = list(k.get("not") or [])
            out["cift_silinecek"] = k["silinen_cift"]
            out["teklif_grubu_birlesen"] = k["teklif_grubu_birlesen"]
            out["doldurulacak"] = {a: d["yeni"] for a, d in k["doldurulan"].items()}
        except B.Atla as e:
            out["engel"] = str(e)
        except B.Dur as e:
            out["engel"] = f"güvenle birleştirilemez: {e}"
        finally:
            conn.execute("ROLLBACK")
    finally:
        conn.close()
    return out


def takma_ad_satirlari(hedef: str, satirlar: List[Dict[str, Any]], kalan: Dict[str, Any]) -> List[Tuple]:
    """Tur 15B: birleşen kayıtların takma ad anahtarları [(ad_anahtari, kod_anahtari)] — kalanın kendi anahtarıyla aynı
    olan (içe aktarma onu zaten kalana bağlar) ve boş ad yazılmaz. Tedarikçide kod NULL (kimlik ad + VKN)."""
    urun = hedef == "products"
    kendi = (ad_anahtari(kalan.get("name")), numara_anahtari(kalan.get("code")) if urun else None)
    out: List[Tuple] = []
    for b in satirlar:
        t = (ad_anahtari(b.get("name")), numara_anahtari(b.get("code")) if urun else None)
        if t[0] is None or t == kendi or t in out:
            continue
        out.append(t)
    return out


def _takma_ad_yaz(conn, varlik: str, hedef: str, kalan_id: int, birlesenler, birlestirme_id: int,
                  kullanici: str) -> int:
    cur = conn.execute(B._UYE_SQL[hedef].format("?"), (kalan_id,))
    kalan = dict(zip([d[0] for d in cur.description], cur.fetchone() or ()))
    n = 0
    for ad, kod in takma_ad_satirlari(hedef, birlesenler, kalan):
        conn.execute("INSERT INTO birlesme_takma_adlari(varlik, ad_anahtari, kod_anahtari, kalan_id, birlestirme_id, "
                     "kullanici) VALUES(?,?,?,?,?,?)", (varlik, ad, kod, kalan_id, birlestirme_id, kullanici))
        n += 1
    return n


def _arama(hedef: str, ad: Optional[str], kod: Optional[str]) -> Tuple:
    """İçe aktarmanın takma ada bakış anahtarı (importer.KimlikOnbellegi.takma_ad ile aynı): ürün kodluysa kod,
    kodsuzsa (ad) — kodlu satır kodsuz takma ada, kodsuz satır kodlu takma ada düşmez; tedarikçide ad."""
    return ("kod", kod) if hedef == "products" and kod is not None else ("ad", ad)


_YONELME = {"suppliers": "tedarikçiye", "products": "ürüne"}


def _sonraki_yukleme(conn, hedef: str, uy, kalan_id: int, birlesen: List[int]) -> Optional[str]:
    """Pano yalan söylemez (Tur 15B): birleşince birleşen yazımlar takma ad olarak saklanır ve içe aktarma birebir →
    anahtar eşleşmesi bulamazsa onları kalana bağlar. "Bir sonraki yüklemede de bu kayda bağlanır" cümlesi YALNIZ
    importer'ın gerçekten bağlayacağı yazım için kurulur; bağlamayacağı durum (aynı yazım başka kayıtta kayıtlı, takma
    ad başka kayda da bağlı → belirsiz, VKN / kod önceliği) açıkça yazılır."""
    uyeler = set([kalan_id] + birlesen)
    varlik = "tedarikci" if hedef == "suppliers" else "urun"
    kalan = dict(uy[kalan_id])
    for alan in B._DOLDUR.get(hedef, ()):            # birleşme kalanın boş VKN / kodunu doldurur
        if B._dolu(alan, kalan.get(alan)) is None:          # KPI H1: birlestir ile aynı kural
            kaynak = [uy[i][alan] for i in sorted(birlesen) if B._dolu(alan, uy[i].get(alan))]
            if kaynak:
                kalan[alan] = kaynak[0]
    satirlar = takma_ad_satirlari(hedef, [uy[i] for i in birlesen], kalan)
    ad_goster = {}
    for i in birlesen:
        t = (ad_anahtari(uy[i]["name"]), numara_anahtari(uy[i].get("code")) if hedef == "products" else None)
        ad_goster.setdefault(t, uy[i].get("code") if hedef == "products" and t[1] else uy[i]["name"])
    takma = defaultdict(set)
    if _tablo_var(conn, "birlesme_takma_adlari"):
        for a, k, kid in conn.execute("SELECT ad_anahtari, kod_anahtari, kalan_id FROM birlesme_takma_adlari "
                                      "WHERE varlik=?", (varlik,)):
            if kid not in uyeler:                    # üyelere bağlı takma adlar birleşince kalana taşınır
                takma[_arama(hedef, a, k)].add(kid)
    canli: Dict[Tuple, int] = {}                     # birleşme sonrası kalan dışındaki kayıtlar (importer önce bunlara bakar)
    sql = ("SELECT id, name, NULL FROM suppliers ORDER BY id" if hedef == "suppliers" else
           "SELECT id, name, code FROM products ORDER BY id")
    for i, ad, kod in conn.execute(sql):
        if i not in uyeler:
            canli.setdefault(_arama(hedef, ad_anahtari(ad), numara_anahtari(kod)), i)
    baglanan, sorun = [], []
    for t in satirlar:
        anahtar = _arama(hedef, *t)
        ad = ad_goster.get(t, t[0])
        if anahtar in canli:
            sorun.append(f"“{ad}” bir sonraki yüklemede kayıtlı başka bir {ETIKET[hedef]} kaydına (#{canli[anahtar]}) "
                         f"bağlanır")
        elif takma.get(anahtar):
            sorun.append(f"“{ad}” başka bir birleştirmede de takma ad — belirsiz; bir sonraki yüklemede ayrı "
                         f"{ETIKET[hedef]} açılır")
        else:
            baglanan.append(ad)
    parca = []
    if baglanan:
        liste = ", ".join(baglanan[:3]) + (" …" if len(baglanan) > 3 else "")
        if hedef == "suppliers":
            parca.append(f"{liste} yazımı bir sonraki yüklemede de bu {_YONELME[hedef]} bağlanır.")
            if kimlik_vkn(kalan.get("vkn")):
                parca.append("Satırda başka bir VKN varsa VKN önce gelir: ayrı tedarikçi açılır.")
        else:
            kodlu = [a for t, a in ad_goster.items() if t[1] is not None and a in baglanan]
            kodsuz = [a for a in baglanan if a not in kodlu]
            if kodlu:
                parca.append(f"Kod {', '.join(kodlu[:3])}{' …' if len(kodlu) > 3 else ''} bir sonraki yüklemede de "
                             f"bu ürüne bağlanır.")
            if kodsuz:
                parca.append(f"{', '.join(kodsuz[:3])}{' …' if len(kodsuz) > 3 else ''} kodsuz geldiğinde bir sonraki "
                             f"yüklemede de bu ürüne bağlanır; başka bir kodla gelirse kod önce gelir.")
    parca.extend(s + "." for s in sorun)
    if not satirlar:
        parca.append(f"Birleşen yazımlar kalanla aynı kimlik anahtarında: bir sonraki yüklemede de bu "
                     f"{_YONELME[hedef]} bağlanır.")
    return " ".join(parca) or None


def birlestir_uygula(varlik: str, kalan_id: int, ids: List[int], kullanici: str) -> Dict[str, Any]:
    hedef = VARLIK_TABLO.get(varlik)
    if hedef is None:
        raise DuzeltmeHatasi(400, "varlik: tedarikci | urun")
    birlesen = sorted({int(i) for i in ids} - {int(kalan_id)})
    conn = yaz_baglantisi()
    try:
        conn.execute("BEGIN IMMEDIATE")
        try:
            try:
                k = B.kume_birlestir(conn, varlik, int(kalan_id), birlesen)
            except (B.Atla, B.Dur) as e:
                raise DuzeltmeHatasi(409, f"Birleştirilemez: {e}")
            ozet = {"kalan": int(kalan_id), "kalan_ad": k["kalan"].get("name"),
                    "birlesen": [{"id": b["id"], "ad": b.get("name")} for b in k["birlesenler"]],
                    "tasinan": k["ozet"], "cift_silinen": k["silinen_cift"],
                    "teklif_grubu_birlesen": k["teklif_grubu_birlesen"], "liste": k["liste"],
                    "doldurulan": {a: d["yeni"] for a, d in k["doldurulan"].items()}, "not": k.get("not") or []}
            grup_id = _yeni_grup()
            kid = _kaydet(conn, kullanici, "birlestirme", hedef, int(kalan_id), "kayit", _j(k), _j(ozet), grup_id)
            takma_ad = _takma_ad_yaz(conn, varlik, hedef, int(kalan_id), k["birlesenler"], kid, kullanici)
            ic = conn.execute("PRAGMA integrity_check").fetchone()[0]
            if ic != "ok":
                raise DuzeltmeHatasi(500, f"integrity_check: {ic}")
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()
    return {"degisiklik_id": kid, "grup_id": grup_id, "takma_ad": takma_ad, **ozet}


def ayri_tut(varlik: str, ids: List[int], kullanici: str) -> Dict[str, Any]:
    hedef = VARLIK_TABLO.get(varlik)
    if hedef is None:
        raise DuzeltmeHatasi(400, "varlik: tedarikci | urun")
    ids = sorted({int(i) for i in ids})
    if len(ids) < 2:
        raise DuzeltmeHatasi(400, "En az iki kayıt")
    conn = yaz_baglantisi()
    try:
        uy = _uyeler(conn, hedef, ids)
        conn.execute("INSERT OR IGNORE INTO ayri_tutulan_kumeler(varlik, imza, adlar, kullanici) VALUES(?,?,?,?)",
                     (varlik, imza(varlik, ids), _j([uy[i]["name"] for i in ids if i in uy]), kullanici))
    finally:
        conn.close()
    return {"imza": imza(varlik, ids)}


def ayri_ac(ayri_id: int) -> Dict[str, Any]:
    conn = yaz_baglantisi()
    try:
        n = conn.execute("DELETE FROM ayri_tutulan_kumeler WHERE id=?", (int(ayri_id),)).rowcount
    finally:
        conn.close()
    if not n:
        raise DuzeltmeHatasi(404, "Kayıt bulunamadı")
    return {"acildi": True}


def ozet(conn) -> Dict[str, Any]:
    """Sekme sayıları: elle düzeltilecek açık kayıt · benzer ad kümesi (tür başına) · kayıt satırı."""
    g = gruplar(conn)
    b, gizli = benzer_sayilari(conn)
    return {"elle_duzeltilecek": g["toplam_acik"], "benzer_kume": sum(b.values()), "benzer": b, "benzer_gizli": gizli,
            "kayit": conn.execute("SELECT COUNT(*) FROM degisiklik_kaydi").fetchone()[0]}
