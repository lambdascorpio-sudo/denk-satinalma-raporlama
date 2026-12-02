"""
Ortak yıl/firma filtresi — parametreli SQL üretir (SQL injection'a kapalı).
Kullanım: sql, params = po_filter(year, company_id); conn.execute(f"... {sql}", other_params + params)
"""
import re
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Callable, Dict, FrozenSet, List, Optional, Sequence, Tuple

from fastapi import Depends, HTTPException, Query, Request

from app.auth import _etkin_hesapla, get_current_user, tesis_suzgeci_denetle
from app.database import (_tesis_liste, aktif_izinli, aktif_sutun, aktif_tesis, get_db, satinalmaci_gizli,
                          tesis_kalem_yuklemi, tesis_siparis_yuklemi)
from app.services.tesis import boyut_acik, etiketler as tesis_etiketleri, tesis_etiket_sql

_ISTEGIN = object()   # izinli verilmezse: bu isteğin kullanıcısının izinli firmaları (auth.firma_kapsami)


def _tesis_ikinci_kilit(tesis, alias: str, kalem: Optional[str]) -> Tuple[str, List]:
    """po_filter'ın tesis yetkisi eki. Kalem biçiminde LEFT JOIN'in boş kalem satırı (kalemsiz sipariş) yalnız firması
    "atanmamış" açıkken kalır: gölge görünümdeki sipariş kuralının aynısı."""
    params: List = []
    if not kalem:
        return " AND " + tesis_siparis_yuklemi(tesis, alias, params), params
    k = tesis_kalem_yuklemi(tesis, kalem, params)
    if tesis.atanmamis_firmalar:
        k += f" OR ({kalem}.order_id IS NULL AND {alias}.company_id IN ({_tesis_liste(tesis.atanmamis_firmalar, params)}))"
    return f" AND ({k})", params


def po_filter(year: Optional[int] = None, company_id: Optional[int] = None, alias: str = "po",
              izinli=_ISTEGIN, alanlar=_ISTEGIN, sutun=_ISTEGIN, secim=_ISTEGIN,
              kalem: Optional[str] = None, aralik: Optional[Tuple[str, str]] = None, tesis=_ISTEGIN) -> Tuple[str, List]:
    """Ortak WHERE filtresi: yıl + firma + FİRMA YETKİSİ + ALAN SÜZGEÇLERİ. '?' parametreli döner, SQL
    metnine doğrudan değer gömülmez. `izinli`: None = tüm firmalar, küme = yalnız bu firmalar (boş küme →
    hiçbir satır); verilmezse isteğin izinli kümesi (auth.izinli_firmalar) kullanılır — yetki HER ZAMAN
    uygulanır. İzinsiz company_id isteği buraya gelmeden 403 alır (auth.firma_kapsami); bağlantı
    düzeyindeki gölge görünümler (database.get_db) ikinci kilittir.
    `alanlar`: verilmezse isteğin alan süzgeçleri (`?f=`, alan_suzgec_kapsami); `()` = alan süzgeci yok.
    Alan süzgeçleri yalnız sipariş takma adında (`po`) uygulanır ve yetkiyi GENİŞLETEMEZ (yalnız ek VE). Tek istisna
    tesis (Tur 77): teklif `q` / talep `r` takma adında da süzer (tesis_suzgec_sql); `alanlar=()` veren çağıran süzmez.
    `sutun`: SÜTUN BAZLI VERİ YETKİSİ (verilmezse isteğinki, database.aktif_sutun) — `po` takma adında sipariş
    alanı koşulu; teklif `q` / talep `r` takma adında yalnız o tabloda karşılığı olan kurallar (Tur 49-Y2, karar C —
    gölge görünümlerle AYNI kural, TAKMA_TABLO); başka takma adda kural varken hiçbir satır.
    `secim` (Tur 14B): SEÇİM KAPSAMI — `Secim` ya da None/(). Verilmezse isteğinki (`?secim=`, secim_kapsami) AMA
    yalnız `alanlar` da isteğinden alınıyorsa: `alanlar`'ı açıkça veren çağıran (önbellekli hesaplar: içgörü dizini,
    tek kaynak, teklif dizini) isteğin süzgeçlerini kendisi yönetir — seçim oraya SIZMAZ (önbellek anahtarında yok).
    Yalnız `po` takma adında; yetkiyi GENİŞLETEMEZ (yalnız ek VE). Seçim SÜZGEÇTEN BAĞIMSIZDIR (Tur 18E2 KAPI kararı,
    18E6'da analiz uçlarına da): seçim varken yıl/firma/alan süzgeci UYGULANMAZ — yalnız seçim + firma yetkisi + sütun
    yetkisi (liste/Excel'in `orders.orders_where` kuralıyla aynı küme).
    `kalem` (Tur 37-G): KALEM KAPSAMI — sorgudaki kalem satırının takma adı (ör. "oi"). Verilirse kalem düzeyi alan
    süzgecinin KALEM koşulu da eklenir (kalem_suzgec_sql; aynı alanlar/seçim): kalem toplayan sorgu yalnız EŞLEŞEN
    kalemleri, sipariş sayan sorgu "süzgece uyan kalemi olan sipariş"i sayar — Özet = Pareto = tedarikçi = ürün.
    Koşul WHERE'e girer (LEFT JOIN'li sorguda kalemsiz sipariş yalnız "(boş)" kovasında kalır, po_filter'la aynı).
    Kalem alanı süzgeci yoksa ek boştur → sipariş düzeyi süzgeçte sonuç birebir eskisi.
    `aralik` (Tur 39 U2): DÖNEM TARİH ARALIĞI (bas, bit) — ISO, uçlar dahil, `date(po.donem_tarihi)`. Verilirse YIL
    YERİNE geçer (yıl yok sayılır: rapor motorunun `donem` koşuluyla aynı ifade). Yalnız `po` takma adında; seçim
    varken uygulanmaz (seçim süzgeçten bağımsız — yıl gibi). Doğrulama çağıranda (aralik_coz).
    `tesis` (Tur 77): TESİS YETKİSİ, gölge görünümlerin ikinci kilidi (verilmezse isteğinki, database.aktif_tesis; None =
    kısıt yok, ek boş). Yalnız `po` takma adında: `kalem` varsa kalem biçimi (kalem toplayan sorgu A-2 kalemini saymaz),
    yoksa sipariş biçimi. Seçim ve süzgeçten bağımsızdır; yetkiyi genişletemez."""
    if tesis is _ISTEGIN:
        tesis = aktif_tesis()
    if secim is _ISTEGIN:
        secim = aktif_secim() if alanlar is _ISTEGIN else None
    if izinli is _ISTEGIN:
        izinli = aktif_izinli()
    if sutun is _ISTEGIN:
        sutun = aktif_sutun()
    if alanlar is _ISTEGIN:
        alanlar = aktif_alanlar()
    if secim and alias == "po":
        year, company_id, alanlar, aralik = None, None, (), None
    if aralik and alias == "po":
        year = None
    sql = ""
    params: list = []
    if year:
        # T24A: yıl = DÖNEM tarihinin yılı (sipariş tarihi, yoksa onay tarihi — database.DONEM_TARIHI_IFADE)
        sql += f" AND strftime('%Y', {alias}.donem_tarihi) = ?"
        params.append(str(year))
    if aralik and alias == "po":
        sql += f" AND date({alias}.donem_tarihi) BETWEEN ? AND ?"
        params += [aralik[0], aralik[1]]
    if company_id:
        sql += f" AND {alias}.company_id = ?"
        params.append(company_id)
    if izinli is not None:
        ids: FrozenSet[int] = frozenset(int(i) for i in izinli)
        if not ids:
            sql += " AND 0"
        else:
            sql += f" AND {alias}.company_id IN ({','.join('?' * len(ids))})"
            params.extend(sorted(ids))
    if sutun:
        if alias == "po":
            ss, sp = sutun_ikinci_kilit(sutun, alias)
        elif alias in TAKMA_TABLO:           # Tur 49-Y2: teklif/talep yalnız kendi tablosunda karşılığı olan kurallar
            ss, sp = sutun_ikinci_kilit(sutun, alias, TAKMA_TABLO[alias])
        else:
            ss, sp = "0", []
        sql += " AND " + ss
        params.extend(sp)
    if tesis is not None and alias == "po":
        ts, tp = _tesis_ikinci_kilit(tesis, alias, kalem)
        sql += ts
        params.extend(tp)
    if alanlar and alias == "po":
        fs, fp = alan_suzgec_sql(alanlar, alias)
        sql += fs
        params.extend(fp)
    if alanlar and alias in TAKMA_TABLO and not secim:     # Tur 77: q/r'ye yalnız tesis süzgeci geçer (seçim varken yok)
        ts, tp = tesis_suzgec_sql(alanlar, alias)
        sql += ts
        params.extend(tp)
    if secim and alias == "po":
        ss, sp = secim_sql(secim, alias)
        sql += ss
        params.extend(sp)
    if kalem and alias == "po":
        ks, kp = kalem_suzgec_sql(kalem, alanlar=alanlar or (), secim=secim)
        sql += ks
        params.extend(kp)
    return sql, params


# ─── Seçim kapsamı (Tur 14B — Mesaj 12 R3 "Toplu analiz") ────────────────────────────────────────────
# Kullanıcının seçtiği kayıt kimlikleri mevcut analiz uçlarının KAPSAMI olur (yeniden yazmadan): `?secim=<tür>:<id>|<id>`;
# süzgeçten bağımsız — yıl/firma/alan süzgeci yerine geçer, yetkiyi değil (Tur 18E6).
# Sipariş düzeyinde (po_filter) yalnız sipariş ve tedarikçi seçimi tam karşılık bulur. Ürün ve kalem seçimi sipariş
# düzeyine çevrilmez (ürünü içeren siparişin TÜM kalemleri hesaba girer → seçimin harcaması şişer: pano yalan söyler)
# → 400; ürün/kalem toplu analizi kalem düzeyinde hesaplayan /api/secim/* uçlarındadır.
# Seçim bir SÜZGEÇTİR, yetki değildir: görünmeyen kimlik koşulu genişletmez (IN listesi yalnız VE ile eklenir).
SECIM_TURLERI = ("urun", "tedarikci", "siparis", "kalem")
SECIM_PO_TURLERI = ("tedarikci", "siparis")
SECIM_EN_COK = 1000
_SECIM: ContextVar = ContextVar("denk_secim", default=None)


@dataclass(frozen=True)
class Secim:
    tur: str
    ids: Tuple[int, ...]


def aktif_secim() -> Optional[Secim]:
    return _SECIM.get()


def secim_ayarla(secim: Optional[Secim]) -> None:
    _SECIM.set(secim)


def secimde_suzgecsiz(year: Optional[int], company_id: Optional[int]) -> Tuple[Optional[int], Optional[int]]:
    """Tur 18G (DENETİM-18 #3): seçim (`?secim=`) varken yıl/firma süzgeci DÜŞER — seçim süzgeçten bağımsızdır (18E2
    KAPI kararı; po_filter / orders_where ile aynı kural). po_filter'ı `alanlar=()` ile çağıran ya da yıl/firmayı ham
    SQL'e koyan hesaplar (tek kaynak, ortalama kapsamı, teklif/talep yılı…) seçimi görmez; bu uçlar girişte yıl/firmayı
    bununla temizler. FİRMA YETKİSİ etkilenmez: yetki po_filter'da ve gölge görünümlerde her zaman uygulanır, izinsiz
    company_id isteği buraya gelmeden 403 alır (auth.firma_kapsami)."""
    return (None, None) if aktif_secim() is not None else (year, company_id)


DONEM_KURALI = ("tarih aralığı (bas–bit, uçlar dahil) dönem tarihine (sipariş tarihi, yoksa onay tarihi) uygulanır; "
                "aralık seçiliyken yıl süzgeci UYGULANMAZ (aralık yıl yerine geçer); seçim varken aralık da düşer")
