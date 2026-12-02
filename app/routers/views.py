"""
Kayıtlı görünümler (Tur 5 D, şema: `saved_views` — kullanıcı Tur 5 onayı).

Görünüm = adresin adlandırılmış hâli: ekran + durum (firma, yıl, alan süzgeçleri, sekme). YETKİ TAŞIMAZ:
paylaşılan görünümü açan kullanıcı veriyi KENDİ firma yetkisiyle görür (durum yalnız URL'ye yazılır; veri
uçları her istekte firma_kapsami + gölge görünümlerle süzer). Kurallar:
  - listele: kendi görünümlerim + başkalarının PAYLAŞILAN görünümleri
  - kaydet: her oturumlu kullanıcı (izleyici dahil — kendi görünümü)
  - güncelle / yeniden adlandır / sil: YALNIZ SAHİBİ (yönetici dahil başkası 403; görmediği kayıt 404)
Durum JSON'u biçim olarak doğrulanır (bilinmeyen anahtar, tip, boyut → 422/400); süzgeç SÖZDİZİMİ denetlenir
ama alanın bugün var olması aranmaz: alan sonradan kalkarsa görünüm açılır, eksik süzgeç çizgili çip kalır.

KOD İLE SAKLAMA (KAPI Ş3): firma ve kimlik alanları (tedarikçi, kategori) KİMLİKLE değil kodla saklanır (firma
kodu; tedarikçi kodu/VKN/ad; kategori adı). Okurken OKUYANIN kapsamında koddan kimliğe çözülür — "Tüm Veriler sil +
yeniden içe aktar" sonrası kimlik başka firmaya kaysa da görünüm doğru firmayı açar; kod yoksa "bulunamadı".
Tesis (Tur 77): firma kodu + tesis kodu + etiket; çıplak tesis kodu kimlik değildir. Kapı kapalıyken süzgeç düşer ve sayılır.
AYIKLAMA (KAPI Ş1): paylaşılan görünüm alıcıya giderken alıcının göremediği firma/tedarikçi/kategori ve alıcının
kapsamında geçmeyen değer metinleri yanıttan ÇIKARILIR; `dropped` = uygulanmayan süzgeç sayısı (nedeni ayrılmaz —
yetkisiz mi yok mu, sızmaz). Böylece uygulanan adres 403'e düşmez, oturum denetimini tetiklemez.
"""
import json
import re
from typing import List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field, field_validator

from app.auth import get_current_user, okuyan_uid
from app.database import get_db, satinalmaci_gizli
from app.services.kimlik import numara_anahtari, vkn_gecerli_mi
from app.services import tablo_filtre as TF
from app.services import tesis as tesis_svc
from app.services.analytics.icgoru import veri_disi_yazim
from app.filters import (ALAN_ONEK, SERBEST_DUZEY, STANDART_ALANLAR, SUZGEC_EN_COK, AlanSuzgeci, alan_ifadesi,
                         bosluk_kirp, deger_kacir, f_ayristir, f_ayristir_op, kendi_adi_suzgeci_mi, kendi_adlari,
                         kimlik_alani_mi, kisi_izni, kisi_suzgeci_var, _KANONIK_KIMLIK_RE)

router = APIRouter()

_EKRAN_RE = re.compile(r"[a-z0-9-]{1,40}")
_SEKME_RE = re.compile(r"[a-z0-9_-]{1,40}")
DURUM_EN_COK = 16000    # durum JSON'unun en çok baytı (Mesaj 30: tablo görünümü sütun listesi taşır)
_SIRALAMA_RE = re.compile(r"(alan:)?[a-z0-9_]{1,64}(:(asc|desc))?")


def ekran_adi(tablo: str) -> str:
    """Tablo görünümünün ekran adı (saved_views.screen)."""
    return f"tablo-{tablo}"
AD_EN_COK = 80


