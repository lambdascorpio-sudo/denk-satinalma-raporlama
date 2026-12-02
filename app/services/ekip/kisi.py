"""Kişi katmanı (Tur 31-A · Mesaj 21 §4).

KİŞİ = normalize ad anahtarı: Türkçe-doğru büyük harf (i → İ, ı → I), harf/rakam dışı her şey boşluk, boşluklar tek.
"Ad Soyad" = "AD  SOYAD." Aynı anahtarın farklı yazımları kendiliğinden tek kişidir.
EŞLEME YAPILANDIRMASI settings deposunda (`ekip_kisi_esleme`, JSON; yeni tablo YOK):
  gruplar  — [{id, kanonik, anahtarlar[], yazimlar[], zaman, kullanici, geri_alindi, geri_alma_zamani}]: birleştirme;
             geri alınan grup silinmez (iz), hesapta yok sayılır.
  kodlar   — {kod anahtarı: ad}: kullanıcı kodu → ad (isteğe bağlı); ham değer bir koda eşitse önce ada çevrilir.
Eşleme KAYDI DEĞİŞTİRMEZ: yalnız hesapta kimliği bağlar (ham değer veritabanında aynen kalır).
OLASI TEKRAR ÖNERİSİ (Tur 31-C): ÇİFT kuralı — iki ad ancak SOYAD aynıysa (Türkçe harf katlamalı, çift harf
yazım hatası hoş görülür) ve ad şu farklardan biriyle ayrılıyorsa önerilir: Türkçe harf katlaması (Yilmaz ≡ YILMAZ) ·
çift harf (KAYAA ≡ KAYA) · baş harf (A.SOYAD ↔ AD SOYAD) · noktalı kısaltma (MEH.SOYAD ↔ MEHMET SOYAD) · bitişik baş
harf + soyad (ASOYAD). Harf değişikliği (AHMET/MEHMET, KAYA/KARA) ÖNERİLMEZ: başka kişidir. GEÇİŞLİ BİRLEŞTİRME YOK —
öneri ya ikilidir ya da TÜM çiftleri benzer küçük kümedir; kısa biçim birden çok tam ada uyuyorsa güven düşer
(`belirsiz`). Güven + etkilenen kayıt.
ZİNCİRLEME EŞLEME: A→B, sonra B→C birleştirmesi → A da C'ye gider (Cozucu bağları sabit noktaya kadar izler)."""
import hashlib
import json
import re
import unicodedata
import uuid
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple

ESLEME_ANAHTARI = "ekip_kisi_esleme"
_AYRAC = re.compile(r"[\W_]+")

GUVEN = {"ayni_anahtar": 1.0, "harf_katlama": 0.95, "duzenleme": 0.85, "bas_harf_soyad": 0.8, "kisaltma": 0.75,
         "bitisik": 0.7}
GUVEN_BELIRSIZ = 0.5           # kısa biçim (baş harf / kısaltma / bitişik) birden çok tam ada uyuyor
ONERI_TANIMI = {
    "ayni_anahtar": "yazımlar yalnız büyük/küçük harf, boşluk ya da noktalama farkıyla ayrılıyor (zaten tek kişi)",
    "harf_katlama": "yalnız Türkçe harf farkı (İ/I, Ş/S, Ğ/G, Ü/U, Ö/O, Ç/C), soyad aynı",
    "duzenleme": "çift yazılmış harf farkı (yazım hatası olabilir), soyad aynı",
    "bas_harf_soyad": "ad yerine baş harf, soyad aynı",
    "kisaltma": "ad noktalı kısaltmayla yazılmış, soyad aynı",
    "bitisik": "baş harf ile soyad bitişik yazılmış",
}
BELIRSIZ_NOTU = "kısa biçim birden çok kişiye uyuyor — hangisi olduğunu kayıttan doğrulayın"
_KATLA = str.maketrans("İIŞĞÜÖÇÂÎÛ", "IISGUOCAIU")


def _buyuk(s: str) -> str:
    return s.replace("i", "İ").replace("ı", "I").upper()