_ISO_TARIH = re.compile(r"\d{4}-\d{2}-\d{2}")


def aralik_coz(bas: Optional[str], bit: Optional[str]) -> Optional[Tuple[str, str]]:
    """Tur 39 U2: `?bas=&bit=` (ISO YYYY-AA-GG) → (bas, bit) ya da None (ikisi de yok). Biri eksik, biçim/tarih
    geçersiz ya da bas > bit → 400 (sessiz düşmez: yanlış aralık tüm dönemi gösterip "aralık" diye yalan söylemesin).
    Seçim (`?secim=`) varken None — seçim süzgeçten bağımsız (secimde_suzgecsiz ile aynı kural)."""
    from datetime import date
    if bas in (None, "") and bit in (None, ""):
        return None
    if bas in (None, "") or bit in (None, ""):
        raise HTTPException(400, "Tarih aralığı: bas ve bit birlikte verilmeli")
    for v in (bas, bit):
        if not isinstance(v, str) or not _ISO_TARIH.fullmatch(v):
            raise HTTPException(400, "Tarih aralığı YYYY-AA-GG olmalı")
        try:
            date.fromisoformat(v)
        except ValueError:
            raise HTTPException(400, "Tarih aralığı geçersiz")
    if bas > bit:
        raise HTTPException(400, "Tarih aralığı: başlangıç bitişten sonra")
    return None if aktif_secim() is not None else (bas, bit)


def secim_ayristir(ham: str, turler: Sequence[str] = SECIM_TURLERI) -> Secim:
    """'tedarikci:3|5|3' → Secim('tedarikci', (3, 5)). Hatalı biçim → ValueError (mesaja kullanıcı değeri yazılmaz)."""
    if not isinstance(ham, str) or len(ham) > 20000 or ":" not in ham:
        raise ValueError("seçim biçimi tür:kimlik|kimlik olmalı")
    tur, govde = ham.split(":", 1)
    if tur not in turler:
        raise ValueError("seçim türü şunlardan biri olmalı: " + ", ".join(turler))
    parcalar = [p.strip() for p in govde.split("|") if p.strip()]
    if not parcalar or any(not _KIMLIK_RE.fullmatch(p) for p in parcalar):
        raise ValueError("seçim kimlikleri tamsayı olmalı")
    ids = tuple(dict.fromkeys(int(p) for p in parcalar))
    if len(ids) > SECIM_EN_COK:
        raise ValueError(f"en çok {SECIM_EN_COK} kayıt seçilebilir")
    return Secim(tur, ids)


def secim_sql(secim: Secim, alias: str = "po") -> Tuple[str, List]:
    """Seçimin sipariş koşulu (`AND …`). Yalnız sipariş/tedarikçi; başka tür → '0' (fail-closed, uç 400 verir)."""
    ids = list(secim.ids)
    if not ids or secim.tur not in SECIM_PO_TURLERI:
        return " AND 0", []
    kolon = "id" if secim.tur == "siparis" else "supplier_id"
    return f" AND {alias}.{kolon} IN ({','.join('?' * len(ids))})", ids


async def secim_kapsami(secim: Optional[str] = Query(
        None, description="Seçim kapsamı `tedarikci:1|2` ya da `siparis:10|11` (Toplu analiz). Süzgeçten "
                          "bağımsızdır: yıl/firma/alan süzgeci uygulanmaz, yalnız seçim + yetki (Tur 18E2/18E6 — liste, "
                          "Excel ve analiz uçları aynı kural). Ürün/kalem seçimi için /api/secim/* uçları.")):
    """Veri uçlarının seçim kapsamı bağımlılığı (main — firma_kapsami ve alan süzgecinden SONRA). Geçersiz → 400."""
    if not secim:
        secim_ayarla(None)
        return None
    try:
        s = secim_ayristir(secim)
    except ValueError as e:
        raise HTTPException(400, f"Seçim geçersiz: {e}")
    if s.tur not in SECIM_PO_TURLERI:
        raise HTTPException(400, "Seçim geçersiz: ürün ve kalem seçimi sipariş süzgecine çevrilmez (siparişin tüm "
                                 "kalemleri hesaba girer) — toplu analiz için /api/secim/analiz kullanın")
    secim_ayarla(s)
    return s


# ─── Alan süzgeçleri (Tur 5 D — gelişmiş süzgeç çubuğu) ──────────────────────────────────────────
# URL biçimi: `?f=<alan>:<değer1>|<değer2>` (tekrarlanabilir). Alanlar arası VE, alan içinde VEYA.
# Tur 45-C KOŞULLU biçim (geri uyumlu — `~` eski alan adında geçemezdi): `?f=<alan>~<koşul>:<değer>`; koşullar
# SUZGEC_OPLARI (tablo filtresiyle aynı adlar: nin, icerir, baslar, esit, esit_degil, gt, ge, lt, le, arasinda `a|b`,
# bos, dolu, göreli tarih). `alan:a|b` = `alan~in:a|b`. Koşullu süzgeç birleşmez: her biri ayrı VE koşuludur.
# Koşulun anlamı tablo filtresinin TEK kuralıdır (tablo_filtre.uyar → SQLite `tf_kosul`); in/nin/bos/dolu yerel SQL.
# Boş değer (`f=evrak_tipi:` ya da `…:PO001|`) = "(boş)" kovası: NULL ya da boş/boşluk metin.
# Değerde `|` ya da ters bölü geçerse önüne ters bölü konur (deger_kacir). Alan = STANDART_ALANLAR
# (BEYAZ LİSTE) ya da `alan:<anahtar>` (serbest alan; anahtar isteğin görebildiği field_registry'de olmalı).
# GÜVENLİK: SQL metnine yalnız bu dosyadaki sabit ifadeler girer; kullanıcı değeri ve JSON yolu `?`
# parametresidir. Kalem düzeyindeki alan sipariş koşuluna EXISTS ile çevrilir (süzgeç SİPARİŞ seçer:
# eşleşen kalemi olan siparişin tüm kalemleri hesaba girer).
_ALANLAR: ContextVar = ContextVar("denk_alan_suzgecleri", default=())

ALAN_ONEK = "alan:"
_ANAHTAR_RE = re.compile(r"[a-z0-9_]{1,64}")
_STD_AD_RE = re.compile(r"[a-z_]{1,32}")
_KIMLIK_RE = re.compile(r"[0-9]{1,12}")
_KANONIK_KIMLIK_RE = re.compile(r"[1-9][0-9]{0,11}")   # Tur 77 `kanonik_kimlik`: `01`, `1.0`, ` 1` kimlik değildir
SUZGEC_EN_COK = 20          # en çok f parametresi
DEGER_EN_COK = 200          # alan başına en çok değer
DEGER_UZUNLUK = 200         # tek değerin en çok karakteri
F_UZUNLUK = 8000            # tek f parametresinin en çok karakteri
_TERS = "\\"


# Boşluk normalleştirmesi — SQL ve Python'da AYNI küme (KAPI B2): boşluk, sekme, satır sonu, dikey sekme,
# sayfa sonu, NBSP (U+00A0), dar NBSP (U+202F), rakam boşluğu (U+2007), ideografik boşluk (U+3000), BOM.
# Yalnız bu karakterlerden oluşan değer "(boş)" kovasıdır. İstemci (web/src/shell/suzgec.ts BOSLUK) aynı küme.
BOSLUK = " \t\n\r\x0b\x0c\u00a0\u2007\u202f\u3000\ufeff"
_BOSLUK_SQL = "char(" + ",".join(str(ord(c)) for c in BOSLUK) + ")"


def bosluk_kirp(v: str) -> str:
    return v.strip(BOSLUK)


def _metin(expr: str) -> str:
    return f"NULLIF(TRIM(CAST({expr} AS TEXT), {_BOSLUK_SQL}), '')"


# Standart (tanınan) alanlar. duzey: siparis → `{po}` takma adı; kalem → EXISTS içinde `{oi}` / `{p}`.
# tur: 'metin' (değer = normalleşmiş metin) | 'kimlik' (değer = tamsayı kimlik; görünen ad `etiket`
# sorgusundan — gölge görünümlerden okunur, yetkisiz ad görünmez).
STANDART_ALANLAR: Dict[str, Dict[str, str]] = {
    "evrak_tipi":    {"label": "Sipariş tipi", "duzey": "siparis", "tur": "metin",
                      "expr": _metin("{po}.order_type")},
    "odeme_yontemi": {"label": "Ödeme yöntemi", "duzey": "siparis", "tur": "metin",
                      "expr": _metin("{po}.payment_method")},
    "odeme_kosulu":  {"label": "Ödeme koşulu", "duzey": "siparis", "tur": "metin",
                      "expr": _metin("{po}.payment_terms")},
    # kur kuralıyla AYNI normalleştirme (metrikler.para_birimi_sql): boş/TRY/TL → 'TL'
    "para_birimi":   {"label": "Para birimi", "duzey": "siparis", "tur": "metin", "expr": "@para_birimi"},
    "tedarikci":     {"label": "Tedarikçi", "duzey": "siparis", "tur": "kimlik", "expr": "{po}.supplier_id",
                      "etiket": "SELECT id, name FROM suppliers WHERE id IN ({ids})"},
    "firma_kodu":    {"label": "Firma kodu", "duzey": "siparis", "tur": "metin",
                      "expr": _metin("(SELECT c_s.code FROM companies c_s WHERE c_s.id = {po}.company_id)")},
    # T17J ek: süzgeç ve değer listesi TÜRETİLMİŞ talep eden (dosya değeri > talep dökümü, talep_eden_sql); sütun
    # bazlı veri yetkisi kuralı ise HAM dosya değerinde kalır (`yetki_expr`) — yetki türetmeyle genişlemez. Tur 49-Y2:
    # kural altında talepler firma + talepte karşılığı olan kurallarla görünür → türetilmiş değer yalnız görünen talepten.
    # Tur 45-C: satınalmacı — ekip/hesap.BUYER_SQL ile AYNI ifade (şema `buyer`, boşsa eski `extra.satinalmaci`) +
    # süzgecin boşluk normalleştirmesi. `yetkisiz`: sütun bazlı veri yetkisi kuralı OLAMAZ (VERI_YETKISI_STANDART
    # Tur 45-C öncesi kümeyle aynı kalır — yetki yüzeyi bu turda değişmez).
    # `kisi`: kişi adı taşır → yalnız `ekip.kisi` izniyle (alan listesi, değer listesi, süzgeç; KISI_IZNI)
    "satinalmaci":   {"label": "Satınalmacı", "duzey": "siparis", "tur": "metin", "expr": "@satinalmaci",
                      "yetkisiz": "1", "kisi": "1"},
    "teklif_no":     {"label": "Teklif no", "duzey": "siparis", "tur": "metin", "expr": _metin("{po}.rfq_no"),
                      "yetkisiz": "1"},
    # dönem tarihi = yıl süzgecinin tarihi (sipariş tarihi, yoksa onay tarihi); göreli tarih koşulları bunun üzerinde
    "donem_tarihi":  {"label": "Sipariş tarihi", "duzey": "siparis", "tur": "tarih", "expr": "{po}.donem_tarihi",
                      "yetkisiz": "1"},
    "talep_eden":    {"label": "Talep eden", "duzey": "siparis", "tur": "metin", "expr": "@talep_eden",
                      "yetki_expr": _metin("{po}.requestor")},
    "kategori":      {"label": "Kategori", "duzey": "kalem", "tur": "kimlik", "expr": "{p}.category_id",
                      "etiket": "SELECT id, name FROM product_categories WHERE id IN ({ids})"},
    # Tur 36-C: kategori AĞACI — seçilen kategori + TÜM alt kategorileri (üst kategori / ürün grubu bağlantısı:
    # cüzdan payı, firma Kategoriler, kişi Portföy). Yaprak eşitliği (`kategori`) üst grupta alt kategorileri düşürür →
    # eksik liste. Bağlantı süzgecidir: sütun süzgeci menüsünde listelenmez (`gizli`); değer = kategori kimliği.
    "kategori_agaci": {"label": "Kategori (alt kategorileriyle)", "duzey": "kalem", "tur": "kimlik",
                       "expr": "{p}.category_id", "agac": "1", "gizli": "1",
                       "etiket": "SELECT id, name FROM product_categories WHERE id IN ({ids})"},
    "birim":         {"label": "Birim", "duzey": "kalem", "tur": "metin", "expr": _metin("{oi}.unit")},
    # Tur 45-C: ürün (kimlik; ad = kod · ad, gölge görünümden), talep no (kalemin talep no'su — talep bağının anahtarı),
    # tutar (kalem KDV hariç TL: metrikler.spend_sql — kur yok / iptal kalem NULL = hiçbir tutar koşuluna girmez)
    "urun":          {"label": "Ürün", "duzey": "kalem", "tur": "kimlik", "expr": "{oi}.product_id",
                      "etiket": "SELECT id, CASE WHEN NULLIF(TRIM(code), '') IS NULL THEN name "
                                "ELSE TRIM(code) || ' · ' || name END FROM products WHERE id IN ({ids})"},
    "talep_no":      {"label": "Talep no", "duzey": "kalem", "tur": "metin", "expr": _metin("{oi}.req_no")},
    "tutar":         {"label": "Tutar (KDV hariç TL)", "duzey": "kalem", "tur": "para", "expr": "@tutar",
                      "po_gerek": "1"},
    "teslim_durumu": {"label": "Teslim durumu", "duzey": "kalem", "tur": "metin",
                      "expr": _metin("{oi}.delivery_status")},
    "fatura_durumu": {"label": "Fatura durumu", "duzey": "kalem", "tur": "metin",
                      "expr": _metin("{oi}.invoice_status")},
    # Tur 46-A (KAPI sözleşme eki): söz verilen teslim tarihi (termin) — kalem düzeyi tarih; `termin`: yalnız bu alanda
    # `termin_gecmis` koşulu (gecikmiş açık kalem: metrikler.BEKLEYEN_KALEM + termin < veri tarihi; _kosul)
    "soz_teslim":    {"label": "Termin tarihi", "duzey": "kalem", "tur": "tarih", "expr": "{oi}.promised_date",
                      "termin": "1"},
    # Tur 77: tesis, firma ile aynı seviyede çekirdek boyut. Değer tesis KİMLİĞİ: çıplak kod (`01`) iki firmada iki ayrı
    # tesistir, kodla süzme yok. `boyut_kapisi`: alan listesinde yalnız kapı açıkken (tesis.boyut_acik, menude_mi).
    # `yetkisiz`: sütun bazlı veri yetkisi kuralı olamaz; tesis yetkisi ayrı kapıdır (P2). `kanonik_kimlik`: değer yalnız
    # kanonik pozitif tam sayı metni (`01` kimlik 1 diye okunup sessizce başka tesise süzmez, 400 alır).
    "tesis":         {"label": "Tesis", "duzey": "kalem", "tur": "kimlik", "expr": "{oi}.tesis_id",
                      "etiket": (f"SELECT t.id, {tesis_etiket_sql('t', 'c')} FROM tesisler t "
                                 "JOIN companies c ON c.id = t.company_id WHERE t.id IN ({ids})"),
                      "yetkisiz": "1", "boyut_kapisi": "1", "kanonik_kimlik": "1"},
}
# Serbest alan varlığı → düzey (teklif alanı sipariş süzgeci olamaz; listelenmez)
SERBEST_DUZEY = {"purchase_orders": "siparis", "order_items": "kalem", "products": "kalem"}