class ViewState(BaseModel):
    """Görünümün taşıdığı durum — URL'deki anahtarların birebir karşılığı."""
    model_config = {"extra": "forbid"}
    firma: Optional[int] = Field(None, ge=1)
    yil: Optional[int] = Field(None, ge=2000, le=2100)
    f: List[str] = Field(default_factory=list, max_length=SUZGEC_EN_COK)
    sekme: Optional[str] = None
    # Mesaj 30 — tablo görünümü (ekran adı `tablo-<tablo>`): tablo filtresi + sıralama + görünen sütunlar
    tablo: Optional[str] = None
    tf: List[str] = Field(default_factory=list, max_length=TF.TF_EN_COK)
    siralama: Optional[str] = Field(None, max_length=90)
    sutunlar: List[str] = Field(default_factory=list, max_length=300)
    varsayilan: bool = False
    yildiz: bool = False
    # Tur 46-A (Mesaj 34): "Benim verilerim" işareti — saklanırken ad DEĞİL işaret durur; açılırken AÇANIN satınalmacı
    # adlarına çözülür (`f=satinalmaci:a|b`). Paylaşılan görünümde Elif'in adı başkasına geçmez.
    benim: bool = False

    @field_validator("tablo")
    @classmethod
    def _tablo(cls, v):
        if v is not None and v not in TF.TABLOLAR:
            raise ValueError("bilinmeyen tablo")
        return v

    @field_validator("tf")
    @classmethod
    def _tf(cls, v):
        try:
            TF.tf_sozdizimi(v)
        except ValueError as e:
            raise ValueError(f"tablo filtresi biçimi geçersiz: {e}")
        return v

    @field_validator("siralama")
    @classmethod
    def _siralama(cls, v):
        if v is not None and not _SIRALAMA_RE.fullmatch(v):
            raise ValueError("sıralama biçimi sütun:asc|desc olmalı")
        return v

    @field_validator("sutunlar")
    @classmethod
    def _sutunlar(cls, v):
        if any(not TF._SUTUN_RE.fullmatch(x or "") for x in v):
            raise ValueError("sütun adı geçersiz")
        return list(dict.fromkeys(v))

    @field_validator("f")
    @classmethod
    def _f(cls, v):
        try:
            alanlar = f_ayristir(v)
        except ValueError as e:
            raise ValueError(f"süzgeç biçimi geçersiz: {e}")
        # standart alan beyaz listesi sabittir → kayıtta denetlenir; serbest alanın varlığı açılışta
        if any(a not in STANDART_ALANLAR and not a.startswith(ALAN_ONEK) for a, _ in alanlar):
            raise ValueError("bilinmeyen süzgeç alanı")
        return v

    @field_validator("sekme")
    @classmethod
    def _sekme(cls, v):
        if v is not None and not _SEKME_RE.fullmatch(v):
            raise ValueError("sekme adı geçersiz")
        return v


def _ad(v: str) -> str:
    v = (v or "").strip()
    if not v or len(v) > AD_EN_COK or any(ord(c) < 32 for c in v):
        raise ValueError(f"ad 1–{AD_EN_COK} karakter olmalı")
    return v


class ViewCreate(BaseModel):
    name: str
    screen: str
    state: ViewState
    shared: bool = False

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        return _ad(v)

    @field_validator("screen")
    @classmethod
    def _screen(cls, v):
        if not _EKRAN_RE.fullmatch(v or ""):
            raise ValueError("ekran adı geçersiz")
        return v


class ViewUpdate(BaseModel):
    name: Optional[str] = None
    state: Optional[ViewState] = None
    shared: Optional[bool] = None

    @field_validator("name")
    @classmethod
    def _name(cls, v):
        return None if v is None else _ad(v)


SURUM = 2   # saklama biçimi: firma / kimlik alanları KODLA (Ş3)
KIMLIK_ALANLARI = ("tedarikci", "kategori", "kategori_agaci", "urun", "tesis")   # 36-C: ağaç = kategori · 45-C: ürün · 77: tesis
KATEGORI_ALANLARI = ("kategori", "kategori_agaci")     # yalnız bunlar kategori adıyla saklanır; başka kimlik kategori sanılmaz
# Tur 77: gölge tesisler + companies: kaydedenin göremediği tesis satır döndürmez
_TESIS_KOD_SQL = ("SELECT c.code, t.tesis_kodu, " + tesis_svc.tesis_etiket_sql("t", "c") +
                  " FROM tesisler t JOIN companies c ON c.id = t.company_id WHERE t.id = ?")


