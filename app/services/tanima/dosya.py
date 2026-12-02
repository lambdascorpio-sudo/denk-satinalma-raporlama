"""K1 dosya zekâsı · K3 tür tanıma · K2 profil parmak izi (Tur 14D). Yapay zekâ / model YOK — kural + kanıt.

K1 `dosya_zekasi(ham_satirlar)`: başlık satırını ilk 30 satırda bulur (metin yoğun satır + altında tutarlı tipli veri),
   iki satırlı/birleşik başlığı birleştirir, "TOPLAM / Genel Toplam / Ara Toplam", boş ve alt bilgi satırlarını ayıklar.
   Toplam satırı tabloya GİRMEZ; sayıları KONTROL TOPLAMI olarak saklanır (`kontrol_karsilastir` Önce dene'de
   "kayıtların toplamı = dosya toplamı" der). Karar ÖNERİDİR: uygulama yalnız kullanıcının geri gönderdiği
   parametrelerle (baslik_satiri · baslik_satir_sayisi · ayikla) yapılır — sessiz uygulama yok.
K3 `tur_oner(tanima)`: sipariş / talep / teklif / borç puanı tanıma kanıtlarından; kullanıcı onaylar.
K2 `imza(basliklar)` + `profil_eslestir(...)`: temizlenmiş başlık kümesi; kayıtlı profillerle örtüşme (ortak/birleşim).
Tasarım: iç kayıt."""
from __future__ import annotations

import datetime
import functools
import json
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from app.services.importer import DATA_TYPES, _float, _norm_words, bilinen_baslik

BASLIK_ARAMA = 30            # başlık satırı ilk kaç satırda aranır
VERI_ORNEGI = 12             # aday başlığın altında tutarlılığı ölçülen satır sayısı
PROFIL_ESIGI = 0.90          # K2: örtüşme ≥ bu oran → profil ÖNERİLİR (uygulanmaz)

# Toplam satırı etiketi — hücrenin TAMAMI (boşluk / iki nokta / büyük-küçük harf hariç) bu listeden biri olmalı
# (14H #1: "Toplam Kalite Seti", "Total Uyd Enerji Ltd" kayıttır, toplam satırı DEĞİL). Değer: (tür, genel toplam mı)
_TOPLAM_ETIKET = {"genel toplam": ("toplam", True), "grand total": ("toplam", True),
                  "toplam": ("toplam", False), "total": ("toplam", False),
                  "ara toplam": ("ara_toplam", False), "alt toplam": ("ara_toplam", False),
                  "subtotal": ("ara_toplam", False)}
# 14H #1: bu alanlardan biri eşlenmiş ve satırda (etiket hücresi dışında) doluysa satır ASLA ayıklanmaz — kayıttır
KIMLIK_ALANLARI = ("order_no", "req_no", "internal_req_no", "rfq_no", "quote_no", "cari_code", "cari_name",
                   "supplier_name", "supplier_vkn", "supplier_code", "product_code", "product_name")
# Anlamsız başlık (ERP'nin "Kolon7"si, Excel'in "Unnamed: 3"ü): profil imzasına ve öğrenmeye girmez
_ANLAMSIZ = re.compile(r"^(kolon|column|col|sutun|field|alan|unnamed|f)\s*\d*$|^\d+$")


def _dolu(v: Any) -> bool:
    return v is not None and str(v).strip() != ""


def _tip(v: Any) -> Optional[str]:
    """Hücre tipi: None (boş) · 'sayi' · 'tarih' · 'metin'. T17D hız: saf fonksiyon, değer (türüyle) önbellekli."""
    try:
        return _tip_onb(v)
    except TypeError:                                   # hashlenemeyen değer: önbelleksiz
        return _tip_hesapla(v)


@functools.lru_cache(maxsize=65536, typed=True)
def _tip_onb(v: Any) -> Optional[str]:
    return _tip_hesapla(v)


def _tip_hesapla(v: Any) -> Optional[str]:
    if not _dolu(v):
        return None
    if isinstance(v, bool):
        return "metin"
    if isinstance(v, (int, float)):
        return "sayi"
    if isinstance(v, (datetime.date, datetime.datetime)):
        return "tarih"
    s = str(v).strip()
    if re.fullmatch(r"\d{1,4}[./-]\d{1,2}[./-]\d{1,4}", s):
        return "tarih"
    if re.fullmatch(r"[-+]?[\d.,]*\d[\d.,]*", s):
        return "sayi"
    return "metin"


def anlamsiz_baslik(h: Any) -> bool:
    return not _norm_words(h) or bool(_ANLAMSIZ.match(_norm_words(h)))


def _satir_metni(row: List[Any]) -> List[str]:
    return [_norm_words(v) for v in row if _dolu(v)]


def _toplam_bilgi(row: List[Any]) -> Optional[Tuple[str, bool, int]]:
    """(tür 'toplam'|'ara_toplam', genel toplam mı, etiket sütunu) | None. Etiket hücresinin TAMAMI toplam etiketi
    (`_TOPLAM_ETIKET`), satırda en az bir sayı var ve etiketin dışında en çok bir metin hücresi var."""
    metin_sutun = [i for i, v in enumerate(row) if _tip(v) == "metin"]
    if not metin_sutun or len(metin_sutun) > 2:          # 16F hız: etiket + en çok bir metin şartı (aşağıda) zaten
        return None                                      # tutmaz — normalleştirmeye girmeden (sonuç AYNI)
    if not any(_tip(v) == "sayi" for v in row):
        return None
    metinler = [(i, _norm_words(row[i])) for i in metin_sutun]
    for i, w in metinler:
        e = _TOPLAM_ETIKET.get(w)
        if e and len(metinler) - 1 <= 1:
            return e[0], e[1], i
    return None