# Tur 45-C — koşullar (adlar ve anlamları tablo filtresiyle AYNI: tablo_filtre.TUR_OPLARI / uyar)
OP_AYRAC = "~"
GORELI_OP = ("bu_ay", "son_30", "bu_ceyrek", "bu_yil", "gecen_yil")
_KARSILASTIR = ("esit", "esit_degil", "gt", "ge", "lt", "le", "arasinda")
TUR_OPLARI: Dict[str, Tuple[str, ...]] = {
    "metin":  ("in", "nin", "icerir", "baslar", "esit", "esit_degil", "bos", "dolu"),
    "kimlik": ("in", "nin", "bos", "dolu"),
    "para":   ("in",) + _KARSILASTIR + ("bos", "dolu"),
    "tarih":  ("in",) + _KARSILASTIR + ("bos", "dolu") + GORELI_OP + ("termin_gecmis",),
}
# Tur 46-A: `termin_gecmis` yalnız `termin` işaretli alanda (soz_teslim) — değer almaz; veri tarihi göreli koşulla aynı
TERMIN_OP = "termin_gecmis"
TERMIN_KURALI = ("termini geçmiş = termini (söz verilen teslim) veri tarihinden önce kalmış, teslimi tamamlanmamış "
                 "(kısmi dahil), iptal ve kapanmış dışı kalem — Risk › Gecikmiş açık kalem ile aynı küme")
SUZGEC_OPLARI = tuple(dict.fromkeys(o for v in TUR_OPLARI.values() for o in v))
_YEREL_OP = ("in", "nin", "bos", "dolu")       # yerel SQL; diğerleri tf_kosul (tablo filtresinin tek kuralı)

# Tur 45-C KAPI: kişi alanı (satınalmacı) yalnız profilin `ekip.kisi` izniyle — ekip.py/_izin ile AYNI anahtar. İsteğin
# izni alan_suzgec_kapsami'nda (rapor paylaşımında alıcının Etkin'inden) bağlama konur; varsayılan KAPALI (fail-closed).
KISI_IZNI = "ekip.kisi"
_KISI_IZNI: ContextVar = ContextVar("denk_kisi_izni", default=False)


# Tur 47-L (KAPI kararı): kullanıcının KENDİ satınalmacı adlarıyla süzmesi kişi izni İSTEMEZ — kendi verisini görmek
# başkasının kişi verisini görmek değildir. İsteyen kullanıcı bağlama konur (önizlemede None: kendi ad yok, fail-closed).
_ISTEYEN: ContextVar = ContextVar("denk_isteyen_uid", default=None)


def isteyen_ayarla(uid: Optional[int]):
    return _ISTEYEN.set(uid)


def kendi_adlari(conn, uid: Optional[int] = None) -> FrozenSet[str]:
    """Kullanıcının kendi satınalmacı adları (normalleşmiş). uid verilmezse isteğin bağlamı."""
    uid = _ISTEYEN.get() if uid is None else uid
    if uid is None or satinalmaci_gizli():     # Tur 53-P5: ad anahtarı kapalı → kendi adı da yok (alan hiç yok)
        return frozenset()
    from app.routers.auth import kullanici_satinalmaci_adlari      # döngüsel içe aktarmayı önler
    return frozenset(a for a in (bosluk_kirp(x) for x in kullanici_satinalmaci_adlari(conn, uid)) if a)


def kendi_siparis_kosulu(adlar, alias: str = "x") -> str:
    """Tur 53-P6: "Siparişler: yalnız kendi" kapsamının SQL koşulu (database.firma_gorunumleri_sql gölge görünümü).
    Satınalmacı ifadesi `satinalmaci` süzgeci / Ekip hesabıyla AYNI (BUYER_SQL + boşluk kırpma) — "Benim verilerim"
    süzgeciyle aynı küme. Görünüm parametre alamaz: değerler tırnaklanmış sabit. Boş küme → hiçbir sipariş."""
    from app.services.ekip.hesap import BUYER_SQL       # TEK ifade; döngüsel içe aktarmayı önler
    temiz = sorted({bosluk_kirp(str(a)) for a in adlar} - {""})
    temiz = [a for a in temiz if "\x00" not in a]
    if not temiz:
        return "0"
    ifade = _metin(re.sub(r"\bpo\.", f"{alias}.", BUYER_SQL))
    return f"{ifade} IN (" + ", ".join("'" + a.replace("'", "''") + "'" for a in temiz) + ")"


def kendi_adi_suzgeci_mi(conn, ayrik, uid: Optional[int] = None) -> bool:
    """Ayrıştırılmış süzgeçteki HER kişi alanı girdisi standart `satinalmaci` + `in` + boş olmayan değerler ⊆ kendi
    adları mı. Başka ad / başka kişi alanı / koşul / (boş) kovası → False (eski kural: kişi izni ister)."""
    kisiler = [(a, op, v) for a, op, v in ayrik if kisi_alani_mi(a)]
    if not kisiler:
        return False
    kendi = kendi_adlari(conn, uid)
    return bool(kendi) and all(a == "satinalmaci" and op == "in" and v and all(bosluk_kirp(x) in kendi for x in v)
                               for a, op, v in kisiler)


class KisiIzniYok(ValueError):
    """Kişi alanı süzgeci kişi izni olmadan istendi — uç 403 verir (izinsiz firma isteğiyle aynı davranış)."""


# Tur 45 doğrulama: içe aktarılan serbest sütun satınalmacı adını taşıyorsa (anahtar satinalmaci / buyer) o da kişi
# alanıdır — standart alanla aynı izin (rapor_motoru.KISI_ALANLARI ile tutarlı; talep eden kararyla açık)
SERBEST_KISI_ANAHTARLARI = frozenset({"satinalmaci", "buyer"})


def kisi_alani_mi(alan: str) -> bool:
    if alan.startswith(ALAN_ONEK):
        return alan[len(ALAN_ONEK):] in SERBEST_KISI_ANAHTARLARI
    return bool(STANDART_ALANLAR.get(alan, {}).get("kisi"))


def kisi_izni() -> bool:
    """Kişi alanı (satınalmacı) izni. Tur 53-P5: profilde `kisi.satinalmaci_adi` kapalıysa (database.satinalmaci_gizli)
    `ekip.kisi` açık olsa da False — tek kişi alanı satınalmacıdır; alan listesi/değer listesi/süzgeç hepsi bunu okur."""
    return _KISI_IZNI.get() and not satinalmaci_gizli()


def kisi_izni_ayarla(izin: bool):
    """Bağlama koyar; dönen belirteçle `_KISI_IZNI.reset` edilebilir."""
    return _KISI_IZNI.set(bool(izin))


def menude_mi(alan: str) -> bool:
    """Süzgeç çubuğunun alan listesinde (GET /api/filters/fields) görünür mü. Bağlantı süzgeci (`gizli`) hiç. Tur 46-A:
    para/tarih türü artık menüde (Mesaj 34 paneli aralık/koşul seçicisiyle gösterir; türü `menu_turu`).
    Tur 77: `boyut_kapisi` taşıyan alan (tesis) yalnız kapı açıkken; kapalıyken `hidden_empty`e de düşmez (varlığı yok)."""
    spec = STANDART_ALANLAR.get(alan, {})
    if spec.get("gizli"):
        return False
    if spec.get("boyut_kapisi"):
        conn = get_db()     # gölge görünümlü: kısıtlı kullanıcıda kendi kapsamındaki atanmış kalem sayılır
        try:
            return boyut_acik(conn)
        finally:
            conn.close()
    return True


# Tur 46-A (Mesaj 34 karar 3): panelin tür işareti — liste (≡ değer listesinden seçilir) · metin (Aa serbest yazı,
# kimlik/numara gibi çok değerli alanlar) · sayi (#) · para · tarih. "sayi" bugün standart alanda yok (serbest alanlar
# metin saklanır); sözleşme gereği değer kümesinde durur.
MENU_TURLERI = ("liste", "metin", "sayi", "para", "tarih")
_SERBEST_METIN = frozenset({"teklif_no", "talep_no"})