def _kimlik_kodu(conn, alan: str, kid: int) -> Optional[dict]:
    """Kimlik → kalıcı kod (kaydedenin kapsamında; göremediği kimlik yok sayılır)."""
    if alan == "tedarikci":
        r = conn.execute("SELECT supplier_code, vkn, name FROM suppliers WHERE id = ?", (kid,)).fetchone()
        return None if r is None else {"kod": r[0], "vkn": r[1], "ad": r[2]}
    if alan == "urun":      # Tur 45-C: ürün kimliği kategori sanılmasın — ürün kodu (+ ad) ile saklanır
        r = conn.execute("SELECT code, name FROM products WHERE id = ?", (kid,)).fetchone()
        return None if r is None else {"kod": r[0], "ad": r[1]}
    if alan == "tesis":     # Tur 77: tesis kimliği kategori sanılmasın; firma + tesis kodu kalıcı, etiket yalnız uyarı metni
        r = conn.execute(_TESIS_KOD_SQL, (kid,)).fetchone()
        return None if r is None else {"firma": r[0], "kod": r[1], "ad": r[2]}
    if alan not in KATEGORI_ALANLARI:
        return None
    r = conn.execute("SELECT name FROM product_categories WHERE id = ?", (kid,)).fetchone()
    return None if r is None else {"ad": r[0]}


def _koddan_kimlik(conn, alan: str, kod: dict) -> List[int]:
    """Kod → OKUYANIN kapsamındaki kimlik(ler). Tedarikçi: kod, VKN, ad sırasıyla ilk eşleşen anahtar."""
    if alan == "tedarikci":
        for sutun, anahtar in (("supplier_code", "kod"), ("vkn", "vkn"), ("name", "ad")):
            v = kod.get(anahtar)
            if anahtar == "vkn" and not vkn_gecerli_mi(v):      # KPI H1: yer tutucu VKN kimlik değil → ada geç
                continue
            if isinstance(v, str) and v:
                ids = [r[0] for r in conn.execute(f"SELECT id FROM suppliers WHERE {sutun} = ? ORDER BY id", (v,))]
                if ids:
                    return ids
        return []
    if alan == "urun":
        for sutun, anahtar in (("code", "kod"), ("name", "ad")):
            v = kod.get(anahtar)
            if isinstance(v, str) and v:
                ids = [r[0] for r in conn.execute(f"SELECT id FROM products WHERE {sutun} = ? ORDER BY id", (v,))]
                if ids:
                    return ids
        return []
    if alan == "tesis":     # Tur 77: firma + tesis anahtarı ("1" = "01"), sonra birebir kod; etiketle aranmaz, ad değişebilir
        firma, tk = kod.get("firma"), kod.get("kod")
        if not (isinstance(firma, str) and firma and isinstance(tk, str) and tk):
            return []
        for sutun, v in (("tesis_anahtari", numara_anahtari(tk)), ("tesis_kodu", tk)):
            ids = [r[0] for r in conn.execute(
                f"SELECT t.id FROM tesisler t JOIN companies c ON c.id = t.company_id WHERE c.code = ? AND t.{sutun} = ? "
                "ORDER BY t.id", (firma, v))]
            if ids:
                return ids
        return []
    if alan not in KATEGORI_ALANLARI:
        return []
    v = kod.get("ad")
    if not isinstance(v, str) or not v:
        return []
    return [r[0] for r in conn.execute("SELECT id FROM product_categories WHERE name = ? ORDER BY id", (v,))]