def _toplam_turu(row: List[Any]) -> Optional[str]:
    """'toplam' | 'ara_toplam' | None (bkz. `_toplam_bilgi`)."""
    b = _toplam_bilgi(row)
    return b[0] if b else None


def _kontrol_satiri(satirlar: List[Tuple[int, List[Any]]]) -> Optional[Tuple[int, List[Any]]]:
    """Kontrol toplamı satırı: genel toplam ("Genel Toplam" / "Grand Total") varsa SONUNCUSU, yoksa son "Toplam".
    Ara/alt toplam kontrol değildir."""
    genel = [(i, r) for i, r in satirlar if (_toplam_bilgi(r) or ("", False))[1]]
    duz = [(i, r) for i, r in satirlar if _toplam_turu(r) == "toplam"]
    return (genel or duz or [None])[-1]


def kimlik_koru(ayiklanan: List[Tuple[int, List[Any]]], satirlar: List[List[Any]], mapping: Dict[str, Any],
                ilk_veri_satiri: int) -> Tuple[List[Tuple[int, List[Any]]], List[List[Any]], int]:
    """14H #1: ayıklanacak satırda eşlenmiş bir KİMLİK alanı (etiket hücresi dışında) doluysa satır kayıttır —
    tabloya geri konur. `satirlar` kaynak okumasının veri satırları (ayıklanan yerde boş satır); ham satır i'nin
    yeri i - (ilk_veri_satiri - 1). Döner (kalan ayıklanan, satırlar, geri konan sayısı)."""
    kol = {c for a, c in (mapping or {}).items()
           if a in KIMLIK_ALANLARI and isinstance(c, int) and not isinstance(c, bool)}
    if not ayiklanan or not kol:
        return ayiklanan, satirlar, 0
    bas = int(ilk_veri_satiri) - 1
    kalan, geri = [], 0
    satirlar = list(satirlar)
    for i, r in ayiklanan:
        b = _toplam_bilgi(r)
        etiket = b[2] if b else None
        dolu = any(c < len(r) and c != etiket and _dolu(r[c]) for c in kol)
        if dolu and 0 <= i - bas < len(satirlar):
            satirlar[i - bas] = list(r)
            geri += 1
        else:
            kalan.append((i, r))
    return kalan, satirlar, geri


def _tutarlilik(veri: List[List[Any]], genislik: int) -> Tuple[float, int]:
    """Aday başlığın altındaki satırlarda sütun başına baskın tip payının ortalaması (dolu sütunlar) + dolu sütun sayısı."""
    paylar = []
    for c in range(genislik):
        tipler = [t for t in (_tip(r[c]) if c < len(r) else None for r in veri) if t]
        if len(tipler) >= 2:
            paylar.append(max(tipler.count(t) for t in set(tipler)) / len(tipler))
    return (sum(paylar) / len(paylar) if paylar else 0.0), len(paylar)


def _metin_satiri(row: List[Any]) -> bool:
    dolu = [v for v in row if _dolu(v)]
    return len(dolu) >= 2 and sum(1 for v in dolu if _tip(v) == "metin") / len(dolu) >= 0.8


def _birlestir(ust: List[Any], alt: List[Any], genislik: int) -> List[str]:
    """İki satırlı başlık: birleşik (merged) üst hücre, altında dolu alt başlık olan komşu sütunlara yayılır."""
    out, grup = [], None
    for c in range(genislik):
        u = str(ust[c]).strip() if c < len(ust) and _dolu(ust[c]) else ""
        a = str(alt[c]).strip() if c < len(alt) and _dolu(alt[c]) else ""
        if u:
            grup = u if a else None          # alt başlığı yoksa dikey birleşik tek sütun: yayılmaz
        elif a and grup:
            u = grup
        else:
            grup = None if not a else grup
        out.append(" ".join(p for p in (u, a) if p))
    return out


# ─── Tur 16D: başlıksız dosya (ERP dökümü 1. satırdan veriyle başlar) ────────
_KOD = re.compile(r"(?=[^ ]*\d)(?=[^ ]*[A-Za-zÇĞİÖŞÜçğıöşü])[A-Za-z0-9ÇĞİÖŞÜçğıöşü][\w./-]{2,}")
_TARIH_SAAT = re.compile(r"\d{4}-\d{1,2}-\d{1,2}([ T]\d{1,2}:\d{2}(:\d{2})?(\.\d+)?)?|"
                         r"\d{1,2}[./]\d{1,2}[./]\d{2,4}( \d{1,2}:\d{2}(:\d{2})?)?")
_VERI_TIPLERI = ("sayi", "tarih", "vkn", "kod", "para")