def ad_anahtari(v: Any) -> Optional[str]:
    if v is None:
        return None
    s = _AYRAC.sub(" ", _buyuk(str(v))).strip()
    s = " ".join(s.split())
    return s or None


def kisi_kimligi(anahtar_ya_da_ad: str) -> str:
    """URL'de taşınan kısa kimlik (adın kendisi URL'ye yazılmaz). Ad verilirse önce anahtara çevrilir."""
    a = ad_anahtari(anahtar_ya_da_ad) or ""
    return hashlib.sha1(a.encode("utf-8")).hexdigest()[:12]


# ─── Yapılandırma ───────────────────────────────────────────────────────────────────────────────────────────────────

def esleme_oku(conn) -> Dict[str, Any]:
    r = conn.execute("SELECT value FROM settings WHERE key=?", (ESLEME_ANAHTARI,)).fetchone()
    d: Dict[str, Any] = {}
    if r is not None and r[0]:
        try:
            d = json.loads(r[0])
        except ValueError:
            d = {}
    if not isinstance(d, dict):
        d = {}
    g = d.get("gruplar")
    k = d.get("kodlar")
    return {"gruplar": g if isinstance(g, list) else [], "kodlar": k if isinstance(k, dict) else {}}


def esleme_yaz(conn, d: Dict[str, Any]) -> None:
    conn.execute("INSERT OR REPLACE INTO settings(key, value) VALUES(?, ?)",
                 (ESLEME_ANAHTARI, json.dumps(d, ensure_ascii=False)))


def grup_ekle(conn, kanonik: str, yazimlar: Iterable[str], kullanici: Optional[str]) -> Dict[str, Any]:
    d = esleme_oku(conn)
    anahtarlar = sorted({a for a in (ad_anahtari(y) for y in yazimlar) if a} | {ad_anahtari(kanonik)})
    g = {"id": uuid.uuid4().hex[:12], "kanonik": " ".join(str(kanonik).split()), "anahtarlar": anahtarlar,
         "yazimlar": sorted({str(y) for y in yazimlar}), "zaman": datetime.now().isoformat(timespec="seconds"),
         "kullanici": kullanici, "geri_alindi": False, "geri_alma_zamani": None}
    d["gruplar"].append(g)
    esleme_yaz(conn, d)
    return g


def grup_geri_al(conn, grup_id: str) -> Optional[Dict[str, Any]]:
    d = esleme_oku(conn)
    for g in d["gruplar"]:
        if g.get("id") == grup_id and not g.get("geri_alindi"):
            g["geri_alindi"] = True
            g["geri_alma_zamani"] = datetime.now().isoformat(timespec="seconds")
            esleme_yaz(conn, d)
            return g
    return None


def kodlari_yaz(conn, kodlar: Dict[str, str]) -> Dict[str, str]:
    d = esleme_oku(conn)
    d["kodlar"] = {ad_anahtari(k): " ".join(str(v).split()) for k, v in kodlar.items()
                   if ad_anahtari(k) and str(v).strip()}
    esleme_yaz(conn, d)
    return d["kodlar"]


class Cozucu:
    """Ham ad → (kişi anahtarı, görünen ad). Kod tablosu önce, sonra etkin birleştirme grupları (sonraki grup önceki
    grubun üyesini yeniden bağlayabilir: son karar geçerli)."""

    def __init__(self, esleme: Dict[str, Any]):
        self.kodlar = {k: v for k, v in esleme.get("kodlar", {}).items()}
        self.bag: Dict[str, str] = {}
        self.kanonik_ad: Dict[str, str] = {}
        for g in esleme.get("gruplar", []):
            if g.get("geri_alindi"):
                continue
            hedef = ad_anahtari(g.get("kanonik"))
            if not hedef:
                continue
            self.kanonik_ad[hedef] = g["kanonik"]
            for a in g.get("anahtarlar", []):
                self.bag[a] = hedef
        # zincirleme (Tur 31-C): A→B ve B→C ⇒ A→C; döngüde (A→B→A) son karar zaten tek hedefe bağlar, yine de korunur
        for a in list(self.bag):
            h, gorulen = self.bag[a], {a}
            while h in self.bag and self.bag[h] != h and h not in gorulen:
                gorulen.add(h)
                h = self.bag[h]
            self.bag[a] = h

    def coz(self, ham: Any) -> Optional[Tuple[str, Optional[str], Optional[str]]]:
        """(kişi anahtarı, grup kanonik adı | None, kod tablosundan gelen ad | None)."""
        a = ad_anahtari(ham)
        if a is None:
            return None
        kod_adi = None
        if a in self.kodlar:
            kod_adi = self.kodlar[a]
            a = ad_anahtari(kod_adi) or a
        a = self.bag.get(a, a)
        return a, self.kanonik_ad.get(a), kod_adi