def _durum_json(conn, state: ViewState) -> str:
    """Gelen durum (kimlikli, URL biçimi) → saklama biçimi (kodlu). Kaydedenin göremediği kimlik → 400."""
    if not kisi_izni() and kisi_suzgeci_var(state.f) and not kendi_adi_suzgeci_mi(conn, f_ayristir_op(state.f)):
        # Tur 45-C: kişi alanı (satınalmacı) süzgeci yalnız `ekip.kisi` izniyle — veri ucuyla aynı ret. Tur 47-L: `benim`
        # işareti ve kaydedenin KENDİ adları izin istemez (benim açılışta OKUYANIN adlarına çözülür)
        raise HTTPException(403, "Bu süzgeç alanı profilinize açık değil")
    firma = None
    if state.firma is not None:
        r = conn.execute("SELECT code FROM companies WHERE id = ?", (state.firma,)).fetchone()
        if r is None:
            raise HTTPException(400, "Görünümdeki firma bulunamadı")
        firma = {"kod": r[0]}
    f_metin, f_kimlik = [], []
    for raw in state.f:
        (alan, vals), = f_ayristir([raw])
        if not kimlik_alani_mi(alan):
            f_metin.append(raw)
            continue
        kodlar: List[dict] = []
        kanonik = STANDART_ALANLAR[alan].get("kanonik_kimlik")
        for ham in vals:
            v = bosluk_kirp(ham)
            if not v:
                continue
            # Tur 77: "0502" tesis 502 sayılmaz (filters kanonik_kimlik kuralı, veri ucu da 400 verir)
            gecerli = v.isdigit() and len(v) <= 12 and (not kanonik or _KANONIK_KIMLIK_RE.fullmatch(ham))
            kod = _kimlik_kodu(conn, alan, int(v)) if gecerli else None
            if kod is None:
                raise HTTPException(400, "Görünümdeki süzgeç değeri bulunamadı")
            if kod not in kodlar:
                kodlar.append(kod)
        f_kimlik.append({"alan": alan, "kodlar": kodlar, "bos": any(not bosluk_kirp(v) for v in vals)})
    d = {"surum": SURUM, "firma": firma, "yil": state.yil, "f": f_metin, "fk": f_kimlik, "sekme": state.sekme}
    if state.benim:
        d["benim"] = True
    if state.tablo is not None:     # Mesaj 30: tablo görünümü (değerler metin — kimlik yok, kodla saklamaya gerek yok)
        d.update({"tablo": state.tablo, "tf": list(state.tf), "siralama": state.siralama,
                  "sutunlar": list(state.sutunlar), "varsayilan": state.varsayilan, "yildiz": state.yildiz})
    s = json.dumps(d, ensure_ascii=False, separators=(",", ":"))
    if len(s.encode("utf-8")) > DURUM_EN_COK:
        raise HTTPException(400, "Görünüm durumu çok büyük")
    return s


def _deger_var(conn, s: AlanSuzgeci, deger: str) -> bool:
    """Değer OKUYANIN kapsamındaki siparişlerde geçiyor mu (gölge görünümler)."""
    e, xp = alan_ifadesi(s)
    frm = ("FROM purchase_orders po" if s.duzey == "siparis" else
           "FROM order_items oi JOIN purchase_orders po ON po.id = oi.order_id "
           "LEFT JOIN products p ON p.id = oi.product_id")
    return conn.execute(f"SELECT 1 {frm} WHERE {e} = ? LIMIT 1", xp + [deger]).fetchone() is not None


def _metin_suzgecini_ayikla(conn, raw: str) -> Tuple[Optional[str], int]:
    """Paylaşılan görünümün metin süzgeci → yalnız alıcının kapsamında geçen değerler (+ düşen sayısı)."""
    try:
        (alan, vals), = f_ayristir([raw])
    except ValueError:
        return None, 1
    varlik = None
    if alan.startswith(ALAN_ONEK):
        r = conn.execute("SELECT entity FROM field_registry WHERE key = ?", (alan[len(ALAN_ONEK):],)).fetchone()
        if r is None or r[0] not in SERBEST_DUZEY:
            return None, max(1, sum(1 for v in vals if bosluk_kirp(v)))
        varlik, duzey = r[0], SERBEST_DUZEY[r[0]]
    elif alan in STANDART_ALANLAR:
        duzey = STANDART_ALANLAR[alan]["duzey"]
    else:
        return None, 1
    s = AlanSuzgeci(alan, (), False, duzey, varlik)
    kalan: List[str] = []
    dusen, bos = 0, False
    for v in vals:
        v = bosluk_kirp(v)
        if not v:
            bos = True
        elif _deger_var(conn, s, v):
            kalan.append(v)
        else:
            dusen += 1
    if not kalan and not bos:
        return None, dusen
    return alan + ":" + "|".join([deger_kacir(v) for v in kalan] + ([""] if bos else [])), dusen


BENIM_AD = "Benim verilerim"
SISTEM_GORUNUM_ID = 0       # sistem görünümü: saklanmaz (saved_views kimliği 1'den başlar) → değiştirilemez/silinemez
TANIMSIZ_UYARI = "Profilinizde satınalmacı adı tanımlı değil — yöneticinize iletin"
BENIM_IZINSIZ_UYARI = "Satınalmacı süzgeci profilinize açık değil — uygulanmadı"
TESIS_KAPALI_UYARI = "Tesis süzgeci şu an kapalı — uygulanmadı"


# Tur 53-P5: görünüm durumunda satınalmacı adı taşıyan tablo sütunları (standart + serbest)
SATINALMACI_GORUNUM_SUTUNLARI = frozenset({"buyer", "alan:buyer", "alan:satinalmaci"})