def menu_turu(alan: str) -> str:
    if alan.startswith(ALAN_ONEK):
        return "liste"                 # KAPI sözleşme eki: serbest alanlar değer listesinden seçilir
    tur = STANDART_ALANLAR.get(alan, {}).get("tur")
    if tur in ("para", "tarih"):
        return tur
    if tur == "kimlik":
        return "liste"
    return "metin" if alan in _SERBEST_METIN else "liste"


@dataclass(frozen=True)
class AlanSuzgeci:
    alan: str                       # 'evrak_tipi' | 'alan:<anahtar>'
    degerler: Tuple[str, ...]       # dolu değerler (tekrarsız)
    bos: bool                       # "(boş)" kovası seçili mi
    duzey: str                      # 'siparis' | 'kalem'
    varlik: Optional[str] = None    # serbest alanın varlığı (purchase_orders | order_items | products)
    yetki: bool = False             # sütun bazlı veri yetkisi kuralının ifadesi mi (kural_suzgeci) — T17J ek
    op: str = "in"                  # Tur 45-C koşulu (SUZGEC_OPLARI); in = eski davranış
    spec: Optional[str] = None      # tf_kosul argümanı (json [op, tür, arg]) — yalnız _YEREL_OP dışı koşulda
    okunus: str = ""                # yerel olmayan koşulun okunur değeri ("10.000–50.000 TL")

    @property
    def serbest(self) -> bool:
        return self.alan.startswith(ALAN_ONEK)

    @property
    def anahtar(self) -> Optional[str]:
        return self.alan[len(ALAN_ONEK):] if self.serbest else None


def aktif_alanlar() -> Tuple["AlanSuzgeci", ...]:
    return _ALANLAR.get()


def alanlari_ayarla(alanlar: Sequence[AlanSuzgeci]) -> None:
    _ALANLAR.set(tuple(alanlar))


def _degerleri_ayir(metin: str) -> List[str]:
    """'a|b<ters>|c|' → ['a', 'b|c', ''] — ters bölü sonraki '|' ya da ters bölüyü kaçırır."""
    out, cur, i = [], [], 0
    while i < len(metin):
        ch = metin[i]
        if ch == _TERS and i + 1 < len(metin) and metin[i + 1] in ("|", _TERS):
            cur.append(metin[i + 1])
            i += 2
            continue
        if ch == "|":
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
        i += 1
    out.append("".join(cur))
    return out


def deger_kacir(v: str) -> str:
    """_degerleri_ayir'ın tersi (istemci aynı kuralı uygular: web/src/shell/suzgec.ts)."""
    return v.replace(_TERS, _TERS + _TERS).replace("|", _TERS + "|")


def f_ayristir_op(ham: Sequence[str]) -> List[Tuple[str, str, List[str]]]:
    """Yalnız sözdizimi: [(alan, koşul, [değer…])]. `alan:…` → koşul 'in'; `alan~op:…` → op (SUZGEC_OPLARI).
    Kayıt ve tür denetimi alan_suzgecleri_coz'da. Hatalı biçim → ValueError (mesaja kullanıcı DEĞERİ yazılmaz)."""
    if len(ham) > SUZGEC_EN_COK:
        raise ValueError(f"en çok {SUZGEC_EN_COK} süzgeç")
    out = []
    for p in ham:
        if not isinstance(p, str) or len(p) > F_UZUNLUK:
            raise ValueError("süzgeç çok uzun")
        onek = ALAN_ONEK if p.startswith(ALAN_ONEK) else ""
        gov = p[len(onek):]
        if ":" not in gov:
            raise ValueError("süzgeç biçimi alan:değer olmalı")
        ad, degerler = gov.split(":", 1)
        op = "in"
        if OP_AYRAC in ad:
            ad, op = ad.split(OP_AYRAC, 1)
            if op not in SUZGEC_OPLARI:
                raise ValueError("bilinmeyen süzgeç koşulu")
        if not (_ANAHTAR_RE if onek else _STD_AD_RE).fullmatch(ad):
            raise ValueError("geçersiz alan adı")
        vals = _degerleri_ayir(degerler)
        if len(vals) > DEGER_EN_COK:
            raise ValueError(f"bir alanda en çok {DEGER_EN_COK} değer")
        if any(len(v) > DEGER_UZUNLUK for v in vals):
            raise ValueError("süzgeç değeri çok uzun")
        out.append((onek + ad, op, vals))
    return out


def f_ayristir(ham: Sequence[str]) -> List[Tuple[str, List[str]]]:
    """Eski biçim: [(alan, [değer…])]. Koşullu süzgeç (`alan~op:`) alan adını `alan~op` olarak döner — yalnız 'in'
    değerlerini okuyan eski çağıranlar (görünüm, hazır rapor) onu tanınan alan saymaz (fail-closed)."""
    return [(a if op == "in" else f"{a}{OP_AYRAC}{op}", v) for a, op, v in f_ayristir_op(ham)]


def _alan_turu(conn, alan: str) -> Tuple[str, str, Optional[str]]:
    """(düzey, tür, serbest varlık) — beyaz liste ya da isteğin görebildiği field_registry; yoksa ValueError."""
    if alan.startswith(ALAN_ONEK):
        r = conn.execute("SELECT entity FROM field_registry WHERE key = ?", (alan[len(ALAN_ONEK):],)).fetchone()
        if r is None or r[0] not in SERBEST_DUZEY:
            raise ValueError("bilinmeyen alan")
        return SERBEST_DUZEY[r[0]], "metin", r[0]
    spec = STANDART_ALANLAR.get(alan)
    if spec is None:
        raise ValueError("bilinmeyen alan")
    return spec["duzey"], spec["tur"], None


def _dolu_degerler(alan: str, tur: str, vals: Sequence[str]) -> List[str]:
    dolu: List[str] = []
    kanonik = STANDART_ALANLAR.get(alan, {}).get("kanonik_kimlik")
    for ham in vals:
        v = bosluk_kirp(ham)
        if kanonik and v and not _KANONIK_KIMLIK_RE.fullmatch(ham):     # kırpılmamış ham değer: ` 1` de kanonik değil
            raise ValueError("bu alan yalnız kayıt kimliğiyle süzülür (pozitif tam sayı, ör. 12); kod ya da başka "
                             "yazım kabul edilmez")
        if not v or v in dolu:
            continue
        if tur == "kimlik" and not _KIMLIK_RE.fullmatch(v):
            raise ValueError("bu alanın değeri kimlik (tamsayı) olmalı")
        dolu.append(v)
    return dolu


def _tl_yaz(n: float) -> str:
    t = f"{n:,.2f}".rstrip("0").rstrip(".")
    return t.replace(",", "_").replace(".", ",").replace("_", ".")


def _tarih_yaz(iso: str) -> str:
    return f"{iso[8:10]}.{iso[5:7]}.{iso[0:4]}"


_OKUNUS_OP = {"esit": "= ", "esit_degil": "≠ ", "gt": "> ", "ge": "≥ ", "lt": "< ", "le": "≤ "}
_GORELI_AD = {"bu_ay": "bu ay", "son_30": "son 30 gün", "bu_ceyrek": "bu çeyrek", "bu_yil": "bu yıl",
              "gecen_yil": "geçen yıl"}


def _kosul_kur(tur: str, op: str, vals: List[str], ref: Optional[str]) -> Tuple[str, str]:
    """Yerel olmayan koşul → (tf_kosul spec, okunur değer). Değerler tablo filtresinin kuralıyla doğrulanır."""
    import json
    from app.services.tablo_filtre import _goreli, _tek   # döngüsel içe aktarmayı önler (tablo_filtre → filters)
    tf_tur = tur                      # metin / para / tarih — tablo filtresinin tür adları (kimlik yerel SQL'de)
    dolu = [v for v in (bosluk_kirp(x) for x in vals) if v]
    yaz = (lambda x: _tl_yaz(x) + " TL") if tur == "para" else (_tarih_yaz if tur == "tarih" else str)
    if op in GORELI_OP:
        if dolu:
            raise ValueError("bu koşul değer almaz")
        from datetime import date
        op2, arg = _goreli(op, ref or date.today().isoformat())
        okunus = f"{_GORELI_AD[op]} ({_tarih_yaz(arg[0])}–{_tarih_yaz(arg[1])})"
        op = op2
    elif op == "arasinda":
        if len(vals) != 2:
            raise ValueError("arasında koşulu iki değer ister (a|b)")
        a, b = _tek(tf_tur, vals[0]), _tek(tf_tur, vals[1])
        arg = [min(a, b), max(a, b)]
        okunus = (f"{_tl_yaz(arg[0])}–{_tl_yaz(arg[1])} TL" if tur == "para"
                  else f"{_tarih_yaz(arg[0])}–{_tarih_yaz(arg[1])}")
    else:
        if len(vals) != 1:
            raise ValueError("bu koşul tek değer ister")
        arg = _tek(tf_tur, vals[0])
        if tur == "metin":
            ham = bosluk_kirp(vals[0])
            okunus = {"icerir": f"“{ham}” içerir", "baslar": f"“{ham}” ile başlar"}.get(op) or _OKUNUS_OP[op] + ham
        else:
            okunus = _OKUNUS_OP[op] + yaz(arg)
    return json.dumps([op, tf_tur, arg], ensure_ascii=False, separators=(",", ":")), okunus


def alan_suzgecleri_coz(conn, ham: Sequence[str], ref: Optional[str] = None,
                        company_id: Optional[int] = None, kisi: Optional[bool] = None) -> List[AlanSuzgeci]:
    """f parametrelerini doğrular → AlanSuzgeci listesi (aynı alanın 'in' süzgeçleri birleşir: VEYA; koşullu süzgeç
    ayrı VE koşulu). Beyaz liste dışı alan, isteğin görmediği serbest alan, kimlik alanında tamsayı olmayan değer,
    alan türüne uymayan koşul/değer → ValueError (uç 400 verir). `conn` gölge görünümlü olmalı: field_registry
    isteğin yetki kapsamıyla okunur. `ref`: göreli tarihin veri tarihi (verilmezse firma kapsamındaki son dönem
    tarihi — tablo filtresiyle aynı kural, metrikler.ref_date_firma). `kisi`: kişi izni (verilmezse isteğin bağlamı,
    kisi_izni); izinsiz kişi alanı → KisiIzniYok."""
    birlesik: Dict[str, List[str]] = {}
    kosullu: List[Tuple[str, str, List[str]]] = []
    ayrik = f_ayristir_op(ham)
    if (not (kisi_izni() if kisi is None else kisi) and any(kisi_alani_mi(a) for a, _, _ in ayrik)
            and not (kisi is None and kendi_adi_suzgeci_mi(conn, ayrik))):      # Tur 47-L: kendi adı izin istemez
        raise KisiIzniYok("bu süzgeç alanı kişi izni (Ekip · kişi bazlı veri) ister")
    if satinalmaci_gizli() and any(kisi_alani_mi(a) for a, _, _ in ayrik):
        # Tur 53-P5: ad anahtarı kapalı → satınalmacıyla süzme/gruplama 403 (çağıranın verdiği `kisi` izni de ezilmez)
        raise KisiIzniYok("satınalmacı adı profilinize açık değil")
    for alan, op, vals in ayrik:
        if op == "in":
            birlesik.setdefault(alan, []).extend(vals)
        else:
            kosullu.append((alan, op, vals))
    out = []
    for alan, vals in birlesik.items():
        duzey, tur, varlik = _alan_turu(conn, alan)
        out.append(AlanSuzgeci(alan, tuple(_dolu_degerler(alan, tur, vals)), any(not bosluk_kirp(v) for v in vals),
                               duzey, varlik))
    for alan, op, vals in kosullu:
        duzey, tur, varlik = _alan_turu(conn, alan)
        if op not in TUR_OPLARI[tur] or (agac_alani_mi(alan) and op != "in"):
            raise ValueError("bu koşul bu alan türünde kullanılamaz")
        if op == "nin":
            out.append(AlanSuzgeci(alan, tuple(_dolu_degerler(alan, tur, vals)), any(not bosluk_kirp(v) for v in vals),
                                   duzey, varlik, op=op))
            continue
        if op in ("bos", "dolu"):
            if any(bosluk_kirp(v) for v in vals):
                raise ValueError("bu koşul değer almaz")
            out.append(AlanSuzgeci(alan, (), False, duzey, varlik, op=op))
            continue
        if op == TERMIN_OP:
            if alan.startswith(ALAN_ONEK) or not STANDART_ALANLAR[alan].get("termin"):
                raise ValueError("bu koşul yalnız termin tarihinde kullanılır")
            if any(bosluk_kirp(v) for v in vals):
                raise ValueError("bu koşul değer almaz")
            if ref is None:
                from app.services.analytics.metrikler import ref_date_firma
                ref = ref_date_firma(conn, company_id)
            okunus = f"termini geçmiş (veri tarihi {_tarih_yaz(ref)})" if ref else "termini geçmiş (veri tarihi yok)"
            out.append(AlanSuzgeci(alan, (), False, duzey, varlik, op=op, spec=ref, okunus=okunus))
            continue
        if op in GORELI_OP and ref is None:
            from app.services.analytics.metrikler import ref_date_firma
            ref = ref_date_firma(conn, company_id)
        spec, okunus = _kosul_kur(tur, op, vals, ref)
        out.append(AlanSuzgeci(alan, (), False, duzey, varlik, op=op, spec=spec, okunus=okunus))
    return out