# ─── Olası tekrar önerileri ─────────────────────────────────────────────────────────────────────────────────────────

def katla(s: str) -> str:
    """Öneri karşılaştırma biçimi: Türkçe büyük harf → ASCII (İ/ı/Ş/Ğ/Ü/Ö/Ç), birleşik nokta (i̇) atılır. Kişi
    anahtarını DEĞİŞTİRMEZ (kimlik aynı kalır); yalnız 'aynı kişi olabilir' önerisinde kullanılır."""
    s = _buyuk(unicodedata.normalize("NFC", str(s)).replace("\u0307", ""))
    s = _AYRAC.sub(" ", s).translate(_KATLA)
    return " ".join(s.split())


def _tek(t: str) -> str:
    """Çift harf katlaması: KAYAA → KAYA, YILLMAZ → YILMAZ."""
    return re.sub(r"(.)\1+", r"\1", t)


def _ad_farki(x: str, y: str, nx: set, ny: set) -> Optional[Tuple[str, bool]]:
    """Ad belirteci farkı → (tür, kısa biçim mi). None = başka ad (öneri yok)."""
    if x == y:
        return "harf_katlama", False
    if _tek(x) == _tek(y):
        return "duzenleme", False
    for a, b, na in ((x, y, nx), (y, x, ny)):
        if len(a) == 1 and len(b) > 1 and b.startswith(a):
            return "bas_harf_soyad", True
        if 2 <= len(a) < len(b) and b.startswith(a) and a in na:
            return "kisaltma", True
    return None


def _cift(ka: List[str], kb: List[str], na: set, nb: set) -> Optional[Tuple[str, bool]]:
    """İki (katlanmış) ad aynı kişi olabilir mi → (en zayıf tür, kısa biçim içeriyor mu). None = önerilmez."""
    if ka == kb:
        return "harf_katlama", False
    if (len(ka) == 1) != (len(kb) == 1):
        tek, cok = (ka, kb) if len(ka) == 1 else (kb, ka)
        if len(tek[0]) >= 4 and tek[0] == cok[0][0] + cok[-1]:
            return "bitisik", len(cok[0]) > 1          # A YILMAZ ~ AYILMAZ: ikisi de kısa biçim (belirsizlik sayılmaz)
        return None
    if len(ka) < 2 or len(ka) != len(kb) or _tek(ka[-1]) != _tek(kb[-1]):
        return None
    turler, kisa = ([] if ka[-1] == kb[-1] else ["duzenleme"]), False
    for x, y in zip(ka[:-1], kb[:-1]):
        f = _ad_farki(x, y, na, nb)
        if f is None:
            return None
        turler.append(f[0])
        kisa = kisa or f[1]
    return min(turler, key=lambda t: GUVEN[t]), kisa


def _noktali(yazimlar: Iterable[str]) -> set:
    """Ham yazımlarda arkasından nokta gelen belirteçler (kısaltma işareti), katlanmış."""
    out = set()
    for y in yazimlar:
        for m in re.finditer(r"([^\W\d_]+)\s*\.", unicodedata.normalize("NFC", str(y)).replace("\u0307", "")):
            out.add(katla(m.group(1)))
    return out