def _tf_sutunu(ham: str) -> Optional[str]:
    try:
        return TF.tf_parcala(ham)[0]
    except ValueError:
        return None


def _benim_suzgeci(conn, uid: Optional[int]) -> Optional[str]:
    """Açan kullanıcının satınalmacı adları → `satinalmaci:a|b` (değerler kaçışlı); tanımsızsa None."""
    from app.routers.auth import kullanici_satinalmaci_adlari      # döngüsel içe aktarmayı önler
    adlar = kullanici_satinalmaci_adlari(conn, uid) if uid is not None else []
    return ("satinalmaci:" + "|".join(deger_kacir(a) for a in adlar)) if adlar else None


def _coz(conn, ham: str, mine: bool, kapsam=None, okuyan: Optional[int] = None) -> Tuple[dict, int, List[str]]:
    """Saklanan durum → OKUYANIN kapsamında URL durumu {firma, yil, f, sekme} + düşen sayısı + uyarılar.
    Sahibe ayrıntılı "bulunamadı"; başkasına yalnız sayı (neyin düştüğü sızmaz). Tur 46-A: `benim` işareti OKUYANIN
    (`okuyan`) satınalmacı adlarına çözülür; kişi izni yoksa düşer (sayılır), ad tanımsızsa uyarı."""
    try:
        d = json.loads(ham)
    except (TypeError, ValueError):
        d = {}
    if not isinstance(d, dict):
        d = {}
    dusen, uyari = 0, []
    firma = None
    fd = d.get("firma")
    if isinstance(fd, dict) and isinstance(fd.get("kod"), str):
        r = conn.execute("SELECT id FROM companies WHERE code = ?", (fd["kod"],)).fetchone()
        if r is None:
            dusen += 1
            uyari.append(f"Firma {fd['kod']} bulunamadı")
        else:
            firma = r[0]
    f_out: List[str] = []
    for raw in d.get("f") or []:
        if not isinstance(raw, str):
            continue
        if not kisi_izni() and kisi_suzgeci_var([raw]) and not (
                okuyan is not None and kendi_adi_suzgeci_mi(conn, f_ayristir_op([raw]), okuyan)):
            # Tur 45-C: okuyanın kişi izni yoksa kişi alanı süzgeci UYGULANMAZ ve sayılır (sessiz düşmez: uyarı)
            dusen += 1
            if mine:
                uyari.append("Satınalmacı süzgeci profilinize açık değil — uygulanmadı")
            continue
        if mine:
            f_out.append(raw)
            continue
        yeni, n = _metin_suzgecini_ayikla(conn, raw)
        dusen += n
        if yeni:
            f_out.append(yeni)
    for x in d.get("fk") or []:
        if not isinstance(x, dict) or x.get("alan") not in KIMLIK_ALANLARI:
            continue
        if x["alan"] == "tesis" and not tesis_svc.boyut_acik(conn):
            # Tur 77: kapı kapalı: süzgeç uygulanmaz ama sayılır, sessiz düşmez; kayıt ve okuma kapıyı açmaz
            n = len(x.get("kodlar") or []) + (1 if x.get("bos") is True else 0)
            dusen += n
            if n and mine:
                uyari.append(TESIS_KAPALI_UYARI)
            continue
        ids: List[int] = []
        for kod in x.get("kodlar") or []:
            bulunan = _koddan_kimlik(conn, x["alan"], kod) if isinstance(kod, dict) else []
            if not bulunan:
                dusen += 1
                ad = kod.get("ad") if isinstance(kod, dict) else None
                uyari.append(" ".join(p for p in (STANDART_ALANLAR[x["alan"]]["label"], ad, "bulunamadı") if p))
            ids += [i for i in bulunan if i not in ids]
        bos = x.get("bos") is True
        if ids or bos:
            f_out.append(x["alan"] + ":" + "|".join([str(i) for i in ids] + ([""] if bos else [])))
    benim, tanimsiz = False, False
    if d.get("benim") is True:
        # Tur 47-L (KAPI kararı): `benim` OKUYANIN kendi adlarına çözülür — kişi izni istemez
        if (okuyan is None and not kisi_izni()) or satinalmaci_gizli():     # 53-P5: ad anahtarı kapalı → yok
            dusen += 1
            if mine:
                uyari.append(BENIM_IZINSIZ_UYARI)
        else:
            benim = True
            bs = _benim_suzgeci(conn, okuyan)
            if bs is None:
                tanimsiz = True
            else:
                f_out.insert(0, bs)
    yil = d.get("yil") if isinstance(d.get("yil"), int) else None
    sk = d.get("sekme")
    sekme = sk if isinstance(sk, str) and _SEKME_RE.fullmatch(sk) else None
    out = {"firma": firma, "yil": yil, "f": f_out, "sekme": sekme}
    if benim:
        out["benim"] = True
    tablo = d.get("tablo")
    if tablo in TF.TABLOLAR:            # Mesaj 30: tablo görünümü
        tf = [x for x in (d.get("tf") or []) if isinstance(x, str)]
        sr = d.get("siralama")
        sr = sr if isinstance(sr, str) and _SIRALAMA_RE.fullmatch(sr) else None
        sutunlar = [x for x in (d.get("sutunlar") or []) if isinstance(x, str)]
        # Tur 62-A6 EK: saklanan tf'deki ESKİ değerler (ör. denetim Sonuç 0/1) okumada yeniye çevrilir — kendi görünümü de
        # (sorgu ucu tf_coz'da aynı çeviri; ekran ve görünüm aynı tf'yi görür). Saklanan kayıt değişmez.
        try:
            kat_eski = TF.katalog_sozluk(conn, tablo, TF.kullanilan(tf))
            tf = [TF.eski_tf_cevir(kat_eski, x) for x in tf]
        except ValueError:
            pass
        if not mine:    # başkasının görünümü: DEĞER başına ayıklama + okuyanın kataloğunda olmayan sütun düşer (B1)
            if kapsam is None:
                from app.routers.tablolar import GorunumKapsami
                kapsam = GorunumKapsami(conn)
            tf, n = kapsam.ayikla(tablo, tf)
            dusen += n
            kat = kapsam.katalog(tablo)
            sutunlar = [x for x in sutunlar if x in kat]
            if sr is not None and re.sub(r":(asc|desc)$", "", sr) not in kat:
                sr = None
        if satinalmaci_gizli():
            # Tur 53-P5: ad anahtarı kapalı → kendi görünümünde de satınalmacı sütunu/koşulu/sıralaması HİÇ yok
            tf_eski = len(tf)
            tf = [x for x in tf if _tf_sutunu(x) not in SATINALMACI_GORUNUM_SUTUNLARI]
            dusen += tf_eski - len(tf)
            sutunlar = [x for x in sutunlar if x not in SATINALMACI_GORUNUM_SUTUNLARI]
            if sr is not None and re.sub(r":(asc|desc)$", "", sr) in SATINALMACI_GORUNUM_SUTUNLARI:
                sr = None
        out.update({"tablo": tablo, "tf": tf, "siralama": sr, "sutunlar": sutunlar,
                    "varsayilan": d.get("varsayilan") is True and mine, "yildiz": d.get("yildiz") is True})
    if not mine:
        uyari = [f"Yetkiniz dışındaki ya da bulunamayan {dusen} süzgeç uygulanmadı"] if dusen else []
    if tanimsiz:
        uyari.append(TANIMSIZ_UYARI)
    return out, dusen, uyari