def alan_ifadesi(s: AlanSuzgeci, po: str = "po", oi: str = "oi", p: str = "p") -> Tuple[str, List]:
    """Alanın değer ifadesi (boşsa NULL) + parametreleri. Serbest alanın JSON yolu parametredir."""
    if s.serbest:
        alias = {"purchase_orders": po, "order_items": oi, "products": p}[s.varlik]
        return (_metin(f"json_extract(CASE WHEN json_valid({alias}.extra) THEN {alias}.extra END, ?)"),
                [f'$."{s.anahtar}"'])
    spec = STANDART_ALANLAR[s.alan]
    if s.yetki and "yetki_expr" in spec:
        return spec["yetki_expr"].format(po=po, oi=oi, p=p), []
    if spec["expr"] == "@talep_eden":
        return _metin(talep_eden_sql(po)), []      # T17J ek: tek kural (dosya > talep dökümü), skaler biçim
    if spec["expr"] == "@satinalmaci":
        from app.services.ekip.hesap import BUYER_SQL       # TEK ifade (ekip hesabı); döngüsel içe aktarmayı önler
        return _metin(re.sub(r"\bpo\.", f"{po}.", BUYER_SQL)), []
    if spec["expr"] == "@tutar":
        from app.services.analytics.metrikler import spend_sql
        return spend_sql(f"{oi}.amount_excl_tax", po, oi), []
    if spec["expr"] == "@para_birimi":
        from app.services.analytics.metrikler import para_birimi_sql   # döngüsel içe aktarmayı önler
        # kur kuralının normalleştirmesi + aynı boşluk kırpması (değer listesi = süzgeç sonucu)
        return _metin(para_birimi_sql(po, None)), []      # T17C: süzgeç sipariş düzeyinde (başlık para birimi)
    return spec["expr"].format(po=po, oi=oi, p=p), []


def kimlik_alani_mi(alan: str) -> bool:
    return STANDART_ALANLAR.get(alan, {}).get("tur") == "kimlik"


# Kategori ağacı: seçilen düğümler + tüm alt düğümleri (özyinelemeli CTE; UNION tekrarı keser → bozuk/döngülü ebeveyn
# zinciri sonsuz döngüye girmez). Değerler `?` parametresidir.
def _agac_sql(n: int) -> str:
    return ("(WITH RECURSIVE kat_agac(id) AS (SELECT id FROM product_categories WHERE id IN ("
            + ",".join("?" * n) + ") UNION SELECT pc_a.id FROM product_categories pc_a JOIN kat_agac ON "
            "pc_a.parent_id = kat_agac.id) SELECT id FROM kat_agac)")


def agac_alani_mi(alan: str) -> bool:
    return bool(STANDART_ALANLAR.get(alan, {}).get("agac"))


def _kosul(s: AlanSuzgeci, expr: str, xp: List) -> Tuple[str, List]:
    if s.op == TERMIN_OP:
        # Gecikmiş açık kalem — TEK tanım: metrikler.BEKLEYEN_KALEM (Python eşi icgoru._bekleyen / termin_sinifi) +
        # termin (geçerli ISO tarih) < veri tarihi. Kalem takma adı alanın ifadesinden ('oi_s.promised_date' → oi_s).
        from app.services.analytics.metrikler import termin_gecmis_sql   # Tur 46-D: tablo filtresiyle ortak yardımcı
        m = re.fullmatch(r"(\w+)\.promised_date", expr)
        if m is None or s.spec is None:
            return "0", []                           # veri tarihi yok → hiçbir kalem gecikmiş sayılmaz
        return termin_gecmis_sql(m.group(1)), [s.spec]
    if s.op not in _YEREL_OP:
        # tablo filtresinin TEK kuralı (tablo_filtre.uyar) — değer ve argüman `?` parametresi (spec json)
        return f"(tf_kosul(?, {expr}, NULL) = 1)", [s.spec] + xp
    if s.op == "bos":
        return f"({expr} IS NULL)", xp
    if s.op == "dolu":
        return f"({expr} IS NOT NULL)", xp
    vals = [int(v) for v in s.degerler] if kimlik_alani_mi(s.alan) else list(s.degerler)
    if s.op == "nin":
        # hariç: değer listesinde olmayan; "(boş)" listede değilse boş değer de kalır (tablo filtresi nin ile aynı)
        if not vals:
            return (f"({expr} IS NOT NULL)", xp) if s.bos else ("1", [])
        yer = ",".join("?" * len(vals))
        if s.bos:
            return f"({expr} IS NOT NULL AND {expr} NOT IN ({yer}))", xp + xp + vals
        return f"({expr} IS NULL OR {expr} NOT IN ({yer}))", xp + xp + vals
    parts, params = [], []
    if s.degerler and agac_alani_mi(s.alan):
        parts.append(f"{expr} IN {_agac_sql(len(s.degerler))}")
        params += xp + vals
    elif s.degerler:
        if STANDART_ALANLAR.get(s.alan, {}).get("tur") == "para":
            vals = [_sayi_ya_da_metin(v) for v in vals]
        parts.append(f"{expr} IN ({','.join('?' * len(s.degerler))})")
        params += xp + vals
    if s.bos:
        parts.append(f"{expr} IS NULL")
        params += xp
    if not parts:
        return "0", []
    return "(" + " OR ".join(parts) + ")", params


def _sayi_ya_da_metin(v: str):
    try:
        return float(v)
    except ValueError:
        return v


def bos_kapsar(s: AlanSuzgeci) -> bool:
    """Değeri boş (NULL) satır bu koşula uyar mı — kalem alanında KALEMSİZ sipariş de aynı kovaya girer."""
    if s.op == "in":
        return s.bos
    if s.op == "nin":
        return not s.bos
    if s.op in ("bos", "dolu"):
        return s.op == "bos"
    if s.op == TERMIN_OP:
        return False                                  # kalemsiz sipariş gecikmiş kalem taşımaz
    from app.services.tablo_filtre import tf_kosul
    return bool(tf_kosul(s.spec, None))


def alan_suzgec_sql(alanlar: Sequence[AlanSuzgeci], alias: str = "po") -> Tuple[str, List]:
    """Alan süzgeçlerinin `AND …` eki (sipariş takma adına göre). Alanlar arası VE, alan içinde VEYA.
    Kalem alanı: eşleşen kalemi olan sipariş; "(boş)" kovası kalemsiz siparişi de kapsar (değer listesi
    LEFT JOIN ile aynı kovayı sayar)."""
    sql, params = "", []
    for s in alanlar:
        if s.duzey == "siparis":
            expr, xp = alan_ifadesi(s, po=alias)
            k, kp = _kosul(s, expr, xp)
            sql += f" AND {k}"
            params += kp
        else:
            expr, xp = alan_ifadesi(s, po=alias, oi="oi_s", p="p_s")
            k, kp = _kosul(s, expr, xp)
            ek = (f" OR NOT EXISTS (SELECT 1 FROM order_items oi_b WHERE oi_b.order_id = {alias}.id)"
                  if bos_kapsar(s) else "")
            sql += (" AND (EXISTS (SELECT 1 FROM order_items oi_s LEFT JOIN products p_s ON p_s.id = oi_s.product_id"
                    f" WHERE oi_s.order_id = {alias}.id AND {k}){ek})")
            params += kp
    return sql, params


def tesis_suzgec_sql(alanlar: Sequence[AlanSuzgeci], alias: str) -> Tuple[str, List]:
    """Tur 77: teklif `q` / talep `r` takma adında TESİS süzgecinin `AND …` eki; diğer alan süzgeçleri burada yok (alan
    süzgeçleri sipariş alanıdır). Teklif satır düzeyindedir. Talepte tesis kalemdedir, karışık talebin başlığı boştur:
    koşul başlıkta (karışık değilse) ya da herhangi bir kalemde aranır; böylece karışık talep yalnız kendi tesislerinde,
    tümü boş talep yalnız "(boş)" kovasında görünür. `bagli_siparis` kaynaklı talebin kalemleri boştur (P3), kalem aranmaz."""
    sql, params = "", []
    for s in alanlar:
        if s.alan != "tesis":
            continue
        if alias == "q":
            k, kp = _kosul(s, "q.tesis_id", [])
            sql += f" AND {k}"
            params += kp
            continue
        kb, pb = _kosul(s, f"{alias}.tesis_id", [])
        ka, pa = _kosul(s, "ri_t.tesis_id", [])
        sql += (f" AND ((COALESCE({alias}.tesis_durumu, '') <> 'karisik' AND {kb}) OR "
                f"(COALESCE({alias}.tesis_kaynak, '') <> 'bagli_siparis' AND EXISTS (SELECT 1 FROM requisition_items ri_t "
                f"WHERE ri_t.requisition_id = {alias}.id AND {ka})))")
        params += pb + pa
    return sql, params


def tesis_satir_suzgec_sql(alanlar: Sequence[AlanSuzgeci], ifade: str) -> Tuple[str, List]:
    """Satırın kendi tesis ifadesinde tesis süzgeci (`AND …`): kalem başına satır dönen talep listesi, karışık talebin yalnız
    uyan kalemini gösterir. `tesis_suzgec_sql`in daraltmasıdır, tek başına başlık kuralını taşımaz."""
    sql, params = "", []
    for s in alanlar:
        if s.alan == "tesis":
            k, kp = _kosul(s, ifade, [])
            sql += f" AND {k}"
            params += kp
    return sql, params


def tesis_talep_kalem_suzgec_sql(r: str = "r", ri: str = "ri") -> Tuple[str, List]:
    """Tur 77: talep kalemi sayan sorgunun istek tesis süzgeci: karışık talebin öbür tesis kalemi sayılmaz. `bagli_siparis`
    kaynaklı talebin kalem tesisi boştur (P3), kalem başlığın tesisindedir (`tesis_suzgec_sql` ile aynı kural). Seçim varken
    q/r'ye tesis geçmez (po_filter), burada da eklenmez."""
    if aktif_secim():
        return "", []
    sql, params = "", []
    for s in aktif_alanlar():
        if s.alan != "tesis":
            continue
        ka, pa = _kosul(s, f"{ri}.tesis_id", [])
        kb, pb = _kosul(s, f"{r}.tesis_id", [])
        sql += f" AND ({ka} OR (COALESCE({r}.tesis_kaynak, '') = 'bagli_siparis' AND {kb}))"
        params += pa + pb
    return sql, params