def ince_tip(v: Any) -> Optional[str]:
    """Başlık/veri ayrımı için hücre tipi: None · sayi · tarih · vkn (10/11 hane + sağlama) · kod (harf+rakam, boşluksuz)
    · para (para birimi kodu) · metin. K1 başlık aramasının `_tip`'i DEĞİŞMEDİ (derlem regresyonu) — bu ayrı ölçüdür."""
    if not _dolu(v):
        return None
    if isinstance(v, bool):
        return "metin"
    if isinstance(v, (datetime.date, datetime.datetime)):
        return "tarih"
    s = str(v).strip()
    from app.services.tanima.profil import PARA_BIRIMLERI, vkn_gecerli     # döngüsel içe aktarmayı önler
    if re.fullmatch(r"\d{10,11}", s) and vkn_gecerli(s):
        return "vkn"
    if isinstance(v, (int, float)):
        return "sayi"
    if _TARIH_SAAT.fullmatch(s):
        return "tarih"
    if re.fullmatch(r"[-+]?[\d.,]*\d[\d.,]*", s):
        return "sayi"
    if _norm_words(s) in PARA_BIRIMLERI and len(s) <= 4:
        return "para"
    if not anlamsiz_baslik(s) and _KOD.fullmatch(s):
        return "kod"
    return "metin"


def _baskin(tipler: List[str]) -> Optional[str]:
    """En az yarısı aynı tipse o tip (sayi/vkn aynı aile sayılır: VKN sütununda sağlamasız numara olabilir)."""
    if not tipler:
        return None
    aile = ["sayi" if t == "vkn" else t for t in tipler]
    t, n = max(((x, aile.count(x)) for x in set(aile)), key=lambda x: (x[1], x[0]))
    if n * 2 < len(aile):
        return None
    return "vkn" if t == "sayi" and tipler.count("vkn") * 2 >= len(tipler) else t


def _ayni_aile(a: Optional[str], b: Optional[str]) -> bool:
    return a is not None and b is not None and ({a, b} <= {"sayi", "vkn"} or a == b)