def _benim_gorunumu(conn, uid: int, screen: Optional[str]) -> dict:
    """Sistem görünümü "Benim verilerim" (Mesaj 34 karar 12): sabit, listede ilk, değiştirilemez/silinemez. Yalnız kişi
    izniyle listelenir (çağıran denetler). Ad tanımsızsa görünüm kalır, `warnings`'te TANIMSIZ_UYARI."""
    state, dusen, uyari = _coz(conn, json.dumps({"benim": True}), True, None, uid)
    return {"id": SISTEM_GORUNUM_ID, "name": BENIM_AD, "screen": screen or "", "state": state,
            "dropped": dusen, "warnings": uyari, "shared": False, "owner": None, "mine": True, "system": True,
            "created_at": None, "updated_at": None}


def _varsayilan_tek(conn, uid: int, screen: str, view_id: int) -> None:
    """Mesaj 30: tablo başına TEK kişisel varsayılan — bu görünüm varsayılansa aynı ekrandaki diğerlerinden kalkar."""
    r = conn.execute("SELECT state FROM saved_views WHERE id = ?", (view_id,)).fetchone()
    try:
        if not (r and json.loads(r[0]).get("varsayilan") is True):
            return
    except (TypeError, ValueError, AttributeError):
        return
    for x in conn.execute("SELECT id, state FROM saved_views WHERE user_id = ? AND screen = ? AND id != ?",
                          (uid, screen, view_id)).fetchall():
        try:
            d = json.loads(x[1])
        except (TypeError, ValueError):
            continue
        if isinstance(d, dict) and d.get("varsayilan") is True:
            d["varsayilan"] = False
            conn.execute("UPDATE saved_views SET state = ? WHERE id = ?",
                         (json.dumps(d, ensure_ascii=False, separators=(",", ":")), x[0]))