def kalem_suzgec_sql(oi: str = "oi", alanlar=_ISTEGIN, secim=_ISTEGIN) -> Tuple[str, List]:
    """Tur 37-B: KALEM düzeyi alan süzgeçlerinin KALEM koşulu (`AND …`) — `{oi}` takma adlı kalem satırını süzer.
    po_filter kalem alanını sipariş seçimine çevirir (eşleşen kalemi olan siparişin TÜM kalemleri); kalem/ürün
    sayan hesap (ürün listesi) bunu po_filter'a EK olarak verir: yalnız eşleşen kalemler sayılır. Sipariş düzeyi
    alan ve yetki kuralı burada YOK (po_filter'da kalır). Seçim varken alan süzgeci uygulanmaz (po_filter ile aynı).
    Koşul alias'tan bağımsız alt sorgudur (kalem kimliğiyle); değerler `?` parametresidir."""
    if secim is _ISTEGIN:
        secim = aktif_secim() if alanlar is _ISTEGIN else None
    if alanlar is _ISTEGIN:
        alanlar = aktif_alanlar()
    if secim:
        return "", []
    sql, params = "", []
    for s in alanlar:
        if s.duzey != "kalem":
            continue
        expr, xp = alan_ifadesi(s, po="po_k", oi="oi_k", p="p_k")
        k, kp = _kosul(s, expr, xp)
        # "(boş)" kovası kalemsiz siparişi de kapsar (alan_suzgec_sql ile aynı): LEFT JOIN'in kalemsiz satırı kalır
        bos = f"{oi}.id IS NULL OR " if bos_kapsar(s) else ""
        # tutar gibi sipariş başlığını (kur, para birimi) okuyan kalem ifadesi için başlık katılır
        po_k = (" JOIN purchase_orders po_k ON po_k.id = oi_k.order_id"
                if not s.serbest and STANDART_ALANLAR[s.alan].get("po_gerek") else "")
        sql += (f" AND ({bos}EXISTS (SELECT 1 FROM order_items oi_k{po_k} LEFT JOIN products p_k ON p_k.id = oi_k.product_id"
                f" WHERE oi_k.id = {oi}.id AND {k}))")
        params += kp
    return sql, params


def _tesis_okunur_degerler(degerler, conn) -> List[str]:
    """Tesis süzgeci özette kimlikle değil etiketle (Tur 78). Görünmeyen kimlik ham yazılmaz: "Tesis" (tekrarsız).
    Çağıran etiketlediyse metin olduğu gibi kalır."""
    kimlikler = [v for v in degerler if str(v).isdigit()]
    if not kimlikler:
        return [str(v) for v in degerler]
    baglanti = get_db() if conn is None else conn
    try:
        harita = tesis_etiketleri(baglanti, kimlikler)
    finally:
        if conn is None:
            baglanti.close()
    return list(dict.fromkeys(harita.get(int(v), "Tesis") if str(v).isdigit() else str(v) for v in degerler))


def alan_suzgec_ozeti(alanlar: Optional[Sequence[AlanSuzgeci]] = None, conn=None) -> Dict[str, str]:
    """Dayanak / Excel için okunur özet: {'süzgeç: Evrak tipi': 'PO002 veya (boş)'}. `conn` yoksa tesis etiketi için
    isteğin kapsamında bağlantı açılır."""
    alanlar = aktif_alanlar() if alanlar is None else alanlar
    out: Dict[str, str] = {}
    for s in alanlar:
        ad = STANDART_ALANLAR[s.alan]["label"] if s.alan in STANDART_ALANLAR else s.alan
        ham = _tesis_okunur_degerler(s.degerler, conn) if s.alan == "tesis" else s.degerler
        degerler = [str(v) for v in ham] + (["(boş)"] if s.bos else [])
        if s.op == "in":
            metin = " veya ".join(degerler)
        elif s.op == "nin":
            metin = ", ".join(degerler) + " hariç"
        elif s.op in ("bos", "dolu"):
            metin = "(boş)" if s.op == "bos" else "dolu (boş değil)"
        else:
            metin = s.okunus
        k = f"süzgeç: {ad}"
        out[k] = f"{out[k]} ve {metin}" if k in out else metin     # aynı alanda birden çok koşul: VE
    return out


def kisi_suzgeci_var(ham: Sequence[str]) -> bool:
    """Ham f listesinde kişi alanı var mı (sözdizimi bozuksa False — bozuk girdi kendi kapısında reddedilir)."""
    try:
        return any(kisi_alani_mi(a) for a, _, _ in f_ayristir_op(list(ham or [])))
    except ValueError:
        return False


async def alan_suzgec_kapsami(request: Request, etkin=Depends(_etkin_hesapla), user: dict = Depends(get_current_user), f: Optional[List[str]] = Query(
        None, description="Alan süzgeci `alan:değer1|değer2` (tekrarlanabilir). Alanlar arası VE, alan içinde "
                          "VEYA; boş değer = (boş) kovası. Koşullu: `alan~koşul:değer` (nin, icerir, baslar, esit, "
                          "esit_degil, gt, ge, lt, le, arasinda a|b, bos, dolu, bu_ay, son_30, bu_ceyrek, bu_yil, "
                          "gecen_yil). Alan listesi: GET /api/filters/fields")):
    """Veri uçlarının alan süzgeci bağımlılığı (main._auth, firma_kapsami'ndan SONRA): `f`'yi doğrular ve
    isteğin bağlamına koyar; po_filter kullanan her uç (ve sipariş listesi/Excel) otomatik uygular.
    Geçersiz → 400; izinsiz kişi alanı (satınalmacı) → 403. Bağlam async bağımlılıkta kurulur (firma_kapsami ile aynı
    gerekçe). Kişi izni de burada bağlama konur (değer/alan listesi uçları okur)."""
    from app.yetki_profili import satinalmaci_gorur
    gorur = satinalmaci_gorur(etkin.acik)                           # Tur 53-P5: ad anahtarı kapalı → kişi alanı yok
    kisi_izni_ayarla(KISI_IZNI in etkin.acik and gorur)
    # Tur 47-L: kendi adlarıyla süzme. Tur 60-B: kişi önizlemesinde önizlenen kişinin adları (profil önizlemesinde yok)
    isteyen_ayarla(None if not gorur else (etkin.onizleme_kullanici if etkin.onizleme else user.get("id")))
    if not f:
        alanlari_ayarla(())
        return ()
    try:
        f_ayristir(f)       # önce sözdizimi (DB açmadan)
        conn = get_db()     # gölge görünümlü: serbest alan kaydı isteğin yetkisiyle
        try:
            cid = request.query_params.get("company_id")     # göreli tarihin veri tarihi firmaya göre (tablo filtresi)
            alanlar = alan_suzgecleri_coz(conn, f, company_id=int(cid) if cid and cid.isdigit() else None)
            tesis_suzgeci_denetle(conn, alanlar)      # Tur 77: görünür kümede olmayan ya da var olmayan tesis → 403
        finally:
            conn.close()
    except KisiIzniYok:
        raise HTTPException(403, "Bu süzgeç alanı profilinize açık değil")
    except ValueError as e:
        raise HTTPException(400, f"Süzgeç geçersiz: {e}")
    alanlari_ayarla(alanlar)
    return tuple(alanlar)


# ─── Sütun bazlı veri yetkisi (Tur 5 F — şema onaylı) ─────────────────────────────────────────
# Kural = (alan, izinli değerler). Alan yalnız SİPARİŞ düzeyinde METİN alanı olabilir: tanınan sipariş alanları
# (firma kodu hariç — o firma yetkisidir) ya da içeri aktarılan sipariş serbest alanı (`alan:<anahtar>`, varlık
# purchase_orders). Kalem düzeyi (kategori, birim…) ve kimlik alanları (tedarikçi) kural OLAMAZ: kalem kuralı
# siparişi yarım gösterir (toplamlar bozulur); kimlik geri dönüş/yeniden içe aktarmada başka kayda kayabilir.
# Değer karşılaştırması süzgeçle AYNI normalleştirmeyle (alan_ifadesi: boşluk kırpma; para birimi kur kuralı).
# Kısıtlı alanda değeri boş (NULL/boşluk) kayıt `IN` koşulunu sağlamaz → görünmez.
VERI_YETKISI_STANDART = tuple(k for k, v in STANDART_ALANLAR.items()
                              if v["duzey"] == "siparis" and v["tur"] == "metin" and k != "firma_kodu"
                              and not v.get("yetkisiz"))


def veri_yetkisi_alani_mi(alan: str) -> bool:
    """Sözdizimi düzeyinde: tanınan sipariş metin alanı ya da `alan:<anahtar>` (varlığı kayıtta ayrıca denetlenir)."""
    if alan.startswith(ALAN_ONEK):
        return bool(_ANAHTAR_RE.fullmatch(alan[len(ALAN_ONEK):]))
    return alan in VERI_YETKISI_STANDART


def kural_suzgeci(alan: str) -> AlanSuzgeci:
    if alan.startswith(ALAN_ONEK):
        return AlanSuzgeci(alan, (), False, "siparis", "purchase_orders", yetki=True)
    return AlanSuzgeci(alan, (), False, "siparis", yetki=True)


# Tur 49-Y2 (karar 2026-10-13, karar C: "Teklif ile sipariş tipinin ne alakası var"): kural TABLO BAZINDA uygulanır.
# Kuralın alanı tabloda GERÇEKTEN VARSA kural o tabloya uygulanır (değeri boş kayıt `IN`'i sağlamaz → görünmez,
# fail-closed); tabloda HİÇ YOKSA kural o tabloya GİRMEZ (koşul eklenmez — o tabloyu yalnız firma yetkisi ve tabloda
# karşılığı olan kurallar belirler). Sipariş tipi, ödeme yöntemi/koşulu ve sipariş serbest alanı (`alan:`) teklif ve
# talepte YOK; para birimi teklif ve talepte, talep eden talepte VAR (siparişle aynı normalleştirme: para birimi kur
# kuralı, talep eden ham değer + boşluk kırpma — yetki türetmeyle genişlemez). Bu haritada olmayan tablo (cari =
# ledger_balances, karar C kapsamı dışında) kural varken `0` kalır (Tur 5 F fail-closed).
def _kural_pb(a: str) -> str:
    from app.services.analytics.metrikler import para_birimi_sql   # döngüsel içe aktarmayı önler
    return _metin(para_birimi_sql(a, None))


KURAL_TABLO_ALANLARI: Dict[str, Dict[str, Callable[[str], str]]] = {
    "quotes": {"para_birimi": _kural_pb},
    "requisitions": {"para_birimi": _kural_pb, "talep_eden": lambda a: _metin(f"{a}.requestor")},
}
# Kayıt türü (auth.KAPSAM_DISI_TURLER) → tablo
TUR_TABLO = {"teklif": "quotes", "talep": "requisitions", "cari": "ledger_balances"}
# po_filter takma adı → tablo (sipariş dışı takma adlar; bilinmeyen takma ad kural varken `0`)
TAKMA_TABLO = {"q": "quotes", "r": "requisitions"}


def kural_tabloya_uygulanir(alan: str, tablo: str) -> bool:
    """Kural bu tabloya girer mi (alan tabloda var mı). Sipariş tablosu: her geçerli kural. Bilinmeyen tablo: evet
    (koşul `0` olur — fail-closed)."""
    if tablo == "purchase_orders" or tablo not in KURAL_TABLO_ALANLARI:
        return True
    return alan in KURAL_TABLO_ALANLARI[tablo]


def sutun_ikinci_kilit(kurallar, alias: str = "po", tablo: str = "purchase_orders") -> Tuple[str, List]:
    """Gölge görünüm üstünde sütun kuralı. Tur 77: tesis kısıtında karışık başlığın alanı görünümde boştur
    (database.tesis_baslik_maskeleri); kural görünümle aynı kümeyi versin diye ana alana bakar. Kısıt yokken `sutun_kosulu`."""
    if aktif_tesis() is None or tablo not in ("purchase_orders", "requisitions"):
        return sutun_kosulu(kurallar, alias, tablo)
    ss, sp = sutun_kosulu(kurallar, "x", tablo)
    return f"{alias}.id IN (SELECT x.id FROM main.{tablo} x WHERE {ss})", sp