def baslik_tespiti(ham: List[List[Any]], en_cok: int = BASLIK_ARAMA) -> Dict[str, Any]:
    """İlk (veri genişliğinde) satır BAŞLIK mı VERİ mi? {baslik_var: True | False | None (emin değil), satir, kanit[]}.
    Veri kanıtı: satırda sayı/tarih/VKN(sağlama)/para kodu/kod deseni olan hücre VE altındaki satırlarda o sütunun
    baskın tipi aynı. Başlık kanıtı: bilinen başlık (takma ad) · hücre metin, altı sayı/tarih/kod (tip farkı).
    Karar: ≥2 veri kanıtı ve hiç başlık kanıtı yok → başlıksız (False); başlık kanıtı var, veri kanıtı yok → başlıklı;
    ≥2 bilinen başlık → başlıklı; gerisi None — arayüz sorar (sessiz karar yok)."""
    dolu_say = [(i, sum(1 for v in r if _dolu(v))) for i, r in enumerate(ham[:en_cok + VERI_ORNEGI])]
    genis = sorted(n for _, n in dolu_say if n)
    if not genis:
        return {"baslik_var": None, "satir": None, "kanit": ["dosyada dolu satır yok"]}
    tipik = genis[len(genis) // 2]
    # başlık adayı: ilk `en_cok` satırda verinin en az yarı genişliğindeki ilk satır (rapor adı / tarih satırı değil)
    f = next((i for i, n in dolu_say[:en_cok] if n >= 2 and n * 2 >= tipik), None)
    if f is None:
        return {"baslik_var": None, "satir": None, "kanit": ["iki dolu hücreli satır bulunamadı"]}
    row = ham[f]
    alt = [r for r in ham[f + 1:f + 1 + 30] if sum(1 for v in r if _dolu(v)) >= 2]
    veri, baslik, bilinen = [], [], []
    for c, v in enumerate(row):
        t0 = ince_tip(v)
        if t0 is None:
            continue
        if t0 == "metin" and bilinen_baslik(v):
            bilinen.append(f"{c + 1}. sütun '{str(v).strip()[:40]}' bilinen başlık")
            continue
        dom = _baskin([t for t in (ince_tip(r[c]) if c < len(r) else None for r in alt) if t])
        if t0 in _VERI_TIPLERI and _ayni_aile(t0, dom):
            veri.append(f"{c + 1}. sütun '{str(v).strip()[:40]}' {t0} — altındaki satırlarla aynı tip")
        elif t0 == "metin" and dom in _VERI_TIPLERI:
            baslik.append(f"{c + 1}. sütun '{str(v).strip()[:40]}' metin, altı {dom}")
    no = f + 1
    if not alt:
        karar = True if len(bilinen) >= 2 else None
    elif len(bilinen) >= 2 and len(veri) <= len(bilinen):
        karar = True
    elif len(veri) >= 2 and not baslik and not bilinen:
        karar = False
    elif (baslik or bilinen) and not veri:
        karar = True
    else:
        karar = None
    sira_notu = _sira_numarasi_satiri(row) if karar is False else None
    if sira_notu:                            # 16H: "1,2,3…" / kısa tam sayı satırı sütun numarası başlığı olabilir
        karar = None
        baslik.append(f"{no}. satır {sira_notu} — sütun numarası başlığı olabilir")
    ozet = {True: f"{no}. satır başlık", False: f"{no}. satır veri — dosyada başlık satırı yok",
            None: f"{no}. satırın başlık mı veri mi olduğu belirsiz — siz seçin"}[karar]
    kanit = [f"{ozet}: {len(veri)} veri kanıtı, {len(baslik)} tip farkı, {len(bilinen)} bilinen başlık"]
    return {"baslik_var": karar, "satir": f, "kanit": kanit + bilinen + baslik + veri}


KISA_TAMSAYI_HANE = 3        # "1".."999": sütun sıra numarası gibi başlık olabilecek tam sayı


def _sira_numarasi_satiri(row: List[Any]) -> Optional[str]:
    """16H: satırın tüm dolu hücreleri tam sayı VE (1..N ardışık ya da hepsi kısa tam sayı) ise gerekçe metni, değilse
    None. Böyle bir satır veri de olabilir başlık (sütun numarası) da — tespit 'başlıksız' diye kesin karar vermez."""
    sayilar = []
    for v in row:
        if not _dolu(v):
            continue
        if isinstance(v, bool):
            return None
        if isinstance(v, (int, float)):
            if isinstance(v, float) and not v.is_integer():
                return None
            sayilar.append(int(v))
            continue
        m = str(v).strip()
        if not m.isdigit():
            return None
        sayilar.append(int(m))
    if len(sayilar) < 2:
        return None
    if sayilar == list(range(sayilar[0], sayilar[0] + len(sayilar))) and sayilar[0] in (0, 1):
        return f"{sayilar[0]}..{sayilar[-1]} ardışık sıra"
    if all(len(str(abs(x))) <= KISA_TAMSAYI_HANE for x in sayilar):
        return "yalnız kısa tam sayılar"
    return None


def sutun_adlari(genislik: int) -> List[str]:
    """Başlıksız dosyanın SABİT sütun adları: 'Sütun 1' … 'Sütun N' (sıra numarasıyla)."""
    return [f"Sütun {i + 1}" for i in range(genislik)]


def basliksiz_imza(satirlar: List[List[Any]], genislik: Optional[int] = None) -> List[str]:
    """K2 başlıksız profil imzası: sütun sayısı + sütun başına baskın tip dizisi (konumlu). Başlıklı imzayla (normalize
    kelimeler) örtüşmez: jetonlar '#' ile başlar (normalize başlıkta '#' olamaz)."""
    ornek = [r for r in satirlar if any(_dolu(v) for v in r)][:200]
    n = genislik if genislik is not None else max((len(r) for r in ornek), default=0)
    out = ["#basliksiz", f"#sutun {n}"]
    for c in range(n):
        out.append(f"#{c + 1} {_baskin([t for t in (ince_tip(r[c]) if c < len(r) else None for r in ornek) if t]) or 'bos'}")
    return out


def basliksiz_duzen(imza_: List[str]) -> str:
    """Başlıksız düzenin kısa kimliği (imzanın özeti) — K8 öğrenme anahtarı 'Başlıksız düzen <kimlik> · Sütun k'."""
    import hashlib
    return hashlib.sha1(json.dumps(imza_, ensure_ascii=False).encode("utf-8")).hexdigest()[:8]


def ogrenme_basliklari(imza_: List[str], genislik: int) -> List[str]:
    """K8 başlıksızda: başlık adı yerine profil + konum anahtarı (aynı düzen, aynı sütun → aynı anahtar)."""
    d = basliksiz_duzen(imza_)
    return [f"Başlıksız düzen {d} · Sütun {i + 1}" for i in range(genislik)]


def dosya_zekasi(ham: List[List[Any]], en_cok: int = BASLIK_ARAMA, zorla: Optional[int] = None,
                 basliksiz: bool = False) -> Dict[str, Any]:
    """Ham satırlar (başlık dahil) → öneri:
    {baslik_satiri (0 tabanlı), baslik_satir_sayisi (1|2), basliklar, kanit, ust_satirlar [{satir, metin}],
     ayiklanan [{satir, tur: toplam|ara_toplam|bos|alt_bilgi, metin}], kontrol_toplami [{sutun, baslik, deger, satir}],
     veri_satiri (ayıklanmadan önce başlık altındaki satır sayısı)}. `ham` boşsa baslik_satiri None.
    Tur 15C: `ilk_satirlar` [{satir, metin}] (ilk `en_cok` dolu satır — "Başlık satırını değiştir" seçimi için).
    zorla (0 tabanlı): kullanıcı başka satırı başlık seçti → o satır TEK satırlı başlık olur, ayıklama ona göre
    yeniden hesaplanır; `elle` true, `oneri_satiri` motorun bulduğu satır (kanıt metni ikisini de yazar)."""
    if not ham:
        return {"baslik_satiri": None, "baslik_satir_sayisi": 1, "basliklar": [], "kanit": "dosya boş",
                "ust_satirlar": [], "ayiklanan": [], "kontrol_toplami": [], "veri_satiri": 0,
                "baslik_var": None, "baslik_kanit": ["dosya boş"], "baslik_yok": bool(basliksiz)}
    genislik = max((len(r) for r in ham[:en_cok + VERI_ORNEGI]), default=0)
    en_iyi: Optional[Tuple[float, int, int, str]] = None     # (puan, satır, satır sayısı, kanıt)
    for r in range(min(en_cok, len(ham))):
        row = ham[r]
        if not _metin_satiri(row):
            continue
        dolu = sum(1 for v in row if _dolu(v))
        for n in (1, 2):
            if n == 2 and not (r + 1 < len(ham) and _metin_satiri(ham[r + 1])):
                continue
            veri = [x for x in ham[r + n:r + n + VERI_ORNEGI] if any(_dolu(v) for v in x)]
            if len(veri) < 1:
                continue
            tut, sutun = _tutarlilik(veri, genislik)
            if sutun == 0:
                continue
            veri_genislik = max(sum(1 for v in x if _dolu(v)) for x in veri)
            if dolu * 2 < veri_genislik:                  # rapor adı / tarih satırı: verinin yarısını bile kaplamıyor
                continue
            if n == 2:
                bas = _birlestir(row, ham[r + 1], genislik)
                # alt satır verinin kendisi olmasın: altındaki satırlarda sayı/tarih bulunan bir sütunda alt satır metin
                if not any(_tip(ham[r + 1][c]) == "metin" and any(_tip(x[c]) in ("sayi", "tarih")
                                                                  for x in veri if c < len(x))
                           for c in range(min(genislik, len(ham[r + 1])))):
                    continue
                # birleşik başlık belirtisi: üstte boş, altta dolu (ya da tersi) hücre
                if not any((c < len(row) and not _dolu(row[c])) != (not _dolu(ham[r + 1][c]))
                           for c in range(min(genislik, len(ham[r + 1])))):
                    continue
            else:
                bas = [str(v).strip() if _dolu(v) else "" for v in row]
            bilinen = sum(1 for h in bas if bilinen_baslik(h))
            puan = dolu * tut + 2.0 * bilinen + (0.5 if n == 2 else 0.0)
            kanit = (f"{r + 1}. satır{' + ' + str(r + 2) + '. satır (iki satırlı başlık birleştirildi)' if n == 2 else ''}: "
                     f"{dolu} metin hücresi, {bilinen} bilinen başlık; altındaki {len(veri)} satırda sütun tipleri "
                     f"%{round(100 * tut)} tutarlı")
            if en_iyi is None or puan > en_iyi[0] + 1e-9:
                en_iyi = (puan, r, n, kanit)
    if en_iyi is None:
        bs, n, kanit = 0, 1, "başlık satırı bulunamadı (metin yoğun satır + altında tutarlı veri yok) — 1. satır varsayıldı"
    else:
        _, bs, n, kanit = en_iyi
    oneri_satiri = bs
    tespit = baslik_tespiti(ham, en_cok)
    elle = zorla is not None and 0 <= zorla < len(ham)
    if basliksiz:
        # Tur 16D: başlık satırı YOK — hiçbir satır başlık diye atlanmaz; sütun adları 'Sütun 1…N'
        bs, n = -1, 0
        kanit = "başlık satırı yok — 1. satırdan itibaren her satır kayıt; sütun adları sıra numarasıyla"
    elif elle:
        bs, n = zorla, 1
        kanit = f"{zorla + 1}. satırı siz seçtiniz (otomatik öneri {oneri_satiri + 1}. satırdı)"
    if basliksiz:
        basliklar = sutun_adlari(genislik)
    else:
        basliklar = (_birlestir(ham[bs], ham[bs + 1], genislik) if n == 2
                     else [str(v).strip() if _dolu(v) else "" for v in ham[bs]] if bs < len(ham) else [])
    ust = [{"satir": i, "metin": " · ".join(str(v).strip() for v in ham[i] if _dolu(v))[:120]}
           for i in range(max(bs, 0)) if any(_dolu(v) for v in ham[i])]
    ayiklanan, kontrol = [], []
    ilk = bs + n if not basliksiz else 0
    veri_idx = list(range(ilk, len(ham)))
    dolu_say = {i: sum(1 for v in ham[i] if _dolu(v)) for i in veri_idx}   # 16F: satır başına bir kez (büyük dosya)
    tipik = sorted(d for d in dolu_say.values() if d)
    medyan = tipik[len(tipik) // 2] if tipik else 0
    toplam_turu = {i: _toplam_turu(ham[i]) for i in veri_idx}
    son_kayit = max((i for i in veri_idx if dolu_say[i] > 1 and toplam_turu[i] is None), default=ilk - 1)
    for i in veri_idx:
        row = ham[i]
        dolu = dolu_say[i]
        tur = toplam_turu[i]
        if not (tur or (dolu == 0 and i > son_kayit) or (i > son_kayit and dolu == 1 and medyan >= 3)):
            continue                                     # ayıklanmayan kayıt satırı: metin gerekmez
        metin = " · ".join(str(v).strip() for v in row if _dolu(v))[:120]
        if tur:
            ayiklanan.append({"satir": i, "tur": tur, "metin": metin})
            if tur == "toplam":
                for c, v in enumerate(row):
                    if _tip(v) == "sayi":
                        d = _float([v], 0)
                        if d is not None:
                            kontrol.append({"sutun": c, "baslik": basliklar[c] if c < len(basliklar) else "",
                                            "deger": d, "satir": i})
        elif dolu == 0 and i > son_kayit:
            ayiklanan.append({"satir": i, "tur": "bos", "metin": ""})
        elif i > son_kayit and dolu == 1 and medyan >= 3:
            ayiklanan.append({"satir": i, "tur": "alt_bilgi", "metin": metin})
    # Kontrol toplamı: genel toplam varsa SONUNCUSU, yoksa son "Toplam" (14H #1); diğer toplamlar yalnız ayıklanır
    if kontrol:
        sec = _kontrol_satiri([(a["satir"], ham[a["satir"]]) for a in ayiklanan if a["tur"] == "toplam"])
        kontrol = [k for k in kontrol if sec is not None and k["satir"] == sec[0]]
    return {"baslik_satiri": bs, "baslik_satir_sayisi": n, "basliklar": basliklar, "kanit": kanit,
            "ust_satirlar": ust, "ayiklanan": ayiklanan, "kontrol_toplami": kontrol,
            "veri_satiri": len(veri_idx), "elle": elle, "oneri_satiri": oneri_satiri,
            # Tur 16D: ilk satır başlık mı? (None = emin değil → arayüz sorar) · baslik_yok: bu okuma başlıksız
            "baslik_var": tespit["baslik_var"], "baslik_kanit": tespit["kanit"], "baslik_yok": bool(basliksiz),
            "ilk_satirlar": [{"satir": i, "metin": " · ".join(str(v).strip() for v in ham[i] if _dolu(v))[:120]}
                             for i in range(min(en_cok, len(ham))) if any(_dolu(v) for v in ham[i])]}


def basliklari_birlestir(ust: List[Any], alt: List[Any]) -> List[str]:
    """Kaynak okuması için (sources.base): iki satırlı başlık → tek başlık listesi."""
    return _birlestir(ust, alt, max(len(ust), len(alt)))


def kontrol_karsilastir(ayiklanan: List[Tuple[int, List[Any]]], veri: Iterable[List[Any]],
                        mapping: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Önce dene: dosyanın genel toplam satırındaki her sayısal sütun ↔ kayıtların (veri satırlarının) toplamı.
    ayiklanan: [(ham satır no, satır)] — kaynak okumasında tabloya girmeyen satırlar. Dönen None: toplam satırı yok.
    {esit (hepsi), sutunlar: [{sutun, alan (eşlenmişse), dosya_toplami, kayit_toplami, fark, esit, okunamayan}],
     uyari (eşit değilse Türkçe metin)} — kapı 14G."""
    sec = _kontrol_satiri(list(ayiklanan))
    if sec is None:
        return None
    i0, satir = sec
    ters = {v: k for k, v in (mapping or {}).items() if isinstance(v, int) and not isinstance(v, bool)}
    veri = list(veri)
    out = []
    for c, v in enumerate(satir):
        if _tip(v) != "sayi":
            continue
        dosya = _float([v], 0)
        if dosya is None:
            continue
        toplam_k, okunamayan = 0.0, 0
        for r in veri:
            x = r[c] if c < len(r) else None
            if not _dolu(x):
                continue
            d = _float([x], 0)
            if d is None:
                okunamayan += 1
            else:
                toplam_k += d
        fark = round(toplam_k - dosya, 6)
        esit = abs(fark) <= max(0.01, abs(dosya) * 1e-9) and okunamayan == 0
        out.append({"sutun": c, "alan": ters.get(c), "dosya_toplami": dosya, "kayit_toplami": round(toplam_k, 6),
                    "fark": fark, "esit": esit, "okunamayan": okunamayan})
    if not out:
        return None
    hepsi = all(s["esit"] for s in out)
    uyari = None if hepsi else (
        "Kayıtların toplamı dosyadaki toplam satırıyla tutmuyor: "
        + "; ".join(f"sütun {s['sutun'] + 1}{' (' + s['alan'] + ')' if s['alan'] else ''} dosya {s['dosya_toplami']:g}, "
                    f"kayıtlar {s['kayit_toplami']:g}" + (f", okunamayan {s['okunamayan']}" if s["okunamayan"] else "")
                    for s in out if not s["esit"]))
    return {"satir": i0, "esit": hepsi, "sutunlar": out, "uyari": uyari}


# ─── K3 tür tanıma ───────────────────────────────────────────────────────────
# Tür başına AYIRT EDİCİ alanlar (VERİ TANIMI): bir sipariş dökümünü teklif/talep/cari dökümünden ayıran sütunlar.
TUR_ALANLARI = {
    "orders": ("order_no", "supplier_name", "product_name", "unit_price", "amount_excl_tax", "approval_date"),
    "requisitions": ("req_no", "request_date", "requestor", "product_name", "quantity"),
    "quotes": ("price", "rfq_no", "internal_req_no", "supplier_name", "quote_date"),
    "ledger": ("cari_code", "debt", "credit", "balance"),
}
TUR_VERI_TURU = {"orders": ("orders",), "requisitions": ("requisitions",), "quotes": ("quotes",),
                 "ledger": ("ledger",)}
TUR_ETIKET = {"orders": "sipariş", "requisitions": "talep", "quotes": "teklif", "ledger": "borç/alacak (cari)"}
TUR_FARK_ESIGI = 15.0        # en iyi tür ile ikinci arasında bu kadar puan yoksa "emin değil" — kullanıcı seçer
# Tur 15C (m13-tanima C): en iyi türün puanı bu eşiğin altındaysa dosya "hiçbir türe uymuyor" — tür ÖNERİLMEZ, kullanıcı
# elle seçer. Ölçüm (15C, tests/fixtures/erp_dokumleri 11 dosya): doğru türün en düşük puanı 27,5 (cari dökümü) →
# eşik 20 derlemdeki hiçbir bilinen dosyayı "uymuyor" yapmaz. Derlem büyüdükçe yeniden ölçülür; arayüz sayıyı yanıttan yazar.
TUR_UYUM_ESIGI = 20.0
_DEGER = {"KESIN": 1.0, "ONERI": 0.5}


def sablon_turu(basliklar: Iterable[Any]) -> Optional[str]:
    """Tur 18E3: dosyanın başlıkları bir veri türünün ŞABLON başlıklarıyla (içe aktarma alan etiketleri — Denk şablonu
    bu adlarla gelir) birebir aynıysa o tür, değilse None. Koşul: anlamlı her başlık o türün bir alan etiketine TAM
    eşit (kelime normalize), türün zorunlu alanlarının etiketlerinin hepsi var, en az 3 başlık ve bu koşulu TEK tür
    sağlıyor. Kök neden: tür puanı ayırt edici alanların sütun kademesinden gelir; şablon başlığı içerik kanıtı
    olmadan ÖNERİ kademesinde kalır (ör. teklif 70, ortak sütunlardan sipariş 60 → fark 10 < 15, "belirsiz")."""
    dolu = {_norm_words(h) for h in basliklar if not anlamsiz_baslik(h)}
    if len(dolu) < 3:
        return None
    uyan = []
    for dt, tanim in DATA_TYPES.items():
        alanlar = tanim.get("fields") or {}
        etiketler = {_norm_words(a.get("label", "")) for a in alanlar.values()}
        zorunlu = {_norm_words(a.get("label", "")) for a in alanlar.values() if a.get("required")}
        if dolu <= etiketler and zorunlu <= dolu:
            uyan.append(dt)
    return uyan[0] if len(uyan) == 1 and uyan[0] in TUR_VERI_TURU else None


def tur_oner(tanima: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """tanima (tani_hepsi çıktısı) → {tur, veri_turleri, puan, emin, kanit [metin], puanlar {tur: puan}}.
    Puan (0–100) = %60 ayırt edici alanların bulunuşu (KESİN 1, ÖNERİ 0,5) + %40 dosya sütunlarının o türün alanına
    düşme oranı. Her türün tek veri türü vardır (T16B: sipariş ayrımı Sipariş Tipi sütunundan). Otomatik uygulanmaz."""
    if not tanima or not tanima.get("turler"):
        return None
    sutun_sayisi = sum(1 for s in tanima.get("sutunlar", []) if s.get("doluluk"))
    puanlar, kanitlar = {}, {}
    for tur, dts in TUR_VERI_TURU.items():
        sonuc = tanima["turler"].get(dts[0]) or {}
        ayirt = TUR_ALANLARI[tur]
        bulunan = [(f, sonuc[f]) for f in ayirt if f in sonuc and sonuc[f]["kademe"] in _DEGER]
        a = sum(_DEGER[r["kademe"]] for _, r in bulunan) / len(ayirt)
        dusen = {r["sutun"] for r in sonuc.values() if r.get("kademe") in _DEGER and r.get("sutun") is not None}
        k = len(dusen) / sutun_sayisi if sutun_sayisi else 0.0
        puanlar[tur] = round(100 * (0.6 * a + 0.4 * k), 1)
        # 19C ek: kanıtta alan TÜRKÇE etiketiyle (DATA_TYPES label), ham alan anahtarı (order_no) ekrana çıkmaz
        etiket = {f: a.get("label") or f for f, a in DATA_TYPES.get(dts[0], {}).get("fields", {}).items()}
        kanitlar[tur] = ([f"{r['baslik']} → {etiket.get(f, f)} ({'kesin' if r['kademe'] == 'KESIN' else 'öneri'})"
                          for f, r in bulunan]
                         + [f"dosyadaki {sutun_sayisi} dolu sütunun {len(dusen)}'i {TUR_ETIKET[tur]} alanına düştü"])
    sirali = sorted(puanlar.items(), key=lambda x: -x[1])
    (en, p1), (ikinci, p2) = sirali[0], sirali[1]
    emin = p1 - p2 >= TUR_FARK_ESIGI and p1 > 0
    kanit = kanitlar[en] + ([] if emin else [f"ikinci aday {TUR_ETIKET[ikinci]} ({p2:g}) yakın — türü siz seçin"])
    uymuyor = p1 < TUR_UYUM_ESIGI
    if uymuyor:
        emin = False
    sablon = sablon_turu(s.get("baslik") for s in tanima.get("sutunlar", []))
    if sablon is not None:                           # Tur 18E3: şablon başlıkları birebir → tür KESİN (puan farkı aranmaz)
        en, p1 = sablon, puanlar[sablon]
        p2 = max((p for t, p in puanlar.items() if t != sablon), default=0.0)
        emin, uymuyor = True, False
        kanit = kanitlar[en] + [f"başlıklar {TUR_ETIKET[en]} şablonunun başlıklarıyla birebir aynı — tür kesin"]
    adaylar = [{"tur": t, "veri_turleri": list(TUR_VERI_TURU[t]), "puan": p, "kanit": kanitlar[t]} for t, p in sirali]
    return {"tur": en, "veri_turleri": list(TUR_VERI_TURU[en]), "puan": p1, "emin": emin, "fark": round(p1 - p2, 1),
            "kanit": kanit, "puanlar": puanlar, "uymuyor": uymuyor, "uyum_esigi": TUR_UYUM_ESIGI, "adaylar": adaylar}


# ─── K2 profil parmak izi ────────────────────────────────────────────────────

def imza(basliklar: Iterable[Any]) -> List[str]:
    """Temizlenmiş başlık kümesi (sıralı): kelime normalize, boş ve anlamsız ("Kolon7") başlık düşer. Sütun SIRASI
    imzaya girmez (aynı ERP dökümü sütun sırası değişse de tanınır)."""
    return sorted({_norm_words(h) for h in basliklar if not anlamsiz_baslik(h)})


def imza_yukle(metin: Optional[str]) -> Optional[List[str]]:
    try:
        v = json.loads(metin) if metin else None
    except ValueError:
        return None
    return [str(x) for x in v] if isinstance(v, list) else None


def _sablon_basliklari(esleme: Dict[str, Any]) -> List[str]:
    return sorted({_norm_words(v) for v in esleme.values() if isinstance(v, str) and _norm_words(v)})


def profil_eslestir(basliklar: List[Any], sablonlar: List[Dict[str, Any]],
                    dosya_imzasi: Optional[List[str]] = None) -> Dict[str, Any]:
    """Dosya başlıkları × kayıtlı eşleme profilleri (import_templates satırları: id, name, data_type, mapping, imza).
    İmzası olan profil: örtüşme = ortak / birleşim (yeni VE kaybolan sütun oranı düşürür). İmzası olmayan eski profil:
    eşlemedeki başlık adları üzerinden ortak / eşleme başlığı (kaynak='esleme_basliklari'). Sayı eşlemeli (eski, sütun
    sıralı) profil karşılaştırılamaz → aday olmaz. ≥ PROFIL_ESIGI → `oneri` (UYGULANMAZ; kullanıcı onaylar).
    Tur 16D: `dosya_imzasi` (başlıksız dosya: `basliksiz_imza`) verilirse başlık kümesi yerine o karşılaştırılır ve
    eşleme SÜTUN KONUMUYLA uygulanır (sayı değer = konum; 'Sütun k' adı = k-1 konumu).
    Dönen: {oneri | None, adaylar [≤3, orana göre], esik}."""
    konumlu = dosya_imzasi is not None
    dosya = list(dosya_imzasi) if konumlu else imza(basliklar)
    ds = set(dosya)
    konum: Dict[str, int] = {}
    for i, h in enumerate(basliklar):
        konum.setdefault(_norm_words(h), i)
    adaylar = []
    for s in sablonlar:
        esleme = s.get("mapping") or {}
        if isinstance(esleme, str):
            try:
                esleme = json.loads(esleme)
            except ValueError:
                esleme = {}
        kayitli = imza_yukle(s.get("imza"))
        kaynak = "imza"
        if kayitli is None:
            kayitli, kaynak = _sablon_basliklari(esleme), "esleme_basliklari"
        if not kayitli:
            continue
        ks = set(kayitli)
        ortak = len(ks & ds)
        toplam = len(ks | ds) if kaynak == "imza" else len(ks)
        oran = ortak / toplam if toplam else 0.0
        es, kaybolan_alan = {}, []
        for alan, v in esleme.items():
            if isinstance(v, str):
                c = konum.get(_norm_words(v))
                if c is None:
                    kaybolan_alan.append({"alan": alan, "baslik": v})
                else:
                    es[alan] = c
            elif konumlu and isinstance(v, int) and not isinstance(v, bool):
                if 0 <= v < len(basliklar):
                    es[alan] = v
                else:
                    kaybolan_alan.append({"alan": alan, "baslik": f"Sütun {v + 1}"})
        adaylar.append({
            "sablon_id": s.get("id"), "ad": s.get("name"), "veri_turu": s.get("data_type"), "kaynak": kaynak,
            "ortak": ortak, "toplam": toplam, "oran": round(oran, 4), "esleme": es, "kaybolan_alanlar": kaybolan_alan,
            "yeni_sutunlar": [{"sutun": konum[h], "baslik": basliklar[konum[h]]} for h in dosya if h not in ks]
            if kaynak == "imza" and not konumlu else [],
            "kaybolan_basliklar": sorted(ks - ds)})
    adaylar.sort(key=lambda a: (-a["oran"], -a["ortak"], str(a["ad"])))
    oneri = adaylar[0] if adaylar and adaylar[0]["oran"] >= PROFIL_ESIGI else None
    # İki profil aynı oranla eşiği geçiyorsa hangisi olduğu belirsizdir → öneri yok, adaylar görünür
    if oneri and len(adaylar) > 1 and adaylar[1]["oran"] == oneri["oran"] and adaylar[1]["oran"] >= PROFIL_ESIGI:
        oneri = None
    return {"oneri": oneri, "adaylar": adaylar[:3], "esik": PROFIL_ESIGI}