def _pv_koru(conn, view_id: int, yeni: str) -> str:
    """Üzerine kaydetmede yöneticinin atadığı profil varsayılanı (`pv`) korunur."""
    r = conn.execute("SELECT state FROM saved_views WHERE id = ?", (view_id,)).fetchone()
    try:
        pv = json.loads(r[0]).get("pv") if r else None
    except (TypeError, ValueError, AttributeError):
        pv = None
    if not pv:
        return yeni
    d = json.loads(yeni)
    if "tablo" not in d:
        return yeni
    d["pv"] = pv
    return json.dumps(d, ensure_ascii=False, separators=(",", ":"))


def _satir(conn, r, uid: int, kapsam=None) -> dict:
    mine = r["user_id"] == uid
    state, dusen, uyari = _coz(conn, r["state"], mine, kapsam, uid)
    return {"id": r["id"], "name": r["name"], "screen": r["screen"], "state": state,
            "dropped": dusen, "warnings": uyari,
            "shared": bool(r["shared"]), "owner": r["owner"], "mine": mine, "system": False,
            "created_at": r["created_at"], "updated_at": r["updated_at"]}


_SEC = ("SELECT v.id, v.user_id, v.name, v.screen, v.state, v.shared, v.created_at, v.updated_at, "
        "u.username AS owner FROM saved_views v LEFT JOIN users u ON u.id = v.user_id")


def _gorunur(conn, view_id: int, uid: int):
    """Görünür kayıt (kendi ya da paylaşılan) yoksa 404 — başkasının paylaşılmamış görünümü var sayılmaz."""
    r = conn.execute(f"{_SEC} WHERE v.id = ? AND (v.user_id = ? OR v.shared = 1)", (view_id, uid)).fetchone()
    if r is None:
        raise HTTPException(404, "Görünüm bulunamadı")
    return r


def _sahibi(conn, view_id: int, uid: int):
    if view_id == SISTEM_GORUNUM_ID:
        raise HTTPException(403, "Sistem görünümü değiştirilemez ve silinemez")
    r = _gorunur(conn, view_id, uid)
    if r["user_id"] != uid:
        raise HTTPException(403, "Görünümü yalnız sahibi değiştirebilir")
    return r


@router.get("")
def list_views(screen: Optional[str] = Query(None, max_length=40),
               sistem: bool = Query(False, description="Tur 46-A: listenin başına sistem görünümü \"Benim verilerim\" "
                                                       "(kişi izni varsa; id 0, `system`). Geri uyum: varsayılan kapalı"),
               user: dict = Depends(get_current_user)):
    """Kendi görünümlerim + paylaşılanlar (ekran verilirse yalnız o ekranınkiler). Sıra: benimkiler önce, ada göre.
    Tur 46-A: `?sistem=1` ve kişi izni varsa EN BAŞTA sistem görünümü "Benim verilerim" (id 0, `system`); tablo
    görünümü ekranlarında (`tablo-*`) yok — o bir sayfa süzgecidir. Kişi izni yoksa hiç listelenmez (yetki = yokluk).
    Bayraksız istek eski listeyi döner (sistem görünümünü tanımayan istemci düzenle/sil düğmesi çizmesin)."""
    if screen is not None and not _EKRAN_RE.fullmatch(screen):
        raise HTTPException(400, "ekran adı geçersiz")
    uid = okuyan_uid(user)      # Tur 60-B2: kişi önizlemesinde önizlenen kişinin görünümleri + "Benim verilerim"
    conn = get_db()
    try:
        sql = f"{_SEC} WHERE (v.user_id = ? OR v.shared = 1)"
        params: list = [uid]
        if screen:
            sql += " AND v.screen = ?"
            params.append(screen)
        rows = conn.execute(sql + " ORDER BY (v.user_id = ?) DESC, v.name COLLATE NOCASE, v.id",
                            params + [uid]).fetchall()
        from app.routers.tablolar import GorunumKapsami
        kapsam = GorunumKapsami(conn)       # B3: başkalarının görünümleri tablo başına TEK değer sorgusuyla ayıklanır
        for r in rows:
            if r["user_id"] != uid:
                try:
                    d = json.loads(r["state"])
                except (TypeError, ValueError):
                    continue
                if isinstance(d, dict) and d.get("tablo") in TF.TABLOLAR and isinstance(d.get("tf"), list):
                    kapsam.hazirla(d["tablo"], d["tf"])
        sistem = ([_benim_gorunumu(conn, uid, screen)]
                  if sistem and (kisi_izni() or kendi_adlari(conn, uid)) and not (screen or "").startswith("tablo-")
                  else [])
        return sistem + [_satir(conn, r, uid, kapsam) for r in rows]
    finally:
        conn.close()