def oneriler(sayac: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """sayac: anahtar → {"yazimlar": {ham: n}, "kayit": n}. Dönen: öneri grupları (güven azalan, kayıt azalan).
    GEÇİŞLİ DEĞİL: benzer çiftlerden oluşan bağlı küme yalnız TÜM çiftleri benzerse tek öneri olur; değilse her
    çift ayrı öneridir (A~B, A~C ama B≁C → iki ikili öneri; B ile C asla birlikte önerilmez)."""
    out: List[Dict[str, Any]] = []
    for a, v in sayac.items():
        if len(v["yazimlar"]) > 1:
            out.append({"tur": "ayni_anahtar", "otomatik": True, "guven": GUVEN["ayni_anahtar"], "anahtarlar": [a],
                        "yazimlar": sorted(v["yazimlar"]), "kayit": v["kayit"], "neden": ONERI_TANIMI["ayni_anahtar"],
                        "belirsiz": False})
    anahtarlar = sorted(sayac)
    kat = {a: katla(a).split() for a in anahtarlar}
    nokta = {a: _noktali(sayac[a]["yazimlar"]) for a in anahtarlar}
    # aday çiftler yalnız aynı soyad kovasında (çift harf katlanmış) ya da bitişik biçimin kovasında aranır
    kova: Dict[str, List[str]] = {}
    for a in anahtarlar:
        p = kat[a]
        if len(p) >= 2:
            kova.setdefault("S:" + _tek(p[-1]), []).append(a)
            kova.setdefault("B:" + p[0][0] + p[-1], []).append(a)
        elif p:
            kova.setdefault("B:" + p[0], []).append(a)
    kenar: Dict[Tuple[str, str], Tuple[str, bool]] = {}
    for uyeler in kova.values():
        for i, a in enumerate(uyeler):
            for b in uyeler[i + 1:]:
                k = (a, b) if a < b else (b, a)
                if k in kenar:
                    continue
                c = _cift(kat[k[0]], kat[k[1]], nokta[k[0]], nokta[k[1]])
                if c is not None:
                    kenar[k] = c
    # kısa biçimin (baş harf / kısaltma / bitişik) kaç tam ada uyduğu → belirsizlik
    kisa_aday: Dict[str, int] = {}
    for (a, b), (_t, kisa) in kenar.items():
        if kisa:
            ka = min((a, b), key=lambda x: (len("".join(kat[x])), x))
            kisa_aday[ka] = kisa_aday.get(ka, 0) + 1
    komsu: Dict[str, set] = {}
    for a, b in kenar:
        komsu.setdefault(a, set()).add(b)
        komsu.setdefault(b, set()).add(a)
    gorulen: set = set()
    kumeler: List[List[str]] = []
    for x in sorted(komsu):
        if x in gorulen:
            continue
        bilesen, yigin = set(), [x]
        while yigin:
            y = yigin.pop()
            if y not in bilesen:
                bilesen.add(y)
                yigin.extend(komsu[y] - bilesen)
        gorulen |= bilesen
        tam = all((a, b) in kenar for a in bilesen for b in bilesen if a < b)
        kumeler += [sorted(bilesen)] if tam else [list(k) for k in sorted(kenar) if k[0] in bilesen]
    for uyeler in kumeler:
        turler = {t for (a, b), (t, _s) in kenar.items() if a in uyeler and b in uyeler}
        belirsiz = any(kisa_aday.get(a, 0) > 1 for a in uyeler)
        guven = GUVEN_BELIRSIZ if belirsiz else min(GUVEN[t] for t in turler)
        neden = "; ".join(ONERI_TANIMI[t] for t in sorted(turler, key=lambda t: -GUVEN[t]))
        out.append({"tur": min(turler, key=lambda t: GUVEN[t]), "otomatik": False, "guven": guven,
                    "anahtarlar": uyeler, "yazimlar": sorted({y for a in uyeler for y in sayac[a]["yazimlar"]}),
                    "kayit": sum(sayac[a]["kayit"] for a in uyeler), "belirsiz": belirsiz,
                    "neden": neden + (f"; {BELIRSIZ_NOTU}" if belirsiz else "")})
    out.sort(key=lambda o: (o["otomatik"], -o["guven"], -o["kayit"], o["anahtarlar"]))
    return out