def sutun_kosulu(kurallar, alias: str = "po", tablo: str = "purchase_orders") -> Tuple[str, List]:
    """Kuralların `(… AND …)` koşulu (parametreli). Geçersiz alan / boş değer kümesi → o kural `0` (fail-closed).
    `tablo` sipariş değilse yalnız o tabloda karşılığı olan kurallar girer (KURAL_TABLO_ALANLARI); haritada olmayan
    tablo kural varken `0`."""
    parca, params = [], []
    for alan, degerler in kurallar:
        if not veri_yetkisi_alani_mi(alan):
            parca.append("0")
            continue
        if tablo != "purchase_orders":
            alanlar = KURAL_TABLO_ALANLARI.get(tablo)
            if alanlar is None:
                parca.append("0")
                continue
            if alan not in alanlar:
                continue                      # alan bu tabloda yok → kural bu tabloya girmez (karar C)
        if not degerler:
            parca.append("0")
            continue
        if tablo == "purchase_orders":
            expr, xp = alan_ifadesi(kural_suzgeci(alan), po=alias)
        else:
            expr, xp = KURAL_TABLO_ALANLARI[tablo][alan](alias), []
        parca.append(f"{expr} IN ({','.join('?' * len(degerler))})")
        params += xp + list(degerler)
    return "(" + " AND ".join(parca or ["1"]) + ")", params


def kural_etki_metni(alan: str, etiket: str) -> str:
    """Profil düzenleyicisinin tek satır ipucu (Tur 49-Y2 KAPI isteği 4): kural hangi ekranları etkiler. TEK KAYNAK
    KURAL_TABLO_ALANLARI — ipucu uygulanan kuraldan ayrışamaz. Cari bakiyeler her kuralda kapsam dışı (Tur 5 F)."""
    girer = [ad for t, ad in (("quotes", "teklifler"), ("requisitions", "talepler")) if alan in KURAL_TABLO_ALANLARI[t]]
    girmez = [ad for ad in ("teklifler", "talepler") if ad not in girer]
    ekran = "Siparişler, Açık siparişler, raporlar" + "".join(f", {g}" for g in girer)
    ek = f" — {' ve '.join(x[:-3] + 'leri' for x in girmez)} etkilemez" if girmez else ""
    return f"{etiket} kuralı: {ekran}{ek}; cari bakiyeler bu kuralla gösterilmez"


def tablo_kapali(kurallar, tablo: str) -> bool:
    """Kurallar bu tablonun TÜM kayıtlarını gizliyor mu (koşulda `0` parçası) — `auth.kapsam_disi`'nin tek ölçütü.
    Tabloda karşılığı olan kuralın süzmesi (kayıtların bir kısmı) kapalı SAYILMAZ."""
    return any(p.strip() == "0" for p in sutun_kosulu(kurallar, "x", tablo)[0][1:-1].split(" AND "))


def _sabit(v) -> str:
    """SQL metin sabiti (görünüm parametre alamaz). NUL ve vekil karakterli değer kabul edilmez."""
    v = str(v)
    if "\x00" in v or any(0xD800 <= ord(c) <= 0xDFFF for c in v):
        raise ValueError("geçersiz karakter")
    return "'" + v.replace("'", "''") + "'"


def sutun_gorunum_kosullari(kurallar) -> Dict[str, str]:
    """Gölge görünümler için tablo → koşul (takma ad `x`, sabitler gömülü). Sipariş: kural koşulu; teklif/talep: yalnız
    o tabloda karşılığı olan kurallar (Tur 49-Y2, karar C — alanı olmayan kural girmez); cari: `0`. Parametre sayısı
    ile `?` sayısı tutmazsa o tablonun koşulu `0` olur (fail-closed)."""
    out = {}
    for tablo in ("purchase_orders", "quotes", "requisitions", "ledger_balances"):
        sql, params = sutun_kosulu(kurallar, "x", tablo)
        parcalar = sql.split("?")
        if len(parcalar) - 1 != len(params):
            sql = "0"
        else:
            try:
                sql = parcalar[0] + "".join(_sabit(p) + parcalar[i + 1] for i, p in enumerate(params))
            except ValueError:
                sql = "0"
        out[tablo] = sql
    return out


# ─── Kod sözlüğü (Tur 5 F) ──────────────────────────────────────────────────────────────────────────
# Ham kod → okunur ad. Sözlüğü olabilecek alan: süzgecin METİN alanları (tanınan ya da serbest); kimlik alanları
# (tedarikçi, kategori) zaten adla görünür. Hangi alanın sözlüğü olacağı kullanıcıdan gelir.
def sozluk_alani_mi(alan: str) -> bool:
    if alan.startswith(ALAN_ONEK):
        return bool(_ANAHTAR_RE.fullmatch(alan[len(ALAN_ONEK):]))
    return alan in STANDART_ALANLAR and STANDART_ALANLAR[alan]["tur"] == "metin"


def sozluk(conn, alan: Optional[str] = None) -> Dict[str, Dict[str, str]]:
    """{alan: {kod: ad}} — tek alan istenirse yalnız o. Kapsam süzmesi ÇAĞIRANDA (yalnız görünen kodların
    adı kullanılır)."""
    if alan is None:
        rows = conn.execute("SELECT field, code, label FROM main.code_dictionary").fetchall()
    else:
        rows = conn.execute("SELECT field, code, label FROM main.code_dictionary WHERE field = ?", (alan,)).fetchall()
    out: Dict[str, Dict[str, str]] = {}
    for f, c, lb in rows:
        out.setdefault(f, {})[c] = lb
    return out


# Tur 38 — TEK GÖSTERİM KURALI: kodun sözlük adı tanımlıysa ad, değilse kodun kendisi (ad uydurulmaz). Firma için
# ayrıca ad katmanı var (database.firma_ad_gorunumu_sql: `companies.name`); bu yardımcı firma DIŞI metin alanları
# (sipariş tipi, ödeme koşulu/yöntemi, birim, durumlar…) içindir. İstek başına alan başı TEK okuma: çağıran haritayı
# bir kez kurar, satırlara uygular. Sızıntı yok: yalnız çağıranın ZATEN gösterdiği kodu çevirir, sözlüğü listelemez.
def kod_adi(conn, alan: str) -> Callable[[Optional[str]], Optional[str]]:
    sz = sozluk(conn, alan).get(alan, {})

    def ad(kod):
        if kod is None or not sz:
            return kod
        return sz.get(bosluk_kirp(str(kod))) or kod
    return ad


# ─── Ortak metrik kuralları (kırmızı çizgi 1 — tek kaynak, KAPI hükmü 2026-09-25) ──────────────
# OTIF: teslim durumu BOŞ kalem "zamanında değil" SAYILMAZ; paydadan çıkar, dayanakta
#       `missing_delivery_status` olarak sayılır. Tüm OTIF hesapları otif_sql()'den geçer.
# Süre (teslim / faz süresi, gün): negatif ve LEAD_MAX_DAYS'i aşan süre dışlanır, dayanakta sayılır.
#       SQL tarafı lead_days_sql()/lead_valid_sql(), Python tarafı lead_ok().
LEAD_MAX_DAYS = 365


def delivery_known_sql(alias: str = "oi") -> str:
    return f"({alias}.delivery_status IS NOT NULL AND TRIM({alias}.delivery_status) != '')"


def _iptal_disi(alias: str) -> str:
    # TEK iptal tanımı metrikler.iptal_disi (metrikler bu modülü içe aktarır → geç içe aktarma, döngü yok)
    from app.services.analytics.metrikler import iptal_disi
    return iptal_disi(alias)


def _tam_teslim(alias: str, tol) -> str:
    # TEK tam teslim kuralı metrikler.tam_teslim_sql (Tur 47 B: tolerans) — geç içe aktarma, döngü yok
    from app.services.analytics.metrikler import tam_teslim_sql
    return tam_teslim_sql(alias, tol)


def otif_sql(cond: str = "1=1", alias: str = "oi", tol=None) -> str:
    """TAM TESLİM %: TAM teslim (metrikler.tam_teslim_sql — |gelen − sipariş| ÷ sipariş ≤ miktar toleransı, Ayarlar;
    miktar boşsa teslim durumu 'OK') / durumu BİLİNEN ve sipariş miktarı ≤0 olmayan kalem — termine BAKMAZ (adı "Tam teslim"; "zamanında ve tam" =
    icgoru.termin_ozeti, aynı tam kuralı). `tol`: None → Ayarlar'dan (SQL içinde okunur), sayı → oran (0,20).
    Durumu bilinen kalem yoksa NULL (veri yok), 0 değil. İptal kalem paydada DEĞİL (Tur 17 H1)."""
    cond = f"({cond}) AND {_iptal_disi(alias)}"
    known = f"{delivery_known_sql(alias)} AND NOT COALESCE({alias}.quantity <= 0, 0)"
    return (f"(100.0 * SUM(CASE WHEN ({cond}) AND {known} AND {_tam_teslim(alias, tol)} THEN 1 ELSE 0 END)"
            f" / NULLIF(SUM(CASE WHEN ({cond}) AND {known} THEN 1 ELSE 0 END), 0))")


def otif_n_sql(cond: str = "1=1", alias: str = "oi") -> str:
    """OTIF paydası (durumu bilinen, sipariş miktarı ≤0 olmayan, iptal dışı kalem sayısı)."""
    cond = f"({cond}) AND {_iptal_disi(alias)}"
    return (f"COALESCE(SUM(CASE WHEN ({cond}) AND {delivery_known_sql(alias)} AND NOT COALESCE({alias}.quantity <= 0, 0) "
            f"THEN 1 ELSE 0 END), 0)")


def otif_miktarsiz_sql(cond: str = "1=1", alias: str = "oi") -> str:
    """Tur 47 B: durumu bilinen ama sipariş miktarı ≤0 kalem — tam teslim sınıflanmaz, paydada değil, SAYILIR."""
    cond = f"({cond}) AND {_iptal_disi(alias)}"
    return (f"COALESCE(SUM(CASE WHEN ({cond}) AND {delivery_known_sql(alias)} "
            f"AND {alias}.quantity IS NOT NULL AND {alias}.quantity <= 0 THEN 1 ELSE 0 END), 0)")


def otif_missing_sql(cond: str = "1=1", alias: str = "oi") -> str:
    """Paydadan çıkan kalem: kalem VAR ama teslim durumu boş (LEFT JOIN'in kalemsiz satırı ve iptal kalem sayılmaz)."""
    cond = f"({cond}) AND {_iptal_disi(alias)}"
    return (f"COALESCE(SUM(CASE WHEN ({cond}) AND {alias}.id IS NOT NULL "
            f"AND NOT {delivery_known_sql(alias)} THEN 1 ELSE 0 END), 0)")


def lead_days_sql(start: Optional[str] = None, end: str = "oi.stock_entry_date") -> str:
    """Süre (gün) = bitiş − başlangıç. Varsayılan başlangıç = termin başlangıcı (Tur 47 A: onay tarihi, yoksa sipariş
    tarihi — metrikler.termin_baslangic_sql, `po` takma adı); yedek sayacı metrikler.sure_sayaclari_sql."""
    if start is None:
        from app.services.analytics.metrikler import termin_baslangic_sql
        start = termin_baslangic_sql("po")
    return f"(julianday({end}) - julianday({start}))"


def lead_valid_sql(expr: str) -> str:
    """Süre hesaba girer mi: iki tarih de dolu, 0 ≤ gün ≤ LEAD_MAX_DAYS."""
    return f"({expr} IS NOT NULL AND {expr} >= 0 AND {expr} <= {LEAD_MAX_DAYS})"