@router.post("")
def create_view(body: ViewCreate, user: dict = Depends(get_current_user)):
    conn = get_db()
    try:
        # Tur 63-C: görünüm kaydı hiçbir analiz hesabının girdisi değil — içgörü önbelleği düşmez (T17G)
        with veri_disi_yazim(conn):
            durum = _durum_json(conn, body.state)
            try:
                cur = conn.execute(
                    "INSERT INTO saved_views(user_id, name, screen, state, shared) VALUES (?,?,?,?,?)",
                    (user["id"], body.name, body.screen, durum, int(body.shared)))
            except Exception as e:   # sqlite3.IntegrityError: aynı kullanıcı + ekran + ad
                if "UNIQUE" in str(e):
                    raise HTTPException(409, "Bu ekranda aynı adla bir görünümünüz var")
                raise
            _varsayilan_tek(conn, user["id"], body.screen, cur.lastrowid)
            conn.commit()
            r = _gorunur(conn, cur.lastrowid, user["id"])
            return _satir(conn, r, user["id"])
    finally:
        conn.close()


@router.put("/{view_id}")
def update_view(view_id: int, body: ViewUpdate, user: dict = Depends(get_current_user)):
    """Yeniden adlandır / üzerine kaydet / paylaşımı aç-kapa — yalnız sahibi."""
    conn = get_db()
    try:
        # Tur 63-C: görünüm kaydı hiçbir analiz hesabının girdisi değil — içgörü önbelleği düşmez (T17G)
        with veri_disi_yazim(conn):
            _sahibi(conn, view_id, user["id"])
            sets, params = [], []
            if body.name is not None:
                sets.append("name = ?"); params.append(body.name)
            if body.state is not None:
                sets.append("state = ?"); params.append(_pv_koru(conn, view_id, _durum_json(conn, body.state)))
            if body.shared is not None:
                sets.append("shared = ?"); params.append(int(body.shared))
            if sets:
                try:
                    conn.execute(f"UPDATE saved_views SET {', '.join(sets)}, updated_at = datetime('now') "
                                 "WHERE id = ? AND user_id = ?", params + [view_id, user["id"]])
                except Exception as e:
                    if "UNIQUE" in str(e):
                        raise HTTPException(409, "Bu ekranda aynı adla bir görünümünüz var")
                    raise
                row = conn.execute("SELECT screen FROM saved_views WHERE id = ?", (view_id,)).fetchone()
                _varsayilan_tek(conn, user["id"], row[0], view_id)
                conn.commit()
            r = _gorunur(conn, view_id, user["id"])
            return _satir(conn, r, user["id"])
    finally:
        conn.close()


@router.delete("/{view_id}")
def delete_view(view_id: int, user: dict = Depends(get_current_user)):
    """Yalnız sahibi siler (yönetici dahil başkası 403)."""
    conn = get_db()
    try:
        # Tur 63-C: görünüm kaydı hiçbir analiz hesabının girdisi değil — içgörü önbelleği düşmez (T17G)
        with veri_disi_yazim(conn):
            _sahibi(conn, view_id, user["id"])
            conn.execute("DELETE FROM saved_views WHERE id = ? AND user_id = ?", (view_id, user["id"]))
            conn.commit()
    finally:
        conn.close()
    return {"ok": True, "id": view_id}