def lead_avg_sql(expr: str) -> str:
    return f"AVG(CASE WHEN {lead_valid_sql(expr)} THEN CAST({expr} AS REAL) END)"


def lead_ok(v) -> bool:
    return v is not None and 0 <= v <= LEAD_MAX_DAYS


# Tur 35-B: negatif süre = TUTARSIZ TARİH (bitiş başlangıçtan önce, ör. stok girişi onaydan önce). Hesaba girmez
# (lead_valid_sql / lead_ok zaten dışlar) ve dayanakta "tutarsız tarih N" olarak AYRI sayılır. Sayım TEK yerden:
# SQL lead_negative_sql(), Python lead_negatif() — ekran sayacı ve dayanak aynı sayıyı gösterir.
TUTARSIZ_TARIH_KURALI = ("tutarsız tarih: bitiş tarihi başlangıçtan önce (negatif süre) — süre hesabına girmez, "
                         "ayrı sayılır")


def lead_negative_sql(expr: str) -> str:
    """Süre negatif mi (iki tarih de dolu ve bitiş < başlangıç) — tutarsız tarih sayacının koşulu."""
    return f"({expr} IS NOT NULL AND {expr} < 0)"


def lead_negatif(v) -> bool:
    return v is not None and v < 0


# ─── T24A devam (KAPI kararı 3): Çevirme Gün Sayısı = talep → sipariş süresi — kolon İSTENMEZ, hesaplanır ──────────
# Kural (TEK yer): talep tarihi (dosya, yoksa talep dökümü — talep_tarihi_sql) ve sipariş tarihi (order_date) ikisi de
# gerçek tarihse süre TARİHLERDEN hesaplanır (icgoru.siparis_sureleri ile AYNI kural: yer tutucu ≥ YER_TUTUCU_YIL
# tarih yok sayılır; geçerli 0–LEAD_MAX_DAYS, aralık dışı = NULL, 0 sayılmaz). Tarihlerden biri yoksa hazır sütun
# (approval_to_order_days, yüklenmişse) YEDEKTİR. Mevcut veride order_date boş → hep yedek → eski sayı birebir.
CEVIRME_KURALI = ("çevirme gün (talep → sipariş): talep ve sipariş tarihi doluysa tarihlerden (sipariş − talep, geçerli "
                  f"0–{LEAD_MAX_DAYS} gün, yer tutucu tarih hariç); biri yoksa yüklenen 'Çevirme Gün Sayısı' sütunu")


def _gercek_tarih_sql(expr: str) -> str:
    """Tarih dolu ve yer tutucu değil (≥ YER_TUTUCU_YIL yılı — uyum/icgoru ile aynı eşik)."""
    from app.services.analytics.uyum import YER_TUTUCU_YIL
    return f"({expr} IS NOT NULL AND TRIM({expr}) != '' AND substr({expr}, 1, 4) < '{YER_TUTUCU_YIL}')"


def cevirme_gun_sql(po: str = "po", tj: Optional[str] = None) -> str:
    """Siparişin çevirme gün sayısı (talep → sipariş, gün) — CEVIRME_KURALI. `tj`: talep_tarihi_sql ile aynı anlam."""
    t = talep_tarihi_sql(po, tj)
    s = f"{po}.order_date"
    d = lead_days_sql(t, s)
    return (f"(CASE WHEN {_gercek_tarih_sql(t)} AND {_gercek_tarih_sql(s)} "
            f"THEN (CASE WHEN {lead_valid_sql(d)} THEN CAST({d} AS INTEGER) END) "
            f"ELSE {po}.approval_to_order_days END)")


# ─── T17J: talep tarihi / talep eden — sipariş dosyası boşsa talep dökümünden (okuma anında) ────────────────────
# karar 2026-09-30: Canias sipariş raporuna bu kolonlar eklenmez; değer aynı firmadaki talep kaydından Talep No
# bağıyla alınır (order_items.req_key ↔ requisitions.req_key + company_id). Yükleme sırasından bağımsız: yazılmaz,
# okunurken türetilir (talepler siparişten önce ya da sonra yüklenebilir). Kural:
# - sipariş dosyasındaki değer doluysa O KAZANIR;
# - boşsa: talep tarihi = siparişin kalemlerine bağlı taleplerin EN ERKEN talep tarihi; talep eden = en çok kalemi
#   olan talep eden (eşitse siparişteki ilk kalemin talebi);
# - bağlı talep kaydı (ya da talepte değer) yoksa NULL = "veri yok" (0 / uydurma yok).
# Talepler sütun kuralıyla gizliyse (gölge görünüm `requisitions` = 0) türetme de görünmez — yetki genişlemez.
TALEP_TURETME_KURALI = ("talep tarihi / talep eden: sipariş dosyasındaki değer doluysa o; boşsa aynı firmadaki talep "
                        "kaydından Talep No bağıyla (kalemin talep no'su) — talep tarihi = bağlı taleplerin en erkeni, "
                        "talep eden = en çok kalemi olan (eşitse ilk kalemin talebi); bağlı talep yoksa veri yok")


def _dolu_metin_sql(expr: str) -> str:
    return f"NULLIF(TRIM(CAST({expr} AS TEXT)), '') IS NOT NULL"


def _talepten_sql(po: str, secim: str, ek: str = "") -> str:
    return (f"(SELECT {secim} FROM order_items oi_tj "
            f"JOIN requisitions r_tj ON r_tj.company_id = {po}.company_id AND r_tj.req_key = oi_tj.req_key "
            f"WHERE oi_tj.order_id = {po}.id {ek})")


def talepten_tarih_sql(po: str = "po") -> str:
    return _talepten_sql(po, "MIN(r_tj.request_date)", f"AND {_dolu_metin_sql('r_tj.request_date')}")


def talepten_eden_sql(po: str = "po") -> str:
    return _talepten_sql(po, "TRIM(r_tj.requestor)",
                         f"AND {_dolu_metin_sql('r_tj.requestor')} GROUP BY TRIM(r_tj.requestor) "
                         f"ORDER BY COUNT(*) DESC, MIN(oi_tj.id) LIMIT 1")


# Toplu sorgu biçimi: aynı kural sipariş başına BİR KEZ (türetilmiş tablo `tj`, sorgu başına tek geçiş). Skaler biçim
# (yukarıdaki alt sorgu) her KALEM satırında yeniden koşar ve süre ifadeleri (lead_avg_sql) ifadeyi 4–7 kez tekrarlar —
# tüm kalemleri tarayan sorguda bu ~10 kat yavaşlık demek (T17J ölçümü). Kural: tek bir siparişe bakan sorgu skaler,
# çok siparişi tarayan sorgu `talep_bag_join()` + `talep_*_sql(tj="tj")`. İkisinin aynı sonucu verdiği test edilir
# (tests/test_t17j_talep_turetme.py::test_skaler_ve_toplu_bicim_ayni). Dosya değerleri doluysa sipariş tabloya girmez;
# CROSS JOIN sırası siparişten başlatır: dosyası dolu sipariş kalemlere hiç inmez (dolu dökümde ~4 ms).
# Talep eden seçimi pencere işlevi OLMADAN (kümülatif detektörü OVER…ORDER BY'ı yasaklar): (talep eden) grubunun sıra
# anahtarı = kalem sayısı (büyük önce) + ilk kalem kimliği (küçük önce, 1e15'ten çıkarılır) + ad; sipariş başına MAX.
_TALEP_TJ = """(SELECT order_id, MIN(tmin) AS talep_tarihi, substr(MAX(anahtar), 32) AS talep_eden
    FROM (SELECT oi_tj.order_id,
                 MIN(CASE WHEN {dolu_t} THEN r_tj.request_date END) AS tmin,
                 CASE WHEN NULLIF(TRIM(r_tj.requestor), '') IS NOT NULL
                      THEN printf('%015d%016d', COUNT(*), 1000000000000000 - MIN(oi_tj.id)) || TRIM(r_tj.requestor)
                 END AS anahtar
          FROM purchase_orders po_tj CROSS JOIN order_items oi_tj ON oi_tj.order_id = po_tj.id
          JOIN requisitions r_tj ON r_tj.company_id = po_tj.company_id AND r_tj.req_key = oi_tj.req_key
          WHERE NOT ({dolu_pt}) OR NOT ({dolu_pe})
          GROUP BY oi_tj.order_id, NULLIF(TRIM(r_tj.requestor), ''))
    GROUP BY order_id)""".format(dolu_t=_dolu_metin_sql("r_tj.request_date"),
                                 dolu_pt=_dolu_metin_sql("po_tj.request_date"), dolu_pe=_dolu_metin_sql("po_tj.requestor"))


def talep_bag_join(po: str = "po", tj: str = "tj") -> str:
    """Toplu sorgunun FROM ekine: siparişin talep dökümünden türetilen değerleri (`tj.talep_tarihi`, `tj.talep_eden`)."""
    return f" LEFT JOIN {_TALEP_TJ} {tj} ON {tj}.order_id = {po}.id "


def talep_tarihi_sql(po: str = "po", tj: Optional[str] = None) -> str:
    """Siparişin talep tarihi (TEK kural): dosya değeri, yoksa talep dökümü; ikisi de yoksa NULL.
    `tj` verilirse sorguda `talep_bag_join(po, tj)` olmalı (toplu biçim); verilmezse skaler alt sorgu."""
    talep = f"{tj}.talep_tarihi" if tj else talepten_tarih_sql(po)
    return f"(CASE WHEN {_dolu_metin_sql(po + '.request_date')} THEN {po}.request_date ELSE {talep} END)"


def talep_eden_sql(po: str = "po", tj: Optional[str] = None) -> str:
    """Siparişin talep edeni (TEK kural): dosya değeri, yoksa talep dökümü; ikisi de yoksa NULL. `tj`: bkz. yukarı."""
    talep = f"{tj}.talep_eden" if tj else talepten_eden_sql(po)
    return f"(CASE WHEN {_dolu_metin_sql(po + '.requestor')} THEN {po}.requestor ELSE {talep} END)"


def talep_kaynak_sql(alan: str, po: str = "po", tj: str = "tj") -> str:
    """Kalemin `alan` ('talep_tarihi' | 'talep_eden') değeri nereden: 'dosya' | 'talep' (döküm) | NULL (veri yok).
    Sorguda `talep_bag_join(po, tj)` olmalı; sonuç talep_kaynagi_say'a verilir (dayanak, ek sorgu yok)."""
    dosya = {"talep_tarihi": f"{po}.request_date", "talep_eden": f"{po}.requestor"}[alan]
    return f"(CASE WHEN {_dolu_metin_sql(dosya)} THEN 'dosya' WHEN {tj}.{alan} IS NOT NULL THEN 'talep' END)"


def talep_kaynagi_say(kaynaklar) -> Dict[str, object]:
    """Dayanak (basis): kaç KALEM değerini dosyadan, kaç kalem talep dökümünden aldı, kaçında yok (talep_kaynak_sql
    değerleri). Kalem, siparişinin değeri nereden geldiyse o kaynakta sayılır (değer sipariş düzeyindedir)."""
    from app.auth import kapsam_disi_durumu     # döngüsel içe aktarmayı önler
    say = {"dosya": 0, "talep": 0, None: 0}
    for k in kaynaklar:
        say[k] += 1
    d = {"dosyadan_kalem": say["dosya"], "talep_dokumunden_kalem": say["talep"], "veri_yok_kalem": say[None]}
    kd = kapsam_disi_durumu("talep")
    if kd:   # sütun kuralı talepleri gizliyor: dökümden gelen/gelmeyen bilinemez → None + neden (0 DEĞİL, Tur 5 F)
        d.update({"talep_dokumunden_kalem": None, "veri_yok_kalem": None, "kapsam_disi": kd})
    return d
